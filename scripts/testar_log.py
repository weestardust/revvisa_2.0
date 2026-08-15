"""
scripts/testar_log.py
=====================

Verifica o log estruturado e a redacao de segredo (`app/core/log.py`), a custo
zero: sem IA, sem banco, sem rede.

    python -m scripts.testar_log

O que ele trava, e por que
--------------------------
1. **Segredo nao pode chegar ao log**, e a verificacao planta chave de verdade
   (formato real de Anthropic, OpenAI, Google e JWT) exigindo `[REDIGIDO]`. A
   redacao acontece sobre a mensagem JA FORMATADA — se olhasse so o molde, um
   `logger.info("chave: %s", chave)` passaria intacto, porque o segredo esta no
   argumento.

2. **O NOME da variavel sobrevive.** `ANTHROPIC_API_KEY=[REDIGIDO]` e util;
   `[REDIGIDO]` sozinho e enigma. Quem le o log precisa saber qual credencial
   apareceu para rotacionar a certa.

3. **Correlacao por revisao**, que e o que responde "o que aconteceu na #53?".
   E `contextvars`, nao global: o worker roda ate 6 chamadas de IA em paralelo,
   e uma global faria a linha de uma revisao sair com o id de outra — este teste
   exercita isso com duas threads.

4. **Log nunca derruba a aplicacao.** Mensagem gigante, objeto que explode ao
   virar string, argumento a mais: nada disso pode levantar. E a mesma regra do
   `progresso.py`.

5. **A varredura dos 149 pontos de log** procurando conteudo de cliente. Foi ela
   que achou `ancoragem.py:164` imprimindo 80 caracteres do material do cliente
   (`"Ancora ilegivel descartada: %.80s"`). O filtro NAO cobre esse caso — nao
   ha como distinguir texto de cliente de mensagem legitima sem ler o sentido —,
   entao a trava e uma lista fechada de pontos conhecidos: um ponto novo com o
   mesmo padrao fica vermelho e obriga a decidir.
"""

import io
import logging
import os
import re
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core import log as mod                      # noqa: E402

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


def capturar(func) -> str:
    """Roda `func` com um handler proprio e devolve o que foi impresso."""
    fluxo = io.StringIO()
    handler = logging.StreamHandler(fluxo)
    handler.setFormatter(mod.FormatadorEstruturado())
    handler.addFilter(mod.FiltroDeSegredo())
    lg = logging.getLogger("teste.log")
    lg.handlers = [handler]
    lg.propagate = False
    lg.setLevel(logging.DEBUG)
    func(lg)
    handler.flush()
    return fluxo.getvalue()


# --------------------------------------------------------------------------
# 1. Segredo redigido — plantado no molde E no argumento
# --------------------------------------------------------------------------
bloco("1. Nenhum segredo chega ao log")

SEGREDOS = {
    "Anthropic": "sk-ant-api03-Rc3COFuUb8N75kJu2mcUx3Rr4r5GKbLtxNkJmM9S",
    "OpenAI": "sk-proj-AbCdEf1234567890GhIjKlMnOpQrStUv",
    "Google (AIza)": "AIzaSyD-1234567890abcdefghijklmnopqrs",
    "Google (AQ.)": "AQ.Ab8RN6Iz5N5K2bX8DCLodcBt04EHdqIHo_Z17yW62stm",
    "JWT": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.assinatura_secreta_aqui",
}

for nome, segredo in SEGREDOS.items():
    saida = capturar(lambda lg, s=segredo: lg.warning("vazou: %s", s))
    checar(f"{nome}: redigido quando vem no ARGUMENTO",
           segredo not in saida and "[REDIGIDO]" in saida, saida.strip()[:90])
    saida = capturar(lambda lg, s=segredo: lg.warning(f"vazou: {s}"))
    checar(f"{nome}: redigido quando vem no MOLDE",
           segredo not in saida and "[REDIGIDO]" in saida, saida.strip()[:90])

saida = capturar(lambda lg: lg.info(
    "ANTHROPIC_API_KEY=sk-ant-api03-XYZ123456789 SECRET_KEY=abcdef123456"))
checar("o NOME da variavel sobrevive a redacao (para saber o que rotacionar)",
       "ANTHROPIC_API_KEY=" in saida and "SECRET_KEY=" in saida
       and "sk-ant-api03-XYZ" not in saida and "abcdef123456" not in saida,
       saida.strip()[:120])

saida = capturar(lambda lg: lg.info("senha=trocar123 depois"))
checar("`senha=` tambem e coberto, e nao so chave de API",
       "trocar123" not in saida)

saida = capturar(lambda lg: lg.info("revisao 53 concluida com 34 apontamentos"))
checar("mensagem sem segredo passa intacta",
       "revisao 53 concluida com 34 apontamentos" in saida)


# --------------------------------------------------------------------------
# 2. Correlacao
# --------------------------------------------------------------------------
bloco("2. Correlacao por revisao, etapa e requisicao")

mod.definir_revisao(53)
mod.definir_etapa("ia")
saida = capturar(lambda lg: lg.info("lote 3 de 5"))
checar("a linha carrega `revisao=`", "revisao=53" in saida, saida.strip())
checar("...e `etapa=`", "etapa=ia" in saida)

mod.definir_revisao(None)
mod.definir_etapa(None)
saida = capturar(lambda lg: lg.info("sem contexto"))
checar("sem contexto, o campo NAO aparece vazio (nao polui a linha)",
       "revisao=" not in saida and "etapa=" not in saida, saida.strip())

ident = mod.nova_requisicao()
checar("`nova_requisicao` devolve id curto e estavel",
       len(ident) == 12 and mod.contexto_atual()["req"] == ident)
mod.definir_requisicao(None)

# O caso que uma variavel global erraria: duas revisoes ao mesmo tempo.
vistos: dict[str, str] = {}


def _thread(revisao_id: str) -> None:
    mod.definir_revisao(revisao_id)
    mod.definir_etapa("ia")
    vistos[revisao_id] = mod.contexto_atual()["revisao"]


t1 = threading.Thread(target=_thread, args=("101",))
t2 = threading.Thread(target=_thread, args=("202",))
t1.start(); t2.start(); t1.join(); t2.join()
checar("duas threads nao misturam o id da revisao "
       "(o worker roda 6 chamadas de IA em paralelo)",
       vistos == {"101": "101", "202": "202"}, str(vistos))
checar("...e o contexto da thread principal nao foi contaminado",
       mod.contexto_atual()["revisao"] == "", mod.contexto_atual()["revisao"])


# --------------------------------------------------------------------------
# 3. Log nunca derruba a aplicacao
# --------------------------------------------------------------------------
bloco("3. O log nao pode derrubar uma revisao")


class Explosivo:
    def __str__(self):
        raise RuntimeError("nao sou imprimivel")


for descricao, chamada in (
    ("mensagem gigante e truncada",
     lambda lg: lg.info("x" * (mod.MAX_CHARS_MENSAGEM + 5000))),
    ("objeto que explode ao virar texto nao levanta",
     lambda lg: lg.info("valor: %s", Explosivo())),
    ("argumento a mais nao levanta", lambda lg: lg.info("so um %s", "a", "b")),
    ("argumento de menos nao levanta", lambda lg: lg.info("dois %s %s", "a")),
):
    try:
        saida = capturar(chamada)
        checar(descricao, True)
    except Exception as e:                       # noqa: BLE001
        checar(descricao, False, f"{type(e).__name__}: {e}")

saida = capturar(lambda lg: lg.info("y" * (mod.MAX_CHARS_MENSAGEM + 5000)))
checar("...e a mensagem truncada declara quantos caracteres sairam",
       "chars]" in saida and len(saida) < mod.MAX_CHARS_MENSAGEM + 400,
       f"{len(saida)} chars")

checar("`redigir` nunca levanta, nem com entrada estranha",
       isinstance(mod.redigir("\x00\xff" * 100), str))


# --------------------------------------------------------------------------
# 4. Formato
# --------------------------------------------------------------------------
bloco("4. Formato da linha")

saida = capturar(lambda lg: lg.warning("mensagem de teste"))
checar("tem carimbo de tempo ISO com Z",
       re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z ", saida) is not None,
       saida.strip()[:40])
checar("tem nivel e logger", "nivel=WARNING" in saida and "logger=teste.log" in saida)
checar("a mensagem vem entre aspas, no fim",
       'msg="mensagem de teste"' in saida)

saida = capturar(lambda lg: lg.info("linha 1\nlinha 2"))
checar("quebra de linha na mensagem nao quebra a linha do log",
       saida.count("\n") == 1, repr(saida))

saida = capturar(lambda lg: lg.info('com "aspas" dentro'))
checar("aspas na mensagem nao quebram o campo msg",
       saida.count('msg="') == 1, saida.strip())


def _com_excecao(lg):
    try:
        raise ValueError("causa raiz")
    except ValueError:
        lg.exception("falhou")


saida = capturar(_com_excecao)
checar("`logger.exception` preserva o traceback (e o que diagnostica falha)",
       "ValueError: causa raiz" in saida and "Traceback" in saida)


# --------------------------------------------------------------------------
# 5. Idempotencia da configuracao
# --------------------------------------------------------------------------
bloco("5. Configurar duas vezes nao duplica a saida")

raiz = logging.getLogger()
handlers_antes = list(raiz.handlers)
mod.configurar()
n1 = len(raiz.handlers)
mod.configurar()
n2 = len(raiz.handlers)
checar("chamar `configurar` duas vezes mantem UM handler",
       n1 == n2 == 1, f"{n1} depois {n2}")
checar("...e o handler e o nosso (com filtro de segredo)",
       any(isinstance(f, mod.FiltroDeSegredo) for f in raiz.handlers[0].filters))
raiz.handlers = handlers_antes


# --------------------------------------------------------------------------
# 6. A varredura dos pontos de log — o que o filtro NAO cobre
# --------------------------------------------------------------------------
bloco("6. Conteudo de cliente escrito de proposito na mensagem")

# Pontos conhecidos que imprimem trecho do material. Lista FECHADA: um ponto
# novo com o mesmo padrao fica vermelho e obriga a decidir se e aceitavel.
# VAZIA desde 2026-08-15, e a lista vazia e o resultado, nao a ausencia de
# verificacao: os dois pontos que existiam foram corrigidos na mesma rodada em
# que esta varredura os encontrou —
#
#   ancoragem.py:164   "Ancora ilegivel descartada: %.80s"      -> `%d chars`
#   tasks.py:2576      "trecho nao localizado em '%s' (%.80s)"  -> `%d chars`
#
# Os dois imprimiam 80 caracteres do material do cliente. O diagnostico nao
# piorou: a linha carrega `revisao=` desde a correlacao, e o texto inteiro esta
# no banco — log com conteudo era conveniencia, nao necessidade.
#
# Uma lista vazia so vale se a varredura provar que continua enxergando: e o que
# o autoteste logo abaixo faz, com um caso plantado.
CONHECIDOS: dict[str, int] = {}

# A varredura e por ARVORE SINTATICA, e nao por expressao regular, e a primeira
# tentativa mostrou por que: um regex procurando a palavra `texto` perto de `%s`
# acusou SEIS pontos, e cinco eram falsos — `len(texto)` em `guias.py`, e a
# palavra "texto" escrita dentro da propria mensagem em `renderizador.py` e em
# quatro lugares de `tasks.py` ("revisao de texto NAO pedida"). Lint que acusa
# o que nao e defeito ensina a desligar o lint.
#
# Aqui a pergunta e outra e e exata: algum ARGUMENTO da chamada de log e uma
# variavel que carrega material do cliente?
import ast   # noqa: E402

NOMES_DE_CONTEUDO = {"texto", "trecho", "conteudo", "sugestao", "trecho_original"}

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
suspeitos: dict[str, int] = {}
for pasta, _, arquivos in os.walk(os.path.join(RAIZ, "app")):
    for arq in arquivos:
        if not arq.endswith(".py"):
            continue
        caminho = os.path.join(pasta, arq)
        rel = os.path.relpath(caminho, RAIZ).replace("\\", "/")
        try:
            arvore = ast.parse(open(caminho, encoding="utf-8").read())
        except SyntaxError:                      # pragma: no cover
            continue
        for no in ast.walk(arvore):
            if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)):
                continue
            if not (isinstance(no.func.value, ast.Name)
                    and no.func.value.id == "logger"):
                continue
            # Argumentos DEPOIS da mensagem: sao eles que entram no `%s`.
            for arg in no.args[1:]:
                alvo = None
                if isinstance(arg, ast.Name):
                    alvo = arg.id
                elif isinstance(arg, ast.Attribute):
                    alvo = arg.attr
                if alvo in NOMES_DE_CONTEUDO:
                    suspeitos[rel] = suspeitos.get(rel, 0) + 1

checar("os pontos que imprimem texto do material sao os JA CONHECIDOS",
       suspeitos == CONHECIDOS,
       f"encontrados: {suspeitos} | esperados: {CONHECIDOS}")


def _varrer(codigo: str) -> int:
    """A mesma regra da varredura acima, sobre um fonte qualquer."""
    achados = 0
    for no in ast.walk(ast.parse(codigo)):
        if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)):
            continue
        if not (isinstance(no.func.value, ast.Name)
                and no.func.value.id == "logger"):
            continue
        for arg in no.args[1:]:
            alvo = arg.id if isinstance(arg, ast.Name) else (
                arg.attr if isinstance(arg, ast.Attribute) else None)
            if alvo in NOMES_DE_CONTEUDO:
                achados += 1
    return achados


# Autoteste: lista vazia so significa "nao ha" se a varredura provar que
# enxergaria. Lint que parou de reconhecer o defeito imprime verde, que e pior
# que nao existir — a licao esta registrada quatro vezes neste projeto.
checar("a varredura ACUSA texto do cliente passado como argumento",
       _varrer('logger.warning("trecho: %s", texto)') == 1)
checar("...e tambem quando vem como atributo (`ap.trecho_original`)",
       _varrer('logger.info("x %s", ap.trecho_original)') == 1)
checar("nao acusa a palavra 'texto' escrita DENTRO da mensagem "
       "(o falso positivo que o regex dava em 5 lugares)",
       _varrer('logger.info("revisao de texto nao pedida: %s", revisao.id)') == 0)
checar("nao acusa `len(texto)`, que e tamanho e nao conteudo",
       _varrer('logger.info("truncado de %d", len(texto))') == 0)
checar("nao acusa chamada que nao e de logger",
       _varrer('outro.info("x %s", texto)') == 0)

# E o proprio filtro nao promete o que nao cumpre.
saida = capturar(lambda lg: lg.info("trecho do curso: %s", "O aluno deve clicar"))
checar("o filtro NAO redige texto de cliente escrito de proposito "
       "(limite declarado, nao defeito)",
       "O aluno deve clicar" in saida)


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
