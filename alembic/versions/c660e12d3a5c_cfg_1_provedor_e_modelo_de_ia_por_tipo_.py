"""CFG-1: provedor e modelo de IA por tipo de tarefa, escolhidos na tela

Revision ID: c660e12d3a5c
Revises: 854aec10ba9d
Create Date: 2026-08-06 17:40:00.000000

Duas coisas, e por que na MESMA migracao
----------------------------------------
1. tabela `configuracoes_ia` (uma linha por tipo: texto, visual, guia);
2. valor `config_ia.editar` no CHECK de `logs_auditoria.acao`.

Separa-las custaria DUAS recriacoes da tabela de auditoria (unica forma de
mudar um CHECK no SQLite) sobre 178 linhas de trilha que nao podem se perder.
E, pior, uma ordem errada abriria uma janela em que a tela salva configuracao e
a auditoria correspondente e RECUSADA pelo banco — silenciosamente, porque
`services/auditoria.registrar` engole a falha de proposito para nao derrubar a
operacao do usuario. A trilha ficaria vazia e ninguem perceberia.

O `--autogenerate` nao serve aqui
---------------------------------
Ele detecta a tabela nova, mas NAO mudanca em valores de Enum: no SQLite eles
viram CHECK constraint, e o alembic nao compara CHECKs (a mesma razao pela qual
a migracao 77b8955661a3 foi escrita a mao). Metade desta migracao sairia
faltando, e a metade que falta e a silenciosa.

Nenhum dado e semeado
---------------------
A tabela nasce VAZIA, e isso e a decisao: linha ausente = "nao configurado" =
cai para o `.env`, exatamente o comportamento de antes. Semear "anthropic" aqui
faria o banco afirmar uma escolha que ninguem fez — e mudaria o provedor de
quem tinha `.env` apontando para outro lugar, no meio de uma migracao.

Conferido antes: 178 registros de auditoria, 47 revisoes, 917 apontamentos.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c660e12d3a5c'
down_revision: Union[str, Sequence[str], None] = '854aec10ba9d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Valores ANTES desta migracao — lidos do CHECK do banco em 2026-08-06, e nao
# do enum do codigo (que ja tem o valor novo). A ordem e a do banco.
_ANTES = (
    "login", "upload", "apontamento.triagem", "relatorio.exportar",
    "revisao.cancelar", "revisao.reprocessar", "pacote.gerar", "pacote.baixar",
    "cliente.criar", "cliente.editar",
    "projeto.criar", "projeto.editar",
    "usuario.criar", "usuario.editar", "usuario.vincular",
    "regra.criar", "regra.editar", "regra.excluir",
    "criterio.criar", "criterio.editar",
    "candidata.decidir", "guia.enviar", "apontamento.editar",
)

_DEPOIS = _ANTES + ("config_ia.editar",)


def _tabela_auditoria(valores: tuple[str, ...]) -> sa.Table:
    """
    Descreve `logs_auditoria` como ela esta ANTES da alteracao.

    Explicita (`copy_from`) e nao refletida do banco, pelo motivo medido em
    77b8955661a3: refletir traz o CHECK ANTIGO junto e o recria identico — a
    migracao "passa" sem alterar nada, que e a pior combinacao possivel (verde
    no console, esquema inalterado).

    `create_constraint=True` importa: no SQLAlchemy 2.0 o padrao e False, e sem
    ele a tabela sai SEM CHECK — a coluna vira VARCHAR livre e o enum deixa de
    ser garantido pelo banco (achado D.2 da auditoria).

    Os indices NAO entram aqui: o `recreate` do batch nao os reconstroi de
    forma confiavel a partir do `copy_from`. Sao recriados em `_trocar_enum`.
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


_INDICES_AUDITORIA = (
    ("ix_logs_auditoria_usuario_id", "usuario_id"),
    ("ix_logs_auditoria_acao", "acao"),
    ("ix_logs_auditoria_recurso", "recurso"),
    ("ix_logs_auditoria_data_evento", "data_evento"),
)


def _trocar_enum(de: tuple[str, ...], para: tuple[str, ...]) -> None:
    """Recria `logs_auditoria` trocando os valores aceitos em `acao`."""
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
        copy_from=_tabela_auditoria(de),
        recreate="always",
    ) as batch:
        batch.alter_column(
            "acao",
            existing_type=sa.Enum(*de, name="acao_auditoria", create_constraint=True, native_enum=False),
            type_=sa.Enum(*para, name="acao_auditoria", create_constraint=True, native_enum=False),
            existing_nullable=False,
        )

    # A tabela foi reconstruida: os indices foram embora com ela. Sem eles, a
    # consulta de auditoria por acao/recurso/data varre a tabela inteira, e
    # ninguem perceberia ate ela crescer.
    for nome, coluna in _INDICES_AUDITORIA:
        op.create_index(nome, "logs_auditoria", [coluna])


def upgrade() -> None:
    # --- 1. Configuracao de IA por tipo ---------------------------------
    op.create_table(
        "configuracoes_ia",
        sa.Column("id", sa.Integer(), nullable=False),
        # UNIQUE, e nao so index: duas linhas para "texto" fariam a resolucao
        # depender da ordem de leitura — dois modelos possiveis para a mesma
        # tarefa, escolhidos por sorte.
        sa.Column("tipo", sa.String(length=32), nullable=False),
        # Nulavel de proposito: NULO = "nao configurado" = cai para o `.env`.
        sa.Column("provedor", sa.String(length=32), nullable=True),
        sa.Column("modelo", sa.String(length=128), nullable=True),
        sa.Column("atualizado_por_id", sa.Integer(), nullable=True),
        sa.Column(
            "data_atualizacao",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        # RESTRICT como o resto da trilha: apagar o usuario nao pode deixar
        # orfa a resposta de "quem mandou usar este modelo?".
        sa.ForeignKeyConstraint(
            ["atualizado_por_id"], ["usuarios.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_configuracoes_ia_tipo", "configuracoes_ia", ["tipo"], unique=True
    )

    # --- 2. Vocabulario de auditoria ------------------------------------
    _trocar_enum(_ANTES, _DEPOIS)


def downgrade() -> None:
    # Ordem inversa. O enum primeiro: se alguem ja gravou `config_ia.editar`,
    # a recriacao da tabela falha no CHECK novo e a migracao para AQUI, com a
    # tabela de configuracao ainda presente — estado consistente. Apagar a
    # tabela antes deixaria a configuracao perdida por um downgrade que nao
    # completou.
    _trocar_enum(_DEPOIS, _ANTES)
    op.drop_index("ix_configuracoes_ia_tipo", table_name="configuracoes_ia")
    op.drop_table("configuracoes_ia")
