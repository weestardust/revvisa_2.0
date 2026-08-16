"""RF-035b: edicao manual do ajuste pelo revisor

Revision ID: d3cbc6e0a5ed
Revises: cfaaa1e796b7
Create Date: 2026-07-30

Duas coisas numa migracao so
----------------------------
1. Tres colunas em `apontamentos` (`sugestao_original`, `editado_por_id`,
   `data_edicao`) — todas nulaveis: apontamento nao editado e a regra, nao a
   excecao.
2. O valor `apontamento.editar` no enum de auditoria, que o `--autogenerate`
   nao detecta (vira CHECK constraint no SQLite) e que precisa da reconstrucao
   explicita da tabela.

Vao juntas porque sao a MESMA funcionalidade: sem o valor de auditoria, a
edicao funcionaria e a trilha ficaria vazia — e a trilha e justamente o que
responde "quem escreveu o texto que foi para o curso do cliente".

Dados conferidos antes e depois: 30 revisoes, 348 apontamentos, 96 logs.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d3cbc6e0a5ed"
down_revision: Union[str, Sequence[str], None] = "cfaaa1e796b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_ANTES = (
    "login", "upload", "apontamento.triagem", "relatorio.exportar",
    "revisao.cancelar", "revisao.reprocessar", "pacote.gerar", "pacote.baixar",
    "cliente.criar", "cliente.editar", "projeto.criar", "projeto.editar",
    "usuario.criar", "usuario.editar", "usuario.vincular",
    "regra.criar", "regra.editar", "regra.excluir",
    "criterio.criar", "criterio.editar", "candidata.decidir", "guia.enviar",
)
_DEPOIS = _ANTES + ("apontamento.editar",)

_INDICES = (
    ("ix_logs_auditoria_usuario_id", "usuario_id"),
    ("ix_logs_auditoria_acao", "acao"),
    ("ix_logs_auditoria_recurso", "recurso"),
    ("ix_logs_auditoria_data_evento", "data_evento"),
)


def _tabela_auditoria(valores: tuple[str, ...]) -> sa.Table:
    """Ver a nota extensa em `77b8955661a3`: `copy_from` explicito e
    `create_constraint=True` sao obrigatorios, senao o CHECK sai errado ou
    some — as duas falhas ja aconteceram e passaram no console."""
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
                              copy_from=_tabela_auditoria(de),
                              recreate="always") as batch:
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
    with op.batch_alter_table("apontamentos", schema=None) as batch_op:
        batch_op.add_column(sa.Column("sugestao_original", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("editado_por_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("data_edicao", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_apontamentos_editado_por", "usuarios", ["editado_por_id"], ["id"],
            ondelete="SET NULL",
        )

    _trocar_enum(_ANTES, _DEPOIS)


def downgrade() -> None:
    """Downgrade schema."""
    _trocar_enum(_DEPOIS, _ANTES)

    with op.batch_alter_table("apontamentos", schema=None) as batch_op:
        batch_op.drop_constraint("fk_apontamentos_editado_por", type_="foreignkey")
        batch_op.drop_column("data_edicao")
        batch_op.drop_column("editado_por_id")
        batch_op.drop_column("sugestao_original")
