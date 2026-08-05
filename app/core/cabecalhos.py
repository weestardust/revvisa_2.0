"""
core/cabecalhos.py
==================

Cabecalhos de defesa do navegador em TODA resposta HTTP (SEG-4 do
PLANO-EVOLUCAO — contencao do achado A.1 da auditoria tecnica).

Por que este modulo existe
--------------------------
O A.1 e um XSS armazenado: nome de cliente indo para `innerHTML` sem passar
pelo `esc()`. A correcao de verdade e escapar (SEG-1) e travar o padrao na CI
(SEG-2); isto aqui NAO substitui nenhuma das duas e nao deve ser lido como se
substituisse. O que estes cabecalhos fazem e reduzir o ESTRAGO de um XSS que
escape das duas primeiras redes — e reduzir o estrago de um XSS e uma pergunta
diferente de impedi-lo.

Concretamente, com a politica abaixo um payload injetado nao executa, e ainda
que executasse deixaria de conseguir:

    - carregar `<script src="https://servidor-do-atacante/...">`  (script-src)
    - mandar o token do `localStorage` para fora por fetch/XHR   (connect-src)
    - postar credencial num formulario apontado para fora        (form-action)
    - reescrever a base das URLs relativas com um `<base>`       (base-uri)
    - embutir a tela num iframe de outro site (clickjacking)     (frame-ancestors)

Ou seja: o token de sessao, que hoje mora no `localStorage` e e o alvo obvio
de um XSS neste sistema, deixa de ter para onde ir.

A divida do 'unsafe-inline' foi QUITADA em 2026-08-04 (SEG-7)
------------------------------------------------------------
Ate 2026-08-03 esta politica trazia `script-src 'self' 'unsafe-inline'`, porque
todo o JavaScript da tela vivia num unico bloco `<script>` inline dentro do
`index.html` — e uma politica sem `'unsafe-inline'` faria o navegador descartar
esse bloco inteiro, com o mesmo efeito da crase perdida de 2026-08-01, quando
ninguem conseguiu logar.

O problema de manter assim: **`'unsafe-inline'` tambem autoriza atributo de
evento inline** (`<img src=x onerror=...>`), que e exatamente a forma do payload
do achado A.1. Enquanto ele estava aqui, esta CSP nao impedia a EXECUCAO do XSS;
impedia so o que ele faria depois. A documentacao dizia isso com todas as
letras, e continuar dizendo seria escolher explicar a brecha em vez de fecha-la.

O que foi feito, na ordem: o bloco saiu para `app/static/app.js` (2.826 linhas),
a pagina passou a carregar `<script src="/static/app.js">`, e `script-src` virou
`'self'`. Duas coisas tornaram a troca barata e sem risco, e as duas foram
medidas antes:

    - o `index.html` tinha **um** unico bloco `<script>`, no fim do body — o
      arquivo externo na mesma posicao tem a mesma semantica de execucao;
    - **zero** atributos de evento inline (`onclick=`, `onchange=`...) na tela
      inteira, entao nada dependia da permissao que estava sendo retirada.

`style-src` **continua** com `'unsafe-inline'`: sobraram dois atributos `style=`
e um bloco `<style>` com a animacao da barra de progresso. E divida menor e de
outra natureza — CSS injetado nao executa codigo —, e fica declarada aqui em vez
de escondida.

Um `nonce` resolveria sem extrair o arquivo, mas exigiria gerar a pagina por
template a cada requisicao: hoje o `index.html` sai como arquivo estatico
(`FileResponse`), e nonce fixo em arquivo estatico nao vale nada.

Por que a documentacao interativa tem politica propria
------------------------------------------------------
`/docs` e `/redoc` sao geradas pelo FastAPI e carregam Swagger UI / ReDoc do
`cdn.jsdelivr.net`, mais favicon de `fastapi.tiangolo.com` e fontes do Google
(ReDoc). Uma politica `default-src 'self'` unica quebraria as duas telas em
silencio — e o `main.py` manda o desenvolvedor abrir `/docs`. A saida foi
relaxar SO nesses caminhos, em vez de furar a politica do sistema inteiro para
atender a uma tela de desenvolvimento. Os caminhos ficam em `CAMINHOS_DOCS` e
ha verificacao na CI conferindo que eles continuam batendo com o que o FastAPI
publica — mudar `docs_url` sem mudar aqui quebraria a tela sem avisar.

O que NAO esta aqui, e por que
------------------------------
- `Strict-Transport-Security`: so e emitido quando a requisicao chegou por
  HTTPS. Hoje nao ha TLS (SEG-6/OPS-4), entao na pratica nunca sai. Emitir
  HSTS por HTTP e inutil (o navegador ignora) e, pior, se um dia o sistema
  responder por HTTP num dominio real, um HSTS emitido por engano trancaria o
  dominio inteiro em HTTPS por `max-age` — dificil de desfazer.
- `X-XSS-Protection`: deliberadamente ausente. O filtro legado foi removido dos
  navegadores atuais e, enquanto existiu, ele proprio abriu vulnerabilidades.
  Recomendacao corrente e nao usar; a CSP e a substituta.
- `upgrade-insecure-requests`: quebraria o desenvolvimento local em HTTP.
  Entra junto com o HTTPS do SEG-6.

Limite conhecido e declarado
----------------------------
Registrado por `app.add_middleware`, este middleware fica DENTRO do
`ServerErrorMiddleware` do Starlette. Consequencia: a resposta 500 gerada por
uma excecao NAO tratada sai sem estes cabecalhos. Todo o resto passa por aqui —
inclusive 401/403/404/422, a pagina estatica e os downloads. A alternativa
seria embrulhar o objeto `app` por fora, mas ai ele deixaria de ser uma
instancia de FastAPI e os scripts que usam `app.openapi()` e
`app.dependency_overrides` (a suite inteira) parariam. O 500 nu, cujo corpo e
o texto fixo "Internal Server Error", foi julgado o menor dos dois problemas.
"""

from typing import Iterable

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# ---------------------------------------------------------------------------
# Caminhos da documentacao interativa (politica relaxada)
# ---------------------------------------------------------------------------
# Precisam bater com `docs_url` / `redoc_url` / `swagger_ui_oauth2_redirect_url`
# do FastAPI. Ha verificacao na CI comparando os dois lados: divergir seria
# silencioso: a tela de docs abriria em branco e ninguem ligaria a causa a este
# arquivo.
CAMINHOS_DOCS: frozenset[str] = frozenset(
    {"/docs", "/redoc", "/docs/oauth2-redirect"}
)

# Hosts de onde o Swagger UI e o ReDoc carregam seus proprios arquivos.
_CDN_DOCS = "https://cdn.jsdelivr.net"
_FAVICON_DOCS = "https://fastapi.tiangolo.com"
_FONTES_CSS_DOCS = "https://fonts.googleapis.com"
_FONTES_ARQUIVO_DOCS = "https://fonts.gstatic.com"
# So o logotipo "Powered by Redoc" do rodape. Nada quebra sem ele — entra
# porque um aviso de CSP que aparece SEMPRE e por um logo decorativo ensina a
# ignorar o console, e ai o aviso que importar passa junto.
_LOGO_REDOC = "https://cdn.redoc.ly"


# ---------------------------------------------------------------------------
# Politica de conteudo
# ---------------------------------------------------------------------------
# Uma diretiva por linha, com o motivo ao lado. A ordem nao importa para o
# navegador; importa para quem le.
_CSP_APLICACAO: tuple[tuple[str, str], ...] = (
    # Tudo que nao tiver diretiva propria cai aqui: mesma origem, e so.
    ("default-src", "'self'"),
    # Impede um `<base href="https://atacante/">` injetado de sequestrar TODAS
    # as URLs relativas da pagina — inclusive as chamadas de API, que usam
    # caminho relativo (`const API = ''`).
    ("base-uri", "'self'"),
    # Nenhum plugin/objeto embutido: o sistema nao usa nenhum, e `<object>` e
    # um vetor classico de execucao.
    ("object-src", "'none'"),
    # Clickjacking: ninguem embute esta tela num iframe. Substituto moderno do
    # `X-Frame-Options`, que continua sendo enviado para navegadores antigos.
    ("frame-ancestors", "'none'"),
    # Formulario nao posta para fora. Os `<form>` da tela sao interceptados por
    # JS, mas se o JS cair (foi o que aconteceu em 2026-08-01) eles voltam ao
    # envio nativo — e ai o destino tem de continuar sendo a propria origem.
    ("form-action", "'self'"),
    # `data:` cobre icone/SVG embutido sem exigir arquivo. Imagem `data:` nao
    # executa script, entao o risco e de conteudo, nao de codigo.
    #
    # `blob:` (2026-08-02) e o print da tela do apontamento. A imagem NAO pode
    # ir num `<img src="/api/...">` direto: navegacao do navegador nao envia o
    # cabecalho Authorization e o endpoint responderia 401 — o mesmo motivo
    # pelo qual o XLSX e o pacote sao baixados por fetch. Entao o caminho e
    # fetch autenticado -> blob -> createObjectURL, e sem `blob:` aqui o
    # navegador recusa a imagem SEM erro visivel na tela (so um aviso no
    # console), que e a falha mais cara de diagnosticar que existe.
    #
    # `blob:` so referencia bytes que ESTA pagina ja buscou: nao e uma origem
    # remota, e nao amplia o que pode entrar. A alternativa (`data:` base64)
    # ja passaria pela politica atual, mas infla um PNG de 887 KB para ~1,2 MB
    # de string no DOM.
    ("img-src", "'self' data: blob:"),
    # SEM 'unsafe-inline' desde 2026-08-04 (SEG-7): o JS da tela mora em
    # `/static/app.js`. Esta e a diretiva que decide se o payload do A.1
    # EXECUTA — `'unsafe-inline'` autoriza `<img src=x onerror=...>`, e sem ele
    # o navegador recusa tanto o atributo de evento quanto qualquer `<script>`
    # injetado no corpo da pagina. Nao recolocar sem ler a secao "A divida do
    # 'unsafe-inline' foi QUITADA" no topo deste arquivo.
    ("script-src", "'self'"),
    # `style-src` CONTINUA com 'unsafe-inline', e e divida declarada: sobraram um
    # bloco `<style>` (animacao da barra de progresso) e dois atributos `style=`.
    # E de outra natureza — CSS injetado nao executa codigo.
    ("style-src", "'self' 'unsafe-inline'"),
    # fetch/XHR so para a propria origem. E esta diretiva que impede o token do
    # `localStorage` de ser enviado para o servidor de um atacante.
    ("connect-src", "'self'"),
    # A tela nao usa Web Worker; negar fecha um caminho de execucao.
    ("worker-src", "'none'"),
)

_CSP_DOCS: tuple[tuple[str, str], ...] = (
    ("default-src", "'self'"),
    ("base-uri", "'self'"),
    ("object-src", "'none'"),
    ("frame-ancestors", "'none'"),
    ("form-action", "'self'"),
    ("img-src", f"'self' data: {_FAVICON_DOCS} {_CDN_DOCS} {_LOGO_REDOC}"),
    ("script-src", f"'self' 'unsafe-inline' {_CDN_DOCS}"),
    ("style-src", f"'self' 'unsafe-inline' {_CDN_DOCS} {_FONTES_CSS_DOCS}"),
    ("font-src", f"'self' data: {_FONTES_ARQUIVO_DOCS}"),
    # O `/openapi.json` e buscado da propria origem.
    ("connect-src", "'self'"),
    # O ReDoc roda o parser num Web Worker criado a partir de um blob.
    ("worker-src", "'self' blob:"),
)


def _montar(diretivas: Iterable[tuple[str, str]]) -> str:
    """Junta as diretivas no formato do cabecalho: `nome valor; nome valor`."""
    return "; ".join(f"{nome} {valor}" for nome, valor in diretivas)


def politica_csp(caminho: str) -> str:
    """
    Politica de CSP que vale para um caminho.

    Recebe o caminho (e nao a requisicao inteira) para poder ser exercitada por
    teste sem subir servidor nem montar ASGI.
    """
    if caminho in CAMINHOS_DOCS:
        return _montar(_CSP_DOCS)
    return _montar(_CSP_APLICACAO)


def cabecalhos_de_seguranca(caminho: str, esquema: str = "http") -> dict[str, str]:
    """
    Cabecalhos que devem sair em qualquer resposta para `caminho`.

    Args:
        caminho: `scope["path"]` da requisicao.
        esquema: `http` ou `https`. So muda uma coisa — o HSTS, que nao faz
                 sentido (e nao e emitido) fora de TLS.
    """
    cabecalhos = {
        "Content-Security-Policy": politica_csp(caminho),
        # Impede o navegador de "adivinhar" o tipo do conteudo. Sem isso, um
        # arquivo enviado por um usuario e devolvido para download pode ser
        # interpretado como HTML e executar script na NOSSA origem — e este
        # sistema existe justamente para receber arquivo de terceiro.
        "X-Content-Type-Options": "nosniff",
        # Legado, para navegador que nao entende `frame-ancestors`. Os dois
        # dizem a mesma coisa de proposito: quem entende o novo ignora o velho.
        "X-Frame-Options": "DENY",
        # A URL da tela nao carrega segredo, mas tambem nao ha nada que precise
        # do Referer. Nao mandar e o unico ajuste que realmente acrescenta algo
        # (o padrao dos navegadores ja e `strict-origin-when-cross-origin`).
        "Referrer-Policy": "no-referrer",
        # Nenhuma dessas capacidades e usada. Negar explicitamente evita que um
        # script injetado peca camera/microfone/localizacao ao usuario — o
        # dialogo do navegador nem chega a aparecer.
        "Permissions-Policy": (
            "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
            "magnetometer=(), microphone=(), payment=(), usb=()"
        ),
        # `no-cache` = "pode guardar, mas PERGUNTE antes de usar". Nao e
        # `no-store`: o ETag continua valendo e a resposta reaproveitada custa um
        # 304 de alguns bytes, nao o download inteiro.
        #
        # Entrou em 2026-08-04, com a auditoria, por uma forma de falha que o
        # SEG-7 criou: a tela e o JavaScript viraram DOIS arquivos, e nenhum dos
        # dois tinha `Cache-Control`. Sem ele o navegador aplica frescor
        # heuristico e pode servir do cache SEM revalidar — o que permite a
        # combinacao nova e silenciosa de **HTML novo com app.js velho** (ou o
        # inverso). Enquanto o JS vivia dentro do HTML isso nao existia: cache
        # velho trazia os dois juntos, coerentes.
        #
        # O sintoma de uma divergencia dessas e o pior possivel para diagnosticar:
        # uma funcao que "nao existe", um campo da API que a tela ignora, um botao
        # que nao responde — tudo isso sem erro visivel e sem nada no servidor.
        #
        # `private` entrou em 2026-08-05, e a razao e um defeito que este proprio
        # middleware havia criado. Ele SOBRESCREVE o cabecalho (`cabecalhos[nome]
        # = valor`, nao `setdefault`), e a rota que serve o print das telas
        # definia `private, max-age=3600` com um comentario explicando o motivo:
        # e a tela do curso do cliente, e sem `private` um proxy corporativo pode
        # guardar a imagem e servi-la para outra pessoa. Desde a entrada do
        # `no-cache` esse `private` estava sendo apagado em silencio — a rota
        # declarava uma politica que nunca chegava ao navegador.
        #
        # A correcao e no valor GLOBAL, e nao em deixar a rota vencer: **toda**
        # resposta deste sistema e conteudo de cliente (o relatorio XLSX, o
        # pacote ZIP, os apontamentos em JSON, os prints das telas). Nao havia
        # uma rota a excetuar — havia um padrao errado.
        #
        # `no-cache` (revalide sempre) + `private` (nenhum cache COMPARTILHADO
        # guarda) resolvem coisas diferentes e nao competem: o primeiro impede a
        # divergencia HTML/JS do SEG-7, o segundo e confidencialidade.
        "Cache-Control": "no-cache, private",
    }

    if esquema == "https":
        # 1 ano, subdominios inclusos. Ver a secao "O que NAO esta aqui": por
        # HTTP este cabecalho nao sai, porque seria ignorado hoje e perigoso
        # depois.
        cabecalhos["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    return cabecalhos


class CabecalhosDeSeguranca:
    """
    Middleware ASGI puro que acrescenta os cabecalhos a toda resposta.

    Por que ASGI puro e nao `BaseHTTPMiddleware`: o `BaseHTTPMiddleware` do
    Starlette embrulha a resposta inteira num objeto proprio para poder mexer
    nela. Aqui nao ha nada a fazer com o CORPO — so com os cabecalhos — e o
    sistema devolve arquivos grandes (`FileResponse` do pacote SCORM revisado,
    XLSX, ZIP de ate dezenas de MB). Interceptar so o `http.response.start`
    mantem o streaming e a `BackgroundTask` intactos, e nao ha caminho pelo qual
    este middleware possa segurar bytes na memoria.

    Os cabecalhos sao SOBRESCRITOS, nao acrescentados: se um endpoint devolvesse
    uma CSP mais fraca, deixar a dele valer seria uma brecha silenciosa. Hoje
    nenhum endpoint define qualquer um deles.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # WebSocket e lifespan nao tem cabecalho de resposta HTTP; passam reto.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        calculados = cabecalhos_de_seguranca(
            scope.get("path", ""), scope.get("scheme", "http")
        )

        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                cabecalhos = MutableHeaders(scope=mensagem)
                for nome, valor in calculados.items():
                    cabecalhos[nome] = valor
            await send(mensagem)

        await self.app(scope, receive, enviar)
