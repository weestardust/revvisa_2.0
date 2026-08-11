"""
scripts/regressao_linguistica.py
================================

Compara a saida de uma revisao contra o gabarito de regressao linguistica
(`fixtures/gabarito-linguistico.json`), sem gastar IA.

    python -m scripts.regressao_linguistica --revisao 53
    python -m scripts.regressao_linguistica --revisao 53 --revisao 49 --revisao 46
    python -m scripts.regressao_linguistica --revisao 53 --json

Por que existe, e como difere do `gabarito.py`
----------------------------------------------
O `gabarito.py` mede **recall e precisao de um pacote**: quem marca as 522 linhas
responde "ha erro aqui?" e o comparador calcula proporcoes. E medicao de
cobertura, e depende de uma pessoa preencher planilha a cada pacote.

Este modulo faz outra pergunta, e e a que serve de portao: **os erros que ja
sabemos que existem continuam sendo achados, e continuam sendo corrigidos do
jeito certo?** Nao pede planilha nenhuma — o gabarito ja esta escrito, com
trecho literal, correcao esperada e, o que mais importa, a lista de reescritas
que devem ser RECUSADAS.

A diferenca pratica aparece no caso que so este arquivo pega: uma revisao que
ache o trecho certo e proponha `"O aumento ... geraram"` conta como acerto no
recall (o lugar esta certo) e e **regressao** aqui. Trocar um erro de
concordancia por outro e pior que nao achar, porque o apontamento vem com a
aparencia de conserto — e, se a categoria for objetiva, ele e ESCRITO no pacote
do cliente.

O que ele NAO faz
-----------------
Nao roda IA. Le apontamentos ja gravados no banco. Para produzir apontamento
novo e preciso rodar uma revisao, e isso custa dinheiro e e decisao de quem
paga.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GABARITO = os.path.join(RAIZ, "fixtures", "gabarito-linguistico.json")

# Campos que todo caso positivo precisa ter. Sao os que o pedido de 2026-08-11
# nomeou, e a ausencia de qualquer um deles e falha de conformidade: caso sem
# `rejeitadas`, por exemplo, nao consegue distinguir conserto de troca de erro.
CAMPOS_CASO = (
    "id", "familia", "arquivo", "tela", "trecho_original", "categoria",
    "explicacao", "correcao_esperada", "correcao_unica_segura",
    "deve_ser_objetivo", "aplicavel_apos_aprovacao",
    "alternativas_aceitaveis", "rejeitadas", "achado_em",
)
CAMPOS_NEGATIVO = ("id", "tipo", "texto", "arquivo", "por_que_nao_e_erro")

# As familias que o gabarito precisa cobrir. Lista fechada de proposito: se
# alguem apagar todos os casos de uma familia, o teste acusa a LACUNA, e nao
# apenas "menos casos que antes".
FAMILIAS_EXIGIDAS = (
    "concordancia_verbal",
    "concordancia_nominal",
    "regencia",
    "artigo",
    "singular_plural",
    "prefixacao",
    "construcao_sintatica",
)
TIPOS_NEGATIVOS_EXIGIDOS = (
    "texto_correto",
    "nome_proprio",
    "marca",
    "estrangeirismo_correto",
    "sigla",
    "identificador_tecnico",
    "classe_css",
    "texto_informal_deliberado",
    "titulo_curto",
    "texto_de_interface_valido",
)


# ---------------------------------------------------------------------------
# Normalizacao
# ---------------------------------------------------------------------------
def _esp(texto) -> str:
    """
    Colapsa espaco e nada mais.

    **Acento e caixa sao preservados de proposito.** Metade do gabarito morre se
    esta funcao virar `.lower()` sem acento: MAI-01 e exatamente
    `Gripe Aviária` -> `gripe aviária`, e ANG-01 e `stress` -> `estresse`. Uma
    normalizacao agressiva faria o verificador declarar sucesso sobre uma
    correcao que nao corrigiu nada.
    """
    return " ".join(str(texto or "").split())


def _acha(agulha: str, palheiro: str) -> bool:
    """Localizacao de trecho: aqui a caixa NAO importa, so o lugar."""
    a, p = _esp(agulha).lower(), _esp(palheiro).lower()
    return bool(a) and bool(p) and (a in p or p in a)


# ---------------------------------------------------------------------------
# Carregar e validar
# ---------------------------------------------------------------------------
def carregar(caminho: str = GABARITO) -> dict:
    if not os.path.exists(caminho):
        raise SystemExit(
            f"Gabarito nao encontrado: {caminho}\n"
            f"Ele e versionado no repositorio. Se foi movido para "
            f"dados-cliente/ por politica de conteudo, passe --gabarito com o "
            f"caminho novo — este script NAO pula em silencio."
        )
    with open(caminho, encoding="utf-8") as f:
        dados = json.load(f)
    if not dados.get("casos"):
        raise SystemExit(f"{caminho}: nenhum caso no gabarito.")
    return dados


def validar(gab: dict) -> list[str]:
    """
    Confere a conformidade do gabarito. Devolve a lista de problemas.

    Roda ANTES de qualquer comparacao: gabarito malformado produz medicao
    plausivel e errada, que e o defeito que este projeto persegue desde julho.
    """
    problemas: list[str] = []
    vistos: set[str] = set()

    for caso in gab["casos"]:
        cid = caso.get("id", "(sem id)")
        for campo in CAMPOS_CASO:
            if campo not in caso:
                problemas.append(f"{cid}: falta o campo '{campo}'")
        if cid in vistos:
            problemas.append(f"{cid}: id repetido")
        vistos.add(cid)

        esperada = _esp(caso.get("correcao_esperada"))
        original = _esp(caso.get("trecho_original"))
        if esperada and esperada == original:
            problemas.append(f"{cid}: correcao_esperada igual ao trecho original")
        for r in caso.get("rejeitadas") or []:
            if _esp(r) == esperada:
                problemas.append(f"{cid}: '{r}' esta em rejeitadas E e a correcao")
            if _esp(r) == original:
                problemas.append(
                    f"{cid}: rejeitar o proprio trecho original nao diz nada"
                )
        for a in caso.get("alternativas_aceitaveis") or []:
            if _esp(a) == original:
                problemas.append(f"{cid}: alternativa igual ao trecho original")

        # Um apontamento so pode nascer objetivo se houver UMA correcao segura.
        # Sem isso o sistema escreveria no pacote uma escolha de estilo.
        if caso.get("deve_ser_objetivo") and not caso.get("correcao_unica_segura"):
            problemas.append(
                f"{cid}: deve_ser_objetivo=true com correcao_unica_segura=false"
            )
        if caso.get("deve_ser_objetivo") and not caso.get("aplicavel_apos_aprovacao"):
            problemas.append(
                f"{cid}: objetivo mas nao aplicavel — combinacao sem sentido"
            )

    for neg in gab.get("negativos") or []:
        nid = neg.get("id", "(sem id)")
        for campo in CAMPOS_NEGATIVO:
            if campo not in neg:
                problemas.append(f"{nid}: falta o campo '{campo}'")
        if nid in vistos:
            problemas.append(f"{nid}: id repetido")
        vistos.add(nid)

    familias = {c.get("familia") for c in gab["casos"]}
    for f in FAMILIAS_EXIGIDAS:
        if f not in familias:
            problemas.append(f"nenhum caso da familia exigida '{f}'")

    tipos = {n.get("tipo") for n in gab.get("negativos") or []}
    for t in TIPOS_NEGATIVOS_EXIGIDOS:
        if t not in tipos:
            problemas.append(f"nenhum caso negativo do tipo exigido '{t}'")

    return problemas


# ---------------------------------------------------------------------------
# Comparacao contra apontamentos
# ---------------------------------------------------------------------------
def _nucleo_da_mudanca(original: str, corrigido: str) -> tuple[str, str]:
    """
    O que muda entre o trecho errado e a correcao, sem o que ficou igual.

    Compara por PALAVRA e descasca prefixo e sufixo comuns. Para
    `"para cada R$1,00 de dívida"` -> `"para cada R$ 1,00 de dívida"` devolve
    `("R$1,00", "R$ 1,00")`.

    Existe porque a sugestao e a correcao esperada quase nunca tem o mesmo
    tamanho: o gabarito guarda a frase, e o apontamento pode vir com o
    fragmento — foi o que aconteceu na primeira execucao contra a revisao #46,
    onde o Gemini corrigiu `R$1,00` para `R$ 1,00` (certo) e o comparador
    respondeu "a correcao nao serve", porque exigia a frase inteira dentro da
    sugestao. Subnotificar acerto e tao ruim quanto o contrario: o numero
    passaria a punir quem aponta com precisao.
    """
    a, b = _esp(original).split(), _esp(corrigido).split()
    ini = 0
    while ini < len(a) and ini < len(b) and a[ini] == b[ini]:
        ini += 1
    fim = 0
    while (fim < len(a) - ini and fim < len(b) - ini
           and a[len(a) - 1 - fim] == b[len(b) - 1 - fim]):
        fim += 1
    return " ".join(a[ini:len(a) - fim]), " ".join(b[ini:len(b) - fim])


def _corrige(caso: dict, sugestao: str) -> bool:
    """
    Esta sugestao resolve o caso?

    Uma condicao que veta e duas que aceitam, nesta ordem:

    - **veto:** se o nucleo ERRADO sobrevive na sugestao, nao houve conserto,
      qualquer que seja o resto. Este veto e o que impede o furo mais sorrateiro
      do arquivo: `"...recebimento gera"` e substring de `"...recebimento
      geram"`, entao a frase corrigida INTEIRA "aparece" dentro da frase errada,
      e a condicao de presenca sozinha aprovava uma sugestao que nao mudou nada.
    - aceita se a reescrita aceitavel aparece inteira na sugestao;
    - aceita se o **nucleo da mudanca** aparece — e e o que resolve a
      granularidade: o gabarito guarda a frase, o apontamento pode vir com o
      fragmento.
    """
    sug = _esp(sugestao)
    if not sug:
        return False
    for ok in [caso["correcao_esperada"], *(caso.get("alternativas_aceitaveis") or [])]:
        alvo = _esp(ok)
        velho, novo = _nucleo_da_mudanca(caso["trecho_original"], ok)
        if velho and velho in sug:
            continue
        if alvo and alvo in sug:
            return True
        if novo and novo in sug:
            return True
    return False


def avaliar_caso(caso: dict, apontamentos: list[dict]) -> dict:
    """
    Este caso foi achado? E a correcao proposta serve?

    `apontamentos`: dicts com `arquivo`, `trecho_original`, `sugestao`,
    `categoria`, `objetivo`, `id`.

    Veredito, em ordem de gravidade:

        regressao      achou o lugar e propos uma reescrita da lista de
                       rejeitadas — pior que nao achar, porque parece conserto
        objetivo_indevido  marcou objetivo=true onde nao ha correcao unica segura;
                       isto seria ESCRITO no pacote do cliente
        achado_sem_correcao  achou o lugar e a sugestao nao corrige (nem a
                       esperada, nem alternativa)
        achado         achou e corrigiu de forma aceitavel
        perdido        nenhum apontamento naquele lugar
    """
    no_lugar = [
        a for a in apontamentos
        if _esp(a.get("arquivo")) == _esp(caso["arquivo"])
        and _acha(caso["trecho_original"], a.get("trecho_original"))
    ]
    if not no_lugar:
        return {"id": caso["id"], "familia": caso["familia"],
                "veredito": "perdido", "apontamentos": []}

    ids = [a.get("id") for a in no_lugar]

    for a in no_lugar:
        sug = _esp(a.get("sugestao"))
        for r in caso.get("rejeitadas") or []:
            # Caixa-sensivel: `_esp` preserva acento e maiuscula, e e isso que
            # distingue "gripe aviária" de "Gripe Aviária".
            if _esp(r) and _esp(r) in sug:
                return {"id": caso["id"], "familia": caso["familia"],
                        "veredito": "regressao", "apontamentos": ids,
                        "detalhe": f"apontamento {a.get('id')} propoe '{r}'"}

    for a in no_lugar:
        if a.get("objetivo") and not caso.get("correcao_unica_segura"):
            return {"id": caso["id"], "familia": caso["familia"],
                    "veredito": "objetivo_indevido", "apontamentos": ids,
                    "detalhe": (f"apontamento {a.get('id')} nasceu objetivo=true "
                                f"num caso sem correcao unica segura")}

    for a in no_lugar:
        if _corrige(caso, a.get("sugestao")):
            return {"id": caso["id"], "familia": caso["familia"],
                    "veredito": "achado", "apontamentos": ids}

    return {"id": caso["id"], "familia": caso["familia"],
            "veredito": "achado_sem_correcao", "apontamentos": ids,
            "detalhe": f"sugestao: {_esp(no_lugar[0].get('sugestao'))[:90]!r}"}


def _e_sobre(texto_negativo: str, ap: dict) -> bool:
    """
    O apontamento e SOBRE este texto, ou apenas o contem no contexto?

    A distincao nasceu de quatro falsos alarmes na primeira execucao contra a
    revisao #53, e todos vinham da mesma confusao. O apontamento CN-01 traz o
    paragrafo `"...o risco de liquidez observada na Usina Delta..."`; procurar
    `"Usina Delta"` por substring acusava o caso negativo do nome proprio —
    sobre um apontamento perfeitamente legitimo, que nem toca no nome.

    Duas formas de ser "sobre", e nenhuma delas basta sozinha:

    1. o trecho apontado **e** aquele texto (tolerancia de 30% para pontuacao
       em volta). Cobre o apontamento de vocabulario do ORT-2, que vem com
       `sugestao` vazia e nao tem como ser testado pela reescrita;
    2. o texto aparece no trecho **e a sugestao o altera**. Se ele sobrevive
       intacto na reescrita, o apontamento nao e sobre ele — e a prova mais
       forte que existe aqui, porque olha o que o sistema QUER mudar.
    """
    trecho, sug = _esp(ap.get("trecho_original")), _esp(ap.get("sugestao"))
    alvo = _esp(texto_negativo)
    if not alvo or not trecho:
        return False

    a, t = alvo.lower(), trecho.lower()
    if a == t:
        return True
    if a in t and len(t) <= len(a) * 1.3:
        return True
    if t in a and len(a) <= len(t) * 1.3:
        return True

    # Contido num trecho maior: so conta se a reescrita mexer nele.
    if a in t and sug and alvo not in sug:
        return True
    return False


def avaliar_negativo(neg: dict, apontamentos: list[dict]) -> dict:
    """Algum apontamento caiu sobre este texto que NAO deveria ser apontado?"""
    sobre = [a for a in apontamentos if _e_sobre(neg["texto"], a)]
    esperada = neg.get("regressao_conhecida")
    if sobre and esperada:
        veredito = "falso_positivo_conhecido"
    elif sobre:
        veredito = "falso_positivo_novo"
    elif esperada:
        veredito = "conhecido_resolvido"
    else:
        veredito = "limpo"
    return {"id": neg["id"], "tipo": neg["tipo"], "veredito": veredito,
            "apontamentos": [a.get("id") for a in sobre]}


def avaliar(gab: dict, apontamentos: list[dict]) -> dict:
    casos = [avaliar_caso(c, apontamentos) for c in gab["casos"]]
    negativos = [avaliar_negativo(n, apontamentos) for n in gab.get("negativos") or []]

    # Recall conta so o que esta no escopo declarado do sistema. CONC-01
    # (imprecisao conceitual) fica fora: cobra-lo seria medir o sistema por uma
    # promessa que ele nunca fez, e o numero passaria a ter um teto artificial.
    no_escopo = [
        r for r, c in zip(casos, gab["casos"])
        if not c.get("fora_do_escopo_declarado")
    ]
    achados = [r for r in no_escopo if r["veredito"] == "achado"]

    por_familia: dict[str, dict] = {}
    for r in no_escopo:
        d = por_familia.setdefault(r["familia"], {"total": 0, "achados": 0})
        d["total"] += 1
        d["achados"] += 1 if r["veredito"] == "achado" else 0

    return {
        "casos": casos,
        "negativos": negativos,
        "total_no_escopo": len(no_escopo),
        "achados": len(achados),
        "recall": (len(achados) / len(no_escopo)) if no_escopo else None,
        "regressoes": [r for r in casos if r["veredito"] == "regressao"],
        "objetivo_indevido": [r for r in casos if r["veredito"] == "objetivo_indevido"],
        "achado_sem_correcao": [r for r in casos
                                if r["veredito"] == "achado_sem_correcao"],
        "perdidos": [r for r in no_escopo if r["veredito"] == "perdido"],
        "fora_do_escopo": [r for r, c in zip(casos, gab["casos"])
                           if c.get("fora_do_escopo_declarado")],
        "falsos_positivos_novos": [n for n in negativos
                                   if n["veredito"] == "falso_positivo_novo"],
        "falsos_positivos_conhecidos": [n for n in negativos
                                        if n["veredito"] == "falso_positivo_conhecido"],
        "conhecidos_resolvidos": [n for n in negativos
                                  if n["veredito"] == "conhecido_resolvido"],
        "por_familia": por_familia,
    }


# ---------------------------------------------------------------------------
# Leitura do banco
# ---------------------------------------------------------------------------
def apontamentos_da_revisao(revisao_id: int) -> tuple[list[dict], str]:
    from sqlalchemy import select                       # noqa: PLC0415

    from app.db.database import SessionLocal            # noqa: PLC0415
    from app.db.models import Apontamento, RevisaoSCORM  # noqa: PLC0415

    with SessionLocal() as db:
        rev = db.get(RevisaoSCORM, revisao_id)
        if rev is None:
            raise SystemExit(f"Revisao {revisao_id} nao existe neste banco.")
        aps = [
            {
                "id": a.id,
                "arquivo": a.arquivo or "",
                "trecho_original": a.trecho_original or "",
                "sugestao": a.sugestao or "",
                "categoria": getattr(a.categoria, "value", a.categoria),
                "objetivo": bool(a.objetivo),
            }
            for a in db.scalars(
                select(Apontamento).where(Apontamento.revisao_id == revisao_id)
            )
        ]
        rotulo = f"#{rev.id} {rev.nome_arquivo_original} ({rev.ia_provedor}/{rev.ia_modelo})"
    return aps, rotulo


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _imprimir(rotulo: str, res: dict) -> None:
    print("=" * 74)
    print(f"REGRESSAO LINGUISTICA — {rotulo}")
    print("=" * 74)
    r = res["recall"]
    print(f"\n  casos no escopo ........ {res['total_no_escopo']}")
    print(f"  achados e corrigidos ... {res['achados']}"
          + (f"  ({100 * r:.1f}%)" if r is not None else ""))

    print("\n  por familia:")
    for fam in sorted(res["por_familia"]):
        d = res["por_familia"][fam]
        print(f"    {fam:24} {d['achados']}/{d['total']}")

    for chave, titulo, explicacao in (
        ("regressoes", "REGRESSAO — propos uma reescrita da lista de rejeitadas",
         "Pior que nao achar: vem com aparencia de conserto."),
        ("objetivo_indevido", "OBJETIVO INDEVIDO",
         "Seria ESCRITO no pacote do cliente sem aprovacao item a item."),
        ("achado_sem_correcao", "achou o lugar, a correcao nao serve",
         "O diagnostico existe; a reescrita nao resolve nem esta nas alternativas."),
        ("perdidos", "nao achados", "Sao a lista de trabalho."),
    ):
        itens = res[chave]
        if not itens:
            continue
        print(f"\n  --- {len(itens)} {titulo} ---")
        for i in itens:
            extra = f" — {i['detalhe']}" if i.get("detalhe") else ""
            print(f"    {i['id']:9} [{i['familia']}]{extra}")
        print(f"    ({explicacao})")

    if res["fora_do_escopo"]:
        print(f"\n  fora do escopo declarado (nao entram no recall): "
              f"{', '.join(i['id'] for i in res['fora_do_escopo'])}")

    print("\n  --- casos negativos (o que NAO pode ser apontado) ---")
    if res["falsos_positivos_novos"]:
        print(f"    {len(res['falsos_positivos_novos'])} FALSO POSITIVO NOVO:")
        for n in res["falsos_positivos_novos"]:
            print(f"      {n['id']} [{n['tipo']}] apontamentos {n['apontamentos']}")
    else:
        print("    nenhum falso positivo novo")
    if res["falsos_positivos_conhecidos"]:
        print(f"    {len(res['falsos_positivos_conhecidos'])} falso(s) positivo(s) "
              f"JA declarado(s) no gabarito: "
              f"{', '.join(n['id'] for n in res['falsos_positivos_conhecidos'])}")
    if res["conhecidos_resolvidos"]:
        print(f"    {len(res['conhecidos_resolvidos'])} regressao(oes) conhecida(s) "
              f"RESOLVIDA(S): {', '.join(n['id'] for n in res['conhecidos_resolvidos'])}")
        print("      -> atualize o gabarito: declaracao que envelheceu vira ruido.")
    print("=" * 74)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.regressao_linguistica",
        description="Compara apontamentos de uma revisao com o gabarito de regressao.",
    )
    p.add_argument("--revisao", type=int, action="append", required=True,
                   help="id da revisao (pode repetir para comparar varias)")
    p.add_argument("--gabarito", default=GABARITO)
    p.add_argument("--json", action="store_true", help="saida legivel por maquina")
    args = p.parse_args(argv)

    gab = carregar(args.gabarito)
    problemas = validar(gab)
    if problemas:
        print("GABARITO INVALIDO — nada foi comparado:", file=sys.stderr)
        for x in problemas:
            print(f"  - {x}", file=sys.stderr)
        return 1

    saida = {}
    for rid in args.revisao:
        aps, rotulo = apontamentos_da_revisao(rid)
        res = avaliar(gab, aps)
        saida[rid] = res
        if not args.json:
            _imprimir(rotulo, res)

    if args.json:
        print(json.dumps(saida, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
