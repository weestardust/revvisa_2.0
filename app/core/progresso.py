"""
core/progresso.py
=================

Progresso fino do processamento ("Lote 3 de 12"), compartilhado entre o worker
que escreve e a API que le.

Por que no Redis e nao no banco:
    - e informacao efemera e de alta frequencia (uma escrita por lote); gravar
      no banco a cada passo sujaria a tabela e criaria contencao inutil;
    - nao exige alterar o esquema, o que evitaria migracao numa base existente;
    - o Redis ja e dependencia obrigatoria do projeto (fila do Celery).

Regra de ouro deste modulo: NUNCA pode derrubar o processamento. Se o Redis
estiver indisponivel, o detalhe simplesmente nao aparece na tela — o status
principal continua vindo da tabela `revisoes_scorm`, que e a fonte de verdade.
"""

import logging
import os
import time

import redis

logger = logging.getLogger(__name__)

_URL_REDIS = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")

# O detalhe expira sozinho: se a revisao terminou ou o worker morreu, a chave
# desaparece em vez de mostrar informacao velha na interface.
_TTL_SEGUNDOS = int(os.getenv("PROGRESSO_TTL_SEGUNDOS", str(6 * 60 * 60)))

_cliente: redis.Redis | None = None


def _conexao() -> redis.Redis | None:
    """Cliente Redis reaproveitado; None se nao houver como conectar."""
    global _cliente
    if _cliente is None:
        try:
            _cliente = redis.Redis.from_url(
                _URL_REDIS, socket_connect_timeout=2, socket_timeout=2,
                decode_responses=True,
            )
        except Exception:  # pragma: no cover - degradacao silenciosa
            logger.debug("Progresso: nao foi possivel criar o cliente Redis.", exc_info=True)
            return None
    return _cliente


def _chave(revisao_id: int) -> str:
    return f"revisao:{revisao_id}:detalhe"


def _chave_batida(revisao_id: int) -> str:
    """Chave do ultimo SINAL DE VIDA do worker nesta revisao (ROB-4)."""
    return f"revisao:{revisao_id}:batida"


def definir_detalhe(revisao_id: int, texto: str) -> None:
    """Publica o detalhe da etapa atual (chamado pelo worker)."""
    con = _conexao()
    if con is None:
        return
    try:
        con.set(_chave(revisao_id), texto, ex=_TTL_SEGUNDOS)
        _bater(con, revisao_id)
    except Exception:  # pragma: no cover - degradacao silenciosa
        logger.debug("Progresso: falha ao gravar detalhe.", exc_info=True)


def _bater(con, revisao_id: int) -> None:
    """Grava o instante do sinal de vida. Nunca levanta."""
    try:
        con.set(_chave_batida(revisao_id), str(time.time()), ex=_TTL_SEGUNDOS)
    except Exception:  # pragma: no cover - degradacao silenciosa
        pass


# NAO existe um `tocar()` aqui, e a ausencia e deliberada — registrada porque a
# primeira versao do ROB-4 (2026-08-04) o criou e nao o chamou de lugar nenhum.
#
# A ideia era um sinal de vida "sem mudar o texto da etapa", para os lacos longos.
# Na pratica a solucao ficou melhor: os dois lacos que demoravam (analise visual e
# captura de telas) passaram a publicar detalhe POR ITEM, e `definir_detalhe` ja
# bate. Ou seja, o problema foi resolvido com informacao a mais na tela, em vez de
# um batimento invisivel — e sobrou uma funcao sem chamador.
#
# Ela foi APAGADA em vez de mantida "para o caso de precisar", porque codigo sem
# chamador e exatamente o achado que o proprio plano registra contra o
# `AcaoAuditoria.REVISAO_REPROCESSAR` (no enum desde julho, zero chamadores). O
# teste que a acompanhava conferia `hasattr(...)` — presenca, nao uso —, que e o
# tipo de assercao que deixa isso passar. Se um dia houver laco longo que nao
# possa publicar progresso, `_bater()` esta aqui e a funcao volta com chamador.


def segundos_de_silencio(revisao_id: int) -> float | None:
    """
    Quanto tempo desde o ultimo sinal de vida do worker nesta revisao.

    `None` quando nao ha como saber — Redis fora do ar, ou nenhuma batida
    registrada (revisao que nunca chegou ao worker). Quem chama decide o que
    fazer com a ignorancia; devolver 0 seria afirmar "esta vivinha", e devolver
    infinito seria acusar sem base.
    """
    con = _conexao()
    if con is None:
        return None
    try:
        bruto = con.get(_chave_batida(revisao_id))
    except Exception:  # pragma: no cover - degradacao silenciosa
        return None
    if not bruto:
        return None
    try:
        return max(0.0, time.time() - float(bruto))
    except (TypeError, ValueError):
        return None


def obter_detalhe(revisao_id: int) -> str | None:
    """Le o detalhe da etapa atual (chamado pela API no polling)."""
    con = _conexao()
    if con is None:
        return None
    try:
        return con.get(_chave(revisao_id))
    except Exception:  # pragma: no cover - degradacao silenciosa
        return None


def limpar_detalhe(revisao_id: int) -> None:
    """Remove o detalhe ao concluir, para a tela nao exibir residuo."""
    con = _conexao()
    if con is None:
        return
    try:
        con.delete(_chave(revisao_id))
    except Exception:  # pragma: no cover - degradacao silenciosa
        pass


# ---------------------------------------------------------------------------
# Batida GLOBAL do worker (M9, 2026-08-16)
# ---------------------------------------------------------------------------
# A batida por revisao (acima) diz "o worker estava vivo trabalhando NESTA
# revisao" — e um worker OCIOSO nao escreve nada, entao ela nao serve para a
# pergunta do readiness ("ha worker para o proximo upload?"). O plano de
# producao sugeria reusar a batida existente; a conferencia no codigo mostrou
# esse limite, e a saida foi ESTENDER o mecanismo: uma chave global, escrita
# por uma thread do proprio worker (ver `celery_app.py`), lida pelo /ready.
#
# TTL de 3x o intervalo de escrita: uma batida perdida por oscilacao de rede
# nao derruba o readiness; tres seguidas significam worker morto de verdade.
BATIDA_WORKER_INTERVALO = int(os.getenv("WORKER_BATIDA_INTERVALO_SEGUNDOS", "30"))
_TTL_BATIDA_WORKER = BATIDA_WORKER_INTERVALO * 3
_CHAVE_BATIDA_WORKER = "worker:batida"


def bater_worker() -> None:
    """Sinal de vida GLOBAL do worker. Nunca levanta (regra de ouro daqui)."""
    con = _conexao()
    if con is None:
        return
    try:
        con.set(_CHAVE_BATIDA_WORKER, str(time.time()), ex=_TTL_BATIDA_WORKER)
    except Exception:  # pragma: no cover - degradacao silenciosa
        pass


def segundos_de_silencio_do_worker() -> float | None:
    """
    Quanto tempo desde a ultima batida GLOBAL de algum worker.

    `None` = nao ha como saber (Redis fora, ou nenhum worker bateu ainda —
    inclusive porque a chave expirou: worker morto ha mais que o TTL e
    worker que nunca subiu sao indistinguiveis aqui, e para o readiness dao
    na mesma). Mesma semantica do `segundos_de_silencio` por revisao.
    """
    con = _conexao()
    if con is None:
        return None
    try:
        bruto = con.get(_CHAVE_BATIDA_WORKER)
    except Exception:  # pragma: no cover - degradacao silenciosa
        return None
    if not bruto:
        return None
    try:
        return max(0.0, time.time() - float(bruto))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Cancelamento cooperativo
# ---------------------------------------------------------------------------
# A API deposita um pedido de cancelamento; o worker o consulta nos pontos
# seguros do processamento e para por vontade propria.
#
# Por que nao `revoke(terminate=True)` do Celery:
#     - no Windows o pool obrigatorio e `solo`, um unico processo; terminar a
#       tarefa mata o worker inteiro e as demais revisoes da fila caem com ele;
#     - com `task_acks_late=True` a tarefa morta volta para a fila e o pacote e
#       reprocessado — o cancelamento COBRARIA a API de novo, o oposto do que
#       o usuario pediu;
#     - matar o processo no meio de uma chamada deixa o arquivo temporario e a
#       linha do banco em estado intermediario.
#
# O modo cooperativo para na fronteira do lote, que e exatamente a unidade de
# custo: o lote em curso e pago, nenhum dos seguintes e.
_TTL_CANCELAMENTO = int(os.getenv("CANCELAMENTO_TTL_SEGUNDOS", str(6 * 60 * 60)))


def _chave_cancelamento(revisao_id: int) -> str:
    return f"revisao:{revisao_id}:cancelar"


def pedir_cancelamento(revisao_id: int) -> bool:
    """
    Registra o pedido de cancelamento. Devolve True se ficou gravado.

    O retorno importa: sem Redis nao ha como avisar o worker, e a API deve
    dizer isso ao usuario em vez de prometer uma interrupcao que nao vira.
    """
    con = _conexao()
    if con is None:
        return False
    try:
        con.set(_chave_cancelamento(revisao_id), "1", ex=_TTL_CANCELAMENTO)
        return True
    except Exception:
        logger.warning("Cancelamento: falha ao gravar pedido da revisao %s.", revisao_id)
        return False


def cancelamento_pedido(revisao_id: int) -> bool:
    """
    Consulta o pedido (chamado pelo worker entre etapas).

    Falha para False de proposito: se o Redis oscilar, o pior resultado e
    concluir uma revisao que seria cancelada — desperdicio de alguns centavos.
    Falhar para True abortaria trabalho legitimo e ja pago.
    """
    con = _conexao()
    if con is None:
        return False
    try:
        return con.exists(_chave_cancelamento(revisao_id)) == 1
    except Exception:
        return False


def limpar_cancelamento(revisao_id: int) -> None:
    """
    Remove o pedido.

    Necessario porque os ids de revisao nao sao reaproveitados, mas a chave
    tem TTL longo: sem a limpeza, um pedido antigo poderia sobreviver a um
    reenvio do mesmo pacote e abortar a nova revisao sem motivo.
    """
    con = _conexao()
    if con is None:
        return
    try:
        con.delete(_chave_cancelamento(revisao_id))
    except Exception:  # pragma: no cover - degradacao silenciosa
        pass
