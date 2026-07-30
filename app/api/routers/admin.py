"""
routers/admin.py
================

Endpoints restritos ao AdminGlobal:

    - visao de custo de IA (P0.12), somente leitura;
    - cadastro de clientes e projetos (P1.6 fatia 1 / RF-002).

Por que o painel de custo e somente leitura
-------------------------------------------
O teto e a tabela de precos sao configuracao de AMBIENTE, nao de cliente —
restricao registrada com o RF-052 (v1.7 §3.3): configuracao por cliente
multiplicaria a matriz de teste e ampliaria a superficie de vazamento. Isso
vale mesmo agora que existe tela de administracao: cadastro de cliente e uma
coisa, credencial e limite de gasto do ambiente sao outra.

O que o painel de custo deliberadamente NAO e
---------------------------------------------
Nao e o saldo da conta do fornecedor. E a soma das nossas estimativas, e a
resposta pode divergir da fatura — se divergir, a fatura esta certa. O texto
que a tela exibe diz isso, porque um numero de dinheiro sem essa ressalva vira
"saldo" na cabeca de quem le.
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin
from app.db.database import get_db
from app.core.security import gerar_hash_senha
from app.db.models import (
    AcaoAuditoria,
    Cliente,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    Usuario,
    UsuarioProjeto,
)
from app.services import custos
from app.services.auditoria import registrar as registrar_auditoria

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["Administracao"])


class ProvedorCusto(BaseModel):
    provedor: str
    ativo: bool
    teto_usd: float | None
    consumido_usd: float
    restante_usd: float | None
    percentual: float | None
    revisoes: int
    revisoes_sem_preco: int
    estado: str


class RevisaoCusto(BaseModel):
    id: int
    arquivo: str
    data: datetime
    provedor: str | None
    modelo: str | None
    tokens: int | None
    custo_usd: float | None


class PainelCustos(BaseModel):
    mes: str
    provedor_ativo: str
    limiar_alerta: float
    precos_configurados: int
    provedores: list[ProvedorCusto]
    ultimas_revisoes: list[RevisaoCusto]
    aviso: str


@router.get("/custos", response_model=PainelCustos)
def painel_custos(
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> PainelCustos:
    """
    Consumo de IA do mes corrente, por provedor, com o teto configurado.

    Restrito ao AdminGlobal: custo agregado da operacao nao e informacao de
    revisor, e o painel mostra nomes de arquivo de todos os clientes.
    """
    from app.services.ia import provedor_configurado

    agora = datetime.now(timezone.utc)
    ativo = provedor_configurado()

    avaliacoes = custos.avaliar_todos(db, agora)

    # As ultimas revisoes COM consumo medido. As anteriores ao P0.12 tem tudo
    # nulo e sairiam como linhas vazias, sugerindo custo zero onde ha apenas
    # ausencia de medicao.
    linhas = db.execute(
        select(RevisaoSCORM)
        .where(RevisaoSCORM.ia_provedor.isnot(None))
        .order_by(desc(RevisaoSCORM.data_criacao))
        .limit(20)
    ).scalars().all()

    def tokens_de(r: RevisaoSCORM) -> int | None:
        partes = [
            r.ia_tokens_entrada, r.ia_tokens_saida,
            r.ia_tokens_cache_leitura, r.ia_tokens_cache_escrita,
        ]
        return sum(p or 0 for p in partes) if any(p is not None for p in partes) else None

    return PainelCustos(
        mes=agora.strftime("%Y-%m"),
        provedor_ativo=ativo,
        limiar_alerta=custos.LIMIAR_ALERTA,
        precos_configurados=len(custos.tabela_precos()),
        provedores=[
            ProvedorCusto(
                provedor=a.provedor,
                ativo=a.provedor == ativo,
                teto_usd=a.teto_usd,
                consumido_usd=round(a.consumido_usd, 4),
                restante_usd=None if a.restante_usd is None else round(a.restante_usd, 4),
                percentual=None if a.percentual is None else round(a.percentual, 1),
                revisoes=a.revisoes,
                revisoes_sem_preco=a.revisoes_sem_preco,
                estado=a.estado,
            )
            for a in avaliacoes
        ],
        ultimas_revisoes=[
            RevisaoCusto(
                id=r.id,
                arquivo=r.nome_arquivo_original,
                data=r.data_criacao,
                provedor=r.ia_provedor,
                modelo=r.ia_modelo,
                tokens=tokens_de(r),
                custo_usd=None if r.ia_custo_usd is None else round(r.ia_custo_usd, 4),
            )
            for r in linhas
        ],
        aviso=(
            "Estimativa calculada a partir dos tokens registrados e da tabela de "
            "precos configurada — nao e o saldo da conta do fornecedor. Se "
            "divergir da fatura, a fatura esta correta."
        ),
    )


# ---------------------------------------------------------------------------
# Cadastro de clientes e projetos (P1.6 fatia 1 / RF-002)
# ---------------------------------------------------------------------------
# Por que nao existe DELETE em nenhum dos dois
# --------------------------------------------
# Cliente e projeto sao referenciados por revisoes, regras, criterios e trilha
# de auditoria — varios com `ondelete="RESTRICT"`, justamente para que um
# cadastro nao apague historico. Desativar (`is_active=False`) e a operacao
# correta: some das telas de trabalho e continua explicando os relatorios
# antigos. Um DELETE aqui ou falharia com erro de chave estrangeira (confuso
# para quem so queria remover da lista) ou destruiria a rastreabilidade que o
# RF-041 existe para garantir.


def _limpar_nome(valor: str) -> str:
    """Nome sem espaco sobrando: ' Caixa ' e 'Caixa' sao o mesmo cliente."""
    limpo = " ".join(valor.split())
    if len(limpo) < 2:
        raise ValueError("informe um nome com pelo menos 2 caracteres")
    return limpo


class ClienteEntrada(BaseModel):
    nome: str = Field(min_length=1, max_length=255)

    @field_validator("nome")
    @classmethod
    def _normalizar(cls, v: str) -> str:
        return _limpar_nome(v)


class ClienteEdicao(BaseModel):
    nome: str | None = None
    is_active: bool | None = None

    @field_validator("nome")
    @classmethod
    def _normalizar(cls, v: str | None) -> str | None:
        return None if v is None else _limpar_nome(v)


class ClienteSaida(BaseModel):
    id: int
    nome: str
    is_active: bool
    projetos: int
    projetos_ativos: int


class ProjetoEntrada(BaseModel):
    cliente_id: int
    nome: str = Field(min_length=1, max_length=255)

    @field_validator("nome")
    @classmethod
    def _normalizar(cls, v: str) -> str:
        return _limpar_nome(v)


class ProjetoEdicao(BaseModel):
    nome: str | None = None
    is_active: bool | None = None

    @field_validator("nome")
    @classmethod
    def _normalizar(cls, v: str | None) -> str | None:
        return None if v is None else _limpar_nome(v)


class ProjetoSaida(BaseModel):
    id: int
    nome: str
    cliente_id: int
    cliente_nome: str
    cliente_ativo: bool
    is_active: bool
    revisoes: int


def _conflito(entidade: str, nome: str) -> HTTPException:
    """
    409 com mensagem util no lugar de 500 por violacao de UNIQUE.

    `clientes.nome` e `(cliente_id, nome)` de projeto sao unicos no banco. Sem
    este tratamento, cadastrar um nome repetido devolveria erro interno — e o
    Admin nao teria como saber que o problema era apenas o nome ja existir.
    """
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=f"Ja existe {entidade} com o nome '{nome}'.",
    )


def _contar_projetos(db: Session, cliente_id: int) -> tuple[int, int]:
    total = db.execute(
        select(func.count(ProjetoCurso.id)).where(
            ProjetoCurso.cliente_id == cliente_id
        )
    ).scalar_one()
    ativos = db.execute(
        select(func.count(ProjetoCurso.id)).where(
            ProjetoCurso.cliente_id == cliente_id,
            ProjetoCurso.is_active.is_(True),
        )
    ).scalar_one()
    return int(total), int(ativos)


def _cliente_saida(db: Session, cliente: Cliente) -> ClienteSaida:
    total, ativos = _contar_projetos(db, cliente.id)
    return ClienteSaida(
        id=cliente.id, nome=cliente.nome, is_active=cliente.is_active,
        projetos=total, projetos_ativos=ativos,
    )


def _projeto_saida(db: Session, projeto: ProjetoCurso) -> ProjetoSaida:
    cliente = db.get(Cliente, projeto.cliente_id)
    revisoes = db.execute(
        select(func.count(RevisaoSCORM.id)).where(
            RevisaoSCORM.projeto_id == projeto.id
        )
    ).scalar_one()
    return ProjetoSaida(
        id=projeto.id, nome=projeto.nome, cliente_id=cliente.id,
        cliente_nome=cliente.nome, cliente_ativo=cliente.is_active,
        is_active=projeto.is_active, revisoes=int(revisoes),
    )


@router.get("/clientes", response_model=list[ClienteSaida])
def listar_clientes(
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> list[ClienteSaida]:
    """
    Clientes com a contagem de projetos, INCLUSIVE os desativados.

    A lista do Admin nao filtra inativos de proposito: reativar um cliente
    exige encontra-lo, e uma tela que so mostra ativos transforma "desativar"
    numa exclusao sem volta pela interface.
    """
    clientes = db.execute(select(Cliente).order_by(Cliente.nome)).scalars().all()
    return [_cliente_saida(db, c) for c in clientes]


@router.post("/clientes", response_model=ClienteSaida, status_code=201)
def criar_cliente(
    dados: ClienteEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> ClienteSaida:
    cliente = Cliente(nome=dados.nome)
    db.add(cliente)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _conflito("um cliente", dados.nome)
    db.refresh(cliente)

    registrar_auditoria(
        db, admin, AcaoAuditoria.CLIENTE_CRIAR, f"cliente:{cliente.id}",
        detalhe=f"nome='{cliente.nome}'",
    )
    return _cliente_saida(db, cliente)


@router.patch("/clientes/{cliente_id}", response_model=ClienteSaida)
def editar_cliente(
    cliente_id: int,
    dados: ClienteEdicao,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> ClienteSaida:
    """
    Renomeia e/ou (des)ativa um cliente.

    Desativar um cliente TIRA os projetos dele de circulacao — quem garante
    isso e `validar_acesso_projeto`, que passou a conferir o cliente junto com
    o projeto nesta mesma fatia. Antes, desativar um cliente nao impedia upload
    nenhum: o Admin acreditava ter encerrado o cliente e o sistema seguia
    aceitando conteudo e gastando IA em nome dele.
    """
    cliente = db.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente nao encontrado.")

    mudancas: list[str] = []
    if dados.nome is not None and dados.nome != cliente.nome:
        mudancas.append(f"nome '{cliente.nome}' -> '{dados.nome}'")
        cliente.nome = dados.nome
    if dados.is_active is not None and dados.is_active != cliente.is_active:
        mudancas.append("ativado" if dados.is_active else "desativado")
        cliente.is_active = dados.is_active

    # Requisicao sem mudanca real nao vira registro de auditoria: uma trilha
    # cheia de "editou (nada)" esconde as edicoes que importam.
    if mudancas:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise _conflito("um cliente", dados.nome or cliente.nome)
        registrar_auditoria(
            db, admin, AcaoAuditoria.CLIENTE_EDITAR, f"cliente:{cliente.id}",
            detalhe="; ".join(mudancas),
        )
    else:
        db.rollback()

    return _cliente_saida(db, cliente)


@router.get("/projetos", response_model=list[ProjetoSaida])
def listar_projetos(
    cliente_id: int | None = None,
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> list[ProjetoSaida]:
    """Projetos, opcionalmente de um cliente so. Inclui inativos (ver acima)."""
    consulta = (
        select(ProjetoCurso)
        .join(Cliente, Cliente.id == ProjetoCurso.cliente_id)
        .order_by(Cliente.nome, ProjetoCurso.nome)
    )
    if cliente_id is not None:
        consulta = consulta.where(ProjetoCurso.cliente_id == cliente_id)
    projetos = db.execute(consulta).scalars().all()
    return [_projeto_saida(db, p) for p in projetos]


@router.post("/projetos", response_model=ProjetoSaida, status_code=201)
def criar_projeto(
    dados: ProjetoEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> ProjetoSaida:
    cliente = db.get(Cliente, dados.cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente nao encontrado.")
    # Projeto novo em cliente desativado ja nasceria inacessivel — o
    # `validar_acesso_projeto` recusaria pelo cliente inativo. Recusar aqui,
    # com o motivo, evita o cadastro fantasma que "sumiu" sem explicacao.
    if not cliente.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"O cliente '{cliente.nome}' esta desativado. "
                "Reative-o antes de criar projetos."
            ),
        )

    projeto = ProjetoCurso(cliente_id=cliente.id, nome=dados.nome)
    db.add(projeto)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise _conflito("um projeto deste cliente", dados.nome)
    db.refresh(projeto)

    registrar_auditoria(
        db, admin, AcaoAuditoria.PROJETO_CRIAR, f"projeto:{projeto.id}",
        detalhe=f"cliente='{cliente.nome}'; nome='{projeto.nome}'",
    )
    return _projeto_saida(db, projeto)


@router.patch("/projetos/{projeto_id}", response_model=ProjetoSaida)
def editar_projeto(
    projeto_id: int,
    dados: ProjetoEdicao,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> ProjetoSaida:
    projeto = db.get(ProjetoCurso, projeto_id)
    if projeto is None:
        raise HTTPException(status_code=404, detail="Projeto nao encontrado.")

    mudancas: list[str] = []
    if dados.nome is not None and dados.nome != projeto.nome:
        mudancas.append(f"nome '{projeto.nome}' -> '{dados.nome}'")
        projeto.nome = dados.nome
    if dados.is_active is not None and dados.is_active != projeto.is_active:
        mudancas.append("ativado" if dados.is_active else "desativado")
        projeto.is_active = dados.is_active

    if mudancas:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise _conflito("um projeto deste cliente", dados.nome or projeto.nome)
        registrar_auditoria(
            db, admin, AcaoAuditoria.PROJETO_EDITAR, f"projeto:{projeto.id}",
            detalhe="; ".join(mudancas),
        )
    else:
        db.rollback()

    return _projeto_saida(db, projeto)


# ---------------------------------------------------------------------------
# Cadastro de usuarios e vinculos com projeto (P1.6 fatia 2 / RF-002)
# ---------------------------------------------------------------------------
# Duas travas de seguranca que este bloco implementa, e o motivo de cada uma:
#
#   1. Ninguem edita o proprio papel nem se desativa. Um Admin que se rebaixa
#      por engano perde o acesso a tela que desfaria o engano — so um script no
#      servidor recuperaria, que e exatamente o que o P1.6 existe para eliminar.
#   2. O ultimo Admin ativo nao pode ser rebaixado nem desativado. Sem isso, o
#      sistema fica sem nenhum administrador e o cadastro inteiro vira
#      inalcancavel pela interface.
#
# Senha nunca aparece em resposta, em log ou na trilha de auditoria. O detalhe
# auditado e "senha redefinida", nunca o valor.
SENHA_MINIMA = 8


def _limpar_email(valor: str) -> str:
    """
    Normaliza o e-mail: sem espacos e em minusculas.

    `Igor@Revvo.com.br` e `igor@revvo.com.br` sao a mesma pessoa. Sem
    normalizar, os dois seriam cadastraveis e o login com um deles falharia de
    forma inexplicavel para quem tentasse com o outro.
    """
    limpo = valor.strip().lower()
    # Validacao proposital simples: sem dependencia nova (`email-validator` nao
    # esta instalado, e a decisao de nao acrescentar dependencia so para isso e
    # a mesma do P5.1/P5.2). O que importa aqui e recusar erro grosseiro; a
    # prova real de que o e-mail existe seria mandar mensagem, que e o P1.8.
    if limpo.count("@") != 1 or " " in limpo:
        raise ValueError("informe um e-mail valido")
    usuario_parte, _, dominio = limpo.partition("@")
    if not usuario_parte or "." not in dominio or dominio.startswith("."):
        raise ValueError("informe um e-mail valido")
    return limpo


def _validar_senha(valor: str) -> str:
    if len(valor) < SENHA_MINIMA:
        raise ValueError(f"a senha precisa de pelo menos {SENHA_MINIMA} caracteres")
    return valor


class UsuarioEntrada(BaseModel):
    email: str
    senha: str
    role: RoleUsuario

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _limpar_email(v)

    @field_validator("senha")
    @classmethod
    def _senha(cls, v: str) -> str:
        return _validar_senha(v)


class UsuarioEdicao(BaseModel):
    role: RoleUsuario | None = None
    is_active: bool | None = None
    senha: str | None = None

    @field_validator("senha")
    @classmethod
    def _senha(cls, v: str | None) -> str | None:
        return None if v is None else _validar_senha(v)


class UsuarioSaida(BaseModel):
    id: int
    email: str
    role: str
    is_active: bool
    projetos: int


class VinculoEntrada(BaseModel):
    projeto_id: int


class VinculoSaida(BaseModel):
    projeto_id: int
    projeto_nome: str
    cliente_nome: str
    projeto_ativo: bool
    cliente_ativo: bool


def _usuario_saida(db: Session, usuario: Usuario) -> UsuarioSaida:
    vinculos = db.execute(
        select(func.count(UsuarioProjeto.projeto_id)).where(
            UsuarioProjeto.usuario_id == usuario.id
        )
    ).scalar_one()
    return UsuarioSaida(
        id=usuario.id, email=usuario.email, role=usuario.role.value,
        is_active=usuario.is_active, projetos=int(vinculos),
    )


def _admins_ativos(db: Session, exceto: int | None = None) -> int:
    consulta = select(func.count(Usuario.id)).where(
        Usuario.role == RoleUsuario.ADMIN_GLOBAL, Usuario.is_active.is_(True)
    )
    if exceto is not None:
        consulta = consulta.where(Usuario.id != exceto)
    return int(db.execute(consulta).scalar_one())


@router.get("/usuarios", response_model=list[UsuarioSaida])
def listar_usuarios(
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> list[UsuarioSaida]:
    """Usuarios com a contagem de projetos vinculados, inclusive inativos."""
    usuarios = db.execute(select(Usuario).order_by(Usuario.email)).scalars().all()
    return [_usuario_saida(db, u) for u in usuarios]


@router.get("/papeis", response_model=list[str])
def listar_papeis(_admin: Usuario = Depends(get_current_admin)) -> list[str]:
    """
    Papeis disponiveis, lidos do enum.

    A tela NAO tem a lista escrita nela: um papel novo aparece no formulario
    assim que existir no modelo. E o maximo de "papel e dado" que faz sentido
    hoje — ver a analise na v1.9 §2.1.
    """
    return [papel.value for papel in RoleUsuario]


@router.post("/usuarios", response_model=UsuarioSaida, status_code=201)
def criar_usuario(
    dados: UsuarioEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> UsuarioSaida:
    usuario = Usuario(
        email=dados.email,
        senha_hash=gerar_hash_senha(dados.senha),
        role=dados.role,
        is_active=True,
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ja existe um usuario com o e-mail '{dados.email}'.",
        )
    db.refresh(usuario)

    # A senha NAO entra no detalhe. A trilha registra que o usuario foi criado
    # e com que papel — o valor da credencial nunca.
    registrar_auditoria(
        db, admin, AcaoAuditoria.USUARIO_CRIAR, f"usuario:{usuario.id}",
        detalhe=f"email='{usuario.email}'; papel='{usuario.role.value}'",
    )
    return _usuario_saida(db, usuario)


@router.patch("/usuarios/{usuario_id}", response_model=UsuarioSaida)
def editar_usuario(
    usuario_id: int,
    dados: UsuarioEdicao,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> UsuarioSaida:
    """
    Troca papel, ativa/desativa e redefine senha.

    As duas travas do cabecalho deste bloco sao aplicadas aqui, ANTES de
    qualquer escrita.
    """
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="Usuario nao encontrado.")

    mudaria_papel = dados.role is not None and dados.role != usuario.role
    mudaria_estado = dados.is_active is not None and dados.is_active != usuario.is_active

    # Trava 1: nao se auto-rebaixar nem se auto-desativar.
    if usuario.id == admin.id and (mudaria_papel or mudaria_estado):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Voce nao pode alterar o proprio papel nem se desativar. "
                "Peca a outro administrador."
            ),
        )

    # Trava 2: o sistema nao pode ficar sem nenhum Admin ativo.
    perderia_admin = usuario.role == RoleUsuario.ADMIN_GLOBAL and usuario.is_active and (
        (mudaria_papel and dados.role != RoleUsuario.ADMIN_GLOBAL)
        or (mudaria_estado and dados.is_active is False)
    )
    if perderia_admin and _admins_ativos(db, exceto=usuario.id) == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Este e o unico administrador ativo. Promova outro usuario "
                "antes de rebaixar ou desativar este."
            ),
        )

    mudancas: list[str] = []
    if mudaria_papel:
        mudancas.append(f"papel '{usuario.role.value}' -> '{dados.role.value}'")
        usuario.role = dados.role
    if mudaria_estado:
        mudancas.append("ativado" if dados.is_active else "desativado")
        usuario.is_active = dados.is_active
    if dados.senha is not None:
        usuario.senha_hash = gerar_hash_senha(dados.senha)
        mudancas.append("senha redefinida")

    if mudancas:
        db.commit()
        registrar_auditoria(
            db, admin, AcaoAuditoria.USUARIO_EDITAR, f"usuario:{usuario.id}",
            detalhe="; ".join(mudancas),
        )
    else:
        db.rollback()

    return _usuario_saida(db, usuario)


@router.get("/usuarios/{usuario_id}/projetos", response_model=list[VinculoSaida])
def listar_vinculos(
    usuario_id: int,
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> list[VinculoSaida]:
    if db.get(Usuario, usuario_id) is None:
        raise HTTPException(status_code=404, detail="Usuario nao encontrado.")

    linhas = db.execute(
        select(ProjetoCurso, Cliente)
        .join(Cliente, Cliente.id == ProjetoCurso.cliente_id)
        .join(UsuarioProjeto, UsuarioProjeto.projeto_id == ProjetoCurso.id)
        .where(UsuarioProjeto.usuario_id == usuario_id)
        .order_by(Cliente.nome, ProjetoCurso.nome)
    ).all()
    return [
        VinculoSaida(
            projeto_id=p.id, projeto_nome=p.nome, cliente_nome=c.nome,
            projeto_ativo=p.is_active, cliente_ativo=c.is_active,
        )
        for p, c in linhas
    ]


@router.post("/usuarios/{usuario_id}/projetos", response_model=list[VinculoSaida],
             status_code=201)
def vincular_projeto(
    usuario_id: int,
    dados: VinculoEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> list[VinculoSaida]:
    """
    Da a um usuario acesso a um projeto (RF-003).

    O vinculo e o que separa "existe no sistema" de "ve o conteudo deste
    cliente": qualquer papel diferente de AdminGlobal precisa dele. Por isso
    vincular e auditado como acao propria, e nao como edicao de usuario.
    """
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="Usuario nao encontrado.")
    projeto = db.get(ProjetoCurso, dados.projeto_id)
    if projeto is None:
        raise HTTPException(status_code=404, detail="Projeto nao encontrado.")

    ja_existe = db.get(UsuarioProjeto, (usuario_id, dados.projeto_id))
    if ja_existe is not None:
        # Idempotente de proposito: repetir o vinculo nao e erro do Admin, e o
        # estado final e o pedido. Nao vira registro novo de auditoria.
        return listar_vinculos(usuario_id, db, admin)

    db.add(UsuarioProjeto(usuario_id=usuario_id, projeto_id=dados.projeto_id))
    db.commit()

    registrar_auditoria(
        db, admin, AcaoAuditoria.USUARIO_VINCULAR, f"usuario:{usuario_id}",
        detalhe=f"vinculado ao projeto '{projeto.nome}' (id={projeto.id})",
    )
    return listar_vinculos(usuario_id, db, admin)


@router.delete("/usuarios/{usuario_id}/projetos/{projeto_id}",
               response_model=list[VinculoSaida])
def desvincular_projeto(
    usuario_id: int,
    projeto_id: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> list[VinculoSaida]:
    """
    Tira o acesso de um usuario a um projeto.

    Aqui o DELETE e correto — diferente de cliente e projeto (fatia 1). O
    vinculo nao e historico: e uma permissao vigente, e revoga-la nao apaga
    nenhuma revisao, apontamento ou trilha. O que fica registrado e a
    revogacao, na auditoria.
    """
    vinculo = db.get(UsuarioProjeto, (usuario_id, projeto_id))
    if vinculo is None:
        raise HTTPException(status_code=404, detail="Vinculo nao encontrado.")

    projeto = db.get(ProjetoCurso, projeto_id)
    db.delete(vinculo)
    db.commit()

    registrar_auditoria(
        db, admin, AcaoAuditoria.USUARIO_VINCULAR, f"usuario:{usuario_id}",
        detalhe=(
            f"DESvinculado do projeto "
            f"'{projeto.nome if projeto else projeto_id}' (id={projeto_id})"
        ),
    )
    return listar_vinculos(usuario_id, db, admin)
