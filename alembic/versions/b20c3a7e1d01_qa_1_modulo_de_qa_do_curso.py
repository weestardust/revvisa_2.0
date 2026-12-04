"""QA-1: modulo de QA do curso (revisoes_qa, execucoes_qa, eventos_qa)

Revision ID: b20c3a7e1d01
Revises: 4e2a71c3f905
Create Date: 2026-12-03

Por que esta migracao existe
----------------------------
Revvisa 2.0: o QA do curso entra como quarto escopo, ao lado de texto, telas
e parecer. Ele nao roda no worker — roda no PC de quem revisa, pelo kit do
analista — e por isso precisa de tres coisas que o pipeline atual nao tem:

- `revisoes_qa`: o pedido (link, PMF, etapa, rodada, o que falta de
  proposito) e o resultado devolvido pelo kit;
- `execucoes_qa`: a chave de cada `.bat` gerado (so o hash do token);
- `eventos_qa`: o andamento ao vivo.

Nenhuma tabela existente e alterada. O vinculo com `revisoes_scorm` e
`SET NULL` de proposito: a limpeza apaga a revisao quando o relatorio vence,
e o resultado do QA precisa ficar (decisao do gerente em 03/12/2026).

Reversibilidade: `downgrade` apaga as tres tabelas e, com elas, todo
resultado de QA gravado. Nao ha volta para esses dados.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b20c3a7e1d01'
down_revision: Union[str, Sequence[str], None] = '4e2a71c3f905'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'revisoes_qa',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('revisao_id', sa.Integer(),
                  sa.ForeignKey('revisoes_scorm.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('projeto_id', sa.Integer(),
                  sa.ForeignKey('projetos_cursos.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('analista_id', sa.Integer(),
                  sa.ForeignKey('usuarios.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('cliente_nome', sa.String(255), nullable=False),
        sa.Column('projeto_nome', sa.String(255), nullable=False),
        sa.Column('nome_material', sa.String(255), nullable=True),
        sa.Column('analista_email', sa.String(255), nullable=True),
        sa.Column('pmf', sa.String(40), nullable=True),
        sa.Column('link_curso', sa.Text(), nullable=False),
        sa.Column('link_videos', sa.Text(), nullable=True),
        sa.Column('ferramenta_autoria', sa.String(40), nullable=True),
        sa.Column('idioma', sa.String(5), nullable=False),
        sa.Column('etapa_projeto', sa.String(10), nullable=False),
        sa.Column('rodada', sa.Integer(), nullable=False),
        sa.Column('fora_de_proposito', sa.Text(), nullable=True),
        sa.Column('observacoes', sa.Text(), nullable=True),
        sa.Column('rq_nome_arquivo', sa.String(255), nullable=True),
        sa.Column('situacao', sa.String(20), nullable=False),
        sa.Column('etapa_atual', sa.String(120), nullable=True),
        sa.Column('resultado_json', sa.Text(), nullable=True),
        sa.Column('nota_final', sa.Numeric(3, 1), nullable=True),
        sa.Column('data_criacao', sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column('data_inicio', sa.DateTime(timezone=True), nullable=True),
        sa.Column('data_fim', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "situacao IN ('aguardando', 'em_andamento', 'concluido', "
            "'parcial', 'falhou', 'cancelado')",
            name='ck_revisoes_qa_situacao'),
        sa.CheckConstraint(
            "etapa_projeto IN ('alfa', 'beta', 'final')",
            name='ck_revisoes_qa_etapa'),
    )
    op.create_index('ix_revisoes_qa_revisao_id', 'revisoes_qa',
                    ['revisao_id'], unique=True)
    op.create_index('ix_revisoes_qa_projeto_id', 'revisoes_qa', ['projeto_id'])
    op.create_index('ix_revisoes_qa_analista_id', 'revisoes_qa', ['analista_id'])
    op.create_index('ix_revisoes_qa_pmf', 'revisoes_qa', ['pmf'])
    op.create_index('ix_revisoes_qa_situacao', 'revisoes_qa', ['situacao'])

    op.create_table(
        'execucoes_qa',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('revisao_qa_id', sa.Integer(),
                  sa.ForeignKey('revisoes_qa.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('gerado_por_id', sa.Integer(),
                  sa.ForeignKey('usuarios.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('data_geracao', sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column('expira_em', sa.DateTime(timezone=True), nullable=False),
        sa.Column('iniciada_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('encerrada_em', sa.DateTime(timezone=True), nullable=True),
        sa.Column('motivo_encerramento', sa.String(40), nullable=True),
    )
    op.create_index('ix_execucoes_qa_revisao_qa_id', 'execucoes_qa',
                    ['revisao_qa_id'])

    op.create_table(
        'eventos_qa',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('revisao_qa_id', sa.Integer(),
                  sa.ForeignKey('revisoes_qa.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('data_evento', sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column('tipo', sa.String(20), nullable=False),
        sa.Column('etapa', sa.String(120), nullable=True),
        sa.Column('texto', sa.Text(), nullable=False),
    )
    op.create_index('ix_eventos_qa_revisao_qa_id', 'eventos_qa',
                    ['revisao_qa_id'])


def downgrade() -> None:
    op.drop_index('ix_eventos_qa_revisao_qa_id', table_name='eventos_qa')
    op.drop_table('eventos_qa')
    op.drop_index('ix_execucoes_qa_revisao_qa_id', table_name='execucoes_qa')
    op.drop_table('execucoes_qa')
    for nome in ('ix_revisoes_qa_situacao', 'ix_revisoes_qa_pmf',
                 'ix_revisoes_qa_analista_id', 'ix_revisoes_qa_projeto_id',
                 'ix_revisoes_qa_revisao_id'):
        op.drop_index(nome, table_name='revisoes_qa')
    op.drop_table('revisoes_qa')
