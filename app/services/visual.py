"""
services/visual.py
==================

Em quais formatos a análise de telas ACONTECE — a lista, num lugar só.

Por que este módulo existe
--------------------------
P0.3 do release de 31/08. A caixa "Telas" da tela de upload pode ser marcada
para qualquer formato. Para PPTX ela **não faz nada**: `_montar_telas` devolve
lista vazia, nenhuma imagem é enviada, nada é cobrado — e o usuário só descobre
isso no quadro de cobertura, **depois** da revisão terminar.

Não custa dinheiro; custa promessa. Alguém que marcou "Telas" num PPTX e
recebeu um relatório sem apontamento visual tem todo direito de ler aquilo como
*"olharam e está tudo bem"*, que é exatamente a leitura que este projeto
persegue desde 2026-08-02.

A lista mora aqui, e não em três lugares
----------------------------------------
Esta informação é precisada em três pontos: o **worker** (para não tentar), a
**tela** (para não oferecer) e a **cobertura** (para declarar). Escrever a lista
em cada um garante que um dia elas divergem — e o `testar_visual` existe, em
parte, porque isso já aconteceu com as abas de entrada.

Então: `_montar_telas` LÊ daqui, o endpoint `/api/v1/capacidades` LÊ daqui, e a
tela recebe do endpoint. Uma lista, três leitores.

O que a lista NÃO diz
---------------------
Não diz que a análise vai rodar nos formatos que estão fora dela. Para SCORM e
`.zip` publicado a análise **pode** rodar — e ainda assim falha se não houver
navegador, se a renderização não capturar nada ou se todos os lotes visuais se
perderem. Essa é a pergunta do P0.2 (o que de fato aconteceu), e ela se responde
com registro de execução, não com esta lista.
"""

from __future__ import annotations

# Extensões em que a análise de telas NUNCA roda nesta versão.
#
# `.pptx` — renderizar uma apresentação exigiria LibreOffice headless
#   (`soffice --convert-to`). Medido em 2026-08-28: esta máquina tem PowerPoint
#   e não tem `soffice`, e a produção vai para VM Linux, onde PowerPoint não
#   existe. Não é uma limitação de código: é uma dependência que ainda não foi
#   provisionada.
# `.srt` — legenda não tem tela. Não há o que renderizar nem o que capturar.
EXTENSOES_SEM_ANALISE_VISUAL: tuple[str, ...] = (".pptx", ".srt")

# Roda, mas só sob condição — e a condição está escrita para quem lê a tela.
EXTENSOES_VISUAL_CONDICIONAL: dict[str, str] = {
    ".docx": (
        "Só quando o Word for a exportação de tradução do Storyline, que já "
        "traz um print de cada tela. Um Word comum não tem telas."
    ),
}

# A frase que a tela mostra. Vem do servidor de propósito: uma limitação com
# duas redações é uma limitação que vai ser corrigida em um lugar só.
AVISOS_SEM_ANALISE_VISUAL: dict[str, str] = {
    ".pptx": (
        "PPTX: o texto dos slides é revisado. A aparência gráfica, o "
        "posicionamento e a legibilidade visual dos slides não são analisados "
        "nesta versão."
    ),
    ".srt": (
        "SRT: o texto das legendas é revisado. Legenda não tem tela, então não "
        "há análise visual — e o vídeo em si não é verificado nesta versão."
    ),
}

# Formatos internos (o que `_detectar_formato` devolve) que correspondem às
# extensões acima. O worker raciocina em formato, a tela em extensão; esta
# tradução existe para que o worker possa LER a mesma lista em vez de manter
# uma segunda.
_EXTENSAO_POR_FORMATO: dict[str, str] = {
    "pptx": ".pptx",
    "docx": ".docx",
    "srt": ".srt",
}


def formato_tem_analise_visual(formato: str) -> bool:
    """
    Este formato pode gerar telas para análise?

    `False` significa "nunca, nesta versão". `True` significa "pode" — e não
    "vai": SCORM sem navegador disponível, ou DOCX que não é export de
    tradução, também terminam sem tela nenhuma. Quem responde o que de fato
    aconteceu é o registro de execução da revisão, não esta função.
    """
    ext = _EXTENSAO_POR_FORMATO.get(formato)
    return ext not in EXTENSOES_SEM_ANALISE_VISUAL


def aviso_do_formato(formato: str) -> str | None:
    """O aviso a mostrar para este formato, ou `None` se não houver."""
    ext = _EXTENSAO_POR_FORMATO.get(formato)
    if ext is None:
        return None
    return AVISOS_SEM_ANALISE_VISUAL.get(ext)
