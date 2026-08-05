"""
services/ortografia.py
======================

Camada DETERMINISTICA da revisao ortografica (ORT-1).

Por que existe
--------------
Ate 2026-08-05 a base da revisao ortografica deste sistema era **uma frase** no
system prompt (*"grafia conforme o acordo ortografico vigente"*) mais o
conhecimento do modelo configurado. Nenhum dicionario, nenhuma norma consultada
— e, ao mesmo tempo, `ORTOGRAFIA` esta em `CATEGORIAS_OBJETIVAS`, ou seja: o
palpite do modelo era **escrito direto no pacote do cliente**.

Este modulo cobre a parte da ortografia que **nao precisa de palpite**: as
grafias que o Acordo Ortografico de 1990 (em vigor no Brasil desde 2009)
aboliu. "freqüência" nao e uma escolha de estilo nem um caso de julgamento: o
trema deixou de existir no portugues. Custo zero, sempre igual, e a
justificativa cita a regra em vez de pedir confianca.

O que este modulo NAO e
-----------------------
**Nao e o VOLP.** O Vocabulario Ortografico da Lingua Portuguesa nao tem API
publica nem base distribuivel (apurado em 2026-08-05: a pagina da ABL devolve
403 a acesso automatizado, e o app oficial baixa a base so para consulta
humana). O que existe aqui e a *regra* do Acordo, aplicada a formas fechadas.
A verificacao contra vocabulario e o ORT-2, com o dicionario VERO/hunspell —
que tambem nao e o VOLP, e sim derivado dele.

**Nao cobre tudo.** Concordancia, regencia, crase e homofono dependente de
contexto (mas/mais, mal/mau, senao/se nao) continuam sendo da IA. Este modulo
so afirma o que pode provar.

As duas familias, e por que a distincao importa
-----------------------------------------------
1. **PADRAO** — sequencias que **nao existem mais** no portugues escrito. `qü`,
   `gü`, `êem`, `ôo`: qualquer palavra que as contenha esta na grafia antiga,
   sem excecao. Aqui o padrao e seguro *porque* o alvo foi abolido.

2. **LISTA FECHADA** — tudo o mais. Foi a licao mais caras desta rodada: a
   proposta original do responsavel incluia "abolir o acento diferencial" como
   regra geral, e **o acento diferencial tem excecoes que ficaram**. `pôde`
   (preterito, ≠ pode), `pôr` (verbo, ≠ por) e `fôrma` (facultativo) continuam
   acentuados. Uma regra por padrao escreveria `pôr`→`por` e **introduziria
   erro em texto correto** — que e pior do que nao achar o erro, porque o
   sistema escreve no arquivo entregue.

Tres armadilhas que este modulo recusa de proposito
---------------------------------------------------
- **`por tanto` -> `portanto`**: falso positivo garantido. *"Trabalhou por
  tanto tempo"*, *"por tanto esforco"* sao legitimos e comuns em curso.
- **`mal` + palavra por padrao**: `mal-entendido` (substantivo) e *"foi mal
  entendido"* (participio) coexistem com sentidos diferentes. Compostos entram
  so por lista.
- **`pra`/`né`/`tá`**: nao sao ortografia, sao registro. Vao para o tom do
  projeto (ORT-3), com `objetivo=False`, e ligados por origem — curso com tom
  informal deliberado nao pode ter a voz reescrita, e depoimento de personagem
  menos ainda.

Formato de saida
----------------
Dicionarios no MESMO formato que a IA produz, como `marca.py` e
`integridade.py` — mas com uma diferenca central: aqui `objetivo=True` e
`sugestao` vem preenchida. Este e o unico verificador estatico do projeto cuja
saida **entra no pacote do cliente**, e e o ponto: correcao com resposta unica
e exatamente o que pode ser aplicada sem julgamento humano.

Roda sobre os FRAGMENTOS extraidos (nao sobre os arquivos) para herdar a
ancoragem e a reexpansao de ocorrencias do caminho da IA. Rodar sobre arquivos,
como as outras estaticas, deixaria o apontamento sem ancora — e sem ancora ele
nao e aplicavel, o que anularia a razao de existir do modulo.
"""

from __future__ import annotations

import logging
import re
import unicodedata

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 1. PADROES: sequencias abolidas pelo Acordo
# ---------------------------------------------------------------------------
# Cada entrada: (regex, funcao de troca, motivo citado na justificativa).
#
# Todas casam sequencias que NAO EXISTEM mais no portugues escrito. E por isso
# que aqui o padrao e legitimo: nao ha excecao a proteger, porque nao ha forma
# correta que contenha a sequencia.
_PADROES: list[tuple[re.Pattern, str, str]] = [
    # --- Trema ------------------------------------------------------------
    # O Acordo aboliu o trema em palavras portuguesas. Restrito a `qü`/`gü` de
    # proposito: e onde o trema portugues ocorria, e a restricao protege nome
    # proprio estrangeiro (Müller, Bündchen), que MANTEM o trema e nao e nosso
    # para corrigir.
    #
    # A vogal seguinte pode vir ACENTUADA, e isso quase passou: a primeira
    # versao usava `[ei]` e nao reconhecia **nenhuma** das duas palavras com
    # trema mais comuns em curso — "freqüência" e "conseqüência" —, porque nas
    # duas o que vem depois do trema e `ê`, nao `e`. Achado pelo proprio teste.
    (
        re.compile(r"([qg])ü([eiêí])", re.IGNORECASE),
        r"\1u\2",
        "o Acordo Ortografico aboliu o trema nas palavras portuguesas",
    ),
    # --- Hiato "êem" ------------------------------------------------------
    # creem, leem, veem, deem, preveem, releem, descreem.
    (
        re.compile(r"êem\b", re.IGNORECASE),
        "eem",
        "o Acordo aboliu o acento no hiato 'ee' (creem, leem, veem, deem)",
    ),
    # --- Hiato "ôo" -------------------------------------------------------
    # voo, enjoo, zoo, perdoo, abencoo, moo, coo.
    (
        re.compile(r"ôo", re.IGNORECASE),
        "oo",
        "o Acordo aboliu o acento no hiato 'oo' (voo, enjoo, perdoo)",
    ),
    # --- Ditongos abertos 'ei'/'oi' em PAROXITONA -------------------------
    # ideia, assembleia, plateia, geleia, colmeia, boia, joia, paranoia.
    #
    # O `(?=[aeiouáéíóúâêôãõ])` e a parte que importa: exige VOGAL depois do
    # ditongo, o que caracteriza a paroxitona. Sem ele, "papeis", "aneis",
    # "reis", "heroi", "doi", "constroi" — OXITONAS, que MANTEM o acento —
    # seriam "corrigidas" e o sistema escreveria erro em texto certo.
    (
        re.compile(r"é(?=i[aeiouáéíóúâêôãõ])", re.IGNORECASE),
        "e",
        "o Acordo aboliu o acento nos ditongos abertos 'ei'/'oi' das palavras "
        "paroxitonas (ideia, assembleia, plateia)",
    ),
    (
        re.compile(r"ó(?=i[aeiouáéíóúâêôãõ])", re.IGNORECASE),
        "o",
        "o Acordo aboliu o acento nos ditongos abertos 'ei'/'oi' das palavras "
        "paroxitonas (boia, joia, paranoia)",
    ),
]


# ---------------------------------------------------------------------------
# 2. LISTA FECHADA: uma entrada por forma, nunca por padrao
# ---------------------------------------------------------------------------
# Aqui moram os casos em que existe forma correta parecida com a incorreta, e
# um padrao atropelaria a correta. A palavra e comparada INTEIRA (fronteira de
# palavra), e a lista traz o plural explicitamente — em vez de derivar plural
# por regra, que e como se introduz o proximo falso positivo.
_FORMAS: dict[str, tuple[str, str]] = {}


def _registrar(motivo: str, pares: dict[str, str]) -> None:
    """Acrescenta um bloco de formas com o mesmo motivo."""
    for errada, certa in pares.items():
        _FORMAS[errada.lower()] = (certa, motivo)


# --- Acento diferencial abolido -------------------------------------------
# ATENCAO ao que NAO esta aqui, e e deliberado: `pôde`, `pôr` e `fôrma`
# MANTIVERAM o acento e nao aparecem em lugar nenhum deste modulo. Eram o
# risco central da proposta original. `testar_ortografia.py` exige que as tres
# passem intactas.
_registrar(
    "o Acordo aboliu o acento diferencial nesta palavra (as excecoes que "
    "ficaram sao 'pode/pôde', 'por/pôr' e a facultativa 'forma/fôrma')",
    {
        "pára": "para",
        "páras": "paras",
        "pélo": "pelo", "pélos": "pelos",
        "péla": "pela", "pélas": "pelas",
        "pêlo": "pelo", "pêlos": "pelos",
        "pólo": "polo", "pólos": "polos",
        "pêra": "pera", "pêras": "peras",
        "côa": "coa", "côas": "coas",
    },
)

# --- Ditongo aberto seguido de CONSOANTE ----------------------------------
# O padrao acima exige vogal depois do ditongo (para nao pegar oxitona). Estas
# sao paroxitonas em que vem consoante, entao precisam de entrada propria.
_registrar(
    "o Acordo aboliu o acento nos ditongos abertos 'ei'/'oi' das palavras "
    "paroxitonas",
    {
        "heróico": "heroico", "heróica": "heroica",
        "heróicos": "heroicos", "heróicas": "heroicas",
        "paranóico": "paranoico", "paranóica": "paranoica",
        "estóico": "estoico", "estóica": "estoica",
        "alcalóide": "alcaloide", "alcalóides": "alcaloides",
        "asteróide": "asteroide", "asteróides": "asteroides",
    },
)

# --- Hifen: prefixo + palavra que passou a se juntar ----------------------
# Lista curta e conservadora de proposito. O hifen e a area mais dificil do
# Acordo, com regras que dependem da letra inicial do segundo elemento, e uma
# lista errada aqui escreve erro no arquivo do cliente. As que MANTEM hifen
# (`micro-ondas`, `contra-ataque`, `anti-inflamatorio` — vogal repetida; e todo
# prefixo tonico acentuado: `pré-escolar`, `pós-graduacao`) nao aparecem aqui,
# e o teste exige que continuem intactas.
_registrar(
    "com o Acordo, este prefixo passou a se unir sem hifen quando o segundo "
    "elemento comeca por consoante ou vogal diferente",
    {
        "anti-social": "antissocial", "anti-sociais": "antissociais",
        "auto-escola": "autoescola", "auto-escolas": "autoescolas",
        "auto-estrada": "autoestrada", "auto-estradas": "autoestradas",
        "auto-ajuda": "autoajuda",
        "auto-avaliação": "autoavaliação",
        "co-autor": "coautor", "co-autores": "coautores",
        "co-autoria": "coautoria",
        "contra-regra": "contrarregra",
        "extra-oficial": "extraoficial", "extra-oficiais": "extraoficiais",
        "infra-estrutura": "infraestrutura",
        "infra-estruturas": "infraestruturas",
        "semi-aberto": "semiaberto", "semi-abertos": "semiabertos",
        "sobre-humano": "sobre-humano",  # mantem: 'h' exige hifen
    },
)

# --- Compostos que exigem hifen, escritos separados -----------------------
# Por LISTA, nunca por padrao `mal` + palavra: "mal-entendido" (substantivo) e
# "foi mal entendido" (participio) coexistem com sentidos diferentes, e so a
# analise sintatica distingue. Estas sao as formas em que a versao separada nao
# tem leitura legitima.
_registrar(
    "este composto se escreve com hifen",
    {
        "mal estar": "mal-estar",
        "mal humorado": "mal-humorado",
        "mal humorada": "mal-humorada",
        "bem estar": "bem-estar",
        "bem vindo": "bem-vindo", "bem vinda": "bem-vinda",
        "bem vindos": "bem-vindos", "bem vindas": "bem-vindas",
    },
)

# --- Juncoes que viraram uma palavra so ----------------------------------
# `por tanto` NAO esta aqui, e e o exemplo que mais vale registrar: "trabalhou
# por tanto tempo" e "por tanto esforco" sao legitimos, e a troca cega
# produziria "portanto tempo". As tres abaixo nao tem leitura legitima
# separadas.
_registrar(
    "esta expressao se escreve como uma palavra so",
    {
        "tal vez": "talvez",
        "em bora": "embora",
        "de repente": "de repente",  # mantem: a forma junta nao existe
    },
)

# Entradas cuja "correcao" e igual a forma de entrada existem so para
# documentar a decisao (o hifen de `sobre-humano`, a separacao de `de
# repente`). Removidas aqui para nao gerar apontamento vazio.
_FORMAS = {k: v for k, v in _FORMAS.items() if k != v[0].lower()}

# Expressoes com espaco precisam de tratamento proprio: a varredura por palavra
# nao as encontraria. Separadas na carga para que a busca de multipalavra rode
# so quando ha o que buscar.
_COMPOSTAS: dict[str, tuple[str, str]] = {
    k: v for k, v in _FORMAS.items() if " " in k
}
_SIMPLES: dict[str, tuple[str, str]] = {
    k: v for k, v in _FORMAS.items() if " " not in k
}

# Uma alternancia so, para varrer o texto numa passada. `sorted` por tamanho
# decrescente para a alternativa mais longa vencer ("mal humorado" antes de
# "mal estar" nao importa aqui, mas a regra evita surpresa ao crescer a lista).
_RE_COMPOSTAS = (
    re.compile(
        r"\b(" + "|".join(
            re.escape(k) for k in sorted(_COMPOSTAS, key=len, reverse=True)
        ) + r")\b",
        re.IGNORECASE,
    )
    if _COMPOSTAS
    else None
)


# ---------------------------------------------------------------------------
# Formas que este modulo DELIBERADAMENTE nao toca
# ---------------------------------------------------------------------------
# Constante publica porque o ORT-2 (`services/dicionario.py`) precisa dela: o
# dicionario VERO **nao conhece `fôrma`** (medido em 2026-08-05 — ele sugere
# "forma", "formá", "firma"), entao sem esta lista o ORT-2 acusaria como
# "palavra desconhecida" exatamente a palavra que o ORT-1 protege. As duas
# camadas se contradiriam na mesma tela, sobre a mesma palavra.
#
# Uma lista, dois leitores: duplicar isto no outro modulo seria criar duas
# verdades que divergem na primeira alteracao.
EXCECOES_PROTEGIDAS: frozenset[str] = frozenset({
    # Acento diferencial que o Acordo MANTEVE.
    "pôde", "pôr", "fôrma",
    # Oxitonas com ditongo aberto: mantem acento (paroxitona perde).
    "herói", "heróis", "papéis", "anéis", "réis", "lençóis", "dói", "sóis",
    "constrói", "destrói", "corrói",
    # Hifens que o Acordo manteve (vogal/consoante repetida, prefixo tonico).
    "micro-ondas", "contra-ataque", "anti-inflamatório", "pré-escola",
    "pré-escolar", "pós-graduação", "sub-bloco", "sobre-humano",
})


# ---------------------------------------------------------------------------
# Aplicacao
# ---------------------------------------------------------------------------
def _casar_caixa(molde: str, novo: str) -> str:
    """
    Devolve `novo` com a capitalizacao de `molde`.

    Sem isto, "Idéia" no comeco de frase viraria "ideia" minusculo e o
    apontamento — que e AUTO-APLICAVEL — introduziria um erro de caixa ao
    corrigir um de acento. Tres casos cobrem o que aparece em curso: tudo
    maiusculo (titulo), primeira maiuscula (inicio de frase) e o resto.
    """
    if molde.isupper() and len(molde) > 1:
        return novo.upper()
    if molde[:1].isupper():
        return novo[:1].upper() + novo[1:]
    return novo


def _tem_acento_ou_trema(palavra: str) -> bool:
    """
    A palavra contem algum sinal diacritico?

    Atalho de custo: a varredura por padrao so precisa rodar em palavra
    acentuada, e a esmagadora maioria das palavras de um curso nao e.
    """
    return any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", palavra))


def _corrigir_palavra(palavra: str) -> tuple[str, str] | None:
    """
    A forma correta desta palavra e o motivo, ou None se ja esta certa.

    Ordem deliberada: lista fechada ANTES dos padroes. Se uma palavra esta na
    lista, e porque o caso dela nao e generalizavel — deixar o padrao responder
    primeiro seria deixar o mecanismo menos preciso decidir.
    """
    entrada = _SIMPLES.get(palavra.lower())
    if entrada is not None:
        return _casar_caixa(palavra, entrada[0]), entrada[1]

    if not _tem_acento_ou_trema(palavra):
        return None

    corrigida, motivos = palavra, []
    for padrao, troca, motivo in _PADROES:
        nova = padrao.sub(troca, corrigida)
        if nova != corrigida:
            corrigida, _ = nova, motivos.append(motivo)

    if corrigida == palavra:
        return None
    # A troca dos padroes escreve a letra de reposicao em MINUSCULA (é -> "e",
    # ü -> "u"), o que em texto maiusculo produzia "IDeIA" e "FREQuÊNCIA" —
    # apontamento auto-aplicavel trocando um erro de acento por um de caixa.
    # O molde e a palavra ORIGINAL, e nao a corrigida: "IDeIA".isupper() e
    # False, e a decisao ficaria errada justamente no caso que a exige.
    return _casar_caixa(palavra, corrigida), "; ".join(motivos)


def _apontamento(
    arquivo: str, trecho: str, sugestao: str, motivo: str
) -> dict:
    """
    Monta o dicionario no formato que a IA produz.

    `objetivo=True` e o que distingue este modulo de `marca.py` e
    `integridade.py`: aqui existe UMA resposta certa e ela pode ser escrita no
    pacote sem julgamento humano. A justificativa cita a regra em vez de pedir
    confianca — e diz de onde a correcao veio, porque "a IA achou" e "o Acordo
    determina" pedem leituras diferentes de quem revisa.
    """
    return {
        "arquivo": arquivo,
        "trecho_original": trecho,
        "sugestao": sugestao,
        "justificativa": (
            f"[Ortografia] '{trecho}' -> '{sugestao}': {motivo}. "
            "Verificacao deterministica (nao veio da IA): a regra vale sempre, "
            "independentemente de contexto."
        ),
        "categoria": "Ortografia",
        "severidade": "Media",
        "objetivo": True,
        "regra_origem": "",
        "escopo": "Texto",
    }


def verificar_fragmentos(fragmentos: list[dict]) -> list[dict]:
    """
    Aponta as grafias abolidas pelo Acordo nos fragmentos extraidos.

    Recebe a MESMA lista que iria para a IA (`arquivo`, `texto`, ...) e devolve
    apontamentos no mesmo formato que ela produz — entao a persistencia, a
    ancoragem e a reexpansao de ocorrencias funcionam sem nenhuma alteracao.

    Uma ocorrencia por (fragmento, palavra): o texto que repete a mesma palavra
    errada tres vezes gera tres apontamentos, e isso e o certo — a aplicacao
    corrige cada lugar, e a ancoragem e por posicao.

    Nunca levanta: erro aqui viraria falha de uma revisao que a IA ja pagou.
    """
    achados: list[dict] = []
    if not fragmentos:
        return achados

    for frag in fragmentos:
        texto = frag.get("texto") or ""
        arquivo = frag.get("arquivo") or ""
        if not texto:
            continue
        try:
            # Compostas primeiro: "mal estar" tem de ser visto como expressao
            # antes de "mal" e "estar" serem julgados como palavras soltas.
            if _RE_COMPOSTAS is not None:
                for m in _RE_COMPOSTAS.finditer(texto):
                    bruto = m.group(0)
                    certa, motivo = _COMPOSTAS[bruto.lower()]
                    achados.append(_apontamento(
                        arquivo, bruto, _casar_caixa(bruto, certa), motivo,
                    ))

            for m in re.finditer(r"\b[^\W\d_]+(?:-[^\W\d_]+)*\b", texto):
                palavra = m.group(0)
                resultado = _corrigir_palavra(palavra)
                if resultado is None:
                    continue
                certa, motivo = resultado
                achados.append(_apontamento(arquivo, palavra, certa, motivo))
        except Exception:  # pragma: no cover - extra nunca derruba a revisao
            logger.exception(
                "Falha ao verificar ortografia de um fragmento de '%s'; "
                "seguindo com os demais.", arquivo,
            )

    if achados:
        logger.info(
            "Ortografia (ORT-1, deterministica): %d apontamento(s) em %d "
            "fragmento(s).", len(achados), len(fragmentos),
        )
    return achados
