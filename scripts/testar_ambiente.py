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
    "IA_PRECOS_USD", "RELEASE_ID", "CONFIA_EM_PROXY",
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

    # --- M3 (2026-09-01): a decisao sobre o proxy tem de ser DECLARADA ---
    #
    # Sem `--proxy-headers`, `request.client` e o IP do PROXY, e o rate limit
    # do login colapsa num balde unico para o mundo inteiro: dez tentativas
    # erradas de qualquer pessoa travam o login de TODOS. O pedido de
    # infraestrutura ja pedia o flag e justificava SO pelo HSTS — quem
    # decidisse "o balanceador cuida do HSTS, pulo o flag" quebraria a
    # protecao contra forca bruta sem nada avisar.
    #
    # Nao da para inspecionar o middleware do uvicorn de dentro do processo
    # antes da primeira requisicao, entao o que se exige e a DECLARACAO.
    checar("CONFIA_EM_PROXY" in texto,
           "a recusa cobra a declaracao sobre o proxy — sem ela o rate limit "
           "do login vale para o mundo inteiro junto", texto[:400])
    checar("rate limit" in texto.lower() or "forca bruta" in texto.lower()
           or "mundo inteiro" in texto.lower(),
           "e a mensagem diz a CONSEQUENCIA, nao so o nome da variavel",
           texto[:400])

    # Declarar `0` e resposta legitima: ha topologia sem proxy. O que o boot
    # recusa e o SILENCIO, nao a escolha.
    _definir(CONFIA_EM_PROXY="0")
    try:
        amb.validar_startup()
        texto_zero = ""
    except RuntimeError as e:
        texto_zero = str(e)
    checar("CONFIA_EM_PROXY" not in texto_zero,
           "declarar CONFIA_EM_PROXY=0 satisfaz a checagem — o boot recusa o "
           "silencio, nao a escolha", texto_zero[:300])

    # E valor ilegivel RECUSA, em vez de virar `0` por silencio: a assimetria
    # do MOD-1 pela terceira vez neste modulo.
    _definir(CONFIA_EM_PROXY="talvez")
    try:
        amb.validar_startup()
        texto_lixo = ""
    except RuntimeError as e:
        texto_lixo = str(e)
    checar("CONFIA_EM_PROXY" in texto_lixo,
           "e valor ilegivel RECUSA, em vez de cair em 0 por silencio",
           texto_lixo[:300])

    checar(amb.confia_em_proxy() is False,
           "e o leitor devolve False para valor ilegivel (lado seguro)")
    _definir(CONFIA_EM_PROXY="1")
    checar(amb.confia_em_proxy() is True,
           "e True quando declarado")
    _definir(CONFIA_EM_PROXY="0")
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


class _RedisDeProntidao:
    """Redis de mentira minimo para o readiness: get/set/ping/delete."""

    def __init__(self, falhar: bool = False) -> None:
        self.dados: dict[str, str] = {}
        self.expiracoes: dict[str, int] = {}
        self.falhar = falhar

    def _talvez(self) -> None:
        if self.falhar:
            raise ConnectionError("Redis de mentira fora do ar (de proposito)")

    def ping(self):
        self._talvez()
        return True

    def set(self, chave, valor, ex=None):
        self._talvez()
        self.dados[chave] = str(valor)
        if ex is not None:
            self.expiracoes[chave] = ex
        return True

    def get(self, chave):
        self._talvez()
        return self.dados.get(chave)

    def delete(self, chave):
        self._talvez()
        return 1 if self.dados.pop(chave, None) is not None else 0

    def exists(self, chave):
        self._talvez()
        return 1 if chave in self.dados else 0


def teste_readiness() -> None:
    """
    M9 (2026-08-16). `/health` diz "o processo respira"; o `/ready` responde
    a pergunta que faltava — "posso receber trafego?" — olhando banco, Redis
    e a batida GLOBAL do worker. Sem ele, um balanceador manda upload para
    uma instancia que aceita o arquivo e nunca o processa.

    Tudo com duble de Redis: o Redis real desta maquina deixaria o teste
    verde aqui e vermelho na CI (a armadilha do `testar_parecer`), e a
    batida de um worker real de verdade vazaria para dentro das assercoes.
    """
    print("\n6. Readiness: /ready responde 'posso receber trafego?' (M9)")

    import time as mod_time

    from fastapi.testclient import TestClient

    from app.core import progresso as prog
    from app.core import prontidao
    from app.main import app

    cliente_http = TestClient(app)
    guardado_cliente = prog._cliente
    guardado_cache = prontidao._cache
    try:
        # --- Tudo de pe: 200 --------------------------------------------
        falso = _RedisDeProntidao()
        prog._cliente = falso
        prog.bater_worker()          # o worker "acabou de bater"
        prontidao._cache = None
        r = cliente_http.get("/ready")
        corpo = r.json()
        checar(r.status_code == 200 and corpo["pronto"] is True,
               "banco + Redis + worker vivos respondem 200",
               f"{r.status_code}: {corpo}")
        checar(corpo["banco"] == "ok" and corpo["redis"] == "ok"
               and corpo["worker"] == "ok",
               "e o corpo diz o estado de CADA dependencia — 503 sem dizer "
               "qual caiu mandaria o operador procurar as tres")

        # A batida global e escrita com TTL: worker morto deixa a chave
        # expirar sozinha, sem sonda ativa contra o processo.
        checar(falso.expiracoes.get(prog._CHAVE_BATIDA_WORKER, 0) > 0,
               "a batida global do worker expira sozinha (TTL)")

        # --- Worker sumiu: 503 dizendo isso -------------------------------
        falso.dados.pop(prog._CHAVE_BATIDA_WORKER, None)
        prontidao._cache = None
        r = cliente_http.get("/ready")
        checar(r.status_code == 503 and "worker" in str(r.json()).lower(),
               "sem batida de worker: 503 — instancia que aceita upload e "
               "nunca processa e o cenario que o /ready existe para evitar",
               f"{r.status_code}: {r.json()}")

        # --- Batida VELHA (Redis restaurado de snapshot): 503 --------------
        falso.dados[prog._CHAVE_BATIDA_WORKER] = str(
            mod_time.time() - prontidao.WORKER_SILENCIO_MAX - 60)
        prontidao._cache = None
        r = cliente_http.get("/ready")
        checar(r.status_code == 503 and "batida velha" in r.json()["worker"],
               "batida presente mas velha tambem e worker fora",
               f"{r.json()}")

        # --- Redis fora: 503, e o /health continua 200 ---------------------
        prog._cliente = _RedisDeProntidao(falhar=True)
        prontidao._cache = None
        r = cliente_http.get("/ready")
        checar(r.status_code == 503,
               "Redis fora do ar: 503 (sem fila, o .delay() do upload falha)")
        checar(cliente_http.get("/health").status_code == 200,
               "e o /health continua 200 — liveness e OUTRA pergunta, e um "
               "supervisor que reiniciasse o processo por causa do Redis "
               "derrubaria a instancia saudavel")

        # --- O cache curto segura a carga ----------------------------------
        # Volta tudo ao verde e preenche o cache; derruba o Redis em seguida:
        # dentro da janela o /ready responde do cache (200), e a reavaliacao
        # forcada ve a queda. Sem o cache, um balanceador batendo a cada
        # segundo faria o proprio check virar carga no banco.
        vivo = _RedisDeProntidao()
        prog._cliente = vivo
        prog.bater_worker()
        prontidao._cache = None
        checar(cliente_http.get("/ready").status_code == 200,
               "quadro verde preenchendo o cache")
        prog._cliente = _RedisDeProntidao(falhar=True)
        checar(cliente_http.get("/ready").status_code == 200,
               "dentro da janela de cache a resposta vem do cache — o preco "
               "declarado: a queda demora ate READY_CACHE_SEGUNDOS a aparecer")
        checar(prontidao.avaliar(forcar=True)["pronto"] is False,
               "e a reavaliacao forcada ve a queda na hora")

        # --- /ready e para balanceador: sem token, fora do schema ----------
        checar("/ready" not in app.openapi()["paths"],
               "o /ready fica FORA do OpenAPI — 503 e o contrato dele, e a "
               "varredura sem-5xx do testar_rotas enumera pelo schema")
    finally:
        prog._cliente = guardado_cliente
        prontidao._cache = guardado_cache


def teste_versao_do_esquema() -> None:
    """
    P0.3 (2026-09-01): o banco esta na migracao que este codigo espera?

    O achado que originou isto: na maquina de desenvolvimento o codigo estava
    em `a71f4d2c9e83` e o banco em `2f9513b8ad2c` — faltavam quatro colunas,
    tres delas do proprio ciclo de release. Nada quebrava no boot; quebraria
    no meio de uma revisao ja paga, com `no such column` e sem nada dizendo
    que a causa era o esquema.

    Aqui os cinco estados sao exercitados com a leitura do banco SUBSTITUIDA
    — nenhum banco real e tocado, e nenhuma migracao roda. O que se testa e a
    DECISAO: dado (cabeca do codigo, versao do banco), qual estado sai, e o
    readiness bloqueia ou nao.
    """
    print("\n7. Versao do esquema conferida sem migrar (P0.3)")

    from fastapi.testclient import TestClient

    from app.core import esquema as svc_esquema
    from app.core import progresso as prog
    from app.core import prontidao
    from app.main import app

    cabeca = svc_esquema.cabeca_do_codigo()
    if not checar(bool(cabeca),
                  "a cabeca do codigo e lida da pasta de migracoes, sem rodar "
                  "o comando `alembic`", repr(cabeca)):
        return

    guardado = svc_esquema.versao_do_banco
    guardado_cliente = prog._cliente
    guardado_cache = prontidao._cache
    try:
        # --- Os cinco estados -------------------------------------------
        casos = [
            ((cabeca, None), svc_esquema.OK, "banco na versao correta"),
            (("2f9513b8ad2c", None), svc_esquema.ATRASADO,
             "banco ATRASADO (versao real que a auditoria encontrou)"),
            (("nao_existe_nesta_cadeia", None), svc_esquema.ADIANTADO,
             "banco A FRENTE: a acao certa e subir o codigo, nao reverter"),
            ((None, None), svc_esquema.SEM_VERSAO,
             "sem tabela `alembic_version`"),
            ((None, "OperationalError: banco fora"), svc_esquema.INDISPONIVEL,
             "banco indisponivel — 'nao consegui perguntar' nao e 'esta ok'"),
        ]
        for retorno, esperado, rotulo in casos:
            svc_esquema.versao_do_banco = lambda r=retorno: r
            quadro = svc_esquema.avaliar()
            checar(quadro["estado"] == esperado, f"{rotulo} -> {esperado}",
                   f"deu {quadro['estado']}: {quadro['mensagem'][:90]}")
            checar(bool(quadro["mensagem"]),
                   f"  e vem com mensagem para quem opera ({esperado})")

        # A mensagem e para o operador e nao pode vazar conexao/credencial.
        svc_esquema.versao_do_banco = lambda: ("2f9513b8ad2c", None)
        msg = svc_esquema.avaliar()["mensagem"]
        checar("upgrade head" in msg,
               "a mensagem do atrasado diz O QUE FAZER, e nao so que esta errado")
        checar(not any(m in msg.lower()
                       for m in ("sqlite:///", "postgresql", "://", "senha",
                                 "password")),
               "e nao carrega string de conexao nem credencial", msg[:120])

        # --- O readiness reflete cada caso ------------------------------
        falso = _RedisDeProntidao()
        prog._cliente = falso
        prog.bater_worker()

        for retorno, esperado_estado, bloqueia in (
            ((cabeca, None), svc_esquema.OK, False),
            (("2f9513b8ad2c", None), svc_esquema.ATRASADO, True),
            (("nao_existe_nesta_cadeia", None), svc_esquema.ADIANTADO, True),
            ((None, None), svc_esquema.SEM_VERSAO, True),
            ((None, "OperationalError: banco fora"), svc_esquema.INDISPONIVEL,
             True),
        ):
            svc_esquema.versao_do_banco = lambda r=retorno: r

            # Fora de dev: esquema fora de lugar TIRA a instancia de servico.
            _definir(APP_ENV="producao")
            prontidao._cache = None
            r = TestClient(app).get("/ready")
            esperado_http = 503 if bloqueia else 200
            checar(r.status_code == esperado_http,
                   f"[producao] esquema {esperado_state_nome(esperado_estado)} "
                   f"-> /ready {esperado_http}",
                   f"veio {r.status_code}: {r.text[:120]}")
            checar(esperado_estado in r.json().get("esquema", ""),
                   f"  e o corpo diz QUAL e o estado ({esperado_estado})",
                   str(r.json().get("esquema"))[:110])

            # Em dev NAO bloqueia — a suite cria banco por `create_all`, que
            # nao carimba `alembic_version`, e bloquear ali tornaria o proprio
            # teste do readiness inutil. O estado continua no corpo.
            _definir(APP_ENV="dev")
            prontidao._cache = None
            r = TestClient(app).get("/ready")
            checar(r.status_code == 200,
                   f"[dev] esquema {esperado_estado} NAO bloqueia o /ready",
                   f"veio {r.status_code}")
            checar(esperado_estado in r.json().get("esquema", ""),
                   "  mas o estado continua visivel no corpo",
                   str(r.json().get("esquema"))[:110])

        # --- A trava que importa: nada aqui migra ------------------------
        # `avaliar()` so pode LER. Se um dia alguem acrescentar um `upgrade`
        # neste caminho, a conexao passaria a executar DDL — e este teste
        # ficaria verde do mesmo jeito. A prova possivel sem banco real e a
        # estrutural: o modulo nao importa `alembic.command`, que e por onde
        # `upgrade`/`stamp`/`downgrade` entram.
        import ast
        import inspect
        fonte = inspect.getsource(svc_esquema)
        nomes = set()
        for no in ast.walk(ast.parse(fonte)):
            if isinstance(no, ast.Import):
                nomes.update(a.name for a in no.names)
            elif isinstance(no, ast.ImportFrom) and no.module:
                nomes.add(no.module)
        checar("alembic.command" not in nomes,
               "o modulo NAO importa `alembic.command` — nao ha como migrar "
               "por aqui, nem por engano", str(sorted(n for n in nomes
                                                      if "alembic" in n)))
    finally:
        svc_esquema.versao_do_banco = guardado
        prog._cliente = guardado_cliente
        prontidao._cache = guardado_cache


def esperado_state_nome(estado: str) -> str:
    """So para a descricao ficar legivel na saida."""
    return estado.upper()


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
        teste_readiness()
        teste_versao_do_esquema()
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
