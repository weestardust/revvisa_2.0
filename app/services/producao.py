"""
services/producao.py
====================

Instrucao INTERNA DE PRODUCAO: o que o roteiro escreve para a equipe da Revvo,
e nao para o aluno.

Por que este modulo existe
--------------------------
Relato do responsavel depois de ler a revisao **#45** (2026-08-06), um
storyboard em PPTX de um assessment da CAIXA:

    "tem tambem instrucoes que nao devem ser corrigidas como
     'No Tela: xxxxx | Nivel:', 'No Tela: 24 | Nivel:', 'DG, usar uma foto...'.
     O proprio sistema entendeu que e uma instrucao interna. Isso nao precisa
     trazer revisao. Assim temos menos custo."

Ele esta certo nos dois pontos, e o segundo explica o primeiro.

**A IA nao errou** — ela fez exatamente o que o prompt manda. O bloco de
`Qualidade Instrucional` diz, com todas as letras, para reportar "conteudo nao
finalizado que chegou ao curso publicado (...) Reporte SEMPRE que encontrar,
com severidade Alta". Num **curso publicado** isso e uma regra certa: instrucao
de producao vazando para o aluno e falha grave. Num **roteiro de producao** a
mesma frase e o proposito do documento: `DG, usar uma foto...` e uma ordem para
o designer grafico, e `No Tela: 24 | Nivel:` e o cabecalho da folha de roteiro.
O prompt supoe que todo material e o produto final, e o roteiro nao e.

Medido na propria #45: **239 apontamentos para 44 trechos distintos**, dos quais
~85 vinham destas duas familias.

Decisao: vale sempre, e e DECLARADO (2026-08-06)
-------------------------------------------------
Escolha do responsavel entre tres desenhos. O filtro **nao** olha o formato do
arquivo e **nao** tem caixa na tela: e um comportamento so, em todo material.

O preco disso e real e foi aceito de olhos abertos: se um dia uma instrucao de
producao vazar para um SCORM **publicado**, ela deixa de virar apontamento. O
que impede isso de virar a familia de defeito que este projeto persegue desde
julho — *"ausencia de achado nao se distingue de ausencia de verificacao"* — e
que o descarte **aparece na tela**: `resumir()` devolve quantos trechos sairam,
quantos eram distintos e tres exemplos, e o bloco de cobertura escreve isso
junto do que nao foi revisado. Quem le ve que aconteceu, e ve o que era.

Por que sao DOIS padroes, e nao um vocabulario amplo
-----------------------------------------------------
A tentacao era varrer tudo que "parece instrucao" — verbo no infinitivo,
colchete, reticencias. Duas medidas seguraram a mao:

1. **Colchete ficou de fora, por decisao do responsavel.** `[Percepcao Inicial]`
   e `[BOM]` sao 84 dos 239 apontamentos da #45 e sao, sim, placeholder de
   tabela. Mas `[Nome]` no meio de "2. [Nome]," e personalizacao em tempo de
   execucao — texto que o aluno LE. Uma regra de colchete separa mal esses dois,
   e o custo de errar e descartar conteudo real sem ninguem notar.

2. **Verbo no infinitivo pega conteudo instrucional legitimo.** "Selecione um
   personagem", "Observe como cada Capacidade se manifestou" sao texto de tela.

Entao ficam so as duas familias que o responsavel citou, ambas com forma rigida
e ambas conferidas contra o material real. **Acrescentar padrao aqui exige medir
antes** — rodar `scripts/testar_producao.py`, que imprime tudo que cada padrao
descarta, e olhar a lista. Padrao amplo demais nao da erro: da silencio.

Isto e padrao DA CASA, no codigo
---------------------------------
`DG` e convencao da propria Revvo (Designer Grafico), nao de um cliente — o
nivel certo e o padrao da casa, e nao o cadastro por cliente. Se aparecer
cliente com jargao proprio, o caminho ja desenhado e virar um `TipoRegra` novo
("Trecho Ignorado") com os quatro niveis de precedencia que o P1.5 construiu.
Ate la, uma lista no codigo com teste e mais honesta que uma tela de cadastro
que ninguem preenche.
"""

from __future__ import annotations

import logging
import re
from typing import Callable

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Os padroes
# ---------------------------------------------------------------------------
# Cada entrada e (nome, regex). O nome vai para o log e para o teste: quando um
# padrao para de casar com o material, e ele que diz QUAL parou.
#
# Todos ancorados em `^`: instrucao de producao ocupa o fragmento inteiro, nunca
# aparece no meio de uma frase de curso. Sem a ancora, "a tela:" no meio de um
# paragrafo derrubaria o paragrafo junto.
_PADROES: list[tuple[str, re.Pattern[str]]] = [
    # Cabecalho da folha de roteiro. Medido na #45: 33 variantes de escrita para
    # a mesma coisa — `No Tela: 24  | Nivel:`, `No Tela: 3. 3| Nivel:`,
    # `No Tela: 10| Nivel:`, `No Tela: Capa  | Nivel:`, `No Tela: xxxxx | Nivel:`.
    # A folga na regex (espaco opcional, ordinal opcional, ponto opcional) e o
    # que faz as 33 caberem numa linha so; a rigidez esta em exigir o `:` e o
    # comeco do fragmento.
    #
    # `º` e o ordinal masculino (o que o arquivo usa); `°` e o sinal de
    # grau, que gente digita no lugar dele o tempo todo.
    (
        "cabecalho-de-tela",
        re.compile(r"^\s*n[º°o]?\.?\s*(?:d[ao]\s+)?tela\s*:", re.I),
    ),
    # Instrucao ao Designer Grafico. Medido na #45: 8 variantes, todas no mesmo
    # formato "DG, <ordem>" — `DG, usar uma foto...`, `DG, ilustrar com imagens
    # representativas do segmento`, `DG, aqui vamos recolher o nome do
    # participante`.
    #
    # Exige a pontuacao depois do `DG` de proposito: sem ela, qualquer palavra
    # comecada por "dg" entraria, e uma sigla de cliente chamada DG apareceria
    # no meio de texto real. Case-insensitive porque o material ja mistura
    # `DG, usar` e `DG, Aqui`.
    ("instrucao-para-o-design", re.compile(r"^\s*dg\s*[,:;—-]\s*\S", re.I)),
    # Anotacao de desenvolvimento com referencia a NODE DO FIGMA. Achada em
    # 2026-08-06 comparando tres revisoes do curso "Operacao Alpha": o
    # `config.js` carrega comentarios de construcao — "Tela 16, node 130:75 — o
    # node ORIGINAL do template de estudo de caso (.scene--caso-intro); foi
    # desenhado para ESTA tela e acabou usado antes na 26".
    #
    # As DUAS IAs apontaram esses trechos, e apontaram CERTO pelo criterio
    # delas (conteudo nao finalizado, `Qualidade Instrucional` Alta). O erro
    # nao e da IA: e mandar para ela um comentario de desenvolvedor. Medido: 7
    # fragmentos, 2.218 caracteres, 6% da entrada daquele curso.
    #
    # Exige `node` seguido do par `N:N` que so existe em id do Figma. So a
    # palavra "node" nao serve — no mesmo material ha `node tooling/build.js`,
    # que e comando de build e nao casa (fica de fora, por conservadorismo).
    (
        "anotacao-de-node-do-figma",
        re.compile(r"^\s*(?:tela\s+\S{1,6}[,.]?\s*)?node\s+\d+[:.]\d+", re.I),
    ),
]

# Quantos exemplos vao para a tela. Tres: um so pareceria caso isolado, e a
# lista inteira seria despejo de conteudo do cliente num bloco que existe para
# ser lido de relance.
_MAX_EXEMPLOS = 3


def e_instrucao_de_producao(texto: str) -> str | None:
    """
    Este texto e instrucao interna de producao? Devolve o NOME do padrao.

    Devolve o nome, e nao `True`, porque quem chama precisa poder dizer no log e
    no teste *qual* regra descartou o trecho. "Foi descartado" sem o motivo e a
    forma de descarte que ninguem consegue auditar depois.
    """
    for nome, padrao in _PADROES:
        if padrao.search(texto or ""):
            return nome
    return None


def separar(
    fragmentos: list[dict],
    detectores: "tuple[Callable[[str], str | None], ...] | None" = None,
) -> tuple[list[dict], list[dict]]:
    """
    Parte os fragmentos em (revisaveis, descartados).

    Roda logo apos a extracao e ANTES de tudo que custa: a IA, o ORT-1 e o
    ORT-2 recebem so a primeira lista. Filtrar depois resolveria o ruido e nao
    resolveria o custo, e o pedido citava os dois.

    `detectores` recebe funcoes `texto -> nome do padrao | None`. O padrao e so
    a instrucao de producao (PROD-1); o worker acrescenta a marcacao de codigo
    (MARC-1, 2026-08-06). Sao detectores plugaveis, e nao um segundo `separar`
    em outro modulo, porque a VIA DE DESCARTE precisa ser uma so: o descarte e
    declarado na tela pela coluna `ignorados_json`, e dois caminhos gravando
    ali divergiriam na contagem — o revisor leria "12 descartados" com 30 fora
    da revisao.

    Nao levanta: fragmento sem `texto` simplesmente segue como revisavel. Esta
    funcao esta no caminho de TODA revisao, e uma excecao aqui derrubaria o
    pipeline inteiro por causa de um filtro que existe para tirar ruido.
    """
    ativos = detectores if detectores is not None else (e_instrucao_de_producao,)
    revisaveis: list[dict] = []
    ignorados: list[dict] = []

    for frag in fragmentos:
        texto = frag.get("texto") or ""
        nome = next((n for n in (d(texto) for d in ativos) if n), None)
        if nome:
            # O motivo viaja junto do fragmento: `resumir` precisa dele, e
            # recalcular ali significaria duas leituras da mesma regra que
            # poderiam divergir.
            ignorados.append({**frag, "motivo": nome})
        else:
            revisaveis.append(frag)

    return revisaveis, ignorados


def resumir(ignorados: list[dict]) -> dict | None:
    """
    Monta o que a tela vai declarar. `None` quando nada foi ignorado.

    `None` e nao `{"total": 0}` de proposito: gravar zero encheria o banco de
    linhas que dizem "nao aconteceu nada", e a tela teria de saber distinguir
    zero de ausente para nao mostrar uma secao vazia em toda revisao.

    Formato:
        {"total": 213, "distintos": 41, "exemplos": [...], "motivos": {...}}

    `total` conta OCORRENCIAS e `distintos` conta textos diferentes, porque as
    duas respondem perguntas diferentes: 213 ocorrencias e o tamanho do ruido
    que o revisor nao vai ver, 41 distintos e o tamanho do que deixou de ir
    para a IA (o lote e deduplicado, entao e esse o numero que vira dinheiro).
    """
    if not ignorados:
        return None

    textos = [(f.get("texto") or "").strip() for f in ignorados]
    distintos: list[str] = []
    vistos: set[str] = set()
    for t in textos:
        chave = " ".join(t.split()).lower()
        if chave and chave not in vistos:
            vistos.add(chave)
            distintos.append(t)

    motivos: dict[str, int] = {}
    for f in ignorados:
        motivos[f.get("motivo") or "?"] = motivos.get(f.get("motivo") or "?", 0) + 1

    # Os exemplos saem dos DISTINTOS, nao das ocorrencias: com 37 copias de
    # "DG, usar uma foto..." no material, tres exemplos sorteados das
    # ocorrencias seriam a mesma frase tres vezes.
    exemplos = [t[:120] for t in distintos[:_MAX_EXEMPLOS]]

    logger.info(
        "Instrucao de producao: %d fragmento(s) (%d distinto(s)) nao foram "
        "revisados. Por padrao: %s. Exemplos: %s",
        len(ignorados), len(distintos),
        ", ".join(f"{k}={v}" for k, v in sorted(motivos.items())),
        " | ".join(exemplos),
    )

    return {
        "total": len(ignorados),
        "distintos": len(distintos),
        "exemplos": exemplos,
        "motivos": motivos,
    }
