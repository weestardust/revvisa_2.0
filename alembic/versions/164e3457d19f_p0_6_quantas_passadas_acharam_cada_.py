"""P0.6: quantas passadas acharam cada apontamento

Revision ID: 164e3457d19f
Revises: ce26106a03a9
Create Date: 2026-08-28

P0.6 do release de 31/08. A revisao de texto e dupla desde 2026-08-28, e a
uniao das passadas devolvia uma lista PLANA: um achado que so uma passada viu
chegava a triagem indistinguivel de um que as duas confirmaram — e podia ser
aceito em lote do mesmo jeito.

"Ganhar confianca equivalente" nao e metafora neste sistema: e a diferenca
entre ir e nao ir para o arquivo do cliente a partir de um clique so.

NULO significa "a pergunta nao se aplica": revisao de UMA passada (onde todo
achado vem de uma so, e chamar isso de divergencia nao diria nada) ou revisao
anterior a revisao dupla. Sem preenchimento retroativo, pela mesma razao do
`prompt_versao`, do `passadas_json` e do `visual_json`.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '164e3457d19f'
down_revision: Union[str, Sequence[str], None] = 'ce26106a03a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Acrescenta `apontamentos.passadas_que_acharam` (nulavel)."""
    op.add_column(
        "apontamentos",
        sa.Column("passadas_que_acharam", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    """Remove a coluna. Apontamentos perdem a marca de concordancia."""
    op.drop_column("apontamentos", "passadas_que_acharam")
