"""P0.5: lease de execucao da revisao

Revision ID: a71f4d2c9e83
Revises: 164e3457d19f
Create Date: 2026-08-28

P0.5 do release de 31/08. A unica guarda contra processamento concorrente da
mesma revisao era `if revisao.status in (Concluido, Concluido Parcial)` — uma
LEITURA de status. Duas entregas concorrentes da mesma tarefa leem o mesmo
valor nao-terminal, as duas seguem, e as duas chamam IA sobre a mesma revisao
trabalhando na MESMA pasta `extract_<id>`.

As duas colunas formam um LEASE, nao um cadeado: `processamento_token` diz
quem detem a execucao e `processamento_expira_em` diz ate quando. Cadeado sem
prazo trocaria "custo dobrado" por "revisao presa para sempre", que e pior.

NULO nas duas = ninguem executando. E o estado de toda revisao anterior a esta
migracao, de toda revisao ainda na fila e de toda revisao ja terminada — sem
preenchimento retroativo, porque nenhuma delas esta sendo executada agora e
afirmar o contrario prenderia revisao viva no banco de quem migrar.

Rollback: `downgrade` remove as duas colunas e o sistema volta a guarda por
leitura de status — ou seja, volta a aceitar execucao concorrente. Nao ha
perda de dado (as colunas so guardam estado de execucao em voo), mas com uma
revisao EM ANDAMENTO no momento do downgrade a execucao dela perde o lease e
uma reentrega passaria a concorrer. Reverter com a fila parada.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a71f4d2c9e83'
down_revision: Union[str, Sequence[str], None] = '164e3457d19f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Acrescenta o par do lease em `revisoes_scorm` (ambas nulaveis)."""
    op.add_column(
        "revisoes_scorm",
        sa.Column("processamento_token", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "revisoes_scorm",
        sa.Column(
            "processamento_expira_em",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Remove o lease. A execucao volta a ser guardada so por leitura."""
    op.drop_column("revisoes_scorm", "processamento_expira_em")
    op.drop_column("revisoes_scorm", "processamento_token")
