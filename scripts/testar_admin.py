"""
scripts/testar_admin.py
=======================

Testa o cadastro administrativo (P1.6 / RF-002) — custo zero, sem IA.

    python -m scripts.testar_admin

Fatia 1: clientes e projetos.

O que este teste protege
------------------------
O cadastro parece a parte inofensiva do sistema, e nao e. Tres coisas aqui
falham em silencio:

1. **Desativar nao desativa.** Ate esta fatia, `validar_acesso_projeto`
   conferia so `projeto.is_active`. Desativar um CLIENTE nao impedia nada: os
   projetos dele seguiam recebendo upload e gastando IA, e o Admin acreditava
   ter encerrado o cliente. O grupo 5 existe por causa disso.
2. **Nome duplicado virando erro 500.** O banco tem UNIQUE em `clientes.nome`
   e em `(cliente_id, nome)` do projeto. Sem tratamento, o Admin recebe "erro
   interno" e nao descobre que o problema era so o nome repetido.
3. **Trilha de auditoria incompleta.** As acoes do cadastro sao valores NOVOS
   do enum `AcaoAuditoria`, que no banco e um CHECK constraint. Se a migracao
   nao tiver alterado o CHECK, gravar a auditoria falha — e, por desenho, a
   auditoria NAO derruba a operacao: o cadastro funcionaria e a trilha ficaria
   vazia, sem ninguem perceber. O grupo 6 verifica que os registros chegam.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.api.dependencies import get_current_active_user  # noqa: E402
from app.db.database import Base, get_db  # noqa: E402
from app.db.models import (  # noqa: E402
    AcaoAuditoria,
    Cliente,
    LogAuditoria,
    ProjetoCurso,
    RoleUsuario,
    Usuario,
    UsuarioProjeto,
)
from app.main import app  # noqa: E402
from app.services.permissoes import validar_acesso_projeto  # noqa: E402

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


def secao(titulo: str) -> None:
    print(f"\n--- {titulo} " + "-" * max(0, 62 - len(titulo)))


def montar():
    """Banco em memoria + TestClient com admin autenticado."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    admin = Usuario(email="admin@revvo.com.br", senha_hash="x",
                    role=RoleUsuario.ADMIN_GLOBAL, is_active=True)
    comum = Usuario(email="di@revvo.com.br", senha_hash="x",
                    role=RoleUsuario.DI, is_active=True)
    db.add_all([admin, comum])
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: admin
    return db, TestClient(app), admin, comum


def como(usuario) -> None:
    app.dependency_overrides[get_current_active_user] = lambda: usuario


# ---------------------------------------------------------------------------
def teste_clientes(db, cli) -> None:
    secao("1. Clientes: criar, normalizar, recusar duplicado")

    r = cli.post("/api/v1/admin/clientes", json={"nome": "  Caixa   Seguradora "})
    checar(r.status_code == 201, "cliente criado com 201", r.text[:120])
    criado = r.json()
    checar(criado["nome"] == "Caixa Seguradora",
           "espacos sobrando sao normalizados (' Caixa   X ' -> 'Caixa X')",
           criado["nome"])
    checar(criado["is_active"] is True, "cliente nasce ativo")
    checar(criado["projetos"] == 0, "cliente novo comeca sem projetos")

    r = cli.post("/api/v1/admin/clientes", json={"nome": "Caixa Seguradora"})
    checar(r.status_code == 409,
           "nome repetido devolve 409 (nao 500 por violacao de UNIQUE)",
           f"veio {r.status_code}")
    checar("Ja existe" in r.json()["detail"],
           "a mensagem do 409 explica o que houve", r.text[:120])

    r = cli.post("/api/v1/admin/clientes", json={"nome": " x "})
    checar(r.status_code == 422, "nome curto demais e recusado com 422",
           f"veio {r.status_code}")

    return criado["id"]


def teste_projetos(db, cli, cliente_id: int) -> int:
    secao("2. Projetos: por cliente, com nome unico dentro do cliente")

    r = cli.post("/api/v1/admin/projetos",
                 json={"cliente_id": cliente_id, "nome": "Onboarding 2026"})
    checar(r.status_code == 201, "projeto criado com 201", r.text[:120])
    projeto = r.json()
    checar(projeto["cliente_nome"] == "Caixa Seguradora",
           "a resposta ja traz o nome do cliente (a tela nao precisa cruzar)")
    checar(projeto["revisoes"] == 0, "projeto novo comeca sem revisoes")

    r = cli.post("/api/v1/admin/projetos",
                 json={"cliente_id": cliente_id, "nome": "Onboarding 2026"})
    checar(r.status_code == 409, "nome repetido NO MESMO cliente e recusado")

    outro = cli.post("/api/v1/admin/clientes", json={"nome": "Outro Cliente"}).json()
    r = cli.post("/api/v1/admin/projetos",
                 json={"cliente_id": outro["id"], "nome": "Onboarding 2026"})
    checar(r.status_code == 201,
           "o MESMO nome em outro cliente e permitido (unicidade e por cliente)")

    r = cli.post("/api/v1/admin/projetos",
                 json={"cliente_id": 9999, "nome": "Fantasma"})
    checar(r.status_code == 404, "projeto em cliente inexistente devolve 404")

    return projeto["id"]


def teste_edicao(db, cli, cliente_id: int, projeto_id: int) -> None:
    secao("3. Edicao: renomear, ativar/desativar, e nao poluir a auditoria")

    antes = db.query(LogAuditoria).count()
    r = cli.patch(f"/api/v1/admin/clientes/{cliente_id}", json={})
    checar(r.status_code == 200, "PATCH vazio nao quebra")
    checar(db.query(LogAuditoria).count() == antes,
           "requisicao sem mudanca real NAO vira registro de auditoria")

    r = cli.patch(f"/api/v1/admin/clientes/{cliente_id}",
                  json={"nome": "Caixa Seguradora S.A."})
    checar(r.json()["nome"] == "Caixa Seguradora S.A.", "renomear funciona")

    r = cli.patch(f"/api/v1/admin/projetos/{projeto_id}", json={"is_active": False})
    checar(r.json()["is_active"] is False, "projeto pode ser desativado")
    r = cli.patch(f"/api/v1/admin/projetos/{projeto_id}", json={"is_active": True})
    checar(r.json()["is_active"] is True, "e reativado")

    r = cli.patch("/api/v1/admin/clientes/9999", json={"nome": "Nada"})
    checar(r.status_code == 404, "editar cliente inexistente devolve 404")

    lista = cli.get("/api/v1/admin/clientes").json()
    checar(len(lista) == 2, "a lista traz todos os clientes", str(len(lista)))
    caixa = next(c for c in lista if c["id"] == cliente_id)
    checar(caixa["projetos"] == 1 and caixa["projetos_ativos"] == 1,
           "a lista conta projetos totais e ativos")


def teste_desativar_cliente(db, cli, admin, cliente_id: int, projeto_id: int) -> None:
    secao("5. Desativar cliente TIRA os projetos dele de circulacao")

    # Antes da fatia 1, este caminho passava: o projeto seguia acessivel.
    projeto = validar_acesso_projeto(db, admin, projeto_id)
    checar(projeto.id == projeto_id, "com cliente ativo, o projeto e acessivel")

    cli.patch(f"/api/v1/admin/clientes/{cliente_id}", json={"is_active": False})
    db.expire_all()
    try:
        validar_acesso_projeto(db, admin, projeto_id)
        checar(False,
               "com o CLIENTE desativado, o projeto deveria ficar inacessivel")
    except HTTPException as e:
        checar(e.status_code == 404,
               "com o cliente desativado, o projeto some (404) mesmo estando ativo")

    r = cli.post("/api/v1/admin/projetos",
                 json={"cliente_id": cliente_id, "nome": "Projeto Novo"})
    checar(r.status_code == 409,
           "criar projeto em cliente desativado e recusado, com o motivo")
    checar("Reative" in r.json()["detail"],
           "a mensagem diz o que fazer", r.text[:140])

    cli.patch(f"/api/v1/admin/clientes/{cliente_id}", json={"is_active": True})
    db.expire_all()
    checar(validar_acesso_projeto(db, admin, projeto_id).id == projeto_id,
           "reativar o cliente devolve o acesso ao projeto")


def teste_auditoria(db) -> None:
    secao("6. Trilha de auditoria do cadastro")

    acoes = [a.acao for a in db.query(LogAuditoria).all()]
    for acao, rotulo in (
        (AcaoAuditoria.CLIENTE_CRIAR, "criacao de cliente"),
        (AcaoAuditoria.CLIENTE_EDITAR, "edicao de cliente"),
        (AcaoAuditoria.PROJETO_CRIAR, "criacao de projeto"),
        (AcaoAuditoria.PROJETO_EDITAR, "edicao de projeto"),
    ):
        checar(acao in acoes, f"{rotulo} fica registrada na auditoria")

    edicao = [
        a for a in db.query(LogAuditoria).all()
        if a.acao == AcaoAuditoria.CLIENTE_EDITAR and "nome" in (a.detalhe or "")
    ]
    checar(bool(edicao) and "->" in edicao[0].detalhe,
           "o registro de edicao guarda o valor ANTES e DEPOIS",
           edicao[0].detalhe if edicao else "")

    desativacao = [
        a for a in db.query(LogAuditoria).all()
        if "desativado" in (a.detalhe or "")
    ]
    checar(bool(desativacao), "desativar um cliente fica registrado")


def teste_permissao(cli, admin, comum) -> None:
    secao("4. So o Admin cadastra")

    como(comum)
    for metodo, caminho, corpo in (
        ("get", "/api/v1/admin/clientes", None),
        ("post", "/api/v1/admin/clientes", {"nome": "Invasor"}),
        ("get", "/api/v1/admin/projetos", None),
        ("post", "/api/v1/admin/projetos", {"cliente_id": 1, "nome": "X"}),
        ("patch", "/api/v1/admin/clientes/1", {"nome": "Y"}),
        ("patch", "/api/v1/admin/projetos/1", {"nome": "Y"}),
    ):
        r = getattr(cli, metodo)(caminho, json=corpo) if corpo else getattr(cli, metodo)(caminho)
        checar(r.status_code == 403,
               f"{metodo.upper()} {caminho} recusa quem nao e Admin",
               f"veio {r.status_code}")
    como(admin)


# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 70)
    print("TESTE DO CADASTRO ADMINISTRATIVO (P1.6 fatia 1) — CUSTO ZERO")
    print("=" * 70)

    db, cli, admin, comum = montar()
    try:
        cliente_id = teste_clientes(db, cli)
        projeto_id = teste_projetos(db, cli, cliente_id)
        teste_edicao(db, cli, cliente_id, projeto_id)
        teste_permissao(cli, admin, comum)
        teste_desativar_cliente(db, cli, admin, cliente_id, projeto_id)
        teste_auditoria(db)
    finally:
        app.dependency_overrides.clear()
        db.close()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{len(_falhas)} VERIFICACAO(OES) FALHARAM de {_ok + len(_falhas)}:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1

    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
