"""
core/security.py
================

Primitivas de seguranca da aplicacao (RF-001):

    1. Hash e verificacao de senhas com bcrypt (via passlib).
    2. Emissao e decodificacao de tokens JWT de acesso (PyJWT).

Este modulo NAO conhece FastAPI nem banco de dados — sao apenas funcoes
puras de criptografia/token, o que facilita testes unitarios e reuso
(ex.: workers Celery validando tokens de callback no futuro).

Dependencias (requirements.txt):
    passlib[bcrypt]   # IMPORTANTE: pinar bcrypt<4.1 (passlib 1.7.4 nao le a
                      # versao do bcrypt>=4.1 e emite erro no startup)
    PyJWT             # preferido ao python-jose (manutencao ativa, sem CVEs abertas)

Variaveis de ambiente:
    SECRET_KEY                    -> chave HMAC do JWT (OBRIGATORIA em producao)
    ACCESS_TOKEN_EXPIRE_MINUTES   -> validade do token (default: 60)
    SESSAO_MAXIMA_HORAS           -> teto absoluto da sessao (default: 12)
"""

import os
import secrets
import warnings
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import jwt  # PyJWT
from passlib.context import CryptContext

# ---------------------------------------------------------------------------
# Configuracao (lida do ambiente — nunca hardcoded)
# ---------------------------------------------------------------------------
SECRET_KEY: str = os.getenv("SECRET_KEY", "")

if not SECRET_KEY:
    # Fallback SOMENTE para desenvolvimento local: gera uma chave aleatoria
    # efemera. Consequencia intencional: todos os tokens sao invalidados a
    # cada restart, e multiplas instancias nao compartilham sessao.
    # Em producao, SECRET_KEY DEVE vir do ambiente (ex.: `openssl rand -hex 32`).
    warnings.warn(
        "SECRET_KEY nao definida no ambiente — usando chave efemera de "
        "desenvolvimento. NAO use em producao.",
        stacklevel=2,
    )
    SECRET_KEY = secrets.token_urlsafe(64)

# HS256 (HMAC-SHA256): simetrico, adequado ao MVP (um unico emissor/validador).
ALGORITHM: str = "HS256"

# Tokens de curta duracao limitam a janela de abuso em caso de vazamento.
ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

# Teto ABSOLUTO da sessao, contado do login e preservado em cada renovacao.
#
# Por que existe: sem ele, um endpoint de renovacao transformaria o token de
# acesso em credencial eterna — quem o roubasse ficaria renovando para sempre e
# a validade curta de 60 minutos nao protegeria nada. Com o teto, a renovacao
# resolve o incomodo real (a sessao morrer no meio do trabalho) sem abrir mao
# do limite de exposicao: passadas as horas configuradas, exige-se senha.
SESSAO_MAXIMA_HORAS: int = int(os.getenv("SESSAO_MAXIMA_HORAS", "12"))


class SessaoExpirada(Exception):
    """A sessao passou do teto absoluto: renovar nao e mais permitido."""

# ---------------------------------------------------------------------------
# Hash de senhas (bcrypt)
# ---------------------------------------------------------------------------
# bcrypt embute salt aleatorio por senha e e deliberadamente lento,
# inviabilizando ataques de forca bruta/rainbow table.
# `deprecated="auto"`: se um dia migrarmos o esquema (ex.: argon2), hashes
# antigos continuam verificaveis e sao marcados para re-hash.
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def gerar_hash_senha(senha_plana: str) -> str:
    """
    Gera o hash bcrypt de uma senha em texto plano.

    O retorno ja inclui salt + custo + hash em um unico string — e o valor
    que deve ser persistido em `Usuario.senha_hash`.
    """
    return pwd_context.hash(senha_plana)


def verificar_senha(senha_plana: str, senha_hash: str) -> bool:
    """
    Compara uma senha em texto plano com o hash armazenado.

    A comparacao e feita em tempo constante pelo proprio bcrypt,
    mitigando timing attacks.
    """
    return pwd_context.verify(senha_plana, senha_hash)


# ---------------------------------------------------------------------------
# JWT — emissao e decodificacao
# ---------------------------------------------------------------------------
def criar_access_token(
    subject: str | int,
    expires_delta: Optional[timedelta] = None,
    inicio_sessao: Optional[datetime] = None,
) -> str:
    """
    Emite um JWT de acesso assinado (HS256).

    Args:
        subject: identificador do usuario (usamos o `Usuario.id`).
                 NUNCA colocar dados sensiveis no payload — JWT e apenas
                 ASSINADO, nao criptografado (qualquer um decodifica o corpo).
        expires_delta: validade customizada; default ACCESS_TOKEN_EXPIRE_MINUTES.
        inicio_sessao: instante do LOGIN. Passado apenas pela renovacao, para
                 carregar adiante o inicio original; no login fica None e vale
                 o agora.

    Claims emitidas:
        sub : subject (id do usuario, como string — exigencia da RFC 7519)
        iat : instante de emissao (UTC)
        exp : instante de expiracao (UTC) — validado automaticamente no decode
        sli : "sessao, login inicial" (UTC, epoch). Nao e claim padrao; serve
              para o teto absoluto de SESSAO_MAXIMA_HORAS resistir a
              renovacoes sucessivas. Como o token e assinado, o cliente nao
              consegue adiantar este valor para esticar a sessao.
    """
    agora = datetime.now(timezone.utc)
    expira_em = agora + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))

    payload: dict[str, Any] = {
        "sub": str(subject),
        "iat": agora,
        "exp": expira_em,
        "sli": int((inicio_sessao or agora).timestamp()),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def renovar_access_token(token: str) -> str:
    """
    Emite um token novo a partir de um ainda valido, mantendo o inicio da sessao.

    Existe por um problema concreto observado em uso: a sessao morria no meio do
    trabalho e a acao seguinte falhava com 401 — inclusive o download do
    relatorio, depois de a revisao ja ter sido paga e concluida.

    Nao e um refresh token de verdade: usa o mesmo segredo e nao ha revogacao
    por token. O que o torna aceitavel e o TETO ABSOLUTO — sem ele isto seria
    apenas um jeito de fazer o token de acesso durar para sempre.

    Raises:
        SessaoExpirada        : passou de SESSAO_MAXIMA_HORAS desde o login.
        jwt.InvalidTokenError : token invalido ou ja expirado (nao se renova o
                                que ja morreu; ai a senha e exigida de novo).
    """
    payload = decodificar_token(token)  # valida assinatura e exp

    agora = datetime.now(timezone.utc)
    # Tokens emitidos antes desta funcionalidade nao tem `sli`; tratamos o
    # `iat` como inicio, o que e conservador (encurta a sessao, nao estica).
    inicio_epoch = payload.get("sli") or payload.get("iat")
    if inicio_epoch is None:
        raise SessaoExpirada("token sem instante de inicio de sessao")

    inicio = datetime.fromtimestamp(int(inicio_epoch), tz=timezone.utc)
    if agora - inicio > timedelta(hours=SESSAO_MAXIMA_HORAS):
        raise SessaoExpirada(
            f"sessao aberta ha mais de {SESSAO_MAXIMA_HORAS}h; e preciso "
            "autenticar novamente"
        )

    return criar_access_token(payload["sub"], inicio_sessao=inicio)


def decodificar_token(token: str) -> dict[str, Any]:
    """
    Valida assinatura e expiracao de um JWT e retorna o payload.

    Seguranca:
        - `algorithms=[ALGORITHM]` FIXA o algoritmo aceito, bloqueando o
          classico ataque de downgrade `alg=none` / confusao de algoritmo.
        - Expiracao (`exp`) e verificada automaticamente pelo PyJWT.

    Raises:
        jwt.ExpiredSignatureError : token expirado.
        jwt.InvalidTokenError     : assinatura invalida, malformado, etc.
                                    (ExpiredSignatureError e subclasse dela)
    """
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
