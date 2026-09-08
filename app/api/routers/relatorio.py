"""
api/routers/relatorio.py
========================

Relatorio de revisao: consulta, triagem e exportacao (RF-016, RF-022, RF-026,
RF-034 e RF-043).

Endpoints:
    GET  /api/v1/revisoes/{revisao_id}/apontamentos  -> lista para a tela
    PUT  /api/v1/apontamentos/{apontamento_id}       -> triagem do revisor
    GET  /api/v1/revisoes/{revisao_id}/exportar      -> download do XLSX

Autorizacao: todas as rotas exigem usuario ativo e passam por
`validar_acesso_revisao` — o acesso vem do PROJETO, nao da autoria, para que
a Equipe de Revisao veja as revisoes dos projetos que lhe foram atribuidos
(RF-003 + RF-040).
"""

import io
import logging
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.db.database import get_db
from app.db.models import (
    AbaRevisao,
    AcaoAuditoria,
    AjusteAplicado,
    Apontamento,
    CategoriaApontamento,
    EscopoApontamento,
    RevisaoSCORM,
    SeveridadeApontamento,
    StatusApontamento,
    Usuario,
)
from app.services.auditoria import registrar as registrar_auditoria
from app.services.permissoes import validar_acesso_revisao
from app.services.planilha import escrever_texto, limpar_para_xlsx

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Relatorio"])

_MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class ApontamentoOut(BaseModel):
    """Uma linha do relatorio, como consumida pela tela de revisao."""

    id: int
    arquivo: str
    tela_estimada: Optional[str]
    # Onde procurar, ja resolvido: `tela_estimada` quando existe, senao
    # derivado do caminho ("Slide 10", "Pagina 2235"). Ver
    # `Apontamento.tela_rotulo` — a coluna crua ficava nula em toda linha.
    tela_rotulo: Optional[str] = None
    # Referencia do print da tela onde este apontamento foi encontrado, quando
    # o material trouxer um (hoje: export de traducao do Storyline). A tela usa
    # em GET /revisoes/{id}/captura?ref=... — a imagem NAO viaja aqui, senao
    # um relatorio de 800 linhas carregaria centenas de MB de base64.
    captura_ref: Optional[str] = None
    tipo_elemento: Optional[str]
    trecho_original: str
    sugestao: str
    justificativa: str
    categoria: CategoriaApontamento
    severidade: SeveridadeApontamento
    escopo: EscopoApontamento
    objetivo: bool
    # Derivado (property do modelo): se o ajuste PODE ser aplicado no pacote.
    # Ser objetivo nao basta — JS e visual nunca sao aplicados.
    auto_aplicavel: bool
    # Quando `auto_aplicavel` e False, a explicacao em linguagem util ao
    # revisor. Exposto porque "nao da" sem "por que" transforma a recusa em
    # comportamento arbitrario aos olhos de quem usa.
    motivo_nao_aplicavel: Optional[str]
    # Aba da tela de aprovacao. Derivado no servidor para que tela e planilha
    # agrupem igual — duas implementacoes divergiriam com o tempo.
    aba: AbaRevisao
    regra_origem: Optional[str]
    # P0.6: quantas passadas da revisao dupla acharam este apontamento.
    # `None` = revisao de uma passada so, ou anterior a revisao dupla — a
    # pergunta nao se aplica. 1 = so uma das passadas o viu. A tela mostra a
    # diferenca; a politica de aplicacao ja a respeita.
    passadas_que_acharam: Optional[int] = None
    grupo_ocorrencia: str
    status: StatusApontamento
    observacao_revisor: Optional[str]
    # RF-035b: quando o revisor reescreve a sugestao, `sugestao` passa a ser o
    # texto DELE e `sugestao_original` guarda o que a IA havia proposto. A tela
    # mostra os dois — e e esse par que permite medir onde a IA erra a REDACAO,
    # que e diferente de errar o diagnostico.
    sugestao_original: Optional[str] = None
    data_edicao: Optional[datetime] = None

    # from_attributes: permite construir direto do objeto ORM.
    model_config = {"from_attributes": True}


class ApontamentoAgrupadoOut(BaseModel):
    """
    Ocorrencias identicas colapsadas em uma linha (v1.1, secao 10).

    O mesmo erro repetido em 30 telas vira 1 linha com `ocorrencias=30`,
    em vez de inundar o relatorio — atende ao RNF de exibir ate 5.000
    apontamentos em <= 5s.
    """

    grupo_ocorrencia: str
    ocorrencias: int
    arquivos: list[str]
    representante: ApontamentoOut


class RelatorioResumo(BaseModel):
    """Cabecalho do relatorio: contagens para os filtros da tela."""

    revisao_id: int
    nome_arquivo_original: str
    status_revisao: str
    data_criacao: datetime
    data_expiracao: Optional[datetime]
    total_apontamentos: int
    por_severidade: dict[str, int]
    por_categoria: dict[str, int]
    por_status: dict[str, int]
    # Contagem por aba da tela de aprovacao (v1.3 §2). Cada valor traz o total
    # e quantos ainda estao pendentes — e o pendente que o revisor precisa ver
    # no rotulo da aba, porque e o trabalho que resta.
    por_aba: dict[str, dict[str, int]]


class ApontamentoUpdate(BaseModel):
    """Triagem do revisor (RF-016): decisao, observacao e sugestao editada."""

    status: StatusApontamento
    observacao_revisor: Optional[str] = Field(
        default=None,
        max_length=5000,
        description="Observacao livre do revisor sobre a decisao.",
    )
    sugestao: Optional[str] = Field(
        default=None,
        max_length=5000,
        description=(
            "Texto de substituicao escrito pelo REVISOR, quando ele nao "
            "concorda com a redacao proposta pela IA (RF-035b). Ausente = "
            "mantem a sugestao atual."
        ),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _garantir_nao_expirado(revisao: RevisaoSCORM) -> None:
    """
    Bloqueia acesso a relatorio expirado (RNF-009).

    410 Gone e semanticamente correto aqui: o recurso existiu e nao existe
    mais — diferente de 404, que diria que nunca existiu.

    O PRAZO nao aparece na mensagem (P0.5, 2026-09-01). Ele e configuravel por
    ambiente desde 2026-08-16 — 24 h em producao por decisao de produto, 30
    dias em dev porque as baselines de medicao dependem do material historico
    —, e a frase dizia "30 dias" fixo. Numero chumbado em texto de usuario
    vira mentira no dia em que a configuracao muda, e ninguem descobre: nada
    quebra, so a tela passa a informar errado. Quem precisa do prazo o tem na
    lista de revisoes, que o deriva de `data_expiracao`.
    """
    if revisao.data_expiracao is None:
        return

    # SQLite nao preserva fuso: `DateTime(timezone=True)` volta como datetime
    # "naive", e comparar naive com aware levanta TypeError. Normalizamos para
    # UTC antes de comparar — o valor foi gravado em UTC pelo worker.
    expira = revisao.data_expiracao
    if expira.tzinfo is None:
        expira = expira.replace(tzinfo=timezone.utc)

    if expira <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Relatorio expirado: o prazo de retencao deste relatorio "
                   "terminou e o material foi removido.",
        )


# NOTA: o registro de auditoria vive em `app/services/auditoria.py`. Este
# modulo apenas o chama — foi o que permitiu migrar de "log em arquivo" para
# "tabela no banco" sem alterar nenhum endpoint.


def _buscar_apontamentos(
    db: Session,
    revisao_id: int,
    *,
    severidade: Optional[SeveridadeApontamento],
    categoria: Optional[CategoriaApontamento],
    status_ap: Optional[StatusApontamento],
    escopo: Optional[EscopoApontamento],
    arquivo: Optional[str],
    limite: Optional[int],
    offset: int,
) -> list[Apontamento]:
    """Aplica os filtros do RF-022 na consulta de apontamentos."""
    stmt = select(Apontamento).where(Apontamento.revisao_id == revisao_id)

    if severidade is not None:
        stmt = stmt.where(Apontamento.severidade == severidade)
    if categoria is not None:
        stmt = stmt.where(Apontamento.categoria == categoria)
    if status_ap is not None:
        stmt = stmt.where(Apontamento.status == status_ap)
    if escopo is not None:
        stmt = stmt.where(Apontamento.escopo == escopo)
    if arquivo:
        # Filtro por arquivo/tela e sempre parcial na tela de revisao.
        stmt = stmt.where(Apontamento.arquivo.ilike(f"%{arquivo}%"))

    stmt = stmt.order_by(Apontamento.arquivo, Apontamento.id).offset(offset)
    if limite is not None:
        stmt = stmt.limit(limite)

    return list(db.execute(stmt).scalars().all())


# ---------------------------------------------------------------------------
# GET /api/v1/revisoes/{revisao_id}/apontamentos
# ---------------------------------------------------------------------------
@router.get(
    "/revisoes/{revisao_id}/apontamentos",
    summary="Lista os apontamentos de uma revisao (tela de revisao)",
)
def listar_apontamentos(
    revisao_id: int,
    severidade: Optional[SeveridadeApontamento] = None,
    categoria: Optional[CategoriaApontamento] = None,
    status_apontamento: Optional[StatusApontamento] = None,
    escopo: Optional[EscopoApontamento] = None,
    arquivo: Optional[str] = Query(default=None, description="Busca parcial no caminho"),
    agrupar: bool = Query(
        default=False,
        description="Colapsa ocorrencias identicas em uma linha (grupo_ocorrencia).",
    ),
    limite: Optional[int] = Query(default=None, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    Retorna o resumo + a lista de apontamentos para a tela de revisao.

    Filtros do RF-022: severidade, categoria, status, escopo e arquivo/tela.
    Com `agrupar=true`, ocorrencias identicas sao colapsadas.
    """
    revisao = validar_acesso_revisao(db, usuario, revisao_id)
    _garantir_nao_expirado(revisao)

    # Resumo sempre sobre o TOTAL da revisao (nao sobre o filtro), porque a
    # tela usa essas contagens para montar os proprios filtros.
    todos = list(
        db.execute(
            select(Apontamento).where(Apontamento.revisao_id == revisao_id)
        ).scalars().all()
    )

    def _contar(campo: str) -> dict[str, int]:
        contagem: dict[str, int] = {}
        for a in todos:
            chave = getattr(a, campo).value
            contagem[chave] = contagem.get(chave, 0) + 1
        return contagem

    def _contar_abas() -> dict[str, dict[str, int]]:
        """
        Total, pendentes e aplicaveis por aba.

        `pendentes` e o numero que vai no rotulo da aba: e o trabalho que resta,
        e nao o volume total, que nao muda conforme o revisor decide.
        `aplicaveis` alimenta o botao "aceitar todos" — sem ele a tela nao
        saberia quantos desses aceites resultariam em ajuste no pacote.
        """
        abas: dict[str, dict[str, int]] = {}
        for a in todos:
            registro = abas.setdefault(
                a.aba.value, {"total": 0, "pendentes": 0, "aplicaveis": 0}
            )
            registro["total"] += 1
            if a.status == StatusApontamento.PENDENTE:
                registro["pendentes"] += 1
            if a.auto_aplicavel:
                registro["aplicaveis"] += 1
        return abas

    resumo = RelatorioResumo(
        revisao_id=revisao.id,
        nome_arquivo_original=revisao.nome_arquivo_original,
        status_revisao=revisao.status.value,
        data_criacao=revisao.data_criacao,
        data_expiracao=revisao.data_expiracao,
        total_apontamentos=len(todos),
        por_severidade=_contar("severidade"),
        por_categoria=_contar("categoria"),
        por_status=_contar("status"),
        por_aba=_contar_abas(),
    )

    filtrados = _buscar_apontamentos(
        db,
        revisao_id,
        severidade=severidade,
        categoria=categoria,
        status_ap=status_apontamento,
        escopo=escopo,
        arquivo=arquivo,
        limite=limite,
        offset=offset,
    )

    if not agrupar:
        return {
            "resumo": resumo,
            "apontamentos": [ApontamentoOut.model_validate(a) for a in filtrados],
        }

    # --- Agrupamento de ocorrencias --------------------------------------
    grupos: dict[str, list[Apontamento]] = {}
    for a in filtrados:
        grupos.setdefault(a.grupo_ocorrencia, []).append(a)

    agrupados = [
        ApontamentoAgrupadoOut(
            grupo_ocorrencia=chave,
            ocorrencias=len(itens),
            # dict.fromkeys preserva a ordem e remove duplicatas.
            arquivos=list(dict.fromkeys(i.arquivo for i in itens)),
            representante=ApontamentoOut.model_validate(itens[0]),
        )
        for chave, itens in grupos.items()
    ]
    return {"resumo": resumo, "grupos": agrupados}


# ---------------------------------------------------------------------------
# PUT /api/v1/apontamentos/{apontamento_id}
# ---------------------------------------------------------------------------
@router.put(
    "/apontamentos/{apontamento_id}",
    response_model=ApontamentoOut,
    summary="Registra a decisao do revisor sobre um apontamento",
)
def atualizar_apontamento(
    apontamento_id: int,
    dados: ApontamentoUpdate,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> ApontamentoOut:
    """
    Atualiza status (Pendente/Aceito/Rejeitado/Ignorado) e observacao.

    A permissao e verificada pela REVISAO a que o apontamento pertence — nao
    basta conhecer o id do apontamento.
    """
    apontamento = db.get(Apontamento, apontamento_id)
    if apontamento is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Apontamento nao encontrado."
        )

    # Reaproveita a mesma regra de acesso da revisao (404 se nao autorizado).
    revisao = validar_acesso_revisao(db, usuario, apontamento.revisao_id)
    _garantir_nao_expirado(revisao)

    anterior = apontamento.status.value
    apontamento.status = dados.status
    apontamento.observacao_revisor = dados.observacao_revisor

    # --- Edicao manual da sugestao (RF-035b) ------------------------------
    # O revisor discordou da redacao da IA e escreveu a dele. A partir daqui o
    # ajuste passa a ser aplicavel mesmo se o apontamento era subjetivo: o
    # motivo de bloquear era nao confiar no julgamento de redacao da IA, e quem
    # escreveu agora foi uma pessoa. As outras barreiras (visual, JavaScript,
    # falta de ancora) continuam valendo — elas nao sao sobre a redacao, sao
    # sobre haver ou nao um lugar seguro para escrever.
    editou = False
    if dados.sugestao is not None:
        nova = dados.sugestao.strip()
        if not nova:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "A sugestao editada nao pode ficar vazia. Para nao aplicar "
                    "nada, rejeite o apontamento."
                ),
            )
        if nova != apontamento.sugestao:
            # O texto da IA e guardado UMA vez: numa segunda edicao, o
            # 'original' continua sendo o da IA, nao a versao anterior do
            # revisor — senao a comparacao com a IA se perde na terceira volta.
            if apontamento.sugestao_original is None:
                apontamento.sugestao_original = apontamento.sugestao
            apontamento.sugestao = nova
            apontamento.editado_por_id = usuario.id
            apontamento.data_edicao = datetime.now(timezone.utc)
            editou = True

    db.commit()
    db.refresh(apontamento)

    registrar_auditoria(
        db,
        usuario,
        AcaoAuditoria.APONTAMENTO_TRIAGEM,
        recurso=f"apontamento:{apontamento_id}",
        detalhe=(
            f"revisao={apontamento.revisao_id} "
            f"status {anterior} -> {apontamento.status.value}"
        ),
    )
    if editou:
        # Registro proprio: triar e concordar ou nao; editar e assumir a
        # AUTORIA do texto que vai para o curso do cliente.
        #
        # SEM O TEXTO (P0.4, 2026-09-01). Ate esta data o detalhe carregava
        # 120 caracteres da sugestao da IA e 120 do que o revisor escreveu —
        # ou seja, CONTEUDO DO CURSO DO CLIENTE numa tabela que vive 180 dias
        # (RNF-012), enquanto a revisao que o originou expira em 24 h em
        # producao. O material sobrevivia ao proprio material. Pior: o
        # `registrar` espelha o detalhe no log da aplicacao, entao o mesmo
        # trecho saia por um segundo caminho, sem retencao nenhuma.
        #
        # O que fica responde a pergunta da auditoria — quem alterou o que,
        # quando e em qual apontamento — sem copiar o texto: a identidade do
        # apontamento e a chave, e o conteudo (`sugestao_original` e
        # `sugestao`) continua na propria linha do apontamento, que expira
        # junto com a revisao. Guardar tamanho, e nao hash: hash de frase
        # curta e reversivel por forca bruta, entao ele seria conteudo
        # disfarcado de metadado.
        registrar_auditoria(
            db,
            usuario,
            AcaoAuditoria.APONTAMENTO_EDITAR,
            recurso=f"apontamento:{apontamento_id}",
            detalhe=(
                f"revisao={apontamento.revisao_id} sugestao reescrita pelo "
                f"revisor (editado=sim, "
                f"chars_ia={len(apontamento.sugestao_original or '')}, "
                f"chars_revisor={len(apontamento.sugestao or '')})"
            ),
        )

    return ApontamentoOut.model_validate(apontamento)


# ---------------------------------------------------------------------------
# POST /api/v1/revisoes/{revisao_id}/triagem   (v1.3 §2 — acao em massa)
# ---------------------------------------------------------------------------
# Teto de itens por chamada. Um relatorio pode ter milhares de apontamentos, e
# sem limite um pedido unico poderia carregar tudo na memoria e prender a
# conexao. 2.000 cobre com folga uma aba inteira de um curso grande.
_MAX_TRIAGEM_LOTE = 2000


class TriagemLoteIn(BaseModel):
    """Decisao aplicada a varios apontamentos de uma vez."""

    # IDs EXPLICITOS, e nao filtros. Aceitar "todos os de severidade alta"
    # deixaria o servidor decidir o conjunto, e o revisor assinaria embaixo de
    # algo que talvez nao fosse o que ele viu na tela. Com ids, o que ele
    # confirma e exatamente o que estava na frente dele.
    ids: list[int] = Field(min_length=1, max_length=_MAX_TRIAGEM_LOTE)
    status: StatusApontamento
    observacao_revisor: Optional[str] = Field(default=None, max_length=5000)


class ItemBloqueado(BaseModel):
    """Um apontamento que a politica recusou aceitar em lote, e o porque."""

    id: int
    motivo: str


class TriagemLoteOut(BaseModel):
    """Resultado da triagem em massa."""

    atualizados: int
    ignorados: int      # ids que nao pertencem a esta revisao
    # Os ids que o servidor DE FATO mudou (2026-09-07). `itens_bloqueados` e
    # uma AMOSTRA cortada em 50 para a tela; a tela deduzia "aceito =
    # selecionado e nao listado" a partir dela e marcou 144 itens como Aceito
    # que continuavam Pendente — "98 de 178 aprovados" com 85 aceitos de
    # verdade, na primeira revisao real no servidor. A lista completa do que
    # mudou e a unica fonte que nao mente; ela nunca e truncada.
    ids_alterados: list[int] = []
    # P0.1 (2026-08-28): itens que a POLITICA recusou aceitar em lote. Contados
    # e NOMEADOS separadamente dos `ignorados` de proposito — os dois querem
    # dizer "nao mexi nisto" por razoes opostas: `ignorados` sao ids que nao
    # sao desta revisao (a tela esta dessincronizada), `bloqueados` sao
    # apontamentos desta revisao que exigem decisao item a item. Somar os dois
    # esconderia exatamente o que o revisor precisa fazer a seguir.
    bloqueados: int = 0
    itens_bloqueados: list[ItemBloqueado] = []
    status: str


@router.post(
    "/revisoes/{revisao_id}/triagem",
    response_model=TriagemLoteOut,
    summary="Aplica a mesma decisao a varios apontamentos",
    responses={404: {"description": "Revisao inexistente ou sem permissao."}},
)
def triar_em_lote(
    revisao_id: int,
    dados: TriagemLoteIn,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> TriagemLoteOut:
    """
    Registra a mesma decisao para um conjunto de apontamentos.

    Existe por uma razao de produto, nao de desempenho: a meta do projeto e
    reduzir em 50% o tempo de revisao, e um curso real gera centenas de
    apontamentos. Triar um por um com uma requisicao cada consumiria mais tempo
    do que a revisao manual que o sistema deveria substituir.

    Os ids sao filtrados pela revisao informada: um id de outra revisao e
    IGNORADO em vez de causar erro. Isso e deliberado — devolver 404 pelo
    conjunto inteiro faria uma tela levemente dessincronizada perder o trabalho
    todo, e responder 403 para "id de outra revisao" confirmaria que aquele id
    existe (enumeracao).
    """
    revisao = validar_acesso_revisao(db, usuario, revisao_id)
    _garantir_nao_expirado(revisao)

    pedidos = set(dados.ids)
    alvos = list(
        db.execute(
            select(Apontamento).where(
                Apontamento.revisao_id == revisao_id,
                Apontamento.id.in_(pedidos),
            )
        ).scalars().all()
    )

    # --- A barreira da politica (P0.1, 2026-08-28) -----------------------
    # HISTORICO (valeu de 2026-08-28 a 2026-09-08; ver a decisao "b" abaixo):
    # ACEITAR em lote so alcancava o que a politica marcou como `em_massa`.
    #
    # `Apontamento.permite_aprovacao_em_massa` existia desde o APL-1
    # (2026-08-14) e NAO tinha um unico consumidor fora do proprio teste — e o
    # teste era um `hasattr`, a mesma armadilha do FEAT-13. O nivel
    # `individual` era um rotulo sem mecanismo: medido no banco, 514 dos 2.230
    # apontamentos sao `individual`, e todos eles, aceitos em lote, iam para o
    # arquivo do cliente. Na geracao do pacote nao ha como distinguir — o
    # sistema so ve `status == Aceito`, e `pode_ser_aplicado` e verdadeiro
    # tanto para `individual` quanto para `em_massa`.
    #
    # A regra vale so para ACEITAR. Rejeitar e ignorar em lote continuam
    # livres, e a assimetria e o ponto: aceitar escreve no arquivo de outra
    # pessoa; rejeitar nao escreve em lugar nenhum. Um botao que exigisse
    # cuidado igual nos dois ensinaria a ignorar o cuidado.
    # 2026-09-08 — DECISAO DO RESPONSAVEL (opcao "b"): o lote aceita TUDO que
    # foi selecionado. O bloqueio por nivel (`permite_aprovacao_em_massa`), que
    # existiu de 2026-08-28 ate aqui e esta descrito no comentario historico
    # acima, saiu. Palavras dele, depois da primeira revisao real no servidor
    # (228 apontamentos, 194 bloqueados no lote): "Meu problema e em ter que
    # clicar um a um. Quero que o revisor selecione tudo e fique marcado. Ele
    # le tudo e o que nao concordar ele desmarca. Depois aceite tudo que foi
    # marcado."
    #
    # O que continua protegendo o arquivo do cliente NAO e este endpoint — e a
    # geracao do pacote: `pacote.separar_aprovados` so escreve o que e
    # `auto_aplicavel` (a politica do APL-1 decide isso por categoria, origem,
    # ancora e dicionario). Aceitar em lote uma sugestao editorial a marca como
    # Aceita e ela aparece em "nao aplicados — corrigir manualmente"; nunca e
    # gravada. O que MUDA de fato com "b": correcoes objetivas vindas da IA
    # (Ortografia, Gramatica, Pontuacao, Terminologia) passam a ir ao arquivo
    # com um clique de lote, e o risco conhecido — `tecnes -> tecniques`,
    # gravado em 06/09 — passa a depender de o revisor DESMARCAR antes de
    # aceitar e de abrir o arquivo entregue (guia do revisor, §2 e §4). Risco
    # aceito por escrito pelo responsavel.
    #
    # `bloqueados`/`itens_bloqueados` ficam na resposta, sempre vazios, para a
    # tela e o arnes nao quebrarem; `ids_alterados` segue sendo a fonte da
    # verdade do que mudou.
    bloqueados: list[ItemBloqueado] = []

    for apontamento in alvos:
        apontamento.status = dados.status
        # A observacao so e sobrescrita quando vem preenchida: numa acao em
        # massa o normal e nao haver comentario, e apagar o que o revisor
        # escreveu item por item seria perda de trabalho dele.
        if dados.observacao_revisor is not None:
            apontamento.observacao_revisor = dados.observacao_revisor
    db.commit()

    # UM registro de auditoria para o lote, e nao um por item: 400 linhas
    # identicas afogariam a trilha e esconderiam os eventos que importam.
    registrar_auditoria(
        db,
        usuario,
        AcaoAuditoria.APONTAMENTO_TRIAGEM,
        recurso=f"revisao:{revisao_id}",
        # Os bloqueados entram na trilha. Sem isso, a auditoria registraria "40
        # aceitos" numa chamada que pediu 55, e a diferenca so existiria na
        # resposta HTTP — que ninguem guarda.
        detalhe=(
            f"triagem em lote: {len(alvos)} apontamento(s) -> "
            f"{dados.status.value}"
            + (f"; {len(bloqueados)} bloqueado(s) pela politica de aplicacao"
               if bloqueados else "")
        ),
    )

    # `ignorados` conta so o que NAO e desta revisao. Os bloqueados foram
    # encontrados e deliberadamente nao alterados — contar os dois juntos
    # apagaria a diferenca entre "a tela esta dessincronizada" e "estes exigem
    # sua decisao item a item".
    ignorados = len(pedidos) - len(alvos) - len(bloqueados)
    if ignorados:
        logger.info(
            "Revisao %s: %d id(s) da triagem em lote nao pertencem a ela.",
            revisao_id, ignorados,
        )
    if bloqueados:
        logger.info(
            "Revisao %s: %d apontamento(s) exigem decisao individual e NAO "
            "foram aceitos em lote.", revisao_id, len(bloqueados),
        )

    return TriagemLoteOut(
        atualizados=len(alvos),
        ignorados=ignorados,
        bloqueados=len(bloqueados),
        # Teto na lista devolvida: um lote de 2.000 itens todos bloqueados
        # produziria uma resposta enorme para a tela mostrar "e mais 1.980".
        # O NUMERO acima continua exato; o que e truncado sao os exemplos.
        itens_bloqueados=bloqueados[:50],
        ids_alterados=[a.id for a in alvos],
        status=dados.status.value,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/revisoes/{revisao_id}/exportar
# ---------------------------------------------------------------------------
# Colunas do XLSX. As 8 primeiras sao as obrigatorias do PRD; as seguintes
# vem da v1.1 (escopo, objetivo, regra de origem, agrupamento) e preparam o
# diff de ajustes do RF-043.
_COLUNAS_XLSX: list[tuple[str, int]] = [
    ("Arquivo", 42),
    ("Tela", 28),
    ("Tipo de Elemento", 18),
    ("Categoria", 20),
    ("Severidade", 12),
    ("Escopo", 12),
    ("Trecho Original", 50),
    ("Sugestao", 50),
    # RF-035b: quando o revisor reescreve, "Sugestao" e o texto DELE e esta
    # coluna guarda o que a IA havia proposto. Vazia = a IA acertou a redacao
    # (ou ninguem editou) — e a diferenca entre as duas e o unico jeito de
    # medir onde a IA erra o TEXTO, que nao e o mesmo que errar o diagnostico.
    ("Sugestao Original da IA", 50),
    ("Justificativa", 50),
    ("Regra de Origem", 24),
    ("Objetivo", 10),
    ("Auto-aplicavel", 14),
    ("Ocorrencias", 12),
    ("Status", 12),
    ("Observacao do Revisor", 40),
]


# Colunas da aba de diff (RF-043). O par antes/depois e o coracao dela: e como
# o revisor confere o que de fato entrou no pacote sem abrir o SCORM.
_COLUNAS_DIFF: list[tuple[str, int]] = [
    ("Arquivo", 42),
    ("Aplicado", 10),
    ("Texto Antes", 55),
    ("Texto Depois", 55),
    ("Motivo da Recusa", 60),
    ("Data", 20),
]

_FUNDO_CABECALHO = "0F2557"


def _montar_cabecalho(ws, colunas: list[tuple[str, int]]) -> None:
    """Escreve a linha de titulo com a cor da marca e fixa as larguras."""
    fundo = PatternFill("solid", fgColor=_FUNDO_CABECALHO)
    for idx, (titulo, largura) in enumerate(colunas, start=1):
        celula = ws.cell(row=1, column=idx, value=titulo)
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = fundo
        celula.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(idx)].width = largura


def _finalizar_aba(ws, colunas: list[tuple[str, int]], linhas: int) -> None:
    """Aplica filtro automatico e congela o cabecalho."""
    ultima = get_column_letter(len(colunas))
    ws.auto_filter.ref = f"A1:{ultima}{max(linhas + 1, 2)}"
    ws.freeze_panes = "A2"


def _gerar_xlsx(
    revisao: RevisaoSCORM,
    apontamentos: list[Apontamento],
    ajustes: Optional[list[AjusteAplicado]] = None,
) -> io.BytesIO:
    """
    Monta a planilha em memoria, com filtros e cabecalho fixo (v1.1 secao 8).

    Duas abas:
        Apontamentos    -> o relatorio da revisao
        Ajustes no pacote -> o que foi escrito no SCORM revisado (RF-043)

    A segunda aba so aparece quando houve geracao de pacote. Uma aba vazia
    sugeriria que nada foi aplicado, quando o correto e "ainda nao se pediu".

    Sem pandas de proposito: pandas traria numpy inteiro como dependencia e
    nao da acesso direto a AutoFilter nem a paineis congelados, que sao
    justamente o que a decisao registrada pede.
    """
    # Contagem de ocorrencias por grupo, para a coluna "Ocorrencias".
    ocorrencias: dict[str, int] = {}
    for a in apontamentos:
        ocorrencias[a.grupo_ocorrencia] = ocorrencias.get(a.grupo_ocorrencia, 0) + 1

    wb = Workbook()
    ws = wb.active
    ws.title = "Apontamentos"
    _montar_cabecalho(ws, _COLUNAS_XLSX)

    for linha, a in enumerate(apontamentos, start=2):
        valores = [
            a.arquivo,
            a.tela_rotulo or "",
            a.tipo_elemento or "",
            a.categoria.value,
            a.severidade.value,
            a.escopo.value,
            a.trecho_original,
            a.sugestao,
            a.sugestao_original or "",
            a.justificativa,
            a.regra_origem or "",
            "Sim" if a.objetivo else "Nao",
            "Sim" if a.auto_aplicavel else "Nao",
            ocorrencias.get(a.grupo_ocorrencia, 1),
            a.status.value,
            a.observacao_revisor or "",
        ]
        for coluna, valor in enumerate(valores, start=1):
            # `limpar_para_xlsx`: o texto vem do material do CLIENTE, e o
            # openpyxl levanta excecao com caractere de controle em vez de
            # substitui-lo. Um `\x0b` num curso derrubaria a exportacao inteira,
            # que e justamente o arquivo que o revisor manda para fora.
            # `escrever_texto` e nao `ws.cell` direto (A3): string que comeca
            # com `=` vira celula de FORMULA no openpyxl, e estes valores vem
            # do curso do cliente, da IA e do revisor.
            celula = escrever_texto(ws, linha, coluna, valor)
            # Trechos longos precisam quebrar linha para a planilha ser legivel.
            if coluna in (7, 8, 9, 15):
                celula.alignment = Alignment(wrap_text=True, vertical="top")

    _finalizar_aba(ws, _COLUNAS_XLSX, len(apontamentos))

    # --- Aba de diff (RF-043) ---------------------------------------------
    if ajustes:
        wd = wb.create_sheet("Ajustes no pacote")
        _montar_cabecalho(wd, _COLUNAS_DIFF)

        # Recusados PRIMEIRO: sao a acao pendente do revisor. Ordenar pelos
        # aplicados enterraria no fim da planilha justamente o que exige
        # trabalho manual.
        ordenados = sorted(ajustes, key=lambda x: (x.aplicado, x.arquivo))
        for linha, aj in enumerate(ordenados, start=2):
            valores = [
                aj.arquivo,
                "Sim" if aj.aplicado else "Nao",
                aj.texto_antes,
                aj.texto_depois,
                aj.motivo_recusa or "",
                aj.data_criacao.strftime("%Y-%m-%d %H:%M") if aj.data_criacao else "",
            ]
            for coluna, valor in enumerate(valores, start=1):
                celula = escrever_texto(wd, linha, coluna, valor)
                if coluna in (3, 4, 5):
                    celula.alignment = Alignment(wrap_text=True, vertical="top")

        _finalizar_aba(wd, _COLUNAS_DIFF, len(ordenados))

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def _nome_arquivo_seguro(revisao: RevisaoSCORM) -> str:
    """
    Monta o nome do download a partir do arquivo original.

    O nome vem de entrada do usuario, entao e higienizado antes de entrar no
    header Content-Disposition (evita quebra de header e injecao).
    """
    base = re.sub(r"\.zip$", "", revisao.nome_arquivo_original, flags=re.IGNORECASE)
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-")[:60] or "revisao"
    return f"relatorio-{revisao.id}-{base}.xlsx"


@router.get(
    "/revisoes/{revisao_id}/exportar",
    summary="Exporta o relatorio da revisao em XLSX",
    response_class=StreamingResponse,
    # Sem declarar o content-type aqui, o FastAPI documenta a resposta como
    # application/json e o /docs nao oferece o link de download — o corpo
    # binario apareceria como texto ilegivel na tela.
    responses={
        200: {
            "content": {_MIME_XLSX: {"schema": {"type": "string", "format": "binary"}}},
            "description": "Planilha .xlsx com os apontamentos do relatorio.",
        },
        410: {"description": "Relatorio expirado (prazo de retencao)."},
    },
)
def exportar_relatorio(
    revisao_id: int,
    severidade: Optional[SeveridadeApontamento] = None,
    categoria: Optional[CategoriaApontamento] = None,
    status_apontamento: Optional[StatusApontamento] = None,
    escopo: Optional[EscopoApontamento] = None,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """
    Gera o .xlsx em memoria e devolve como download.

    Os mesmos filtros da tela sao aceitos, para que o usuario exporte
    exatamente o que esta vendo.
    """
    revisao = validar_acesso_revisao(db, usuario, revisao_id)
    _garantir_nao_expirado(revisao)

    apontamentos = _buscar_apontamentos(
        db,
        revisao_id,
        severidade=severidade,
        categoria=categoria,
        status_ap=status_apontamento,
        escopo=escopo,
        arquivo=None,
        limite=None,
        offset=0,
    )

    # Diff dos ajustes escritos no pacote (RF-043). Lista vazia quando ninguem
    # pediu a geracao ainda — nesse caso a aba nao e criada.
    ajustes = list(
        db.execute(
            select(AjusteAplicado)
            .where(AjusteAplicado.revisao_id == revisao_id)
            .order_by(AjusteAplicado.id)
        ).scalars().all()
    )

    buffer = _gerar_xlsx(revisao, apontamentos, ajustes)
    nome = _nome_arquivo_seguro(revisao)

    registrar_auditoria(
        db,
        usuario,
        AcaoAuditoria.RELATORIO_EXPORTAR,
        recurso=f"revisao:{revisao_id}",
        detalhe=f"{len(apontamentos)} apontamentos",
    )

    return StreamingResponse(
        buffer,
        media_type=_MIME_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )
