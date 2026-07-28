"""
core/rate_limit.py
===================

Rate limiting simples por janela fixa, usando o Redis que ja e dependencia
obrigatoria do projeto (fila do Celery) — sem adicionar biblioteca nova
(auditoria tecnica, achado S.3: nenhum endpoint tinha limite de tentativas,
inclusive `/auth/login`).

Regra de degradacao: se o Redis estiver indisponivel, o limite e ignorado
(fail-open) em vez de derrubar o login — mesma filosofia de
`app/core/progresso.py`. Faz sentido aqui porque o Redis ja e dependencia
obrigatoria de todo o resto do sistema (sem ele o processamento nao funciona
de qualquer forma); "Redis fora" ja e uma falha maior do que o login ficar
sem rate limit por alguns minutos.
"""

import logging
import os

import redis

logger = logging.getLogger(__name__)

_URL_REDIS = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")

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
            logger.debug("Rate limit: nao foi possivel criar o cliente Redis.", exc_info=True)
            return None
    return _cliente


def permitir(chave: str, limite: int, janela_segundos: int) -> bool:
    """
    Janela fixa: True se esta chamada ainda cabe no limite da janela atual.

    `chave` identifica o que esta sendo limitado (ex.: "login:203.0.113.5").
    A primeira chamada dentro de uma janela nova arma o TTL; chamadas
    seguintes so incrementam — por isso o INCR sempre vem antes da checagem
    de limite, nunca depois.
    """
    con = _conexao()
    if con is None:
        return True  # fail-open: ver docstring do modulo

    chave_redis = f"ratelimit:{chave}"
    try:
        contagem = con.incr(chave_redis)
        if contagem == 1:
            con.expire(chave_redis, janela_segundos)
        return contagem <= limite
    except Exception:  # pragma: no cover - degradacao silenciosa
        logger.debug("Rate limit: falha ao consultar Redis.", exc_info=True)
        return True
