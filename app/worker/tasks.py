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
from celery.exceptions import SoftTimeLimitExceeded

from app.core.celery_app import celery_app
from app.core.armazenamento import PREFIXO_CAPTURA_SALVA, SCORM_TEMP_DIR
from app.core.erros import (
    ErroProcessamento,
    RevisaoCancelada,
    classificar_erro_de_ia,
)
from app.core.progresso import (
    cancelamento_pedido,
    definir_detalhe,
    limpar_cancelamento,
    limpar_detalhe,
)
from app.services import andragogia as svc_andragogia
from app.services import config_ia as svc_config_ia
from app.services import execucao as svc_execucao
from app.services import escopos as svc_escopos
from app.services import ia as svc_ia
from app.services import integridade as svc_integridade
from app.services import imagem as svc_imagem
from app.services import marca as svc_marca
from app.services import marcacao as svc_marcacao
from app.services import dicionario as svc_dicionario
from app.services import ooxml as svc_ooxml
from app.services import ortografia as svc_ortografia
from app.core import log as svc_log
from app.services import producao as svc_producao
from app.services import prompts as svc_prompts
from app.services import renderizador as svc_render
from app.services import traducao as svc_traducao
from app.services import transicao as svc_transicao
from app.services import visual as svc_visual
from app.services.criterios import _obter_criterios_ativos
from app.services.custos import Uso, registrar_consumo
from app.services.regras import (
    _NOME_NIVEL,
    _nivel_regra,
    _obter_regras_ativas,
)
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
    COD_TEXTO_SRT,
    ancora_json,
    ancora_json_em_js,
    ancora_span,
    estreitar as estreitar_ancora,
    serializar as serializar_ancora,
)

# A extracao de legenda saiu deste modulo em 2026-08-15 (ARQ-1, Etapa 13) e e
# reimportada COM OS NOMES ANTIGOS: os tres pontos de chamada aqui dentro e o
# `testar_legendas` continuam intactos, entao o diff da extracao e movimento
# puro — nenhuma linha de logica reescrita de passagem. Melhoria e mudanca de
# lugar na mesma rodada tornariam impossivel saber a qual atribuir uma
# regressao.
from app.services.extracao.srt import (
    NOME_INTERNO as _NOME_SRT_INTERNO,
    detectar as _parece_srt,
    extrair as _extrair_de_srt,
    ler_texto as _ler_texto_srt,
    varrer as _varrer_srt,
)
from sqlalchemy import and_, or_, select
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
# `SCORM_TEMP_DIR` e `PREFIXO_CAPTURA_SALVA` vem de `core/armazenamento.py`:
# a rota que SERVE as capturas precisa dos mesmos valores, e dois `os.getenv`
# com padroes diferentes fariam gravar num lugar e procurar em outro.

# Protecao zip-bomb: tamanho maximo DESCOMPACTADO aceito (default 5GB).
# Um .zip de 1GB com taxa de compressao anomala (ex.: 100:1) e rejeitado.
MAX_EXTRACTED_BYTES: int = int(os.getenv("MAX_EXTRACTED_BYTES", str(5 * 1024**3)))

# Os outros quatro limites do compactado (P1.3, 2026-08-28). O total
# descompactado acima e o anti-slip ja existiam; sozinhos eles deixam
# passar tres formas de pacote hostil que nao estouram byte nenhum:
#
# - MILHOES DE MEMBROS minusculos. O teto de bytes nunca dispara, e o
#   custo vai para o sistema de arquivos e para a varredura — cada membro
#   e um `open`, um `write` e uma passada de extrator.
# - CAMINHO FUNDO. `a/a/a/...` centenas de niveis nao escapa da pasta (o
#   anti-slip esta certo e continua valendo), mas passa dos 260 caracteres
#   do Windows e faz a extracao morrer no meio, deixando material do
#   cliente pela metade em disco.
# - UM membro gigante. Cabe no total de 5 GB e nenhum extrator deste
#   sistema tem uso legitimo para um arquivo assim.
#
# E a RAZAO DE COMPRESSAO, que e o unico sinal que distingue material
# real de bomba ANTES de descompactar. Ela e conferida por MEMBRO e so
# quando o membro ja e grande o bastante para a conta significar algo —
# um XML de 300 bytes comprime 400:1 sem nada de errado, e recusar por
# isso barraria pacote legitimo, que e o defeito oposto e mais caro.
MAX_MEMBROS: int = int(os.getenv("MAX_MEMBROS_PACOTE", "20000"))
MAX_PROFUNDIDADE_CAMINHO: int = int(os.getenv("MAX_PROFUNDIDADE_CAMINHO", "24"))
MAX_BYTES_POR_MEMBRO: int = int(
    os.getenv("MAX_BYTES_POR_MEMBRO", str(1024**3))
)
#
# A razao e o limite mais fraco dos quatro, e o numero vem de MEDICAO, nao
# de intuicao. Com DEFLATE real:
#
#     bomba (40 MB de zeros)        1.028:1
#     XML repetitivo (miolo PPTX)     396:1   <- material LEGITIMO
#     CSS repetido                     74:1
#     HTML normal                       1:1
#
# A primeira versao deste limite foi escrita em 200:1 'com folga', e a
# medicao mostrou que ela RECUSARIA o miolo de todo PPTX e DOCX — pacote
# do cliente barrado com uma frase sobre bomba de descompactacao, que e o
# defeito oposto e mais caro. 800:1 fica acima do legitimo medido e abaixo
# da bomba medida.
#
# A MARGEM E ESTREITA (396 contra 1.028) e isso esta declarado de
# proposito: a razao NAO e a defesa principal contra bomba, e uma recusa
# barata e antecipada do caso grosseiro. Quem defende de verdade e a
# contagem de bytes REAIS durante a extracao, que aborta no teto sem
# confiar em metadado nenhum. Uma bomba desenhada para ficar em 500:1
# passa por aqui e morre la.
MAX_RAZAO_COMPRESSAO: int = int(os.getenv("MAX_RAZAO_COMPRESSAO", "800"))
# Piso do tamanho DESCOMPACTADO abaixo do qual a razao nao e avaliada.
# Na coluna descompactada, e nao na comprimida: bomba tem justamente o
# comprimido pequeno, entao um piso ali desligaria a checagem no unico
# caso que ela existe para pegar (defeito real, achado por teste).
MIN_BYTES_PARA_RAZAO: int = int(os.getenv("MIN_BYTES_PARA_RAZAO", str(64 * 1024)))

# Retencao do relatorio (RNF-009), com granularidade de HORAS desde
# 2026-08-16: a decisao de produto da §6 do plano fixou a retencao de
# PRODUCAO em 24 h (gordura maxima de 48 h) — "tudo e feito na hora" — e
# 24 h nao se escreve numa variavel que so conta dias. Precedencia:
# RETENCAO_RELATORIO_HORAS vence; ausente, vale RETENCAO_RELATORIO_DIAS
# (o dev desta maquina fica nos 30 dias de sempre, porque as baselines de
# medicao dependem do material das revisoes historicas).
RETENCAO_RELATORIO_DIAS: int = int(os.getenv("RETENCAO_RELATORIO_DIAS", "30"))


def _retencao_relatorio_horas() -> int:
    """A precedencia, em funcao, para o teste exercitar sem reimportar tudo."""
    horas = int(os.getenv("RETENCAO_RELATORIO_HORAS", "0") or "0")
    if horas > 0:
        return horas
    return int(os.getenv("RETENCAO_RELATORIO_DIAS", "30")) * 24


RETENCAO_RELATORIO_HORAS: int = _retencao_relatorio_horas()

# Extensoes varridas (RF-008/RF-009).
_EXT_HTML = {".html", ".htm"}
_EXT_JS = {".js"}
_EXT_JSON = {".json"}
# O `.srt` saiu daqui em 2026-08-15 (ARQ-1, Etapa 13): as regexes, o nome do
# arquivo interno e as quatro funcoes vivem em `app/services/extracao/srt.py`,
# reimportadas mais abaixo com os nomes antigos. Ver
# `docs/tecnico/PLANO-DE-DECOMPOSICAO.md`.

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

# Subarvores de JSON que guardam a INTERFACE da ferramenta de autoria, nao o
# curso. Medido num Storyline real (54 slides): 85 textos em ingles como
# "Hide captions (Ctrl+Alt+C)" e "%answer% (correct choice)" — mensagens do
# player da Articulate, iguais em todo curso publicado por ela.
#
# Revisa-las e errado em duas frentes: paga-se IA por texto que nao e da
# Revvo nem do cliente, e um apontamento ali seria inaplicavel (corrigir o
# player do fornecedor nao e o trabalho). Testado contra o mesmo pacote:
# nenhum texto do curso vive sob essas chaves.
#
# Precisa olhar o caminho INTEIRO, e nao a ultima chave: o caminho real e
# `stringTables.<tabela>.string.hide_captions`, cuja ultima chave e o nome da
# mensagem — diferente em cada uma, entao uma lista fechada nunca as pegaria.
_RE_SUBARVORE_DO_PLAYER = re.compile(r"(^|\.)(stringtables|string_table)\b")

# Valor que e nome de arquivo de midia ("btn_home_n.png", "Grupo 25153.png").
# O Storyline preenche `altText` com o nome do arquivo por padrao, e isso
# rendeu 112 textos num curso real. Nao e texto do aluno: e o nome do arquivo
# que o autor arrastou para a tela.
#
# NOTA: um `alt` assim e um problema REAL de acessibilidade — so nao e um
# problema de REDACAO. Mandar para a IA produz "corrija a grafia de
# btn_home_n.png", que nao ajuda ninguem. Se um dia virar apontamento, o
# lugar e a verificacao estatica (services/integridade.py), com texto
# proprio, e nao a revisao linguistica.
_RE_NOME_DE_MIDIA = re.compile(
    r"^[\w \-.()\[\]]+\.(png|jpe?g|gif|svg|bmp|webp|mp4|mp3|wav|webm|ogg|woff2?|ttf)$",
    re.I,
)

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


def _terminal_no_banco(revisao_id: int) -> bool:
    """
    O status da revisao ja e terminal? (M17 — a memoria DURAVEL do pedido.)

    Sessao PROPRIA e curta, nunca a da tarefa: este ponto de verificacao roda
    tambem dentro das threads do paralelismo de IA, e sessao compartilhada
    entre threads foi exatamente o defeito intermitente do arnes do M14
    (lazy-loads concorrentes na mesma sessao).

    Banco indisponivel devolve False, pelo MESMO motivo do Redis em
    `cancelamento_pedido`: abortar trabalho pago exige certeza, e a
    indisponibilidade transitoria custa no maximo alguns centavos de lote.
    """
    db = None
    try:
        db = SessionLocal()
        atual = (
            db.query(RevisaoSCORM.status)
            .filter(RevisaoSCORM.id == revisao_id)
            .scalar()
        )
        return atual in svc_transicao.ESTADOS_TERMINAIS
    except Exception:
        return False
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:  # pragma: no cover - fechar nunca pode derrubar
                pass


def _abortar_se_cancelada(revisao_id: int, onde: str) -> None:
    """
    Ponto de verificacao do cancelamento cooperativo.

    M17 (2026-08-15): o Redis ACELERA, o banco DECIDE. O pedido de cancelar
    vive no Redis com TTL de 6 h — um restart do Redis o apaga, e ate aqui o
    worker seguia pagando lotes de uma revisao que o usuario mandou parar. O
    endpoint de cancelamento grava `Falha` no banco ANTES de avisar o Redis,
    entao o status terminal e a memoria duravel do pedido: quando o Redis nao
    tem nada, o banco e consultado. Vale tambem para a `Falha` do watchdog e
    para redelivery de tarefa cuja revisao ja terminou — em todos os casos,
    continuar seria trabalhar num resultado que o M17 impede de ser gravado.

    Chamado nas fronteiras baratas do processamento — nunca no meio de uma
    chamada a API, que ja esta paga e cujo resultado deve ser aproveitado.
    """
    if cancelamento_pedido(revisao_id):
        logger.info("Revisao %s: cancelamento atendido em '%s'.", revisao_id, onde)
        raise RevisaoCancelada(onde)
    if _terminal_no_banco(revisao_id):
        logger.info(
            "Revisao %s: status terminal lido do BANCO em '%s' (o Redis nao "
            "tinha o pedido — restart, TTL ou watchdog). Encerrando.",
            revisao_id, onde,
        )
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
        'zip', 'tar', 'srt' ou None quando nao e nenhum dos tres.
    """
    if zipfile.is_zipfile(caminho):
        return "zip"
    try:
        if tarfile.is_tarfile(caminho):
            return "tar"
    except (OSError, tarfile.TarError):
        pass
    if _parece_srt(caminho):
        return "srt"
    return None


def _parece_curso_html(nomes: list[str]) -> bool:
    """
    Reconhece um curso publicado para WEB dentro de um .zip sem manifesto.

    Criterio deliberadamente simples — existir ao menos um `.html`. Nao se
    tenta adivinhar a ferramenta de autoria (`story.html` do Storyline,
    `index.html` do Rise, e o que mais vier): a varredura que vem depois ja e
    generica sobre HTML/JS/JSON, e uma lista de nomes conhecidos so criaria
    manutencao para recusar cursos legitimos de ferramentas que ninguem
    mapeou.

    O que este teste PRECISA garantir e nao confundir com outro tipo de .zip
    que chegue por engano — e um .zip de fotos ou de planilhas nao tem HTML.
    """
    return any(n.lower().endswith((".html", ".htm")) for n in nomes)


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


def _validar_limites_de_membros(
    nomes: list[str],
    tamanhos: list[tuple[str, int, int]],
) -> None:
    """
    Recusa o pacote por quantidade, profundidade, tamanho ou razao (P1.3).

    Roda ANTES de escrever qualquer byte em disco — recusar depois de
    extrair metade e recusar tarde: o material ja saiu do container e ja
    esta na pasta de trabalho.

    Args:
        nomes: nomes dos membros, como vem do container.
        tamanhos: `(nome, tamanho_declarado, tamanho_comprimido)` por
            membro. O declarado e metadado do cabecalho e NAO e confiavel
            como garantia (achado S.1) — aqui ele serve para recusar de
            cara o que ja se declara absurdo, e a contagem real durante a
            extracao continua sendo a defesa de verdade.

    Raises:
        ErroProcessamento: com a mensagem que a tela vai mostrar.
    """
    if len(nomes) > MAX_MEMBROS:
        raise ErroProcessamento(
            f"O pacote tem {len(nomes)} arquivos, acima do limite de "
            f"{MAX_MEMBROS}. Pacotes de curso legitimos nao chegam perto "
            "desse numero — verifique se o .zip nao contem uma pasta de "
            "projeto inteira por engano."
        )

    for nome in nomes:
        # Conta os niveis pelas DUAS barras: o zip usa `/` por
        # especificacao, mas arquivo gerado no Windows aparece com `\\` em
        # pacote real, e contar so uma delas mediria profundidade 1 num
        # caminho de 40 niveis.
        partes = [p for p in nome.replace("\\", "/").split("/") if p]
        if len(partes) > MAX_PROFUNDIDADE_CAMINHO:
            raise ErroProcessamento(
                f"O pacote tem caminho com {len(partes)} niveis de pasta, "
                f"acima do limite de {MAX_PROFUNDIDADE_CAMINHO}. Caminhos "
                "muito profundos passam do limite do sistema de arquivos e "
                "fazem a extracao falhar no meio."
            )

    for nome, declarado, comprimido in tamanhos:
        if declarado > MAX_BYTES_POR_MEMBRO:
            raise ErroProcessamento(
                f"O pacote contem um arquivo de "
                f"{declarado / (1024 ** 3):.1f} GB, acima do limite de "
                f"{MAX_BYTES_POR_MEMBRO / (1024 ** 3):.1f} GB por arquivo."
            )
        # Razao so onde ela significa alguma coisa (ver o bloco de
        # constantes). O piso e sobre o DESCOMPACTADO: conferi-lo contra o
        # comprimido desligava a checagem exatamente na bomba, que tem o
        # comprimido minusculo por definicao. `comprimido` zero acontece em
        # diretorio e em membro vazio — dividir por ele seria erro, e nao
        # ha bomba de 0 byte.
        if declarado >= MIN_BYTES_PARA_RAZAO and comprimido > 0:
            razao = declarado / comprimido
            if razao > MAX_RAZAO_COMPRESSAO:
                raise ErroProcessamento(
                    f"O pacote contem um arquivo com taxa de compressao de "
                    f"{razao:.0f}:1, acima do limite de "
                    f"{MAX_RAZAO_COMPRESSAO}:1. Taxa assim alta e a "
                    "assinatura de um arquivo criado para ocupar todo o "
                    "disco ao ser descompactado."
                )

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
        # Mensagem acionavel, nao diagnostico interno. O caso real (medido em
        # 2026-08-03: 12 de 12 revisoes recentes com o arquivo ausente) e o
        # material ter sido apagado — os uploads moram em `SCORM_TEMP_DIR`, que
        # por padrao e a pasta temporaria do SISTEMA OPERACIONAL, e o Windows a
        # limpa quando quer, sem relacao com a retencao de 30 dias do relatorio.
        # "Arquivo temporario nao encontrado" mandava o revisor procurar defeito
        # onde nao havia: o relatorio esta certo, o material e que nao existe mais.
        raise ErroProcessamento(
            "O material enviado nao esta mais no servidor, entao nao ha de onde "
            "gerar o pacote ajustado. O relatorio desta revisao continua valido. "
            "Para receber o arquivo corrigido, envie o material novamente."
        )

    formato = _detectar_formato(caminho_pacote)
    if formato is None:
        # Mensagem explicita: "nao e um ZIP valido" nao ajuda quem enviou um
        # arquivo que abre normalmente no proprio computador.
        raise ErroProcessamento(
            "O arquivo nao e um pacote valido: nao foi reconhecido como ZIP, "
            "TAR nem legenda .srt. Verifique se o .zip nao esta corrompido ou "
            "se nao e outro formato (7z, RAR) renomeado."
        )

    os.makedirs(pasta_destino, exist_ok=True)

    if formato == "srt":
        # Legenda solta (Fase 1): nao ha container, entao "extrair" e apenas
        # colocar o arquivo na pasta de trabalho com nome interno, para que o
        # resto do fluxo — varredura, ancoragem, aplicacao de ajustes — nao
        # precise saber que este caso e diferente.
        #
        # As duas defesas do caminho de container nao se aplicam: nao ha
        # membro que possa escapar da pasta (zip-slip) porque nao ha membro, e
        # o tamanho ja foi limitado no upload. Mas o teto vale do mesmo jeito:
        # um .srt absurdamente grande viraria milhares de fragmentos.
        if os.path.getsize(caminho_pacote) > MAX_EXTRACTED_BYTES:
            raise ErroProcessamento(
                "Legenda excede o tamanho maximo permitido."
            )
        shutil.copyfile(
            caminho_pacote, os.path.join(pasta_destino, _NOME_SRT_INTERNO)
        )
        return formato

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
            elif _parece_curso_html(nomes):
                # Curso publicado para WEB (Fase 2). A publicacao "Web" das
                # ferramentas de autoria nao gera `imsmanifest.xml` — ela nao e
                # SCORM, e nao ha LMS envolvido. Antes disso o pacote era
                # recusado com uma mensagem sobre manifesto, que nao diz nada a
                # quem so publicou do Storyline e nao pediu SCORM nenhum.
                #
                # Le a MESMA arvore de HTML/JS/JSON do SCORM (por isso cai no
                # dispatch de 'zip' em `_varrer_e_extrair`); o que muda e nao
                # exigir manifesto na entrada nem na validacao do pacote gerado.
                formato = "html"
            else:
                raise ErroProcessamento(
                    "Pacote nao reconhecido: nao tem `imsmanifest.xml` (SCORM), "
                    "`ppt/presentation.xml` (PPTX), `word/document.xml` (DOCX) "
                    "nem nenhum arquivo .html (curso publicado para web)."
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
            _validar_limites_de_membros(
                nomes,
                [(i.filename, i.file_size, i.compress_size)
                 for i in zf.infolist()],
            )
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
        # A fusao de runs roda AQUI, na extracao do pacote, e nao na extracao
        # do texto: `pacote.gerar` reextrai o zip original numa pasta nova
        # antes de aplicar os ajustes, e se o arquivo fundido existisse so no
        # caminho da revisao as ancoras cairiam deslocadas na hora de escrever.
        _normalizar_runs_da_pasta(pasta_destino, formato)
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
        # No tar a compressao e do FLUXO, nao do membro: nao existe
        # tamanho comprimido por arquivo, entao a razao nao e avaliavel
        # aqui (o 0 abaixo desliga aquela checagem). Os outros tres
        # limites valem igual.
        _validar_limites_de_membros(
            nomes, [(m.name, m.size, 0) for m in membros],
        )
        # filter="data" e obrigatorio: sem ele, o extractall de tar aceita
        # caminhos absolutos, links simbolicos e permissoes do arquivo —
        # vulnerabilidade conhecida (CVE-2007-4559).
        tf.extractall(pasta_destino, filter="data")
    # Simetria com o ramo ZIP. Para `tar` (so SCORM) nao ha OOXML de texto e a
    # funcao devolve 0 — deixar a chamada aqui evita que um formato futuro
    # entrando por tar nasca sem a normalizacao que o outro ramo tem.
    _normalizar_runs_da_pasta(pasta_destino, formato)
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

    # Leitura que casa com a escrita (ver `_ler_para_ancora`). O `.js` de um
    # curso salvo no Windows vem com CRLF, e ler em modo texto deslocaria toda
    # ancora deste arquivo. `errors="replace"` continua valendo la dentro: um
    # encoding exotico nao pode derrubar a revisao toda.
    conteudo = _ler_para_ancora(caminho_abs)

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
    if _RE_NOME_DE_MIDIA.match(s):          # "btn_home_n.png"
        return False

    # Interface da ferramenta de autoria, nao o curso — ver a constante.
    # Vale para o caminho inteiro, por isso antes de olhar a ultima chave.
    if _RE_SUBARVORE_DO_PLAYER.search(caminho_json.lower()):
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
    # Leitura que casa com a escrita (ver `_ler_para_ancora`): modo texto
    # converteria CRLF e deslocaria toda ancora deste arquivo.
    bruto = _ler_para_ancora(caminho_abs)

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


def _normalizar_runs_da_pasta(pasta: str, formato: str) -> int:
    """
    Funde runs vizinhos de formatacao identica na pasta extraida.

    **Roda na extracao do PACOTE, e nao na extracao do TEXTO, por um motivo de
    correcao.** A ancora de cada apontamento e um intervalo de BYTES dentro do
    arquivo; `pacote.gerar` REEXTRAI o zip original numa pasta de trabalho nova
    antes de aplicar os ajustes. Se a fusao acontecesse so no caminho da
    revisao, o arquivo que recebe a escrita seria o NAO fundido e todo
    intervalo depois da primeira fusao estaria deslocado — os ajustes cairiam
    no lugar errado ou seriam recusados pela conferencia da ancora, e o
    sintoma apareceria como "aceitei e nao veio nada no arquivo", a familia de
    2026-08-02.

    Estando aqui, os dois caminhos veem o mesmo arquivo: a fusao e
    deterministica e idempotente (travado por teste), entao reextrair e fundir
    de novo produz bytes identicos aos que a revisao ancorou.

    Returns:
        Quantos runs desapareceram no total (0 = nada mudou).
    """
    if formato == "pptx":
        dialeto = svc_ooxml.DIALETO_PPTX
        alvo = _RE_SLIDE_PPTX
    elif formato == "docx":
        dialeto = svc_ooxml.DIALETO_DOCX
        alvo = re.compile(r"^word/document\.xml$", re.I)
    else:
        # SCORM, `.zip` de web, `.srt`, tar: nao ha OOXML de texto a fundir.
        return 0

    total = 0
    for raiz, _dirs, arquivos in os.walk(pasta):
        for nome in arquivos:
            caminho_abs = os.path.join(raiz, nome)
            rel = os.path.relpath(caminho_abs, pasta).replace(os.sep, "/")
            if not alvo.match(rel):
                continue
            total += _fundir_um(caminho_abs, rel, dialeto)
    if total:
        logger.info(
            "Fusao de runs: %d run(s) de formatacao identica fundidos em %s — "
            "o fragmento enviado a IA volta a ser a frase.", total, formato,
        )
    return total


def _fundir_um(caminho_abs: str, caminho_rel: str, dialeto: str) -> int:
    """
    Funde os runs de UM arquivo de OOXML, no lugar.

    Sem isto a unidade enviada a IA e um run, e um run nao e uma frase: quem
    decide onde o paragrafo quebra e frequentemente o CORRETOR do Office, que
    poe a palavra que nao conhece num run proprio (`err="1"`). Medido no
    gabarito do Santander (#55): 33% dos apontamentos nasceram de um pedaco de
    frase, com o DOBRO da taxa de rejeicao — e um deles gravou "Now Now" no
    pacote do cliente. O porque completo esta em `services/ooxml.py`.

    Reescreve o arquivo da pasta extraida (a mesma origem do pacote entregue)
    porque a ancora e um intervalo de bytes DENTRO de um `<t>`: fundir no
    arquivo mantem o modelo de ancoragem intacto e faz o fragmento coincidir
    com o que esta la, que e a condicao para a aplicacao funcionar.

    Nunca derruba a extracao: falha aqui deixa o arquivo como estava, e a
    revisao segue com a fragmentacao antiga — pior, e nao ausente.
    """
    try:
        with open(caminho_abs, "rb") as fh:
            bruto = fh.read()
        novo, fusoes = svc_ooxml.fundir_runs_identicos(bruto, dialeto)
        if not fusoes:
            return 0
        with open(caminho_abs, "wb") as fh:
            fh.write(novo)
        return fusoes
    except Exception:  # pragma: no cover - extra nunca derruba a revisao
        logger.exception(
            "%s: falha ao fundir runs; segue com o arquivo original.",
            caminho_rel,
        )
        return 0


def _extrair_de_pptx_slide(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """Texto revisavel de um slide do PPTX (`ppt/slides/slideN.xml`)."""
    return _extrair_texto_ooxml(caminho_abs, caminho_rel, _RE_PPTX_TEXTO, "slide")


def _extrair_de_docx_documento(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """Texto revisavel do corpo do DOCX (`word/document.xml`)."""
    return _extrair_texto_ooxml(caminho_abs, caminho_rel, _RE_DOCX_TEXTO, "paragrafo")


def _extrair_de_traducao_storyline(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """
    Extrai SO a coluna `Translation` de um export de traducao do Storyline.

    As outras tres colunas nao sao revisaveis, e duas delas sao perigosas:

        ID          -> o Storyline usa para casar cada texto na reimportacao;
                       reescrever perde o ajuste inteiro
        Type        -> nome do objeto no editor ("Text Box 1")
        Source Text -> o original, que e a base de comparacao de quem revisa

    Medido no arquivo real (54 slides): revisar tudo dava 1.447 textos
    distintos, dos quais 675 eram IDs curtos e 189 UUIDs. So a coluna certa
    corta esse ruido e, ao mesmo tempo, garante que o ajuste cai onde o
    Storyline vai le-lo.

    A ancora continua sendo o mesmo intervalo bruto do resto do sistema — o
    filtro decide QUAIS `<w:t>` entram, nao muda como se escreve neles.
    """
    # Leitura que casa com a escrita (ver `_ler_para_ancora`): modo texto
    # converteria CRLF e deslocaria toda ancora deste arquivo.
    bruto = _ler_para_ancora(caminho_abs)

    fragmentos: list[dict] = []
    for ini_bruto, fim_bruto, tela in svc_traducao.intervalos_da_coluna_traducao(bruto):
        cru = bruto[ini_bruto:fim_bruto]
        texto = cru.strip()
        if not texto:
            continue
        desloc = len(cru) - len(cru.lstrip())
        ini = ini_bruto + desloc
        fragmentos.append(
            {
                "arquivo": caminho_rel,
                "texto": texto,
                "tipo": "ooxml",
                "elemento": "traducao",
                # Nome da tela do curso (2026-08-02). Antes era None, e por isso
                # a coluna "Tela" do relatorio ficava vazia: num documento de
                # 1.442 linhas, o apontamento nao dizia a que tela pertencia.
                "tela": tela or None,
                "ancora": ancora_span(ini, ini + len(texto), COD_TEXTO_HTML),
            }
        )
    return fragmentos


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
        # Export de traducao do Storyline (Fase 2) tem caminho proprio: so a
        # coluna `Translation` e revisavel. Um DOCX comum segue como sempre.
        if svc_traducao.e_traducao_storyline(pasta_raiz):
            logger.info("DOCX reconhecido como export de traducao do Storyline.")
            return _extrair_de_traducao_storyline(caminho_abs, caminho_rel)
        return _extrair_de_docx_documento(caminho_abs, caminho_rel)
    except Exception:
        logger.exception("Erro ao extrair textos de '%s'; pulando.", caminho_rel)
        return []


# ---------------------------------------------------------------------------
# 3-4. Varredura da pasta extraida
# ---------------------------------------------------------------------------
def _ler_para_ancora(caminho_abs: str) -> str:
    """
    Le um arquivo como texto de forma que as POSICOES batam com a escrita.

    Obrigatoria em todo extrator que grava ancora por intervalo.

    O motivo e um defeito real, encontrado em 2026-08-01 num PPTX da CAIXA:
    `open(caminho, "r", encoding="utf-8")` abre em modo TEXTO, e no Windows o
    modo texto converte `\\r\\n` em `\\n`. Cada quebra CRLF antes do trecho
    encurta o conteudo em um caractere. `pacote.py` grava lendo em modo
    BINARIO, que preserva o `\\r\\n` — entao as duas leituras discordam, e a
    discordancia CRESCE ao longo do arquivo.

    O sintoma na tela era este, e nao um erro:

        esperado  'Cada um desses clientes possui necessida'
        encontrado '>Cada um desses clientes possui necessid'

    A conferencia byte a byte da ancoragem pegou tudo e recusou os ajustes —
    fez o que devia. Mas o resultado pratico era um pacote que nunca gerava,
    num arquivo que so tem CRLF por ter sido salvo no Windows.

    Ler em binario e decodificar deixa as duas pontas com o MESMO texto.
    """
    with open(caminho_abs, "rb") as f:
        return f.read().decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Analise visual das telas (Fase 2)
# ---------------------------------------------------------------------------
# DESLIGADA por padrao. Analisar 173 telas custa varias vezes uma revisao de
# texto, e ninguem deve descobrir isso pela fatura: quem quiser, liga.
_IA_VISUAL_ATIVA: bool = os.getenv("IA_VISUAL_ATIVA", "").strip().lower() in (
    "1", "true", "sim",
)

# Teto de telas por revisao. Mesma logica do teto de lotes do texto: um curso
# grande geraria dezenas de chamadas com imagem, que sao as mais caras do
# sistema. Ao exceder, analisa o inicio e diz que foi parcial.
_MAX_TELAS_VISUAL: int = int(os.getenv("IA_VISUAL_MAX_TELAS", "60"))


def _converter_achado_visual(
    achado: dict, telas_do_lote: "list[svc_ia.Tela] | None" = None
) -> dict:
    """
    Traduz um achado visual para o formato de apontamento que o resto do
    sistema ja grava — o mesmo caminho de `marca.py` e `integridade.py`.

    Escopo `Visual` e `objetivo=False` nao sao decoracao: sao o que impede
    este apontamento de ser escrito automaticamente no pacote. Corrigir
    layout exige mexer em CSS ou reposicionar elemento no editor, e nenhuma
    das duas coisas se faz reescrevendo um texto.
    """
    tela = (achado.get("tela") or "").strip() or "(tela nao identificada)"

    # A referencia do print vem da TELA QUE A IA OLHOU, casada dentro do lote —
    # nao de um mapa por nome. Com nomes repetidos (173 telas, 73 nomes no
    # material real) o mapa devolvia o print de uma homonima em 37 dos 49
    # achados. Aqui a tela e o objeto que carregava a imagem enviada: nao ha
    # como confundir.
    #
    # Se nao casar (a IA reescreveu o rotulo), fica vazio e a persistencia cai
    # no mapa por nome, que e o comportamento anterior — pior que exato, melhor
    # que nada. Lote de UMA tela nao precisa casar: e ela.
    ref = ""
    for t in (telas_do_lote or []):
        if t.identificador == tela:
            ref = t.captura_ref
            break
    else:
        if telas_do_lote and len(telas_do_lote) == 1:
            ref = telas_do_lote[0].captura_ref

    onde = (achado.get("onde") or "").strip()
    problema = (achado.get("problema") or "").strip()
    justificativa = (achado.get("justificativa") or "").strip()

    detalhe = f"{problema} ({onde})" if onde else problema
    return {
        # O "arquivo" de um achado visual e a TELA: e assim que o revisor a
        # localiza, e nao ha caminho de arquivo que faca sentido aqui.
        "arquivo": tela,
        # E a tela vai TAMBEM neste campo, que e o que alimenta `tela_estimada`
        # e a busca do print em `capturas` na persistencia. Sem ele, o achado
        # visual chegava a tela sem dizer onde estava e sem botao de print —
        # medido na #43: 49 de 49 sem nenhum dos dois (2026-08-05).
        "tela": tela,
        # Vazio = "resolva pelo mapa de nomes", que e o caminho antigo.
        "captura_ref": ref,
        "trecho_original": "",
        "sugestao": "",
        "justificativa": (
            f"{detalhe}. {justificativa} Analise VISUAL da captura de tela: "
            "aponta o que se ve na imagem, e nao substitui a revisao do texto."
        ).strip(),
        "categoria": CategoriaApontamento.QUALIDADE_INSTRUCIONAL.value,
        "severidade": achado.get("severidade") or SeveridadeApontamento.MEDIA.value,
        "objetivo": False,
        "regra_origem": "",
        "escopo": EscopoApontamento.VISUAL.value,
    }


def _identificador_unico(nome: str, vistos: dict[str, int]) -> str:
    """
    Nome de tela que identifica UMA tela, numerando as homonimas.

    Medido no material real (revisao #43, `Textos.docx` de 187 telas): 173 telas
    com print e apenas **73 nomes distintos**. Onze nomes cobrem 111 telas, e o
    campeao — `Slide Layer: dica` — aparece **20 vezes**. O Storyline nomeia as
    camadas de quiz de forma genérica, e o mesmo rotulo se repete em cada slide.

    Isso quebrava duas coisas ao mesmo tempo:

    1. **O print.** A referencia era buscada num mapa `{nome: membro}`, que so
       guarda a PRIMEIRA tela de cada nome — entao 37 dos 49 achados visuais da
       #43 apontariam para a imagem de outra tela homonima, e o revisor
       conferiria o achado olhando a tela errada.
    2. **A localizacao.** Vinte apontamentos dizendo `Slide Layer: dica` nao
       dizem a qual dos vinte slides se referem. Numerar resolve para o revisor
       tambem, e e por isso que o sufixo aparece no rotulo em vez de ficar num
       campo interno.

    O primeiro de cada nome fica **intocado** — `1.5 Missão` continua
    `1.5 Missão`. So a repeticao ganha sufixo, entao material sem homonimo sai
    exatamente como antes.
    """
    limpo = (nome or "").strip() or "(tela sem nome)"
    vistos[limpo] = vistos.get(limpo, 0) + 1
    if vistos[limpo] == 1:
        return limpo
    return f"{limpo} ({vistos[limpo]})"


def _montar_telas(
    pasta_extracao: str, formato: str, revisao_id: int,
    execucao: dict | None = None,
) -> "list[svc_ia.Tela]":
    """
    As telas deste material, venham de onde vierem.

    Duas origens, nesta ordem de preferencia:

    1. **Capturas que o material JA TRAZ.** O export de traducao do Storyline
       inclui um print de cada tela, gerado pelo proprio Storyline, em
       1920x1080 e no estado real montado pelo autor. Nenhuma renderizacao
       nossa chega perto disso — e a origem preferencial sempre que existir.

    2. **Renderizacao do pacote.** Para curso publicado (SCORM, `.zip` de web,
       curso baixado por endereco), abre-se o pacote num navegador headless e
       captura-se cada tela. Medido em curso real: 67 telas em 122 s.

    Formatos sem tela nenhuma (PPTX, DOCX comum, `.srt`) devolvem lista vazia,
    e o worker simplesmente nao chama a IA — a caixa "Telas" marcada nesses
    casos nao custa nada e o relatorio declara que nao havia o que olhar.

    Nunca derruba a revisao: falha aqui vira lista vazia com log.

    `execucao` (P0.2, 2026-08-28) e um dicionario que esta funcao PREENCHE com
    o que aconteceu: se o formato era aplicavel, de onde as telas viriam,
    quantas foram encontradas e — quando nao houve nenhuma — POR QUE. Ate aqui
    esse "por que" so existia no log do worker, e a cobertura declarava "telas
    renderizadas" a partir da CAIXA MARCADA no envio. Ou seja: navegador
    ausente, renderizacao vazia e captura falhando produziam a mesma frase que
    uma analise bem-sucedida.

    Preenche um dicionario em vez de devolver um segundo valor de proposito:
    quem so quer as telas continua chamando como antes, e as chamadas
    existentes (inclusive nos testes) nao mudam de forma.
    """
    def anotar(**kv) -> None:
        if execucao is not None:
            execucao.update(kv)

    anotar(aplicavel_ao_formato=True, origem=None, encontradas=0, motivo=None)

    # Formatos que NUNCA geram tela nesta versao (P0.3). A lista mora em
    # `services/visual.py` e e a MESMA que a tela recebe pelo endpoint de
    # capacidades — sem isso seriam duas listas, e duas listas divergem em
    # silencio (a licao das abas de entrada, no `testar_visual`).
    #
    # O `return` aqui e redundante com o fluxo abaixo, que ja cairia em lista
    # vazia para pptx e srt. Ele existe para tornar a decisao EXPLICITA e
    # ligada a lista: sem ele, alguem que acrescentasse `.pptx` a
    # `EXTENSOES_SEM_ANALISE_VISUAL` mudaria a tela e nao mudaria o worker.
    if not svc_visual.formato_tem_analise_visual(formato):
        logger.info(
            "Revisao %s: formato %s nao tem analise de telas nesta versao; "
            "nenhuma imagem sera enviada a IA.", revisao_id, formato,
        )
        anotar(
            aplicavel_ao_formato=False,
            motivo=svc_visual.aviso_do_formato(formato)
            or "este formato nao tem analise de telas nesta versao",
        )
        return []

    # --- 1. Capturas que vieram no proprio material ----------------------
    if formato == "docx":
        try:
            telas_doc = [
                t for t in svc_traducao.ler_telas(pasta_extracao) if t.tem_imagem
            ]
        except Exception as e:  # pragma: no cover - extra nunca derruba
            logger.exception("Revisao %s: falha ao ler as telas do DOCX.", revisao_id)
            anotar(origem="docx-traducao", motivo=(
                f"falha ao ler as telas do Word: {type(e).__name__}"))
            return []
        if not telas_doc:
            anotar(origem="docx-traducao", motivo=(
                "este Word nao traz prints — analise de telas so funciona no "
                "arquivo de exportacao de traducao do Storyline"))
            return []
        telas: list[svc_ia.Tela] = []
        antes = depois = 0
        # Contador de nomes repetidos — ver `_identificador_unico`. O Storyline
        # nomeia camada de quiz genericamente, e no material real "Slide Layer:
        # dica" aparece 20 vezes.
        vistos: dict[str, int] = {}
        for t in telas_doc:
            # `with`: sem ele sao 173 descritores abertos ate o coletor passar.
            with open(t.caminho_imagem, "rb") as fh:
                dados = fh.read()
            antes += len(dados)
            # Reduz para `IA_VISUAL_LARGURA_MAX` ANTES de enviar: o custo de
            # token e por resolucao, e os prints do Storyline sao 1920x1080
            # (6 blocos de 768 = 1.548 tokens cada). Em 1280x720 sao 2 blocos.
            dados, mime = svc_imagem.preparar(dados, t.mime)
            depois += len(dados)
            telas.append(svc_ia.Tela(
                identificador=_identificador_unico(t.nome, vistos),
                imagem=dados, mime=mime,
                textos=tuple(t.textos),
                # A referencia do print vem JUNTO da tela, e nao e mais buscada
                # por nome no mapa (2026-08-05). Medido no material real: 173
                # telas com print e so **73 nomes distintos** — 11 nomes cobrem
                # 111 telas. Resolver por nome fazia **37 dos 49** achados
                # visuais da revisao #43 apontarem para o print de uma tela
                # HOMONIMA, e o revisor conferiria o achado olhando outra tela.
                captura_ref=t.membro,
            ))
        logger.info(
            "Revisao %s: %d tela(s) com print no proprio material "
            "(%.1f MB -> %.1f MB depois do preparo).",
            revisao_id, len(telas), antes / 1048576, depois / 1048576,
        )
        anotar(origem="docx-traducao", encontradas=len(telas))
        return telas

    # --- 2. Renderizacao do pacote ---------------------------------------
    if formato not in ("zip", "html"):
        # PPTX, DOCX comum e SRT nao tem tela para renderizar. Nao ha
        # renderizador de PowerPoint no projeto, e legenda nao e tela.
        logger.info(
            "Revisao %s: formato %s nao tem tela para analisar; a analise "
            "visual foi pedida e nao se aplica aqui.", revisao_id, formato,
        )
        anotar(aplicavel_ao_formato=False,
               motivo="este formato nao tem tela para renderizar")
        return []

    if not svc_render.disponivel():
        logger.warning(
            "Revisao %s: analise de telas pedida, mas nao ha navegador nesta "
            "maquina para renderizar o curso. O relatorio segue sem ela.",
            revisao_id,
        )
        # ESTE e o caso que motivou o P0.2. Ate 2026-08-28 a cobertura dizia
        # "As telas do curso, renderizadas em navegador" por causa da caixa
        # marcada no envio — mesmo aqui, com zero tela e nenhum navegador na
        # maquina. Agora o motivo fica REGISTRADO e a tela o declara.
        anotar(origem="renderizacao", navegador="ausente", motivo=(
            "nao ha navegador nesta instalacao para renderizar o curso, "
            "entao nenhuma tela foi capturada nem analisada"))
        return []

    try:
        # Sinal de vida por tela (ROB-4): capturar 60 telas leva minutos, e sem
        # isto a revisao ficaria silenciosa o tempo todo — o watchdog acusaria de
        # travada exatamente quem esta trabalhando.
        capturas = svc_render.renderizar_pacote(
            pasta_extracao, _MAX_TELAS_VISUAL,
            ao_capturar=lambda i, total, rotulo: definir_detalhe(
                revisao_id, f"Abrindo as telas do curso: {i} de {total}"
            ),
        )
    except Exception as e:  # pragma: no cover - extra nunca derruba
        logger.exception(
            "Revisao %s: falha ao renderizar as telas do pacote.", revisao_id
        )
        anotar(origem="renderizacao", navegador="disponivel", motivo=(
            f"a renderizacao do curso falhou ({type(e).__name__}), entao "
            "nenhuma tela foi capturada nem analisada"))
        return []

    logger.info("Revisao %s: %d tela(s) renderizada(s) do pacote.",
                revisao_id, len(capturas))
    anotar(origem="renderizacao", navegador="disponivel",
           renderizadas=len(capturas))
    if not capturas:
        # Navegador presente, renderizacao sem erro, ZERO tela. Acontece com
        # curso que so navega por interacao. Sem esta linha o caso ficaria
        # indistinguivel de "analisamos e nao achamos nada".
        anotar(motivo=(
            "o navegador abriu o curso e nenhuma tela pode ser capturada — "
            "cursos que so avancam por interacao do aluno nao sao percorridos "
            "pela captura"))

    # As capturas sao GUARDADAS em disco desde 2026-08-05, e isso conserta uma
    # capacidade que nunca existiu para SCORM: o renderizador capturava, mandava
    # para a IA e **descartava a imagem**. Efeito medido na revisao #42 (SCORM
    # real): 7 achados visuais legitimos — "contraste extremamente baixo no
    # botao", "botao sobreposto ao losango azul" — e ZERO print para o revisor
    # olhar, nem na tela nem no relatorio. Um achado sobre a imagem sem a
    # imagem e inacionavel.
    #
    # Por que aqui pode copiar e no DOCX nao: sao ~150 KB por tela em JPEG
    # reduzido (2,5 a 10 MB por revisao), contra os 150 MB dos 173 prints PNG
    # do Storyline — que continuam sendo lidos do container sob demanda. E aqui
    # nao ha alternativa: a imagem renderizada nao existe em lugar nenhum senao
    # na memoria do worker.
    pasta_capturas = os.path.join(SCORM_TEMP_DIR, f"capturas_{revisao_id}")
    telas: list[svc_ia.Tela] = []
    for indice, (rotulo, jpeg) in enumerate(capturas, start=1):
        # Preparo antes de tudo: a imagem que a IA analisa e a MESMA que o
        # revisor ve. Guardar a grande e mandar a pequena faria o revisor
        # conferir um achado sobre uma imagem que o modelo nao olhou.
        jpeg, _ = svc_imagem.preparar(jpeg, "image/jpeg")
        ref = ""
        try:
            os.makedirs(pasta_capturas, exist_ok=True)
            # Nome derivado do INDICE, nao do rotulo: rotulo vem do pacote do
            # cliente e iria para o sistema de arquivos.
            nome = f"tela-{indice:03d}.jpg"
            with open(os.path.join(pasta_capturas, nome), "wb") as fh:
                fh.write(jpeg)
            # Prefixo que distingue as duas origens de `captura_ref`: membro de
            # container (DOCX) x arquivo salvo por nos. A rota le o prefixo para
            # saber onde procurar, e a trava contra travessia de caminho segue
            # sendo a mesma — a ref tem de estar gravada nesta revisao.
            ref = f"{PREFIXO_CAPTURA_SALVA}{nome}"
        except OSError:
            # Sem print o achado ainda vale; sem revisao nao ha nada. Segue.
            logger.warning(
                "Revisao %s: nao foi possivel guardar a captura da tela %r; o "
                "achado visual dela vai sair sem print.", revisao_id, rotulo,
                exc_info=True,
            )
        telas.append(svc_ia.Tela(
            identificador=rotulo, imagem=jpeg, mime="image/jpeg",
            captura_ref=ref,
        ))
    anotar(encontradas=len(telas))
    return telas


def _analisar_telas_por_ia(
    telas: "list[svc_ia.Tela]",
    revisao_id: int,
    ao_consumir=None,
    execucao: dict | None = None,
) -> tuple[list[dict], bool]:
    """
    Roda a analise visual em lotes e devolve (apontamentos, parcial).

    `execucao` (P0.2) e preenchido com o que DE FATO aconteceu: quantas telas
    foram enviadas, quantas ficaram de fora pelo teto, quantos lotes rodaram e
    quantos se perderam. Ate 2026-08-28 nada disso saia daqui, e a cobertura
    declarava a analise a partir da caixa marcada no envio.

    A orquestracao fica AQUI, e nao na camada de provedor, pela mesma razao
    dos lotes de texto: quem decide tamanho de lote e teto e o worker; o
    provedor so sabe falar com um fornecedor.

    **Paralelo desde 2026-08-05, e a medicao que o comentario anterior pedia
    chegou pelo pior caminho.** Este bloco dizia "sequencial de proposito (...)
    se virar gargalo, medir antes de paralelizar". Virou: a revisao #43
    (`Textos.docx`, 173 telas, texto+telas+parecer) levou **55 min 43 s**, com
    ~44 chamadas visuais em fila indiana enquanto os 6 lotes de texto corriam
    juntos no pool ao lado. Passou dos 45 min do watchdog e foi declarada
    abandonada no meio do proprio trabalho.

    O paralelismo visual e MENOR que o de texto (`IA_VISUAL_PARALELISMO`,
    padrao 4, contra 6) e isso e deliberado: a preocupacao registrada antes —
    varias imagens em base64 ao mesmo tempo — e real, so nao justificava fila
    de um. Com 4 lotes de 4 telas ha 16 imagens em voo, nao 173.

    Os achados sao remontados na ORDEM DOS LOTES, nao na ordem de chegada: o
    relatorio nao pode mudar de ordem entre duas execucoes iguais, senao
    comparar duas revisoes do mesmo material deixa de ser possivel.
    """
    def anotar(**kv) -> None:
        if execucao is not None:
            execucao.update(kv)

    if not telas:
        anotar(enviadas=0, analisadas=0, lotes=0, lotes_perdidos=0,
               descartadas_por_teto=0)
        return [], False

    parcial = len(telas) > _MAX_TELAS_VISUAL
    descartadas = max(0, len(telas) - _MAX_TELAS_VISUAL)
    if parcial:
        logger.warning(
            "Revisao %s: %d telas excedem o teto de %d; analisando as primeiras.",
            revisao_id, len(telas), _MAX_TELAS_VISUAL,
        )
        telas = telas[:_MAX_TELAS_VISUAL]
    anotar(descartadas_por_teto=descartadas, teto=_MAX_TELAS_VISUAL)

    # CFG-1: a analise de TELAS tem provedor e modelo proprios, e eles podem
    # ser diferentes dos do texto — imagem custa outra ordem de token, e o
    # responsavel pediu explicitamente para poder escolher separado.
    provedor_nome, modelo = svc_config_ia.resolver(svc_config_ia.TIPO_VISUAL)
    apontamentos: list[dict] = []

    passo = svc_ia.TELAS_POR_CHAMADA
    lotes = [telas[i:i + passo] for i in range(0, len(telas), passo)]
    total_lotes = len(lotes)
    anotar(enviadas=len(telas), lotes=total_lotes, lotes_perdidos=0,
           analisadas=0)
    perdidos = 0
    concluidos = 0
    trava = threading.Lock()
    cancelada = False

    with svc_ia.criar_provedor(provedor_nome, modelo) as provedor:
        try:
            def executar(item: tuple[int, list]) -> list[dict]:
                numero, lote = item
                # Verificacao no INICIO da thread, nao no envio: as tarefas sao
                # enfileiradas de uma vez e so `_PARALELISMO_VISUAL` correm
                # juntas. Quem ainda espera ve o cancelamento ao acordar e
                # desiste sem gastar — e por isso que cancelar economiza.
                _abortar_se_cancelada(revisao_id, f"antes do lote visual {numero}")
                achados = provedor.analisar_telas(
                    _montar_system_prompt_visual(), lote, numero
                )
                nonlocal concluidos
                with trava:
                    concluidos += 1
                    # Detalhe por LOTE, nao uma vez para a etapa inteira (ROB-4).
                    # Antes, "Analisando as telas" era gravado uma unica vez para
                    # uma etapa que em 173 telas leva minutos: quem olhava a tela
                    # nao distinguia "trabalhando" de "travada", e o watchdog
                    # acusaria a revisao mais ocupada do sistema.
                    definir_detalhe(
                        revisao_id,
                        f"Analisando telas: lote {concluidos} de {total_lotes}",
                    )
                return [_converter_achado_visual(a, lote) for a in achados]

            resultados: dict[int, list[dict]] = {}
            with ThreadPoolExecutor(max_workers=_PARALELISMO_VISUAL) as pool:
                futuros = {
                    pool.submit(executar, (i + 1, lote)): i + 1
                    for i, lote in enumerate(lotes)
                }
                for futuro, numero in futuros.items():
                    try:
                        resultados[numero] = futuro.result()
                    except RevisaoCancelada:
                        # Antes de `Exception`, senao o cancelamento contaria
                        # como lote perdido e a revisao viraria PARCIAL.
                        cancelada = True
                    except Exception as e:
                        # UM lote que falha nao pode levar junto os que ja foram
                        # pagos. Medido na revisao #40 (2026-08-02): seis lotes
                        # completaram, produziram 14 achados e custaram US$ 0,17;
                        # o setimo levou um HTTP 503 transiente do fornecedor e a
                        # excecao subiu ate o `except` do worker, que descartou a
                        # analise visual INTEIRA. O dinheiro tinha sido gasto e o
                        # resultado foi para o lixo.
                        #
                        # Perder um lote vira `parcial=True`, que a tela ja sabe
                        # declarar — mesma regra do texto: relatorio parcial
                        # existe e vale; relatorio nenhum, nao.
                        parcial = True
                        perdidos += 1
                        logger.warning(
                            "Revisao %s: lote visual %d falhou (%s). Os demais "
                            "lotes sao mantidos e a revisao segue como parcial.",
                            revisao_id, numero, e,
                        )

            if cancelada:
                # Levantado depois do pool para nenhuma thread ficar orfa.
                raise RevisaoCancelada(
                    f"Revisao {revisao_id} cancelada durante a analise visual."
                )

            for numero in sorted(resultados):
                apontamentos.extend(resultados[numero])
            # Telas ANALISADAS = as dos lotes que responderam. Diferente de
            # "enviadas": um lote perdido levou as telas dele junto, e contar
            # as duas coisas como a mesma esconderia exatamente a perda.
            anotar(
                lotes_perdidos=perdidos,
                analisadas=sum(len(lotes[n - 1]) for n in resultados),
                achados=len(apontamentos),
            )
        finally:
            # Mesmo tratamento do texto (P0.12): o que ja foi consumido conta,
            # inclusive quando a revisao falha ou e cancelada no meio — aquelas
            # chamadas foram pagas do mesmo jeito.
            if ao_consumir is not None:
                ao_consumir(provedor_nome, modelo, provedor.uso)

    return apontamentos, parcial


def _desfecho_visual(execucao: dict) -> tuple[str, str | None]:
    """
    Traduz o registro da execucao visual (P0.2) num desfecho de escopo.

    Le o MESMO dicionario que a cobertura ja consome — nao um segundo registro
    paralelo, que divergiria em silencio.

    `analisadas == 0` e FALHOU e nao "concluido sem achados": a diferenca entre
    "olhamos e esta bom" e "nao olhamos" e a razao de todo este item existir.
    """
    if not execucao.get("pedido"):
        return svc_escopos.NAO_PEDIDO, None
    if execucao.get("aplicavel_ao_formato") is False:
        return svc_escopos.NAO_APLICAVEL, execucao.get("motivo")

    analisadas = int(execucao.get("analisadas") or 0)
    if not analisadas:
        return svc_escopos.FALHOU, execucao.get("motivo")

    perdidos = int(execucao.get("lotes_perdidos") or 0)
    descartadas = int(execucao.get("descartadas_por_teto") or 0)
    if perdidos or descartadas:
        partes = []
        if perdidos:
            partes.append(f"{perdidos} lote(s) de telas falharam")
        if descartadas:
            partes.append(f"{descartadas} tela(s) ficaram de fora pelo teto")
        return svc_escopos.PARCIAL, "; ".join(partes) + "."
    return svc_escopos.CONCLUIDO, None


def _montar_system_prompt_visual() -> str:
    """
    System prompt da analise visual.

    Separado do prompt de texto de proposito: aquele esta travado byte a byte
    por teste na CI, porque muda-lo invalidaria a comparabilidade de todo o
    historico de medicao do projeto. A analise visual e uma tarefa nova, com
    historico proprio a comecar.
    """
    return (
        "Voce revisa a APARENCIA de telas de curso de e-learning corporativo "
        "em portugues do Brasil.\n\n"
        "Seu trabalho e olhar a captura de cada tela e encontrar o que "
        "prejudica o aluno. Voce NAO revisa redacao: outra etapa ja faz isso, "
        "e repetir aqui polui o relatorio.\n\n"
        "Seja conservador. Um relatorio barulhento faz o revisor ignorar a "
        "secao inteira, e secao ignorada e pior que secao ausente — da a "
        "impressao de que alguem conferiu."
    )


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
    if formato == "srt":
        return _varrer_srt(pasta_raiz)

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

# --- Revisao DUPLA (decisao do responsavel, 2026-08-28) ---------------------
# Cada lote de texto vai a IA DUAS vezes, de forma independente, e os
# apontamentos das duas passadas sao UNIDOS. Nao e opcao de quem envia: e o
# padrao do sistema, e a tela nao pergunta.
#
# O que a duplicacao compra esta medido neste projeto, nao suposto: a v3.6
# mediu que **27% dos casos perdidos mudam entre execucoes IDENTICAS** (mesmo
# pacote, mesmo prompt, mesmo modelo), e o controle do MED-9 variou 8,7 pontos
# de recall entre duas rodadas iguais. Ou seja: a IA nao perde sempre o mesmo
# erro, e a segunda passada nao e redundante — ela pega outra fatia.
#
# Escolha do responsavel entre as tres alternativas apresentadas: MESMO
# provedor duas vezes, e nao dois provedores diferentes. O motivo pesou a
# v4.3: a OpenAI e a unica que produz `objetivo_indevido` (3 em 2 execucoes),
# e apontamento que nasce auto-aplicavel por engano e ESCRITO no pacote do
# cliente.
#
# Lido a CADA tarefa, como o provedor (CFG-1) e a versao do prompt (PRO-1) —
# nao no import: mudar o numero nao exige reiniciar o worker, e voltar a uma
# passada e uma palavra. NAO e um botao para quem envia; e a alavanca de quem
# opera, e existe por dois motivos concretos: o Sonnet 5 sobe de US$ 2/10 para
# US$ 3/15 em 01/09/2026 (documentado no RESUMO-E-CUSTOS), e comparar uma
# passada com duas exige poder rodar as duas configuracoes.
_PASSADAS_TEXTO_PADRAO = 2
# Teto proprio, e ele nao e burocracia: `IA_PASSADAS_TEXTO=20` digitado por
# engano multiplicaria a fatura por 20 em silencio. Tres e o maximo que faz
# sentido defender — acima disso o ganho por passada cai e o custo nao.
_PASSADAS_TEXTO_MAX = 3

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

# Lotes VISUAIS simultaneos. Menor que o de texto de proposito: cada lote leva
# `IA_VISUAL_TELAS_POR_CHAMADA` imagens em base64, entao o pico de memoria
# cresce com os dois numeros multiplicados (4 x 4 = 16 imagens em voo).
# Ate 2026-08-05 a analise visual era uma fila de um, e a revisao #43 levou
# 55 min — mais que o teto de abandono do watchdog, que a matou trabalhando.
#
# Padrao subiu de 4 para 6 no mesmo dia, a pedido do responsavel ("a analise
# visual sera rotina"): iguala o paralelismo do texto e leva os ~44 lotes de um
# curso de 173 telas de 11 rodadas para 8. Se o fornecedor comecar a devolver
# 429, o numero desce por variavel de ambiente, sem tocar codigo.
_PARALELISMO_VISUAL: int = max(1, int(os.getenv("IA_VISUAL_PARALELISMO", "6")))

# O teto de saida por chamada (`MAX_TOKENS_IA`) e o SCHEMA da resposta
# (`SCHEMA_APONTAMENTOS`) sairam daqui no P7.1: sao contrato de chamada de
# IA e vivem em `app/services/ia.py`, onde cada provedor traduz o schema
# para o seu dialeto (o `responseSchema` do gemini, por exemplo, nao aceita
# `additionalProperties`). Os valores nao mudaram.


# ---------------------------------------------------------------------------
# Regras de estilo do cliente/projeto (RF-011 a RF-014) — P1.5 fatia 1
# ---------------------------------------------------------------------------
# A precedencia de regras (`_NOME_NIVEL`, `_nivel_regra`,
# `_obter_regras_ativas`) mora em `app/services/regras.py` desde o P1.6
# fatia 3 — ver o import no topo. A tela de cadastro e o worker precisam
# concordar sobre qual regra vence; duas copias divergiriam em silencio.

# `_obter_criterios_ativos` mora em `app/services/criterios.py` desde o
# P1.6 fatia 4 (ver o import no topo) — mesma razao da precedencia de
# regras: tela e prompt precisam concordar sobre o que vale.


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

    `ativas` None = nao configurado, todas ligadas. O ultimo item recebe "."
    e os demais ";" — assim o bloco fecha certo mesmo quando a ultima
    categoria da lista foi desligada.

    LISTA VAZIA nao chega aqui (P0.1, 2026-09-01): ela significa "nenhuma
    categoria de IA neste alvo", e nesse caso o worker nem monta prompt — a
    revisao de texto por IA e PULADA, em vez de pagar uma chamada cujo
    resultado seria inteiramente descartado pelo filtro.

    A precondicao e VERIFICADA (e nao assumida) para que um caminho futuro que
    chegue aqui com `[]` falhe alto, em vez de reintroduzir em silencio o
    "vazio = todas" que este item veio fechar. `ValueError` e nao `assert`:
    `python -O` remove assert, e esta funcao roda em producao.
    """
    if ativas is not None and not ativas:
        raise ValueError(
            "categorias_ativas=[] significa 'nenhuma categoria': a revisao de "
            "texto por IA nao deve ser montada nesse caso"
        )
    selecionadas = [
        texto for cat, texto in _CATEGORIAS_QUALIDADE
        if not ativas or cat.value in ativas
    ]
    if not selecionadas:
        # Lista NAO VAZIA que nao casa com nenhuma categoria conhecida e erro
        # de cadastro (nome invalido, ou valor gravado antes do validador da
        # API), nao pedido legitimo — e continua caindo no padrao. E um caso
        # diferente da lista vazia, que agora e uma escolha explicita e nem
        # chega ate aqui.
        logger.warning(
            "Nenhuma das categorias configuradas para este projeto e "
            "reconhecida (%s); usando a lista completa. Verifique o cadastro.",
            ativas,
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


def _montar_system_prompt(regras: list[dict], criterios: dict | None = None,
                          versao: str | None = None) -> str:
    """
    Monta o system prompt do auditor linguistico, na versao pedida.

    O prompt e ESTAVEL dentro de uma mesma revisao (as regras nao mudam
    entre lotes) — por isso recebe `cache_control` na chamada: do segundo
    lote em diante, o prefixo e servido do cache da API (~10% do custo).

    O TEXTO mora em `app/services/prompts.py` desde 2026-08-12, versionado: o v1
    esta preservado byte a byte (e continua sendo o padrao) e o v2 existe ao
    lado, escolhido explicitamente. Esta funcao continua responsavel pela
    FORMATACAO de regras, categorias e criterios, que nao mudou de lugar — foi
    o que permitiu versionar o texto sem tocar em mais nada.

    `versao=None` resolve pela configuracao (`IA_PROMPT_VERSAO`), lida em tempo
    de chamada e nao no import: trocar a versao nao exige reiniciar o worker, e
    o rollback e uma palavra na configuracao.
    """
    regras_formatadas = "\n".join(
        f"- [{r['tipo']}] '{r['termo']}' -> recomendado: '{r['recomendacao']}' "
        f"(severidade: {r['severidade']})"
        for r in regras
    ) or "- (nenhuma regra especifica cadastrada para este projeto)"

    criterios = criterios or {}
    categorias_formatadas = _formatar_categorias(criterios.get("categorias_ativas"))
    bloco_criterios = _formatar_criterios(criterios)

    if versao is None:
        versao = svc_prompts.normalizar(os.getenv("IA_PROMPT_VERSAO"))

    return svc_prompts.montar(
        versao,
        regras_formatadas=regras_formatadas,
        categorias_formatadas=categorias_formatadas,
        bloco_criterios=bloco_criterios,
    )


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


def _passadas_de_texto() -> int:
    """
    Quantas passadas independentes a revisao de texto faz (padrao: 2).

    Assimetrica de proposito, como o MOD-1 e o M19: **ausencia e estado
    legitimo** (ninguem configurou, vale o padrao da casa) e **valor errado e
    engano que precisa aparecer**. Um `IA_PASSADAS_TEXTO=0` ou `=dois` cair no
    padrao em silencio esconderia justamente o caso em que quem operou pensou
    ter mudado o comportamento e nao mudou; e um `=20` custaria 20 vezes a
    revisao antes de alguem olhar a fatura.

    Levanta ANTES da primeira chamada paga — a mesma regra do PRO-1 para
    versao de prompt inexistente: falha a revisao em vez de adivinhar.
    """
    bruto = os.getenv("IA_PASSADAS_TEXTO")
    if bruto is None or bruto.strip() == "":
        return _PASSADAS_TEXTO_PADRAO
    try:
        valor = int(bruto.strip())
    except ValueError:
        raise ErroProcessamento(
            f"IA_PASSADAS_TEXTO={bruto!r} nao e um numero. Use um valor entre "
            f"1 e {_PASSADAS_TEXTO_MAX}, ou remova a variavel para usar o "
            f"padrao ({_PASSADAS_TEXTO_PADRAO} passadas)."
        ) from None
    if not 1 <= valor <= _PASSADAS_TEXTO_MAX:
        raise ErroProcessamento(
            f"IA_PASSADAS_TEXTO={valor} esta fora da faixa aceita (1 a "
            f"{_PASSADAS_TEXTO_MAX}). Cada passada multiplica o custo da "
            f"revisao de texto."
        )
    return valor


def _unir_passadas(passadas: list[list[dict]]) -> tuple[list[dict], dict]:
    """
    Une os apontamentos das passadas, colapsando o que elas disseram IGUAL.

    A chave e a MESMA de `_chave_grupo` — categoria + trecho + sugestao,
    normalizados —, e essa escolha e o centro da funcao. Colapsar por
    (categoria, trecho) seria mais agressivo e erraria para o lado caro: um
    trecho longo pode ter DOIS erros de pontuacao distintos, e o segundo
    desapareceria sem deixar rastro. Colapsar so na concordancia exata
    preserva todo apontamento que alguma passada considerou distinto; o preco
    e que o mesmo problema descrito com outras palavras vira duas linhas na
    triagem, e esse preco esta declarado no numero `divergentes` do resumo.

    A ORDEM da primeira passada e preservada: relatorio que muda de ordem
    entre execucoes iguais impede comparar duas revisoes (a mesma razao do
    ROB-6 para remontar os achados visuais na ordem dos lotes).

    Returns:
        (unidos, resumo) — `resumo` traz `concordantes` (apontadas por mais de
        uma passada), `divergentes` (por uma so) e `colapsados` (linhas de
        triagem que a uniao evitou).
    """
    unidos: list[dict] = []
    por_chave: dict[str, int] = {}   # chave -> quantas passadas a disseram
    posicao: dict[str, int] = {}
    for apontamentos in passadas:
        vistas_nesta: set[str] = set()
        for ap in apontamentos:
            chave = _chave_grupo(
                str(ap.get("categoria") or ""),
                str(ap.get("trecho_original") or ""),
                str(ap.get("sugestao") or ""),
            )
            if chave not in posicao:
                posicao[chave] = len(unidos)
                # COPIA, e nao o objeto do chamador: a marca de concordancia
                # (P0.6) e escrita nestes dicionarios, e carimbar a lista que
                # o provedor devolveu faria a mesma resposta chegar diferente
                # a uma segunda uniao. Descoberto por um teste que reusava os
                # mesmos fixtures em duas chamadas e via a marca da primeira.
                unidos.append(dict(ap))
                por_chave[chave] = 0
            # Repeticao DENTRO da mesma passada nao conta como concordancia:
            # a IA que aponta o mesmo trecho duas vezes numa resposta nao esta
            # confirmando nada, e contar isso inflaria a concordancia com o
            # ruido de uma unica passada.
            if chave not in vistas_nesta:
                vistas_nesta.add(chave)
                por_chave[chave] += 1
    # P0.6: cada apontamento carrega QUANTAS passadas o acharam. Sem isto a
    # uniao devolve uma lista plana e o achado visto por uma so passada chega
    # a triagem indistinguivel do que as duas confirmaram — e aceitavel em
    # lote do mesmo jeito.
    #
    # So marca quando houve MAIS DE UMA passada. Com uma so, todo achado veio
    # de uma so, e chamar isso de "divergente" seria rebaixar a revisao
    # inteira por uma pergunta que nao se aplica.
    if len(passadas) > 1:
        for chave, indice in posicao.items():
            unidos[indice]["passadas_que_acharam"] = por_chave[chave]

    concordantes = sum(1 for n in por_chave.values() if n > 1)
    resumo = {
        "concordantes": concordantes,
        "divergentes": len(unidos) - concordantes,
        "colapsados": sum(len(p) for p in passadas) - len(unidos),
    }
    return unidos, resumo


def _revisar_fragmentos(
    fragmentos: list[dict], regras: list[dict], revisao_id: int,
    criterios: dict | None = None,
    ao_consumir: "Callable[[str, str, Uso], None] | None" = None,
    versao_prompt: str | None = None,
) -> tuple[list[dict], bool, str | None]:
    """
    Orquestra a revisao: deduplica, divide em lotes e consolida os apontamentos.

    O provedor e criado aqui (um por tarefa) conforme `IA_TEXTO_PROVEDOR` e
    fechado no `finally` — o achado W.4 da auditoria era exatamente um client
    da Anthropic criado por invocacao e nunca fechado, acumulando conexoes num
    worker de vida longa. A credencial nunca passa por este codigo: cada
    provedor le a sua do ambiente.

    Desde 2026-08-28 a revisao de texto e DUPLA por padrao: cada lote vai a
    IA duas vezes, de forma independente, e os apontamentos das passadas sao
    unidos (ver `_PASSADAS_TEXTO_PADRAO` e `_unir_passadas`).

    Returns:
        (apontamentos, parcial, perda, passadas) — `parcial=True` quando o
        teto de lotes foi atingido ou algum lote se perdeu EM TODAS as
        passadas; `perda` (M18) e o texto que explica os lotes PERDIDOS, com a
        causa classificada do primeiro. Ate o M18 essa causa so chegava a tela
        quando TODOS os lotes caiam; num `Concluido Parcial` ela morria no log
        do worker — e "parcial sem motivo" e primo do "Concluido Parcial com
        zero apontamentos". `passadas` e a contabilidade da revisao dupla, que
        o worker grava na revisao para o relatorio poder DECLARAR quantas
        vezes o texto foi olhado.
    """
    if not fragmentos:
        logger.info("Nenhum fragmento revisavel encontrado; pulando etapa de IA.")
        return [], False, None, None

    representantes, _ = _deduplicar(fragmentos)
    economia = len(fragmentos) - len(representantes)
    if economia:
        logger.info(
            "Deduplicacao: %d fragmentos -> %d textos distintos "
            "(%d repeticoes economizadas, %.0f%%).",
            len(fragmentos), len(representantes), economia,
            100 * economia / len(fragmentos),
        )

    system_prompt = _montar_system_prompt(regras, criterios, versao_prompt)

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

    # Provedor da revisao de TEXTO (RF-052 / CFG-1). Criado DEPOIS do teto de
    # lotes: se a configuracao estiver errada, o erro aparece antes de qualquer
    # chamada paga, e nao no meio da revisao.
    #
    # Desde 2026-08-06 a escolha pode vir da TELA (`configuracoes_ia`), com o
    # `.env` como piso — `config_ia.resolver` resolve a precedencia e nunca
    # levanta por causa do banco. A resolucao acontece AQUI, e nao dentro de
    # `criar_provedor`, para que a camada de provedor siga sem conhecer o
    # banco: ela recebe dois valores prontos, como sempre recebeu.
    provedor_nome, modelo_texto = svc_config_ia.resolver(svc_config_ia.TIPO_TEXTO)
    # Resolvido no MESMO ponto e pelo mesmo motivo que o provedor: se a
    # configuracao estiver errada, o erro aparece aqui — antes da primeira
    # chamada paga — e nao no meio da revisao, com metade dos lotes cobrados.
    passadas_pedidas = _passadas_de_texto()
    provedor = criar_provedor(provedor_nome, modelo_texto)
    logger.info(
        "Revisando %d textos distintos em %d lote(s) com %s/%s "
        "(paralelismo: %d, passadas: %d).",
        len(representantes), len(lotes), provedor.nome, provedor.modelo,
        _PARALELISMO_IA, passadas_pedidas,
    )

    try:
        # As passadas rodam em SEQUENCIA, nao juntas no mesmo pool. Duas
        # razoes: a primeira precisa terminar o lote 1 para o cache do prompt
        # existir (ver `_executar_lotes`), e o cancelamento pedido no meio
        # da revisao deve parar na proxima fronteira de lote — com as duas
        # passadas embaralhadas no mesmo pool, o `_abortar_se_cancelada` de
        # cada thread continuaria valendo, mas o progresso na tela deixaria
        # de ser monotonico.
        resultados = [
            _executar_lotes(
                provedor, system_prompt, lotes, revisao_id,
                passada=n, total_passadas=passadas_pedidas,
            )
            for n in range(1, passadas_pedidas + 1)
        ]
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

    # --- Uniao das passadas ----------------------------------------------
    total = resultados[0][2]
    causas = [c for r in resultados for c in r[3]]
    perdidos_por_passada = [r[1] for r in resultados]
    apontamentos, resumo_uniao = _unir_passadas([r[0] for r in resultados])

    # "Este lote nao foi revisado" e perdido em TODAS as passadas. Perdido em
    # uma so quer dizer revisado uma vez — menos fundo, mas revisado, e
    # chamar isso de PARCIAL seria afirmar que parte do material nao foi
    # olhada, o que e falso. Fica DECLARADO em `passadas` (o relatorio o
    # mostra) em vez de virar status: "descartar pode, sumir nao".
    lotes_perdidos = set.intersection(*perdidos_por_passada)
    perdidos_em_alguma = set.union(*perdidos_por_passada)
    so_uma_passada = perdidos_em_alguma - lotes_perdidos

    passadas_info = {
        "pedidas": passadas_pedidas,
        "lotes": total,
        "lotes_com_uma_passada": len(so_uma_passada),
        **resumo_uniao,
    }
    if passadas_pedidas > 1:
        logger.info(
            "Revisao %s: uniao de %d passadas — %d apontamentos "
            "(%d confirmados por mais de uma passada, %d por uma so, "
            "%d linhas repetidas colapsadas)%s.",
            revisao_id, passadas_pedidas, len(apontamentos),
            resumo_uniao["concordantes"], resumo_uniao["divergentes"],
            resumo_uniao["colapsados"],
            f"; {len(so_uma_passada)} lote(s) tiveram apenas uma passada"
            if so_uma_passada else "",
        )

    perda: str | None = None
    if lotes_perdidos:
        logger.warning(
            "Revisao %s: %d de %d lote(s) nao pudera(m) ser revisado(s) em "
            "NENHUMA passada. Relatorio marcado como PARCIAL.",
            revisao_id, len(lotes_perdidos), total,
        )
        parcial = True
        # M18: a causa dos lotes perdidos PERSISTE tambem no parcial. O mesmo
        # tradutor da falha total — a primeira causa, classificada — porque o
        # revisor de um parcial decide se re-envia agora ou aceita o
        # relatorio, e essa decisao muda conforme a causa (pico transiente
        # que ja passou x conta sem credito que vai repetir).
        causa_txt = ""
        if causas:
            causa_txt = (" Causa do primeiro lote perdido: "
                         + classificar_erro_de_ia(causas[0]).mensagem)
        perda = (
            f"{len(lotes_perdidos)} de {total} lote(s) de texto nao foram "
            f"revisados.{causa_txt}"
        )

    # TODOS os lotes perdidos nao e conclusao parcial: e falha total, com nome
    # de sucesso. Achado em 2026-08-01 olhando o historico — as revisoes #34 e
    # #36 aparecem como "Concluido Parcial" com ZERO tokens e ZERO
    # apontamentos, porque a conta da Anthropic estava sem credito e cada lote
    # falhou na primeira chamada. Na tela isso e indistinguivel de "revisamos e
    # nao achamos nada", que e a leitura mais perigosa possivel: o revisor
    # aprova um material que ninguem revisou.
    if total and len(lotes_perdidos) == total:
        # A CAUSA vem junto (2026-08-06). Antes esta mensagem era tudo o que
        # existia, e ela nao distingue "conta sem credito" de "modelo de outro
        # provedor" de "lote grande demais" — as tres viram o mesmo texto, com
        # a mesma instrucao vaga de "verifique o provedor". Na revisao #47 a
        # verdade era um HTTP 404 de modelo, escrita em UM lugar: o log do
        # worker, terminal a que quem clicou quase nunca tem acesso (a mesma
        # forma de falha de 2026-08-01). Cada lote perdido e engolido de
        # proposito para nao descartar os outros, e o preco disso era a causa
        # morrer no `logger.exception`.
        #
        # `classificar_erro_de_ia` e o mesmo tradutor que o nivel da tarefa usa
        # — aqui a excecao NAO subiu, entao ninguem a traduziria.
        if causas:
            detalhe = " " + classificar_erro_de_ia(causas[0]).mensagem
        else:
            detalhe = (" Verifique o provedor de IA configurado e tente de "
                       "novo.")
        raise ErroProcessamento(
            f"Nenhum dos {total} lote(s) pode ser revisado — a IA recusou ou "
            f"nao respondeu a nenhuma das chamadas.{detalhe}"
        )

    return apontamentos, parcial, perda, passadas_info


def _executar_lotes(
    provedor: ProvedorIA,
    system_prompt: str,
    lotes: list[list[dict]],
    revisao_id: int,
    passada: int = 1,
    total_passadas: int = 1,
) -> tuple[list[dict], set[int], int, list[Exception]]:
    """
    Roda os lotes — o primeiro isolado, os demais em paralelo — e consolida.

    Separada de `_revisar_fragmentos` no P7.1 por um motivo mecanico: permitir
    fechar o provedor num `finally` sem reindentar esta logica inteira. O
    conteudo e o mesmo de antes, incluindo a ordem deliberada do lote 1 (cache
    do prompt) e o tratamento de lote perdido dos achados W.2.

    Returns:
        (apontamentos, lotes_perdidos, total_de_lotes, causas)

    `lotes_perdidos` e o CONJUNTO dos NUMEROS dos lotes que se perderam, nao
    uma contagem. A diferenca importa desde a revisao dupla (2026-08-28): com
    duas passadas, "este lote nao foi revisado" e `perdido na passada 1 E na
    passada 2`, e duas contagens nao permitem calcular a intersecao — 1 lote
    perdido em cada passada pode significar um lote sem revisao nenhuma (o
    mesmo lote duas vezes) ou nenhum (lotes diferentes, cada um coberto pela
    outra passada). Os dois desfechos sao opostos para quem le o relatorio.

    `causas` traz a excecao de cada lote perdido, na ordem em que falharam. Ela
    existe porque o `except` de cada lote e deliberadamente largo — um lote
    perdido nao pode descartar os outros — e, sem guardar nada, a unica pista
    do motivo ficava no log do worker. Quem chama usa a PRIMEIRA para dizer a
    causa quando todos se perdem.
    """
    inicio = time.monotonic()
    apontamentos: list[dict] = []
    total = len(lotes)
    lotes_perdidos: set[int] = set()
    # Sufixo do detalhe de progresso. Ele existe para o watchdog do ROB-4 e
    # para quem esta olhando a tela: sem a passada, a barra voltaria de "lote
    # 6 de 6" para "lote 1 de 6" no meio da revisao, e quem espera leria isso
    # como reinicio.
    sufixo = f" (passada {passada} de {total_passadas})" if total_passadas > 1 else ""
    # Sem trava: os dois `except` que a alimentam rodam na thread principal (o
    # lote 1 antes do pool, os demais em `futuro.result()`), nunca nas threads.
    causas: list[Exception] = []

    # --- Lote 1 sozinho: ele GRAVA o cache do prompt ----------------------
    # Ordem deliberada. Se todos os lotes saissem juntos, nenhum conseguiria
    # LER o cache que os outros ainda estao escrevendo, e o prefixo (sistema +
    # regras, ~2.300 tokens) seria cobrado integralmente em cada chamada.
    # Rodando o primeiro isolado, os demais leem o cache a 10% do preco.
    #
    # So na PRIMEIRA passada. Na segunda o cache do prompt ja esta gravado (e
    # o prefixo e byte a byte o mesmo: mesmas regras, mesma versao de prompt),
    # entao isolar o lote 1 de novo custaria uma onda serial inteira para
    # comprar um desconto que ja foi comprado.
    isolar_primeiro = bool(lotes) and passada == 1
    if isolar_primeiro:
        _abortar_se_cancelada(revisao_id, "antes do lote 1")
        definir_detalhe(revisao_id, f"Analisando lote 1 de {total}{sufixo}")
        try:
            apontamentos.extend(
                revisar_lote_com_retentativa(provedor, system_prompt, lotes[0], 1)
            )
        except RevisaoCancelada:
            # Pedido explicito do usuario: propaga, igual aos lotes 2+ abaixo.
            raise
        except SoftTimeLimitExceeded:
            # M16: o aviso de tempo do Celery chega como excecao DENTRO do que
            # estiver rodando na thread principal — inclusive aqui. Sem este
            # `raise`, o except largo abaixo o contaria como "lote perdido" e a
            # revisao continuaria rodando ate o limite HARD matar o processo em
            # silencio, que e exatamente o desfecho sem causa que o M16 fecha.
            raise
        except Exception as e:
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
            lotes_perdidos.add(1)
            causas.append(e)

    # --- Lotes restantes em paralelo --------------------------------------
    # Os lotes sao independentes: nenhum precisa do resultado do outro. Em
    # medicao real (9 lotes), executar em fila levou 625s quando o lote mais
    # lento sozinho levava 161s — o resto era espera de rede.
    # Threads (nao processos) porque a espera e de I/O: o GIL e liberado
    # durante a chamada HTTP. O provedor precisa ser seguro entre threads — o
    # client da Anthropic e, e o `httpx.Client` do gemini tambem.
    # Na segunda passada nao ha lote isolado, entao o pool cobre TODOS —
    # inclusive o numero 1.
    restantes = lotes[1:] if isolar_primeiro else lotes
    primeiro_numero = 2 if isolar_primeiro else 1
    cancelada = False
    if restantes:
        concluidos = 1 if isolar_primeiro else 0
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
                definir_detalhe(
                    revisao_id,
                    f"Analisando lote {concluidos} de {total}{sufixo}",
                )
            return resultado

        with ThreadPoolExecutor(max_workers=_PARALELISMO_IA) as pool:
            futuros = {
                pool.submit(executar, (i + primeiro_numero, lote)): i + primeiro_numero
                for i, lote in enumerate(restantes)
            }
            for futuro, numero in futuros.items():
                try:
                    apontamentos.extend(futuro.result())
                except RevisaoCancelada:
                    # Antes de `Exception`, senao o cancelamento seria contado
                    # como lote perdido e a revisao terminaria como PARCIAL.
                    cancelada = True
                except SoftTimeLimitExceeded:
                    # M16: mesma regra do lote 1 — o sinal de tempo dispara
                    # na thread principal, que esta exatamente neste
                    # `futuro.result()`. Sair do `with` espera as threads em
                    # voo terminarem o lote corrente (pago de qualquer
                    # forma); o que nao pode e o sinal virar "lote perdido".
                    raise
                except Exception as e:
                    # Um lote perdido nao pode descartar os outros. Antes,
                    # qualquer falha abortava a revisao inteira e jogava fora
                    # o resultado — e o custo — de todos os lotes concluidos.
                    # Agora a revisao conclui como PARCIAL, com o que foi
                    # revisado disponivel e o usuario avisado.
                    logger.exception(
                        "Lote %d falhou em definitivo; revisao seguira como "
                        "PARCIAL com os demais lotes.", numero,
                    )
                    lotes_perdidos.add(numero)
                    causas.append(e)

    if cancelada:
        # Levantado depois do pool para que nenhuma thread fique orfa. Os
        # lotes ja pagos sao descartados de proposito: o usuario pediu para
        # parar, e um relatorio de meio pacote apresentado como pronto seria
        # pior do que nenhum.
        raise RevisaoCancelada("durante a revisao por IA")

    logger.info(
        "Passada %d de %d concluida em %.1fs (%d de %d lote(s), "
        "%d apontamentos).",
        passada, total_passadas, time.monotonic() - inicio,
        total - len(lotes_perdidos), total, len(apontamentos),
    )
    return apontamentos, lotes_perdidos, total, causas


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
    capturas: dict[str, str] | None = None,
) -> int:
    """
    Grava os apontamentos da IA na tabela `apontamentos`.

    Enriquecimento aplicado sobre o que a IA devolve:
        - `tela_estimada` / `tipo_elemento`: do fragmento de origem;
        - `captura_ref`: o print daquela tela, quando o material trouxer um
          (hoje, o export de traducao do Storyline). Guarda a REFERENCIA do
          membro dentro do container, nao a imagem — ver `mapa_de_capturas`;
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

        # --- Escopo (DI x DG x verificacao estatica) ----------------------
        # `escopo` explicito vence: apontamento que NAO veio da IA ja sabe o
        # seu escopo. Hoje isso vale para a paleta de marca (RF-050/P6.5), que
        # nasce Visual e por isso nunca e auto-aplicavel.
        regra_origem = (ap.get("regra_origem") or "").strip() or None
        escopo = EscopoApontamento.TEXTO
        explicito = ap.get("escopo")
        if explicito:
            try:
                escopo = EscopoApontamento(explicito)
            except ValueError:
                logger.warning(
                    "Escopo '%s' desconhecido no apontamento de '%s'; usando Texto.",
                    explicito, arquivo,
                )
        elif regra_origem and escopo_por_regra.get(regra_origem.lower()) == "Interface":
            escopo = EscopoApontamento.INTERFACE

        # --- Validacao de ancoragem ---------------------------------------
        objetivo = bool(ap.get("objetivo"))
        if origem is None:
            objetivo = False
            # Apontamento VISUAL nao tem ancora por natureza: ele aponta um
            # valor no fonte (uma cor no CSS), nao um fragmento de texto
            # extraido. Avisar "trecho nao localizado" para cada cor encheria
            # o log de alarme falso e esconderia os casos que importam.
            if escopo is not EscopoApontamento.VISUAL:
                nao_localizados += 1
                # TAMANHO e nao conteudo (Etapa 12, 2026-08-15). Ate aqui esta
                # linha imprimia 80 caracteres do material do cliente no log.
                # O diagnostico nao piorou: a linha carrega `revisao=` desde a
                # correlacao, e o trecho inteiro esta gravado no apontamento —
                # log com conteudo era conveniencia, nao necessidade.
                logger.warning(
                    "Revisao %s: trecho nao localizado em '%s' (%d chars) — "
                    "apontamento mantido no relatorio, mas marcado como nao objetivo.",
                    revisao.id, arquivo, len(trecho or ""),
                )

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
            # A chave e a ANCORA — o lugar exato no arquivo —, nao (arquivo,
            # elemento).
            #
            # Por que mudou (2026-08-02): num DOCX todo fragmento tem
            # arquivo="word/document.xml" e elemento="paragrafo"/"traducao",
            # os dois constantes. A chave antiga tinha entao UM unico valor
            # possivel, e o dict descartava todas as ocorrencias menos a
            # ultima. Um termo repetido em 30 telas virava 1 apontamento, o
            # pacote corrigia 1 lugar e os outros 29 saiam intactos — sem log,
            # sem aviso, e com a tela informando "1 de 1 aplicado". No PPTX o
            # dano era menor (o `arquivo` varia por slide), mas existia dentro
            # de um mesmo slide.
            #
            # Duas ocorrencias distintas do mesmo texto tem, por construcao,
            # ancoras distintas (posicoes diferentes no arquivo); duas leituras
            # do MESMO lugar tem ancora identica. Entao a ancora e exatamente a
            # identidade que se queria aqui.
            #
            # Nao muda custo de IA: a deduplicacao que economiza tokens
            # acontece antes, ao montar os lotes. Isto e reexpansao posterior.
            unicas: dict[str, dict] = {}
            for f in grupo:
                chave = json.dumps(
                    [f.get("arquivo"), f.get("elemento"), f.get("ancora")],
                    sort_keys=True, default=str,
                )
                unicas.setdefault(chave, f)
            ocorrencias = list(unicas.values())

        if not ocorrencias:
            # Sem ancoragem: grava uma linha so, com o que a IA informou.
            #
            # `ap.get("tela")` e o conserto de 2026-08-05, e o efeito dele e
            # maior do que o tamanho sugere. Achado VISUAL nao tem trecho para
            # ancorar, logo caia sempre aqui com `tela=None` — e o resultado
            # medido na revisao #43 foi 49 achados visuais com `tela_estimada`
            # e `captura_ref` NULOS: os unicos apontamentos que falam da
            # imagem eram os unicos sem coluna "Tela" e sem botao de ver o
            # print. Os de texto, na mesma revisao, tinham 59 de 61.
            #
            # Nao ha mapa novo: `capturas` ja e {nome da tela: membro do
            # print}, e o achado visual ja sabia o nome da tela. Faltava
            # dizer o nome aqui.
            ocorrencias = [
                {"arquivo": arquivo, "tela": ap.get("tela"), "elemento": None}
            ]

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
            # Print da tela deste apontamento, quando o material trouxer um.
            # Guarda so a referencia (ex.: "media/image37.bin"): a imagem
            # continua vivendo dentro do arquivo enviado, que ja e preservado
            # pelo mesmo prazo do relatorio. Copiar os 173 prints de um curso
            # real seria +150 MB por revisao, uma terceira copia dos mesmos
            # bytes e um novo tipo de arquivo orfao para alguem limpar.
            tela_do_frag = frag.get("tela")
            # A ref que veio COM o achado vence o mapa por nome: ela sabe qual
            # das telas homonimas a IA olhou, e o mapa nao (2026-08-05).
            captura = ap.get("captura_ref") or (capturas or {}).get(
                tela_do_frag or ""
            )

            registros.append(
                Apontamento(
                    revisao_id=revisao.id,
                    arquivo=frag["arquivo"],
                    tela_estimada=tela_do_frag,
                    tipo_elemento=frag.get("elemento"),
                    captura_ref=captura,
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
                    # P0.6: a marca de concordancia entre passadas. `None`
                    # quando a revisao teve uma passada so — a pergunta nao se
                    # aplica, e gravar 1 ali rebaixaria a revisao inteira.
                    passadas_que_acharam=ap.get("passadas_que_acharam"),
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
def _atualizar_status(
    db, revisao: RevisaoSCORM, status: StatusRevisao,
    valores: dict | None = None,
) -> None:
    """
    Persiste a transicao de status imediatamente (visivel no dashboard).

    Desde o M17 (2026-08-15) a escrita e CONDICIONAL e mora em
    `services/transicao.py`: estado terminal nao regride. O worker que
    termina depois de um cancelamento (ou do encerramento pelo watchdog) tem
    a conclusao recusada e registrada em log — antes, ele a sobrescrevia em
    silencio, e a revisao "cancelada" renascia como `Concluido`.

    `valores` (M18): colunas extras gravadas na MESMA escrita condicional —
    transicao recusada nao grava nada delas, que e o comportamento certo.
    """
    svc_transicao.transicionar(db, revisao, status, valores=valores)


def _marcar_falha(db, revisao: RevisaoSCORM | None, motivo: str) -> None:
    """
    Grava Falha JUNTO COM O MOTIVO que a tela vai mostrar.

    Antes de 2026-08-01 cada bloco `except` escrevia so o status, e o motivo
    ficava apenas no log do worker — a tela chegava a instruir o usuario a
    "verificar o terminal do worker", que e um lugar a que ele quase nunca tem
    acesso. As causas mais comuns (conta sem credito, chave recusada, limite de
    taxa) pedem acoes diferentes e viravam a mesma tela cinza.

    `motivo` e texto de EXIBICAO: em portugues, sem traceback e sem nenhum
    trecho do pacote do cliente (RNF-006).
    """
    if revisao is None:
        return
    db.rollback()
    # Status e motivo na MESMA escrita condicional (M17): se a revisao ja
    # esta noutro terminal (`Concluido` de uma corrida perdida), nem o motivo
    # e gravado — ele descreveria uma falha que nao virou o desfecho.
    svc_transicao.transicionar(
        db, revisao, StatusRevisao.FALHA, valores={"erro": motivo[:500]}
    )


def _registrar_cancelamento(db, tarefa_id: int) -> None:
    """
    Desfecho de uma revisao cancelada: `Falha` + motivo, SEM apagar motivo
    ja escrito (M17).

    O endpoint de cancelar grava a `Falha` sem motivo (quem sabe onde parou e
    o worker, que escreve aqui). Ja o watchdog grava a `Falha` COM o motivo do
    abandono — e nesse caso este worker atrasado NAO deve trocar a explicacao
    por "cancelada a pedido do usuario", que nao foi o que houve. E numa
    revisao que terminou `Concluido` (redelivery atrasado), a transicao e
    recusada inteira e nada e tocado.
    """
    db.rollback()
    revisao = db.get(RevisaoSCORM, tarefa_id)
    if revisao is None:
        return
    valores = {}
    if not revisao.erro:
        valores["erro"] = "Revisao cancelada a pedido do usuario."
    svc_transicao.transicionar(db, revisao, StatusRevisao.FALHA, valores=valores)


@celery_app.task(name="scorm.processar", bind=True, max_retries=0)
def processar_scorm_task(self, tarefa_id: int) -> dict:
    """
    Descompacta o SCORM da revisao `tarefa_id` e extrai os textos revisaveis.

    Returns:
        Resumo para o result backend (diagnostico). A fonte de verdade do
        estado e sempre a tabela `revisoes_scorm`.
    """
    # Correlacao (Etapa 12, fatia 1): a partir daqui toda linha de log desta
    # tarefa sai com `revisao=<id>`, sem que nenhuma das 149 chamadas precise
    # mudar. E `contextvars`, entao atravessa as threads do paralelismo de IA
    # sem misturar revisoes.
    svc_log.definir_revisao(tarefa_id)
    svc_log.definir_etapa("inicio")

    db = SessionLocal()
    revisao: RevisaoSCORM | None = None
    # P0.5: preenchido SO se esta invocacao reivindicar a execucao. E o
    # que autoriza o `finally` a apagar a pasta de trabalho — sem ele,
    # quem perdeu a corrida destruiria o material de quem ganhou.
    lease: str | None = None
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

        # P0.5: reivindicacao ATOMICA da execucao, com prazo.
        #
        # Ate aqui a unica guarda era o `if status` logo acima — uma leitura.
        # Duas entregas concorrentes da mesma tarefa liam o mesmo valor
        # nao-terminal, as duas seguiam, e as duas pagavam IA sobre a mesma
        # revisao usando a MESMA pasta `extract_<id>`.
        #
        # Vem DEPOIS da guarda de redelivery de proposito: revisao ja
        # concluida nao deve nem tomar lease para devolve-lo em seguida.
        # E vem ANTES de tudo que gasta ou escreve — a primeira chamada de
        # IA esta a dezenas de linhas daqui, e quem nao reivindicou nao
        # chega la.
        lease = svc_execucao.reivindicar(db, tarefa_id)
        if lease is None:
            # Nao mexer em NADA: nem status (a execucao viva e quem manda
            # nele), nem pasta de trabalho, nem detalhe de progresso, nem
            # pedido de cancelamento. Sair por aqui, antes do bloco cujo
            # `finally` limpa, e o que impede a invocacao perdedora de
            # sabotar a vencedora. O `finally` abaixo ainda roda — e por
            # isso ele confere `lease` antes de apagar qualquer coisa.
            return {
                "revisao_id": tarefa_id,
                "status": revisao.status.value,
                "execucao_recusada": True,
            }

        # ANTES de mexer no status. Uma revisao cancelada enquanto esperava na
        # fila chega aqui ja marcada como Falha; escrever EXTRAINDO primeiro
        # sobrescreveria essa marca, e a revisao terminaria presa nesse estado
        # intermediario — exatamente o problema que o cancelamento existe para
        # resolver.
        _abortar_se_cancelada(tarefa_id, "antes de comecar")

        _atualizar_status(db, revisao, StatusRevisao.EXTRAINDO)
        definir_detalhe(tarefa_id, "Descompactando o pacote")

        # O que ESTA revisao pediu. A escolha de quem enviou vence; as
        # variaveis de ambiente viraram apenas o PADRAO de quem nao escolheu
        # (revisoes anteriores a 2026-08-02 e chamadas que nao informam nada).
        escopo = revisao.escopo_pedido({
            "telas": _IA_VISUAL_ATIVA,
            "parecer": svc_andragogia.PARECER_ATIVO,
        })
        logger.info(
            "Revisao %s: escopo pedido — texto=%s telas=%s parecer=%s.",
            revisao.id, escopo["texto"], escopo["telas"], escopo["parecer"],
        )

        # P0.2 (2026-09-01): como terminou CADA escopo pedido. Nasce aqui,
        # com tudo em "nao pedido", e cada etapa grava o proprio desfecho.
        # Sem isto, um escopo que falhava por inteiro (analise visual
        # levantando, parecer estourando) sumia da tela e a revisao ainda
        # terminava `Concluido` — o usuario pediu tres coisas, recebeu duas
        # e leu sucesso.
        escopos_registro = svc_escopos.novo()

        # ---------------------------------- 2. Validacao + descompactacao
        formato = _validar_e_extrair_pacote(revisao.caminho_arquivo_temp, pasta_extracao)
        logger.info("Revisao %s: pacote reconhecido como %s.", revisao.id, formato.upper())

        # ---------------------------------- 3-4. Varredura + extracao
        _abortar_se_cancelada(tarefa_id, "apos descompactar")
        definir_detalhe(tarefa_id, "Lendo os arquivos do curso")
        svc_log.definir_etapa("extracao")
        fragmentos = _varrer_e_extrair(pasta_extracao, formato)
        logger.info(
            "Revisao %s: %d fragmentos extraidos de '%s'.",
            revisao.id, len(fragmentos), revisao.nome_arquivo_original,
        )

        # Instrucao interna de producao sai ANTES de tudo que custa (2026-08-06).
        # "No Tela: 24 | Nivel:" e "DG, usar uma foto..." sao o roteiro falando
        # com a equipe, nao com o aluno — e a IA os reportava como "conteudo nao
        # finalizado", que e a regra certa para curso publicado e a errada para
        # roteiro. Filtrar aqui, e nao depois, e o que faz o pedido valer nos
        # dois sentidos: menos ruido na triagem E menos token gasto.
        #
        # O descarte e GRAVADO e vai para a tela. Filtro silencioso aqui seria a
        # mesma familia de "Concluido Parcial com zero apontamentos": material
        # que ninguem olhou, indistinguivel de material sem problema.
        # Dois detectores, uma via (MARC-1, 2026-08-06). O segundo tira a
        # MARCACAO que o extrator de JS entrega como texto: medido comparando
        # tres revisoes do mesmo curso, 23 das 45 linhas do relatorio do Gemini
        # (51%) eram nome de classe CSS apontado como erro de ortografia.
        svc_log.definir_etapa("filtros")
        fragmentos, ignorados = svc_producao.separar(
            fragmentos,
            detectores=(
                svc_producao.e_instrucao_de_producao,
                svc_marcacao.e_marcacao_de_codigo,
            ),
        )
        resumo_ignorados = svc_producao.resumir(ignorados)
        if resumo_ignorados:
            revisao.ignorados_json = json.dumps(resumo_ignorados, ensure_ascii=False)
            db.commit()
            logger.info(
                "Revisao %s: %d fragmento(s) de instrucao de producao fora da "
                "revisao; %d restantes.",
                revisao.id, resumo_ignorados["total"], len(fragmentos),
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

        # P0.1 (2026-09-01): `categorias_ativas == []` e uma ESCOLHA — "nenhuma
        # categoria de IA neste alvo" —, diferente de ausente ("nao
        # configurado, use todas"). Resolvido ANTES da etapa de IA porque
        # decide se ela acontece: com nenhuma categoria ativa, todo apontamento
        # da IA seria descartado pelo filtro logo abaixo, e pagar a chamada
        # para jogar fora o resultado inteiro seria gastar por nada.
        #
        # `is not None and not ativas` e nao `not ativas`: a distincao entre os
        # dois e exatamente o defeito que este item fecha.
        categorias_ativas = criterios.get("categorias_ativas")
        sem_categoria_de_ia = (
            categorias_ativas is not None and not categorias_ativas
        )
        if sem_categoria_de_ia:
            logger.info(
                "Revisao %s: nenhuma categoria de qualidade esta ativa para "
                "este alvo (categorias_ativas=[]); a revisao de texto por IA "
                "NAO sera executada e nenhum token sera gasto com ela.",
                revisao.id,
            )

        if escopo["texto"] and not sem_categoria_de_ia:
            # A versao do prompt e resolvida AQUI, uma vez, e gravada na revisao
            # antes da primeira chamada. Resolver dentro de `_revisar_fragmentos`
            # deixaria a revisao sem registro caso a IA falhasse — e a pergunta
            # "com qual prompt isto rodou?" e justamente a que se faz quando o
            # resultado surpreende. Mesma decisao de `ia_provedor`/`ia_modelo`.
            svc_log.definir_etapa("ia")
            versao_prompt = svc_prompts.normalizar(os.getenv("IA_PROMPT_VERSAO"))
            revisao.prompt_versao = versao_prompt
            db.commit()
            logger.info("Revisao %s: system prompt %s.", tarefa_id, versao_prompt)
            apontamentos, parcial, perda, passadas_info = _revisar_fragmentos(
                fragmentos, regras, tarefa_id, criterios=criterios,
                ao_consumir=_gravar_consumo, versao_prompt=versao_prompt,
            )
            # Gravada logo depois da revisao de texto, e nao no fim da tarefa:
            # e ela que permite ao relatorio dizer "o texto foi olhado duas
            # vezes". Sem registro, a cobertura teria de AFIRMAR uma constante
            # ("sempre duas"), e passaria a mentir no dia em que alguem
            # operasse com `IA_PASSADAS_TEXTO=1` — a familia de defeito que
            # este projeto persegue desde 2026-08-02.
            if passadas_info is not None:
                revisao.passadas_json = json.dumps(
                    passadas_info, ensure_ascii=False
                )
                db.commit()
            # `parcial` aqui ja embute o teto de lotes e os lotes perdidos
            # em TODAS as passadas; `perda` traz a causa traduzida.
            svc_escopos.marcar(
                escopos_registro, svc_escopos.TEXTO,
                svc_escopos.PARCIAL if parcial else svc_escopos.CONCLUIDO,
                perda if parcial else None,
            )
        else:
            # "Revisar so as telas": nenhuma chamada de texto, nenhum token
            # gasto com texto. As verificacoes de custo zero (paleta,
            # integridade) continuam rodando — elas nao sao "revisao de texto"
            # e nao custam nada, entao suprimi-las so tiraria informacao de
            # graca de quem pediu menos.
            apontamentos, parcial, perda, passadas_info = [], False, None, None
            if escopo["texto"]:
                # NAO_APLICAVEL e nao FALHOU: nada deu errado — o cadastro
                # pediu exatamente isto. Chamar de falha marcaria a revisao
                # de parcial por uma configuracao deliberada.
                svc_escopos.marcar(
                    escopos_registro, svc_escopos.TEXTO,
                    svc_escopos.NAO_APLICAVEL,
                    "nenhuma categoria de qualidade esta ativa para este "
                    "projeto, entao nao ha o que a IA reportar",
                )
                # Texto FOI pedido; o que nao ha e categoria ativa. Sao coisas
                # diferentes e a cobertura as declara diferente — "nao pedi"
                # nunca pode ser lido como "esta desligado", e nenhum dos dois
                # pode ser lido como "revisamos e nao achamos nada".
                logger.info(
                    "Revisao %s: revisao de texto pedida, porem sem categoria "
                    "ativa; nenhum lote sera enviado a IA.", revisao.id,
                )
            else:
                logger.info(
                    "Revisao %s: revisao de texto NAO pedida; nenhum lote de "
                    "texto sera enviado a IA.", revisao.id,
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
        #
        # `is not None` e nao truthiness (P0.1): com `[]` o filtro tem de
        # descartar TUDO, e nao ser pulado. Era esta linha que fazia "nenhuma
        # categoria" virar "todas as categorias" no fim do caminho — inclusive
        # para o ORT-1 e o ORT-2 logo abaixo, que respeitam o mesmo filtro.
        ativas = categorias_ativas
        if ativas is not None:
            antes = len(apontamentos)
            apontamentos = [a for a in apontamentos if a.get("categoria") in ativas]
            if antes != len(apontamentos):
                logger.info(
                    "RF-042: %d apontamento(s) descartado(s) por virem de "
                    "categoria desativada neste projeto.",
                    antes - len(apontamentos),
                )

        # ------------------- 5a. Ortografia deterministica (ORT-1)
        # Custo zero, e o unico verificador estatico do projeto cuja saida e
        # `objetivo=True` — ou seja, ela ENTRA no pacote do cliente. Pode,
        # porque aqui existe uma resposta certa: "freqüência" nao e escolha de
        # estilo, o trema deixou de existir no portugues.
        #
        # Roda sobre os FRAGMENTOS (nao sobre os arquivos, como paleta e
        # integridade) para herdar a ancoragem e a reexpansao de ocorrencias.
        # Sobre arquivos o apontamento sairia sem ancora, e sem ancora ele nao
        # e aplicavel — o que anularia a razao de existir do modulo.
        #
        # Segue a caixa "Texto" mesmo sendo gratis: quem desmarcou texto pediu
        # para nao revisar texto, e "nao pedi" nao e "esta desligado". Paleta e
        # integridade continuam rodando porque nao sao revisao de texto.
        #
        # Fica ANTES do filtro de categorias? Nao: depois, de proposito — se o
        # projeto desativou "Ortografia" (RF-042), esta verificacao tambem tem
        # de respeitar, senao o cliente veria de volta o que desligou.
        if escopo["texto"]:
            try:
                achados_orto = svc_ortografia.verificar_fragmentos(fragmentos)
                if ativas is not None:
                    achados_orto = [
                        a for a in achados_orto if a.get("categoria") in ativas
                    ]
                if achados_orto:
                    logger.info(
                        "Revisao %s: %d apontamento(s) de ortografia "
                        "deterministica (ORT-1, sem IA).",
                        revisao.id, len(achados_orto),
                    )
                    apontamentos.extend(achados_orto)
            except Exception:  # pragma: no cover - extra nunca derruba
                logger.exception(
                    "Revisao %s: falha na verificacao ortografica "
                    "deterministica; a revisao segue com o resto.", revisao.id,
                )

            # ---------------- 5a-bis. Vocabulario (ORT-2, dicionario VERO)
            # Duas coisas, e a SEGUNDA e a que mais importa:
            #
            # 1. aponta palavra que nao consta no dicionario, como SUSPEITA
            #    (`objetivo=False`) — nunca como correcao, porque o modulo nao
            #    chama `suggest()` (medido: devolve "Revivo" para "Revvo", e
            #    custa mais de 200 s em palavra longa);
            #
            # 2. RETIRA a auto-aplicacao das correcoes ortograficas da IA cuja
            #    palavra original o dicionario ACEITA. Antes disto, 131
            #    correcoes de ortografia do historico foram escritas no pacote
            #    do cliente sem nenhuma segunda fonte. Roda sobre a lista
            #    inteira, incluindo o que o ORT-1 acrescentou — e o ORT-1 passa
            #    intacto por construcao, porque as formas dele foram abolidas e
            #    nao constam no dicionario.
            try:
                rebaixados = svc_dicionario.revisar_apontamentos_da_ia(
                    apontamentos
                )
                if rebaixados:
                    logger.info(
                        "Revisao %s: %d correcao(oes) da IA deixaram de ser "
                        "auto-aplicaveis (o dicionario aceita a palavra "
                        "original).", revisao.id, rebaixados,
                    )
                # O dicionario NAO gera mais apontamentos proprios (decisao do
                # responsavel em 2026-09-07). Ate aqui `verificar_fragmentos`
                # apontava toda palavra fora do VERO como "suspeita" — e a
                # medicao ja dizia o que isso valia: na baseline de 12/08 os
                # 6 apontamentos do ORT-2 eram TODOS falsos positivos (7 de 7
                # falsos eram deterministicos), e na #43 os 2 reais a IA ja
                # tinha achado. No primeiro uso real no servidor ele apontou
                # "Fabiola" — nome de pessoa no comeco da frase, onde a
                # heuristica de maiuscula nao distingue nada — e a
                # justificativa mandava "cadastrar como regra do cliente".
                # Cadastrar nomes proprios em regra e inadmissivel, nas palavras
                # dele. A IA, que e a fonte de conhecimento do sistema, NAO
                # apontou Fabiola. O que o dicionario faz de valioso — vetar a
                # correcao da IA quando a palavra original existe — continua
                # acima. `verificar_fragmentos` fica no modulo, testada, para
                # o dia em que alguem quiser religar com criterio melhor.
                logger.info(
                    "Revisao %s: dicionario usado so como conferencia das "
                    "correcoes da IA; nao gera apontamento proprio (2026-09-07).",
                    revisao.id,
                )
            except Exception:  # pragma: no cover - extra nunca derruba
                logger.exception(
                    "Revisao %s: falha na verificacao de vocabulario (ORT-2); "
                    "a revisao segue com o resto.", revisao.id,
                )

        # ------------------- 5b. Verificacao estatica de paleta (RF-050)
        # Roda DEPOIS da IA e sobre a mesma pasta ja extraida: custo zero, sem
        # navegador e sem modelo de visao. So faz alguma coisa para quem
        # cadastrou paleta — sem cadastro, nem abre arquivo.
        #
        # Fica aqui, e nao dentro de `_revisar_fragmentos`, porque nao e
        # revisao por IA: e verificacao determinística, e misturar as duas
        # faria uma falha da IA levar junto um resultado que independe dela.
        try:
            paleta = svc_marca.paleta_vigente(
                db,
                projeto_id=revisao.projeto_id,
                cliente_id=revisao.projeto.cliente_id,
            )
            achados_marca = svc_marca.verificar_pacote(pasta_extracao, paleta)
            if achados_marca:
                logger.info(
                    "Revisao %s: %d apontamento(s) de paleta de marca "
                    "(verificacao estatica).", revisao.id, len(achados_marca),
                )
                apontamentos.extend(achados_marca)
        except Exception:  # pragma: no cover — extra nao pode derrubar revisao
            logger.exception(
                "Revisao %s: falha na verificacao estatica de paleta; "
                "o relatorio segue com o resultado da IA.", revisao.id,
            )

        # ------------------- 5c. Integridade estatica do pacote (P6.2)
        # Determinística, custo zero, sobre a pasta ja extraida. NAO e QA
        # funcional: nao executa o curso nem fala com o LMS (P6.4 segue
        # pendente). Roda para TODO pacote, sem cadastro previo — diferente da
        # paleta, aqui nao ha nada para configurar: arquivo ausente e arquivo
        # ausente para qualquer cliente.
        try:
            achados_integridade = svc_integridade.verificar_pacote(pasta_extracao)
            if achados_integridade:
                logger.info(
                    "Revisao %s: %d apontamento(s) de integridade "
                    "(verificacao estatica).", revisao.id, len(achados_integridade),
                )
                apontamentos.extend(achados_integridade)
        except Exception:  # pragma: no cover — extra nao pode derrubar revisao
            logger.exception(
                "Revisao %s: falha na verificacao de integridade; "
                "o relatorio segue com o resultado da IA.", revisao.id,
            )

        # ------------------- 5d. Analise visual das telas (Fase 2)
        # De onde vem a tela e decisao de `_montar_telas`, e sao DUAS origens
        # desde 2026-08-02: o print que o material JA TRAZ (export de traducao
        # do Storyline) ou a renderizacao do pacote num navegador headless
        # (SCORM, `.zip` de web, curso baixado por endereco). Formato sem tela
        # nenhuma (PPTX, DOCX comum, `.srt`) devolve lista vazia e nao custa
        # nada. O comentario anterior aqui dizia "nao ha renderizacao aqui...
        # isso e o P3, e continua nao existindo" — ficou falso no dia em que o
        # renderizador foi ligado, uma linha abaixo de onde ele e chamado.
        #
        # Diferente da paleta e da integridade, esta verificacao CUSTA
        # DINHEIRO, e por isso vem desligada de fabrica: 173 telas valem
        # varias revisoes de texto, e ninguem deve descobrir isso pela fatura.
        #
        # Desde 2026-08-02 quem decide e QUEM ENVIOU (`escopo_json`), com a
        # variavel de ambiente servindo de padrao para quem nao escolheu.
        # Inicializada FORA do `if`: ela e lida de novo no bloco 6, para levar
        # as refs das capturas ao mapa de prints. Sem isto, uma revisao com a
        # caixa "Telas" desmarcada levantaria `NameError` na gravacao do
        # relatorio — exatamente a familia do achado de 2026-07-31, e o
        # `verificar_nomes` nao a pega porque a variavel EXISTE num dos ramos.
        telas_ia: "list[svc_ia.Tela]" = []
        # P0.2 (2026-08-28): o que a analise visual DE FATO fez fica
        # registrado. Antes, a cobertura declarava "telas renderizadas" a
        # partir desta caixa marcada — e so dela. Navegador ausente,
        # renderizacao vazia, todos os lotes perdidos: os tres produziam a
        # mesma frase que uma analise bem-sucedida.
        #
        # `pedido=True` e escrito ANTES de qualquer tentativa: se a etapa
        # explodir, o registro ainda diz que ela foi pedida, e o relatorio nao
        # fica com a etapa inteira invisivel.
        execucao_visual: dict = {"pedido": bool(escopo["telas"])}
        if escopo["telas"]:
            try:
                telas_ia = _montar_telas(
                    pasta_extracao, formato, revisao.id,
                    execucao=execucao_visual,
                )
                if telas_ia:
                    definir_detalhe(tarefa_id, "Analisando as telas")
                    _atualizar_status(db, revisao, StatusRevisao.REVISANDO_VISUAL)
                    achados_visuais, visual_parcial = _analisar_telas_por_ia(
                        telas_ia, revisao.id, ao_consumir=_gravar_consumo,
                        execucao=execucao_visual,
                    )
                    if achados_visuais:
                        logger.info(
                            "Revisao %s: %d apontamento(s) visuais de %d tela(s).",
                            revisao.id, len(achados_visuais), len(telas_ia),
                        )
                        apontamentos.extend(achados_visuais)
                    parcial = parcial or visual_parcial
            except RevisaoCancelada:
                svc_escopos.marcar(
                    escopos_registro, svc_escopos.VISUAL,
                    svc_escopos.CANCELADO,
                )
                raise
            except Exception as e:  # pragma: no cover — extra nao derruba a revisao
                logger.exception(
                    "Revisao %s: falha na analise visual; o relatorio segue "
                    "com o resultado da revisao de texto.", revisao.id,
                )
                # A falha ENTRA no registro. Sem isto, a etapa desaparecia: o
                # relatorio ficava igual ao de quem nao pediu telas.
                execucao_visual["motivo"] = (
                    f"a analise visual falhou ({type(e).__name__}) e o "
                    "relatorio seguiu apenas com a revisao de texto"
                )
            finally:
                # Gravado no `finally` pelo mesmo motivo do consumo de IA
                # (P0.12): cancelamento e falha tambem precisam deixar
                # registro. Um `try` proprio porque contabilidade nao pode
                # derrubar a revisao que ela descreve.
                try:
                    revisao.visual_json = json.dumps(
                        execucao_visual, ensure_ascii=False
                    )
                    svc_escopos.marcar(
                        escopos_registro, svc_escopos.VISUAL,
                        *_desfecho_visual(execucao_visual),
                    )
                    db.commit()
                except Exception:  # pragma: no cover
                    logger.exception(
                        "Revisao %s: falha ao gravar o registro da analise "
                        "visual.", revisao.id,
                    )

        # ------------------- 5e. Parecer andragogico (2026-08-01)
        # Avaliacao do material COMO UM TODO — nao vira apontamento (nao ha
        # trecho nem correcao a aplicar), entao nao entra em `apontamentos` e
        # nao polui a triagem. Prompt proprio: o da revisao de texto esta
        # travado byte a byte por teste desde o P1.5.
        #
        # DESLIGADO de fabrica (`IA_PARECER_ATIVO`): e uma chamada de IA a mais,
        # com o material inteiro no prompt. Desde 2026-08-02 quem decide e quem
        # enviou; a variavel de ambiente e o padrao de quem nao escolheu.
        if escopo["parecer"]:
            try:
                definir_detalhe(tarefa_id, "Avaliando o material")
                textos_material = [f["texto"] for f in fragmentos]
                # O parecer segue a configuracao de TEXTO (CFG-1): e analise de
                # texto, sem imagem. Nao ganhou tipo proprio para nao criar uma
                # quarta configuracao que ninguem pediu — se um dia importar
                # separa-la, e uma linha em `ConfiguracaoIA.TIPOS`.
                _prov_par, _mod_par = svc_config_ia.resolver(
                    svc_config_ia.TIPO_TEXTO, db=db
                )
                with criar_provedor(_prov_par, _mod_par) as provedor_parecer:
                    try:
                        parecer = svc_andragogia.avaliar(
                            provedor_parecer, textos_material, criterios
                        )
                        revisao.parecer_json = json.dumps(parecer, ensure_ascii=False)
                        svc_escopos.marcar(
                            escopos_registro, svc_escopos.PARECER,
                            svc_escopos.CONCLUIDO,
                        )
                    finally:
                        # Mesma regra do texto e da analise visual (P0.12): o
                        # que foi consumido conta, inclusive quando falha.
                        _gravar_consumo(
                            provedor_parecer.nome,
                            provedor_parecer.modelo,
                            provedor_parecer.uso,
                        )
            except RevisaoCancelada:
                svc_escopos.marcar(
                    escopos_registro, svc_escopos.PARECER,
                    svc_escopos.CANCELADO,
                )
                raise
            except Exception as e:  # pragma: no cover — extra nao derruba a revisao
                logger.exception(
                    "Revisao %s: falha ao gerar o parecer; o relatorio segue "
                    "com o resultado da revisao de texto.", revisao.id,
                )
                # ANTES desta linha o parecer falhava e nao deixava rastro:
                # `parecer_json` ficava nulo, que e o MESMO valor de "nao foi
                # pedido". A etapa sumia da tela e a revisao dizia Concluido.
                #
                # So o NOME da excecao vai para o motivo — nunca `str(e)`:
                # mensagem de fornecedor carrega URL, id de requisicao e, em
                # alguns casos, trecho do proprio material. Este texto e lido
                # na tela e guardado no banco.
                svc_escopos.marcar(
                    escopos_registro, svc_escopos.PARECER,
                    svc_escopos.FALHOU,
                    f"a geracao do parecer falhou ({type(e).__name__}) e o "
                    "relatorio seguiu sem ele",
                )

        # ---------------------------------- 6. Persistencia do relatorio
        definir_detalhe(tarefa_id, "Gravando o relatorio")

        # Prints por tela, quando o material trouxer (export de traducao do
        # Storyline). Lido AQUI, antes do `finally` que apaga a pasta extraida:
        # o que se guarda e a referencia dentro do container, e o container
        # (o arquivo enviado) sobrevive pelo mesmo prazo do relatorio.
        # Falha aqui nao derruba a revisao — o print e localizacao, nao
        # conteudo: perder a miniatura e muito melhor que perder o relatorio.
        capturas: dict[str, str] = {}
        if formato == "docx":
            try:
                capturas = svc_traducao.mapa_de_capturas(pasta_extracao)
                if capturas:
                    logger.info(
                        "Revisao %s: %d tela(s) com print disponivel para o "
                        "relatorio.", revisao.id, len(capturas),
                    )
            except Exception:  # pragma: no cover - extra, nunca fatal
                logger.exception(
                    "Revisao %s: falha ao mapear os prints das telas; o "
                    "relatorio segue sem miniatura.", revisao.id,
                )

        # As telas RENDERIZADAS entram no mesmo mapa `{nome da tela: ref}`, e e
        # por isso que nada muda na persistencia: ela ja procurava o print por
        # nome de tela desde 2026-08-02, e so o DOCX preenchia esse mapa.
        # Agora SCORM, `.zip` de web e link tambem — que era o buraco da
        # revisao #42 (7 achados visuais, nenhum print).
        for tela in telas_ia or []:
            if tela.captura_ref and tela.identificador:
                capturas.setdefault(tela.identificador, tela.captura_ref)

        total = _persistir_apontamentos(
            db, revisao, apontamentos, fragmentos, regras, capturas
        )
        logger.info("Revisao %s: %d apontamento(s) gravado(s).", revisao.id, total)

        # ---------------------------------- 7. Conclusao
        # Retencao do relatorio (RNF-009): o job de limpeza usa este campo.
        # Calculado no momento da conclusao, nao do upload — e em HORAS
        # desde 2026-08-16 (producao roda com 24 h; dev segue em 30 dias).
        revisao.data_expiracao = datetime.now(timezone.utc) + timedelta(
            hours=RETENCAO_RELATORIO_HORAS
        )
        # Parcial quando o teto de lotes cortou parte do pacote: o relatorio
        # e valido, mas nao cobre tudo — e o usuario precisa saber disso.
        # P0.2: o registro vai para o banco ANTES do status, pela mesma razao
        # do `prompt_versao` — se a gravacao do status falhar, o desfecho de
        # cada escopo ja esta salvo e o relatorio ainda explica o que houve.
        try:
            # Revvisa 2.0 (2026-12-03): o QA do curso NAO roda neste worker —
            # roda no PC de quem revisa e grava o proprio desfecho pela API.
            # O registro acima nasceu com o QA "nao pedido"; gravar por cima
            # apagaria o "aguardando"/"concluido" que o modulo de QA ja
            # escreveu. Le o valor ATUAL do banco (nao o da sessao, que foi
            # carregado no inicio da tarefa) e preserva so a entrada do QA.
            atual = svc_escopos.ler(db.scalar(
                select(RevisaoSCORM.escopos_json)
                .where(RevisaoSCORM.id == revisao.id)
            ))
            if atual and isinstance(atual.get(svc_escopos.QA), dict):
                escopos_registro[svc_escopos.QA] = atual[svc_escopos.QA]
            revisao.escopos_json = json.dumps(
                escopos_registro, ensure_ascii=False
            )
            db.commit()
        except Exception:  # pragma: no cover - contabilidade nao derruba
            logger.exception(
                "Revisao %s: falha ao gravar o desfecho por escopo.",
                revisao.id,
            )

        # Escopo PEDIDO que nao entregou impede o sucesso total. Ate
        # 2026-09-01 so o texto tinha essa forca (`parcial`): analise visual
        # e parecer podiam falhar inteiros e a revisao terminava `Concluido`.
        escopo_falhou = svc_escopos.algum_escopo_falhou(escopos_registro)
        if escopo_falhou and not parcial:
            logger.warning(
                "Revisao %s: concluida como PARCIAL porque um escopo pedido "
                "nao entregou — %s", revisao.id, escopos_registro,
            )
        final = (
            StatusRevisao.CONCLUIDO_PARCIAL
            if (parcial or escopo_falhou)
            else StatusRevisao.CONCLUIDO
        )
        # M18: a causa dos lotes perdidos vai para `erro` NA MESMA escrita
        # condicional do status. Ate aqui `erro` so era preenchido na Falha;
        # num parcial a causa morria no log do worker, e o quadro de
        # cobertura dizia "parte nao foi revisada" sem conseguir dizer por que.
        _atualizar_status(
            db, revisao, final,
            valores={"erro": perda[:500]} if perda else None,
        )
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
        # revisoes presas em 'Extraindo': o worker define EXTRAINDO ao comecar
        # (antes do M17, sobrescrevendo o Falha do endpoint), e sem reescrever
        # aqui a revisao terminaria num estado intermediario para sempre.
        # Desde o M17 a reescrita e o `_registrar_cancelamento`: reafirmar a
        # mesma Falha e permitido (grava o motivo que so o worker sabe), e o
        # motivo de um watchdog que chegou primeiro e preservado.
        logger.info("Revisao %s cancelada pelo usuario (%s).", tarefa_id, e)
        if revisao is not None:
            _registrar_cancelamento(db, tarefa_id)
        else:
            db.rollback()
        return {
            "revisao_id": tarefa_id,
            "status": "cancelada",
            "ponto": str(e),
        }

    except ErroProcessamento as e:
        # Erro de NEGOCIO (zip invalido, manifesto ausente, lote recusado...):
        # Falha + motivo registrado.
        logger.error("Revisao %s reprovada: %s", tarefa_id, e)
        # `ErroProcessamento` ja nasce com mensagem segura e em portugues (e a
        # regra da classe), entao vai inteira para a tela.
        _marcar_falha(db, revisao, str(e))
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
        _marcar_falha(db, revisao, classificar_erro_de_ia(e).mensagem)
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
        # Este e o bloco que capturou a falta de credito no guia de estilo: a
        # Anthropic devolve 400 com "Your credit balance is too low". Sem
        # traducao, a tela mostraria "HTTP 400" — que soa como arquivo invalido.
        _marcar_falha(db, revisao, classificar_erro_de_ia(e).mensagem)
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
        _marcar_falha(
            db, revisao,
            "Nao foi possivel falar com a API de IA (rede ou tempo esgotado). "
            "Verifique a conexao e tente de novo.",
        )
        raise

    except SoftTimeLimitExceeded:
        # M16: a revisao estourou o tempo maximo (task_soft_time_limit). O
        # soft existe exatamente para ESTE bloco poder rodar: gravar a causa
        # e encerrar como Falha explicavel antes de o limite hard matar o
        # processo sem despedida. O consumo ja foi registrado pelo `finally`
        # de `_revisar_fragmentos` — o que foi gasto, foi gasto.
        logger.error(
            "Revisao %s: tempo maximo de processamento excedido "
            "(task_soft_time_limit).", tarefa_id,
        )
        _marcar_falha(
            db, revisao,
            "A revisao excedeu o tempo maximo de processamento e foi "
            "encerrada. Pacotes muito grandes podem exigir ajuste dos "
            "limites (CELERY_SOFT_TIME_LIMIT) — fale com quem opera o "
            "sistema antes de reenviar.",
        )
        raise

    except Exception:
        # Erro INESPERADO: Falha no banco + traceback no log + FAILURE no Celery.
        logger.exception("Erro inesperado ao processar revisao %s.", tarefa_id)
        # Aqui a mensagem e mesmo generica, e de proposito: erro inesperado e o
        # unico caso em que "procure o log" e a instrucao honesta — qualquer
        # texto mais especifico seria adivinhacao. O que muda em relacao a antes
        # e que a tela DIZ isso, em vez de mostrar "Falha" sem explicacao.
        _marcar_falha(
            db, revisao,
            "Erro inesperado no processamento. O traceback completo esta no log "
            "do worker — este e defeito nosso, nao do arquivo enviado.",
        )
        raise

    finally:
        # ------------------------------------------------------ 8. Limpeza
        #
        # TUDO aqui e condicionado ao lease (P0.5), e essa condicao e o
        # centro da protecao — nao um detalhe dela. A invocacao que
        # PERDEU a reivindicacao passa por este bloco na saida, e as tres
        # limpezas abaixo sao destrutivas para a execucao viva: apagam a
        # pasta que ela esta lendo, o progresso que ela publica e o
        # pedido de cancelamento que ela ainda vai consumir. Sem esta
        # guarda, a segunda entrega deixaria de duplicar o custo e
        # passaria a SABOTAR a primeira — troca ruim.
        if lease is not None:
            # A pasta extraida SEMPRE e removida (sucesso ou falha) —
            # conteudo do cliente nao pode ficar residente em disco
            # (RNF-006). O .zip original permanece: o RF-035 precisa dele
            # para gerar a copia revisada. A retencao e feita pelo job
            # `scripts/limpeza.py`.
            shutil.rmtree(pasta_extracao, ignore_errors=True)
            # Detalhe de progresso removido tambem em caso de falha, para
            # a tela nao ficar exibindo "Analisando lote 3 de 12" de uma
            # revisao morta.
            limpar_detalhe(tarefa_id)
            # O pedido de cancelamento tem TTL de horas. Sem esta limpeza,
            # um pedido nao consumido sobreviveria a tarefa e abortaria
            # por engano qualquer reprocessamento desta mesma revisao.
            limpar_cancelamento(tarefa_id)
            # Devolve a execucao. Condicionada ao token: se o lease ja
            # tinha expirado e outra invocacao o tomou, esta NAO apaga o
            # lease dela. Falhar aqui nao levanta — o lease expira
            # sozinho, que e a diferenca entre lease e cadeado.
            svc_execucao.liberar(db, tarefa_id, lease)
        db.close()


# ---------------------------------------------------------------------------
# Geracao do pacote revisado (RF-035)
# ---------------------------------------------------------------------------
@celery_app.task(name="scorm.aplicar", bind=True, max_retries=0)
def aplicar_ajustes_task(self, revisao_id: int, terminal_origem: str | None = None) -> dict:
    """
    Escreve os ajustes APROVADOS numa copia do pacote e remonta o .zip.

    Tarefa separada do processamento, e nao uma etapa dele, porque acontece
    depois de uma decisao humana: o revisor tria os apontamentos e so entao
    pede a geracao (fluxo invertido da v1.3). Podem passar dias entre as duas.

    `terminal_origem` (decisao B do responsavel, 2026-08-16): o status
    terminal de onde o endpoint reivindicou a revisao (`Concluido` ou
    `Concluido Parcial`). E para ele que a revisao VOLTA ao final — ate aqui
    toda aplicacao terminava `Concluido`, e o marcador de parcialidade sumia.
    Opcional com padrao None (= `Concluido`) para mensagem antiga na fila
    nao quebrar o worker novo.

    A logica de escrita e validacao mora em `app/services/pacote.py`; aqui fica
    o que e proprio da tarefa: transicao de status, progresso na tela, limpeza
    e tratamento de erro.
    """
    from app.services import pacote as svc_pacote

    db = SessionLocal()
    revisao: RevisaoSCORM | None = None
    pasta = os.path.join(SCORM_TEMP_DIR, f"aplicar_{revisao_id}")
    destino = os.path.join(SCORM_TEMP_DIR, f"revisado_{revisao_id}.zip")

    # M4 (2026-09-01): preenchido SO se esta invocacao reivindicar a execucao.
    # Mesma variavel e mesmo desenho do P0.5 no `processar` — ver o bloco de
    # reivindicacao abaixo para o porque de o lease valer TAMBEM aqui.
    lease: str | None = None

    # So os dois terminais de relatorio pronto sao origens legitimas; valor
    # inesperado cai para `Concluido` COM log — e argumento interno nosso,
    # nao configuracao de usuario, entao a assimetria do MOD-1 nao se aplica:
    # falhar a revisao por um argumento que nos mesmos montamos puniria o
    # usuario por defeito nosso.
    final_de_volta = StatusRevisao.CONCLUIDO
    if terminal_origem == StatusRevisao.CONCLUIDO_PARCIAL.value:
        final_de_volta = StatusRevisao.CONCLUIDO_PARCIAL
    elif terminal_origem not in (None, StatusRevisao.CONCLUIDO.value):
        logger.warning(
            "Revisao %s: terminal_origem inesperado (%r); a revisao voltara "
            "a 'Concluido'.", revisao_id, terminal_origem,
        )

    try:
        revisao = db.get(RevisaoSCORM, revisao_id)
        if revisao is None:
            logger.error("Revisao %s nao encontrada; aplicacao ignorada.", revisao_id)
            return {"revisao_id": revisao_id, "status": "nao_encontrada"}

        # Guarda de redelivery (M14, 2026-08-15 — espelho da guarda do
        # `processar`): esta tarefa so trabalha quando o endpoint reivindicou
        # a revisao (APLICANDO_AJUSTES) ou quando uma execucao anterior
        # morreu no meio (GERANDO_PACOTE — o que o redelivery do `acks_late`
        # reentrega; refazer e seguro: pasta limpa + delete-before-insert).
        # Fora desses estados, reexecutar regeneraria um pacote JA PRONTO —
        # e o `limpar_pacote` abaixo apagaria o .zip que o usuario pode estar
        # baixando neste exato momento.
        if revisao.status not in (
            StatusRevisao.APLICANDO_AJUSTES,
            StatusRevisao.GERANDO_PACOTE,
        ):
            logger.warning(
                "Revisao %s: aplicacao invocada com status '%s' (redelivery "
                "de tarefa ja concluida, ou chamada sem a reivindicacao do "
                "endpoint). Ignorando.",
                revisao_id, revisao.status.value,
            )
            return {
                "revisao_id": revisao_id,
                "status": revisao.status.value,
                "redelivery_ignorado": True,
            }

        # M4 (2026-09-01): o lease do P0.5 tambem vale aqui, e o motivo e o
        # mesmo — a pasta de trabalho e FIXA (`aplicar_<id>`). A guarda de
        # estado do M14 logo acima fecha o redelivery de tarefa JA
        # CONCLUIDA, e nao fecha o caso em que duas invocacoes estao vivas
        # ao mesmo tempo: com `acks_late`, uma aplicacao que passe do
        # `visibility_timeout` e REENTREGUE enquanto a primeira ainda roda, e
        # as duas encontram a revisao em `GERANDO_PACOTE`, que a guarda
        # permite de proposito (e por ela que a retomada legitima acontece).
        #
        # Dai em diante e o P0.5 letra por letra: as duas chamam
        # `limpar_pasta` na MESMA pasta, e o `finally` de qualquer uma apaga
        # o material da outra. Aqui e pior de um jeito e melhor de outro —
        # nao ha IA paga no caminho, entao ninguem paga dobrado; em
        # compensacao o que se corrompe e o pacote que o cliente vai baixar,
        # e `limpar_pacote` ja apagou o .zip anterior.
        #
        # Recusar NAO toca em status: a revisao fica em `APLICANDO_AJUSTES`
        # ou `GERANDO_PACOTE` sob o dono do lease, que e quem vai conclui-la.
        # Mexer no status aqui seria a regressao que o M17 proibe.
        lease = svc_execucao.reivindicar(db, revisao_id)
        if lease is None:
            logger.warning(
                "Revisao %s: aplicacao RECUSADA pelo lease — outra execucao "
                "viva detem a pasta de trabalho. Esta invocacao encerra sem "
                "tocar no status, na pasta nem no pacote (M4).",
                revisao_id,
            )
            return {
                "revisao_id": revisao_id,
                "status": revisao.status.value,
                "lease_recusado": True,
            }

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
        # Volta ao estado terminal DE ORIGEM (decisao B, 2026-08-16): parcial
        # continua parcial — gerar o pacote nao muda quanto do material foi
        # revisado, e o "Concluido" de antes apagava exatamente essa marca.
        _atualizar_status(db, revisao, final_de_volta)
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
            # Volta ao terminal DE ORIGEM — condicional (M17): se a
            # revisao foi cancelada no meio (Falha), fica cancelada, e o
            # resumo da recusa nao e gravado sobre um desfecho que nao vale.
            svc_transicao.transicionar(
                db, revisao, final_de_volta,
                valores={
                    "caminho_pacote_revisado": None,
                    "resumo_aplicacao": json.dumps(
                        {"erro": str(e)}, ensure_ascii=False
                    ),
                },
            )
        return {"revisao_id": revisao_id, "status": "recusado", "erro": str(e)}

    except ErroProcessamento as e:
        # Erro de NEGOCIO na aplicacao — hoje, na pratica, um so: o
        # material enviado nao esta mais no disco (a retencao apagou o
        # upload antes de o revisor terminar a triagem; em producao a
        # retencao e de 24 h, entao isto acontece de verdade).
        #
        # Sem este bloco a excecao caia no `except Exception` abaixo, e a
        # tela recebia 'Falha inesperada ao gerar o pacote' — que soa como
        # defeito nosso e nao diz o que fazer — no lugar da frase que a
        # propria excecao ja carrega: 'o material nao esta mais no
        # servidor... envie o material novamente'. A causa existia e era
        # ENGOLIDA por um except largo, que e a familia de 2026-08-01 e a
        # mesma forma do OBS-1. Achado pela secao P0.7c do `testar_e2e`.
        #
        # Nao re-levanta, pelo mesmo motivo do bloco equivalente no
        # processamento: falha de validacao e resultado esperado do
        # dominio, nao um crash. E o desfecho volta ao terminal DE ORIGEM
        # (decisao B) — o relatorio continua valido, so o pacote nao saiu.
        logger.warning("Revisao %s: pacote nao gerado — %s", revisao_id, e)
        if revisao is not None:
            db.rollback()
            revisao = db.get(RevisaoSCORM, revisao_id)
            svc_transicao.transicionar(
                db, revisao, final_de_volta,
                valores={
                    "caminho_pacote_revisado": None,
                    "resumo_aplicacao": json.dumps(
                        {"erro": str(e)}, ensure_ascii=False
                    ),
                },
            )
        return {"revisao_id": revisao_id, "status": "recusado", "erro": str(e)}

    except Exception:
        logger.exception("Erro inesperado ao gerar o pacote da revisao %s.", revisao_id)
        if revisao is not None:
            db.rollback()
            revisao = db.get(RevisaoSCORM, revisao_id)
            # Condicional pelo mesmo motivo do ErroPacote acima (M17), e de
            # volta ao terminal de ORIGEM pela mesma razao do caminho feliz.
            svc_transicao.transicionar(
                db, revisao, final_de_volta,
                valores={
                    "resumo_aplicacao": json.dumps(
                        {"erro": "Falha inesperada ao gerar o pacote."},
                        ensure_ascii=False,
                    ),
                },
            )
        raise

    finally:
        # TUDO aqui e condicionado ao lease (M4), e a condicao E a correcao:
        # sem ela, a invocacao recusada logo acima apagaria a pasta de
        # trabalho e o detalhe de progresso da invocacao que esta
        # trabalhando. Era exatamente esse `finally` que fazia do defeito
        # algo pior que "gerar o pacote duas vezes".
        if lease is not None:
            # Conteudo do cliente nao fica residente em disco (RNF-006). O
            # .zip gerado permanece: e o artefato que o usuario vai baixar.
            svc_pacote.limpar_pasta(pasta)
            limpar_detalhe(revisao_id)
            # Devolve a execucao. Condicionada ao token: se o lease ja
            # venceu e outra execucao o tomou, esta NAO apaga o lease dela.
            # Nao levanta — o lease expira sozinho.
            svc_execucao.liberar(db, revisao_id, lease)
        db.close()
