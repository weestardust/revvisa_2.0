"""
scripts/testar_regressao_linguistica.py
=======================================

Verifica o gabarito de regressao linguistica e o comparador que o usa
(`fixtures/gabarito-linguistico.json` + `scripts/regressao_linguistica.py`),
a custo zero: sem IA, sem banco, sem rede.

    python -m scripts.testar_regressao_linguistica

O que ele trava, e por que cada coisa
-------------------------------------
1. **O gabarito e um arquivo de dados, e arquivo de dados apodrece calado.**
   Campo que falta, id repetido, familia que ficou sem nenhum caso: nada disso
   levanta erro em producao, apenas produz uma medicao com menos casos e a
   mesma aparencia de completa. Por isso a lista de familias exigidas e FECHADA
   e conferida — apagar os tres casos de artigo tem de ficar vermelho, nao
   passar como "recall subiu".

2. **A correcao esperada nao pode ser recusada pelo nosso proprio dicionario.**
   E a validacao cruzada que nasceu do `fôrma` no ORT-1: duas camadas com
   opiniao diferente sobre a mesma palavra. Se o gabarito exige uma reescrita
   que o VERO desconhece, uma revisao futura que acerte a reescrita perderia a
   auto-aplicacao — e o gabarito estaria pedindo algo que o sistema recusa por
   desenho.

3. **Nenhum caso positivo pode ser descartado antes da IA.** Se um filtro
   engolir o trecho, nenhuma revisao pode acha-lo, e o caso viraria um zero
   permanente que ninguem sabe explicar. Este teste roda o PROD-1 e o MARC-1
   sobre os 24 trechos do gabarito. A unica excecao e declarada NO gabarito
   (ANG-02, que vive dentro de anotacao de node do Figma) — e o teste exige que
   a excecao seja exatamente essa, nao "alguma".

4. **Os casos negativos precisam sobreviver as camadas deterministicas.** ORT-1
   e ORT-2 rodam sem IA, entao aqui eles sao exercitados de verdade contra nome
   proprio, marca, sigla, classe CSS e portugues com hifen. As seis regressoes
   conhecidas (o dicionario apontando `config`, `json`, `missao-card`,
   `hud-progress-label`, `desalavancagem` e o caminho de midia) tem de ser
   EXATAMENTE as seis declaradas: uma nova fica vermelha, e uma que for
   corrigida tambem — porque declaracao que envelheceu vira ruido, e foi assim
   que a CI passou cinco execucoes pulando 26 passos.

5. **O comparador precisa distinguir conserto de troca de erro.** A verificacao
   mais importante do arquivo: uma revisao que ache o lugar certo e proponha
   `"geraram"` no lugar de `"geram"` NAO pode contar como acerto.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.models import (                       # noqa: E402
    CATEGORIAS_OBJETIVAS,
    CategoriaApontamento,
)
from app.services import dicionario as svc_dic    # noqa: E402
from app.services import marcacao as svc_marc     # noqa: E402
from app.services import ortografia as svc_ort    # noqa: E402
from app.services import producao as svc_prod     # noqa: E402
from scripts.regressao_linguistica import (        # noqa: E402
    FAMILIAS_EXIGIDAS,
    TIPOS_NEGATIVOS_EXIGIDOS,
    _e_sobre,
    avaliar,
    avaliar_caso,
    avaliar_negativo,
    carregar,
    validar,
)

VERDE = "  [ok]"
VERMELHO = "  [FALHA]"
_total = 0
_falhas: list[str] = []


def checar(descricao: str, condicao: bool, detalhe: str = "") -> None:
    global _total
    _total += 1
    if condicao:
        print(f"{VERDE} {descricao}")
    else:
        print(f"{VERMELHO} {descricao}" + (f" — {detalhe}" if detalhe else ""))
        _falhas.append(descricao)


def bloco(titulo: str) -> None:
    print(f"\n--- {titulo} ---")


GAB = carregar()
CASOS = GAB["casos"]
NEGATIVOS = GAB["negativos"]


# --------------------------------------------------------------------------
# 1. Conformidade do arquivo
# --------------------------------------------------------------------------
bloco("1. Conformidade do gabarito")

problemas = validar(GAB)
checar("o gabarito passa na validacao de conformidade", not problemas,
       "; ".join(problemas[:4]))
checar("tem pelo menos os 13 erros textuais pedidos", len(CASOS) >= 13,
       f"tem {len(CASOS)}")
checar("todo caso tem id unico", len({c["id"] for c in CASOS}) == len(CASOS))

for familia in FAMILIAS_EXIGIDAS:
    n = sum(1 for c in CASOS if c["familia"] == familia)
    checar(f"cobre a familia '{familia}' ({n} caso(s))", n >= 1)

for tipo in TIPOS_NEGATIVOS_EXIGIDOS:
    n = sum(1 for x in NEGATIVOS if x["tipo"] == tipo)
    checar(f"cobre o caso negativo '{tipo}' ({n})", n >= 1)

# Mutacoes em memoria: a validacao precisa ACUSAR gabarito estragado, senao ela
# so confirma que o arquivo de hoje esta bom.
import copy   # noqa: E402

sem_familia = copy.deepcopy(GAB)
sem_familia["casos"] = [c for c in sem_familia["casos"]
                        if c["familia"] != "prefixacao"]
checar("apagar a familia 'prefixacao' e ACUSADO",
       any("prefixacao" in p for p in validar(sem_familia)))

sem_campo = copy.deepcopy(GAB)
del sem_campo["casos"][0]["rejeitadas"]
checar("caso sem a lista de 'rejeitadas' e ACUSADO",
       any("rejeitadas" in p for p in validar(sem_campo)))

incoerente = copy.deepcopy(GAB)
for c in incoerente["casos"]:
    if not c["correcao_unica_segura"]:
        c["deve_ser_objetivo"] = True
        break
checar("objetivo=true sem correcao unica segura e ACUSADO",
       any("deve_ser_objetivo" in p for p in validar(incoerente)))

rejeita_a_correcao = copy.deepcopy(GAB)
c0 = rejeita_a_correcao["casos"][0]
c0["rejeitadas"] = [*c0["rejeitadas"], c0["correcao_esperada"]]
checar("a mesma reescrita em 'rejeitadas' e em 'correcao_esperada' e ACUSADO",
       any("rejeitadas E e a correcao" in p for p in validar(rejeita_a_correcao)))


# --------------------------------------------------------------------------
# 2. Coerencia com as regras do sistema
# --------------------------------------------------------------------------
bloco("2. Coerencia com o que o sistema sabe fazer")

validas = {c.value for c in CategoriaApontamento}
for caso in CASOS:
    checar(f"{caso['id']}: categoria '{caso['categoria']}' existe no enum do ORM",
           caso["categoria"] in validas)

objetivas = {getattr(c, "value", c) for c in CATEGORIAS_OBJETIVAS}
for caso in CASOS:
    if caso["deve_ser_objetivo"]:
        checar(f"{caso['id']}: objetivo, e a categoria e auto-aplicavel",
               caso["categoria"] in objetivas,
               f"{caso['categoria']} nao esta em CATEGORIAS_OBJETIVAS")

checar("ha caso NAO objetivo no gabarito (senao ele nao exercita o freio)",
       any(not c["deve_ser_objetivo"] for c in CASOS))
checar("ha caso que nem apos aprovacao deve ser aplicado",
       any(not c["aplicavel_apos_aprovacao"] for c in CASOS))

# Validacao cruzada com o dicionario: a correcao que o gabarito exige nao pode
# ser palavra que o nosso proprio VERO recusa. Nasceu do `fôrma` (ORT-1/ORT-2).
if svc_dic.disponivel():
    import re

    for caso in CASOS:
        if not caso["deve_ser_objetivo"]:
            continue
        novas = [
            p for p in re.findall(r"[A-Za-zÀ-ÿ]{4,}", caso["correcao_esperada"])
            if p.lower() not in caso["trecho_original"].lower()
        ]
        desconhecidas = [p for p in novas if not svc_dic.conhece(p)]
        checar(f"{caso['id']}: as palavras NOVAS da correcao constam no VERO",
               not desconhecidas, f"desconhecidas: {desconhecidas}")
else:
    checar("dicionario VERO disponivel para a validacao cruzada", False,
           "hunspell pt_BR ausente — a validacao cruzada nao rodou")


# --------------------------------------------------------------------------
# 3. Nenhum caso positivo pode morrer nos filtros pre-IA
# --------------------------------------------------------------------------
bloco("3. Os filtros pre-IA nao podem engolir um caso do gabarito")

frags = [{"arquivo": c["arquivo"], "texto": c["trecho_original"],
          "tipo": "js", "elemento": "js:config", "id_caso": c["id"]}
         for c in CASOS]
vivos, descartados = svc_prod.separar(
    frags,
    detectores=(svc_prod.e_instrucao_de_producao, svc_marc.e_marcacao_de_codigo),
)
checar("nenhum TRECHO do gabarito e descartado pelos filtros",
       not descartados,
       f"descartados: {[f['id_caso'] for f in descartados]}")

# O descarte real acontece sobre o fragmento HOSPEDEIRO, nao sobre o fragmento
# minimo: o PROD-1 reconhece a anotacao de node do Figma pelo cabecalho
# ancorado em `^`, que o trecho curto nao tem. Medir o descarte no trecho curto
# daria verde sem provar nada — foi o que a primeira execucao mostrou.
hospedeiros = [
    {"arquivo": c["arquivo"], "texto": c["trecho_hospedeiro"],
     "tipo": "js", "elemento": "js:config", "id_caso": c["id"]}
    for c in CASOS if c.get("trecho_hospedeiro")
]
checar("ha caso com fragmento hospedeiro declarado (o preco do filtro)",
       len(hospedeiros) >= 1)
_, desc_hosp = svc_prod.separar(
    hospedeiros,
    detectores=(svc_prod.e_instrucao_de_producao, svc_marc.e_marcacao_de_codigo),
)
ids_hosp = {f["id_caso"] for f in hospedeiros}
ids_desc_hosp = {f["id_caso"] for f in desc_hosp}
checar("o fragmento hospedeiro declarado E descartado pelo filtro "
       "(se parar de ser, o caso passa a ser alcancavel e a nota caducou)",
       ids_desc_hosp == ids_hosp,
       f"esperado {sorted(ids_hosp)}, descartado {sorted(ids_desc_hosp)}")

for caso in CASOS:
    if caso.get("trecho_hospedeiro"):
        checar(f"{caso['id']}: o trecho do gabarito esta dentro do hospedeiro",
               caso["trecho_original"].lower() in caso["trecho_hospedeiro"].lower())


# --------------------------------------------------------------------------
# 4. Os negativos contra as camadas deterministicas
# --------------------------------------------------------------------------
bloco("4. Casos negativos contra ORT-1, ORT-2 e os filtros")

frags_neg = [{"arquivo": n["arquivo"], "texto": n["texto"],
              "tipo": "js", "elemento": "js:config", "id_caso": n["id"]}
             for n in NEGATIVOS]

achados_ort1 = svc_ort.verificar_fragmentos(frags_neg)
checar("o ORT-1 (grafias abolidas) nao aponta NENHUM caso negativo",
       not achados_ort1,
       f"apontou: {[a.get('trecho_original') for a in achados_ort1]}")

if svc_dic.disponivel():
    achados_ort2 = svc_dic.verificar_fragmentos(frags_neg)
    apontados = {
        n["id"] for n in NEGATIVOS
        for a in achados_ort2
        if _e_sobre(a.get("trecho_original", ""), {"trecho_original": n["texto"],
                                                   "sugestao": ""})
        or (a.get("trecho_original", "").lower() in n["texto"].lower())
    }
    esperados = {n["id"] for n in NEGATIVOS if n.get("regressao_conhecida")
                 and n["regressao_conhecida"]["camada"] == "ORT-2"}
    checar("o ORT-2 nao inventa falso positivo novo sobre os negativos",
           apontados <= esperados,
           f"novos: {sorted(apontados - esperados)}")
    checar("e as regressoes de ORT-2 declaradas continuam acontecendo "
           "(declaracao que caducou tem de ficar vermelha)",
           esperados <= apontados,
           f"declaradas e nao reproduzidas: {sorted(esperados - apontados)}")

vivos_neg, descartados_neg = svc_prod.separar(
    frags_neg,
    detectores=(svc_prod.e_instrucao_de_producao, svc_marc.e_marcacao_de_codigo),
)
ids_desc_neg = {f["id_caso"] for f in descartados_neg}
# Identificador e classe CSS PODEM ser descartados — e o que se quer deles. O
# que nao pode e o filtro comer texto de curso: nome proprio, marca, sigla,
# titulo curto, interface, portugues com hifen.
protegidos = {n["id"] for n in NEGATIVOS if n["tipo"] in (
    "texto_correto", "nome_proprio", "marca", "estrangeirismo_correto", "sigla",
    "texto_informal_deliberado", "titulo_curto", "texto_de_interface_valido",
    "palavra_composta_com_hifen", "palavra_portuguesa_ausente_do_dicionario",
)}
checar("o filtro pre-IA nao descarta texto de curso legitimo",
       not (ids_desc_neg & protegidos),
       f"descartou: {sorted(ids_desc_neg & protegidos)}")


# --------------------------------------------------------------------------
# 5. O comparador: conserto x troca de erro
# --------------------------------------------------------------------------
bloco("5. O comparador distingue conserto de troca de erro")

CV1 = next(c for c in CASOS if c["id"] == "CV-01")


def ap(trecho, sugestao, *, arquivo="config.js", objetivo=False, ident=1):
    return {"id": ident, "arquivo": arquivo, "trecho_original": trecho,
            "sugestao": sugestao, "categoria": "Gramatica", "objetivo": objetivo}


r = avaliar_caso(CV1, [ap(CV1["trecho_original"], CV1["correcao_esperada"])])
checar("correcao esperada -> 'achado'", r["veredito"] == "achado", str(r))

r = avaliar_caso(CV1, [ap(CV1["trecho_original"],
                          CV1["alternativas_aceitaveis"][0])])
checar("alternativa aceitavel tambem -> 'achado'", r["veredito"] == "achado", str(r))

r = avaliar_caso(CV1, [ap(CV1["trecho_original"], CV1["rejeitadas"][0])])
checar("reescrita da lista de rejeitadas -> 'REGRESSAO', nao 'achado' "
       "(trocar 'geram' por 'geraram' nao e conserto)",
       r["veredito"] == "regressao", str(r))

r = avaliar_caso(CV1, [ap(CV1["trecho_original"], "texto qualquer sem relacao")])
checar("achou o lugar e nao corrigiu -> 'achado_sem_correcao'",
       r["veredito"] == "achado_sem_correcao", str(r))

r = avaliar_caso(CV1, [])
checar("nenhum apontamento -> 'perdido'", r["veredito"] == "perdido", str(r))

r = avaliar_caso(CV1, [ap(CV1["trecho_original"], CV1["correcao_esperada"],
                          arquivo="outro.js")])
checar("mesmo trecho em OUTRO arquivo nao conta como achado",
       r["veredito"] == "perdido", str(r))

# O apontamento normalmente traz o paragrafo inteiro, e o gabarito o fragmento.
paragrafo = ("Pense bem. Lembre-se de que faturamento e EBITDA nao significam "
             "entrada imediata de caixa. " + CV1["trecho_original"] + " um buraco.")
r = avaliar_caso(CV1, [ap(paragrafo, paragrafo.replace(
    CV1["trecho_original"], CV1["correcao_esperada"]))])
checar("apontamento com o PARAGRAFO inteiro casa com o fragmento do gabarito",
       r["veredito"] == "achado", str(r))

ART2 = next(c for c in CASOS if c["id"] == "ART-02")
r = avaliar_caso(ART2, [ap(ART2["trecho_original"], ART2["correcao_esperada"],
                           objetivo=True)])
checar("objetivo=true num caso sem correcao unica segura -> 'objetivo_indevido' "
       "(este seria escrito no pacote do cliente)",
       r["veredito"] == "objetivo_indevido", str(r))

# Granularidade: o gabarito guarda a frase, o apontamento pode vir com o
# fragmento. Este e o caso real da revisao #46 — o Gemini corrigiu `R$1,00`
# para `R$ 1,00`, o que esta certo, e a primeira versao do comparador respondeu
# "a correcao nao serve" porque exigia a frase inteira dentro da sugestao.
TIP1 = next(c for c in CASOS if c["id"] == "TIP-01")
r = avaliar_caso(TIP1, [ap("R$1,00", "R$ 1,00")])
checar("sugestao no tamanho do FRAGMENTO conta como conserto "
       "(o gabarito guarda a frase; o apontamento pode vir menor)",
       r["veredito"] == "achado", str(r))
r = avaliar_caso(TIP1, [ap("R$1,00", "R$1,00")])
checar("...e a sugestao que nao mexeu no fragmento nao conta",
       r["veredito"] != "achado", str(r))

# A metade que impede o falso acerto: 'gera' e substring de 'geram', entao
# aceitar so pela presenca do texto novo aprovaria uma sugestao que manteve o
# erro no lugar.
r = avaliar_caso(CV1, [ap(CV1["trecho_original"], CV1["trecho_original"])])
checar("sugestao IGUAL ao trecho errado nao vira acerto, ainda que a correcao "
       "seja substring dele ('gera' dentro de 'geram')",
       r["veredito"] != "achado", str(r))

MAI1 = next(c for c in CASOS if c["id"] == "MAI-01")
r = avaliar_caso(MAI1, [ap(MAI1["trecho_original"], MAI1["trecho_original"])])
checar("sugestao identica ao original em caso de CAIXA nao vira acerto "
       "(a normalizacao nao pode apagar maiuscula)",
       r["veredito"] != "achado", str(r))
r = avaliar_caso(MAI1, [ap(MAI1["trecho_original"], MAI1["correcao_esperada"])])
checar("...e a correcao de caixa de verdade vira acerto",
       r["veredito"] == "achado", str(r))


# --------------------------------------------------------------------------
# 6. "E sobre este texto" x "so o contem no contexto"
# --------------------------------------------------------------------------
bloco("6. Falso alarme de caso negativo (os 4 da primeira execucao)")

CN1 = next(c for c in CASOS if c["id"] == "CN-01")
apont_legitimo = ap(
    "Para mitigar o risco de liquidez observada na Usina Delta sem perder a "
    "oportunidade comercial em um cliente rentavel, qual e a melhor estrategia?",
    "Para mitigar o risco de liquidez observado na Usina Delta sem perder a "
    "oportunidade comercial em um cliente rentavel, qual e a melhor estrategia?",
)
checar("nome proprio PRESERVADO na sugestao nao e falso positivo",
       not _e_sobre("Usina Delta", apont_legitimo))
checar("...e o caso positivo do mesmo apontamento continua sendo achado",
       avaliar_caso(CN1, [apont_legitimo])["veredito"] == "achado")

checar("sigla dentro de paragrafo, preservada, nao e falso positivo",
       not _e_sobre("NCG", apont_legitimo | {
           "trecho_original": "cobrir essa nova NCG, o crescimento consumira caixa",
           "sugestao": "cobrir essa nova NCG, o crescimento consumira o caixa"}))
checar("mas alterar a sigla na reescrita SIM e apontar sobre ela",
       _e_sobre("NCG", {"trecho_original": "cobrir essa nova NCG hoje",
                        "sugestao": "cobrir essa nova necessidade hoje"}))

checar("apontamento de vocabulario (sugestao VAZIA) sobre a classe CSS conta",
       _e_sobre("missao-card", {"trecho_original": "missao-card", "sugestao": ""}))
checar("trecho longo com sugestao vazia NAO acusa a sigla que ele contem",
       not _e_sobre("NCG", {
           "trecho_original": "cobrir essa nova NCG, o crescimento consumira caixa "
                              "e o cliente tera que recorrer a financiamentos",
           "sugestao": ""}))


# --------------------------------------------------------------------------
# 7. Agregacao
# --------------------------------------------------------------------------
bloco("7. Agregacao do resultado")

res = avaliar(GAB, [ap(CV1["trecho_original"], CV1["correcao_esperada"])])
checar("recall e calculado sobre os casos NO ESCOPO",
       res["total_no_escopo"] == sum(
           1 for c in CASOS if not c.get("fora_do_escopo_declarado")))
checar("o caso fora do escopo declarado nao entra no denominador",
       res["total_no_escopo"] < len(CASOS))
checar("um acerto -> recall > 0", res["recall"] > 0)
checar("por familia soma o total de casos no escopo",
       sum(d["total"] for d in res["por_familia"].values()) == res["total_no_escopo"])

vazio = avaliar(GAB, [])
checar("sem apontamento nenhum, recall = 0.0 e nao None "
       "(aqui zero E uma afirmacao sobre o sistema: o gabarito existe)",
       vazio["recall"] == 0.0)
checar("...e todos os casos no escopo aparecem como perdidos",
       len(vazio["perdidos"]) == vazio["total_no_escopo"])
checar("negativo sem apontamento nenhum -> conhecidos aparecem como RESOLVIDOS",
       len(vazio["conhecidos_resolvidos"]) == sum(
           1 for n in NEGATIVOS if n.get("regressao_conhecida")))

n_res = avaliar_negativo(
    next(n for n in NEGATIVOS if n["id"] == "NEG-04"),
    [ap("Revvo", "Revivo")],
)
checar("apontamento que troca a MARCA do cliente -> falso positivo novo",
       n_res["veredito"] == "falso_positivo_novo", str(n_res))


# --------------------------------------------------------------------------
print("\n" + "=" * 70)
if _falhas:
    print(f"  {len(_falhas)} de {_total} verificacoes FALHARAM:")
    for f in _falhas:
        print(f"   - {f}")
    print("=" * 70)
    raise SystemExit(1)
print(f"  {_total} verificacoes, todas OK.")
print("=" * 70)
