"""
api/dependencies.py
===================

Dependencias de autorizacao do FastAPI (RF-001).

Cadeia de dependencias (cada elo endurece a anterior):

    oauth2_scheme            -> extrai o Bearer token do header Authorization
        └─ get_current_user  -> valida JWT + carrega Usuario do banco
            └─ get_current_active_user -> exige usuario ativo (is_active=True)
                └─ get_current_admin   -> exige role AdminGlobal

Uso nos routers (proximos passos):

    @router.get("/minhas-revisoes")
    def listar(user: Usuario = Depends(get_current_active_user)): ...

    @router.post("/clientes")
    def criar(admin: Usuario = Depends(get_current_admin)): ...
"""

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.security import decodificar_token
from app.db.database import get_db
from app.db.models import RoleUsuario, Usuario
from app.services.permissoes import e_admin

# ---------------------------------------------------------------------------
# Extracao do token
# ---------------------------------------------------------------------------
# `tokenUrl` aponta para o endpoint de login — usado pelo Swagger UI (/docs)
# para oferecer o fluxo "Authorize" durante o desenvolvimento.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

# Excecao padrao 401: mensagem generica de proposito — nunca revelamos SE o
# token expirou, SE o usuario existe, etc. (evita enumeracao/reconhecimento).
_credenciais_invalidas = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Nao foi possivel validar as credenciais.",
    headers={"WWW-Authenticate": "Bearer"},  # exigido pela RFC 6750
)


# ---------------------------------------------------------------------------
# 1) Token valido -> Usuario existente
# ---------------------------------------------------------------------------
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Usuario:
    """
    Decodifica o JWT, extrai o `sub` (id do usuario) e carrega o registro.

    Falha com 401 se: token ausente/malformado/expirado, assinatura invalida,
    `sub` ausente/nao-numerico, ou usuario inexistente no banco.

    Buscar o usuario NO BANCO a cada requisicao (e nao confiar so no token)
    garante que desativacoes/mudancas de papel tenham efeito imediato,
    mesmo com tokens ainda dentro da validade.
    """
    try:
        payload = decodificar_token(token)
        sub: str | None = payload.get("sub")
        if sub is None:
            raise _credenciais_invalidas
        usuario_id = int(sub)
    except jwt.InvalidTokenError:
        # Cobre assinatura invalida, expiracao e token malformado.
        raise _credenciais_invalidas
    except (TypeError, ValueError):
        # `sub` presente porem nao conversivel para int.
        raise _credenciais_invalidas

    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise _credenciais_invalidas

    return usuario


# ---------------------------------------------------------------------------
# 2) Usuario ativo
# ---------------------------------------------------------------------------
def get_current_active_user(
    usuario: Usuario = Depends(get_current_user),
) -> Usuario:
    """
    Exige que o usuario autenticado esteja ativo.

    Usuarios desativados (soft delete) mantem o historico de revisoes,
    mas perdem acesso IMEDIATAMENTE — mesmo portando um JWT ainda valido.
    """
    if not usuario.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario inativo.",
        )
    return usuario


# ---------------------------------------------------------------------------
# 3) Usuario ativo + AdminGlobal
# ---------------------------------------------------------------------------
def get_current_admin(
    usuario: Usuario = Depends(get_current_active_user),
) -> Usuario:
    """
    Restringe o endpoint a administradores globais (RF-002).

    O papel e lido do BANCO (nao do token): rebaixar um admin tem efeito
    imediato, sem esperar o token expirar.
    """
    if not e_admin(usuario):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito a administradores.",
        )
    return usuario
