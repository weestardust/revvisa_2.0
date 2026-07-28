"""
alembic/env.py
==============

Ambiente das migracoes de esquema (P0.2 do backlog).

Por que este arquivo existe
---------------------------
Ate aqui o esquema era criado por `init_db()`, que chama `create_all()`.
`create_all` sabe CRIAR tabela que nao existe; nao sabe ALTERAR tabela que ja
existe. Enquanto so acrescentamos tabelas novas isso passou desapercebido — mas
o RF-035 acrescenta COLUNAS (`apontamentos.ancora`, os campos de pacote
revisado em `revisoes_scorm`), e ai a unica saida sem Alembic seria apagar o
banco. Inviavel com dados de cliente.

Duas decisoes que fogem do template padrao:

1. A URL vem do AMBIENTE (`DATABASE_URL`), nao do `alembic.ini`. O `.ini`
   ficaria com credenciais de producao em texto dentro do repositorio.

2. `render_as_batch=True` no SQLite. O SQLite nao implementa `ALTER TABLE`
   completo — nao remove nem altera coluna. O modo "batch" do Alembic contorna
   isso recriando a tabela e copiando os dados. Sem ele, qualquer migracao mais
   complexa que um `ADD COLUMN` falha justamente em desenvolvimento, que e onde
   ela e escrita e testada.
"""

import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# A raiz do projeto no sys.path: o Alembic roda com o cwd na raiz, mas nao a
# acrescenta ao path sozinho, e precisamos importar `app.db.models`.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Importar `app` primeiro tem efeito colateral proposital: carrega o .env, e
# portanto DATABASE_URL, antes de qualquer leitura de ambiente abaixo.
import app  # noqa: F401,E402
from app.db import models  # noqa: F401,E402  (registra as tabelas no metadata)
from app.db.database import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Fonte de verdade do esquema: os modelos SQLAlchemy. E o que permite ao
# `alembic revision --autogenerate` comparar modelo com banco.
target_metadata = Base.metadata

_URL = os.getenv("DATABASE_URL", "sqlite:///./scorm_review.db")
# O escape de '%' e exigido pelo ConfigParser, que interpreta '%' como
# interpolacao — uma senha com '%' quebraria a conexao de forma obscura.
config.set_main_option("sqlalchemy.url", _URL.replace("%", "%%"))

_E_SQLITE = _URL.startswith("sqlite")


def run_migrations_offline() -> None:
    """Gera o SQL sem conectar — permite revisar antes de aplicar em producao."""
    context.configure(
        url=_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=_E_SQLITE,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Aplica as migracoes conectando no banco."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=_E_SQLITE,
            # Mudanca de tipo de coluna passa batida por padrao.
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
