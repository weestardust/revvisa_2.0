"""
scripts/testar_politica_aplicacao.py
====================================

Verifica a politica que decide o que pode ser ESCRITO no arquivo do cliente
(`app/services/politica_aplicacao.py`), a custo zero: sem IA, sem banco, sem rede.

    python -m scripts.testar_politica_aplicacao

Por que este arquivo tem tantos casos negativos
-----------------------------------------------
Porque o defeito que ele veio fechar era um caso negativo que ninguem tinha
escrito. Medido no banco de producao em 2026-08-14, com 2.230 apontamentos:

    1.332 de categoria EDITORIAL (Clareza, Tom, Fluidez, Coerencia,
             Repeticao, Sintaxe, Qualidade Instrucional)
       65  vieram com `objetivo=true` marcado pela IA
       52  passavam TODAS as barreiras e seriam gravados no pacote

Entre os 52: uma frase inteira traduzida do ingles e trocas de genero de sigla.
`CATEGORIAS_OBJETIVAS` existia desde a v1.1 e **nunca era consultada na decisao
de aplicar** — servia so para escolher a aba da tela.

A regra que este teste protege: **um campo preenchido pelo modelo nao pode ser a
unica autorizacao para escrever no arquivo de outra pessoa.** Por isso a maior
parte das verificacoes abaixo planta `objetivo=true` de proposito e exige que a
politica recuse assim mesmo.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.models import (                       # noqa: E402
    CATEGORIAS_OBJETIVAS,
    Apontamento,
    CategoriaApontamento,
    EscopoApontamento,
    SeveridadeApontamento,
)
from app.services import politica_aplicacao as pol  # noqa: E402

VERDE = "  [ok]"
VERMELHO = "  [FALHA]"
_total = 0
_falhas: list[str] = []

ANCORA = '{"t":"span","ini":10,"fim":25,"cod":"texto"}'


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


def ap(categoria: str, *, objetivo=True, escopo="Texto", tipo="html",
       ancora=ANCORA, sugestao="texto corrigido", justificativa="porque sim",
       regra_origem="", data_edicao=None) -> Apontamento:
    """Apontamento em memoria, sem banco — a politica e funcao pura."""
    a = Apontamento()
    a.categoria = CategoriaApontamento(categoria)
    a.severidade = SeveridadeApontamento("Media")
    a.escopo = EscopoApontamento(escopo)
    a.objetivo = objetivo
    a.tipo_elemento = tipo
    a.ancora = ancora
    a.sugestao = sugestao
    a.trecho_original = "texto original"
    a.justificativa = justificativa
    a.regra_origem = regra_origem
    a.data_edicao = data_edicao
    return a


# --------------------------------------------------------------------------
# 1. O FURO: categoria editorial com objetivo=true plantado
# --------------------------------------------------------------------------
bloco("1. Editorial com objetivo=true NAO pode ser aplicado")

EDITORIAIS = [c.value for c in CategoriaApontamento if c not in CATEGORIAS_OBJETIVAS]
checar("ha categorias editoriais para testar", len(EDITORIAIS) >= 5,
       f"{EDITORIAIS}")

for categoria in EDITORIAIS:
    a = ap(categoria, objetivo=True)          # <- a IA mentindo o campo
    d = pol.avaliar(a)
    checar(f"'{categoria}' com objetivo=true e recusado",
           d.nivel == pol.APENAS_SUGESTAO and not a.auto_aplicavel,
           f"nivel={d.nivel}")

# O motivo precisa explicar, nao so negar: o revisor tem de saber o que fazer.
d = pol.avaliar(ap("Clareza", objetivo=True))
checar("...e o motivo diz que e editorial e como proceder",
       "editorial" in (d.motivo or "").lower() and "edite" in (d.motivo or "").lower(),
       d.motivo)

# Os dois casos reais que estavam no banco.
traducao = ap("Qualidade Instrucional", objetivo=True,
              sugestao="Aqui estao alguns links e documentos uteis:")
checar("caso real do banco: frase inteira traduzida do ingles nao vai ao pacote",
       not traducao.auto_aplicavel)
genero = ap("Coerencia", objetivo=True, sugestao="a PDD acompanha o ativo")
checar("caso real do banco: troca de genero de sigla nao vai ao pacote",
       not genero.auto_aplicavel)


# --------------------------------------------------------------------------
# 2. Barreiras absolutas
# --------------------------------------------------------------------------
bloco("2. Barreiras absolutas (nem com objetivo=true, nem com edicao humana)")

from datetime import datetime, timezone   # noqa: E402

AGORA = datetime.now(timezone.utc)

for nome, apontamento in (
    ("escopo visual", ap("Ortografia", escopo="Visual")),
    ("JavaScript de logica", ap("Ortografia", tipo="js:codigo")),
    ("chave de objeto JS", ap("Ortografia", tipo="js:chave")),
    ("sem ancora", ap("Ortografia", ancora=None)),
    ("sem sugestao", ap("Ortografia", sugestao="")),
    ("sugestao so com espacos", ap("Ortografia", sugestao="   ")),
):
    d = pol.avaliar(apontamento)
    checar(f"{nome}: recusado", d.nivel == pol.APENAS_SUGESTAO, f"nivel={d.nivel}")
    checar(f"{nome}: com motivo explicado", bool(d.motivo))

# A edicao humana nao dissolve barreira de LUGAR — ela resolve a duvida sobre
# a REDACAO, que e outra coisa.
for nome, apontamento in (
    ("visual", ap("Clareza", objetivo=False, escopo="Visual", data_edicao=AGORA)),
    ("js:chave", ap("Clareza", objetivo=False, tipo="js:chave", data_edicao=AGORA)),
    ("sem ancora", ap("Clareza", objetivo=False, ancora=None, data_edicao=AGORA)),
):
    checar(f"edicao humana NAO libera {nome}",
           not pol.avaliar(apontamento).pode_ser_aplicado)


# --------------------------------------------------------------------------
# 3. Os niveis: massa, individual, apenas sugestao
# --------------------------------------------------------------------------
bloco("3. Tres niveis, e o que cai em cada um")

ort1 = ap("Ortografia", justificativa="o Acordo Ortografico aboliu o trema")
d = pol.avaliar(ort1)
checar("regra deterministica do Acordo (ORT-1) permite aprovacao em massa",
       d.nivel == pol.EM_MASSA and d.origem == pol.ORIGEM_ORT1, f"{d.nivel}/{d.origem}")

cliente = ap("Regra do Cliente", regra_origem="Empregado")
checar("regra do cliente COM substituto explicito permite massa",
       pol.avaliar(cliente).nivel == pol.EM_MASSA)
sem_termo = ap("Regra do Cliente", regra_origem="")
checar("...e SEM o termo cadastrado cai para aprovacao individual",
       pol.avaliar(sem_termo).nivel == pol.INDIVIDUAL,
       "sem `regra_origem` nao ha substituicao definida pelo cliente")

for categoria in ("Ortografia", "Gramatica", "Pontuacao", "Terminologia"):
    d = pol.avaliar(ap(categoria))
    checar(f"'{categoria}' vinda da IA exige aprovacao INDIVIDUAL",
           d.nivel == pol.INDIVIDUAL, f"nivel={d.nivel}")

d = pol.avaliar(ap("Gramatica", objetivo=False))
checar("objetivo=false continua bloqueando, mesmo em categoria objetiva",
       d.nivel == pol.APENAS_SUGESTAO)

d = pol.avaliar(ap("Clareza", objetivo=False, data_edicao=AGORA))
checar("edicao humana com ancora valida pode ser aplicada",
       d.nivel == pol.INDIVIDUAL and d.origem == pol.ORIGEM_EDICAO_HUMANA,
       f"{d.nivel}/{d.origem}")
checar("...mas nunca em massa (uma pessoa escreveu cada uma)",
       not pol.avaliar(ap("Clareza", objetivo=False, data_edicao=AGORA)).permite_massa)


# --------------------------------------------------------------------------
# 4. Origem
# --------------------------------------------------------------------------
bloco("4. Deteccao de origem, e o lado para o qual ela erra")

casos = (
    ("[Vocabulario] 'config' nao consta no dicionario", pol.ORIGEM_VOCABULARIO),
    ("[Integridade] Referencia para 'a.mp4'", pol.ORIGEM_INTEGRIDADE),
    ("[Marca] cor fora da paleta", pol.ORIGEM_MARCA),
    ("o Acordo Ortografico aboliu o trema", pol.ORIGEM_ORT1),
    ("O sujeito e singular, portanto o verbo", pol.ORIGEM_IA),
    ("", pol.ORIGEM_IA),
)
for justificativa, esperada in casos:
    a = ap("Ortografia", justificativa=justificativa)
    checar(f"origem de {justificativa[:34]!r} -> {esperada}",
           pol.detectar_origem(a) == esperada, pol.detectar_origem(a))

# O ORT-2 aponta sem propor substituto: nao ha o que gravar.
vocab = ap("Ortografia", justificativa="[Vocabulario] 'missao-card' nao consta",
           sugestao="")
checar("vocabulario (ORT-2) e apenas sugestao — ele nao propoe substituto",
       pol.avaliar(vocab).nivel == pol.APENAS_SUGESTAO)

# Justificativa desconhecida cai em IA, que e o tratamento mais restritivo
# entre as origens automaticas — a deteccao erra para o lado seguro.
desconhecida = ap("Ortografia", justificativa="???")
checar("origem nao reconhecida cai em IA (individual), nunca em massa",
       pol.avaliar(desconhecida).nivel == pol.INDIVIDUAL)

# E o ORT-1 sem citar a regra deixa de ser tratado como deterministico.
sem_citacao = ap("Ortografia", justificativa="grafia incorreta")
checar("ortografia que NAO cita a regra do Acordo nao ganha massa",
       pol.avaliar(sem_citacao).nivel == pol.INDIVIDUAL,
       "citar a regra E o criterio: correcao deterministica que nao explica "
       "qual regra aplicou nao deve ser tratada como deterministica")


# --------------------------------------------------------------------------
# 5. Portadores
# --------------------------------------------------------------------------
bloco("5. Portadores: onde o texto mora")

for portador in sorted(pol.PORTADORES_CONHECIDOS):
    d = pol.avaliar(ap("Ortografia", tipo=portador))
    checar(f"portador conhecido '{portador}' pode ser aplicado",
           d.pode_ser_aplicado, f"nivel={d.nivel}")

d = pol.avaliar(ap("Ortografia", tipo="formato-novo-2027"))
checar("portador DESCONHECIDO cai para individual, nao para massa nem bloqueio",
       d.nivel == pol.INDIVIDUAL and "nao catalogado" in (d.motivo or ""),
       f"{d.nivel}: {d.motivo}")

d = pol.avaliar(ap("Ortografia", justificativa="o Acordo aboliu o trema",
                   tipo="formato-novo-2027"))
checar("...e nem o ORT-1 ganha massa em portador desconhecido",
       d.nivel == pol.INDIVIDUAL,
       "a regra pode ser certa e o lugar de escrever, nao")


# --------------------------------------------------------------------------
# 6. Coerencia com o modelo, e validacoes posteriores
# --------------------------------------------------------------------------
bloco("6. As duas propriedades do modelo nunca discordam")

amostra = [
    ap("Ortografia"), ap("Clareza"), ap("Ortografia", escopo="Visual"),
    ap("Gramatica", objetivo=False), ap("Ortografia", ancora=None),
    ap("Regra do Cliente", regra_origem="X"),
    ap("Clareza", objetivo=False, data_edicao=AGORA),
]
for a in amostra:
    d = pol.avaliar(a)
    checar(f"[{a.categoria.value}] auto_aplicavel concorda com o nivel",
           a.auto_aplicavel == d.pode_ser_aplicado)
    checar(f"[{a.categoria.value}] motivo existe exatamente quando NAO aplicavel",
           (a.motivo_nao_aplicavel is None) == d.pode_ser_aplicado,
           f"motivo={a.motivo_nao_aplicavel!r} nivel={d.nivel}")

for a in amostra:
    d = pol.avaliar(a)
    if d.pode_ser_aplicado:
        checar(f"[{a.categoria.value}] aplicavel declara validacoes posteriores",
               "ancora_confere" in d.validacoes_posteriores
               and "pacote_valido" in d.validacoes_posteriores,
               str(d.validacoes_posteriores))

checar("permite_aprovacao_em_massa existe no modelo",
       hasattr(Apontamento, "permite_aprovacao_em_massa"))
checar("massa implica poder ser aplicado (nunca o contrario)",
       all((not pol.avaliar(a).permite_massa) or pol.avaliar(a).pode_ser_aplicado
           for a in amostra))


# --------------------------------------------------------------------------
# 7. A matriz documentada
# --------------------------------------------------------------------------
bloco("7. A matriz pode ser lida sem ler codigo")

matriz = pol.resumir_matriz()
checar("a matriz tem linhas", len(matriz) >= 10, f"{len(matriz)}")
for linha in matriz:
    for campo in ("origem", "categoria", "nivel", "nota"):
        if campo not in linha:
            checar(f"linha da matriz sem '{campo}'", False, str(linha))
            break
niveis_na_matriz = {linha["nivel"] for linha in matriz}
checar("a matriz cobre os tres niveis",
       niveis_na_matriz == {pol.APENAS_SUGESTAO, pol.INDIVIDUAL, pol.EM_MASSA},
       str(niveis_na_matriz))
checar("a matriz declara que editorial nunca e automatica",
       any("NUNCA automatica" in linha["nota"] for linha in matriz))



# --------------------------------------------------------------------------
# P0.6 — achado de UMA passada nao ganha a confianca de um confirmado
# --------------------------------------------------------------------------
bloco("P0.6. Divergente entre as passadas nao vai em massa")
# A revisao de texto e dupla desde 2026-08-28 e a uniao devolve UMA lista. Sem
# esta regra, o achado que a segunda passada NAO confirmou chega a triagem com
# o mesmo peso do confirmado pelas duas — e, sendo ORT-1 ou regra do cliente,
# vai para o arquivo do cliente a partir de um clique em lote.
#
# "Ganhar confianca equivalente" nao e metafora aqui: e a diferenca entre ir e
# nao ir para o arquivo de outra pessoa sem ninguem ter olhado aquele item.

CASOS_EM_MASSA = (
    ("ORT-1", dict(categoria="Ortografia",
                   justificativa="grafia abolida pelo Acordo Ortografico")),
    ("regra do cliente", dict(categoria="Regra do Cliente",
                              regra_origem="cliente")),
)

for rotulo, kw in CASOS_EM_MASSA:
    categoria = kw.pop("categoria")

    confirmado = ap(categoria, **kw)
    confirmado.passadas_que_acharam = 2
    divergente = ap(categoria, **kw)
    divergente.passadas_que_acharam = 1
    sem_marca = ap(categoria, **kw)
    sem_marca.passadas_que_acharam = None

    checar(f"{rotulo} confirmado pelas DUAS passadas continua indo em massa",
           pol.avaliar(confirmado).nivel == pol.EM_MASSA,
           pol.avaliar(confirmado).nivel)
    d = pol.avaliar(divergente)
    checar(f"{rotulo} que SO UMA passada achou cai para decisao individual",
           d.nivel == pol.INDIVIDUAL, d.nivel)
    checar(f"{rotulo} divergente CONTINUA aplicavel item a item — rebaixar "
           f"nao pode virar descartar",
           d.pode_ser_aplicado is True)
    checar(f"{rotulo} divergente: o motivo diz que a outra passada nao "
           f"confirmou", "passada" in (d.motivo or "").lower(), str(d.motivo))
    checar(f"{rotulo} SEM marca (uma passada so, ou revisao antiga) NAO e "
           f"rebaixado — tratar ausencia como divergencia rebaixaria todo o "
           f"banco anterior a revisao dupla",
           pol.avaliar(sem_marca).nivel == pol.EM_MASSA,
           pol.avaliar(sem_marca).nivel)

# A concordancia nao PROMOVE nada.
editorial = ap("Clareza", objetivo=True)
editorial.passadas_que_acharam = 2
checar("concordancia entre passadas NAO promove: editorial confirmado pelas "
       "duas continua sendo apenas sugestao — duas leituras do mesmo modelo "
       "concordando nao viram julgamento humano",
       pol.avaliar(editorial).nivel == pol.APENAS_SUGESTAO,
       pol.avaliar(editorial).nivel)

# E as barreiras absolutas nao sao afetadas pelo rebaixamento.
visual = ap("Ortografia", escopo="Visual")
visual.passadas_que_acharam = 2
checar("visual confirmado pelas duas passadas continua sem ir ao arquivo",
       pol.avaliar(visual).nivel == pol.APENAS_SUGESTAO,
       pol.avaliar(visual).nivel)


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
