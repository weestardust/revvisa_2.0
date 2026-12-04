"""QA-3: triagem dos achados de QA (achados_qa, rq_itens_qa, conferir_qa)

Revision ID: b20c3a7e1d02
Revises: b20c3a7e1d01
Create Date: 2026-12-03

Por que esta migracao existe
----------------------------
A IA nao decide: quem revisa valida cada achado do QA. Ate aqui o resultado
do kit ficava inteiro num JSON (`revisoes_qa.resultado_json`), bom para
guardar, ruim para decidir item a item. Esta migracao abre o resultado em
linhas:

- `achados_qa`: cada achado, com Aceitar/Recusar e o motivo da recusa
  (as recusas viram "falsos alarmes" do cliente nas proximas rodadas);
- `rq_itens_qa`: cada pedido do RQ, com Concordo/Discordo;
- `conferir_qa`: o que o QA nao conseguiu checar sozinho, para conferir a mao.

E duas colunas em `revisoes_qa` para registrar quem concluiu a validacao.

Nenhuma tabela do Revvisa e tocada. As tres tabelas novas caem em cascata
com o pedido de QA; o pedido, por sua vez, sobrevive a limpeza (SET NULL).

Reversibilidade: `downgrade` apaga as tres tabelas e as duas colunas, com
todas as decisoes de triagem. O `resultado_json` continua la.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b20c3a7e1d02'
down_revision: Union[str, Sequence[str], None] = 'b20c3a7e1d01'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _fk_pedido():
    return sa.Column('revisao_qa_id', sa.Integer(),
                     sa.ForeignKey('revisoes_qa.id', ondelete='CASCADE'),
                     nullable=False)


def upgrade() -> None:
    with op.batch_alter_table('revisoes_qa') as t:
        t.add_column(sa.Column('validado_em', sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column('validado_por_email', sa.String(255), nullable=True))

    op.create_table(
        'achados_qa',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        _fk_pedido(),
        sa.Column('n', sa.Integer(), nullable=False),
        sa.Column('titulo', sa.Text(), nullable=False),
        sa.Column('descricao', sa.Text(), nullable=True),
        sa.Column('gravidade', sa.String(10), nullable=False),
        sa.Column('responsavel', sa.String(60), nullable=True),
        sa.Column('local', sa.Text(), nullable=True),
        sa.Column('evidencia', sa.Text(), nullable=True),
        sa.Column('decisao', sa.String(10), nullable=False),
        sa.Column('motivo', sa.Text(), nullable=True),
        sa.Column('decidido_por_email', sa.String(255), nullable=True),
        sa.Column('decidido_em', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("gravidade IN ('alta', 'media', 'baixa')",
                           name='ck_achados_qa_gravidade'),
        sa.CheckConstraint("decisao IN ('pendente', 'aceito', 'recusado')",
                           name='ck_achados_qa_decisao'),
        sa.UniqueConstraint('revisao_qa_id', 'n', name='uq_achados_qa_n'),
    )
    op.create_index('ix_achados_qa_revisao_qa_id', 'achados_qa', ['revisao_qa_id'])

    op.create_table(
        'rq_itens_qa',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        _fk_pedido(),
        sa.Column('ordem', sa.Integer(), nullable=False),
        sa.Column('item_id', sa.String(40), nullable=False),
        sa.Column('grupo', sa.Text(), nullable=True),
        sa.Column('local', sa.Text(), nullable=True),
        sa.Column('pedido', sa.Text(), nullable=False),
        sa.Column('status_rq', sa.String(60), nullable=True),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('evidencia', sa.Text(), nullable=True),
        sa.Column('diverge', sa.Boolean(), nullable=False),
        sa.Column('decisao', sa.String(10), nullable=False),
        sa.Column('motivo', sa.Text(), nullable=True),
        sa.Column('decidido_por_email', sa.String(255), nullable=True),
        sa.Column('decidido_em', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('aplicado', 'em_parte', 'nao_aplicado', 'depende_de_fora')",
            name='ck_rq_itens_qa_status'),
        sa.CheckConstraint("decisao IN ('pendente', 'concordo', 'discordo')",
                           name='ck_rq_itens_qa_decisao'),
    )
    op.create_index('ix_rq_itens_qa_revisao_qa_id', 'rq_itens_qa', ['revisao_qa_id'])

    op.create_table(
        'conferir_qa',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        _fk_pedido(),
        sa.Column('indice', sa.Integer(), nullable=False),
        sa.Column('texto', sa.Text(), nullable=False),
        sa.Column('situacao', sa.String(10), nullable=False),
        sa.Column('nota', sa.Text(), nullable=True),
        sa.Column('por_email', sa.String(255), nullable=True),
        sa.Column('em', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("situacao IN ('pendente', 'ok', 'problema')",
                           name='ck_conferir_qa_situacao'),
    )
    op.create_index('ix_conferir_qa_revisao_qa_id', 'conferir_qa', ['revisao_qa_id'])


def downgrade() -> None:
    op.drop_index('ix_conferir_qa_revisao_qa_id', table_name='conferir_qa')
    op.drop_table('conferir_qa')
    op.drop_index('ix_rq_itens_qa_revisao_qa_id', table_name='rq_itens_qa')
    op.drop_table('rq_itens_qa')
    op.drop_index('ix_achados_qa_revisao_qa_id', table_name='achados_qa')
    op.drop_table('achados_qa')
    with op.batch_alter_table('revisoes_qa') as t:
        t.drop_column('validado_por_email')
        t.drop_column('validado_em')
