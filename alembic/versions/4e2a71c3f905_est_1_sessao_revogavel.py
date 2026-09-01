"""EST-1: sessao revogavel (usuarios.sessoes_revogadas_em)

Revision ID: 4e2a71c3f905
Revises: 3b9f0c15ae47
Create Date: 2026-09-01

Por que esta migracao existe
----------------------------
Ate 2026-09-01 a UNICA alavanca contra um token vazado era desativar a conta:
funciona (o `Usuario` e relido do banco a cada requisicao e `is_active` vira
403 na hora), e derruba a pessoa junto com o atacante. Trocar a senha nao
derrubava sessao nenhuma — o proprio `POST /auth/senha` declarava isso na
docstring desde 27/08. Numa conta comprometida, "troque a senha" e o primeiro
conselho que qualquer um da, e ate aqui ele nao tinha efeito sobre quem ja
estava dentro.

A coluna guarda um INSTANTE, nao uma lista de tokens. Lista de tokens exigiria
guardar identificador por token (`jti`) e um lugar para a lista viver —
estado novo, com prazo de limpeza proprio. O instante resolve o caso que
existe ("derrube TODAS as sessoes desta pessoa") com uma coluna nulavel e
nenhuma estrutura nova. O que ele NAO resolve esta declarado no modelo:
revogar UM token especifico continua sem existir.

Nulo = nunca revogado, e nulo nao e "revogado em 1970". Sem preenchimento
retroativo: inventar valor faria toda sessao aberta hoje morrer no deploy.

Reversibilidade: `downgrade` apaga a coluna. O efeito colateral e honesto e
esta dito aqui — voltar atras RESSUSCITA as sessoes revogadas que ainda
estejam dentro da validade do token (60 min). Quem reverter depois de uma
revogacao de emergencia precisa desativar a conta no lugar.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '4e2a71c3f905'
down_revision: Union[str, Sequence[str], None] = '3b9f0c15ae47'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # `batch_alter_table` pelo mesmo motivo das outras: o SQLite tem
    # `ALTER TABLE` limitado e o `render_as_batch` do `env.py` recria a
    # tabela. No PostgreSQL isto vira um `ALTER TABLE ... ADD COLUMN` direto.
    with op.batch_alter_table('usuarios') as batch:
        batch.add_column(
            sa.Column('sessoes_revogadas_em',
                      sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table('usuarios') as batch:
        batch.drop_column('sessoes_revogadas_em')
