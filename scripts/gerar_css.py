"""
scripts/gerar_css.py
====================

Gera `app/static/app.css` — o UNICO CSS que a tela carrega — a partir de duas
fontes:

    1. `app/static/tema.css`  — o sistema de design do Revvisa (tokens, temas
       claro/escuro e as classes de componente `rv-*`), editado a mao;
    2. a tabela de utilitarios deste arquivo — as poucas classes de layout
       (`flex`, `gap-3`, `mt-4`, `hidden`, `sm:grid-cols-2`...) que a marcacao
       usa para micro-ajuste, emitidas SO quando aparecem em `index.html` ou
       `app.js`.

    python -m scripts.gerar_css            # gera o arquivo
    python -m scripts.gerar_css --conferir  # so verifica se esta atualizado

Por que existe
--------------
A interface ja usou a Play CDN do Tailwind, que gera as classes no navegador em
tempo de execucao — sem rede a tela abria INTEIRA sem estilo, e compilar de
verdade exigiria Node no projeto, que e 100% Python. Desde 2026-07 a folha e
estatica e gerada aqui. Com a repaginacao (Revvisa, 2026-09-08) o grosso do
estilo saiu da tabela de utilitarios para `tema.css`: cor, tipografia e forma
vivem em variaveis CSS, e o tema escuro redefine so as variaveis. O gerador
continua sendo o portao: e ele que garante que NENHUMA classe usada na tela
fica sem regra.

Como isso NAO regride em silencio
---------------------------------
Toda classe encontrada em `index.html`/`app.js` e que nao esteja (a) declarada
em `tema.css`, (b) na tabela de utilitarios ou (c) na lista de ganchos de JS
sem estilo (`IGNORAR`) faz o script FALHAR, listando os nomes. Se alguem
escrever `class="rv-botao--enorme"` sem declarar a classe, o gerador acusa em
vez de emitir uma folha incompleta e deixar o elemento torto na tela.

A varredura le tanto `class="..."` quanto `className = '...'` e
`classList.add('...')` (o `app.js` monta parte da tela por DOM), porque classe
escrita so no JS e a que mais facilmente sai do CSS sem ninguem notar.

Verificado por `scripts/verificar.py` e pela CI, que rodam `--conferir`.
"""

import argparse
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(RAIZ, "app", "static", "index.html")
JS = os.path.join(RAIZ, "app", "static", "app.js")
TEMA = os.path.join(RAIZ, "app", "static", "tema.css")
CSS = os.path.join(RAIZ, "app", "static", "app.css")

# O JS da tela saiu do `index.html` em 2026-08-04 (SEG-7) e leva com ele
# CENTENAS de nomes de classe: a lista de apontamentos, os modais e o painel
# de custos sao montados por template literal ou por `createElement`.
# **Este arquivo TEM de ser varrido junto.**
FONTES = (HTML, JS)

# --------------------------------------------------------------------------
# Escalas dos utilitarios (so o que a marcacao usa)
# --------------------------------------------------------------------------
# Cores nomeadas dos utilitarios. Cor de verdade vive em `tema.css` como
# variavel; aqui ficam apenas os pontos de apoio que uma classe utilitaria
# pode precisar sem inventar cor nova.
CORES_NOMEADAS = {
    "white": "#ffffff",
    "black": "#000000",
    "transparent": "transparent",
    # Tokens do tema, para um utilitario apontar para a mesma variavel que os
    # componentes usam — nunca para um hexadecimal proprio.
    "fraco": "var(--rv-texto-2)",
    "forte": "var(--rv-texto)",
    "marca": "var(--rv-marca-ink)",
    "ok": "var(--rv-ok)",
    "aviso": "var(--rv-aviso)",
    "erro": "var(--rv-erro)",
    "linha": "var(--rv-linha)",
    "superficie": "var(--rv-superficie)",
    "superficie-2": "var(--rv-superficie-2)",
}

# Escala de espacamento: 1 unidade = 0.25rem.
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

TEXTO = {
    "[10px]": ("10px", "14px"),
    "xs": ("0.75rem", "1rem"),
    "sm": ("0.875rem", "1.25rem"),
    "base": ("1rem", "1.5rem"),
    "lg": ("1.125rem", "1.75rem"),
    "2xl": ("1.5rem", "2rem"),
}

PESO = {"normal": "400", "medium": "500", "semibold": "600", "bold": "700"}


def _cor(nome: str) -> str | None:
    """Resolve `white`, `fraco`, `white/15`. A barra e opacidade (so em hex)."""
    alfa = None
    if "/" in nome:
        nome, fracao = nome.rsplit("/", 1)
        if not fracao.isdigit():
            return None
        alfa = int(fracao) / 100
    hexa = CORES_NOMEADAS.get(nome)
    if hexa is None:
        return None
    if alfa is None:
        return hexa
    if not hexa.startswith("#"):
        return None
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

    fixas = {
        # --- Layout ---------------------------------------------------------
        "flex": "display:flex", "inline-flex": "display:inline-flex",
        "grid": "display:grid", "block": "display:block",
        "inline-block": "display:inline-block",
        "hidden": "display:none",
        "flex-col": "flex-direction:column", "flex-wrap": "flex-wrap:wrap",
        "flex-1": "flex:1 1 0%", "shrink-0": "flex-shrink:0",
        "items-center": "align-items:center", "items-start": "align-items:flex-start",
        "items-baseline": "align-items:baseline", "items-end": "align-items:flex-end",
        "justify-center": "justify-content:center",
        "justify-between": "justify-content:space-between",
        "justify-end": "justify-content:flex-end",
        "place-items-center": "place-items:center",
        "grid-cols-1": "grid-template-columns:repeat(1,minmax(0,1fr))",
        "grid-cols-2": "grid-template-columns:repeat(2,minmax(0,1fr))",
        "grid-cols-3": "grid-template-columns:repeat(3,minmax(0,1fr))",
        "grid-cols-4": "grid-template-columns:repeat(4,minmax(0,1fr))",
        "col-span-2": "grid-column:span 2 / span 2",
        "mx-auto": "margin-left:auto;margin-right:auto",
        "ml-auto": "margin-left:auto",
        "min-w-0": "min-width:0",
        # `<input type="file">` tem largura intrinseca grande; sem isto ele fixa
        # a largura do formulario e quebra o reflow de 320 px (A11Y-1).
        "max-w-full": "max-width:100%",
        "w-full": "width:100%",
        "max-w-md": "max-width:28rem",
        "max-w-2xl": "max-width:42rem",
        "overflow-hidden": "overflow:hidden",
        "overflow-x-auto": "overflow-x:auto",
        "overflow-auto": "overflow:auto",
        "relative": "position:relative",
        "align-top": "vertical-align:top",
        # --- Texto ------------------------------------------------------
        "text-left": "text-align:left",
        "text-center": "text-align:center",
        "text-right": "text-align:right",
        "uppercase": "text-transform:uppercase",
        "normal-case": "text-transform:none",
        "tracking-wide": "letter-spacing:0.05em",
        "leading-tight": "line-height:1.25",
        "truncate": "overflow:hidden;text-overflow:ellipsis;white-space:nowrap",
        "whitespace-nowrap": "white-space:nowrap",
        # Nome de arquivo de cliente passa de 60 caracteres sem espaco; sem
        # isto ele empurra a largura da pagina e quebra o reflow de 320 px.
        "break-words": "overflow-wrap:anywhere",
        "line-through": "text-decoration-line:line-through",
        "italic": "font-style:italic",
        "underline": "text-decoration-line:underline",
        "antialiased": "-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale",
        "select-none": "user-select:none",
        # --- Interacao --------------------------------------------------
        "cursor-pointer": "cursor:pointer",
        "cursor-not-allowed": "cursor:not-allowed",
        # `outline-none` existe pelo par com `:focus-visible` (ver o fim do
        # arquivo): o anel de foco por teclado tem de vencer por cascata.
        "outline-none": "outline:2px solid transparent;outline-offset:2px",
        "transition": ("transition-property:color,background-color,border-color,"
                       "opacity,box-shadow,transform;transition-duration:150ms;"
                       "transition-timing-function:cubic-bezier(.4,0,.2,1)"),
        # --- Bordas -------------------------------------------------------
        "border": "border-width:1px;border-style:solid",
        "border-t": "border-top-width:1px;border-top-style:solid",
        "border-b": "border-bottom-width:1px;border-bottom-style:solid",
        "border-l-2": "border-left-width:2px;border-left-style:solid",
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
                          ("border-", "border-color")):
        if c.startswith(prefixo):
            cor = _cor(c[len(prefixo):])
            if cor:
                return f"{prop}:{cor}"

    # --- Raio -----------------------------------------------------------
    if c == "rounded":
        return f"border-radius:{RAIO['']}"
    if c.startswith("rounded-") and "-" + c[8:] in RAIO:
        return f"border-radius:{RAIO['-' + c[8:]]}"

    # --- Espacamento e dimensao ----------------------------------------
    eixos = {
        "p": ("padding",), "px": ("padding-left", "padding-right"),
        "py": ("padding-top", "padding-bottom"),
        "pt": ("padding-top",), "pb": ("padding-bottom",),
        "pr": ("padding-right",), "pl": ("padding-left",),
        "m": ("margin",), "mt": ("margin-top",), "mb": ("margin-bottom",),
        "ml": ("margin-left",), "mr": ("margin-right",),
        "gap": ("gap",), "gap-x": ("column-gap",), "gap-y": ("row-gap",),
        "w": ("width",), "h": ("height",),
    }
    # Dois cortes: o eixo pode ter hifen (`gap-x-4`) e o valor tambem (`p-1.5`).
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
                 "  border-top-color: var(--rv-linha); }"),
    "animate-pulse": (
        "@keyframes pulsa { 50% { opacity: .5; } }\n"
        ".animate-pulse { animation: pulsa 2s cubic-bezier(.4,0,.6,1) infinite; }"
    ),
}

# Classes escritas na marcacao que NAO vem da tabela nem do tema.css:
#   apenas-leitor  -> emitida sempre, no bloco de acessibilidade la embaixo
#   cat-check      -> gancho de JS (categorias marcadas no formulario de criterio)
#   editar, acao, aba, sel, ver-tela -> ganchos de JS na lista de apontamentos
#                     (`ver-tela` e exigido por nome pelo teste de navegador)
IGNORAR = {"apenas-leitor", "acao", "aba", "sel", "cat-check", "editar", "ver-tela"}

PREFIXOS_ESTADO = {
    "hover:": ":hover",
    "focus:": ":focus",
    "disabled:": ":disabled",
}
# `sm:` e consulta de midia, nao pseudo-classe. E o UNICO breakpoint dos
# utilitarios (a faixa de trabalho de 880 a 1920 px se resolve com layout
# fluido no tema.css, nao com breakpoint — decisao de 08/09).
BREAKPOINT_SM = "40rem"

# Um nome de classe so tem minusculas, digitos e estes simbolos. Filtra os
# restos de template do JS que a varredura textual captura (`${cor}`, `''}`).
_NOME_VALIDO = re.compile(r"[a-z][a-z0-9]*(?::[a-z0-9-]+)?[a-z0-9./\[\]:%-]*")

# Classe declarada em tema.css: `.rv-botao`, `.rv-item--alta td`, `li.rv-x`.
_RE_CLASSE_TEMA = re.compile(r"\.(-?[_a-zA-Z][\w-]*)")


def classes_do_tema(tema: str) -> set[str]:
    """Toda classe que o tema.css declara em algum seletor."""
    sem_comentarios = re.sub(r"/\*.*?\*/", "", tema, flags=re.S)
    # So a parte de SELETOR (antes de cada `{`): dentro das declaracoes um
    # `.5s` ou `0.25rem` casaria o regex como se fosse classe.
    seletores = re.findall(r"(?:^|})\s*([^{}]+?)\s*\{", sem_comentarios)
    achadas: set[str] = set()
    for sel in seletores:
        if sel.strip().startswith("@"):
            continue
        achadas.update(_RE_CLASSE_TEMA.findall(sel))
    return achadas


def coletar_classes(fonte: str, conhecidas_tema: set[str]) -> set[str]:
    """
    Extrai os nomes de classe da marcacao e do JS.

    Tres formas sao lidas: `class="..."` (HTML e templates), `className = '...'`
    e `classList.add/remove/toggle('...')`. As classes montadas por
    interpolacao (`${CORES_SEVERIDADE[a.severidade]}`) nao aparecem aqui; seus
    valores literais sao colhidos das tabelas `CORES_*` do JS, logo abaixo.
    """
    achadas: set[str] = set()
    for aspas in ('"', "'", "`"):
        for bloco in re.findall(rf"class=\s*{aspas}([^{aspas}]*){aspas}", fonte):
            achadas.update(t for t in bloco.split() if _NOME_VALIDO.fullmatch(t))
    for bloco in re.findall(r"className\s*=\s*'([^']*)'", fonte):
        achadas.update(t for t in bloco.split() if _NOME_VALIDO.fullmatch(t))
    for bloco in re.findall(r"classList\.(?:add|remove|toggle)\(([^)]*)\)", fonte):
        for lit in re.findall(r"'([^']*)'", bloco):
            achadas.update(t for t in lit.split() if _NOME_VALIDO.fullmatch(t))
    # Valores de tabelas de estilo do JS (CORES_*): `Alta: 'rv-pill rv-pill--erro'`.
    for bloco in re.findall(r":\s*'([a-z0-9:/\[\]. -]+)'", fonte):
        tokens = bloco.split()
        if tokens and all(
            regra(_sem_estado(t)[1]) or _sem_estado(t)[1] in COMPOSTAS
            or _sem_estado(t)[1] in conhecidas_tema
            for t in tokens
        ):
            achadas.update(tokens)
    return achadas


def _sem_estado(classe: str) -> tuple[str, str]:
    """Separa `hover:bg-x` em ('hover:', 'bg-x')."""
    for prefixo in list(PREFIXOS_ESTADO) + ["sm:"]:
        if classe.startswith(prefixo):
            return prefixo, classe[len(prefixo):]
    return "", classe


def gerar_das_fontes() -> tuple[str, list[str]]:
    """
    Le `FONTES` do disco, separa marcacao de tema, e devolve o que `gerar` da.

    Existe por um defeito real (2026-09-09). A assinatura de `gerar` passou a
    exigir o `tema` quando o `tema.css` nasceu, e a composicao — "todas as
    fontes menos a ultima e marcacao; a ultima e o tema" — ficou escrita
    **dentro do `main`**. O §8 do `scripts/verificar.py` chama `gerar` como
    BIBLIOTECA e nao sabia disso: `verificar.bat` morreu com
    `TypeError: gerar() missing 1 required positional argument: 'tema'` no §8
    de 13, e **as secoes 9 a 13 nao rodaram** — inclusive a §10, que e a que
    responde "a CI esta verde no remoto?".

    A CI nao pegou porque ela chama este script pela LINHA DE COMANDO, onde a
    composicao estava correta. Duas formas de chamar a mesma coisa, uma
    verificada e outra nao.

    Reimplementar a separacao no `verificar.py` consertaria o sintoma e
    garantiria a proxima quebra: seriam duas copias da mesma regra, e a
    segunda divergiria na proxima mudanca de forma. E o defeito que o M2 achou
    duas vezes na lista de cobertura da medicao.
    """
    # `FONTES + (TEMA,)`, e nao `FONTES`: a tupla `FONTES` guarda so as fontes
    # de MARCACAO (index.html, app.js) e o tema entra ao lado. A primeira
    # versao desta funcao iterou apenas `FONTES` e tomou o `app.js` como tema —
    # resultado: as ~90 classes `rv-*` que vivem no `tema.css` sairam como
    # "sem regra no gerador". Foi a §8 do `verificar.py` que acusou, minutos
    # depois de eu escrever, e e para isso que ela existe.
    fontes = []
    for caminho in FONTES + (TEMA,):
        with open(caminho, encoding="utf-8") as fh:
            fontes.append(fh.read())
    return gerar("\n".join(fontes[:-1]), fontes[-1])


def gerar(fonte: str, tema: str) -> tuple[str, list[str]]:
    """Devolve (css, classes_desconhecidas)."""
    conhecidas_tema = classes_do_tema(tema)
    classes = sorted(coletar_classes(fonte, conhecidas_tema) - IGNORAR)
    desconhecidas: list[str] = []
    simples: list[str] = []
    estados: dict[str, list[str]] = {p: [] for p in PREFIXOS_ESTADO}
    media_sm: list[str] = []
    compostas: list[str] = []

    for classe in classes:
        prefixo, base = _sem_estado(classe)
        if base in conhecidas_tema and not prefixo:
            continue   # estilo vem do tema.css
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
        " * Fontes: app/static/tema.css (tokens e componentes, editado a mao)",
        " *         + utilitarios usados em index.html/app.js",
        " * Gerador: scripts/gerar_css.py   (rode-o apos mexer em qualquer um)",
        " * ========================================================== */",
        "",
        "/* --- Base ------------------------------------------------------ */",
        "*, ::before, ::after { box-sizing: border-box; border: 0 solid var(--rv-linha, #d9d9d4); }",
        "* { margin: 0; }",
        "html { -webkit-text-size-adjust: 100%; }",
        "h1, h2, h3, h4, p { font-size: inherit; font-weight: inherit; }",
        "button, input, select, textarea { font: inherit; color: inherit;",
        "  background: transparent; }",
        "button { cursor: pointer; }",
        "table { border-collapse: collapse; }",
        "svg { display: block; }",
        "img { max-width: 100%; }",
        "[hidden] { display: none !important; }",
        "",
        "/* --- Tema (app/static/tema.css) ---------------------------------- */",
        tema.rstrip("\n"),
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
    # `.outline-none` e emitido SEMPRE aqui (mesmo sem uso na marcacao) para a
    # verificacao estatica poder conferir a ordem de cascata.
    partes += [
        "",
        "/* --- Acessibilidade (WCAG 2.1 AA) ----------------------------- */",
        ".outline-none { outline: 2px solid transparent; outline-offset: 2px; }",
        "/* Anel de foco por teclado. Vem depois de `.outline-none` (acima) para",
        "   vencer por ordem de cascata; a pseudo-classe de foco por teclado (e nao",
        "   a de foco geral) evita desenhar o anel em cliques de mouse. */",
        ":focus-visible { outline: 2px solid var(--rv-foco, #7a5200); outline-offset: 2px; }",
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
    for caminho in FONTES + (TEMA,):
        if not os.path.exists(caminho):
            # Falha alto em vez de gerar CSS pela metade: fonte que desapareceu
            # produziria um `app.css` menor e plausivel, e o sintoma apareceria
            # como elemento sem estilo na tela do cliente.
            print(f"ERRO: fonte nao encontrada: {caminho}", file=sys.stderr)
            return 1
        with open(caminho, encoding="utf-8") as f:
            fontes.append(f.read())
    # O laco acima existe para checar a EXISTENCIA de cada fonte com mensagem
    # propria; a composicao em si vive em `gerar_das_fontes`, num ponto so.
    css, desconhecidas = gerar_das_fontes()

    if desconhecidas:
        print("ERRO: classes sem regra conhecida (nem em tema.css, nem na tabela):",
              file=sys.stderr)
        for c in desconhecidas:
            print(f"  - {c}", file=sys.stderr)
        print("\nDeclare a classe em app/static/tema.css, acrescente a regra em "
              "scripts/gerar_css.py ou corrija a marcacao.", file=sys.stderr)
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
