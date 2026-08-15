"""
app/services/extracao/srt.py
============================

Extracao de falas de legenda `.srt` — o primeiro formato a sair do
`tasks.py` (Etapa 13, ARQ-1).

Por que o SRT foi o PRIMEIRO
----------------------------
Nao por ser o mais importante: por ser o mais isolado, e por ja ter contrato.

- **quatro funcoes e tres pontos de chamada** dentro do worker, contra 12
  funcoes e dependencia cruzada da extracao de HTML/JS/DOCX;
- **26 verificacoes ja existentes** (`scripts/testar_legendas.py`) exercitam
  este caminho ponta a ponta, incluindo a entrega do arquivo final. Extrair
  codigo sem contrato e refatorar no escuro — aqui o contrato veio antes;
- e nao compartilha nenhum utilitario com os outros formatos: `.srt` e o unico
  formato aceito que **nao e container**, entao nao passa por `zipfile`, por
  varredura de pasta nem pelos filtros de arquivo ignorado.

O que NAO mudou nesta extracao
------------------------------
Nada de comportamento. As quatro funcoes vieram byte a byte (docstrings
inclusive), e `tasks.py` as reimporta com os nomes antigos — entao os tres
pontos de chamada e o teste continuam intactos. O que mudou e onde o codigo
mora.

A trava contra o defeito classico de decomposicao
-------------------------------------------------
Copiar e esquecer de apagar o original: as duas copias vivem, alguem edita uma,
e elas divergem **em silencio** — nenhum teste acusa, porque cada uma passa
sozinha. Por isso a secao 7 do `testar_legendas` exige IDENTIDADE de objeto
(`tasks._extrair_de_srt is srt.extrair`) e que a implementacao nao exista mais
no fonte do worker. Igualdade de resultado nao serviria: duas copias iguais dao
o mesmo resultado no dia da copia, que e exatamente quando ninguem procura.
"""

from __future__ import annotations

import os
import re

from app.services.ancoragem import COD_TEXTO_SRT, ancora_span

# Linha de tempo de uma legenda .srt: `00:00:01,000 --> 00:00:04,000`.
# Aceita virgula (padrao SRT) e ponto (gerado por algumas ferramentas), hora
# com um ou dois digitos, e milissegundos com 1 a 3 casas — todas variacoes
# vistas em arquivo real. O que vem depois na linha (coordenadas de posicao,
# que o formato permite) e ignorado de proposito.
# O `\r?` antes do `$` e obrigatorio, nao decorativo: em modo MULTILINE o `$`
# casa antes do `\n`, e num arquivo CRLF sobra um `\r` no meio — sem ele a
# regex nao reconhece NENHUMA legenda gerada no Windows, que sao quase todas.
RE_TEMPO = re.compile(
    r"^[ \t]*(\d{1,3}:\d{2}:\d{2}[,.]\d{1,3})[ \t]*-->[ \t]*"
    r"(\d{1,3}:\d{2}:\d{2}[,.]\d{1,3})[^\r\n]*\r?$",
    re.M,
)

# Fim de um bloco de legenda: uma linha vazia (ou so com espacos). Precisa
# ser a MESMA nocao de "linha em branco" que `ancoragem.codificar` recusa no
# texto novo — se divergissem, um ajuste aceito por uma poderia partir um
# bloco segundo a outra.
RE_SEPARADOR = re.compile(r"\r?\n[ \t]*\r?\n")

# Nome do arquivo unico dentro da pasta de trabalho de uma revisao de .srt.
# Fixo de proposito: o nome que o usuario enviou e metadado de exibicao e
# nunca vira caminho em disco (mesma regra do upload).
NOME_INTERNO = "legenda.srt"


def detectar(caminho: str) -> bool:
    """
    Reconhece uma legenda .srt pelo conteudo (Fase 1 — roteiros).

    Diferente de todos os outros formatos aceitos, o .srt NAO e um container:
    e texto puro. Entao a deteccao nao pode ser por assinatura de bytes — o
    que identifica o formato e a presenca de LINHA DE TEMPO, que nenhum outro
    tipo de texto tem:

        00:00:01,000 --> 00:00:04,000

    Le so o comeco do arquivo: uma legenda de duas horas nao precisa ser
    carregada inteira para sabermos o que ela e.
    """
    try:
        with open(caminho, "rb") as f:
            inicio = f.read(8192)
    except OSError:
        return False
    # errors="replace": a deteccao nao pode falhar por causa de um byte
    # invalido; a leitura de verdade decide o encoding depois.
    return bool(RE_TEMPO.search(inicio.decode("utf-8", errors="replace")))


def ler_texto(caminho_abs: str) -> tuple[str, str]:
    """
    Le uma legenda como texto e devolve (conteudo, encoding).

    O extrator e o aplicador de ajustes usam ESTA MESMA funcao, pelo mesmo
    motivo de `_ler_texto_html`: se cada um decidisse o encoding por conta
    propria, as posicoes gravadas na ancora poderiam nao corresponder ao texto
    lido na hora de escrever.

    UTF-8 primeiro; latin-1 so depois de o UTF-8 falhar, porque legenda antiga
    ainda circula nesse encoding e tentar latin-1 antes decodificaria errado um
    arquivo que era valido (latin-1 aceita qualquer byte, entao nunca falha —
    se viesse primeiro, venceria sempre).

    Um eventual BOM e mantido no texto de proposito: ele fica antes do numero
    da primeira legenda, longe de qualquer fala, e preserva-lo faz o texto
    reproduzir os bytes originais — que e o que a validacao de `pacote.py`
    exige antes de gravar.
    """
    with open(caminho_abs, "rb") as f:
        bruto = f.read()
    try:
        return bruto.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return bruto.decode("latin-1"), "latin-1"


def extrair(caminho_abs: str, caminho_rel: str) -> list[dict]:
    """
    Extrai as FALAS de uma legenda .srt (Fase 1 — roteiros).

    Estrutura do formato:

        12                                <- numero da legenda   (nao revisar)
        00:00:07,500 --> 00:00:11,200     <- linha de tempo      (nao revisar)
        Analise a operacao e construa     <- fala                (REVISAR)
        o parecer final.                  <- continuacao da fala (REVISAR)
                                          <- linha em branco: fim do bloco

    Duas decisoes que valem registro:

    1. A unidade extraida e o BLOCO INTEIRO, com as quebras de linha internas,
       e nao cada linha. Uma legenda e quebrada em duas linhas por limite de
       largura na tela, no meio da frase: mandar "Analise a operacao e
       construa" sozinho para a IA daria uma revisao sobre meia frase. O custo
       aceito e que uma sugestao possa vir sem a quebra, juntando as duas
       linhas — visivel para quem revisa, e preferivel a revisar picado.

    2. O numero e o tempo NUNCA entram. Corrigir "12" ou um timestamp
       dessincronizaria a legenda do video inteiro a partir dali — e nao ha
       nada de linguistico ali para revisar.

    O `tela` de cada fragmento fica sendo o numero e o tempo de entrada, para
    o revisor localizar a fala no video direto pelo relatorio.
    """
    texto, _ = ler_texto(caminho_abs)

    fragmentos: list[dict] = []

    for tempo in RE_TEMPO.finditer(texto):
        # A fala comeca na linha seguinte a linha de tempo...
        quebra = texto.find("\n", tempo.end())
        if quebra == -1:
            continue
        inicio = quebra + 1

        # ...e vai ate a linha em branco que fecha o bloco (ou o fim).
        fim_bloco = RE_SEPARADOR.search(texto, inicio)
        fim = fim_bloco.start() if fim_bloco else len(texto)

        cru = texto[inicio:fim]
        fala = cru.strip()
        if not fala:
            continue

        # A ancora aponta a fala SEM os espacos das pontas, para o intervalo
        # corresponder byte a byte ao `trecho_original` gravado — mesma regra
        # do extrator de HTML. O indice e de CARACTERE no texto decodificado,
        # que e o que `aplicar_em_conteudo` recebe.
        desloc = len(cru) - len(cru.lstrip())
        ini = inicio + desloc

        fragmentos.append(
            {
                "arquivo": caminho_rel,
                "texto": fala,
                "tipo": "legenda",
                "elemento": "srt:fala",
                "tela": f"{tempo.group(1)} --> {tempo.group(2)}",
                "ancora": ancora_span(ini, ini + len(fala), COD_TEXTO_SRT),
            }
        )

    return fragmentos


def varrer(pasta_raiz: str) -> list[dict]:
    """Varredura de uma revisao de legenda: ha exatamente um arquivo."""
    caminho = os.path.join(pasta_raiz, NOME_INTERNO)
    if not os.path.isfile(caminho):
        return []
    return extrair(caminho, NOME_INTERNO)
