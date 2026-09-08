"""
scripts/testar_admin.py
=======================

Testa o cadastro administrativo (P1.6 / RF-002) — custo zero, sem IA.

    python -m scripts.testar_admin

Fatia 1: clientes e projetos. Fatia 2: usuarios, papeis e vinculos.
Fatia 3: regras de estilo, com os quatro niveis de precedencia.
Fatia 4: criterios de qualidade e categorias por projeto.
Fatia 5: guias de estilo e aprovacao de candidatas (RF-011).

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
import re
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
    # M3.2 (2026-08-16): com TESTE_DATABASE_URL, o cadastro inteiro roda
    # contra esse banco (o orquestrador passa um Postgres real e VAZIO).
    # Sem ela, o sqlite em memoria de sempre.
    url_de_teste = os.getenv("TESTE_DATABASE_URL", "").strip()
    if url_de_teste:
        engine = create_engine(url_de_teste)
    else:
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
# FATIA 2 — usuarios, papeis e vinculos
# ---------------------------------------------------------------------------
def teste_usuarios(db, cli) -> int:
    secao("7. Usuarios: criar, normalizar, recusar o que nao serve")

    r = cli.post("/api/v1/admin/usuarios",
                 json={"email": "  Maria.Silva@Revvo.com.BR ", "senha": "senhaSegura1",
                       "role": "DI"})
    checar(r.status_code == 201, "usuario criado com 201", r.text[:160])
    criado = r.json()
    checar(criado["email"] == "maria.silva@revvo.com.br",
           "e-mail normalizado (minusculas, sem espacos)", criado["email"])
    checar("senha" not in r.text and "hash" not in r.text.lower(),
           "a resposta NAO devolve senha nem hash", r.text[:120])
    checar(criado["is_active"] is True, "usuario nasce ativo")
    checar(criado["projetos"] == 0, "usuario nasce sem projeto vinculado")

    from app.core.security import verificar_senha
    from app.db.models import Usuario as U
    gravado = db.query(U).filter(U.email == "maria.silva@revvo.com.br").one()
    checar(gravado.senha_hash != "senhaSegura1",
           "a senha e gravada com hash, nunca em texto puro")
    checar(verificar_senha("senhaSegura1", gravado.senha_hash),
           "o hash gravado confere com a senha informada")

    r = cli.post("/api/v1/admin/usuarios",
                 json={"email": "MARIA.SILVA@revvo.com.br", "senha": "outraSenha1",
                       "role": "DI"})
    checar(r.status_code == 409,
           "e-mail repetido (mesmo com caixa diferente) devolve 409",
           f"veio {r.status_code}")

    r = cli.post("/api/v1/admin/usuarios",
                 json={"email": "curta@revvo.com.br", "senha": "1234", "role": "DI"})
    checar(r.status_code == 422, "senha com menos de 8 caracteres e recusada")

    for email in ("sem-arroba", "dois@@arrobas.com", "sem@dominio", "com espaco@x.com"):
        r = cli.post("/api/v1/admin/usuarios",
                     json={"email": email, "senha": "senhaSegura1",
                           "role": "DI"})
        checar(r.status_code == 422, f"e-mail invalido recusado: {email!r}")

    r = cli.post("/api/v1/admin/usuarios",
                 json={"email": "x@revvo.com.br", "senha": "senhaSegura1",
                       "role": "PapelInexistente"})
    checar(r.status_code == 422, "papel fora do enum e recusado")

    papeis = cli.get("/api/v1/admin/papeis").json()
    checar(len(papeis) == 4 and "AdminGlobal" in papeis,
           "a lista de papeis vem do enum, nao escrita na tela", str(papeis))

    return criado["id"]


def teste_travas(db, cli, admin, usuario_id: int) -> None:
    secao("8. Travas: nao se auto-rebaixar, nao ficar sem Admin")

    r = cli.patch(f"/api/v1/admin/usuarios/{admin.id}", json={"role": "DI"})
    checar(r.status_code == 409, "o Admin nao pode rebaixar a si mesmo",
           f"veio {r.status_code}")
    checar("outro administrador" in r.json()["detail"],
           "a mensagem diz o que fazer", r.text[:140])

    r = cli.patch(f"/api/v1/admin/usuarios/{admin.id}", json={"is_active": False})
    checar(r.status_code == 409, "o Admin nao pode desativar a si mesmo")

    # Promover a Maria a Admin e depois tentar rebaixar o admin original: agora
    # ha outro Admin ativo, entao a trava do "ultimo admin" nao deve disparar.
    cli.patch(f"/api/v1/admin/usuarios/{usuario_id}", json={"role": "AdminGlobal"})
    outro = db.get(type(admin), usuario_id)
    checar(outro.role.value == "AdminGlobal", "promover a Admin funciona")

    # Com dois admins, rebaixar o SEGUNDO e permitido (nao e o proprio, nem o ultimo).
    r = cli.patch(f"/api/v1/admin/usuarios/{usuario_id}",
                  json={"role": "DI"})
    checar(r.status_code == 200,
           "com outro Admin ativo, rebaixar um administrador e permitido",
           f"veio {r.status_code}")

    # Agora o admin original e o unico: desativa-lo por outro caminho deve falhar.
    # Simulamos criando um segundo admin, autenticando como ele e tentando
    # desativar o primeiro — o sistema deve recusar so quando sobrar zero.
    cli.post("/api/v1/admin/usuarios",
             json={"email": "admin2@revvo.com.br", "senha": "senhaSegura1",
                   "role": "AdminGlobal"})
    admin2 = db.query(type(admin)).filter_by(email="admin2@revvo.com.br").one()
    como(admin2)
    r = cli.patch(f"/api/v1/admin/usuarios/{admin.id}", json={"is_active": False})
    checar(r.status_code == 200,
           "outro Admin PODE desativar um administrador quando nao e o ultimo")

    # So sobrou o admin2 ativo: desativa-lo agora deixaria o sistema sem ninguem.
    outro_qualquer = db.query(type(admin)).filter_by(email="di@revvo.com.br").one()
    como(admin2)
    r = cli.patch(f"/api/v1/admin/usuarios/{admin2.id}", json={"is_active": False})
    checar(r.status_code == 409,
           "o ULTIMO Admin ativo nao pode se desativar (o sistema ficaria sem admin)")

    # Restaura o estado para os testes seguintes.
    cli.patch(f"/api/v1/admin/usuarios/{admin.id}", json={"is_active": True})
    como(admin)
    del outro_qualquer


def teste_senha_e_auditoria(db, cli, usuario_id: int) -> None:
    secao("9. Redefinir senha e o que a auditoria registra")

    from app.core.security import verificar_senha
    from app.db.models import LogAuditoria as L, Usuario as U

    r = cli.patch(f"/api/v1/admin/usuarios/{usuario_id}", json={"senha": "novaSenhaForte9"})
    checar(r.status_code == 200, "senha redefinida com sucesso")
    gravado = db.get(U, usuario_id)
    db.refresh(gravado)
    checar(verificar_senha("novaSenhaForte9", gravado.senha_hash),
           "a nova senha passa a valer")
    checar(not verificar_senha("senhaSegura1", gravado.senha_hash),
           "a senha antiga deixa de valer")

    detalhes = " | ".join(a.detalhe or "" for a in db.query(L).all())
    checar("senha redefinida" in detalhes,
           "a auditoria registra QUE a senha mudou")
    for segredo in ("senhaSegura1", "novaSenhaForte9"):
        checar(segredo not in detalhes,
               f"a auditoria NAO guarda o valor da senha ({segredo!r})")

    acoes = [a.acao for a in db.query(L).all()]
    from app.db.models import AcaoAuditoria as A
    checar(A.USUARIO_CRIAR in acoes, "criacao de usuario fica auditada")
    checar(A.USUARIO_EDITAR in acoes, "edicao de usuario fica auditada")


def teste_vinculos(db, cli, admin, usuario_id: int, projeto_id: int) -> None:
    secao("10. Vinculos: o que separa 'existe' de 've o conteudo'")

    from app.db.models import LogAuditoria as L, Usuario as U

    usuario = db.get(U, usuario_id)
    try:
        validar_acesso_projeto(db, usuario, projeto_id)
        checar(False, "sem vinculo, o usuario NAO deveria acessar o projeto")
    except HTTPException as e:
        checar(e.status_code == 404, "sem vinculo, o projeto e invisivel (404)")

    r = cli.post(f"/api/v1/admin/usuarios/{usuario_id}/projetos",
                 json={"projeto_id": projeto_id})
    checar(r.status_code == 201 and len(r.json()) == 1,
           "vincular devolve a lista atualizada", r.text[:140])
    checar(r.json()[0]["cliente_nome"] == "Caixa Seguradora S.A.",
           "o vinculo ja traz o nome do cliente para a tela")

    db.expire_all()
    checar(validar_acesso_projeto(db, db.get(U, usuario_id), projeto_id).id == projeto_id,
           "com vinculo, o usuario passa a acessar o projeto")

    antes = db.query(L).count()
    r = cli.post(f"/api/v1/admin/usuarios/{usuario_id}/projetos",
                 json={"projeto_id": projeto_id})
    checar(r.status_code == 201 and len(r.json()) == 1,
           "vincular de novo e idempotente (nao duplica)")
    checar(db.query(L).count() == antes,
           "vinculo repetido NAO gera registro novo de auditoria")

    r = cli.delete(f"/api/v1/admin/usuarios/{usuario_id}/projetos/{projeto_id}")
    checar(r.status_code == 200 and r.json() == [],
           "desvincular devolve a lista vazia", r.text[:120])
    db.expire_all()
    try:
        validar_acesso_projeto(db, db.get(U, usuario_id), projeto_id)
        checar(False, "apos desvincular, o acesso deveria acabar")
    except HTTPException:
        checar(True, "desvincular tira o acesso de verdade")

    r = cli.delete(f"/api/v1/admin/usuarios/{usuario_id}/projetos/{projeto_id}")
    checar(r.status_code == 404, "desvincular o que nao existe devolve 404")

    r = cli.post(f"/api/v1/admin/usuarios/{usuario_id}/projetos",
                 json={"projeto_id": 9999})
    checar(r.status_code == 404, "vincular a projeto inexistente devolve 404")

    detalhes = " | ".join(a.detalhe or "" for a in db.query(L).all())
    checar("DESvinculado" in detalhes, "a revogacao de acesso fica registrada")


def teste_permissao_usuarios(cli, admin, comum) -> None:
    secao("11. So o Admin mexe em usuarios")

    como(comum)
    for metodo, caminho, corpo in (
        ("get", "/api/v1/admin/usuarios", None),
        ("get", "/api/v1/admin/papeis", None),
        ("post", "/api/v1/admin/usuarios",
         {"email": "invasor@x.com.br", "senha": "senhaSegura1", "role": "AdminGlobal"}),
        ("patch", "/api/v1/admin/usuarios/1", {"role": "AdminGlobal"}),
        ("get", "/api/v1/admin/usuarios/1/projetos", None),
        ("post", "/api/v1/admin/usuarios/1/projetos", {"projeto_id": 1}),
        ("delete", "/api/v1/admin/usuarios/1/projetos/1", None),
    ):
        r = getattr(cli, metodo)(caminho, json=corpo) if corpo else getattr(cli, metodo)(caminho)
        checar(r.status_code == 403,
               f"{metodo.upper()} {caminho} recusa quem nao e Admin",
               f"veio {r.status_code}")
    como(admin)




# ---------------------------------------------------------------------------
# FATIA 3 — regras de estilo com os quatro niveis
# ---------------------------------------------------------------------------
def teste_regras_niveis(db, cli, cliente_id: int, projeto_id: int) -> None:
    secao("12. Regras: os tres niveis do catalogo e quem vence")

    # Padrao da casa (sem cliente) — RF-051.
    r = cli.post("/api/v1/admin/regras", json={
        "tipo": "Termo Proibido", "termo": "colaborador",
        "recomendacao": "empregado (padrao da casa)", "severidade": "Media",
        "escopo": "Texto",
    })
    checar(r.status_code == 201, "regra da casa criada", r.text[:160])
    checar(r.json()["nivel"] == "casa",
           "regra sem cliente e classificada como nivel 'casa'", r.json()["nivel"])

    # Mesmo termo no nivel do CLIENTE: deve vencer a casa.
    r = cli.post("/api/v1/admin/regras", json={
        "tipo": "Termo Proibido", "termo": "colaborador",
        "recomendacao": "funcionario (cliente)", "cliente_id": cliente_id,
    })
    checar(r.status_code == 201 and r.json()["nivel"] == "cliente",
           "mesmo termo pode existir no nivel do cliente", r.text[:140])

    # E no nivel do PROJETO: o mais especifico de todos.
    r = cli.post("/api/v1/admin/regras", json={
        "tipo": "Termo Proibido", "termo": "colaborador",
        "recomendacao": "pessoa colaboradora (projeto)", "projeto_id": projeto_id,
    })
    checar(r.status_code == 201 and r.json()["nivel"] == "projeto",
           "mesmo termo pode existir no nivel do projeto")

    lista = cli.get(f"/api/v1/admin/regras?projeto_id={projeto_id}").json()
    do_termo = [x for x in lista if x["termo"] == "colaborador"]
    checar(len(do_termo) == 3, "os tres niveis aparecem no catalogo do projeto",
           str(len(do_termo)))

    vencedora = [x for x in do_termo if x["vigente"]]
    checar(len(vencedora) == 1, "exatamente UMA regra vence por termo",
           str([(x["nivel"], x["vigente"]) for x in do_termo]))
    checar(vencedora and vencedora[0]["nivel"] == "projeto",
           "a regra de PROJETO vence cliente e casa (RF-014)",
           vencedora[0]["nivel"] if vencedora else "")
    perdedoras = [x for x in do_termo if not x["vigente"]]
    checar(all("sobreposta" in (x["observacao"] or "") for x in perdedoras),
           "as perdedoras dizem que foram sobrepostas, e por qual nivel",
           str([x["observacao"] for x in perdedoras]))
    checar("vence" in (vencedora[0]["observacao"] or ""),
           "a vencedora diz o que ela sobrepoe", vencedora[0]["observacao"])


def teste_regras_precedencia_igual_worker(db, cli, projeto_id: int) -> None:
    secao("13. A tela e o worker concordam sobre quem vence")

    from app.db.models import ProjetoCurso as P
    from app.services.regras import _obter_regras_ativas

    projeto = db.get(P, projeto_id)
    do_worker = {
        (r["termo"], r["recomendacao"])
        for r in _obter_regras_ativas(
            db, projeto_id=projeto_id, cliente_id=projeto.cliente_id
        )
    }
    da_tela = {
        (x["termo"], x["recomendacao"])
        for x in cli.get(f"/api/v1/admin/regras?projeto_id={projeto_id}").json()
        if x["vigente"]
    }
    checar(do_worker == da_tela,
           "o conjunto vigente na tela e IDENTICO ao que o worker manda a IA",
           f"worker={sorted(do_worker)} tela={sorted(da_tela)}")


def teste_regras_nao_negociavel(db, cli, cliente_id: int) -> None:
    secao("14. Nao-negociavel: so na casa, e a tela nao mente sobre isso")

    r = cli.post("/api/v1/admin/regras", json={
        "tipo": "Padrao de Escrita", "termo": "pessoa com deficiencia",
        "recomendacao": "nunca 'portador de deficiencia'",
        "nao_negociavel": True,
    })
    checar(r.status_code == 201 and r.json()["nao_negociavel"] is True,
           "regra da casa pode ser marcada como nao-negociavel (RF-051)",
           r.text[:140])

    r = cli.post("/api/v1/admin/regras", json={
        "tipo": "Padrao de Escrita", "termo": "outro termo qualquer",
        "recomendacao": "algo", "cliente_id": cliente_id,
        "nao_negociavel": True,
    })
    checar(r.status_code == 422,
           "regra de CLIENTE nao pode ser nao-negociavel (o campo nao teria efeito)",
           f"veio {r.status_code}")
    checar("padrao da casa" in r.json()["detail"],
           "a recusa explica por que", r.text[:160])


def teste_regras_edicao(db, cli, cliente_id: int) -> None:
    secao("15. Edicao: sem trocar termo, sem DELETE, com auditoria")

    from app.db.models import AcaoAuditoria as A, LogAuditoria as L

    criada = cli.post("/api/v1/admin/regras", json={
        "tipo": "Termo Preferencial", "termo": "usuario final",
        "recomendacao": "pessoa usuaria", "cliente_id": cliente_id,
    }).json()

    r = cli.patch(f"/api/v1/admin/regras/{criada['id']}",
                  json={"recomendacao": "pessoa usuaria do sistema",
                        "severidade": "Alta"})
    checar(r.status_code == 200 and r.json()["severidade"] == "Alta",
           "editar recomendacao e severidade funciona", r.text[:140])

    r = cli.patch(f"/api/v1/admin/regras/{criada['id']}", json={"is_active": False})
    checar(r.json()["is_active"] is False, "regra pode ser desativada")

    lista = cli.get(f"/api/v1/admin/regras?cliente_id={cliente_id}").json()
    desativada = next(x for x in lista if x["id"] == criada["id"])
    checar(desativada is not None,
           "regra desativada continua na lista do Admin (senao some sem volta)")

    r = cli.delete(f"/api/v1/admin/regras/{criada['id']}")
    checar(r.status_code == 405,
           "nao existe DELETE de regra — desativar preserva o historico",
           f"veio {r.status_code}")

    r = cli.patch("/api/v1/admin/regras/99999", json={"is_active": False})
    checar(r.status_code == 404, "editar regra inexistente devolve 404")

    detalhes = " | ".join(a.detalhe or "" for a in db.query(L).all())
    acoes = [a.acao for a in db.query(L).all()]
    checar(A.REGRA_CRIAR in acoes, "criacao de regra fica auditada")
    checar(A.REGRA_EDITAR in acoes, "edicao de regra fica auditada")
    checar("NAO-NEGOCIAVEL" in detalhes,
           "a auditoria destaca quando a regra e nao-negociavel")
    checar("severidade 'Media' -> 'Alta'" in detalhes,
           "a auditoria guarda o valor antes e depois", detalhes[-200:])


def teste_regras_duplicidade(db, cli, cliente_id: int) -> None:
    secao("16. Duplicidade e permissao")

    corpo = {"tipo": "Termo Proibido", "termo": "termo repetido",
             "recomendacao": "algo", "cliente_id": cliente_id}
    checar(cli.post("/api/v1/admin/regras", json=corpo).status_code == 201,
           "primeira regra do termo entra")
    r = cli.post("/api/v1/admin/regras", json=corpo)
    checar(r.status_code == 409,
           "termo repetido NO MESMO nivel devolve 409, nao 500",
           f"veio {r.status_code}")

    r = cli.post("/api/v1/admin/regras", json={
        "tipo": "Termo Proibido", "termo": "x", "recomendacao": "y",
        "cliente_id": 99999})
    checar(r.status_code == 404, "cliente inexistente devolve 404")

    r = cli.post("/api/v1/admin/regras", json={
        "tipo": "Tipo Que Nao Existe", "termo": "x", "recomendacao": "y"})
    checar(r.status_code == 422, "tipo fora do enum e recusado")


def teste_regras_permissao(cli, admin, comum) -> None:
    secao("17. So o Admin cadastra regra de catalogo")

    como(comum)
    for metodo, caminho, corpo in (
        ("get", "/api/v1/admin/regras", None),
        ("post", "/api/v1/admin/regras",
         {"tipo": "Termo Proibido", "termo": "z", "recomendacao": "w"}),
        ("patch", "/api/v1/admin/regras/1", {"is_active": False}),
    ):
        r = getattr(cli, metodo)(caminho, json=corpo) if corpo else getattr(cli, metodo)(caminho)
        checar(r.status_code == 403,
               f"{metodo.upper()} {caminho} recusa quem nao e Admin",
               f"veio {r.status_code}")
    como(admin)




# ---------------------------------------------------------------------------
# FATIA 4 — criterios de qualidade e categorias por projeto
# ---------------------------------------------------------------------------
def teste_criterios_campo_a_campo(db, cli, cliente_id: int, projeto_id: int) -> None:
    secao("18. Criterios: sobreposicao CAMPO A CAMPO, nao registro a registro")

    r = cli.put("/api/v1/admin/criterios", json={
        "cliente_id": cliente_id,
        "tom": "formal", "publico_alvo": "bancarios",
        "instrucoes": "evitar jargao tecnico",
    })
    checar(r.status_code == 200 and r.json()["nivel"] == "cliente",
           "criterio de cliente criado", r.text[:160])

    # O projeto muda SO o tom. O publico-alvo tem de ser herdado.
    r = cli.put("/api/v1/admin/criterios", json={
        "projeto_id": projeto_id, "tom": "conversacional",
    })
    checar(r.status_code == 200 and r.json()["nivel"] == "projeto",
           "criterio de projeto criado")

    dados = cli.get(f"/api/v1/admin/criterios?projeto_id={projeto_id}").json()
    vig = dados["vigente"]
    checar(vig["tom"] == "conversacional",
           "o tom do PROJETO sobrepoe o do cliente", str(vig.get("tom")))
    checar(vig["publico_alvo"] == "bancarios",
           "o publico-alvo do cliente e HERDADO (nao foi apagado pelo projeto)",
           str(vig.get("publico_alvo")))
    checar(vig["instrucoes"] == "evitar jargao tecnico",
           "as instrucoes do cliente tambem sao herdadas")
    checar(len(dados["registros"]) == 2,
           "os dois registros aparecem separados, por nivel",
           str(len(dados["registros"])))


def teste_criterios_igual_worker(db, cli, projeto_id: int) -> None:
    secao("19. O combinado da tela e o mesmo que vai para o prompt")

    from app.db.models import ProjetoCurso as P
    from app.services.criterios import _obter_criterios_ativos

    projeto = db.get(P, projeto_id)
    do_worker = _obter_criterios_ativos(
        db, projeto_id=projeto_id, cliente_id=projeto.cliente_id
    )
    da_tela = cli.get(f"/api/v1/admin/criterios?projeto_id={projeto_id}").json()["vigente"]
    checar(do_worker == da_tela,
           "o criterio combinado na tela e IDENTICO ao que o worker monta",
           f"worker={do_worker} tela={da_tela}")


def teste_criterios_upsert(db, cli, cliente_id: int) -> None:
    secao("20. Upsert: editar de novo nao cria um segundo registro")

    antes = cli.get(f"/api/v1/admin/criterios?cliente_id={cliente_id}").json()
    n_antes = len(antes["registros"])

    r = cli.put("/api/v1/admin/criterios",
                json={"cliente_id": cliente_id, "tom": "neutro"})
    checar(r.status_code == 200, "segunda edicao do mesmo nivel funciona (upsert)")

    depois = cli.get(f"/api/v1/admin/criterios?cliente_id={cliente_id}").json()
    checar(len(depois["registros"]) == n_antes,
           "nao surgiu um segundo criterio para o mesmo nivel",
           f"{n_antes} -> {len(depois['registros'])}")

    do_cliente = next(x for x in depois["registros"] if x["nivel"] == "cliente")
    checar(do_cliente["tom"] == "neutro", "o tom foi atualizado")
    checar(do_cliente["publico_alvo"] == "bancarios",
           "campo nao enviado NAO foi apagado (semantica campo a campo)",
           str(do_cliente["publico_alvo"]))


def teste_categorias(db, cli, cliente_id: int, projeto_id: int) -> None:
    secao("21. Categorias ativas (RF-042): nulo e vazio sao coisas diferentes")

    dados = cli.get("/api/v1/admin/criterios").json()
    checar(len(dados["categorias_disponiveis"]) >= 3,
           "a tela recebe a lista de categorias validas do servidor",
           str(dados["categorias_disponiveis"]))

    r = cli.put("/api/v1/admin/criterios", json={
        "projeto_id": projeto_id,
        "categorias_ativas": ["Ortografia", "Gramatica"],
    })
    checar(r.status_code == 200 and r.json()["categorias_ativas"] == ["Ortografia", "Gramatica"],
           "categorias ativas gravadas no projeto", r.text[:160])

    vig = cli.get(f"/api/v1/admin/criterios?projeto_id={projeto_id}").json()["vigente"]
    checar(vig.get("categorias_ativas") == ["Ortografia", "Gramatica"],
           "as categorias entram no criterio combinado")

    r = cli.put("/api/v1/admin/criterios", json={
        "projeto_id": projeto_id, "categorias_ativas": ["Categoria Inventada"],
    })
    checar(r.status_code == 422,
           "categoria fora do enum e recusada (senao a real ficaria desligada em silencio)",
           f"veio {r.status_code}")

    # --- A LISTA VAZIA (P0.1, 2026-09-01) --------------------------------
    # O titulo desta secao promete "nulo e vazio sao coisas diferentes" desde
    # o P1.5, e ate esta data nada aqui exercitava o vazio. A API sempre
    # persistiu `[]` corretamente; quem o perdia era a leitura em
    # `services/criterios.py` — mas sem esta verificacao a metade da API
    # tambem podia regredir sem ninguem notar.
    r = cli.put("/api/v1/admin/criterios", json={
        "projeto_id": projeto_id, "categorias_ativas": [],
    })
    checar(r.status_code == 200 and r.json()["categorias_ativas"] == [],
           "lista VAZIA e aceita e volta como [] — nao vira null no caminho",
           r.text[:160])

    vig = cli.get(f"/api/v1/admin/criterios?projeto_id={projeto_id}").json()["vigente"]
    checar(vig.get("categorias_ativas") == [],
           "e o criterio COMBINADO tambem devolve [], em vez de herdar",
           repr(vig.get("categorias_ativas")))
    checar("categorias_ativas" in vig,
           "com a chave PRESENTE: ausente seria indistinguivel de "
           "'nao configurado', que e o oposto do que foi pedido",
           str(sorted(vig)))

    # Devolve o projeto ao estado anterior: as secoes seguintes contam com
    # categorias ativas, e deixar tudo desligado aqui mudaria o significado
    # dos testes de baixo sem que eles soubessem.
    cli.put("/api/v1/admin/criterios", json={
        "projeto_id": projeto_id,
        "categorias_ativas": ["Ortografia", "Gramatica"],
    })


def teste_criterios_desativar(db, cli, cliente_id: int, projeto_id: int) -> None:
    secao("22. Desativar criterio nao apaga o texto")

    registros = cli.get(f"/api/v1/admin/criterios?projeto_id={projeto_id}").json()["registros"]
    do_projeto = next(x for x in registros if x["nivel"] == "projeto")

    r = cli.patch(f"/api/v1/admin/criterios/{do_projeto['id']}?ativo=false")
    checar(r.status_code == 200 and r.json()["is_active"] is False,
           "criterio pode ser desativado", r.text[:140])
    checar(r.json()["tom"] == "conversacional",
           "o texto continua gravado depois de desativar")

    vig = cli.get(f"/api/v1/admin/criterios?projeto_id={projeto_id}").json()["vigente"]
    checar(vig["tom"] == "neutro",
           "com o criterio do projeto desativado, o do cliente volta a valer",
           str(vig.get("tom")))

    r = cli.patch(f"/api/v1/admin/criterios/{do_projeto['id']}?ativo=true")
    checar(r.json()["is_active"] is True, "e pode ser reativado")

    r = cli.patch("/api/v1/admin/criterios/99999?ativo=false")
    checar(r.status_code == 404, "criterio inexistente devolve 404")

    from app.db.models import AcaoAuditoria as A, LogAuditoria as L
    acoes = [a.acao for a in db.query(L).all()]
    checar(A.CRITERIO_CRIAR in acoes, "criacao de criterio fica auditada")
    checar(A.CRITERIO_EDITAR in acoes, "edicao de criterio fica auditada")


def teste_criterios_permissao(cli, admin, comum) -> None:
    secao("23. So o Admin mexe em criterios")

    como(comum)
    for metodo, caminho, corpo in (
        ("get", "/api/v1/admin/criterios", None),
        ("put", "/api/v1/admin/criterios", {"tom": "x"}),
        ("patch", "/api/v1/admin/criterios/1?ativo=false", None),
    ):
        r = getattr(cli, metodo)(caminho, json=corpo) if corpo else getattr(cli, metodo)(caminho)
        checar(r.status_code == 403,
               f"{metodo.upper()} {caminho} recusa quem nao e Admin",
               f"veio {r.status_code}")
    como(admin)




# ---------------------------------------------------------------------------
# FATIA 5 — guias de estilo e aprovacao de candidatas
# ---------------------------------------------------------------------------
# A extracao chama a IA e CUSTA DINHEIRO. Aqui ela nunca acontece de verdade:
# `svc_guias.extrair_candidatas` recebe o cliente da Anthropic por parametro, e
# o endpoint e exercitado com as candidatas inseridas direto no banco — o que
# este teste precisa cobrir e a decisao humana (aprovar/rejeitar), nao a
# chamada paga, que ja tem 32 verificacoes proprias em `testar_guias.py`.
def _csv_de_guia() -> bytes:
    return (
        "termo,recomendacao\n"
        "colaborador interno,pessoa colaboradora\n"
    ).encode("utf-8")


def teste_guias_upload(db, cli, cliente_id: int) -> int:
    secao("24. Guia de estilo: upload guarda, mas NAO gasta IA")

    from app.db.models import GuiaEstilo as G, StatusGuia as SG

    r = cli.post(
        "/api/v1/admin/guias",
        files={"arquivo": ("manual-de-estilo.csv", _csv_de_guia(), "text/csv")},
        data={"cliente_id": str(cliente_id)},
    )
    checar(r.status_code == 201, "guia enviado com 201", r.text[:200])
    guia = r.json()
    checar(guia["formato"] == "CSV", "o formato e detectado pela extensao")
    checar(guia["status"] == "Pendente",
           "o guia fica PENDENTE — o upload nao dispara a IA sozinho",
           guia["status"])
    checar(guia["nivel"] == "cliente", "o guia herda o nivel do alvo informado")
    checar(guia["total_candidatas"] == 0,
           "nenhuma candidata existe antes da extracao")

    gravado = db.get(G, guia["id"])
    checar(gravado.status == SG.PENDENTE and gravado.caminho_arquivo,
           "o arquivo foi guardado em disco e o caminho gravado")

    r = cli.post(
        "/api/v1/admin/guias",
        files={"arquivo": ("planilha.txt", b"nada", "text/plain")},
        data={"cliente_id": str(cliente_id)},
    )
    checar(r.status_code == 422,
           "formato nao suportado e recusado", f"veio {r.status_code}")

    return guia["id"]


def teste_candidatas_decisao(db, cli, admin, guia_id: int) -> None:
    secao("25. Candidata NUNCA vira regra sozinha (RF-011)")

    from app.db.models import (
        EscopoApontamento as E, RegraCandidata as RC, RegraEstilo as RE,
        SeveridadeApontamento as S, StatusCandidata as SC, TipoRegra as T,
    )

    # Candidatas inseridas direto: e o estado em que a extracao por IA as
    # deixaria, sem pagar pela chamada.
    for termo, rec in (("colaborador interno", "pessoa colaboradora"),
                       ("usuario leigo", "pessoa usuaria")):
        db.add(RC(guia_id=guia_id, tipo=T.TERMO_PROIBIDO, termo=termo,
                  recomendacao=rec, severidade=S.MEDIA, escopo=E.TEXTO,
                  trecho_origem="pagina 3", status=SC.PENDENTE))
    db.commit()

    lista = cli.get(f"/api/v1/admin/guias/{guia_id}/candidatas").json()
    checar(len(lista) == 2, "as candidatas aparecem para decisao", str(len(lista)))
    checar(all(c["status"] == "Pendente" for c in lista),
           "todas nascem PENDENTES — nenhuma vale por si")
    checar(lista[0]["trecho_origem"] == "pagina 3",
           "o trecho de origem acompanha a candidata (para conferir no guia)")

    antes = db.query(RE).count()
    checar(antes >= 0, "contagem de regras registrada antes da decisao")

    r = cli.post(f"/api/v1/admin/candidatas/{lista[0]['id']}/aprovar")
    checar(r.status_code == 200 and r.json()["status"] == "Aprovada",
           "aprovar devolve a candidata como Aprovada", r.text[:160])
    checar(r.json()["regra_id"] is not None,
           "a aprovacao CRIA a regra e guarda o vinculo com ela")
    checar(db.query(RE).count() == antes + 1,
           "exatamente uma regra nova foi criada")

    r = cli.post(f"/api/v1/admin/candidatas/{lista[1]['id']}/rejeitar")
    checar(r.status_code == 200 and r.json()["status"] == "Rejeitada",
           "rejeitar marca a candidata, sem criar regra")
    checar(db.query(RE).count() == antes + 1,
           "rejeitar NAO cria regra nenhuma")

    depois = cli.get(f"/api/v1/admin/guias/{guia_id}/candidatas").json()
    checar(len(depois) == 2,
           "a candidata rejeitada CONTINUA na lista (mostra onde a IA erra)")

    r = cli.post(f"/api/v1/admin/candidatas/{lista[0]['id']}/aprovar")
    checar(r.status_code == 409,
           "decidir duas vezes a mesma candidata e recusado",
           f"veio {r.status_code}")

    resumo = next(g for g in cli.get("/api/v1/admin/guias").json() if g["id"] == guia_id)
    checar(resumo["aprovadas"] == 1 and resumo["rejeitadas"] == 1
           and resumo["pendentes"] == 0,
           "o resumo do guia conta pendentes, aprovadas e rejeitadas",
           str(resumo))


def teste_guias_extracao_protegida(db, cli, guia_id: int) -> None:
    secao("26. Extracao: passo separado, e nao repetivel por engano")

    from app.db.models import GuiaEstilo as G, StatusGuia as SG

    guia = db.get(G, guia_id)
    guia.status = SG.PROCESSADO      # simula guia ja processado
    db.commit()

    r = cli.post(f"/api/v1/admin/guias/{guia_id}/extrair")
    checar(r.status_code == 409,
           "guia ja processado NAO e reprocessado (duplicaria e cobraria de novo)",
           f"veio {r.status_code}")
    checar("ja foi processado" in r.json()["detail"],
           "a recusa explica o motivo e o que fazer", r.text[:160])

    r = cli.post("/api/v1/admin/guias/99999/extrair")
    checar(r.status_code == 404, "guia inexistente devolve 404")

    r = cli.get("/api/v1/admin/guias/99999/candidatas")
    checar(r.status_code == 404, "candidatas de guia inexistente devolvem 404")


def teste_guias_auditoria_e_permissao(db, cli, admin, comum, guia_id: int) -> None:
    secao("27. Auditoria da decisao e permissao")

    from app.db.models import AcaoAuditoria as A, LogAuditoria as L

    acoes = [a.acao for a in db.query(L).all()]
    checar(A.GUIA_ENVIAR in acoes, "o envio do guia fica auditado")
    checar(A.CANDIDATA_DECIDIR in acoes, "a decisao sobre a candidata fica auditada")

    detalhes = " | ".join(a.detalhe or "" for a in db.query(L).all())
    checar("APROVADA" in detalhes and "REJEITADA" in detalhes,
           "a trilha distingue aprovacao de rejeicao")

    como(comum)
    for metodo, caminho in (
        ("get", "/api/v1/admin/guias"),
        ("post", f"/api/v1/admin/guias/{guia_id}/extrair"),
        ("get", f"/api/v1/admin/guias/{guia_id}/candidatas"),
        ("post", "/api/v1/admin/candidatas/1/aprovar"),
        ("post", "/api/v1/admin/candidatas/1/rejeitar"),
    ):
        r = getattr(cli, metodo)(caminho)
        checar(r.status_code == 403,
               f"{metodo.upper()} {caminho} recusa quem nao e Admin",
               f"veio {r.status_code}")
    r = cli.post("/api/v1/admin/guias",
                 files={"arquivo": ("x.csv", b"a,b", "text/csv")})
    checar(r.status_code == 403, "POST /guias recusa quem nao e Admin")
    como(admin)


# ---------------------------------------------------------------------------
# CFG-1: qual IA atende cada tipo de tarefa (2026-08-06)
# ---------------------------------------------------------------------------
def teste_config_ia(db, cli, admin, comum) -> None:
    """
    Provedor e modelo escolhidos na tela, um par por tipo de tarefa.

    O que esta secao protege nao e a gravacao — e o que acontece quando a
    configuracao esta ERRADA. Duas coisas nao podem valer:

      - modelo de um provedor com o outro escolhido. E o defeito da revisao
        #47 (v3.1) chegando pela tela em vez do `.env`: se passar aqui, a
        revisao morre depois do upload, e nao no campo onde foi digitado;
      - linha do banco emprestando o modelo do `.env`. Se o admin escolhe
        `anthropic` e o `.env` tem `IA_TEXTO_MODELO=gemini-3.5-flash`, herdar
        o modelo reconstruiria o cruzamento exato que isto existe para impedir.
    """
    from app.services import config_ia as svc_config_ia
    from app.services import ia as svc_ia

    secao("16. CFG-1: provedor e modelo de IA por tipo de tarefa")

    # --- 16.1 Sem configuracao, tudo herda do `.env` ---------------------
    r = cli.get("/api/v1/admin/config-ia")
    if not checar(r.status_code == 200, "o painel de IA responde", r.text[:200]):
        return
    painel = r.json()
    tipos = [linha["tipo"] for linha in painel["linhas"]]
    checar(tipos == ["texto", "visual", "guia"],
           "os tres tipos aparecem, na ordem em que o worker os usa", str(tipos))
    checar(all(linha["origem"] == "arquivo (.env)" for linha in painel["linhas"]),
           "sem nada configurado, a origem declarada e o ARQUIVO — 'plataforma' "
           "aqui mandaria o admin procurar uma escolha que ninguem fez")
    checar(all(linha["provedor"] and linha["modelo"] for linha in painel["linhas"]),
           "e ainda assim cada tipo tem provedor e modelo resolvidos "
           "(nao existe 'sem IA configurada')")
    checar(set(painel["provedores"]) == set(svc_ia.provedores_conhecidos()),
           "a tela oferece exatamente os provedores que a FABRICA constroi — "
           "lista repetida na tela envelheceria sozinha",
           str(painel["provedores"]))

    # --- 16.2 Escolher pela tela vence o `.env` --------------------------
    r = cli.put("/api/v1/admin/config-ia/texto",
                json={"provedor": "gemini", "modelo": "gemini-3.5-flash"})
    checar(r.status_code == 200, "salvar a configuracao de texto responde 200",
           r.text[:200])
    linha = next(x for x in r.json()["linhas"] if x["tipo"] == "texto")
    checar(linha["provedor"] == "gemini" and linha["modelo"] == "gemini-3.5-flash",
           "o que foi escolhido na tela e o que passa a valer")
    checar(linha["origem"] == "plataforma",
           "e a origem passa a dizer PLATAFORMA, nao arquivo")
    checar(bool(linha["atualizado_em"]),
           "com a data da troca — 'quem trocou e quando' e a pergunta que "
           "aparece quando a fatura vem diferente")

    # Cada tipo tem par proprio, que e exatamente o que o responsavel pediu:
    # um provedor para texto, outro para tela, outro para guia.
    outros = [x for x in r.json()["linhas"] if x["tipo"] != "texto"]
    checar(all(x["origem"] == "arquivo (.env)" for x in outros),
           "trocar TEXTO nao mexe em visual nem em guia")

    checar(svc_config_ia.resolver("texto", db=db) == ("gemini", "gemini-3.5-flash"),
           "e o resolvedor que o WORKER usa devolve o mesmo par que a tela "
           "mostra — se divergirem, a tela mente sobre o que vai rodar")

    # --- 16.3 O cruzamento e recusado NO CAMPO, nao na revisao -----------
    for provedor, modelo, dono in (
        ("anthropic", "gemini-3.5-flash", "gemini"),
        ("gemini", "claude-sonnet-5", "anthropic"),
    ):
        r = cli.put("/api/v1/admin/config-ia/visual",
                    json={"provedor": provedor, "modelo": modelo})
        checar(r.status_code == 400,
               f"'{modelo}' com provedor '{provedor}' e recusado com 400",
               f"{r.status_code}: {r.text[:160]}")
        detalhe = r.json().get("detail", "")
        checar(dono in detalhe and provedor in detalhe,
               f"'{modelo}': a recusa nomeia os dois lados", detalhe)
        checar(svc_config_ia.resolver("visual", db=db)[1] != modelo,
               f"'{modelo}': e NADA foi gravado — 400 que grava pela metade e "
               f"pior que 500, porque parece ter funcionado")

    # --- 16.4 A regra que impede de repetir a #47 ------------------------
    # Provedor escolhido na tela + modelo do OUTRO provedor no `.env`. O modelo
    # tem de vir do padrao do provedor escolhido, JAMAIS do arquivo.
    antes_env = os.environ.get("IA_TEXTO_MODELO")
    os.environ["IA_TEXTO_MODELO"] = "gemini-3.5-flash"
    try:
        r = cli.put("/api/v1/admin/config-ia/texto", json={"provedor": "anthropic"})
        checar(r.status_code == 200,
               "escolher so o provedor, sem modelo, e aceito", r.text[:160])
        linha = next(x for x in r.json()["linhas"] if x["tipo"] == "texto")
        checar(linha["modelo"] != "gemini-3.5-flash",
               "e o modelo NAO e herdado do .env do outro provedor — era assim "
               "que a revisao #47 morria", linha["modelo"])
        checar(svc_ia.provedor_dono_do_modelo(linha["modelo"]) == "anthropic",
               "o modelo resolvido pertence ao provedor escolhido",
               linha["modelo"])
        checar(svc_config_ia.resolver("texto", db=db) == ("anthropic", linha["modelo"]),
               "e o worker resolve o mesmo par, com o .env cruzado presente")
    finally:
        if antes_env is None:
            os.environ.pop("IA_TEXTO_MODELO", None)
        else:
            os.environ["IA_TEXTO_MODELO"] = antes_env

    # --- 16.4b Linha com PROVEDOR e sem MODELO --------------------------
    # Descoberto por mutacao: trocar o padrao-do-provedor por "herda o modelo
    # do .env" AQUI passava VERDE, porque o endpoint sempre grava modelo
    # preenchido — este ramo do resolvedor e defensivo (banco editado a mao,
    # versao futura da API) e nenhum caminho de producao o alcancava. Codigo
    # defensivo nao exercitado e codigo que ninguem sabe se funciona.
    #
    # Usa `visual`, e nao `texto`: o tipo de texto carrega estado que a §16.7
    # ainda vai limpar, e apagar a linha aqui faria o PUT de limpeza nao
    # encontrar nada para remover — logo, nao auditar, e a §16.8 (que conta
    # registros) quebraria por um motivo que nao tem a ver com o que ela mede.
    from app.db.models import ConfiguracaoIA

    antes_visual = os.environ.get("IA_VISUAL_MODELO")
    os.environ["IA_VISUAL_MODELO"] = "gemini-3.5-flash"
    try:
        db.add(ConfiguracaoIA(tipo="visual", provedor="anthropic", modelo=None))
        db.commit()
        prov, mod = svc_config_ia.resolver("visual", db=db)
        checar(prov == "anthropic",
               "linha com provedor e sem modelo: o provedor do banco vale")
        checar(mod != "gemini-3.5-flash",
               "e o modelo NAO vem do .env do outro provedor nem nesse ramo — "
               "vem do padrao do provedor escolhido", mod)
        checar(svc_ia.provedor_dono_do_modelo(mod) == "anthropic",
               "o padrao usado pertence ao provedor do banco", mod)
    finally:
        db.query(ConfiguracaoIA).filter(ConfiguracaoIA.tipo == "visual").delete()
        db.commit()
        if antes_visual is None:
            os.environ.pop("IA_VISUAL_MODELO", None)
        else:
            os.environ["IA_VISUAL_MODELO"] = antes_visual

    # --- 16.5 Avisos que nao bloqueiam ----------------------------------
    r = cli.put("/api/v1/admin/config-ia/guia",
                json={"provedor": "anthropic", "modelo": "claude-modelo-sem-preco"})
    checar(r.status_code == 200,
           "modelo fora da tabela de precos e ACEITO (pode ser deliberado)",
           r.text[:160])
    linha = next(x for x in r.json()["linhas"] if x["tipo"] == "guia")
    checar(any("IA_PRECOS_USD" in aviso for aviso in linha["avisos"]),
           "mas vem com AVISO: sem preco, a revisao fica fora da soma do teto "
           "mensal, e o freio de custo para de contar o que se acabou de ligar",
           str(linha["avisos"]))

    # --- 16.6 Tipo e provedor inexistentes ------------------------------
    r = cli.put("/api/v1/admin/config-ia/transcricao",
                json={"provedor": "anthropic"})
    checar(r.status_code == 404,
           "tipo de tarefa que nao existe devolve 404, nao cria linha solta que "
           "ninguem leria", f"{r.status_code}: {r.text[:120]}")
    # O nome usado aqui era `openai` — e em 2026-08-06 a OpenAI virou provedor
    # de verdade, deixando esta verificacao vermelha. Trocado por um nome que
    # nao vai existir: exemplo de "invalido" tem de ser invalido POR
    # CONSTRUCAO, e nao por ainda nao termos chegado la.
    r = cli.put("/api/v1/admin/config-ia/texto",
                json={"provedor": "provedor-que-nao-existe"})
    checar(r.status_code == 400,
           "provedor que a fabrica nao conhece e recusado aqui — senao a "
           "revisao morreria depois do upload",
           f"{r.status_code}: {r.text[:120]}")
    # E o inverso: um provedor que a fabrica CONHECE e aceito, sem lista
    # paralela na API que envelheceria a cada provedor novo.
    r = cli.put("/api/v1/admin/config-ia/texto", json={"provedor": "openai"})
    checar(r.status_code == 200,
           "e provedor novo da fabrica e aceito sem tocar na API",
           f"{r.status_code}: {r.text[:120]}")

    # --- 16.7 Limpar volta a herdar -------------------------------------
    r = cli.put("/api/v1/admin/config-ia/texto", json={"provedor": None})
    checar(r.status_code == 200, "limpar responde 200", r.text[:160])
    linha = next(x for x in r.json()["linhas"] if x["tipo"] == "texto")
    checar(linha["origem"] == "arquivo (.env)",
           "limpar volta a HERDAR do .env — nao vira 'sem IA', que deixaria o "
           "sistema sem revisar nada")

    # --- 16.8 Auditoria e permissao -------------------------------------
    registros = [
        (a.acao.value, a.detalhe)
        for a in db.query(LogAuditoria)
        .filter(LogAuditoria.recurso.like("config_ia:%"))
        .all()
    ]
    checar(len(registros) >= 4,
           "cada troca deixa rastro (trocar de modelo muda o custo e a "
           "qualidade de toda revisao seguinte)", f"{len(registros)} registro(s)")
    checar(all(acao == "config_ia.editar" for acao, _ in registros),
           "com vocabulario proprio, e nao emprestado de outra acao",
           str({acao for acao, _ in registros}))
    checar(any("->" in (detalhe or "") for _, detalhe in registros),
           "e o detalhe guarda DE-PARA, nao so o valor novo",
           str(registros[:2]))

    como(comum)
    try:
        r1 = cli.get("/api/v1/admin/config-ia")
        r2 = cli.put("/api/v1/admin/config-ia/texto", json={"provedor": "gemini"})
        checar(r1.status_code == 403 and r2.status_code == 403,
               "usuario comum nao le nem escreve a configuracao de IA: quem "
               "troca o modelo troca o custo de todos",
               f"GET {r1.status_code}, PUT {r2.status_code}")
    finally:
        como(admin)

    # --- 16.9 A TELA chega ate aqui -------------------------------------
    # Esta e a verificacao decisiva, e ela le o FONTE em vez da resposta HTTP.
    # Motivo medido duas vezes neste projeto: `GET /api/v1/revisoes` existiu no
    # backend desde o inicio sem nenhuma linha da tela chamando (2026-08-05), e
    # `progresso.tocar()` nasceu sem chamador (FEAT-13). Capacidade construida
    # sem consumidor passa por TODA assercao de API — cada uma testa a peca, e
    # o que falta e a ligacao.
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(raiz, "app", "static", "app.js"), encoding="utf-8") as f:
        js = f.read()
    with open(os.path.join(raiz, "app", "static", "index.html"), encoding="utf-8") as f:
        html = f.read()

    checar("/api/v1/admin/config-ia" in js,
           "a TELA chama o endpoint de configuracao de IA (endpoint sem "
           "chamador nao aparece em assercao de API nenhuma)")
    # `carregarCadastro` desenha a secao — e a verificacao mudou de forma em
    # 2026-09-01, junto com o M1.
    #
    # Ela era `carregarCadastro[\s\S]{0,900}?desenharConfigIA\(\)`: PROXIMIDADE
    # NO FONTE. Quando as dez cargas sairam do `await` em fila e viraram um
    # `Promise.allSettled` sobre uma lista nomeada, a distancia passou de 900
    # caracteres e a assercao ficou vermelha — sobre um codigo em que
    # `desenharConfigIA` continua sendo chamada exatamente como antes.
    #
    # Distancia entre dois trechos de arquivo nao e o elo que se quer provar,
    # e uma assercao que quebra em refactor legitimo ensina a desligar
    # verificacao (a licao da regex de `/api/v1/revisoes` no `testar_e2e`). O
    # que se exige agora e que a funcao esteja DENTRO do corpo de
    # `carregarCadastro`, seja qual for a forma de chama-la.
    #
    # A prova FORTE nao mora aqui e nao pode morar: e a secao 5b do
    # `verificar_acessibilidade_navegador`, que abre o painel num navegador de
    # verdade e confere que a secao foi desenhada. Esta aqui e documental, e
    # esta escrito para ninguem a confundir com a outra.
    corpo_cadastro = re.search(
        r"async function carregarCadastro\(\)[\s\S]*?\n}", js)
    checar(
        "desenharConfigIA" in js
        and corpo_cadastro is not None
        and "desenharConfigIA" in corpo_cadastro.group(0),
        "e `carregarCadastro` a desenha — funcao definida e nunca chamada e o "
        "mesmo defeito de outro angulo",
        "nao encontrada no corpo de carregarCadastro"
        if corpo_cadastro else "corpo de carregarCadastro nao localizado")
    checar('id="lista-config-ia"' in html,
           "o container existe no HTML (o JS escreve nele por id)")
    checar('id="modelos-com-preco"' in html and 'list="modelos-com-preco"' in js,
           "e a lista de sugestao de modelos esta ligada ao campo pelo mesmo id")
    # PUT sem chamador seria pior que GET sem chamador: a tela mostraria a
    # configuracao e o botao Salvar nao salvaria nada.
    checar("method: 'PUT'" in js,
           "e a tela SALVA (nao so le) — botao que nao grava e pior que "
           "botao ausente")



def teste_projeto_self_service(db, cli, admin, comum) -> None:
    """
    Self-service de projeto (2026-09-07): quem revisa cria o projeto onde vai
    trabalhar, e e VINCULADO a ele. O que NAO pode mudar e o resto do Cadastro
    continuar so do Admin — por isso metade das checagens sao 403.
    """
    import re as _re
    from app.db.models import AcaoAuditoria, LogAuditoria, UsuarioProjeto

    secao("28. Revisor cria projeto (cliente existente ou novo) e passa a ve-lo")
    como(comum)

    r = cli.get("/api/v1/clientes")
    checar(r.status_code == 200 and isinstance(r.json(), list),
           "usuario comum LISTA os clientes ativos (para o dropdown)", r.text[:120])
    clientes_antes = len(r.json())

    r = cli.post("/api/v1/projetos", json={"cliente_nome": "Arcelor", "nome": "Revisoes 2026"})
    checar(r.status_code == 201, "comum cria projeto em cliente NOVO com 201", r.text[:160])
    novo = r.json() if r.status_code == 201 else {}
    checar(novo.get("cliente_nome") == "Arcelor" and novo.get("projeto_nome") == "Revisoes 2026",
           "a resposta traz cliente e projeto criados", f"{novo}")
    pid, cid = novo.get("projeto_id"), novo.get("cliente_id")

    r = cli.get("/api/v1/meus-projetos")
    checar(any(p["projeto_id"] == pid for p in r.json()),
           "o projeto criado APARECE no seletor de quem criou (vinculo automatico)",
           f"{[p['projeto_nome'] for p in r.json()]}")
    checar(
        db.query(UsuarioProjeto).filter_by(usuario_id=comum.id, projeto_id=pid).count() == 1,
        "o vinculo esta gravado no banco, uma vez",
    )

    r = cli.post("/api/v1/projetos", json={"cliente_nome": "Arcelor", "nome": "Revisoes 2026"})
    checar(r.status_code == 409, "projeto repetido no mesmo cliente e 409", r.text[:120])
    checar("Escolha-o na lista" in r.text, "e o 409 diz o que fazer", r.text[:120])

    r = cli.post("/api/v1/projetos", json={"cliente_nome": "  arcelor ", "nome": "Outro curso"})
    checar(r.status_code == 201 and r.json().get("cliente_id") == cid,
           "cliente novo com nome ja existente (ignorando caixa/espacos) e REUSADO, nao duplicado",
           r.text[:160])
    r = cli.get("/api/v1/clientes")
    checar(len(r.json()) == clientes_antes + 1,
           "so UM cliente novo nasceu nas duas chamadas", f"{clientes_antes} -> {len(r.json())}")

    r = cli.post("/api/v1/projetos", json={"cliente_id": cid, "nome": "Por id"})
    checar(r.status_code == 201, "criar por cliente_id existente funciona", r.text[:120])
    r = cli.post("/api/v1/projetos", json={"cliente_id": 999999, "nome": "X"})
    checar(r.status_code == 404, "cliente_id inexistente e 404", r.text[:120])
    r = cli.post("/api/v1/projetos", json={"nome": "Sem cliente"})
    checar(r.status_code == 422, "sem cliente nem nome de cliente e 422", r.text[:120])
    r = cli.post("/api/v1/projetos", json={"cliente_id": cid, "nome": "   "})
    checar(r.status_code == 422, "nome vazio e 422", r.text[:120])

    # --- O que CONTINUA so do Admin ----------------------------------------
    r = cli.patch(f"/api/v1/admin/clientes/{cid}", json={"is_active": False})
    checar(r.status_code == 403, "comum NAO desativa cliente (403) — desativar sumiria com o trabalho dos outros",
           str(r.status_code))
    r = cli.patch(f"/api/v1/admin/projetos/{pid}", json={"nome": "Renomeado"})
    checar(r.status_code == 403, "comum NAO renomeia projeto (403)", str(r.status_code))
    r = cli.post("/api/v1/admin/usuarios",
                 json={"email": "x@revvo.com.br", "senha": "Senha-forte-123", "role": "DI"})
    checar(r.status_code == 403, "comum NAO cria usuario (403)", str(r.status_code))

    # --- Auditoria: quem criou fica registrado -----------------------------
    trilha = db.query(LogAuditoria).filter_by(acao=AcaoAuditoria.PROJETO_CRIAR, usuario_id=comum.id).all()
    checar(len(trilha) >= 3, "cada projeto criado pelo comum tem linha de auditoria COM o id dele",
           f"{len(trilha)}")
    checar(db.query(LogAuditoria).filter_by(acao=AcaoAuditoria.CLIENTE_CRIAR, usuario_id=comum.id).count() == 1,
           "o cliente novo tem UMA linha de auditoria, do comum")

    # --- A tela consome (comentarios removidos: mencao em comentario nao e consumidor) ---
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(raiz, "app", "static", "app.js"), encoding="utf-8") as f:
        js = _re.sub(r"(?m)^\s*//.*$", " ", _re.sub(r"/\*.*?\*/", " ", f.read(), flags=_re.S))
    with open(os.path.join(raiz, "app", "static", "index.html"), encoding="utf-8") as f:
        html = f.read()
    checar("'/api/v1/projetos'" in js and "'/api/v1/clientes'" in js,
           "o app.js CHAMA /api/v1/projetos e /api/v1/clientes")
    checar('id="form-novo-projeto"' in html and 'id="btn-novo-projeto"' in html,
           "a tela de envio tem o formulario e o botao de novo projeto")
    checar("form-novo-projeto').addEventListener('submit'" in js,
           "o formulario esta LIGADO (submit) — botao criado e nunca ligado e a forma do FEAT-13")

    como(admin)


def teste_excluir_catalogo_vazio(db, cli, admin, comum) -> None:
    """
    Excluir cliente/projeto VAZIO (2026-09-08).

    Nasceu de um caso real: em 08/09 o responsavel achou no servidor um
    "ZZ TESTE - apagar" que ele nao criou, que ninguem usa, e que so podia ser
    desativado. A porta de entrada (revisor cria cliente digitando o nome, 07/09)
    nao tinha saida.

    Metade das checagens aqui e do que NAO pode ser apagado, e essa proporcao e
    deliberada: um DELETE de catalogo que erre para o lado permissivo apaga a
    GOL com 33 regras porque alguem clicou no lugar errado. O 409 tem de vir
    com a CONTAGEM, senao quem le nao sabe o que tirar primeiro.
    """
    from app.db.models import AcaoAuditoria, LogAuditoria

    class _Resposta:
        """Resposta de mentira para excecao virar FALHA NOMEADA."""

        def __init__(self, erro: Exception) -> None:
            self.status_code = 500
            self.text = f"{type(erro).__name__}: {erro}"

    def apagar(url: str):
        """
        `DELETE` que nunca deixa a excecao subir.

        Sem isto, a mutacao que remove a guarda de revisao faz o banco levantar
        `IntegrityError` (o `ondelete="RESTRICT"`), o TestClient repropaga, e o
        script MORRE antes de qualquer `checar` — exit 1 com zero `[FALHA]`.
        Medido nesta secao: duas das tres mutacoes eram acusadas so por
        traceback, que e a "mutacao meio-acusada" do M18 (2026-08-15). Agora a
        excecao chega como status 500 e a asercao a nomeia.
        """
        try:
            return cli.delete(url)
        except Exception as e:  # noqa: BLE001 - e exatamente o que se quer
            db.rollback()
            return _Resposta(e)

    secao("29. Excluir catalogo VAZIO (e recusar tudo o que nao esta vazio)")
    como(admin)

    # --- Cenario: um cliente de lixo, com um projeto vazio ----------------
    r = cli.post("/api/v1/admin/clientes", json={"nome": "ZZ LIXO - apagar"})
    lixo_id = r.json()["id"] if r.status_code == 201 else 0
    checar(lixo_id > 0, "cliente de lixo criado para o cenario", r.text[:120])
    r = cli.post("/api/v1/admin/projetos",
                 json={"cliente_id": lixo_id, "nome": "projeto vazio"})
    proj_vazio = r.json()["id"] if r.status_code == 201 else 0
    checar(proj_vazio > 0, "e um projeto vazio dentro dele", r.text[:120])

    # --- O que NAO pode ser apagado ---------------------------------------
    r = apagar("/api/v1/admin/clientes/999999")
    checar(r.status_code == 404, "cliente inexistente devolve 404", r.text[:120])
    r = apagar("/api/v1/admin/projetos/999999")
    checar(r.status_code == 404, "projeto inexistente devolve 404", r.text[:120])

    # Uma REGRA no cliente basta para recusar: e catalogo de verdade.
    r = cli.post("/api/v1/admin/regras", json={
        "cliente_id": lixo_id, "tipo": "Termo Proibido", "termo": "xyz",
        "recomendacao": "nao usar", "severidade": "Media",
    })
    checar(r.status_code == 201, "regra criada no cliente de lixo", r.text[:120])
    r = apagar(f"/api/v1/admin/clientes/{lixo_id}")
    checar(r.status_code == 409,
           "cliente COM regra e recusado com 409 — nao se apaga catalogo por "
           "clique errado", r.text[:160])
    checar("1 regra" in r.text,
           "e o 409 diz QUANTAS e de que tipo, para quem le saber o que tirar",
           r.text[:200])
    # Desmontagem pelo ORM, e nao por outro endpoint: o cenario precisa de
    # uma regra AUSENTE para o proximo bloco, e depender da forma da
    # resposta de `POST /regras` fez esta secao medir outra coisa na
    # primeira execucao — `regra_id` vinha vazio e a regra sobrevivia.
    from app.db.models import RegraEstilo as _R

    db.query(_R).filter_by(cliente_id=lixo_id).delete()
    db.commit()
    checar(db.query(_R).filter_by(cliente_id=lixo_id).count() == 0,
           "cenario desmontado: o cliente de lixo ficou sem regra")

    # --- 403: continua sendo do Admin --------------------------------------
    como(comum)
    r = apagar(f"/api/v1/admin/clientes/{lixo_id}")
    checar(r.status_code == 403, "usuario comum NAO apaga cliente (403)", r.text[:120])
    r = apagar(f"/api/v1/admin/projetos/{proj_vazio}")
    checar(r.status_code == 403, "nem projeto (403)", r.text[:120])
    como(admin)

    # --- 409 por REVISAO: o caso que mais importa -------------------------
    # O banco recusaria sozinho (`ondelete="RESTRICT"` em
    # `revisoes_scorm.projeto_id`), mas um IntegrityError vira 500 na tela. O
    # que se prova aqui e que a recusa e EXPLICADA antes de chegar ao banco.
    from app.db.models import RevisaoSCORM, StatusRevisao

    rev = RevisaoSCORM(
        usuario_id=admin.id, projeto_id=proj_vazio,
        nome_arquivo_original="x.zip", caminho_arquivo_temp="",
        status=StatusRevisao.CONCLUIDO,
    )
    db.add(rev)
    db.commit()
    r = apagar(f"/api/v1/admin/projetos/{proj_vazio}")
    checar(r.status_code == 409,
           "projeto COM revisao e recusado com 409, nao com 500 do banco",
           r.text[:160])
    checar("1 revisao" in r.text, "e o motivo nomeia a revisao", r.text[:200])
    r = apagar(f"/api/v1/admin/clientes/{lixo_id}")
    checar(r.status_code == 409,
           "e o CLIENTE tambem e recusado — a revisao pende do projeto dele, e "
           "contar so o que pende direto do cliente deixaria passar o caso "
           "que mais importa", r.text[:160])
    db.delete(rev)
    db.commit()

    # --- Agora vazio: 204, e o projeto sai junto pelo CASCADE -------------
    r = apagar(f"/api/v1/admin/clientes/{lixo_id}")
    checar(r.status_code == 204, "cliente VAZIO e apagado com 204", r.text[:160])
    from app.db.models import Cliente, ProjetoCurso

    db.expire_all()
    checar(db.get(Cliente, lixo_id) is None, "e ele sai do banco de verdade")
    checar(db.get(ProjetoCurso, proj_vazio) is None,
           "e o projeto vazio sai junto — por exclusao EXPLICITA no endpoint, "
           "porque `db.delete(cliente)` sozinho faz o ORM tentar anular "
           "`projetos_cursos.cliente_id`, que e NOT NULL")

    # --- A trilha registra, mesmo sem acao propria no enum ----------------
    logs = db.query(LogAuditoria).filter(
        LogAuditoria.acao == AcaoAuditoria.CLIENTE_EDITAR,
        LogAuditoria.recurso == f"cliente:{lixo_id}",
    ).all()
    checar(any((l.detalhe or "").startswith("EXCLUIDO") for l in logs),
           "a exclusao fica na trilha com o detalhe comecando por EXCLUIDO — "
           "uma acao propria no enum exigiria migracao que RECRIA "
           "logs_auditoria, e isso nao entra na vespera de um lancamento",
           str([(l.acao, (l.detalhe or '')[:40]) for l in logs]))

    # --- Projeto vazio sozinho: sai, e o CLIENTE fica ---------------------
    r = cli.post("/api/v1/admin/clientes", json={"nome": "ZZ LIXO 2"})
    c2 = r.json()["id"] if r.status_code == 201 else 0
    r = cli.post("/api/v1/admin/projetos", json={"cliente_id": c2, "nome": "p vazio"})
    p2 = r.json()["id"] if r.status_code == 201 else 0
    r = apagar(f"/api/v1/admin/projetos/{p2}")
    checar(r.status_code == 204, "projeto vazio sozinho e apagado", r.text[:160])
    db.expire_all()
    checar(db.get(ProjetoCurso, p2) is None, "e sai do banco")
    checar(db.get(Cliente, c2) is not None,
           "e o CLIENTE fica: apagar o cliente por causa de um projeto vazio "
           "seria apagar o que o resto da equipe usa")
    apagar(f"/api/v1/admin/clientes/{c2}")


def teste_regra_do_revisor(db, cli, admin, comum) -> None:
    """
    O revisor cadastra regra DO PROJETO dele (2026-09-08).

    Pedido do responsavel: *"quero que revisor possa cadastrar regra. NAO pode
    depender de mim."* Continuacao da decisao de 07/09 (quem revisa cria o
    projeto) para o caso que ele levantou: regra especifica daquele projeto.

    Metade das checagens e do que ele NAO pode fazer, e a proporcao e
    deliberada: uma regra de CLIENTE vale para os projetos de todo mundo, e
    deixar um revisor mexer nela desfaz o isolamento escolhido em 08/09.

    A verificacao mais forte da secao e a ultima: a regra criada por ele
    CHEGA A LISTA EFETIVA que o worker manda para a IA, e VENCE a do cliente
    para o mesmo termo. Sem ela, isto seria capacidade sem consumidor — uma
    regra que a tela aceita, o banco guarda e a revisao ignora.
    """
    from sqlalchemy import select

    from app.db.models import ProjetoCurso, RegraEstilo, UsuarioProjeto
    from app.services.regras import _obter_regras_ativas

    class _Falha:
        """Resposta de mentira: excecao vira status 500 e falha NOMEADA."""

        def __init__(self, erro: Exception) -> None:
            self.status_code = 500
            self.text = f"{type(erro).__name__}: {erro}"

        def json(self) -> dict:
            return {"detail": self.text}

    def req(metodo: str, url: str, **kw):
        """
        Requisicao que nunca deixa a excecao subir.

        Sem isto, a mutacao que faz a regra nascer no nivel do CLIENTE colide
        com o `UNIQUE` parcial `uq_regra_cliente_termo`, o banco levanta, o
        TestClient repropaga e o script MORRE antes de qualquer `checar` —
        exit 1 com zero [FALHA], que e a "mutacao meio-acusada" do M18. Aqui
        ela chega como 500 e a asercao a nomeia.
        """
        try:
            return getattr(cli, metodo)(url, **kw)
        except Exception as e:  # noqa: BLE001 - e exatamente o que se quer
            db.rollback()
            return _Falha(e)

    secao("30. Revisor cadastra regra do PROJETO dele (e nada alem)")

    # Cenario: um cliente com regra de CLIENTE, e um projeto vinculado ao comum.
    como(admin)
    r = cli.post("/api/v1/admin/clientes", json={"nome": "ZZ REGRA - cliente"})
    cid = r.json()["id"] if r.status_code == 201 else 0
    r = cli.post("/api/v1/admin/projetos", json={"cliente_id": cid, "nome": "curso A"})
    pid = r.json()["id"] if r.status_code == 201 else 0
    r = cli.post("/api/v1/admin/projetos", json={"cliente_id": cid, "nome": "curso B"})
    pid_alheio = r.json()["id"] if r.status_code == 201 else 0
    r = cli.post("/api/v1/admin/regras", json={
        "cliente_id": cid, "tipo": "Termo Proibido", "termo": "onboarding",
        "recomendacao": "usar 'integracao' (regra do cliente)",
        "severidade": "Media",
    })
    checar(r.status_code == 201, "cenario: regra de CLIENTE criada pelo Admin",
           r.text[:120])
    db.add(UsuarioProjeto(usuario_id=comum.id, projeto_id=pid))
    db.commit()
    checar(pid > 0 and pid_alheio > 0,
           "cenario: dois projetos, e o comum vinculado a UM deles")

    como(comum)

    # --- O que ele PODE ---------------------------------------------------
    r = req("get", f"/api/v1/projetos/{pid}/regras")
    checar(r.status_code == 200, "revisor LISTA as regras que valem no projeto dele",
           r.text[:160])
    niveis = {x["nivel"] for x in r.json()} if r.status_code == 200 else set()
    checar("cliente" in niveis and "casa" in niveis,
           "e a lista traz o NIVEL de cada uma (casa, cliente, projeto) — sem "
           "isso ele ve trinta linhas e nao sabe quais pode mexer",
           str(niveis))
    checar(all(not x["editavel"] for x in r.json() if x["nivel"] != "projeto"),
           "e nada de cliente ou casa vem marcado como editavel")

    r = req("post", f"/api/v1/projetos/{pid}/regras", json={
        "tipo": "Termo Preferencial", "termo": "onboarding",
        "recomendacao": "neste curso, manter 'onboarding' em ingles",
    })
    checar(r.status_code == 201, "revisor CRIA regra no projeto dele (201)",
           r.text[:200])
    nova = r.json() if r.status_code == 201 else {}
    regra_id = nova.get("id", 0) if isinstance(nova, dict) else 0
    checar(nova.get("nivel") == "projeto" and nova.get("editavel") is True,
           "e ela nasce no nivel do projeto, editavel por ele", str(nova))

    # A marca que INVERTE a precedencia nao esta ao alcance dele: ela existe
    # para o Admin proteger o padrao da casa CONTRA o projeto.
    if regra_id:
        obj = db.get(RegraEstilo, regra_id)
        db.refresh(obj)
        checar(obj.nao_negociavel is False,
               "e `nao_negociavel` nasce FALSO — a marca que inverte a "
               "precedencia continua sendo do Admin")
        checar(obj.cliente_id == cid,
               "e a regra guarda o cliente do projeto, para a precedencia do "
               "RF-014 funcionar")

    r = req("post", f"/api/v1/projetos/{pid}/regras", json={
        "tipo": "Termo Preferencial", "termo": "ONBOARDING",
        "recomendacao": "outra",
    })
    checar(r.status_code == 409,
           "termo repetido no MESMO projeto e recusado com 409 (ignorando "
           "caixa) — duas regras do mesmo termo iriam as duas para a IA",
           r.text[:160])

    # --- O que ele NAO pode -----------------------------------------------
    r = req("get", f"/api/v1/projetos/{pid_alheio}/regras")
    checar(r.status_code == 404,
           "projeto SEM vinculo devolve 404 na listagem — nunca 403, que "
           "confirmaria a existencia", r.text[:120])
    r = req("post", f"/api/v1/projetos/{pid_alheio}/regras", json={
        "tipo": "Termo Proibido", "termo": "x", "recomendacao": "y",
    })
    checar(r.status_code == 404, "e 404 ao tentar criar nele", r.text[:120])

    # A regra do CLIENTE nao esta ao alcance dele: ela vale para os projetos
    # de outras pessoas.
    regra_cliente = db.execute(
        select(RegraEstilo).where(
            RegraEstilo.cliente_id == cid, RegraEstilo.projeto_id.is_(None)
        )
    ).scalars().first()
    r = req("delete", f"/api/v1/projetos/{pid}/regras/{regra_cliente.id}")
    checar(r.status_code == 404,
           "revisor NAO desativa regra do CLIENTE pelo endpoint do projeto — "
           "ela vale para os projetos de todo mundo", r.text[:160])
    db.refresh(regra_cliente)
    checar(regra_cliente.is_active is True, "e ela continua ativa no banco")

    # --- O ELO: a regra dele CHEGA ao pedido da IA, e VENCE a do cliente ---
    efetivas = _obter_regras_ativas(db, projeto_id=pid, cliente_id=cid)
    termos = {x["termo"].lower(): x for x in efetivas}
    checar("onboarding" in termos,
           "a regra criada pelo revisor esta na lista EFETIVA que vai para a "
           "IA — senao seria capacidade sem consumidor: a tela aceita, o banco "
           "guarda e a revisao ignora", str(list(termos)[:6]))
    checar("ingles" in (termos.get("onboarding", {}).get("recomendacao", "")),
           "e ela VENCE a do cliente para o mesmo termo (precedencia do "
           "RF-014: projeto vence cliente)",
           str(termos.get("onboarding")))

    # --- Desativar: 204, e sai da lista efetiva ---------------------------
    if regra_id:
        r = req("delete", f"/api/v1/projetos/{pid}/regras/{regra_id}")
        checar(r.status_code == 204, "revisor DESATIVA a regra dele (204)",
               r.text[:160])
        db.expire_all()
        obj = db.get(RegraEstilo, regra_id)
        checar(obj is not None and obj.is_active is False,
               "e ela e DESATIVADA, nao apagada — o catalogo e a explicacao "
               "viva de por que uma revisao apontou o que apontou")
        depois = {x["termo"].lower() for x in
                  _obter_regras_ativas(db, projeto_id=pid, cliente_id=cid)}
        checar("onboarding" in depois,
               "e o termo volta a valer pela regra do CLIENTE, que nunca foi "
               "tocada", str(list(depois)[:6]))

    # Limpeza do cenario, pelo ORM (o cliente tem regra e nao seria apagavel).
    como(admin)
    db.query(RegraEstilo).filter_by(cliente_id=cid).delete()
    db.query(UsuarioProjeto).filter_by(projeto_id=pid).delete()
    db.query(ProjetoCurso).filter_by(cliente_id=cid).delete()
    db.commit()


def teste_revogar_sessoes(db, cli, admin, comum, usuario_id: int) -> None:
    """
    EST-1 (2026-09-01): a alavanca proporcional contra token vazado.

    A alavanca que ja existia — desativar a conta — funciona e derruba a
    pessoa junto com o atacante: ela fica sem trabalhar ate alguem reativar.
    Numa SUSPEITA (notebook perdido, sessao aberta num computador
    emprestado) o custo de agir era alto demais para o tamanho da suspeita, e
    o resultado previsivel e ninguem agir. Aqui as sessoes caem, a conta
    continua ativa, a pessoa entra de novo.

    O que esta secao trava, e por que cada uma:

    - **o endpoint GRAVA o corte e responde 200** — sem gravacao nada
      acontece na proxima requisicao, e o botao seria enfeite;
    - **a conta continua ATIVA** — e a diferenca inteira contra desativar;
    - **redefinir a senha de alguem TAMBEM revoga**, e uma edicao SEM senha
      NAO revoga — as duas metades: a primeira e o fluxo real de conta
      comprometida, a segunda impede que trocar o papel de alguem deslogue a
      pessoa sem motivo;
    - **a trilha tem acao PROPRIA** (`sessao.revogar`): com `usuario.editar`
      ela diria so "alguem mexeu neste usuario", e quem investiga precisa de
      "as sessoes desta pessoa cairam as 14h03";
    - **usuario comum nao revoga** — seria negacao de servico de um clique;
    - **a TELA chama o endpoint** — capacidade sem consumidor passa por toda
      assercao de API, e o `GET /revisoes` ficou dois meses assim.
    """
    secao("17. EST-1: derrubar sessoes abertas de um usuario")

    from app.db.models import AcaoAuditoria, LogAuditoria, Usuario

    u = db.get(Usuario, usuario_id)
    u.sessoes_revogadas_em = None
    db.commit()

    antes = db.query(LogAuditoria).filter(
        LogAuditoria.acao == AcaoAuditoria.SESSAO_REVOGAR).count()

    r = cli.post(f"/api/v1/admin/usuarios/{usuario_id}/revogar-sessoes")
    checar(r.status_code == 200, "POST .../revogar-sessoes responde 200",
           f"{r.status_code}: {r.text[:160]}")

    db.expire_all()
    u = db.get(Usuario, usuario_id)
    checar(u.sessoes_revogadas_em is not None,
           "e GRAVA o instante do corte — sem gravar, nada acontece na "
           "proxima requisicao e o botao seria enfeite")
    checar(u.is_active is True,
           "e a conta continua ATIVA — e a diferenca inteira contra "
           "desativar o usuario, que derruba a pessoa junto com o atacante")

    depois = db.query(LogAuditoria).filter(
        LogAuditoria.acao == AcaoAuditoria.SESSAO_REVOGAR).count()
    checar(depois == antes + 1,
           "a revogacao deixa UM registro com acao PROPRIA (sessao.revogar)",
           f"antes={antes} depois={depois}")
    log = (db.query(LogAuditoria)
             .filter(LogAuditoria.acao == AcaoAuditoria.SESSAO_REVOGAR)
             .order_by(LogAuditoria.id.desc()).first())
    checar(log is not None and log.recurso == f"usuario:{usuario_id}",
           "apontando o usuario alvo",
           f"recurso={getattr(log, 'recurso', None)!r}")

    # Redefinir a senha de terceiro tambem revoga — o fluxo real.
    u = db.get(Usuario, usuario_id)
    u.sessoes_revogadas_em = None
    db.commit()
    r = cli.patch(f"/api/v1/admin/usuarios/{usuario_id}",
                  json={"senha": "RedefinidaPeloAdmin!2026"})
    checar(r.status_code == 200, "o Admin redefine a senha de outra pessoa",
           f"{r.status_code}: {r.text[:160]}")
    db.expire_all()
    u = db.get(Usuario, usuario_id)
    checar(u.sessoes_revogadas_em is not None,
           "e a redefinicao TAMBEM revoga as sessoes dela — e o fluxo de "
           "conta comprometida, e ate 2026-09-01 nao alcancava quem ja "
           "estava dentro")

    # E a metade oposta: edicao SEM senha nao revoga de carona.
    u = db.get(Usuario, usuario_id)
    u.sessoes_revogadas_em = None
    db.commit()
    r = cli.patch(f"/api/v1/admin/usuarios/{usuario_id}", json={"role": "DI"})
    db.expire_all()
    u = db.get(Usuario, usuario_id)
    checar(u.sessoes_revogadas_em is None,
           "e uma edicao SEM senha nao revoga de carona — trocar o papel de "
           "alguem deslogaria a pessoa sem motivo",
           f"revogadas_em={u.sessoes_revogadas_em!r} (patch: {r.status_code})")

    # 404 e nao 500, nem 200 mudo dizendo que revogou o que nao existe.
    r = cli.post("/api/v1/admin/usuarios/999999/revogar-sessoes")
    checar(r.status_code == 404,
           "usuario inexistente e 404 — nao 500, nem 200 mudo",
           f"veio {r.status_code}")

    # Usuario comum nao revoga: seria negacao de servico de um clique.
    como(comum)
    try:
        r = cli.post(f"/api/v1/admin/usuarios/{usuario_id}/revogar-sessoes")
        checar(r.status_code == 403,
               "usuario COMUM nao revoga sessao de ninguem (403) — seria uma "
               "negacao de servico de um clique", f"veio {r.status_code}")
    finally:
        como(admin)

    # E a tela chama. Sem isto, o endpoint existiria e ninguem o alcancaria.
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(raiz, "app", "static", "app.js"),
              encoding="utf-8") as f:
        js = f.read()
    checar("revogar-sessoes" in js,
           "o app.js CHAMA /revogar-sessoes — endpoint sem chamador nao "
           "aparece em verificacao de API nenhuma")
    # A asercao ingenua aqui era `"derrubar sess" in js`, e ela passou VERDE
    # sob mutacao (M31, 2026-09-01): tirar o botao do `append` deixa o objeto
    # sendo CRIADO, com texto e listener, e nunca chegando ao DOM. O arquivo
    # continua contendo a string e o usuario nunca ve o botao — que e a forma
    # exata do "capacidade sem consumidor" que esta secao existe para impedir.
    # O que se exige agora e o ELO: criado E anexado.
    criado = re.search(r"btnSessoes\s*=\s*document\.createElement", js)
    anexado = re.search(r"append\([^)]*btnSessoes", js)
    checar(
        criado is not None and anexado is not None,
        "e o botao e criado E ANEXADO — criar sem anexar deixa a string no "
        "arquivo e o botao fora da tela, que foi como a mutacao M31 passou "
        "verde",
        f"criado={criado is not None} anexado={anexado is not None}",
    )

    u = db.get(Usuario, usuario_id)
    u.sessoes_revogadas_em = None
    db.commit()


# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 70)
    print("TESTE DO CADASTRO ADMINISTRATIVO (P1.6 — as 5 fatias) — CUSTO ZERO")
    print("=" * 70)

    db, cli, admin, comum = montar()
    try:
        cliente_id = teste_clientes(db, cli)
        projeto_id = teste_projetos(db, cli, cliente_id)
        teste_edicao(db, cli, cliente_id, projeto_id)
        teste_permissao(cli, admin, comum)
        teste_desativar_cliente(db, cli, admin, cliente_id, projeto_id)
        teste_auditoria(db)
        usuario_id = teste_usuarios(db, cli)
        teste_travas(db, cli, admin, usuario_id)
        teste_senha_e_auditoria(db, cli, usuario_id)
        teste_vinculos(db, cli, admin, usuario_id, projeto_id)
        teste_permissao_usuarios(cli, admin, comum)
        teste_revogar_sessoes(db, cli, admin, comum, usuario_id)
        teste_regras_niveis(db, cli, cliente_id, projeto_id)
        teste_regras_precedencia_igual_worker(db, cli, projeto_id)
        teste_regras_nao_negociavel(db, cli, cliente_id)
        teste_regras_edicao(db, cli, cliente_id)
        teste_regras_duplicidade(db, cli, cliente_id)
        teste_regras_permissao(cli, admin, comum)
        teste_criterios_campo_a_campo(db, cli, cliente_id, projeto_id)
        teste_criterios_igual_worker(db, cli, projeto_id)
        teste_criterios_upsert(db, cli, cliente_id)
        teste_categorias(db, cli, cliente_id, projeto_id)
        teste_criterios_desativar(db, cli, cliente_id, projeto_id)
        teste_criterios_permissao(cli, admin, comum)
        guia_id = teste_guias_upload(db, cli, cliente_id)
        teste_candidatas_decisao(db, cli, admin, guia_id)
        teste_guias_extracao_protegida(db, cli, guia_id)
        teste_guias_auditoria_e_permissao(db, cli, admin, comum, guia_id)
        teste_config_ia(db, cli, admin, comum)
        teste_projeto_self_service(db, cli, admin, comum)
        teste_excluir_catalogo_vazio(db, cli, admin, comum)
        teste_regra_do_revisor(db, cli, admin, comum)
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
