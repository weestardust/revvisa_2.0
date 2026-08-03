"""
database.py
===========

Configuracao central de acesso ao banco de dados via SQLAlchemy 2.0.

Responsabilidades deste modulo:
    1. Ler a URL de conexao a partir da variavel de ambiente DATABASE_URL
       (fallback para SQLite local, util em desenvolvimento e testes).
    2. Criar o `engine` (pool de conexoes) com ajustes especificos por dialeto.
    3. Expor a fabrica de sessoes `SessionLocal` (uma sessao por requisicao/tarefa).
    4. Expor a classe `Base`, da qual todos os modelos ORM herdam.
    5. Expor o gerador `get_db()`, usado futuramente como dependencia do FastAPI
       e tambem nas tarefas Celery (garante fechamento da sessao).

Exemplos de DATABASE_URL:
    PostgreSQL : postgresql+psycopg2://usuario:senha@localhost:5432/scorm_review
    SQLite     : sqlite:///./scorm_review.db
"""

import os
import sqlite3
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ---------------------------------------------------------------------------
# 1. URL de conexao
# ---------------------------------------------------------------------------
# Em producao, DATABASE_URL DEVE ser definida no ambiente (nunca hardcoded).
# O fallback SQLite existe apenas para facilitar o desenvolvimento local.
DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./scorm_review.db")

# ---------------------------------------------------------------------------
# 2. Engine (pool de conexoes)
# ---------------------------------------------------------------------------
# SQLite exige `check_same_thread=False` porque o FastAPI/Celery podem
# compartilhar a conexao entre threads distintas. PostgreSQL nao precisa disso.
_engine_kwargs: dict = {
    # `pool_pre_ping` valida a conexao antes de usa-la, evitando erros de
    # "connection closed" em conexoes ociosas (importante para workers Celery
    # de longa duracao processando SCORMs grandes).
    "pool_pre_ping": True,
}

if DATABASE_URL.startswith("sqlite"):
    _engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **_engine_kwargs)


# ---------------------------------------------------------------------------
# 2b. Integridade referencial no SQLite (BD-1 / achado A.2)
# ---------------------------------------------------------------------------
# O SQLite nasce com `PRAGMA foreign_keys` DESLIGADO, por conexao, por
# compatibilidade com bancos antigos. Consequencia: todas as FOREIGN KEY deste
# esquema — inclusive os `ondelete="RESTRICT"` que existem justamente para
# proteger a trilha de auditoria — eram DECORATIVAS em desenvolvimento. O banco
# aceitaria um apontamento apontando para uma revisao inexistente sem reclamar,
# e o defeito so apareceria em producao (Postgres), onde a FK vale de verdade.
#
# Por que ouvir a CLASSE `Engine` e nao so o `engine` deste modulo: os scripts
# de verificacao criam engines proprios (`sqlite://` em memoria) e, se ficassem
# de fora, testariam um banco com regra diferente da que o app usa — que e
# exatamente o tipo de divergencia que este item veio fechar.
#
# O `isinstance` e a checagem de dialeto: para Postgres/psycopg2 o listener nao
# faz nada (la a FK ja e aplicada), entao migrar de banco nao exige tocar aqui.
@event.listens_for(Engine, "connect")
def _ligar_foreign_keys_sqlite(dbapi_connection, connection_record) -> None:
    """Liga a verificacao de chave estrangeira em toda conexao SQLite."""
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    cursor = dbapi_connection.cursor()
    try:
        # PRAGMA sem efeito dentro de transacao — por isso e feito no evento
        # `connect`, antes de qualquer statement da aplicacao.
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


# ---------------------------------------------------------------------------
# 3. Fabrica de sessoes
# ---------------------------------------------------------------------------
# autocommit/autoflush desativados: o controle transacional e explicito,
# o que evita escritas parciais durante o pipeline de revisao.
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,  # objetos permanecem utilizaveis apos o commit
)


# ---------------------------------------------------------------------------
# 4. Base declarativa
# ---------------------------------------------------------------------------
class Base(DeclarativeBase):
    """Classe base de todos os modelos ORM (SQLAlchemy 2.0)."""
    pass


# ---------------------------------------------------------------------------
# 5. Dependencia de sessao (FastAPI / Celery)
# ---------------------------------------------------------------------------
def get_db() -> Generator[Session, None, None]:
    """
    Fornece uma sessao de banco por unidade de trabalho e garante o
    fechamento ao final, mesmo em caso de excecao.

    Uso futuro no FastAPI:
        def endpoint(db: Session = Depends(get_db)): ...

    Uso em tarefas Celery:
        db = next(get_db())  # ou `with contextlib.closing(...)`
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """
    Cria as tabelas de um banco NOVO e o marca como estando na ultima migracao.

    A marcacao (`alembic stamp head`) e a parte que importa. Sem ela, um banco
    criado por `create_all` nasceria sem registro de versao, e a primeira
    migracao futura tentaria criar de novo tabelas que ja existem — falhando de
    um jeito confuso, bem longe da causa.

    Em banco JA EXISTENTE isto nao substitui o Alembic: `create_all` sabe criar
    tabela que falta, nao sabe acrescentar coluna. Para evoluir esquema com
    dados dentro, o caminho e sempre:

        alembic upgrade head
    """
    # Import local para registrar os modelos no metadata antes do create_all.
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _marcar_migracao_atual()


def _marcar_migracao_atual() -> None:
    """
    Registra a revisao mais recente do Alembic, se ainda nao houver registro.

    Nao levanta excecao: um ambiente sem Alembic instalado (ou sem a pasta de
    migracoes) continua utilizavel para desenvolvimento. A consequencia — nao
    poder migrar depois — aparece no momento em que se tentar migrar, com a
    mensagem propria do Alembic.
    """
    import logging

    logger = logging.getLogger(__name__)
    try:
        from alembic import command
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext

        with engine.connect() as conexao:
            if MigrationContext.configure(conexao).get_current_revision():
                return  # banco ja versionado: nao mexer

        raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        ini = os.path.join(raiz, "alembic.ini")
        if not os.path.exists(ini):
            return
        cfg = Config(ini)
        cfg.set_main_option("script_location", os.path.join(raiz, "alembic"))
        command.stamp(cfg, "head")
        logger.info("Banco novo marcado na ultima migracao do Alembic.")
    except Exception:
        logger.warning(
            "Nao foi possivel marcar a versao de migracao. O banco funciona, "
            "mas `alembic upgrade` pode falhar depois.", exc_info=True,
        )
