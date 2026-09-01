"""
services/baixador.py
====================

Baixa um curso publicado na web e o empacota como `.zip`, para entrar no mesmo
pipeline de sempre (Fase 2).

Por que empacotar em vez de processar direto
--------------------------------------------
O sistema inteiro — extracao, ancoragem, relatorio — ja trabalha sobre uma
pasta extraida de um `.zip`. Entregando um `.zip`, a entrada por URL vira mais
uma origem de arquivo, e nao um segundo caminho de processamento que precisaria
ser mantido em paralelo (e que divergiria).

O que e baixado, e o que NAO e
------------------------------
So o que o extrator sabe ler: `.html`, `.js` e `.json`. Imagem, video e fonte
ficam de fora de proposito — sao a quase totalidade do peso de um curso e
**nenhum byte deles seria revisado**. Num curso real da CAIXA isso e a
diferenca entre baixar 220 KB e baixar dezenas de megabytes.

Consequencia declarada: o pacote montado aqui **nao e um curso funcional**. E
material de leitura para revisao, e nao deve ser publicado em lugar nenhum.

Seguranca (SSRF)
----------------
Este e o primeiro ponto do sistema em que o SERVIDOR faz requisicao para um
endereco que o USUARIO forneceu. Sem trava, viraria um proxy para a rede
interna: bastaria pedir `http://169.254.169.254/...` para ler credenciais de
nuvem, ou `http://localhost:6379` para falar com o Redis.

As defesas, todas obrigatorias:
    - so `http`/`https`;
    - o host e RESOLVIDO e o IP conferido antes de conectar — nome publico que
      aponta para IP privado (rebinding) e recusado;
    - redirecionamento e re-verificado a cada salto, pelo mesmo motivo;
    - lista branca opcional (`BAIXADOR_HOSTS`), para quem quiser restringir
      ainda mais;
    - tetos de arquivos, bytes e profundidade, para um site enorme (ou um laco
      de links) nao consumir o worker.
"""

import contextlib
import ipaddress
import logging
import os
import re
import socket
import time
import zipfile
from urllib.parse import urljoin, urlparse, urlunparse

import httpx

logger = logging.getLogger(__name__)


class ErroDownload(Exception):
    """O download nao pode ser concluido. A mensagem vai para o usuario."""


# Extensoes que o extrator le. Baixar alem disso e pagar banda por byte que
# ninguem vai revisar.
EXTENSOES_BAIXADAS = (".html", ".htm", ".js", ".json")

# Acrescentadas SO quando a revisao pede analise de telas (2026-08-02).
#
# Sem CSS a pagina renderiza sem layout e com fonte serifada de recuo — medido
# no Builder da Revvo: o conteudo aparece, a APARENCIA nao. Mandar isso para a
# IA de visao produziria achado sobre uma tela que o aluno nunca vera, que e o
# oposto do que a analise visual existe para fazer.
#
# Sem imagem, metade dos defeitos visuais some: texto sobre imagem, icone
# quebrado, contraste. Nao ha analise visual util sem elas.
#
# Fica fora do download padrao porque, para revisao de TEXTO, nenhum byte
# disso seria lido — a decisao original (v2.0) continua certa para aquele caso.
EXTENSOES_PARA_TELAS = (
    ".css", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico",
    ".woff", ".woff2", ".ttf", ".otf",
)

# --- Chave de habilitacao (P0.4 do release de 31/08) -----------------------
# A entrada por endereco nasce DESLIGADA fora de desenvolvimento.
#
# Duas razoes, e a segunda pesa mais que a primeira:
#
# 1. E o unico ponto do sistema em que o SERVIDOR busca um endereco que o
#    USUARIO forneceu. As defesas acima existem e foram testadas sem rede
#    (`testar_baixador`), mas SSRF e a classe de defeito em que "testado" e
#    "seguro" se distanciam mais: resolucao que muda entre a checagem e a
#    conexao, redirecionamento, prefixo irmao. Numa maquina exposta a internet
#    (decisao da §6 do plano) o custo de estar errado e a rede interna inteira.
# 2. **A funcionalidade ja foi descartada como produto** — decisao do
#    responsavel em 2026-08-01, registrada na v2.0 §4.3: para Storyline o
#    caminho e o Word, que entrega tudo que o link entregaria e mais. Ou seja,
#    isto e codigo vivo de uma funcionalidade que ninguem pediu para manter.
#    Desligar por padrao nao tira nada de ninguem.
#
# Assimetria deliberada, a mesma do MOD-1 e do M19: **ausencia e estado
# legitimo** (em dev liga, fora de dev desliga) e **valor invalido FECHA**, com
# o valor errado na mensagem. Fechar no valor invalido e o contrario do que o
# MOD-1 faz com modelo desconhecido, e de proposito: la o custo de errar e uma
# revisao recusada; aqui e um proxy aberto para a rede interna. Portao de
# seguranca falha fechado.
_URL_LIGADA = ("1", "true", "sim", "on", "yes")
_URL_DESLIGADA = ("0", "false", "nao", "não", "off", "no")


def entrada_por_url_ativa() -> tuple[bool, str]:
    """
    A entrada por endereco esta habilitada? E por que.

    Lida a CADA chamada, como o provedor de IA (CFG-1) e a versao do prompt
    (PRO-1): ligar ou desligar nao exige reiniciar a API.

    Returns:
        (ativa, motivo) — `motivo` e escrito para o usuario ler na recusa,
        nunca para log. Quem le acabou de colar um endereco e clicar.
    """
    from app.core import ambiente  # noqa: PLC0415 - evita ciclo no import

    bruto = os.getenv("ENTRADA_URL_ATIVA", "").strip().lower()
    if not bruto:
        # `ambiente.e_dev()` LEVANTA quando `APP_ENV` tem valor desconhecido —
        # é a assimetria do M19, e ela está certa: `prod` digitado em vez de
        # `producao` não pode virar `dev` em silêncio. Mas aqui a exceção não
        # pode subir: este código roda dentro de um endpoint, e transformaria
        # uma recusa explicável (403) num 500 sem causa. Fecha, que é o lado
        # seguro, e diz o que houve.
        try:
            dev = ambiente.e_dev()
        except Exception as e:  # noqa: BLE001 - qualquer leitura ruim FECHA
            logger.warning(
                "APP_ENV ilegivel (%s); a entrada por endereco fica "
                "DESLIGADA.", e,
            )
            return False, (
                "A revisão por endereço web está desligada: o ambiente "
                "(APP_ENV) está configurado com um valor que o sistema não "
                "reconhece."
            )
        if dev:
            return True, "ambiente de desenvolvimento"
        return False, (
            "A revisão por endereço web está desligada nesta instalação. "
            "Envie o curso como arquivo .zip publicado — o resultado é o "
            "mesmo, e é o caminho que este sistema mantém."
        )
    if bruto in _URL_LIGADA:
        return True, "habilitada por ENTRADA_URL_ATIVA"
    if bruto in _URL_DESLIGADA:
        return False, (
            "A revisão por endereço web está desligada nesta instalação. "
            "Envie o curso como arquivo .zip publicado."
        )
    # Valor que ninguem consegue ler como sim ou nao. Fecha, e diz qual foi —
    # cair no padrao aqui esconderia justamente o caso em que quem operou
    # pensou ter ligado a funcionalidade e nao ligou.
    logger.warning(
        "ENTRADA_URL_ATIVA=%r nao e um valor reconhecido; a entrada por "
        "endereco fica DESLIGADA. Use 1 ou 0.", bruto,
    )
    return False, (
        f"A revisão por endereço web está desligada: o valor configurado "
        f"em ENTRADA_URL_ATIVA ({bruto!r}) não é 1 nem 0."
    )


# Tetos. Generosos para curso real, apertados o bastante para um site grande
# nao virar um download infinito dentro do worker.
MAX_ARQUIVOS: int = int(os.getenv("BAIXADOR_MAX_ARQUIVOS", "300"))
MAX_BYTES: int = int(os.getenv("BAIXADOR_MAX_BYTES", str(80 * 1024**2)))
MAX_PROFUNDIDADE: int = int(os.getenv("BAIXADOR_PROFUNDIDADE", "3"))
TIMEOUT: float = float(os.getenv("BAIXADOR_TIMEOUT", "30"))

# P1.2 (2026-09-01). Os tres tetos que faltavam.
#
# `MAX_BYTES` acima era conferido SO no topo do laco, e o corpo era lido
# com `resposta.content` — isto e, uma unica resposta entrava inteira na
# memoria do processo da API antes de qualquer conta. Um servidor hostil
# (ou um curso mal publicado) respondendo 5 GB derrubava a API, e o teto
# agregado so descobria depois. Agora a leitura e em blocos e para no
# limite — a mesma tecnica que a extracao de ZIP ja usa desde sempre:
# contar os bytes REAIS que saem do fluxo, sem confiar em cabecalho.
MAX_BYTES_POR_RESPOSTA: int = int(
    os.getenv("BAIXADOR_MAX_BYTES_RESPOSTA", str(20 * 1024**2))
)

# Orcamento de tempo da operacao INTEIRA. O `TIMEOUT` acima e por
# requisicao: 300 arquivos a 29 s cada cabem nele e somam duas horas e
# meia dentro de um endpoint sincrono.
MAX_SEGUNDOS_TOTAL: float = float(
    os.getenv("BAIXADOR_MAX_SEGUNDOS_TOTAL", "120")
)

# Saltos de redirecionamento. Era um `5` solto no meio do laco; vira
# constante porque e um limite de seguranca, e limite de seguranca que so
# existe como literal nao aparece para quem procura por eles.
MAX_REDIRECIONAMENTOS: int = int(
    os.getenv("BAIXADOR_MAX_REDIRECIONAMENTOS", "5")
)

# Lista branca opcional: vazia = qualquer host publico. Existe para quem
# preferir restringir a origem, sem impedir os testes de ferramenta nova.
_HOSTS_PERMITIDOS: frozenset[str] = frozenset(
    h.strip().lower()
    for h in os.getenv("BAIXADOR_HOSTS", "").split(",")
    if h.strip()
)

# `src`/`href` de tag. Aspas simples e duplas; ignora o resto do atributo.
_RE_REFERENCIA = re.compile(
    r"""(?:src|href)\s*=\s*(?:"([^"]+)"|'([^']+)')""", re.I
)


def _conferir_endereco(url: str) -> str | None:
    """
    Recusa endereco que nao deve ser buscado pelo servidor.

    Resolve o nome ANTES de conectar e confere TODOS os IPs devolvidos: um
    host publico pode apontar para `127.0.0.1` ou para a faixa de metadados da
    nuvem, e confiar no nome deixaria a porta aberta.

    **Devolve o IP validado (EST-3, 2026-09-01), e devolver e o ponto.** Ate
    esta data a funcao so recusava, e quem conectava era o `httpx` — que
    resolve o nome DE NOVO. Entre a nossa conferencia e a conexao dele havia
    uma janela: um servidor de DNS hostil (ou envenenado) devolve um IP
    publico na primeira consulta e `169.254.169.254` na segunda, e o
    endereco de metadados da nuvem passa a ser buscado com a nossa
    conferencia tendo dito "e publico". E o DNS rebinding, e nenhum limite de
    bytes ou de tempo o alcanca — e mecanismo, nao teto.

    Devolvendo o IP, o chamador conecta NAQUELE endereco (com `Host` e SNI
    preservados), e a segunda resolucao deixa de existir.

    Devolve `None` quando nao ha o que fixar (nao deveria acontecer com host
    resolvido); o chamador trata como "seguir sem fixar", que e o
    comportamento anterior — pior que fixar, melhor que recusar um download
    legitimo por um detalhe de plataforma.
    """
    partes = urlparse(url)

    if partes.scheme not in ("http", "https"):
        raise ErroDownload(
            f"Endereco recusado: apenas http e https sao aceitos (veio {partes.scheme!r})."
        )

    host = (partes.hostname or "").lower()
    if not host:
        raise ErroDownload("Endereco sem host.")

    if _HOSTS_PERMITIDOS and host not in _HOSTS_PERMITIDOS:
        raise ErroDownload(
            f"Host {host!r} nao esta na lista de origens permitidas "
            "(BAIXADOR_HOSTS)."
        )

    try:
        infos = socket.getaddrinfo(host, partes.port or (443 if partes.scheme == "https" else 80))
    except socket.gaierror as e:
        raise ErroDownload(f"Nao foi possivel resolver o endereco {host!r}: {e}") from e

    primeiro: str | None = None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        # `is_global` cobre de uma vez privado, loopback, link-local (onde vive
        # o endpoint de metadados da nuvem), multicast e reservado.
        if not ip.is_global:
            raise ErroDownload(
                f"Endereco recusado: {host!r} resolve para {ip}, que e um "
                "endereco interno. O servidor nao busca conteudo da propria rede."
            )
        if primeiro is None:
            primeiro = str(ip)

    # TODOS foram validados acima; fixa-se o primeiro. Nao ha tentativa nos
    # demais se ele nao conectar, e isso e escolha: tentar o proximo exigiria
    # repetir a conferencia a cada tentativa (o conjunto pode mudar entre
    # consultas, que e justamente o ataque) e o ganho seria resiliencia num
    # caminho que ja nasce desligado fora de dev.
    return primeiro


def _fixar_ip(url: str, ip: str | None) -> tuple[str, dict, dict]:
    """
    Reescreve a URL para conectar no IP JA VALIDADO, preservando a identidade.

    Devolve `(url_no_ip, cabecalhos, extensoes)`:

    - a URL troca so o host pelo IP — esquema, porta, caminho e query ficam;
    - `Host` continua sendo o nome, senao servidor com virtual host devolve o
      site errado (ou 404), e o download traria outro conteudo;
    - `sni_hostname` continua sendo o nome, e ele faz DUAS coisas: escolhe o
      certificado no servidor (SNI) e e o nome contra o qual o certificado e
      VERIFICADO. Sem ele, conectar por IP faria a verificacao comparar o
      certificado com o IP e toda origem HTTPS seria recusada — trocar
      "rebinding possivel" por "HTTPS quebrado" nao e conserto.

    Com `ip=None` devolve a URL como veio: seguir sem fixar e o comportamento
    anterior, e nao ha por que recusar um download legitimo por nao ter
    conseguido fixar.
    """
    if not ip:
        return url, {}, {}
    p = urlparse(url)
    host = (p.hostname or "").lower()
    # IPv6 na URL vai entre colchetes; `Host` mantem o NOME, com porta quando
    # ela existe, porque porta faz parte da identidade do virtual host.
    literal = f"[{ip}]" if ":" in ip else ip
    autoridade = f"{literal}:{p.port}" if p.port else literal
    cabecalho_host = f"{host}:{p.port}" if p.port else host
    url_no_ip = urlunparse(
        (p.scheme, autoridade, p.path or "/", p.params, p.query, "")
    )
    return url_no_ip, {"Host": cabecalho_host}, {"sni_hostname": host}


def _normalizar(url: str) -> str:
    """Remove fragmento e normaliza, para nao baixar a mesma pagina duas vezes."""
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc, p.path or "/", p.params, p.query, ""))


def endereco_para_registro(url: str) -> str:
    """
    O endereco reduzido ao que pode ser ESCRITO em log e auditoria.

    Devolve `esquema://host/caminho` e mais nada: sem query, sem fragmento,
    sem `params`, sem `usuario:senha@`.

    Existe porque `_normalizar` PRESERVA a query de proposito — ela faz parte
    da identidade da pagina e duas URLs que so diferem na query sao paginas
    diferentes. O efeito colateral e que a query chega inteira ao log e a
    TRILHA DE AUDITORIA, e query e onde moram tokens de acesso: um curso
    publicado atras de link assinado (`?token=...`, `?Signature=...`) teria o
    segredo gravado em texto no banco, que e a forma de vazamento que este
    projeto ja pagou uma vez — o `API Key.txt` do SEG-5, so que gerado pelo
    proprio sistema e sem ninguem para apagar depois.

    O caminho FICA porque ele e o que identifica o curso, e sem ele o registro
    nao serve para nada ("baixamos algo de algum lugar do dominio X").
    """
    p = urlparse(url or "")
    # `hostname` (e nao `netloc`) descarta `usuario:senha@`; a porta volta
    # quando existe, porque ela e parte de onde se foi.
    host = p.hostname or ""
    if p.port:
        host = f"{host}:{p.port}"
    return urlunparse((p.scheme, host, p.path or "/", "", "", ""))


def _e_baixavel(url: str, base: str, com_midia: bool = False) -> bool:
    """
    Decide se vale baixar: mesma origem, dentro do curso, extensao conhecida.

    Restringir ao PREFIXO da URL inicial — e nao so ao host — importa: um
    curso em `/CAIXA/proficiencia/gov/v02/` nao deve arrastar o site inteiro
    do dominio junto.

    `com_midia` acrescenta CSS, imagem e fonte. Ligado apenas quando a revisao
    pede analise de telas — ver `EXTENSOES_PARA_TELAS`.
    """
    p, b = urlparse(url), urlparse(base)
    if (p.scheme, p.netloc) != (b.scheme, b.netloc):
        return False
    if not p.path.startswith(b.path.rsplit("/", 1)[0]):
        return False
    caminho = p.path.lower()
    aceitas = EXTENSOES_BAIXADAS + (EXTENSOES_PARA_TELAS if com_midia else ())
    # Caminho sem extensao e tratado como pagina (diretorio com index).
    return caminho.endswith(aceitas) or "." not in caminho.rsplit("/", 1)[-1]


def _nome_interno(url: str, base: str) -> str:
    """Caminho do arquivo DENTRO do .zip, relativo a raiz do curso."""
    p, b = urlparse(url), urlparse(base)
    raiz = b.path.rsplit("/", 1)[0]
    if p.path.startswith(raiz):
        relativo = p.path[len(raiz):].lstrip("/") or "index.html"
    else:
        # Fora da arvore da base — acontece com o reconhecedor do Builder, cujas
        # paginas vivem em `/preview/get_page_content/...` enquanto a base e
        # `/preview/project/<id>/public`. Cortar pelo tamanho da raiz produziria
        # um caminho picado no meio de um segmento; o caminho inteiro, sem a
        # barra inicial, e correto e continua legivel no relatorio.
        relativo = p.path.lstrip("/") or "index.html"
    if relativo.endswith("/"):
        relativo += "index.html"
    if "." not in relativo.rsplit("/", 1)[-1]:
        relativo += "/index.html" if not relativo.endswith("/") else "index.html"
    # Nunca deixa o caminho escapar da raiz do zip.
    partes = [p for p in relativo.split("/") if p not in ("", ".", "..")]
    return "/".join(partes) or "index.html"


# --- Reconhecedor: Builder da Revvo ----------------------------------------
# O Builder e uma aplicacao Livewire: a pagina inicial NAO contem o curso, mas
# contem o INVENTARIO completo dele (uma entrada por pagina, com id e titulo)
# dentro do snapshot que o Livewire embute no HTML. Cada pagina e servida por
# um endpoint proprio.
#
# Isto e um caso ESPECIAL de proposito, e nao uma tentativa de adivinhar
# aplicacoes JavaScript em geral: o Builder e da propria Revvo, e a rota veio
# de observacao direta da rede, nao de suposicao.
#
# TEMPORARIO. A solucao acordada e o Builder expor um endpoint proprio para
# revisao (ver REQUISITOS-v2.0 §4.9). Enquanto isso nao existe, este caminho
# evita que o revisor tenha de copiar 5, 11 ou 40 telas na mao.
_RE_BUILDER_PROJETO = re.compile(
    r"^https?://builder\.revvo\.com\.br/preview/project/(\d+)/", re.I
)
_RE_SNAPSHOT = re.compile(r'wire:snapshot="(.*?)"', re.S)

# Idioma do conteudo. O `lang` do HTML diz "en" (e da interface do editor,
# nao do curso), entao nao serve. Os cursos da Revvo sao em portugues; fica
# configuravel para o dia em que houver curso em outro idioma.
IDIOMA_BUILDER: str = os.getenv("BUILDER_IDIOMA", "pt-BR")


def _paginas_do_builder(html_inicial: str) -> list[str]:
    """
    Extrai os ids das paginas do snapshot Livewire da pagina inicial.

    Devolve lista vazia (em vez de levantar) quando a estrutura nao for a
    esperada: o Builder pode mudar, e nesse caso o baixador segue pelo caminho
    generico em vez de falhar a revisao inteira.
    """
    import html as _html
    import json as _json

    achado = _RE_SNAPSHOT.search(html_inicial)
    if not achado:
        return []
    try:
        dados = _json.loads(_html.unescape(achado.group(1)))["data"]
        paginas = dados["previewPages"][0]
    except (KeyError, IndexError, ValueError, TypeError):
        logger.info("Builder: snapshot presente mas sem previewPages reconheciveis.")
        return []

    ids: list[str] = []
    for pagina in paginas:
        # A entrada vem embrulhada em lista pelo formato do Livewire.
        item = pagina[0] if isinstance(pagina, list) and pagina else pagina
        if isinstance(item, dict) and item.get("id") is not None:
            ids.append(str(item["id"]))
    return ids


def _resolver_base(url: str) -> str:
    """
    Descobre a URL que de fato serve o curso, seguindo redirecionamento.

    Importa mais do que parece. `.../gov/v02` redireciona para `.../gov/v02/`,
    e a barra final muda o que e considerado "dentro do curso": sem ela, o
    diretorio de referencia vira `/gov`, e o baixador passaria a aceitar
    tambem `v01`, `v03` e qualquer outro irmao — arrastando versoes antigas do
    curso para dentro da revisao.

    Cada salto e reconferido: um redirecionamento e uma URL nova, e vale a
    mesma regra de endereco interno.
    """
    atual = _normalizar(url)
    try:
        with httpx.Client(timeout=TIMEOUT, follow_redirects=False) as cliente:
            for _ in range(5):
                resposta = cliente.head(atual)
                if not resposta.is_redirect:
                    break
                destino = _normalizar(urljoin(atual, resposta.headers["location"]))
                _conferir_endereco(destino)
                atual = destino
    except ErroDownload:
        raise
    except httpx.HTTPError:
        # HEAD pode nao ser suportado; nesse caso segue com a URL informada e
        # o GET adiante resolve o redirecionamento do mesmo jeito.
        pass
    return atual


@contextlib.contextmanager
def _abrir_em_fluxo(cliente, url: str):
    """
    Abre a resposta EM FLUXO, seguindo redirecionamento com o endereco
    reconferido e o IP fixado a cada salto.

    Existe porque o `httpx` nao sabe fazer as duas coisas que este download
    precisa entre um salto e outro: reconferir o destino (SSRF) e reconectar
    no IP que a conferencia validou (rebinding). Por isso `follow_redirects`
    e `False` no cliente e o laco mora aqui.

    **O corpo nao e lido em lugar nenhum desta funcao.** `stream()` devolve
    assim que os CABECALHOS chegam, e e isso que torna o teto de bytes um
    teto de MEMORIA e nao so do que fica retido: o chamador conta os blocos e
    para. Ate 2026-09-01 aqui havia `cliente.get()`, que materializa o corpo
    inteiro antes de qualquer conta — o teto existia e chegava tarde.

    A resposta de um redirecionamento e FECHADA sem ler: `location` esta no
    cabecalho, e o corpo de um 302 nao interessa a ninguem.

    Devolve `(resposta, url_final)`. A URL final e a do ultimo salto, e o
    chamador precisa dela para resolver os links relativos da pagina — usar a
    original faria toda pagina redirecionada montar caminho errado.
    """
    atual = url
    saltos = 0
    while True:
        ip = _conferir_endereco(atual)
        alvo, cabecalhos, extensoes = _fixar_ip(atual, ip)
        ctx = cliente.stream("GET", alvo, headers=cabecalhos,
                             extensions=extensoes)
        resposta = ctx.__enter__()
        if resposta.is_redirect and saltos < MAX_REDIRECIONAMENTOS:
            destino = _normalizar(urljoin(atual, resposta.headers["location"]))
            ctx.__exit__(None, None, None)
            atual, saltos = destino, saltos + 1
            continue
        try:
            yield resposta, atual
        finally:
            ctx.__exit__(None, None, None)
        return


def baixar_curso(url: str, destino_zip: str, com_midia: bool = False) -> dict:
    """
    Baixa o curso publicado em `url` e grava um `.zip` em `destino_zip`.

    `com_midia=True` traz tambem CSS, imagem e fonte, para que as telas possam
    ser RENDERIZADAS depois. Pedido so quando a revisao inclui analise de
    telas: para revisao de texto nenhum byte disso seria lido, e o pacote
    passaria de ~200 KB para alguns MB sem nada em troca.

    Returns:
        Resumo com o que foi baixado — vai para o log e para a resposta da API.

    Raises:
        ErroDownload: endereco recusado, pagina inicial inacessivel ou nenhum
            arquivo utilizavel encontrado.
    """
    _conferir_endereco(url)

    base = _resolver_base(url)
    fila: list[tuple[str, int]] = [(base, 0)]
    vistos: set[str] = {base}
    baixados: dict[str, bytes] = {}
    total_bytes = 0
    ignorados = 0
    comeco = time.monotonic()
    truncado_por_tempo = False

    with httpx.Client(
        timeout=TIMEOUT,
        # Redirecionamento e seguido MANUALMENTE para reconferir o destino a
        # cada salto: seguir automatico deixaria um redirect levar o servidor
        # para a rede interna, exatamente o que `_conferir_endereco` impede.
        follow_redirects=False,
        headers={"User-Agent": "RevvoRevisor/1.0 (revisao linguistica)"},
    ) as cliente:
        while fila:
            # O relogio da operacao inteira (P1.2): `TIMEOUT` e por
            # requisicao, e 300 requisicoes dentro do limite dele somam
            # horas num endpoint sincrono.
            if time.monotonic() - comeco > MAX_SEGUNDOS_TOTAL:
                logger.warning(
                    "Download interrompido pelo tempo (%ds): %d arquivo(s).",
                    int(MAX_SEGUNDOS_TOTAL), len(baixados),
                )
                truncado_por_tempo = True
                break
            if len(baixados) >= MAX_ARQUIVOS or total_bytes >= MAX_BYTES:
                logger.warning(
                    "Download interrompido pelo teto: %d arquivo(s), %d byte(s).",
                    len(baixados), total_bytes,
                )
                break

            atual, profundidade = fila.pop(0)

            # O bloco inteiro roda DENTRO do fluxo aberto: a leitura por
            # blocos so existe enquanto a resposta esta viva, e fecha-la
            # antes deixaria `iter_bytes` sem de onde ler.
            try:
                with _abrir_em_fluxo(cliente, atual) as (resposta, atual_final):
                    atual = atual_final
                    if resposta.status_code >= 400:
                        if atual == base:
                            raise ErroDownload(
                                "O endereco informado respondeu HTTP "
                                f"{resposta.status_code}."
                            )
                        ignorados += 1
                        continue

                    # Dois tetos por resposta (P1.2, 2026-09-01): o desta resposta e
                    # o agregado, conferidos DURANTE a leitura. Antes, o agregado so
                    # era olhado no topo da volta seguinte do laco — uma resposta
                    # sozinha podia passar de `MAX_BYTES` inteira sem nada reclamar.
                    #
                    # `Content-Length` NAO decide nada: e cabecalho, e quem responde o
                    # controla. Quem decide sao os bytes contados — a mesma regra do
                    # upload e da extracao de ZIP.
                    #
                    # **EST-3 (2026-09-01): agora limita o que e RECEBIDO.** Ate
                    # esta data o `cliente.get()` acima materializava o corpo
                    # inteiro antes de qualquer conta, entao o teto valia para o
                    # que ficava RETIDO e uma resposta de 5 GB ainda ocupava 5 GB
                    # por um instante — no processo da API, que e onde este
                    # download roda. Com `_abrir_em_fluxo` a resposta chega pelos
                    # cabecalhos e o corpo so existe bloco a bloco: passar do teto
                    # interrompe a leitura, e o resto nunca e recebido.
                    #
                    # O historico fica porque ele e o motivo de a asercao ser como
                    # e: a primeira versao deste bloco AFIRMAVA limitar memoria, e
                    # uma mutacao mostrou que nao limitava — o teste continuava
                    # verde com `[resposta.content]` no lugar do laco. Aquela
                    # mutacao agora e impossivel de passar despercebida, porque
                    # `resposta.content` levanta em resposta de fluxo nao lida.
                    pedacos: list[bytes] = []
                    desta_resposta = 0
                    grande_demais = False
                    for bloco in resposta.iter_bytes(64 * 1024):
                        desta_resposta += len(bloco)
                        if (desta_resposta > MAX_BYTES_POR_RESPOSTA
                                or total_bytes + desta_resposta > MAX_BYTES):
                            grande_demais = True
                            break
                        pedacos.append(bloco)
                    resposta.close()

                    if grande_demais:
                        # O endereco RAIZ grande demais e recusa do pedido: seguir
                        # daria um pacote sem o curso. Um recurso interno grande
                        # demais e ignorado, como os outros erros de recurso.
                        if atual == base:
                            raise ErroDownload(
                                "O endereco informado devolveu uma resposta grande "
                                "demais para ser revisada."
                            )
                        logger.warning(
                            "Recurso ignorado por tamanho (%d+ bytes): %s",
                            desta_resposta, endereco_para_registro(atual),
                        )
                        ignorados += 1
                        continue

                    corpo = b"".join(pedacos)
                    total_bytes += len(corpo)
                    baixados[_nome_interno(atual, base)] = corpo

                    # So paginas HTML levam a outros arquivos; um .js nao e varrido
                    # atras de links, porque montar caminho em JavaScript e comum e
                    # tentar adivinhar geraria pedido para URL que nao existe.
                    tipo = resposta.headers.get("content-type", "")
                    if profundidade >= MAX_PROFUNDIDADE or "html" not in tipo.lower():
                        continue

                    texto = corpo.decode("utf-8", errors="replace")

                    # Reconhecedor do Builder: a pagina inicial nao tem o curso, mas
                    # tem o inventario dele. Sem isto, o download traria uma casca
                    # vazia — e o relatorio sairia dizendo que o curso nao tem texto.
                    if atual == base and _RE_BUILDER_PROJETO.match(atual):
                        ids = _paginas_do_builder(texto)
                        logger.info("Builder reconhecido: %d pagina(s) no projeto.", len(ids))
                        origem = urlparse(atual)
                        for pagina_id in ids:
                            alvo = (
                                f"{origem.scheme}://{origem.netloc}/preview/get_page_content/"
                                f"{IDIOMA_BUILDER}/{pagina_id}.html"
                            )
                            if alvo not in vistos:
                                vistos.add(alvo)
                                fila.append((alvo, profundidade + 1))
                        # A casca nao tem texto de curso e so geraria ruido no relatorio.
                        baixados.pop(_nome_interno(atual, base), None)
                        continue
                    for aspas_duplas, aspas_simples in _RE_REFERENCIA.findall(texto):
                        referencia = (aspas_duplas or aspas_simples).strip()
                        if not referencia or referencia.startswith(("data:", "#", "mailto:", "javascript:")):
                            continue
                        alvo = _normalizar(urljoin(atual, referencia))
                        if alvo in vistos or not _e_baixavel(alvo, base, com_midia):
                            continue
                        vistos.add(alvo)
                        fila.append((alvo, profundidade + 1))
            except ErroDownload:
                raise
            except httpx.HTTPError as e:
                # Cobre tambem a queda NO MEIO do corpo, que com `get()` nao
                # existia como caso separado: la o corpo ja tinha chegado
                # inteiro antes de qualquer codigo nosso rodar.
                if atual == base:
                    raise ErroDownload(
                        f"Nao foi possivel abrir o endereco informado: {e}"
                    ) from e
                logger.info("Recurso ignorado (%s): %s", type(e).__name__,
                            endereco_para_registro(atual))
                ignorados += 1
                continue

    if not baixados:
        raise ErroDownload(
            "Nenhum arquivo utilizavel foi encontrado no endereco informado."
        )

    with zipfile.ZipFile(destino_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, conteudo in baixados.items():
            zf.writestr(nome, conteudo)

    resumo = {
        "url": base,
        "arquivos": len(baixados),
        "bytes": total_bytes,
        "ignorados": ignorados,
        # `truncado` passa a incluir o corte por TEMPO (P1.2): a mensagem
        # que a tela mostra ("parte do curso pode ter ficado de fora")
        # vale igual, e omitir esse caso a faria calar justamente quando
        # o corte foi maior.
        "truncado": (len(baixados) >= MAX_ARQUIVOS
                     or total_bytes >= MAX_BYTES
                     or truncado_por_tempo),
    }
    logger.info("Curso baixado de %s: %s", endereco_para_registro(base), resumo)
    return resumo
