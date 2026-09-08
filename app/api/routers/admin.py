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

import json
import logging
import os
import tempfile
import uuid
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin
from app.db.database import get_db
from app.core.security import gerar_hash_senha
from app.db.models import (
    AcaoAuditoria,
    CategoriaApontamento,
    Cliente,
    ConfiguracaoIA,
    CriterioQualidade,
    GuiaEstilo,
    PaletaMarca,
    ProjetoCurso,
    EscopoApontamento,
    RegraCandidata,
    RegraEstilo,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusCandidata,
    StatusGuia,
    TipoRegra,
    Usuario,
    UsuarioProjeto,
)
from app.core.erros import ErroFornecedorIA
from app.services import config_ia as svc_config_ia
from app.services import custos
from app.services import ia as svc_ia
from app.services import criterios as svc_criterios
from app.services import guias as svc_guias
from app.services import marca as svc_marca
from app.services import regras as svc_regras
from app.services.auditoria import registrar as registrar_auditoria
from app.services.regras import _nivel_regra, _obter_regras_ativas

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


class PiorCasoRevisao(BaseModel):
    # `usd` e NULAVEL desde o A6 (2026-09-01): quando o modelo configurado nao
    # esta em `IA_PRECOS_USD`, o pior caso e NAO ESTIMAVEL — e nulo aqui e a
    # unica resposta honesta. Zero diria "cabe no teto" sobre o que ninguem
    # consegue estimar, que e o defeito que o A6 existe para fechar. Foi a CI
    # que pegou a outra metade disto: ela roda sem `.env`, entao TODO modelo
    # fica sem preco, e o `round()` deste endpoint estourava 500.
    """O teto de UMA revisao com a configuracao atual (P1.2).

    Existe porque o teto do OPS-1 e MENSAL e so age DEPOIS: ele bloqueia o
    proximo upload quando o mes ja estourou, e nao impede que uma unica
    revisao consuma o mes de uma vez. Com a revisao dupla (28/08) este
    numero DOBROU e nada o mostrava.
    """

    usd: float | None
    lotes_texto: int
    passadas: int
    chamadas_texto: int
    telas: int
    chamadas_visual: int
    parecer: bool
    resumo: str
    aviso: str


class PainelCustos(BaseModel):
    mes: str
    provedor_ativo: str
    limiar_alerta: float
    precos_configurados: int
    provedores: list[ProvedorCusto]
    ultimas_revisoes: list[RevisaoCusto]
    pior_caso: PiorCasoRevisao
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
    # Coerencia da configuracao de IA (2026-09-08). Vai no `aviso` que a tela
    # JA renderiza com `textContent`, e nao num campo novo: campo novo pediria
    # id novo, classe nova (o gerador de CSS e tabela fixa) e `innerHTML`, tres
    # superficies para uma frase. O aviso e ACRESCENTADO, nao substituido — a
    # ressalva de "estimativa, nao saldo" continua sendo a primeira coisa que
    # quem abre o painel precisa ler.
    coerencia = custos.conferir_provedor_unico(db)
    # Lido a cada requisicao, e nao no import: `IA_PASSADAS_TEXTO` e a
    # alavanca de quem opera e muda sem reiniciar o worker — um valor
    # congelado no import faria o painel mostrar a configuracao de ontem.
    pior = custos.pior_caso_por_revisao()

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
        pior_caso=PiorCasoRevisao(
            usd=None if pior.usd is None else round(pior.usd, 2),
            lotes_texto=pior.lotes_texto,
            passadas=pior.passadas,
            chamadas_texto=pior.chamadas_texto,
            telas=pior.telas,
            chamadas_visual=pior.chamadas_visual,
            parecer=pior.parecer,
            resumo=pior.resumo,
            aviso=(
                "Isto e um TETO, nao uma previsao e nao uma cobranca: com esta "
                "configuracao, nenhuma revisao passa deste valor. A revisao "
                "tipica custa uma fracao dele, porque quase nenhum material "
                "enche todos os lotes permitidos. O teto MENSAL continua sendo "
                "quem bloqueia."
            ),
        ),
        aviso=(
            "Estimativa calculada a partir dos tokens registrados e da tabela de "
            "precos configurada — nao e o saldo da conta do fornecedor. Se "
            "divergir da fatura, a fatura esta correta."
            + (f" {coerencia['aviso']}" if coerencia["aviso"] else "")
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


# ---------------------------------------------------------------------------
# Excluir catalogo VAZIO (2026-09-08)
# ---------------------------------------------------------------------------
# Por que isto nasceu, e por que so agora
# ---------------------------------------
# Ate hoje nao havia DELETE de cliente nem de projeto, e a razao registrada em
# julho continua boa: desativar preserva o historico, e apagar um cliente com
# revisoes destruiria a trilha do que foi entregue a ele.
#
# O que mudou foi a porta de ENTRADA. Desde 2026-09-07 qualquer revisor cria
# cliente e projeto digitando o nome na tela de envio — decisao do responsavel
# ("nao pode ficar so em cima de mim"), e ela esta certa. Mas ela abriu uma
# entrada de lixo sem criar a saida: erro de digitacao vira cliente
# permanente. Em 08/09 o responsavel encontrou no servidor um
# "ZZ TESTE - apagar" que ele nao criou, que ninguem usa, e que so podia ser
# desativado. E o caso vai se repetir: "GOl", "Arcelor Mittal" contra
# "ArcelorMittal", teste de alguem.
#
# Desativar resolve para o REVISOR — a tela de envio filtra inativo dos dois
# lados (cliente e projeto). Nao resolve para o Admin, que segue vendo a linha
# para sempre.
#
# A guarda E o desenho, nao um detalhe
# ------------------------------------
# Estes endpoints apagam **somente catalogo vazio**, e recusam com 409 dizendo
# o que esta pendurado:
#
#   - **revisao**: a mais importante. O proprio banco recusaria, por
#     `ondelete="RESTRICT"` em `revisoes_scorm.projeto_id` — mas um 409
#     explicado e melhor que um IntegrityError virando 500 na tela;
#   - **regra, criterio, guia ou paleta**: catalogo de verdade. Apagar um
#     cliente com 33 regras porque alguem clicou no lugar errado seria pior
#     que nao ter o botao.
#
# Sobrando so o vazio, os projetos vazios saem junto com o cliente — por
# exclusao EXPLICITA e nao pelo `ondelete="CASCADE"` da coluna, pelo motivo
# que esta no corpo de `excluir_cliente`. E exatamente o caso do "ZZ TESTE".
#
# A trilha, e a divida declarada
# ------------------------------
# A auditoria e gravada com `CLIENTE_EDITAR`/`PROJETO_EDITAR` e o detalhe
# comecando por "EXCLUIDO". Uma acao propria (`cliente.excluir`) exigiria
# migracao que RECRIA `logs_auditoria`: o enum e um CHECK, e mexer no
# vocabulario recria a tabela (foi assim na `77b8955661a3`). Isso e mudanca de
# esquema, e ela nao entra na vespera de um lancamento por causa de um rotulo.
# A divida fica escrita: quem auditar exclusao filtra `*.editar` e le o
# detalhe. Promover a acao propria e fatia de depois de 09/09.


def _bloqueios_do_projeto(db: Session, projeto: ProjetoCurso) -> list[str]:
    """O que impede apagar ESTE projeto. Lista vazia = pode."""
    checagens = (
        ("revisao(oes)", RevisaoSCORM, {"projeto_id": projeto.id}),
        ("regra(s) de estilo", RegraEstilo, {"projeto_id": projeto.id}),
        ("criterio(s) de qualidade", CriterioQualidade, {"projeto_id": projeto.id}),
        ("guia(s) de estilo", GuiaEstilo, {"projeto_id": projeto.id}),
        ("paleta(s) de marca", PaletaMarca, {"projeto_id": projeto.id}),
    )
    bloqueios = []
    for rotulo, modelo, filtros in checagens:
        n = db.query(modelo).filter_by(**filtros).count()
        if n:
            bloqueios.append(f"{n} {rotulo}")
    return bloqueios


def _bloqueios_do_cliente(db: Session, cliente: Cliente) -> list[str]:
    """
    O que impede apagar ESTE cliente. Lista vazia = pode.

    As revisoes sao contadas pelos PROJETOS do cliente: nao ha
    `revisoes_scorm.cliente_id`, e contar so o que pende direto do cliente
    deixaria passar o caso que mais importa.
    """
    ids_projetos = [
        p.id for p in db.query(ProjetoCurso).filter_by(cliente_id=cliente.id).all()
    ]
    bloqueios = []
    if ids_projetos:
        n = (
            db.query(RevisaoSCORM)
            .filter(RevisaoSCORM.projeto_id.in_(ids_projetos))
            .count()
        )
        if n:
            bloqueios.append(f"{n} revisao(oes) nos projetos deste cliente")
    for rotulo, modelo in (
        ("regra(s) de estilo", RegraEstilo),
        ("criterio(s) de qualidade", CriterioQualidade),
        ("guia(s) de estilo", GuiaEstilo),
        ("paleta(s) de marca", PaletaMarca),
    ):
        n = db.query(modelo).filter_by(cliente_id=cliente.id).count()
        if n:
            bloqueios.append(f"{n} {rotulo}")
    return bloqueios


@router.delete("/clientes/{cliente_id}", status_code=204)
def excluir_cliente(
    cliente_id: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> None:
    """
    Apaga um cliente SEM catalogo e SEM revisao. Ver o cabecalho da secao.

    404 para inexistente, 409 com a lista do que pende quando nao esta vazio.
    Os projetos vazios saem junto, pelo CASCADE.
    """
    cliente = db.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="Cliente nao encontrado.")

    bloqueios = _bloqueios_do_cliente(db, cliente)
    if bloqueios:
        raise HTTPException(
            status_code=409,
            detail=(
                f"O cliente '{cliente.nome}' nao esta vazio: "
                + ", ".join(bloqueios)
                + ". Exclusao apaga apenas catalogo vazio — para tirar de "
                "circulacao sem perder historico, desative."
            ),
        )

    nome = cliente.nome
    quantos = db.query(ProjetoCurso).filter_by(cliente_id=cliente.id).count()
    # Os projetos saem EXPLICITAMENTE, e nao pelo CASCADE do banco. Motivo
    # medido: `db.delete(cliente)` faz o ORM tentar `UPDATE projetos_cursos
    # SET cliente_id = NULL`, porque o relacionamento nao declara
    # `passive_deletes` — e a coluna e NOT NULL, entao o resultado e um
    # IntegrityError em vez da exclusao. Apagar em duas etapas e mais legivel
    # que configurar o relacionamento, e diz na propria leitura o que acontece
    # com os projetos.
    db.query(ProjetoCurso).filter_by(cliente_id=cliente.id).delete()
    db.delete(cliente)
    db.commit()
    registrar_auditoria(
        db, admin, AcaoAuditoria.CLIENTE_EDITAR, f"cliente:{cliente_id}",
        detalhe=(
            f"EXCLUIDO: cliente '{nome}' e {quantos} projeto(s) vazio(s). "
            "Nao havia revisao, regra, criterio, guia nem paleta."
        ),
    )


@router.delete("/projetos/{projeto_id}", status_code=204)
def excluir_projeto(
    projeto_id: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> None:
    """
    Apaga um projeto SEM catalogo proprio e SEM revisao.

    O cliente fica: apagar o cliente por causa de um projeto vazio seria
    apagar o que o resto da equipe usa.
    """
    projeto = db.get(ProjetoCurso, projeto_id)
    if projeto is None:
        raise HTTPException(status_code=404, detail="Projeto nao encontrado.")

    bloqueios = _bloqueios_do_projeto(db, projeto)
    if bloqueios:
        raise HTTPException(
            status_code=409,
            detail=(
                f"O projeto '{projeto.nome}' nao esta vazio: "
                + ", ".join(bloqueios)
                + ". Exclusao apaga apenas projeto vazio — para tirar de "
                "circulacao sem perder historico, desative."
            ),
        )

    nome = projeto.nome
    db.delete(projeto)
    db.commit()
    registrar_auditoria(
        db, admin, AcaoAuditoria.PROJETO_EDITAR, f"projeto:{projeto_id}",
        detalhe=(
            f"EXCLUIDO: projeto '{nome}'. Nao havia revisao, regra, criterio, "
            "guia nem paleta."
        ),
    )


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
        # EST-1 (2026-09-01): redefinir a senha de alguem derruba as sessoes
        # DESSA pessoa. Este e o fluxo de conta comprometida — o admin troca
        # a senha justamente porque a antiga vazou —, e ate esta data a troca
        # nao alcancava quem ja estava dentro com token valido.
        #
        # Aqui o corte e "agora" e nao um `sli`, ao contrario do
        # `POST /auth/senha`: quem revoga e OUTRA pessoa, entao nao ha sessao
        # a preservar. Todas caem, inclusive uma iniciada neste segundo.
        usuario.sessoes_revogadas_em = datetime.now(timezone.utc)
        mudancas.append("senha redefinida (sessoes revogadas)")

    if mudancas:
        db.commit()
        registrar_auditoria(
            db, admin, AcaoAuditoria.USUARIO_EDITAR, f"usuario:{usuario.id}",
            detalhe="; ".join(mudancas),
        )
    else:
        db.rollback()

    return _usuario_saida(db, usuario)


@router.post("/usuarios/{usuario_id}/revogar-sessoes",
             response_model=UsuarioSaida)
def revogar_sessoes(
    usuario_id: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> UsuarioSaida:
    """
    Derruba TODAS as sessoes abertas de um usuario (EST-1, 2026-09-01).

    Por que existe. O veredito do release de 31/08 dizia que a alavanca
    contra um token vazado existia — desativar a conta tem efeito imediato,
    porque o `Usuario` e relido do banco a cada requisicao — e que faltava
    saber que era preciso puxa-la. O problema daquela alavanca e ser a UNICA:
    ela derruba o atacante e a pessoa junto, e a pessoa fica sem trabalhar
    ate alguem reativar a conta. Numa suspeita (notebook perdido, sessao
    aberta num computador emprestado) o custo de agir era alto demais para o
    tamanho da suspeita, e o resultado previsivel e ninguem agir.

    Isto e a alavanca proporcional: as sessoes caem, a conta continua ativa,
    a pessoa faz login de novo e segue. Custo de agir quase zero — que e a
    condicao para alguem agir na duvida em vez de esperar a certeza.

    **Nao ha como revogar UM token especifico**, e continua nao havendo: a
    coluna guarda um instante, nao uma lista de tokens. Quem precisa disso
    precisa de `jti` e de um lugar para a lista viver, com prazo de limpeza
    proprio — desproporcional para o caso que existe.

    **O admin pode revogar as proprias sessoes**, e isto e permitido de
    proposito: e o caso "acho que deixei minha sessao aberta em outro lugar".
    O efeito colateral esta declarado na resposta da tela — ele tambem cai, e
    precisa entrar de novo. Impedir seria proteger o admin do proprio pedido.
    """
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404, detail="Usuario nao encontrado.")

    usuario.sessoes_revogadas_em = datetime.now(timezone.utc)
    db.commit()
    registrar_auditoria(
        db, admin, AcaoAuditoria.SESSAO_REVOGAR, f"usuario:{usuario.id}",
        detalhe=(f"sessoes revogadas ({usuario.email})"
                 + ("; INCLUSIVE a do proprio admin"
                    if usuario.id == admin.id else "")),
    )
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


# ---------------------------------------------------------------------------
# Cadastro de regras de estilo (P1.6 fatia 3 / RF-012, RF-013, RF-014, RF-051)
# ---------------------------------------------------------------------------
# Esta e a fatia que faz o P1.5 chegar ao Admin: as regras saem do banco para
# a tela, com os QUATRO niveis de precedencia visiveis.
#
# A criacao NAO reimplementa validacao: chama `services.regras.criar_regra`,
# que ja carrega as regras de perfil do RF-013 (quem pode criar o que), a do
# RF-051 (padrao da casa so por Admin) e a do `nao_negociavel`. Duplicar essas
# checagens no router criaria duas versoes da mesma regra de negocio — e a
# copia esquecida seria a que autoriza demais.
#
# Quem vale hoje tambem nao e recalculado aqui: `_obter_regras_ativas` e a
# MESMA funcao que o worker usa para montar o prompt (movida para o servico
# nesta fatia). Sem isso, a tela poderia dizer que a regra do projeto vence
# enquanto o prompt usa a do cliente — divergencia sem erro e sem log.
_NIVEIS = {0: "casa", 1: "cliente", 2: "projeto", 3: "revisao"}


class RegraEntrada(BaseModel):
    tipo: TipoRegra
    termo: str = Field(min_length=1, max_length=255)
    recomendacao: str = Field(min_length=1, max_length=500)
    severidade: SeveridadeApontamento = SeveridadeApontamento.MEDIA
    escopo: EscopoApontamento = EscopoApontamento.TEXTO
    # Nulo = padrao da casa (RF-051). Preenchido = regra do cliente.
    cliente_id: int | None = None
    # Preenchido = regra do projeto, o nivel mais especifico do catalogo.
    projeto_id: int | None = None
    nao_negociavel: bool = False


class RegraEdicao(BaseModel):
    tipo: TipoRegra | None = None
    recomendacao: str | None = Field(default=None, max_length=500)
    severidade: SeveridadeApontamento | None = None
    escopo: EscopoApontamento | None = None
    is_active: bool | None = None
    nao_negociavel: bool | None = None


class RegraSaida(BaseModel):
    id: int
    nivel: str
    tipo: str
    termo: str
    recomendacao: str
    severidade: str
    escopo: str
    is_active: bool
    nao_negociavel: bool
    cliente_id: int | None
    projeto_id: int | None
    revisao_id: int | None
    # Nome de quem a regra alcanca, ja pronto para a tela. Existe porque o selo
    # "cliente" sozinho nao diz QUAL cliente: numa casa com varios clientes, a
    # lista ficava com dezenas de linhas visualmente identicas e o revisor nao
    # tinha como conferir se cadastrou no alvo certo. Nulo no nivel da casa.
    alvo_nome: str | None = None
    # Preenchidos so quando a consulta informa um projeto: sem projeto, "quem
    # vence" nao tem resposta — a precedencia depende do alvo.
    vigente: bool | None = None
    observacao: str | None = None


def _regra_saida(regra: RegraEstilo) -> RegraSaida:
    # A relacao ja vem carregada pelo ORM; ler o nome aqui evita uma consulta
    # por regra na tela, que e o caminho classico para o N+1.
    if regra.projeto_id is not None and regra.projeto is not None:
        alvo = f"{regra.projeto.cliente.nome} · {regra.projeto.nome}"
    elif regra.cliente_id is not None and regra.cliente is not None:
        alvo = regra.cliente.nome
    else:
        alvo = None

    return RegraSaida(
        id=regra.id,
        nivel=_NIVEIS[_nivel_regra(regra)],
        tipo=regra.tipo.value,
        termo=regra.termo,
        recomendacao=regra.recomendacao,
        severidade=regra.severidade.value,
        escopo=regra.escopo.value,
        is_active=regra.is_active,
        nao_negociavel=regra.nao_negociavel,
        cliente_id=regra.cliente_id,
        projeto_id=regra.projeto_id,
        revisao_id=regra.revisao_id,
        alvo_nome=alvo,
    )


@router.get("/regras", response_model=list[RegraSaida])
def listar_regras(
    cliente_id: int | None = None,
    projeto_id: int | None = None,
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> list[RegraSaida]:
    """
    Catalogo de regras (casa + cliente + projeto), com quem vence marcado.

    Sem filtro, devolve o catalogo inteiro. Com `projeto_id`, cada regra ganha
    `vigente` e `observacao` — que respondem a pergunta que a tela precisa
    fazer: "esta regra esta valendo, ou tem outra passando na frente?".

    Regras EFEMERAS (de uma revisao, RF-013) ficam de fora: elas pertencem a
    uma revisao especifica, nao ao catalogo, e apareceriam aqui como ruido
    permanente de algo que valeu uma vez so.
    """
    consulta = select(RegraEstilo).where(RegraEstilo.revisao_id.is_(None))
    if projeto_id is not None:
        projeto = db.get(ProjetoCurso, projeto_id)
        if projeto is None:
            raise HTTPException(status_code=404, detail="Projeto nao encontrado.")
        # O catalogo que ALCANCA este projeto: a casa (sem cliente), o cliente
        # dele e o proprio projeto.
        consulta = consulta.where(
            or_(
                RegraEstilo.cliente_id.is_(None),
                and_(
                    RegraEstilo.cliente_id == projeto.cliente_id,
                    or_(
                        RegraEstilo.projeto_id.is_(None),
                        RegraEstilo.projeto_id == projeto_id,
                    ),
                ),
            )
        )
    elif cliente_id is not None:
        consulta = consulta.where(
            or_(RegraEstilo.cliente_id.is_(None),
                RegraEstilo.cliente_id == cliente_id)
        )

    regras = db.execute(
        consulta.order_by(RegraEstilo.termo, RegraEstilo.id)
    ).scalars().all()
    saidas = [_regra_saida(r) for r in regras]

    if projeto_id is None:
        return saidas

    # Quem vence vem da MESMA funcao do worker. Casamos por (termo,
    # recomendacao) porque `como_dict()` — o formato que vai para o prompt —
    # nao carrega id; duas regras com termo e recomendacao iguais sao
    # intercambiaveis por definicao.
    projeto = db.get(ProjetoCurso, projeto_id)
    vencedoras = {
        (r["termo"], r["recomendacao"])
        for r in _obter_regras_ativas(
            db, projeto_id=projeto_id, cliente_id=projeto.cliente_id
        )
    }
    por_termo: dict[str, list[RegraSaida]] = {}
    for s in saidas:
        por_termo.setdefault(s.termo, []).append(s)

    for s in saidas:
        if not s.is_active:
            s.vigente = False
            s.observacao = "desativada"
            continue
        s.vigente = (s.termo, s.recomendacao) in vencedoras
        concorrentes = [o for o in por_termo[s.termo] if o is not s and o.is_active]
        if not concorrentes:
            s.observacao = None
        elif s.vigente:
            outros = ", ".join(sorted({o.nivel for o in concorrentes}))
            s.observacao = f"vence a regra de nivel {outros}"
        else:
            vencedor = next((o for o in concorrentes if o.vigente), None)
            if vencedor is not None and s.nao_negociavel:
                # Nao deveria acontecer: regra de casa nao-negociavel inverte a
                # precedencia. Se aparecer, e sinal de bug na resolucao.
                s.observacao = "CONFLITO: nao-negociavel sobreposta"
            else:
                nivel = vencedor.nivel if vencedor else "mais especifico"
                s.observacao = f"sobreposta pela regra de nivel {nivel}"
    return saidas


@router.post("/regras", response_model=RegraSaida, status_code=201)
def criar_regra_admin(
    dados: RegraEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> RegraSaida:
    """
    Cria uma regra de catalogo (casa, cliente ou projeto).

    Toda a validacao vem de `services.regras.criar_regra` — inclusive a que
    recusa `nao_negociavel` fora do nivel da casa, que existe para ninguem
    marcar como inegociavel algo que na pratica continua sobreponivel.
    """
    if dados.projeto_id is not None:
        projeto = db.get(ProjetoCurso, dados.projeto_id)
        if projeto is None:
            raise HTTPException(status_code=404, detail="Projeto nao encontrado.")
        # O cliente vem do projeto: aceitar um `cliente_id` divergente deixaria
        # cadastrar regra de projeto sob o cliente errado.
        cliente_id = projeto.cliente_id
    else:
        cliente_id = dados.cliente_id
        if cliente_id is not None and db.get(Cliente, cliente_id) is None:
            raise HTTPException(status_code=404, detail="Cliente nao encontrado.")

    regra = svc_regras.criar_regra(
        db, admin,
        cliente_id=cliente_id,
        projeto_id=dados.projeto_id,
        tipo=dados.tipo,
        termo=dados.termo,
        recomendacao=dados.recomendacao,
        severidade=dados.severidade,
        escopo=dados.escopo,
        nao_negociavel=dados.nao_negociavel,
    )

    saida = _regra_saida(regra)
    registrar_auditoria(
        db, admin, AcaoAuditoria.REGRA_CRIAR, f"regra:{regra.id}",
        detalhe=(
            f"nivel={saida.nivel}; tipo='{regra.tipo.value}'; "
            f"termo='{regra.termo}' -> '{regra.recomendacao}'"
            + ("; NAO-NEGOCIAVEL" if regra.nao_negociavel else "")
        ),
    )
    return saida


@router.patch("/regras/{regra_id}", response_model=RegraSaida)
def editar_regra(
    regra_id: int,
    dados: RegraEdicao,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> RegraSaida:
    """
    Ajusta uma regra existente ou a desativa.

    O TERMO nao e editavel de proposito. Ele e a identidade da regra (e a
    chave dos indices unicos): trocar o termo de uma regra existente
    equivaleria a criar outra, mas mantendo o historico da primeira — e o
    `regras_snapshot` de revisoes passadas passaria a apontar para uma regra
    que hoje diz outra coisa. Para mudar o termo: desative esta e crie a nova.

    Nao ha DELETE, pelo mesmo motivo da fatia 1: desativar preserva a
    explicacao dos relatorios ja emitidos.
    """
    regra = db.get(RegraEstilo, regra_id)
    if regra is None:
        raise HTTPException(status_code=404, detail="Regra nao encontrada.")
    if regra.revisao_id is not None:
        # Regra efemera pertence a uma revisao ja processada ou em curso;
        # edita-la pela tela de cadastro misturaria dois ciclos de vida.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Esta regra pertence a uma revisao especifica (efemera) e nao "
                "e editavel pelo cadastro."
            ),
        )

    if dados.nao_negociavel and regra.cliente_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "'nao_negociavel' so se aplica ao padrao da casa "
                "(regra sem cliente)."
            ),
        )

    mudancas: list[str] = []
    for campo, rotulo in (
        ("tipo", "tipo"), ("recomendacao", "recomendacao"),
        ("severidade", "severidade"), ("escopo", "escopo"),
    ):
        novo = getattr(dados, campo)
        if novo is not None and novo != getattr(regra, campo):
            antigo = getattr(regra, campo)
            antigo_txt = getattr(antigo, "value", antigo)
            novo_txt = getattr(novo, "value", novo)
            mudancas.append(f"{rotulo} '{antigo_txt}' -> '{novo_txt}'")
            setattr(regra, campo, novo)

    if dados.is_active is not None and dados.is_active != regra.is_active:
        mudancas.append("ativada" if dados.is_active else "desativada")
        regra.is_active = dados.is_active
    if dados.nao_negociavel is not None and dados.nao_negociavel != regra.nao_negociavel:
        mudancas.append(
            "marcada como nao-negociavel" if dados.nao_negociavel
            else "deixou de ser nao-negociavel"
        )
        regra.nao_negociavel = dados.nao_negociavel

    if mudancas:
        db.commit()
        db.refresh(regra)
        registrar_auditoria(
            db, admin, AcaoAuditoria.REGRA_EDITAR, f"regra:{regra.id}",
            detalhe=f"termo='{regra.termo}'; " + "; ".join(mudancas),
        )
    else:
        db.rollback()

    return _regra_saida(regra)


# ---------------------------------------------------------------------------
# Criterios de qualidade e categorias por projeto (P1.6 fatia 4 / RF-041, RF-042)
# ---------------------------------------------------------------------------
# Diferenca essencial em relacao as regras (fatia 3): criterio sobrepoe CAMPO A
# CAMPO, nao registro a registro. O cliente define publico-alvo e tom uma vez;
# um curso especifico muda so o tom e HERDA o resto. Por isso existe UM
# criterio por nivel (indices unicos no banco) e a tela edita esse registro em
# vez de acumular varios — e por isso o endpoint e um upsert, nao um create.
#
# `categorias_ativas` merece cuidado proprio: e a lista de categorias que a
# revisao vai reportar (RF-042). Lista VAZIA e "nenhuma categoria", que nao e o
# mesmo que NULO ("nao configurado, use todas"). Confundir os dois desligaria a
# revisao inteira de um cliente sem ninguem pedir.
_CAMPOS_TEXTO = ("instrucoes", "tom", "publico_alvo")


class CriterioEntrada(BaseModel):
    # Alvo: nenhum dos dois = casa; so cliente = cliente; projeto = projeto.
    cliente_id: int | None = None
    projeto_id: int | None = None
    instrucoes: str | None = None
    tom: str | None = Field(default=None, max_length=255)
    publico_alvo: str | None = Field(default=None, max_length=255)
    exemplos: list[dict] | None = None
    # None = nao configurado (todas as categorias valem).
    # [] = nenhuma categoria — desliga a revisao para este alvo.
    categorias_ativas: list[str] | None = None

    @field_validator("categorias_ativas")
    @classmethod
    def _categorias_conhecidas(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        validas = {c.value for c in CategoriaApontamento}
        desconhecidas = [c for c in v if c not in validas]
        if desconhecidas:
            # Categoria inventada nao produziria erro em lugar nenhum: o
            # filtro simplesmente nunca casaria, e a categoria real ficaria
            # desligada sem explicacao.
            raise ValueError(
                "categoria(s) desconhecida(s): " + ", ".join(desconhecidas)
            )
        return v


class CriterioSaida(BaseModel):
    id: int
    nivel: str
    cliente_id: int | None
    projeto_id: int | None
    instrucoes: str | None
    tom: str | None
    publico_alvo: str | None
    exemplos: list[dict] | None
    categorias_ativas: list[str] | None
    is_active: bool


class CriteriosResposta(BaseModel):
    """Os registros por nivel MAIS o resultado combinado que vale de fato."""

    registros: list[CriterioSaida]
    # So preenchido quando a consulta informa um projeto: sem alvo, nao ha
    # combinacao possivel.
    vigente: dict | None = None
    categorias_disponiveis: list[str]


def _nivel_criterio(c: CriterioQualidade) -> str:
    if c.projeto_id is not None:
        return "projeto"
    return "cliente" if c.cliente_id is not None else "casa"


def _json_ou_none(bruto: str | None) -> list | None:
    if not bruto:
        return None
    try:
        return json.loads(bruto)
    except json.JSONDecodeError:
        # Mesma filosofia do worker: campo corrompido nao derruba a tela.
        return None


def _criterio_saida(c: CriterioQualidade) -> CriterioSaida:
    return CriterioSaida(
        id=c.id,
        nivel=_nivel_criterio(c),
        cliente_id=c.cliente_id,
        projeto_id=c.projeto_id,
        instrucoes=c.instrucoes,
        tom=c.tom,
        publico_alvo=c.publico_alvo,
        exemplos=_json_ou_none(c.exemplos),
        categorias_ativas=_json_ou_none(c.categorias_ativas),
        is_active=c.is_active,
    )


@router.get("/criterios", response_model=CriteriosResposta)
def listar_criterios(
    cliente_id: int | None = None,
    projeto_id: int | None = None,
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> CriteriosResposta:
    """
    Criterios por nivel e, com `projeto_id`, o resultado COMBINADO.

    O combinado vem de `services.criterios._obter_criterios_ativos` — a mesma
    funcao que o worker usa para montar o prompt. E a unica forma de a tela
    responder "qual tom vai valer neste curso?" sem arriscar divergir do que a
    IA de fato recebe.
    """
    consulta = select(CriterioQualidade)
    alvo_projeto = None
    if projeto_id is not None:
        alvo_projeto = db.get(ProjetoCurso, projeto_id)
        if alvo_projeto is None:
            raise HTTPException(status_code=404, detail="Projeto nao encontrado.")
        consulta = consulta.where(
            or_(
                CriterioQualidade.cliente_id.is_(None),
                and_(
                    CriterioQualidade.cliente_id == alvo_projeto.cliente_id,
                    or_(
                        CriterioQualidade.projeto_id.is_(None),
                        CriterioQualidade.projeto_id == projeto_id,
                    ),
                ),
            )
        )
    elif cliente_id is not None:
        consulta = consulta.where(
            or_(CriterioQualidade.cliente_id.is_(None),
                CriterioQualidade.cliente_id == cliente_id)
        )

    registros = db.execute(consulta.order_by(CriterioQualidade.id)).scalars().all()

    vigente = None
    if alvo_projeto is not None:
        vigente = svc_criterios._obter_criterios_ativos(
            db, projeto_id=projeto_id, cliente_id=alvo_projeto.cliente_id
        )

    return CriteriosResposta(
        registros=[_criterio_saida(c) for c in registros],
        vigente=vigente,
        categorias_disponiveis=[c.value for c in CategoriaApontamento],
    )


@router.put("/criterios", response_model=CriterioSaida)
def definir_criterio(
    dados: CriterioEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> CriterioSaida:
    """
    Cria ou atualiza O criterio de um nivel (upsert).

    E upsert, e nao create, porque o banco garante UM criterio por nivel
    (indices unicos `uq_criterio_casa`/`cliente`/`projeto`). Um POST que
    falhasse com 409 na segunda edicao obrigaria a tela a descobrir sozinha se
    ja existe registro — e a resposta certa para "definir o tom do projeto X"
    e sempre a mesma, independente de ser a primeira vez.

    Campo ausente (`None`) NAO apaga o valor existente: apagar exige mandar
    string vazia. Isso preserva a semantica campo a campo — editar o tom pela
    tela nao pode zerar o publico-alvo que ninguem tocou.
    """
    if dados.projeto_id is not None:
        projeto = db.get(ProjetoCurso, dados.projeto_id)
        if projeto is None:
            raise HTTPException(status_code=404, detail="Projeto nao encontrado.")
        cliente_id = projeto.cliente_id
        filtro = (CriterioQualidade.projeto_id == dados.projeto_id,)
    else:
        cliente_id = dados.cliente_id
        if cliente_id is not None and db.get(Cliente, cliente_id) is None:
            raise HTTPException(status_code=404, detail="Cliente nao encontrado.")
        filtro = (
            CriterioQualidade.projeto_id.is_(None),
            CriterioQualidade.cliente_id == cliente_id
            if cliente_id is not None
            else CriterioQualidade.cliente_id.is_(None),
        )

    criterio = db.execute(select(CriterioQualidade).where(*filtro)).scalar_one_or_none()
    novo = criterio is None
    if novo:
        criterio = CriterioQualidade(
            cliente_id=cliente_id, projeto_id=dados.projeto_id, is_active=True
        )
        db.add(criterio)

    mudancas: list[str] = []
    for campo in _CAMPOS_TEXTO:
        valor = getattr(dados, campo)
        if valor is None:
            continue
        valor = valor.strip() or None
        if valor != getattr(criterio, campo):
            mudancas.append(campo)
            setattr(criterio, campo, valor)

    for campo in ("exemplos", "categorias_ativas"):
        valor = getattr(dados, campo)
        if valor is None:
            continue
        serializado = json.dumps(valor, ensure_ascii=False)
        if serializado != getattr(criterio, campo):
            mudancas.append(campo)
            setattr(criterio, campo, serializado)

    if not mudancas and not novo:
        db.rollback()
        return _criterio_saida(criterio)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ja existe um criterio para este nivel.",
        )
    db.refresh(criterio)

    saida = _criterio_saida(criterio)
    registrar_auditoria(
        db, admin,
        AcaoAuditoria.CRITERIO_CRIAR if novo else AcaoAuditoria.CRITERIO_EDITAR,
        f"criterio:{criterio.id}",
        detalhe=f"nivel={saida.nivel}; campos: {', '.join(mudancas) or 'nenhum'}",
    )
    return saida


@router.patch("/criterios/{criterio_id}", response_model=CriterioSaida)
def alternar_criterio(
    criterio_id: int,
    ativo: bool,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> CriterioSaida:
    """
    Ativa ou desativa um criterio inteiro.

    Desativar e diferente de esvaziar: o registro continua no cadastro (com o
    tom e o publico-alvo escritos) e simplesmente deixa de entrar na
    combinacao. Quem desativa por engano nao perde o texto.
    """
    criterio = db.get(CriterioQualidade, criterio_id)
    if criterio is None:
        raise HTTPException(status_code=404, detail="Criterio nao encontrado.")

    if criterio.is_active != ativo:
        criterio.is_active = ativo
        db.commit()
        db.refresh(criterio)
        registrar_auditoria(
            db, admin, AcaoAuditoria.CRITERIO_EDITAR, f"criterio:{criterio.id}",
            detalhe="ativado" if ativo else "desativado",
        )
    else:
        db.rollback()

    return _criterio_saida(criterio)


# ---------------------------------------------------------------------------
# Guias de estilo e aprovacao de candidatas (P1.6 fatia 5 / RF-011)
# ---------------------------------------------------------------------------
# O servico (`app/services/guias.py`) ja existia inteiro desde o P1.5 fatia 4,
# com 32 verificacoes. O que faltava era a porta: enviar o guia e DECIDIR sobre
# cada regra candidata — o unico passo do sistema que exige decisao humana
# obrigatoria, e que ate aqui so acontecia por SQL.
#
# A extracao e um passo SEPARADO do upload, de proposito
# ------------------------------------------------------
# Ler o guia custa dinheiro: manda o documento inteiro para a IA. Se o upload
# disparasse a extracao sozinho, um clique em "enviar" viraria uma cobranca
# sem aviso — e reenviar o mesmo arquivo por engano cobraria de novo. Aqui o
# upload so guarda o arquivo (status Pendente); a chamada paga acontece quando
# alguem clica em "extrair regras", que e um pedido explicito.
# 23 MB alinha o upload ao teto real do envio a IA (ver `_MAX_BYTES_PDF` em
# services/guias.py): o request da API nao passa de 32 MB e o PDF viaja em
# base64, que infla ~33%. Aceitar mais aqui so adiaria a recusa para depois do
# upload — pior para quem envia, porque o arquivo ja subiu.
_GUIA_MAX_BYTES: int = int(os.getenv("GUIA_MAX_BYTES", str(23 * 1024**2)))

# Guias ficam numa pasta propria, separada dos pacotes SCORM: sao artefatos de
# CADASTRO (vivem enquanto o cliente existir), nao insumos de uma revisao que o
# `scripts/limpeza.py` apaga por retencao.
_GUIAS_DIR: str = os.getenv(
    "GUIAS_DIR", os.path.join(tempfile.gettempdir(), "guias_estilo")
)


class CandidataSaida(BaseModel):
    id: int
    guia_id: int
    tipo: str
    termo: str
    recomendacao: str
    severidade: str
    escopo: str
    trecho_origem: str | None
    status: str
    regra_id: int | None


class GuiaSaida(BaseModel):
    id: int
    nome_arquivo: str
    formato: str
    status: str
    erro: str | None
    cliente_id: int | None
    projeto_id: int | None
    nivel: str
    # Mesma razao do `alvo_nome` da regra: o nivel sozinho nao diz para QUEM o
    # guia vale, e as regras extraidas dele herdam esse alvo. Nulo = casa.
    alvo_nome: str | None = None
    total_candidatas: int
    pendentes: int
    aprovadas: int
    rejeitadas: int
    # O que a IA entendeu do documento. `None` = guia processado antes deste
    # campo existir (ou ainda nao processado) — a tela omite a secao em vez de
    # mostrar um resumo vazio, que pareceria "a IA nao entendeu nada".
    leitura: dict | None = None


def _candidata_saida(c: RegraCandidata) -> CandidataSaida:
    return CandidataSaida(
        id=c.id, guia_id=c.guia_id, tipo=c.tipo.value, termo=c.termo,
        recomendacao=c.recomendacao, severidade=c.severidade.value,
        escopo=c.escopo.value, trecho_origem=c.trecho_origem,
        status=c.status.value, regra_id=c.regra_id,
    )


def _guia_saida(db: Session, guia: GuiaEstilo) -> GuiaSaida:
    def contar(status: StatusCandidata) -> int:
        return int(db.execute(
            select(func.count(RegraCandidata.id)).where(
                RegraCandidata.guia_id == guia.id,
                RegraCandidata.status == status,
            )
        ).scalar_one())

    nivel = "projeto" if guia.projeto_id else ("cliente" if guia.cliente_id else "casa")

    if guia.projeto_id is not None:
        projeto = db.get(ProjetoCurso, guia.projeto_id)
        alvo_nome = f"{projeto.cliente.nome} · {projeto.nome}" if projeto else None
    elif guia.cliente_id is not None:
        cliente = db.get(Cliente, guia.cliente_id)
        alvo_nome = cliente.nome if cliente else None
    else:
        alvo_nome = None

    # Leitura ilegivel e tratada como ausente: um JSON corrompido nao pode
    # virar meia secao renderizada na tela.
    leitura = None
    if guia.leitura_json:
        try:
            valor = json.loads(guia.leitura_json)
            leitura = valor if isinstance(valor, dict) else None
        except json.JSONDecodeError:
            leitura = None

    return GuiaSaida(
        id=guia.id, nome_arquivo=guia.nome_arquivo, formato=guia.formato.value,
        status=guia.status.value, erro=guia.erro,
        cliente_id=guia.cliente_id, projeto_id=guia.projeto_id, nivel=nivel,
        alvo_nome=alvo_nome,
        total_candidatas=guia.total_candidatas,
        pendentes=contar(StatusCandidata.PENDENTE),
        aprovadas=contar(StatusCandidata.APROVADA),
        rejeitadas=contar(StatusCandidata.REJEITADA),
        leitura=leitura,
    )


@router.get("/guias", response_model=list[GuiaSaida])
def listar_guias(
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> list[GuiaSaida]:
    guias = db.execute(
        select(GuiaEstilo).order_by(desc(GuiaEstilo.data_envio))
    ).scalars().all()
    return [_guia_saida(db, g) for g in guias]


@router.post("/guias", response_model=GuiaSaida, status_code=201)
async def enviar_guia(
    arquivo: UploadFile = File(...),
    cliente_id: int | None = Form(None),
    projeto_id: int | None = Form(None),
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> GuiaSaida:
    """
    Guarda o arquivo do guia. NAO chama a IA — ver o comentario do bloco.

    O guia herda o nivel do alvo informado: projeto, cliente, ou nenhum dos
    dois (padrao da casa). As regras aprovadas a partir dele nascem nesse mesmo
    nivel, entao errar o alvo aqui e cadastrar regra no lugar errado.
    """
    formato = svc_guias.detectar_formato(arquivo.filename or "")

    if projeto_id is not None:
        projeto = db.get(ProjetoCurso, projeto_id)
        if projeto is None:
            raise HTTPException(status_code=404, detail="Projeto nao encontrado.")
        cliente_id = projeto.cliente_id
    elif cliente_id is not None and db.get(Cliente, cliente_id) is None:
        raise HTTPException(status_code=404, detail="Cliente nao encontrado.")

    os.makedirs(_GUIAS_DIR, exist_ok=True)
    destino = os.path.join(
        _GUIAS_DIR, f"{uuid.uuid4().hex}{os.path.splitext(arquivo.filename or '')[1]}"
    )

    # Limite aplicado byte a byte durante a copia, como no upload de pacote:
    # confiar no `Content-Length` deixaria um cliente mentiroso gravar 1 GB.
    total = 0
    try:
        with open(destino, "wb") as saida:
            while pedaco := await arquivo.read(1024 * 1024):
                total += len(pedaco)
                if total > _GUIA_MAX_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=(
                            "Guia excede o limite de "
                            f"{_GUIA_MAX_BYTES // 1024**2} MB."
                        ),
                    )
                saida.write(pedaco)
    except Exception:
        # Arquivo parcial nao pode ficar em disco: ele nao serve para nada e
        # ainda entraria na contagem de espaco do servidor.
        if os.path.exists(destino):
            os.remove(destino)
        raise

    guia = GuiaEstilo(
        cliente_id=cliente_id, projeto_id=projeto_id,
        nome_arquivo=arquivo.filename or "guia",
        caminho_arquivo=destino, formato=formato,
        status=StatusGuia.PENDENTE, enviado_por_id=admin.id,
    )
    db.add(guia)
    db.commit()
    db.refresh(guia)

    registrar_auditoria(
        db, admin, AcaoAuditoria.GUIA_ENVIAR, f"guia:{guia.id}",
        detalhe=f"arquivo='{guia.nome_arquivo}'; formato={formato.value}",
    )
    return _guia_saida(db, guia)


@router.post("/guias/{guia_id}/extrair", response_model=GuiaSaida)
def extrair_do_guia(
    guia_id: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> GuiaSaida:
    """
    Le o guia com a IA e grava as regras propostas como CANDIDATAS.

    **Esta chamada gasta credito de IA.** E por isso que ela e um passo
    proprio, disparado por um clique explicito, e nao um efeito colateral do
    upload.

    Candidata nao e regra: nenhuma delas passa a valer sozinha. A aprovacao
    humana e obrigatoria (RF-011) e acontece em `/candidatas/{id}/aprovar`.
    """
    guia = db.get(GuiaEstilo, guia_id)
    if guia is None:
        raise HTTPException(status_code=404, detail="Guia nao encontrado.")
    if guia.status == StatusGuia.PROCESSADO:
        # Reprocessar duplicaria as candidatas e cobraria a IA de novo pelo
        # mesmo documento.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Este guia ja foi processado. Para extrair de novo, envie o "
                "arquivo outra vez."
            ),
        )

    try:
        svc_guias.extrair_candidatas(db, guia)
    except ErroFornecedorIA as e:
        # O fornecedor recusar a chamada NAO e defeito nosso, e a resposta
        # nunca deve ser 500: ficar sem credito, chave errada ou limite de taxa
        # sao condicoes previsiveis, e cada uma pede uma acao diferente de quem
        # esta na tela. Ver a docstring de ErroFornecedorIA — este endpoint
        # devolvia 500 mudo, e o usuario concluia que "nao aconteceu nada".
        raise HTTPException(status_code=e.status_http, detail=e.mensagem) from e
    db.refresh(guia)
    return _guia_saida(db, guia)


@router.get("/guias/{guia_id}/candidatas", response_model=list[CandidataSaida])
def listar_candidatas(
    guia_id: int,
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> list[CandidataSaida]:
    """
    Candidatas do guia — pendentes, aprovadas e rejeitadas.

    As decididas continuam na lista de proposito: saber que a IA propos algo e
    que uma pessoa disse nao evita reprocessar o mesmo guia esperando
    resultado diferente, e mostra onde a extracao erra.
    """
    if db.get(GuiaEstilo, guia_id) is None:
        raise HTTPException(status_code=404, detail="Guia nao encontrado.")
    candidatas = db.execute(
        select(RegraCandidata)
        .where(RegraCandidata.guia_id == guia_id)
        .order_by(RegraCandidata.status, RegraCandidata.id)
    ).scalars().all()
    return [_candidata_saida(c) for c in candidatas]


@router.post("/candidatas/{candidata_id}/aprovar", response_model=CandidataSaida)
def aprovar(
    candidata_id: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> CandidataSaida:
    """
    Aprova a candidata: ela vira uma `RegraEstilo` de verdade.

    Toda a logica esta em `services.guias.aprovar_candidata`, que passa pela
    mesma `criar_regra()` do RF-013 — inclusive pela checagem de termo
    duplicado, que devolve 409 em vez de criar uma segunda regra concorrente.
    """
    svc_guias.aprovar_candidata(db, admin, candidata_id)
    candidata = db.get(RegraCandidata, candidata_id)
    registrar_auditoria(
        db, admin, AcaoAuditoria.CANDIDATA_DECIDIR, f"candidata:{candidata_id}",
        detalhe=(
            f"APROVADA; termo='{candidata.termo}' -> regra:{candidata.regra_id}"
        ),
    )
    return _candidata_saida(candidata)


@router.post("/candidatas/{candidata_id}/rejeitar", response_model=CandidataSaida)
def rejeitar(
    candidata_id: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> CandidataSaida:
    candidata = svc_guias.rejeitar_candidata(db, admin, candidata_id)
    registrar_auditoria(
        db, admin, AcaoAuditoria.CANDIDATA_DECIDIR, f"candidata:{candidata_id}",
        detalhe=f"REJEITADA; termo='{candidata.termo}'",
    )
    return _candidata_saida(candidata)


# ---------------------------------------------------------------------------
# Paleta de marca (P6.5 / RF-050)
# ---------------------------------------------------------------------------
# Cadastro do que a verificacao ESTATICA de cor vai procurar. Nao entra em
# `regras_estilo` de proposito: aquela tabela alimenta o prompt de TEXTO, e uma
# regra de cor la seria aceita e nunca produziria apontamento (v1.7 §1.2).
class PaletaEntrada(BaseModel):
    cliente_id: int | None = None
    projeto_id: int | None = None
    cores_proibidas: list[str] | None = None
    cores_permitidas: list[str] | None = None

    @field_validator("cores_proibidas", "cores_permitidas")
    @classmethod
    def _normalizar_cores(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        normalizadas = []
        for bruto in v:
            cor = svc_marca.normalizar_cor(bruto)
            if cor is None:
                # Cor invalida nao pode entrar: ela nunca casaria com nada, e o
                # Admin acreditaria ter proibido uma cor que o sistema ignora.
                raise ValueError(f"cor invalida: '{bruto}'")
            if cor not in normalizadas:
                normalizadas.append(cor)
        return normalizadas


class PaletaSaida(BaseModel):
    id: int
    nivel: str
    cliente_id: int | None
    projeto_id: int | None
    cores_proibidas: list[str] | None
    cores_permitidas: list[str] | None
    is_active: bool


class PaletaResposta(BaseModel):
    registros: list[PaletaSaida]
    vigente: dict | None = None
    aviso: str


def _paleta_saida(p: PaletaMarca) -> PaletaSaida:
    nivel = "projeto" if p.projeto_id else ("cliente" if p.cliente_id else "casa")
    return PaletaSaida(
        id=p.id, nivel=nivel, cliente_id=p.cliente_id, projeto_id=p.projeto_id,
        cores_proibidas=_json_ou_none(p.cores_proibidas),
        cores_permitidas=_json_ou_none(p.cores_permitidas),
        is_active=p.is_active,
    )


_AVISO_PALETA = (
    "A verificacao e ESTATICA: procura a cor no fonte do pacote (CSS, HTML, "
    "XML de PPTX/DOCX). NAO cobre cor dentro de imagem, cor calculada em "
    "JavaScript nem a aparencia final da tela — isso depende do P3. "
    "'Nenhuma cor proibida encontrada' nao significa 'identidade visual correta'."
)


@router.get("/paletas", response_model=PaletaResposta)
def listar_paletas(
    cliente_id: int | None = None,
    projeto_id: int | None = None,
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> PaletaResposta:
    consulta = select(PaletaMarca)
    alvo = None
    if projeto_id is not None:
        alvo = db.get(ProjetoCurso, projeto_id)
        if alvo is None:
            raise HTTPException(status_code=404, detail="Projeto nao encontrado.")
        consulta = consulta.where(
            or_(PaletaMarca.cliente_id.is_(None),
                and_(PaletaMarca.cliente_id == alvo.cliente_id,
                     or_(PaletaMarca.projeto_id.is_(None),
                         PaletaMarca.projeto_id == projeto_id)))
        )
    elif cliente_id is not None:
        consulta = consulta.where(
            or_(PaletaMarca.cliente_id.is_(None),
                PaletaMarca.cliente_id == cliente_id)
        )

    registros = db.execute(consulta.order_by(PaletaMarca.id)).scalars().all()
    vigente = None
    if alvo is not None:
        vigente = svc_marca.paleta_vigente(
            db, projeto_id=projeto_id, cliente_id=alvo.cliente_id
        )
    return PaletaResposta(
        registros=[_paleta_saida(p) for p in registros],
        vigente=vigente,
        aviso=_AVISO_PALETA,
    )


@router.put("/paletas", response_model=PaletaSaida)
def definir_paleta(
    dados: PaletaEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> PaletaSaida:
    """
    Cria ou atualiza a paleta de um nivel (upsert, como os criterios).

    Lista ausente nao apaga a existente; lista vazia apaga. Mesma semantica
    campo a campo do RF-041, pelo mesmo motivo: editar as proibidas nao pode
    zerar as permitidas que ninguem tocou.
    """
    if dados.projeto_id is not None:
        projeto = db.get(ProjetoCurso, dados.projeto_id)
        if projeto is None:
            raise HTTPException(status_code=404, detail="Projeto nao encontrado.")
        cliente_id = projeto.cliente_id
        filtro = (PaletaMarca.projeto_id == dados.projeto_id,)
    else:
        cliente_id = dados.cliente_id
        if cliente_id is not None and db.get(Cliente, cliente_id) is None:
            raise HTTPException(status_code=404, detail="Cliente nao encontrado.")
        filtro = (
            PaletaMarca.projeto_id.is_(None),
            PaletaMarca.cliente_id == cliente_id if cliente_id is not None
            else PaletaMarca.cliente_id.is_(None),
        )

    paleta = db.execute(select(PaletaMarca).where(*filtro)).scalar_one_or_none()
    novo = paleta is None
    if novo:
        paleta = PaletaMarca(
            cliente_id=cliente_id, projeto_id=dados.projeto_id, is_active=True
        )
        db.add(paleta)

    mudancas: list[str] = []
    for campo in ("cores_proibidas", "cores_permitidas"):
        valor = getattr(dados, campo)
        if valor is None:
            continue
        serializado = json.dumps(valor, ensure_ascii=False)
        if serializado != getattr(paleta, campo):
            mudancas.append(f"{campo}={len(valor)} cor(es)")
            setattr(paleta, campo, serializado)

    if mudancas or novo:
        db.commit()
        db.refresh(paleta)
        registrar_auditoria(
            db, admin,
            AcaoAuditoria.REGRA_CRIAR if novo else AcaoAuditoria.REGRA_EDITAR,
            f"paleta:{paleta.id}",
            detalhe=f"paleta de marca; " + ("; ".join(mudancas) or "sem mudanca"),
        )
    else:
        db.rollback()

    return _paleta_saida(paleta)


# ---------------------------------------------------------------------------
# CFG-1: qual IA atende cada tipo de tarefa (2026-08-06)
# ---------------------------------------------------------------------------
# Ate aqui isso era decisao de ARQUIVO: seis variaveis no `.env`, editaveis
# so na maquina do servidor e valendo apenas depois de reiniciar o worker. E
# sao duas linhas que precisam andar juntas — trocar so o provedor mandou nome
# de modelo do Google para a API da Anthropic e custou a revisao #47 (v3.1).
#
# Nivel: SISTEMA, nao cliente nem projeto. Decisao do responsavel — o gabarito
# (P2.7) mede qualidade comparando revisoes, e modelo por projeto faria de cada
# revisao uma configuracao diferente.
class ConfigIALinha(BaseModel):
    """O que vale para um tipo de tarefa, e de ONDE vem."""

    tipo: str
    provedor: str
    modelo: str
    # "plataforma" ou "arquivo (.env)". E o campo que responde a pergunta que
    # quem abre a tela faz primeiro: "isto alguem escolheu, ou e heranca?".
    origem: str
    atualizado_em: str | None = None
    # Avisos NAO bloqueiam: o admin pode estar configurando antes de a chave
    # chegar, ou usando de propósito um modelo fora da tabela de precos.
    avisos: list[str] = Field(default_factory=list)


class PainelConfigIA(BaseModel):
    linhas: list[ConfigIALinha]
    provedores: list[str]
    # Modelos com preco em `IA_PRECOS_USD`, para a tela sugerir os que o teto
    # de custo (OPS-1) sabe somar.
    modelos_com_preco: list[str]


class ConfigIAEntrada(BaseModel):
    """
    `provedor` nulo LIMPA a configuracao daquele tipo (volta para o `.env`).

    `modelo` vazio com provedor preenchido significa "o padrao daquele
    provedor" — nunca o modelo do `.env`, que pode ser do outro fornecedor.
    Ver o cabecalho de `services/config_ia.py`.
    """

    provedor: str | None = None
    modelo: str | None = None

    @field_validator("provedor", "modelo")
    @classmethod
    def _limpar(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        limpo = valor.strip()
        return limpo or None


def _avisos_de(provedor: str, modelo: str) -> list[str]:
    """
    O que esta configurado mas nao vai funcionar como quem configurou espera.

    Sao dois riscos silenciosos, e nenhum deles apareceria antes da proxima
    revisao real:
      - sem credencial, TODA revisao daquele tipo falha;
      - modelo fora de `IA_PRECOS_USD` faz a revisao sair "sem preco" e ficar
        FORA da soma do teto mensal (OPS-1) — o freio anti-estouro para de
        contar exatamente o que se acabou de ligar.
    """
    avisos: list[str] = []
    if not svc_config_ia.tem_credencial(provedor):
        avisos.append(
            f"Nao ha credencial para '{provedor}': defina "
            f"{svc_config_ia.variavel_de_chave(provedor)} no .env, senao toda "
            f"revisao deste tipo vai falhar."
        )
    if modelo and modelo not in custos.tabela_precos():
        avisos.append(
            f"O modelo '{modelo}' nao tem preco em IA_PRECOS_USD: a revisao "
            f"sera registrada sem custo estimado e NAO entrara na soma do "
            f"teto mensal."
        )
    return avisos


@router.get("/config-ia", response_model=PainelConfigIA)
def obter_config_ia(
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> PainelConfigIA:
    """O que cada tipo de tarefa esta usando hoje, com a origem e os avisos."""
    linhas = [
        ConfigIALinha(**linha, avisos=_avisos_de(linha["provedor"], linha["modelo"]))
        for linha in svc_config_ia.situacao(db)
    ]
    return PainelConfigIA(
        linhas=linhas,
        # Da fabrica, nao de uma lista repetida aqui: provedor novo aparece na
        # tela sozinho, e nao ha como a tela oferecer o que o codigo recusa.
        provedores=list(svc_ia.provedores_conhecidos()),
        modelos_com_preco=sorted(custos.tabela_precos()),
    )


@router.put("/config-ia/{tipo}", response_model=PainelConfigIA)
def definir_config_ia(
    tipo: str,
    dados: ConfigIAEntrada,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(get_current_admin),
) -> PainelConfigIA:
    """
    Define (ou limpa) o provedor e o modelo de um tipo de tarefa.

    Devolve o painel inteiro, e nao so a linha alterada: os tres tipos caem
    para o `.env` quando nao configurados, entao mudar um pode mudar o que a
    tela mostra nos outros. Devolver a linha isolada obrigaria a tela a
    adivinhar o resto, e adivinhar errado e como as duas telas de
    inicializacao divergiram em 2026-08-05.
    """
    if tipo not in ConfiguracaoIA.TIPOS:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Tipo de tarefa desconhecido: '{tipo}'. "
                f"Validos: {', '.join(ConfiguracaoIA.TIPOS)}."
            ),
        )

    linha = db.execute(
        select(ConfiguracaoIA).where(ConfiguracaoIA.tipo == tipo)
    ).scalar_one_or_none()

    # --- Limpar: volta a herdar do `.env` --------------------------------
    if dados.provedor is None:
        if linha is not None:
            db.delete(linha)
            db.commit()
            registrar_auditoria(
                db, admin, AcaoAuditoria.CONFIG_IA_EDITAR, f"config_ia:{tipo}",
                detalhe=f"{tipo}: configuracao removida; volta a herdar do .env",
            )
        return obter_config_ia(db=db, _admin=admin)

    provedor = dados.provedor.strip().lower()
    if provedor not in svc_ia.provedores_conhecidos():
        raise HTTPException(
            status_code=400,
            detail=(
                f"Provedor desconhecido: '{provedor}'. "
                f"Validos: {', '.join(svc_ia.provedores_conhecidos())}."
            ),
        )

    modelo = (dados.modelo or "").strip()
    # A MESMA regra do MOD-1, e de proposito a mesma funcao: recusar o modelo
    # que pertence comprovadamente a outro provedor. Barrar aqui e melhor que
    # barrar na revisao — a diferenca entre um 400 na tela, com o campo do lado,
    # e uma revisao que morre depois do upload.
    if modelo:
        dono = svc_ia.provedor_dono_do_modelo(modelo)
        if dono is not None and dono != provedor:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"O modelo '{modelo}' pertence ao provedor '{dono}', mas o "
                    f"provedor escolhido foi '{provedor}'. Escolha um modelo "
                    f"de '{provedor}' (padrao: "
                    f"{svc_ia.MODELOS_PADRAO.get(provedor, '(nenhum)')})."
                ),
            )
    else:
        # Vazio = padrao do provedor. Nunca o modelo do `.env`, que pode ser do
        # outro fornecedor — e o cruzamento que originou o CFG-1.
        modelo = svc_ia.MODELOS_PADRAO.get(provedor, "")

    antes = (
        f"{linha.provedor}/{linha.modelo}" if linha is not None else "herdado do .env"
    )
    if linha is None:
        linha = ConfiguracaoIA(tipo=tipo)
        db.add(linha)
    linha.provedor = provedor
    linha.modelo = modelo
    linha.atualizado_por_id = admin.id
    db.commit()

    registrar_auditoria(
        db, admin, AcaoAuditoria.CONFIG_IA_EDITAR, f"config_ia:{tipo}",
        detalhe=f"{tipo}: {antes} -> {provedor}/{modelo}",
    )
    return obter_config_ia(db=db, _admin=admin)
