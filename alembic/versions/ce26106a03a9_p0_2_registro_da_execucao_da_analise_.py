"""P0.2: registro da execucao da analise visual

Revision ID: ce26106a03a9
Revises: 2f9513b8ad2c
Create Date: 2026-08-28

P0.2 do release de 31/08. Ate 2026-08-28 o quadro de cobertura declarava "As
telas do curso, renderizadas em navegador" a partir do `escopo_json` — isto e,
da CAIXA MARCADA no envio. Navegador ausente, renderizacao vazia, todos os
lotes visuais perdidos: em todos esses casos a coluna "o que foi revisado"
afirmava que as telas haviam sido renderizadas e analisadas.

Esta coluna guarda o que SO o worker sabe em tempo de execucao e ninguem
consegue derivar depois (o material do cliente morre na retencao): aplicavel ao
formato, origem das telas, encontradas, renderizadas, enviadas, analisadas,
descartadas pelo teto, lotes perdidos — e, quando nao houve nenhuma tela, o
MOTIVO. Esse motivo so existia no log do worker, que quem clicou nao le.

E a segunda excecao a regra de "tudo derivado" do `cobertura.py`; a primeira foi
o `ignorados_json` (854aec10ba9d), e a justificativa e a mesma.

NULA em toda revisao anterior, sem preenchimento retroativo: escrever "zero
telas" nas antigas seria inventar um registro que nao existiu. Mesma decisao do
`prompt_versao` (b53507dd5827) e do `passadas_json` (2f9513b8ad2c).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ce26106a03a9'
down_revision: Union[str, Sequence[str], None] = '2f9513b8ad2c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Acrescenta `revisoes_scorm.visual_json` (nulavel)."""
    # `add_column` puro: acrescentar coluna nulavel e a unica alteracao que o
    # ALTER TABLE do SQLite aceita direto, e recriar a tabela aqui pediria o
    # problema do BD-1 (a FK ligada morre no meio da recriacao) sem ganho.
    op.add_column(
        "revisoes_scorm",
        sa.Column("visual_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    """Remove a coluna. Perde o registro da execucao visual, nada mais."""
    op.drop_column("revisoes_scorm", "visual_json")
