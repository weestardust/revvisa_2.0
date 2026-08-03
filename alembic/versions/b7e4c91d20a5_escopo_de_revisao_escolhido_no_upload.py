"""Escopo de revisao escolhido no upload

Revision ID: b7e4c91d20a5
Revises: 4961ce7f09c5
Create Date: 2026-08-02

Ate aqui, O QUE seria revisado era decisao de AMBIENTE: `IA_VISUAL_ATIVA` e
`IA_PARECER_ATIVO` no `.env`, lidas pelo worker no import. Consequencias:

  - valia para todo mundo e para toda revisao;
  - mudar exigia editar arquivo e REINICIAR o worker;
  - quem enviava o material nao tinha como pedir "so o texto desta vez", nem
    como pedir a analise de telas num caso especifico sem liga-la para todos.

Pedido do responsavel em 2026-08-02: *"podemos colocar opcoes do que o revisor
quer que o sistema revise?"*. Esta coluna guarda essa escolha, por revisao.

Por que UMA coluna JSON e nao tres booleanos
--------------------------------------------
Sao aspectos de UMA decisao ("o que revisar nesta revisao"), sempre lidos
juntos e nunca consultados isoladamente em WHERE. O mesmo criterio que fez
`parecer_json` e `resumo_aplicacao` serem coluna e nao tabela. E o proximo
aspecto (transcricao de video, Fase 4) entra sem migracao.

NULO = revisao anterior a esta coluna. Nao ha preenchimento retroativo: nulo
significa "nao registrado", que e a verdade para as 40 revisoes ja existentes —
elas rodaram com o que o ambiente mandava na epoca, e inventar um valor agora
faria o historico afirmar uma escolha que ninguem fez.
"""
from alembic import op
import sqlalchemy as sa

revision = "b7e4c91d20a5"
down_revision = "4961ce7f09c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "revisoes_scorm",
        sa.Column("escopo_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("revisoes_scorm", "escopo_json")
