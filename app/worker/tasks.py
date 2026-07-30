"""
worker/tasks.py
===============

Pipeline real de processamento SCORM.

Cobertura de requisitos (base: Caderno v1.0 + Adendo v1.1 de 2026-07-25):
    RF-008/RF-009   : extracao de textos (HTML, atributos, JS).
    RF-010 a RF-018 : revisao linguistica automatizada por IA
                      (ortografia PT-BR, gramatica, pontuacao, terminologia).
    RF-031 a RF-034 : coerencia, sintaxe/paralelismo, repeticoes e fluidez
                      (promovidos de Should para MUST na v1.1).
    RF-042          : categorias de qualidade (clareza, coerencia, fluidez,
                      tom, qualidade instrucional, inclusividade).
    RF-011 a RF-014 : regras de estilo do cliente/projeto, lidas da tabela
                      `regras_estilo` com a precedencia projeto -> cliente.
                      (As referencias "RF-028 a RF-030" que este arquivo e o
                      BACKLOG traziam aqui estavam ERRADAS: no caderno, esses
                      numeros sao log de auditoria e metas de deteccao.)

    RF-016/RF-022   : persistencia dos apontamentos para triagem e relatorio.
    RNF-009         : expiracao do relatorio em 30 dias.

PENDENTE (proximos passos):
    RF-041          : criterios de qualidade por projeto, versionados, com
                      precedencia projeto -> cliente -> guia -> PT-BR geral.
    RF-035          : aplicacao de ajustes objetivos numa COPIA do pacote e
                      geracao de nova versao do .zip (estados APLICANDO_AJUSTES
                      e GERANDO_PACOTE ja reservados em StatusRevisao).
    RF-043          : diff dos ajustes aplicados no relatorio/XLSX.
    RF-044/RF-045   : renderizacao das telas e revisao visual (v1.2) —
                      estados RENDERIZANDO e REVISANDO_VISUAL reservados.

Etapas da `processar_scorm_task`:

    1. [Extraindo]     Valida o .zip (assinatura + imsmanifest.xml na raiz),
                       descompacta (anti zip-slip/zip-bomb) e extrai os
                       fragmentos de texto revisaveis (HTML/atributos/JS),
                       registrando a tela (via <title>) e o tipo de elemento.
    2. [Revisando IA]  Carrega as regras ativas do projeto do BANCO, congela
                       o conjunto usado em `revisao.regras_snapshot`, monta o
                       system prompt de auditoria e envia os fragmentos em
                       LOTES ao provedor de IA configurado (ver
                       `app/services/ia.py`). A resposta vem em JSON
                       ESTRUTURADO (schema imposto pela API).
    3. [Concluido]     Grava os apontamentos na tabela `apontamentos`,
                       enriquecidos com tela/elemento/escopo/agrupamento, e
                       define a expiracao de 30 dias do relatorio (RNF-009).

Maquina de estados:
    Pendente -> Extraindo -> Revisando IA -> Concluido
                    \\_____________\\__________-> Falha (validacao, I/O ou API)

Dependencias novas: anthropic (SDK oficial da Anthropic).
Variaveis de ambiente (a configuracao de PROVEDOR mora em `services/ia.py`):
    ANTHROPIC_API_KEY  -> credencial (obrigatoria; o SDK le automaticamente)
    IA_TEXTO_PROVEDOR  -> anthropic (default) | gemini
    IA_TEXTO_MODELO    -> modelo do provedor escolhido
    IA_TAMANHO_LOTE, IA_MAX_LOTES, IA_PARALELISMO -> orquestracao, aqui
"""

import hashlib
import json
import logging
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import anthropic
import httpx
from bs4 import BeautifulSoup

from app.core.celery_app import celery_app
from app.core.erros import ErroProcessamento, RevisaoCancelada
from app.core.progresso import (
    cancelamento_pedido,
    definir_detalhe,
    limpar_cancelamento,
    limpar_detalhe,
)
from app.services.custos import Uso, registrar_consumo
from app.services.ia import (
    ErroProvedorIA,
    ProvedorIA,
    criar_provedor,
    revisar_lote_com_retentativa,
)
from app.services.ancoragem import (
    COD_ATRIBUTO,
    COD_ATRIBUTO_SIMPLES,
    COD_JS_DUPLA,
    COD_JS_SIMPLES,
    COD_TEXTO_HTML,
    ancora_json,
    ancora_json_em_js,
    ancora_span,
    estreitar as estreitar_ancora,
    serializar as serializar_ancora,
)
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import (
    Apontamento,
    CategoriaApontamento,
    CriterioQualidade,
    EscopoApontamento,
    RegraEstilo,
    RevisaoSCORM,
    SeveridadeApontamento,
    StatusApontamento,
    StatusRevisao,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constantes de extracao
# ---------------------------------------------------------------------------
# Onde os SCORMs sao descompactados (mesma raiz configuravel do upload).
SCORM_TEMP_DIR: str = os.getenv(
    "SCORM_TEMP_DIR", os.path.join(tempfile.gettempdir(), "scorms")
)

# Protecao zip-bomb: tamanho maximo DESCOMPACTADO aceito (default 5GB).
# Um .zip de 1GB com taxa de compressao anomala (ex.: 100:1) e rejeitado.
MAX_EXTRACTED_BYTES: int = int(os.getenv("MAX_EXTRACTED_BYTES", str(5 * 1024**3)))

# Retencao do relatorio em dias (RNF-009).
RETENCAO_RELATORIO_DIAS: int = int(os.getenv("RETENCAO_RELATORIO_DIAS", "30"))

# Extensoes varridas (RF-008/RF-009).
_EXT_HTML = {".html", ".htm"}
_EXT_JS = {".js"}
_EXT_JSON = {".json"}

# Arquivos .json que sao configuracao de build, nunca conteudo de curso.
_JSON_IGNORADOS: frozenset[str] = frozenset(
    {
        "package.json", "package-lock.json", "tsconfig.json", "jsconfig.json",
        "composer.json", "bower.json", "manifest.json", ".eslintrc.json",
    }
)

# Chaves cujo VALOR e conteudo do curso. Calibrado com pacotes reais: no
# Articulate Storyline o texto das telas fica em `children`, `title`,
# `displaytext`, `slidetitle` e `altText`.
# Valores sob estas chaves passam mesmo sendo curtos ou de uma palavra —
# "Introducao" e um titulo legitimo.
_CHAVES_JSON_CONTEUDO: frozenset[str] = frozenset(
    {
        # --- observadas em pacotes reais ---
        "children", "title", "text", "alttext", "displaytext", "slidetitle",
        # --- comuns em ferramentas de autoria ---
        "label", "caption", "alt", "description", "feedback", "question",
        "answer", "heading", "subtitle", "tooltip", "placeholder", "content",
        "body", "message", "hint", "instruction", "prompt", "paragraph",
        "html", "richtext", "summary", "note",
        # --- equivalentes em portugues ---
        "titulo", "texto", "descricao", "pergunta", "resposta", "mensagem",
        "dica", "rotulo", "legenda", "conteudo", "instrucao", "corpo",
    }
)

# Chaves cujo VALOR e tecnico. Descartar por chave e mais preciso que tentar
# adivinhar pelo conteudo.
_CHAVES_JSON_TECNICAS: frozenset[str] = frozenset(
    {
        "id", "guid", "uuid", "key", "url", "href", "src", "link", "path",
        "file", "filename", "class", "classname", "style", "css", "color",
        "backgroundcolor", "bgcolor", "font", "fontfamily", "font-family",
        "fontname", "type", "kind", "tag", "target", "action", "event",
        "handler", "version", "hash", "checksum", "mimetype", "encoding",
        "format", "width", "height", "align", "valign", "position",
        # --- vistas no Storyline ---
        "lmsid", "d", "x", "y", "cx", "cy", "rx", "ry", "transform",
        "fill", "stroke", "gradient", "shadow", "filter", "clip",
    }
)

# Token com aparencia de hash ou sufixo gerado: "Char63B78109", "Charset1F52".
# Nomes de fonte do Storyline vem assim; prosa humana nunca.
_RE_TOKEN_HASH = re.compile(r"[A-Za-z]*[0-9A-F]{6,}")

# Referencia interna de motor: comeca com simbolo, ou e caminho pontuado.
_RE_REFERENCIA_INTERNA = re.compile(r"^[_$#@]|^0x[0-9A-Fa-f]+$|^[\w$]+(\.[\w$#]+){2,}$")

# Lista de numeros (coordenadas, tempos): "10 27.72 43.44 69.58".
_RE_LISTA_NUMEROS = re.compile(r"^[\d\s.,;\-]+$")

# Deteccao de JSON embutido em string JavaScript. O Articulate Storyline guarda
# o curso inteiro assim: window.globalProvideData('slide', '{"title":...}').
_RE_INICIO_JSON = re.compile(r'^\s*[\[{]\s*["\[{]')

# Atributos com texto revisavel (RF-009).
_ATRIBUTOS_REVISAVEIS = ("alt", "title", "aria-label", "placeholder")

# Strings JS entre aspas simples ou duplas (com suporte a escapes \" \').
# Regex simples de proposito — refinamentos (template literals, i18n JSON)
# ficam para iteracoes futuras.
_RE_STRING_JS = re.compile(
    r'"((?:[^"\\\n]|\\.)*)"'   # "texto"
    r"|'((?:[^'\\\n]|\\.)*)'"  # 'texto'
)

# Heuristica "parece conteudo exibido ao aluno" (RF-009 manda ignorar codigo
# tecnico): exige letra + espaco (frases) e descarta tokens tipo URL/caminho.
_RE_TEM_LETRA = re.compile(r"[A-Za-zÀ-ÿ]")

# Placeholders de sistema de template — nunca sao texto exibido ao aluno:
#   {{label}} / {{{label}}}      -> Handlebars, Mustache, Angular
#   LOCALISED_TRANSLATION        -> marcador em CAIXA_ALTA_COM_UNDERSCORE
#   XX_VARIABLE_VALUE_XX         -> marcador delimitado
#   ${variavel} / %s / {0}       -> interpolacao
_RE_PLACEHOLDER = re.compile(
    r"\{\{|\}\}|\$\{|\bXX_[A-Z0-9_]+|[A-Z][A-Z0-9]*_[A-Z0-9_]{3,}|%[sd]\b|\{\d+\}"
)

# Arquivos e pastas .js que carregam CONTEUDO do curso (nao codigo). Textos
# nesses arquivos podem ser corrigidos automaticamente; nos demais, nao.
# Configuravel por ambiente ate o RF-041 permitir definir isso por projeto.
_NOMES_JS_CONTEUDO: frozenset[str] = frozenset(
    n.strip().lower()
    for n in os.getenv(
        "JS_ARQUIVOS_CONTEUDO",
        "config.js,conteudo.js,content.js,dados.js,data.js,textos.js,"
        "texts.js,strings.js,i18n.js,locale.js,pt-br.js,pt_br.js",
    ).split(",")
    if n.strip()
)
_PASTAS_JS_CONTEUDO: frozenset[str] = frozenset(
    p.strip().lower()
    for p in os.getenv(
        "JS_PASTAS_CONTEUDO", "content,conteudo,dados,data,i18n,locales,textos"
    ).split(",")
    if p.strip()
)

# Arquivos .js que sao BIBLIOTECA ou driver, nunca conteudo do curso.
# Calibrado com pacotes reais: num export do Articulate Storyline, o
# `lms/scormdriver.js` sozinho produzia 2.589 fragmentos de mensagens internas
# ("Cannot make calls to the LMS before calling Start") — 98% do pacote, e
# custo de IA integral para revisar codigo de terceiros.
# A deteccao por minificacao nao pega esses arquivos: eles vem formatados.
_NOMES_JS_BIBLIOTECA: frozenset[str] = frozenset(
    n.strip().lower()
    for n in os.getenv(
        "JS_ARQUIVOS_BIBLIOTECA",
        "scormdriver.js,scormapi.js,scorm-api.js,scorm_api.js,apiwrapper.js,"
        "browsersniff.js,handlebars.js,jquery.js,bootstrap.js,popper.js,"
        "video.js,html2canvas.js,html2pdf.js,jspdf.js,modernizr.js,"
        "require.js,moment.js,polyfill.js,polyfills.js",
    ).split(",")
    if n.strip()
)
# Pastas de terceiros: tudo dentro delas e biblioteca.
_PASTAS_JS_BIBLIOTECA: frozenset[str] = frozenset(
    p.strip().lower()
    for p in os.getenv(
        "JS_PASTAS_BIBLIOTECA",
        "vendor,vendors,lib,libs,node_modules,third_party,thirdparty,"
        "plugins,frameworks,polyfills",
    ).split(",")
    if p.strip()
)

# Limiares de deteccao de minificacao (ver _parece_minificado). Calibrados
# com pacote real: config.js legitimo tem 11% de espacos; bundles minificados
# ficam abaixo de 8%. O corte em 9% deixa margem para os dois lados.
_MINIFICADO_LINHA_MAX: int = int(os.getenv("MINIFICADO_LINHA_MAX", "3000"))
_MINIFICADO_ESPACOS_MIN: float = float(os.getenv("MINIFICADO_ESPACOS_MIN", "0.09"))


# `ErroProcessamento` e `RevisaoCancelada` moram em `app/core/erros.py` desde o
# P7.1 (ver o import no topo deste arquivo): a camada de provedor de IA precisa
# levanta-las e nao pode importar `tasks` (import circular). O import no topo
# mantem os dois nomes acessiveis como `app.worker.tasks.ErroProcessamento`,
# entao todo uso existente — por exemplo `scripts/perfilar.py` — segue valendo.


def _abortar_se_cancelada(revisao_id: int, onde: str) -> None:
    """
    Ponto de verificacao do cancelamento cooperativo.

    Chamado nas fronteiras baratas do processamento — nunca no meio de uma
    chamada a API, que ja esta paga e cujo resultado deve ser aproveitado.
    """
    if cancelamento_pedido(revisao_id):
        logger.info("Revisao %s: cancelamento atendido em '%s'.", revisao_id, onde)
        raise RevisaoCancelada(onde)


# ---------------------------------------------------------------------------
# 1-2. Validacao e descompactacao
# ---------------------------------------------------------------------------
def _detectar_formato(caminho: str) -> str | None:
    """
    Identifica o formato pelo CONTEUDO, nao pela extensao.

    Necessario na pratica: pacotes SCORM chegam nomeados `.zip` mas gerados
    como TAR (visto em pacote real que funcionava no Moodle). A extensao e uma
    convencao; os bytes sao o fato.

    Returns:
        'zip', 'tar' ou None quando nao e nenhum dos dois.
    """
    if zipfile.is_zipfile(caminho):
        return "zip"
    try:
        if tarfile.is_tarfile(caminho):
            return "tar"
    except (OSError, tarfile.TarError):
        pass
    return None


def _validar_caminhos(nomes: list[str], pasta_destino: str) -> None:
    """
    Anti path-traversal (zip-slip / tar-slip).

    Cada membro precisa resolver DENTRO da pasta destino: um pacote com
    `../../` ou caminho absoluto sobrescreveria arquivos do servidor.
    """
    raiz = os.path.realpath(pasta_destino)
    for nome in nomes:
        destino = os.path.realpath(os.path.join(raiz, nome))
        if not destino.startswith(raiz + os.sep) and destino != raiz:
            raise ErroProcessamento("Pacote contem caminhos de arquivo ilegais.")


def _validar_e_extrair_pacote(caminho_pacote: str, pasta_destino: str) -> str:
    """
    Valida o pacote e descompacta em `pasta_destino`.

    Aceita ZIP e TAR, detectados pelo conteudo. Validacoes comuns aos dois:
        - manifesto do formato reconhecido na RAIZ do pacote (`imsmanifest.xml`
          para SCORM; `ppt/presentation.xml` para PPTX; `word/document.xml`
          para DOCX — P5.1/P5.2, pedido do cliente 2026-07-27: ambos sao
          Office Open XML, ou seja, ja sao um .zip com XML dentro, entao
          reaproveitam o MESMO caminho de deteccao/extracao/escrita do SCORM);
        - anti-slip: nenhum membro pode escapar da pasta destino;
        - anti-bomb: soma dos tamanhos descomprimidos <= MAX_EXTRACTED_BYTES.

    Returns:
        O formato/subformato detectado ('zip', 'pptx', 'docx' ou 'tar'), para
        registro no log e para `_varrer_e_extrair` saber qual extrator usar.

    Raises:
        ErroProcessamento: qualquer validacao reprovada.
    """
    if not os.path.exists(caminho_pacote):
        raise ErroProcessamento("Arquivo temporario nao encontrado no servidor.")

    formato = _detectar_formato(caminho_pacote)
    if formato is None:
        # Mensagem explicita: "nao e um ZIP valido" nao ajuda quem enviou um
        # arquivo que abre normalmente no proprio computador.
        raise ErroProcessamento(
            "O arquivo nao e um pacote valido: nao foi reconhecido como ZIP "
            "nem como TAR. Verifique se o .zip nao esta corrompido ou se nao "
            "e outro formato (7z, RAR) renomeado."
        )

    os.makedirs(pasta_destino, exist_ok=True)

    if formato == "zip":
        with zipfile.ZipFile(caminho_pacote) as zf:
            nomes = zf.namelist()
            # SCORM, PPTX e DOCX sao todos .zip por dentro — o que distingue
            # um do outro e qual arquivo-assinatura existe na raiz. PPTX/DOCX
            # nunca tem `imsmanifest.xml`, entao caem para o subformato certo
            # em vez de serem recusados como "manifesto ausente".
            if "imsmanifest.xml" in nomes:
                formato = "zip"
            elif "ppt/presentation.xml" in nomes:
                formato = "pptx"
            elif "word/document.xml" in nomes:
                formato = "docx"
            else:
                raise ErroProcessamento(
                    "Manifesto ausente: o pacote nao foi reconhecido como "
                    "SCORM (imsmanifest.xml), PPTX (ppt/presentation.xml) "
                    "nem DOCX (word/document.xml)."
                )
            # Rejeicao rapida e barata: `file_size` e metadado do cabecalho
            # ZIP, controlado por quem criou o arquivo. NAO e garantia contra
            # zip bomb (achado S.1 da auditoria) — o zipfile do Python nao
            # trunca a descompactacao por esse valor declarado, so pelo
            # `compress_size`. Serve so para recusar de cara um pacote
            # obviamente grande demais, sem gastar I/O.
            if sum(i.file_size for i in zf.infolist()) > MAX_EXTRACTED_BYTES:
                raise ErroProcessamento(
                    "Pacote excede o tamanho maximo descompactado permitido."
                )
            _validar_caminhos(nomes, pasta_destino)
            # Defesa real: extrai membro a membro, contando os bytes REAIS
            # que saem do stream DEFLATE, e aborta ao ultrapassar o teto —
            # em vez de confiar no `file_size` declarado e chamar
            # `extractall()` de uma vez, que descompactaria um bomba inteira
            # antes de qualquer checagem ter chance de reagir.
            total_escrito = 0
            for info in zf.infolist():
                destino_membro = os.path.realpath(
                    os.path.join(pasta_destino, info.filename)
                )
                if info.is_dir():
                    os.makedirs(destino_membro, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(destino_membro), exist_ok=True)
                with zf.open(info) as origem, open(destino_membro, "wb") as saida:
                    while True:
                        bloco = origem.read(1024 * 1024)
                        if not bloco:
                            break
                        total_escrito += len(bloco)
                        if total_escrito > MAX_EXTRACTED_BYTES:
                            raise ErroProcessamento(
                                "Pacote excede o tamanho maximo descompactado "
                                "permitido."
                            )
                        saida.write(bloco)
        return formato

    with tarfile.open(caminho_pacote) as tf:
        membros = tf.getmembers()
        nomes = [m.name for m in membros]
        if "imsmanifest.xml" not in nomes and "./imsmanifest.xml" not in nomes:
            raise ErroProcessamento("Manifesto ausente")
        if sum(m.size for m in membros) > MAX_EXTRACTED_BYTES:
            raise ErroProcessamento(
                "Pacote excede o tamanho maximo descompactado permitido."
            )
        _validar_caminhos(nomes, pasta_destino)
        # filter="data" e obrigatorio: sem ele, o extractall de tar aceita
        # caminhos absolutos, links simbolicos e permissoes do arquivo —
        # vulnerabilidade conhecida (CVE-2007-4559).
        tf.extractall(pasta_destino, filter="data")
    return formato


# ---------------------------------------------------------------------------
# 4a. Extracao de HTML (RF-008 + atributos do RF-009)
# ---------------------------------------------------------------------------
# Regioes cujo conteudo nunca e texto do aluno. Excluidas por INTERVALO (e nao
# por `decompose()`) porque a extracao passou a trabalhar sobre o texto BRUTO,
# para poder gravar a posicao exata de cada trecho.
_RE_REGIAO_IGNORADA = re.compile(
    r"<(script|style)\b[^>]*>.*?</\1\s*>|<!--.*?-->", re.S | re.I
)

# Texto entre duas tags. O grupo 1 e o intervalo bruto que a ancora guarda.
_RE_TEXTO_ENTRE_TAGS = re.compile(r">([^<>]+)<")

# Tag de abertura com seus atributos. A alternancia interna impede que um `>`
# dentro de valor entre aspas encerre a tag prematuramente.
_RE_TAG_ABERTURA = re.compile(
    r"<([a-zA-Z][\w:-]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>"
)

# Atributo com valor entre aspas, dentro do trecho de atributos de uma tag.
_RE_ATRIBUTO = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _ler_texto_html(caminho_abs: str) -> tuple[str, "BeautifulSoup"]:
    """
    Le o HTML como texto, usando o encoding que o BeautifulSoup detectar.

    A deteccao (via <meta charset> ou BOM) evita corromper acentuacao, o que e
    critico num curso em portugues. Devolve tambem o `soup`, aproveitado para
    obter o <title>.

    O extrator e o aplicador de ajustes usam ESTA MESMA funcao, de proposito:
    se cada um decidisse o encoding por conta propria, as posicoes gravadas na
    ancora poderiam nao corresponder ao texto lido na hora de escrever.
    """
    with open(caminho_abs, "rb") as f:
        dados = f.read()
    soup = BeautifulSoup(dados, "html.parser")
    return dados.decode(soup.original_encoding or "utf-8", errors="replace"), soup


def _intervalos_ignorados(bruto: str) -> list[tuple[int, int]]:
    """Intervalos de <script>, <style> e comentarios, para nao extrair de dentro."""
    return [(m.start(), m.end()) for m in _RE_REGIAO_IGNORADA.finditer(bruto)]


def _dentro_de(pos: int, intervalos: list[tuple[int, int]]) -> bool:
    return any(ini <= pos < fim for ini, fim in intervalos)


def _extrair_de_html(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """
    Extrai de um arquivo HTML:
        - todo o texto humanamente legivel (fora de <script>/<style>);
        - valores dos atributos alt/title/aria-label/placeholder.

    Cada fragmento sai com ANCORA — o intervalo exato no texto do arquivo — o
    que permite ao RF-035 escrever a correcao de volta no lugar certo.

    Por que sobre o texto bruto, e nao sobre a arvore do BeautifulSoup: o
    `get_text()` ACHATA a pagina. `<p>Aki <b>voce</b> vai</p>` sai como uma
    frase so, enquanto no arquivo esta partido em tres nos — e um
    buscar-e-substituir pelo texto achatado nao encontraria nada, ou
    encontraria no lugar errado. Trabalhando sobre o bruto, cada trecho carrega
    a posicao onde de fato vive.

    Efeito colateral aceito: o texto sai por NO, nao por linha visual. Um
    paragrafo com negrito no meio rende tres fragmentos em vez de um. Sao
    fragmentos menores, o que a IA revisa igualmente bem, e em troca todos
    passam a ser corrigiveis.
    """
    fragmentos: list[dict] = []
    bruto, soup = _ler_texto_html(caminho_abs)

    # Nome da tela como o aluno a percebe: o <title> e a melhor aproximacao
    # disponivel sem renderizar a pagina.
    tela = None
    if soup.title and soup.title.get_text(strip=True):
        tela = soup.title.get_text(strip=True)[:255]

    ignorados = _intervalos_ignorados(bruto)

    # --- Texto visivel -----------------------------------------------------
    for m in _RE_TEXTO_ENTRE_TAGS.finditer(bruto):
        if _dentro_de(m.start(1), ignorados):
            continue
        cru = m.group(1)
        texto = cru.strip()
        if not texto:
            continue
        # A ancora aponta o texto SEM os espacos das pontas: assim o intervalo
        # corresponde exatamente ao `trecho_original` gravado, e a conferencia
        # na hora de escrever pode ser byte a byte.
        desloc = len(cru) - len(cru.lstrip())
        ini = m.start(1) + desloc
        fragmentos.append(
            {
                "arquivo": caminho_rel,
                "texto": texto,
                "tipo": "html",
                "elemento": "html",
                "tela": tela,
                "ancora": ancora_span(ini, ini + len(texto), COD_TEXTO_HTML),
            }
        )

    # --- Atributos revisaveis (RF-009) --------------------------------------
    for tag in _RE_TAG_ABERTURA.finditer(bruto):
        if _dentro_de(tag.start(), ignorados):
            continue
        nome_tag = tag.group(1).lower()
        base = tag.start(2)
        for attr in _RE_ATRIBUTO.finditer(tag.group(2)):
            nome_attr = attr.group(1).lower()
            if nome_attr not in _ATRIBUTOS_REVISAVEIS:
                continue
            # Grupo 2 = aspas duplas, grupo 3 = simples; um dos dois vem None.
            grupo = 2 if attr.group(2) is not None else 3
            cru = attr.group(grupo)
            texto = cru.strip()
            if not texto:
                continue
            desloc = len(cru) - len(cru.lstrip())
            ini = base + attr.start(grupo) + desloc
            # A codificacao precisa saber qual aspa delimita o atributo NO
            # ARQUIVO ORIGINAL — escapar sempre a aspa dupla (como era antes)
            # deixa a aspa simples crua quando o atributo usa `alt='...'`,
            # e um apostrofo do proprio texto ("d'agua") fecha o atributo
            # antes da hora e corrompe a tag (auditoria tecnica, achado V.1).
            cod_attr = COD_ATRIBUTO if grupo == 2 else COD_ATRIBUTO_SIMPLES
            fragmentos.append(
                {
                    "arquivo": caminho_rel,
                    "texto": texto,
                    "tipo": "atributo",
                    # RF-009 pede classificacao do elemento quando possivel.
                    "elemento": f"{nome_tag}[{nome_attr}]",
                    "tela": tela,
                    "ancora": ancora_span(ini, ini + len(texto), cod_attr),
                }
            )

    return fragmentos


# ---------------------------------------------------------------------------
# 4b. Extracao de JavaScript (RF-009)
# ---------------------------------------------------------------------------
def _parece_texto_de_interface(s: str) -> bool:
    """
    Heuristica do RF-009 ("strings que parecam conteudo exibido ao aluno").

    Aceita: contem letra E espaco (frases como "Bem-vindo ao curso").
    Rejeita: tokens tecnicos — seletores CSS, URLs, caminhos, chaves de
    config ("#menu", "http://...", "data/img.png", "use strict").

    Heuristica deliberadamente conservadora; sera calibrada com SCORMs reais.
    """
    s = s.strip()
    if len(s) < 3 or " " not in s:
        return False
    if not _RE_TEM_LETRA.search(s):
        return False

    # Placeholders de template, nao texto para o aluno. Calibrado com pacote
    # real da ferramenta Gomo, que produzia centenas de 'LOCALISED_TRANSLATION',
    # 'XX_VARIABLE_VALUE_XX' e '{{{label}}}'.
    if _RE_PLACEHOLDER.search(s):
        return False

    tecnico = ("http://", "https://", "function", "return ", "var ", "use strict")
    return not any(t in s.lower() for t in tecnico)


def _desescapar_js(texto: str) -> str:
    """
    Desfaz o escape de uma string literal de JavaScript.

    Necessario porque a regex captura o texto COMO ESTA no arquivo: um JSON
    embutido aparece com as aspas internas escapadas (`{\\"title\\":...}`), o
    que impede o `json.loads` de interpretar. Aqui `\\"` volta a ser `"`.
    """
    return (
        texto.replace('\\"', '"')
        .replace("\\'", "'")
        .replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace("\\/", "/")
        .replace("\\\\", "\\")
    )


def _parece_minificado(conteudo: str) -> bool:
    """
    Detecta JavaScript minificado/empacotado pelo CONTEUDO.

    Filtrar apenas por `*.min.js` nao basta: ferramentas de autoria e
    empacotadores geram bundles minificados com nomes comuns (`frame.js`,
    `main.js`). Extrair strings de biblioteca inunda o relatorio de ruido e
    multiplica o custo de IA sem entregar revisao util.

    DOIS criterios, e ambos precisam bater. Comprimento de linha sozinho da
    falso positivo, como se comprovou num pacote real:

        config.js  -> 1 linha de 106 mil caracteres, mas 11% de espacos e
                      contendo TODO o texto do curso  -> NAO e minificado
        engine.js  -> linhas curtas, 19% de espacos    -> NAO e minificado
        bundle min -> linhas longas E ~5% de espacos    -> minificado

    A proporcao de espacos e o que separa os dois casos: minificacao remove
    espacos, enquanto prosa dentro de strings os mantem.

    IMPORTANTE: esta funcao nao deve ser aplicada a arquivos de conteudo
    (ver `_e_arquivo_de_conteudo`) — eles existem para guardar texto e podem
    legitimamente ser gerados numa unica linha.
    """
    if not conteudo:
        return False
    linhas = conteudo.splitlines() or [conteudo]
    maior = max(len(l) for l in linhas)
    proporcao_espacos = sum(1 for c in conteudo if c.isspace()) / len(conteudo)
    return maior > _MINIFICADO_LINHA_MAX and proporcao_espacos < _MINIFICADO_ESPACOS_MIN


def _e_arquivo_de_biblioteca(caminho_rel: str) -> bool:
    """
    Identifica arquivos de terceiros: bibliotecas, drivers e frameworks.

    Sao ignorados por completo — nao vao para a IA. Diferente de `js:codigo`
    (que ainda pode conter texto do curso e por isso e revisado, mas nunca
    auto-aplicado), aqui a certeza e alta: o conteudo pertence ao fornecedor
    da ferramenta, nao ao curso.
    """
    caminho = caminho_rel.lower().replace("\\", "/")
    if os.path.basename(caminho) in _NOMES_JS_BIBLIOTECA:
        return True
    return any(parte in _PASTAS_JS_BIBLIOTECA for parte in caminho.split("/")[:-1])


def _e_arquivo_de_conteudo(caminho_rel: str) -> bool:
    """
    Distingue arquivo de CONTEUDO de arquivo de CODIGO.

    Muitos SCORMs de pagina unica guardam todo o texto do curso num arquivo
    de dados (`config.js`, `conteudo.js`, `textos.js`...) e a logica em outro
    (`engine.js`, `scorm-api.js`). Escrever no primeiro e razoavelmente
    seguro; no segundo, nao.

    Configuravel por ambiente enquanto o RF-041 (criterios por projeto) nao
    existir — assim um projeto com nomenclatura propria nao exige recompilar.
    """
    nome = os.path.basename(caminho_rel).lower()
    if nome in _NOMES_JS_CONTEUDO:
        return True
    partes = caminho_rel.lower().replace("\\", "/").split("/")[:-1]
    return any(p in _PASTAS_JS_CONTEUDO for p in partes)


def _classificar_string_js(conteudo: str, inicio: int, fim: int) -> str | None:
    """
    Olha o CONTEXTO ao redor da string para detectar uso estrutural.

    E aqui que mora o risco real de quebrar o curso: numa string usada como
    chave de objeto, indice de acesso ou valor de comparacao, corrigir a
    grafia quebra a logica — mesmo dentro de um arquivo de conteudo.

        { "Gerente de Varejo": {...} }     <- chave; corrigir quebra o lookup
        dados["Gerente de Varejo"]         <- indice; idem
        if (cargo === "Gerente de Varejo") <- comparacao; idem
        titulo: "Gerente de Varejo"        <- VALOR; seguro corrigir

    Returns:
        O motivo do bloqueio, ou None quando a string e um valor comum.
    """
    antes = conteudo[max(0, inicio - 12):inicio].rstrip()
    depois = conteudo[fim:fim + 12].lstrip()

    # "texto": ...   -> chave de objeto
    if depois.startswith(":"):
        return "chave de objeto"
    # obj["texto"]   -> acesso por indice
    if antes.endswith("[") and depois.startswith("]"):
        return "indice de acesso"
    # x === "texto" / case "texto"
    if antes.endswith(("==", "!=", "===", "!==")) or antes.endswith("case"):
        return "valor de comparacao"
    return None


def _extrair_de_js(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """
    Extrai strings de interface de um arquivo .js via regex.

    Cada fragmento recebe um `elemento` que decide se o ajuste podera ser
    aplicado automaticamente (ver `Apontamento.auto_aplicavel`):

        js:config -> texto em arquivo de conteudo, uso como valor  -> aplicavel
        js:chave  -> uso estrutural (chave/indice/comparacao)      -> bloqueado
        js:codigo -> string em arquivo de codigo                   -> bloqueado

    Arquivos *.min.js sao filtrados ANTES (na varredura): minificado e
    codigo de biblioteca, nao conteudo do curso.
    """
    fragmentos: list[dict] = []

    # Biblioteca de terceiros: descartado antes de qualquer leitura.
    if _e_arquivo_de_biblioteca(caminho_rel):
        logger.info("Ignorando '%s': biblioteca/driver de terceiros.", caminho_rel)
        return []

    de_conteudo = _e_arquivo_de_conteudo(caminho_rel)

    # errors="replace": um encoding exotico nao pode derrubar a revisao toda.
    with open(caminho_abs, "r", encoding="utf-8", errors="replace") as f:
        conteudo = f.read()

    # Minificado = codigo de biblioteca ou bundle da ferramenta de autoria.
    # Ignorar evita inundar o relatorio e gastar IA com ruido.
    # Arquivos de CONTEUDO estao isentos: um `config.js` legitimo pode ser
    # gerado numa unica linha e ainda assim conter todo o texto do curso.
    if not de_conteudo and _parece_minificado(conteudo):
        logger.info("Ignorando '%s': parece minificado/empacotado.", caminho_rel)
        return []

    for m in _RE_STRING_JS.finditer(conteudo):
        # O regex tem 2 grupos (aspas duplas | simples) — um deles vem None.
        grupo = 1 if m.group(1) is not None else 2
        cru = m.group(grupo) or ""
        texto = cru.strip()
        if not texto:
            continue

        # Intervalo do texto DENTRO das aspas, ja descontados os espacos das
        # pontas: e o que a ancora guarda para escrever de volta.
        desloc = len(cru) - len(cru.lstrip())
        ini_texto = m.start(grupo) + desloc
        fim_texto = ini_texto + len(texto)
        codificacao = COD_JS_DUPLA if grupo == 1 else COD_JS_SIMPLES

        # ANTES do filtro de texto: a string pode ser um JSON com o curso
        # inteiro dentro (padrao do Articulate Storyline). Nesse caso, percorrer
        # a estrutura rende centenas de fragmentos uteis em vez de um inutil.
        embutido = _tentar_json_embutido(
            _desescapar_js(texto), caminho_rel,
            ancora_base=(ini_texto, fim_texto, codificacao),
        )
        if embutido is not None:
            fragmentos.extend(embutido)
            continue

        if not _parece_texto_de_interface(texto):
            continue

        motivo = _classificar_string_js(conteudo, m.start(), m.end())
        if motivo is not None:
            elemento = "js:chave"
        elif de_conteudo:
            elemento = "js:config"
        else:
            elemento = "js:codigo"

        fragmentos.append(
            {
                "arquivo": caminho_rel,
                "texto": texto,
                "tipo": "js",
                "elemento": elemento,
                "tela": None,  # .js nao tem <title>
                "ancora": ancora_span(ini_texto, fim_texto, codificacao),
            }
        )

    return fragmentos


# ---------------------------------------------------------------------------
# 4c. Extracao de JSON (arquivos .json e JSON embutido em JavaScript)
# ---------------------------------------------------------------------------
def _ultima_chave(caminho_json: str) -> str:
    """Ultimo nome de campo do caminho: 'slides[0].imageUrl' -> 'imageurl'."""
    parte = caminho_json.split(".")[-1]
    return parte.split("[")[0].strip().lower()


def _parece_texto_json(texto: str, caminho_json: str) -> bool:
    """
    Decide se um valor de JSON e texto para o aluno.

    Estrategia em tres camadas, na ordem — calibrada contra pacotes reais do
    Storyline, do Gomo e de ferramenta propria:

        1. chave TECNICA           -> descarta (rapido, elimina o ruido conhecido)
        2. chave de CONTEUDO       -> aceita (titulos de uma palavra inclusive)
        3. chave desconhecida      -> teste generico exigente

    A camada 3 existe porque cada ferramenta nomeia seus campos de forma
    propria: uma lista fechada de chaves perderia conteudo em ferramentas que
    ainda nao vimos. Mas ali a exigencia e alta, para nao inundar de ruido.

    Vantagem estrutural sobre a extracao por regex: aqui nunca se olha uma
    CHAVE, apenas valores — o risco de reescrever uma chave e quebrar o curso
    nao existe por construcao.
    """
    s = texto.strip()
    if len(s) < 3 or len(s) > 20_000:
        return False
    if not _RE_TEM_LETRA.search(s):
        return False
    if _RE_PLACEHOLDER.search(s):
        return False

    # --- descartes que valem para qualquer chave --------------------------
    if s.startswith(("http://", "https://", "data:", "#", "/", "./", "../")):
        return False
    if _RE_REFERENCIA_INTERNA.match(s):     # _player.x.y, $Window, 0xFFFFFF
        return False
    if _RE_LISTA_NUMEROS.match(s):          # "10 27.72 43.44"
        return False
    if _RE_TOKEN_HASH.search(s):            # "Char63B78109"
        return False

    chave = _ultima_chave(caminho_json)

    # --- camada 1: chave tecnica ------------------------------------------
    if chave in _CHAVES_JSON_TECNICAS:
        return False

    # --- camada 2: chave de conteudo --------------------------------------
    if chave in _CHAVES_JSON_CONTEUDO:
        return True

    # --- camada 3: chave desconhecida, exigencia alta ---------------------
    # Precisa parecer frase: ter espaco e ter minuscula. Isso descarta
    # identificadores ("SlideLayer", "btn_next") sem descartar prosa.
    if " " not in s:
        return False
    if not any(c.islower() for c in s):
        return False
    return True


def _colher_textos_json(dado, caminho: str = "", nivel: int = 0):
    """
    Percorre a estrutura JSON e devolve pares (caminho, texto) dos valores.

    Vantagem central sobre a extracao por regex: percorrendo a estrutura,
    sabemos com CERTEZA o que e chave e o que e valor. Nenhuma chave de objeto
    e devolvida, o que elimina por construcao o risco de reescrever uma chave
    e quebrar o curso.
    """
    if nivel > 40:  # protecao contra estrutura patologica
        return
    if isinstance(dado, dict):
        for chave, valor in dado.items():
            novo = f"{caminho}.{chave}" if caminho else str(chave)
            yield from _colher_textos_json(valor, novo, nivel + 1)
    elif isinstance(dado, list):
        for i, item in enumerate(dado):
            yield from _colher_textos_json(item, f"{caminho}[{i}]", nivel + 1)
    elif isinstance(dado, str):
        yield caminho, dado


def _fragmentos_de_estrutura(
    dado,
    caminho_rel: str,
    origem: str,
    tela: str | None = None,
    ancora_base: tuple[int, int, str] | None = None,
) -> list[dict]:
    """
    Converte uma estrutura JSON ja carregada em fragmentos revisaveis.

    Args:
        ancora_base: quando o JSON vem de dentro de uma string JavaScript,
            o intervalo dessa string no .js e a codificacao dela. A ancora
            precisa das duas informacoes: QUAL string reescrever no arquivo e
            QUAL valor trocar dentro do JSON.
    """
    fragmentos: list[dict] = []
    for caminho_json, texto in _colher_textos_json(dado):
        if not _parece_texto_json(texto, caminho_json):
            continue
        # O `elemento` identifica a origem no RELATORIO e por isso e truncado
        # sem perda relevante. Quem escreve de volta usa a `ancora`, que guarda
        # o caminho INTEIRO — caminhos profundos do Storyline passam de 64
        # caracteres, e truncados apontariam para o lugar errado.
        elemento = f"{origem}:{caminho_json}"[:64]
        if ancora_base is None:
            ancora = ancora_json(caminho_json)
        else:
            ini, fim, codificacao = ancora_base
            ancora = ancora_json_em_js(ini, fim, codificacao, caminho_json)
        fragmentos.append(
            {
                "arquivo": caminho_rel,
                "texto": texto.strip(),
                "tipo": "json",
                "elemento": elemento,
                "tela": tela,
                "ancora": ancora,
            }
        )
    return fragmentos


def _extrair_de_json(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """
    Extrai textos de um arquivo .json.

    Necessario para ferramentas que guardam o curso em arquivos de dados —
    observado em pacotes reais do Gomo (21 arquivos) e de ferramenta propria
    (18 arquivos), todos invisiveis ao extrator antes disso.
    """
    if os.path.basename(caminho_rel).lower() in _JSON_IGNORADOS:
        return []
    try:
        with open(caminho_abs, "r", encoding="utf-8", errors="replace") as f:
            dado = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.info("Ignorando '%s': JSON invalido (%s).", caminho_rel, e)
        return []

    # Titulo do curso/tela quando o proprio JSON o declara.
    tela = None
    if isinstance(dado, dict):
        for chave in ("title", "titulo", "name", "nome", "screenTitle"):
            valor = dado.get(chave)
            if isinstance(valor, str) and valor.strip():
                tela = valor.strip()[:255]
                break

    return _fragmentos_de_estrutura(dado, caminho_rel, "json", tela)


def _tentar_json_embutido(
    texto: str,
    caminho_rel: str,
    ancora_base: tuple[int, int, str] | None = None,
) -> list[dict] | None:
    """
    Se a string capturada de um .js for um JSON, percorre a estrutura.

    Este e o caminho que desbloqueia o Articulate Storyline, que guarda o
    curso inteiro numa unica string:

        window.globalProvideData('slide', '{"title":"Mod. 02","children":[...]}')

    Sem isso, a regex captura o bloco todo como UM fragmento — um JSON de
    dezenas de milhares de caracteres, inutil para revisao.

    Returns:
        Lista de fragmentos, ou None quando a string nao e JSON.
    """
    if len(texto) < 40 or not _RE_INICIO_JSON.match(texto):
        return None
    try:
        dado = json.loads(texto)
    except json.JSONDecodeError:
        return None
    if not isinstance(dado, (dict, list)):
        return None

    tela = None
    if isinstance(dado, dict):
        valor = dado.get("title") or dado.get("titulo")
        if isinstance(valor, str) and valor.strip():
            tela = valor.strip()[:255]

    # `js:json` marca a origem: JSON dentro de arquivo JavaScript. Tratado como
    # conteudo (auto-aplicavel), porque a estrutura garante que sao valores.
    return _fragmentos_de_estrutura(
        dado, caminho_rel, "js:json", tela, ancora_base=ancora_base
    )


# ---------------------------------------------------------------------------
# 4b. Extracao de PPTX/DOCX (P5.1/P5.2, pedido do cliente 2026-07-27)
# ---------------------------------------------------------------------------
# PPTX/DOCX sao Office Open XML: por baixo, ja sao um .zip com XML dentro.
# O texto revisavel mora em runs de texto simples — `<a:t>` no PPTX (texto de
# slide), `<w:t>` no DOCX (texto de paragrafo) — a mesma ideia de "texto entre
# tags" que `_RE_TEXTO_ENTRE_TAGS` ja usa para HTML, so que restrita a essas
# duas tags especificas: os demais elementos de um slide/documento (posicao,
# fonte, cor) nao tem texto de aluno entre tags irmas, e uma varredura generica
# arriscaria capturar lixo estrutural.
_RE_PPTX_TEXTO = re.compile(r"<a:t(?:\s[^>]*)?>(.*?)</a:t>", re.S)
_RE_DOCX_TEXTO = re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.S)

# `ppt/slides/slide7.xml`, no padrao usado pelo PowerPoint/Google Slides/etc.
_RE_SLIDE_PPTX = re.compile(r"^ppt/slides/slide\d+\.xml$", re.I)


def _extrair_texto_ooxml(
    caminho_abs: str, caminho_rel: str, padrao: re.Pattern, elemento: str
) -> list[dict]:
    """
    Extrai texto revisavel de um run de texto OOXML (`<a:t>` ou `<w:t>`).

    Mesma ancoragem por intervalo bruto (`span`) ja usada em HTML: o texto
    capturado e o texto CRU do run, sem desescapar entidades XML — mesma
    convencao de `_extrair_de_html`, para o intervalo ancorado corresponder
    exatamente ao trecho no arquivo.
    """
    with open(caminho_abs, "r", encoding="utf-8", errors="replace") as f:
        bruto = f.read()

    fragmentos: list[dict] = []
    for m in padrao.finditer(bruto):
        cru = m.group(1)
        texto = cru.strip()
        if not texto:
            continue
        desloc = len(cru) - len(cru.lstrip())
        ini = m.start(1) + desloc
        fragmentos.append(
            {
                "arquivo": caminho_rel,
                "texto": texto,
                "tipo": "ooxml",
                "elemento": elemento,
                "tela": None,
                # Mesma codificacao do texto de HTML: um run de texto OOXML
                # so precisa escapar `&` e `<` para nao mudar a estrutura do
                # XML — regra identica a um no de texto HTML.
                "ancora": ancora_span(ini, ini + len(texto), COD_TEXTO_HTML),
            }
        )
    return fragmentos


def _extrair_de_pptx_slide(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """Texto revisavel de um slide do PPTX (`ppt/slides/slideN.xml`)."""
    return _extrair_texto_ooxml(caminho_abs, caminho_rel, _RE_PPTX_TEXTO, "slide")


def _extrair_de_docx_documento(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """Texto revisavel do corpo do DOCX (`word/document.xml`)."""
    return _extrair_texto_ooxml(caminho_abs, caminho_rel, _RE_DOCX_TEXTO, "paragrafo")


def _varrer_pptx(pasta_raiz: str) -> list[dict]:
    """Varre so os slides — os demais XML do PPTX (layout, tema) nao tem texto de aluno."""
    fragmentos: list[dict] = []
    for dirpath, _dirnames, filenames in os.walk(pasta_raiz):
        for nome in filenames:
            caminho_abs = os.path.join(dirpath, nome)
            caminho_rel = os.path.relpath(caminho_abs, pasta_raiz).replace(os.sep, "/")
            if not _RE_SLIDE_PPTX.match(caminho_rel):
                continue
            try:
                fragmentos.extend(_extrair_de_pptx_slide(caminho_abs, caminho_rel))
            except Exception:
                logger.exception("Erro ao extrair textos de '%s'; pulando.", caminho_rel)
    return fragmentos


def _varrer_docx(pasta_raiz: str) -> list[dict]:
    """DOCX guarda TODO o corpo do documento num unico arquivo."""
    caminho_rel = "word/document.xml"
    caminho_abs = os.path.join(pasta_raiz, caminho_rel)
    if not os.path.isfile(caminho_abs):
        return []
    try:
        return _extrair_de_docx_documento(caminho_abs, caminho_rel)
    except Exception:
        logger.exception("Erro ao extrair textos de '%s'; pulando.", caminho_rel)
        return []


# ---------------------------------------------------------------------------
# 3-4. Varredura da pasta extraida
# ---------------------------------------------------------------------------
def _varrer_e_extrair(pasta_raiz: str, formato: str = "zip") -> list[dict]:
    """
    Percorre a arvore extraida (os.walk) e consolida os fragmentos.

    `arquivo` nos fragmentos e o caminho RELATIVO dentro do pacote
    (ex.: "conteudo/aula1.html") — e assim que o DI reconhece a origem
    no relatorio (criterio de aceite do RF-008).

    `formato`: valor devolvido por `_validar_e_extrair_pacote` ('zip'/'tar'
    para SCORM, 'pptx' ou 'docx'). PPTX/DOCX tem forma de arquivo totalmente
    diferente de um SCORM — texto so em `<a:t>`/`<w:t>` de arquivos XML
    especificos — entao usam uma varredura dedicada em vez do dispatch por
    extensao abaixo, que e especifico da arvore solta de HTML/JS/JSON de um
    pacote SCORM.
    """
    if formato == "pptx":
        return _varrer_pptx(pasta_raiz)
    if formato == "docx":
        return _varrer_docx(pasta_raiz)

    fragmentos: list[dict] = []

    for dirpath, _dirnames, filenames in os.walk(pasta_raiz):
        for nome in filenames:
            caminho_abs = os.path.join(dirpath, nome)
            caminho_rel = os.path.relpath(caminho_abs, pasta_raiz).replace(os.sep, "/")
            ext = os.path.splitext(nome)[1].lower()

            try:
                if ext in _EXT_HTML:
                    fragmentos.extend(_extrair_de_html(caminho_abs, caminho_rel))
                elif ext in _EXT_JS and not nome.lower().endswith(".min.js"):
                    fragmentos.extend(_extrair_de_js(caminho_abs, caminho_rel))
                elif ext in _EXT_JSON and not _e_arquivo_de_biblioteca(caminho_rel):
                    fragmentos.extend(_extrair_de_json(caminho_abs, caminho_rel))
            except Exception:
                # Um arquivo corrompido nao pode abortar o pacote inteiro:
                # loga e segue para o proximo.
                logger.exception("Erro ao extrair textos de '%s'; pulando.", caminho_rel)

    return fragmentos


# ---------------------------------------------------------------------------
# Revisao por IA — configuracao
# ---------------------------------------------------------------------------
# QUEM atende a revisao de texto (provedor + modelo) saiu daqui no P7.1 e vive
# em `app/services/ia.py`, configurado por `IA_TEXTO_PROVEDOR`/`IA_TEXTO_MODELO`
# (RF-052). O que fica neste arquivo e a ORQUESTRACAO — lote, teto e
# paralelismo —, que nao depende de fornecedor.
#
# Fragmentos enviados por chamada. Lotes menores = respostas menores e
# retentaveis; lotes maiores = menos chamadas. 100 e um bom equilibrio inicial.
_TAMANHO_LOTE_IA: int = int(os.getenv("IA_TAMANHO_LOTE", "100"))

# Teto de lotes por revisao. Protecao de custo: um pacote com dezenas de
# milhares de fragmentos geraria centenas de chamadas a IA. Ao exceder, a
# revisao e concluida como PARCIAL em vez de gastar sem limite.
_MAX_LOTES_IA: int = int(os.getenv("IA_MAX_LOTES", "40"))

# --- Controle de raciocinio (custo x qualidade) -----------------------------
# Medido em revisao real (curso da CAIXA, 821 textos em 9 lotes):
#   saida total = 67.604 tokens para apenas 29 apontamentos.
# Como cada apontamento ocupa ~200 tokens, mais de 90% da saida foi
# RACIOCINIO do modelo, nao resposta. Isso custou ~US$ 1,25 e 11 minutos.
# Medicao posterior: IA_EFFORT=medium cortou 52% do custo e 56% do tempo.
#
# Os controles (`IA_EFFORT`, `IA_THINKING`) mudaram de casa no P7.1: sao
# especificos do provedor e agora vivem em `app/services/ia.py`. Calibre
# medindo, nao no escuro — e note que eles nao valem para o gemini, que nao
# tem equivalente 1:1 (a propria camada avisa em log se estiverem definidos).

# Quantos lotes seguem em paralelo. Medido: 9 lotes em fila levaram 625s
# quando o lote mais lento sozinho levava 161s — o resto era espera de rede.
# Se aparecerem erros 429 (limite de taxa) no log, reduza este numero; o SDK
# ja retenta com backoff, entao o efeito de exagerar e ficar mais lento, nao
# quebrar.
_PARALELISMO_IA: int = max(1, int(os.getenv("IA_PARALELISMO", "6")))

# O teto de saida por chamada (`MAX_TOKENS_IA`) e o SCHEMA da resposta
# (`SCHEMA_APONTAMENTOS`) sairam daqui no P7.1: sao contrato de chamada de
# IA e vivem em `app/services/ia.py`, onde cada provedor traduz o schema
# para o seu dialeto (o `responseSchema` do gemini, por exemplo, nao aceita
# `additionalProperties`). Os valores nao mudaram.


# ---------------------------------------------------------------------------
# Regras de estilo do cliente/projeto (RF-011 a RF-014) — P1.5 fatia 1
# ---------------------------------------------------------------------------
_NOME_NIVEL = {
    0: "do padrao da casa",
    1: "do cliente",
    2: "do projeto",
    3: "efemera da revisao",
}


def _nivel_regra(regra: RegraEstilo) -> int:
    """
    Peso da regra na precedencia do RF-014/RF-013/RF-051. Maior vence.

        0 = padrao da casa        (Revvo; vale para todos os clientes)
        1 = catalogo do cliente   (vale para todos os projetos dele)
        2 = catalogo do projeto   (vale para aquele curso)
        3 = efemera da revisao    (vale so nesta revisao — regra do DI)

    A casa e o nivel MENOS especifico de proposito: o cliente conhece o
    proprio vocabulario melhor que a Revvo. A excecao e a regra marcada como
    `nao_negociavel`, tratada em `_resolver_precedencia` — nao aqui, porque
    ela nao muda de nivel, muda de comportamento no desempate.
    """
    if regra.revisao_id is not None:
        return 3
    if regra.projeto_id is not None:
        return 2
    return 1 if regra.cliente_id is not None else 0


def _obter_regras_ativas(
    db: Session, projeto_id: int, cliente_id: int, revisao_id: int | None = None
) -> list[dict]:
    """
    Retorna as regras de estilo ATIVAS para esta revisao.

    Ate a fatia 1 do P1.5, esta funcao devolvia 4 regras fixas em Python.
    Agora consulta `regras_estilo` e resolve a precedencia do RF-014, com o
    nivel efemero do RF-013 acrescentado na fatia 3:

        revisao -> projeto/curso -> cliente -> guia -> PT-BR geral -> IA
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
        resolvidos aqui                      os tres ultimos vivem no system
                                             prompt (o guia entra com o RF-011)

    Um unico SELECT traz os tres niveis e, quando o MESMO termo aparece em
    mais de um, o mais especifico vence e os outros sao descartados. Sem esse
    desempate o prompt receberia o termo repetido com recomendacoes
    conflitantes, e a IA escolheria sozinha qual seguir — sem erro e sem log.

    Devolve dicionarios, nao objetos ORM, de proposito: o valor sai desta
    funcao e vai direto para o prompt e para o snapshot em JSON, sem manter
    nada preso a sessao do banco.
    """
    # Catalogo = casa + cliente + projeto. A regra da casa (cliente_id nulo)
    # entra para TODO cliente, por isso fica fora do filtro de cliente abaixo.
    escopo_catalogo = and_(
        RegraEstilo.revisao_id.is_(None),
        or_(
            RegraEstilo.projeto_id == projeto_id,
            RegraEstilo.projeto_id.is_(None),
        ),
    )
    # Regra efemera so entra na revisao que a criou. Quando `revisao_id` e
    # None (contexto sem revisao, como uma previa de configuracao), nenhuma
    # efemera entra — o catalogo sozinho e a resposta correta ali.
    escopo = (
        escopo_catalogo
        if revisao_id is None
        else or_(escopo_catalogo, RegraEstilo.revisao_id == revisao_id)
    )

    regras = (
        db.query(RegraEstilo)
        .filter(
            # `cliente_id IS NULL` e a regra da CASA (RF-051): vale para todos.
            or_(
                RegraEstilo.cliente_id == cliente_id,
                RegraEstilo.cliente_id.is_(None),
            ),
            RegraEstilo.is_active.is_(True),
            escopo,
        )
        .all()
    )

    # Precedencia por termo: ordenamos do MENOS para o MAIS especifico, para
    # que o mais especifico, vindo depois, sobrescreva a entrada no dicionario.
    por_termo: dict[str, RegraEstilo] = {}
    conflitos: list[dict] = []
    for regra in sorted(regras, key=_nivel_regra):
        chave = regra.termo.strip().lower()
        anterior = por_termo.get(chave)

        # RF-051: regra da casa marcada como nao-negociavel NAO e sobreposta.
        # Inverte a precedencia normal e — mais importante — registra o
        # conflito em vez de decidir em silencio.
        if anterior is not None and anterior.nao_negociavel:
            conflitos.append({
                "termo": regra.termo,
                "vencedora": "padrao da casa (nao-negociavel)",
                "recomendacao_aplicada": anterior.recomendacao,
                "ignorada": regra.recomendacao,
                "nivel_ignorado": _NOME_NIVEL[_nivel_regra(regra)],
            })
            logger.warning(
                "RF-051: regra %s para '%s' foi IGNORADA — o padrao da casa "
                "para este termo e nao-negociavel. Aplicado: %r; ignorado: %r.",
                _NOME_NIVEL[_nivel_regra(regra)], regra.termo,
                anterior.recomendacao, regra.recomendacao,
            )
            continue

        por_termo[chave] = regra

    sobrepostas = len(regras) - len(por_termo) - len(conflitos)
    niveis = [_nivel_regra(r) for r in por_termo.values()]
    logger.info(
        "Regras ativas para cliente=%s projeto=%s revisao=%s: %d "
        "(%d efemera(s), %d de projeto, %d de cliente, %d da casa, "
        "%d sobreposta(s) pela mais especifica, %d conflito(s) com "
        "regra nao-negociavel).",
        cliente_id, projeto_id, revisao_id, len(por_termo),
        niveis.count(3), niveis.count(2), niveis.count(1), niveis.count(0),
        sobrepostas, len(conflitos),
    )
    if not por_termo:
        # Nao e erro: um cliente sem regras cadastradas continua tendo a
        # revisao linguistica geral (ortografia, gramatica, clareza...), que
        # nao depende de regra nenhuma. O prompt ja trata a lista vazia.
        logger.warning(
            "Nenhuma regra de estilo cadastrada para cliente=%s projeto=%s; "
            "a revisao seguira apenas com as categorias gerais.",
            cliente_id, projeto_id,
        )

    # O conflito viaja JUNTO com a regra vencedora, em vez de sair por um
    # segundo valor de retorno. Assim ele cai sozinho no `regras_snapshot`
    # (RF-041) e fica auditavel depois — "por que a regra do projeto nao valeu
    # nesta revisao?" passa a ter resposta gravada, nao so uma linha de log
    # que alguem talvez tenha guardado. Chaves extras nao afetam o prompt, que
    # le apenas tipo/termo/recomendacao/severidade.
    por_chave = {c["termo"].strip().lower(): c for c in conflitos}
    saida = []
    for chave, regra in por_termo.items():
        d = regra.como_dict()
        if chave in por_chave:
            d["conflito"] = por_chave[chave]
        saida.append(d)
    return saida


def _obter_criterios_ativos(db: Session, projeto_id: int, cliente_id: int) -> dict:
    """
    Criterios de qualidade vigentes para o par cliente/projeto (RF-041/042).

    Precedencia CAMPO A CAMPO, nao registro a registro: parte do criterio do
    cliente e sobrepoe apenas os campos que o criterio do projeto preencheu.

    Por que campo a campo. Um cliente costuma definir publico-alvo e tom uma
    vez; um curso especifico quer mudar so o tom. Se a sobreposicao fosse do
    registro inteiro, esse curso perderia o publico-alvo do cliente por nao
    te-lo repetido — e ninguem perceberia, porque nada quebra: o prompt so
    fica um pouco pior e a IA calibra errado.

    Devolve dicionario pronto para o prompt e para o snapshot. Chaves ausentes
    ou vazias significam "nao configurado", e o prompt simplesmente omite o
    bloco — e isso que mantem identico o prompt de quem nunca configurou nada.
    """
    registros = (
        db.query(CriterioQualidade)
        .filter(
            # `cliente_id IS NULL` = criterio da CASA (RF-051).
            or_(
                CriterioQualidade.cliente_id == cliente_id,
                CriterioQualidade.cliente_id.is_(None),
            ),
            CriterioQualidade.is_active.is_(True),
            or_(
                CriterioQualidade.projeto_id == projeto_id,
                CriterioQualidade.projeto_id.is_(None),
            ),
        )
        .all()
    )
    if not registros:
        return {}

    # Casa, cliente, projeto — nesta ordem: quem vem depois sobrepoe campo a
    # campo, entao o mais especifico fica por ultimo.
    def _nivel(c: CriterioQualidade) -> int:
        if c.projeto_id is not None:
            return 2
        return 1 if c.cliente_id is not None else 0

    registros.sort(key=_nivel)

    resultado: dict = {}
    for reg in registros:
        for campo in ("instrucoes", "tom", "publico_alvo"):
            valor = getattr(reg, campo)
            if valor:  # so sobrepoe o que foi de fato preenchido
                resultado[campo] = valor
        for campo in ("exemplos", "categorias_ativas"):
            bruto = getattr(reg, campo)
            if not bruto:
                continue
            try:
                valor = json.loads(bruto)
            except json.JSONDecodeError:
                # Campo corrompido nao pode derrubar a revisao inteira: o
                # resto dos criterios continua util. Fica no log para quem
                # cuidar do cadastro.
                logger.warning(
                    "Criterio %s tem '%s' com JSON invalido; campo ignorado.",
                    reg.id, campo,
                )
                continue
            if valor:
                resultado[campo] = valor

    logger.info(
        "Criterios de qualidade para cliente=%s projeto=%s: %s "
        "(%d registro(s) combinado(s)).",
        cliente_id, projeto_id, sorted(resultado) or "nenhum", len(registros),
    )
    return resultado


# ---------------------------------------------------------------------------
# Revisao por IA — prompt e chamada
# ---------------------------------------------------------------------------
# Texto de cada categoria de qualidade no prompt, sem a pontuacao final.
# Extraido para constante na fatia 2 do P1.5 para que o RF-042 possa DESLIGAR
# categorias por projeto. A ordem e o texto sao os mesmos de antes: com todas
# ativas, o prompt sai byte a byte identico (travado por teste).
_CATEGORIAS_QUALIDADE: list[tuple[CategoriaApontamento, str]] = [
    (CategoriaApontamento.CLAREZA,
     "Clareza: frases ambiguas, prolixas ou confusas para o aluno"),
    (CategoriaApontamento.COERENCIA,
     "Coerencia: coesao e continuidade logica entre telas e paragrafos"),
    (CategoriaApontamento.SINTAXE,
     "Sintaxe: paralelismo e estrutura frasal (ex.: listas com formas mistas)"),
    (CategoriaApontamento.REPETICAO,
     "Repeticao: repeticoes vocabulares excessivas no mesmo trecho"),
    (CategoriaApontamento.FLUIDEZ,
     "Fluidez: ritmo de leitura travado, frases longas demais"),
    (CategoriaApontamento.TOM,
     "Tom: adequacao ao publico-alvo e ao registro do curso"),
    (CategoriaApontamento.QUALIDADE_INSTRUCIONAL,
     'Qualidade Instrucional: instrucoes acionaveis, feedbacks de quiz '
     'construtivos, titulos informativos; E TAMBEM conteudo nao finalizado que\n'
     '     chegou ao curso publicado — placeholders como "[DEFINIR]", "[A DEFINIR]",\n'
     '     "TODO", "XXX", "Lorem ipsum", "Dummy text", "texto de exemplo", ou frases\n'
     '     que citem pendencia ("aguardando textos oficiais", "confirmar com o\n'
     '     cliente"). Isso e falha grave de qualidade: o aluno enxerga rascunho.\n'
     '     Reporte SEMPRE que encontrar, com severidade Alta'),
    (CategoriaApontamento.INCLUSIVIDADE,
     "Inclusividade: linguagem discriminatoria, estereotipos, termos nao inclusivos"),
]


def _formatar_categorias(ativas: list[str] | None) -> str:
    """
    Renderiza o bloco 2 do prompt, filtrado pelas categorias ativas (RF-042).

    `ativas` vazio ou None = todas ligadas, que e o padrao e o comportamento
    anterior a esta fatia. O ultimo item recebe "." e os demais ";" — assim o
    bloco fecha certo mesmo quando a ultima categoria da lista foi desligada.
    """
    selecionadas = [
        texto for cat, texto in _CATEGORIAS_QUALIDADE
        if not ativas or cat.value in ativas
    ]
    if not selecionadas:
        # Desligar TUDO seria um erro de cadastro, nao um pedido legitimo: o
        # RF-042 fala em ativar/desativar categorias, nao em abolir a revisao
        # de qualidade. Melhor cair no padrao do que mandar um bloco vazio e
        # deixar a IA inventar o que fazer.
        logger.warning(
            "Todas as categorias de qualidade estao desativadas para este "
            "projeto; usando a lista completa. Verifique o cadastro."
        )
        selecionadas = [texto for _, texto in _CATEGORIAS_QUALIDADE]

    linhas = [f"   - {t};" for t in selecionadas[:-1]]
    linhas.append(f"   - {selecionadas[-1]}.")
    return "\n".join(linhas)


def _formatar_criterios(criterios: dict) -> str:
    """
    Renderiza o bloco 4 do prompt: criterios de qualidade do projeto (RF-041).

    Devolve string VAZIA quando nao ha criterio cadastrado — e o que garante
    que o prompt de quem nunca configurou nada continue identico ao de antes
    desta fatia.
    """
    partes: list[str] = []

    if criterios.get("publico_alvo"):
        partes.append(f"- Publico-alvo do curso: {criterios['publico_alvo']}")
    if criterios.get("tom"):
        partes.append(f"- Tom desejado: {criterios['tom']}")
    if criterios.get("instrucoes"):
        partes.append(f"- Orientacoes do cliente:\n{criterios['instrucoes'].strip()}")

    exemplos = criterios.get("exemplos") or []
    if exemplos:
        linhas = ["- Exemplos fornecidos pelo cliente:"]
        for ex in exemplos:
            ruim, bom = ex.get("ruim", ""), ex.get("bom", "")
            nota = f" ({ex['nota']})" if ex.get("nota") else ""
            linhas.append(f"    EVITE: {ruim}\n    PREFIRA: {bom}{nota}")
        partes.append("\n".join(linhas))

    if not partes:
        return ""

    return (
        "\n\n4. CRITERIOS DE QUALIDADE DESTE PROJETO (RF-041) — use-os para "
        "calibrar\no julgamento das categorias do item 2:\n" + "\n".join(partes)
    )


def _montar_system_prompt(regras: list[dict], criterios: dict | None = None) -> str:
    """
    Monta o system prompt do auditor linguistico.

    O prompt e ESTAVEL dentro de uma mesma revisao (as regras nao mudam
    entre lotes) — por isso recebe `cache_control` na chamada: do segundo
    lote em diante, o prefixo e servido do cache da API (~10% do custo).
    """
    regras_formatadas = "\n".join(
        f"- [{r['tipo']}] '{r['termo']}' -> recomendado: '{r['recomendacao']}' "
        f"(severidade: {r['severidade']})"
        for r in regras
    ) or "- (nenhuma regra especifica cadastrada para este projeto)"

    criterios = criterios or {}
    categorias_formatadas = _formatar_categorias(criterios.get("categorias_ativas"))
    bloco_criterios = _formatar_criterios(criterios)

    return f"""Voce e um auditor senior de revisao linguistica e de interface, \
especializado em conteudo de cursos e-learning (SCORM) em portugues do Brasil.

Voce recebera uma lista de fragmentos de texto extraidos de um curso. Cada \
fragmento tem: "arquivo" (origem), "texto" (conteudo) e "tipo" (html, atributo ou js).

ANALISE cada fragmento considerando:

1. CATEGORIAS LINGUISTICAS (obrigatorias):
   - Ortografia: grafia conforme o acordo ortografico vigente;
   - Gramatica: concordancia, regencia, crase, uso verbal;
   - Pontuacao: virgulas, ponto e virgula, uso indevido de reticencias;
   - Terminologia: termos tecnicos incorretos ou inconsistentes.

2. CATEGORIAS DE QUALIDADE (obrigatorias — RF-031 a RF-034, RF-042):
{categorias_formatadas}

3. REGRAS E CRITERIOS ESPECIFICOS DESTE CLIENTE/PROJETO:
{regras_formatadas}{bloco_criterios}

DIRETRIZES:
- Reporte TODOS os problemas encontrados, mesmo os de baixa severidade — a \
filtragem sera feita depois, por outra etapa do sistema.
- "trecho_original" deve reproduzir o trecho EXATAMENTE como aparece no texto.
- "arquivo" deve copiar o campo "arquivo" do fragmento correspondente.
- Use a categoria "Regra do Cliente" quando a violacao for de uma regra \
especifica listada no item 3, e copie o termo dessa regra em "regra_origem".
- Para apontamentos que NAO vierem de uma regra do item 3, deixe \
"regra_origem" como string vazia.
- CAMPO "objetivo" (critico para a aplicacao automatica de ajustes):
    * true  -> correcao inequivoca e deterministica: existe UMA resposta certa
               (ortografia, gramatica, pontuacao, ou termo proibido com
               substituto definido na regra do cliente);
    * false -> sugestao de melhoria que depende de julgamento editorial
               (clareza, tom, fluidez, reescrita, coerencia).
  Em caso de duvida, marque false — apenas apontamentos objetivos sao aplicados
  automaticamente no pacote; os subjetivos aguardam aceite do revisor.
- NAO invente problemas: se um fragmento esta correto, simplesmente nao gere \
apontamento para ele. Se nada houver a apontar no lote, devolva a lista vazia.
- Ignore fragmentos que sao claramente residuos tecnicos sem valor de revisao \
(ex.: nomes de variaveis, caminhos de arquivo)."""


# As duas funcoes que ficavam aqui — `_revisar_lote_com_ia` (retentativa) e
# `_chamar_ia_uma_vez` (montagem da requisicao) — foram para
# `app/services/ia.py` no P7.1, como `revisar_lote_com_retentativa` e
# `ProvedorAnthropic.revisar_lote`. A requisicao montada e a MESMA, campo por
# campo; `scripts/testar_ia.py` trava isso com dublê, a custo zero.


def _normalizar(texto: str) -> str:
    """Chave de comparacao de textos: espacos colapsados e caixa unificada."""
    return " ".join(texto.split()).lower()


def _deduplicar(fragmentos: list[dict]) -> tuple[list[dict], dict[str, list[dict]]]:
    """
    Agrupa fragmentos de texto IDENTICO (RF-021 — cache de trechos identicos).

    Motivacao pratica: num SCORM real, textos de navegacao ("Avancar",
    "Voltar", itens de menu, rodape) repetem em TODAS as telas. Enviar cada
    ocorrencia a IA seria pagar N vezes pela mesma analise, alem de multiplicar
    a latencia. Mandamos um representante por texto distinto.

    A rastreabilidade nao se perde: a persistencia reexpande o apontamento
    para todas as ocorrencias do grupo, para que o RF-035 saiba corrigir
    todas as telas afetadas.

    Returns:
        (representantes, grupos) — `grupos[chave]` tem todas as ocorrencias.
    """
    grupos: dict[str, list[dict]] = {}
    representantes: list[dict] = []

    for frag in fragmentos:
        chave = _normalizar(frag["texto"])
        if chave not in grupos:
            grupos[chave] = []
            representantes.append(frag)
        grupos[chave].append(frag)

    return representantes, grupos


def _revisar_fragmentos(
    fragmentos: list[dict], regras: list[dict], revisao_id: int,
    criterios: dict | None = None,
    ao_consumir: "Callable[[str, str, Uso], None] | None" = None,
) -> tuple[list[dict], bool]:
    """
    Orquestra a revisao: deduplica, divide em lotes e consolida os apontamentos.

    O provedor e criado aqui (um por tarefa) conforme `IA_TEXTO_PROVEDOR` e
    fechado no `finally` — o achado W.4 da auditoria era exatamente um client
    da Anthropic criado por invocacao e nunca fechado, acumulando conexoes num
    worker de vida longa. A credencial nunca passa por este codigo: cada
    provedor le a sua do ambiente.

    Returns:
        (apontamentos, parcial) — `parcial=True` quando o teto de lotes foi
        atingido e parte do pacote nao chegou a ser analisada.
    """
    if not fragmentos:
        logger.info("Nenhum fragmento revisavel encontrado; pulando etapa de IA.")
        return [], False

    representantes, _ = _deduplicar(fragmentos)
    economia = len(fragmentos) - len(representantes)
    if economia:
        logger.info(
            "Deduplicacao: %d fragmentos -> %d textos distintos "
            "(%d repeticoes economizadas, %.0f%%).",
            len(fragmentos), len(representantes), economia,
            100 * economia / len(fragmentos),
        )

    system_prompt = _montar_system_prompt(regras, criterios)

    lotes = [
        representantes[i : i + _TAMANHO_LOTE_IA]
        for i in range(0, len(representantes), _TAMANHO_LOTE_IA)
    ]

    # Teto de seguranca: um pacote gigante geraria centenas de chamadas e um
    # custo inesperado. Ao exceder, analisamos o inicio e marcamos a revisao
    # como parcial (StatusRevisao.CONCLUIDO_PARCIAL) — que e exatamente o
    # estado previsto na v1.1 para "relatorio parcial".
    parcial = False
    if len(lotes) > _MAX_LOTES_IA:
        logger.warning(
            "Pacote gera %d lotes, acima do teto de %d. Analisando os %d "
            "primeiros e marcando a revisao como PARCIAL. "
            "Ajuste IA_MAX_LOTES para processar tudo.",
            len(lotes), _MAX_LOTES_IA, _MAX_LOTES_IA,
        )
        lotes = lotes[:_MAX_LOTES_IA]
        parcial = True

    # Provedor conforme IA_TEXTO_PROVEDOR (RF-052). Criado DEPOIS do teto de
    # lotes: se a configuracao estiver errada, o erro aparece antes de qualquer
    # chamada paga, e nao no meio da revisao.
    provedor = criar_provedor()
    logger.info(
        "Revisando %d textos distintos em %d lote(s) com %s/%s "
        "(paralelismo: %d).",
        len(representantes), len(lotes), provedor.nome, provedor.modelo,
        _PARALELISMO_IA,
    )

    try:
        apontamentos, lotes_perdidos, total = _executar_lotes(
            provedor, system_prompt, lotes, revisao_id
        )
    finally:
        # P0.12: o consumo e registrado no `finally` de proposito. Cancelamento
        # e falha NAO devolvem o dinheiro — o lote em curso ja foi pago. Gravar
        # so no caminho feliz produziria um teto que subestima exatamente os
        # casos em que mais se gasta sem resultado.
        if ao_consumir is not None:
            try:
                ao_consumir(provedor.nome, provedor.modelo, provedor.uso)
            except Exception:  # pragma: no cover — contabilidade nao derruba revisao
                logger.exception(
                    "Revisao %s: falha ao registrar o consumo de IA.", revisao_id
                )
        # Achado W.4: as conexoes do provedor precisam ser liberadas mesmo
        # quando a revisao termina por cancelamento ou falha.
        provedor.fechar()

    if lotes_perdidos:
        logger.warning(
            "Revisao %s: %d de %d lote(s) nao pudera(m) ser revisado(s). "
            "Relatorio marcado como PARCIAL.",
            revisao_id, lotes_perdidos, total,
        )
        parcial = True

    return apontamentos, parcial


def _executar_lotes(
    provedor: ProvedorIA,
    system_prompt: str,
    lotes: list[list[dict]],
    revisao_id: int,
) -> tuple[list[dict], int, int]:
    """
    Roda os lotes — o primeiro isolado, os demais em paralelo — e consolida.

    Separada de `_revisar_fragmentos` no P7.1 por um motivo mecanico: permitir
    fechar o provedor num `finally` sem reindentar esta logica inteira. O
    conteudo e o mesmo de antes, incluindo a ordem deliberada do lote 1 (cache
    do prompt) e o tratamento de lote perdido dos achados W.2.

    Returns:
        (apontamentos, lotes_perdidos, total_de_lotes)
    """
    inicio = time.monotonic()
    apontamentos: list[dict] = []
    total = len(lotes)
    lotes_perdidos = 0

    # --- Lote 1 sozinho: ele GRAVA o cache do prompt ----------------------
    # Ordem deliberada. Se todos os lotes saissem juntos, nenhum conseguiria
    # LER o cache que os outros ainda estao escrevendo, e o prefixo (sistema +
    # regras, ~2.300 tokens) seria cobrado integralmente em cada chamada.
    # Rodando o primeiro isolado, os demais leem o cache a 10% do preco.
    _abortar_se_cancelada(revisao_id, "antes do lote 1")
    definir_detalhe(revisao_id, f"Analisando lote 1 de {total}")
    try:
        apontamentos.extend(
            revisar_lote_com_retentativa(provedor, system_prompt, lotes[0], 1)
        )
    except RevisaoCancelada:
        # Pedido explicito do usuario: propaga, igual aos lotes 2+ abaixo.
        raise
    except Exception:
        # Mesmo tratamento dos lotes 2+ (auditoria tecnica, achado W.2): antes,
        # uma excecao aqui (ex.: resposta da IA sem bloco de texto, JSON
        # malformado) abortava a revisao INTEIRA com zero apontamentos, mesmo
        # que os lotes seguintes fossem processar sem problema — contradizia a
        # resiliencia que o resto da funcao ja tem. Efeito colateral aceito:
        # se o lote 1 falhar antes de gravar o cache do prompt, os lotes
        # restantes (abaixo) rodam em paralelo sem o desconto de cache na
        # primeira leitura — mais caro nesse cenario, mas ainda assim melhor
        # que perder a revisao inteira.
        logger.exception(
            "Lote 1 falhou em definitivo; revisao seguira como PARCIAL "
            "com os demais lotes."
        )
        lotes_perdidos += 1

    # --- Lotes restantes em paralelo --------------------------------------
    # Os lotes sao independentes: nenhum precisa do resultado do outro. Em
    # medicao real (9 lotes), executar em fila levou 625s quando o lote mais
    # lento sozinho levava 161s — o resto era espera de rede.
    # Threads (nao processos) porque a espera e de I/O: o GIL e liberado
    # durante a chamada HTTP. O provedor precisa ser seguro entre threads — o
    # client da Anthropic e, e o `httpx.Client` do gemini tambem.
    restantes = lotes[1:]
    cancelada = False
    if restantes:
        concluidos = 1
        trava = threading.Lock()

        def executar(item: tuple[int, list[dict]]) -> list[dict]:
            numero, lote = item
            # Verificacao no INICIO da thread, nao no envio: as tarefas sao
            # todas enfileiradas de uma vez, mas so `_PARALELISMO_IA` correm
            # juntas. Quem ainda esta na fila ve o pedido ao acordar e desiste
            # sem gastar nada — e por isso que o cancelamento economiza.
            _abortar_se_cancelada(revisao_id, f"antes do lote {numero}")
            resultado = revisar_lote_com_retentativa(
                provedor, system_prompt, lote, numero
            )
            nonlocal concluidos
            with trava:
                concluidos += 1
                definir_detalhe(revisao_id, f"Analisando lote {concluidos} de {total}")
            return resultado

        with ThreadPoolExecutor(max_workers=_PARALELISMO_IA) as pool:
            futuros = {
                pool.submit(executar, (i + 2, lote)): i + 2
                for i, lote in enumerate(restantes)
            }
            for futuro, numero in futuros.items():
                try:
                    apontamentos.extend(futuro.result())
                except RevisaoCancelada:
                    # Antes de `Exception`, senao o cancelamento seria contado
                    # como lote perdido e a revisao terminaria como PARCIAL.
                    cancelada = True
                except Exception:
                    # Um lote perdido nao pode descartar os outros. Antes,
                    # qualquer falha abortava a revisao inteira e jogava fora
                    # o resultado — e o custo — de todos os lotes concluidos.
                    # Agora a revisao conclui como PARCIAL, com o que foi
                    # revisado disponivel e o usuario avisado.
                    logger.exception(
                        "Lote %d falhou em definitivo; revisao seguira como "
                        "PARCIAL com os demais lotes.", numero,
                    )
                    lotes_perdidos += 1

    if cancelada:
        # Levantado depois do pool para que nenhuma thread fique orfa. Os
        # lotes ja pagos sao descartados de proposito: o usuario pediu para
        # parar, e um relatorio de meio pacote apresentado como pronto seria
        # pior do que nenhum.
        raise RevisaoCancelada("durante a revisao por IA")

    logger.info(
        "Revisao por IA concluida em %.1fs (%d de %d lote(s), %d apontamentos).",
        time.monotonic() - inicio, total - lotes_perdidos, total, len(apontamentos),
    )
    return apontamentos, lotes_perdidos, total


# ---------------------------------------------------------------------------
# Persistencia dos apontamentos (RF-016, RF-022, RF-026)
# ---------------------------------------------------------------------------
def _chave_grupo(categoria: str, trecho: str, sugestao: str) -> str:
    """
    Chave de agrupamento de ocorrencias (v1.1, secao 10).

    O mesmo erro repetido em varias telas (ex.: "Empregado" no rodape de 30
    paginas) gera a MESMA chave, permitindo ao relatorio colapsar as linhas.
    Normaliza espacos e caixa para nao criar grupos por diferenca cosmetica.
    """
    base = "|".join(
        (categoria.strip().lower(), " ".join(trecho.split()).lower(),
         " ".join(sugestao.split()).lower())
    )
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:40]


def _indexar_fragmentos(fragmentos: list[dict]) -> dict[str, list[dict]]:
    """Agrupa fragmentos por arquivo para localizar a origem de cada apontamento."""
    indice: dict[str, list[dict]] = {}
    for frag in fragmentos:
        indice.setdefault(frag["arquivo"], []).append(frag)
    return indice


def _localizar_origem(
    indice: dict[str, list[dict]], arquivo: str, trecho: str
) -> dict | None:
    """
    Encontra o fragmento extraido que contem o trecho apontado.

    Serve a dois propositos:
        1. preencher `tela_estimada` e `tipo_elemento` (que a IA nao devolve);
        2. VALIDAR o apontamento — se o trecho nao existe em nenhum fragmento
           daquele arquivo, a IA provavelmente parafraseou ou alucinou, e o
           apontamento nao pode ser aplicado automaticamente (nao sabemos onde).
    """
    for frag in indice.get(arquivo, []):
        if trecho and trecho in frag["texto"]:
            return frag
    return None


def _persistir_apontamentos(
    db,
    revisao: RevisaoSCORM,
    apontamentos: list[dict],
    fragmentos: list[dict],
    regras: list[dict],
) -> int:
    """
    Grava os apontamentos da IA na tabela `apontamentos`.

    Enriquecimento aplicado sobre o que a IA devolve:
        - `tela_estimada` / `tipo_elemento`: do fragmento de origem;
        - `escopo`: Interface quando a regra de origem for de interface
          (dominio do DG), senao Texto;
        - `objetivo`: rebaixado para False quando o trecho nao pode ser
          localizado no conteudo extraido (nao ha onde aplicar com seguranca);
        - `grupo_ocorrencia`: chave de agrupamento.

    Returns:
        Quantidade de apontamentos gravados.
    """
    # Idempotencia contra redelivery do Celery (task_acks_late=True,
    # task_reject_on_worker_lost=True): se o worker morrer depois do commit
    # de uma tentativa anterior desta MESMA revisao mas antes do ACK, o
    # Celery reenfileira a tarefa inteira e este metodo roda de novo para o
    # mesmo revisao_id. Sem isto, o segundo commit ACRESCENTARIA um segundo
    # conjunto completo de apontamentos em vez de substituir o primeiro
    # (auditoria tecnica, achado W.1). Apagar antes de gravar e seguro:
    # nenhum humano pode ter triado estes apontamentos ainda, porque a
    # revisao so fica visivel para triagem depois que ESTE metodo retorna e
    # o status muda para Concluido/Concluido Parcial — ou seja, linhas
    # pre-existentes aqui so podem vir de uma tentativa anterior que nunca
    # terminou com sucesso.
    db.query(Apontamento).filter(Apontamento.revisao_id == revisao.id).delete(
        synchronize_session=False
    )

    indice = _indexar_fragmentos(fragmentos)
    _, grupos = _deduplicar(fragmentos)
    # Mapa termo-da-regra -> escopo, para classificar o apontamento.
    escopo_por_regra = {
        r["termo"].strip().lower(): r.get("escopo", "Texto") for r in regras
    }

    nao_localizados = 0
    registros: list[Apontamento] = []

    for ap in apontamentos:
        arquivo = ap["arquivo"]
        trecho = ap["trecho_original"]
        origem = _localizar_origem(indice, arquivo, trecho)

        # --- Validacao de ancoragem ---------------------------------------
        objetivo = bool(ap.get("objetivo"))
        if origem is None:
            nao_localizados += 1
            logger.warning(
                "Revisao %s: trecho nao localizado em '%s' (%.80s) — "
                "apontamento mantido no relatorio, mas marcado como nao objetivo.",
                revisao.id, arquivo, trecho,
            )
            objetivo = False

        # --- Escopo (DI x DG) ---------------------------------------------
        regra_origem = (ap.get("regra_origem") or "").strip() or None
        escopo = EscopoApontamento.TEXTO
        if regra_origem and escopo_por_regra.get(regra_origem.lower()) == "Interface":
            escopo = EscopoApontamento.INTERFACE

        chave_grupo = _chave_grupo(ap["categoria"], trecho, ap["sugestao"])

        # --- Reexpansao das ocorrencias (contrapartida da deduplicacao) ----
        # A IA analisou UM representante do texto; aqui recriamos o
        # apontamento para cada ocorrencia real, para que:
        #   - o relatorio mostre todas as telas afetadas;
        #   - o RF-035 saiba corrigir todas elas.
        # A expansao e limitada ao grupo de texto IDENTICO — nunca uma busca
        # solta pelo pacote, que casaria trechos sem relacao.
        ocorrencias = [origem] if origem is not None else []
        if origem is not None:
            grupo = grupos.get(_normalizar(origem["texto"]), [])
            # dict garante uma linha por (arquivo, elemento) sem duplicar.
            unicas = {(f["arquivo"], f.get("elemento")): f for f in grupo}
            ocorrencias = list(unicas.values())

        if not ocorrencias:
            # Sem ancoragem: grava uma linha so, com o que a IA informou.
            ocorrencias = [{"arquivo": arquivo, "tela": None, "elemento": None}]

        for frag in ocorrencias:
            # A IA raramente aponta o fragmento inteiro: devolve a palavra
            # errada, nao o paragrafo onde ela esta. `estreitar` recorta a
            # ancora ao trecho exato, e recusa (None) quando o trecho aparece
            # mais de uma vez no fragmento — ai nao ha como saber qual das
            # ocorrencias a IA quis apontar. Sem ancora, o apontamento segue no
            # relatorio para correcao manual, o que e honesto; com ancora
            # errada, o pacote sairia corrompido.
            ancora = estreitar_ancora(
                frag.get("ancora"), frag.get("texto") or "", trecho
            )
            registros.append(
                Apontamento(
                    revisao_id=revisao.id,
                    arquivo=frag["arquivo"],
                    tela_estimada=frag.get("tela"),
                    tipo_elemento=frag.get("elemento"),
                    ancora=serializar_ancora(ancora),
                    trecho_original=trecho,
                    sugestao=ap["sugestao"],
                    justificativa=ap["justificativa"],
                    # Os Enums aceitam o valor textual: a validacao de dominio
                    # acontece aqui. Categoria fora da lista levanta ValueError,
                    # que a tarefa converte em Falha — melhor que gravar lixo.
                    categoria=CategoriaApontamento(ap["categoria"]),
                    severidade=SeveridadeApontamento(ap["severidade"]),
                    escopo=escopo,
                    objetivo=objetivo,
                    regra_origem=regra_origem,
                    grupo_ocorrencia=chave_grupo,
                    status=StatusApontamento.PENDENTE,
                )
            )

    # bulk: uma unica ida ao banco para todos os apontamentos do relatorio.
    db.add_all(registros)
    db.commit()

    if len(registros) != len(apontamentos):
        logger.info(
            "Revisao %s: %d apontamentos da IA expandidos para %d ocorrencias.",
            revisao.id, len(apontamentos), len(registros),
        )
    if nao_localizados:
        logger.warning(
            "Revisao %s: %d de %d apontamentos sem ancoragem no conteudo extraido.",
            revisao.id, nao_localizados, len(apontamentos),
        )
    return len(registros)


# ---------------------------------------------------------------------------
# Tarefa principal
# ---------------------------------------------------------------------------
def _atualizar_status(db, revisao: RevisaoSCORM, status: StatusRevisao) -> None:
    """Persiste a transicao de status imediatamente (visivel no dashboard)."""
    revisao.status = status
    db.commit()
    logger.info("Revisao %s -> status '%s'", revisao.id, status.value)


@celery_app.task(name="scorm.processar", bind=True, max_retries=0)
def processar_scorm_task(self, tarefa_id: int) -> dict:
    """
    Descompacta o SCORM da revisao `tarefa_id` e extrai os textos revisaveis.

    Returns:
        Resumo para o result backend (diagnostico). A fonte de verdade do
        estado e sempre a tabela `revisoes_scorm`.
    """
    db = SessionLocal()
    revisao: RevisaoSCORM | None = None
    # Pasta de trabalho exclusiva desta tarefa — id na raiz configurada.
    pasta_extracao = os.path.join(SCORM_TEMP_DIR, f"extract_{tarefa_id}")

    try:
        # -------------------------------------------------- 1. Busca no banco
        revisao = db.get(RevisaoSCORM, tarefa_id)
        if revisao is None:
            logger.error("Revisao %s nao encontrada; tarefa ignorada.", tarefa_id)
            return {"revisao_id": tarefa_id, "status": "nao_encontrada"}

        # Redelivery do Celery depois de conclusao com sucesso (auditoria
        # W.1): se a tentativa anterior chegou a commitar o status final mas
        # o worker morreu antes do ACK, o Celery reentrega a MESMA tarefa.
        # Reprocessar chamaria a IA de novo (custo pago outra vez) para
        # produzir um resultado que ja existe e ja passou pela mesma
        # _persistir_apontamentos idempotente. Sem valor em repetir — so
        # risco e custo.
        if revisao.status in (StatusRevisao.CONCLUIDO, StatusRevisao.CONCLUIDO_PARCIAL):
            logger.warning(
                "Revisao %s: tarefa reentregue pelo Celery mas ja esta '%s' "
                "(conclusao anterior bem-sucedida). Ignorando redelivery.",
                tarefa_id, revisao.status.value,
            )
            return {
                "revisao_id": tarefa_id,
                "status": revisao.status.value,
                "redelivery_ignorado": True,
            }

        # ANTES de mexer no status. Uma revisao cancelada enquanto esperava na
        # fila chega aqui ja marcada como Falha; escrever EXTRAINDO primeiro
        # sobrescreveria essa marca, e a revisao terminaria presa nesse estado
        # intermediario — exatamente o problema que o cancelamento existe para
        # resolver.
        _abortar_se_cancelada(tarefa_id, "antes de comecar")

        _atualizar_status(db, revisao, StatusRevisao.EXTRAINDO)
        definir_detalhe(tarefa_id, "Descompactando o pacote")

        # ---------------------------------- 2. Validacao + descompactacao
        formato = _validar_e_extrair_pacote(revisao.caminho_arquivo_temp, pasta_extracao)
        logger.info("Revisao %s: pacote reconhecido como %s.", revisao.id, formato.upper())

        # ---------------------------------- 3-4. Varredura + extracao
        _abortar_se_cancelada(tarefa_id, "apos descompactar")
        definir_detalhe(tarefa_id, "Lendo os arquivos do curso")
        fragmentos = _varrer_e_extrair(pasta_extracao, formato)
        logger.info(
            "Revisao %s: %d fragmentos extraidos de '%s'.",
            revisao.id, len(fragmentos), revisao.nome_arquivo_original,
        )

        # ---------------------------------- 5. Revisao linguistica por IA
        _atualizar_status(db, revisao, StatusRevisao.REVISANDO_IA)

        # Regras ativas do par cliente/projeto, vindas do banco (P1.5 fatia 1).
        # `revisao.projeto.cliente_id` navega pelo relacionamento ORM.
        regras = _obter_regras_ativas(
            db,
            projeto_id=revisao.projeto_id,
            cliente_id=revisao.projeto.cliente_id,
            revisao_id=revisao.id,
        )

        # Criterios de qualidade do projeto (RF-041/042): tom, publico-alvo,
        # instrucoes livres, exemplos e categorias ativas.
        criterios = _obter_criterios_ativos(
            db,
            projeto_id=revisao.projeto_id,
            cliente_id=revisao.projeto.cliente_id,
        )

        # Congela regras e criterios usados NESTA revisao (RF-041). Gravado
        # antes de chamar a IA: se a revisao falhar no meio, ainda sabemos com
        # que configuracao ela foi tentada. Ambos sao editaveis depois — sem
        # este registro, o relatorio de amanha nao explica o apontamento de
        # hoje.
        revisao.regras_snapshot = json.dumps(regras, ensure_ascii=False)
        revisao.criterios_snapshot = json.dumps(criterios, ensure_ascii=False)
        db.commit()

        def _gravar_consumo(provedor_nome: str, modelo: str, uso: Uso) -> None:
            """
            Congela tokens e custo estimado desta revisao (P0.12).

            Chamado pelo `finally` de `_revisar_fragmentos`, portanto vale
            tambem para revisao cancelada ou falhada — que gastou dinheiro do
            mesmo jeito. O custo e estimativa nossa, congelada agora: preco de
            tabela muda, e recalcular depois faria o historico mudar sozinho.
            """
            custo = registrar_consumo(revisao, provedor_nome, modelo, uso)
            db.commit()
            logger.info(
                "Revisao %s: consumo de IA registrado — %s/%s, %d tokens, "
                "custo estimado %s.",
                tarefa_id, provedor_nome, modelo, uso.total,
                f"US$ {custo:.4f}" if custo is not None else "sem preco configurado",
            )

        apontamentos, parcial = _revisar_fragmentos(
            fragmentos, regras, tarefa_id, criterios=criterios,
            ao_consumir=_gravar_consumo,
        )

        # Descarta o que veio de categoria desativada (RF-042). O prompt ja
        # pede para nao reportar essas categorias, mas instrucao em prompt e
        # pedido, nao garantia — e um apontamento de categoria que o cliente
        # desligou chegaria ao relatorio como ruido que ele explicitamente
        # nao quis ver.
        #
        # Por que filtrar aqui em vez de tirar a categoria do enum do schema:
        # com o enum restrito, a IA nao poderia devolver "Fluidez" e tenderia
        # a REETIQUETAR o achado como "Clareza" para caber no schema, em vez
        # de omiti-lo. Filtrar depois descarta de verdade.
        ativas = criterios.get("categorias_ativas")
        if ativas:
            antes = len(apontamentos)
            apontamentos = [a for a in apontamentos if a.get("categoria") in ativas]
            if antes != len(apontamentos):
                logger.info(
                    "RF-042: %d apontamento(s) descartado(s) por virem de "
                    "categoria desativada neste projeto.",
                    antes - len(apontamentos),
                )

        # ---------------------------------- 6. Persistencia do relatorio
        definir_detalhe(tarefa_id, "Gravando o relatorio")
        total = _persistir_apontamentos(db, revisao, apontamentos, fragmentos, regras)
        logger.info("Revisao %s: %d apontamento(s) gravado(s).", revisao.id, total)

        # ---------------------------------- 7. Conclusao
        # Retencao de 30 dias do relatorio (RNF-009): o job de limpeza usa
        # este campo. Calculado no momento da conclusao, nao do upload.
        revisao.data_expiracao = datetime.now(timezone.utc) + timedelta(
            days=RETENCAO_RELATORIO_DIAS
        )
        # Parcial quando o teto de lotes cortou parte do pacote: o relatorio
        # e valido, mas nao cobre tudo — e o usuario precisa saber disso.
        final = StatusRevisao.CONCLUIDO_PARCIAL if parcial else StatusRevisao.CONCLUIDO
        _atualizar_status(db, revisao, final)
        limpar_detalhe(tarefa_id)
        return {
            "revisao_id": revisao.id,
            "status": final.value,
            "total_fragmentos": len(fragmentos),
            "total_apontamentos": total,
            "parcial": parcial,
        }

    except RevisaoCancelada as e:
        # Desfecho PEDIDO, nao falha. Antes de ErroProcessamento porque as duas
        # sao Exception e a ordem dos `except` decide.
        #
        # O status E reescrito como Falha, e nao deixado como esta. A tentacao
        # aqui e "nao mexer, o endpoint ja decidiu" — mas essa versao deixou as
        # revisoes presas em 'Extraindo': o worker define EXTRAINDO ao comecar,
        # sobrescrevendo o Falha do endpoint, e sem reescrever aqui a revisao
        # terminaria num estado intermediario para sempre. Escrever Falha e
        # idempotente com o que o endpoint gravou.
        logger.info("Revisao %s cancelada pelo usuario (%s).", tarefa_id, e)
        db.rollback()
        if revisao is not None:
            revisao = db.get(RevisaoSCORM, tarefa_id)
            if revisao is not None:
                revisao.status = StatusRevisao.FALHA
                db.commit()
        return {
            "revisao_id": tarefa_id,
            "status": "cancelada",
            "ponto": str(e),
        }

    except ErroProcessamento as e:
        # Erro de NEGOCIO (zip invalido, manifesto ausente, lote recusado...):
        # Falha + motivo registrado.
        logger.error("Revisao %s reprovada: %s", tarefa_id, e)
        if revisao is not None:
            db.rollback()
            revisao.status = StatusRevisao.FALHA
            db.commit()
        # Nao re-levanta: falha de validacao e resultado esperado do dominio,
        # nao um crash — o retorno registra o motivo no result backend.
        return {"revisao_id": tarefa_id, "status": StatusRevisao.FALHA.value, "erro": str(e)}

    except ErroProvedorIA as e:
        # Equivalente ao bloco de `anthropic.APIStatusError` abaixo, para
        # provedor falado por HTTP cru (gemini). Fica ANTES porque o de baixo
        # e especifico do SDK da Anthropic e nunca capturaria este.
        # Caso real ja observado: HTTP 404 de modelo que aparece em /models mas
        # nao esta liberado para o projeto.
        logger.error(
            "Revisao %s: erro do provedor %s (HTTP %s): %s",
            tarefa_id, e.provedor, e.status, e,
        )
        if revisao is not None:
            db.rollback()
            revisao.status = StatusRevisao.FALHA
            db.commit()
        return {
            "revisao_id": tarefa_id,
            "status": StatusRevisao.FALHA.value,
            "erro": f"API de IA ({e.provedor}) retornou HTTP {e.status}.",
        }

    except anthropic.APIStatusError as e:
        # Erro HTTP da API da Anthropic (o SDK ja retentou 429/5xx com
        # backoff antes de chegar aqui). Do mais especifico ao mais generico:
        # e.status_code/e.message dizem o que houve, sem expor conteudo.
        logger.error(
            "Revisao %s: erro da API Anthropic (HTTP %s, tipo=%s): %s",
            tarefa_id, e.status_code, e.type, e.message,
        )
        if revisao is not None:
            db.rollback()
            revisao.status = StatusRevisao.FALHA
            db.commit()
        return {
            "revisao_id": tarefa_id,
            "status": StatusRevisao.FALHA.value,
            "erro": f"API de IA retornou HTTP {e.status_code}.",
        }

    except anthropic.APIConnectionError:
        # Rede/timeout ao falar com a API (APITimeoutError e subclasse).
        # Marca Falha e re-levanta: e um erro de infraestrutura transiente —
        # visivel como FAILURE no Celery, candidato a retry no futuro.
        logger.exception("Revisao %s: falha de conexao com a API de IA.", tarefa_id)
        if revisao is not None:
            db.rollback()
            revisao.status = StatusRevisao.FALHA
            db.commit()
        raise

    except Exception:
        # Erro INESPERADO: Falha no banco + traceback no log + FAILURE no Celery.
        logger.exception("Erro inesperado ao processar revisao %s.", tarefa_id)
        if revisao is not None:
            db.rollback()
            revisao.status = StatusRevisao.FALHA
            db.commit()
        raise

    finally:
        # ------------------------------------------------------ 8. Limpeza
        # A pasta extraida SEMPRE e removida (sucesso ou falha) — conteudo
        # do cliente nao pode ficar residente em disco (RNF-006).
        # O .zip original permanece: o RF-035 precisa dele para gerar a copia
        # revisada. A retencao e feita pelo job `scripts/limpeza.py`.
        shutil.rmtree(pasta_extracao, ignore_errors=True)
        # Detalhe de progresso removido tambem em caso de falha, para a tela
        # nao ficar exibindo "Analisando lote 3 de 12" de uma revisao morta.
        limpar_detalhe(tarefa_id)
        # O pedido de cancelamento tem TTL de horas. Sem esta limpeza, um
        # pedido nao consumido sobreviveria a tarefa e abortaria por engano
        # qualquer reprocessamento desta mesma revisao.
        limpar_cancelamento(tarefa_id)
        db.close()


# ---------------------------------------------------------------------------
# Geracao do pacote revisado (RF-035)
# ---------------------------------------------------------------------------
@celery_app.task(name="scorm.aplicar", bind=True, max_retries=0)
def aplicar_ajustes_task(self, revisao_id: int) -> dict:
    """
    Escreve os ajustes APROVADOS numa copia do pacote e remonta o .zip.

    Tarefa separada do processamento, e nao uma etapa dele, porque acontece
    depois de uma decisao humana: o revisor tria os apontamentos e so entao
    pede a geracao (fluxo invertido da v1.3). Podem passar dias entre as duas.

    A logica de escrita e validacao mora em `app/services/pacote.py`; aqui fica
    o que e proprio da tarefa: transicao de status, progresso na tela, limpeza
    e tratamento de erro.
    """
    from app.services import pacote as svc_pacote

    db = SessionLocal()
    revisao: RevisaoSCORM | None = None
    pasta = os.path.join(SCORM_TEMP_DIR, f"aplicar_{revisao_id}")
    destino = os.path.join(SCORM_TEMP_DIR, f"revisado_{revisao_id}.zip")

    try:
        revisao = db.get(RevisaoSCORM, revisao_id)
        if revisao is None:
            logger.error("Revisao %s nao encontrada; aplicacao ignorada.", revisao_id)
            return {"revisao_id": revisao_id, "status": "nao_encontrada"}

        _atualizar_status(db, revisao, StatusRevisao.APLICANDO_AJUSTES)
        definir_detalhe(revisao_id, "Aplicando os ajustes aprovados")

        # Pasta de trabalho limpa: sobra de uma tentativa anterior levaria
        # ajustes ja aplicados a serem contados como divergencia.
        svc_pacote.limpar_pasta(pasta)
        os.makedirs(pasta, exist_ok=True)
        # Um pacote de tentativa anterior nao pode continuar disponivel para
        # download enquanto um novo esta sendo gerado.
        svc_pacote.limpar_pacote(revisao.caminho_pacote_revisado)
        revisao.caminho_pacote_revisado = None
        db.commit()

        resumo = svc_pacote.gerar(
            db, revisao, pasta, destino, extrair=_validar_e_extrair_pacote
        )

        definir_detalhe(revisao_id, "Gerando o pacote")
        _atualizar_status(db, revisao, StatusRevisao.GERANDO_PACOTE)

        revisao.caminho_pacote_revisado = destino
        revisao.resumo_aplicacao = json.dumps(resumo, ensure_ascii=False)
        revisao.data_aplicacao = datetime.now(timezone.utc)
        # Volta ao estado terminal de relatorio pronto: a revisao continua
        # consultavel, agora com um pacote disponivel.
        _atualizar_status(db, revisao, StatusRevisao.CONCLUIDO)
        logger.info(
            "Revisao %s: pacote revisado gerado (%d de %d ajustes, %d arquivos).",
            revisao_id, resumo["aplicados"], resumo["aprovados"],
            resumo["arquivos_alterados"],
        )
        return {"revisao_id": revisao_id, "status": "gerado", **resumo}

    except svc_pacote.ErroPacote as e:
        # Recusa DELIBERADA: nada utilizavel foi produzido e nenhum caminho de
        # pacote e gravado. O motivo vai para a tela em vez de um erro generico.
        logger.warning("Revisao %s: pacote nao gerado — %s", revisao_id, e)
        if revisao is not None:
            db.rollback()
            revisao = db.get(RevisaoSCORM, revisao_id)
            revisao.caminho_pacote_revisado = None
            revisao.resumo_aplicacao = json.dumps(
                {"erro": str(e)}, ensure_ascii=False
            )
            revisao.status = StatusRevisao.CONCLUIDO
            db.commit()
        return {"revisao_id": revisao_id, "status": "recusado", "erro": str(e)}

    except Exception:
        logger.exception("Erro inesperado ao gerar o pacote da revisao %s.", revisao_id)
        if revisao is not None:
            db.rollback()
            revisao = db.get(RevisaoSCORM, revisao_id)
            revisao.resumo_aplicacao = json.dumps(
                {"erro": "Falha inesperada ao gerar o pacote."}, ensure_ascii=False
            )
            revisao.status = StatusRevisao.CONCLUIDO
            db.commit()
        raise

    finally:
        # Conteudo do cliente nao fica residente em disco (RNF-006). O .zip
        # gerado permanece: e o artefato que o usuario vai baixar.
        svc_pacote.limpar_pasta(pasta)
        limpar_detalhe(revisao_id)
        db.close()
