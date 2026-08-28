"""
Fusao de runs vizinhos de formatacao identica em PPTX/DOCX.

Por que este modulo existe
--------------------------
Achado em 2026-08-28, no gabarito do Santander (revisao #55, PPTX de 84
slides). A extracao de PPTX/DOCX manda para a IA **um run de texto por
fragmento** (`<a:t>` no slide, `<w:t>` no documento), e um run NAO e uma frase:
e um pedaco de frase que o Office resolveu separar. O que separa nem sempre e
formatacao — e frequentemente e o **corretor ortografico**, que marca a palavra
que ele nao conhece com `err="1"` e, so por isso, a coloca num run proprio.

Medido naquele deck: 1.068 paragrafos viraram 1.360 fragmentos; **256 pares de
runs colados** (sem quebra de linha entre eles), e **45 dos 135 apontamentos
(33%) nasceram de um pedaco de frase**. A taxa de rejeicao dos apontamentos
nascidos de pedaco foi de **45%**, contra 21% dos nascidos de fragmento
inteiro — mais que o dobro. Entre eles, 15 apontamentos cujo trecho era
exatamente uma palavra marcada pelo corretor do PowerPoint (`carteirizados`,
`geocarteirizacao`, `Superforms`, `Pronampe`, `Getpay`, `Finimp`, `chatbot`):
**11 dos 15 foram rejeitados**. Ou seja: era o corretor do PowerPoint decidindo
o que a nossa IA revisava fora de contexto.

E nao era so ruido. No slide 52 o paragrafo era:

    <a:r> ... <a:t>Consulte em: Hub de Conhecimento B1 e </a:t></a:r>
    <a:r> ... err="1" ... <a:t>Now</a:t></a:r>

A IA recebeu **so o primeiro run**, disse com razao que "o trecho termina de
forma abrupta com a conjuncao 'e'" — um falso positivo que a nossa
fragmentacao FABRICOU —, a sugestao foi completada a mao para "...B1 e Now" e
aplicada sobre o primeiro run. O segundo run continuava com `Now`. O pacote
entregue ao cliente ficou com **"Now Now"**, e a Revvo desfez a mao.

E a mesma decisao que o `.srt` tomou ao contrario e por escrito na Fase 1: "a
unidade extraida e o bloco inteiro, nao a linha — legenda e quebrada em duas
linhas por largura de tela, no meio da frase, e revisar meia frase daria
revisao ruim". PPTX e DOCX nunca receberam esse tratamento.

O que a fusao faz, e o que ela recusa fazer
-------------------------------------------
Funde **apenas** runs que sao vizinhos IMEDIATOS no mesmo paragrafo e cuja
formatacao e byte a byte identica depois de remover os atributos que NAO sao
formatacao (`err`, `dirty`, `smtClean`, `smtId`, `noProof` e os `w:rsid*` do
Word — marcas de corretor e de autosalvamento). Nada mais.

Consequencia direta: o texto que a IA le passa a ser a frase, e o texto do
paragrafo continua **byte a byte o mesmo**. A aparencia nao muda porque a
formatacao dos runs fundidos era, por construcao, a mesma.

Recusa fundir:

- runs separados por qualquer coisa (`<a:br/>`, `<a:fld>`, um run vazio):
  colar textos que o Office renderiza em linhas diferentes inventaria um texto
  que ninguem ve;
- runs com formatacao de verdade diferente — negrito, corpo, cor, fonte,
  hiperlink (o `<a:hlinkClick>` vive dentro do `rPr`, entao entra na
  assinatura). Medido no mesmo deck: **115 dos 256 pares (45%) sao deste
  caso**, e fundi-los perderia o negrito do meio da frase;
- runs que contem qualquer coisa alem de `rPr` + UM `<t>` — no Word um `<w:r>`
  pode conter `<w:br/>`, `<w:tab/>`, `<w:drawing>`, e a ORDEM importa.

Por que reescrever o arquivo em vez de so agrupar na leitura
------------------------------------------------------------
A ancora deste sistema e um intervalo de BYTES dentro de um `<t>` (ver
`services/ancoragem.py`). Um fragmento que atravessasse dois runs teria de
ancorar sobre a marcacao entre eles (`</a:t></a:r><a:r>...<a:t>`), e escrever
ali destruiria o XML. Fundir os runs NO ARQUIVO mantem o modelo de ancoragem
intacto — que e a peca deste sistema com o maior custo de erro — e faz o
fragmento coincidir com o que esta no arquivo, que e a condicao para a
aplicacao funcionar.

O arquivo reescrito e o da pasta extraida, que e tambem a origem do pacote
entregue. Isso e deliberado e tem preco declarado: o PPTX que o cliente baixa
tem os runs fundidos mesmo onde nenhuma correcao foi aplicada. E a mesma
operacao que o proprio PowerPoint faz ao editar texto, o texto nao muda e a
formatacao nao muda — mas e uma mudanca de estrutura, e por isso esta escrita
aqui em vez de acontecer em silencio.

Idempotente: rodar de novo sobre o resultado nao muda nada.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

# Os dois dialetos de OOXML que este sistema le. O prefixo muda, a forma nao.
DIALETO_PPTX = "a"   # DrawingML — texto de slide
DIALETO_DOCX = "w"   # WordprocessingML — texto de paragrafo

# Atributos que NAO sao formatacao e por isso saem da assinatura. Sao eles que
# partem o paragrafo: `err` e a marca do corretor ortografico (a origem do
# "Now Now"), `dirty`/`smtClean`/`smtId` sao do autosalvamento e das
# "smart tags", e os `w:rsid*` do Word sao identificadores de sessao de edicao.
_RUIDO_ATRIBUTO = re.compile(
    rb'\s+(?:err|dirty|smtClean|smtId|noProof|w:rsid[A-Za-z]*)="[^"]*"'
)


def _compilar(ns: str) -> dict[str, re.Pattern]:
    n = ns.encode("ascii")
    return {
        # Paragrafo. Aceita atributos (`<w:p w14:paraId="...">`) e o vazio
        # `<w:p/>`, que nao tem run nenhum e passa intacto.
        "paragrafo": re.compile(
            rb"<" + n + rb":p(?:\s[^>]*)?>.*?</" + n + rb":p>", re.S
        ),
        # Run. `<a:r>` nao tem atributos; `<w:r>` pode ter (rsid).
        "run": re.compile(
            rb"<" + n + rb":r(?:\s[^>]*)?>(.*?)</" + n + rb":r>", re.S
        ),
        "rpr": re.compile(
            rb"<" + n + rb":rPr(?:\s[^>]*)?/>|<" + n + rb":rPr(?:\s[^>]*)?>.*?</"
            + n + rb":rPr>", re.S
        ),
        # O `<t>` e o conteudo dele, com a tag de abertura separada para poder
        # reaproveita-la (e nela que vive o `xml:space`).
        "texto": re.compile(
            rb"(<" + n + rb":t(?:\s[^>]*)?>)(.*?)(</" + n + rb":t>)", re.S
        ),
    }


_PADROES = {
    DIALETO_PPTX: _compilar(DIALETO_PPTX),
    DIALETO_DOCX: _compilar(DIALETO_DOCX),
}


class _Run:
    """Um run decomposto, ou `None` em `simples` quando ele nao e fundivel."""

    __slots__ = ("abertura", "rpr", "assinatura", "tag_t", "texto", "simples",
                 "inicio", "fim", "bruto")

    def __init__(self, m: re.Match, pad: dict[str, re.Pattern]) -> None:
        self.bruto = m.group(0)
        self.inicio, self.fim = m.start(), m.end()
        corpo = m.group(1)
        fim_abertura = self.bruto.find(b">") + 1
        self.abertura = self.bruto[:fim_abertura]

        mr = pad["rpr"].search(corpo)
        self.rpr = mr.group(0) if mr else b""
        self.assinatura = _RUIDO_ATRIBUTO.sub(b"", self.rpr)

        textos = pad["texto"].findall(corpo)
        resto = corpo
        if mr:
            resto = resto[: mr.start()] + resto[mr.end():]
        resto = pad["texto"].sub(b"", resto)
        # Fundivel so se o run for exatamente [rPr opcional] + UM <t>, e nada
        # mais. Um `<w:r>` com `<w:br/>` ou `<w:drawing>` depende da ORDEM dos
        # filhos, e fundir embaralharia o documento.
        self.simples = len(textos) == 1 and not resto.strip()
        if self.simples:
            self.tag_t, self.texto, _fecha = textos[0]
        else:
            self.tag_t, self.texto = b"", b""


def _fundir_paragrafo(bloco: bytes, pad: dict[str, re.Pattern], ns: str) -> tuple[bytes, int]:
    """Funde as cadeias de runs identicos de UM paragrafo."""
    runs = [_Run(m, pad) for m in pad["run"].finditer(bloco)]
    if len(runs) < 2:
        return bloco, 0

    n = ns.encode("ascii")
    saida = bytearray()
    cursor = 0
    fusoes = 0
    i = 0
    while i < len(runs):
        atual = runs[i]
        grupo = [atual]
        j = i + 1
        while (
            atual.simples
            and j < len(runs)
            and runs[j].simples
            # Vizinho IMEDIATO: nada entre o fim de um e o inicio do outro.
            # E aqui que `<a:br/>` e `<a:fld>` barram a fusao.
            and runs[j].inicio == grupo[-1].fim
            and runs[j].assinatura == grupo[0].assinatura
        ):
            grupo.append(runs[j])
            j += 1

        if len(grupo) > 1:
            saida += bloco[cursor:grupo[0].inicio]
            junto = b"".join(r.texto for r in grupo)
            tag = grupo[0].tag_t
            # `xml:space="preserve"` precisa sobreviver: no Word e ele que
            # segura espaco no inicio/fim do texto. Propaga se QUALQUER run
            # fundido o tinha, ou se o texto junto tem espaco na borda.
            precisa = any(b'xml:space="preserve"' in r.tag_t for r in grupo) or (
                junto != junto.strip()
            )
            if precisa and b'xml:space="preserve"' not in tag:
                tag = tag[:-1] + b' xml:space="preserve">'
            saida += (
                grupo[0].abertura + grupo[0].rpr + tag + junto
                + b"</" + n + b":t></" + n + b":r>"
            )
            cursor = grupo[-1].fim
            fusoes += len(grupo) - 1
        i = j if len(grupo) > 1 else i + 1

    saida += bloco[cursor:]
    return bytes(saida), fusoes


def fundir_runs_identicos(bruto: bytes, dialeto: str) -> tuple[bytes, int]:
    """
    Funde os runs vizinhos de formatacao identica de um XML de OOXML.

    Args:
        bruto: o XML do slide (`ppt/slides/slideN.xml`) ou do documento
            (`word/document.xml`), em BYTES — nunca texto: o intervalo da
            ancora e contado em bytes, e decodificar aqui deslocaria tudo.
        dialeto: `DIALETO_PPTX` ou `DIALETO_DOCX`.

    Returns:
        (xml, fusoes) — `fusoes` e quantos runs desapareceram. Zero significa
        que nada mudou, e nesse caso o retorno e o objeto original.
    """
    pad = _PADROES.get(dialeto)
    if pad is None:
        raise ValueError(f"dialeto OOXML desconhecido: {dialeto!r}")

    total = 0
    saida = bytearray()
    cursor = 0
    for m in pad["paragrafo"].finditer(bruto):
        novo, fusoes = _fundir_paragrafo(m.group(0), pad, dialeto)
        if fusoes:
            saida += bruto[cursor:m.start()]
            saida += novo
            cursor = m.end()
            total += fusoes
    if not total:
        return bruto, 0
    saida += bruto[cursor:]
    return bytes(saida), total
