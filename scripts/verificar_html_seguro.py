"""
scripts/verificar_html_seguro.py
================================

Acusa interpolacao de dado sem escape dentro de HTML montado por string nas
telas (`app/static/*.html`) — custo zero, pensado para a CI.

    python -m scripts.verificar_html_seguro

Por que existe
--------------
Achado A.1 da auditoria (XSS armazenado, aberto desde 2026-07-27): o seletor de
projeto montava a opcao assim ::

    `<option value="${p.projeto_id}">${p.cliente_nome} - ${p.projeto_nome}</option>`

Um cliente cadastrado como `<img src=x onerror=...>` executaria script no
navegador de **todo** usuario que abrisse a tela de upload. O nome do cliente e
digitado por um Admin, entao o alcance e menor que o de um campo publico — mas
o dado sai do banco e volta como HTML, que e a definicao de XSS armazenado.

A causa raiz nao foi desconhecimento: **`esc()` ja existia e era usada em
dezenas de outros pontos**, inclusive tres linhas acima. Foi esquecimento em um
ponto. Defeito de esquecimento nao se corrige com atencao, se corrige com
verificacao — por isso este script nasceu junto com a correcao.

Como funciona
-------------
1. Extrai os blocos `<script>` inline das telas.
2. Dentro deles, encontra os **template literals que contem HTML** (tem `<tag`).
   Template literal sem tag e mensagem de texto, nao vira HTML e nao interessa.
3. Para cada `${...}` desses literais, decide se o valor e comprovadamente
   seguro. O que nao for, e reportado com arquivo, linha e trecho.

O que conta como seguro
-----------------------
- `${esc(x)}` — o escape da propria tela.
- `${Number(x)}`, `${Math.min(...)}` — numero nao carrega marcacao.
- `${usd(x)}` — formatador de moeda, saida numerica.
- `${x.toLocaleString('pt-BR')}`, `${x.toFixed(2)}` — idem.
- Ternario cujas saidas sao **literais de string** escritas aqui no arquivo
  (`${a.ativo ? '<span>em uso</span>' : ''}`) — a marcacao e nossa, nao do dado.
- Consulta em mapa literal (`${CORES_SEVERIDADE[a.severidade]}`) — o valor que
  sai e sempre uma das strings escritas no proprio arquivo. Chave desconhecida
  devolve `undefined`, nao o dado.
- Nome que esta em `FRAGMENTOS_CONFIAVEIS` — variavel que guarda HTML montado
  algumas linhas acima, ja verificado por esta mesma varredura no ponto em que
  foi montado. Cada nome dessa lista e uma **excecao declarada**, com o motivo
  ao lado. A lista existe para nao empurrar o autor a desligar o script inteiro
  quando ele acerta o alarme por composicao legitima.

O que este script NAO cobre
---------------------------
- **`textContent` continua sendo o caminho certo** para texto puro. Passar no
  lint nao significa que montar HTML ali era boa ideia.
- Concatenacao com `+` fora de template literal (`'<b>' + nome + '</b>'`) nao e
  vista. Nao ha nenhuma no arquivo hoje; se aparecer, e ponto cego real.
- `document.write`, `outerHTML`, `srcdoc`, atributo `on*` montado por string:
  nao usados no projeto, nao varridos.
- Nao valida o HTML nem a semantica. So a origem do valor interpolado.
"""

import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA_ESTATICA = os.path.join(RAIZ, "app", "static")

_RE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)

# Uma tag HTML de verdade: `<` colado num nome, ou fechamento `</`.
_RE_TEM_TAG = re.compile(r"<\s*/?\s*[a-zA-Z][a-zA-Z0-9-]*")

# Crase seguida direto de uma tag. Contagem burra, por outro caminho, usada
# como PISO de conferencia da varredura — ver o comentario no `main`.
_RE_CRASE_TAG = re.compile(r"`\s*<\s*/?\s*[a-zA-Z]")

# Chamadas cujo retorno nao pode conter marcacao vinda do dado.
_RE_CHAMADA_SEGURA = re.compile(
    r"""^(
          esc\(
        | Number\(
        | String\(
        | parseInt\(
        | parseFloat\(
        | Math\.[a-zA-Z]+\(
        | usd\(
    )""",
    re.X,
)

# Formatadores numericos aplicados no fim da expressao.
_RE_FORMATADOR_NUMERICO = re.compile(
    r"\.(toLocaleString|toFixed|toPrecision|length)\b[^)]*\)?\s*$"
)

# Consulta em mapa de constantes escrito no proprio arquivo (CORES_X[...]).
_RE_MAPA_CONSTANTE = re.compile(r"^[A-Z][A-Z0-9_]*\s*\[")

# Identificador simples: `${barra}`, `${teto}`.
_RE_NOME_SIMPLES = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")

# Literal de string inteiro: `${'sem preço'}`, ou o ramo de um ternario. A
# marcacao, se houver, foi escrita aqui no arquivo e nao veio de dado.
_RE_SO_LITERAL = re.compile(r"""^(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")$""")

# Excecoes declaradas: variaveis que guardam HTML montado no proprio arquivo,
# poucas linhas acima do uso, e cujo conteudo ja passou por esta varredura no
# ponto em que foi montado. Manter a lista curta e com motivo — cada nome aqui
# e um ponto que o lint deixa de cobrir.
FRAGMENTOS_CONFIAVEIS = {
    "barra": "painel de custos: <div> de barra de progresso, largura numerica",
    "teto": "painel de custos: literal ou usd() de numeros",
    "marcaOcorrencias": "tabela: <span> com contagem numerica",
    "marcaAuto": "tabela: <span> literal, sem dado",
    # Nome NOVO para HTML NOVO (a regra que o CFG-1 deixou escrita aqui em
    # 2026-08-06, depois de um HTML novo passar herdando a permissao dada a
    # outro codigo por reusar o nome `selo`). O <span> e literal e o unico
    # dado que decide se ele aparece e um inteiro comparado com ===.
    "marcaDivergente": "tabela: <span> literal, sem dado (P0.6)",
    "marcaEscopo": "tabela: <span> com esc(a.escopo)",
    "selo": "abas: <span> com contagem numerica",
    "cor": "painel de custos: classe CSS vinda de mapa literal",
    "classes": "abas: classes CSS escritas no arquivo",
    "rotulo": "cartoes/abas: rotulo literal escrito no arquivo",
    "valor": "cartoes: contagem numerica",
    "ativa": "abas: booleano em aria-selected",
    "marcado": "tabela: literal ' checked' ou ''",
    "ids": "tabela: lista de ids numericos do banco, normalizada com Number",
    "html": "abas: pedacos ja montados e verificados acima",
    "partes": "parecer: pedacos ja montados e verificados acima",
    "linhas": "parecer/tabela: pedacos ja montados e verificados acima",
    "bola": "trilha de etapas: <span> literal escolhido por if, sem dado",
    "texto": "trilha de etapas: classe CSS literal escolhida por if",
    "miniatura": "tabela: <img> de print montado com src de dado URI proprio",
    "botaoCaptura": "tabela: <button> literal com esc() nos dois data-*",
    # CFG-1 (2026-08-06). Os tres sao HTML montado poucas linhas acima, no
    # mesmo `map`, e a varredura ja conferiu cada `${...}` de dentro deles.
    "seloOrigem": "config de IA: <span> literal escolhido por if, sem dado",
    # 2026-09-08. HTML montado tres linhas acima, no mesmo `map`, com
    # `esc(t.slice(0, 80))` em cada item — a varredura ja conferiu aquele
    # `${...}`. O nome e ESPECIFICO do bloco de recusas de propósito: a
    # variavel se chamava `itens`, e declarar um nome generico daria a
    # permissao a qualquer HTML futuro que reusasse a palavra (a regra que
    # esta escrita aqui desde o CFG-1).
    "itensRecusa": "pacote: <li> de recusa com esc() no trecho",
    "opcoesProvedor": "config de IA: <option> com esc() no value e no texto",
    "itensAviso": "config de IA: <li> com esc(a), um por aviso do servidor",
    "blocoAvisos": "config de IA: <ul> em volta de itensAviso, ou string vazia",
    # QA-3 (2026-12-03), triagem do QA do curso. Nomes com prefixo `qa` de
    # proposito (a regra do CFG-1): cada um guarda o retorno de uma funcao do
    # mesmo bloco (pillDe, quemQuando, formMotivo, acoesTriagem/botaoTriagem),
    # cujos templates esta varredura confere com esc()/Number() por dentro.
    "qaPill": "triagem QA: <span> com classe de mapa literal e esc() no rotulo",
    "qaDecisao": "triagem QA: <span> de pillDe(DECISAO_QA), ou string vazia",
    "qaQuem": "triagem QA: <p> com esc() no e-mail e na data, ou vazio",
    "qaForm": "triagem QA: campo de motivo com esc() no id e no rotulo literal",
    "qaAcoes": "triagem QA: <button> de botaoTriagem, com esc()/Number() nos data-*",
    "qaEvidencia": "triagem QA: <button> ou <p> com esc() no nome do print/texto",
    "qaItens": "triagem QA: <li> dos cartoes acima, ou <li> literal de vazio",
    "qaSelo": "triagem QA: <span> de contagem com Number()",
    "qaMotivos": "parecer QA (QA-4): <li> com esc() em cada motivo do servidor",
}

# ATENCAO a quem acrescentar nome aqui: a autorizacao e por NOME DE VARIAVEL,
# nao por trecho de codigo. Um nome desta lista autoriza QUALQUER HTML que
# venha a ser atribuido a ele depois, em qualquer ponto do arquivo — reusar um
# nome ja declarado (por exemplo chamar de `selo` um span novo que interpola
# dado de cliente) faz o novo codigo herdar uma permissao concedida a outro.
# Nome novo para HTML novo, com o motivo proprio ao lado.

# `lista.map(Number).join(...)`: a lista vira numeros antes de virar texto,
# entao nada do dado sobrevive como marcacao. Idioma usado nos `data-ids` da
# tabela, onde os valores sao ids do banco.
_RE_MAP_NUMBER = re.compile(r"\.map\(\s*Number\s*\)\.join\(")


def _tirar_literais(expr: str) -> str:
    """Remove literais de string (aspas simples e duplas) da expressao."""
    sem = re.sub(r"'(?:[^'\\]|\\.)*'", "''", expr)
    return re.sub(r'"(?:[^"\\]|\\.)*"', '""', sem)


def _so_literais_e_condicao(expr: str) -> bool:
    """
    True quando a expressao SO pode produzir string escrita neste arquivo.

    Caso tipico: `a.ativo ? '<span>...</span>' : ''`. O dado (`a.ativo`) decide
    QUAL literal sai, mas nao entra na saida. Para valer, tem de haver um `?`
    e nenhum identificador sobrando fora das partes literais.
    """
    if "?" not in expr:
        return False
    corpo = _tirar_literais(expr)
    # Depois do `?` so podem restar literais vazios, `:` e espacos.
    depois = corpo.split("?", 1)[1]
    return not re.search(r"[A-Za-z_$][A-Za-z0-9_$]*", depois)


def _e_seguro(expr: str) -> bool:
    e = expr.strip()
    if not e:
        return True
    if _RE_SO_LITERAL.match(e):
        return True
    if _RE_CHAMADA_SEGURA.match(e):
        return True
    if _RE_MAP_NUMBER.search(e):
        return True
    # Literal aninhado: `${lista.map((r) => `<tr>${esc(r.x)}</tr>`).join('')}`.
    # A marcacao vem do literal de dentro, entao a pergunta certa e sobre as
    # interpolacoes DELE — recursivamente. Vale a ressalva ja declarada no
    # cabecalho: concatenacao com `+` fora de literal continua sendo ponto cego.
    if "`" in e:
        aninhados = _literais_com_html(e)
        if aninhados:
            return all(
                _e_seguro(sub)
                for _, lit in aninhados
                for _, sub in _interpolacoes(lit)
            )
    if _RE_FORMATADOR_NUMERICO.search(e):
        return True
    if _RE_MAPA_CONSTANTE.match(e):
        return True
    if _so_literais_e_condicao(e):
        return True
    if _RE_NOME_SIMPLES.match(e) and e in FRAGMENTOS_CONFIAVEIS:
        return True
    # Ternario cujos dois ramos sao seguros por conta propria.
    if "?" in e and ":" in e:
        cond, resto = e.split("?", 1)
        profundidade = 0
        corte = -1
        for i, ch in enumerate(resto):
            if ch == "?":
                profundidade += 1
            elif ch == ":":
                if profundidade == 0:
                    corte = i
                    break
                profundidade -= 1
        if corte >= 0:
            return _e_seguro(resto[:corte]) and _e_seguro(resto[corte + 1:])
    return False


def _interpolacoes(literal: str):
    """Devolve (deslocamento, expressao) de cada `${...}` do template literal."""
    achados = []
    i = 0
    while True:
        ini = literal.find("${", i)
        if ini < 0:
            return achados
        # Casar a chave de fechamento contando aninhamento — `${a ? `${b}` : ''}`
        # tem chaves dentro, e cortar na primeira quebraria a expressao.
        profundidade = 1
        j = ini + 2
        while j < len(literal) and profundidade:
            if literal[j] == "{":
                profundidade += 1
            elif literal[j] == "}":
                profundidade -= 1
            j += 1
        achados.append((ini, literal[ini + 2: j - 1]))
        i = j


def _literais_com_html(codigo: str):
    """
    Devolve (deslocamento, conteudo) dos template literals que contem tag HTML.

    Varredura de caracteres, nao regex: template literal aninhado dentro de
    `${...}` e comum aqui, e regex nao conta profundidade.
    """
    return _varrer(codigo)[0]


def _varrer(codigo: str):
    """
    Percorre o codigo uma vez e devolve `(literais, ignorados)`.

    `literais`  : (deslocamento do conteudo, conteudo) de cada template literal
                  de PRIMEIRO NIVEL que contem tag HTML. Os aninhados ficam
                  dentro do conteudo do pai e sao conferidos recursivamente por
                  `_e_seguro` — abri-los aqui os contaria duas vezes.
    `ignorados` : (inicio, fim) de cada comentario pulado. Serve a conferencia
                  de cobertura do `main`: uma crase dentro de comentario nao e
                  um literal e nao pode contar como cobertura faltante.
    """
    achados = []
    ignorados = []
    i = 0
    n = len(codigo)
    while i < n:
        ch = codigo[i]
        # Pular literais de string comuns e comentarios, onde uma crase e texto.
        #
        # A REGRA DA QUEBRA DE LINHA (corrigida em 2026-08-02) e o que impede
        # a varredura de se perder. Em JavaScript uma string com aspas simples
        # ou duplas NAO pode conter quebra de linha crua. Entao, se o suposto
        # fechamento so aparece numa linha seguinte, aquilo nao era uma string
        # — e a aspa era outra coisa.
        #
        # O caso real que expos o defeito, no proprio `esc()` desta tela:
        #
        #     .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
        #
        # A aspa dentro da EXPRESSAO REGULAR `/"/g` era lida como abertura de
        # string; a varredura saia procurando o fechamento e engolia 1.875
        # caracteres ate achar outra aspa la adiante. Dali em diante tudo
        # dessincronizava, e **32% do bloco de script deixava de ser varrido**
        # — justamente o trecho que desenha a tabela de apontamentos, que e
        # onde conteudo de cliente vira HTML. O script imprimia verde sem ter
        # olhado a parte mais perigosa do arquivo.
        #
        # Distinguir divisao de expressao regular exige saber o token
        # anterior, ou seja, um lexer de JavaScript inteiro. A regra da quebra
        # de linha custa tres linhas e resolve o caso; quando ela nao decide,
        # a varredura anda UM caractere, que e o comportamento seguro (no
        # maximo re-analisa texto, nunca pula codigo).
        if ch in "'\"":
            fim = i + 1
            while fim < n and codigo[fim] != ch and codigo[fim] != "\n":
                fim += 2 if codigo[fim] == "\\" else 1
            if fim < n and codigo[fim] == ch:
                i = fim + 1          # era string mesmo: pula ate o fechamento
            else:
                i += 1               # nao era: segue caractere a caractere
            continue
        if codigo.startswith("//", i):
            ini_com = i
            i = codigo.find("\n", i)
            if i < 0:
                ignorados.append((ini_com, n))
                break
            ignorados.append((ini_com, i))
            continue
        if codigo.startswith("/*", i):
            ini_com = i
            fim = codigo.find("*/", i)
            i = n if fim < 0 else fim + 2
            ignorados.append((ini_com, i))
            continue
        if ch == "`":
            ini = i + 1
            profundidade = 0
            j = ini
            while j < n:
                c = codigo[j]
                if c == "\\":
                    j += 2
                    continue
                if c == "$" and codigo.startswith("${", j):
                    profundidade += 1
                    j += 2
                    continue
                if c == "}" and profundidade:
                    profundidade -= 1
                elif c == "`" and not profundidade:
                    break
                j += 1
            conteudo = codigo[ini:j]
            if _RE_TEM_TAG.search(conteudo):
                achados.append((ini, conteudo))
            i = j + 1
            continue
        i += 1
    return achados, ignorados


def _crases_nao_cobertas(codigo: str) -> list[int]:
    """
    Toda crase-seguida-de-tag esta dentro de algo que a varredura enxergou?

    Conferencia INDEPENDENTE da varredura, por um caminho trivial (uma regex).
    Existe porque em 2026-08-02 a varredura se perdia numa aspa dentro de
    expressao regular (`.replace(/"/g, ...)` do proprio `esc()`), deixava
    **32% do bloco de script sem olhar** — inclusive a tabela de apontamentos,
    que e onde conteudo de cliente vira HTML — e mesmo assim imprimia verde.

    Uma crase de HTML e legitima em tres lugares: abrindo um literal de
    primeiro nivel, DENTRO de um literal (aninhada, conferida recursivamente
    por `_e_seguro`) ou dentro de comentario. Fora desses tres, a varredura
    passou por cima — e o resultado dela nao vale.
    """
    literais, ignorados = _varrer(codigo)
    coberto: list[tuple[int, int]] = list(ignorados)
    for desloc, conteudo in literais:
        coberto.append((desloc - 1, desloc + len(conteudo) + 1))

    fora = []
    for m in _RE_CRASE_TAG.finditer(codigo):
        p = m.start()
        if not any(ini <= p < fim for ini, fim in coberto):
            fora.append(p)
    return fora


# Autoteste: cada caso e (rotulo, deve_passar, trecho). Roda sempre, antes da
# varredura de verdade. Um lint que parou de enxergar o defeito e pior que lint
# nenhum — ele imprime verde, que e a leitura que deixou o A.1 aberto por uma
# semana. Os quatro primeiros casos sao os padroes reais do achado.
_AUTOTESTE = [
    ("A.1: nome de cliente cru no <option>", False,
     '`<option value="${p.projeto_id}">${p.cliente_nome} - ${p.projeto_nome}</option>`'),
    ("A.5: erro.message cru", False,
     '`<option value="">Erro: ${erro.message}</option>`'),
    ("dado cru dentro de atributo", False, '`<img alt="${a.legenda}">`'),
    ("dado cru dentro de handler on*", False, '`<b onclick="ir(${a.id})">x</b>`'),
    ("literal aninhado sem escape", False,
     "`<ul>${l.map((r) => `<li>${r.nome}</li>`).join('')}</ul>`"),
    ("corrigido com esc()", True, '`<option>${esc(p.cliente_nome)}</option>`'),
    ("numero com Number()", True, '`<option value="${Number(p.id)}">x</option>`'),
    ("ternario de literais nossos", True, "`<b>${a.ativo ? '<i>sim</i>' : ''}</b>`"),
    ("literal puro", True, "`<b>${'texto fixo'}</b>`"),
    ("consulta em mapa de constantes", True,
     '`<b class="${CORES_STATUS[a.status]}">x</b>`'),
    ("literal aninhado com escape", True,
     "`<ul>${l.map((r) => `<li>${esc(r.nome)}</li>`).join('')}</ul>`"),
    ("texto sem tag nao e HTML", True, "`Papel de ${u.email}`"),
]


# Trecho que reproduz a dessincronia de 2026-08-02: a aspa dentro da expressao
# regular do proprio `esc()`. Antes da correcao, a varredura tratava esse `"`
# como abertura de string, saia procurando o fechamento e pulava o HTML que
# vem depois — em silencio, imprimindo verde.
_CODIGO_DESSINCRONIA = """
function esc(t) {
  return String(t).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function linha(a) {
  return `<td>${a.nome_do_cliente}</td>`;
}
"""


def _autoteste() -> int:
    """Confere que o lint ainda acusa o padrao do A.1 e nao acusa o correto."""
    falhas = 0

    # --- A varredura nao pode se perder numa aspa de expressao regular ---
    lits = _literais_com_html(_CODIGO_DESSINCRONIA)
    if not lits:
        print("    FALHA no autoteste (dessincronia): a varredura perdeu o HTML")
        print("      que vem DEPOIS de uma aspa dentro de expressao regular.")
        print("      Foi assim que 32% do script ficou sem verificacao em")
        print("      2026-08-02, com o script imprimindo verde.")
        falhas += 1
    elif not _crases_nao_cobertas(_CODIGO_DESSINCRONIA) == []:
        print("    FALHA no autoteste: a conferencia de cobertura acusou o")
        print("      trecho de controle, que esta correto.")
        falhas += 1
    else:
        achou_cru = any(
            not _e_seguro(expr)
            for _, lit in lits
            for _, expr in _interpolacoes(lit)
        )
        if not achou_cru:
            print("    FALHA no autoteste (dessincronia): o HTML depois da")
            print("      expressao regular foi varrido, mas o dado cru dele")
            print("      nao foi acusado.")
            falhas += 1

    for rotulo, deve_passar, trecho in _AUTOTESTE:
        acusou = [
            expr
            for _, lit in _literais_com_html(trecho)
            for _, expr in _interpolacoes(lit)
            if not _e_seguro(expr)
        ]
        ok = (not acusou) == deve_passar
        if not ok:
            falhas += 1
            esperado = "passar limpo" if deve_passar else "ACUSAR"
            print(f"    FALHA no autoteste ({rotulo}): esperado {esperado},"
                  f" acusou {len(acusou)}")
    if falhas:
        print(f"\n  {falhas} caso(s) de autoteste falharam — o lint deixou de")
        print("  reconhecer o padrao que ele existe para pegar. Corrija o script")
        print("  ANTES de confiar no resultado da varredura abaixo.")
    else:
        print(f"    autoteste: {len(_AUTOTESTE)} caso(s) + a trava de "
              f"dessincronia OK (o padrao do A.1 ainda e acusado)")
    return falhas


def main() -> int:
    print("=" * 70)
    print("HTML MONTADO POR STRING: DADO SEM ESCAPE - CUSTO ZERO")
    print("=" * 70)
    print()
    if _autoteste():
        print("=" * 70)
        return 1

    if not os.path.isdir(PASTA_ESTATICA):
        print(f"\n  ERRO: pasta nao encontrada: {PASTA_ESTATICA}")
        return 1

    # Desde 2026-08-04 (SEG-7) o JavaScript da tela mora em `app/static/app.js`.
    # Varrer so os `.html` deixaria de fora exatamente o arquivo onde conteudo de
    # cliente vira HTML — e a trava de "varredura vazia" logo abaixo acusaria a
    # extracao como se fosse defeito, o que e o alarme certo pelo motivo errado.
    #
    # Efeito colateral bem-vindo: num `.js` nao existe comentario HTML, e foi um
    # `<!-- ... -->` com crase dentro que derrubou o login em 2026-08-01. Varrer
    # JavaScript de verdade e mais simples do que varrer JavaScript embutido em
    # HTML — a dessincronia de 2026-08-02, que fez este lint cobrir so 68% do
    # codigo, nasceu justamente dessa mistura.
    fontes = sorted(
        os.path.join(PASTA_ESTATICA, a)
        for a in os.listdir(PASTA_ESTATICA)
        if a.lower().endswith((".html", ".htm", ".js"))
    )
    if not fontes:
        print(f"\n  ERRO: nenhuma tela nem .js encontrado em {PASTA_ESTATICA}")
        return 1

    falhas = []
    conferidas = 0

    for caminho in fontes:
        with open(caminho, encoding="utf-8") as f:
            html = f.read()
        rel = os.path.relpath(caminho, RAIZ).replace(os.sep, "/")
        do_arquivo = 0

        if caminho.lower().endswith(".js"):
            # O arquivo inteiro E o codigo: uma "unidade" comecando no byte 0.
            unidades = [(html, 0)]
        else:
            unidades = [(b.group(1), b.start(1)) for b in _RE_SCRIPT.finditer(html)]

        for codigo, base in unidades:

            # Conferencia independente: nenhuma crase-com-tag pode ter ficado
            # fora do que a varredura enxergou. Ver `_crases_nao_cobertas`.
            for pos in _crases_nao_cobertas(codigo):
                linha = html.count("\n", 0, base + pos) + 1
                falhas.append(
                    f"{rel}:{linha}  A VARREDURA NAO COBRIU este HTML — ela se "
                    f"perdeu antes daqui, e o resultado abaixo esta incompleto."
                )

            for desloc_lit, literal in _literais_com_html(codigo):
                for desloc_int, expr in _interpolacoes(literal):
                    conferidas += 1
                    do_arquivo += 1
                    if _e_seguro(expr):
                        continue
                    pos = base + desloc_lit + desloc_int
                    linha = html.count("\n", 0, pos) + 1
                    achatado = " ".join(expr.split())[:70]
                    falhas.append(f"{rel}:{linha}  ${{{achatado}}}")

        print(f"    {rel}: {do_arquivo} interpolacao(oes) dentro de HTML")

    print(f"\n  {conferidas} interpolacao(oes) conferida(s)\n")

    if conferidas == 0:
        # Mesma trava do `testar_rotas.py` e do `verificar_js.py`: varredura que
        # nao acha nada passaria verde sem ter verificado coisa alguma.
        print("  ERRO: nenhuma interpolacao encontrada — a varredura")
        print("  provavelmente parou de funcionar (o app.js tem dezenas).")
        print("=" * 70)
        return 1

    if falhas:
        print(f"  {len(falhas)} INTERPOLACAO(OES) SEM ESCAPE COMPROVADO:\n")
        for f_ in falhas:
            print(f"    - {f_}")
        print("\n  Envolva o valor em `esc(...)` (texto) ou `Number(...)` (numero).")
        print("  Se o valor for HTML montado neste mesmo arquivo, declare o nome")
        print("  em FRAGMENTOS_CONFIAVEIS aqui no script, com o motivo ao lado.")
        print("\n  Achado A.1 da auditoria: nome de cliente com `<img onerror=...>`")
        print("  vira script executado no navegador de quem abre a tela.")
        print("=" * 70)
        return 1

    print("  Todo dado interpolado em HTML passa por escape comprovado.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
