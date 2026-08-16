"""reforcar enums com CHECK constraint (achado D.2)

Revision ID: c0a844379d17
Revises: 92f97cfd3a31
Create Date: 2026-07-27 20:43:20.735366

Auditoria tecnica, achado D.2: `_enum_col()` nao usava `create_constraint=True`,
entao em SQLite (dev) os campos de status/categoria/role viravam VARCHAR livre,
sem CHECK — um bug que grava valor invalido passa silencioso em dev e so
estoura em Postgres (producao, onde `native_enum=True` ja da um ENUM de
verdade). Esta migracao so tem efeito pratico em bancos SEM enum nativo
(SQLite); em Postgres o CHECK e redundante com o ENUM nativo e nao muda nada.

`autogenerate` NAO detecta esta mudanca (CHECK embutido em Enum nao entra no
diff padrao) — migracao escrita a mao, com os mesmos valores literais da
migracao base (`651a7cf673b5`), e testada contra uma COPIA do banco real
antes de aplicar (7 valores/tabela conferidos um a um).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c0a844379d17'
down_revision: Union[str, Sequence[str], None] = '92f97cfd3a31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Mesmos literais da migracao base — nome do enum e valores devem bater
# exatamente com o que ja esta gravado no banco, ou o CHECK novo rejeitaria
# linhas existentes legitimas.
_ROLE_USUARIO = ('DI', 'DG', 'EquipeRevisao', 'AdminGlobal')
_ACAO_AUDITORIA = (
    'login', 'upload', 'apontamento.triagem', 'relatorio.exportar',
    'revisao.cancelar', 'revisao.reprocessar', 'pacote.gerar', 'pacote.baixar',
)
_STATUS_REVISAO = (
    'Pendente', 'Extraindo', 'Revisando IA', 'Renderizando',
    'Revisando Visual', 'Aplicando Ajustes', 'Gerando Pacote', 'Concluido',
    'Concluido Parcial', 'Falha',
)
_CATEGORIA_APONTAMENTO = (
    'Ortografia', 'Gramatica', 'Pontuacao', 'Terminologia', 'Clareza',
    'Coerencia', 'Sintaxe', 'Repeticao', 'Fluidez', 'Tom',
    'Qualidade Instrucional', 'Inclusividade', 'Regra do Cliente',
)
_SEVERIDADE_APONTAMENTO = ('Alta', 'Media', 'Baixa')
_ESCOPO_APONTAMENTO = ('Texto', 'Interface', 'Visual')
_STATUS_APONTAMENTO = ('Pendente', 'Aceito', 'Rejeitado', 'Ignorado')

# (tabela, coluna, nome do CHECK = nome do enum, valores) — para o caminho
# do Postgres abaixo. A migracao base (651a) cria as colunas SEM CHECK
# (nao tinha create_constraint), e esta e a que os acrescenta.
_CHECKS = (
    ('usuarios', 'role', 'role_usuario', _ROLE_USUARIO),
    ('revisoes_scorm', 'status', 'status_revisao', _STATUS_REVISAO),
    ('apontamentos', 'categoria', 'categoria_apontamento', _CATEGORIA_APONTAMENTO),
    ('apontamentos', 'severidade', 'severidade_apontamento', _SEVERIDADE_APONTAMENTO),
    ('apontamentos', 'escopo', 'escopo_apontamento', _ESCOPO_APONTAMENTO),
    ('apontamentos', 'status', 'status_apontamento', _STATUS_APONTAMENTO),
    ('logs_auditoria', 'acao', 'acao_auditoria', _ACAO_AUDITORIA),
)


def upgrade() -> None:
    """Upgrade schema."""
    # M3 (2026-08-16): fora do SQLite o batch-recreate e desnecessario e
    # PERIGOSO (derrubar `usuarios` esbarra nas FKs dependentes — visto ao
    # vivo no primeiro `upgrade head` num Postgres virgem). La, o proposito
    # desta migracao — acrescentar os CHECKs que a base nao criava — vira
    # DDL direto, com o nome que o Enum daria (o nome do proprio enum).
    if op.get_bind().dialect.name != 'sqlite':
        for tabela, coluna, nome, valores in _CHECKS:
            op.create_check_constraint(
                nome, tabela, sa.column(coluna).in_(valores))
        return

    with op.batch_alter_table('usuarios', recreate='always') as batch_op:
        batch_op.alter_column(
            'role',
            existing_type=sa.Enum(*_ROLE_USUARIO, name='role_usuario', native_enum=False),
            type_=sa.Enum(*_ROLE_USUARIO, name='role_usuario', create_constraint=True, native_enum=False),
            existing_nullable=False,
        )

    with op.batch_alter_table('revisoes_scorm', recreate='always') as batch_op:
        batch_op.alter_column(
            'status',
            existing_type=sa.Enum(*_STATUS_REVISAO, name='status_revisao', native_enum=False),
            type_=sa.Enum(*_STATUS_REVISAO, name='status_revisao', create_constraint=True, native_enum=False),
            existing_nullable=False,
        )

    with op.batch_alter_table('apontamentos', recreate='always') as batch_op:
        batch_op.alter_column(
            'categoria',
            existing_type=sa.Enum(*_CATEGORIA_APONTAMENTO, name='categoria_apontamento', native_enum=False),
            type_=sa.Enum(*_CATEGORIA_APONTAMENTO, name='categoria_apontamento', create_constraint=True, native_enum=False),
            existing_nullable=False,
        )
        batch_op.alter_column(
            'severidade',
            existing_type=sa.Enum(*_SEVERIDADE_APONTAMENTO, name='severidade_apontamento', native_enum=False),
            type_=sa.Enum(*_SEVERIDADE_APONTAMENTO, name='severidade_apontamento', create_constraint=True, native_enum=False),
            existing_nullable=False,
        )
        batch_op.alter_column(
            'escopo',
            existing_type=sa.Enum(*_ESCOPO_APONTAMENTO, name='escopo_apontamento', native_enum=False),
            type_=sa.Enum(*_ESCOPO_APONTAMENTO, name='escopo_apontamento', create_constraint=True, native_enum=False),
            existing_nullable=False,
        )
        batch_op.alter_column(
            'status',
            existing_type=sa.Enum(*_STATUS_APONTAMENTO, name='status_apontamento', native_enum=False),
            type_=sa.Enum(*_STATUS_APONTAMENTO, name='status_apontamento', create_constraint=True, native_enum=False),
            existing_nullable=False,
        )

    with op.batch_alter_table('logs_auditoria', recreate='always') as batch_op:
        batch_op.alter_column(
            'acao',
            existing_type=sa.Enum(*_ACAO_AUDITORIA, name='acao_auditoria', native_enum=False),
            type_=sa.Enum(*_ACAO_AUDITORIA, name='acao_auditoria', create_constraint=True, native_enum=False),
            existing_nullable=False,
        )


def downgrade() -> None:
    """Downgrade schema."""
    # Espelho do desvio do upgrade: fora do SQLite, tirar os CHECKs e DDL
    # direto — recriar tabela derrubaria as FKs dependentes.
    if op.get_bind().dialect.name != 'sqlite':
        for tabela, _coluna, nome, _valores in reversed(_CHECKS):
            op.drop_constraint(nome, tabela, type_='check')
        return

    with op.batch_alter_table('logs_auditoria', recreate='always') as batch_op:
        batch_op.alter_column(
            'acao',
            existing_type=sa.Enum(*_ACAO_AUDITORIA, name='acao_auditoria', create_constraint=True, native_enum=False),
            type_=sa.Enum(*_ACAO_AUDITORIA, name='acao_auditoria', native_enum=False),
            existing_nullable=False,
        )

    with op.batch_alter_table('apontamentos', recreate='always') as batch_op:
        batch_op.alter_column(
            'status',
            existing_type=sa.Enum(*_STATUS_APONTAMENTO, name='status_apontamento', create_constraint=True, native_enum=False),
            type_=sa.Enum(*_STATUS_APONTAMENTO, name='status_apontamento', native_enum=False),
            existing_nullable=False,
        )
        batch_op.alter_column(
            'escopo',
            existing_type=sa.Enum(*_ESCOPO_APONTAMENTO, name='escopo_apontamento', create_constraint=True, native_enum=False),
            type_=sa.Enum(*_ESCOPO_APONTAMENTO, name='escopo_apontamento', native_enum=False),
            existing_nullable=False,
        )
        batch_op.alter_column(
            'severidade',
            existing_type=sa.Enum(*_SEVERIDADE_APONTAMENTO, name='severidade_apontamento', create_constraint=True, native_enum=False),
            type_=sa.Enum(*_SEVERIDADE_APONTAMENTO, name='severidade_apontamento', native_enum=False),
            existing_nullable=False,
        )
        batch_op.alter_column(
            'categoria',
            existing_type=sa.Enum(*_CATEGORIA_APONTAMENTO, name='categoria_apontamento', create_constraint=True, native_enum=False),
            type_=sa.Enum(*_CATEGORIA_APONTAMENTO, name='categoria_apontamento', native_enum=False),
            existing_nullable=False,
        )

    with op.batch_alter_table('revisoes_scorm', recreate='always') as batch_op:
        batch_op.alter_column(
            'status',
            existing_type=sa.Enum(*_STATUS_REVISAO, name='status_revisao', create_constraint=True, native_enum=False),
            type_=sa.Enum(*_STATUS_REVISAO, name='status_revisao', native_enum=False),
            existing_nullable=False,
        )

    with op.batch_alter_table('usuarios', recreate='always') as batch_op:
        batch_op.alter_column(
            'role',
            existing_type=sa.Enum(*_ROLE_USUARIO, name='role_usuario', create_constraint=True, native_enum=False),
            type_=sa.Enum(*_ROLE_USUARIO, name='role_usuario', native_enum=False),
            existing_nullable=False,
        )
