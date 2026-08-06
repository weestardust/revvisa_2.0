"""
Marcacao de codigo que o extrator entrega como se fosse texto (MARC-1).

Por que este modulo existe
--------------------------
Medido em 2026-08-06, comparando tres revisoes do mesmo curso ("Operacao
Alpha"): das 45 linhas do relatorio do Gemini, **23 (51%) eram identificador de
codigo** — `hud-player-name`, `stage-fg`, `fotohotspot-popup`,
`titulo-bloco-id`. No Claude, 22 de 43. Todas classificadas como
`Ortografia`, porque o dicionario (ORT-2) nao encontra "hud" no VERO e o modelo
confirma a suspeita.

A origem nao e o dicionario nem a IA: e a EXTRACAO. `_extrair_de_js` recolhe as
strings do JavaScript, e num curso de autoria propria boa parte delas e template
HTML — `'<p class="hud-player-name">'`, `'#stage-fg [data-scene="'`. O texto do
curso e as strings de marcacao saem do mesmo arquivo e pelo mesmo caminho.

E a mesma familia da calibracao de Storyline (2026-08-01), onde o ruido eram
mensagens do player e nomes de arquivo de midia, e do PROD-1 (2026-08-06), onde
era instrucao de producao. A diferenca e a fonte: aqui o ruido nao e conteudo
mal-endereçado, e sintaxe.

O criterio: SINAL POSITIVO de marcacao, e texto tem de sobrar
-------------------------------------------------------------
Duas condicoes, as duas necessarias:

1. o fragmento tem sinal de marcacao — atributo HTML (`class=`, `src=`,
   `data-*`, `aria-*`), seletor CSS no inicio, ou tag aberta sem fechar;
2. removidas as tags e os atributos, **nao sobra texto legivel**.

A segunda condicao e o que impede a perda que a primeira sozinha causaria:
`<p class="hud-missions-label">MISSOES CONCLUIDAS</p>` tem atributo E tem texto
que o aluno le — fica. `<p class="hud-player-name">` nao tem — sai.

Duas tentativas anteriores foram medidas e descartadas, e vale registrar por
que, para ninguem "simplificar" de volta:

- **so a condicao 1**: descartava `<p class="hud-missions-label">MISSOES
  CONCLUIDAS</p>` e o `alt="Santander Academia"` de um `<img>` — texto que o
  leitor de tela le;
- **exigir tamanho minimo de texto** (>= 12 caracteres, >= 2 palavras):
  descartava `MISSAO 01`, `USINA DELTA`, `Seu nome`, `de riscos` — titulo de
  tela e rotulo de campo, que sao texto de curso e curtos por natureza.

O que este modulo NAO faz
-------------------------
Nao limpa o fragmento. Descarta ou mantem, inteiro. Limpar a marcacao e deixar
o texto passaria a mandar para a IA um trecho que NAO existe no arquivo, e a
ancoragem (que casa `trecho_original` byte a byte para aplicar o ajuste) pararia
de encontrar o lugar — trocaria ruido no relatorio por ajuste que nao aplica.

Tambem nao e verificacao de acessibilidade: `alt=""` vazio em imagem decorativa
e correto, e julgar isso e do `integridade.py`.
"""

from __future__ import annotations

import re

# Nome do padrao, como aparece na declaracao de cobertura. Um so: a distincao
# entre "era seletor" e "era tag" nao muda nada para quem le o relatorio.
NOME_PADRAO = "Marcacao de codigo"

# Atributo de HTML. Texto de curso nao tem `class=` nem `aria-label=`.
_RE_ATRIBUTO = re.compile(
    r"\b(?:class|id|src|href|style|role|type|alt|title|width|height"
    r"|data-[\w-]+|aria-[\w-]+)\s*=",
    re.I,
)
# Seletor CSS no inicio do fragmento: `#stage-fg [data-scene="`, `.hud-icon`.
_RE_SELETOR = re.compile(r"^[#.][A-Za-z][\w-]*(?:\s|\[|$)")
# Tag aberta que o fragmento nao fecha: `<div class="x"` cortado no meio.
_RE_TAG_ABERTA = re.compile(r"<[a-z][a-z0-9]*\s[^>]*$", re.I)
# Classe no padrao BEM (`bloco__elemento`, `bloco--modificador`). Sinal proprio
# porque a lista de classes as vezes vem CRUA, sem tag e sem atributo em volta:
# `'fotohotspot-popup fotohotspot-popup--'`. `--`/`__` nao ocorrem em portugues,
# e por isso a marca e segura — hifen simples ocorre (`Raio-X`, `bem-vindo`) e
# NAO entra aqui.
_RE_BEM = re.compile(r"[A-Za-z0-9](?:--|__)")
# O token BEM inteiro, para tirar do "texto que sobra".
_RE_TOKEN_BEM = re.compile(r"\S*[A-Za-z0-9](?:--|__)\S*")
# Token com cara de classe CSS: minusculo, sem acento, com hifen/underscore.
# Usado SO quando ha um BEM no mesmo fragmento — ver `_texto_que_sobra`.
_RE_TOKEN_CLASSE = re.compile(r"\b[a-z0-9]+(?:[-_][a-z0-9]+)+\b")

_RE_TAG = re.compile(r"<[^>]*>")
# `<div`, `</p` — a tag que ficou sem o `>` porque o fragmento foi cortado.
_RE_NOME_TAG = re.compile(r"</?[a-z][a-z0-9]*", re.I)
# `data-scene=`, `class=` — atributo cujo valor nao veio junto. Texto de curso
# com sinal de igual (`lucro = receita - custo`) perde so o "lucro =" e segue
# com texto, entao continua sendo mantido.
_RE_NOME_ATRIBUTO = re.compile(r"[\w-]+\s*=")
_RE_SELETOR_INTERNO = re.compile(r"[#.][A-Za-z][\w-]*")
# Atributo com valor entre aspas, E TAMBEM o atributo cortado no meio
# (`data-scene="`), que e como o extrator de JS entrega pedaco de template.
# Sem a segunda forma, `#stage-fg [data-scene="` deixava as palavras "data" e
# "scene" como se fossem texto do curso.
_RE_ATRIBUTO_INTEIRO = re.compile(
    r"[\w-]+\s*=\s*\"[^\"]*\"?|[\w-]+\s*=\s*'[^']*'?"
)
_RE_PALAVRA = re.compile(r"[A-Za-zÀ-ÿ]{2,}")


def _texto_que_sobra(bruto: str) -> str:
    """
    O que resta depois de tirar tags, atributos e seletores.

    O valor de `alt`/`title` e RECUPERADO antes de os atributos sairem: e texto
    que alguem le (leitor de tela, tooltip), e perde-lo faria a imagem com
    descricao errada passar batida.
    """
    legiveis = " ".join(
        m.group(1)
        for m in re.finditer(
            r"\b(?:alt|title)\s*=\s*\"([^\"]+)\"|\b(?:alt|title)\s*=\s*'([^']+)'",
            bruto, re.I,
        )
        if (m.group(1) or m.group(2))
    )
    s = _RE_ATRIBUTO_INTEIRO.sub(" ", bruto)
    s = _RE_TAG.sub(" ", s)
    # Nome de tag e de atributo tambem saem. Sem isto, `<span class="` deixava
    # "span" e `#stage-fg [data-scene=` deixava "data scene" — nomes da
    # linguagem contados como texto do curso, que era o defeito de origem.
    s = _RE_NOME_TAG.sub(" ", s)
    s = _RE_NOME_ATRIBUTO.sub(" ", s)
    s = _RE_SELETOR_INTERNO.sub(" ", s)
    # Token BEM (`fotohotspot-popup--`) tambem sai: quando a lista de classes
    # vem crua, sem tag nem atributo, ele E o fragmento inteiro, e deixa-lo
    # aqui faria "fotohotspot" e "popup" contarem como texto de curso.
    s = _RE_TOKEN_BEM.sub(" ", s)
    # E, quando o BEM aparece, os IRMAOS dele na mesma lista tambem sao classe:
    # `'fotohotspot-popup fotohotspot-popup--'` e um par bloco+modificador, e so
    # o segundo carrega o `--`. A varredura extra vale SO nesse contexto, e so
    # para token minusculo-com-hifen — `Raio-X` tem maiuscula e `bem-vindo`
    # nunca aparece ao lado de um `--`.
    if _RE_BEM.search(bruto):
        s = _RE_TOKEN_CLASSE.sub(" ", s)
    return " ".join(_RE_PALAVRA.findall(f"{s} {legiveis}"))


def e_marcacao_de_codigo(texto: str) -> str | None:
    """
    Este fragmento e marcacao sem texto? Devolve o NOME do padrao, ou None.

    Devolve o nome e nao `True` pelo mesmo motivo de `producao`: quem chama
    precisa dizer no log, na cobertura e no teste *por que* descartou. Descarte
    sem motivo e descarte que ninguem audita depois.
    """
    bruto = (texto or "").strip()
    if not bruto:
        return None

    tem_sinal = bool(
        _RE_ATRIBUTO.search(bruto)
        or _RE_SELETOR.match(bruto)
        or _RE_TAG_ABERTA.search(bruto)
        or _RE_BEM.search(bruto)
    )
    if not tem_sinal:
        return None

    # A segunda condicao. Sem ela, texto real com atributo iria embora junto.
    if _texto_que_sobra(bruto):
        return None

    return NOME_PADRAO
