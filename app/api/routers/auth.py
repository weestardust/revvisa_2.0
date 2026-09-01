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

import logging
from datetime import datetime, timezone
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
    decodificar_token,
    gerar_hash_senha,
    renovar_access_token,
    verificar_senha,
)
from app.db.database import get_db
from app.db.models import AcaoAuditoria, Usuario
from app.services.auditoria import registrar as registrar_auditoria
from app.api.routers.admin import SENHA_MINIMA

logger = logging.getLogger(__name__)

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

    # 3) Conta desativada: mesma resposta generica (nao vaza estado da conta).
    inativo = usuario is not None and senha_ok and not usuario.is_active

    if usuario is None or not senha_ok or inativo:
        # EST-2 (2026-09-01): a tentativa FALHA passa a existir na trilha.
        #
        # Ate esta data o endpoint levantava 401 e saia — sem auditoria e sem
        # log. Forca bruta e uso de credencial vazada nao deixavam rastro
        # nenhum, e o contador do rate limit vive no Redis com TTL de 5
        # minutos: nao e evidencia. Isso e a premissa do piloto, cujo controle
        # compensatorio declarado e DETECCAO.
        #
        # A RESPOSTA HTTP nao muda em nada: continua a mesma para inexistente,
        # senha errada e conta inativa. O que muda e o que fica gravado do
        # lado de dentro. Preservar essa indistinguibilidade e o ponto — o
        # `motivo` abaixo vai para a trilha, nunca para o corpo da resposta.
        _registrar_falha_de_login(
            db, request, email,
            "usuario inexistente" if usuario is None
            else ("senha incorreta" if not senha_ok else "conta inativa"),
        )
        raise erro_credenciais

    # 4) Emite o JWT. Payload minimo: apenas o id do usuario em `sub`.
    #    Papel/permissoes NAO vao no token — sao relidos do banco a cada
    #    requisicao pelas dependencias (efeito imediato de revogacoes).
    token = criar_access_token(subject=usuario.id)

    # RNF-012/RF-028: login e evento auditavel, listado no BACKLOG como
    # coberto mas nunca chamado (auditoria tecnica, achado W.5). Falha ao
    # gravar nao derruba o login — mesma garantia de `registrar()`.
    registrar_auditoria(db, usuario, AcaoAuditoria.LOGIN,
                        recurso=f"usuario:{usuario.id}", request=request)

    return TokenResponse(access_token=token)


def _registrar_falha_de_login(db, request, email: str, motivo: str) -> None:
    """
    Grava a tentativa que NAO passou (EST-2).

    `registrar()` exige um `Usuario` para tirar id e e-mail, e aqui pode nao
    haver nenhum — a tentativa pode ser contra um e-mail que nunca existiu.
    Por isso a linha e montada direto, com `usuario_id` nulo (a FK e
    `SET NULL`, entao nulo e um valor legitimo ali) e o e-mail TENTADO no
    campo de e-mail, que e exatamente o que quem investiga procura.

    O e-mail tentado vai; a **senha nunca**, em campo nenhum, nem truncada,
    nem em hash. Uma senha errada de hoje costuma ser a senha certa de outro
    sistema.

    Nunca levanta: um 401 que virasse 500 por causa da trilha trocaria uma
    recusa correta por um defeito nosso.
    """
    from app.db.models import LogAuditoria
    from app.services.auditoria import origem_da_requisicao

    try:
        from app.core import log as svc_log

        db.add(LogAuditoria(
            usuario_id=None,
            usuario_email=email[:255],
            acao=AcaoAuditoria.LOGIN_FALHA,
            recurso="login",
            detalhe=motivo,
            origem_ip=origem_da_requisicao(request),
            requisicao_id=(svc_log.contexto_atual().get("req") or None),
        ))
        db.commit()
    except Exception:  # pragma: no cover - a trilha nao derruba a recusa
        logger.exception("Falha ao registrar tentativa de login recusada.")
        try:
            db.rollback()
        except Exception:
            pass
    # Espelha no log, como `registrar()` faz: quem monitora costuma ver o log
    # antes do banco, e uma rajada de tentativas tem de aparecer nos dois.
    logger.warning(
        "LOGIN RECUSADO email=%s origem=%s motivo=%s",
        email, origem_da_requisicao(request) or "-", motivo,
    )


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


class TrocaDeSenha(BaseModel):
    """A senha atual e exigida mesmo com o usuario ja autenticado."""

    senha_atual: str
    senha_nova: str


@router.post(
    "/senha",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Troca a propria senha",
)
def trocar_senha(
    dados: TrocaDeSenha,
    request: Request,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
    token: str = Depends(oauth2_scheme),
) -> None:
    """
    Troca a senha de QUEM ESTA LOGADO.

    Por que existe (2026-08-27): ate aqui a senha de uma pessoa so podia ser
    definida por um administrador, em `PATCH /admin/usuarios/{id}`. Ou seja: o
    administrador escolhia, conhecia e a senha ficava assim para sempre. Numa
    ferramenta interna isso passaria; num sistema EXPOSTO NA INTERNET (decisao
    da secao 6 do plano de producao) e o elo mais fraco da cadeia — e o achado
    N.5 ja mostrou onde essas senhas acabam parando: num arquivo de anotacoes
    sincronizado na nuvem, ainda validas dez dias depois.

    Isto NAO e recuperacao de senha esquecida. Esta rota exige estar logado; a
    pessoa que nao consegue entrar precisa de outra prova de identidade
    (tipicamente um link por e-mail), e este sistema nao envia e-mail nenhum.
    Nesse caso o caminho continua sendo o administrador redefinir na tela.

    Tres decisoes que a implementacao carrega:

    1. **exige a senha atual**, mesmo com o token valido. Sem isso, um token
       roubado — exatamente o risco que o M20 discute — viraria tomada de conta
       permanente: o atacante trocaria a senha e o dono perderia o acesso. Com
       a exigencia, o token sozinho nao basta;
    2. **a senha nova passa pela mesma validacao da tela de Cadastro**
       (`SENHA_MINIMA`, importada de la). Duas regras de senha em dois lugares
       terminam com o elo fraco decidindo qual vale;
    3. **recusa trocar por uma senha igual a atual** — o pedido seria aceito e
       nada mudaria, o que da a quem trocou a impressao de ter trocado.

    **EST-1 (2026-09-01): trocar a senha agora DERRUBA as outras sessoes.**
    Ate esta data este paragrafo dizia o contrario, e dizia com razao — nao
    havia onde guardar a revogacao. O efeito pratico era o pior possivel: numa
    conta comprometida, "troque a senha" e o primeiro conselho que qualquer um
    da, e ele nao tinha efeito nenhum sobre quem ja estava dentro. A unica
    alavanca era desativar a conta, que derruba a pessoa junto com o atacante.

    A SESSAO DE QUEM TROCA SOBREVIVE, e isso e desenho e nao acaso: o corte
    gravado e o `sli` do proprio token (o inicio DESTA sessao), e a comparacao
    em `dependencies` e estrita. Toda sessao iniciada ANTES desta morre; esta
    continua. Sem isso, trocar a propria senha deslogaria quem trocou — que
    parece defeito e ensina a nao usar a funcao.

    O que continua NAO existindo: revogar UM token especifico. A coluna guarda
    um instante, nao uma lista de tokens (ver a migracao `4e2a71c3f905`).
    """
    if not verificar_senha(dados.senha_atual, usuario.senha_hash):
        # Auditoria ANTES do 401: tentativa de troca com senha errada num
        # usuario ja autenticado e sinal de sessao alheia, e e o tipo de evento
        # que so serve se estiver registrado quando alguem for procurar.
        registrar_auditoria(
            db, usuario, AcaoAuditoria.USUARIO_EDITAR, f"usuario:{usuario.id}",
            detalhe="troca de senha RECUSADA: senha atual incorreta",
        )
        # 422 e NAO 401, e a diferenca importa no cliente: o helper
        # `api()` da tela trata QUALQUER 401 como sessao expirada e
        # desloga. Com 401 aqui, errar a senha atual expulsaria a
        # pessoa do sistema — que pareceria defeito e ensinaria a nao
        # usar a funcao. E o 401 tambem seria impreciso: a sessao E
        # valida; o que esta errado e o campo enviado.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A senha atual esta incorreta.",
        )

    if len(dados.senha_nova) < SENHA_MINIMA:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"A senha nova precisa de pelo menos {SENHA_MINIMA} "
                   "caracteres.",
        )

    if verificar_senha(dados.senha_nova, usuario.senha_hash):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A senha nova e igual a atual.",
        )

    usuario.senha_hash = gerar_hash_senha(dados.senha_nova)

    # EST-1: o corte e o inicio DESTA sessao, nao "agora". Com "agora" a
    # propria pessoa seria deslogada no clique seguinte — e a comparacao
    # estrita em `dependencies` e o que faz esta sessao passar e as outras
    # nao. Token sem `sli` (anterior a 27/08, todos ja expirados) cai para o
    # instante atual, que e o comportamento conservador: derruba tudo,
    # inclusive esta.
    # O token ja passou por `get_current_active_user`, entao decodificar de
    # novo aqui nao pode falhar por assinatura nem por expiracao; o `try` e
    # contra o caso degenerado, e ele cai no ramo conservador.
    try:
        payload_token = decodificar_token(token)
    except Exception:
        payload_token = {}
    inicio_desta = payload_token.get("sli")
    if inicio_desta is None:
        usuario.sessoes_revogadas_em = datetime.now(timezone.utc)
    else:
        usuario.sessoes_revogadas_em = datetime.fromtimestamp(
            float(inicio_desta), tz=timezone.utc
        )
    db.commit()

    # O detalhe registra o ATO, nunca o valor — mesma regra do endpoint do
    # Admin e do scripts/criar_admin.
    registrar_auditoria(
        db, usuario, AcaoAuditoria.USUARIO_EDITAR, f"usuario:{usuario.id}",
        detalhe="senha trocada pelo proprio usuario",
    )
