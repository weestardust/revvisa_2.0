"""
scripts/testar_ia.py
====================

Testa a camada de provedor de IA para texto (P7.1 / RF-052) — custo zero,
SEM chamar a API de nenhum fornecedor.

    python -m scripts.testar_ia

Como roda sem gastar credito
----------------------------
`ProvedorAnthropic` recebe o client do SDK por parametro e `ProvedorGemini`
recebe o cliente HTTP por parametro. Aqui passamos DUBLES que registram o que
receberam e devolvem respostas fabricadas no mesmo formato das APIs reais.
Assim a montagem da requisicao, os guardas de resposta, a traducao de schema e
a retentativa sao exercitados de verdade — a unica coisa que nao acontece e a
cobranca. Mesma disciplina de `scripts/testar_guias.py`.

O que este teste protege
------------------------
1. **Que a Anthropic continua recebendo EXATAMENTE a mesma requisicao de antes
   do P7.1.** A refatoracao move o codigo que gasta dinheiro e produz a base de
   medicao do projeto (US$ 1,25 / 11 min / 821 textos). Se um campo mudar de
   valor sem ninguem notar, todo o historico deixa de ser comparavel — o mesmo
   motivo pelo qual o system prompt e travado byte a byte em `testar_regras.py`.
2. **Que provedor desconhecido falha alto.** Um `IA_TEXTO_PROVEDOR` com erro de
   digitacao caindo em silencio na Anthropic mandaria conteudo de cliente para
   um fornecedor diferente do que o time acredita ter configurado (v1.7 §3.3).
3. **Que o adaptador do Gemini nao repete os erros ja observados ao vivo em
   2026-07-29**: HTTP 503 por demanda alta precisa ser retentado, e HTTP 404 de
   modelo nao liberado precisa falhar com mensagem util.
4. **Que erro de negocio nao e retentado.** Retentar uma recusa custaria tres
   chamadas pagas para o mesmo resultado.

O que ele NAO cobre (e por que)
-------------------------------
O adaptador do Gemini nunca foi exercitado contra a API real — chamada paga so
acontece por pedido explicito do responsavel (ver `CLAUDE.md`). Estes testes
provam que o corpo montado corresponde ao contrato documentado da API, nao que
a API o aceita. A primeira execucao real segue sendo validacao pendente.
"""

import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.erros import (  # noqa: E402
    ErroProcessamento,
    classificar_erro_de_ia,
)
from app.db.models import (  # noqa: E402
    CategoriaApontamento,
    SeveridadeApontamento,
)
from app.services import ia  # noqa: E402

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            print(f"          {detalhe}")
    return condicao


def secao(titulo: str) -> None:
    print(f"\n--- {titulo} " + "-" * max(0, 62 - len(titulo)))


# ---------------------------------------------------------------------------
# Dublês
# ---------------------------------------------------------------------------
RESPOSTA_APONTAMENTOS = {
    "apontamentos": [
        {
            "arquivo": "index.html",
            "trecho_original": "Bem vindo",
            "sugestao": "Bem-vindo",
            "justificativa": "Hifen obrigatorio.",
            "categoria": CategoriaApontamento.ORTOGRAFIA.value,
            "severidade": SeveridadeApontamento.MEDIA.value,
            "objetivo": True,
            "regra_origem": "",
        }
    ]
}


class _BlocoTexto:
    type = "text"

    def __init__(self, texto: str) -> None:
        self.text = texto


class _Uso:
    input_tokens = 1234
    output_tokens = 567
    cache_read_input_tokens = 890


class _RespostaAnthropic:
    def __init__(self, texto: str, stop_reason: str = "end_turn") -> None:
        self.content = [_BlocoTexto(texto)]
        self.stop_reason = stop_reason
        self.usage = _Uso()


class _Stream:
    def __init__(self, resposta: _RespostaAnthropic) -> None:
        self._resposta = resposta

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def get_final_message(self):
        return self._resposta


class ClienteAnthropicFalso:
    """Registra os kwargs recebidos e devolve a resposta combinada."""

    def __init__(self, texto: str | None = None, stop_reason: str = "end_turn"):
        self._texto = texto if texto is not None else json.dumps(RESPOSTA_APONTAMENTOS)
        self._stop = stop_reason
        self.chamadas: list[dict] = []
        self.fechado = False
        self.messages = self

    def stream(self, **kwargs):
        self.chamadas.append(kwargs)
        return _Stream(_RespostaAnthropic(self._texto, self._stop))

    def close(self):
        self.fechado = True


class _RespostaHTTP:
    def __init__(self, status: int, corpo: dict | None = None):
        self.status_code = status
        self._corpo = corpo or {}

    def json(self):
        return self._corpo


class ClienteHTTPFalso:
    """Dublê de `httpx.Client` — guarda url/headers/json de cada POST."""

    def __init__(self, respostas: list[_RespostaHTTP]):
        self._respostas = list(respostas)
        self.chamadas: list[dict] = []
        self.fechado = False

    def post(self, url, headers=None, json=None):  # noqa: A002
        self.chamadas.append({"url": url, "headers": headers or {}, "json": json})
        return self._respostas.pop(0) if self._respostas else _RespostaHTTP(200, {})

    def close(self):
        self.fechado = True


def resposta_gemini_ok(texto: str | None = None, motivo: str = "STOP") -> _RespostaHTTP:
    return _RespostaHTTP(
        200,
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": texto if texto is not None
                             else json.dumps(RESPOSTA_APONTAMENTOS)}
                        ]
                    },
                    "finishReason": motivo,
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 10,
                "candidatesTokenCount": 20,
                "cachedContentTokenCount": 0,
            },
        },
    )


LOTE = [{"id": 1, "arquivo": "index.html", "texto": "Bem vindo à área"}]
PROMPT = "SYSTEM PROMPT DE TESTE"


def sem_env(*nomes: str):
    """Remove variaveis do ambiente e devolve o que havia, para restaurar."""
    antes = {n: os.environ.pop(n, None) for n in nomes}
    return antes


def restaurar(antes: dict) -> None:
    for nome, valor in antes.items():
        if valor is None:
            os.environ.pop(nome, None)
        else:
            os.environ[nome] = valor


# ---------------------------------------------------------------------------
# 1. Fabrica e configuracao
# ---------------------------------------------------------------------------
def teste_fabrica() -> None:
    secao("1. Fabrica: provedor e modelo por configuracao")

    antes = sem_env("IA_TEXTO_PROVEDOR", "IA_TEXTO_MODELO", "ANTHROPIC_MODEL")
    try:
        checar(ia.provedor_configurado() == "anthropic",
               "sem configuracao, o provedor de texto e anthropic",
               f"veio {ia.provedor_configurado()!r}")
        checar(ia.modelo_configurado("anthropic") == "claude-opus-5",
               "modelo padrao da anthropic e o default historico claude-opus-5")
        checar(ia.modelo_configurado("gemini") == "gemini-3.5-flash",
               "modelo padrao do gemini e um id estavel (nao -preview)")

        # Compatibilidade: quem ja tinha ANTHROPIC_MODEL no .env nao muda de
        # modelo por causa do P7.1.
        os.environ["ANTHROPIC_MODEL"] = "claude-sonnet-5"
        checar(ia.modelo_configurado("anthropic") == "claude-sonnet-5",
               "ANTHROPIC_MODEL existente continua valendo (compatibilidade)")
        checar(ia.modelo_configurado("gemini") == "gemini-3.5-flash",
               "ANTHROPIC_MODEL NAO contamina o modelo do gemini")

        os.environ["IA_TEXTO_MODELO"] = "gemini-3.6-flash"
        checar(ia.modelo_configurado("gemini") == "gemini-3.6-flash",
               "IA_TEXTO_MODELO tem precedencia sobre o default")
        checar(ia.modelo_configurado("anthropic") == "gemini-3.6-flash",
               "IA_TEXTO_MODELO tem precedencia tambem sobre ANTHROPIC_MODEL")
        os.environ.pop("IA_TEXTO_MODELO")

        # `modelo_anthropic_direto` serve ao caminho de guias (RF-011), que NAO
        # acompanha a troca de provedor de texto.
        os.environ["IA_TEXTO_MODELO"] = "gemini-3.5-flash"
        checar(ia.modelo_anthropic_direto() == "claude-sonnet-5",
               "leitura de guia (RF-011) segue na Claude mesmo com texto no gemini")
        os.environ.pop("IA_TEXTO_MODELO")

        cliente = ClienteAnthropicFalso()
        p = ia.criar_provedor("anthropic", client=cliente)
        checar(isinstance(p, ia.ProvedorAnthropic) and p.nome == "anthropic",
               "criar_provedor('anthropic') devolve o provedor da Anthropic")

        g = ia.criar_provedor("gemini", cliente_http=ClienteHTTPFalso([]), chave="x")
        checar(isinstance(g, ia.ProvedorGemini) and g.nome == "gemini",
               "criar_provedor('gemini') devolve o provedor do Gemini")

        try:
            ia.criar_provedor("gemni")  # erro de digitacao proposital
            checar(False, "provedor desconhecido e recusado (nao cai na Anthropic)")
        except ErroProcessamento as e:
            checar("gemni" in str(e) and "anthropic" in str(e),
                   "provedor desconhecido e recusado, com os validos na mensagem",
                   str(e))

        try:
            ia.criar_provedor("anthropic", modelo="   ", client=cliente)
            checar(False, "modelo vazio e recusado")
        except ErroProcessamento as e:
            checar("IA_TEXTO_MODELO" in str(e),
                   "modelo vazio e recusado, apontando a variavel a definir")

        # --- Cruzamento provedor x modelo (2026-08-06) ---------------------
        # Achado em uso real, na revisao #47: o responsavel trocou
        # `IA_TEXTO_PROVEDOR=gemini` por `anthropic` e o `IA_TEXTO_MODELO`
        # ficou `gemini-3.5-flash`. O sistema mandou nome de modelo do Google
        # para a API da Anthropic e levou 404 nos 5 lotes — 0 token, revisao
        # perdida, e nada acusava antes da primeira chamada.
        #
        # Os DOIS sentidos, sempre: uma regra escrita de um lado so ficaria
        # verde deixando passar exatamente o caso simetrico.
        # Os `extras` sao os de cada provedor: se a trava fosse removida, a
        # construcao seguiria adiante e o teste ficaria vermelho na ASSERCAO,
        # nao num TypeError de argumento trocado.
        for provedor_nome, modelo_errado, dono, extras in (
            ("anthropic", "gemini-3.5-flash", "gemini", {"client": cliente}),
            ("gemini", "claude-sonnet-5", "anthropic",
             {"cliente_http": ClienteHTTPFalso([]), "chave": "x"}),
        ):
            try:
                ia.criar_provedor(provedor_nome, modelo=modelo_errado, **extras)
                checar(False,
                       f"'{modelo_errado}' e recusado com provedor "
                       f"'{provedor_nome}'")
            except ErroProcessamento as e:
                checar(dono in str(e) and provedor_nome in str(e),
                       f"'{modelo_errado}' com provedor '{provedor_nome}' e "
                       f"recusado, nomeando os dois lados", str(e))
                checar("MODELO" in str(e),
                       f"'{modelo_errado}': a recusa diz QUAL variavel ajustar")
                # `erros.py` tem de reconhecer a frase: sem isso a recusa vira
                # 500 no caminho de guia, que responde a um clique de botao.
                traduzido = classificar_erro_de_ia(e)
                checar("OUTRO provedor" in traduzido.mensagem,
                       f"'{modelo_errado}': a recusa e catalogada em erros.py "
                       f"(senao viraria 500 na tela)", traduzido.mensagem)
                checar(traduzido.status_http == 502,
                       f"'{modelo_errado}': erro de configuracao devolve 502, "
                       f"nunca 500")

        # O par CERTO passa — a regra nao pode barrar o caminho normal.
        checar(isinstance(
            ia.criar_provedor("anthropic", modelo="claude-sonnet-5",
                              client=cliente), ia.ProvedorAnthropic),
            "o par certo (anthropic + claude-*) continua passando")

        # Nome que a regra NAO conhece passa: uma lista de modelos validos
        # envelheceria e recusaria modelo novo e legitimo — defeito pior, por
        # bloquear trabalho que funciona. Aqui so se afirma o que se sabe.
        checar(ia.provedor_dono_do_modelo("modelo-que-nao-existe") is None,
               "modelo de nome desconhecido nao e atribuido a provedor nenhum")
        checar(isinstance(
            ia.criar_provedor("anthropic", modelo="claude-next-9",
                              client=cliente), ia.ProvedorAnthropic),
            "modelo Claude que ainda nao existe na tabela passa (nao ha lista "
            "fechada de modelos validos)")
        checar(ia.provedor_dono_do_modelo("CLAUDE-Sonnet-5") == "anthropic",
               "a deteccao do dono ignora caixa (o .env e escrito a mao)")
    finally:
        restaurar(antes)


# ---------------------------------------------------------------------------
# 2. Anthropic: requisicao identica a de antes do P7.1
# ---------------------------------------------------------------------------
def teste_requisicao_anthropic() -> None:
    secao("2. Anthropic: requisicao campo a campo (comparabilidade)")

    antes = sem_env("IA_EFFORT", "IA_THINKING")
    try:
        # Os controles sao lidos na importacao do modulo; para testar os dois
        # estados sem reimportar, escrevemos direto nos atributos do modulo.
        ia._IA_EFFORT = ""
        ia._IA_THINKING = ""

        cliente = ClienteAnthropicFalso()
        provedor = ia.ProvedorAnthropic("claude-sonnet-5", client=cliente)
        saida = provedor.revisar_lote(PROMPT, LOTE, 1)

        checar(len(cliente.chamadas) == 1, "uma unica chamada por lote")
        req = cliente.chamadas[0]

        checar(req["model"] == "claude-sonnet-5",
               "campo model vem do provedor, nao de constante global")
        checar(req["max_tokens"] == 64000,
               "max_tokens segue 64000 (valor de antes do P7.1)")

        sistema = req["system"]
        checar(isinstance(sistema, list) and len(sistema) == 1,
               "system e uma lista de um bloco")
        checar(sistema[0]["type"] == "text" and sistema[0]["text"] == PROMPT,
               "o system prompt chega intocado ao provedor")
        checar(sistema[0].get("cache_control") == {"type": "ephemeral"},
               "cache_control ephemeral preservado (desconto de 90% nos lotes 2+)")

        formato = req["output_config"]["format"]
        checar(formato["type"] == "json_schema",
               "structured outputs por json_schema")
        checar(formato["schema"] is ia.SCHEMA_APONTAMENTOS,
               "o schema enviado e o canonico, sem copia divergente")
        checar("effort" not in req["output_config"],
               "sem IA_EFFORT, o campo effort NAO e enviado (padrao do modelo)")
        checar("thinking" not in req,
               "sem IA_THINKING, o campo thinking NAO e enviado")

        conteudo = req["messages"][0]["content"]
        esperado = (
            "Analise os fragmentos a seguir e devolva os apontamentos "
            "no formato especificado.\n\n"
            + json.dumps(LOTE, ensure_ascii=False)
        )
        checar(req["messages"][0]["role"] == "user", "um turno de usuario")
        checar(conteudo == esperado,
               "o turno de usuario sai byte a byte igual ao de antes do P7.1",
               f"{conteudo[:60]!r} != {esperado[:60]!r}")
        checar("à" in conteudo,
               "ensure_ascii=False preservado: acento nao virou escape")

        checar(saida == RESPOSTA_APONTAMENTOS["apontamentos"],
               "a lista de apontamentos e devolvida como veio da API")

        # Agora COM os dois controles definidos.
        ia._IA_EFFORT = "medium"
        ia._IA_THINKING = "adaptive"
        cliente2 = ClienteAnthropicFalso()
        ia.ProvedorAnthropic("claude-sonnet-5", client=cliente2).revisar_lote(
            PROMPT, LOTE, 1
        )
        req2 = cliente2.chamadas[0]
        checar(req2["output_config"].get("effort") == "medium",
               "IA_EFFORT=medium entra em output_config.effort")
        checar(req2.get("thinking") == {"type": "adaptive"},
               "IA_THINKING=adaptive entra em thinking.type")
    finally:
        ia._IA_EFFORT = ""
        ia._IA_THINKING = ""
        restaurar(antes)


def teste_guardas_anthropic() -> None:
    secao("3. Anthropic: guardas de resposta e fechamento (W.4)")

    for motivo, esperado in (("refusal", "recusada"), ("max_tokens", "truncada")):
        cliente = ClienteAnthropicFalso(stop_reason=motivo)
        provedor = ia.ProvedorAnthropic("claude-sonnet-5", client=cliente)
        try:
            provedor.revisar_lote(PROMPT, LOTE, 7)
            checar(False, f"stop_reason={motivo} deveria abortar o lote")
        except ErroProcessamento as e:
            checar(esperado in str(e) and "Lote 7" in str(e),
                   f"stop_reason={motivo} vira ErroProcessamento com o numero do lote",
                   str(e))

    cliente = ClienteAnthropicFalso()
    provedor = ia.ProvedorAnthropic("claude-sonnet-5", client=cliente)
    provedor.fechar()
    checar(cliente.fechado,
           "fechar() fecha o client do SDK (achado W.4 da auditoria)")

    cliente2 = ClienteAnthropicFalso()
    with ia.ProvedorAnthropic("claude-sonnet-5", client=cliente2) as p:
        p.revisar_lote(PROMPT, LOTE, 1)
    checar(cliente2.fechado, "o provedor tambem serve como gerenciador de contexto")


# ---------------------------------------------------------------------------
# 4. Retentativa
# ---------------------------------------------------------------------------
class ProvedorInstavel(ia.ProvedorIA):
    """Falha `quantas` vezes com `erro`, depois responde."""

    nome = "instavel"
    ERROS_TRANSIENTES = (ia.ErroTransienteIA,)

    def __init__(self, quantas: int, erro: type[BaseException] = ia.ErroTransienteIA):
        super().__init__("modelo-de-teste")
        self.restantes = quantas
        self._erro = erro
        self.tentativas = 0

    def revisar_lote(self, system_prompt, lote, numero_lote):
        self.tentativas += 1
        if self.restantes > 0:
            self.restantes -= 1
            raise self._erro("falha simulada")
        return RESPOSTA_APONTAMENTOS["apontamentos"]


def teste_retentativa() -> None:
    secao("4. Retentativa: transiente repete, erro de negocio nao")

    import time as _time

    dormiu: list[float] = []
    original = _time.sleep
    ia.time.sleep = lambda s: dormiu.append(s)  # nao espera de verdade
    try:
        p = ProvedorInstavel(2)
        saida = ia.revisar_lote_com_retentativa(p, PROMPT, LOTE, 3)
        checar(saida == RESPOSTA_APONTAMENTOS["apontamentos"],
               "duas falhas transientes e a terceira tentativa entrega o lote")
        checar(p.tentativas == 3, "foram exatamente 3 tentativas")
        checar(dormiu == [2, 4],
               "espera progressiva de 2s e 4s entre as tentativas",
               f"esperas: {dormiu}")

        dormiu.clear()
        p2 = ProvedorInstavel(99)
        try:
            ia.revisar_lote_com_retentativa(p2, PROMPT, LOTE, 3)
            checar(False, "falha transiente permanente deveria virar ErroProcessamento")
        except ErroProcessamento as e:
            checar("apos 3 tentativas" in str(e) and "Lote 3" in str(e),
                   "falha permanente vira ErroProcessamento apos o teto de tentativas",
                   str(e))
        checar(p2.tentativas == 3, "nao insiste alem do teto de tentativas")

        # Erro de negocio: retentar custaria 3 chamadas pagas pelo mesmo nao.
        p3 = ProvedorInstavel(99, erro=ErroProcessamento)
        try:
            ia.revisar_lote_com_retentativa(p3, PROMPT, LOTE, 4)
            checar(False, "erro de negocio deveria subir de imediato")
        except ErroProcessamento:
            checar(p3.tentativas == 1,
                   "erro de negocio NAO e retentado (nao paga 3x pela mesma recusa)")
    finally:
        ia.time.sleep = original


# ---------------------------------------------------------------------------
# 5. Gemini
# ---------------------------------------------------------------------------
def teste_schema_gemini() -> None:
    secao("5. Gemini: traducao do schema para responseSchema")

    traduzido = ia.schema_para_gemini(ia.SCHEMA_APONTAMENTOS)

    def tem_chave(no, chave) -> bool:
        if isinstance(no, dict):
            return chave in no or any(tem_chave(v, chave) for v in no.values())
        if isinstance(no, list):
            return any(tem_chave(v, chave) for v in no)
        return False

    checar(tem_chave(ia.SCHEMA_APONTAMENTOS, "additionalProperties"),
           "o schema canonico usa additionalProperties (exigencia da Anthropic)")
    checar(not tem_chave(traduzido, "additionalProperties"),
           "a traducao remove additionalProperties em TODOS os niveis "
           "(responseSchema do gemini nao aceita)")

    item = traduzido["properties"]["apontamentos"]["items"]
    checar(item["properties"]["categoria"]["enum"]
           == [c.value for c in CategoriaApontamento],
           "os enums de categoria sobrevivem a traducao (vem do ORM, RF-042)")
    checar(item["properties"]["severidade"]["enum"]
           == [s.value for s in SeveridadeApontamento],
           "os enums de severidade sobrevivem a traducao")
    checar(item["required"] == ia.SCHEMA_APONTAMENTOS["properties"]["apontamentos"]
           ["items"]["required"],
           "a lista de campos obrigatorios sobrevive a traducao")
    checar("description" in item["properties"]["objetivo"],
           "as descricoes sobrevivem (e elas que ensinam o campo objetivo)")
    checar(ia.SCHEMA_APONTAMENTOS is not traduzido
           and tem_chave(ia.SCHEMA_APONTAMENTOS, "additionalProperties"),
           "a traducao nao muta o schema canonico")


def teste_requisicao_gemini() -> None:
    secao("6. Gemini: corpo do POST, URL e cabecalho")

    http = ClienteHTTPFalso([resposta_gemini_ok()])
    provedor = ia.ProvedorGemini("gemini-3.5-flash", cliente_http=http, chave="CHAVE")
    saida = provedor.revisar_lote(PROMPT, LOTE, 2)

    chamada = http.chamadas[0]
    checar(chamada["url"].endswith(
        "/v1beta/models/gemini-3.5-flash:generateContent"),
        "URL usa o endpoint generateContent do modelo configurado",
        chamada["url"])
    checar(chamada["headers"].get("x-goog-api-key") == "CHAVE",
           "a chave vai no cabecalho x-goog-api-key, nunca na URL")
    checar("CHAVE" not in chamada["url"],
           "a chave NAO aparece na URL (que costuma ir para log de acesso)")

    corpo = chamada["json"]
    checar(corpo["systemInstruction"]["parts"][0]["text"] == PROMPT,
           "o system prompt vai em systemInstruction")
    texto = corpo["contents"][0]["parts"][0]["text"]
    checar(texto.startswith("Analise os fragmentos a seguir"),
           "a instrucao de usuario e a MESMA dos dois provedores")
    checar(json.dumps(LOTE, ensure_ascii=False) in texto,
           "o lote vai serializado com acento preservado")
    cfg = corpo["generationConfig"]
    checar(cfg["responseMimeType"] == "application/json",
           "responseMimeType=application/json (saida estruturada)")
    checar(cfg["maxOutputTokens"] == 64000,
           "maxOutputTokens igual ao teto da Anthropic (comparabilidade)")
    checar("additionalProperties" not in json.dumps(cfg["responseSchema"]),
           "o responseSchema enviado e o traduzido")
    checar(saida == RESPOSTA_APONTAMENTOS["apontamentos"],
           "a resposta e parseada de candidates[0].content.parts[].text")

    provedor.fechar()
    checar(http.fechado, "fechar() fecha o cliente HTTP")


def teste_erros_gemini() -> None:
    secao("7. Gemini: erros observados ao vivo e recusas")

    # 503 foi o erro REAL da primeira chamada de teste em 2026-07-29.
    for status in (429, 500, 503):
        http = ClienteHTTPFalso([_RespostaHTTP(status, {})])
        p = ia.ProvedorGemini("gemini-3.5-flash", cliente_http=http, chave="k")
        try:
            p.revisar_lote(PROMPT, LOTE, 1)
            checar(False, f"HTTP {status} deveria ser tratado como transiente")
        except ia.ErroTransienteIA:
            checar(True, f"HTTP {status} vira ErroTransienteIA (vale repetir)")

    checar(ia.ErroTransienteIA in ia.ProvedorGemini.ERROS_TRANSIENTES,
           "ErroTransienteIA esta na lista que a camada de retentativa observa")

    # 404: modelo que aparece em /models mas nao esta liberado para o projeto.
    http = ClienteHTTPFalso([_RespostaHTTP(404, {"error": {"message": "x"}})])
    p = ia.ProvedorGemini("gemini-2.5-flash", cliente_http=http, chave="k")
    try:
        p.revisar_lote(PROMPT, LOTE, 1)
        checar(False, "HTTP 404 deveria virar ErroProvedorIA")
    except ia.ErroProvedorIA as e:
        checar(e.status == 404 and e.provedor == "gemini",
               "HTTP 404 vira ErroProvedorIA com status e provedor")
        checar("gemini-2.5-flash" in str(e),
               "a mensagem diz QUAL modelo foi recusado (erro real de 2026-07-29)")
        checar(not isinstance(e, ia.ErroTransienteIA),
               "404 NAO e retentado: repetir daria o mesmo 404 tres vezes")

    for motivo, esperado in (("MAX_TOKENS", "truncada"), ("SAFETY", "recusada")):
        http = ClienteHTTPFalso([resposta_gemini_ok(motivo=motivo)])
        p = ia.ProvedorGemini("gemini-3.5-flash", cliente_http=http, chave="k")
        try:
            p.revisar_lote(PROMPT, LOTE, 5)
            checar(False, f"finishReason={motivo} deveria abortar o lote")
        except ErroProcessamento as e:
            checar(esperado in str(e),
                   f"finishReason={motivo} vira ErroProcessamento",
                   str(e))

    http = ClienteHTTPFalso([_RespostaHTTP(200, {"promptFeedback": {"blockReason": "X"}})])
    p = ia.ProvedorGemini("gemini-3.5-flash", cliente_http=http, chave="k")
    try:
        p.revisar_lote(PROMPT, LOTE, 1)
        checar(False, "resposta sem candidato deveria abortar")
    except ErroProcessamento as e:
        checar("candidato" in str(e), "resposta sem candidato vira ErroProcessamento")


def teste_vazamento() -> None:
    secao("8. Nenhuma mensagem de erro carrega conteudo de cliente")

    segredo = "TEXTO CONFIDENCIAL DO CURSO DO CLIENTE"
    lote = [{"id": 1, "arquivo": "a.html", "texto": segredo}]

    casos: list[tuple[str, object]] = []

    http = ClienteHTTPFalso([_RespostaHTTP(404, {"error": {"message": segredo}})])
    p = ia.ProvedorGemini("gemini-3.5-flash", cliente_http=http, chave="k")
    try:
        p.revisar_lote(PROMPT, lote, 1)
    except Exception as e:  # noqa: BLE001 — e justamente o que queremos inspecionar
        casos.append(("404 do gemini", e))

    cliente = ClienteAnthropicFalso(stop_reason="refusal")
    try:
        ia.ProvedorAnthropic("m", client=cliente).revisar_lote(PROMPT, lote, 1)
    except Exception as e:  # noqa: BLE001
        casos.append(("refusal da anthropic", e))

    for nome, erro in casos:
        checar(segredo not in str(erro),
               f"a mensagem de {nome} nao repete o texto do curso")


# ---------------------------------------------------------------------------
# 9. Integracao com o worker (analise estatica do fonte)
# ---------------------------------------------------------------------------
def teste_worker() -> None:
    secao("9. Worker: fala com a camada, nao com o SDK")

    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fonte = open(os.path.join(raiz, "app", "worker", "tasks.py"), encoding="utf-8").read()

    checar("anthropic.Anthropic()" not in fonte,
           "tasks.py nao cria mais cliente da Anthropic (a camada faz isso)")
    # Desde o CFG-1 (2026-08-06) o worker NAO chama `criar_provedor()` seco: a
    # configuracao pode vir da tela, entao ele resolve o par com
    # `config_ia.resolver` e PASSA os dois valores. A assercao mudou de forma
    # para exigir mais, nao menos — antes bastava usar a fabrica; agora tem de
    # usar a fabrica E respeitar a configuracao escolhida na plataforma.
    checar("criar_provedor(" in fonte,
           "tasks.py obtem o provedor pela FABRICA (nao pelo SDK)")
    # ATENCAO a quem confiar nesta linha: ela e GREP DE FONTE, e por isso NAO
    # e a trava do CFG-1. Medido por mutacao — apagar a resolucao do bloco de
    # TEXTO deixa esta assercao verde, porque a string continua existindo nos
    # blocos visual e de parecer: a string sobrevive, a leitura nao acontece.
    # Mesmo tropeco da v3.0. Quem trava e a §6 do `testar_e2e`, que grava a
    # configuracao e captura o que o worker PEDE a fabrica. Aqui fica o valor
    # menor de documentar a ligacao e pegar a remocao total.
    checar("svc_config_ia.resolver(" in fonte,
           "e resolve provedor/modelo pela configuracao da plataforma "
           "(documental; a trava comportamental e a §6 do testar_e2e)")
    checar("svc_config_ia.TIPO_VISUAL" in fonte and "svc_config_ia.TIPO_TEXTO" in fonte,
           "com tipos SEPARADOS para texto e telas (foi o pedido: um provedor "
           "para cada)")
    checar("revisar_lote_com_retentativa(" in fonte,
           "tasks.py chama a camada de retentativa, nao o provedor cru")
    checar("provedor.fechar()" in fonte and "finally:" in fonte,
           "o provedor e fechado em finally (W.4), inclusive em cancelamento")
    checar("_SCHEMA_APONTAMENTOS" not in fonte,
           "o schema nao ficou duplicado em tasks.py")

    guias = open(os.path.join(raiz, "app", "services", "guias.py"), encoding="utf-8").read()
    checar("from app.worker.tasks import ANTHROPIC_MODEL" not in guias,
           "services/guias.py nao importa mais o modelo do worker")
    # Ate 2026-08-01 a afirmacao aqui era "guias.py pega o MODELO da camada de
    # IA" — e ela passava enquanto o guia ainda montava a requisicao a mao com
    # o SDK da Anthropic. Pegar o modelo da camada nao e o mesmo que passar
    # pela camada, e a diferenca custou caro: era o unico caminho de IA que nao
    # acompanhava a troca de provedor.
    checar("import anthropic" not in guias,
           "services/guias.py NAO fala mais com o SDK da Anthropic direto")
    checar("provedor.responder_json(" in guias,
           "services/guias.py chama a camada de provedor, como o worker")
    checar("config_ia.resolver(" in guias and "TIPO_GUIA" in guias,
           "e escolhe o provedor pela configuracao da plataforma, com tipo "
           "PROPRIO de guia (o `.env` segue como piso, via config_ia)")
    # Sobra UMA importacao de servico para worker: `_RE_DOCX_TEXTO`, a regex de
    # texto de DOCX. E anterior ao P7.1, e de outra natureza (extracao, nao IA)
    # e mexer nela tocaria o caminho verificado do P5.2 sem necessidade. Fica
    # registrada aqui para nao ser confundida com regressao — se alguem
    # resolver mover, este contador cai para zero.
    restantes = guias.count("from app.worker.tasks import")
    checar(restantes == 1,
           "sobra exatamente 1 import legado do worker em guias.py (_RE_DOCX_TEXTO)",
           f"encontrados {restantes}")

    from app.worker import tasks

    checar(hasattr(tasks, "_executar_lotes"),
           "a orquestracao de lotes segue no worker, nao na camada de provedor")
    checar(tasks.ErroProcessamento is ErroProcessamento,
           "tasks.ErroProcessamento continua sendo o mesmo tipo (perfilar.py depende)")


def teste_documento() -> None:
    """
    PDF enviado inteiro, nos dois dialetos (leitura de guia — RF-011).

    Ate 2026-08-01 este caminho nao existia na camada: a extracao de guia
    falava com o SDK da Anthropic diretamente, e por isso era a UNICA
    funcionalidade de IA que nao acompanhava a troca de provedor. Para quem so
    tem credito no Gemini, ela era simplesmente inalcancavel.
    """
    secao("10. Documento (PDF) enviado inteiro, nos dois dialetos")

    pdf = ia.Documento(dados=b"%PDF-1.7 conteudo", mime="application/pdf")
    esperado_b64 = base64.standard_b64encode(b"%PDF-1.7 conteudo").decode("utf-8")
    schema = {"type": "object", "properties": {"x": {"type": "string"}}}

    # --- Anthropic ---
    cliente = ClienteAnthropicFalso(texto='{"x": "ok"}')
    prov = ia.ProvedorAnthropic("claude-opus-5", client=cliente)
    prov.responder_json("SYS", "Extraia as regras.", schema, "guia 1",
                        documento=pdf)
    conteudo = cliente.chamadas[0]["messages"][0]["content"]
    checar(isinstance(conteudo, list) and len(conteudo) == 2,
           "anthropic: o conteudo vira lista de dois blocos com documento")
    checar(conteudo[0]["type"] == "document",
           "anthropic: o PDF vai no bloco `document`")
    checar(conteudo[0]["source"]["media_type"] == "application/pdf",
           "anthropic: media_type application/pdf")
    checar(conteudo[0]["source"]["data"] == esperado_b64,
           "anthropic: os bytes vao em base64")
    checar(conteudo[1] == {"type": "text", "text": "Extraia as regras."},
           "anthropic: a instrucao vem DEPOIS do documento")

    # Sem documento a requisicao tem de continuar EXATAMENTE como era: o
    # parecer andragogico usa o mesmo metodo, e um formato diferente de
    # `content` mudaria a resposta do modelo sem ninguem ter pedido.
    cliente2 = ClienteAnthropicFalso(texto='{"x": "ok"}')
    ia.ProvedorAnthropic("claude-opus-5", client=cliente2).responder_json(
        "SYS", "Pergunta simples.", schema, "parecer")
    checar(cliente2.chamadas[0]["messages"][0]["content"] == "Pergunta simples.",
           "anthropic: SEM documento, `content` continua sendo a string pura")

    # --- Gemini ---
    http = ClienteHTTPFalso([resposta_gemini_ok(texto='{"x": "ok"}')])
    ia.ProvedorGemini("gemini-3.5-flash", cliente_http=http,
                      chave="K").responder_json(
        "SYS", "Extraia as regras.", schema, "guia 1", documento=pdf)
    partes = http.chamadas[0]["json"]["contents"][0]["parts"]
    checar(len(partes) == 2, "gemini: duas partes (arquivo + texto)")
    checar("inline_data" in partes[0],
           "gemini: o PDF vai em `inline_data`, o MESMO campo da imagem — "
           "nao existe bloco `document` neste dialeto")
    checar(partes[0]["inline_data"]["mime_type"] == "application/pdf",
           "gemini: mime_type application/pdf")
    checar(partes[0]["inline_data"]["data"] == esperado_b64,
           "gemini: os bytes vao em base64")
    checar(partes[1] == {"text": "Extraia as regras."},
           "gemini: a instrucao vem DEPOIS do documento (mesma ordem)")

    http2 = ClienteHTTPFalso([resposta_gemini_ok(texto='{"x": "ok"}')])
    ia.ProvedorGemini("gemini-3.5-flash", cliente_http=http2,
                      chave="K").responder_json(
        "SYS", "Pergunta simples.", schema, "parecer")
    checar(http2.chamadas[0]["json"]["contents"][0]["parts"]
           == [{"text": "Pergunta simples."}],
           "gemini: SEM documento, so a parte de texto (nada a mais)")


def teste_roteamento_do_guia() -> None:
    """Qual provedor le o guia de estilo."""
    secao("11. Provedor da leitura de guia (RF-011)")

    guardadas = {k: os.environ.get(k) for k in
                 ("IA_GUIA_PROVEDOR", "IA_GUIA_MODELO",
                  "IA_TEXTO_PROVEDOR", "IA_TEXTO_MODELO", "ANTHROPIC_MODEL")}
    try:
        for k in guardadas:
            os.environ.pop(k, None)

        checar(ia.provedor_guia_configurado() == "anthropic",
               "sem configuracao nenhuma, segue na Anthropic (como antes)")

        # O ponto do pedido de 2026-08-01: trocar o provedor de TEXTO leva a
        # leitura de guia junto. Antes disso, o guia ficava na Anthropic e a
        # funcionalidade era inalcancavel para quem so tem credito no Gemini.
        os.environ["IA_TEXTO_PROVEDOR"] = "gemini"
        checar(ia.provedor_guia_configurado() == "gemini",
               "IA_TEXTO_PROVEDOR=gemini leva a leitura de guia junto")
        checar(ia.modelo_guia_configurado("gemini") == ia.MODELOS_PADRAO["gemini"],
               "e usa o modelo padrao do Gemini, nao um nome de modelo Claude")

        # ANTHROPIC_MODEL nao pode vazar para o outro fornecedor: mandaria um
        # nome de modelo Claude para a API do Google.
        os.environ["ANTHROPIC_MODEL"] = "claude-opus-5"
        checar(ia.modelo_guia_configurado("gemini") != "claude-opus-5",
               "ANTHROPIC_MODEL NAO vaza para o Gemini")
        checar(ia.modelo_guia_configurado("anthropic") == "claude-opus-5",
               "mas continua valendo na Anthropic (compatibilidade)")

        # Override proprio, para o dia em que houver credito nos dois.
        os.environ["IA_GUIA_PROVEDOR"] = "anthropic"
        checar(ia.provedor_guia_configurado() == "anthropic",
               "IA_GUIA_PROVEDOR separa o guia do provedor de texto")
        os.environ["IA_GUIA_MODELO"] = "modelo-x"
        checar(ia.modelo_guia_configurado("anthropic") == "modelo-x",
               "IA_GUIA_MODELO vence tudo")
    finally:
        for k, v in guardadas.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


# ---------------------------------------------------------------------------
# 12. OpenAI: terceiro provedor da camada (2026-08-06)
# ---------------------------------------------------------------------------
def resposta_openai_ok(texto: str | None = None, **extra) -> _RespostaHTTP:
    corpo = {
        "output": [
            # Item de outro tipo ANTES da mensagem, de proposito: a Responses
            # API intercala raciocinio e chamadas de ferramenta, e um leitor que
            # pegasse `output[0]` quebraria no primeiro modelo que pensa.
            {"type": "reasoning", "summary": []},
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {
                        "type": "output_text",
                        "text": texto if texto is not None
                        else json.dumps(RESPOSTA_APONTAMENTOS),
                    }
                ],
            },
        ],
        "usage": {
            "input_tokens": 11,
            "output_tokens": 22,
            "input_tokens_details": {"cached_tokens": 3},
        },
    }
    corpo.update(extra)
    return _RespostaHTTP(200, corpo)


def teste_requisicao_openai() -> None:
    secao("12. OpenAI: a requisicao campo a campo (Responses API)")

    http = ClienteHTTPFalso([resposta_openai_ok()])
    p = ia.ProvedorOpenAI("gpt-5.6-terra", cliente_http=http, chave="sk-teste")
    # `try` em volta: um leitor que assumisse `output[0]` LEVANTA aqui (o dublê
    # põe um item de raciocínio antes da mensagem, como a API faz). Sem isto o
    # script morre com stack em vez de dizer qual verificação quebrou — vermelho
    # nos dois casos, mas só um deles diz o que aconteceu.
    try:
        saida = p.revisar_lote(PROMPT, LOTE, 1)
    except Exception as e:  # noqa: BLE001
        checar(False, "os apontamentos saem da resposta, mesmo com item de "
                      "raciocinio antes", f"{type(e).__name__}: {e}")
        return

    checar(saida == RESPOSTA_APONTAMENTOS["apontamentos"],
           "os apontamentos saem da resposta, mesmo com item de raciocinio antes")

    chamada = http.chamadas[0]
    checar(chamada["url"] == "https://api.openai.com/v1/responses",
           "vai para a Responses API, nao para /chat/completions", chamada["url"])
    checar(chamada["headers"].get("Authorization") == "Bearer sk-teste",
           "a chave vai no header Authorization: Bearer")
    corpo = chamada["json"]
    checar(corpo["model"] == "gpt-5.6-terra", "o modelo vai no corpo")
    checar([m["role"] for m in corpo["input"]] == ["system", "user"],
           "o turno vai em `input` (system + user), nao em `messages`")
    checar(corpo["input"][0]["content"] == PROMPT,
           "o system prompt vai INTEIRO, byte a byte — a comparabilidade entre "
           "provedores depende disto")
    checar(corpo["input"][1]["content"].startswith(ia.INSTRUCAO_USUARIO),
           "e a instrucao de usuario e a MESMA dos outros provedores")

    fmt = corpo["text"]["format"]
    checar(fmt["type"] == "json_schema" and fmt["strict"] is True,
           "o schema vai em `text.format`, em modo strict")
    checar("name" in fmt, "com `name`, que a API exige no modo strict")
    checar(corpo.get("max_output_tokens") == ia.MAX_TOKENS_IA,
           "e o teto de saida e o mesmo dos outros provedores")

    # Consumo: o teto mensal (OPS-1) soma este numero para decidir se bloqueia.
    checar(p.uso.entrada == 11 and p.uso.saida == 22 and p.uso.cache_leitura == 3,
           "o consumo e contabilizado a partir de `usage`",
           f"{p.uso}")


def teste_schema_openai() -> None:
    secao("12b. O schema em modo strict")

    convertido = ia.schema_para_openai(ia.SCHEMA_APONTAMENTOS)
    item = convertido["properties"]["apontamentos"]["items"]
    checar(item["additionalProperties"] is False,
           "todo objeto sai com additionalProperties=false (exigencia do strict)")
    checar(set(item["required"]) == set(item["properties"]),
           "e com TODOS os campos em `required` — a API recusa a requisicao "
           "inteira se faltar um")

    # Idempotencia: os nossos schemas ja nascem compativeis, entao a conversao
    # nao pode mudar nada hoje. Se um dia mudar, e porque alguem acrescentou
    # campo opcional — e a conversao esta ali justamente para isso.
    checar(ia.schema_para_openai(convertido) == convertido,
           "converter duas vezes da o mesmo resultado")

    # O caso que a funcao existe para pegar: campo opcional acrescentado depois.
    frouxo = {
        "type": "object",
        "properties": {"a": {"type": "string"}, "b": {"type": "string"}},
        "required": ["a"],
    }
    ajustado = ia.schema_para_openai(frouxo)
    checar(set(ajustado["required"]) == {"a", "b"}
           and ajustado["additionalProperties"] is False,
           "campo opcional acrescentado depois e corrigido, nao vira 400 na "
           "primeira revisao paga")
    checar(frouxo.get("additionalProperties") is None,
           "e o schema ORIGINAL nao e mutado — e constante de modulo, "
           "compartilhada com os outros provedores")


def teste_erros_openai() -> None:
    secao("12c. OpenAI: o que fazer quando a resposta nao serve")

    # Transiente -> a camada de retentativa repete o MESMO lote.
    for status in (429, 500, 502, 503, 504):
        http = ClienteHTTPFalso([_RespostaHTTP(status, {})])
        p = ia.ProvedorOpenAI("gpt-5.6-terra", cliente_http=http, chave="x")
        try:
            p.revisar_lote(PROMPT, LOTE, 1)
            checar(False, f"HTTP {status} vira erro transiente")
        except ia.ErroTransienteIA:
            checar(True, f"HTTP {status} vira erro transiente (vale repetir)")
        except Exception as e:
            checar(False, f"HTTP {status} vira erro transiente", repr(e))

    # 404 (modelo inexistente) NAO e transiente: repetir 3x nao conserta.
    http = ClienteHTTPFalso([_RespostaHTTP(404, {})])
    p = ia.ProvedorOpenAI("gpt-nao-existe", cliente_http=http, chave="x")
    try:
        p.revisar_lote(PROMPT, LOTE, 1)
        checar(False, "HTTP 404 nao e transiente")
    except ia.ErroProvedorIA as e:
        checar(e.status == 404 and e.provedor == "openai",
               "HTTP 404 vira ErroProvedorIA (nao adianta repetir)")
        checar("gpt-nao-existe" in str(e) and "modelo" in str(e).lower(),
               "e a mensagem diz QUAL modelo o fornecedor recusou", str(e))
        checar("openai" in classificar_erro_de_ia(e).mensagem.lower()
               or "modelo" in classificar_erro_de_ia(e).mensagem.lower(),
               "e `erros.py` traduz isso para quem clicou",
               classificar_erro_de_ia(e).mensagem)

    # Resposta truncada tem acao propria, diferente de "sem texto".
    http = ClienteHTTPFalso([_RespostaHTTP(200, {
        "output": [], "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
    })])
    p = ia.ProvedorOpenAI("gpt-5.6-terra", cliente_http=http, chave="x")
    try:
        p.revisar_lote(PROMPT, LOTE, 1)
        checar(False, "resposta truncada e recusada")
    except ErroProcessamento as e:
        checar("IA_TAMANHO_LOTE" in str(e),
               "resposta truncada diz o que ajustar, nao so que falhou", str(e))

    # Sem `usage`: o consumo fica zero, e isso PRECISA aparecer no log — e o
    # numero que o teto mensal soma.
    http = ClienteHTTPFalso([_RespostaHTTP(200, {
        "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(RESPOSTA_APONTAMENTOS)}]}],
    })])
    p = ia.ProvedorOpenAI("gpt-5.6-terra", cliente_http=http, chave="x")
    p.revisar_lote(PROMPT, LOTE, 1)
    checar(p.uso.entrada == 0 and p.uso.saida == 0,
           "sem `usage`, o consumo fica zero (e o log avisa) — nao inventa numero")


def teste_openai_na_camada() -> None:
    secao("12d. OpenAI integrada a camada, sem caso especial")

    checar("openai" in ia.provedores_conhecidos(),
           "a fabrica conhece o provedor — e a tela do CFG-1 o oferece sozinha")
    p = ia.criar_provedor("openai", modelo="gpt-5.6-terra",
                          cliente_http=ClienteHTTPFalso([]), chave="x")
    checar(isinstance(p, ia.ProvedorOpenAI), "criar_provedor('openai') funciona")

    # MOD-1 vale para o provedor novo, nos dois sentidos. Os `extras` sao os de
    # cada provedor: passar os de todos juntos faria a construcao explodir com
    # TypeError se a trava fosse removida, e o teste ficaria vermelho pelo
    # motivo errado (foi o que a mutacao mostrou).
    extras_de = {
        "openai": {"cliente_http": ClienteHTTPFalso([]), "chave": "x"},
        "gemini": {"cliente_http": ClienteHTTPFalso([]), "chave": "x"},
        "anthropic": {"client": ClienteAnthropicFalso()},
    }
    for provedor, modelo, dono in (
        ("openai", "claude-sonnet-5", "anthropic"),
        ("openai", "gemini-3.5-flash", "gemini"),
        ("anthropic", "gpt-5.6-terra", "openai"),
        ("gemini", "gpt-5.6-luna", "openai"),
    ):
        try:
            ia.criar_provedor(provedor, modelo=modelo, **extras_de[provedor])
            checar(False, f"MOD-1 vale para openai: '{modelo}' com "
                          f"'{provedor}' e recusado nomeando os dois lados",
                   "a construcao foi aceita")
        except ErroProcessamento as e:
            checar(dono in str(e) and provedor in str(e),
                   f"MOD-1 vale para openai: '{modelo}' com '{provedor}' "
                   f"e recusado nomeando os dois lados", str(e))

    checar(ia.provedor_dono_do_modelo("gpt-5.6-sol") == "openai",
           "o dono de `gpt-*` e a openai")
    checar(ia.provedor_dono_do_modelo("o-alguma-coisa") is None,
           "e prefixo de uma letra NAO entra: casaria com nome de qualquer "
           "fornecedor futuro")

    # Credencial e teto: os dois sao genericos por provedor, e o openai entra
    # sem tocar em nenhum dos dois modulos.
    from app.services import config_ia, custos
    checar(config_ia.variavel_de_chave("openai") == "OPENAI_API_KEY",
           "a tela sabe QUAL variavel cobrar quando falta credencial")
    antes = os.environ.get("IA_TETO_USD_OPENAI")
    os.environ["IA_TETO_USD_OPENAI"] = "40"
    try:
        checar(custos.teto_do_provedor("openai") == 40.0,
               "e o teto mensal do OPS-1 funciona para o provedor novo "
               "sem tocar em custos.py")
    finally:
        if antes is None:
            os.environ.pop("IA_TETO_USD_OPENAI", None)
        else:
            os.environ["IA_TETO_USD_OPENAI"] = antes


def teste_openai_guia_recusa() -> None:
    secao("12e. Leitura de guia: recusa explicita, nunca silenciosa")

    http = ClienteHTTPFalso([resposta_openai_ok(texto='{"ok": true}')])
    p = ia.ProvedorOpenAI("gpt-5.6-terra", cliente_http=http, chave="x")

    # Sem documento, `responder_json` funciona normalmente (parecer, etc).
    saida = p.responder_json("sys", "pergunta", {"type": "object",
                                                 "properties": {"ok": {"type": "boolean"}}},
                             "rotulo")
    checar(saida == {"ok": True}, "responder_json sem documento funciona")

    # Com documento, LEVANTA. Ignorar o PDF faria a IA "ler" um guia que nunca
    # recebeu e devolver regras inventadas com cara de extracao legitima.
    doc = ia.Documento(dados=b"%PDF-1.4", mime="application/pdf")
    try:
        p.responder_json("sys", "p", {"type": "object", "properties": {}},
                         "guia 1", documento=doc)
        checar(False, "com documento, RECUSA explicita — a alternativa seria a "
                      "IA inventar regras a partir de um guia que nunca recebeu",
               "a chamada foi aceita e o PDF foi IGNORADO em silencio")
    except NotImplementedError as e:
        checar("documento" in str(e).lower() or "pdf" in str(e).lower(),
               "com documento, RECUSA explicita — a alternativa seria a IA "
               "inventar regras a partir de um guia que nunca recebeu",
               str(e))
        checar("anthropic" in str(e) or "gemini" in str(e),
               "e a mensagem diz qual provedor usar no lugar", str(e))
    except Exception as e:  # noqa: BLE001
        checar(False, "com documento, a recusa e NotImplementedError (e nao "
                      "um erro qualquer que a tela nao sabe traduzir)",
               f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# 13. M18: a retentativa e SIMETRICA entre os tres provedores
# ---------------------------------------------------------------------------
class ClienteAnthropicQueRecusa:
    """`messages.stream` levanta APIStatusError com o status pedido."""

    def __init__(self, status: int):
        import httpx as mod_httpx

        self._status = status
        self._httpx = mod_httpx
        self.chamadas = 0
        self.fechado = False
        self.messages = self

    def stream(self, **kwargs):
        import anthropic as mod_anthropic

        self.chamadas += 1
        resposta = self._httpx.Response(
            self._status,
            request=self._httpx.Request(
                "POST", "https://api.anthropic.com/v1/messages"
            ),
        )
        raise mod_anthropic.APIStatusError(
            f"HTTP {self._status} simulado pelo teste",
            response=resposta,
            body=None,
        )

    def close(self):
        self.fechado = True


def teste_retentativa_anthropic() -> None:
    """
    M18 (2026-08-15). A assimetria medida antes da correcao: Gemini e OpenAI
    traduziam 429/500/502/503/504 em `ErroTransienteIA` (a camada de
    retentativa repete o lote com backoff), e a Anthropic NAO — esses status
    ficavam por conta do retry interno do SDK e, esgotado ele, o lote morria
    de vez. O mesmo pico de 503 era repetido num provedor e definitivo no
    outro, e ninguem escolheu isso.
    """
    secao("13. M18: status transiente da Anthropic repete, como nos outros dois")

    import anthropic as mod_anthropic

    # Cada status transiente vira ErroTransienteIA — o MESMO mecanismo (e o
    # mesmo conjunto de status) do Gemini e da OpenAI. O `except` do status
    # cru existe porque tirar UM numero do conjunto derrubava o script em
    # traceback ANTES da checagem de simetria logo abaixo — mutacao acusada
    # so pelo exit code, sem nenhuma linha dizendo o que quebrou.
    for status in (429, 500, 502, 503, 504):
        cliente = ClienteAnthropicQueRecusa(status)
        provedor = ia.ProvedorAnthropic("claude-sonnet-5", client=cliente)
        try:
            provedor.revisar_lote(PROMPT, LOTE, 9)
            checar(False, f"HTTP {status} deveria virar ErroTransienteIA")
        except ia.ErroTransienteIA as e:
            checar(str(status) in str(e) and "Lote 9" in str(e),
                   f"HTTP {status} vira ErroTransienteIA (repetivel), com o "
                   "numero do lote", str(e))
        except mod_anthropic.APIStatusError:
            checar(False,
                   f"HTTP {status} vira ErroTransienteIA (repetivel), com o "
                   "numero do lote",
                   f"subiu cru — o {status} saiu de _STATUS_TRANSIENTES?")

    checar(ia.ErroTransienteIA in ia.ProvedorAnthropic.ERROS_TRANSIENTES,
           "ErroTransienteIA esta na lista que a camada de retentativa "
           "observa — a assimetria era exatamente esta linha")
    checar(ia.ProvedorAnthropic._STATUS_TRANSIENTES
           == ia.ProvedorGemini._STATUS_TRANSIENTES
           == ia.ProvedorOpenAI._STATUS_TRANSIENTES,
           "os tres provedores usam o MESMO conjunto de status transientes: "
           "a simetria e o ponto, e tres listas divergiriam em silencio")

    # Status NAO transiente sobe cru: 400 e a conta sem credito ou o schema
    # recusado — repetir pagaria tres vezes pela mesma recusa certa.
    cliente_400 = ClienteAnthropicQueRecusa(400)
    provedor = ia.ProvedorAnthropic("claude-sonnet-5", client=cliente_400)
    try:
        provedor.revisar_lote(PROMPT, LOTE, 9)
        checar(False, "HTTP 400 deveria subir cru (APIStatusError)")
    except ia.ErroTransienteIA:
        checar(False, "HTTP 400 deveria subir cru (APIStatusError)",
               "virou transiente — a revisao pagaria 3x pela mesma recusa")
    except mod_anthropic.APIStatusError:
        checar(cliente_400.chamadas == 1,
               "HTTP 400 (credito, chave, schema) sobe cru e sem repeticao")

    # De ponta a ponta: com 503 persistente, a camada repete o lote 3 vezes
    # antes de desistir — antes do M18 era UMA chamada e lote perdido.
    import time as _time

    dormiu: list[float] = []
    original_sleep = _time.sleep
    ia.time.sleep = lambda s: dormiu.append(s)
    try:
        cliente_503 = ClienteAnthropicQueRecusa(503)
        provedor = ia.ProvedorAnthropic("claude-sonnet-5", client=cliente_503)
        try:
            ia.revisar_lote_com_retentativa(provedor, PROMPT, LOTE, 9)
            checar(False, "503 persistente vira ErroProcessamento no teto")
        except ErroProcessamento:
            checar(cliente_503.chamadas == 3,
                   "o lote com 503 e tentado 3 vezes pela camada (antes do "
                   "M18: 1 chamada e lote perdido)",
                   f"chamadas={cliente_503.chamadas}")
        except ia.ErroTransienteIA:
            # E o que acontece se ErroTransienteIA sair de ERROS_TRANSIENTES:
            # a camada nao o reconhece, ele atravessa sem nenhuma repeticao, e
            # um teste sem este ramo morreria em traceback em vez de explicar.
            checar(False,
                   "o lote com 503 e tentado 3 vezes pela camada (antes do "
                   "M18: 1 chamada e lote perdido)",
                   "ErroTransienteIA atravessou a camada sem ser retentado — "
                   "ele saiu de ProvedorAnthropic.ERROS_TRANSIENTES?")
        checar(dormiu == [2, 4],
               "com o backoff progressivo de sempre (2s, 4s)",
               f"esperas: {dormiu}")
    finally:
        ia.time.sleep = original_sleep


# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 70)
    print("TESTE DA CAMADA DE PROVEDOR DE IA (P7.1 / RF-052) — CUSTO ZERO")
    print("=" * 70)

    teste_fabrica()
    teste_requisicao_anthropic()
    teste_guardas_anthropic()
    teste_retentativa()
    teste_schema_gemini()
    teste_requisicao_gemini()
    teste_erros_gemini()
    teste_vazamento()
    teste_worker()
    teste_documento()
    teste_roteamento_do_guia()
    teste_requisicao_openai()
    teste_schema_openai()
    teste_erros_openai()
    teste_openai_na_camada()
    teste_openai_guia_recusa()
    teste_retentativa_anthropic()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{len(_falhas)} VERIFICACAO(OES) FALHARAM de {_ok + len(_falhas)}:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1

    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    print()
    print("Nenhuma chamada paga foi feita. Os adaptadores do Gemini e da OpenAI")
    print("foram verificados contra o contrato DOCUMENTADO da API, nao contra a")
    print("API real. Para a OpenAI, o unico campo que a documentacao publica nao")
    print("mostrou por extenso foi o bloco `usage`: se ele vier com outro nome, o")
    print("consumo sai ZERO e o log avisa (verificado na secao 12c). A primeira")
    print("execucao real segue pendente, por decisao de custo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
