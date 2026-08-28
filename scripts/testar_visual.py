"""
scripts/testar_visual.py
========================

Testa o adaptador de ANALISE VISUAL (Fase 2) SEM chamar a IA — custo zero,
com dublê dos dois provedores.

    python -m scripts.testar_visual

Por que existe
--------------
Ate a Fase 2, o sistema so sabia mandar TEXTO para a IA. O pipeline lia
`<w:t>`/`<a:t>` e montava uma requisicao exclusivamente textual — nenhuma linha
lia um PNG ou o enviava. Os prints que o cliente ja tinha (um por slide, no
DOCX de traducao do Storyline) eram ignorados no primeiro passo, e o modelo
nunca ficava sabendo que existiam.

Isto verifica o caminho novo: montar a requisicao com imagem nos DOIS dialetos
(bloco `image` na Anthropic, `inline_data` no Gemini), recusar antes de gastar
o que a API rejeitaria, e ler a resposta.

O que NAO se verifica aqui: se a analise e boa. Isso depende do modelo e do
prompt, e so se mede gastando. O que da para garantir de graca e que a
requisicao sai correta e que o erro aparece cedo.
"""

import base64
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.erros import ErroProcessamento  # noqa: E402
from app.services import ia  # noqa: E402
from app.services.custos import Uso as _Uso  # noqa: E402
from app.services.ia import (  # noqa: E402
    INSTRUCAO_VISUAL,
    SCHEMA_ACHADOS_VISUAIS,
    ProvedorAnthropic,
    ProvedorGemini,
    ProvedorIA,
    Tela,
    validar_telas,
)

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


# PNG minimo valido (1x1). Bytes de verdade, para exercitar o base64.
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)

RESPOSTA_ACHADOS = {
    "achados": [
        {
            "tela": "Slide 3 - Capa",
            "onde": "titulo no topo",
            "problema": "Texto cortado na lateral direita",
            "justificativa": "O aluno nao consegue ler a frase inteira.",
            "severidade": "Alta",
        }
    ]
}


# ---------------------------------------------------------------------------
# Dublês
# ---------------------------------------------------------------------------
class _UsoFalso:
    input_tokens = 4200
    output_tokens = 180
    cache_read_input_tokens = 0
    cache_creation_input_tokens = 0


class _BlocoTexto:
    type = "text"

    def __init__(self, texto: str):
        self.text = texto


class _RespostaAnthropic:
    stop_reason = "end_turn"

    def __init__(self, payload: dict):
        self.content = [_BlocoTexto(json.dumps(payload))]
        self.usage = _UsoFalso()


class _StreamFalso:
    def __init__(self, payload: dict):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get_final_message(self):
        return _RespostaAnthropic(self._payload)


class _MessagesFalso:
    def __init__(self, payload: dict):
        self._payload = payload
        self.chamada: dict = {}

    def stream(self, **kwargs):
        self.chamada = kwargs
        return _StreamFalso(self._payload)


class ClienteAnthropicFalso:
    """Captura a requisicao em vez de enviar."""

    def __init__(self, payload: dict = None):
        self.messages = _MessagesFalso(payload or RESPOSTA_ACHADOS)

    def close(self) -> None:
        pass


class _RespostaHttp:
    def __init__(self, payload: dict, status: int = 200):
        self.status_code = status
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class ClienteHttpFalso:
    """Captura o corpo do POST em vez de enviar."""

    def __init__(self, payload: dict = None, status: int = 200):
        self.corpo: dict = {}
        self._payload = payload or {
            "candidates": [
                {
                    "content": {"parts": [{"text": json.dumps(RESPOSTA_ACHADOS)}]},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 4200,
                "candidatesTokenCount": 180,
                "thoughtsTokenCount": 60,
            },
        }
        self._status = status

    def post(self, url, headers=None, json=None):  # noqa: A002
        self.corpo = json or {}
        return _RespostaHttp(self._payload, self._status)

    def close(self) -> None:
        pass


def _fabricar_traducao(pasta: str) -> None:
    """
    Escreve um export de traducao do Storyline minimo, ja extraido.

    Reproduz o que importa do arquivo real: o titulo que identifica o formato,
    a tabela de cabecalho com `Slide ID` e o print, a tabela de quatro colunas,
    o `r:embed` com id no formato do Storyline (`R` + hash, NAO `rIdN`) e a
    imagem gravada com extensao `.bin` — que e o que obriga a deteccao de tipo
    a olhar a assinatura em vez da extensao.
    """
    os.makedirs(os.path.join(pasta, "word", "_rels"), exist_ok=True)
    os.makedirs(os.path.join(pasta, "media"), exist_ok=True)

    with open(os.path.join(pasta, "media", "image.bin"), "wb") as f:
        f.write(PNG_1X1)

    with open(os.path.join(pasta, "word", "_rels", "document.xml.rels"),
              "w", encoding="utf-8") as f:
        f.write(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"'
            ' Target="/media/image.bin" Id="Ra6c26d4ef2054a0d" />'
            '<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"'
            ' Target="/media/image.bin" Id="Rb7d37e5fa3165b1e" />'
            "</Relationships>"
        )

    def celula(texto: str) -> str:
        return f"<w:tc><w:p><w:r><w:t>{texto}</w:t></w:r></w:p></w:tc>"

    def linha(*textos: str) -> str:
        return "<w:tr>" + "".join(celula(t) for t in textos) + "</w:tr>"

    def cabecalho_tela(rotulo: str, uuid: str, nome: str, embed: str) -> str:
        desenho = (
            "<w:tc><w:p><w:r><w:drawing><wp:inline>"
            f'<wp:docPr id="1" name="{nome}" />'
            "<a:graphic><a:graphicData><pic:pic><pic:nvPicPr>"
            f'<pic:cNvPr id="0" name="{nome}" /></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{embed}" /></pic:blipFill>'
            "</pic:pic></a:graphicData></a:graphic>"
            "</wp:inline></w:drawing></w:r></w:p></w:tc>"
        )
        return (
            "<w:tbl>"
            f"<w:tr>{celula(rotulo)}{celula(uuid)}</w:tr>"
            f"<w:tr>{celula('Preview Image')}{desenho}</w:tr>"
            "</w:tbl>"
        )

    documento = (
        "<w:document><w:body>"
        # Tabela de identificacao do arquivo (a que carrega a marca do formato)
        "<w:tbl><w:tr>" + celula("Articulate Storyline Translation") + "</w:tr></w:tbl>"
        + cabecalho_tela("Slide ID 🔒", "uuid-1", "1.1 Capa", "Ra6c26d4ef2054a0d")
        + "<w:tbl>"
        + linha("ID 🔒", "Type", "Source Text", "Translation")
        + linha("9j4", "Text Box 1", "Bem vindoo", "Bem vindo")
        + linha("iRs", "Rectangle 1", "Iniciar", "Iniciar")
        + "</w:tbl>"
        + cabecalho_tela("Slide ID 🔒", "uuid-2", "1.2 menu", "Rb7d37e5fa3165b1e")
        + "<w:tbl>"
        + linha("ID 🔒", "Type", "Source Text", "Translation")
        + linha("k2p", "Text Box 2", "Segunda tela", "Segunda tela")
        + "</w:tbl>"
        + "</w:body></w:document>"
    )

    with open(os.path.join(pasta, "word", "document.xml"), "w", encoding="utf-8") as f:
        f.write(documento)


def telas_exemplo() -> list[Tela]:
    return [
        Tela(
            identificador="Slide 3 - Capa",
            imagem=PNG_1X1,
            mime="image/png",
            textos=("MISSAO EXPLORER", "Iniciar"),
        ),
        Tela(
            identificador="Slide 4 - Menu",
            imagem=PNG_1X1,
            mime="image/png",
            textos=(),
        ),
    ]



# ---------------------------------------------------------------------------
# P0.3 — a limitacao de PPTX e explicita, ANTES e DEPOIS da revisao
# ---------------------------------------------------------------------------
def teste_limitacao_pptx() -> None:
    """
    PPTX recebe revisao de TEXTO. A aparencia nao e analisada nesta versao.

    Custa zero em dinheiro e tudo em promessa: `_montar_telas` devolve lista
    vazia para PPTX, entao marcar "Telas" nao gasta um token — e nao produz
    nada. Quem marcou e recebeu um relatorio sem apontamento visual tem todo
    direito de ler aquilo como *"olharam e esta tudo bem"*, que e exatamente a
    leitura que este projeto persegue desde 2026-08-02.

    Tres lugares tem de dizer a mesma coisa, e por isso a frase mora num so
    (`services/visual.py`):

    1. **antes de enviar** — a tela, pelo endpoint de capacidades;
    2. **depois de revisar** — o quadro de cobertura;
    3. **no worker** — que nem tenta, mesmo se alguem contornar a tela.

    A verificacao mais forte aqui e a da UNIDADE DA FRASE: se um dia alguem
    editar so a cobertura, a tela passa a prometer o que a cobertura nega, e a
    divergencia aparece justamente entre o que se prometeu e o que se entregou.
    """
    print("\n8. P0.3 — PPTX: a limitacao visual e explicita")

    from app.services import visual as svc_visual

    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    FRASE = svc_visual.AVISOS_SEM_ANALISE_VISUAL[".pptx"]

    # --- A frase e a que o pedido exige, palavra por palavra -------------
    for pedaco in ("o texto dos slides é revisado",
                   "aparência gráfica",
                   "posicionamento",
                   "legibilidade visual",
                   "não são analisados nesta versão"):
        checar(pedaco.lower() in FRASE.lower(),
               f"o aviso de PPTX contem {pedaco!r}", FRASE)

    # --- 1. O worker nem tenta: a protecao de verdade --------------------
    # Unica das quatro que protege quem contorna a tela chamando a API direto.
    import app.worker.tasks as tasks

    for formato, esperado, rotulo in (
        ("pptx", False, "pptx"),
        ("srt", False, "srt"),
        ("docx", True, "docx (condicional — o export de traducao tem prints)"),
        ("zip", True, "zip/SCORM"),
    ):
        checar(svc_visual.formato_tem_analise_visual(formato) is esperado,
               f"o worker sabe que {rotulo} "
               f"{'PODE' if esperado else 'NAO'} gerar tela")

    telas = tasks._montar_telas("/pasta/que/nao/existe", "pptx", 0)
    checar(telas == [],
           "`_montar_telas` devolve lista vazia para PPTX sem sequer olhar a "
           "pasta — o backend fica conservador mesmo se a tela for contornada",
           str(telas))

    # A assercao acima, sozinha, NAO prova que o worker consulta a lista: para
    # `pptx` o fluxo normal ja cairia em lista vazia, e apagar a consulta
    # deixava esta secao verde (achado por mutacao). O que prova a ligacao e
    # pedir um formato que RENDERIZARIA e ver o worker obedecer a lista.
    # E a assercao decisiva NAO pode ser sobre o RESULTADO: `_montar_telas`
    # nunca derruba a revisao, entao uma renderizacao que falha tambem devolve
    # lista vazia. Comparar `== []` deixava a mutacao verde (achado por
    # mutacao, na segunda tentativa). O que distingue e o renderizador NAO SER
    # CHAMADO — por isso a espia.
    chamadas_render = []
    original_pergunta = svc_visual.formato_tem_analise_visual
    original_render = tasks.svc_render.renderizar_pacote
    try:
        tasks.svc_render.renderizar_pacote = (
            lambda *a, **k: chamadas_render.append(a) or []
        )
        svc_visual.formato_tem_analise_visual = lambda f: f != "zip"
        tasks._montar_telas("/pasta/que/nao/existe", "zip", 0)
        checar(not chamadas_render,
               "e o worker OBEDECE a lista: com 'zip' declarado sem analise "
               "visual, o RENDERIZADOR nem e chamado — a lista e a fonte, nao "
               "uma coincidencia do fluxo",
               f"renderizador chamado {len(chamadas_render)}x")

        # E o contrario, para a assercao nao passar por estar sempre vazia:
        # com 'zip' permitido, o renderizador TEM de ser chamado.
        chamadas_render.clear()
        svc_visual.formato_tem_analise_visual = lambda f: True
        tasks._montar_telas("/pasta/que/nao/existe", "zip", 0)
        checar(len(chamadas_render) == 1,
               "e com 'zip' permitido ele E chamado — sem este contraste, a "
               "verificacao acima passaria com um renderizador morto",
               f"renderizador chamado {len(chamadas_render)}x")
    finally:
        svc_visual.formato_tem_analise_visual = original_pergunta
        tasks.svc_render.renderizar_pacote = original_render

    # --- 2. ANTES de enviar: a tela recebe do SERVIDOR -------------------
    from fastapi.testclient import TestClient

    from app.api.dependencies import get_current_active_user
    from app.main import app

    class UsuarioFalso:
        id = 1
        email = "revisor@revvo.com.br"
        is_active = True

    app.dependency_overrides[get_current_active_user] = lambda: UsuarioFalso()
    try:
        corpo = TestClient(app).get("/api/v1/capacidades").json()
    finally:
        app.dependency_overrides.clear()
    visual_api = corpo["analise_visual"]

    checar(".pptx" in visual_api["extensoes_sem_suporte"],
           "o servidor declara que .pptx nao tem analise visual",
           str(visual_api["extensoes_sem_suporte"]))
    checar(visual_api["avisos"].get(".pptx") == FRASE,
           "e entrega a MESMA frase que a cobertura usa — uma redacao so")
    checar(".docx" in visual_api["condicionais"],
           "e .docx e declarado CONDICIONAL, nao proibido: o Word de "
           "exportacao de traducao do Storyline TEM prints",
           str(visual_api["condicionais"]))
    checar(".zip" not in visual_api["extensoes_sem_suporte"],
           "SCORM e .zip publicado continuam fora da lista — la a analise "
           "pode rodar (se ela DE FATO rodou e outra pergunta: o P0.2)")

    # --- 3. A TELA usa isso, e nao uma lista propria ---------------------
    # Endpoint sem consumidor passa por qualquer assercao de API — a licao do
    # FEAT-13 e da §5 do testar_e2e. Por isso esta verificacao le o `app.js`.
    with open(os.path.join(raiz, "app", "static", "app.js"),
              encoding="utf-8") as fh:
        js_bruto = fh.read()
    # COMENTARIOS FORA antes de procurar. A versao anterior desta verificacao
    # buscava no arquivo inteiro e ficou VERDE quando a chamada foi apagada,
    # porque o comentario que explica o endpoint cita o endpoint. E a
    # armadilha do grep de fonte, terceira aparicao neste projeto.
    js = re.sub(r"/\*.*?\*/", " ", js_bruto, flags=re.S)
    js = re.sub(r"(?m)^\s*//.*$", " ", js)
    checar("/api/v1/capacidades" in js,
           "a TELA chama o endpoint, em CODIGO e nao em comentario — sem isso "
           "o servidor declararia a limitacao para ninguem")
    checar("carregarCapacidades()" in js,
           "e a funcao que busca as capacidades e de fato CHAMADA no arranque")
    checar("extensoes_sem_suporte" in js and "capacidades.analise_visual" in js,
           "e usa a lista do servidor em vez de repetir uma lista propria no "
           "JavaScript (duas listas divergem em silencio)")
    checar("caixa.checked = false" in js and "caixa.disabled = true" in js,
           "a caixa Telas e DESMARCADA e desabilitada — desmarcar antes "
           "importa: caixa desabilitada mantem o valor, e um telas=true "
           "chegaria ao servidor sem a pessoa poder mudar de ideia")
    with open(os.path.join(raiz, "app", "static", "index.html"),
              encoding="utf-8") as fh:
        html = fh.read()
    checar('id="aviso-visual-formato"' in html and 'role="note"' in html,
           "e ha um lugar ACESSIVEL para a explicacao — controle desabilitado "
           "nao recebe foco, entao a explicacao nao pode estar presa a ele por "
           "aria-describedby")

    # --- 4. DEPOIS de revisar: a cobertura declara a MESMA frase ---------
    import sqlalchemy as sa
    from sqlalchemy.orm import sessionmaker

    from app.db.database import Base
    from app.db.models import (Cliente, ProjetoCurso, RevisaoSCORM,
                               StatusRevisao, Usuario)
    from app.services import cobertura as mod_cobertura

    motor = sa.create_engine("sqlite://", connect_args={"check_same_thread": False},
                             poolclass=sa.pool.StaticPool)
    Base.metadata.create_all(motor)
    db = sessionmaker(bind=motor)()
    try:
        cliente = Cliente(nome="Cliente de teste")
        db.add(cliente)
        db.commit()
        projeto = ProjetoCurso(cliente_id=cliente.id, nome="Projeto de teste")
        usuario = Usuario(email="r@x.com", senha_hash="x", is_active=True)
        db.add_all([projeto, usuario])
        db.commit()
        rev = RevisaoSCORM(
            usuario_id=usuario.id, projeto_id=projeto.id,
            nome_arquivo_original="Onboarding_B1.pptx",
            caminho_arquivo_temp="/tmp/x.pptx",
            status=StatusRevisao.CONCLUIDO,
            # A caixa "Telas" MARCADA de proposito: e o caso que o P0.3
            # existe para tratar.
            escopo_json='{"texto": true, "telas": true, "parecer": false}',
        )
        db.add(rev)
        db.commit()

        quadro = mod_cobertura.descrever(db, rev)
        tudo = " ".join(quadro["nao_revisado"])
        checar(FRASE in tudo,
               "o quadro de cobertura de um PPTX traz a MESMA frase, verbatim",
               tudo[:220])
        checar(not any("renderizada" in x for x in quadro["revisado"]),
               "e NAO afirma ter renderizado tela nenhuma — mesmo com a caixa "
               "'Telas' marcada no envio", str(quadro["revisado"]))

        rev.nome_arquivo_original = "legendas.srt"
        db.commit()
        quadro = mod_cobertura.descrever(db, rev)
        checar(svc_visual.AVISOS_SEM_ANALISE_VISUAL[".srt"]
               in " ".join(quadro["nao_revisado"]),
               "e o .srt declara o dele: legenda nao tem tela, e o video em si "
               "nao e verificado")
    finally:
        db.close()
        motor.dispose()


def main() -> int:
    print("=" * 70)
    print("ADAPTADOR DE ANALISE VISUAL (Fase 2) - CUSTO ZERO")
    print("=" * 70)

    telas = telas_exemplo()

    # ------------------------------------------------------- 1. CONTRATO
    print("\n1. CONTRATO DA UNIDADE DE TRABALHO")
    rotulo = telas[0].rotulo()
    checar("Slide 3 - Capa" in rotulo, "o rotulo identifica a tela")
    checar("MISSAO EXPLORER" in rotulo, "o rotulo leva os textos da tela junto")
    checar(
        "nenhum texto extraido" in telas[1].rotulo(),
        "tela sem texto diz isso explicitamente",
        telas[1].rotulo(),
    )
    checar(
        "trecho_original" not in json.dumps(SCHEMA_ACHADOS_VISUAIS),
        "o schema visual NAO pede trecho_original (nao ha texto a reescrever)",
    )
    checar(
        "onde" in SCHEMA_ACHADOS_VISUAIS["properties"]["achados"]["items"]["properties"],
        "o schema pede ONDE na tela esta o problema",
    )

    # ------------------------------------------------------- 2. ANTHROPIC
    print("\n2. REQUISICAO DA ANTHROPIC")
    cliente = ClienteAnthropicFalso()
    prov = ProvedorAnthropic("claude-opus-5", client=cliente)
    achados = prov.analisar_telas("SYSTEM", telas, 1)

    conteudo = cliente.messages.chamada["messages"][0]["content"]
    tipos = [b["type"] for b in conteudo]
    checar(tipos[0] == "text", "primeiro bloco e a instrucao visual")
    checar(
        conteudo[0]["text"] == INSTRUCAO_VISUAL,
        "a instrucao enviada e a constante (nao texto solto)",
    )
    checar(
        tipos.count("image") == 2, f"envia 2 imagens", f"tipos={tipos}"
    )
    checar(
        tipos == ["text", "image", "text", "image", "text"],
        "ordem imagem -> rotulo (o rotulo age como legenda do que foi visto)",
        f"tipos={tipos}",
    )
    img = next(b for b in conteudo if b["type"] == "image")
    checar(img["source"]["type"] == "base64", "imagem vai como base64")
    checar(img["source"]["media_type"] == "image/png", "media_type correto")
    checar(
        base64.b64decode(img["source"]["data"]) == PNG_1X1,
        "os bytes da imagem chegam intactos",
    )
    esquema = cliente.messages.chamada["output_config"]["format"]["schema"]
    checar(
        esquema is SCHEMA_ACHADOS_VISUAIS,
        "impoe o schema VISUAL, nao o de apontamentos de texto",
    )
    checar(
        cliente.messages.chamada["system"][0]["cache_control"]["type"] == "ephemeral",
        "mantem o cache de prefixo do system prompt",
    )
    checar(len(achados) == 1 and achados[0]["onde"] == "titulo no topo",
           "le os achados da resposta")
    checar(prov.uso.entrada == 4200 and prov.uso.saida == 180,
           "contabiliza tokens (P0.12)",
           f"uso={prov.uso}")

    # ------------------------------------------------------- 3. GEMINI
    print("\n3. REQUISICAO DO GEMINI")
    http = ClienteHttpFalso()
    prov_g = ProvedorGemini("gemini-3.5-flash", cliente_http=http, chave="x")
    achados_g = prov_g.analisar_telas("SYSTEM", telas, 1)

    partes = http.corpo["contents"][0]["parts"]
    checar("text" in partes[0], "primeiro part e a instrucao")
    checar(
        sum(1 for p in partes if "inline_data" in p) == 2,
        "envia 2 imagens em inline_data",
        f"partes={[list(p)[0] for p in partes]}",
    )
    inline = next(p["inline_data"] for p in partes if "inline_data" in p)
    checar(inline["mimeType"] == "image/png", "usa mimeType (dialeto do Gemini)")
    checar(
        base64.b64decode(inline["data"]) == PNG_1X1,
        "os bytes da imagem chegam intactos",
    )
    schema_g = http.corpo["generationConfig"]["responseSchema"]
    checar(
        "additionalProperties" not in json.dumps(schema_g),
        "o schema e TRADUZIDO para o dialeto do Gemini",
    )
    checar(len(achados_g) == 1, "le os achados da resposta")
    checar(
        prov_g.uso.saida == 240,
        "soma thoughtsTokenCount como saida (senao subestima a conta)",
        f"saida={prov_g.uso.saida}",
    )

    # ------------------------------------------------------- 4. RECUSAS
    print("\n4. RECUSAS ANTES DE GASTAR A CHAMADA")
    casos = [
        ("tipo nao suportado",
         Tela("t", PNG_1X1, "image/bmp"), "nao suportado"),
        ("imagem vazia",
         Tela("t", b"", "image/png"), "vazia"),
        ("imagem grande demais",
         Tela("t", b"x" * (ia.MAX_BYTES_IMAGEM + 1), "image/png"), "excede"),
    ]
    for descricao, tela, esperado in casos:
        try:
            validar_telas([tela])
            checar(False, f"recusa {descricao}", "passou!")
        except ErroProcessamento as e:
            checar(esperado in str(e), f"recusa {descricao} COM motivo", str(e)[:70])

    # A recusa acontece ANTES do POST — e o ponto: nao gastar a chamada.
    http2 = ClienteHttpFalso()
    prov_g2 = ProvedorGemini("m", cliente_http=http2, chave="x")
    try:
        prov_g2.analisar_telas("S", [Tela("t", PNG_1X1, "image/bmp")], 1)
    except ErroProcessamento:
        pass
    checar(http2.corpo == {}, "nenhuma requisicao foi enviada na recusa")

    # ------------------------------------------------------- 5. FALHAS
    print("\n5. FALHAS DA API")
    http3 = ClienteHttpFalso(
        payload={"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]}
    )
    prov_g3 = ProvedorGemini("m", cliente_http=http3, chave="x")
    try:
        prov_g3.analisar_telas("S", telas, 7)
        checar(False, "resposta truncada vira erro", "nao levantou")
    except ErroProcessamento as e:
        checar(
            "TELAS_POR_CHAMADA" in str(e),
            "truncado manda reduzir TELAS por chamada (nao o lote de texto)",
            str(e)[:80],
        )

    # Um provedor que nao enxerga precisa DIZER isso, e nao devolver lista
    # vazia — que seria lida como "nenhum problema visual encontrado".
    class ProvedorCego(ProvedorIA):
        nome = "cego"

    try:
        ProvedorCego("m").analisar_telas("S", telas, 1)
        checar(False, "provedor sem visao levanta erro", "devolveu algo")
    except NotImplementedError as e:
        checar("nao implementa analise visual" in str(e),
               "provedor sem visao levanta erro explicito", str(e)[:70])

    # ------------------------------------------------------- 6. TEXTO INTACTO
    print("\n6. O CAMINHO DE TEXTO NAO FOI AFETADO")
    cliente2 = ClienteAnthropicFalso(payload={"apontamentos": []})
    prov2 = ProvedorAnthropic("claude-opus-5", client=cliente2)
    prov2.revisar_lote("SYSTEM", [{"texto": "x"}], 1)
    conteudo_texto = cliente2.messages.chamada["messages"][0]["content"]
    checar(
        isinstance(conteudo_texto, str),
        "revisar_lote continua mandando string, nao lista de blocos",
        f"tipo={type(conteudo_texto).__name__}",
    )
    checar(
        cliente2.messages.chamada["output_config"]["format"]["schema"]
        is ia.SCHEMA_APONTAMENTOS,
        "revisar_lote continua impondo o schema de apontamentos",
    )

    # ------------------------------------------------- 7. DOCX DE TRADUCAO
    print("\n7. EXPORT DE TRADUCAO DO STORYLINE")
    import shutil
    import tempfile

    from app.services import traducao
    from app.worker.tasks import _converter_achado_visual, _varrer_e_extrair

    pasta = tempfile.mkdtemp(prefix="teste_trad_")
    try:
        _fabricar_traducao(pasta)

        checar(traducao.e_traducao_storyline(pasta), "reconhece o formato")

        # Um DOCX comum nao pode cair no caminho dedicado: ele perderia todo
        # o texto que estiver fora de tabelas de quatro colunas.
        outra = tempfile.mkdtemp(prefix="teste_docx_")
        os.makedirs(os.path.join(outra, "word"), exist_ok=True)
        with open(os.path.join(outra, "word", "document.xml"), "w", encoding="utf-8") as f:
            f.write("<w:document><w:body><w:p><w:r><w:t>Texto comum</w:t></w:r></w:p></w:body></w:document>")
        checar(
            not traducao.e_traducao_storyline(outra),
            "NAO confunde um DOCX comum com export de traducao",
        )
        shutil.rmtree(outra, ignore_errors=True)

        telas = traducao.ler_telas(pasta)
        checar(len(telas) == 2, f"le as 2 telas", f"leu={len(telas)}")
        checar(telas[0].nome == "1.1 Capa", "usa o nome legivel da tela",
               f"nome={telas[0].nome!r}")
        checar(telas[0].tem_imagem, "encontra o print pela relacao do documento")
        checar(telas[0].mime == "image/png",
               "detecta o tipo pela ASSINATURA (a extensao e .bin)",
               f"mime={telas[0].mime!r}")
        checar(
            telas[0].textos == ["Bem vindo", "Iniciar"],
            "casa os textos com a tela a que pertencem",
            f"textos={telas[0].textos}",
        )
        checar(
            telas[1].textos == ["Segunda tela"],
            "a segunda tela leva so os textos dela",
            f"textos={telas[1].textos}",
        )

        # O ponto central: so a coluna Translation e revisavel.
        frags = _varrer_e_extrair(pasta, "docx")
        textos = [f["texto"] for f in frags]
        checar(
            textos == ["Bem vindo", "Iniciar", "Segunda tela"],
            "extrai SO a coluna Translation",
            f"extraiu={textos}",
        )
        for proibido, razao in [
            ("9j4", "o ID que o Storyline usa para casar o texto na reimportacao"),
            ("Text Box 1", "o Type (nome do objeto no editor)"),
            ("Bem vindoo", "o Source Text (original de referencia)"),
        ]:
            checar(proibido not in textos, f"NAO extrai {razao}")

        # A ancora tem de apontar para o texto certo dentro do documento.
        with open(os.path.join(pasta, "word", "document.xml"), encoding="utf-8") as f:
            documento = f.read()
        certo = all(
            documento[f["ancora"]["ini"]:f["ancora"]["fim"]] == f["texto"]
            for f in frags
        )
        checar(certo, "a ancora aponta exatamente o texto extraido")
    finally:
        shutil.rmtree(pasta, ignore_errors=True)

    print("\n8. ACHADO VISUAL VIRA APONTAMENTO")
    ap = _converter_achado_visual(RESPOSTA_ACHADOS["achados"][0])
    checar(ap["escopo"] == "Visual", "escopo Visual")
    checar(ap["objetivo"] is False, "nunca objetivo (corrigir layout exige CSS)")
    checar(ap["trecho_original"] == "" and ap["sugestao"] == "",
           "sem trecho nem sugestao — nao ha texto a reescrever")
    checar(ap["arquivo"] == "Slide 3 - Capa", "o 'arquivo' e a tela, que e como o revisor a localiza")
    checar("titulo no topo" in ap["justificativa"], "a justificativa diz ONDE na tela")
    checar("VISUAL" in ap["justificativa"], "declara que e analise visual")

    # --- O campo que faz o print aparecer (2026-08-05) -------------------
    # Medido na revisao #43: 49 de 49 achados visuais com `tela_estimada` e
    # `captura_ref` NULOS, enquanto os de texto tinham 59 de 61 com print. A
    # causa era esta chave faltando: achado visual nao tem trecho para ancorar,
    # entao cai no ramo "sem ancoragem" da persistencia, que gravava
    # `tela=None` — e `captura_ref` sai do mapa {nome da tela: membro} usando
    # justamente esse nome. Sem ele, o apontamento que FALA da imagem era o
    # unico que nao deixava ver a imagem.
    checar(ap.get("tela") == "Slide 3 - Capa",
           "declara a tela em `tela`, e nao so em `arquivo` — e o que alimenta "
           "`tela_estimada` e a busca do print",
           f"veio tela={ap.get('tela')!r}: sem esta chave o revisor recebe o "
           "achado visual sem saber em que tela ele esta e sem botao de print")

    # A ligacao com a persistencia, e nao so o formato do dicionario: o ramo
    # "sem ancoragem" de `_persistir_apontamentos` tem de LER esta chave. Uma
    # verificacao so do dicionario ficaria verde com a persistencia ignorando
    # o campo — que era exatamente o estado anterior.
    fonte_tasks = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "worker", "tasks.py"),
        encoding="utf-8").read()
    checar('{"arquivo": arquivo, "tela": ap.get("tela"), "elemento": None}'
           in fonte_tasks,
           "e a persistencia LE essa chave no ramo sem ancoragem",
           "com `\"tela\": None` fixo ali, o campo acima e escrito e descartado")

    # --- Tela HOMONIMA: o print tem de ser o da tela certa (2026-08-05) ---
    # Medido no material real (`Textos.docx`, 187 telas): 173 telas com print e
    # apenas **73 nomes distintos**. `Slide Layer: dica` aparece 20 vezes. Com a
    # referencia resolvida por NOME num mapa (que guarda so a primeira de cada),
    # 37 dos 49 achados visuais da revisao #43 apontariam para a imagem de outra
    # tela homonima — e o revisor conferiria o achado olhando a tela errada.
    from app.worker.tasks import _identificador_unico

    vistos: dict[str, int] = {}
    rotulos = [_identificador_unico("Slide Layer: dica", vistos) for _ in range(4)]
    checar(rotulos[0] == "Slide Layer: dica",
           "o PRIMEIRO de cada nome fica intocado (material sem homonimo sai "
           "exatamente como antes)", f"veio {rotulos[0]!r}")
    checar(len(set(rotulos)) == 4,
           "e as repeticoes ganham sufixo, virando identificadores distintos",
           f"veio {rotulos!r}")
    checar(_identificador_unico("", {}) == "(tela sem nome)",
           "tela sem nome nao vira string vazia (que casaria com qualquer coisa)")

    # A referencia viaja COM a tela do lote, e nao e buscada por nome.
    lote = [
        Tela(identificador="Slide Layer: dica", imagem=b"\x89PNG", mime="image/png",
             captura_ref="media/image10.bin"),
        Tela(identificador="Slide Layer: dica (2)", imagem=b"\x89PNG",
             mime="image/png", captura_ref="media/image77.bin"),
    ]
    ap2 = _converter_achado_visual(
        {"tela": "Slide Layer: dica (2)", "problema": "texto cortado"}, lote,
    )
    checar(ap2["captura_ref"] == "media/image77.bin",
           "o achado carrega a ref da tela que a IA REALMENTE olhou, nao a da "
           "primeira homonima",
           f"veio {ap2['captura_ref']!r} — se veio image10, o revisor abriria o "
           "print da tela errada e conferiria um problema que nao esta ali")

    ap3 = _converter_achado_visual(
        {"tela": "rotulo que a IA reescreveu", "problema": "x"}, lote,
    )
    checar(ap3["captura_ref"] == "",
           "rotulo que nao casa deixa a ref vazia e cai no mapa por nome — "
           "pior que exato, melhor que nada",
           f"veio {ap3['captura_ref']!r}")

    ap4 = _converter_achado_visual({"tela": "qualquer coisa", "problema": "x"},
                                   [lote[1]])
    checar(ap4["captura_ref"] == "media/image77.bin",
           "lote de UMA tela nao precisa casar rotulo: e ela",
           f"veio {ap4['captura_ref']!r}")

    # ------------------------------------------------- 9. TELA x SERVIDOR
    print("\n9. AS ABAS DA TELA E O SERVIDOR CONCORDAM")
    # As abas por tipo de entrega (Fase 2) repetem, em JavaScript, a lista de
    # extensoes que `upload.py` aceita. Divergir e silencioso nos dois sentidos:
    # formato novo no servidor que nenhuma aba oferece fica inalcancavel, e
    # extensao oferecida na tela que o servidor recusa so falha DEPOIS do
    # usuario escolher o arquivo e clicar em enviar.
    import re

    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # Le a tela INTEIRA — marcacao e comportamento. O JavaScript saiu do
    # `index.html` para `app.js` em 2026-08-04 (SEG-7), e ler so o HTML fez esta
    # verificacao nao achar mais `TIPOS_ENTRADA`. Concatenar os dois mantem o
    # teste valido em qualquer dos dois sentidos, hoje e se algo voltar para o
    # HTML amanha.
    html = "\n".join(
        open(os.path.join(raiz, "app", "static", nome), encoding="utf-8").read()
        for nome in ("index.html", "app.js")
    )
    from app.api.routers.upload import _EXTENSOES_ACEITAS

    bloco = re.search(r"const TIPOS_ENTRADA = \[(.*?)\n\];", html, re.S)
    checar(bloco is not None, "encontra as abas de entrada na tela")
    if bloco:
        na_tela = set(re.findall(r"'(\.[a-z0-9]+)'", bloco.group(1)))
        no_servidor = set(_EXTENSOES_ACEITAS)
        checar(
            na_tela == no_servidor,
            "as abas oferecem exatamente o que o upload aceita",
            f"so na tela={sorted(na_tela - no_servidor)} "
            f"so no servidor={sorted(no_servidor - na_tela)}",
        )
        checar(
            bloco.group(1).count("contrato:") == bloco.group(1).count("rotulo:"),
            "toda aba declara o que o usuario recebe de volta",
        )

    teste_limitacao_pptx()


    # ------------------------------------------------------------------ 9
    print("\n9. P0.2 — `_analisar_telas_por_ia` CONTA o que executou")
    # A cobertura sabe declarar `lotes_perdidos`, e o `testar_cobertura` prova
    # isso — mas escrevendo o registro A MAO. Ninguem provava que o WORKER
    # preenche esse numero. Apagar `perdidos += 1` deixava tudo verde, e em
    # producao a cobertura declararia "0 lotes perdidos" com lotes perdidos.
    # E a licao do FEAT-13: consumidor coberto, produtor nao.
    import app.worker.tasks as tasks
    from app.core import progresso as prog

    class _RedisFalso:
        def __init__(self):
            self.dados = {}

        def set(self, k, v, ex=None):
            self.dados[k] = v

        def get(self, k):
            return self.dados.get(k)

        def delete(self, *k):
            for x in k:
                self.dados.pop(x, None)

        def exists(self, k):
            return 1 if k in self.dados else 0

    class ProvedorVisualDubla:
        """Analisa telas; falha nos lotes escolhidos."""

        nome = "dubla"
        modelo = "dubla-visual"

        def __init__(self, falha_em=()):
            self.falha_em = set(falha_em)
            self.uso = _Uso()

        def analisar_telas(self, system_prompt, telas, numero_lote):
            if numero_lote in self.falha_em:
                raise RuntimeError("provedor recusou o lote visual")
            return []

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def fechar(self):
            pass

    telas_falsas = [
        Tela(identificador=f"tela-{i}", imagem=b"x", mime="image/jpeg")
        for i in range(8)
    ]

    guardado_cliente = prog._cliente
    guardada_fabrica = tasks.svc_ia.criar_provedor
    prog._cliente = _RedisFalso()
    try:
        for falha_em, rotulo in (((), "sem falha"), ((1,), "1 lote falhando")):
            instancia = ProvedorVisualDubla(falha_em=falha_em)
            tasks.svc_ia.criar_provedor = lambda *a, **k: instancia
            execucao: dict = {}
            _achados, parcial = tasks._analisar_telas_por_ia(
                telas_falsas, revisao_id=0, execucao=execucao
            )
            esperado = len(falha_em)
            checar(execucao.get("lotes_perdidos") == esperado,
                   f"o worker CONTA os lotes visuais perdidos ({rotulo}): "
                   f"esperado {esperado}",
                   str(execucao))
            checar(execucao.get("enviadas") == len(telas_falsas),
                   "e registra quantas telas foram ENVIADAS", str(execucao))
            if falha_em:
                checar(execucao.get("analisadas", 0) < execucao.get("enviadas"),
                       "com lote perdido, ANALISADAS e menor que ENVIADAS — "
                       "as telas do lote que caiu ficaram sem revisao, e "
                       "contar as duas como a mesma coisa esconderia a perda",
                       str(execucao))
                checar(parcial is True,
                       "e a revisao e marcada como parcial")
            else:
                checar(execucao.get("analisadas") == len(telas_falsas),
                       "sem falha, todas as telas contam como analisadas",
                       str(execucao))
    finally:
        prog._cliente = guardado_cliente
        tasks.svc_ia.criar_provedor = guardada_fabrica


    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    print()
    print("Nenhuma chamada paga foi feita. A MONTAGEM das requisicoes foi")
    print("verificada contra o contrato dos dois provedores, NAO contra a API")
    print("real — e a qualidade da analise visual so se mede gastando.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
