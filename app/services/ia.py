"""
Camada de provedor de IA para revisao de TEXTO (P7.1 / RF-052).

O que este modulo faz:
    isola a UNICA parte do sistema que fala com um fornecedor de IA. Antes do
    P7.1, `app/worker/tasks.py` criava `anthropic.Anthropic()` e montava a
    requisicao no meio da orquestracao de lotes; trocar de provedor exigia
    editar o worker. Aqui a decisao "quem atende a revisao de texto" passa a
    ser configuracao (`IA_TEXTO_PROVEDOR` / `IA_TEXTO_MODELO`).

O que este modulo NAO faz (de proposito):
    - Nao monta o system prompt. Ele continua em `tasks._montar_system_prompt`,
      porque depende de regras/criterios do banco (P1.5) e esta travado por
      teste de igualdade byte a byte na CI. Qualquer alteracao ali invalida a
      comparabilidade de todo o historico de medicao (v1.6 §6).
    - Nao decide tamanho de lote, teto de lotes nem paralelismo — isso e
      orquestracao e fica no worker.
    - Nao muda comportamento nenhum do provedor Anthropic. A requisicao
      montada em `ProvedorAnthropic` e a mesma de antes do P7.1, campo por
      campo, incluindo `cache_control`, `output_config` e os guardas de
      `stop_reason`. `scripts/testar_ia.py` trava isso.

Restricoes registradas com o RF-052 (v1.7 §3.3):
    - a configuracao e POR AMBIENTE, nao por cliente;
    - cada provedor novo e um CONTRATO novo (retencao, treinamento,
      jurisdicao) — decisao de negocio, nao de codigo.

Estado do provedor Gemini:
    implementado e coberto por dublê, mas **nunca exercitado contra a API
    real** — por decisao do responsavel do projeto, chamada paga so acontece
    quando ele mesmo dispara (ver `CLAUDE.md`). Trate a primeira execucao
    real como validacao pendente, nao como caminho comprovado.
"""

from __future__ import annotations

import json
import logging
import os
import base64
import dataclasses
import threading
import time
from typing import Any

import anthropic
import httpx

from app.core.erros import ErroProcessamento
from app.db.models import CategoriaApontamento, SeveridadeApontamento
from app.services.custos import Uso

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuracao
# ---------------------------------------------------------------------------
# Provedor e modelo da revisao de TEXTO. Nomes com o prefixo do tipo de
# revisao desde o inicio (v1.7 §3.2): `IA_VISUAL_*` e `IA_TRANSCRICAO_*` sao
# os passos 2 e 3, e nao existem enquanto P3 e P5.3 fase 2 nao existirem —
# campo de configuracao que nao faz nada e campo que alguem preenche achando
# que fez.
PROVEDOR_PADRAO = "anthropic"

MODELOS_PADRAO: dict[str, str] = {
    # `claude-opus-5` era o default historico de ANTHROPIC_MODEL; mantido para
    # que quem nao configurar nada continue exatamente onde estava.
    "anthropic": "claude-opus-5",
    # Escolhido em 2026-07-29 apos listar `/v1beta/models` com a chave real:
    # `gemini-2.5-flash` responde 404 "no longer available to new users" para
    # projetos criados agora, e os `-preview` mudam sem aviso (o que
    # inviabilizaria medicao comparavel).
    "gemini": "gemini-3.5-flash",
    # Escolhido em 2026-08-06 na pagina oficial de modelos. `gpt-5.6-terra` e a
    # opcao INTERMEDIARIA (US$ 2/12 por milhao), e nao a topo de linha
    # (`gpt-5.6-sol`, US$ 5/30): o papel inicial da OpenAI aqui e segunda
    # opiniao mensuravel, e comparar contra Claude Sonnet 5 (US$ 2/10) e Gemini
    # 3.5 Flash (US$ 1,50/9) exige faixa de preco parecida — senao a comparacao
    # mede orcamento, nao qualidade. O alias `gpt-5.6` tambem funciona; o nome
    # completo esta aqui porque alias muda de destino sem aviso, e isso
    # invalidaria a comparabilidade que o P2.7 depende.
    "openai": "gpt-5.6-terra",
}

# Prefixo publicado do nome de modelo, por provedor. Serve para UMA coisa so:
# recusar o cruzamento provedor x modelo.
#
# Por que existe (achado de 2026-08-06, em uso real): o responsavel trocou
# `IA_TEXTO_PROVEDOR=gemini` por `anthropic` e o `IA_TEXTO_MODELO` ficou como
# estava. O sistema mandou `model: "gemini-3.5-flash"` para a API da Anthropic,
# que respondeu 404 em TODOS os 5 lotes — a revisao #47 morreu com 0 token e a
# tela disse apenas "a IA recusou ou nao respondeu". Trocar de provedor sao
# duas linhas, e esquecer a segunda nao acusava nada antes da primeira chamada.
#
# A regra e deliberadamente ASSIMETRICA: recusa apenas o modelo cujo prefixo
# pertence, comprovadamente, a OUTRO provedor conhecido. Nome que nao casa com
# prefixo nenhum PASSA — uma lista de modelos validos envelheceria e recusaria
# modelo novo e legitimo, que e o defeito oposto e pior (bloquear trabalho que
# funciona). Aqui so se afirma o que se sabe: `claude-*` nao e do Google.
_PREFIXOS_DE_MODELO: dict[str, tuple[str, ...]] = {
    "anthropic": ("claude",),
    "gemini": ("gemini",),
    # `gpt-` cobre a familia atual; `o` sozinho NAO entra, porque prefixo de uma
    # letra casaria com qualquer nome de modelo futuro de outro fornecedor — e a
    # regra aqui so afirma o que se sabe.
    "openai": ("gpt-",),
}


def provedor_dono_do_modelo(modelo: str) -> str | None:
    """
    Provedor a que o nome do modelo pertence, ou None se nao se sabe.

    None significa "nao reconheco este nome", NAO "modelo invalido".
    """
    baixo = modelo.strip().lower()
    for nome, prefixos in _PREFIXOS_DE_MODELO.items():
        if baixo.startswith(prefixos):
            return nome
    return None

# Teto de saida por chamada. Mesmo valor de antes do P7.1.
MAX_TOKENS_IA: int = 64000

# Controles de raciocinio (custo x qualidade). Sao especificos da Anthropic:
# `effort`/`thinking` nao tem equivalente 1:1 no Gemini, e mapear no chute
# produziria comparacao invalida entre provedores. Ver `ProvedorGemini`.
_IA_EFFORT: str = os.getenv("IA_EFFORT", "").strip().lower()
_IA_THINKING: str = os.getenv("IA_THINKING", "").strip().lower()

# Instrucao do turno de usuario. Igual para todo provedor: e o contrato da
# tarefa, nao detalhe de fornecedor.
INSTRUCAO_USUARIO: str = (
    "Analise os fragmentos a seguir e devolva os apontamentos "
    "no formato especificado.\n\n"
)

# --- Analise visual de telas (Fase 2) --------------------------------------
# Provedor e modelo da revisao VISUAL. Nomes ja reservados desde a v1.7 §3.2;
# so agora passam a fazer alguma coisa. Cai para o provedor de TEXTO quando
# nao configurado, para nao exigir configuracao nova de quem so quer usar.
def provedor_visual_configurado() -> str:
    """Nome do provedor de analise visual ativo, normalizado."""
    return (
        os.getenv("IA_VISUAL_PROVEDOR", "").strip().lower()
        or provedor_configurado()
    )


def modelo_visual_configurado(provedor: str) -> str:
    """Modelo de analise visual; cai para o padrao do provedor."""
    return (
        os.getenv("IA_VISUAL_MODELO", "").strip()
        or MODELOS_PADRAO.get(provedor, "")
    )


# Teto por imagem. Os dois provedores recusam imagem grande demais, com
# mensagens diferentes e nenhuma delas clara. Barrar aqui transforma um erro
# de API no meio de um lote pago numa recusa explicada ANTES de enviar.
MAX_BYTES_IMAGEM: int = int(os.getenv("IA_VISUAL_MAX_BYTES_IMAGEM", str(4 * 1024**2)))

# Telas por chamada. Baixo de proposito: cada imagem custa MUITO mais token que
# texto, e um lote grande estoura o teto de saida no meio — perdendo tudo o que
# ja foi pago naquela chamada. Ajustavel por ambiente para calibrar medindo.
TELAS_POR_CHAMADA: int = max(1, int(os.getenv("IA_VISUAL_TELAS_POR_CHAMADA", "4")))

# Tipos de imagem que os dois provedores aceitam. PNG e o que o Storyline
# exporta; os demais entram porque nao custa nada aceitar.
MIMES_IMAGEM_ACEITOS: frozenset[str] = frozenset(
    {"image/png", "image/jpeg", "image/gif", "image/webp"}
)

INSTRUCAO_VISUAL: str = (
    "Cada imagem a seguir e a captura de UMA tela do curso, seguida dos "
    "textos que essa tela contem.\n\n"
    "Aponte apenas o que se ve NA IMAGEM e que prejudica o aluno: texto "
    "cortado, sobreposto ou fora da area visivel; contraste insuficiente para "
    "leitura; elemento desalinhado a ponto de parecer defeito; texto que nao "
    "corresponde ao que a tela mostra; e conteudo nao finalizado visivel "
    "(placeholder, 'Lorem ipsum', imagem quebrada).\n\n"
    "NAO aponte questoes de redacao — outra etapa ja revisa o texto. NAO "
    "opine sobre gosto ou preferencia estetica. Na duvida sobre se algo e "
    "defeito ou decisao de design, NAO aponte: um relatorio barulhento faz o "
    "revisor ignorar a secao inteira.\n\n"
)

# Schema da resposta da analise visual. Deliberadamente DIFERENTE do
# `SCHEMA_APONTAMENTOS`: um achado visual nao tem `trecho_original` nem
# `sugestao` aplicavel — nao ha texto a reescrever, e corrigir layout exigiria
# mexer em CSS, que e codigo. O que ele precisa e dizer ONDE na tela esta o
# problema, para o revisor achar sem procurar.
SCHEMA_ACHADOS_VISUAIS: dict = {
    "type": "object",
    "properties": {
        "achados": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tela": {
                        "type": "string",
                        "description": (
                            "Identificador da tela, copiado exatamente do "
                            "rotulo que acompanha a imagem."
                        ),
                    },
                    "onde": {
                        "type": "string",
                        "description": (
                            "Localizacao do problema na tela, em palavras "
                            "('titulo no topo', 'botao inferior direito'), "
                            "para o revisor encontrar sem procurar."
                        ),
                    },
                    "problema": {
                        "type": "string",
                        "description": "O que esta errado, em uma frase objetiva.",
                    },
                    "justificativa": {
                        "type": "string",
                        "description": "Por que isso prejudica o aluno.",
                    },
                    "severidade": {
                        "type": "string",
                        "enum": [s.value for s in SeveridadeApontamento],
                    },
                },
                "required": ["tela", "onde", "problema", "justificativa", "severidade"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["achados"],
    "additionalProperties": False,
}


def provedor_configurado() -> str:
    """Nome do provedor de texto ativo, normalizado."""
    return (os.getenv("IA_TEXTO_PROVEDOR", "").strip().lower() or PROVEDOR_PADRAO)


def modelo_configurado(provedor: str) -> str:
    """
    Modelo do provedor informado, com a cadeia de precedencia:

        IA_TEXTO_MODELO -> ANTHROPIC_MODEL (compat) -> padrao do provedor

    `ANTHROPIC_MODEL` continua sendo lido para nao quebrar o `.env` de quem ja
    o configurou, mas SO vale quando o provedor e a Anthropic: aplicado ao
    Gemini, mandaria `claude-opus-5` para a API do Google e o erro apareceria
    apenas na primeira revisao real.
    """
    explicito = os.getenv("IA_TEXTO_MODELO", "").strip()
    if explicito:
        return explicito
    if provedor == "anthropic":
        herdado = os.getenv("ANTHROPIC_MODEL", "").strip()
        if herdado:
            return herdado
    return MODELOS_PADRAO.get(provedor, "")


def modelo_anthropic_direto() -> str:
    """
    Modelo Claude para os usos que NAO passam pela camada de provedor.

    Sobrou sem nenhum chamador em 2026-08-01, quando a leitura de guia passou a
    usar a camada (ver `provedor_guia_configurado`). Mantida porque le
    `ANTHROPIC_MODEL` — a variavel historica — e porque continua sendo a
    resposta certa para "qual Claude usar" em qualquer caminho que precise
    falar com a Anthropic especificamente.
    """
    return os.getenv("ANTHROPIC_MODEL", "").strip() or MODELOS_PADRAO["anthropic"]


# --- Leitura de guia de estilo (RF-011) ------------------------------------
# Ate 2026-08-01 este caminho era o unico fincado no SDK da Anthropic, com a
# justificativa de que "leitura de guia nao e um tipo de revisao" — verdade no
# papel, e um beco sem saida na pratica: quem tem credito so no Gemini nao
# conseguia usar a funcionalidade DE JEITO NENHUM, nem trocando o provedor de
# texto. O caminho agora acompanha o provedor de texto, com override proprio
# para o dia em que houver credito nos dois e valer a pena separa-los.
def provedor_guia_configurado() -> str:
    """Provedor da leitura de guia; cai para o provedor de TEXTO."""
    return (
        os.getenv("IA_GUIA_PROVEDOR", "").strip().lower()
        or provedor_configurado()
    )


def modelo_guia_configurado(provedor: str) -> str:
    """
    Modelo da leitura de guia.

    Precedencia: `IA_GUIA_MODELO` -> (so na Anthropic) `ANTHROPIC_MODEL` ->
    padrao do provedor. O degrau do meio existe para compatibilidade: quem ja
    tinha `ANTHROPIC_MODEL` configurado e nao trocou de provedor continua
    exatamente onde estava. Ele NAO vale para outros provedores — herdar ali
    mandaria um nome de modelo Claude para a API do Google.
    """
    escolhido = os.getenv("IA_GUIA_MODELO", "").strip()
    if escolhido:
        return escolhido
    if provedor == "anthropic":
        return modelo_anthropic_direto()
    return MODELOS_PADRAO.get(provedor, "")


# ---------------------------------------------------------------------------
# Contrato de saida (structured outputs)
# ---------------------------------------------------------------------------
# Schema JSON imposto a resposta: a API GARANTE que a resposta valida contra
# ele — sem parsing fragil de texto livre. Formato combinado no PRD:
# [{arquivo, trecho_original, sugestao, justificativa, categoria, severidade}]
#
# Vivia em `tasks._SCHEMA_APONTAMENTOS`; veio para ca porque e contrato de
# chamada de IA, e porque cada provedor precisa traduzi-lo para o seu dialeto.
SCHEMA_APONTAMENTOS: dict = {
    "type": "object",
    "properties": {
        "apontamentos": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "arquivo": {
                        "type": "string",
                        "description": "Caminho do arquivo de origem do trecho, copiado do fragmento.",
                    },
                    "trecho_original": {
                        "type": "string",
                        "description": "Trecho exato com problema, como aparece no conteudo.",
                    },
                    "sugestao": {
                        "type": "string",
                        "description": "Texto corrigido sugerido.",
                    },
                    "justificativa": {
                        "type": "string",
                        "description": "Explicacao curta e objetiva do apontamento.",
                    },
                    # Os valores aceitos vem DIRETO dos enums do modelo ORM:
                    # fonte unica de verdade. Assim e impossivel a IA devolver
                    # uma categoria que o banco recusaria (RF-042).
                    "categoria": {
                        "type": "string",
                        "enum": [c.value for c in CategoriaApontamento],
                    },
                    "severidade": {
                        "type": "string",
                        "enum": [s.value for s in SeveridadeApontamento],
                    },
                    # (v1.1/RF-035) Marca se o apontamento e OBJETIVO — apenas
                    # estes entram na auto-aplicacao conservadora; sugestoes
                    # subjetivas aguardam aceite do revisor.
                    "objetivo": {
                        "type": "boolean",
                        "description": (
                            "true para correcoes objetivas e deterministicas "
                            "(ortografia, gramatica, pontuacao, termo proibido "
                            "com substituto definido); false para sugestoes "
                            "subjetivas (clareza, tom, reescrita, fluidez)."
                        ),
                    },
                    # (v1.1/RF-043) Rastreabilidade: qual regra do cliente
                    # motivou o apontamento. String vazia quando a origem for
                    # uma categoria geral (ortografia, clareza etc.).
                    "regra_origem": {
                        "type": "string",
                        "description": (
                            "Termo exato da regra do cliente violada, copiado "
                            "da lista de regras fornecida. String vazia se o "
                            "apontamento nao vier de uma regra especifica."
                        ),
                    },
                },
                "required": [
                    "arquivo",
                    "trecho_original",
                    "sugestao",
                    "justificativa",
                    "categoria",
                    "severidade",
                    "objetivo",
                    "regra_origem",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["apontamentos"],
    "additionalProperties": False,
}


def schema_para_gemini(schema: dict) -> dict:
    """
    Traduz o schema canonico para o dialeto aceito em `responseSchema`.

    O `responseSchema` do Gemini e um subconjunto do OpenAPI Schema e nao
    aceita `additionalProperties`. Enviar o schema canonico cru faria a API
    recusar a requisicao — e, pior, so na primeira revisao real.

    A traducao remove APENAS o que nao e suportado, recursivamente. `enum`,
    `required`, `description` e `items` seguem intactos: sao justamente o que
    garante que a resposta caiba nos enums do banco.
    """
    if not isinstance(schema, dict):
        return schema

    traduzido: dict[str, Any] = {}
    for chave, valor in schema.items():
        if chave == "additionalProperties":
            continue
        if isinstance(valor, dict):
            traduzido[chave] = schema_para_gemini(valor)
        elif isinstance(valor, list):
            traduzido[chave] = [
                schema_para_gemini(v) if isinstance(v, dict) else v for v in valor
            ]
        else:
            traduzido[chave] = valor
    return traduzido


# ---------------------------------------------------------------------------
# Erros
# ---------------------------------------------------------------------------
class ErroTransienteIA(Exception):
    """
    Falha temporaria do provedor: vale repetir o MESMO lote.

    Existe porque provedor sem SDK proprio (Gemini, via HTTP) nao tem camada
    de retentativa embutida. Observado ao vivo em 2026-07-29 na primeira
    chamada de teste: HTTP 503 `UNAVAILABLE` — "This model is currently
    experiencing high demand". Sem esta classe, um pico de demanda do Google
    viraria "lote perdido" e revisao PARCIAL.
    """


class ErroProvedorIA(Exception):
    """
    Erro de API do provedor que NAO vale repetir (4xx de requisicao).

    Espelha o papel de `anthropic.APIStatusError` para provedores falados por
    HTTP cru, para que o worker trate os dois casos do mesmo jeito.
    """

    def __init__(self, mensagem: str, *, provedor: str, status: int | None = None):
        super().__init__(mensagem)
        self.provedor = provedor
        self.status = status


# ---------------------------------------------------------------------------
# Analise visual — unidade de trabalho
# ---------------------------------------------------------------------------
@dataclasses.dataclass(frozen=True)
class Tela:
    """
    Uma captura de tela e os textos que ela contem.

    Os textos vao JUNTO com a imagem, e nao numa chamada separada, porque
    metade dos defeitos visuais so existe na relacao entre os dois: texto
    cortado, texto que nao corresponde ao que a tela mostra, rotulo que sumiu
    atras de um elemento. Mandar a imagem sozinha entregaria menos do que o
    modelo consegue ver.

    `identificador` e o que volta em `achado["tela"]` — precisa ser algo que o
    revisor reconheca (numero e nome do slide), nao um id interno.
    """

    identificador: str
    imagem: bytes
    mime: str
    textos: tuple[str, ...] = ()

    # Onde o print desta tela ficou guardado, quando ele foi guardado. Vazio
    # para as telas que vem DENTRO do material (o export de traducao do
    # Storyline), porque ali a imagem continua viva no container e a referencia
    # e o membro — ver `traducao.mapa_de_capturas`. Preenchido para as telas
    # RENDERIZADAS, que antes de 2026-08-05 eram descartadas depois de ir para
    # a IA e por isso nunca chegavam ao revisor.
    captura_ref: str = ""

    def rotulo(self) -> str:
        """Bloco de texto que acompanha a imagem na requisicao."""
        linhas = [f"Tela: {self.identificador}"]
        if self.textos:
            linhas.append("Textos desta tela:")
            linhas.extend(f"- {t}" for t in self.textos)
        else:
            linhas.append("(nenhum texto extraido para esta tela)")
        return "\n".join(linhas)


@dataclasses.dataclass(frozen=True)
class Documento:
    """
    Um arquivo enviado INTEIRO para a IA ler — hoje so o PDF do guia de estilo.

    Existe porque `responder_json` so sabia mandar texto, e a leitura de guia
    (RF-011) precisa entregar o PDF sem converte-lo: extrair texto de PDF perde
    tabela, hierarquia de titulo e caixa de exemplo, que e justamente onde um
    guia de estilo guarda as regras. Enquanto isso nao existia, a extracao de
    guia ficou presa no SDK da Anthropic e NAO acompanhava a troca de provedor
    — o que, para quem so tem credito no Gemini, significa que a funcionalidade
    inteira era inalcancavel.

    `dados` sao os bytes crus. A codificacao base64 fica em cada provedor: os
    dois exigem base64, mas em campos e formatos diferentes, e guardar ja
    codificado obrigaria a decodificar em algum deles.
    """

    dados: bytes
    mime: str = "application/pdf"


def validar_telas(telas: "list[Tela]") -> None:
    """
    Recusa telas que a API rejeitaria, ANTES de gastar a chamada.

    Sem isto, uma imagem grande demais ou de tipo nao suportado derruba um
    lote que ja consumiu tokens das imagens anteriores — e a mensagem que
    volta do fornecedor nao diz qual das telas causou o problema.

    Raises:
        ErroProcessamento: com o identificador da tela problematica.
    """
    for tela in telas:
        if tela.mime not in MIMES_IMAGEM_ACEITOS:
            raise ErroProcessamento(
                f"Tela '{tela.identificador}': tipo de imagem {tela.mime!r} "
                f"nao suportado (aceitos: {', '.join(sorted(MIMES_IMAGEM_ACEITOS))})."
            )
        if not tela.imagem:
            raise ErroProcessamento(
                f"Tela '{tela.identificador}': imagem vazia."
            )
        if len(tela.imagem) > MAX_BYTES_IMAGEM:
            raise ErroProcessamento(
                f"Tela '{tela.identificador}': imagem tem "
                f"{len(tela.imagem) // 1024} KB e excede o limite de "
                f"{MAX_BYTES_IMAGEM // 1024} KB por imagem."
            )


# ---------------------------------------------------------------------------
# Provedores
# ---------------------------------------------------------------------------
class ProvedorIA:
    """
    Interface que o worker consome. Um metodo, o que ele ja usava de fato.

    `ERROS_TRANSIENTES` e declarado pelo provedor porque cada um falha de um
    jeito: o SDK da Anthropic levanta `anthropic.APIConnectionError`, o Gemini
    via HTTP levanta `ErroTransienteIA`/`httpx.*`. A camada de retentativa
    (`revisar_lote_com_retentativa`) le esta tupla em vez de conhecer os dois.
    """

    nome: str = ""
    ERROS_TRANSIENTES: tuple[type[BaseException], ...] = ()

    def __init__(self, modelo: str):
        self.modelo = modelo
        # Consumo acumulado da revisao inteira (P0.12). Fica no provedor, e nao
        # no retorno de `revisar_lote`, para nao mudar a assinatura que o worker
        # ja usa — e porque ha exatamente um provedor por revisao.
        # Protegido por trava: os lotes 2+ rodam em threads.
        self._uso = Uso()
        self._trava_uso = threading.Lock()

    @property
    def uso(self) -> Uso:
        """Tokens somados de todos os lotes desta revisao."""
        with self._trava_uso:
            return self._uso

    def _somar_uso(self, uso: Uso) -> None:
        with self._trava_uso:
            self._uso = self._uso.somado(uso)

    def revisar_lote(
        self, system_prompt: str, lote: list[dict], numero_lote: int
    ) -> list[dict]:
        raise NotImplementedError

    def analisar_telas(
        self, system_prompt: str, telas: "list[Tela]", numero_lote: int
    ) -> list[dict]:
        """
        Analisa capturas de tela e devolve achados visuais (Fase 2).

        Metodo separado de `revisar_lote` de proposito, e nao um parametro
        opcional dele: sao tarefas diferentes, com schema de resposta
        diferente e custo por chamada de outra ordem. Misturar as duas faria
        o caminho de texto — que roda em toda revisao e cuja requisicao esta
        travada campo a campo por teste — carregar codigo de imagem que ele
        nunca usa.

        Levanta NotImplementedError por padrao: um provedor que nao enxerga
        deve falhar dizendo isso, e nao devolver lista vazia (que seria lida
        como "nenhum problema visual encontrado").
        """
        raise NotImplementedError(
            f"O provedor '{self.nome}' nao implementa analise visual."
        )

    def responder_json(
        self, system_prompt: str, pergunta: str, schema: dict, rotulo: str,
        documento: "Documento | None" = None,
    ) -> dict:
        """
        Uma pergunta, um JSON de volta no formato do `schema`.

        Metodo generico de proposito, ao contrario de `revisar_lote` e
        `analisar_telas`: aqueles dois carregam a forma de UMA tarefa (lote de
        fragmentos; imagens + textos de tela). Este serve a qualquer tarefa que
        seja "manda texto, recebe estrutura" — hoje o parecer andragogico e a
        leitura de guia, e o que vier depois — para nao acrescentar um metodo
        por tarefa a interface.

        `documento` e opcional e, quando ausente, a requisicao sai EXATAMENTE
        como saia antes de ele existir. Isso importa: o parecer andragogico usa
        este mesmo metodo, e um campo a mais na requisicao mudaria a resposta
        do modelo sem que ninguem tivesse pedido.

        `rotulo` entra nas mensagens de erro (equivalente ao numero do lote).
        """
        raise NotImplementedError(
            f"O provedor '{self.nome}' nao implementa `responder_json`."
        )

    def fechar(self) -> None:
        """Libera conexoes. Sem efeito por padrao."""

    def __enter__(self) -> "ProvedorIA":
        return self

    def __exit__(self, *_excecao: object) -> None:
        self.fechar()


class ProvedorAnthropic(ProvedorIA):
    """
    Provedor em uso desde o inicio do projeto. Comportamento inalterado.

    Decisoes tecnicas (as mesmas de antes do P7.1):
        - `output_config.format` (structured outputs): a API valida a
          resposta contra o schema — `json.loads` aqui nunca recebe lixo.
        - Streaming + `get_final_message()`: obrigatorio para max_tokens
          altos (evita timeout HTTP); nao precisamos tratar eventos.
        - `cache_control` no system prompt: lotes seguintes reaproveitam
          o prefixo em cache (regras + instrucoes).
    """

    nome = "anthropic"
    ERROS_TRANSIENTES = (
        # M18 (2026-08-15): `ErroTransienteIA` entrou aqui para fechar uma
        # ASSIMETRIA medida — Gemini e OpenAI retentavam 429/500/502/503/504
        # e a Anthropic nao: esses status ficavam por conta do retry interno
        # do SDK e, esgotado ele, o lote morria de vez. Ver o except em
        # `revisar_lote`. A multiplicacao de esperas (o SDK retenta 2x por
        # dentro ANTES de esta camada ver o erro; ela tenta 3x por fora) e
        # conhecida e aceita: e a mesma que os erros de conexao abaixo ja
        # tinham, e o pior caso sao 9 requisicoes baratas de resposta rapida.
        ErroTransienteIA,
        httpx.RemoteProtocolError,
        httpx.ReadError,
        httpx.ReadTimeout,
        httpx.WriteError,
        anthropic.APIConnectionError,
    )

    # Os MESMOS status do Gemini e da OpenAI, de proposito: a simetria e o
    # ponto — tres provedores, uma regra de "vale repetir".
    _STATUS_TRANSIENTES = (429, 500, 502, 503, 504)

    def __init__(self, modelo: str, client: Any | None = None):
        """
        `client` injetavel de proposito — e o que permite verificar a montagem
        da requisicao com dublê, sem gastar credito (mesmo padrao de
        `services/guias.py`). Em producao fica None e o SDK le
        ANTHROPIC_API_KEY do ambiente; o codigo nunca manuseia a chave.
        """
        super().__init__(modelo)
        self._client = client or anthropic.Anthropic()

    def revisar_lote(
        self, system_prompt: str, lote: list[dict], numero_lote: int
    ) -> list[dict]:
        """
        Envia UM lote de fragmentos ao Claude e retorna os apontamentos.

        Raises:
            ErroProcessamento: resposta recusada ou truncada.
            anthropic.*      : erros de rede/API sobem para o chamador tratar.
        """
        # `output_config` carrega o formato E o esforco de raciocinio; `effort`
        # so entra quando configurado, para nao sobrescrever o padrao do modelo.
        output_config: dict = {
            "format": {"type": "json_schema", "schema": SCHEMA_APONTAMENTOS}
        }
        if _IA_EFFORT:
            output_config["effort"] = _IA_EFFORT

        extras: dict = {}
        if _IA_THINKING:
            extras["thinking"] = {"type": _IA_THINKING}

        try:
            with self._client.messages.stream(
                model=self.modelo,
                max_tokens=MAX_TOKENS_IA,
                system=[
                    {
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                output_config=output_config,
                **extras,
                messages=[
                    {
                        "role": "user",
                        "content": INSTRUCAO_USUARIO + json.dumps(lote, ensure_ascii=False),
                    }
                ],
            ) as stream:
                response = stream.get_final_message()
        except anthropic.APIStatusError as e:
            # M18: status transiente vira `ErroTransienteIA`, o mesmo
            # mecanismo do Gemini e da OpenAI — e `revisar_lote_com_retentativa`
            # repete o lote com backoff. Sem isto, um 529/503 de pico da
            # Anthropic que sobrevivesse ao retry do SDK virava lote perdido
            # definitivo, enquanto o mesmo status no Gemini era repetido.
            # Status NAO transiente (400 de credito, 401 de chave) segue
            # subindo cru: retenta-lo cobraria de novo uma recusa certa.
            if e.status_code in self._STATUS_TRANSIENTES:
                raise ErroTransienteIA(
                    f"Lote {numero_lote}: anthropic respondeu HTTP "
                    f"{e.status_code} (transiente)."
                ) from e
            raise

        # Guardas de stop_reason ANTES de ler o conteudo:
        if response.stop_reason == "refusal":
            raise ErroProcessamento(
                f"Lote {numero_lote}: revisao recusada pela API (refusal)."
            )
        if response.stop_reason == "max_tokens":
            # Saida truncada nao valida contra o schema — lote grande demais.
            raise ErroProcessamento(
                f"Lote {numero_lote}: resposta truncada (max_tokens). "
                "Reduza IA_TAMANHO_LOTE."
            )

        # Com structured outputs, o primeiro bloco de texto contem JSON valido.
        texto = next(b.text for b in response.content if b.type == "text")
        apontamentos: list[dict] = json.loads(texto)["apontamentos"]

        # P0.12: escrita de cache entra na conta. E ela que o lote 1 gera ao
        # gravar o prefixo, e custa MAIS caro que entrada normal — ignora-la
        # subestimaria justamente a chamada mais cara da revisao.
        self._somar_uso(
            Uso(
                entrada=response.usage.input_tokens,
                saida=response.usage.output_tokens,
                cache_leitura=response.usage.cache_read_input_tokens or 0,
                cache_escrita=getattr(
                    response.usage, "cache_creation_input_tokens", 0
                ) or 0,
            )
        )

        logger.info(
            "Lote %d: %d fragmentos -> %d apontamentos "
            "(tokens: in=%d out=%d, cache_read=%d)",
            numero_lote, len(lote), len(apontamentos),
            response.usage.input_tokens, response.usage.output_tokens,
            response.usage.cache_read_input_tokens or 0,
        )
        return apontamentos

    def montar_conteudo_visual(self, telas: "list[Tela]") -> list[dict]:
        """
        Monta os blocos de conteudo da analise visual. Separado para o dublê
        poder conferi-los sem rede — mesmo padrao de `montar_corpo` no Gemini.

        A ordem imagem -> rotulo importa: o modelo le em sequencia, e o rotulo
        depois da imagem age como legenda do que acabou de ser visto. Invertida,
        a lista de textos e lida antes de haver imagem a que se referir.
        """
        blocos: list[dict] = [{"type": "text", "text": INSTRUCAO_VISUAL}]
        for tela in telas:
            blocos.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": tela.mime,
                        "data": base64.b64encode(tela.imagem).decode("ascii"),
                    },
                }
            )
            blocos.append({"type": "text", "text": tela.rotulo()})
        return blocos

    def analisar_telas(
        self, system_prompt: str, telas: "list[Tela]", numero_lote: int
    ) -> list[dict]:
        """Analisa capturas de tela pelo Claude (Fase 2)."""
        validar_telas(telas)

        output_config: dict = {
            "format": {"type": "json_schema", "schema": SCHEMA_ACHADOS_VISUAIS}
        }
        if _IA_EFFORT:
            output_config["effort"] = _IA_EFFORT

        with self._client.messages.stream(
            model=self.modelo,
            max_tokens=MAX_TOKENS_IA,
            system=[
                {
                    "type": "text",
                    "text": system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            output_config=output_config,
            messages=[
                {"role": "user", "content": self.montar_conteudo_visual(telas)}
            ],
        ) as stream:
            response = stream.get_final_message()

        if response.stop_reason == "refusal":
            raise ErroProcessamento(
                f"Lote visual {numero_lote}: analise recusada pela API (refusal)."
            )
        if response.stop_reason == "max_tokens":
            raise ErroProcessamento(
                f"Lote visual {numero_lote}: resposta truncada (max_tokens). "
                "Reduza IA_VISUAL_TELAS_POR_CHAMADA."
            )

        texto = next(b.text for b in response.content if b.type == "text")
        achados: list[dict] = json.loads(texto)["achados"]

        self._somar_uso(
            Uso(
                entrada=response.usage.input_tokens,
                saida=response.usage.output_tokens,
                cache_leitura=response.usage.cache_read_input_tokens or 0,
                cache_escrita=getattr(
                    response.usage, "cache_creation_input_tokens", 0
                ) or 0,
            )
        )

        logger.info(
            "Lote visual %d: %d telas -> %d achados (tokens: in=%d out=%d)",
            numero_lote, len(telas), len(achados),
            response.usage.input_tokens, response.usage.output_tokens,
        )
        return achados

    def responder_json(
        self, system_prompt: str, pergunta: str, schema: dict, rotulo: str,
        documento: "Documento | None" = None,
    ) -> dict:
        """Pergunta unica com resposta estruturada (ver a classe base)."""
        output_config: dict = {"format": {"type": "json_schema", "schema": schema}}
        if _IA_EFFORT:
            output_config["effort"] = _IA_EFFORT

        # Sem documento, `content` continua sendo a STRING pura — e nao uma
        # lista de um bloco de texto. As duas formas sao aceitas pela API, mas
        # so a string reproduz byte a byte a requisicao que o parecer ja fazia.
        if documento is None:
            conteudo: Any = pergunta
        else:
            conteudo = [
                {
                    "type": "document",
                    "source": {
                        "type": "base64",
                        "media_type": documento.mime,
                        "data": base64.standard_b64encode(
                            documento.dados
                        ).decode("utf-8"),
                    },
                },
                {"type": "text", "text": pergunta},
            ]

        with self._client.messages.stream(
            model=self.modelo,
            max_tokens=MAX_TOKENS_IA,
            system=[
                {
                    "type": "text",
                    "text": system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            output_config=output_config,
            messages=[{"role": "user", "content": conteudo}],
        ) as stream:
            response = stream.get_final_message()

        if response.stop_reason == "refusal":
            raise ErroProcessamento(f"{rotulo}: recusado pela API (refusal).")
        if response.stop_reason == "max_tokens":
            raise ErroProcessamento(f"{rotulo}: resposta truncada (max_tokens).")

        texto = next(b.text for b in response.content if b.type == "text")

        self._somar_uso(
            Uso(
                entrada=response.usage.input_tokens,
                saida=response.usage.output_tokens,
                cache_leitura=response.usage.cache_read_input_tokens or 0,
                cache_escrita=getattr(
                    response.usage, "cache_creation_input_tokens", 0
                ) or 0,
            )
        )
        logger.info(
            "%s: resposta estruturada (tokens: in=%d out=%d)",
            rotulo, response.usage.input_tokens, response.usage.output_tokens,
        )
        return json.loads(texto)

    def fechar(self) -> None:
        """
        Fecha o client HTTP do SDK.

        Corrige o achado W.4 da auditoria tecnica: antes, `anthropic.Anthropic()`
        era criado por invocacao sem `with`/`.close()`, e um worker de vida
        longa acumulava conexoes abertas.
        """
        fechar = getattr(self._client, "close", None)
        if callable(fechar):
            fechar()


class ProvedorGemini(ProvedorIA):
    """
    Provedor Google Gemini, falado por HTTP cru — SEM dependencia nova.

    Por que nao o SDK `google-genai`: o projeto e 100% Python sem bibliotecas
    de fornecedor alem do SDK da Anthropic, e a chamada de que precisamos e
    um POST com JSON. Mesma decisao do P5.1/P5.2 (PPTX/DOCX sem
    `python-pptx`): dependencia nova entra quando paga a propria conta.

    Diferencas de comportamento em relacao a Anthropic, registradas de
    proposito porque afetam medicao:
        - `IA_EFFORT`/`IA_THINKING` sao IGNORADOS aqui (avisado em log). Os
          controles nao tem equivalente 1:1; mapear no chute produziria uma
          comparacao Claude x Gemini invalida, que e justamente o que o P2.7
          existe para tornar possivel.
        - nao ha cache de prefixo explicito equivalente a `cache_control`, e
          por isso o ganho medido de rodar o lote 1 isolado (v1.6) nao se
          transfere automaticamente.
        - a retentativa e NOSSA (ver `ErroTransienteIA`): sem SDK, ninguem
          retenta 429/503 por baixo.

    ATENCAO: nunca exercitado contra a API real — so contra dublê. A primeira
    chamada real e do responsavel do projeto, por decisao de custo.
    """

    nome = "gemini"
    ERROS_TRANSIENTES = (
        ErroTransienteIA,
        httpx.RemoteProtocolError,
        httpx.ReadError,
        httpx.ReadTimeout,
        httpx.WriteError,
        httpx.ConnectError,
    )

    # HTTP que vale repetir: limite de taxa e indisponibilidade momentanea.
    _STATUS_TRANSIENTES = (429, 500, 502, 503, 504)

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        modelo: str,
        cliente_http: Any | None = None,
        chave: str | None = None,
    ):
        super().__init__(modelo)
        self._chave = chave if chave is not None else os.getenv("GEMINI_API_KEY", "")
        # `cliente_http` injetavel: dublê nos testes, httpx.Client em producao.
        # Timeout alto pelo mesmo motivo do streaming na Anthropic — resposta
        # longa com raciocinio demora, e derrubar por timeout perde o lote pago.
        self._http = cliente_http or httpx.Client(timeout=600.0)
        self._avisou_controles = False

    def _url(self) -> str:
        return f"{self.BASE_URL}/models/{self.modelo}:generateContent"

    def _conferir_status(self, resposta: Any, contexto: str) -> None:
        """
        Traduz o HTTP do Gemini em erro nosso.

        Compartilhado por `revisar_lote` e `analisar_telas` de proposito: se um
        dia 429 deixar de ser transiente, ou aparecer um status novo que valha
        repetir, a mudanca acontece num lugar so. Duas copias divergiriam em
        silencio, e a que divergisse seria a menos exercitada.
        """
        status = resposta.status_code
        if status in self._STATUS_TRANSIENTES:
            # Repetivel: quem trata e `revisar_lote_com_retentativa`.
            raise ErroTransienteIA(
                f"{contexto}: gemini respondeu HTTP {status} (transiente)."
            )
        if status >= 400:
            # 404 aqui e o caso REAL observado em 2026-07-29: modelo que
            # aparece em /models mas nao esta liberado para o projeto
            # ("no longer available to new users"). Mensagem sem corpo da
            # resposta, para nao vazar conteudo de cliente no log.
            raise ErroProvedorIA(
                f"{contexto}: gemini respondeu HTTP {status} "
                f"para o modelo {self.modelo}.",
                provedor=self.nome,
                status=status,
            )

    def _primeiro_candidato(
        self, dados: dict, contexto: str, dica_truncado: str = ""
    ) -> dict:
        """
        Devolve o candidato utilizavel, ou levanta explicando por que nao ha.

        `dica_truncado` muda entre os dois usos: no texto quem se reduz e o
        lote de fragmentos, na analise visual e o numero de telas por chamada.
        """
        candidatos = dados.get("candidates") or []
        if not candidatos:
            # Sem candidato = problema no prompt (promptFeedback), nao no lote.
            raise ErroProcessamento(
                f"{contexto}: gemini nao devolveu candidato (prompt recusado)."
            )

        candidato = candidatos[0]
        motivo = candidato.get("finishReason")
        if motivo == "MAX_TOKENS":
            sufixo = f" {dica_truncado}" if dica_truncado else \
                " Reduza IA_VISUAL_TELAS_POR_CHAMADA."
            raise ErroProcessamento(
                f"{contexto}: resposta truncada (MAX_TOKENS).{sufixo}"
            )
        if motivo in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT"):
            raise ErroProcessamento(
                f"{contexto}: revisao recusada pela API (finishReason={motivo})."
            )
        return candidato

    def montar_corpo(self, system_prompt: str, lote: list[dict]) -> dict:
        """
        Monta o corpo do POST. Separado para o dublê poder conferi-lo sem rede.
        """
        return {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": INSTRUCAO_USUARIO
                            + json.dumps(lote, ensure_ascii=False)
                        }
                    ],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema_para_gemini(SCHEMA_APONTAMENTOS),
                "maxOutputTokens": MAX_TOKENS_IA,
            },
        }

    def revisar_lote(
        self, system_prompt: str, lote: list[dict], numero_lote: int
    ) -> list[dict]:
        if (_IA_EFFORT or _IA_THINKING) and not self._avisou_controles:
            logger.warning(
                "IA_EFFORT/IA_THINKING estao definidos mas sao ignorados pelo "
                "provedor gemini — os controles nao tem equivalente 1:1. "
                "A medicao entre provedores nao e comparavel por esses campos."
            )
            self._avisou_controles = True

        resposta = self._http.post(
            self._url(),
            headers={
                "x-goog-api-key": self._chave,
                "Content-Type": "application/json",
            },
            json=self.montar_corpo(system_prompt, lote),
        )

        self._conferir_status(resposta, f"Lote {numero_lote}")
        dados = resposta.json()
        candidato = self._primeiro_candidato(
            dados, f"Lote {numero_lote}", dica_truncado="Reduza IA_TAMANHO_LOTE."
        )

        partes = (candidato.get("content") or {}).get("parts") or []
        texto = next((p["text"] for p in partes if "text" in p), None)
        if texto is None:
            raise ErroProcessamento(
                f"Lote {numero_lote}: resposta do gemini sem bloco de texto."
            )

        apontamentos: list[dict] = json.loads(texto)["apontamentos"]

        uso = dados.get("usageMetadata") or {}
        # `thoughtsTokenCount` (raciocinio) e cobrado como SAIDA nos modelos que
        # pensam — somar so `candidatesTokenCount` subestimaria a conta, e foi
        # exatamente isso que a medicao da Anthropic mostrou pesar mais de 90%
        # da saida em revisao real.
        self._somar_uso(
            Uso(
                entrada=uso.get("promptTokenCount", 0) or 0,
                saida=(uso.get("candidatesTokenCount", 0) or 0)
                + (uso.get("thoughtsTokenCount", 0) or 0),
                cache_leitura=uso.get("cachedContentTokenCount", 0) or 0,
            )
        )

        logger.info(
            "Lote %d: %d fragmentos -> %d apontamentos "
            "(tokens: in=%d out=%d, cache_read=%d)",
            numero_lote, len(lote), len(apontamentos),
            uso.get("promptTokenCount", 0), uso.get("candidatesTokenCount", 0),
            uso.get("cachedContentTokenCount", 0),
        )
        return apontamentos

    def montar_corpo_visual(self, system_prompt: str, telas: "list[Tela]") -> dict:
        """
        Monta o corpo do POST da analise visual. Separado para o dublê conferir
        sem rede, igual a `montar_corpo`.

        O dialeto e outro, mas a estrutura e a mesma da Anthropic: imagem
        seguida do rotulo, na mesma ordem e pela mesma razao. Aqui a imagem vai
        em `inline_data` (base64 com mimeType), nao num bloco `image`.
        """
        partes: list[dict] = [{"text": INSTRUCAO_VISUAL}]
        for tela in telas:
            partes.append(
                {
                    "inline_data": {
                        "mimeType": tela.mime,
                        "data": base64.b64encode(tela.imagem).decode("ascii"),
                    }
                }
            )
            partes.append({"text": tela.rotulo()})

        return {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": partes}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema_para_gemini(SCHEMA_ACHADOS_VISUAIS),
                "maxOutputTokens": MAX_TOKENS_IA,
            },
        }

    def analisar_telas(
        self, system_prompt: str, telas: "list[Tela]", numero_lote: int
    ) -> list[dict]:
        """Analisa capturas de tela pelo Gemini (Fase 2)."""
        validar_telas(telas)

        resposta = self._http.post(
            self._url(),
            headers={
                "x-goog-api-key": self._chave,
                "Content-Type": "application/json",
            },
            json=self.montar_corpo_visual(system_prompt, telas),
        )

        # Mesmo tratamento de status de `revisar_lote` — extraido para nao
        # divergir: se um dia 429 deixar de ser transiente, muda num lugar so.
        self._conferir_status(resposta, f"Lote visual {numero_lote}")
        dados = resposta.json()

        candidato = self._primeiro_candidato(dados, f"Lote visual {numero_lote}")
        partes = (candidato.get("content") or {}).get("parts") or []
        texto = next((p["text"] for p in partes if "text" in p), None)
        if texto is None:
            raise ErroProcessamento(
                f"Lote visual {numero_lote}: resposta do gemini sem bloco de texto."
            )

        achados: list[dict] = json.loads(texto)["achados"]

        uso = dados.get("usageMetadata") or {}
        self._somar_uso(
            Uso(
                entrada=uso.get("promptTokenCount", 0) or 0,
                saida=(uso.get("candidatesTokenCount", 0) or 0)
                + (uso.get("thoughtsTokenCount", 0) or 0),
                cache_leitura=uso.get("cachedContentTokenCount", 0) or 0,
            )
        )

        logger.info(
            "Lote visual %d: %d telas -> %d achados (tokens: in=%d out=%d)",
            numero_lote, len(telas), len(achados),
            uso.get("promptTokenCount", 0), uso.get("candidatesTokenCount", 0),
        )
        return achados

    def responder_json(
        self, system_prompt: str, pergunta: str, schema: dict, rotulo: str,
        documento: "Documento | None" = None,
    ) -> dict:
        """Pergunta unica com resposta estruturada (ver a classe base)."""
        # No Gemini o PDF entra como `inline_data`, o MESMO campo da imagem —
        # o que muda e so o `mime_type`. Nao ha bloco `document` como na
        # Anthropic. A parte do arquivo vem ANTES do texto nos dois provedores:
        # a instrucao se refere ao documento, e ler a ordem inversa e pedir ao
        # modelo que guarde a pergunta antes de saber sobre o que ela e.
        partes: list[dict] = []
        if documento is not None:
            partes.append({
                "inline_data": {
                    "mime_type": documento.mime,
                    "data": base64.standard_b64encode(
                        documento.dados
                    ).decode("utf-8"),
                }
            })
        partes.append({"text": pergunta})

        corpo = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": partes}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema_para_gemini(schema),
                "maxOutputTokens": MAX_TOKENS_IA,
            },
        }
        resposta = self._http.post(
            self._url(),
            headers={
                "x-goog-api-key": self._chave,
                "Content-Type": "application/json",
            },
            json=corpo,
        )

        self._conferir_status(resposta, rotulo)
        dados = resposta.json()
        candidato = self._primeiro_candidato(dados, rotulo, dica_truncado="")

        partes = (candidato.get("content") or {}).get("parts") or []
        texto = next((p["text"] for p in partes if "text" in p), None)
        if texto is None:
            raise ErroProcessamento(f"{rotulo}: resposta do gemini sem bloco de texto.")

        uso = dados.get("usageMetadata") or {}
        self._somar_uso(
            Uso(
                entrada=uso.get("promptTokenCount", 0) or 0,
                saida=(uso.get("candidatesTokenCount", 0) or 0)
                + (uso.get("thoughtsTokenCount", 0) or 0),
                cache_leitura=uso.get("cachedContentTokenCount", 0) or 0,
            )
        )
        logger.info(
            "%s: resposta estruturada (tokens: in=%d out=%d)",
            rotulo, uso.get("promptTokenCount", 0), uso.get("candidatesTokenCount", 0),
        )
        return json.loads(texto)

    def fechar(self) -> None:
        fechar = getattr(self._http, "close", None)
        if callable(fechar):
            fechar()


def schema_para_openai(schema: dict) -> dict:
    """
    Ajusta o schema para o modo `strict` da OpenAI, recursivamente.

    O modo strict exige, em TODO objeto: `additionalProperties: false` e
    `required` listando **todos** os campos. Os nossos schemas ja nascem assim
    (conferido em 2026-08-06), entao hoje esta funcao e idempotente — ela existe
    para o dia em que alguem acrescentar um campo opcional e a API passar a
    recusar a requisicao inteira com 400. Preferir a recusa aqui, previsivel e
    testavel, a descobrir na primeira revisao paga.

    Nao traduz tipo nenhum: diferente do Gemini, o dialeto de schema da OpenAI e
    JSON Schema padrao. Copia em vez de mutar — `SCHEMA_APONTAMENTOS` e uma
    constante de modulo compartilhada com os outros provedores.
    """
    if not isinstance(schema, dict):
        return schema

    novo = {k: v for k, v in schema.items()}
    if novo.get("type") == "object":
        props = {
            nome: schema_para_openai(sub)
            for nome, sub in (novo.get("properties") or {}).items()
        }
        novo["properties"] = props
        novo["additionalProperties"] = False
        novo["required"] = list(props)
    if novo.get("type") == "array" and isinstance(novo.get("items"), dict):
        novo["items"] = schema_para_openai(novo["items"])
    return novo


class ProvedorOpenAI(ProvedorIA):
    """
    Provedor OpenAI, falado por HTTP cru — SEM dependencia nova.

    Mesma decisao do Gemini, pelo mesmo motivo: a chamada de que precisamos e um
    POST com JSON, e `httpx` ja existe no projeto. Dependencia nova entra quando
    paga a propria conta.

    Usa a **Responses API** (`POST /v1/responses`), que e a interface atual — e
    nao `/v1/chat/completions`. Consequencias que aparecem no codigo:
        - o turno vai em `input`, nao em `messages`;
        - o schema vai em `text.format`, nao em `response_format`;
        - a resposta vem em `output[]`, e o texto esta num item `message` com
          `content[].type == "output_text"`.

    Diferencas de comportamento registradas de proposito, porque afetam medicao:
        - `IA_EFFORT`/`IA_THINKING` sao IGNORADOS aqui, como no Gemini. Mapear
          no chute produziria comparacao invalida entre provedores, que e
          justamente o que o gabarito (P2.7) existe para tornar possivel;
        - a retentativa e NOSSA (`ErroTransienteIA`): sem SDK, ninguem retenta
          429/503 por baixo;
        - nao ha cache de prefixo explicito equivalente a `cache_control`.

    ATENCAO: nunca exercitado contra a API real — so contra dublê, e verificado
    contra o contrato **documentado** em 2026-08-06 (endpoint, formato de
    `text.format`, forma de `output[]`, header `Authorization: Bearer`). A
    primeira chamada real e do responsavel, por decisao de custo. O campo de
    consumo (`usage`) foi o unico que a documentacao publica nao mostrou por
    extenso: se ele vier com outro nome, o consumo sai ZERO e o log avisa —
    ver `_somar_uso_da_resposta`.
    """

    nome = "openai"
    ERROS_TRANSIENTES = (
        ErroTransienteIA,
        httpx.RemoteProtocolError,
        httpx.ReadError,
        httpx.ReadTimeout,
        httpx.WriteError,
        httpx.ConnectError,
    )

    _STATUS_TRANSIENTES = (429, 500, 502, 503, 504)

    BASE_URL = "https://api.openai.com/v1"

    def __init__(
        self,
        modelo: str,
        cliente_http: Any | None = None,
        chave: str | None = None,
    ):
        super().__init__(modelo)
        self._chave = chave if chave is not None else os.getenv("OPENAI_API_KEY", "")
        self._http = cliente_http or httpx.Client(timeout=600.0)
        self._avisou_controles = False
        self._avisou_uso = False

    def _url(self) -> str:
        return f"{self.BASE_URL}/responses"

    def _cabecalhos(self) -> dict:
        return {
            "Authorization": f"Bearer {self._chave}",
            "Content-Type": "application/json",
        }

    def _conferir_status(self, resposta: Any, contexto: str) -> None:
        """Traduz o HTTP da OpenAI em erro nosso. Igual ao do Gemini."""
        status = resposta.status_code
        if status in self._STATUS_TRANSIENTES:
            raise ErroTransienteIA(
                f"{contexto}: openai respondeu HTTP {status} (transiente)."
            )
        if status >= 400:
            # Mensagem sem o corpo da resposta, para nao vazar conteudo de
            # cliente no log — mesma regra do Gemini.
            raise ErroProvedorIA(
                f"{contexto}: openai respondeu HTTP {status} "
                f"para o modelo {self.modelo}.",
                provedor=self.nome,
                status=status,
            )

    def _texto_da_resposta(self, dados: dict, contexto: str) -> str:
        """
        Extrai o texto do `output[]`.

        Percorre procurando o item `message` e, dentro dele, o bloco
        `output_text`. Nao pega `output[0]` direto: a Responses API intercala
        itens de outros tipos (raciocinio, chamada de ferramenta), e assumir a
        posicao quebraria no dia em que um deles aparecer.
        """
        for item in dados.get("output") or []:
            if item.get("type") != "message":
                continue
            for bloco in item.get("content") or []:
                if bloco.get("type") == "output_text" and bloco.get("text"):
                    return bloco["text"]

        # Truncagem e o caso comum de resposta sem texto, e tem acao propria.
        if dados.get("status") == "incomplete":
            motivo = (dados.get("incomplete_details") or {}).get("reason", "?")
            raise ErroProcessamento(
                f"{contexto}: resposta da openai incompleta ({motivo}). "
                f"Reduza IA_TAMANHO_LOTE."
            )
        raise ErroProcessamento(
            f"{contexto}: resposta da openai sem bloco de texto."
        )

    def _somar_uso_da_resposta(self, dados: dict, contexto: str) -> None:
        """
        Contabiliza o consumo.

        Se `usage` nao vier, o consumo fica ZERO — e zero silencioso e o defeito
        que o P0.12 existe para impedir, porque e o numero que o teto mensal
        soma para decidir se bloqueia o upload. Por isso o aviso alto e uma
        unica vez por provedor: repetir a cada lote encheria o log sem
        acrescentar informacao.
        """
        uso = dados.get("usage") or {}
        if not uso:
            if not self._avisou_uso:
                logger.warning(
                    "%s: resposta da openai sem bloco `usage`. O consumo desta "
                    "revisao ficara SUBESTIMADO e o teto mensal (OPS-1) nao vai "
                    "conta-lo. Conferir o nome do campo na API.", contexto,
                )
                self._avisou_uso = True
            return

        detalhes = uso.get("input_tokens_details") or {}
        self._somar_uso(
            Uso(
                entrada=uso.get("input_tokens", 0) or 0,
                saida=uso.get("output_tokens", 0) or 0,
                cache_leitura=detalhes.get("cached_tokens", 0) or 0,
            )
        )

    def _avisar_controles(self) -> None:
        if (_IA_EFFORT or _IA_THINKING) and not self._avisou_controles:
            logger.warning(
                "IA_EFFORT/IA_THINKING estao definidos mas sao ignorados pelo "
                "provedor openai — os controles nao tem equivalente 1:1. "
                "A medicao entre provedores nao e comparavel por esses campos."
            )
            self._avisou_controles = True

    def _formato(self, nome_schema: str, schema: dict) -> dict:
        """`text.format` com o schema em modo strict."""
        return {
            "format": {
                "type": "json_schema",
                "name": nome_schema,
                "strict": True,
                "schema": schema_para_openai(schema),
            }
        }

    def montar_corpo(self, system_prompt: str, lote: list[dict]) -> dict:
        """Corpo do POST. Separado para o dublê poder conferi-lo sem rede."""
        return {
            "model": self.modelo,
            "input": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": INSTRUCAO_USUARIO
                    + json.dumps(lote, ensure_ascii=False),
                },
            ],
            "text": self._formato("apontamentos", SCHEMA_APONTAMENTOS),
            "max_output_tokens": MAX_TOKENS_IA,
        }

    def revisar_lote(
        self, system_prompt: str, lote: list[dict], numero_lote: int
    ) -> list[dict]:
        self._avisar_controles()
        contexto = f"Lote {numero_lote}"

        resposta = self._http.post(
            self._url(),
            headers=self._cabecalhos(),
            json=self.montar_corpo(system_prompt, lote),
        )
        self._conferir_status(resposta, contexto)
        dados = resposta.json()

        texto = self._texto_da_resposta(dados, contexto)
        apontamentos: list[dict] = json.loads(texto)["apontamentos"]
        self._somar_uso_da_resposta(dados, contexto)

        logger.info(
            "Lote %d: %d fragmentos -> %d apontamentos (openai/%s).",
            numero_lote, len(lote), len(apontamentos), self.modelo,
        )
        return apontamentos

    def montar_corpo_visual(self, system_prompt: str, telas: "list[Tela]") -> dict:
        """
        Corpo da analise visual. A imagem vai como data URI em `input_image`.

        O texto de cada tela acompanha a imagem no MESMO turno, pelo motivo
        registrado em `Tela`: metade dos defeitos visuais so existe na relacao
        entre os dois.
        """
        conteudo: list[dict] = []
        for tela in telas:
            conteudo.append(
                {"type": "input_text", "text": f"Tela: {tela.identificador}"}
            )
            conteudo.append(
                {
                    "type": "input_image",
                    "image_url": (
                        f"data:{tela.mime};base64,"
                        + base64.b64encode(tela.imagem).decode("ascii")
                    ),
                }
            )
            if tela.textos:
                conteudo.append(
                    {
                        "type": "input_text",
                        "text": "Textos desta tela: "
                        + json.dumps(tela.textos, ensure_ascii=False),
                    }
                )

        return {
            "model": self.modelo,
            "input": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": conteudo},
            ],
            "text": self._formato("achados_visuais", SCHEMA_ACHADOS_VISUAIS),
            "max_output_tokens": MAX_TOKENS_IA,
        }

    def analisar_telas(
        self, system_prompt: str, telas: "list[Tela]", numero_lote: int
    ) -> list[dict]:
        validar_telas(telas)
        self._avisar_controles()
        contexto = f"Lote visual {numero_lote}"

        resposta = self._http.post(
            self._url(),
            headers=self._cabecalhos(),
            json=self.montar_corpo_visual(system_prompt, telas),
        )
        self._conferir_status(resposta, contexto)
        dados = resposta.json()

        texto = self._texto_da_resposta(dados, contexto)
        achados: list[dict] = json.loads(texto)["achados"]
        self._somar_uso_da_resposta(dados, contexto)

        logger.info(
            "Lote visual %d: %d telas -> %d achados (openai/%s).",
            numero_lote, len(telas), len(achados), self.modelo,
        )
        return achados

    def responder_json(
        self,
        system_prompt: str,
        pergunta: str,
        schema: dict,
        rotulo: str,
        documento: "Documento | None" = None,
    ) -> dict:
        if documento is not None:
            # Levanta em vez de ignorar o documento: mandar so a pergunta faria
            # a IA "ler" um guia que nunca recebeu e devolver regras inventadas
            # com cara de extracao legitima. O formato de PDF na Responses API
            # nao foi confirmado na documentacao publica em 2026-08-06, e chutar
            # o campo produziria 400 na primeira execucao paga.
            raise NotImplementedError(
                "O provedor openai ainda nao envia documento (PDF). Use "
                "IA_GUIA_PROVEDOR=anthropic ou gemini para a leitura de guia, "
                "ou escolha outro provedor no Cadastro > Qual IA revisa o que."
            )

        self._avisar_controles()
        corpo = {
            "model": self.modelo,
            "input": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": pergunta},
            ],
            "text": self._formato("resposta", schema),
            "max_output_tokens": MAX_TOKENS_IA,
        }
        resposta = self._http.post(
            self._url(), headers=self._cabecalhos(), json=corpo
        )
        self._conferir_status(resposta, rotulo)
        dados = resposta.json()

        texto = self._texto_da_resposta(dados, rotulo)
        self._somar_uso_da_resposta(dados, rotulo)
        logger.info("%s: resposta estruturada (openai/%s).", rotulo, self.modelo)
        return json.loads(texto)

    def fechar(self) -> None:
        fechar = getattr(self._http, "close", None)
        if callable(fechar):
            fechar()


_FABRICAS: dict[str, type[ProvedorIA]] = {
    "anthropic": ProvedorAnthropic,
    "gemini": ProvedorGemini,
    "openai": ProvedorOpenAI,
}


def provedores_conhecidos() -> tuple[str, ...]:
    """
    Nomes de provedor que a fabrica sabe construir, em ordem estavel.

    Existe para a tela de configuracao (CFG-1) oferecer exatamente o que o
    sistema aceita, em vez de repetir a lista num `<select>` que envelheceria
    sozinho — foi o que aconteceu com as abas de entrada, e por isso
    `testar_visual` compara as abas com `_EXTENSOES_ACEITAS`.
    """
    return tuple(sorted(_FABRICAS))


def criar_provedor(
    provedor: str | None = None, modelo: str | None = None, **extras: Any
) -> ProvedorIA:
    """
    Constroi o provedor de texto ativo.

    Falha ALTO e cedo em provedor desconhecido: um `IA_TEXTO_PROVEDOR=gemni`
    com fallback silencioso para a Anthropic mandaria conteudo de cliente para
    um fornecedor diferente do que o time acredita ter configurado — que e
    exatamente o risco que o RF-052 §3.3 manda evitar.
    """
    nome = (provedor or provedor_configurado()).strip().lower()
    fabrica = _FABRICAS.get(nome)
    if fabrica is None:
        conhecidos = ", ".join(sorted(_FABRICAS))
        raise ErroProcessamento(
            f"IA_TEXTO_PROVEDOR='{nome}' nao e um provedor conhecido "
            f"(disponiveis: {conhecidos})."
        )

    escolhido = (modelo or modelo_configurado(nome)).strip()
    if not escolhido:
        raise ErroProcessamento(
            f"Nenhum modelo definido para o provedor '{nome}'. "
            "Defina IA_TEXTO_MODELO."
        )

    # Cruzamento provedor x modelo (2026-08-06). Recusar aqui e o unico ponto
    # que serve aos TRES caminhos de IA — texto, visual e guia resolvem nome e
    # modelo por conta propria, mas todos constroem por esta fabrica.
    # A frase "pertence ao provedor" e catalogada em `app/core/erros.py`: sem
    # isso a recusa viraria 500 no caminho de guia, que responde a um clique.
    dono = provedor_dono_do_modelo(escolhido)
    if dono is not None and dono != nome:
        raise ErroProcessamento(
            f"O modelo '{escolhido}' pertence ao provedor '{dono}', mas o "
            f"provedor configurado e '{nome}'. Trocar de provedor exige "
            f"trocar o modelo junto: ajuste IA_TEXTO_MODELO (ou "
            f"IA_VISUAL_MODELO / IA_GUIA_MODELO) no arquivo .env e reinicie a "
            f"API e o worker. Modelo padrao de '{nome}': "
            f"{MODELOS_PADRAO.get(nome, '(nenhum)')}."
        )

    return fabrica(escolhido, **extras)


def revisar_lote_com_retentativa(
    provedor: ProvedorIA,
    system_prompt: str,
    lote: list[dict],
    numero_lote: int,
    tentativas: int = 3,
) -> list[dict]:
    """
    Executa um lote com retentativa para falhas de STREAM/conexao.

    Por que uma camada propria de retentativa, se o SDK ja retenta:
        o SDK retenta a REQUISICAO (429, 5xx, falha de conexao antes da
        resposta). Mas quando o servidor responde 200 e a conexao morre no
        meio do corpo — `RemoteProtocolError: incomplete chunked read` — a
        resposta ja comecou e o SDK nao retenta.

    Isso foi observado em execucao real: um lote instavel derrubou a revisao
    inteira, descartando o resultado dos outros oito lotes ja pagos. Com
    varias chamadas em paralelo, a chance de um stream instavel e concreta.

    Para provedor sem SDK (Gemini), esta camada e a UNICA retentativa que
    existe — inclui os HTTP transientes via `ErroTransienteIA`.

    A retentativa e segura: a chamada nao tem efeito colateral, e repetir o
    mesmo lote apenas repete a analise.
    """
    ultimo_erro: Exception | None = None
    for tentativa in range(1, tentativas + 1):
        try:
            return provedor.revisar_lote(system_prompt, lote, numero_lote)
        except provedor.ERROS_TRANSIENTES as e:
            ultimo_erro = e
            if tentativa == tentativas:
                break
            espera = 2 ** tentativa  # 2s, 4s
            logger.warning(
                "Lote %d: falha de conexao (%s). Tentativa %d de %d; "
                "repetindo em %ds.",
                numero_lote, type(e).__name__, tentativa, tentativas, espera,
            )
            time.sleep(espera)

    raise ErroProcessamento(
        f"Lote {numero_lote}: falha de conexao com a API apos {tentativas} "
        f"tentativas ({type(ultimo_erro).__name__})."
    ) from ultimo_erro
