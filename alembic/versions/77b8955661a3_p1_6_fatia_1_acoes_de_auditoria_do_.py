"""P1.6 fatia 1: acoes de auditoria do cadastro administrativo

Revision ID: 77b8955661a3
Revises: 0af810e482bc
Create Date: 2026-07-30 00:08:08.915924

Por que esta migracao e escrita a mao
-------------------------------------
O `--autogenerate` nao detecta mudanca em valores de Enum: no SQLite eles
viram um CHECK constraint, e o alembic nao compara CHECKs. A migracao gerada
saiu vazia. Escrever a mao aqui nao e preferencia de estilo — sem isso, um
`AcaoAuditoria.CLIENTE_CRIAR` gravado em producao seria recusado pelo banco,
e a auditoria (que por desenho NAO derruba a operacao do usuario) engoliria a
falha em silencio: o cadastro funcionaria e a trilha ficaria vazia.

Por que todos os valores do P1.6 de uma vez
--------------------------------------------
Alterar o CHECK obriga a RECRIAR a tabela `logs_auditoria` — 96 linhas de
trilha de auditoria que nao podem se perder. Fazer isso uma vez e mais seguro
do que repetir a cada uma das 5 fatias do P1.6. Valor de enum sem uso nao
produz comportamento nenhum.

Conferido antes e depois: 96 registros de auditoria, 30 revisoes,
348 apontamentos.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '77b8955661a3'
down_revision: Union[str, Sequence[str], None] = '0af810e482bc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Valores ANTES desta migracao — usados no downgrade.
_ANTES = (
    "login", "upload", "apontamento.triagem", "relatorio.exportar",
    "revisao.cancelar", "revisao.reprocessar", "pacote.gerar", "pacote.baixar",
)

# Valores DEPOIS: os anteriores + o vocabulario do cadastro administrativo.
_DEPOIS = _ANTES + (
    "cliente.criar", "cliente.editar",
    "projeto.criar", "projeto.editar",
    "usuario.criar", "usuario.editar", "usuario.vincular",
    "regra.criar", "regra.editar", "regra.excluir",
    "criterio.criar", "criterio.editar",
    "candidata.decidir",
)


def _tabela(valores: tuple[str, ...]) -> sa.Table:
    """
    Descreve a tabela como ela esta ANTES da alteracao.

    Precisa ser explicita (`copy_from`) e nao refletida do banco: na primeira
    tentativa desta migracao, o batch refletiu a tabela, trouxe junto o CHECK
    ANTIGO e o recriou identico — a migracao "passou" sem alterar nada, que e a
    pior combinacao possivel (verde no console, esquema inalterado). Com
    `copy_from`, o alembic monta a tabela nova a partir DESTA definicao, e o
    CHECK sai do Enum que passamos.

    Os indices NAO sao declarados aqui: o `recreate` do batch nao os
    reconstroi de forma confiavel a partir do `copy_from` (medido: sumiram
    todos os quatro na primeira tentativa). Eles sao recriados explicitamente
    em `_trocar_enum`, onde da para conferir um a um.

    `create_constraint=True` e o detalhe que quase passou batido: no
    SQLAlchemy 2.0 o padrao e False, e sem ele a tabela sai SEM o CHECK — a
    coluna vira VARCHAR livre e o enum deixa de ser garantido pelo banco. E a
    mesma flag que o `_enum_col` de `app/db/models.py` usa, pelo mesmo motivo
    (achado D.2 da auditoria).
    """
    meta = sa.MetaData()
    return sa.Table(
        "logs_auditoria",
        meta,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "usuario_id",
            sa.Integer,
            sa.ForeignKey("usuarios.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("usuario_email", sa.String(255), nullable=False),
        sa.Column(
            "acao",
            sa.Enum(*valores, name="acao_auditoria", create_constraint=True, native_enum=False),
            nullable=False,
        ),
        sa.Column("recurso", sa.String(128), nullable=False),
        sa.Column("detalhe", sa.Text, nullable=True),
        sa.Column(
            "data_evento",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


# Os quatro indices da tabela, recriados apos cada troca de enum.
_INDICES = (
    ("ix_logs_auditoria_usuario_id", "usuario_id"),
    ("ix_logs_auditoria_acao", "acao"),
    ("ix_logs_auditoria_recurso", "recurso"),
    ("ix_logs_auditoria_data_evento", "data_evento"),
)


def _trocar_enum(de: tuple[str, ...], para: tuple[str, ...]) -> None:
    """
    Recria a tabela trocando o conjunto de valores aceitos em `acao`.

    `recreate="always"` porque no SQLite a unica forma de mudar um CHECK e
    reconstruir a tabela; o alembic copia os dados por baixo.
    """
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
    with op.batch_alter_table(
        "logs_auditoria",
        schema=None,
        copy_from=_tabela(de),
        recreate="always",
    ) as batch:
        batch.alter_column(
            "acao",
            existing_type=sa.Enum(*de, name="acao_auditoria", create_constraint=True, native_enum=False),
            type_=sa.Enum(*para, name="acao_auditoria", create_constraint=True, native_enum=False),
            existing_nullable=False,
        )

    # A tabela foi reconstruida: os indices da anterior foram embora com ela.
    # Recriados aqui — sem eles, a consulta de auditoria por acao/recurso/data
    # passa a varrer a tabela inteira, e ninguem perceberia ate ela crescer.
    for nome, coluna in _INDICES:
        op.create_index(nome, "logs_auditoria", [coluna])


def upgrade() -> None:
    """Upgrade schema."""
    _trocar_enum(_ANTES, _DEPOIS)


def downgrade() -> None:
    """
    Downgrade schema.

    ATENCAO: se ja houver registros com as acoes novas, o CHECK antigo os
    recusaria e a migracao falha — de proposito. Apagar trilha de auditoria
    para caber num esquema antigo seria pior do que a migracao nao passar.
    """
    _trocar_enum(_DEPOIS, _ANTES)
