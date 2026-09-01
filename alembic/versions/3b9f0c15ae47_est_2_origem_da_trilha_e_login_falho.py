"""EST-2: origem na trilha de auditoria, e login falho registrado

Revision ID: 3b9f0c15ae47
Revises: 7c4e1b98d5a2
Create Date: 2026-09-01

Duas coisas, numa migracao so, e a uniao e deliberada: alterar
`AcaoAuditoria` vira um CHECK constraint e, no SQLite, **recria**
`logs_auditoria`. Recriar a tabela da trilha duas vezes e dobrar o risco por
nada — a mesma decisao do lote unico do P1.6 (77b8955661a3).

O que entra
-----------
1. **Colunas `origem_ip` e `requisicao_id`** (nulaveis). A trilha respondia
   quem, o que, onde e quando — e nao respondia DE ONDE. Num sistema exposto
   na internet cujo controle compensatorio declarado e *deteccao*, isso torna
   incidente irreconstruivel: sem IP nao ha como responder "de onde veio", e
   um token forjado com `SECRET_KEY` vazado produz um acesso indistinguivel do
   legitimo. O `requisicao_id` e o mesmo `req=` do log estruturado, para cruzar
   a trilha com as linhas de log daquela chamada sem depender de timestamp.

2. **`login.falha` no enum.** Ate 2026-09-01 o login que falhava nao deixava
   rastro nenhum: `auth.py` levantava 401 e saia, sem auditoria e sem log. A
   assimetria denunciava que a decisao nunca fora tomada — troca de senha com
   senha errada JA era auditada desde 27/08. Forca bruta e uso de credencial
   vazada passavam sem registro; o contador do rate limit vive no Redis com
   TTL de 5 minutos e nao e evidencia.

3. **`sessao.revogar` no enum, sem uso ainda.** E o vocabulario do EST-1
   (revogacao de sessao), que NAO foi implementado. Entra agora pelo motivo do
   paragrafo de abertura: valor de enum sem uso nao produz comportamento
   nenhum, e a proxima recriacao da tabela sai de graca.

Sem preenchimento retroativo
----------------------------
Os 201 eventos anteriores ficam com `origem_ip` e `requisicao_id` NULOS, e
nulo significa "nao registrado" — que e a verdade. Inventar valor faria a
trilha afirmar origem que ninguem observou. Mesma decisao do `prompt_versao`,
do `visual_json` e do `escopos_json`.

ATENCAO OPERACIONAL, e ela decide se a coluna serve para alguma coisa: atras
de proxy sem `--proxy-headers`, o valor gravado e o IP do PROXY. O campo passa
a ser verdadeiro sobre a rede e inutil sobre o usuario — e o mesmo defeito ja
esta ativo hoje no rate limit do login, que colapsa num balde unico para o
mundo inteiro. Ver o item 1 da secao 5 do PEDIDO-DE-INFRAESTRUTURA.

ATENCAO — esta migracao NAO foi aplicada em nenhum banco. Foi criada e testada
em SQLite descartavel (upgrade/downgrade/upgrade) e contra PostgreSQL 16 real;
aplicar em banco real e ato da operacao, com backup antes, pelo procedimento
da secao 5b do PEDIDO-DE-INFRAESTRUTURA.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3b9f0c15ae47'
down_revision: Union[str, Sequence[str], None] = '7c4e1b98d5a2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_ANTES = (
    "login", "upload", "apontamento.triagem", "apontamento.editar",
    "relatorio.exportar", "revisao.cancelar", "revisao.reprocessar",
    "pacote.gerar", "pacote.baixar",
    "cliente.criar", "cliente.editar", "projeto.criar", "projeto.editar",
    "usuario.criar", "usuario.editar", "usuario.vincular",
    "regra.criar", "regra.editar", "regra.excluir",
    "criterio.criar", "criterio.editar", "candidata.decidir",
    "guia.enviar", "config_ia.editar",
)
_DEPOIS = _ANTES + ("login.falha", "sessao.revogar")

_INDICES = (
    ("ix_logs_auditoria_usuario_id", "usuario_id"),
    ("ix_logs_auditoria_acao", "acao"),
    ("ix_logs_auditoria_recurso", "recurso"),
    ("ix_logs_auditoria_data_evento", "data_evento"),
)


def _tabela(valores: tuple[str, ...], com_colunas_novas: bool) -> sa.Table:
    """
    A tabela como o SQLite precisa ve-la para recriar (`copy_from`).

    `com_colunas_novas` existe porque a recriacao acontece DEPOIS do
    `add_column` no upgrade e ANTES do `drop_column` no downgrade: nos dois
    momentos as colunas novas ja/ainda existem, e omiti-las faria o
    `copy_from` perder os dados delas em silencio.
    """
    meta = sa.MetaData()
    colunas = [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("usuario_id", sa.Integer,
                  sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("usuario_email", sa.String(255), nullable=False),
        sa.Column("acao", sa.Enum(*valores, name="acao_auditoria",
                                  create_constraint=True, native_enum=False),
                  nullable=False),
        sa.Column("recurso", sa.String(128), nullable=False),
        sa.Column("detalhe", sa.Text, nullable=True),
        sa.Column("data_evento", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    ]
    if com_colunas_novas:
        colunas.append(sa.Column("origem_ip", sa.String(45), nullable=True))
        colunas.append(sa.Column("requisicao_id", sa.String(32), nullable=True))
    return sa.Table("logs_auditoria", meta, *colunas)


def _trocar_enum(de: tuple[str, ...], para: tuple[str, ...]) -> None:
    # Mesma tecnica das migracoes anteriores deste enum. Fora do SQLite,
    # recriar a tabela e desnecessario e PERIGOSO: no Postgres, derruba-la
    # esbarra nas FKs dependentes (`DependentObjectsStillExist`, visto ao vivo
    # no primeiro `upgrade head` contra um Postgres virgem). La, mudar o
    # conjunto aceito e trocar o CHECK por DDL direto — com
    # `native_enum=False` o CHECK carrega o NOME do enum, entao o alvo e
    # conhecido e estavel.
    if op.get_bind().dialect.name != "sqlite":
        op.drop_constraint("acao_auditoria", "logs_auditoria", type_="check")
        op.create_check_constraint(
            "acao_auditoria", "logs_auditoria", sa.column("acao").in_(para))
        return
    with op.batch_alter_table("logs_auditoria", schema=None,
                              copy_from=_tabela(de, True),
                              recreate="always") as batch:
        batch.alter_column(
            "acao",
            existing_type=sa.Enum(*de, name="acao_auditoria",
                                  create_constraint=True, native_enum=False),
            type_=sa.Enum(*para, name="acao_auditoria",
                          create_constraint=True, native_enum=False),
            existing_nullable=False,
        )
    for nome, coluna in _INDICES:
        op.create_index(nome, "logs_auditoria", [coluna])


def upgrade() -> None:
    """Colunas de origem, e os dois valores novos de acao."""
    # As colunas ANTES da troca de enum: no SQLite a troca recria a tabela
    # copiando de `_tabela(..., True)`, e essa descricao ja as inclui.
    op.add_column("logs_auditoria",
                  sa.Column("origem_ip", sa.String(45), nullable=True))
    op.add_column("logs_auditoria",
                  sa.Column("requisicao_id", sa.String(32), nullable=True))
    _trocar_enum(_ANTES, _DEPOIS)


def downgrade() -> None:
    """
    Volta o enum e remove as colunas.

    Ordem inversa do upgrade, e ela importa: a troca de enum recria a tabela
    com as colunas ainda presentes, e so depois elas caem. Inverter isso faria
    o `copy_from` descrever uma tabela que nao existe mais.

    Linha com `acao` nos valores novos passaria a violar o CHECK. Nao ha
    conversao automatica de proposito: apagar registro de auditoria numa
    migracao seria destruir a trilha para caber no esquema. Se o downgrade
    falhar por isso, a decisao e de quem opera.
    """
    _trocar_enum(_DEPOIS, _ANTES)
    op.drop_column("logs_auditoria", "requisicao_id")
    op.drop_column("logs_auditoria", "origem_ip")
