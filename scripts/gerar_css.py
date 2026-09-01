"""
scripts/gerar_css.py
====================

Gera `app/static/app.css` com EXATAMENTE as classes utilitarias usadas em
`app/static/index.html`, substituindo a CDN do Tailwind.

    python -m scripts.gerar_css            # gera o arquivo
    python -m scripts.gerar_css --conferir  # so verifica se esta atualizado

Por que existe
--------------
A interface usava a Play CDN do Tailwind (`cdn.tailwindcss.com`), que gera as
classes no navegador em tempo de execucao. Isso traz tres problemas:

    1. sem rede, a tela abre INTEIRA sem estilo — risco real numa apresentacao;
    2. o proprio Tailwind avisa que a Play CDN nao serve para producao;
    3. compilar de verdade exigiria Node/npm no projeto, que hoje e 100% Python.

A saida: como sao ~180 classes utilitarias, gerar a folha estatica a partir de
uma tabela de correspondencia. Sem Node, sem passo de build externo, e o
resultado tem alguns KB em vez dos ~3 MB do runtime da CDN.

Como isso NAO regride em silencio
---------------------------------
Toda classe encontrada no HTML e sem regra conhecida faz o script FALHAR,
listando os nomes. Se alguem escrever `class="mt-9"` amanha, o gerador acusa em
vez de emitir uma folha incompleta e deixar o elemento torto na tela.

Verificado por `scripts/verificar.py`, que roda `--conferir`.
"""

import argparse
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(RAIZ, "app", "static", "index.html")
CSS = os.path.join(RAIZ, "app", "static", "app.css")

# O JS da tela saiu do `index.html` em 2026-08-04 (SEG-7) e leva com ele CENTENAS
# de nomes de classe: a tabela de apontamentos, o modal do print e o painel de
# custos sao todos montados por template literal.
#
# **Este arquivo TEM de ser varrido junto.** Se o gerador olhasse so o HTML, as
# classes que existem apenas no JS sairiam do CSS e os elementos apareceriam sem
# estilo em producao — sem erro, sem aviso, sem nada acusar. E o mesmo risco que
# ja estava anotado no projeto sobre classe montada em tempo de execucao
# (`border-${cor}-300`), agora valendo para o arquivo inteiro.
FONTES = (HTML, os.path.join(RAIZ, "app", "static", "app.js"))

# --------------------------------------------------------------------------
# Paleta
# --------------------------------------------------------------------------
# `marca` e a identidade da Revvo — o mesmo #0F2557 do cabecalho do XLSX que o
# sistema exporta, para que relatorio e tela combinem.
MARCA = {"900": "#0F2557", "700": "#1B3B7F", "500": "#2E5AAC", "100": "#E8EEF8"}

# Escala `slate` do Tailwind (apenas os tons usados).
SLATE = {
    "50": "#f8fafc", "100": "#f1f5f9", "200": "#e2e8f0", "300": "#cbd5e1",
    "400": "#94a3b8", "500": "#64748b", "600": "#475569", "700": "#334155",
    "800": "#1e293b", "900": "#0f172a",
}
RED = {"50": "#fef2f2", "100": "#fee2e2", "200": "#fecaca", "300": "#fca5a5",
       "400": "#f87171", "600": "#dc2626", "700": "#b91c1c"}
EMERALD = {"50": "#ecfdf5", "100": "#d1fae5", "300": "#6ee7b7",
           "600": "#059669", "700": "#047857", "800": "#065f46"}
# Amber e a cor de AVISO (nao de erro): usada na faixa de alerta de custo de IA
# (P0.12), que diz "chegou perto do teto", nao "deu errado".
#
# Contraste conferido para o unico par que carrega TEXTO:
#   amber-800 #92400e sobre amber-50 #fffbeb -> 8,2:1  (WCAG AA pede 4,5:1)
#
# `200` (borda da faixa) e `500` (barra de progresso) sao decorativos: nao
# carregam texto e nao sao o unico indicador de nada — o estado tambem esta
# escrito por extenso ao lado, justamente para nao depender de cor (WCAG 1.4.1).
AMBER = {
    "50": "#fffbeb", "200": "#fde68a", "500": "#f59e0b",
    "700": "#b45309", "800": "#92400e",
}
PURPLE = {"100": "#f3e8ff", "700": "#7e22ce"}

# Borda de campo de formulario. NAO e um tom do Tailwind, e sim um valor
# escolhido por medicao: a WCAG 1.4.11 exige 3:1 para a borda que identifica um
# controle, e o `slate-300` que estava aqui antes dava apenas 1.48:1 — o campo
# praticamente desaparecia para quem tem baixa visao.
#
#   slate-300 #cbd5e1 -> 1.48:1  (reprovado)
#   slate-400 #94a3b8 -> 2.56:1  (reprovado)
#   traco     #74869f -> 3.71:1 no branco, 3.19:1 sobre marca-100  (aprovado)
#
# Escolhido o tom mais CLARO que passa nos dois fundos, para nao pesar o visual
# mais do que a norma exige.
PALETAS = {
    "marca": MARCA, "slate": SLATE, "red": RED,
    "emerald": EMERALD, "amber": AMBER, "purple": PURPLE,
}

# Cores sem escala de tons — usadas como `border-traco`, sem sufixo numerico.
CORES_NOMEADAS = {
    "traco": "#74869f",
    "white": "#ffffff",
    "black": "#000000",
}

# Escala de espacamento do Tailwind: 1 unidade = 0.25rem.
ESPACO = {
    "0": "0px", "0.5": "0.125rem", "1": "0.25rem", "1.5": "0.375rem",
    "2": "0.5rem", "2.5": "0.625rem", "3": "0.75rem", "3.5": "0.875rem",
    "4": "1rem", "5": "1.25rem", "6": "1.5rem", "8": "2rem", "9": "2.25rem",
    "10": "2.5rem", "12": "3rem", "14": "3.5rem", "16": "4rem",
}

RAIO = {
    "": "0.25rem", "-md": "0.375rem", "-lg": "0.5rem",
    "-xl": "0.75rem", "-2xl": "1rem", "-full": "9999px",
}

# Raio apenas nos cantos de cima — usado nas abas, que se encostam na borda de
# baixo do container.
RAIO_TOPO = {"-t-lg": "0.5rem"}

TEXTO = {
    "[10px]": ("10px", "14px"),
    "xs": ("0.75rem", "1rem"),
    "sm": ("0.875rem", "1.25rem"),
    "2xl": ("1.5rem", "2rem"),
}

PESO = {"normal": "400", "medium": "500", "semibold": "600", "bold": "700"}


def _cor(nome: str) -> str | None:
    """
    Resolve `slate-500`, `marca-900`, `white/15`, `marca-500/20`.

    A barra e a sintaxe de opacidade do Tailwind; devolvemos rgb()/rgba().
    """
    alfa = None
    if "/" in nome:
        nome, fracao = nome.rsplit("/", 1)
        if not fracao.isdigit():
            return None
        alfa = int(fracao) / 100

    if nome in CORES_NOMEADAS:
        hexa = CORES_NOMEADAS[nome]
    else:
        if "-" not in nome:
            return None
        familia, tom = nome.rsplit("-", 1)
        paleta = PALETAS.get(familia)
        if paleta is None or tom not in paleta:
            return None
        hexa = paleta[tom]

    if alfa is None:
        return hexa
    r, g, b = (int(hexa[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r}, {g}, {b}, {alfa:g})"


def _escapar(classe: str) -> str:
    """Escapa o seletor: `.`, `/`, `:`, `[`, `]` sao especiais em CSS."""
    return re.sub(r"([.:/\[\]%])", r"\\\1", classe)


def regra(classe: str) -> str | None:
    """
    Traduz uma classe utilitaria no seu corpo de declaracoes.

    Devolve None quando a classe e desconhecida — e o chamador transforma isso
    em erro, nao em folha incompleta.
    """
    c = classe

    # --- Layout ---------------------------------------------------------
    fixas = {
        "flex": "display:flex", "inline-flex": "display:inline-flex",
        "grid": "display:grid", "block": "display:block",
        # Selo de status do historico: um <span> inline aceita padding
        # horizontal, mas o vertical vaza sobre a linha de cima em vez de
        # empurra-la. Sem isto o selo colide com o texto acima quando a linha
        # quebra — que e o caso normal em 320 px.
        "inline-block": "display:inline-block",
        "hidden": "display:none",
        "flex-col": "flex-direction:column", "flex-wrap": "flex-wrap:wrap",
        "flex-1": "flex:1 1 0%", "shrink-0": "flex-shrink:0",
        "items-center": "align-items:center", "items-start": "align-items:flex-start",
        "items-baseline": "align-items:baseline",
        "justify-center": "justify-content:center",
        "justify-between": "justify-content:space-between",
        "place-items-center": "place-items:center",
        "grid-cols-2": "grid-template-columns:repeat(2,minmax(0,1fr))",
        "grid-cols-4": "grid-template-columns:repeat(4,minmax(0,1fr))",
        "mx-auto": "margin-left:auto;margin-right:auto",
        "ml-auto": "margin-left:auto",
        "min-w-0": "min-width:0",
        # A11Y-1: `<input type="file">` tem largura intrinseca grande
        # (botao + nome do arquivo) e sem isto ele fixa a largura do
        # formulario, quebrando o reflow de 320 px.
        "max-w-full": "max-width:100%",
        "min-h-screen": "min-height:100vh",
        "h-full": "height:100%",
        "w-full": "width:100%",
        "w-1/4": "width:25%",
        "max-w-md": "max-width:28rem",
        "max-w-5xl": "max-width:64rem",
        "max-w-6xl": "max-width:72rem",
        "overflow-hidden": "overflow:hidden",
        "overflow-x-auto": "overflow-x:auto",
        "overflow-auto": "overflow:auto",
        # --- Posicionamento (modal do print da tela, 2026-08-02) ---------
        # `fixed` + `inset-0` cobrem a janela inteira; `z-50` poe o modal
        # acima de tudo. Sao os unicos utilitarios de posicionamento do
        # projeto — a tela nao tem nenhum outro elemento sobreposto.
        "fixed": "position:fixed",
        "inset-0": "top:0;right:0;bottom:0;left:0",
        "z-50": "z-index:50",
        "align-top": "vertical-align:top",
        # --- Texto ------------------------------------------------------
        "text-left": "text-align:left",
        "text-center": "text-align:center",
        "text-right": "text-align:right",
        "uppercase": "text-transform:uppercase",
        # Cancela o `uppercase` do rotulo pai: dentro de um cabecalho em caixa
        # alta, uma frase inteira em maiuscula fica ilegivel.
        "normal-case": "text-transform:none",
        "tracking-wide": "letter-spacing:0.025em",
        "leading-tight": "line-height:1.25",
        "truncate": "overflow:hidden;text-overflow:ellipsis;white-space:nowrap",
        "whitespace-nowrap": "white-space:nowrap",
        # O oposto do `truncate`, para o historico de revisoes: nome de arquivo
        # de cliente passa fácil de 60 caracteres sem um unico espaco
        # (`396801_CAIXA_SB_Assessment_RelacionamentoPJATACADO_V02.pptx`), e sem
        # isto ele empurra a largura da pagina e quebra o reflow de 320 px, que
        # e criterio Must da RNF-014. Cortar com reticencias seria pior aqui:
        # e por esse nome que a pessoa reconhece a revisao que esta procurando.
        "break-words": "overflow-wrap:break-word",
        "line-through": "text-decoration-line:line-through",
        # Citacao do material dentro do parecer: marca o texto como sendo do
        # curso, nao da avaliacao. Vem acompanhada de `border-l-2`, porque
        # italico sozinho e distincao fraca demais.
        "italic": "font-style:italic",
        # Sublinhado no hover das acoes do cadastro (P1.6): botao de texto sem
        # nenhuma mudanca visivel ao passar o mouse nao se anuncia como
        # clicavel — e cor sozinha nao serve de indicador (WCAG 1.4.1).
        "underline": "text-decoration-line:underline",
        "antialiased": "-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale",
        "select-none": "user-select:none",
        # --- Interacao --------------------------------------------------
        "cursor-pointer": "cursor:pointer",
        "cursor-not-allowed": "cursor:not-allowed",
        "outline-none": "outline:2px solid transparent;outline-offset:2px",
        "transition": ("transition-property:color,background-color,border-color,"
                       "opacity,box-shadow,transform;transition-duration:150ms;"
                       "transition-timing-function:cubic-bezier(.4,0,.2,1)"),
        "transition-all": ("transition-property:all;transition-duration:150ms;"
                           "transition-timing-function:cubic-bezier(.4,0,.2,1)"),
        # --- Bordas e sombra -------------------------------------------
        "border": "border-width:1px;border-style:solid",
        "border-2": "border-width:2px;border-style:solid",
        "border-b": "border-bottom-width:1px;border-bottom-style:solid",
        # Linha SUPERIOR — separador entre linhas de tabela no painel de custo
        # (P0.12). Existe pelo mesmo motivo do `border-b`: e a unica borda que
        # a tabela usa, e o `border` completo desenharia caixa em cada celula.
        "border-t": "border-top-width:1px;border-top-style:solid",
        # Barra LATERAL da evidencia no parecer andragogico. Sem cor propria de
        # proposito: `border-color` nasce em `currentColor`, entao a barra segue
        # a cor da situacao do criterio sem uma classe de cor por situacao.
        "border-l-2": "border-left-width:2px;border-left-style:solid",
        "border-dashed": "border-style:dashed",
        "shadow-sm": "box-shadow:0 1px 2px 0 rgba(15,23,42,.06)",
        "ring-2": "box-shadow:0 0 0 2px var(--cor-anel,rgba(46,90,172,.35))",
    }
    if c in fixas:
        return fixas[c]

    # --- Tipografia -----------------------------------------------------
    if c.startswith("text-") and c[5:] in TEXTO:
        tam, altura = TEXTO[c[5:]]
        return f"font-size:{tam};line-height:{altura}"
    if c.startswith("font-") and c[5:] in PESO:
        return f"font-weight:{PESO[c[5:]]}"

    # --- Cores ----------------------------------------------------------
    for prefixo, prop in (("text-", "color"), ("bg-", "background-color"),
                          ("border-", "border-color"), ("decoration-",
                                                        "text-decoration-color")):
        if c.startswith(prefixo):
            cor = _cor(c[len(prefixo):])
            if cor:
                return f"{prop}:{cor}"
    if c.startswith("ring-"):
        cor = _cor(c[5:])
        if cor:
            return f"--cor-anel:{cor}"
    if c.startswith("divide-"):
        cor = _cor(c[7:])
        if cor:
            return f"--cor-divisor:{cor}"

    # --- Raio -----------------------------------------------------------
    if c == "rounded":
        return f"border-radius:{RAIO['']}"
    if c.startswith("rounded-") and "-" + c[8:] in RAIO_TOPO:
        valor = RAIO_TOPO["-" + c[8:]]
        return f"border-top-left-radius:{valor};border-top-right-radius:{valor}"
    if c.startswith("rounded-") and "-" + c[8:] in RAIO:
        return f"border-radius:{RAIO['-' + c[8:]]}"

    # --- Espacamento e dimensao ----------------------------------------
    eixos = {
        "p": ("padding",), "px": ("padding-left", "padding-right"),
        "py": ("padding-top", "padding-bottom"),
        "pt": ("padding-top",), "pb": ("padding-bottom",),
        # `pr` separa colunas de tabela sem deslocar a primeira, o que `px`
        # faria (padding dos dois lados desalinha a coluna da esquerda).
        "pr": ("padding-right",),
        # `pl` afasta o texto da barra lateral da evidencia (border-l-2). `px`
        # nao serve: recuaria a direita tambem, sem barra nenhuma daquele lado.
        "pl": ("padding-left",),
        "m": ("margin",), "mt": ("margin-top",), "mb": ("margin-bottom",),
        "ml": ("margin-left",),
        "gap": ("gap",),
        # `gap-x`/`gap-y` separados entram com o reflow do cabecalho em 320 px
        # (P0.8, 2026-08-04): quando a barra passa a quebrar em duas linhas, o
        # espaco ENTRE as linhas tem de ser menor que o espaco entre os itens —
        # com `gap` unico, afastar os itens afasta as linhas na mesma medida e a
        # barra fica alta demais no telefone.
        "gap-x": ("column-gap",), "gap-y": ("row-gap",),
        "w": ("width",), "h": ("height",),
    }
    # Dois cortes, e nao um: o eixo pode ter hifen no nome (`gap-x-4`), e o
    # valor tambem (`p-1.5` nao, mas `gap-x-1.5` sim). Partir sempre pelo
    # primeiro hifen daria eixo `gap` e valor `x-4`, que nao esta na escala —
    # e o gerador acusaria a classe como desconhecida.
    for eixo, valor in (
        c.split("-", 1) if c.count("-") >= 1 else ("", ""),
        c.rsplit("-", 1) if c.count("-") >= 1 else ("", ""),
    ):
        if eixo in eixos and valor in ESPACO:
            return ";".join(f"{p}:{ESPACO[valor]}" for p in eixos[eixo])

    # --- Opacidade ------------------------------------------------------
    if c.startswith("opacity-") and c[8:].isdigit():
        return f"opacity:{int(c[8:]) / 100:g}"

    return None


# Utilitarios que geram REGRAS COMPOSTAS (seletor proprio), nao declaracoes.
COMPOSTAS: dict[str, str] = {
    "space-y-1": ".space-y-1 > * + * { margin-top: 0.25rem; }",
    "space-y-2": ".space-y-2 > * + * { margin-top: 0.5rem; }",
    "space-y-3": ".space-y-3 > * + * { margin-top: 0.75rem; }",
    "space-y-4": ".space-y-4 > * + * { margin-top: 1rem; }",
    "space-y-6": ".space-y-6 > * + * { margin-top: 1.5rem; }",
    "divide-y": (".divide-y > * + * { border-top-width: 1px; border-top-style: solid;\n"
                 "  border-top-color: var(--cor-divisor, #e2e8f0); }"),
    "animate-pulse": (
        "@keyframes pulsa { 50% { opacity: .5; } }\n"
        ".animate-pulse { animation: pulsa 2s cubic-bezier(.4,0,.6,1) infinite; }"
    ),
}

# Classes escritas no HTML que NAO vem da tabela de utilitarios.
#   desliza        -> definida no <style> do proprio index.html (animacao)
#   apenas-leitor  -> emitida sempre, no bloco de acessibilidade lá embaixo
#   cat-check      -> gancho de JS do P1.6 fatia 4 (le as categorias
#                     marcadas no formulario de criterio); sem estilo proprio
#   editar         -> gancho de JS do botao de edicao manual (RF-035b)
#   acao, aba, sel -> ganchos de JS (`#corpo-tabela .acao`, `#abas .aba`,
#                     `#corpo-tabela .sel`), sem estilo proprio
#   ver-tela       -> gancho de JS do botao que abre o print da tela
#                     (`#corpo-tabela .ver-tela`), sem estilo proprio
IGNORAR = {"desliza", "apenas-leitor", "acao", "aba", "sel", "cat-check",
           "editar", "ver-tela"}

PREFIXOS_ESTADO = {
    "hover:": ":hover",
    "focus:": ":focus",
    "disabled:": ":disabled",
}
# `sm:` e consulta de midia, nao pseudo-classe.
BREAKPOINT_SM = "40rem"


# Um nome de classe utilitaria so tem minusculas, digitos e estes simbolos.
# Serve de filtro contra os restos de template do JS que a varredura textual
# inevitavelmente captura: `${cor}`, `|| ''}`, `''}`. Sem isso o gerador
# acusaria erro em algo que nunca foi classe.
_NOME_VALIDO = re.compile(r"[a-z][a-z0-9]*(?::[a-z0-9-]+)?[a-z0-9./\[\]:%-]*")


def coletar_classes(html: str) -> set[str]:
    """
    Extrai os nomes de classe do HTML e dos template strings do JS.

    As classes montadas por interpolacao (`${CORES_SEVERIDADE[a.severidade]}`)
    nao aparecem aqui; seus valores literais sao colhidos da propria tabela
    CORES_* logo abaixo.
    """
    achadas: set[str] = set()
    for aspas in ('"', "'", "`"):
        for bloco in re.findall(rf"class=\s*{aspas}([^{aspas}]*){aspas}", html):
            achadas.update(t for t in bloco.split() if _NOME_VALIDO.fullmatch(t))
    # Classes usadas em tabelas de estilo do JS (valores de CORES_*).
    for bloco in re.findall(r":\s*'([a-z0-9:/\[\]. -]+)'", html):
        tokens = bloco.split()
        if tokens and all(regra(_sem_estado(t)[1]) or _sem_estado(t)[1] in COMPOSTAS
                          for t in tokens):
            achadas.update(tokens)
    return achadas


def _sem_estado(classe: str) -> tuple[str, str]:
    """Separa `hover:bg-x` em ('hover:', 'bg-x')."""
    for prefixo in list(PREFIXOS_ESTADO) + ["sm:"]:
        if classe.startswith(prefixo):
            return prefixo, classe[len(prefixo):]
    return "", classe


def gerar(html: str) -> tuple[str, list[str]]:
    """Devolve (css, classes_desconhecidas)."""
    classes = sorted(coletar_classes(html) - IGNORAR)
    desconhecidas: list[str] = []
    simples: list[str] = []
    estados: dict[str, list[str]] = {p: [] for p in PREFIXOS_ESTADO}
    media_sm: list[str] = []
    compostas: list[str] = []

    for classe in classes:
        prefixo, base = _sem_estado(classe)
        if base in COMPOSTAS:
            if not prefixo:
                compostas.append(COMPOSTAS[base])
                continue
            desconhecidas.append(classe)
            continue

        corpo = regra(base)
        if corpo is None:
            desconhecidas.append(classe)
            continue

        seletor = "." + _escapar(classe)
        linha = f"{seletor}{PREFIXOS_ESTADO.get(prefixo, '')} {{ {corpo}; }}"
        if prefixo == "sm:":
            media_sm.append(f"  {seletor} {{ {corpo}; }}")
        elif prefixo:
            estados[prefixo].append(linha)
        else:
            simples.append(linha)

    partes = [
        "/* ==========================================================",
        " * app/static/app.css — GERADO. Nao edite a mao.",
        " *",
        " * Fonte: app/static/index.html",
        " * Gerador: scripts/gerar_css.py   (rode-o apos mexer nas classes)",
        " *",
        " * Contem apenas as classes utilitarias efetivamente usadas na tela.",
        " * Substitui a Play CDN do Tailwind, que dependia de rede externa.",
        " * ========================================================== */",
        "",
        "*, ::before, ::after { box-sizing: border-box; border: 0 solid #e2e8f0; }",
        "* { margin: 0; }",
        "html { -webkit-text-size-adjust: 100%; }",
        "body { font-family: system-ui, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;",
        "  line-height: 1.5; }",
        "h1, h2, h3, h4, p { font-size: inherit; font-weight: inherit; }",
        "button, input, select, textarea { font: inherit; color: inherit;",
        "  background: transparent; }",
        "button { cursor: pointer; }",
        "table { border-collapse: collapse; }",
        "svg { display: block; }",
        "[hidden] { display: none !important; }",
        "",
        "/* --- Utilitarios ---------------------------------------------- */",
        *simples,
    ]
    for prefixo in PREFIXOS_ESTADO:
        if estados[prefixo]:
            partes += ["", f"/* --- {prefixo} ------------------------------ */",
                       *estados[prefixo]]
    if compostas:
        partes += ["", "/* --- Compostas ------------------------------- */", *compostas]
    if media_sm:
        partes += ["", f"@media (min-width: {BREAKPOINT_SM}) {{", *media_sm, "}"]

    # POR ULTIMO, de proposito. `:focus-visible` e `.outline-none` tem a mesma
    # especificidade (0,1,0), entao quem vem depois no arquivo vence. Se este
    # bloco ficasse no topo, `outline-none` apagaria o anel de foco e a tela
    # ficaria sem NENHUMA indicacao visual ao navegar por Tab — falha direta
    # de WCAG 2.4.7 (Focus Visible), que e requisito obrigatorio do projeto.
    partes += [
        "",
        "/* --- Acessibilidade (WCAG 2.1 AA) ----------------------------- */",
        "/* Anel de foco por teclado. Vem depois dos utilitarios para vencer",
        "   `.outline-none` por ordem de cascata. `:focus-visible` (e nao",
        "   `:focus`) para nao desenhar o anel em cliques de mouse. */",
        ":focus-visible { outline: 2px solid #2E5AAC; outline-offset: 2px; }",
        "",
        "/* Respeita quem pediu menos animacao no sistema operacional",
        "   (WCAG 2.3.3). A barra indeterminada vira estatica em vez de",
        "   deslizar sem parar. */",
        "@media (prefers-reduced-motion: reduce) {",
        "  *, ::before, ::after { animation-duration: .01ms !important;",
        "    animation-iteration-count: 1 !important;",
        "    transition-duration: .01ms !important; }",
        "}",
        "",
        "/* Texto so para leitor de tela: fora da vista, dentro da arvore de",
        "   acessibilidade. `display:none` esconderia dos dois. */",
        ".apenas-leitor { position: absolute; width: 1px; height: 1px;",
        "  padding: 0; margin: -1px; overflow: hidden; clip: rect(0,0,0,0);",
        "  white-space: nowrap; border-width: 0; }",
    ]

    return "\n".join(partes) + "\n", desconhecidas


def main() -> int:
    p = argparse.ArgumentParser(description="Gera o CSS estatico da interface.")
    p.add_argument("--conferir", action="store_true",
                   help="apenas verifica se o CSS em disco esta atualizado")
    args = p.parse_args()

    fontes = []
    for caminho in FONTES:
        if not os.path.exists(caminho):
            # Falha alto em vez de gerar CSS pela metade: fonte que desapareceu
            # produziria um `app.css` menor e plausivel, e o sintoma apareceria
            # como elemento sem estilo na tela do cliente.
            print(f"ERRO: fonte de classes nao encontrada: {caminho}", file=sys.stderr)
            return 1
        with open(caminho, encoding="utf-8") as f:
            fontes.append(f.read())

    css, desconhecidas = gerar("\n".join(fontes))

    if desconhecidas:
        print("ERRO: classes sem regra conhecida no gerador:", file=sys.stderr)
        for c in desconhecidas:
            print(f"  - {c}", file=sys.stderr)
        print("\nAdicione a regra em scripts/gerar_css.py ou corrija o HTML.",
              file=sys.stderr)
        return 1

    if args.conferir:
        atual = ""
        if os.path.exists(CSS):
            with open(CSS, encoding="utf-8") as f:
                atual = f.read()
        if atual != css:
            print("ERRO: app/static/app.css esta desatualizado. "
                  "Rode: python -m scripts.gerar_css", file=sys.stderr)
            return 1
        print(f"OK: app.css atualizado ({len(css):,} bytes).")
        return 0

    with open(CSS, "w", encoding="utf-8", newline="\n") as f:
        f.write(css)
    n = css.count("{")
    print(f"Gerado {CSS}")
    print(f"  {len(css):,} bytes, {n} regras — sem dependencia de rede.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
