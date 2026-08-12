"""prompt_versao em revisoes_scorm (versionamento do system prompt)

Revision ID: b53507dd5827
Revises: c660e12d3a5c
Create Date: 2026-08-12 14:04:06.455011

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b53507dd5827'
down_revision: Union[str, Sequence[str], None] = 'c660e12d3a5c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Uma coluna nulavel, sem preenchimento retroativo.

    NULO = revisao anterior ao versionamento do prompt, e e a verdade sobre as 54
    primeiras: quando elas rodaram havia UM prompt e nenhum registro dele.
    Escrever 'v1' nelas afirmaria um dado que ninguem gravou — a mesma decisao do
    `escopo_json` (2026-08-02) e da coluna `erro` (2026-08-01).

    `String(10)` e nao Enum: versao de prompt e um rotulo que vai crescer (v3,
    v4...), e no SQLite mexer em enum recria a tabela inteira — 178 linhas de
    `logs_auditoria` ja ensinaram esse preco. A validacao de valor vive em
    `app.services.prompts.normalizar`, que RECUSA versao desconhecida em vez de
    cair no padrao em silencio.
    """
    with op.batch_alter_table("revisoes_scorm") as batch:
        batch.add_column(sa.Column("prompt_versao", sa.String(length=10),
                                   nullable=True))


def downgrade() -> None:
    """Reversivel: a coluna sai e nada mais depende dela."""
    with op.batch_alter_table("revisoes_scorm") as batch:
        batch.drop_column("prompt_versao")
