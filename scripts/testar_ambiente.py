"""
scripts/testar_ambiente.py
==========================

M19 — ambiente explicito, validacao de startup, `release=` e `req=` no log,
e `/docs` fechado fora de dev. Custo zero, sem rede paga.

    python -m scripts.testar_ambiente

Por que este teste existe
-------------------------
Conferido no codigo antes do M19: nao havia validacao NENHUMA no boot. O caso
mais caro: `SECRET_KEY` ausente virava chave efemera POR PROCESSO com um
`warnings.warn` — em producao, API e worker subiriam com chaves diferentes e
todo token seria invalido entre processos, um sintoma incompreensivel de fora.
`/docs`, `/redoc` e `/openapi.json` eram publicos incondicionalmente, e o
`req=` do envelope de log existia sem nenhum chamador na API.

A regra testada e a assimetria do MOD-1: ausencia e estado legitimo (dev),
valor errado e engano que precisa aparecer (recusa), e fora de dev o processo
NAO sobe com configuracao quebrada — com a lista INTEIRA de problemas, nao so
o primeiro.

Disciplina de ambiente (a armadilha do `testar_parecer`): toda variavel
mexida aqui e salva e restaurada no `finally`. Este teste nao pode afirmar o
estado do `.env` de quem roda.
"""

import asyncio
import logging
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


# Variaveis que as secoes abaixo mexem. Salvas ANTES de qualquer secao e
# restauradas no fim — inclusive quando uma checagem falha no meio.
_VARIAVEIS = (
    "APP_ENV", "SECRET_KEY", "DATABASE_URL", "CELERY_BROKER_URL",
    "IA_PRECOS_USD", "RELEASE_ID",
)


def _definir(**valores) -> None:
    """Define/limpa variaveis: valor None remove a variavel."""
    for nome, valor in valores.items():
        if valor is None:
            os.environ.pop(nome, None)
        else:
            os.environ[nome] = valor


def teste_valor_do_ambiente() -> None:
    print("\n1. APP_ENV: ausencia e legitima, valor errado aparece (MOD-1)")
    from app.core import ambiente as amb

    _definir(APP_ENV=None)
    checar(amb.ambiente() == "dev" and amb.e_dev(),
           "APP_ENV ausente = dev (ausencia e estado legitimo)")
    amb.validar_startup()
    checar(True, "e em dev a validacao nao impede a maquina de subir")

    _definir(APP_ENV="  Producao  ")
    checar(amb.ambiente() == "producao",
           "caixa e espacos nao mudam o ambiente declarado")

    _definir(APP_ENV="prod")
    try:
        amb.ambiente()
        checar(False, "APP_ENV desconhecido ('prod') e RECUSADO")
    except RuntimeError as e:
        checar("prod" in str(e) and "dev" in str(e),
               "APP_ENV desconhecido ('prod') e RECUSADO, dizendo os validos",
               str(e))
    # E a recusa vale tambem dentro da validacao (nao so na leitura direta).
    try:
        amb.validar_startup()
        checar(False, "validar_startup tambem recusa o valor desconhecido")
    except RuntimeError:
        checar(True, "validar_startup tambem recusa o valor desconhecido")


def teste_validacao_fora_de_dev() -> None:
    print("\n2. Fora de dev: recusa subir, com a lista INTEIRA")
    from app.core import ambiente as amb

    # Tudo errado de uma vez: SECRET_KEY curta, banco SQLite, Redis numa
    # porta fechada, tabela de precos vazia (qualquer modelo resolvido fica
    # sem preco — o que torna a checagem independente do banco da maquina).
    _definir(
        APP_ENV="producao",
        SECRET_KEY="curta",
        DATABASE_URL="sqlite:///./x.db",
        CELERY_BROKER_URL="redis://127.0.0.1:9/0",
        IA_PRECOS_USD="{}",
    )
    try:
        amb.validar_startup()
        checar(False, "producao com configuracao quebrada NAO sobe")
        return
    except RuntimeError as e:
        texto = str(e)
    checar(True, "producao com configuracao quebrada NAO sobe")
    checar("SECRET_KEY" in texto and "fraca" in texto,
           "a recusa nomeia a SECRET_KEY fraca", texto[:300])
    checar("SQLite" in texto,
           "a recusa nomeia o banco SQLite", texto[:300])
    checar("Redis" in texto,
           "a recusa nomeia o Redis inalcancavel", texto[:300])
    checar("IA_PRECOS_USD" in texto,
           "a recusa nomeia o modelo sem preco (o freio do OPS-1 pararia de "
           "contar o gasto)", texto[:300])
    checar(texto.count("\n- ") >= 4,
           "a lista vem INTEIRA — quem configura um servidor conserta tudo "
           "de uma vez, nao um item por tentativa de boot",
           f"{texto.count(chr(10) + '- ')} item(ns): {texto[:300]}")

    # Homolog valida igual: banco de mentira em homolog vira surpresa no
    # corte de producao — e o motivo de os dois ambientes usarem o mesmo motor.
    _definir(APP_ENV="homolog")
    try:
        amb.validar_startup()
        checar(False, "homolog valida como producao")
    except RuntimeError:
        checar(True, "homolog valida como producao")

    # Consertar um item o REMOVE da lista (a checagem le o ambiente, nao um
    # cache): SECRET_KEY forte deixa de aparecer.
    _definir(APP_ENV="producao", SECRET_KEY="a" * 64)
    try:
        amb.validar_startup()
        checar(False, "ainda ha problemas (banco/redis/preco) — segue recusando")
    except RuntimeError as e:
        checar("SECRET_KEY" not in str(e),
               "SECRET_KEY forte sai da lista (o conserto e reconhecido)",
               str(e)[:300])

    # SECRET_KEY AUSENTE (nao so fraca): e o caso da chave efemera por
    # processo — o pior sintoma do M19.
    _definir(SECRET_KEY=None)
    try:
        amb.validar_startup()
        checar(False, "SECRET_KEY ausente e recusada fora de dev")
    except RuntimeError as e:
        checar("SECRET_KEY ausente" in str(e) and "efemera" in str(e),
               "SECRET_KEY ausente e recusada, explicando a chave efemera "
               "por processo", str(e)[:300])

    # E o mesmo cenario quebrado em DEV nao levanta: validacao de startup
    # nao pode impedir a maquina de desenvolvimento de subir.
    _definir(APP_ENV=None)
    amb.validar_startup()
    checar(True, "os MESMOS problemas em dev degradam com aviso, nao recusa")

    # Banco nao-SQLite inalcancavel tambem aparece (aqui, o proprio driver
    # ausente e a prova de inalcancavel — e sera o erro real de um deploy
    # sem psycopg instalado).
    _definir(APP_ENV="producao",
             DATABASE_URL="postgresql+psycopg2://x:x@127.0.0.1:9/x")
    try:
        amb.validar_startup()
        checar(False, "banco Postgres inalcancavel e recusado")
    except RuntimeError as e:
        checar("Banco inalcancavel" in str(e),
               "banco Postgres inalcancavel e recusado, com o erro original",
               str(e)[:300])


def teste_release_no_log() -> None:
    print("\n3. `release=` no envelope do log")
    from app.core import log as mod_log

    registro = logging.LogRecord(
        "teste.ambiente", logging.INFO, __file__, 1, "mensagem", (), None
    )
    formatador = mod_log.FormatadorEstruturado()

    release_anterior = mod_log._RELEASE
    try:
        # Deploy define RELEASE_ID -> e o que sai, sem consultar git.
        _definir(RELEASE_ID="abc1234")
        mod_log._RELEASE = ""
        mod_log._RELEASE = mod_log._descobrir_release()
        linha = formatador.format(registro)
        checar("release=abc1234" in linha,
               "RELEASE_ID definido aparece em toda linha", linha)

        # Sem RELEASE_ID, o fallback e o commit curto do git — nesta maquina
        # o repositorio existe, entao o campo vem preenchido.
        _definir(RELEASE_ID=None)
        mod_log._RELEASE = mod_log._descobrir_release()
        linha = formatador.format(registro)
        checar("release=" in linha and len(mod_log._RELEASE) >= 6,
               "sem RELEASE_ID, o commit curto do git preenche o campo",
               linha)

        # Sem release nenhum, a linha sai SEM o campo — release= vazio seria
        # afirmacao de versao que ninguem fez.
        mod_log._RELEASE = ""
        linha = formatador.format(registro)
        checar("release=" not in linha,
               "sem release conhecido, o campo nao sai vazio nem inventado")
    finally:
        mod_log._RELEASE = release_anterior


def teste_middleware_de_requisicao() -> None:
    print("\n4. O `req=` ganha o chamador que nunca teve")
    from app.core import log as mod_log

    vistos: list[str] = []

    async def app_de_teste(scope, receive, send):
        vistos.append(mod_log.contexto_atual()["req"])

    middleware = mod_log.ContextoDeRequisicao(app_de_teste)

    async def _uma_requisicao():
        await middleware({"type": "http"}, None, None)

    asyncio.run(_uma_requisicao())
    asyncio.run(_uma_requisicao())
    checar(len(vistos) == 2 and vistos[0] and vistos[1],
           "cada requisicao HTTP entra com um id de contexto preenchido",
           f"vistos={vistos!r}")
    checar(vistos[0] != vistos[1],
           "e o id MUDA entre requisicoes — id fixo nao correlaciona nada")

    # Evento nao-HTTP (lifespan, websocket) passa reto, sem id novo.
    antes = mod_log.contexto_atual()["req"]

    async def _lifespan():
        await middleware({"type": "lifespan"}, None, None)

    asyncio.run(_lifespan())
    checar(mod_log.contexto_atual()["req"] == antes,
           "evento nao-HTTP nao gera id de requisicao")


def teste_docs_por_ambiente() -> None:
    print("\n5. /docs fechado fora de dev (decisao explicita)")

    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    codigo = (
        "from fastapi.testclient import TestClient\n"
        "import app.main as m\n"
        "c = TestClient(m.app)\n"
        "print(c.get('/docs').status_code, c.get('/openapi.json').status_code, "
        "c.get('/health').status_code)\n"
    )

    # Subprocesso porque a decisao e tomada na CONSTRUCAO do app (import de
    # `app.main`), e o processo atual ja importou em dev. `TestClient` sem
    # `with` nao dispara o evento de startup — de proposito: aqui se testa a
    # visibilidade do /docs, nao a validacao (secao 2).
    ambiente_sub = dict(os.environ)
    ambiente_sub["APP_ENV"] = "homolog"
    saida = subprocess.run(
        [sys.executable, "-c", codigo], capture_output=True, text=True,
        timeout=120, cwd=raiz, env=ambiente_sub,
    )
    checar(saida.returncode == 0 and saida.stdout.strip().endswith("200")
           and saida.stdout.strip().startswith("404 404"),
           "homolog: /docs e /openapi.json respondem 404 e a API continua "
           "de pe (/health 200)",
           f"stdout={saida.stdout!r} stderr={saida.stderr[-300:]!r}")

    ambiente_sub.pop("APP_ENV", None)
    saida = subprocess.run(
        [sys.executable, "-c", codigo], capture_output=True, text=True,
        timeout=120, cwd=raiz, env=ambiente_sub,
    )
    checar(saida.returncode == 0 and saida.stdout.strip() == "200 200 200",
           "dev: /docs e /openapi.json continuam abertos",
           f"stdout={saida.stdout!r} stderr={saida.stderr[-300:]!r}")


def main() -> int:
    print("=" * 70)
    print("AMBIENTE EXPLICITO E VALIDACAO DE STARTUP (M19)")
    print("=" * 70)

    guardadas = {nome: os.environ.get(nome) for nome in _VARIAVEIS}
    try:
        teste_valor_do_ambiente()
        teste_validacao_fora_de_dev()
    finally:
        _definir(**guardadas)

    try:
        teste_release_no_log()
        teste_middleware_de_requisicao()
        teste_docs_por_ambiente()
    finally:
        _definir(**guardadas)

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
