"""
scripts/testar_baixador.py
==========================

Testa a entrada por ENDERECO WEB (Fase 2) — custo zero e **sem rede**.

    python -m scripts.testar_baixador

Por que existe
--------------
`app/services/baixador.py` e o primeiro ponto do sistema em que o SERVIDOR faz
requisicao para um endereco que o USUARIO forneceu. Sem trava, isso e um SSRF:
bastaria pedir `http://169.254.169.254/...` para o servidor ler credenciais de
nuvem e devolve-las dentro do relatorio, ou `http://localhost:6379` para falar
com o Redis da propria maquina.

A parte mais importante daqui e a secao 1. As demais conferem que o pacote
montado sai coerente — caminho dentro do zip, escopo do que e baixado e nome
de exibicao.

Nao faz nenhuma requisicao de rede: os enderecos recusados sao rejeitados
ANTES de conectar (que e justamente o ponto), e o resto e funcao pura. Isso
mantem a verificacao valida numa CI sem saida para a internet.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.api.routers.upload import _nome_a_partir_da_url  # noqa: E402
from app.services.baixador import (  # noqa: E402
    ErroDownload,
    _conferir_endereco,
    _e_baixavel,
    _nome_interno,
    _normalizar,
)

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



# ---------------------------------------------------------------------------
# P0.4 — a entrada por endereco nasce DESLIGADA fora de dev (2026-08-28)
# ---------------------------------------------------------------------------
def teste_tetos_de_download() -> None:
    """
    P1.2 (2026-09-01): a resposta deixa de entrar inteira na memoria.

    O laco lia `resposta.content` — a resposta INTEIRA materializada antes de
    qualquer conta —, e o teto agregado so era conferido no topo da volta
    seguinte. Um servidor hostil (ou um curso mal publicado) respondendo
    gigabytes derrubava o processo da API, que e onde este download roda.

    Tudo aqui e SEM REDE: `httpx.MockTransport` responde no lugar do socket, e
    a resolucao de endereco e substituida — as defesas de SSRF tem teste
    proprio nas secoes acima e nao sao o assunto desta.
    """
    print("\nP1.2. Tetos de download: bytes, tempo e saltos")

    import httpx

    from app.services import baixador as bx

    conferir_antes = bx._conferir_endereco
    max_resp_antes = bx.MAX_BYTES_POR_RESPOSTA
    max_total_antes = bx.MAX_BYTES
    tempo_antes = bx.MAX_SEGUNDOS_TOTAL
    cliente_real = httpx.Client

    # O corpo tem 1 MiB e e servido em pedacos: se o codigo lesse tudo de uma
    # vez, o teto de 4 KiB abaixo nunca seria observado.
    corpo_grande = b"<html><body>" + (b"a" * (1024 * 1024)) + b"</body></html>"
    pedidos: list[str] = []

    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(str(pedido.url))
        return httpx.Response(200, content=corpo_grande,
                              headers={"content-type": "text/html"})

    def cliente_de_mentira(*a, **k):
        k.pop("transport", None)
        return cliente_real(*a, transport=httpx.MockTransport(responder), **k)

    try:
        bx._conferir_endereco = lambda url: None
        httpx.Client = cliente_de_mentira

        # --- Teto POR RESPOSTA ------------------------------------------
        bx.MAX_BYTES_POR_RESPOSTA = 4096
        bx.MAX_BYTES = 100 * 1024 * 1024   # folgado: quem barra e o de cima
        destino = os.path.join(tempfile.mkdtemp(prefix="p12_"), "curso.zip")
        try:
            bx.baixar_curso("https://exemplo.com/curso/", destino)
            recusou = False
            erro = ""
        except bx.ErroDownload as e:
            recusou, erro = True, str(e)
        checar(recusou,
               "resposta maior que o teto POR RESPOSTA e recusada — antes ela "
               "entrava inteira na memoria da API", erro or "nao recusou")
        checar("grande demais" in erro.lower(),
               "e a mensagem diz o motivo, em portugues", erro)
        checar(not os.path.exists(destino),
               "e o arquivo parcial NAO fica no disco", destino)

        # --- Teto AGREGADO, aplicado DURANTE a leitura -------------------
        # Sem o corte por bloco, o agregado so seria visto na volta seguinte
        # do laco — depois de a resposta inteira ja ter sido materializada.
        bx.MAX_BYTES_POR_RESPOSTA = 100 * 1024 * 1024
        bx.MAX_BYTES = 4096
        destino = os.path.join(tempfile.mkdtemp(prefix="p12_"), "curso.zip")
        try:
            bx.baixar_curso("https://exemplo.com/curso/", destino)
            recusou_total = False
        except bx.ErroDownload:
            recusou_total = True
        checar(recusou_total,
               "e o teto AGREGADO tambem corta durante a leitura, nao depois")

        # --- Sem `Content-Length`, a decisao continua sendo por bytes ----
        #
        # Quem responde controla o cabecalho; quem decide sao os bytes
        # contados. A resposta abaixo vem em fluxo e nao declara tamanho.
        #
        # A ressalva que estava aqui ate 2026-09-01 dizia que esta secao
        # provava o CORTE e nao o bounding de memoria, porque `cliente.get()`
        # ja tinha materializado o corpo. O EST-3 fechou isso, e quem prova a
        # diferenca e a secao EST-3 abaixo — nao esta: aqui continua-se
        # verificando que o teto corta, que e outra pergunta.
        def responder_em_fluxo(pedido: httpx.Request) -> httpx.Response:
            def fluxo():
                for _ in range(64):
                    yield b"x" * 4096
            return httpx.Response(200, content=fluxo(),
                                  headers={"content-type": "text/html"})

        httpx.Client = lambda *a, **k: cliente_real(
            *a, transport=httpx.MockTransport(responder_em_fluxo),
            **{x: y for x, y in k.items() if x != "transport"})
        bx.MAX_BYTES_POR_RESPOSTA = 8192
        bx.MAX_BYTES = 100 * 1024 * 1024
        destino = os.path.join(tempfile.mkdtemp(prefix="p12_"), "curso.zip")
        try:
            bx.baixar_curso("https://exemplo.com/curso/", destino)
            recusou_sem_cl = False
        except bx.ErroDownload:
            recusou_sem_cl = True
        checar(recusou_sem_cl,
               "resposta SEM Content-Length e barrada do mesmo jeito — a "
               "decisao e por byte contado, nunca por cabecalho")

        # --- Orcamento de TEMPO da operacao inteira ----------------------
        # `TIMEOUT` e por requisicao; 300 requisicoes dentro dele somam horas.
        bx.MAX_SEGUNDOS_TOTAL = -1.0    # ja estourado na primeira volta
        bx.MAX_BYTES_POR_RESPOSTA = 100 * 1024 * 1024
        httpx.Client = cliente_de_mentira
        destino = os.path.join(tempfile.mkdtemp(prefix="p12_"), "curso.zip")
        try:
            bx.baixar_curso("https://exemplo.com/curso/", destino)
            estourou = False
        except bx.ErroDownload as e:
            # Sem nenhum arquivo baixado o baixador recusa, e esta e a
            # resposta certa: pacote vazio nao e curso.
            estourou = "nada" in str(e).lower() or "utilizavel" in str(e).lower()
        checar(estourou,
               "o orcamento de TEMPO da operacao inteira corta o laco — sem "
               "ele, 300 requisicoes dentro do timeout somam horas num "
               "endpoint sincrono")

        # --- Os limites sao constantes nomeadas, nao literais ------------
        checar(isinstance(bx.MAX_REDIRECIONAMENTOS, int)
               and bx.MAX_REDIRECIONAMENTOS > 0,
               "o limite de saltos e constante nomeada — limite de seguranca "
               "que so existe como literal no meio do laco nao aparece para "
               "quem procura por eles", str(bx.MAX_REDIRECIONAMENTOS))
    finally:
        bx._conferir_endereco = conferir_antes
        bx.MAX_BYTES_POR_RESPOSTA = max_resp_antes
        bx.MAX_BYTES = max_total_antes
        bx.MAX_SEGUNDOS_TOTAL = tempo_antes
        httpx.Client = cliente_real


def teste_entrada_desligada() -> None:
    """
    A funcionalidade de maior risco do sistema passa a nascer fechada.

    Duas coisas separadas, e a segunda e a que importa:

    1. A **tela** deixa de oferecer o campo. Isso e cortesia.
    2. O **endpoint** recusa. Isso e a protecao — e e o unico dos dois que
       vale para quem chamar a API direto, que e exatamente quem se deveria
       temer num ponto de SSRF.

    O pedido do release diz a frase certa: *"nao basta esconder o botao"*.
    Por isso a verificacao central aqui bate no endpoint, com a tela
    substituida, e nao no JavaScript.
    """
    print("\nP0.4. Entrada por endereco desligada fora de desenvolvimento")

    import os as _os

    from fastapi.testclient import TestClient

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api.dependencies import get_current_active_user
    from app.db.database import Base, get_db
    from app.main import app
    from app.services import baixador as bx

    guardado_env = _os.environ.get("ENTRADA_URL_ATIVA")
    guardado_app = _os.environ.get("APP_ENV")

    class UsuarioFalso:
        id = 4242
        email = "revisor@revvo.com.br"
        is_active = True

    # Banco EM MEMORIA, e nao o `DATABASE_URL` do ambiente (2026-09-01).
    #
    # Ate esta data so `get_current_active_user` era substituido, e o `get_db`
    # continuava sendo o real: a verificacao "ligada, o endpoint volta a
    # atender" chega em `validar_acesso_projeto` e abre o banco de quem roda.
    # Na maquina de quem programa isso passa — LENDO O BANCO COM DADO DE
    # CLIENTE — e num checkout limpo (a CI) explode com
    # `no such table: projetos_cursos`, derrubando o passo e deixando os ~11
    # passos seguintes CINZA. E a armadilha do `testar_parecer` pela quarta
    # vez: teste que afirma o estado do ambiente de quem roda fica verde num
    # lugar e vermelho no outro.
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Sessao = sessionmaker(bind=engine)

    def _banco_de_teste():
        db = Sessao()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_current_active_user] = lambda: UsuarioFalso()
    app.dependency_overrides[get_db] = _banco_de_teste
    cliente = TestClient(app)
    try:
        # --- A regra do dial -------------------------------------------
        # Ausente + dev = ligada. Ausente + producao = DESLIGADA. E o
        # inverso do padrao normal deste projeto (ausencia = permissivo),
        # e e deliberado: portao de seguranca falha fechado.
        for env, valor, esperado, rotulo in (
            ("dev", None, True, "ausente em dev -> LIGADA"),
            ("producao", None, False, "ausente em producao -> DESLIGADA"),
            ("homolog", None, False, "ausente em homologacao -> DESLIGADA"),
            ("producao", "1", True, "ligada explicitamente em producao"),
            ("dev", "0", False, "desligada explicitamente em dev"),
            ("dev", "talvez", False,
             "valor ilegivel FECHA (nao cai no padrao permissivo)"),
            ("producao", "sim", True, "aceita 'sim' alem de '1'"),
            # `prod` NAO e um ambiente valido — o M19 recusa de proposito, para
            # que um erro de digitacao apareca em vez de virar `dev`. Aqui isso
            # significa que `e_dev()` LEVANTA, e este portao roda dentro de um
            # endpoint: se a excecao subisse, a recusa viraria 500 sem causa.
            # Achado por este proprio teste, na primeira execucao.
            ("prod", None, False,
             "APP_ENV invalido FECHA em vez de levantar (403, nao 500)"),
        ):
            _os.environ["APP_ENV"] = env
            if valor is None:
                _os.environ.pop("ENTRADA_URL_ATIVA", None)
            else:
                _os.environ["ENTRADA_URL_ATIVA"] = valor
            ativa, motivo = bx.entrada_por_url_ativa()
            checar(ativa is esperado, rotulo, f"deu {ativa} ({motivo})")

        # O valor ilegivel precisa APARECER, senao quem operou pensa que
        # ligou e nao ligou — a assimetria do MOD-1.
        _os.environ["APP_ENV"] = "producao"
        _os.environ["ENTRADA_URL_ATIVA"] = "talvez"
        _ativa, motivo = bx.entrada_por_url_ativa()
        checar("talvez" in motivo,
               "e o valor errado aparece na mensagem, em vez de virar um "
               "silencio que parece configuracao boa", motivo)

        # --- O ENDPOINT recusa: a protecao de verdade ------------------
        _os.environ["APP_ENV"] = "producao"
        _os.environ.pop("ENTRADA_URL_ATIVA", None)
        resposta = cliente.post("/api/v1/upload/url", json={
            "projeto_id": 1, "url": "http://169.254.169.254/latest/meta-data/",
        })
        checar(resposta.status_code == 403,
               "com a entrada desligada, POST /upload/url responde 403 — "
               "esconder o campo na tela nao protege de quem chama a API",
               f"{resposta.status_code}: {resposta.text[:120]}")
        checar("desligada" in resposta.json().get("detail", "").lower(),
               "e a recusa diz o motivo, em vez de um 'nao autorizado' seco",
               resposta.json().get("detail", ""))

        # A recusa vem ANTES de qualquer trabalho. Um projeto inexistente
        # daria 404 se a validacao de acesso rodasse primeiro; dar 403 prova
        # que o portao fecha na entrada.
        resposta = cliente.post("/api/v1/upload/url", json={
            "projeto_id": 99999, "url": "https://exemplo.com/curso/",
        })
        checar(resposta.status_code == 403,
               "e a recusa acontece ANTES de validar projeto, banco e teto — "
               "portao que so fecha depois de trabalhar ja gastou o que o "
               "desligamento existia para poupar",
               f"{resposta.status_code}")

        # --- Ligada, o caminho volta a existir -------------------------
        _os.environ["ENTRADA_URL_ATIVA"] = "1"
        resposta = cliente.post("/api/v1/upload/url", json={
            "projeto_id": 99999, "url": "https://exemplo.com/curso/",
        })
        checar(resposta.status_code != 403,
               "ligada, o endpoint volta a atender (e ai sim erra por outro "
               "motivo — projeto inexistente)", f"{resposta.status_code}")

        # --- O endpoint de capacidades conta a verdade -----------------
        for valor, esperado in (("0", False), ("1", True)):
            _os.environ["ENTRADA_URL_ATIVA"] = valor
            corpo = cliente.get("/api/v1/capacidades").json()
            checar(corpo["entrada_por_url"] is esperado,
                   f"/capacidades reflete ENTRADA_URL_ATIVA={valor} — a tela "
                   "pergunta ao servidor em vez de supor",
                   str(corpo.get("entrada_por_url")))
    finally:
        app.dependency_overrides.clear()
        for chave, valor in (("ENTRADA_URL_ATIVA", guardado_env),
                             ("APP_ENV", guardado_app)):
            if valor is None:
                _os.environ.pop(chave, None)
            else:
                _os.environ[chave] = valor

    # --- O endereco que vai para log e auditoria -----------------------
    # `_normalizar` PRESERVA a query de proposito (duas URLs que so diferem na
    # query sao paginas diferentes). O efeito colateral e que a query chegava
    # inteira a trilha de auditoria, que e permanente e vai em backup — e query
    # e onde mora token de link assinado.
    for bruto, esperado, rotulo in (
        ("https://ex.com/curso/?token=SEGREDO123", "https://ex.com/curso/",
         "token na query NAO e registrado"),
        ("https://ex.com/c/?X-Amz-Signature=abc&x=1", "https://ex.com/c/",
         "URL assinada perde a assinatura no registro"),
        ("https://ex.com/curso/#secao-3", "https://ex.com/curso/",
         "fragmento nao e registrado"),
        ("https://usuario:senha@ex.com/curso/", "https://ex.com/curso/",
         "credencial embutida no endereco nao e registrada"),
        ("https://ex.com:8443/curso/?a=1", "https://ex.com:8443/curso/",
         "a porta FICA (faz parte de onde se foi); a query nao"),
        ("https://ex.com/curso/", "https://ex.com/curso/",
         "endereco sem query passa inteiro — o caminho identifica o curso"),
    ):
        checar(bx.endereco_para_registro(bruto) == esperado, rotulo,
               f"{bruto!r} -> {bx.endereco_para_registro(bruto)!r}")

    checar("SEGREDO" not in bx.endereco_para_registro(
        "https://ex.com/c/?token=SEGREDO"),
        "nenhum pedaco da query sobrevive — nem como substring")


def teste_est3_fluxo_e_ip_fixado() -> None:
    """
    EST-3 (2026-09-01): fluxo de verdade, e o IP que foi validado e o que
    recebe a conexao.

    Duas mudancas de MECANISMO, e nenhuma delas e um limite novo:

    1. **O corpo deixou de chegar inteiro.** Ate esta data o laco usava
       `cliente.get()`, que materializa a resposta antes de qualquer conta —
       o teto de bytes valia para o que ficava RETIDO, e uma resposta de 5 GB
       ainda passava pela memoria do processo da API. Agora e
       `cliente.stream()`: passar do teto interrompe a leitura, e o resto
       nunca e recebido.

    2. **DNS rebinding.** `_conferir_endereco` resolvia o nome e validava os
       IPs, e o `httpx` resolvia OUTRA VEZ ao conectar. Um servidor de DNS
       hostil devolve um IP publico na primeira consulta e `169.254.169.254`
       na segunda — e o endereco de metadados da nuvem era buscado com a
       nossa conferencia tendo dito "e publico". Nenhum teto alcanca isso.

    A prova da primeira e por CONTAGEM NA ORIGEM: o servidor de mentira conta
    quantos blocos chegou a produzir. Com o corpo materializado ele produz
    todos; com fluxo ele para logo depois do teto. Contar do lado de ca nao
    distinguiria os dois — de ca, o numero de blocos LIDOS e o mesmo.

    A prova da segunda e por SUBSTITUICAO DA RESOLUCAO: a segunda consulta de
    DNS devolve um endereco interno, e a asercao e que a conexao foi para o
    IP da PRIMEIRA. Sem fixar, o pedido sairia para o segundo.
    """
    print("\nEST-3. Fluxo de verdade e IP fixado")

    import socket

    import httpx

    from app.services import baixador as bx

    cliente_real = httpx.Client
    getaddrinfo_real = socket.getaddrinfo
    max_resp_antes = bx.MAX_BYTES_POR_RESPOSTA
    max_total_antes = bx.MAX_BYTES
    conferir_antes = bx._conferir_endereco

    try:
        # --- 1. O corpo NAO chega inteiro ---------------------------------
        bx._conferir_endereco = lambda url: None      # SSRF tem secao propria
        bx.MAX_BYTES_POR_RESPOSTA = 8 * 1024
        bx.MAX_BYTES = 100 * 1024 * 1024

        produzidos = {"blocos": 0}

        def responder_contando(pedido: httpx.Request) -> httpx.Response:
            def fluxo():
                for _ in range(512):                  # 2 MiB no total
                    produzidos["blocos"] += 1
                    yield b"x" * 4096
            return httpx.Response(200, content=fluxo(),
                                  headers={"content-type": "text/html"})

        httpx.Client = lambda *a, **k: cliente_real(
            *a, transport=httpx.MockTransport(responder_contando),
            **{x: y for x, y in k.items() if x != "transport"})

        destino = os.path.join(tempfile.mkdtemp(prefix="est3_"), "curso.zip")
        try:
            bx.baixar_curso("https://exemplo.com/curso/", destino)
        except bx.ErroDownload:
            pass

        # O `head()` do `_resolver_url_final` tambem passa pelo responder e
        # LE a resposta inteira (nao e fluxo), entao 512 blocos ja estao
        # contados por ele. O que se mede e o EXCEDENTE do GET.
        blocos_do_get = produzidos["blocos"] - 512
        # O numero nao e 3 (8 KiB / 4 KiB) e nem tinha como ser: `iter_bytes`
        # foi chamado com 64 KiB, entao ele junta 16 blocos da origem antes de
        # devolver o primeiro. A granularidade do corte e a do PEDIDO de
        # leitura, e nao a do servidor — 64 KiB e o pior caso de excesso, e
        # esta escrito aqui porque um numero "quase certo" sem explicacao vira
        # asercao frouxa na primeira vez que alguem mexer no tamanho do bloco.
        checar(0 < blocos_do_get <= 32,
               f"o GET recebeu {blocos_do_get} bloco(s) de 4 KiB da origem e "
               "parou — com o corpo materializado seriam 512, e o teto so "
               "cortaria DEPOIS de a resposta inteira ter passado pela "
               "memoria do processo da API",
               f"total contado={produzidos['blocos']}")
        checar(blocos_do_get < 512 // 4,
               "e a diferenca e de ORDEM, nao de ajuste fino: menos de um "
               "quarto do que a origem produziria",
               f"{blocos_do_get} de 512")

        # --- 2. O IP validado e o que recebe a conexao --------------------
        bx._conferir_endereco = conferir_antes
        bx.MAX_BYTES_POR_RESPOSTA = max_resp_antes
        bx.MAX_BYTES = max_total_antes

        PUBLICO = "93.184.216.34"
        INTERNO = "169.254.169.254"       # metadados da nuvem

        pedidos: list[tuple[str, str]] = []

        def responder_registrando(pedido: httpx.Request) -> httpx.Response:
            pedidos.append((str(pedido.url), pedido.headers.get("host", "")))
            return httpx.Response(200, content=b"<html>ok</html>",
                                  headers={"content-type": "text/html"})

        socket.getaddrinfo = lambda host, port, *a, **k: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLICO, port or 443))
        ]
        httpx.Client = lambda *a, **k: cliente_real(
            *a, transport=httpx.MockTransport(responder_registrando),
            **{x: y for x, y in k.items() if x != "transport"})

        destino = os.path.join(tempfile.mkdtemp(prefix="est3b_"), "curso.zip")
        try:
            bx.baixar_curso("https://exemplo.com/curso/", destino)
        except bx.ErroDownload:
            pass

        # O GET sai enderecado ao IP, e e ISSO que fecha o rebinding: nao ha
        # segunda resolucao de nome porque nao ha nome para resolver. Olhar o
        # cabecalho `Host` nao provaria nada — o `httpx` o preenche sozinho a
        # partir da URL, entao ele diria "exemplo.com" nos dois desenhos.
        do_get = [(u, h) for u, h in pedidos if u.rstrip("/").endswith("curso")
                  or "/curso/" in u]
        checar(bool(do_get), "o download chegou a pedir o curso",
               f"pedidos={pedidos!r}")
        if do_get:
            urls = [u for u, _h in do_get]
            checar(any(PUBLICO in u for u in urls),
                   "o pedido sai ENDERECADO AO IP que a conferencia validou — "
                   "sem isso o `httpx` resolveria o nome de novo, e entre as "
                   "duas resolucoes cabe o DNS rebinding",
                   f"urls={urls!r}")
            checar(all(h.startswith("exemplo.com") for _u, h in do_get),
                   "e o cabecalho `Host` continua sendo o NOME — sem ele, "
                   "servidor com virtual host devolveria outro site, e o "
                   "download traria conteudo que nao e o curso",
                   f"hosts={[h for _u, h in do_get]!r}")

        # --- 2b. E o DNS que MUDA entre um salto e outro e recusado --------
        # A fixacao fecha a janela dentro de um pedido; a reconferencia a cada
        # salto fecha a janela ENTRE pedidos. Sao defesas diferentes, e esta
        # secao existe porque a primeira sozinha nao cobre a segunda.
        # **O salto tem de acontecer num RECURSO, e para outro host.** Duas
        # versoes anteriores desta secao ficaram VERDES sob a mutacao que
        # desliga a reconferencia por salto (M34), por dois motivos
        # diferentes, e os dois valem registro:
        #
        # 1. sem redirecionamento nenhum, a mutacao se aplicava ao arquivo e
        #    nao alcancava caminho nenhum — mutacao que nao percorre o codigo
        #    que mutila parece prova;
        # 2. com o redirecionamento no endereco BASE, quem recusava era outra
        #    guarda: `_resolver_url_final` ja reconfere o salto dele. A
        #    protecao existia em dois lugares, e o teste media o lugar errado.
        #
        # O caminho que SO `_abrir_em_fluxo` protege e o salto de um recurso
        # interno — a pagina aponta para `/recurso.html`, e ele redireciona.
        # E o host de destino e OUTRO, para a recusa nao depender de contar
        # consultas de DNS: contagem quebra ao primeiro pedido a mais.
        HOST_INTERNO = "metadados.exemplo.com"

        def dns_por_host(host, port, *a, **k):
            ip = INTERNO if host == HOST_INTERNO else PUBLICO
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 443))]

        def responder_com_salto(pedido: httpx.Request) -> httpx.Response:
            url = str(pedido.url)
            pedidos.append((url, pedido.headers.get("host", "")))
            if "/recurso.html" in url:
                return httpx.Response(
                    302, headers={"location": f"https://{HOST_INTERNO}/x.html"})
            return httpx.Response(
                200,
                content=b'<html><a href="/curso/recurso.html">x</a></html>',
                headers={"content-type": "text/html"})

        socket.getaddrinfo = dns_por_host
        httpx.Client = lambda *a, **k: cliente_real(
            *a, transport=httpx.MockTransport(responder_com_salto),
            **{x: y for x, y in k.items() if x != "transport"})
        pedidos.clear()
        destino = os.path.join(tempfile.mkdtemp(prefix="est3c_"), "curso.zip")
        try:
            bx.baixar_curso("https://exemplo.com/curso/", destino)
            recusou_virada = False
            motivo = ""
        except bx.ErroDownload as e:
            recusou_virada, motivo = True, str(e)
        # A asercao NOMEIA o endereco, e nao so exige que algo tenha sido
        # recusado: `baixar_curso` levanta `ErroDownload` por varios motivos
        # (nenhum arquivo utilizavel, resposta grande demais), e uma versao
        # anterior desta linha ficou verde com a recusa vindo de outra causa.
        # E a licao da v3.1: asercao sobre PRESENCA nao distingue o motivo
        # certo do errado.
        checar(recusou_virada and INTERNO in motivo,
               "redirecionamento de um RECURSO para host que resolve interno "
               "e RECUSADO nomeando o endereco — e o salto que so o laco de "
               "download reconfere; a guarda do endereco base nao o alcanca",
               motivo or "nao recusou")
        alcancados = [u for u, _h in pedidos]
        checar(all(HOST_INTERNO not in u for u in alcancados),
               "e nenhum pedido chegou a sair para o host interno",
               f"pedidos={alcancados!r}")
        checar(any("/recurso.html" in u for u in alcancados),
               "a montagem e valida: o recurso que redireciona foi mesmo "
               "pedido (sem isso, a recusa acima seria de outro caminho)",
               f"pedidos={alcancados!r}")

        # --- 3. E o veto continua valendo na PRIMEIRA consulta ------------
        # Fixar o IP nao pode ter desligado a recusa: se a primeira resolucao
        # ja der endereco interno, nao ha o que fixar — ha o que recusar.
        socket.getaddrinfo = lambda host, port, *a, **k: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port or 443))
        ]
        try:
            bx._conferir_endereco("https://exemplo.com/curso/")
            recusou = False
        except bx.ErroDownload:
            recusou = True
        checar(recusou,
               "e endereco interno na PRIMEIRA consulta continua sendo "
               "recusado — fixar o IP nao pode ter substituido a recusa")
    finally:
        httpx.Client = cliente_real
        socket.getaddrinfo = getaddrinfo_real
        bx._conferir_endereco = conferir_antes
        bx.MAX_BYTES_POR_RESPOSTA = max_resp_antes
        bx.MAX_BYTES = max_total_antes


def main() -> int:
    print("=" * 70)
    print("ENTRADA POR ENDERECO WEB (Fase 2) - CUSTO ZERO, SEM REDE")
    print("=" * 70)

    # ------------------------------------------------------------ 1. SSRF
    print("\n1. SSRF - ENDERECOS QUE O SERVIDOR NAO PODE BUSCAR")
    recusar = [
        ("loopback por nome", "http://localhost:6379/"),
        ("loopback por IP", "http://127.0.0.1/admin"),
        ("metadados de nuvem", "http://169.254.169.254/latest/meta-data/"),
        ("rede privada 192.168", "http://192.168.0.1/"),
        ("rede privada 10.x", "http://10.0.0.5/interno"),
        ("rede privada 172.16", "http://172.16.0.1/"),
        ("IPv6 loopback", "http://[::1]/"),
        ("esquema file", "file:///etc/passwd"),
        ("esquema ftp", "ftp://exemplo.com/curso"),
        ("esquema gopher", "gopher://exemplo.com/"),
    ]
    for descricao, url in recusar:
        try:
            _conferir_endereco(url)
            checar(False, f"recusa {descricao}", f"ACEITOU {url}")
        except ErroDownload as e:
            checar(True, f"recusa {descricao}", str(e)[:64])
        except Exception as e:  # resolucao pode falhar; recusar tambem serve
            checar(True, f"recusa {descricao}", f"{type(e).__name__}")

    # A mensagem precisa explicar, nao so negar: quem digitou um endereco
    # interno por engano tem de entender por que foi recusado.
    try:
        _conferir_endereco("http://127.0.0.1/x")
    except ErroDownload as e:
        checar(
            "interno" in str(e).lower(),
            "a recusa EXPLICA o motivo (nao so nega)",
            str(e)[:70],
        )

    # ------------------------------------------------------ 2. ESCOPO
    print("\n2. O QUE ENTRA E O QUE FICA DE FORA")
    base = "http://site.com/CAIXA/curso/v02/"
    dentro = [
        ("pagina irma", "http://site.com/CAIXA/curso/v02/tela2.html"),
        ("script em subpasta", "http://site.com/CAIXA/curso/v02/js/engine.js"),
        ("dados json", "http://site.com/CAIXA/curso/v02/dados/config.json"),
    ]
    fora = [
        ("outro host", "http://outro.com/CAIXA/curso/v02/x.js"),
        ("versao anterior do curso", "http://site.com/CAIXA/curso/v01/config.js"),
        ("raiz do site", "http://site.com/index.html"),
        ("imagem (nao e revisada)", "http://site.com/CAIXA/curso/v02/img/foto.png"),
        ("video (peso sem revisao)", "http://site.com/CAIXA/curso/v02/v/aula.mp4"),
        ("folha de estilo", "http://site.com/CAIXA/curso/v02/css/estilo.css"),
    ]
    for descricao, url in dentro:
        checar(_e_baixavel(url, base), f"baixa {descricao}")
    for descricao, url in fora:
        checar(not _e_baixavel(url, base), f"NAO baixa {descricao}", url)

    # ------------------------------------------------- 3. CAMINHO NO ZIP
    print("\n3. CAMINHO DENTRO DO PACOTE")
    casos = [
        ("http://site.com/CAIXA/curso/v02/", "index.html"),
        ("http://site.com/CAIXA/curso/v02/config.js", "config.js"),
        ("http://site.com/CAIXA/curso/v02/js/engine.js", "js/engine.js"),
    ]
    for url, esperado in casos:
        obtido = _nome_interno(url, base)
        checar(obtido == esperado, f"{url[30:]} -> {esperado}", f"obtido={obtido!r}")

    # O nome vem de URL informada pelo usuario e vira caminho de arquivo
    # dentro do zip: nao pode escapar da raiz.
    escapes = [
        "http://site.com/CAIXA/curso/v02/../../../etc/passwd",
        "http://site.com/CAIXA/curso/v02/a/../../b.js",
    ]
    for url in escapes:
        nome = _nome_interno(url, base)
        checar(
            ".." not in nome and not nome.startswith("/"),
            "caminho nao escapa da raiz do zip",
            f"{url} -> {nome!r}",
        )

    # ------------------------------------------------- 4. NORMALIZACAO
    print("\n4. NORMALIZACAO E NOME DE EXIBICAO")
    checar(
        _normalizar("http://s.com/a#topo") == _normalizar("http://s.com/a#fim"),
        "fragmento nao faz baixar a mesma pagina duas vezes",
    )
    checar(
        _normalizar("http://s.com") == "http://s.com/",
        "raiz sem caminho vira '/'",
        _normalizar("http://s.com"),
    )

    nomes = [
        ("http://somosrevvo.kinghost.net/CAIXA/proficiencia/gov/v02",
         "somosrevvo.kinghost.net-v02.zip"),
        ("https://builder.revvo.com.br/preview/project/425/public",
         "builder.revvo.com.br-public.zip"),
    ]
    for url, esperado in nomes:
        obtido = _nome_a_partir_da_url(url)
        checar(obtido == esperado, f"nome de exibicao: {esperado}", f"obtido={obtido!r}")

    checar(
        _nome_a_partir_da_url("http://s.com/a b/c;d").endswith(".zip")
        and " " not in _nome_a_partir_da_url("http://s.com/a b/c;d"),
        "nome de exibicao e sanitizado (vai para Content-Disposition)",
        _nome_a_partir_da_url("http://s.com/a b/c;d"),
    )

    # --------------------------------------------- 5. BUILDER DA REVVO
    print("\n5. RECONHECEDOR DO BUILDER (temporario)")
    from app.services.baixador import (
        _RE_BUILDER_PROJETO,
        _paginas_do_builder,
    )

    checar(
        bool(_RE_BUILDER_PROJETO.match(
            "https://builder.revvo.com.br/preview/project/426/public")),
        "reconhece a URL de projeto do Builder",
    )
    for url in [
        "https://builder.revvo.com.br/preview/get_page_content/pt-BR/1.html",
        "https://outro.com/preview/project/426/public",
    ]:
        checar(not _RE_BUILDER_PROJETO.match(url),
               f"NAO reconhece {url[:46]}…")

    # O snapshot vem embrulhado em lista pelo formato do Livewire, e as
    # entradas tem mais campos do que interessa aqui.
    import html as _h
    import json as _j

    snapshot = _j.dumps({"data": {"previewPages": [[
        [{"id": 2233, "title": "Mod02-00", "sequence": 1}],
        [{"id": 2234, "title": "Mod02-01", "sequence": 2}],
    ], {"s": "arr"}]}})
    html_falso = f'<div wire:snapshot="{_h.escape(snapshot, quote=True)}"></div>'
    checar(
        _paginas_do_builder(html_falso) == ["2233", "2234"],
        "extrai os ids das paginas do snapshot",
        f"obtido={_paginas_do_builder(html_falso)}",
    )

    # Se o Builder mudar o formato, o baixador nao pode derrubar a revisao:
    # devolve vazio e segue pelo caminho generico.
    for descricao, html in [
        ("sem snapshot", "<div>nada aqui</div>"),
        ("snapshot ilegivel", '<div wire:snapshot="{quebrado"></div>'),
        ("snapshot sem previewPages", '<div wire:snapshot="{&quot;data&quot;:{}}"></div>'),
    ]:
        checar(_paginas_do_builder(html) == [],
               f"devolve vazio (nao quebra) quando {descricao}")

    teste_entrada_desligada()
    teste_tetos_de_download()
    teste_est3_fluxo_e_ip_fixado()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
