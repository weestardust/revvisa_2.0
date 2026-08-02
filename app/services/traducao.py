"""
services/traducao.py
====================

Leitura do **Articulate Storyline Translation export** (Fase 2).

O que e este arquivo
--------------------
Quando o autor exporta um curso do Storyline para traducao, sai um `.docx` com
uma tabela por slide:

    | ID 🔒 |      Type       |   Source Text    |   Translation    |
    | 9j4   | Text Box 1      | MISSAO EXPLORER  | MISSAO EXPLORER  |
    | iRs   | Rectangle 1 ... | Iniciar          | Iniciar          |

e, antes de cada uma, uma tabela de cabecalho com o identificador do slide e o
**print da tela**:

    | Slide ID 🔒   | 6f9af329-5bbe-4970-b162-c7ef73020dee |
    | Preview Image | <imagem>                             |

Por que ele importa tanto
-------------------------
E o melhor caminho de revisao que este projeto encontrou, por dois motivos que
nenhum outro formato junta:

1. **O ajuste volta ao curso pelo caminho oficial.** O revisor corrige a coluna
   `Translation` e reimporta no proprio Storyline, que aplica no curso. Ninguem
   precisa reescrever JavaScript, e o risco de quebrar o curso desaparece.
2. **Os prints ja existem.** A parte cara da revisao visual (P3.1/P3.3) e
   PRODUZIR as capturas — renderizar o curso em navegador e navegar entre as
   telas. Aqui o Storyline ja fez isso, e cada print vem casado com os textos
   daquele slide.

As duas regras deste modulo
---------------------------
- **So a coluna `Translation` e revisavel.** `Source Text` e o original de
  referencia: reescreve-lo apagaria a base de comparacao de quem revisa, e as
  colunas `ID`/`Type` sao estrutura do proprio arquivo — o Storyline usa o `ID`
  para casar cada texto na reimportacao, e corrompe-lo perde o ajuste inteiro.
- **Cada tela leva os textos dela.** Metade dos defeitos visuais so existe na
  relacao entre imagem e texto (texto cortado, rotulo escondido, texto que nao
  corresponde ao que a tela mostra).
"""

import logging
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# Caminhos fixos dentro do container OOXML.
DOCUMENTO = "word/document.xml"
RELACOES = "word/_rels/document.xml.rels"

# --- Reconhecimento do formato ---------------------------------------------
# Titulo que o Storyline escreve na primeira tabela. E o que distingue este
# DOCX de um documento comum: sem isso, a extracao dedicada nao se aplica e o
# arquivo segue pelo caminho normal de DOCX (todo `<w:t>`).
_MARCA_FORMATO = "Articulate Storyline Translation"

# Cabecalho da tabela de textos. O cadeado (🔒) faz parte do texto que o
# Storyline escreve, e por isso a comparacao ignora tudo que nao seja letra.
_COLUNAS_TEXTO = ("id", "type", "sourcetext", "translation")

# Indice da coluna revisavel. Zero-based: 0=ID, 1=Type, 2=Source Text,
# 3=Translation.
COLUNA_TRADUCAO = 3

# --- Estrutura do XML -------------------------------------------------------
_RE_TABELA = re.compile(r"<w:tbl>.*?</w:tbl>", re.S)
_RE_LINHA = re.compile(r"<w:tr[ >].*?</w:tr>", re.S)
_RE_CELULA = re.compile(r"<w:tc>.*?</w:tc>", re.S)
_RE_TEXTO = re.compile(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.S)

# Identificador da imagem dentro do relacionamento do documento. NAO e `rIdN`
# como na maioria dos DOCX: o Storyline gera `R` + hash, e um padrao `rId\d+`
# nao encontra nenhuma imagem neste arquivo.
_RE_EMBED = re.compile(r'r:embed="([^"]+)"')

# Nome legivel da tela, escrito pelo proprio Storyline ("1.1 Capa",
# "Slide Layer: barra superior"). Melhor identificador possivel para o
# relatorio: e como o autor ve a tela dentro da ferramenta.
_RE_NOME_TELA = re.compile(r'<wp:docPr[^>]*name="([^"]*)"')

_RE_RELACAO_IMAGEM = re.compile(
    r'<Relationship[^>]*Id="([^"]+)"[^>]*/?>', re.S
)

# Extensao real dos arquivos de midia. O Storyline grava PNG com extensao
# `.bin`, entao a extensao nao serve para nada — o tipo vem da assinatura.
_ASSINATURAS = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
}


@dataclass
class TelaTraducao:
    """Uma tela do curso: como se chama, o print e os textos dela."""

    nome: str
    identificador: str = ""
    caminho_imagem: str = ""
    mime: str = ""
    textos: list[str] = field(default_factory=list)

    @property
    def tem_imagem(self) -> bool:
        return bool(self.caminho_imagem and self.mime)


def _celulas(linha: str) -> list[str]:
    """Texto de cada celula de uma linha, concatenando os runs."""
    return [
        "".join(_RE_TEXTO.findall(celula)).strip()
        for celula in _RE_CELULA.findall(linha)
    ]


def _so_letras(texto: str) -> str:
    return "".join(c for c in texto.lower() if c.isalpha())


def _e_cabecalho_de_textos(celulas: list[str]) -> bool:
    """A linha e o cabecalho `ID | Type | Source Text | Translation`?"""
    if len(celulas) < 4:
        return False
    return tuple(_so_letras(c) for c in celulas[:4]) == _COLUNAS_TEXTO


def e_traducao_storyline(pasta_raiz: str) -> bool:
    """
    Reconhece o formato pelo titulo que o Storyline escreve no documento.

    Conservador de proposito: um DOCX comum que por acaso tenha tabelas de
    quatro colunas NAO deve cair no caminho dedicado — ele perderia todo o
    texto fora dessas tabelas.
    """
    caminho = os.path.join(pasta_raiz, DOCUMENTO.replace("/", os.sep))
    if not os.path.isfile(caminho):
        return False
    try:
        with open(caminho, "r", encoding="utf-8", errors="replace") as f:
            # O titulo esta na primeira tabela; ler o comeco basta e evita
            # carregar um documento de 1,7 MB so para responder sim/nao.
            return _MARCA_FORMATO in f.read(200_000)
    except OSError:
        return False


def _mapa_de_imagens(pasta_raiz: str) -> dict[str, str]:
    """Id do relacionamento -> caminho do arquivo de midia, relativo a pasta."""
    caminho = os.path.join(pasta_raiz, RELACOES.replace("/", os.sep))
    if not os.path.isfile(caminho):
        return {}

    try:
        raiz = ET.parse(caminho).getroot()
    except ET.ParseError as e:
        logger.warning("Relacionamentos do DOCX ilegiveis: %s", e)
        return {}

    mapa: dict[str, str] = {}
    for rel in raiz:
        tipo = rel.get("Type", "")
        if not tipo.endswith("/image"):
            continue
        alvo = (rel.get("Target") or "").lstrip("/")
        identificador = rel.get("Id") or ""
        if alvo and identificador:
            mapa[identificador] = alvo
    return mapa


def _detectar_mime(caminho_abs: str) -> str:
    """Tipo da imagem pela ASSINATURA — a extensao `.bin` nao diz nada."""
    try:
        with open(caminho_abs, "rb") as f:
            inicio = f.read(8)
    except OSError:
        return ""
    for assinatura, mime in _ASSINATURAS.items():
        if inicio.startswith(assinatura):
            return mime
    return ""


def ler_telas(pasta_raiz: str) -> list[TelaTraducao]:
    """
    Percorre o documento e devolve as telas na ordem em que aparecem.

    O documento e uma sequencia de tabelas: uma de cabecalho (com `Slide ID`,
    `Layer ID` ou `Scene ID` e o print) seguida da tabela de textos daquele
    trecho. A tabela de cabecalho ABRE uma tela; as tabelas de texto seguintes
    acumulam nela ate a proxima abrir.
    """
    caminho = os.path.join(pasta_raiz, DOCUMENTO.replace("/", os.sep))
    if not os.path.isfile(caminho):
        return []

    with open(caminho, "r", encoding="utf-8", errors="replace") as f:
        documento = f.read()

    imagens = _mapa_de_imagens(pasta_raiz)
    telas: list[TelaTraducao] = []
    atual: TelaTraducao | None = None

    for tabela in _RE_TABELA.findall(documento):
        linhas = _RE_LINHA.findall(tabela)
        if not linhas:
            continue

        primeira = _celulas(linhas[0])
        rotulo = _so_letras(primeira[0]) if primeira else ""

        # --- tabela de cabecalho: abre uma tela nova ----------------------
        if rotulo in ("slideid", "layerid", "sceneid"):
            nome = _RE_NOME_TELA.search(tabela)
            atual = TelaTraducao(
                nome=(nome.group(1) if nome else primeira[1] if len(primeira) > 1 else rotulo),
                identificador=primeira[1] if len(primeira) > 1 else "",
            )
            embed = _RE_EMBED.search(tabela)
            if embed:
                alvo = imagens.get(embed.group(1), "")
                absoluto = os.path.join(pasta_raiz, alvo.replace("/", os.sep))
                if alvo and os.path.isfile(absoluto):
                    mime = _detectar_mime(absoluto)
                    if mime:
                        atual.caminho_imagem = absoluto
                        atual.mime = mime
                    else:
                        logger.info(
                            "Tela '%s': imagem em formato nao reconhecido (%s).",
                            atual.nome, alvo,
                        )
            telas.append(atual)
            continue

        # --- tabela de textos: acumula na tela corrente -------------------
        if not _e_cabecalho_de_textos(primeira):
            continue
        for linha in linhas[1:]:
            celulas = _celulas(linha)
            if len(celulas) > COLUNA_TRADUCAO and celulas[COLUNA_TRADUCAO]:
                if atual is None:
                    # Textos antes de qualquer cabecalho de tela: acontece na
                    # tabela de nomes de cena. Guardados numa tela sem print,
                    # para nao sumirem da revisao.
                    atual = TelaTraducao(nome="(sem tela)")
                    telas.append(atual)
                atual.textos.append(celulas[COLUNA_TRADUCAO])

    return telas


def intervalos_da_coluna_traducao(documento: str) -> list[tuple[int, int]]:
    """
    Posicoes (inicio, fim) de cada `<w:t>` que vive na coluna `Translation`.

    E o que permite ao extrator revisar SO essa coluna, preservando a ancora
    por intervalo bruto que o resto do sistema usa. Trabalha sobre o texto do
    documento inteiro, e nao sobre pedacos, justamente para que as posicoes
    sejam absolutas.

    Sem isto, o extrator pegaria os quatro campos de cada linha: o `ID` (que o
    Storyline usa para casar o texto na reimportacao), o `Type` (nome do objeto
    no editor) e o `Source Text` (o original de referencia) — nenhum deles
    revisavel, e dois deles perigosos de reescrever.
    """
    intervalos: list[tuple[int, int]] = []

    for tabela in _RE_TABELA.finditer(documento):
        corpo = tabela.group(0)
        base = tabela.start()

        linhas = list(_RE_LINHA.finditer(corpo))
        if not linhas or not _e_cabecalho_de_textos(_celulas(linhas[0].group(0))):
            continue

        for linha in linhas[1:]:
            celulas = list(_RE_CELULA.finditer(linha.group(0)))
            if len(celulas) <= COLUNA_TRADUCAO:
                continue
            celula = celulas[COLUNA_TRADUCAO]
            deslocamento = base + linha.start() + celula.start()
            for texto in _RE_TEXTO.finditer(celula.group(0)):
                intervalos.append(
                    (deslocamento + texto.start(1), deslocamento + texto.end(1))
                )

    return intervalos
