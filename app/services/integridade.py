"""
services/integridade.py
=======================

Verificacao ESTATICA de integridade do pacote (P6.2 / v1.5 §6).

O que isto responde
-------------------
Boa parte do "o curso nao funciona" nao precisa de navegador nem de IA para
ser detectada: um `src` apontando para arquivo que nao existe, um video de 0
byte, um link para uma ancora que ninguem definiu, um `onclick` chamando uma
funcao que nao esta no pacote. Tudo isso esta escrito no fonte e e
determinístico — custo zero por execucao, resultado objetivo.

O que isto NAO e
----------------
**Nao e QA funcional.** Nao clica em botao, nao executa JavaScript, nao
verifica se a navegacao faz sentido nem se o SCORM conversa com o LMS. Essas
perguntas exigem executar o curso (P3) e, antes disso, uma decisao de produto
que segue pendente: **P6.4 — o sistema entra em QA funcional?** (v1.5 §6).
Enquanto ela nao for tomada, o que existe aqui e o que da para afirmar sem
executar nada, e o relatorio precisa dizer isso.

Falso positivo e o risco principal
----------------------------------
Um SCORM real e cheio de referencia gerada em tempo de execucao, caminho
montado por concatenacao e biblioteca de terceiros. Apontar tudo o que parece
quebrado encheria o relatorio de ruido e ensinaria o revisor a ignorar a
secao inteira — que e pior do que nao ter a verificacao. Por isso cada
checagem abaixo e deliberadamente CONSERVADORA, e cada exclusao esta
comentada com o motivo.
"""

from __future__ import annotations

import logging
import os
import re
from urllib.parse import unquote, urlparse

logger = logging.getLogger(__name__)

EXTENSOES_ANALISADAS: tuple[str, ...] = (".html", ".htm", ".xhtml")

# Extensoes tratadas como MIDIA para a checagem de arquivo vazio.
EXTENSOES_MIDIA: tuple[str, ...] = (
    ".mp4", ".webm", ".ogg", ".mp3", ".wav", ".m4a",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
    ".vtt", ".srt",
)

_MAX_BYTES_ARQUIVO = 2 * 1024 * 1024

_RE_REFERENCIA = re.compile(
    r"""(?:src|href)\s*=\s*(?P<aspa>["'])(?P<alvo>[^"']+)(?P=aspa)""",
    re.IGNORECASE,
)
_RE_ID = re.compile(r"""\b(?:id|name)\s*=\s*(["'])([^"']+)\1""", re.IGNORECASE)
_RE_ONCLICK = re.compile(
    r"""\bon\w+\s*=\s*(["'])\s*(?P<chamada>[A-Za-z_$][\w$.]*)\s*\(""",
    re.IGNORECASE,
)
_RE_FUNCAO = re.compile(
    r"""(?:function\s+([A-Za-z_$][\w$]*)|"""
    r"""(?:var|let|const)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:function|\()|"""
    r"""([A-Za-z_$][\w$]*)\s*[:=]\s*function)"""
)

# Objetos que o proprio navegador ou o runtime SCORM fornecem: chamar
# `window.print()` ou `API.LMSFinish()` num `onclick` nao e funcao ausente.
_GLOBAIS_CONHECIDOS = {
    "window", "document", "parent", "top", "self", "console", "alert",
    "confirm", "prompt", "settimeout", "setinterval", "api", "api_1484_11",
    "scorm", "pipwerks", "jquery", "$", "location", "history", "navigator",
    "math", "json", "object", "array", "string", "number", "boolean", "date",
    "return", "javascript", "void", "this", "new", "typeof",
}


def _e_externa(alvo: str) -> bool:
    """
    Referencia que NAO aponta para dentro do pacote.

    Excluidas de proposito: `http(s)`, `//cdn...`, `mailto:`, `tel:`,
    `data:` e `javascript:`. Nenhuma delas pode ser conferida sem rede — e
    apontar "link externo nao verificado" em cada uma tornaria o relatorio
    inutil num curso que cita fontes.
    """
    baixo = alvo.strip().lower()
    if baixo.startswith(("http://", "https://", "//", "mailto:", "tel:",
                         "data:", "javascript:", "blob:", "about:")):
        return True
    return bool(urlparse(alvo).scheme)


def _resolver(base_arquivo: str, pasta_raiz: str, alvo: str) -> str | None:
    """Caminho absoluto do alvo, ou None se sair do pacote."""
    limpo = unquote(alvo.split("#", 1)[0].split("?", 1)[0]).strip()
    if not limpo:
        return None
    if limpo.startswith("/"):
        caminho = os.path.normpath(os.path.join(pasta_raiz, limpo.lstrip("/")))
    else:
        caminho = os.path.normpath(
            os.path.join(os.path.dirname(base_arquivo), limpo)
        )
    # Fora da raiz: nao e nosso para julgar (e seria path traversal).
    raiz = os.path.normpath(pasta_raiz)
    if not caminho.startswith(raiz):
        return None
    return caminho


def _apontamento(arquivo: str, trecho: str, justificativa: str) -> dict:
    """
    Monta o dicionario no mesmo formato que a IA produz.

    `objetivo=False` sempre: nao ha texto substituto a aplicar — a correcao e
    repor o arquivo, criar a ancora ou definir a funcao. `escopo=Interface`
    porque o dono disso e o DG/tecnico, nao o revisor de texto.

    A categoria e `Qualidade Instrucional` por falta de uma melhor: criar uma
    categoria "Integridade" mudaria o enum que alimenta o schema da resposta da
    IA, e essa troca nao vale o risco de mexer no contrato de medicao (ver a
    nota no topo de `services/marca.py`). A justificativa comeca com
    "[Integridade]" para o revisor distinguir na hora da leitura.
    """
    return {
        "arquivo": arquivo,
        "trecho_original": trecho,
        "sugestao": "",
        "justificativa": "[Integridade] " + justificativa,
        "categoria": "Qualidade Instrucional",
        "severidade": "Alta",
        "objetivo": False,
        "regra_origem": "verificacao estatica de integridade",
        "escopo": "Interface",
    }


def verificar_pacote(pasta_raiz: str) -> list[dict]:
    """
    Varre o pacote e devolve apontamentos de integridade.

    Quatro checagens, todas conservadoras:
        1. `src`/`href` local apontando para arquivo que nao existe;
        2. arquivo de midia com 0 byte;
        3. ancora `#id` sem `id`/`name` correspondente NO MESMO arquivo;
        4. `onclick="funcao()"` sem `function funcao` em lugar nenhum.
    """
    apontamentos: list[dict] = []
    vistos: set[tuple[str, str]] = set()

    def registrar(rel: str, trecho: str, motivo: str) -> None:
        chave = (rel, trecho)
        if chave in vistos:
            return
        vistos.add(chave)
        apontamentos.append(_apontamento(rel, trecho, motivo))

    # --- Passo 1: inventario --------------------------------------------
    # Nomes de funcao sao colhidos do pacote INTEIRO (js e html), porque a
    # funcao chamada num `onclick` costuma estar noutro arquivo.
    funcoes: set[str] = set()
    paginas: list[str] = []
    for pasta, _dirs, arquivos in os.walk(pasta_raiz):
        for nome in arquivos:
            caminho = os.path.join(pasta, nome)
            baixo = nome.lower()
            if baixo.endswith(EXTENSOES_ANALISADAS):
                paginas.append(caminho)
            if not baixo.endswith(EXTENSOES_ANALISADAS + (".js",)):
                continue
            try:
                if os.path.getsize(caminho) > _MAX_BYTES_ARQUIVO:
                    continue
                with open(caminho, "r", encoding="utf-8", errors="replace") as fh:
                    conteudo = fh.read()
            except OSError:
                continue
            for achado in _RE_FUNCAO.finditer(conteudo):
                nome_funcao = next((g for g in achado.groups() if g), None)
                if nome_funcao:
                    funcoes.add(nome_funcao.lower())

    # --- Passo 2: midia vazia -------------------------------------------
    for pasta, _dirs, arquivos in os.walk(pasta_raiz):
        for nome in arquivos:
            if not nome.lower().endswith(EXTENSOES_MIDIA):
                continue
            caminho = os.path.join(pasta, nome)
            try:
                if os.path.getsize(caminho) > 0:
                    continue
            except OSError:
                continue
            rel = os.path.relpath(caminho, pasta_raiz).replace("\\", "/")
            registrar(
                rel, nome,
                "Arquivo de midia com 0 byte: ele existe no pacote, entao "
                "nenhuma checagem de link o acusa, mas nao vai tocar nem "
                "aparecer no curso.",
            )

    # --- Passo 3: referencias, ancoras e handlers ------------------------
    for caminho in paginas:
        try:
            if os.path.getsize(caminho) > _MAX_BYTES_ARQUIVO:
                continue
            with open(caminho, "r", encoding="utf-8", errors="replace") as fh:
                conteudo = fh.read()
        except OSError:
            continue

        rel = os.path.relpath(caminho, pasta_raiz).replace("\\", "/")
        ids = {m.group(2).lower() for m in _RE_ID.finditer(conteudo)}

        for achado in _RE_REFERENCIA.finditer(conteudo):
            alvo = achado.group("alvo").strip()
            if not alvo or _e_externa(alvo):
                continue

            if alvo.startswith("#"):
                ancora = alvo[1:].lower()
                # `#` sozinho e `#top` sao idiomas de "link que nao navega".
                if not ancora or ancora == "top" or ancora in ids:
                    continue
                registrar(
                    rel, alvo,
                    f"Ancora '{alvo}' sem elemento correspondente nesta "
                    "pagina: o link existe e nao leva a lugar nenhum.",
                )
                continue

            # Caminho montado por template/JS (`{{x}}`, `${x}`) nao e
            # conferivel estaticamente — apontar seria falso positivo certo.
            if any(sinal in alvo for sinal in ("{", "}", "$", "<%", "javascript")):
                continue

            destino = _resolver(caminho, pasta_raiz, alvo)
            if destino is None or os.path.exists(destino):
                continue
            registrar(
                rel, alvo,
                f"Referencia para '{alvo}', que nao existe no pacote. "
                "Imagem/pagina/arquivo ausente aparece como quebrado no LMS.",
            )

        for achado in _RE_ONCLICK.finditer(conteudo):
            chamada = achado.group("chamada")
            raiz_chamada = chamada.split(".")[0].lower()
            # Metodo de objeto (`player.play()`) e global do navegador ficam de
            # fora: nao da para afirmar que nao existem sem executar.
            if "." in chamada or raiz_chamada in _GLOBAIS_CONHECIDOS:
                continue
            if raiz_chamada in funcoes:
                continue
            registrar(
                rel, f"{chamada}()",
                f"O handler chama '{chamada}()', que nao esta definida em "
                "nenhum arquivo do pacote. O clique nao faz nada e o erro so "
                "aparece no console do navegador.",
            )

    logger.info(
        "Verificacao estatica de integridade: %d apontamento(s) em %d pagina(s).",
        len(apontamentos), len(paginas),
    )
    return apontamentos
