"""
scripts/testar_banco.py
=======================

Testa a integridade referencial e os indices do banco — custo zero, sem API,
sem worker, sem Redis e sem tocar o `scorm_review.db` real.

    python -m scripts.testar_banco

Por que este teste existe
-------------------------
Achado A.2 da auditoria tecnica: **as FOREIGN KEY eram decorativas**. O SQLite
nasce com `PRAGMA foreign_keys` DESLIGADO — por conexao, por compatibilidade
com bancos anteriores a 2009 — e ninguem o ligava. Consequencia pratica: o
esquema declarava `ondelete="RESTRICT"` para proteger a trilha de auditoria e
`ondelete="CASCADE"` para nao deixar orfao, e o banco de desenvolvimento
ignorava as duas coisas em silencio. Um apontamento apontando para uma revisao
que nao existe era aceito sem reclamacao.

Esse e o pior formato de defeito que este projeto ja encontrou tres vezes esta
semana: nada quebra, nada fica vermelho, e a diferenca so aparece em producao
(Postgres, onde a FK vale de verdade) ou numa consulta que devolve o numero
errado meses depois.

O que este teste trava
----------------------
1. `PRAGMA foreign_keys` devolve **1** numa conexao aberta pelo caminho da
   aplicacao (o `engine` de `app.db.database`) — e nao so numa conexao de
   teste montada a mao.
2. Inserir uma FK **orfa** e recusado pelo banco, com `IntegrityError`.
3. `RESTRICT` segura de verdade: apagar um usuario que tem revisao falha.
4. `CASCADE` limpa de verdade: apagar uma revisao leva os apontamentos junto,
   pelo BANCO — sem depender de a sessao ORM ter os filhos carregados.
5. O listener e **so do SQLite**: um dialeto diferente nao recebe o PRAGMA
   (senao migrar para Postgres quebraria na primeira conexao).
6. Os tres indices do BD-2 existem no metadata, com as colunas na ORDEM certa
   (indice composto com as colunas trocadas serve outra consulta).
7. O `alembic/env.py` continua desligando a FK durante a migracao — sem isso o
   `render_as_batch` (que RECRIA tabela) morre no meio de um upgrade real.

Sobre o item 7: ele existe porque o erro aconteceu de verdade ao implementar o
BD-1. A primeira versao desligava a FK com `exec_driver_sql` depois de
`connect()`; isso abre a transacao da SQLAlchemy ("autobegin"), o Alembic
encontra transacao ja aberta e deixa de ser quem comita. O resultado foi uma
MEIA-MIGRACAO: o DDL entrou (no SQLite ele nao e transacional) e o UPDATE de
`alembic_version` foi desfeito ao fechar a conexao — banco com o indice criado
e versao dizendo que a migracao nao rodou. O proximo `upgrade` falharia com
"index already exists", muito longe da causa.
"""

import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# O engine de `app.db.database` nasce no import, a partir de DATABASE_URL. Aqui
# ele e apontado para um arquivo descartavel ANTES do import: o teste precisa do
# engine construido pelo caminho da aplicacao, nao do banco de producao — abrir
# o `scorm_review.db` real so para ler um PRAGMA seria risco sem ganho, e na CI
# criaria um arquivo de banco vazio na raiz do repositorio.
_BANCO_DESCARTAVEL = os.path.join(tempfile.mkdtemp(prefix="testar_banco_"), "app.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _BANCO_DESCARTAVEL.replace("\\", "/")

from sqlalchemy import create_engine, event, inspect, text  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.database import Base, engine as engine_do_app  # noqa: E402
from app.db.models import (  # noqa: E402
    Apontamento,
    CategoriaApontamento,
    Cliente,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusRevisao,
    Usuario,
    UsuarioProjeto,
)

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            print(f"          {detalhe}")
    return condicao


def montar_banco():
    """
    Banco em memoria com o esquema real e um cenario minimo.

    Usa `create_engine` como qualquer outro script de verificacao do projeto:
    e justamente isso que o teste precisa provar — que o listener e da CLASSE
    `Engine` e vale para todo engine SQLite do processo, e nao so para o
    objeto criado em `app/db/database.py`. Um listener preso ao engine do
    modulo deixaria os testes rodando com regra diferente da do app.
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    usuario = Usuario(
        email="admin@revvo.com.br", senha_hash="x",
        role=RoleUsuario.ADMIN_GLOBAL, is_active=True,
    )
    db.add(usuario)
    cliente = Cliente(nome="Cliente Teste")
    db.add(cliente)
    db.flush()
    projeto = ProjetoCurso(nome="Projeto Teste", cliente_id=cliente.id)
    db.add(projeto)
    db.flush()
    revisao = RevisaoSCORM(
        usuario_id=usuario.id, projeto_id=projeto.id,
        nome_arquivo_original="curso.zip", caminho_arquivo_temp="/tmp/x.zip",
        status=StatusRevisao.CONCLUIDO,
    )
    db.add(revisao)
    db.commit()
    return engine, db, usuario, projeto, revisao


def novo_apontamento(revisao_id: int, grupo: str = "g1") -> Apontamento:
    return Apontamento(
        revisao_id=revisao_id,
        arquivo="conteudo/aula1.html",
        trecho_original="texto errado",
        sugestao="texto certo",
        justificativa="porque sim",
        categoria=CategoriaApontamento.ORTOGRAFIA,
        severidade=SeveridadeApontamento.BAIXA,
        objetivo=True,
        grupo_ocorrencia=grupo,
    )


def main() -> int:
    print("=" * 70)
    print("INTEGRIDADE REFERENCIAL E INDICES DO BANCO (BD-1 / BD-2)")
    print("=" * 70)

    engine, db, usuario, projeto, revisao = montar_banco()

    # --- 1. O pragma esta ligado ------------------------------------------
    print("\n1. `PRAGMA foreign_keys` vale 1 na conexao do app")

    with engine_do_app.connect() as conexao:
        ligado = conexao.execute(text("PRAGMA foreign_keys")).scalar()
    checar(
        ligado == 1,
        "conexao do `engine` de app.db.database devolve foreign_keys=1",
        f"devolveu {ligado!r} — as FKs do esquema seriam decorativas",
    )

    with engine.connect() as conexao:
        ligado_teste = conexao.execute(text("PRAGMA foreign_keys")).scalar()
    checar(
        ligado_teste == 1,
        "engine criado por um script de verificacao TAMBEM devolve 1 "
        "(teste e app com a mesma regra)",
        f"devolveu {ligado_teste!r}",
    )

    # O pragma e POR CONEXAO: uma segunda conexao do mesmo pool tem de nascer
    # ligada tambem, senao metade das requisicoes rodaria sem verificacao.
    with engine_do_app.connect() as c1, engine_do_app.connect() as c2:
        dois = (
            c1.execute(text("PRAGMA foreign_keys")).scalar(),
            c2.execute(text("PRAGMA foreign_keys")).scalar(),
        )
    checar(dois == (1, 1),
           "duas conexoes simultaneas nascem as duas com o pragma ligado",
           f"devolveu {dois!r}")

    # --- 2. FK orfa e recusada --------------------------------------------
    print("\n2. Inserir uma FK orfa e RECUSADO pelo banco")

    inexistente = 999_999
    db.add(novo_apontamento(inexistente))
    recusou = False
    try:
        db.commit()
    except IntegrityError as erro:
        recusou = "FOREIGN KEY" in str(erro).upper()
    finally:
        db.rollback()
    checar(recusou,
           "apontamento apontando para revisao inexistente -> IntegrityError")

    db.add(UsuarioProjeto(usuario_id=inexistente, projeto_id=projeto.id))
    recusou_vinculo = False
    try:
        db.commit()
    except IntegrityError:
        recusou_vinculo = True
    finally:
        db.rollback()
    checar(recusou_vinculo,
           "vinculo para usuario inexistente -> IntegrityError")

    db.add(ProjetoCurso(nome="Projeto Orfao", cliente_id=inexistente))
    recusou_projeto = False
    try:
        db.commit()
    except IntegrityError:
        recusou_projeto = True
    finally:
        db.rollback()
    checar(recusou_projeto,
           "projeto de cliente inexistente -> IntegrityError")

    # O caminho feliz nao pode ter sido quebrado junto: uma FK valida entra.
    db.add(novo_apontamento(revisao.id))
    entrou = True
    try:
        db.commit()
    except IntegrityError:
        entrou = False
        db.rollback()
    checar(entrou,
           "apontamento com revisao VALIDA continua entrando "
           "(o pragma nao pode recusar o caminho normal)")

    # --- 3. RESTRICT segura de verdade ------------------------------------
    print("\n3. `ondelete=RESTRICT` deixa de ser decorativo")

    # `revisoes_scorm.usuario_id` e RESTRICT justamente para que a trilha de
    # quem enviou o que nao suma com o usuario. Sem o pragma, o SQLite apagava
    # o usuario e deixava a revisao apontando para o vazio.
    segurou = False
    try:
        db.execute(text("DELETE FROM usuarios WHERE id = :i"), {"i": usuario.id})
        db.commit()
    except IntegrityError:
        segurou = True
    finally:
        db.rollback()
    checar(segurou,
           "apagar usuario que tem revisao e RECUSADO (a trilha de auditoria "
           "nao pode virar orfa)")

    # --- 4. CASCADE limpa de verdade --------------------------------------
    print("\n4. `ondelete=CASCADE` e executado pelo BANCO")

    db.add(novo_apontamento(revisao.id, grupo="g2"))
    db.commit()
    # O id fica numa variavel: depois do DELETE, ler `revisao.id` faria a
    # sessao tentar recarregar uma linha que nao existe mais.
    revisao_id = revisao.id
    antes = db.execute(
        text("SELECT COUNT(*) FROM apontamentos WHERE revisao_id = :r"),
        {"r": revisao_id},
    ).scalar()

    # DELETE em SQL cru de proposito: `db.delete(revisao)` faria o SQLAlchemy
    # apagar os filhos em Python (o relacionamento tem cascade no ORM) e
    # provaria o ORM, nao o banco. O que o BD-1 mudou foi o banco.
    db.execute(text("DELETE FROM revisoes_scorm WHERE id = :i"), {"i": revisao_id})
    db.commit()
    depois = db.execute(
        text("SELECT COUNT(*) FROM apontamentos WHERE revisao_id = :r"),
        {"r": revisao_id},
    ).scalar()
    checar(antes > 0 and depois == 0,
           "apagar revisao leva os apontamentos junto pelo banco",
           f"antes={antes} depois={depois}")

    db.close()

    # --- 5. So SQLite recebe o pragma -------------------------------------
    print("\n5. O listener e so do SQLite (nao quebra outro dialeto)")

    from app.db.database import _ligar_foreign_keys_sqlite

    class ConexaoFalsa:
        """Dubla um driver que NAO e o sqlite3 (psycopg2, por exemplo)."""

        def __init__(self) -> None:
            self.chamou_cursor = False

        def cursor(self):  # pragma: no cover — nao deve ser chamado
            self.chamou_cursor = True
            raise AssertionError("PRAGMA emitido para dialeto nao-SQLite")

    falsa = ConexaoFalsa()
    _ligar_foreign_keys_sqlite(falsa, None)
    checar(not falsa.chamou_cursor,
           "conexao que nao e sqlite3.Connection nao recebe PRAGMA nenhum "
           "(migrar para Postgres nao exige tocar neste arquivo)")

    bruta = engine_do_app.raw_connection()
    try:
        e_sqlite3 = isinstance(bruta.driver_connection, sqlite3.Connection)
    finally:
        bruta.close()
    checar(e_sqlite3,
           "o engine do app usa o driver sqlite3 padrao — que e exatamente o "
           "que o `isinstance` do listener reconhece")

    checar(event.contains(Engine, "connect", _ligar_foreign_keys_sqlite),
           "o listener esta registrado na CLASSE Engine, nao num engine so "
           "(engine novo criado em runtime tambem nasce protegido)")

    # --- 6. Indices do BD-2 -----------------------------------------------
    print("\n6. Indices do BD-2 declarados nos modelos")

    esperados = {
        "ix_revisoes_usuario_status": ("revisoes_scorm", ["usuario_id", "status"]),
        "ix_apontamentos_revisao_status": ("apontamentos", ["revisao_id", "status"]),
        "ix_usuarios_projetos_projeto_id": ("usuarios_projetos", ["projeto_id"]),
    }
    por_nome = {
        indice.name: indice
        for tabela in Base.metadata.tables.values()
        for indice in tabela.indexes
    }
    for nome, (tabela, colunas) in esperados.items():
        indice = por_nome.get(nome)
        if not checar(indice is not None, f"{nome} existe no metadata"):
            continue
        checar(indice.table.name == tabela,
               f"{nome} esta na tabela {tabela}", str(indice.table.name))
        # A ORDEM importa: (usuario_id, status) serve "revisoes deste usuario
        # com este status"; (status, usuario_id) serviria outra pergunta e
        # deixaria a consulta do teto de simultaneas sem indice util.
        reais = [c.name for c in indice.columns]
        checar(reais == colunas,
               f"{nome} tem as colunas na ordem {colunas}", str(reais))
        checar(not indice.unique,
               f"{nome} NAO e unico (vinculo/apontamento repetem valores)")

    # O indice tem de existir tambem no banco que a migracao produz — declarar
    # so no modelo deixaria o banco real sem ele, e ninguem perceberia.
    nomes_no_banco = {
        i["name"] for tabela in esperados.values()
        for i in inspect(engine).get_indexes(tabela[0])
    }
    for nome in esperados:
        checar(nome in nomes_no_banco,
               f"{nome} foi criado no banco a partir do metadata")

    # --- 7. A migracao continua possivel ----------------------------------
    print("\n7. `alembic/env.py` desliga a FK durante a migracao")

    fonte_env = open(os.path.join(_RAIZ, "alembic", "env.py"),
                     encoding="utf-8").read()
    checar('PRAGMA foreign_keys=OFF' in fonte_env,
           "env.py desliga a FK para o `render_as_batch` poder RECRIAR tabela")
    checar('listens_for(connectable, "connect")' in fonte_env,
           "e faz isso no evento `connect` — fazer por `exec_driver_sql` "
           "depois de connect() abre a transacao e o Alembic deixa de comitar "
           "o `alembic_version` (meia-migracao)")
    checar("exec_driver_sql(\"PRAGMA foreign_keys=OFF\")" not in fonte_env,
           "e o jeito que produziu a meia-migracao nao voltou")

    # A pasta temporaria do engine descartavel nao precisa sobreviver ao teste.
    engine_do_app.dispose()
    import shutil

    shutil.rmtree(os.path.dirname(_BANCO_DESCARTAVEL), ignore_errors=True)

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
