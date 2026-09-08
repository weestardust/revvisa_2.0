"""
services/dicionario.py
======================

Camada de VOCABULARIO da revisao ortografica (ORT-2), sobre o dicionario
VERO/hunspell pt_BR.

Relacao com o VOLP, escrita aqui para nao ser arredondada em nenhum documento
-----------------------------------------------------------------------------
O dicionario usado e o **VERO** (Verificador Ortografico Livre), o mesmo do
LibreOffice: 312.368 palavras, LGPLv3 + Mozilla Public License, versionado em
`app/data/hunspell/`. Ele e **derivado do VOLP, e nao e o VOLP**.

O VOLP nao tem caminho legitimo de consulta automatizada (apurado em
2026-08-05: sem API publica, sem base distribuivel, e a pagina da ABL devolve
403 a acesso automatizado). Entao a frase honesta para o cliente e *"usamos o
dicionario oficial do LibreOffice para portugues do Brasil, construido a partir
do VOLP"* — nunca *"usamos o VOLP"*.

Por que VETO e nao GERADOR — e por que a medicao decidiu isso
-------------------------------------------------------------
A proposta original era *"aplicar a melhor sugestao, com filtro de distancia
<= 3"*. Duas medicoes mataram essa ideia, e as duas valem registradas:

1. **`suggest('Revvo')` devolve `['Revivo', 'Revoo', 'Relvo']`.** O dicionario
   nao conhece o nome da propria empresa — nem SCORM, Storyline, LMS, CAIXA, ou
   nome de pessoa nenhum. Aplicar a "melhor sugestao" trocaria o nome do
   cliente dentro do curso entregue.

2. **`suggest()` tem custo imprevisivel.** Medido: 0,4 s para "Revvo" e
   **1.948 s (32 minutos) para 20 palavras** — medicao completa, ~139 s por
   palavra desconhecida —, porque o espaco de busca por edicao explode em
   Python puro. Num curso com centenas de nomes proprios isso nao "ficaria
   lento": nao terminaria. E revisao travada foi o defeito do dia anterior.

   E as sugestoes sao piores que inuteis:

       SCORM      -> SCORE, CORMOSO, COSCORAM
       Storyline  -> Tolineiro, Nestoriano, Estenocline
       e-learning -> pinguelear, engalear, Leningrado
       onboarding -> gardingo, gardingato, bombardino

Entao este modulo **nunca chama `suggest()`**. Ele responde uma pergunta so:
*"esta palavra existe no dicionario?"*. O que ele produz e uma **suspeita**
(`objetivo=False`), que nunca e escrita no pacote sozinha.

O que ele faz de mais valioso: conferir a IA
--------------------------------------------
`revisar_apontamentos_da_ia()` e a parte que ataca o problema de origem. Se a
IA quer trocar uma palavra que o VERO **aceita**, essa correcao perde o direito
de ser auto-aplicavel e passa a esperar decisao humana. Antes disto, 131
correcoes ortograficas do historico foram escritas no pacote do cliente sem
nenhuma segunda fonte.

Quatro filtros contra o alarme falso
------------------------------------
Palavra desconhecida **nao e** erro: pode ser nome proprio, termo tecnico,
estrangeirismo ou neologismo. Ferramenta que grita demais e ferramenta
desligada, entao antes de apontar:

1. **Lista base** de termos do dominio (SCORM, LMS, e-learning, Storyline...).
2. **Termos das regras do cliente** — o que a Revvo cadastrou como vocabulario
   daquele cliente e, por definicao, vocabulario valido dele.
3. **Frequencia no proprio material**: palavra que aparece muitas vezes e
   vocabulario do curso, nao erro de digitacao. Erro de digitacao aparece uma
   ou duas vezes; o nome do produto aparece cinquenta.
4. **Palavra que existe em INGLES** — o filtro de 2026-08-06, abaixo.

Estrangeirismo escrito certo nao e erro de ortografia (2026-08-06)
------------------------------------------------------------------
Regra do responsavel, depois de ler a revisao #45: *"palavras estrangeiras nao
devem ser mapeadas, a nao ser que estejam escritas erradamente mesmo na outra
lingua"*. Aquela revisao produziu **7 suspeitas de vocabulario e as 7 eram
ingles correto** — `Storyboard`, `Cross`, `selling`, `cross-selling`, `Badges`,
`rating`, `looping`. Nenhuma delas e erro; nenhuma delas tem correcao possivel;
e cada uma custou uma linha de triagem.

A regra e implementada literalmente: a palavra que o **pt_BR recusa mas o
en_US aceita** deixa de virar suspeita. `feddback` continua sendo apontado,
porque nao existe em ingles tambem — que e exatamente o caso que a regra manda
manter.

Medido nos quatro materiais que ainda estavam em disco em 2026-08-06:

    #45 storyboard PPTX   8 suspeitas -> 1   (as 7 vetadas eram ingles)
    #42 SCORM            75 suspeitas -> 34  (41 vetadas: banking, broker...)
    #43 e #44 DOCX        2 suspeitas -> 2   (MICAO e recomendacao: erro real)

**Zero erro real perdido nos quatro.**

**So ingles, e a recusa do espanhol e medida, nao preguica.** Espanhol e
portugues compartilham a forma de palavras que sao ERRO em portugues:
`profesor`, `necesario`, `comun`, `oficina` sao espanhol perfeito e erro de
grafia num curso em pt-BR. Um veto por espanhol esconderia justamente a familia
de erro mais comum em material traduzido. Se um dia entrar outra lingua, ela
precisa da mesma medicao que esta teve.

**Limite declarado:** um erro de digitacao em portugues que por acaso resulte
numa palavra inglesa valida passa a nao ser apontado por esta camada. E o preco
da regra, e ele e menor que o de 7 linhas de ruido para cada palavra estrangeira
de um curso corporativo — que usa dezenas delas.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections import Counter

from app.services import ortografia as svc_ortografia

logger = logging.getLogger(__name__)

# Onde o dicionario vive. Versionado no repositorio de proposito (decisao do
# responsavel, 2026-08-05): 1,31 MB comprimido, e o que se ganha e poder dizer
# "revisado com o VERO 3.2" em cada revisao. Baixar em tempo de execucao
# tornaria a versao desconhecida e, pior, um download que falhasse em silencio
# faria "nenhum erro de ortografia" ficar indistinguivel de "nao verifiquei".
_BASE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "hunspell")
CAMINHO_DICIONARIO = os.path.join(_BASE, "pt_BR")

# Dicionario de INGLES, usado so como VETO (ver o bloco sobre estrangeirismo no
# topo do modulo). SCOWL/Hunspell en_US, o mesmo que o LibreOffice distribui:
# 551 KB, Copyright 2000-2018 Kevin Atkinson, licenca permissiva com atribuicao
# ("permission to use, copy, modify, distribute and sell... provided that the
# above copyright notice appears in all copies") — a atribuicao esta em
# `app/data/hunspell/README_en_US.txt`, versionado junto de proposito.
#
# Versionado, e nao baixado em tempo de execucao, pela mesma razao do pt_BR: um
# download que falhasse em silencio faria o veto parar de existir sem ninguem
# perceber, e o efeito seria o RUIDO VOLTAR — que e visivel — e nao um falso
# "sem erros", que nao e. Mesmo assim o modulo LOGA quando ele nao carrega.
CAMINHO_DICIONARIO_EN = os.path.join(_BASE, "en_US")

# Versao declarada no README do proprio dicionario. Vai na justificativa do
# apontamento: sem versao, "o dicionario nao conhece" e uma afirmacao que nao
# se pode conferir depois.
VERSAO_VERO = "3.2"
VERSAO_EN = "2020.12.07"

# Minimo de ocorrencias no material para a palavra ser tratada como vocabulario
# do curso em vez de erro. Tres, e nao duas: um erro de digitacao copiado e
# colado aparece duas vezes com facilidade.
_MIN_OCORRENCIAS_VOCABULARIO = 3

# Palavra menor que isto nao e apontada: sigla e abreviacao dominam essa faixa
# e o dicionario nao as conhece.
_MIN_TAMANHO = 4

# Termos do dominio que o VERO nao conhece e que NAO sao erro. Lista curta e
# explicita: cada nome aqui e uma decisao, nao um efeito colateral.
_LISTA_BASE = frozenset({
    "scorm", "lms", "storyline", "articulate", "revvo", "moodle", "rise",
    "elearning", "onboarding", "compliance", "feedback", "quiz", "quizzes",
    "workshop", "webinar", "template", "templates", "layout", "layouts",
    "download", "upload", "link", "links", "site", "sites", "online",
    "offline", "player", "slide", "slides", "tag", "tags", "banner",
    "checklist", "dashboard", "briefing", "case", "cases", "insight",
    "insights", "mindset", "stakeholder", "stakeholders", "workflow",
    "know", "how", "coach", "coaching", "mentoring", "soft", "skills",
    "hard", "startup", "startups", "marketing", "branding", "design",
    "designer", "app", "apps", "software", "hardware", "backup", "login",
    "logout", "e-learning", "e-mail", "web", "internet", "intranet",
    # Estrangeirismos que aparecem soltos em frase portuguesa, medidos no
    # material real (revisao #43): "call center", "teste html".
    "call", "center", "html", "outlet", "call-center",
})

_dicionario = None
_trava = threading.Lock()
_indisponivel = False

_dicionario_en = None
_trava_en = threading.Lock()
_indisponivel_en = False


def _carregar():
    """
    Carrega o dicionario uma vez por processo (medido: 2,9 s, 312.368 palavras).

    Sob trava porque o worker chama isto de dentro do pool de threads da
    revisao de texto: duas cargas simultaneas gastariam 6 s e o dobro de
    memoria para chegar ao mesmo objeto.

    Devolve `None` quando o dicionario nao esta disponivel — e o chamador
    LOGA ISSO ALTO. Verificacao que degrada em silencio produz "nenhum erro
    encontrado" onde a verdade e "nao verifiquei", que e a familia de defeito
    que este projeto persegue desde julho.
    """
    global _dicionario, _indisponivel
    if _dicionario is not None or _indisponivel:
        return _dicionario

    with _trava:
        if _dicionario is not None or _indisponivel:
            return _dicionario
        try:
            from spylls.hunspell import Dictionary
            _dicionario = Dictionary.from_files(CAMINHO_DICIONARIO)
            logger.info(
                "Dicionario VERO %s carregado de %s.",
                VERSAO_VERO, CAMINHO_DICIONARIO,
            )
        except Exception:
            _indisponivel = True
            logger.exception(
                "DICIONARIO INDISPONIVEL (%s): a verificacao de vocabulario "
                "(ORT-2) NAO vai rodar nesta revisao. Isto nao e 'texto sem "
                "erro' — e verificacao que nao aconteceu.",
                CAMINHO_DICIONARIO,
            )
    return _dicionario


def _carregar_en():
    """
    Carrega o dicionario de INGLES, uma vez por processo (medido: 0,2 s).

    Separado de `_carregar` de proposito: os dois tem papeis opostos. O pt_BR
    e a FONTE da suspeita — sem ele o ORT-2 nao roda. O en_US e so um VETO;
    sem ele o ORT-2 roda igual e apenas volta a apontar estrangeirismo, que e
    ruido visivel, nao silencio.

    Por isso a falha dele **nao** desliga a camada — mas e logada como aviso,
    porque "o ruido voltou" precisa ter explicacao em algum lugar.
    """
    global _dicionario_en, _indisponivel_en
    if _dicionario_en is not None or _indisponivel_en:
        return _dicionario_en

    with _trava_en:
        if _dicionario_en is not None or _indisponivel_en:
            return _dicionario_en
        try:
            from spylls.hunspell import Dictionary
            _dicionario_en = Dictionary.from_files(CAMINHO_DICIONARIO_EN)
            logger.info(
                "Dicionario en_US %s carregado de %s (veto de estrangeirismo).",
                VERSAO_EN, CAMINHO_DICIONARIO_EN,
            )
        except Exception:
            _indisponivel_en = True
            logger.warning(
                "DICIONARIO DE INGLES INDISPONIVEL (%s): o veto de "
                "estrangeirismo NAO vai rodar. A revisao segue, mas palavra "
                "inglesa escrita corretamente voltara a aparecer como suspeita "
                "de vocabulario.",
                CAMINHO_DICIONARIO_EN, exc_info=True,
            )
    return _dicionario_en


def conhece_em_ingles(palavra: str) -> bool:
    """
    A palavra existe no dicionario de ingles?

    `False` tambem quando o dicionario de ingles nao carregou — e aqui isso e a
    resposta segura: sem veto, a palavra segue para os outros filtros e no pior
    caso vira uma suspeita a mais. O inverso (devolver `True` na duvida)
    silenciaria a camada inteira por causa de um arquivo ausente.
    """
    d = _carregar_en()
    if d is None:
        return False
    try:
        return bool(d.lookup(palavra) or d.lookup(palavra.lower()))
    except Exception:  # pragma: no cover - spylls levanta em entrada exotica
        return False


def disponivel() -> bool:
    """O dicionario pode ser usado? Util para a tela declarar a cobertura."""
    return _carregar() is not None


def conhece(palavra: str) -> bool:
    """
    A palavra existe no dicionario?

    `False` para palavra desconhecida E quando o dicionario nao carregou — mas
    quem decide o que fazer com isso e o chamador, que trata os dois casos de
    formas opostas (suspeita x nao verificado).
    """
    d = _carregar()
    if d is None:
        return False
    try:
        return bool(d.lookup(palavra))
    except Exception:  # pragma: no cover - spylls levanta em entrada exotica
        return False


# Palavra "de verdade": letras, possivelmente com hifen ou apostrofo interno.
# Numero, codigo e identificador ficam fora — nao sao portugues e o dicionario
# nao tem opiniao sobre eles.
_RE_PALAVRA = re.compile(r"[^\W\d_]+(?:['-][^\W\d_]+)*", re.UNICODE)


# Fragmento que e NOME DE ARQUIVO: sem espaco e com extensao de midia/documento
# no fim. Medido no material real (revisao #43): `3780_financas_video02_v2_
# compact.mp4` gerava DUAS suspeitas ("financas", "compact") — e nome de arquivo
# nao e portugues, nao e revisavel e ninguem vai corrigi-lo por causa de
# ortografia.
_RE_NOME_ARQUIVO = re.compile(
    r"^\S+\.(?:mp4|mp3|wav|png|jpe?g|gif|svg|webm|mov|avi|pdf|docx?|pptx?|"
    r"xlsx?|zip|html?|js|json|css|xml|bin|ttf|woff2?)$",
    re.IGNORECASE,
)

# Palavras funcionais do portugues. Frase em portugues quase sempre traz alguma
# — artigo, preposicao, conjuncao. Frase em ingles nao traz nenhuma.
#
# ESTE sinal, e nao a fracao de palavras desconhecidas, e o que decide se o
# fragmento esta em portugues. A primeira versao usava a fracao (acima de 40%
# desconhecidas = nao e portugues) e ela falhou do pior jeito possivel: a frase
# "O corrrentista deve apresentar a documentacao." tem DOIS erros em quatro
# palavras longas, bateu 50% e foi descartada INTEIRA. Ou seja, quanto mais
# erros o material tivesse, MENOS ele seria verificado — o inverso exato do que
# a verificacao existe para fazer, e um defeito que so aparece no material ruim,
# que e justamente o que precisa de revisao.
_FUNCIONAIS_PT = frozenset({
    "de", "da", "do", "das", "dos", "a", "o", "as", "os", "e", "ou", "que",
    "para", "com", "em", "no", "na", "nos", "nas", "por", "um", "uma", "uns",
    "umas", "se", "ao", "aos", "à", "às", "é", "são", "ser", "não", "mais",
    "como", "quando", "seu", "sua", "seus", "suas", "este", "esta", "esse",
    "essa", "isso", "pelo", "pela", "ja", "já", "mas", "voce", "você", "sao",
})

# Minimo de palavras longas para valer a pena decidir o idioma do fragmento.
# Abaixo disso nao ha amostra: "Bem-vindo!" nao tem funcional nenhuma e esta em
# portugues.
_MIN_PALAVRAS_PARA_IDIOMA = 4


def _parece_identificador(palavra: str) -> bool:
    """
    Palavra com maiuscula NO MEIO e identificador tecnico, nao portugues.

    `ScenesViewed`, `getUserName`, `HTMLElement`. Medido no material real: o
    Storyline escreve `%Project.ScenesViewed%/14` no texto do slide, e nenhuma
    convencao de escrita do portugues produz maiuscula no meio da palavra.
    """
    return any(c.isupper() for c in palavra[1:]) and not palavra.isupper()


def _fragmento_e_portugues(palavras: list[str]) -> bool:
    """
    Este fragmento esta em portugues?

    Decidido por PALAVRA FUNCIONAL, nao por quantas palavras o dicionario
    desconhece — ver a nota em `_FUNCIONAIS_PT` para o defeito que a segunda
    abordagem produzia (frase com dois erros era descartada inteira, e o
    material pior ficava menos verificado).

    Conservador em dois pontos: fragmento curto responde True (nao ha amostra, e
    "Bem-vindo!" nao tem funcional nenhuma), e a duvida sempre resolve por
    "e portugues, verifique" — deixar de verificar e mais caro que uma suspeita
    a mais, porque a suspeita aparece e a nao-verificacao nao.
    """
    if len([p for p in palavras if len(p) >= _MIN_TAMANHO]) < _MIN_PALAVRAS_PARA_IDIOMA:
        return True
    return any(p.lower() in _FUNCIONAIS_PT for p in palavras)


def _e_nome_proprio(palavra: str, texto: str) -> bool:
    """
    Parece nome proprio? Maiuscula fora do inicio de frase e o sinal.

    Conservador de proposito: em duvida, NAO aponta. O custo de deixar passar um
    erro e um erro que segue no material; o custo de acusar o nome do cliente e
    o revisor perder a confianca na ferramenta inteira.
    """
    if not palavra[:1].isupper():
        return False
    # Comeco de frase nao conta como sinal: ali toda palavra e maiuscula.
    for m in re.finditer(re.escape(palavra), texto):
        antes = texto[:m.start()].rstrip()
        if antes and antes[-1] not in ".!?:;":
            return True
    return False


def _apontamento(arquivo: str, palavra: str) -> dict:
    """
    Monta a SUSPEITA no formato que a IA produz.

    `objetivo=False` e o centro do desenho: o dicionario nao sabe qual seria a
    palavra certa (e `suggest()` esta fora, por custo e por risco), entao nao
    ha o que aplicar. Severidade Baixa porque a taxa de acerto de "palavra
    desconhecida = erro" e naturalmente menor que a do ORT-1 — e severidade
    alta em achado incerto e como se ensina a ignorar a lista.
    """
    return {
        "arquivo": arquivo,
        "trecho_original": palavra,
        "sugestao": "",
        "justificativa": (
            f"[Vocabulario] '{palavra}' nao consta no dicionario pt_BR "
            f"(VERO {VERSAO_VERO}, o mesmo do LibreOffice, derivado do VOLP). "
            "Pode ser erro de grafia, mas tambem nome proprio, termo tecnico "
            "ou estrangeirismo legitimo — por isso NAO ha correcao automatica "
            "aqui. Se a palavra e correta e do vocabulario do cliente, "
            "cadastre-a como regra do cliente para nao voltar a aparecer."
        ),
        "categoria": "Ortografia",
        "severidade": "Baixa",
        "objetivo": False,
        "regra_origem": "",
        "escopo": "Texto",
    }


def verificar_fragmentos(
    fragmentos: list[dict],
    termos_do_cliente: set[str] | None = None,
    ja_apontadas: set[str] | None = None,
) -> list[dict]:
    """
    Aponta palavras que nao constam no dicionario (ORT-2).

    Uma linha por palavra distinta, e nao por ocorrencia: a mesma palavra
    desconhecida repetida 40 vezes num curso e UMA decisao do revisor ("e nome
    proprio" ou "e erro"), nao quarenta. Isto e o oposto do ORT-1, em que cada
    ocorrencia precisa de linha propria porque cada uma sera reescrita.

    `termos_do_cliente` sao os termos cadastrados nas regras daquele cliente:
    vocabulario que a Revvo ja declarou valido para ele.

    `ja_apontadas` sao as palavras que a IA e o ORT-1 **ja apontaram**, e por
    isso esta funcao roda POR ULTIMO no pipeline. Sem esse filtro, "idéia"
    aparecia duas vezes na tela: uma vez do ORT-1, com a correcao pronta, e
    outra daqui, como "palavra desconhecida" e sem correcao. A segunda linha
    nao acrescenta informacao e piora a decisao — o revisor tem de descobrir
    que as duas falam do mesmo lugar, e a que ele encontrar primeiro pode ser a
    que nao resolve nada.
    """
    achados: list[dict] = []
    if not fragmentos:
        return achados
    if _carregar() is None:
        # Ja logado como erro em `_carregar`. Devolver vazio aqui e correto; o
        # que nao pode e a TELA ler vazio como "vocabulario conferido".
        return achados

    # As formas que o ORT-1 PROTEGE entram na lista branca, e isto nao e
    # zelo: medido em 2026-08-05, o VERO **nao conhece `fôrma`** (sugere
    # "forma", "formá", "firma"). Sem esta linha, o ORT-2 acusaria como
    # "palavra desconhecida" justamente a palavra que o ORT-1 se esforca para
    # NAO corrigir — as duas camadas se contradizendo na mesma tela, sobre a
    # mesma palavra, cada uma com metade da razao.
    permitidas = set(_LISTA_BASE) | {
        p.lower() for p in svc_ortografia.EXCECOES_PROTEGIDAS
    }
    for t in (termos_do_cliente or set()):
        permitidas.update(p.lower() for p in _RE_PALAVRA.findall(t))
    # O que ja foi apontado sai da varredura pelo mesmo caminho da lista
    # branca: para esta camada, "alguem ja tratou" e "nao me diz respeito".
    for t in (ja_apontadas or set()):
        permitidas.update(p.lower() for p in _RE_PALAVRA.findall(t))

    # 1a passada: contar. A frequencia no material e um dos filtros, e ela so
    # existe depois de ver o material inteiro.
    contagem: Counter[str] = Counter()
    for frag in fragmentos:
        for p in _RE_PALAVRA.findall(frag.get("texto") or ""):
            contagem[p.lower()] += 1

    # 2a passada: julgar, uma vez por palavra distinta.
    vistas: set[str] = set()
    # Quantas suspeitas o veto de ingles engoliu. Contado para ir ao log: veto
    # que nao diz quanto vetou e indistinguivel de material sem estrangeirismo,
    # e a diferenca entre os dois e o que permite calibrar a regra depois.
    ingles = 0
    for frag in fragmentos:
        texto = (frag.get("texto") or "").strip()
        arquivo = frag.get("arquivo") or ""

        # Fragmento que e nome de arquivo nao e texto revisavel. Descartado
        # inteiro: julgar palavra a palavra ali produz suspeita sobre um nome
        # que ninguem vai trocar por causa de ortografia.
        if _RE_NOME_ARQUIVO.match(texto):
            continue

        palavras = _RE_PALAVRA.findall(texto)
        # Fragmento que nao esta em portugues nao se revisa como portugues.
        if not _fragmento_e_portugues(palavras):
            continue

        for palavra in palavras:
            chave = palavra.lower()
            if chave in vistas:
                continue
            if len(palavra) < _MIN_TAMANHO:
                continue
            if chave in permitidas:
                continue
            if _parece_identificador(palavra):
                continue
            if contagem[chave] >= _MIN_OCORRENCIAS_VOCABULARIO:
                continue
            if _e_nome_proprio(palavra, texto):
                continue
            if conhece(palavra) or conhece(chave):
                continue
            # Estrangeirismo escrito CERTO nao e erro de ortografia (regra do
            # responsavel, 2026-08-06). Fica por ultimo entre os filtros: e o
            # mais caro dos baratos, e so faz sentido perguntar "sera ingles?"
            # depois de o portugues ter dito que nao conhece.
            if conhece_em_ingles(palavra):
                ingles += 1
                continue
            vistas.add(chave)
            achados.append(_apontamento(arquivo, palavra))

    if achados or ingles:
        logger.info(
            "Vocabulario (ORT-2, VERO %s): %d palavra(s) distinta(s) fora do "
            "dicionario, em %d fragmento(s). %d nao foi(ram) apontada(s) por "
            "existir(em) em ingles (en_US %s).",
            VERSAO_VERO, len(achados), len(fragmentos), ingles, VERSAO_EN,
        )
    return achados


def _nota_palavra_original(palavra: str, fonte: str) -> str:
    """A explicacao da metade 1: o dicionario aceita o que a IA quer trocar."""
    return (
        f"[Conferido no dicionario] '{palavra}' {fonte}, entao esta correcao "
        "deixou de ser aplicada automaticamente e aguarda sua decisao. A IA "
        "pode estar certa por contexto (homonimo, concordancia), mas o sistema "
        "nao escreve no arquivo do cliente sem uma segunda fonte."
    )


def _conferir_sugestao(apontamento: dict, trecho: str) -> str | None:
    """
    Metade 2: devolve a explicacao quando a SUGESTAO nao e palavra conhecida.

    `None` significa "nada a dizer" — e o caminho da grande maioria, inclusive
    de toda correcao que o ORT-1 produz (as formas modernas dele constam no
    dicionario, e a validacao cruzada da secao 6 do teste exige isso).

    Tres portoes antes de rebaixar, cada um por um motivo diferente:

    1. **sugestao de mais de uma palavra** — o dicionario nao opina sobre
       frase, do mesmo jeito que a metade 1 exige trecho de palavra unica;
    2. **so a caixa muda** — medido: 7 de 7 casos reais do historico
       (`DTAS` -> `DTAs`, `santander` -> `Santander`). Sao correcoes objetivas
       cujo resultado o dicionario naturalmente nao lista;
    3. **sugestao conhecida** em pt_BR ou en_US — a correcao chega a uma
       palavra que existe, e nao ha o que contestar.
    """
    sugestao = (apontamento.get("sugestao") or "").strip()
    if not sugestao or _RE_PALAVRA.fullmatch(sugestao) is None:
        return None
    if sugestao.lower() == trecho.lower():
        return None
    if conhece(sugestao) or conhece_em_ingles(sugestao):
        return None
    return (
        f"[Conferido no dicionario] a palavra sugerida '{sugestao}' NAO consta "
        f"no dicionario pt_BR (VERO {VERSAO_VERO}) nem no de ingles "
        f"(en_US {VERSAO_EN}), e '{trecho}' tambem nao — trocar uma forma "
        "desconhecida por outra e julgamento, nao ortografia. A correcao "
        "deixou de ser aplicada automaticamente e aguarda sua decisao."
    )


def revisar_apontamentos_da_ia(apontamentos: list[dict]) -> int:
    """
    Retira a auto-aplicacao de correcao ortografica que o dicionario CONTESTA.

    Esta e a parte do ORT-2 que ataca o problema de origem, e ela tem DUAS
    metades — a segunda nasceu em 2026-09-08, de um defeito que so a
    conferencia a mao pegou.

    **Metade 1: a palavra ORIGINAL existe.** Quando a IA propoe trocar uma
    palavra que o VERO **aceita**, ha duas possibilidades: a IA esta certa por
    contexto (homonimo, concordancia) ou esta errada. O sistema nao tem como
    saber qual — e enquanto nao sabe, **nao escreve no arquivo do cliente**. O
    apontamento continua no relatorio, para decisao humana.

    **Metade 2: a SUGESTAO nao existe em lingua nenhuma.** Ate 2026-09-08,
    original desconhecido nas duas linguas era lido como "a IA tem razao" e o
    ajuste ia para o arquivo. Na revisao paga de 06/09, com material real de
    cliente, foi assim que `tecnes` -> `tecniques` foi **GRAVADO no arquivo**
    com `objetivo=true`: giria trocada por giria, e qual e a certa e
    julgamento, nao ortografia. Se o dicionario nao conhece o DESTINO da
    correcao, o sistema nao sabe se ela chega a uma palavra de verdade.

    A metade 2 isenta um caso, e a isencao foi MEDIDA: mudanca so de CAIXA
    (`DTAS` -> `DTAs`, `santander` -> `Santander`). Sem essa isencao a regra
    teria rebaixado **7 de 7** correcoes objetivas reais do historico, todas
    legitimas — o dicionario nao lista variacao de caixa e nao tem o que dizer
    sobre ela. Com a isencao, rebaixa **0 de 152**: nao ha material em disco
    que a exercite, e o caso que a justifica e o de 06/09, reproduzido na §4c
    do `testar_dicionario`.

    Uma isencao para diferenca de ACENTO foi desenhada e cortada: todo acerto
    de acentuacao que chega a uma palavra de verdade ja e isento por a sugestao
    ser conhecida (o VERO lista `Fabiola` acentuada, inclusive), e o que
    sobraria seria a IA inventando um acentuado inexistente — onde rebaixar e a
    decisao certa.

    So mexe em `categoria == 'Ortografia'`: gramatica e pontuacao nao sao
    perguntas de vocabulario, e o dicionario nao tem o que dizer sobre elas.

    Altera a lista NO LUGAR e devolve quantos apontamentos perderam a
    auto-aplicacao.
    """
    if _carregar() is None:
        return 0

    rebaixados = 0
    for ap in apontamentos:
        if ap.get("categoria") != "Ortografia" or not ap.get("objetivo"):
            continue
        # So a palavra unica interessa: numa frase inteira, "o dicionario
        # aceita" nao quer dizer nada sobre a correcao proposta.
        trecho = (ap.get("trecho_original") or "").strip()
        if not trecho or _RE_PALAVRA.fullmatch(trecho) is None:
            continue

        if conhece(trecho):
            nota = _nota_palavra_original(
                trecho, f"EXISTE no dicionario pt_BR (VERO {VERSAO_VERO})")
        elif conhece_em_ingles(trecho):
            # O outro lado da regra de 2026-08-06: nao basta o sistema parar de
            # APONTAR estrangeirismo — ele tambem nao pode deixar a IA REESCREVER
            # um em silencio. Sem esta linha, "selling" -> "vendas" continuaria
            # sendo gravado direto no pacote do cliente, que e o efeito que a
            # regra existe para impedir.
            nota = _nota_palavra_original(
                trecho,
                f"e palavra valida em INGLES (en_US {VERSAO_EN}), ou seja, "
                "estrangeirismo escrito corretamente")
        else:
            # A palavra original nao existe em lingua nenhuma. Ate 06/09 isto
            # bastava para gravar a correcao no arquivo do cliente; agora o
            # DESTINO tambem e conferido (metade 2 da docstring).
            nota = _conferir_sugestao(ap, trecho)
            if nota is None:
                continue

        ap["objetivo"] = False
        ap["justificativa"] = (
            (ap.get("justificativa") or "").rstrip() + " " + nota
        )
        rebaixados += 1

    if rebaixados:
        logger.info(
            "ORT-2: %d correcao(oes) ortografica(s) da IA perderam a "
            "auto-aplicacao — o dicionario aceita a palavra original, ou nao "
            "reconhece a palavra sugerida.",
            rebaixados,
        )
    return rebaixados
