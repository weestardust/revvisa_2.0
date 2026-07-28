"""
api/routers/auth.py
===================

Endpoints de autenticacao (RF-001):

    POST /api/v1/auth/login    -> troca credenciais por um JWT de acesso
    POST /api/v1/auth/renovar  -> prorroga a sessao sem pedir a senha de novo

Fluxo:
    1. Recebe credenciais via OAuth2PasswordRequestForm
       (campo `username` transporta o E-MAIL — convencao do form OAuth2).
    2. Busca o usuario pelo e-mail e verifica a senha (bcrypt).
    3. Se valido e ativo, emite um JWT de acesso com expiracao.

Decisoes de seguranca:
    - Resposta 401 IDENTICA para "e-mail inexistente" e "senha errada":
      impede enumeracao de contas.
    - Verificacao de senha executada MESMO quando o e-mail nao existe
      (hash dummy): equaliza o tempo de resposta e mitiga timing attacks.
    - Usuario inativo tambem recebe a MESMA resposta generica — nao
      confirmamos a existencia da conta a um ator nao autenticado.
    - Rate limit por IP no login (achado S.3 da auditoria): sem ele, a
      comparacao em tempo constante mitiga timing attack mas nao limita
      QUANTIDADE de tentativas — forca bruta/credential stuffing eram
      ilimitados.
"""

import os

import jwt  # PyJWT
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, oauth2_scheme
from app.core.rate_limit import permitir as rate_limit_permitir
from app.core.security import (
    SessaoExpirada,
    criar_access_token,
    gerar_hash_senha,
    renovar_access_token,
    verificar_senha,
)
from app.db.database import get_db
from app.db.models import AcaoAuditoria, Usuario
from app.services.auditoria import registrar as registrar_auditoria

router = APIRouter(prefix="/api/v1/auth", tags=["Autenticacao"])

# Hash bcrypt gerado no startup para credenciais de e-mail inexistente:
# a rota SEMPRE paga o custo de um bcrypt.verify, exista ou nao o usuario.
_DUMMY_HASH: str = gerar_hash_senha("senha-dummy-anti-timing")

# Tentativas de login por IP dentro da janela — generoso o bastante para um
# usuario real que erra a senha algumas vezes, apertado o bastante para
# tornar forca bruta impraticavel (achado S.3).
_LOGIN_TENTATIVAS_MAX = int(os.getenv("LOGIN_RATE_LIMIT_TENTATIVAS", "10"))
_LOGIN_JANELA_SEGUNDOS = int(os.getenv("LOGIN_RATE_LIMIT_JANELA_SEGUNDOS", "300"))


# ---------------------------------------------------------------------------
# Schema de resposta (contrato OAuth2 / RFC 6749)
# ---------------------------------------------------------------------------
class TokenResponse(BaseModel):
    """Corpo de resposta do login — formato padrao esperado por clientes OAuth2."""

    access_token: str
    token_type: str = "bearer"


# ---------------------------------------------------------------------------
# POST /api/v1/auth/login
# ---------------------------------------------------------------------------
@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Autentica o usuario e retorna um JWT de acesso",
)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Autentica por e-mail + senha e emite o token de acesso.

    Content-Type: application/x-www-form-urlencoded
        username=<email>&password=<senha>
    """
    # Rate limit por IP, ANTES de tocar em banco ou bcrypt (achado S.3): uma
    # tentativa que nao vai passar nem chega a pagar o custo de verificacao.
    ip_cliente = request.client.host if request.client else "desconhecido"
    if not rate_limit_permitir(
        f"login:{ip_cliente}", _LOGIN_TENTATIVAS_MAX, _LOGIN_JANELA_SEGUNDOS
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas de login. Aguarde alguns minutos e tente novamente.",
        )

    # Excecao unica e generica para QUALQUER falha de credencial.
    erro_credenciais = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="E-mail ou senha incorretos.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # 1) Localiza o usuario pelo e-mail (normalizado para minusculas).
    email = form_data.username.strip().lower()
    usuario: Usuario | None = db.execute(
        select(Usuario).where(Usuario.email == email)
    ).scalar_one_or_none()

    # 2) Verifica a senha SEMPRE (hash real ou dummy) — tempo constante.
    hash_a_verificar = usuario.senha_hash if usuario else _DUMMY_HASH
    senha_ok = verificar_senha(form_data.password, hash_a_verificar)

    if usuario is None or not senha_ok:
        raise erro_credenciais

    # 3) Conta desativada: mesma resposta generica (nao vaza estado da conta).
    if not usuario.is_active:
        raise erro_credenciais

    # 4) Emite o JWT. Payload minimo: apenas o id do usuario em `sub`.
    #    Papel/permissoes NAO vao no token — sao relidos do banco a cada
    #    requisicao pelas dependencias (efeito imediato de revogacoes).
    token = criar_access_token(subject=usuario.id)

    # RNF-012/RF-028: login e evento auditavel, listado no BACKLOG como
    # coberto mas nunca chamado (auditoria tecnica, achado W.5). Falha ao
    # gravar nao derruba o login — mesma garantia de `registrar()`.
    registrar_auditoria(db, usuario, AcaoAuditoria.LOGIN, recurso=f"usuario:{usuario.id}")

    return TokenResponse(access_token=token)


# ---------------------------------------------------------------------------
# POST /api/v1/auth/renovar
# ---------------------------------------------------------------------------
@router.post(
    "/renovar",
    response_model=TokenResponse,
    summary="Prorroga a sessao a partir de um token ainda valido",
    responses={401: {"description": "Token invalido, expirado ou sessao no teto."}},
)
def renovar(
    usuario: Usuario = Depends(get_current_active_user),
    token: str = Depends(oauth2_scheme),
) -> TokenResponse:
    """
    Emite um token novo sem pedir a senha, mantendo o inicio original da sessao.

    Existe por uma falha observada em uso: a sessao expirava no meio do
    trabalho e a acao seguinte quebrava com 401 — inclusive o download de um
    relatorio ja processado e pago. A tela chama esta rota sozinha quando o
    token esta na segunda metade da validade.

    O que impede isso de virar token eterno e o teto de `SESSAO_MAXIMA_HORAS`,
    contado do LOGIN e carregado adiante em cada renovacao. Chegado o teto, a
    senha volta a ser exigida.

    `get_current_active_user` na dependencia nao e redundante: relendo o usuario
    do banco, uma conta desativada no meio da sessao deixa de renovar na hora.
    """
    try:
        novo = renovar_access_token(token)
    except SessaoExpirada as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Sessao encerrada: {e}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e
    except jwt.InvalidTokenError as e:
        # Praticamente inalcancavel: `get_current_active_user` ja validaria o
        # token antes. Fica como rede de seguranca explicita.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e

    return TokenResponse(access_token=novo)
