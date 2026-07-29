"""P1.5 fatia 5: padrao da casa (RF-051)

Revision ID: 92194d4c9291
Revises: 7b274d2b1316
Create Date: 2026-07-28 22:11:06.616213

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '92194d4c9291'
down_revision: Union[str, Sequence[str], None] = '7b274d2b1316'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('criterios_qualidade', schema=None) as batch_op:
        batch_op.alter_column('cliente_id',
               existing_type=sa.INTEGER(),
               nullable=True)
        # ACRESCENTADO A MAO — o autogenerate nao compara predicado de indice.
        # Sem excluir as linhas da casa, `uq_criterio_cliente` nao dedupe nada
        # nelas (cliente_id nulo, e NULL != NULL) e ainda assim as cobre.
        batch_op.drop_index('uq_criterio_cliente')
        batch_op.create_index(
            'uq_criterio_cliente', ['cliente_id'], unique=True,
            sqlite_where=sa.text('cliente_id IS NOT NULL AND projeto_id IS NULL'),
            postgresql_where=sa.text('cliente_id IS NOT NULL AND projeto_id IS NULL'),
        )
    # No maximo UM criterio da casa. Sem cliente nem projeto nao ha coluna
    # para compor a chave, dai o indice sobre a EXPRESSAO — constante para as
    # linhas cobertas pelo filtro, portanto so admite uma delas.
    #
    # FORA do `batch_alter_table` de proposito: em SQLite o batch RECRIA a
    # tabela e mapeia os indices por NOME DE COLUNA; uma expressao nao e
    # coluna, e a migracao morre com `KeyError: '(cliente_id IS NULL)'`.
    # Criar indice nao precisa de batch — e um CREATE INDEX comum.
    op.create_index(
        'uq_criterio_casa', 'criterios_qualidade',
        [sa.text('(cliente_id IS NULL)')], unique=True,
        sqlite_where=sa.text('cliente_id IS NULL AND projeto_id IS NULL'),
        postgresql_where=sa.text('cliente_id IS NULL AND projeto_id IS NULL'),
    )

    with op.batch_alter_table('regras_estilo', schema=None) as batch_op:
        # `server_default='0'` e obrigatorio: a coluna e NOT NULL e a tabela ja
        # tem linhas (as 4 regras de demonstracao). Sem o default, o banco nao
        # sabe o que gravar nelas e a migracao falha.
        batch_op.add_column(sa.Column(
            'nao_negociavel', sa.Boolean(), nullable=False, server_default='0',
        ))
        batch_op.alter_column('cliente_id',
               existing_type=sa.INTEGER(),
               nullable=True)
        batch_op.create_index('uq_regra_casa_termo', ['termo'], unique=True, sqlite_where=sa.text('cliente_id IS NULL AND projeto_id IS NULL AND revisao_id IS NULL'), postgresql_where=sa.text('cliente_id IS NULL AND projeto_id IS NULL AND revisao_id IS NULL'))
        # ACRESCENTADO A MAO — mesmo motivo do criterio acima: o indice de
        # cliente precisa parar de cobrir as linhas da casa.
        batch_op.drop_index('uq_regra_cliente_termo')
        batch_op.create_index(
            'uq_regra_cliente_termo', ['cliente_id', 'termo'], unique=True,
            sqlite_where=sa.text(
                'cliente_id IS NOT NULL AND projeto_id IS NULL AND revisao_id IS NULL'),
            postgresql_where=sa.text(
                'cliente_id IS NOT NULL AND projeto_id IS NULL AND revisao_id IS NULL'),
        )


def downgrade() -> None:
    """Downgrade schema."""
    # AVISO: voltar `cliente_id` para NOT NULL so funciona se NENHUMA regra ou
    # criterio da casa existir no banco (sao exatamente as linhas com o campo
    # nulo). Apague-os antes de descer esta revisao — o downgrade nao faz isso
    # sozinho de proposito: seria destruir o padrao da casa em silencio.
    with op.batch_alter_table('regras_estilo', schema=None) as batch_op:
        batch_op.drop_index('uq_regra_casa_termo', sqlite_where=sa.text('cliente_id IS NULL AND projeto_id IS NULL AND revisao_id IS NULL'), postgresql_where=sa.text('cliente_id IS NULL AND projeto_id IS NULL AND revisao_id IS NULL'))
        batch_op.drop_index('uq_regra_cliente_termo')
        batch_op.create_index(
            'uq_regra_cliente_termo', ['cliente_id', 'termo'], unique=True,
            sqlite_where=sa.text('projeto_id IS NULL AND revisao_id IS NULL'),
            postgresql_where=sa.text('projeto_id IS NULL AND revisao_id IS NULL'),
        )
        batch_op.alter_column('cliente_id',
               existing_type=sa.INTEGER(),
               nullable=False)
        batch_op.drop_column('nao_negociavel')

    # Fora do batch, espelhando o upgrade (indice por expressao).
    op.drop_index('uq_criterio_casa', table_name='criterios_qualidade')

    with op.batch_alter_table('criterios_qualidade', schema=None) as batch_op:
        batch_op.drop_index('uq_criterio_cliente')
        batch_op.create_index(
            'uq_criterio_cliente', ['cliente_id'], unique=True,
            sqlite_where=sa.text('projeto_id IS NULL'),
            postgresql_where=sa.text('projeto_id IS NULL'),
        )
        batch_op.alter_column('cliente_id',
               existing_type=sa.INTEGER(),
               nullable=False)
