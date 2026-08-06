"""
Excecoes de dominio compartilhadas entre worker e servicos.

Por que este modulo existe (P7.1 / RF-052):
    `ErroProcessamento` e `RevisaoCancelada` nasceram dentro de
    `app/worker/tasks.py`, quando so o worker as levantava. A camada de
    provedor de IA (`app/services/ia.py`) precisa levantar as MESMAS
    excecoes — e o que garante que o tratamento de erro do worker continue
    valendo palavra por palavra depois da extracao. Importar `tasks` de
    dentro de `services` criaria import circular (`tasks` ja importa
    `services.ancoragem`), entao as classes desceram para ca.

    `tasks.py` continua exportando os dois nomes (`from app.core.erros
    import ...`), de modo que todo `from app.worker.tasks import
    ErroProcessamento` existente — por exemplo em `scripts/perfilar.py` —
    segue funcionando sem alteracao.
"""


class ErroProcessamento(Exception):
    """Erro de negocio na validacao/extracao — mensagem segura para logs."""


class RevisaoCancelada(Exception):
    """
    O usuario pediu o cancelamento e a tarefa parou por conta propria.

    Nao e erro: e desfecho pedido. Fica separado de ErroProcessamento para que
    o log nao registre falha e o status no banco nao seja sobrescrito — quem
    definiu o estado foi o endpoint de cancelamento.
    """


class ErroFornecedorIA(Exception):
    """
    O fornecedor de IA recusou ou nao respondeu a chamada.

    Por que existe (achado de 2026-08-01, encontrado do jeito mais caro: o
    responsavel enviou um guia de estilo, mandou extrair e a TELA NAO DISSE
    NADA):
        A causa real era mundana — a conta da Anthropic estava sem credito, e
        a API devolveu 400 com essa frase exata. O servico gravava `Falha` na
        coluna `erro` do guia e RE-LEVANTAVA a excecao crua; o FastAPI, sem
        handler, transformava isso em `500 Internal Server Error` com corpo
        `{"detail":"Internal Server Error"}`. A explicacao existia em dois
        lugares (banco e log do servidor) e em nenhum deles quem clicou olha.

        Ficar sem credito, chave errada e limite de taxa NAO sao defeito
        nosso: sao condicoes operacionais previsiveis de depender de um
        terceiro. 500 e a resposta errada para elas — diz "o sistema quebrou"
        quando o certo e "o fornecedor recusou, e por este motivo".

    `status_http` viaja junto porque a distincao importa para quem le: 429
    pede esperar, 502 pede olhar a conta, 413 pede arquivo menor.
    """

    def __init__(self, mensagem: str, status_http: int = 502,
                 original: str = "") -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http
        # Texto cru do fornecedor. Vai para o log e para a coluna `erro`, nunca
        # sozinho para a tela: e em ingles e cita conceitos da conta de API.
        self.original = original


# Trechos que identificam cada situacao na resposta do fornecedor, com a
# mensagem que o usuario recebe. A busca e por SUBSTRING em minusculas sobre
# `type(e).__name__ + str(e)`, porque os dois SDKs sinalizam de formas
# diferentes: a Anthropic manda `BadRequestError` com a frase no corpo, o
# Gemini manda `ResourceExhausted`/`PermissionDenied` no nome da classe.
#
# A ORDEM IMPORTA: "quota" aparece tanto em falta de credito quanto em limite
# de taxa, entao o caso mais especifico vem primeiro.
_SINAIS: tuple[tuple[tuple[str, ...], int, str], ...] = (
    (
        ("credit balance is too low", "insufficient_quota", "insufficient funds",
         "billing", "plans & billing", "payment"),
        502,
        "A conta de IA esta sem credito. O fornecedor recusou a chamada — "
        "nada foi cobrado e nada foi perdido. Recarregue a conta e tente de "
        "novo.",
    ),
    (
        ("authentication_error", "invalid x-api-key", "api key not valid",
         "unauthenticated", "permission_denied", "permissiondenied",
         "invalid api key"),
        502,
        "A chave de API foi recusada pelo fornecedor. Confira a chave no "
        "arquivo .env e reinicie a API.",
    ),
    (
        # Erro de CONFIGURACAO nossa, nao recusa do fornecedor: nome de
        # provedor com erro de digitacao em IA_TEXTO_PROVEDOR/IA_GUIA_PROVEDOR.
        # Vem antes dos demais porque a mensagem cita provedores e poderia
        # casar com outra regra por acaso.
        ("nao e um provedor conhecido",),
        502,
        "O provedor de IA configurado nao existe. Confira "
        "IA_TEXTO_PROVEDOR/IA_GUIA_PROVEDOR no arquivo .env (valores validos: "
        "anthropic, gemini) e reinicie a API e o worker.",
    ),
    (
        # Tambem configuracao nossa, e a chamada nem sai: modelo de um provedor
        # com o outro provedor ligado. Levantado por `ia.criar_provedor` (ver o
        # comentario de `_PREFIXOS_DE_MODELO`). Pelas mesmas razoes de ordem do
        # bloco acima, vem antes das recusas de fornecedor.
        ("pertence ao provedor",),
        502,
        "O modelo de IA configurado e de OUTRO provedor. Trocar de provedor "
        "exige trocar o modelo junto: confira IA_TEXTO_MODELO (e "
        "IA_VISUAL_MODELO / IA_GUIA_MODELO) no arquivo .env e reinicie a API e "
        "o worker. O detalhe tecnico abaixo diz qual modelo e qual provedor.",
    ),
    (
        # Rede para o que a trava acima NAO pega: nome no formato certo e
        # inexistente de fato (`claude-sonnet-6`, modelo aposentado, modelo nao
        # liberado para o projeto). Aqui a chamada saiu e o fornecedor recusou.
        # A Anthropic manda `NotFoundError` com `Error code: 404`; o Gemini,
        # sem SDK, chega como "gemini respondeu HTTP 404 para o modelo X"
        # (`ProvedorGemini._conferir_status`). Deliberadamente sem a marca
        # "404" solta: numero curto casa por acidente em texto de terceiro.
        ("not_found_error", "notfounderror", "error code: 404", "http 404",
         "is not found for api version"),
        502,
        "O modelo de IA configurado nao existe no fornecedor (404). Confira "
        "IA_TEXTO_MODELO (e IA_VISUAL_MODELO / IA_GUIA_MODELO) no arquivo .env "
        "— nome com erro de digitacao, modelo aposentado ou nao liberado para "
        "esta conta — e reinicie a API e o worker.",
    ),
    (
        ("rate_limit", "ratelimit", "resource_exhausted", "resourceexhausted",
         "too many requests", "429"),
        429,
        "O fornecedor de IA limitou a taxa de chamadas. Espere um minuto e "
        "tente de novo — nao ha nada a corrigir no arquivo.",
    ),
    (
        ("request_too_large", "request too large", "payload", "413",
         "exceeds the maximum", "too many pages"),
        413,
        "O documento e grande demais para o fornecedor de IA aceitar numa "
        "chamada. Envie um arquivo menor ou divida o guia em partes.",
    ),
    (
        ("overloaded", "503", "service unavailable", "internalservererror",
         "api_error", "connection", "timeout", "timed out"),
        502,
        "O fornecedor de IA nao respondeu (indisponivel ou tempo esgotado). "
        "Isso costuma passar sozinho — tente de novo em alguns minutos.",
    ),
)


def classificar_erro_de_ia(e: Exception) -> ErroFornecedorIA:
    """
    Traduz a excecao do SDK do fornecedor numa mensagem util em portugues.

    Deliberadamente baseada em TEXTO, e nao em `isinstance`: sao dois SDKs
    (Anthropic e Gemini), com hierarquias proprias, e importar os dois aqui
    acoplaria o modulo de erros a bibliotecas que ele nao usa — e quebraria em
    quem tem so uma delas instalada.

    Consequencia aceita: uma mensagem nova do fornecedor cai no caso generico.
    Isso e degradacao correta — o usuario recebe "o fornecedor recusou" com o
    texto original anexado, que ainda e infinitamente melhor que `500`.
    """
    bruto = f"{type(e).__name__}: {e}"
    agulha = bruto.lower()
    for marcas, status_http, mensagem in _SINAIS:
        if any(m in agulha for m in marcas):
            return ErroFornecedorIA(mensagem, status_http, bruto)
    return ErroFornecedorIA(
        "O fornecedor de IA recusou a chamada. Detalhe tecnico: "
        f"{bruto[:300]}",
        502,
        bruto,
    )
