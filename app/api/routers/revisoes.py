"""
api/routers/revisoes.py
=======================

Endpoints de apoio a interface web:

    GET /api/v1/meus-projetos            -> preenche o seletor de cliente/projeto
    GET /api/v1/revisoes                 -> historico do usuario (RF-022)
    GET /api/v1/revisoes/{id}/status     -> polling da barra de progresso

O endpoint de projetos aplica a MESMA regra de permissao do upload (RF-003 +
RF-040): o usuario revisor ve apenas os projetos aos quais foi vinculado; o
AdminGlobal ve todos. Assim o seletor da tela nao pode oferecer um projeto que
o proprio upload recusaria.
"""

import json
import logging
import os
import re
import zipfile
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.progresso import (
    limpar_cancelamento,
    limpar_detalhe,
    obter_detalhe,
    pedir_cancelamento,
    segundos_de_silencio,
)
from app.core.armazenamento import PREFIXO_CAPTURA_SALVA, SCORM_TEMP_DIR
from app.db.database import get_db
# Self-service de projeto (2026-09-07): quem revisa cria o projeto onde vai
# trabalhar. Import proprio para o bloco ficar legivel como uma unidade.
from sqlalchemy.exc import IntegrityError  # noqa: E402
from app.db.models import (  # noqa: E402,F811
    AcaoAuditoria as _AcaoAud, Cliente as _Cliente,
    ProjetoCurso as _Projeto, UsuarioProjeto as _Vinculo,
)
from app.db.models import (
    AcaoAuditoria,
    Apontamento,
    Cliente,
    EscopoApontamento,
    ProjetoCurso,
    RegraEstilo,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusApontamento,
    StatusRevisao,
    TipoRegra,
    Usuario,
    UsuarioProjeto,
)
from app.api.routers.relatorio import _garantir_nao_expirado
from app.services import cobertura as svc_cobertura
from app.services import reconciliador as svc_reconciliador
from app.services.auditoria import registrar as registrar_auditoria
from app.services.transicao import transicionar
from app.services.permissoes import (
    restringir_aos_projetos_visiveis,
    validar_acesso_projeto,
    validar_acesso_revisao,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Revisoes"])


# ---------------------------------------------------------------------------
# Etapas do pipeline para a barra de progresso
# ---------------------------------------------------------------------------
# (indice na barra, rotulo amigavel, terminal?)
# Os estados de renderizacao/ajustes ja aparecem aqui porque estao reservados
# no enum (v1.1 e v1.2); quando forem implementados, a barra ja os entende.
_ETAPAS: dict[StatusRevisao, tuple[int, str, bool]] = {
    StatusRevisao.PENDENTE: (0, "Na fila", False),
    StatusRevisao.EXTRAINDO: (1, "Extraindo textos", False),
    StatusRevisao.REVISANDO_IA: (2, "Revisando com IA", False),
    StatusRevisao.RENDERIZANDO: (3, "Renderizando telas", False),
    StatusRevisao.REVISANDO_VISUAL: (3, "Revisao visual", False),
    StatusRevisao.APLICANDO_AJUSTES: (3, "Aplicando ajustes", False),
    StatusRevisao.GERANDO_PACOTE: (3, "Gerando pacote", False),
    StatusRevisao.CONCLUIDO: (4, "Concluido", True),
    StatusRevisao.CONCLUIDO_PARCIAL: (4, "Concluido parcialmente", True),
    StatusRevisao.FALHA: (-1, "Falha no processamento", True),
}

# Rotulos das etapas exibidas na barra (o frontend desenha nesta ordem).
ETAPAS_VISIVEIS: list[str] = [
    "Na fila",
    "Extraindo textos",
    "Revisando com IA",
    "Finalizando",
    "Concluido",
]


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class ProjetoOut(BaseModel):
    """Item do seletor de cliente/projeto (RF-004)."""

    projeto_id: int
    projeto_nome: str
    cliente_id: int
    cliente_nome: str


class RevisaoResumoOut(BaseModel):
    """Linha do historico de revisoes."""

    id: int
    nome_arquivo_original: str
    status: str
    projeto_id: int
    projeto_nome: str
    data_criacao: datetime
    total_apontamentos: int

    # Ate quando o relatorio pode ser reaberto. Existe na resposta porque a
    # pergunta que traz o usuario a esta lista e "perdi a revisao, da para
    # recuperar?" — e a resposta util nao e "sim", e "sim, ate tal dia". Nulo
    # em revisao que nao chegou a receber prazo.
    data_expiracao: Optional[datetime] = None

    # Quantos apontamentos ainda esperam decisao. Distingue as duas linhas que
    # de fora parecem iguais: a revisao ja triada e a que foi interrompida no
    # meio da triagem — que e exatamente a que alguem esta procurando.
    total_pendentes: int = 0


class StatusOut(BaseModel):
    """Resposta do polling da barra de progresso."""

    revisao_id: int
    status: str
    etapa: int              # indice em ETAPAS_VISIVEIS; -1 = falha
    etapa_rotulo: str
    etapa_detalhe: Optional[str]   # ex.: "Analisando lote 3 de 12"
    total_etapas: int
    terminal: bool          # True quando nao ha mais o que esperar
    total_apontamentos: int
    nome_arquivo_original: str

    # Motivo da falha, em portugues e pronto para exibir. Nulo quando a revisao
    # nao falhou ou quando falhou antes de 2026-08-01 (nao havia onde gravar).
    # A tela cai no texto generico nesse caso — ver `erro-proc` no index.html.
    erro: Optional[str] = None

    # Custo estimado da revisao em dolar (2026-09-06), para quem a enviou. E
    # o mesmo `ia_custo_usd` que o painel do Admin soma; aqui sai UMA revisao,
    # a de quem pergunta — o painel agregado continua restrito porque mostra
    # nomes de arquivo de todos os clientes. Nulo = sem preco configurado na
    # epoca, ou revisao que ainda nao chamou a IA; a tela so mostra se houver.
    custo_usd: Optional[float] = None

    # --- Watchdog de etapa parada (ROB-4) --------------------------------
    # Aviso, nao veredito: a revisao continua em andamento e pode voltar a
    # avancar. Serve para encurtar a espera cega — antes disto, uma revisao com
    # o worker morto so dava sinal aos 45 minutos, ja encerrada como Falha.
    # Nulo quando nao ha o que dizer (revisao terminada, ou Redis fora do ar).
    aviso_parada: Optional[str] = None

    # --- Pacote revisado (RF-035) ---------------------------------------
    # A tela usa estes dois para decidir se mostra o botao de download e o
    # resumo do que entrou. `pacote_pronto` e derivado do arquivo existir em
    # disco, nao apenas do caminho estar gravado: um .zip removido pela
    # limpeza nao pode continuar sendo oferecido.
    pacote_pronto: bool = False
    resumo_aplicacao: Optional[dict] = None

    # --- Parecer andragogico (2026-08-01) --------------------------------
    # `None` significa NAO GERADO (revisao antiga, ou `IA_PARECER_ATIVO`
    # desligado) — a tela precisa distinguir isso de um parecer sem ressalvas,
    # ou mostraria "nada a apontar" para uma avaliacao que nunca rodou.
    parecer: Optional[dict] = None

    # --- O que foi e o que NAO foi revisado (2026-08-02) -----------------
    # Derivado, nao gravado: ver `app/services/cobertura.py`. Existe porque a
    # ausencia de apontamento estava sendo lida como aprovacao — em duas
    # ocasioes distintas, com usuarios diferentes, no mesmo dia.
    cobertura: Optional[dict] = None


def _pacote_disponivel(revisao: RevisaoSCORM) -> bool:
    """
    O pacote revisado existe E esta em disco?

    Conferir o disco, e nao apenas a coluna, e o que impede a tela de oferecer
    um download que devolveria 404: o job de limpeza remove os arquivos das
    revisoes expiradas, mas nao volta para apagar o caminho de cada linha.
    """
    caminho = revisao.caminho_pacote_revisado
    return bool(caminho) and os.path.isfile(caminho)


def _resumo_aplicacao(revisao: RevisaoSCORM) -> Optional[dict]:
    """Le o resumo gravado pelo worker. Resumo ilegivel e tratado como ausente."""
    if not revisao.resumo_aplicacao:
        return None
    try:
        valor = json.loads(revisao.resumo_aplicacao)
        return valor if isinstance(valor, dict) else None
    except json.JSONDecodeError:
        return None


def _parecer(revisao: RevisaoSCORM) -> Optional[dict]:
    """
    Le o parecer andragogico gravado pelo worker.

    Parecer ilegivel vira ausente pelo mesmo motivo do resumo: um JSON
    corrompido nao pode virar meia tela renderizada. `None` aqui e lido pela
    tela como "nao gerado", que e a verdade nos dois casos.
    """
    if not revisao.parecer_json:
        return None
    try:
        valor = json.loads(revisao.parecer_json)
        return valor if isinstance(valor, dict) else None
    except json.JSONDecodeError:
        return None


# Estados nao-terminais: se a revisao ficar parada num deles, ninguem esta
# trabalhando nela e ela precisa ser encerrada.
_ESTADOS_EM_ANDAMENTO = frozenset(
    {
        StatusRevisao.PENDENTE,
        StatusRevisao.EXTRAINDO,
        StatusRevisao.REVISANDO_IA,
        StatusRevisao.RENDERIZANDO,
        StatusRevisao.REVISANDO_VISUAL,
        StatusRevisao.APLICANDO_AJUSTES,
        StatusRevisao.GERANDO_PACOTE,
    }
)

# M14 (2026-08-15): os unicos estados a partir dos quais a geracao do pacote
# pode ser pedida. A reivindicacao atomica do POST /aplicar transiciona
# SOMENTE a partir deles, por UPDATE condicional conferindo linhas afetadas —
# leitura+escrita em dois passos e o que abria a janela de corrida, e
# `with_for_update` nao serve: o SQLite o ignora em silencio (ver o limite de
# uploads em upload.py).
_ESTADOS_APLICAVEIS = (StatusRevisao.CONCLUIDO, StatusRevisao.CONCLUIDO_PARCIAL)

# Tempo maximo que uma revisao pode ficar sem concluir antes de ser considerada
# abandonada. Generoso de proposito: um pacote grande com 40 lotes leva
# minutos, e encerrar cedo demais mataria trabalho legitimo.
MINUTOS_ABANDONO = int(os.getenv("REVISAO_MINUTOS_ABANDONO", "45"))

# ROB-4: minutos de SILENCIO do worker apos os quais a tela avisa
# "possivelmente travada" — muito antes dos 45 minutos do encerramento.
#
# O valor precisa ser maior que o passo legitimo mais lento, senao o aviso vira
# ruido e ensina a ignorar. Passos medidos, ja com o batimento por lote que o
# ROB-4 acrescentou: lote de texto ~20 s; lote visual de 4 telas 15 a 30 s; uma
# captura de tela ate 30 s (`RENDER_TIMEOUT_S`); parecer numa chamada so, ~1 min.
# O pior caso real e um lote com as 3 tentativas e espera progressiva, na casa
# de 2 a 3 minutos. Cinco minutos deixa folga sem transformar espera normal em
# alarme.
MINUTOS_SILENCIO_AVISO = int(os.getenv("REVISAO_MINUTOS_SILENCIO", "5"))


def _silencio_segundos(revisao: RevisaoSCORM) -> tuple[Optional[float], str]:
    """
    Segundos desde o ultimo sinal de vida do worker, e de ONDE o numero saiu.

    Extraida em 2026-08-05 porque o aviso (5 min) e o encerramento (45 min)
    mediam coisas DIFERENTES, e o encerramento media a errada: ele olhava a
    idade da revisao, nao o silencio. Efeito medido na revisao #43 — 55 min de
    trabalho legitimo, US$ 1,02 gastos, 111 apontamentos produzidos, e aos 45
    min o watchdog a declarou abandonada dizendo "o worker nao esta em
    execucao, envie o arquivo de novo". O worker estava vivo e batendo por lote.

    Agora as duas decisoes leem o MESMO numero, pela mesma razao que levou a
    precedencia de regras para `services/regras.py`: duas leituras da mesma
    pergunta divergem em silencio, e a divergencia aparece como contradicao na
    cara de quem esta esperando.

    Duas fontes, nesta ordem:

    1. **Batida do worker** (`progresso.segundos_de_silencio`), gravada a cada
       `definir_detalhe` e a cada `tocar`. E a medida boa: diz que o worker
       estava vivo naquele instante.
    2. **A criacao da revisao**, quando nao houve batida nenhuma. Cobre o caso
       mais comum de todos — o worker fora do ar, tarefa parada em `Pendente`,
       nada gravado no Redis.

    Returns:
        (segundos, fonte) — `(None, ...)` quando nao ha como medir.
    """
    silencio = segundos_de_silencio(revisao.id)
    if silencio is not None:
        return silencio, "sem avanco"

    criada = revisao.data_criacao
    if criada is None:
        return None, "sem sinal do processamento"
    # SQLite devolve datetime sem fuso; normalizamos para comparar.
    if criada.tzinfo is None:
        criada = criada.replace(tzinfo=timezone.utc)
    idade = (datetime.now(timezone.utc) - criada).total_seconds()
    return idade, "sem sinal do processamento"


def _aviso_de_parada(revisao: RevisaoSCORM, terminal: bool) -> Optional[str]:
    """
    Aviso de "possivelmente travada" antes do encerramento por abandono (ROB-4).

    O problema que resolve: entre o worker morrer e os 45 minutos do
    `_encerrar_se_abandonada`, a tela mostrava uma barra de progresso viva e nada
    mais. Quem enviou o arquivo ficava esperando **45 minutos** para receber uma
    falha que ja era certa no primeiro minuto — e, se decidisse esperar, esperava
    olhando um progresso que nunca ia mudar.

    Duas fontes de silencio, nesta ordem:

    1. **Batida do worker** (`progresso.segundos_de_silencio`), gravada a cada
       `definir_detalhe` e a cada `tocar`. E a medida boa: diz que o worker
       estava vivo naquele instante.
    2. **A criacao da revisao**, quando nao houve batida nenhuma. Cobre o caso
       mais comum de todos — o worker nao esta no ar, a tarefa nunca saiu de
       `Pendente` e nada foi gravado no Redis.

    Nunca avisa quando: a revisao terminou (nao ha o que esperar), o Redis esta
    fora do ar E a revisao e recente, ou o silencio ainda esta abaixo do limiar.
    Preferir o silencio ao alarme fraco e deliberado: aviso que aparece em
    revisao saudavel ensina a ignorar avisos, e o proximo sera o verdadeiro.
    """
    if terminal or revisao.status not in _ESTADOS_EM_ANDAMENTO:
        return None

    silencio, fonte = _silencio_segundos(revisao)
    if silencio is None:
        return None

    if silencio < MINUTOS_SILENCIO_AVISO * 60:
        return None

    minutos = int(silencio // 60)
    return (
        f"Esta revisao esta {minutos} min {fonte}. Ela pode simplesmente estar "
        f"num lote demorado, mas a causa mais comum e o worker nao estar em "
        f"execucao — confira a janela do iniciar-worker.bat. Sem avanco, ela "
        f"sera encerrada automaticamente aos {MINUTOS_ABANDONO} min."
    )


def _encerrar_se_abandonada(db: Session, revisao: RevisaoSCORM) -> bool:
    """
    Marca como `Falha` uma revisao presa em estado nao-terminal.

    Necessario porque o worker pode morrer no meio do processamento (queda do
    servidor, `Ctrl+C`). Sem isso a revisao fica "Revisando IA" para sempre e a
    interface faz polling indefinidamente — problema observado em uso real,
    cuja unica saida era intervencao manual no banco.

    **Mede SILENCIO, nao duracao (corrigido em 2026-08-05).** Ate aqui a conta
    era `agora - data_criacao`, o que confunde duas coisas opostas: "ninguem
    esta trabalhando nisto" e "isto da trabalho". Toda revisao legitimamente
    longa era executada — a #43 gastou US$ 1,02, produziu 111 apontamentos e
    recebeu, aos 45 min, a mensagem "o worker nao esta em execucao, envie o
    arquivo de novo". Seguir aquela instrucao gastaria o dobro.

    Returns:
        True se encerrou agora.
    """
    if revisao.status not in _ESTADOS_EM_ANDAMENTO:
        return False

    silencio, fonte = _silencio_segundos(revisao)
    if silencio is None or silencio < MINUTOS_ABANDONO * 60:
        return False

    preso_em = revisao.status.value
    minutos = int(silencio // 60)

    # M15: `Pendente` e o unico estado em que ha algo melhor a fazer do que
    # declarar Falha — a tarefa nunca chegou ao worker (processo web morto
    # entre o commit e o `.delay()`, ou fila que perdeu a mensagem), nada foi
    # gasto, e re-enfileirar UMA vez resolve sem pedir novo upload. O
    # reconciliador re-enfileira com marcador ATOMICO na auditoria e encerra
    # com a causa escrita se a retentativa tambem nao for consumida.
    if revisao.status is StatusRevisao.PENDENTE:
        return svc_reconciliador.reconciliar_pendente(db, revisao, minutos)
    if fonte == "sem avanco":
        # Houve batida: o worker chegou a rodar e parou depois. Mandar "rode o
        # iniciar-worker.bat" aqui seria mandar procurar problema que nao
        # existe — a janela pode estar aberta e o processo morto no meio.
        motivo = (
            f"A revisao passou {minutos} minutos sem nenhum avanco e foi "
            "encerrada. O processamento comecou e parou no meio: confira a "
            "janela do worker, que deve ter registrado o motivo."
        )
    else:
        # Nenhuma batida em momento nenhum: o caso comum e o worker fora do ar.
        motivo = (
            f"A revisao ficou {minutos} minutos sem nenhum sinal de "
            "processamento e foi encerrada. A causa mais comum e o worker nao "
            "estar em execucao — rode iniciar-worker.bat e envie o arquivo de "
            "novo."
        )
    # M17: escrita CONDICIONAL. Se o worker concluiu entre a leitura la em
    # cima e esta linha, encerrar agora sobrescreveria um `Concluido` legitimo
    # com `Falha` — a regressao exata que o M17 proibe. Quem afetou 0 linhas
    # nao encerrou nada, e o /status derivara do estado verdadeiro.
    if not transicionar(
        db, revisao, StatusRevisao.FALHA,
        valores={"erro": motivo},
        apenas_de=_ESTADOS_EM_ANDAMENTO,
    ):
        return False
    logger.warning(
        "Revisao %s encerrada por abandono: %d min em '%s' sem concluir.",
        revisao.id, MINUTOS_ABANDONO, preso_em,
    )
    return True


# ---------------------------------------------------------------------------
# GET /api/v1/meus-projetos
# ---------------------------------------------------------------------------
@router.get(
    "/meus-projetos",
    response_model=list[ProjetoOut],
    summary="Projetos que o usuario tem permissao de operar (RF-003/RF-004)",
)
def meus_projetos(
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> list[ProjetoOut]:
    """
    Lista os pares cliente/projeto disponiveis para o usuario autenticado.

    Apenas registros ATIVOS: um cliente ou projeto inativado desaparece do
    seletor sem precisar de nenhuma logica extra na interface.
    """
    stmt = (
        select(ProjetoCurso, Cliente)
        .join(Cliente, Cliente.id == ProjetoCurso.cliente_id)
        .where(ProjetoCurso.is_active.is_(True), Cliente.is_active.is_(True))
    )

    stmt = restringir_aos_projetos_visiveis(stmt, usuario, ProjetoCurso.id)
    stmt = stmt.order_by(Cliente.nome, ProjetoCurso.nome)

    return [
        ProjetoOut(
            projeto_id=projeto.id,
            projeto_nome=projeto.nome,
            cliente_id=cliente.id,
            cliente_nome=cliente.nome,
        )
        for projeto, cliente in db.execute(stmt).all()
    ]


# ---------------------------------------------------------------------------
# Self-service de projeto (2026-09-07)
# ---------------------------------------------------------------------------
# Decisao do responsavel: "o revisor precisa sim criar um projeto no sistema;
# nao pode ficar so em cima de mim. Cada pessoa e responsavel pelo que vai
# criar". Ate aqui criar cliente/projeto era `get_current_admin` — e com um
# Admin so, toda revisao nova esperava por ele.
#
# O que muda e o que NAO muda, de proposito:
#   - qualquer usuario ativo CRIA projeto (em cliente existente ou novo) e e
#     VINCULADO ao que criou — sem o vinculo ele nao veria o proprio projeto
#     no seletor (`restringir_aos_projetos_visiveis`);
#   - editar, renomear e DESATIVAR cliente ou projeto continuam so do Admin
#     (`PATCH /admin/...`): um revisor desativar a GOL sumiria com o trabalho
#     de todo mundo;
#   - a auditoria grava quem criou (`cliente.criar`/`projeto.criar`), que e a
#     forma concreta de "cada pessoa e responsavel pelo que cria".
#
# Cliente novo com nome ja existente (ignorando caixa) e REUSADO, nao
# recusado: quem digita "gol" quer a GOL, e um 409 aqui so ensinaria a criar
# "GOL " com espaco. Projeto com nome repetido dentro do mesmo cliente e 409,
# porque ai sao dois lugares diferentes com o mesmo nome — o ambiguo.


class ClienteOut(BaseModel):
    cliente_id: int
    nome: str


class ProjetoNovoIn(BaseModel):
    nome: str
    cliente_id: Optional[int] = None
    cliente_nome: Optional[str] = None


@router.get(
    "/clientes",
    response_model=list[ClienteOut],
    summary="Clientes ativos, para escolher ao criar um projeto",
)
def listar_clientes(
    _usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> list[ClienteOut]:
    linhas = db.execute(
        select(_Cliente).where(_Cliente.is_active.is_(True)).order_by(_Cliente.nome)
    ).scalars().all()
    return [ClienteOut(cliente_id=c.id, nome=c.nome) for c in linhas]


@router.post(
    "/projetos",
    response_model=ProjetoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Cria um projeto (e o cliente, se novo) e vincula quem criou",
)
def criar_projeto_self_service(
    dados: ProjetoNovoIn,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ProjetoOut:
    nome = " ".join((dados.nome or "").split())
    if not nome:
        raise HTTPException(status_code=422, detail="Informe o nome do projeto.")
    if len(nome) > 255:
        raise HTTPException(status_code=422, detail="Nome do projeto longo demais (max. 255).")

    cliente: Optional[_Cliente] = None
    cliente_criado = False
    if dados.cliente_id is not None:
        cliente = db.get(_Cliente, dados.cliente_id)
        if cliente is None:
            raise HTTPException(status_code=404, detail="Cliente nao encontrado.")
    else:
        cnome = " ".join((dados.cliente_nome or "").split())
        if not cnome:
            raise HTTPException(
                status_code=422,
                detail="Escolha um cliente da lista ou informe o nome do novo cliente.",
            )
        if len(cnome) > 255:
            raise HTTPException(status_code=422, detail="Nome do cliente longo demais (max. 255).")
        cliente = db.execute(
            select(_Cliente).where(func.lower(_Cliente.nome) == cnome.lower())
        ).scalar_one_or_none()
        if cliente is None:
            cliente = _Cliente(nome=cnome)
            db.add(cliente)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                raise HTTPException(status_code=409, detail=f"Ja existe um cliente '{cnome}'.")
            db.refresh(cliente)
            cliente_criado = True
            registrar_auditoria(
                db, usuario, _AcaoAud.CLIENTE_CRIAR, f"cliente:{cliente.id}",
                detalhe=f"nome={cnome!r} (criado ao abrir projeto)",
            )
    if not cliente.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este cliente esta desativado; peca ao Admin para reativa-lo.",
        )

    projeto = _Projeto(cliente_id=cliente.id, nome=nome, is_active=True)
    db.add(projeto)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Ja existe um projeto '{nome}' em '{cliente.nome}'. Escolha-o na lista.",
        )
    db.refresh(projeto)

    # O vinculo e o que faz o projeto APARECER para quem o criou. Para o
    # Admin e redundante (ele ve tudo) e inofensivo; ficar condicional
    # criaria dois caminhos para a mesma acao.
    db.add(_Vinculo(usuario_id=usuario.id, projeto_id=projeto.id))
    db.commit()

    registrar_auditoria(
        db, usuario, _AcaoAud.PROJETO_CRIAR, f"projeto:{projeto.id}",
        detalhe=(f"nome={nome!r} cliente={cliente.nome!r}"
                 f"{' (cliente novo)' if cliente_criado else ''} self-service"),
    )
    logger.info(
        "Projeto %s criado por %s em cliente %s (self-service%s).",
        projeto.id, usuario.email, cliente.id, ", cliente novo" if cliente_criado else "",
    )
    return ProjetoOut(
        projeto_id=projeto.id, projeto_nome=projeto.nome,
        cliente_id=cliente.id, cliente_nome=cliente.nome,
    )


# ---------------------------------------------------------------------------
# Regras DO PROJETO, cadastradas por quem revisa (2026-09-08)
# ---------------------------------------------------------------------------
# Pedido do responsavel, em palavras dele: *"quero que revisor possa cadastrar
# regra. NAO pode depender de mim."* E a continuacao direta da decisao de
# 07/09 — quem revisa cria o projeto onde vai trabalhar — para o caso que ele
# levantou: *"pode ser que tenha uma regra especifica para aquele projeto"*.
#
# O que abre, e o que continua fechado
# ------------------------------------
# Abre **so o nivel do PROJETO**, e so nos projetos em que a pessoa tem
# vinculo. Cliente e padrao da casa continuam exclusivos do Admin, e a razao e
# de alcance: uma regra de cliente vale para TODOS os projetos daquele
# cliente, inclusive os de outras pessoas. Um revisor cadastrar "Cliente" em
# minuscula no nivel da GOL mudaria a revisao de todo mundo — o oposto do
# isolamento que o responsavel escolheu em 08/09.
#
# A precedencia do RF-014 e o que faz isso funcionar sem conflito: projeto
# vence cliente, que vence a casa. Entao a regra que a pessoa cadastra no
# projeto dela SOBREPOE a do cliente naquele projeto, e nao encosta nos
# outros.
#
# `nao_negociavel` fica FORA
# --------------------------
# A marca inverte a precedencia (regra da casa marcada assim vence o projeto)
# e registra conflito. Deixar um revisor marcar isso seria dar a ele a
# alavanca que existe para o Admin proteger o padrao da casa CONTRA o projeto.
# Nasce sempre `False` aqui; quem precisa dela pede ao Admin.
#
# Desativar, nao apagar
# ---------------------
# Erro de digitacao numa regra tem de ter saida, senao repete o problema do
# "ZZ TESTE": entrada sem saida. Mas apagar catalogo apagaria tambem o motivo
# pelo qual uma revisao passada apontou o que apontou — e o `regras_snapshot`
# (RF-041) congela o que valeu em cada revisao, entao o historico sobrevive de
# um jeito, mas a linha do catalogo e a explicacao viva. Desativar resolve o
# erro de digitacao sem tocar no passado, que e a mesma regra de cliente e
# projeto.


class RegraProjetoEntrada(BaseModel):
    tipo: TipoRegra
    termo: str = Field(min_length=1, max_length=255)
    recomendacao: str = Field(min_length=1, max_length=500)
    severidade: SeveridadeApontamento = SeveridadeApontamento.MEDIA
    escopo: EscopoApontamento = EscopoApontamento.TEXTO


class RegraProjetoSaida(BaseModel):
    id: int
    tipo: TipoRegra
    termo: str
    recomendacao: str
    severidade: SeveridadeApontamento
    escopo: EscopoApontamento
    is_active: bool
    # De onde a regra vem: "projeto" (desta pessoa), "cliente" ou "casa". E o
    # campo que faz a lista ser util — sem ele o revisor ve trinta linhas e nao
    # sabe quais ele pode mexer.
    nivel: str
    editavel: bool


def _nivel_da_regra(regra: RegraEstilo, projeto_id: int) -> tuple[str, bool]:
    """`(nivel, editavel)`. So a regra DESTE projeto e editavel pelo revisor."""
    if regra.projeto_id == projeto_id:
        return "projeto", True
    if regra.cliente_id is not None:
        return "cliente", False
    return "casa", False


@router.get("/projetos/{projeto_id}/regras",
            response_model=list[RegraProjetoSaida])
def listar_regras_do_projeto(
    projeto_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> list[RegraProjetoSaida]:
    """
    O catalogo que ALCANCA este projeto: casa, cliente dele e o proprio projeto.

    Mesma consulta que o Admin ve em `/admin/regras?projeto_id=`, e de
    proposito: duas versoes da pergunta "quais regras valem aqui?" divergiriam,
    e a que o revisor le tem de ser a que o worker manda para a IA.

    404 quando a pessoa nao tem vinculo com o projeto — nunca 403, pela mesma
    politica do resto do sistema: 403 confirmaria que o projeto existe.
    """
    projeto = validar_acesso_projeto(db, usuario, projeto_id)
    regras = db.execute(
        select(RegraEstilo)
        .where(
            RegraEstilo.revisao_id.is_(None),
            RegraEstilo.is_active.is_(True),
            or_(
                RegraEstilo.cliente_id.is_(None),
                and_(
                    RegraEstilo.cliente_id == projeto.cliente_id,
                    or_(
                        RegraEstilo.projeto_id.is_(None),
                        RegraEstilo.projeto_id == projeto_id,
                    ),
                ),
            ),
        )
        .order_by(RegraEstilo.termo)
    ).scalars().all()

    saida = []
    for r in regras:
        nivel, editavel = _nivel_da_regra(r, projeto_id)
        saida.append(RegraProjetoSaida(
            id=r.id, tipo=r.tipo, termo=r.termo, recomendacao=r.recomendacao,
            severidade=r.severidade, escopo=r.escopo, is_active=r.is_active,
            nivel=nivel, editavel=editavel,
        ))
    return saida


@router.post("/projetos/{projeto_id}/regras",
             response_model=RegraProjetoSaida, status_code=201)
def criar_regra_do_projeto(
    projeto_id: int,
    dados: RegraProjetoEntrada,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> RegraProjetoSaida:
    """
    Cria uma regra NO NIVEL DO PROJETO. Ver o cabecalho da secao.

    409 quando o mesmo termo ja existe neste projeto — a mensagem diz o que
    fazer, porque o `UNIQUE` parcial do banco viraria 500 sem isto.
    """
    projeto = validar_acesso_projeto(db, usuario, projeto_id)

    termo = dados.termo.strip()
    existente = db.execute(
        select(RegraEstilo).where(
            RegraEstilo.projeto_id == projeto_id,
            RegraEstilo.revisao_id.is_(None),
            func.lower(RegraEstilo.termo) == termo.lower(),
        )
    ).scalars().first()
    if existente is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Este projeto ja tem uma regra para '{existente.termo}'. "
                "Edite a que existe em vez de criar outra — duas regras para o "
                "mesmo termo apareceriam as duas no pedido a IA."
            ),
        )

    regra = RegraEstilo(
        tipo=dados.tipo,
        termo=termo,
        recomendacao=dados.recomendacao.strip(),
        severidade=dados.severidade,
        escopo=dados.escopo,
        cliente_id=projeto.cliente_id,
        projeto_id=projeto_id,
        # Ver o cabecalho: a marca que INVERTE a precedencia fica com o Admin.
        nao_negociavel=False,
    )
    db.add(regra)
    db.commit()
    db.refresh(regra)
    registrar_auditoria(
        db, usuario, AcaoAuditoria.REGRA_CRIAR, f"regra:{regra.id}",
        detalhe=(
            f"regra de PROJETO criada por quem revisa: '{regra.termo}' "
            f"({regra.tipo.value}) no projeto {projeto_id}"
        ),
    )
    logger.info(
        "regra de projeto criada id=%s projeto=%s por=%s",
        regra.id, projeto_id, usuario.email,
    )
    nivel, editavel = _nivel_da_regra(regra, projeto_id)
    return RegraProjetoSaida(
        id=regra.id, tipo=regra.tipo, termo=regra.termo,
        recomendacao=regra.recomendacao, severidade=regra.severidade,
        escopo=regra.escopo, is_active=regra.is_active,
        nivel=nivel, editavel=editavel,
    )


@router.delete("/projetos/{projeto_id}/regras/{regra_id}", status_code=204)
def desativar_regra_do_projeto(
    projeto_id: int,
    regra_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> None:
    """
    DESATIVA uma regra deste projeto (nao apaga). Ver o cabecalho da secao.

    404 quando a regra nao e deste projeto — inclusive quando e do cliente ou
    da casa. Um revisor nao desliga a regra que vale para os outros, e a
    resposta nao diferencia "nao existe" de "nao e sua".
    """
    validar_acesso_projeto(db, usuario, projeto_id)
    regra = db.get(RegraEstilo, regra_id)
    if regra is None or regra.projeto_id != projeto_id or \
            regra.revisao_id is not None:
        raise HTTPException(
            status_code=404,
            detail=("Regra nao encontrada neste projeto. Regras do cliente e "
                    "padroes da casa sao mantidos pelo Admin."),
        )
    if not regra.is_active:
        return
    regra.is_active = False
    db.commit()
    registrar_auditoria(
        db, usuario, AcaoAuditoria.REGRA_EDITAR, f"regra:{regra_id}",
        detalhe=(f"regra de PROJETO desativada por quem revisa: "
                 f"'{regra.termo}' no projeto {projeto_id}"),
    )


# ---------------------------------------------------------------------------
# GET /api/v1/revisoes
# ---------------------------------------------------------------------------
@router.get(
    "/revisoes",
    response_model=list[RevisaoResumoOut],
    summary="Historico de revisoes acessiveis ao usuario (RF-022)",
)
def listar_revisoes(
    limite: int = Query(default=20, ge=1, le=100),
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> list[RevisaoResumoOut]:
    """
    Historico mais recente primeiro.

    O escopo e o PROJETO, nao a autoria: quem atua num projeto ve as revisoes
    dele, inclusive as enviadas por colegas da Equipe de Revisao (RF-040).
    """
    total_apontamentos = (
        select(func.count(Apontamento.id))
        .where(Apontamento.revisao_id == RevisaoSCORM.id)
        .scalar_subquery()
    )
    total_pendentes = (
        select(func.count(Apontamento.id))
        .where(
            Apontamento.revisao_id == RevisaoSCORM.id,
            Apontamento.status == StatusApontamento.PENDENTE,
        )
        .scalar_subquery()
    )

    stmt = (
        select(RevisaoSCORM, ProjetoCurso.nome, total_apontamentos, total_pendentes)
        .join(ProjetoCurso, ProjetoCurso.id == RevisaoSCORM.projeto_id)
    )

    stmt = restringir_aos_projetos_visiveis(stmt, usuario, RevisaoSCORM.projeto_id)
    stmt = stmt.order_by(RevisaoSCORM.id.desc()).limit(limite)

    return [
        RevisaoResumoOut(
            id=rev.id,
            nome_arquivo_original=rev.nome_arquivo_original,
            status=rev.status.value,
            projeto_id=rev.projeto_id,
            projeto_nome=projeto_nome,
            data_criacao=rev.data_criacao,
            total_apontamentos=qtd or 0,
            data_expiracao=rev.data_expiracao,
            total_pendentes=pendentes or 0,
        )
        for rev, projeto_nome, qtd, pendentes in db.execute(stmt).all()
    ]


# ---------------------------------------------------------------------------
# GET /api/v1/revisoes/{revisao_id}/status
# ---------------------------------------------------------------------------
@router.get(
    "/revisoes/{revisao_id}/status",
    response_model=StatusOut,
    summary="Estado atual do processamento (para a barra de progresso)",
)
def status_revisao(
    revisao_id: int,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> StatusOut:
    """
    Endpoint leve, feito para ser chamado a cada poucos segundos.

    Consulta apenas a revisao e a contagem de apontamentos — nao carrega os
    apontamentos em si, para nao pesar durante o polling.
    """
    revisao = validar_acesso_revisao(db, usuario, revisao_id)

    total = db.execute(
        select(func.count(Apontamento.id)).where(Apontamento.revisao_id == revisao_id)
    ).scalar_one()

    # Detecta revisao abandonada ANTES de responder: um worker morto deixa a
    # revisao num estado nao-terminal para sempre, e a tela fica em polling
    # eterno. Aqui ela e encerrada como Falha e o usuario recebe um estado
    # terminal, com explicacao.
    _encerrar_se_abandonada(db, revisao)

    # TUDO que deriva do status e derivado DEPOIS do encerramento — achado N.3
    # da auditoria de 2026-08-04. Antes, `etapa`, `rotulo` e `terminal` saiam
    # daqui de cima e `status` era relido do objeto la embaixo: no unico ciclo em
    # que o watchdog encerra a revisao, a resposta afirmava duas coisas
    # incompativeis ao mesmo tempo — `status: "Falha"` com `terminal: false` e a
    # etapa de um passo em andamento.
    #
    # O efeito medido era pequeno (a tela le `if (!s.terminal) return` e demorava
    # um ciclo de 3 s a mais para mostrar o erro), mas a forma da falha e a que
    # este projeto persegue: a API afirmando o contrario de si mesma na MESMA
    # resposta. Quem consome nao tem como escolher em qual das duas acreditar.
    #
    # Nao ha mais nada a recalcular abaixo: a ordem — encerrar, depois derivar —
    # e o que impede a proxima derivacao de nascer dessincronizada.
    etapa, rotulo, terminal = _ETAPAS.get(
        revisao.status, (0, revisao.status.value, False)
    )

    return StatusOut(
        revisao_id=revisao.id,
        status=revisao.status.value,
        etapa=etapa,
        etapa_rotulo=rotulo,
        # Detalhe vem do Redis (publicado pelo worker). None se indisponivel —
        # a tela apenas nao mostra a linha extra.
        etapa_detalhe=None if terminal else obter_detalhe(revisao_id),
        aviso_parada=_aviso_de_parada(revisao, terminal),
        total_etapas=len(ETAPAS_VISIVEIS),
        terminal=terminal,
        total_apontamentos=total,
        nome_arquivo_original=revisao.nome_arquivo_original,
        erro=revisao.erro,
        custo_usd=revisao.ia_custo_usd,
        pacote_pronto=_pacote_disponivel(revisao),
        resumo_aplicacao=_resumo_aplicacao(revisao),
        parecer=_parecer(revisao),
        cobertura=_cobertura(db, revisao, terminal),
    )


def _cobertura(db: Session, revisao: RevisaoSCORM, terminal: bool) -> Optional[dict]:
    """
    Quadro de cobertura, so quando a revisao terminou.

    Antes do fim nao ha o que declarar: a revisao ainda pode gerar apontamento
    visual no proximo bloco, e um "nao foi revisado" que muda de ideia sozinho
    treina o leitor a nao acreditar no aviso.

    Falha aqui NAO derruba o status: a cobertura e informacao adicional, e
    perder a tela inteira de resultados para nao mostrar um paragrafo seria
    trocar um problema pequeno por um grande.
    """
    if not terminal:
        return None
    try:
        return svc_cobertura.descrever(db, revisao)
    except Exception:
        logger.exception("Revisao %s: falha ao montar a cobertura.", revisao.id)
        return None


# ---------------------------------------------------------------------------
# POST /api/v1/revisoes/{revisao_id}/cancelar
# ---------------------------------------------------------------------------
@router.post(
    "/revisoes/{revisao_id}/cancelar",
    response_model=StatusOut,
    summary="Cancela uma revisao em andamento",
)
def cancelar_revisao(
    revisao_id: int,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> StatusOut:
    """
    Encerra uma revisao presa ou indesejada, marcando-a como `Falha`.

    Existe porque antes nao havia saida: se o worker morresse no meio do
    processamento, a revisao ficava em estado intermediario indefinidamente e
    a unica solucao era alterar o banco na mao.

    O cancelamento e COOPERATIVO: a API deposita um pedido no Redis e o worker
    o consulta na fronteira de cada lote, parando por vontade propria. Assim o
    lote em curso e pago mas nenhum dos seguintes e — e o custo interrompido
    de verdade, nao apenas o rotulo na tela.

    Desde o M17 (2026-08-15) o Redis so ACELERA; quem decide e o banco: a
    `Falha` gravada aqui e relida pelo worker nos mesmos checkpoints, entao
    um restart do Redis (que apaga o pedido — TTL de 6 h) nao faz mais o
    worker concluir por cima do cancelamento.

    Matar a tarefa (`revoke(terminate=True)`) seria pior: no Windows o pool
    obrigatorio e `solo`, entao terminar mata o worker inteiro, e com
    `task_acks_late=True` a tarefa morta volta para a fila e o pacote e
    reprocessado — o cancelamento cobraria a API novamente.
    """
    revisao = validar_acesso_revisao(db, usuario, revisao_id)

    if revisao.status not in _ESTADOS_EM_ANDAMENTO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A revisao ja esta em estado terminal ('{revisao.status.value}') "
                "e nao pode ser cancelada."
            ),
        )

    anterior = revisao.status.value

    # Pedido ANTES do commit: se o worker terminar um lote nesse intervalo, ele
    # ja encontra o pedido. Na ordem inversa haveria uma janela em que o status
    # diz "cancelada" e o worker segue gastando.
    pedido_entregue = pedir_cancelamento(revisao_id)

    # M17: o encerramento e um UPDATE condicional — a checagem la em cima e
    # consultiva, e o worker pode ter concluido nesta janela. A transacao de
    # leitura fecha antes da escrita pela mesma regra do M14: no SQLite,
    # transacao que leu e depois escreve promove a trava com outro escritor
    # ativo e pode receber `database is locked` imediato.
    db.commit()
    if not transicionar(
        db, revisao, StatusRevisao.FALHA, apenas_de=_ESTADOS_EM_ANDAMENTO
    ):
        # A revisao terminou entre a checagem e a escrita. Cancelar agora
        # regrediria um terminal — e o pedido depositado no Redis, que o
        # worker ja nao vai consumir, e removido para nao abortar um futuro
        # reprocessamento desta mesma revisao.
        limpar_cancelamento(revisao_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A revisao terminou ('{revisao.status.value}') antes do "
                "cancelamento ser efetivado, e nao foi cancelada."
            ),
        )
    limpar_detalhe(revisao_id)  # remove "Analisando lote X de Y" da tela

    registrar_auditoria(
        db,
        usuario,
        AcaoAuditoria.REVISAO_CANCELAR,
        recurso=f"revisao:{revisao_id}",
        detalhe=(
            f"cancelada pelo usuario em '{anterior}'"
            + ("" if pedido_entregue else " (pedido ao worker NAO entregue: Redis indisponivel)")
        ),
    )

    if not pedido_entregue:
        # Sem Redis nao ha como avisar o worker. A revisao fica marcada como
        # encerrada, mas o processamento em curso segue ate o fim. Registrar
        # em log e melhor que fingir que a interrupcao ocorreu.
        logger.warning(
            "Revisao %s marcada como cancelada, mas o pedido nao chegou ao "
            "worker (Redis indisponivel). O processamento em curso seguira.",
            revisao_id,
        )

    etapa, rotulo, terminal = _ETAPAS[StatusRevisao.FALHA]
    return StatusOut(
        revisao_id=revisao.id,
        status=revisao.status.value,
        etapa=etapa,
        etapa_rotulo=rotulo,
        etapa_detalhe=None,
        total_etapas=len(ETAPAS_VISIVEIS),
        terminal=terminal,
        total_apontamentos=0,
        nome_arquivo_original=revisao.nome_arquivo_original,
        custo_usd=revisao.ia_custo_usd,
    )


# ---------------------------------------------------------------------------
# POST /api/v1/revisoes/{revisao_id}/aplicar   (RF-035)
# ---------------------------------------------------------------------------
class AplicacaoAceitaOut(BaseModel):
    """Resposta do pedido de geracao do pacote revisado."""

    revisao_id: int
    aprovados: int          # aceitos na triagem
    aplicaveis: int         # dos aceitos, quantos o sistema pode escrever
    mensagem: str


@router.post(
    "/revisoes/{revisao_id}/aplicar",
    response_model=AplicacaoAceitaOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Aplica os ajustes aprovados e gera o pacote SCORM revisado",
    responses={
        409: {"description": "Revisao nao concluida, ou geracao ja em andamento."},
        422: {"description": "Nenhum ajuste aprovado pode ser aplicado."},
    },
)
def aplicar_ajustes(
    revisao_id: int,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> AplicacaoAceitaOut:
    """
    Enfileira a escrita dos ajustes APROVADOS numa copia do pacote.

    Fluxo invertido da v1.3: o sistema nunca corrige sozinho. Primeiro o
    revisor tria (`PUT /apontamentos/{id}`), depois pede a geracao aqui. So
    apontamentos com status `Aceito` entram, e apenas os que passam por
    `auto_aplicavel` — o que exclui ajustes subjetivos, visuais, texto em
    codigo JavaScript e trechos sem ancora confiavel.

    A verificacao de 422 acontece AQUI, antes de enfileirar, para o usuario
    receber a explicacao na hora em que clicou, e nao descobrir depois que a
    tarefa nao produziu nada.
    """
    from app.services.pacote import separar_aprovados

    revisao = validar_acesso_revisao(db, usuario, revisao_id)

    if revisao.status in _ESTADOS_EM_ANDAMENTO:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"A revisao esta em '{revisao.status.value}'. Aguarde a conclusao "
                "antes de gerar o pacote."
            ),
        )
    if revisao.status == StatusRevisao.FALHA:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A revisao falhou; nao ha relatorio para aplicar.",
        )

    aplicaveis, bloqueados = separar_aprovados(list(revisao.apontamentos))
    if not aplicaveis:
        # 422 e nao 400: o pedido esta bem formado, mas o ESTADO dos dados nao
        # permite atende-lo. A mensagem diz o que fazer.
        if bloqueados:
            detalhe = (
                f"Os {len(bloqueados)} ajustes aprovados nao podem ser aplicados "
                f"automaticamente. Motivo do primeiro: {bloqueados[0][1]}"
            )
        else:
            detalhe = (
                "Nenhum apontamento foi aprovado ainda. Aceite os ajustes "
                "desejados no relatorio antes de gerar o pacote."
            )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detalhe
        )

    # M14 (2026-08-15): a reivindicacao do estado e ATOMICA e acontece AQUI,
    # antes de enfileirar — nao no worker, depois. Ate esta data o endpoint
    # lia, checava e enfileirava sem escrever nada, e quem gravava
    # APLICANDO_AJUSTES era a tarefa, depois do `.delay()`: duas requisicoes
    # na janela geravam duas tarefas sobre a MESMA pasta fixa
    # (`aplicar_<id>`), com o `limpar_pasta` de uma apagando o trabalho da
    # outra. Quem afetou 1 linha reivindicou; quem afetou 0 perdeu a corrida.
    status_anterior = revisao.status
    # A transacao de LEITURA fecha antes da reivindicacao. As checagens acima
    # sao consultivas — quem decide e o UPDATE condicional — e a reivindicacao
    # deve ser uma transacao de ESCRITA propria e curta: no SQLite, transacao
    # que leu e depois escreve promove a trava com outro escritor ativo (o
    # worker grava status desta mesma revisao neste mesmo banco) e pode
    # receber `database is locked` imediato, por desenho anti-deadlock, sem
    # esperar o busy timeout. No Postgres e inocuo.
    db.commit()
    linhas = (
        db.query(RevisaoSCORM)
        .filter(
            RevisaoSCORM.id == revisao.id,
            RevisaoSCORM.status.in_(_ESTADOS_APLICAVEIS),
        )
        .update(
            {RevisaoSCORM.status: StatusRevisao.APLICANDO_AJUSTES},
            synchronize_session=False,
        )
    )
    db.commit()
    if linhas == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "A geracao do pacote ja esta em andamento para esta revisao. "
                "Aguarde a conclusao."
            ),
        )

    try:
        registrar_auditoria(
            db,
            usuario,
            AcaoAuditoria.PACOTE_GERAR,
            recurso=f"revisao:{revisao_id}",
            detalhe=f"{len(aplicaveis)} aplicaveis de {len(aplicaveis) + len(bloqueados)} aprovados",
        )

        # Import local: o router nao deve depender do worker no import, senao
        # subir a API passaria a exigir o Celery carregado.
        from app.worker.tasks import aplicar_ajustes_task

        # O terminal de ORIGEM viaja com a tarefa (decisao B do responsavel,
        # 2026-08-16): revisao `Concluido Parcial` que gera pacote volta a
        # `Concluido Parcial` — ate aqui ela virava `Concluido`, e o marcador
        # de parcialidade sumia: quem olhasse depois leria cobertura total
        # numa revisao que nunca cobriu tudo. Vai como argumento, e nao como
        # coluna, porque a reivindicacao do M14 ja apagou o status de origem
        # da tabela, e o redelivery do Celery reentrega a MESMA mensagem com
        # os MESMOS argumentos — a informacao sobrevive ao crash do worker.
        aplicar_ajustes_task.delay(revisao_id, status_anterior.value)
    except Exception:
        # Fila indisponivel (ou qualquer falha entre a reivindicacao e a
        # publicacao): devolver o estado que existia, senao a revisao fica
        # presa em APLICANDO_AJUSTES sem tarefa nenhuma ate o watchdog dos
        # 45 min mata-la. O relatorio esta intacto e tentar de novo resolve.
        # A reversao e condicional para nao atropelar uma tarefa que, por
        # alguma via, ja tenha comecado a escrever estado.
        db.rollback()
        db.query(RevisaoSCORM).filter(
            RevisaoSCORM.id == revisao.id,
            RevisaoSCORM.status == StatusRevisao.APLICANDO_AJUSTES,
        ).update(
            {RevisaoSCORM.status: status_anterior}, synchronize_session=False
        )
        db.commit()
        logger.exception(
            "Revisao %s: falha ao enfileirar a geracao do pacote; estado "
            "revertido para '%s'.", revisao_id, status_anterior.value,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Nao foi possivel enfileirar a geracao do pacote (fila "
                "indisponivel). O relatorio esta intacto; tente novamente."
            ),
        )

    return AplicacaoAceitaOut(
        revisao_id=revisao_id,
        aprovados=len(aplicaveis) + len(bloqueados),
        aplicaveis=len(aplicaveis),
        mensagem=(
            f"Gerando o pacote com {len(aplicaveis)} ajuste(s). "
            "Acompanhe o andamento na tela."
        ),
    )


# ---------------------------------------------------------------------------
# GET /api/v1/revisoes/{revisao_id}/pacote   (RF-035)
# ---------------------------------------------------------------------------
@router.get(
    "/revisoes/{revisao_id}/pacote",
    summary="Baixa o pacote SCORM revisado",
    response_class=FileResponse,
    responses={
        200: {
            "content": {"application/zip": {"schema": {"type": "string",
                                                       "format": "binary"}}},
            "description": "Pacote SCORM com os ajustes aprovados aplicados.",
        },
        404: {"description": "Pacote ainda nao gerado, ou removido pela limpeza."},
    },
)
def baixar_pacote(
    revisao_id: int,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    """
    Entrega o .zip revisado.

    E o artefato que vai para o LMS do cliente, e por isso o download e
    auditado separadamente da geracao (RNF-012): quem gera e quem publica
    podem ser pessoas diferentes.
    """
    revisao = validar_acesso_revisao(db, usuario, revisao_id)

    if not _pacote_disponivel(revisao):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "Pacote revisado indisponivel. Gere-o em "
                f"POST /api/v1/revisoes/{revisao_id}/aplicar."
            ),
        )

    registrar_auditoria(
        db,
        usuario,
        AcaoAuditoria.PACOTE_BAIXAR,
        recurso=f"revisao:{revisao_id}",
    )

    nome_saida = _nome_pacote_revisado(revisao)
    extensao_saida = os.path.splitext(nome_saida)[1]
    return FileResponse(
        revisao.caminho_pacote_revisado,
        media_type=_MEDIA_TYPES_PACOTE_REVISADO.get(extensao_saida, "application/zip"),
        filename=nome_saida,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/revisoes/{revisao_id}/captura
# ---------------------------------------------------------------------------
# Assinaturas de imagem, para responder o Content-Type certo. Mesma tabela do
# `traducao._ASSINATURAS`, e pelo mesmo motivo: o Storyline grava PNG com
# extensao `.bin`, entao a extensao nao diz nada sobre o tipo.
_ASSINATURAS_IMAGEM = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"RIFF", "image/webp"),
)


def _tipo_da_imagem(dados: bytes) -> str | None:
    for assinatura, mime in _ASSINATURAS_IMAGEM:
        if dados.startswith(assinatura):
            return mime
    return None


@router.get(
    "/revisoes/{revisao_id}/captura",
    summary="Print da tela de um apontamento",
    responses={
        200: {"content": {"image/png": {}}, "description": "Imagem da tela"},
        404: {"description": "Revisao, apontamento ou imagem indisponivel"},
        410: {"description": "Relatorio expirado"},
    },
)
def baixar_captura(
    revisao_id: int,
    ref: str = Query(..., description="Referencia gravada em apontamentos.captura_ref"),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
):
    """
    Serve o print da tela onde um apontamento foi encontrado.

    Por que a imagem NAO e copiada para lugar nenhum
    ------------------------------------------------
    Um curso real tem 173 prints de 1920x1080, ~887 KB cada: **150 MB**.
    Copia-los criaria uma terceira copia dos mesmos bytes em disco (o arquivo
    enviado e o pacote revisado ja sao duas), mais um tipo novo de arquivo
    orfao que o `scripts/limpeza.py` nao conhece. Como o arquivo ENVIADO ja e
    preservado exatamente pelo mesmo prazo do relatorio, basta guardar a
    referencia do membro (`captura_ref`) e reabrir o container sob demanda —
    ler um membro isolado de um zip e um seek, nao uma descompactacao.

    Como a travessia de caminho e barrada
    -------------------------------------
    `ref` vem da URL, entao seria o candidato classico a `../../.env`. A
    defesa aqui NAO e sanitizar a string (que erra em `..%2f`, link simbolico
    e caminho relativo a unidade no Windows): e exigir que a referencia esteja
    gravada em `captura_ref` de um apontamento **desta** revisao. Se ninguem
    gravou, nao existe — e nenhuma string inventada passa.
    """
    revisao = validar_acesso_revisao(db, usuario, revisao_id)
    _garantir_nao_expirado(revisao)

    # A referencia tem de ter sido gravada por nos, nesta revisao.
    conhecida = db.execute(
        select(Apontamento.id).where(
            Apontamento.revisao_id == revisao_id,
            Apontamento.captura_ref == ref,
        ).limit(1)
    ).first()
    if conhecida is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhuma captura com essa referencia nesta revisao.",
        )

    # --- Duas origens de captura, desde 2026-08-05 ----------------------
    # 1. `render:<arquivo>` — print que NOS geramos e guardamos (SCORM, .zip de
    #    web, link). Antes desta data o renderizador capturava, mandava para a
    #    IA e descartava a imagem: a revisao #42 produziu 7 achados visuais
    #    legitimos e ZERO print, e um achado sobre a imagem sem a imagem e
    #    inacionavel.
    # 2. Sem prefixo — membro do container que o cliente enviou (o export de
    #    traducao do Storyline ja traz um print por tela).
    #
    # A trava contra travessia de caminho e a MESMA nos dois casos, e ela nao
    # esta em sanitizar `ref`: e o `SELECT` acima, que exige a referencia
    # gravada por nos nesta revisao. `basename` abaixo e cinto de seguranca
    # sobre um valor que ja foi validado, nao a defesa.
    if ref.startswith(PREFIXO_CAPTURA_SALVA):
        nome = os.path.basename(ref[len(PREFIXO_CAPTURA_SALVA):])
        caminho_img = os.path.join(
            SCORM_TEMP_DIR, f"capturas_{revisao_id}", nome
        )
        if not os.path.isfile(caminho_img):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="A captura desta tela ja foi removida pela limpeza.",
            )
        try:
            with open(caminho_img, "rb") as fh:
                dados = fh.read()
        except OSError:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Nao foi possivel ler a captura desta tela.",
            )
    else:
        caminho = revisao.caminho_arquivo_temp
        if not caminho or not os.path.isfile(caminho):
            # O material foi removido pela limpeza, mas os apontamentos seguem
            # validos. 404 aqui e a resposta certa, e a tela trata como "sem
            # print" em vez de erro — o relatorio continua util sem a miniatura.
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="O material original ja foi removido; a captura nao esta mais disponivel.",
            )

        try:
            with zipfile.ZipFile(caminho) as zf:
                dados = zf.read(ref)
        except (KeyError, zipfile.BadZipFile, OSError):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Captura nao encontrada no material original.",
            )

    mime = _tipo_da_imagem(dados)
    if mime is None:
        # Nao devolve `application/octet-stream` com cara de imagem: se o
        # membro nao e imagem, alguma coisa esta errada na gravacao da
        # referencia, e servir bytes crus seria transformar isso num caminho
        # para exfiltrar qualquer membro do pacote.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="A referencia nao aponta para uma imagem.",
        )

    # O `Cache-Control` vem do middleware de seguranca (`no-cache, private`), e
    # NAO e declarado aqui de proposito: o middleware sobrescreve o cabecalho, e
    # ate 2026-08-05 esta rota pedia `private, max-age=3600` que era apagado em
    # silencio. Declarar politica que nao chega ao navegador e pior que nao
    # declarar nada — mente para quem le o codigo.
    return Response(
        content=dados,
        media_type=mime,
    )



# P5.1/P5.2 (pedido do cliente 2026-07-27): media type do download precisa
# corresponder a extensao do arquivo, ou o Word/PowerPoint recusam abrir por
# duplo-clique um arquivo cujo Content-Type diz "application/zip".
_MEDIA_TYPES_PACOTE_REVISADO = {
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    # Fase 1: legenda sai como legenda. `application/x-subrip` e o tipo
    # registrado do formato; charset=utf-8 evita que o navegador adivinhe
    # errado a acentuacao ao abrir em vez de baixar.
    ".srt": "application/x-subrip; charset=utf-8",
    ".zip": "application/zip",
}


def _nome_pacote_revisado(revisao: RevisaoSCORM) -> str:
    """
    Nome do arquivo baixado: original com o sufixo `-revisado`.

    Sanitizado porque o nome vem de upload do usuario e vai para o cabecalho
    Content-Disposition — caractere de controle ou aspas ali permitiriam
    manipular o cabecalho da resposta.

    SCORM (zip/tar na entrada) sempre sai como `.zip` — decisao da v1.4 §4.1,
    porque o LMS espera zip mesmo quando a entrada era TAR. PPTX/DOCX
    (P5.1/P5.2) preservam a PROPRIA extensao: o pacote revisado e um
    pptx/docx valido por dentro, e nomea-lo ".zip" impediria abrir com um
    duplo-clique no Word/PowerPoint.
    """
    base = os.path.basename(revisao.nome_arquivo_original or "pacote.zip")
    baixo = base.lower()

    if baixo.endswith(".pptx"):
        base, extensao_saida = base[:-5], ".pptx"
    elif baixo.endswith(".docx"):
        base, extensao_saida = base[:-5], ".docx"
    elif baixo.endswith(".srt"):
        # Mesma razao do pptx/docx: a legenda revisada e um .srt valido, e
        # entrega-la como .zip obrigaria a descompactar para usar no player.
        base, extensao_saida = base[:-4], ".srt"
    else:
        extensao_saida = ".zip"
        if baixo.endswith(".zip"):
            base = base[:-4]

    limpo = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "pacote"
    return f"{limpo}-revisado{extensao_saida}"
