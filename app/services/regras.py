"""
services/regras.py
==================

Cadastro de regras de estilo com a validacao por perfil do RF-013.

    AdminGlobal -> pode criar regra de CATALOGO (persistente), que passa a
                   valer para todas as revisoes futuras do cliente/projeto.
    Demais papeis (DI, DG, Equipe de Revisao) -> so podem criar regra EFEMERA,
                   valida apenas na revisao que estao revisando agora.

Por que isso vive num servico, e nao dentro do router
------------------------------------------------------
Pelo mesmo motivo que `services/permissoes.py` existe (ver o cabecalho de la):
regra de autorizacao duplicada em dois lugares e como se abre brecha — uma
copia e corrigida, a outra fica para tras. O CRUD administrativo (P1.6) e a
tela de revisao vao chamar a MESMA funcao daqui.

O endpoint ainda nao existe; esta camada entra antes dele de proposito, para
que quando o P1.6 for construido ele nao precise reimplementar a decisao —
so expo-la.
"""

from fastapi import HTTPException, status
import logging

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.services import permissoes
from app.db.models import (
    EscopoApontamento,
    RegraEstilo,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusRevisao,
    TipoRegra,
    Usuario,
)

logger = logging.getLogger(__name__)

# Depois destes estados a revisao ja consultou as regras: cadastrar uma agora
# nao mudaria nada no resultado, e o usuario ficaria esperando um efeito que
# nunca vem. Recusar explicitamente e mais honesto que aceitar em silencio.
#
# Nao existe um `CANCELADO` nesta lista porque nao existe no enum: o
# cancelamento (P0.5/P0.6b) devolve a revisao para `CONCLUIDO`, que ja esta
# coberto aqui.
_ESTADOS_TARDE_DEMAIS = {
    StatusRevisao.CONCLUIDO,
    StatusRevisao.CONCLUIDO_PARCIAL,
    StatusRevisao.FALHA,
}


def criar_regra(
    db: Session,
    usuario: Usuario,
    *,
    cliente_id: int | None,
    tipo: TipoRegra,
    termo: str,
    recomendacao: str,
    severidade: SeveridadeApontamento = SeveridadeApontamento.MEDIA,
    escopo: EscopoApontamento = EscopoApontamento.TEXTO,
    projeto_id: int | None = None,
    revisao_id: int | None = None,
    nao_negociavel: bool = False,
) -> RegraEstilo:
    """
    Cria uma regra de estilo aplicando a validacao de perfil do RF-013/RF-051.

    Args:
        cliente_id: NULO = regra do PADRAO DA CASA (RF-051), valida para todos
            os clientes. So AdminGlobal pode criar.
        revisao_id: quando preenchido, a regra e EFEMERA — vale so nesta
            revisao. Obrigatorio para quem nao e AdminGlobal.
        nao_negociavel: so aceito em regra da casa. Marca o caso em que a
            precedencia se inverte (inclusividade, acessibilidade,
            conformidade) e o conflito passa a ser registrado.

    Raises:
        HTTPException 403: usuario nao-admin tentando criar regra de catalogo
            ou regra da casa.
        HTTPException 404: revisao inexistente.
        HTTPException 409: termo repetido no mesmo escopo, ou revisao ja
            processada (tarde demais para a regra ter efeito).
        HTTPException 422: termo/recomendacao vazios, ou `nao_negociavel` fora
            de uma regra da casa.
    """
    termo = (termo or "").strip()
    recomendacao = (recomendacao or "").strip()
    if not termo or not recomendacao:
        # Regra sem termo ou sem recomendacao entraria no prompt como uma
        # linha vazia, gastando token e confundindo a IA sem pedir nada.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Termo e recomendacao sao obrigatorios.",
        )

    e_admin_global = permissoes.e_admin(usuario)

    if revisao_id is None and not e_admin_global:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Apenas o administrador cadastra regras permanentes. "
                "Sua regra pode valer para esta revisao — informe a revisao."
            ),
        )

    # RF-051: o padrao da casa e da Revvo, nao configuracao de cliente.
    if cliente_id is None and revisao_id is None and not e_admin_global:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o administrador cadastra o padrao da casa.",
        )

    # `nao_negociavel` so tem sentido no nivel da casa: e a marca que INVERTE
    # a precedencia a favor dela. Numa regra de cliente ou de projeto o campo
    # nao teria efeito nenhum — aceitar em silencio faria o usuario acreditar
    # que protegeu algo que na verdade continua sobreponivel.
    if nao_negociavel and cliente_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "'nao_negociavel' so se aplica ao padrao da casa "
                "(regra sem cliente)."
            ),
        )

    if revisao_id is not None:
        revisao = db.get(RevisaoSCORM, revisao_id)
        if revisao is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Revisao nao encontrada.",
            )
        if revisao.status in _ESTADOS_TARDE_DEMAIS:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Esta revisao ja foi processada; uma regra nova nao teria "
                    "efeito sobre ela. Reenvie o pacote para aplicar a regra."
                ),
            )
        # A regra efemera herda o cliente da propria revisao: aceitar um
        # cliente_id divergente do vindo do request seria deixar o chamador
        # cadastrar regra no cliente errado.
        cliente_id = revisao.projeto.cliente_id
        # `projeto_id` fica nulo de proposito: a revisao ja determina o
        # projeto, e preencher os dois criaria dois caminhos para dizer a
        # mesma coisa (com risco de discordarem entre si).
        projeto_id = None

    regra = RegraEstilo(
        cliente_id=cliente_id,
        projeto_id=projeto_id,
        revisao_id=revisao_id,
        tipo=tipo,
        termo=termo,
        recomendacao=recomendacao,
        severidade=severidade,
        escopo=escopo,
        is_active=True,
        nao_negociavel=nao_negociavel,
        criado_por_id=usuario.id,
    )
    db.add(regra)
    try:
        db.commit()
    except IntegrityError:
        # Colisao nos indices unicos parciais: ja existe regra para este termo
        # no mesmo escopo. Traduzir para 409 em vez de deixar vazar um erro
        # 500 de banco, que nao diz ao usuario o que fazer.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ja existe uma regra para o termo '{termo}' neste escopo.",
        )
    db.refresh(regra)
    return regra


# ---------------------------------------------------------------------------
# Precedencia das regras (RF-013/014/051) — movida do worker no P1.6 fatia 3
# ---------------------------------------------------------------------------
# Por que estas funcoes sairam de `app/worker/tasks.py`:
#     a tela de cadastro precisa mostrar QUAL regra vale hoje, e o worker
#     precisa MANDAR essa regra para a IA. Se cada lado calculasse a
#     precedencia por conta propria, um dia eles divergiriam — e o sintoma
#     seria o pior possivel: a tela dizendo que a regra do projeto vence
#     enquanto o prompt usa a do cliente, sem erro em lugar nenhum.
#
# `tasks.py` continua expondo os dois nomes (importa daqui), entao
# `scripts/testar_regras.py` e suas 59 verificacoes seguem valendo sem
# alteracao — e continuam cobrindo esta logica no lugar novo.

_NOME_NIVEL = {
    0: "do padrao da casa",
    1: "do cliente",
    2: "do projeto",
    3: "efemera da revisao",
}


def _nivel_regra(regra: RegraEstilo) -> int:
    """
    Peso da regra na precedencia do RF-014/RF-013/RF-051. Maior vence.

        0 = padrao da casa        (Revvo; vale para todos os clientes)
        1 = catalogo do cliente   (vale para todos os projetos dele)
        2 = catalogo do projeto   (vale para aquele curso)
        3 = efemera da revisao    (vale so nesta revisao — regra do DI)

    A casa e o nivel MENOS especifico de proposito: o cliente conhece o
    proprio vocabulario melhor que a Revvo. A excecao e a regra marcada como
    `nao_negociavel`, tratada em `_resolver_precedencia` — nao aqui, porque
    ela nao muda de nivel, muda de comportamento no desempate.
    """
    if regra.revisao_id is not None:
        return 3
    if regra.projeto_id is not None:
        return 2
    return 1 if regra.cliente_id is not None else 0


def _obter_regras_ativas(
    db: Session, projeto_id: int, cliente_id: int, revisao_id: int | None = None
) -> list[dict]:
    """
    Retorna as regras de estilo ATIVAS para esta revisao.

    Ate a fatia 1 do P1.5, esta funcao devolvia 4 regras fixas em Python.
    Agora consulta `regras_estilo` e resolve a precedencia do RF-014, com o
    nivel efemero do RF-013 acrescentado na fatia 3:

        revisao -> projeto/curso -> cliente -> guia -> PT-BR geral -> IA
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
        resolvidos aqui                      os tres ultimos vivem no system
                                             prompt (o guia entra com o RF-011)

    Um unico SELECT traz os tres niveis e, quando o MESMO termo aparece em
    mais de um, o mais especifico vence e os outros sao descartados. Sem esse
    desempate o prompt receberia o termo repetido com recomendacoes
    conflitantes, e a IA escolheria sozinha qual seguir — sem erro e sem log.

    Devolve dicionarios, nao objetos ORM, de proposito: o valor sai desta
    funcao e vai direto para o prompt e para o snapshot em JSON, sem manter
    nada preso a sessao do banco.
    """
    # Catalogo = casa + cliente + projeto. A regra da casa (cliente_id nulo)
    # entra para TODO cliente, por isso fica fora do filtro de cliente abaixo.
    escopo_catalogo = and_(
        RegraEstilo.revisao_id.is_(None),
        or_(
            RegraEstilo.projeto_id == projeto_id,
            RegraEstilo.projeto_id.is_(None),
        ),
    )
    # Regra efemera so entra na revisao que a criou. Quando `revisao_id` e
    # None (contexto sem revisao, como uma previa de configuracao), nenhuma
    # efemera entra — o catalogo sozinho e a resposta correta ali.
    escopo = (
        escopo_catalogo
        if revisao_id is None
        else or_(escopo_catalogo, RegraEstilo.revisao_id == revisao_id)
    )

    regras = (
        db.query(RegraEstilo)
        .filter(
            # `cliente_id IS NULL` e a regra da CASA (RF-051): vale para todos.
            or_(
                RegraEstilo.cliente_id == cliente_id,
                RegraEstilo.cliente_id.is_(None),
            ),
            RegraEstilo.is_active.is_(True),
            escopo,
        )
        .all()
    )

    # Precedencia por termo: ordenamos do MENOS para o MAIS especifico, para
    # que o mais especifico, vindo depois, sobrescreva a entrada no dicionario.
    por_termo: dict[str, RegraEstilo] = {}
    conflitos: list[dict] = []
    for regra in sorted(regras, key=_nivel_regra):
        chave = regra.termo.strip().lower()
        anterior = por_termo.get(chave)

        # RF-051: regra da casa marcada como nao-negociavel NAO e sobreposta.
        # Inverte a precedencia normal e — mais importante — registra o
        # conflito em vez de decidir em silencio.
        if anterior is not None and anterior.nao_negociavel:
            conflitos.append({
                "termo": regra.termo,
                "vencedora": "padrao da casa (nao-negociavel)",
                "recomendacao_aplicada": anterior.recomendacao,
                "ignorada": regra.recomendacao,
                "nivel_ignorado": _NOME_NIVEL[_nivel_regra(regra)],
            })
            logger.warning(
                "RF-051: regra %s para '%s' foi IGNORADA — o padrao da casa "
                "para este termo e nao-negociavel. Aplicado: %r; ignorado: %r.",
                _NOME_NIVEL[_nivel_regra(regra)], regra.termo,
                anterior.recomendacao, regra.recomendacao,
            )
            continue

        por_termo[chave] = regra

    sobrepostas = len(regras) - len(por_termo) - len(conflitos)
    niveis = [_nivel_regra(r) for r in por_termo.values()]
    logger.info(
        "Regras ativas para cliente=%s projeto=%s revisao=%s: %d "
        "(%d efemera(s), %d de projeto, %d de cliente, %d da casa, "
        "%d sobreposta(s) pela mais especifica, %d conflito(s) com "
        "regra nao-negociavel).",
        cliente_id, projeto_id, revisao_id, len(por_termo),
        niveis.count(3), niveis.count(2), niveis.count(1), niveis.count(0),
        sobrepostas, len(conflitos),
    )
    if not por_termo:
        # Nao e erro: um cliente sem regras cadastradas continua tendo a
        # revisao linguistica geral (ortografia, gramatica, clareza...), que
        # nao depende de regra nenhuma. O prompt ja trata a lista vazia.
        logger.warning(
            "Nenhuma regra de estilo cadastrada para cliente=%s projeto=%s; "
            "a revisao seguira apenas com as categorias gerais.",
            cliente_id, projeto_id,
        )

    # O conflito viaja JUNTO com a regra vencedora, em vez de sair por um
    # segundo valor de retorno. Assim ele cai sozinho no `regras_snapshot`
    # (RF-041) e fica auditavel depois — "por que a regra do projeto nao valeu
    # nesta revisao?" passa a ter resposta gravada, nao so uma linha de log
    # que alguem talvez tenha guardado. Chaves extras nao afetam o prompt, que
    # le apenas tipo/termo/recomendacao/severidade.
    por_chave = {c["termo"].strip().lower(): c for c in conflitos}
    saida = []
    for chave, regra in por_termo.items():
        d = regra.como_dict()
        if chave in por_chave:
            d["conflito"] = por_chave[chave]
        saida.append(d)
    return saida
