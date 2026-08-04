"""
scripts/verificar_acessibilidade.py
===================================

Auditoria automatizada de acessibilidade da interface (RNF: WCAG 2.1 AA).

    python -m scripts.verificar_acessibilidade

O que ESTE script cobre
-----------------------
Aquilo que se verifica lendo o HTML e o CSS, sem navegador:

    1.3.1 Info e Relacoes     -> <th scope>, <caption>, campos com rotulo
    1.4.3 Contraste minimo    -> razao calculada de cada par cor/fundo usado
    2.1.1 Acessivel por teclado -> nenhum controle escondido com `hidden`
    2.4.7 Foco visivel        -> regra :focus-visible vence `.outline-none`
    3.1.1 Idioma da pagina    -> <html lang>
    4.1.1 Analise sintatica   -> IDs duplicados
    4.1.2 Nome, funcao, valor -> svg decorativo com aria-hidden,
                                 progressbar com aria-valuenow,
                                 regiao que muda com aria-live

O que ele NAO cobre — e onde isso passou a ser coberto
-----------------------------------------------------
Teclado ponta a ponta, reflow em 320 px e zoom 200% exigem navegador, e desde
2026-08-04 tem script proprio: **`scripts/verificar_acessibilidade_navegador.py`**
(P0.8). Ele sobe a API numa porta de teste, abre o Edge headless por CDP e mede
com tecla de verdade. Este arquivo continua valendo pelo que faz melhor —
contraste calculado e estrutura, a custo zero e sem navegador, o que o deixa
rodar na CI de verdade em vez de ser pulado la.

Continua sem verificacao automatizada, e continua no P0.8: **leitor de tela
real** (NVDA/VoiceOver). O que um leitor ANUNCIA, e em que ordem, nao se deduz
do DOM — depende do mapeamento para a API de acessibilidade da plataforma e do
modo de navegacao.

Honestidade sobre o resultado: passar aqui significa "sem erro estrutural
detectavel", nao "conforme WCAG 2.1 AA".
"""

import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(RAIZ, "app", "static", "index.html")
CSS = os.path.join(RAIZ, "app", "static", "app.css")

# O JS da tela saiu para `app.js` em 2026-08-04 (SEG-7), e **boa parte da
# marcacao nasce nele**: a tabela de apontamentos, o modal do print, o painel de
# custos. Varrer so o `index.html` fez esta verificacao passar de 10 para 6 `<th>`
# e de 7 para 6 `<svg>` conferidos — quatro cabecalhos de tabela e um icone
# deixaram de ser olhados, em silencio, com resultado VERDE. Foi o achado que
# esta linha existe para nao repetir: acessibilidade que confere menos nao
# reclama, so parabeniza.
FONTES_MARCACAO = (HTML, os.path.join(RAIZ, "app", "static", "app.js"))

_ok = 0
_problemas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _problemas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            for linha in detalhe.split("\n"):
                print(f"          {linha}")
    return condicao


# ---------------------------------------------------------------------------
# Contraste (WCAG 1.4.3)
# ---------------------------------------------------------------------------
def _luminancia(hexa: str) -> float:
    """Luminancia relativa conforme a formula da WCAG 2.x."""
    canais = []
    for i in (1, 3, 5):
        c = int(hexa[i:i + 2], 16) / 255
        canais.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = canais
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def razao(frente: str, fundo: str) -> float:
    """Razao de contraste entre duas cores (1:1 a 21:1)."""
    a, b = _luminancia(frente), _luminancia(fundo)
    claro, escuro = max(a, b), min(a, b)
    return (claro + 0.05) / (escuro + 0.05)


# Pares cor/fundo que a tela realmente combina. Extraidos lendo o HTML, nao
# adivinhados: cada linha corresponde a um elemento existente.
#
# O limite depende do tamanho do texto (WCAG 1.4.3):
#   - texto normal          -> 4.5:1
#   - texto grande (>=18.66px negrito ou >=24px) -> 3:1
#   - componente de interface e borda -> 3:1 (1.4.11)
PARES = [
    # (frente, fundo, minimo, onde)
    # --- Texto sobre branco (dentro dos cartoes) -------------------------
    ("#334155", "#ffffff", 4.5, "rotulo de campo (slate-700 sobre branco)"),
    ("#64748b", "#ffffff", 4.5, "texto auxiliar (slate-500 sobre branco)"),
    ("#475569", "#ffffff", 4.5, "texto de filtro (slate-600 sobre branco)"),
    ("#0f172a", "#ffffff", 4.5, "titulo de secao (slate-900 sobre branco)"),
    ("#b91c1c", "#ffffff", 4.5, "contador de severidade Alta (red-700)"),
    ("#b45309", "#ffffff", 4.5, "aviso (amber-700 sobre branco)"),
    # --- Texto sobre o fundo da pagina ----------------------------------
    # slate-500 aqui dava 4.34:1 e foi trocado por slate-600 (6.92:1).
    ("#475569", "#f1f5f9", 4.5, "texto auxiliar sobre fundo da pagina"),
    ("#1e293b", "#f1f5f9", 4.5, "corpo do texto (slate-800 sobre fundo)"),
    # --- Texto sobre fundos coloridos -----------------------------------
    ("#ffffff", "#0F2557", 4.5, "botao primario (branco sobre marca-900)"),
    ("#ffffff", "#1B3B7F", 4.5, "botao primario em hover"),
    ("#0F2557", "#E8EEF8", 4.5, "nome do arquivo (marca-900 sobre marca-100)"),
    ("#1B3B7F", "#E8EEF8", 4.5, "detalhe do processamento (marca-700 sobre marca-100)"),
    ("#475569", "#E8EEF8", 4.5, "botao Remover (slate-600 sobre marca-100)"),
    ("#b91c1c", "#E8EEF8", 4.5, "botao Remover em hover (red-700 sobre marca-100)"),
    ("#b91c1c", "#fef2f2", 4.5, "mensagem de erro (red-700 sobre red-50)"),
    ("#047857", "#d1fae5", 4.5, "selo de aceito (emerald-700 sobre emerald-100)"),
    ("#b91c1c", "#fee2e2", 4.5, "selo de rejeitado / bola de falha (red-700 sobre red-100)"),
    ("#7e22ce", "#f3e8ff", 4.5, "selo de categoria (purple-700 sobre purple-100)"),
    ("#334155", "#e2e8f0", 4.5, "numero da etapa e selo Ignorado (slate-700 sobre slate-200)"),
    ("#ffffff", "#047857", 4.5, "botao de download (branco sobre emerald-700)"),
    ("#ffffff", "#065f46", 4.5, "botao de download em hover (emerald-800)"),
    ("#475569", "#f8fafc", 4.5, "cabecalho da tabela (slate-600 sobre slate-50)"),
    # --- Componentes e bordas: limite de 3:1 (WCAG 1.4.11) --------------
    # A borda do campo era slate-300 (1.48:1). Trocada pela cor `traco`.
    ("#74869f", "#ffffff", 3.0, "borda de campo (traco sobre branco)"),
    ("#74869f", "#f8fafc", 3.0, "borda tracejada da area de upload (sobre slate-50)"),
    ("#2E5AAC", "#ffffff", 3.0, "anel de foco (marca-500 sobre branco)"),
    ("#2E5AAC", "#f1f5f9", 3.0, "anel de foco sobre fundo da pagina"),
    ("#2E5AAC", "#e2e8f0", 3.0, "barra de progresso sobre o trilho"),
]


def verificar_contraste() -> None:
    print("\n1. CONTRASTE (WCAG 1.4.3 e 1.4.11)")
    falhas = []
    for frente, fundo, minimo, onde in PARES:
        r = razao(frente, fundo)
        if r < minimo:
            falhas.append(f"{onde}: {r:.2f}:1 (precisa de {minimo}:1)")
    checar(
        not falhas,
        f"{len(PARES)} pares de cor atingem o minimo exigido",
        "\n".join(falhas),
    )
    pior = min((razao(f, b), o) for f, b, _, o in PARES)
    print(f"          menor razao: {pior[0]:.2f}:1 em {pior[1]}")


# ---------------------------------------------------------------------------
# Estrutura do HTML
# ---------------------------------------------------------------------------
def verificar_html(html: str) -> None:
    print("\n2. ESTRUTURA DO HTML")

    checar(bool(re.search(r"<html[^>]+lang=", html)),
           "a pagina declara o idioma (WCAG 3.1.1)")

    ids = re.findall(r'\sid="([^"]+)"', html)
    repetidos = sorted({i for i in ids if ids.count(i) > 1})
    checar(not repetidos, f"nenhum id duplicado entre os {len(ids)} existentes",
           ", ".join(repetidos))

    # --- Campos com nome acessivel -------------------------------------
    # Um campo sem rotulo e anunciado apenas como "caixa de edicao". Vale
    # <label for>, aria-label ou aria-labelledby; um dos tres basta.
    rotulados = set(re.findall(r'<label[^>]+for="([^"]+)"', html))
    sem_nome = []
    for tag in re.findall(r"<(?:input|select|textarea)\b[^>]*>", html):
        if re.search(r'type="(?:hidden|submit|button)"', tag):
            continue
        ident = re.search(r'id="([^"]+)"', tag)
        tem_aria = "aria-label" in tag
        # Campo dentro de <label> nao precisa de `for` — o rotulo o envolve.
        envolvido = ident and re.search(
            r"<label\b[^>]*>(?:(?!</label>).)*?" + re.escape(ident.group(1)),
            html, re.S,
        )
        if not (tem_aria or envolvido or (ident and ident.group(1) in rotulados)):
            sem_nome.append(tag[:90])
    checar(not sem_nome, "todo campo de formulario tem nome acessivel (WCAG 4.1.2)",
           "\n".join(sem_nome))

    # --- Controle escondido com `hidden` -------------------------------
    # `hidden` remove o elemento da ordem de tabulacao. Num controle real,
    # isso o torna inalcancavel por teclado. Esconder visualmente sem perder o
    # foco e o papel da classe `.apenas-leitor`.
    escondidos = [
        t[:90] for t in re.findall(r"<(?:input|select|button|a)\b[^>]*>", html)
        if re.search(r"\shidden(?=[\s>])", t)
        and not re.search(r'type="hidden"', t)
    ]
    # Botoes que a tela mostra/esconde por estado sao legitimos: quando
    # escondidos, a acao nao existe para NINGUEM, teclado incluso. O problema
    # que esta verificacao busca e outro — controle PERMANENTE escondido com
    # `hidden`, alcancavel por mouse mas fora da ordem de tabulacao.
    permitidos = {"btn-voltar", "btn-baixar-pacote", "btn-baixar-pacote-rodape"}
    escondidos = [t for t in escondidos
                  if not any(f'id="{p}"' in t for p in permitidos)]
    checar(not escondidos,
           "nenhum controle interativo escondido com `hidden` (WCAG 2.1.1)",
           "\n".join(escondidos))

    # --- Tabela ---------------------------------------------------------
    if "<table" in html:
        ths = re.findall(r"<th\b[^>]*>", html)
        sem_escopo = [t for t in ths if "scope=" not in t]
        checar(not sem_escopo, f"os {len(ths)} <th> declaram scope (WCAG 1.3.1)",
               "\n".join(sem_escopo))
        checar("<caption" in html, "a tabela tem <caption> descritivo")

    # --- SVG decorativo -------------------------------------------------
    # Sem aria-hidden, o leitor de tela anuncia "imagem" para cada icone —
    # ruido puro, ja que o texto ao lado diz a mesma coisa.
    svgs = re.findall(r"<svg\b[^>]*>", html)
    expostos = [s[:70] for s in svgs
                if "aria-hidden" not in s and "aria-label" not in s and "role=" not in s]
    checar(not expostos, f"os {len(svgs)} <svg> decorativos estao escondidos do "
           "leitor de tela (WCAG 4.1.2)", "\n".join(expostos))

    # --- Regioes que mudam sozinhas -------------------------------------
    # O processamento leva minutos e a etapa muda sem acao do usuario. Sem
    # aria-live a mudanca e silenciosa para quem nao ve a tela.
    checar('id="proc-detalhe" hidden role="status"' in html
           or ('id="proc-detalhe"' in html and 'aria-live' in html),
           "o detalhe do processamento e anunciado (aria-live)")
    checar('id="trilha"' in html and re.search(
        r'id="trilha"[^>]*aria-live', html), "a trilha de etapas e anunciada")
    checar('role="progressbar"' in html and "aria-valuenow" in html,
           "a barra de upload expoe valor (WCAG 4.1.2)")

    # --- Mensagens de erro ----------------------------------------------
    erros = re.findall(r'<p id="(erro-[^"]+)"[^>]*>', html)
    sem_alerta = [e for e in erros
                  if not re.search(rf'id="{e}"[^>]*role="alert"', html)]
    checar(not sem_alerta, f"as {len(erros)} mensagens de erro usam role=\"alert\"",
           ", ".join(sem_alerta))


# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------
def verificar_css(css: str) -> None:
    print("\n3. CSS")

    # A ordem importa: `:focus-visible` e `.outline-none` tem a mesma
    # especificidade (0,1,0), entao quem aparece por ultimo vence. Se o bloco
    # de foco subisse para o topo do arquivo, a tela ficaria sem indicacao
    # nenhuma ao navegar por Tab, e nada acusaria isso.
    pos_foco = css.find(":focus-visible")
    pos_outline = css.rfind(".outline-none")
    checar(pos_foco > pos_outline > -1,
           "regra de foco visivel vence `.outline-none` por ordem de cascata",
           f":focus-visible em {pos_foco}, .outline-none em {pos_outline}")

    checar("prefers-reduced-motion" in css,
           "respeita `prefers-reduced-motion` (WCAG 2.3.3)")
    checar(".apenas-leitor" in css,
           "existe utilitario de texto so para leitor de tela")


def main() -> int:
    print("=" * 70)
    print("AUDITORIA DE ACESSIBILIDADE - WCAG 2.1 AA (analise estatica)")
    print("=" * 70)

    partes = []
    for caminho in FONTES_MARCACAO:
        if not os.path.exists(caminho):
            # Falha alto: fonte ausente reduziria o que e conferido, e o script
            # imprimiria "todas passaram" tendo olhado menos. Ver FONTES_MARCACAO.
            print(f"ERRO: fonte de marcacao nao encontrada: {caminho}", file=sys.stderr)
            return 1
        with open(caminho, encoding="utf-8") as f:
            partes.append(f.read())
    html = "\n".join(partes)
    with open(CSS, encoding="utf-8") as f:
        css = f.read()

    # Comentarios fora da analise — os de HTML (<!-- -->) E os de JavaScript
    # (/* */). Os comentarios deste projeto explicam as proprias decisoes de
    # marcacao e portanto CITAM tags: `<input type="file">`, `<select>`,
    # `<label>`. Varridos junto, viravam falso positivo de "campo sem rotulo"
    # exatamente onde o codigo esta correto.
    #
    # O corpo do <script> permanece, de proposito: parte da tabela de
    # resultados e montada em JavaScript, e os <svg> e <button> gerados ali
    # precisam passar pelas mesmas verificacoes que a marcacao estatica.
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    html = re.sub(r"/\*.*?\*/", "", html, flags=re.S)

    verificar_contraste()
    verificar_html(html)
    verificar_css(css)

    print("\n" + "=" * 70)
    if _problemas:
        print(f"{_ok} verificacoes OK, {len(_problemas)} PROBLEMA(S):")
        for p in _problemas:
            print(f"   - {p}")
        print("=" * 70)
        return 1
    print(f"AS {_ok} VERIFICACOES ESTATICAS PASSARAM.")
    print()
    print("Isto significa 'sem erro estrutural detectavel por analise de")
    print("codigo' — NAO significa conformidade WCAG 2.1 AA.")
    print()
    print("Teclado ponta a ponta, reflow em 320px e zoom 200% sao medidos por")
    print("  python -m scripts.verificar_acessibilidade_navegador")
    print("(exige Edge na maquina; na CI ele se declara pulado).")
    print()
    print("Continua pendente de humano: leitor de tela real (NVDA).")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
