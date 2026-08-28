"""revisao dupla: contabilidade das passadas de texto

Revision ID: 2f9513b8ad2c
Revises: b53507dd5827
Create Date: 2026-08-28 12:45:22.539174

Decisao do responsavel em 2026-08-28: a revisao de texto passa a ser DUPLA por
padrao — cada lote vai a IA duas vezes e os apontamentos sao unidos —, e quem
envia NAO escolhe.

Esta coluna nao muda comportamento nenhum: ela REGISTRA o que aconteceu, para
que o relatorio possa declarar quantas vezes o material foi olhado. Sem ela, a
cobertura teria de afirmar a constante "sempre duas passadas", e passaria a
mentir no dia em que alguem operasse com `IA_PASSADAS_TEXTO=1` — que e
exatamente a familia de defeito ("afirmar mais do que se sabe") que o
`escopo_json` fechou em 2026-08-02 para a pergunta vizinha.

NULA em toda revisao anterior, sem preenchimento retroativo: escrever
"1 passada" nas 55 primeiras seria verdade sobre o comportamento e mentira
sobre o registro. A mesma decisao do `prompt_versao` (b53507dd5827) e da
coluna `erro` (47fd63d265f9).

`Text` e nao `JSON`: o projeto guarda os documentos fechados de revisao
(`parecer_json`, `leitura_json`, `escopo_json`, `ignorados_json`) como texto,
lidos inteiros pela aplicacao. Manter o mesmo tipo evita que este campo seja o
unico com dialeto proprio entre SQLite e PostgreSQL.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2f9513b8ad2c'
down_revision: Union[str, Sequence[str], None] = 'b53507dd5827'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Acrescenta `revisoes_scorm.passadas_json` (nulavel)."""
    # `add_column` puro, sem `batch_alter_table`: acrescentar coluna nulavel e
    # a unica alteracao que o `ALTER TABLE` do SQLite aceita direto. Recriar a
    # tabela aqui seria pedir o problema do BD-1 (a FK ligada morre no meio da
    # recriacao) sem nenhum ganho.
    op.add_column(
        "revisoes_scorm",
        sa.Column("passadas_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    """Remove a coluna. Perde a contabilidade das passadas, nada mais."""
    op.drop_column("revisoes_scorm", "passadas_json")
