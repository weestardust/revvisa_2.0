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
