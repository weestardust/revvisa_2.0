"""
app/services/politica_aplicacao.py
==================================

Quem decide o que pode ser ESCRITO no arquivo do cliente. A decisao e nossa, e
nao da IA.

O furo que originou este modulo (medido em 2026-08-14)
------------------------------------------------------
Ate aqui a barreira de aplicacao olhava o campo `objetivo` que a **propria IA**
devolve, mais escopo visual, JavaScript e ausencia de ancora. `CATEGORIAS_OBJETIVAS`
existia em `models.py` desde a v1.1 e **nunca era consultada na decisao de
aplicar** — servia so para escolher a aba da tela.

Consequencia medida no banco de producao, com 2.230 apontamentos:

    1.332 apontamentos de categoria EDITORIAL (Clareza, Tom, Fluidez,
             Coerencia, Repeticao, Sintaxe, Qualidade Instrucional)
       65  deles vieram com `objetivo=true` marcado pela IA
       52  passavam TODAS as barreiras e seriam gravados no pacote

Entre eles, uma frase inteira traduzida do ingles e trocas de genero de sigla
(`o PDD` -> `a PDD`). Nenhuma dessas e "correcao inequivoca e deterministica" —
sao decisoes de redacao, e o revisor precisa ver cada uma.

A regra que fica: **um campo preenchido pelo modelo nao pode ser a unica
autorizacao para escrever no arquivo de outra pessoa.** O `objetivo` continua
valendo como sinal; deixou de valer como permissao.

Os tres niveis, e por que nao dois
----------------------------------
`auto_aplicavel` respondia sim/nao. Isso e pouco: a diferenca entre "pode ir
junto com 300 outros num clique" e "pode ir, mas alguem tem de olhar este aqui"
e exatamente onde o risco mora. O MED-2 mostrou o tamanho do problema: a revisao
#33 tem 210 apontamentos aceitos e 4 registros de auditoria de triagem — ou
seja, 210 decisoes sairam de ~4 cliques em acao em massa.

    APENAS_SUGESTAO  nunca e escrito, mesmo aprovado, mesmo com objetivo=true
    INDIVIDUAL       so vai ao pacote com aprovacao daquele item, um a um
    EM_MASSA         pode ser aprovado em lote e aplicado

Por que a origem entra na matriz
--------------------------------
Uma correcao ortografica produzida pelo ORT-1 (lista fechada do Acordo, resposta
unica, auditavel) nao e a mesma coisa que uma correcao ortografica sugerida pela
IA, ainda que as duas cheguem como `categoria=Ortografia, objetivo=true`. A
origem e o que distingue regra de palpite.

Quando a origem nao pode ser determinada, o resultado e o MAIS restritivo — a
deteccao errada leva a pedir mais aprovacao humana, nunca a liberar escrita.
"""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Optional

from app.db.models import (
    CATEGORIAS_OBJETIVAS,
    CategoriaApontamento,
    EscopoApontamento,
)

if TYPE_CHECKING:  # pragma: no cover
    from app.db.models import Apontamento

# --- Niveis ---------------------------------------------------------------
APENAS_SUGESTAO = "apenas_sugestao"
INDIVIDUAL = "individual"
EM_MASSA = "em_massa"

# --- Origens --------------------------------------------------------------
# A origem e detectada pelos marcadores que as camadas JA escrevem na
# justificativa. Coluna propria seria mais robusta e esta registrada como
# pendencia; enquanto nao existe, a deteccao erra para o lado seguro.
ORIGEM_IA = "ia"
ORIGEM_ORT1 = "ort1"              # regra deterministica do Acordo Ortografico
ORIGEM_VOCABULARIO = "ort2"       # dicionario VERO, sempre sem sugestao
ORIGEM_INTEGRIDADE = "integridade"
ORIGEM_MARCA = "marca"
ORIGEM_EDICAO_HUMANA = "edicao_humana"

# Categorias que NUNCA sao escritas automaticamente, qualquer que seja o valor
# de `objetivo`. Sao decisoes de redacao: existe mais de uma reescrita
# defensavel, e escolher uma delas e trabalho de quem assina o texto.
CATEGORIAS_EDITORIAIS = frozenset(
    c for c in CategoriaApontamento if c not in CATEGORIAS_OBJETIVAS
)

# Portadores em que escrever quebra o curso, independentemente do texto.
PORTADORES_BLOQUEADOS = frozenset({"js", "js:codigo", "js:chave"})

# Portadores conhecidos e seguros para escrita, quando o resto autorizar.
PORTADORES_CONHECIDOS = frozenset({
    "html", "slide", "traducao", "js:config", "srt", "legenda",
    "img[alt]", "button[aria-label]", "a[title]",
})


@dataclasses.dataclass(frozen=True)
class Decisao:
    """
    O que pode ser feito com este apontamento, e por que.

    `motivo` e escrito para o REVISOR ler na tela, nao para log: ele aprovou 40
    ajustes, recebeu 37 e precisa saber o que fazer com os 3 restantes.
    """

    nivel: str
    motivo: Optional[str] = None
    origem: str = ORIGEM_IA
    validacoes_posteriores: tuple[str, ...] = ()

    @property
    def pode_ser_aplicado(self) -> bool:
        """Pode ir ao pacote — depois da aprovacao exigida pelo nivel."""
        return self.nivel in (INDIVIDUAL, EM_MASSA)

    @property
    def permite_massa(self) -> bool:
        return self.nivel == EM_MASSA

    @property
    def exige_aprovacao_individual(self) -> bool:
        return self.nivel == INDIVIDUAL


def detectar_origem(apontamento: "Apontamento") -> str:
    """
    De qual camada veio este apontamento.

    Pelos marcadores que cada camada ja escreve. Nao levanta e nao adivinha: o
    que nao for reconhecido volta como `ORIGEM_IA`, que e o tratamento mais
    restritivo entre as origens automaticas.
    """
    if getattr(apontamento, "data_edicao", None) is not None:
        return ORIGEM_EDICAO_HUMANA

    justificativa = (getattr(apontamento, "justificativa", "") or "")
    if justificativa.startswith("[Vocabulario]"):
        return ORIGEM_VOCABULARIO
    if justificativa.startswith("[Integridade]"):
        return ORIGEM_INTEGRIDADE
    if justificativa.startswith("[Marca]") or justificativa.startswith("[Paleta]"):
        return ORIGEM_MARCA
    # O ORT-1 cita a regra do Acordo na justificativa — e a citacao E o
    # criterio: uma correcao deterministica que nao explica qual regra aplicou
    # nao deveria ser tratada como deterministica.
    if "o Acordo" in justificativa and apontamento.categoria == CategoriaApontamento.ORTOGRAFIA:
        return ORIGEM_ORT1
    return ORIGEM_IA


def _rebaixar_se_divergente(apontamento: "Apontamento", decisao: Decisao) -> Decisao:
    """
    Achado visto por UMA passada nao entra em aprovacao em massa (P0.6).

    A revisao de texto e dupla desde 2026-08-28, e a uniao das passadas devolve
    uma lista so. Sem esta regra, um achado que a segunda passada NAO confirmou
    chegaria a triagem com o mesmo peso de um confirmado pelas duas — e, sendo
    ORT-1 ou regra do cliente, iria para o arquivo do cliente a partir de um
    clique em lote.

    Nao e uma recusa: continua aplicavel item a item. E a diferenca entre
    "duas leituras independentes concordaram" e "uma leitura viu, a outra nao"
    — e essa diferenca nao pode ser gratuita.

    `None` em `passadas_que_acharam` NAO rebaixa: significa "revisao de uma
    passada so, ou anterior a revisao dupla", e ali a pergunta nao se aplica.
    Tratar ausencia como divergencia rebaixaria toda revisao antiga do banco.
    """
    n = getattr(apontamento, "passadas_que_acharam", None)
    if n is None or n > 1:
        return decisao
    return Decisao(
        INDIVIDUAL,
        origem=decisao.origem,
        motivo=(
            "apenas uma das passadas da revisao dupla encontrou este ajuste; "
            "a outra nao o confirmou. Confira o trecho e aceite item a item."
        ),
        validacoes_posteriores=decisao.validacoes_posteriores,
    )


def avaliar(apontamento: "Apontamento") -> Decisao:
    """
    A matriz, em ordem de precedencia. As barreiras absolutas vem primeiro.

    Ordem importa: um apontamento visual sem ancora e recusado como visual, e
    essa e a explicacao util para quem le — a ancora seria uma segunda razao
    para o mesmo nao.
    """
    origem = detectar_origem(apontamento)

    # ---- 1. Barreiras absolutas: nada aqui chega ao arquivo ---------------
    if apontamento.escopo == EscopoApontamento.VISUAL:
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "apontamento visual — corrigir exige alterar CSS, que e codigo"))

    portador = (getattr(apontamento, "tipo_elemento", "") or "").lower()
    if portador in PORTADORES_BLOQUEADOS:
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "texto em codigo JavaScript ou em chave de objeto — reescrever "
            "quebraria a logica do curso"))

    if not getattr(apontamento, "ancora", None):
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "sem ancora: o mesmo trecho aparece mais de uma vez no arquivo e "
            "nao ha como saber qual ocorrencia corrigir"))

    if origem == ORIGEM_INTEGRIDADE:
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "integridade do pacote — o conserto e no arquivo que falta ou no "
            "link, nao no texto"))
    if origem == ORIGEM_MARCA:
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "cor fora da paleta — corrigir exige alterar CSS"))
    if origem == ORIGEM_VOCABULARIO:
        # O ORT-2 aponta palavra desconhecida e NAO propoe substituto
        # (`suggest()` esta fora do sistema por decisao: devolve "Revivo" para
        # "Revvo"). Sem sugestao nao ha o que escrever.
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "palavra fora do dicionario — o sistema aponta, mas nao propoe "
            "substituto: quem decide a grafia e uma pessoa"))

    if not (getattr(apontamento, "sugestao", "") or "").strip():
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "sem texto de substituicao — nao ha o que gravar no lugar"))

    # ---- 2. Texto escrito por uma PESSOA ----------------------------------
    # O motivo de bloquear ajuste subjetivo e nao confiar na redacao da IA, e
    # ele desaparece quando o revisor reescreveu com as proprias maos (RF-035b).
    # As barreiras de LUGAR acima continuam valendo: ele decide o que escrever,
    # nao onde da para escrever com seguranca.
    if origem == ORIGEM_EDICAO_HUMANA:
        return Decisao(INDIVIDUAL, origem=origem, motivo=None,
                       validacoes_posteriores=("ancora_confere", "pacote_valido"))

    # ---- 3. Categoria editorial: nunca automatica -------------------------
    # Vale MESMO com objetivo=true. Este e o furo que o modulo veio fechar: 52
    # reescritas editoriais no banco passavam por marcarem `objetivo` sozinhas.
    if apontamento.categoria in CATEGORIAS_EDITORIAIS:
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            f"ajuste editorial ({apontamento.categoria.value}) — existe mais de "
            f"uma reescrita defensavel, e escolher e trabalho de quem assina o "
            f"texto. Edite a sugestao para aplica-la mesmo assim"))

    # ---- 4. Objetivo continua sendo necessario ----------------------------
    if not apontamento.objetivo:
        return Decisao(APENAS_SUGESTAO, origem=origem, motivo=(
            "a propria IA marcou como sugestao subjetiva — precisa de decisao "
            "humana sobre a redacao. Edite a sugestao para aplica-la mesmo assim"))

    # ---- 5. Portador desconhecido: conservador ----------------------------
    if portador and portador not in PORTADORES_CONHECIDOS:
        return Decisao(INDIVIDUAL, origem=origem, motivo=(
            f"portador nao catalogado ({portador}) — pode ir ao pacote, mas "
            f"com aprovacao item a item"),
            validacoes_posteriores=("ancora_confere", "pacote_valido"))

    # ---- 6. Regra deterministica e substituicao do cliente ----------------
    # Sao os dois casos em que existe UMA resposta certa e ela nao veio de
    # julgamento: a lista fechada do Acordo (ORT-1) e o termo que o cliente
    # mandou trocar por outro, cadastrado com substituto explicito.
    if origem == ORIGEM_ORT1:
        return _rebaixar_se_divergente(
            apontamento,
            Decisao(EM_MASSA, origem=origem,
                    validacoes_posteriores=("ancora_confere", "dicionario_aceita",
                                            "pacote_valido")),
        )
    if apontamento.categoria == CategoriaApontamento.REGRA_CLIENTE and \
            (getattr(apontamento, "regra_origem", "") or "").strip():
        return _rebaixar_se_divergente(
            apontamento,
            Decisao(EM_MASSA, origem=origem,
                    validacoes_posteriores=("ancora_confere", "pacote_valido")),
        )

    # ---- 7. Gramatica, ortografia, pontuacao e terminologia da IA ---------
    # Objetivas por categoria, mas produzidas por julgamento de um modelo. Vao
    # ao pacote — uma a uma. E a diferenca entre "a IA acertou 27 de 27 nesta
    # revisao" e "a IA acerta sempre": a primeira e medicao, a segunda e fe.
    return Decisao(INDIVIDUAL, origem=origem,
                   validacoes_posteriores=("ancora_confere", "pacote_valido"))


def resumir_matriz() -> list[dict]:
    """
    A matriz em forma de dados, para a tela e para a documentacao.

    Existe para que a politica possa ser LIDA sem ler codigo — foi pedido
    explicito, e tambem evita que a tela reimplemente a regra por conta e as
    duas divirjam em silencio.
    """
    return [
        {"origem": ORIGEM_ORT1, "categoria": "Ortografia (regra do Acordo)",
         "nivel": EM_MASSA, "nota": "lista fechada, resposta unica, auditavel"},
        {"origem": ORIGEM_IA, "categoria": "Regra do Cliente com substituto",
         "nivel": EM_MASSA, "nota": "o cliente definiu o termo e a troca"},
        {"origem": ORIGEM_IA, "categoria": "Ortografia / Gramatica / Pontuacao / "
         "Terminologia", "nivel": INDIVIDUAL,
         "nota": "objetiva por categoria, mas produzida por julgamento do modelo"},
        {"origem": ORIGEM_EDICAO_HUMANA, "categoria": "qualquer",
         "nivel": INDIVIDUAL, "nota": "quem escreveu foi uma pessoa; exige ancora"},
        {"origem": "qualquer", "categoria": "Clareza / Tom / Fluidez / Coerencia / "
         "Repeticao / Sintaxe / Qualidade Instrucional", "nivel": APENAS_SUGESTAO,
         "nota": "editorial: NUNCA automatica, mesmo com objetivo=true"},
        {"origem": ORIGEM_VOCABULARIO, "categoria": "Ortografia (dicionario)",
         "nivel": APENAS_SUGESTAO, "nota": "aponta sem propor substituto"},
        {"origem": ORIGEM_INTEGRIDADE, "categoria": "qualquer",
         "nivel": APENAS_SUGESTAO, "nota": "conserto e no arquivo, nao no texto"},
        {"origem": ORIGEM_MARCA, "categoria": "qualquer",
         "nivel": APENAS_SUGESTAO, "nota": "cor exige CSS"},
        {"origem": "qualquer", "categoria": "escopo Visual", "nivel": APENAS_SUGESTAO,
         "nota": "layout e codigo"},
        {"origem": "qualquer", "categoria": "JavaScript (js, js:codigo, js:chave)",
         "nivel": APENAS_SUGESTAO, "nota": "reescrever quebra a logica do curso"},
        {"origem": "qualquer", "categoria": "sem ancora", "nivel": APENAS_SUGESTAO,
         "nota": "nao se sabe qual ocorrencia corrigir"},
        {"origem": "qualquer", "categoria": "sem sugestao", "nivel": APENAS_SUGESTAO,
         "nota": "nao ha o que gravar no lugar"},
    ]
