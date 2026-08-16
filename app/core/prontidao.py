"""
core/prontidao.py
=================

Readiness — "posso receber trafego?" (M9, 2026-08-16).

`GET /health` existe e responde `{"status":"ok"}` sem olhar nada, e isso esta
CERTO para liveness: o processo respira. O que faltava era a outra pergunta:
um balanceador (ou o proprio responsavel) mandando trafego para uma instancia
cuja fila esta fora do ar recebe uploads que nunca serao processados — a
revisao nasce `Pendente` e morre no reconciliador, quando bastava o /ready
ter dito "agora nao".

Tres dependencias, e por que cada uma:

- **banco**: sem ele nada grava; `SELECT 1` pela MESMA engine que o app usa
  (testar outra conexao poderia passar onde o app falha);
- **Redis**: e a fila do Celery E o canal do cancelamento/progresso; sem ele
  o upload ate grava, mas o `.delay()` falha;
- **worker**: a batida GLOBAL que a thread do worker escreve no Redis
  (`progresso.bater_worker`, M9). Sem worker vivo, a instancia aceita upload
  e nunca processa — exatamente o cenario que o readiness existe para evitar.

**Cache curto e deliberado** (criterio do plano): readiness consultado a cada
segundo por um balanceador viraria carga no banco — o proprio check criaria o
problema que mede. O preco declarado: uma queda aparece no /ready com ate
`CACHE_SEGUNDOS` de atraso.
"""

import logging
import os
import time

from sqlalchemy import text

from app.core import progresso

logger = logging.getLogger(__name__)

CACHE_SEGUNDOS = int(os.getenv("READY_CACHE_SEGUNDOS", "5"))

# Acima de quanto silencio da batida global o worker e dado como fora. O
# dobro do TTL da chave nao faz sentido (ela expira antes); o limiar real e
# "a chave sumiu" — este numero cobre o caso de batida PRESENTE mas velha
# (relogio, Redis restaurado de snapshot).
WORKER_SILENCIO_MAX = int(os.getenv("READY_WORKER_SILENCIO_MAX_SEGUNDOS", "120"))

_cache: tuple[float, dict] | None = None


def _checar_banco() -> str:
    try:
        from app.db.database import engine

        with engine.connect() as conexao:
            conexao.execute(text("SELECT 1"))
        return "ok"
    except Exception as e:
        return f"{type(e).__name__}: {str(e)[:160]}"


def _checar_redis() -> str:
    try:
        con = progresso._conexao()
        if con is None:
            return "sem cliente Redis (URL invalida?)"
        con.ping()
        return "ok"
    except Exception as e:
        return f"{type(e).__name__}: {str(e)[:160]}"


def _checar_worker() -> str:
    silencio = progresso.segundos_de_silencio_do_worker()
    if silencio is None:
        return (
            "sem batida global de worker — worker fora do ar, ou nunca subiu "
            "(a chave expira em 3x o intervalo de batida)"
        )
    if silencio > WORKER_SILENCIO_MAX:
        return f"batida velha: {int(silencio)}s de silencio"
    return "ok"


def avaliar(forcar: bool = False) -> dict:
    """
    O quadro de prontidao, com cache de `CACHE_SEGUNDOS`.

    `forcar=True` ignora o cache — existe para teste e diagnostico, nao para
    o endpoint: um balanceador com `forcar` reintroduziria a carga que o
    cache existe para conter.
    """
    global _cache
    agora = time.monotonic()
    if not forcar and _cache is not None and agora - _cache[0] < CACHE_SEGUNDOS:
        return _cache[1]

    situacao = {
        "banco": _checar_banco(),
        "redis": _checar_redis(),
        "worker": _checar_worker(),
    }
    resultado = {
        "pronto": all(v == "ok" for v in situacao.values()),
        **situacao,
    }
    if not resultado["pronto"]:
        logger.warning(
            "Readiness NAO pronto: banco=%s redis=%s worker=%s",
            situacao["banco"], situacao["redis"], situacao["worker"],
        )
    _cache = (agora, resultado)
    return resultado
