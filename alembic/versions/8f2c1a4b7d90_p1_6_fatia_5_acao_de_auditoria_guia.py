"""P1.6 fatia 5: acao de auditoria guia.enviar

Revision ID: 8f2c1a4b7d90
Revises: 77b8955661a3
Create Date: 2026-07-30

Por que existe uma SEGUNDA migracao de enum
-------------------------------------------
A migracao `77b8955661a3` (fatia 1) acrescentou de uma vez todo o vocabulario
de auditoria do P1.6 justamente para nao repetir esta operacao — que RECRIA a
tabela `logs_auditoria`. `guia.enviar` passou batido naquele lote: foi
esquecido, e so apareceu quando a fatia 5 precisou auditar o envio do guia.

Fica registrado como o que e — um esquecimento, nao uma decisao. A alternativa
seria nao auditar o envio de guia, o que e pior: o guia define regras que vao
corrigir o curso do cliente, e quem o enviou e informacao que a trilha deve ter.

Reaproveita a mesma mecanica ja validada na fatia 1: `copy_from` explicito
(senao o batch recria o CHECK antigo), `create_constraint=True` (o padrao do
SQLAlchemy 2.0 e False e a tabela sairia SEM o CHECK) e recriacao explicita dos
quatro indices, que a reconstrucao da tabela leva junto.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "8f2c1a4b7d90"
down_revision: Union[str, Sequence[str], None] = "77b8955661a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ANTES = (
    "login", "upload", "apontamento.triagem", "relatorio.exportar",
    "revisao.cancelar", "revisao.reprocessar", "pacote.gerar", "pacote.baixar",
    "cliente.criar", "cliente.editar", "projeto.criar", "projeto.editar",
    "usuario.criar", "usuario.editar", "usuario.vincular",
    "regra.criar", "regra.editar", "regra.excluir",
    "criterio.criar", "criterio.editar", "candidata.decidir",
)
_DEPOIS = _ANTES + ("guia.enviar",)

_INDICES = (
    ("ix_logs_auditoria_usuario_id", "usuario_id"),
    ("ix_logs_auditoria_acao", "acao"),
    ("ix_logs_auditoria_recurso", "recurso"),
    ("ix_logs_auditoria_data_evento", "data_evento"),
)


def _tabela(valores: tuple[str, ...]) -> sa.Table:
    meta = sa.MetaData()
    return sa.Table(
        "logs_auditoria",
        meta,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("usuario_id", sa.Integer,
                  sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("usuario_email", sa.String(255), nullable=False),
        sa.Column("acao", sa.Enum(*valores, name="acao_auditoria",
                                  create_constraint=True, native_enum=False), nullable=False),
        sa.Column("recurso", sa.String(128), nullable=False),
        sa.Column("detalhe", sa.Text, nullable=True),
        sa.Column("data_evento", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )


def _trocar_enum(de: tuple[str, ...], para: tuple[str, ...]) -> None:
    # M3 (2026-08-16): fora do SQLite, recriar a tabela e desnecessario e
    # PERIGOSO — no Postgres, derrubar a tabela esbarra nas FKs dependentes
    # (DependentObjectsStillExist, visto ao vivo no primeiro `upgrade head`
    # contra um Postgres virgem). La, mudar o conjunto aceito e trocar o
    # CHECK por DDL direto: com `native_enum=False` o CHECK carrega o NOME
    # do enum, entao o alvo e conhecido e estavel.
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint("acao_auditoria", "logs_auditoria", type_="check")
        op.create_check_constraint(
            "acao_auditoria", "logs_auditoria", sa.column("acao").in_(para))
        return
    with op.batch_alter_table("logs_auditoria", schema=None,
                              copy_from=_tabela(de), recreate="always") as batch:
        batch.alter_column(
            "acao",
            existing_type=sa.Enum(*de, name="acao_auditoria", create_constraint=True, native_enum=False),
            type_=sa.Enum(*para, name="acao_auditoria", create_constraint=True, native_enum=False),
            existing_nullable=False,
        )
    for nome, coluna in _INDICES:
        op.create_index(nome, "logs_auditoria", [coluna])


def upgrade() -> None:
    """Upgrade schema."""
    _trocar_enum(_ANTES, _DEPOIS)


def downgrade() -> None:
    """Downgrade schema."""
    _trocar_enum(_DEPOIS, _ANTES)
