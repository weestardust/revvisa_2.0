"""
app/core/log.py
===============

Log estruturado, com correlacao por revisao e redacao de segredo.

Fatia 1 da Etapa 12 (observabilidade). O pedido era explicito na ordem:
**primeiro logs estruturados e correlacao, depois metricas, depois alertas** —
nao tudo numa alteracao unica. Este modulo e so a primeira.

O problema que ele resolve
--------------------------
Ate 2026-08-15 o log era `basicConfig` com
`"%(asctime)s [%(levelname)s] %(name)s: %(message)s"` em 149 pontos de chamada,
e vivia **so no terminal**: fechou a janela, acabou o historico da falha (OPS-3).
Duas consequencias praticas ja medidas neste projeto:

- em 2026-08-06 a causa de uma revisao falhada existia **num lugar so** — o
  `logger.exception` do worker —, e o terminal era justamente o lugar a que quem
  clicou nao tem acesso. Virou o OBS-1;
- perguntar *"o que aconteceu na revisao #53?"* exigia ler o log inteiro
  procurando a palavra "53" no meio do texto das mensagens.

O que muda, e o que NAO muda
----------------------------
As mensagens continuam as mesmas, byte a byte: 149 chamadas nao foram tocadas.
O que muda e o envelope — cada linha passa a carregar campos consultaveis:

    2026-08-15T12:00:00Z nivel=INFO logger=app.worker.tasks revisao=53 \\
        etapa=ia msg="Revisao 53: system prompt v1."

`revisao` e `etapa` saem de um contexto (`contextvars`), que atravessa funcao,
thread e tarefa Celery sem ninguem precisar passar parametro. E `contextvars`,
e nao variavel global, porque o worker roda com paralelismo 6 na analise visual
e uma global misturaria as revisoes.

A regra de ouro: log nao derruba revisao
----------------------------------------
Nenhuma funcao daqui levanta. Se a redacao falhar, o pior resultado aceitavel e
uma linha de log feia — nunca uma revisao interrompida. E a mesma regra do
`progresso.py`, que e feito de `except` pelo mesmo motivo.

O que NUNCA entra no log
------------------------
Chave, token, senha, `.env`, prompt integral, resposta integral do provedor e
texto integral do cliente. O `FiltroDeSegredo` cobre o primeiro grupo por padrao
de valor — `sk-ant-...`, `AIza...`, `sk-proj-...`, JWT — e trunca o resto.

O que ele NAO cobre, dito em voz alta: **texto de cliente escrito de proposito
na mensagem**. Um `logger.info("trecho: %s", trecho)` continua imprimindo o
trecho, porque nao ha como distinguir isso de uma mensagem legitima sem ler o
sentido. Para esse caso existe verificacao propria em `testar_log.py`, que varre
os pontos de log procurando o padrao — foi assim que apareceu o
`ancoragem.py:164`, que imprimia 80 caracteres do material do cliente.
"""

from __future__ import annotations

import contextvars
import logging
import os
import re
import subprocess
import uuid

# --- Contexto de correlacao ------------------------------------------------
# `contextvars` e nao global: o worker roda ate 6 chamadas de IA em paralelo, e
# uma global faria a linha de log de uma revisao sair com o id de outra.
_revisao: contextvars.ContextVar[str] = contextvars.ContextVar("revisao", default="")
_etapa: contextvars.ContextVar[str] = contextvars.ContextVar("etapa", default="")
_requisicao: contextvars.ContextVar[str] = contextvars.ContextVar(
    "requisicao", default=""
)

# Limite do que uma unica linha de log pode carregar. Mensagem gigante costuma
# ser conteudo vazando por engano — e um log que ninguem consegue ler nao e log.
MAX_CHARS_MENSAGEM = int(os.getenv("LOG_MAX_CHARS", "2000"))

# M19: identificacao da versao em execucao, carimbada em toda linha. Sem ela,
# "o log de ontem" e "o codigo de ontem" sao afirmacoes independentes — e num
# incidente a primeira pergunta e sempre "qual versao estava no ar?".
_RELEASE: str = ""


def _descobrir_release() -> str:
    """
    RELEASE_ID do ambiente (o deploy define), ou o commit curto do git.

    Fallback vazio, nunca excecao: maquina sem git (imagem enxuta) loga sem
    `release=`, e o M19 exige a variavel definida fora de dev — o campo
    ausente em producao e defeito de deploy, nao deste modulo.
    """
    bruto = os.getenv("RELEASE_ID", "").strip()
    if bruto:
        return bruto[:40]
    try:
        raiz = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        saida = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=3, cwd=raiz,
        )
        if saida.returncode == 0:
            return saida.stdout.strip()[:40]
    except Exception:  # pragma: no cover - sem git nao e erro
        pass
    return ""

# Padroes de SEGREDO por formato do valor, nao por nome da variavel. Nome erra
# nos dois sentidos: `senha_hash` nao e segredo (e hash) e `valor` pode ser.
_SEGREDOS = (
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}"),          # Anthropic
    re.compile(r"sk-proj-[A-Za-z0-9_\-]{10,}"),         # OpenAI
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),           # Google
    re.compile(r"\bAQ\.[A-Za-z0-9_\-]{20,}"),           # Google (formato novo)
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]+"),  # JWT
    # `CHAVE=valor` em qualquer forma: cobre o dia em que alguem loga o `.env`
    # inteiro. Mascara o VALOR, e nao a chave — quem le precisa saber QUAL
    # variavel apareceu para poder rotacionar a certa.
    re.compile(r"(?i)\b([A-Z_]*(?:KEY|TOKEN|SECRET|SENHA|PASSWORD)[A-Z_]*)\s*=\s*(\S+)"),
)


def definir_revisao(revisao_id: int | str | None) -> None:
    """Marca todas as linhas seguintes deste contexto com a revisao."""
    _revisao.set("" if revisao_id is None else str(revisao_id))


def definir_etapa(etapa: str | None) -> None:
    """Etapa do pipeline: extracao, filtros, ia, ortografia, persistencia..."""
    _etapa.set(etapa or "")


def nova_requisicao() -> str:
    """Gera e fixa um id curto para correlacionar uma chamada HTTP."""
    ident = uuid.uuid4().hex[:12]
    _requisicao.set(ident)
    return ident


def definir_requisicao(ident: str | None) -> None:
    _requisicao.set(ident or "")


def contexto_atual() -> dict[str, str]:
    """O que esta marcado agora — usado pelo formatador e pelos testes."""
    return {
        "revisao": _revisao.get(),
        "etapa": _etapa.get(),
        "req": _requisicao.get(),
    }


def redigir(texto: str) -> str:
    """
    Troca segredo por marcador, preservando o NOME da variavel.

    `ANTHROPIC_API_KEY=sk-ant-abc123` vira `ANTHROPIC_API_KEY=[REDIGIDO]`:
    quem le o log precisa saber qual credencial vazou para rotacionar a certa —
    esconder tambem o nome transformaria o alerta em enigma.
    """
    try:
        for padrao in _SEGREDOS:
            if padrao.groups == 2:
                texto = padrao.sub(r"\1=[REDIGIDO]", texto)
            else:
                texto = padrao.sub("[REDIGIDO]", texto)
    except Exception:      # pragma: no cover — log nunca derruba nada
        return "[falha ao redigir a mensagem]"
    return texto


class FiltroDeSegredo(logging.Filter):
    """
    Redige a mensagem JA FORMATADA, com os argumentos dentro.

    Formatar aqui (`record.getMessage()`) e depois zerar `args` e deliberado: se
    a redacao olhasse so `record.msg`, um `logger.info("chave: %s", chave)`
    passaria intacto — o segredo esta no argumento, nao no molde.

    O preco e conhecido e aceito: `record.args` deixa de existir para os
    handlers seguintes. O unico consumidor de `args` neste projeto e o coletor
    de lotes perdidos do experimento, que instala o proprio handler ANTES deste
    e por isso continua funcionando.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            mensagem = record.getMessage()
        except Exception:      # pragma: no cover
            return True
        limpa = redigir(mensagem)
        if len(limpa) > MAX_CHARS_MENSAGEM:
            limpa = limpa[:MAX_CHARS_MENSAGEM] + f"... [+{len(limpa) - MAX_CHARS_MENSAGEM} chars]"
        record.msg = limpa
        record.args = ()
        return True


class FormatadorEstruturado(logging.Formatter):
    """
    Uma linha por evento, com campos consultaveis e a mensagem entre aspas.

    Formato de texto e nao JSON puro, por uma razao pratica: hoje o destino do
    log e um terminal que uma pessoa le enquanto a revisao roda. JSON puro
    resolveria a ingestao por ferramenta e tornaria o acompanhamento humano
    penoso — e nao ha ferramenta de ingestao ainda. `chave=valor` e legivel e ja
    permite `grep revisao=53`.
    """

    default_time_format = "%Y-%m-%dT%H:%M:%S"
    # `None` e nao `"%s"`: o `logging` faz `default_msec_format % (s, msecs)`,
    # com DOIS argumentos, e um formato de um so levanta TypeError dentro do
    # proprio logging. O erro nao derruba a aplicacao (o logging o engole), mas
    # imprime um traceback por linha — barulho que esconderia justamente o que
    # se queria ler. Sem milissegundo, o campo `asctime` fica em segundos.
    default_msec_format = None

    def format(self, record: logging.LogRecord) -> str:
        ctx = contexto_atual()
        partes = [
            self.formatTime(record) + "Z",
            f"nivel={record.levelname}",
            f"logger={record.name}",
        ]
        # M19: a versao em execucao, em TODA linha — e o campo que permite
        # correlacionar "o log de ontem" com "o codigo de ontem".
        if _RELEASE:
            partes.append(f"release={_RELEASE}")
        for campo in ("revisao", "etapa", "req"):
            if ctx.get(campo):
                partes.append(f"{campo}={ctx[campo]}")
        mensagem = record.getMessage().replace('"', "'").replace("\n", " ")
        partes.append(f'msg="{mensagem}"')
        linha = " ".join(partes)
        if record.exc_info:
            linha += "\n" + self.formatException(record.exc_info)
        return linha


class ContextoDeRequisicao:
    """
    Middleware ASGI puro que carimba um id de requisicao no contexto (M19).

    `nova_requisicao()` existia desde a Etapa 12 SEM NENHUM CHAMADOR na API —
    o envelope previa o campo `req=` e nenhuma linha de request o carregava
    (a familia do FEAT-13: capacidade sem consumidor). ASGI puro pelo mesmo
    motivo do `CabecalhosDeSeguranca`: nada de `BaseHTTPMiddleware`, que
    interferiria no streaming do ZIP/XLSX.

    O contexto e por tarefa asyncio (contextvars), entao requisicoes
    concorrentes nao misturam ids — e ele atravessa o threadpool dos
    endpoints sincronos, porque o Starlette propaga o contexto para a thread.
    """

    def __init__(self, app) -> None:
        self._app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") == "http":
            nova_requisicao()
        await self._app(scope, receive, send)


def configurar(nivel: int = logging.INFO) -> None:
    """
    Instala o formatador e o filtro no logger raiz.

    Idempotente: chamar duas vezes nao duplica handler — a API e o worker sobem
    processos separados, mas os testes importam os dois no mesmo processo, e
    handler duplicado imprime tudo em dobro.
    """
    global _RELEASE
    if not _RELEASE:
        _RELEASE = _descobrir_release()

    raiz = logging.getLogger()
    raiz.setLevel(nivel)

    for handler in list(raiz.handlers):
        if getattr(handler, "_revvo_estruturado", False):
            return

    handler = logging.StreamHandler()
    handler.setFormatter(FormatadorEstruturado())
    handler.addFilter(FiltroDeSegredo())
    handler._revvo_estruturado = True      # type: ignore[attr-defined]

    # Substitui os handlers existentes: conviver com o do `basicConfig` faria
    # cada linha aparecer duas vezes, uma delas SEM redacao — o que anularia o
    # filtro sem que nada acusasse.
    raiz.handlers = [handler]
