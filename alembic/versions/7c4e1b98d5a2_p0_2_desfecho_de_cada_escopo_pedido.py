"""P0.2: desfecho de cada escopo pedido (texto, telas, parecer)

Revision ID: 7c4e1b98d5a2
Revises: a71f4d2c9e83
Create Date: 2026-09-01

Rodada de estabilizacao de 31/08. A auditoria daquele dia encontrou duas
formas do mesmo defeito, e as duas terminavam com a revisao dizendo
"Concluido" para quem pediu tres coisas e recebeu duas:

- a analise VISUAL podia falhar por inteiro — `_montar_telas` levantando,
  navegador ausente na maquina, renderizacao devolvendo zero tela — e o
  worker seguia. A falha ficava em `visual_json`, mas o STATUS nao a
  refletia, e `Concluido` e o que o revisor le;
- o PARECER podia falhar e nao deixava registro NENHUM. `parecer_json`
  continuava nulo, que e exatamente o mesmo valor de "nao foi pedido": a
  etapa desaparecia da tela, sem erro e sem explicacao.

Por que uma coluna nova, e nao os campos existentes
---------------------------------------------------
`visual_json` (ce26106a03a9) cobre so as telas e guarda o DETALHE da execucao
— quantas telas, quantos lotes, o teto. `passadas_json` (2f9513b8ad2c) cobre
so o texto. O parecer nao tinha onde deixar registro, e enfiar o desfecho
dentro de `parecer_json` colidiria com o documento que a tela renderiza a
partir dele.

Esta coluna guarda o DESFECHO por escopo, que e a informacao que o status
global precisa consultar para nao comunicar sucesso total quando um escopo
pedido falhou. As duas convivem de proposito: uma diz "o que aconteceu na
analise visual", a outra diz "a analise visual entregou?".

O vocabulario (seis estados: nao_pedido, nao_aplicavel, concluido, parcial,
falhou, cancelado) mora em `app/services/escopos.py`, com o motivo de serem
seis e nao dois.

NULA em toda revisao anterior, sem preenchimento retroativo: inventar
desfecho para etapa que ninguem observou seria o mesmo defeito em outra
direcao. Mesma decisao do `prompt_versao` (b53507dd5827), do `passadas_json`
e do `visual_json`.

ATENCAO — esta migracao NAO foi aplicada em nenhum banco. Ela foi criada e
testada em SQLite descartavel (upgrade/downgrade/upgrade); aplicar em banco
real e ato da operacao, com backup antes, pelo procedimento da §5b do
PEDIDO-DE-INFRAESTRUTURA.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7c4e1b98d5a2'
down_revision: Union[str, Sequence[str], None] = 'a71f4d2c9e83'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Acrescenta `revisoes_scorm.escopos_json` (nulavel)."""
    # `add_column` puro, pela mesma razao da ce26106a03a9: acrescentar coluna
    # nulavel e a unica alteracao que o ALTER TABLE do SQLite aceita direto, e
    # recriar a tabela aqui pediria o problema do BD-1 (a FK ligada morre no
    # meio da recriacao) sem ganho nenhum.
    op.add_column(
        "revisoes_scorm",
        sa.Column("escopos_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    """Remove a coluna. Perde o desfecho por escopo, nada mais."""
    op.drop_column("revisoes_scorm", "escopos_json")
