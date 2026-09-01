"""
scripts/testar_rotas.py
=======================

Chama TODA rota GET da API e exige que nenhuma devolva 5xx — custo zero.

    python -m scripts.testar_rotas

Por que este script existe
--------------------------
Em 2026-07-31, ao subir o sistema, `GET /api/v1/revisoes` devolveu **500**:
`NameError: name 'e_admin' is not defined`. Uma refatoracao trocou a
comparacao de papel por uma funcao e o import ficou faltando num arquivo.

As 508 verificacoes existentes passaram. Nenhuma delas chamava aquele
endpoint — e `import app.main`, que a CI ja fazia, valida a sintaxe do modulo,
nao o corpo das funcoes. O erro so aparece quando a linha executa.

Este script fecha essa lacuna pelo caminho mais barato possivel: descobre as
rotas GET no proprio app (nao numa lista escrita a mao, que envelheceria) e
chama cada uma com um usuario Admin e com um usuario comum, exigindo que a
resposta nao seja 5xx.

O que ele NAO e
---------------
Nao e teste de comportamento: nao verifica se o conteudo da resposta esta
certo — para isso existem os testes por assunto (`testar_admin`,
`testar_custos`, `testar_edicao`...). Aqui a pergunta e uma so, e vale para
toda rota: **ela executa sem estourar?**

404 e 403 sao respostas VALIDAS aqui: significam "existe e decidiu recusar".
Quem falha e o 500 — o unico codigo que sempre indica defeito nosso.

Segunda pergunta, acrescentada com o SEG-4
------------------------------------------
Os cabecalhos de defesa (`Content-Security-Policy`, `nosniff`,
`X-Frame-Options`, `Referrer-Policy`) vem de um middleware, e middleware e
justamente o lugar onde "vale para tudo" pode virar "vale para quase tudo" sem
ninguem notar: basta uma rota devolver a resposta por um caminho que o
middleware nao cubra (arquivo estatico, `FileResponse` de download, resposta
montada por handler de excecao). Aqui ja existe a varredura de TODA rota GET —
entao conferir o cabecalho em cada uma custa zero e fecha essa lacuna.

O detalhamento de cada diretiva fica no `testar_auth.py`; a pergunta desta
suite continua sendo de COBERTURA, nao de conteudo: saiu em todas?
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# O AMBIENTE E FIXADO ANTES DE IMPORTAR `app`, e nao e conveniencia.
#
# Este script ficou VERMELHO SO NA CI em 2026-09-01, e o motivo e a armadilha do
# `testar_parecer` outra vez (a quinta): metade da configuracao e lida no
# import, e o `.env` da maquina de quem programa tem tabela de precos enquanto
# a CI nao tem. Sem preco, `pior_caso_por_revisao()` devolve NAO ESTIMAVEL
# (`usd is None`) — o estado que o A6 criou de proposito — e o
# `GET /admin/custos` estourava 500 no `round()`. O defeito era REAL e so a CI
# o via, porque so ela roda sem `.env`.
#
# **Os dois valores sao fixados de proposito, e um deles NAO tem preco.**
# `IA_PRECOS_USD` com um modelo conhecido faz o caminho normal ser exercitado;
# `IA_TEXTO_MODELO` apontando para um modelo FORA da tabela faz o caminho do
# NAO ESTIMAVEL ser exercitado — que e justamente o que a CI pegou e a maquina
# local nunca via. Fixar so o primeiro consertaria o vermelho e apagaria a
# unica prova que existia do segundo.
os.environ["IA_PRECOS_USD"] = (
    '{"claude-sonnet-5": {"entrada": 3.0, "saida": 15.0}}'
)
os.environ["IA_TEXTO_MODELO"] = "modelo-sem-preco-de-proposito"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.api.dependencies import get_current_active_user  # noqa: E402
from app.db.database import Base, get_db  # noqa: E402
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
from app.main import app  # noqa: E402

_ok = 0
_falhas: list[str] = []

# Cabecalhos que o middleware do SEG-4 promete em TODA resposta. Guardados aqui
# como (nome, valor esperado); `None` significa "basta existir e nao estar
# vazio" — e o caso da CSP, cujo conteudo e verificado no `testar_auth.py`.
_CABECALHOS_ESPERADOS: tuple[tuple[str, str | None], ...] = (
    ("Content-Security-Policy", None),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    # Acrescentado em 2026-08-04, na auditoria: o SEG-7 partiu a tela em dois
    # arquivos (HTML + app.js) e nenhum tinha `Cache-Control`. Sem ele o
    # navegador pode servir do cache SEM revalidar, e a combinacao "HTML novo com
    # JS velho" falha em silencio — funcao que "nao existe", campo que a tela
    # ignora, botao que nao responde, nada no servidor.
    # `private` acrescentado em 2026-08-05: este middleware SOBRESCREVE o
    # cabecalho, e a rota que serve o print das telas declarava
    # `private, max-age=3600` -- que estava sendo apagado em silencio desde a
    # entrada do `no-cache`. Toda resposta deste sistema e conteudo de cliente,
    # entao a correcao foi no valor global e nao em excetuar aquela rota.
    ("Cache-Control", "no-cache, private"),
)

# Valores plausiveis para os parametros de caminho. Precisam existir no banco
# de teste: com id inexistente toda rota devolveria 404 e o corpo da funcao
# nunca rodaria — o teste passaria sem testar nada.
_VALORES = {
    "revisao_id": "1",
    "apontamento_id": "1",
    "cliente_id": "1",
    "projeto_id": "1",
    "usuario_id": "1",
    "regra_id": "1",
    "criterio_id": "1",
    "guia_id": "1",
    "candidata_id": "1",
}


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


def montar():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    admin = Usuario(email="admin@revvo.com.br", senha_hash="x",
                    role=RoleUsuario.ADMIN_GLOBAL, is_active=True)
    comum = Usuario(email="di@revvo.com.br", senha_hash="x",
                    role=RoleUsuario.DI, is_active=True)
    db.add_all([admin, comum])
    cliente = Cliente(nome="Cliente")
    db.add(cliente)
    db.flush()
    projeto = ProjetoCurso(nome="Curso", cliente_id=cliente.id)
    db.add(projeto)
    db.flush()
    db.add(UsuarioProjeto(usuario_id=comum.id, projeto_id=projeto.id))
    revisao = RevisaoSCORM(
        usuario_id=comum.id, projeto_id=projeto.id,
        nome_arquivo_original="curso.zip", caminho_arquivo_temp="/tmp/c.zip",
        status=StatusRevisao.CONCLUIDO,
    )
    db.add(revisao)
    db.flush()
    db.add(Apontamento(
        revisao_id=revisao.id, arquivo="index.html", trecho_original="x",
        sugestao="y", justificativa="j",
        categoria=CategoriaApontamento.ORTOGRAFIA,
        severidade=SeveridadeApontamento.MEDIA, grupo_ocorrencia="g",
    ))

    # --- Segundo projeto, de OUTRO cliente, SEM vinculo com o usuario comum ---
    # Existe para o ARQ-2 (achado V.3): sem um projeto que o comum NAO pode ver,
    # um filtro de visibilidade quebrado passaria verde — tudo que existe seria
    # visivel para todos e nenhuma assercao notaria.
    outro_cliente = Cliente(nome="Outro Cliente")
    db.add(outro_cliente)
    db.flush()
    alheio = ProjetoCurso(nome="Curso Alheio", cliente_id=outro_cliente.id)
    db.add(alheio)
    db.flush()
    db.add(RevisaoSCORM(
        usuario_id=admin.id, projeto_id=alheio.id,
        nome_arquivo_original="alheio.zip", caminho_arquivo_temp="/tmp/a.zip",
        status=StatusRevisao.CONCLUIDO,
    ))
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    return db, TestClient(app), admin, comum


def rotas_get() -> list[str]:
    """
    Rotas GET descobertas no proprio app.

    Lidas do `app.routes` de proposito: uma lista escrita a mao envelheceria
    no dia em que alguem acrescentasse um endpoint — e o endpoint novo e
    justamente o mais provavel de ter import faltando.
    """
    # Lidas do ESQUEMA OpenAPI, nao de `app.routes`. Motivo pratico: nesta
    # versao do FastAPI, `include_router` embrulha as rotas num
    # `_IncludedRouter` que nao expoe `.routes` — a primeira versao deste
    # script varria `app.routes`, encontrava ZERO rotas e passava com zero
    # verificacoes. Teste que nao testa nada e pior que teste nenhum, porque
    # da impressao de cobertura. O esquema OpenAPI e contrato publico e nao
    # muda com o detalhe interno da biblioteca.
    achadas: list[str] = []
    for caminho, metodos in app.openapi()["paths"].items():
        if "get" not in metodos or not caminho.startswith("/api/"):
            continue
        concreto = caminho
        for nome, valor in _VALORES.items():
            concreto = concreto.replace("{" + nome + "}", valor)
        if "{" in concreto:      # parametro que nao sabemos preencher
            continue
        achadas.append(concreto)

    if not achadas:
        # Falha alto em vez de "0 verificacoes passaram".
        raise SystemExit(
            "ERRO: nenhuma rota GET encontrada no esquema OpenAPI — a varredura "
            "quebrou. Corrija antes de confiar neste teste."
        )
    return sorted(set(achadas))


def main() -> int:
    print("=" * 70)
    print("TODA ROTA GET EXECUTA SEM 5xx — CUSTO ZERO")
    print("=" * 70)

    db, cli, admin, comum = montar()
    # Rotas em que cada cabecalho de defesa faltou (ou veio com valor errado).
    # Acumular e reportar UMA vez por cabecalho, em vez de uma verificacao por
    # rota, mantem a saida legivel: 34 linhas iguais dizendo "faltou CSP" nao
    # informam mais que uma linha com a lista das 34.
    ausentes: dict[str, list[str]] = {nome: [] for nome, _ in _CABECALHOS_ESPERADOS}
    respostas_conferidas = 0

    try:
        rotas = rotas_get()
        print(f"\n{len(rotas)} rota(s) GET descoberta(s) no app.\n")

        for papel, usuario in (("Admin", admin), ("comum", comum)):
            print(f"--- como usuario {papel} " + "-" * (44 - len(papel)))
            app.dependency_overrides[get_current_active_user] = lambda u=usuario: u
            for caminho in rotas:
                try:
                    r = cli.get(caminho)
                    codigo = r.status_code
                except Exception as e:  # noqa: BLE001 — excecao aqui E o defeito
                    checar(False, f"{caminho}", f"estourou: {type(e).__name__}: {e}")
                    continue
                # 404/403/422 sao decisoes legitimas; 5xx e defeito nosso.
                checar(codigo < 500, f"{caminho} -> {codigo}",
                       f"5xx indica defeito no corpo da funcao")

                respostas_conferidas += 1
                for nome, esperado in _CABECALHOS_ESPERADOS:
                    veio = r.headers.get(nome)
                    if not veio or (esperado is not None and veio != esperado):
                        ausentes[nome].append(f"{caminho} ({papel}, {codigo})")
            print()

        # --- ARQ-2 / achado V.3: a tela e a API respondem igual? ------------
        #
        # A regra de visibilidade agora vive em UM lugar
        # (`permissoes.restringir_aos_projetos_visiveis`). Antes de 2026-08-04
        # ela estava reimplementada inline nos dois endpoints de listagem, e o
        # risco nao era estetico: uma mudanca de politica aplicada num lugar so
        # faria a TELA mostrar linha que a rota de detalhe recusa com 404 — ou,
        # na direcao pior, mostrar o que nao devia.
        #
        # Estas verificacoes exigem que as tres respostas concordem: o seletor de
        # projetos, a lista de revisoes e a rota de detalhe.
        print("--- visibilidade: seletor, lista e detalhe concordam (ARQ-2) " + "-" * 6)

        app.dependency_overrides[get_current_active_user] = lambda: comum
        projetos = cli.get("/api/v1/meus-projetos").json()
        nomes_visiveis = {p["projeto_nome"] for p in projetos}
        checar(nomes_visiveis == {"Curso"},
               "seletor do comum traz so o projeto vinculado",
               f"veio {sorted(nomes_visiveis)}")

        revs = cli.get("/api/v1/revisoes").json()
        arquivos = {r["nome_arquivo_original"] for r in revs}
        checar(arquivos == {"curso.zip"},
               "lista de revisoes do comum nao traz a do projeto alheio",
               f"veio {sorted(arquivos)}")

        # A concordancia que interessa: nenhum projeto aparece numa listagem e e
        # negado na outra.
        projetos_das_revisoes = {r["projeto_id"] for r in revs}
        ids_visiveis = {p["projeto_id"] for p in projetos}
        checar(projetos_das_revisoes <= ids_visiveis,
               "toda revisao listada pertence a projeto que o seletor mostra",
               f"revisoes de {sorted(projetos_das_revisoes)}, "
               f"seletor mostra {sorted(ids_visiveis)}")

        app.dependency_overrides[get_current_active_user] = lambda: admin
        projetos_admin = cli.get("/api/v1/meus-projetos").json()
        revs_admin = cli.get("/api/v1/revisoes").json()
        checar(len(projetos_admin) == 2,
               "AdminGlobal ve os dois projetos (a regra nao virou deny-para-todos)",
               f"veio {len(projetos_admin)}")
        checar(len(revs_admin) == 2,
               "AdminGlobal ve as duas revisoes",
               f"veio {len(revs_admin)}")
        checar(len(revs_admin) > len(revs),
               "a diferenca entre admin e comum EXISTE — se as duas listas fossem "
               "iguais, o filtro poderia estar desligado e nada acusaria")

        print("--- cabecalhos de defesa (SEG-4) " + "-" * 33)
        for nome, esperado in _CABECALHOS_ESPERADOS:
            faltando = ausentes[nome]
            alvo = f"= {esperado}" if esperado else "presente"
            checar(
                not faltando,
                f"{nome} {alvo} nas {respostas_conferidas} respostas",
                f"faltou em {len(faltando)}: " + ", ".join(faltando[:5]),
            )
        print()
    finally:
        app.dependency_overrides.clear()
        db.close()

    print("=" * 70)
    if _falhas:
        print(f"{len(_falhas)} FALHA(S) de {_ok + len(_falhas)}:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM "
          f"({respostas_conferidas} chamadas sem 5xx + cabecalhos de defesa).")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
