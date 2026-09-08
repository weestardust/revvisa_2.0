"""
scripts/testar_e2e.py
=====================

O CAMINHO INTEIRO, ponta a ponta, com dubla de IA — custo zero (ROB-1/TST-3).

    python -m scripts.testar_e2e

    upload (HTTP) -> worker (em processo) -> apontamentos -> triagem (HTTP)
                  -> aplicacao (worker) -> download do pacote (HTTP)
                  -> conferencia byte a byte do arquivo entregue

Por que este script existe
--------------------------
Ate 2026-08-03 o projeto tinha mais de mil verificacoes e **nenhuma** que
atravessasse o pipeline. Cada elo era testado sozinho: `testar_aplicacao` grava
no pacote com sessao falsa, `testar_ia` monta a requisicao sem worker,
`testar_admin` cadastra sem revisar, `testar_rotas` chama rota sem pipeline. O
unico teste que ligava tudo era o `testar_fluxo`, que **cobra da conta de IA a
cada execucao** e por isso nunca entrou na CI — ou seja, o caminho que o
usuario percorre de verdade era o menos verificado do sistema.

Isso e a quarta repeticao da mesma familia de defeito que este projeto ja
documentou quatro vezes (`NameError` sem teste, rota 500 sem chamada,
JavaScript sem parser, verificador sem autoverificacao): **cada peca provada e o
encaixe nao**. Os dois defeitos de 2026-08-02 (ocorrencias colapsadas num DOCX,
`tela_estimada` nula em 812 de 812 linhas) viviam exatamente no encaixe, e
nenhuma verificacao de peca podia enxerga-los.

O que ele NAO e
---------------
Nao substitui o `testar_fluxo`: aqui a IA e uma dubla deterministica, entao
nada se afirma sobre a QUALIDADE da revisao — so sobre a mecanica do caminho.
Um verde aqui significa "o pipeline entrega o arquivo corrigido que prometeu",
nao "a revisao e boa".

Decisoes de desenho, e o motivo de cada uma
-------------------------------------------
1. **Banco em ARQUIVO temporario, nao em memoria.** O worker abre a propria
   sessao por `SessionLocal()`; com SQLite em memoria as duas sessoes teriam de
   compartilhar uma conexao (`StaticPool`) e as transacoes se atropelariam. Com
   arquivo, API e worker se enxergam por commit — como em producao. De brinde, o
   `PRAGMA foreign_keys` do BD-1 vale aqui, e uma FK violada quebra o teste.

2. **O ambiente e FIXADO no topo, antes de importar `app`.** Metade das
   configuracoes deste sistema e lida no import (`SCORM_TEMP_DIR`,
   `IA_TAMANHO_LOTE`, `IA_VISUAL_ATIVA`, `IA_PRECOS_USD`...). Fixar depois nao
   teria efeito. E fixar e obrigatorio, nao conveniencia: o `.env` da maquina de
   quem programa tem provedor Gemini, tabela de precos e teto de custo; a CI nao
   tem nada disso. **Teste que afirma o ambiente de quem roda fica vermelho num
   dos dois lugares** — foi o que aconteceu com o `testar_parecer` no dia em que
   o responsavel ligou o parecer para testa-lo.

3. **Celery nao roda.** O `.delay()` das duas tarefas e trocado por um duble
   que chama `.apply()` — execucao sincrona, em processo, sem broker e sem
   Redis. Guardamos o `EagerResult` para imprimir o traceback real quando um
   elo quebra: sem isso, o sintoma seria "status = Falha" sem causa.

4. **A dubla de IA responde a partir do lote que RECEBEU.** Ela nao devolve
   apontamento fabricado no vacuo: procura o defeito plantado entre os
   fragmentos que o worker extraiu de verdade e copia o `trecho_original`
   exato. Uma dubla que inventasse o trecho testaria a si mesma — a ancoragem
   passaria a receber texto que nao existe no arquivo, e o teste ficaria verde
   com um pipeline que nao localiza nada.

5. **PPTX, DOCX e SRT.** Nao e "cobrir mais formato": cada um expoe um defeito
   que os outros esconderiam. PPTX e container OOXML com um arquivo por slide;
   **DOCX tem `arquivo` e `elemento` constantes**, que e a condicao exata da
   regressao de 2026-08-02 (ver `montar_docx`); SRT e texto puro, reconhecido
   por linha de tempo, com a regra mais rigida do projeto — uma linha de tempo
   alterada reprova o arquivo inteiro.

A prova de que este teste PEGA defeito (2026-08-03)
---------------------------------------------------
Um E2E verde nao prova nada por si: ele pode estar percorrendo o caminho e nao
olhando o que importa. Entao o caminho foi quebrado de proposito, um elo por
vez, e o resultado registrado:

| Mutacao no codigo | O que o teste acusou |
|---|---|
| chave da reexpansao volta a `(arquivo, elemento)` (o defeito de 2026-08-02) | **4 falhas** — 3 linhas viram 1, o resumo diz "1 aplicado", duas ocorrencias saem intactas do DOCX |
| a fala do `.srt` passa a comecar NA linha de tempo | **1 falha** — timestamp indo para a IA |
| `lotes_perdidos == total` deixa de virar Falha | **3 falhas** — status, motivo gravado e causa na rota de status |
| `tela_rotulo` volta a devolver `None` | **1 falha** — a coluna "Tela" vazia |

**A primeira mutacao passou verde na primeira tentativa**, e foi assim que o
fixture de DOCX nasceu: com so PPTX e SRT, o teste percorria o caminho inteiro e
**nao enxergava** a regressao mais silenciosa que este projeto ja encontrou —
porque no PPTX o `arquivo` varia por slide e a chave antiga ainda distinguia as
ocorrencias. Um E2E que so exercita o formato mais facil da o mesmo verde de um
que exercita o pior, e custa a mesma confianca.

Refazer a prova: aplicar a mutacao, rodar, `git checkout -- <arquivo>`.
"""

import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---------------------------------------------------------------------------
# AMBIENTE FIXADO — antes de qualquer `import app.*` (ver decisao 2 acima)
# ---------------------------------------------------------------------------
_TMP = tempfile.mkdtemp(prefix="e2e_revvo_")

# M3.2 (2026-08-16): com TESTE_DATABASE_URL definida, o caminho INTEIRO roda
# contra esse banco (o orquestrador `testar_postgres_suite` passa um
# PostgreSQL real e VAZIO) — e onde SQLite e Postgres divergem de verdade
# (LIKE, locking, tipos frouxos), e um E2E que so exercita o motor de dev
# certificaria o banco errado. Sem a variavel, o sqlite proprio de sempre.
_URL_DE_TESTE = os.getenv("TESTE_DATABASE_URL", "").strip()

_AMBIENTE = {
    # Banco proprio: nunca toca o `scorm_review.db` de quem roda.
    "DATABASE_URL": _URL_DE_TESTE
    or "sqlite:///" + os.path.join(_TMP, "e2e.db").replace("\\", "/"),
    # Uploads, extracao e pacote gerado ficam aqui.
    "SCORM_TEMP_DIR": os.path.join(_TMP, "scorms"),
    # Lote pequeno de proposito: com 2 textos por lote os fixtures geram
    # VARIOS lotes, exercitando o lote 1 isolado (que grava o cache do prompt)
    # e os demais em paralelo. Lote unico esconderia o caminho de paralelismo.
    "IA_TAMANHO_LOTE": "2",
    "IA_MAX_LOTES": "40",
    "IA_PARALELISMO": "3",
    # Provedor: a dubla e injetada por codigo, mas estas duas variaveis nao
    # podem herdar o `.env` da maquina — `criar_provedor` real nao e chamado.
    "IA_TEXTO_PROVEDOR": "anthropic",
    "IA_TEXTO_MODELO": "",
    # Escopo: so texto. Telas exigiriam navegador (que a CI nao tem) e parecer
    # exigiria outra chamada de IA — os dois tem suite propria.
    "IA_VISUAL_ATIVA": "",
    "IA_PARECER_ATIVO": "",
    # Tabela de precos CONHECIDA, para conferir a aritmetica do P0.12 dentro do
    # pipeline real: US$ 10/milhao de entrada, US$ 20/milhao de saida.
    "IA_PRECOS_USD": '{"modelo-dubla":{"entrada":10,"saida":20}}',
    # Teto alto: aqui nao se testa recusa por custo (isso e o `testar_custos`);
    # teto baixo faria o upload ser recusado e o E2E morrer no primeiro passo.
    "IA_TETO_USD_ANTHROPIC": "1000",
    "IA_TETO_USD_GEMINI": "1000",
}
_ANTERIOR = {k: os.environ.get(k) for k in _AMBIENTE}
os.environ.update(_AMBIENTE)

import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import traceback  # noqa: E402
import zipfile  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402

from app.api.dependencies import get_current_active_user  # noqa: E402
from app.api.routers import upload as router_upload  # noqa: E402
from app.db.database import Base, SessionLocal, engine, get_db  # noqa: E402
from app.db.models import (  # noqa: E402
    AcaoAuditoria,
    Apontamento,
    Cliente,
    LogAuditoria,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    StatusApontamento,
    StatusRevisao,
    Usuario,
    UsuarioProjeto,
)
from app.main import app  # noqa: E402
from app.services.ia import Uso  # noqa: E402
from app.worker import tasks  # noqa: E402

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
    return bool(condicao)


def aceitar_todos(cli, revisao_id: int, ids: list[int]) -> dict:
    """
    Aceita todos os `ids`: em lote o que a politica permite, um a um o resto.

    Existe desde o P0.1 (2026-08-28). Antes bastava um POST de triagem para
    aceitar tudo — e era exatamente esse o defeito: apontamento que exige
    julgamento item a item ia para o pacote do cliente vindo de um clique so.

    Este auxiliar reproduz o que o revisor de verdade passa a fazer, e devolve
    a resposta do LOTE para quem quiser conferir quantos foram bloqueados. As
    secoes que so precisam do estado final ("tudo aceito, agora gere o pacote")
    usam o retorno e seguem.
    """
    r = cli.post(
        f"/api/v1/revisoes/{revisao_id}/triagem",
        json={"ids": ids, "status": StatusApontamento.ACEITO.value},
    )
    corpo = r.json() if r.status_code == 200 else {}
    # Pelo COMPLEMENTO de `ids_alterados`, nao por `itens_bloqueados`: aquela
    # lista e amostra cortada em 50, e um lote com mais bloqueados deixaria o
    # resto pendente em silencio — o mesmo defeito que a tela teve em 07/09.
    alterados = set(corpo.get("ids_alterados", []))
    for apontamento_id in ids:
        if apontamento_id in alterados:
            continue
        cli.put(f"/api/v1/apontamentos/{apontamento_id}",
                json={"status": StatusApontamento.ACEITO.value})
    return corpo


def secao(titulo: str) -> None:
    print(f"\n--- {titulo} " + "-" * max(0, 62 - len(titulo)))


# ---------------------------------------------------------------------------
# Dubla de IA
# ---------------------------------------------------------------------------
# O defeito plantado nos fixtures. Escolhido com criterio:
#   - `concinuidade` nao aparece em nenhum outro lugar do pacote, entao a
#     ancoragem tem um alvo unico;
#   - e um erro OBJETIVO (ortografia), a unica classe que o RF-035 aplica
#     sozinho — apontamento subjetivo seria bloqueado e o teste nao chegaria
#     ao pacote;
#   - aparece em DOIS lugares no PPTX, o que exercita a reexpansao de
#     ocorrencias (o defeito silencioso de 2026-08-02, em que 30 ocorrencias
#     viravam 1 e o pacote corrigia so uma dizendo "1 de 1 aplicado");
#   - **o DESTINO existe no dicionario VERO** (criterio acrescentado em
#     2026-09-08). O par anterior era `concinuacao` -> `continuacao`, e
#     `continuacao` sem cedilha nao e palavra do portugues: quando a metade 2
#     do veto do ORT-2 nasceu — sugestao que nao consta em lingua nenhuma
#     perde a auto-aplicacao —, ela rebaixou o defeito plantado e **17
#     verificacoes ficaram vermelhas de uma vez**, todas do tipo "a correcao
#     nao foi escrita". O arnes vinha plantando um ajuste da forma exata do
#     `tecnes` -> `tecniques` de 06/09, com 282 verificacoes verdes por cima.
#     Fixture que escreve um nao-vocabulo no arquivo do cliente nao exercita o
#     caminho que o cliente percorre.
ERRADO = "concinuidade"
CERTO = "continuidade"

# Defeito plantado para o ORT-1 (2026-08-05), e a escolha tem criterio proprio:
# a dubla de IA NAO conhece esta palavra — ela so procura `ERRADO`. Entao um
# apontamento sobre `ORTO_ERRADO` prova que a camada DETERMINISTICA de
# ortografia rodou, entrou no mesmo caminho de persistencia e chegou ao pacote,
# sem nenhuma chamada de IA. Provar o modulo isolado nao provaria isso: o
# `testar_ortografia` exercita a funcao, e o encaixe e outra coisa — foi
# exatamente onde viveram os dois defeitos silenciosos de 2026-08-02.
ORTO_ERRADO = "idéia"
ORTO_CERTO = "ideia"


class ProvedorDubla:
    """
    Responde como a IA responderia, sem rede e sem custo.

    `ERROS_TRANSIENTES` vazio e proposital: nenhuma falha e simulada aqui, e a
    camada de retentativa (`revisar_lote_com_retentativa`) tem teste proprio em
    `testar_ia`. Uma tupla vazia num `except` nunca casa.
    """

    nome = "dubla"
    ERROS_TRANSIENTES: tuple[type[BaseException], ...] = ()

    def __init__(self) -> None:
        self.modelo = "modelo-dubla"
        self.lotes_vistos: list[list[dict]] = []
        self.system_prompts: list[str] = []
        self._uso = Uso()
        self.fechado = False

    @property
    def uso(self) -> Uso:
        return self._uso

    def revisar_lote(
        self, system_prompt: str, lote: list[dict], numero_lote: int
    ) -> list[dict]:
        self.lotes_vistos.append(lote)
        self.system_prompts.append(system_prompt)
        # 100 tokens de entrada e 50 de saida por lote: numero redondo para a
        # conferencia de custo ser legivel a olho.
        self._uso = Uso(
            entrada=self._uso.entrada + 100,
            saida=self._uso.saida + 50,
            cache_leitura=self._uso.cache_leitura,
            cache_escrita=self._uso.cache_escrita,
        )

        achados = []
        for frag in lote:
            if ERRADO not in frag["texto"]:
                continue
            achados.append(
                {
                    "arquivo": frag["arquivo"],
                    # O trecho vem do fragmento REAL extraido pelo worker.
                    "trecho_original": ERRADO,
                    "sugestao": CERTO,
                    "justificativa": "Erro de grafia: falta o 't'.",
                    "categoria": "Ortografia",
                    "severidade": "Alta",
                    "objetivo": True,
                    "regra_origem": "",
                }
            )
        return achados

    def fechar(self) -> None:
        self.fechado = True


class TarefaSincrona:
    """
    Substitui `.delay()` por execucao em processo, sem broker.

    Guarda o resultado para que a falha de um elo apareca com o traceback de
    verdade. Sem isso, o unico sintoma seria `status = Falha` no banco — que e
    exatamente o tipo de diagnostico que este projeto passou dois dias
    perseguindo em 2026-08-01.
    """

    def __init__(self, tarefa) -> None:
        self._tarefa = tarefa
        self.resultados: list = []

    def delay(self, *args, **kwargs):
        resultado = self._tarefa.apply(args=args, kwargs=kwargs)
        self.resultados.append(resultado)
        return resultado

    def ultimo_erro(self) -> str:
        for r in reversed(self.resultados):
            if not r.successful():
                return "".join(
                    traceback.format_exception(
                        type(r.result), r.result, r.traceback
                        if isinstance(r.traceback, type(None)) else None
                    )
                ) or repr(r.result)
        return ""


# ---------------------------------------------------------------------------
# Fixtures: um PPTX e um SRT minimos, mas de verdade
# ---------------------------------------------------------------------------
def _slide_xml(*textos: str) -> str:
    runs = "".join(f"<a:r><a:t>{t}</a:t></a:r>" for t in textos)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f"<p:cSld><p:spTree><p:sp><p:txBody>{runs}</p:txBody></p:sp></p:spTree></p:cSld>"
        "</p:sld>"
    )


def montar_pptx(caminho: str) -> None:
    """
    PPTX minimo com o defeito em DOIS slides.

    Nao usa `python-pptx` pelo mesmo motivo que o sistema nao usa: a biblioteca
    reescreve o arquivo inteiro ao salvar, e o RF-035 depende de o resto do
    arquivo ficar byte a byte identico.
    """
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
            'package/2006/content-types"><Default Extension="xml" '
            'ContentType="application/xml"/></Types>',
        )
        # O namespace `p:` precisa ser DECLARADO: a validacao pos-edicao do
        # `pacote.py` reabre cada XML com `ET.fromstring`, e um prefixo sem
        # declaracao ("unbound prefix") reprova o pacote inteiro. A primeira
        # versao deste fixture escrevia `<p:presentation/>` cru e o sistema
        # recusou a entrega — barreira funcionando sobre um arquivo que ela
        # nem havia alterado.
        zf.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0"?><p:presentation xmlns:p="http://schemas.'
            'openxmlformats.org/presentationml/2006/main"/>',
        )
        zf.writestr(
            "ppt/slides/slide1.xml",
            _slide_xml("Bem-vindo ao curso", f"Damos {ERRADO} ao modulo anterior"),
        )
        zf.writestr(
            "ppt/slides/slide2.xml",
            _slide_xml(
                f"Damos {ERRADO} ao modulo anterior",
                f"Uma boa {ORTO_ERRADO} para a próxima tela",
            ),
        )
        # Arquivo que NAO deve ser tocado: serve de testemunha de que a
        # remontagem preserva o que nao foi corrigido.
        zf.writestr("ppt/media/nota.txt", "testemunha")


def montar_docx(caminho: str) -> None:
    """
    DOCX com o MESMO texto em tres paragrafos.

    Este fixture existe por um motivo especifico, e ele nao e "cobrir mais um
    formato": num DOCX todo fragmento tem `arquivo="word/document.xml"` e
    `elemento="paragrafo"` — os dois CONSTANTES. Era exatamente a condicao do
    defeito de 2026-08-02, em que a chave de reexpansao `(arquivo, elemento)`
    tinha um unico valor possivel e o dicionario descartava todas as
    ocorrencias menos a ultima: um termo repetido em 30 telas virava 1
    apontamento, o pacote corrigia 1 lugar e a tela informava "1 de 1
    aplicado".

    O PPTX NAO expoe esse defeito (medido: reintroduzindo a chave antiga, a
    secao do PPTX continua verde), porque ali o `arquivo` varia por slide.
    Sem este fixture, o E2E passaria por cima da regressao mais silenciosa que
    o projeto ja encontrou.
    """
    corpo = "".join(
        f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
        for t in (
            "Abertura do documento",
            f"Damos {ERRADO} ao modulo anterior",
            "Um paragrafo no meio",
            f"Damos {ERRADO} ao modulo anterior",
            f"Damos {ERRADO} ao modulo anterior",
        )
    )
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
            'package/2006/content-types"><Default Extension="xml" '
            'ContentType="application/xml"/></Types>',
        )
        zf.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
            '2006/main"><w:body>' + corpo + "</w:body></w:document>",
        )


SRT_ORIGINAL = (
    "1\r\n"
    "00:00:01,000 --> 00:00:04,000\r\n"
    "Bem-vindo ao treinamento.\r\n"
    "\r\n"
    "2\r\n"
    "00:00:04,500 --> 00:00:08,200\r\n"
    f"Damos {ERRADO} ao modulo\r\n"
    "anterior desta trilha.\r\n"
    "\r\n"
    "3\r\n"
    "00:00:09,000 --> 00:00:12,000\r\n"
    "Até a próxima aula.\r\n"
)


def montar_srt(caminho: str) -> None:
    """
    Legenda com CRLF de proposito.

    A primeira versao do extrator de `.srt` nao reconhecia NENHUMA legenda
    gerada no Windows: o `$` do modo MULTILINE nao casa antes do `\\r`. Um
    fixture com LF passaria por cima justamente do defeito que aquele achado
    documentou.
    """
    with open(caminho, "wb") as f:
        f.write(SRT_ORIGINAL.encode("utf-8"))


# ---------------------------------------------------------------------------
# Montagem do mundo
# ---------------------------------------------------------------------------
def montar():
    """Banco novo, usuario com acesso ao projeto, cliente e projeto ativos."""
    Base.metadata.create_all(engine)
    db = SessionLocal()

    usuario = Usuario(
        email="di@revvo.com.br", senha_hash="x",
        role=RoleUsuario.DI, is_active=True,
    )
    cliente = Cliente(nome="Cliente E2E", is_active=True)
    db.add_all([usuario, cliente])
    db.commit()

    projeto = ProjetoCurso(cliente_id=cliente.id, nome="Projeto E2E", is_active=True)
    db.add(projeto)
    db.commit()
    db.add(UsuarioProjeto(usuario_id=usuario.id, projeto_id=projeto.id))
    db.commit()

    # A sessao da API e SEPARADA da do worker de proposito: e assim em
    # producao, e um teste que compartilhasse a sessao esconderia qualquer
    # dependencia de commit entre os dois lados.
    def _sessao_da_api():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _sessao_da_api
    app.dependency_overrides[get_current_active_user] = lambda: usuario

    return db, TestClient(app), usuario, projeto


def revisar(cli, projeto_id: int, caminho: str, mime: str,
            telas: bool = False, parecer: bool = False) -> tuple[int, dict]:
    """
    Sobe um arquivo e devolve (revisao_id, corpo da resposta).

    `telas` marca a caixa de analise visual no envio. Existe desde o P0.2: o
    caminho que precisa de prova e justamente o de quem PEDE telas e nao as
    recebe — ate 2026-08-28 a cobertura declarava a analise so por ela ter
    sido pedida.

    `parecer` existe pela mesma razao, um item depois: ate 2026-09-01 o
    parecer podia falhar e nao deixar registro NENHUM (`parecer_json` nulo e
    o mesmo valor de "nao foi pedido"), e a revisao terminava `Concluido`.
    """
    with open(caminho, "rb") as f:
        resposta = cli.post(
            "/api/v1/upload/scorm",
            data={"projeto_id": projeto_id, "revisar_texto": "true",
                  "revisar_telas": "true" if telas else "false",
                  "revisar_parecer": "true" if parecer else "false"},
            files={"arquivo": (os.path.basename(caminho), f, mime)},
        )
    corpo = resposta.json() if resposta.content else {}
    return resposta.status_code, corpo


# ---------------------------------------------------------------------------
# 1. PPTX: o caminho completo, com aplicacao e download
# ---------------------------------------------------------------------------
def teste_pptx(db, cli, projeto, dubla, tarefa_processar, tarefa_aplicar) -> None:
    secao("1. PPTX: upload -> worker -> triagem -> pacote -> conferencia")

    caminho = os.path.join(_TMP, "curso.pptx")
    montar_pptx(caminho)

    codigo, corpo = revisar(
        cli, projeto.id, caminho,
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    checar(codigo == 202, "upload aceito com 202", f"{codigo}: {corpo}")
    if codigo != 202:
        return
    revisao_id = corpo["revisao_id"]

    # O worker rodou dentro do `.delay()` (duble sincrono).
    rev = db.get(RevisaoSCORM, revisao_id)
    db.refresh(rev)
    checar(
        rev.status == StatusRevisao.CONCLUIDO,
        "revisao terminou como Concluido",
        f"status={rev.status.value} erro={rev.erro!r}\n{tarefa_processar.ultimo_erro()}",
    )
    if rev.status != StatusRevisao.CONCLUIDO:
        return

    # --- O que a IA recebeu ------------------------------------------------
    textos_vistos = [f["texto"] for lote in dubla.lotes_vistos for f in lote]
    checar(
        any(ERRADO in t for t in textos_vistos),
        "o worker extraiu o texto com o defeito e o enviou a IA",
        f"textos={textos_vistos}",
    )
    # A deduplicacao continua sendo por PASSADA: o texto repetido nos 2 slides
    # vira UM fragmento, e cada passada o envia uma vez. O numero esperado sai
    # do REGISTRO da revisao, nao de uma constante — com um `2` chumbado aqui,
    # voltar para uma passada deixaria este teste vermelho sem nenhum defeito,
    # e alarme falso ensina a desligar a verificacao.
    _passadas = (rev.passadas() or {}).get("pedidas", 1)
    _vezes = sum(1 for t in textos_vistos if ERRADO in t)
    checar(
        _vezes == _passadas,
        "o texto repetido nos 2 slides foi deduplicado antes de gastar IA — "
        "enviado uma vez POR PASSADA, nao uma vez por slide",
        f"vezes={_vezes} passadas={_passadas}",
    )
    checar(
        len(dubla.lotes_vistos) >= 2,
        "mais de um lote foi enviado (lote 1 isolado + paralelos)",
        f"lotes={len(dubla.lotes_vistos)}",
    )
    checar(
        all(p == dubla.system_prompts[0] for p in dubla.system_prompts),
        "todos os lotes usaram o MESMO system prompt (cache do prompt)",
    )
    checar(dubla.fechado, "o provedor foi fechado no fim (achado W.4)")

    # --- Consumo e custo, dentro do pipeline real --------------------------
    lotes = len(dubla.lotes_vistos)
    esperado = (lotes * 100 / 1_000_000 * 10) + (lotes * 50 / 1_000_000 * 20)
    checar(
        rev.ia_tokens_entrada == lotes * 100 and rev.ia_tokens_saida == lotes * 50,
        "tokens de TODOS os lotes somados na revisao (nao so o ultimo)",
        f"entrada={rev.ia_tokens_entrada} saida={rev.ia_tokens_saida} lotes={lotes}",
    )
    checar(
        rev.ia_custo_usd is not None and abs(rev.ia_custo_usd - esperado) < 1e-9,
        "custo estimado congelado com a tabela de precos configurada",
        f"gravado={rev.ia_custo_usd} esperado={esperado}",
    )
    checar(
        rev.ia_provedor == "dubla" and rev.ia_modelo == "modelo-dubla",
        "provedor e modelo gravados na revisao",
        f"{rev.ia_provedor}/{rev.ia_modelo}",
    )

    # --- Apontamentos: reexpansao e rotulo de tela ------------------------
    r = cli.get(f"/api/v1/revisoes/{revisao_id}/apontamentos")
    checar(r.status_code == 200, "a tela de revisao responde 200", r.text[:150])
    dados = r.json()
    itens = dados["apontamentos"] if isinstance(dados, dict) else dados
    # Separados pelo trecho, e nao pela categoria: a dubla tambem responde
    # "Ortografia", entao categoria nao distingue as duas origens.
    itens_ia = [i for i in itens if ERRADO in (i["trecho_original"] or "")]
    itens_orto = [i for i in itens if ORTO_ERRADO in (i["trecho_original"] or "")]

    checar(
        len(itens_ia) == 2,
        "1 apontamento da IA virou 2 linhas — uma por ocorrencia real "
        "(reexpansao por ancora)",
        f"linhas da IA={len(itens_ia)} de {len(itens)} totais",
    )

    # --- Sanidade do proprio arnes (2026-09-08) ---------------------------
    # A metade 2 do veto do ORT-2 rebaixa correcao cuja SUGESTAO nao existe em
    # lingua nenhuma. Se `CERTO` deixar de ser palavra do dicionario, o defeito
    # plantado perde a auto-aplicacao e **17 verificacoes desta suite ficam
    # vermelhas de uma vez**, todas dizendo "a correcao nao foi escrita" — e
    # nenhuma delas aponta para a causa. Aconteceu ao vivo quando a regra
    # nasceu: o par era `concinuacao` -> `continuacao`, e `continuacao` sem
    # cedilha nao e portugues. Esta linha faz o arnes acusar a si mesmo antes.
    from app.services import dicionario as _dic  # noqa: PLC0415

    checar(
        _dic.conhece(CERTO) or _dic.conhece_em_ingles(CERTO),
        f"o destino do defeito plantado ({CERTO!r}) EXISTE no dicionario — "
        "senao o veto do ORT-2 rebaixa o proprio ajuste que esta suite aplica",
        f"{CERTO!r} nao consta no VERO nem no en_US: troque o par plantado por "
        "um cuja correcao chegue a uma palavra de verdade",
    )

    # --- ORT-1: a camada deterministica no pipeline de verdade -------------
    # A dubla de IA nunca viu `ORTO_ERRADO` (ela so responde sobre `ERRADO`),
    # entao este apontamento so pode ter vindo da verificacao deterministica.
    # E o que prova o ENCAIXE, e nao o modulo: `testar_ortografia` exercita a
    # funcao com 88 verificacoes e nao diria nada sobre ela estar ligada.
    checar(
        len(itens_orto) == 1,
        f"ORT-1: {ORTO_ERRADO!r} foi apontado sem NENHUMA chamada de IA "
        "(a dubla nao conhece esta palavra)",
        f"linhas de ortografia={len(itens_orto)} — se 0, o modulo existe e nao "
        "esta ligado ao worker",
    )
    if itens_orto:
        orto = itens_orto[0]
        checar(
            orto["sugestao"] == ORTO_CERTO,
            f"e a sugestao e {ORTO_CERTO!r}, pronta para ser aplicada",
            f"veio {orto['sugestao']!r}",
        )
        checar(
            orto["categoria"] == "Ortografia" and orto["objetivo"] is True,
            "nasce Ortografia e objetivo=True — o que o RF-035 aplica sozinho",
            f"categoria={orto['categoria']!r} objetivo={orto['objetivo']!r}",
        )
        checar(
            "Acordo" in (orto["justificativa"] or ""),
            "a justificativa cita a REGRA, nao um palpite de modelo",
            f"veio {orto['justificativa']!r}",
        )
        checar(
            orto["arquivo"] == "ppt/slides/slide2.xml",
            "e aponta o slide certo (ancoragem funcionou sobre o fragmento)",
            f"veio {orto['arquivo']!r}",
        )

    arquivos = sorted({i["arquivo"] for i in itens})
    checar(
        arquivos == ["ppt/slides/slide1.xml", "ppt/slides/slide2.xml"],
        "as duas ocorrencias apontam para slides DIFERENTES",
        f"{arquivos}",
    )
    telas = sorted({(i.get("tela_rotulo") or "") for i in itens})
    checar(
        telas == ["Slide 1", "Slide 2"],
        "cada linha traz o rotulo da tela (a coluna que ficou nula em 812 de 812)",
        f"{telas}",
    )
    checar(
        all(i.get("tela_estimada") is None for i in itens),
        "no PPTX o rotulo e DERIVADO do caminho, nao gravado — "
        "e por isso vale para as revisoes antigas",
        f"{[i.get('tela_estimada') for i in itens]}",
    )
    checar(
        all(i["status"] == StatusApontamento.PENDENTE.value for i in itens),
        "apontamento nasce Pendente — o sistema nunca corrige sozinho",
    )

    # --- Nada foi aplicado antes da decisao humana ------------------------
    r = cli.post(f"/api/v1/revisoes/{revisao_id}/aplicar")
    checar(
        r.status_code == 422,
        "aplicar sem triagem e recusado com 422 (fluxo invertido da v1.3)",
        f"{r.status_code}: {r.text[:150]}",
    )
    r = cli.get(f"/api/v1/revisoes/{revisao_id}/pacote")
    checar(
        r.status_code == 404,
        "download nao existe antes de gerar o pacote",
        str(r.status_code),
    )

    # --- Triagem em lote: aceita tudo que foi selecionado (decisao "b")
    # Historico: de 2026-08-28 (P0.1) a 2026-09-08 o lote so aceitava a
    # correcao deterministica e BLOQUEAVA as 2 da IA, que exigiam clique
    # individual. Em 2026-09-08 o responsavel decidiu o fluxo "marca tudo, le,
    # desmarca o que nao concorda, aceita" — e a barreira do APL-1 passou a
    # viver so na ESCRITA (pacote.separar_aprovados), nao na triagem.
    ids = [i["id"] for i in itens]
    lote = aceitar_todos(cli, revisao_id, ids)
    checar(lote.get("atualizados", 0) == 3,
           "o lote aceita os 3 selecionados de uma vez (decisao b, 2026-09-08)",
           str(lote))
    checar(lote.get("bloqueados", 0) == 0 and lote.get("itens_bloqueados") == [],
           "e nao bloqueia nada — a barreira que protege o arquivo e a da "
           "escrita, verificada no pacote abaixo", str(lote))
    r = cli.get(f"/api/v1/revisoes/{revisao_id}/apontamentos")
    dados_pos = r.json()
    itens_pos = dados_pos["apontamentos"] if isinstance(dados_pos, dict) else dados_pos
    checar(
        sum(1 for i in itens_pos if i["status"] == "Aceito") == 3,
        "e ao fim os 3 estao aceitos (2 da IA, um a um; 1 deterministico em "
        "lote) — o material chega inteiro ao pacote, pelo caminho certo",
        str([i["status"] for i in itens_pos]),
    )

    # --- Aplicacao --------------------------------------------------------
    r = cli.post(f"/api/v1/revisoes/{revisao_id}/aplicar")
    checar(
        r.status_code == 202,
        "aplicacao aceita depois da triagem",
        f"{r.status_code}: {r.text[:200]}",
    )
    db.expire_all()
    rev = db.get(RevisaoSCORM, revisao_id)
    checar(
        rev.status == StatusRevisao.CONCLUIDO and rev.caminho_pacote_revisado,
        "pacote gerado e caminho gravado",
        f"status={rev.status.value} pacote={rev.caminho_pacote_revisado}"
        f"\n{tarefa_aplicar.ultimo_erro()}",
    )
    resumo = json.loads(rev.resumo_aplicacao or "{}")
    checar(
        resumo.get("aplicados") == 3,
        "o resumo declara 3 ajustes aplicados — nao '1 de 1'",
        f"{resumo}",
    )

    # --- Download e conferencia byte a byte -------------------------------
    r = cli.get(f"/api/v1/revisoes/{revisao_id}/pacote")
    checar(r.status_code == 200, "download do pacote responde 200", str(r.status_code))
    checar(
        ".pptx" in r.headers.get("content-disposition", ""),
        "o arquivo entregue mantem a extensao .pptx (abre por duplo clique)",
        r.headers.get("content-disposition", ""),
    )

    entregue = os.path.join(_TMP, "revisado.pptx")
    with open(entregue, "wb") as f:
        f.write(r.content)

    with zipfile.ZipFile(entregue) as zf:
        nomes = set(zf.namelist())
        s1 = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        s2 = zf.read("ppt/slides/slide2.xml").decode("utf-8")
        testemunha = zf.read("ppt/media/nota.txt").decode("utf-8")

    checar(CERTO in s1 and ERRADO not in s1, "slide 1 corrigido no arquivo entregue")
    checar(
        CERTO in s2 and ERRADO not in s2,
        "slide 2 TAMBEM corrigido — a segunda ocorrencia nao saiu intacta",
        s2[:200],
    )
    checar(
        "Bem-vindo ao curso" in s1,
        "texto sem apontamento ficou intacto (nada de reformatar o arquivo)",
    )
    # A prova que fecha o ORT-1: a correcao deterministica chegou ao ARQUIVO,
    # nao so ao relatorio. Este e o unico verificador estatico do projeto que
    # escreve no pacote do cliente, e escrever e a razao de ele existir.
    checar(
        ORTO_CERTO in s2 and ORTO_ERRADO not in s2,
        f"ORT-1 no arquivo entregue: {ORTO_ERRADO!r} virou {ORTO_CERTO!r} sem "
        "IA nenhuma no caminho",
        s2[:250],
    )
    checar(testemunha == "testemunha", "arquivo nao relacionado preservado byte a byte")
    checar(
        nomes == {
            "[Content_Types].xml", "ppt/presentation.xml",
            "ppt/slides/slide1.xml", "ppt/slides/slide2.xml", "ppt/media/nota.txt",
        },
        "o pacote entregue tem exatamente os mesmos membros do original",
        f"{sorted(nomes)}",
    )

    # --- O original nunca foi tocado --------------------------------------
    with zipfile.ZipFile(caminho) as zf:
        original = zf.read("ppt/slides/slide1.xml").decode("utf-8")
    checar(
        ERRADO in original,
        "o arquivo ENVIADO pelo usuario continua com o texto original",
    )

    # --- Trilha de auditoria do caminho inteiro ---------------------------
    acoes = [
        log.acao for log in db.query(LogAuditoria)
        .filter(LogAuditoria.recurso == f"revisao:{revisao_id}").all()
    ]
    for esperada in (
        AcaoAuditoria.UPLOAD,
        AcaoAuditoria.APONTAMENTO_TRIAGEM,
        AcaoAuditoria.PACOTE_GERAR,
        AcaoAuditoria.PACOTE_BAIXAR,
    ):
        checar(esperada in acoes, f"trilha registrou {esperada.value}", f"{acoes}")

    return revisao_id


# ---------------------------------------------------------------------------
# 1b. DOCX: as tres ocorrencias no MESMO arquivo e no MESMO elemento
# ---------------------------------------------------------------------------
def teste_docx_ocorrencias(db, cli, projeto, dubla, tarefa_aplicar) -> None:
    secao("1b. DOCX: 3 ocorrencias no mesmo arquivo — todas corrigidas")

    caminho = os.path.join(_TMP, "roteiro.docx")
    montar_docx(caminho)

    codigo, corpo = revisar(
        cli, projeto.id, caminho,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    if not checar(codigo == 202, "upload de .docx aceito", f"{codigo}: {corpo}"):
        return
    revisao_id = corpo["revisao_id"]

    db.expire_all()
    rev = db.get(RevisaoSCORM, revisao_id)
    if not checar(
        rev.status == StatusRevisao.CONCLUIDO,
        "revisao do DOCX concluida",
        f"status={rev.status.value} erro={rev.erro!r}",
    ):
        return

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/apontamentos")
    dados = r.json()
    itens = dados["apontamentos"] if isinstance(dados, dict) else dados
    checar(
        len(itens) == 3,
        "1 apontamento da IA virou 3 linhas — arquivo e elemento sao CONSTANTES "
        "num DOCX, e a identidade vem da ancora",
        f"linhas={len(itens)}",
    )
    textos = [f["texto"] for lote in dubla.lotes_vistos for f in lote]
    _passadas = (rev.passadas() or {}).get("pedidas", 1)
    checar(
        sum(1 for t in textos if ERRADO in t) == _passadas,
        "ainda assim a IA recebeu o texto UMA vez POR PASSADA (a economia de "
        "token da deduplicacao nao muda com a revisao dupla)",
        f"vezes={sum(1 for t in textos if ERRADO in t)}",
    )

    ids = [i["id"] for i in itens]
    aceitar_todos(cli, revisao_id, ids)
    r = cli.post(f"/api/v1/revisoes/{revisao_id}/aplicar")
    checar(r.status_code == 202, "aplicacao do DOCX aceita", r.text[:200])

    db.expire_all()
    rev = db.get(RevisaoSCORM, revisao_id)
    resumo = json.loads(rev.resumo_aplicacao or "{}")
    checar(
        resumo.get("aplicados") == 3,
        "o resumo declara 3 aplicados — nao '1 de 1'",
        f"{resumo}\n{tarefa_aplicar.ultimo_erro()}",
    )

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/pacote")
    if not checar(r.status_code == 200, "download do DOCX responde 200",
                  str(r.status_code)):
        return
    entregue = os.path.join(_TMP, "revisado.docx")
    with open(entregue, "wb") as f:
        f.write(r.content)
    with zipfile.ZipFile(entregue) as zf:
        documento = zf.read("word/document.xml").decode("utf-8")

    checar(
        documento.count(CERTO) == 3,
        "as TRES ocorrencias foram corrigidas no arquivo entregue",
        f"corrigidas={documento.count(CERTO)}",
    )
    checar(
        ERRADO not in documento,
        "nenhuma ocorrencia sobrou intacta (o defeito silencioso de 2026-08-02)",
    )
    checar(
        "Um paragrafo no meio" in documento,
        "o paragrafo sem apontamento ficou intacto",
    )
    checar(
        ".docx" in r.headers.get("content-disposition", ""),
        "o arquivo entregue mantem a extensao .docx",
        r.headers.get("content-disposition", ""),
    )


# ---------------------------------------------------------------------------
# 2. SRT: o formato que nao e container
# ---------------------------------------------------------------------------
def teste_srt(db, cli, projeto, dubla, tarefa_processar, tarefa_aplicar) -> None:
    secao("2. SRT: o mesmo caminho, no formato que nao e container")

    caminho = os.path.join(_TMP, "aula.srt")
    montar_srt(caminho)

    codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
    checar(codigo == 202, "upload de .srt aceito com 202", f"{codigo}: {corpo}")
    if codigo != 202:
        return
    revisao_id = corpo["revisao_id"]

    db.expire_all()
    rev = db.get(RevisaoSCORM, revisao_id)
    checar(
        rev.status == StatusRevisao.CONCLUIDO,
        "revisao de legenda terminou como Concluido",
        f"status={rev.status.value} erro={rev.erro!r}\n{tarefa_processar.ultimo_erro()}",
    )
    if rev.status != StatusRevisao.CONCLUIDO:
        return

    textos = [f["texto"] for lote in dubla.lotes_vistos for f in lote]
    checar(
        any("00:00:" in t for t in textos) is False,
        "NENHUMA linha de tempo foi enviada a IA (corrigir tempo dessincroniza o video)",
        f"{textos}",
    )
    checar(
        any(t.strip() in ("1", "2", "3") for t in textos) is False,
        "o numero do bloco tambem nao foi enviado",
        f"{textos}",
    )
    checar(
        any("anterior desta trilha" in t and ERRADO in t for t in textos),
        "o bloco INTEIRO virou uma unidade (nao meia frase por linha de tela)",
        f"{textos}",
    )

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/apontamentos")
    dados = r.json()
    itens = dados["apontamentos"] if isinstance(dados, dict) else dados
    ids = [i["id"] for i in itens]
    checar(len(ids) == 1, "um apontamento na legenda", f"{len(ids)}")

    aceitar_todos(cli, revisao_id, ids)
    r = cli.post(f"/api/v1/revisoes/{revisao_id}/aplicar")
    checar(r.status_code == 202, "aplicacao da legenda aceita", r.text[:200])

    db.expire_all()
    rev = db.get(RevisaoSCORM, revisao_id)
    checar(
        rev.caminho_pacote_revisado is not None,
        "arquivo de legenda revisado gerado",
        f"status={rev.status.value}\n{tarefa_aplicar.ultimo_erro()}",
    )

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/pacote")
    checar(r.status_code == 200, "download da legenda responde 200", str(r.status_code))
    disposicao = r.headers.get("content-disposition", "")
    checar(
        ".srt" in disposicao and ".zip" not in disposicao,
        "a legenda volta como .srt, NAO como .zip",
        disposicao,
    )

    entregue = r.content.decode("utf-8")
    checar(CERTO in entregue and ERRADO not in entregue, "a legenda saiu corrigida")

    tempos_antes = [l for l in SRT_ORIGINAL.splitlines() if "-->" in l]
    tempos_depois = [l for l in entregue.splitlines() if "-->" in l]
    checar(
        tempos_antes == tempos_depois,
        "TODAS as linhas de tempo estao identicas (a sincronia com o video)",
        f"{tempos_depois}",
    )
    checar(
        [l for l in entregue.splitlines() if l.strip().isdigit()] ==
        [l for l in SRT_ORIGINAL.splitlines() if l.strip().isdigit()],
        "a numeracao dos blocos nao mudou",
    )
    checar(
        entregue.count("\n\n") == SRT_ORIGINAL.replace("\r", "").count("\n\n")
        or entregue.count("\r\n\r\n") == SRT_ORIGINAL.count("\r\n\r\n"),
        "a contagem de blocos nao mudou (linha em branco parte o bloco)",
    )


# ---------------------------------------------------------------------------
# 3. O que acontece quando a IA nao responde nada util
# ---------------------------------------------------------------------------
def teste_sem_achado(db, cli, projeto) -> None:
    secao("3. Sem achado nenhum: conclui limpo, e nao 'Parcial' nem 'Falha'")

    class SemAchado(ProvedorDubla):
        def revisar_lote(self, system_prompt, lote, numero_lote):
            super().revisar_lote(system_prompt, lote, numero_lote)
            return []

    dubla = SemAchado()
    tasks.criar_provedor = lambda *a, **k: dubla

    caminho = os.path.join(_TMP, "limpo.srt")
    with open(caminho, "wb") as f:
        f.write(
            b"1\r\n00:00:01,000 --> 00:00:03,000\r\nTexto sem nenhum problema.\r\n"
        )

    codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
    if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
        return

    db.expire_all()
    rev = db.get(RevisaoSCORM, corpo["revisao_id"])
    checar(
        rev.status == StatusRevisao.CONCLUIDO,
        "zero apontamento com todos os lotes OK = Concluido (nao Parcial)",
        f"{rev.status.value}",
    )
    checar(
        len(list(rev.apontamentos)) == 0,
        "nenhum apontamento gravado",
        f"{len(list(rev.apontamentos))}",
    )
    checar(
        rev.ia_tokens_entrada and rev.ia_tokens_entrada > 0,
        "o consumo foi registrado mesmo sem achado (a chamada foi paga)",
        f"{rev.ia_tokens_entrada}",
    )


def teste_todos_os_lotes_perdidos(db, cli, projeto) -> None:
    secao("4. Todos os lotes falhando: Falha com motivo, jamais 'Parcial'")

    class SempreQuebra(ProvedorDubla):
        def revisar_lote(self, system_prompt, lote, numero_lote):
            from app.core.erros import ErroFornecedorIA

            # `status_http`, e nao `status` (2026-08-06). Este dubla nasceu com
            # `status=400` e levantava um `TypeError` na propria construcao da
            # excecao: por mais de tres dias esta secao ficou VERDE provando
            # que "lote que quebra vira Falha" com um lote que quebrava pelo
            # defeito do dubla, nao pela recusa de credito que ele simula. O
            # que o revelou foi passar a exigir a CAUSA no texto entregue —
            # `bool(rev.erro)` era verdadeiro para os dois mundos.
            raise ErroFornecedorIA(
                "Your credit balance is too low to access the API.",
                status_http=400,
            )

    dubla = SempreQuebra()
    tasks.criar_provedor = lambda *a, **k: dubla

    caminho = os.path.join(_TMP, "quebrado.srt")
    with open(caminho, "wb") as f:
        f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\nQualquer texto aqui.\r\n")

    codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
    if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
        return

    db.expire_all()
    rev = db.get(RevisaoSCORM, corpo["revisao_id"])
    checar(
        rev.status == StatusRevisao.FALHA,
        "revisao sem NENHUM lote revisado termina como Falha "
        "(era 'Concluido Parcial' com zero apontamentos ate 2026-08-01)",
        f"{rev.status.value}",
    )
    checar(
        bool(rev.erro),
        "o motivo ficou gravado na revisao, nao so no terminal do worker",
        f"erro={rev.erro!r}",
    )
    # A CAUSA, e nao so "algo deu errado" (2026-08-06). Ate esta data a
    # mensagem de todos-os-lotes-perdidos era fixa — "a IA recusou ou nao
    # respondeu" mais um "verifique o provedor" vago —, e a causa real de cada
    # lote morria no `logger.exception`. Aqui o dubla levanta uma recusa por
    # falta de credito: se o texto entregue nao disser "credito", a causa nao
    # atravessou o caminho (worker -> banco -> rota) e o revisor volta a nao
    # ter o que fazer com a falha.
    checar(
        "credito" in (rev.erro or "").lower(),
        "e a causa REAL do lote atravessa ate o banco (nao so 'a IA recusou')",
        f"erro={rev.erro!r}",
    )
    r = cli.get(f"/api/v1/revisoes/{corpo['revisao_id']}/status")
    checar(
        r.status_code == 200 and (r.json().get("erro") or ""),
        "e a causa chega a quem clicou, pela rota de status",
        r.text[:200],
    )


# ---------------------------------------------------------------------------
# 5. O caminho de volta (2026-08-05)
# ---------------------------------------------------------------------------
def teste_caminho_de_volta(db, cli, projeto) -> None:
    """
    Fechar a pagina nao pode custar uma revisao.

    Nasceu de um relato de uso: *"sai e voltei e perdi uma revisao"*. Nada
    havia se perdido — a revisao #44 estava inteira no banco, `Concluido`, com
    176 apontamentos e US$ 1,60 ja pagos. O que faltava era o **caminho de
    volta**: `revisaoAtual` mora em memoria no JavaScript, e sair da pagina a
    zera. `GET /api/v1/revisoes` (RF-022) existia no backend **desde o inicio**
    e nenhuma linha da tela o chamava.

    Isto e a familia do FEAT-13 (`progresso.tocar()` criado sem chamador) e a
    razao de a **ultima** verificacao daqui olhar o JavaScript: um teste que so
    exercitasse o endpoint ficaria **verde** com a tela sem nenhum caminho ate
    ele — que e exatamente o estado em que o defeito viveu.

    Triagem PARCIAL de proposito. Se todos os apontamentos fossem decididos,
    `total_pendentes` seria 0 e um campo constantemente zero passa em qualquer
    assercao — a mesma armadilha do fixture de DOCX do ROB-1, em que a mutacao
    passou verde porque o formato exercitado nao continha o caso.
    """
    secao("5. O caminho de volta: fechar a pagina nao perde a revisao")

    caminho = os.path.join(_TMP, "voltar.pptx")
    montar_pptx(caminho)
    codigo, corpo = revisar(
        cli, projeto.id, caminho,
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
        return
    revisao_id = corpo["revisao_id"]

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/apontamentos")
    itens = r.json().get("apontamentos", [])
    if not checar(len(itens) >= 2, "a revisao produziu apontamentos", str(len(itens))):
        return

    # Decide UM so: e o estado de quem foi interrompido no meio da triagem.
    # Pela rota INDIVIDUAL de proposito — desde o P0.1 o lote nao alcanca
    # apontamento da IA, e aqui o que importa e o estado "um decidido, o resto
    # pendente", nao por qual porta ele foi decidido.
    r = cli.put(f"/api/v1/apontamentos/{itens[0]['id']}",
                json={"status": StatusApontamento.ACEITO.value})
    checar(r.status_code == 200, "um apontamento decidido, os demais pendentes",
           r.text[:150])
    esperado_pendentes = len(itens) - 1

    # --- "Saiu e voltou": a tela remonta a partir da LISTA, sem nenhum id em
    #     memoria. E o unico caminho que existe depois de um F5.
    r = cli.get("/api/v1/revisoes?limite=20")
    if not checar(r.status_code == 200, "a lista de revisoes responde", r.text[:150]):
        return
    linhas = r.json()

    linha = next((x for x in linhas if x["id"] == revisao_id), None)
    if not checar(linha is not None, "a revisao recem-criada aparece na lista"):
        return

    checar(
        linha["nome_arquivo_original"] == "voltar.pptx",
        "a linha traz o nome do arquivo — e por ele que a pessoa reconhece "
        "qual revisao e a dela",
        repr(linha.get("nome_arquivo_original")),
    )
    checar(
        linha["total_pendentes"] == esperado_pendentes,
        f"a lista diz quantos faltam triar ({esperado_pendentes}), nao so o total",
        f"total_pendentes={linha['total_pendentes']} de "
        f"total_apontamentos={linha['total_apontamentos']}",
    )
    # A trava contra o campo constante: se `total_pendentes` fosse uma copia de
    # `total_apontamentos` (filtro de status desligado), a verificacao acima
    # continuaria passando em toda revisao nao triada.
    checar(
        linha["total_pendentes"] < linha["total_apontamentos"],
        "pendentes e MENOR que o total — prova que o filtro por status filtra, "
        "e nao que os dois campos sao o mesmo numero",
        f"{linha['total_pendentes']} vs {linha['total_apontamentos']}",
    )
    checar(
        bool(linha.get("data_expiracao")),
        "a linha diz ATE QUANDO da para reabrir — a pergunta de quem perdeu "
        "uma revisao nao e 'quais existem?', e 'a minha ainda da?'",
        repr(linha.get("data_expiracao")),
    )

    # Retencao em HORAS (2026-08-16, decisao da §6 do plano): o carimbo usa
    # RETENCAO_RELATORIO_HORAS — producao roda com 24 h; aqui, sem a
    # variavel, valem os 30 dias de sempre (720 h). Um carimbo que voltasse
    # a contar DIAS com o numero de horas (720 DIAS) estoura a janela; um
    # fixo em 30 dias ignoraria a variavel que a producao vai usar.
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    expira = _dt.fromisoformat(str(linha["data_expiracao"]))
    if expira.tzinfo is None:
        expira = expira.replace(tzinfo=_tz.utc)
    delta_horas = (expira - _dt.now(_tz.utc)).total_seconds() / 3600
    checar(
        abs(delta_horas - tasks.RETENCAO_RELATORIO_HORAS) < 1.0,
        "o prazo e RETENCAO_RELATORIO_HORAS a frente da conclusao — a "
        "retencao conta em horas desde a decisao de 24 h da producao",
        f"delta={delta_horas:.1f}h esperado={tasks.RETENCAO_RELATORIO_HORAS}h",
    )

    # --- Reabrir: e o mesmo caminho do fim do processamento (status -> ...
    #     -> apontamentos), e por isso a tela nao precisou de tela nova.
    r = cli.get(f"/api/v1/revisoes/{revisao_id}/status")
    checar(
        r.status_code == 200 and r.json().get("terminal") is True,
        "reabrir cai em estado terminal e a tela vai direto aos resultados",
        r.text[:200],
    )

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/apontamentos")
    devolvidos = r.json().get("apontamentos", [])
    checar(
        len(devolvidos) == len(itens),
        "todos os apontamentos voltam",
        f"{len(devolvidos)} de {len(itens)}",
    )
    aceitos = [a for a in devolvidos if a["status"] == StatusApontamento.ACEITO.value]
    checar(
        len(aceitos) == 1 and aceitos[0]["id"] == itens[0]["id"],
        "a triagem ja feita volta COMO ESTAVA — reabrir nao pode significar "
        "recomecar a decidir",
        f"aceitos={[a['id'] for a in aceitos]}",
    )

    # --- A tela chama o endpoint (a verificacao que pega o defeito real) ----
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    js = os.path.join(raiz, "app", "static", "app.js")
    with open(js, encoding="utf-8") as fh:
        fonte = fh.read()
    # A LISTA, nao uma sub-rota: `/api/v1/revisoes/{id}/status` e outra coisa e
    # sempre existiu. Por isso o proximo caractere nao pode ser `/` — e por isso
    # tambem nao se exige `?limite=20` literal, que tornaria a verificacao
    # vermelha num refactor legitimo do parametro. Alarme falso ensina a
    # desligar a verificacao, e a proxima seria a verdadeira.
    chama_a_lista = re.search(r"""["']/api/v1/revisoes(?![/\w])""", fonte)
    checar(
        bool(chama_a_lista),
        "a TELA chama a lista de revisoes — endpoint sem chamador foi o "
        "defeito de verdade, e ele nao aparece em nenhuma assercao de API",
        "nenhuma chamada a /api/v1/revisoes (a lista) em app/static/app.js",
    )
    checar(
        "carregarHistorico()" in fonte and "data-abrir" in fonte,
        "e existe o botao que reabre a revisao a partir da lista",
    )


# ---------------------------------------------------------------------------
# 6. A configuracao escolhida na tela CHEGA ao worker (CFG-1, 2026-08-06)
# ---------------------------------------------------------------------------
def teste_config_ia_chega_ao_worker(db, cli, projeto) -> None:
    """
    Nasceu de uma mutacao que passou VERDE.

    Apagar a consulta a configuracao no worker — deixando `criar_provedor()`
    seco, como era antes — nao deixava nada vermelho. O `testar_ia` conferia a
    ligacao por GREP DE FONTE (`"svc_config_ia.resolver(" in fonte`), e o
    arquivo continha a string em outros dois pontos (visual e parecer): a
    string sobrevivia, a leitura do texto nao acontecia mais. E o mesmo tropeço
    registrado na v3.0 — "a mutacao nao apagou a string, so fez a leitura nunca
    acontecer".

    A verificacao certa e COMPORTAMENTAL: gravar a configuracao como a tela
    grava e capturar o que o worker PEDE a fabrica. Se a escolha da plataforma
    nao chegar, a tela de Cadastro salva uma preferencia que o worker ignora —
    e ninguem descobre antes da fatura.
    """
    from app.db.models import ConfiguracaoIA

    secao("6. A escolha da tela chega ao worker (nao so ao banco)")

    # Como a tela grava: par completo, provedor e modelo juntos.
    db.add(ConfiguracaoIA(tipo="texto", provedor="gemini",
                          modelo="gemini-3.5-flash"))
    db.commit()

    pedidos: list[tuple] = []
    dubla = ProvedorDubla()

    def fabrica_espia(*args, **kwargs):
        pedidos.append((args, kwargs))
        return dubla

    tasks.criar_provedor = fabrica_espia

    caminho = os.path.join(_TMP, "config.srt")
    with open(caminho, "wb") as f:
        f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\nBem vindo ao curso.\r\n")

    codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
    if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
        return

    checar(bool(pedidos),
           "o worker pediu um provedor a fabrica", f"{len(pedidos)} pedido(s)")
    if not pedidos:
        return

    args, _kwargs = pedidos[0]
    checar(len(args) >= 2,
           "e pediu com PROVEDOR E MODELO explicitos — `criar_provedor()` seco "
           "ignoraria a escolha da tela e cairia no .env",
           f"argumentos: {args!r}")
    checar(args[:2] == ("gemini", "gemini-3.5-flash"),
           "com exatamente o par gravado na plataforma", f"{args[:2]!r}")

    # E o inverso: sem configuracao, volta a herdar o `.env` fixado no topo
    # deste script (`IA_TEXTO_PROVEDOR=anthropic`). Sem esta metade, uma
    # implementacao que chumbasse "gemini" passaria na verificacao de cima.
    db.query(ConfiguracaoIA).filter(ConfiguracaoIA.tipo == "texto").delete()
    db.commit()
    pedidos.clear()

    caminho2 = os.path.join(_TMP, "config2.srt")
    with open(caminho2, "wb") as f:
        f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\nBem vindo de novo.\r\n")
    codigo, corpo = revisar(cli, projeto.id, caminho2, "text/plain")
    checar(codigo == 202, "segundo upload aceito", f"{codigo}: {corpo}")
    if pedidos:
        args, _ = pedidos[0]
        checar(args[0] == "anthropic",
               "sem linha no banco, o worker volta a herdar o .env — a "
               "configuracao da tela e um degrau ACIMA do arquivo, nao um "
               "substituto que apaga o piso",
               f"{args[:2]!r}")


# ---------------------------------------------------------------------------
# 7. A versao do prompt chega a IA E fica gravada na revisao (2026-08-12)
# ---------------------------------------------------------------------------
def teste_versao_do_prompt(db, cli, projeto) -> None:
    """
    Duas perguntas que so o caminho inteiro responde.

    A primeira: o texto que a IA recebe e o da versao configurada? O dublê
    guarda o system prompt, entao aqui se compara o que CHEGOU com o que
    `prompts.montar` produz — nao com o que o worker diz que mandou.

    A segunda, e e a que nenhum teste de peca alcanca: `revisoes_scorm.
    prompt_versao` fica preenchida? Sem isso, comparar duas revisoes depois do
    fato exigiria adivinhar qual prompt estava configurado no dia — e a v3.6
    mediu que o mesmo prompt varia 8,7 pontos entre rodadas, o que torna a
    adivinhacao inutil. A coluna e a diferenca entre medir e achar.
    """
    from app.services import prompts as svc_prompts

    secao("7. Versao do prompt: chega a IA e fica gravada na revisao")

    original = os.environ.get("IA_PROMPT_VERSAO")
    prompts_vistos: list[str] = []

    class DublaQueGuardaPrompt(ProvedorDubla):
        def revisar_lote(self, system_prompt, lote, numero_lote):
            prompts_vistos.append(system_prompt)
            return super().revisar_lote(system_prompt, lote, numero_lote)

    try:
        for versao in (svc_prompts.V1, svc_prompts.V2):
            os.environ["IA_PROMPT_VERSAO"] = versao
            prompts_vistos.clear()
            tasks.criar_provedor = lambda *a, **k: DublaQueGuardaPrompt()

            caminho = os.path.join(_TMP, f"prompt-{versao}.srt")
            with open(caminho, "wb") as f:
                f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                        b"O aumento dos prazos geram atraso.\r\n")
            codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
            if not checar(codigo == 202, f"upload aceito ({versao})",
                          f"{codigo}: {corpo}"):
                continue

            rev = (db.query(RevisaoSCORM)
                   .order_by(RevisaoSCORM.id.desc()).first())
            db.refresh(rev)
            checar(rev.prompt_versao == versao,
                   f"a revisao gravou prompt_versao={versao}",
                   f"gravou {rev.prompt_versao!r}")

            if not checar(bool(prompts_vistos),
                          f"a IA recebeu um system prompt ({versao})"):
                continue
            esperado = svc_prompts.montar(
                versao,
                regras_formatadas="- (nenhuma regra especifica cadastrada "
                                  "para este projeto)",
                categorias_formatadas=tasks._formatar_categorias(None),
                bloco_criterios=tasks._formatar_criterios({}),
            )
            checar(prompts_vistos[0] == esperado,
                   f"e o texto que chegou e o do {versao}, byte a byte",
                   f"{len(prompts_vistos[0])} chars recebidos, "
                   f"{len(esperado)} esperados")
            marca = "silenciosamente" in prompts_vistos[0]
            checar(marca if versao == svc_prompts.V2 else not marca,
                   f"o conteudo exclusivo do v2 aparece SO no v2 ({versao})")

        # Versao invalida: a revisao tem de FALHAR com a causa, e nao rodar com
        # o v1 fingindo que a configuracao foi respeitada.
        os.environ["IA_PROMPT_VERSAO"] = "v9"
        prompts_vistos.clear()
        caminho = os.path.join(_TMP, "prompt-invalido.srt")
        with open(caminho, "wb") as f:
            f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\nTexto qualquer.\r\n")
        codigo, _ = revisar(cli, projeto.id, caminho, "text/plain")
        rev = db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first()
        db.refresh(rev)
        checar(rev.status == StatusRevisao.FALHA,
               "versao de prompt inexistente FALHA a revisao em vez de cair no "
               "v1 em silencio", f"status={rev.status}")
        checar(not prompts_vistos,
               "e nenhuma chamada paga foi feita com a configuracao errada")
    finally:
        if original is None:
            os.environ.pop("IA_PROMPT_VERSAO", None)
        else:
            os.environ["IA_PROMPT_VERSAO"] = original


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 10. Revisao DUPLA: o worker olha o texto duas vezes (2026-08-28)
# ---------------------------------------------------------------------------
def teste_revisao_dupla_no_worker(db, cli, projeto) -> None:
    """
    A pergunta que so o caminho inteiro responde: o worker chama a IA DUAS
    vezes por lote, e o registro disso chega ao banco?

    Decisao do responsavel em 2026-08-28, depois do gabarito do Santander: a
    revisao de texto e dupla por padrao e quem envia NAO escolhe. O ganho esta
    medido na v3.6 — 27% dos casos perdidos mudam entre execucoes identicas.

    Por que aqui e nao so no `testar_falhas`: la o dublê substitui
    `_executar_lotes`, entao aquelas verificacoes provam o CONSUMIDOR da
    contagem e nao podem provar que a segunda passada existe. E a coluna
    `passadas_json` e preenchida na TAREFA, depois de `_revisar_fragmentos`
    retornar — codigo que nenhum teste de peca alcanca. E a licao do
    `testar_e2e` §5: capacidade sem consumidor passa por toda assercao de API.

    A verificacao mais forte da secao e a do apontamento EXCLUSIVO da segunda
    passada: ela nao pergunta quantas chamadas houve, pergunta se o achado que
    so a segunda passada viu chegou ao relatorio. Um `for` que rodasse duas
    vezes e descartasse a segunda lista passaria na contagem e falharia aqui.
    """
    secao("10. Revisao dupla: o worker olha o texto duas vezes")

    guardado = os.environ.get("IA_PASSADAS_TEXTO")
    chamadas: list[tuple[int, int]] = []

    class DublaQuePassaDuasVezes(ProvedorDubla):
        """
        Responde DIFERENTE em cada passada, de proposito.

        Um dublê que devolvesse a mesma lista nas duas passadas nao
        distinguiria "uniu as duas" de "usou so a primeira" — as duas
        hipoteses produzem o mesmo relatorio. Aqui a segunda passada acha um
        erro que a primeira nao achou, e ele TEM de aparecer.
        """

        def __init__(self) -> None:
            super().__init__()
            self.vistas: dict[int, int] = {}

        def revisar_lote(self, system_prompt, lote, numero_lote):
            self.vistas[numero_lote] = self.vistas.get(numero_lote, 0) + 1
            vez = self.vistas[numero_lote]
            chamadas.append((numero_lote, vez))
            achados = super().revisar_lote(system_prompt, lote, numero_lote)
            if vez >= 2:
                # Achado que SO a segunda passada viu. Trecho tirado do lote
                # de verdade, como manda o ROB-1: dublê que inventa trecho
                # testa a si mesmo.
                for frag in lote:
                    texto = frag.get("texto") or ""
                    if "segunda" in texto:
                        achados = list(achados) + [{
                            "arquivo": frag["arquivo"],
                            "categoria": "Ortografia",
                            "trecho_original": texto,
                            "sugestao": texto.replace("segunda", "SEGUNDA"),
                            "justificativa": "achado exclusivo da 2a passada",
                            "severidade": "Baixa",
                            "objetivo": False,
                        }]
                        break
            return achados

    dubla = DublaQuePassaDuasVezes()
    try:
        os.environ["IA_PASSADAS_TEXTO"] = "2"
        tasks.criar_provedor = lambda *a, **k: dubla

        caminho = os.path.join(_TMP, "dupla.srt")
        with open(caminho, "wb") as f:
            # `ERRADO` e a CONSTANTE, nao uma copia. Escrever a palavra a
            # mao aqui foi o que fez esta secao ficar vermelha quando o par
            # plantado mudou (2026-09-08): a dubla base so responde sobre
            # `ERRADO`, entao o apontamento CONCORDANTE — o que as duas
            # passadas veem — simplesmente nao existia, e `comuns` ficava
            # vazia. E a licao do ARQ-1: a trava e IDENTIDADE, nao igualdade.
            f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                    b"Texto para a segunda passada conferir.\r\n"
                    b"\r\n2\r\n00:00:04,000 --> 00:00:06,000\r\n"
                    + f"Erro de {ERRADO} visto pelas duas.\r\n".encode())
        codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
        if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
            return

        rev = db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first()
        db.refresh(rev)

        checar(bool(dubla.vistas) and all(v == 2 for v in dubla.vistas.values()),
               "cada lote foi enviado a IA DUAS vezes pelo worker real",
               f"vistas={dubla.vistas}")
        checar(sorted(v for _n, v in chamadas) == [1, 1] * (len(chamadas) // 2)
               or {v for _n, v in chamadas} == {1, 2},
               "as duas passadas sao numeradas (1 e 2), nao a mesma repetida",
               str(chamadas))

        # O registro: sem ele a cobertura teria de AFIRMAR a constante.
        registrado = rev.passadas()
        if checar(registrado is not None,
                  "a revisao gravou `passadas_json` — o registro que permite "
                  "ao relatorio declarar quantas vezes o texto foi olhado",
                  f"passadas_json={rev.passadas_json!r}"):
            checar(registrado.get("pedidas") == 2,
                   "e ele diz DUAS passadas", str(registrado))
            checar(registrado.get("lotes_com_uma_passada") == 0,
                   "sem lote de meia passada neste caminho", str(registrado))

        # A prova de que a UNIAO acontece: o achado exclusivo da 2a passada
        # esta no relatorio.
        trechos = [a.sugestao or "" for a in rev.apontamentos]
        checar(any("SEGUNDA" in t for t in trechos),
               "o apontamento que SO a segunda passada achou esta no "
               "relatorio — a uniao acontece, a segunda lista nao e "
               "descartada", str(trechos)[:200])

        # --- P0.6: a marca de concordancia CHEGA AO BANCO ----------------
        # O `testar_politica_aplicacao` prova que a politica rebaixa o
        # divergente, e o `testar_falhas` prova que a uniao o marca. Nenhum
        # dos dois prova que a marca e PERSISTIDA — e sem isso a coluna nasce
        # nula, a politica nunca rebaixa e as duas secoes ficam verdes.
        marcas = {a.sugestao: a.passadas_que_acharam for a in rev.apontamentos}
        exclusivo = [v for k, v in marcas.items() if "SEGUNDA" in k]
        checar(exclusivo and exclusivo[0] == 1,
               "o achado que SO a segunda passada viu foi gravado com "
               "`passadas_que_acharam=1` — a marca chega ao banco, nao para "
               "na memoria do worker", str(marcas))
        comuns = [v for k, v in marcas.items() if "SEGUNDA" not in k]
        checar(comuns and all(v == 2 for v in comuns),
               "e os que as DUAS passadas viram foram gravados com 2",
               str(marcas))

        # E a politica, lendo a marca, rebaixa o divergente.
        divergentes = [a for a in rev.apontamentos
                       if a.passadas_que_acharam == 1]
        checar(divergentes and all(
            not a.permite_aprovacao_em_massa for a in divergentes),
            "e o divergente NAO pode ser aceito em massa — a marca no banco "
            "muda o comportamento, que e a razao de ela existir",
            str([(a.id, a.permite_aprovacao_em_massa) for a in divergentes]))

        # E a cobertura DECLARA, para quem le a tela.
        from app.services import cobertura as mod_cobertura
        quadro = mod_cobertura.descrever(db, rev)
        checar(any("2 vezes" in x for x in quadro["revisado"]),
               "e a tela declara a revisao dupla em vez de deixar o revisor "
               "supor", str(quadro["revisado"]))

        # --- Uma passada: o mesmo caminho, sem promessa a mais ------------
        # Operar com `IA_PASSADAS_TEXTO=1` tem de produzir UMA chamada por
        # lote e uma cobertura CALADA. Sem esta metade, um codigo que
        # ignorasse a variavel e sempre dobrasse ficaria verde acima.
        os.environ["IA_PASSADAS_TEXTO"] = "1"
        dubla_simples = DublaQuePassaDuasVezes()
        tasks.criar_provedor = lambda *a, **k: dubla_simples
        caminho = os.path.join(_TMP, "simples.srt")
        with open(caminho, "wb") as f:
            f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                    b"Texto para a segunda passada conferir.\r\n")
        codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
        if checar(codigo == 202, "upload aceito (uma passada)",
                  f"{codigo}: {corpo}"):
            rev1 = db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first()
            db.refresh(rev1)
            checar(all(v == 1 for v in dubla_simples.vistas.values()),
                   "com IA_PASSADAS_TEXTO=1 cada lote vai a IA UMA vez — a "
                   "variavel e obedecida, nao decorativa",
                   f"vistas={dubla_simples.vistas}")
            reg1 = rev1.passadas()
            checar(reg1 is not None and reg1.get("pedidas") == 1,
                   "e o registro grava UMA passada", str(reg1))
            quadro1 = mod_cobertura.descrever(db, rev1)
            checar(not any("vezes" in x for x in quadro1["revisado"]),
                   "e a cobertura fica calada em vez de prometer duas",
                   str(quadro1["revisado"]))
    finally:
        if guardado is None:
            os.environ.pop("IA_PASSADAS_TEXTO", None)
        else:
            os.environ["IA_PASSADAS_TEXTO"] = guardado



# ---------------------------------------------------------------------------
# P0.1 — a barreira da aprovacao em massa, do endpoint ate o pacote
# ---------------------------------------------------------------------------
def teste_barreira_de_massa(db, cli, projeto, dubla, tarefa_aplicar) -> None:
    """
    Aceitar em lote so alcanca o que a politica marcou como `em_massa`.

    O defeito, conferido no codigo em 2026-08-28:
    `Apontamento.permite_aprovacao_em_massa` existia desde o APL-1
    (2026-08-14) e **nao tinha um unico consumidor** fora do proprio teste — e
    o teste era `hasattr`, a armadilha exata do FEAT-13. O nivel `individual`
    era um rotulo sem mecanismo.

    E o dano nao parava na triagem. Na geracao do pacote o sistema so ve
    `status == Aceito`, e `pode_ser_aplicado` e verdadeiro para `individual`
    E para `em_massa` — nao ha como saber se aquele "Aceito" saiu de um clique
    ou de um lote de 400. Medido no banco: **514 dos 2.230 apontamentos sao
    `individual`**, e todos eles, aceitos em lote, iam para o arquivo do
    cliente.

    Por isso esta secao atravessa politica -> endpoint -> status -> PACOTE.
    Verificar a propriedade do modelo nao prova nada: ela ja existia, e ja
    estava certa, enquanto o sistema a ignorava.
    """
    secao("P0.1. Aprovacao em massa: a barreira esta no SERVIDOR")

    from app.db.models import (Apontamento, CategoriaApontamento,
                               EscopoApontamento, SeveridadeApontamento,
                               StatusApontamento)
    from app.services import politica_aplicacao as pol

    # Reusa a revisao concluida mais recente COM pacote possivel.
    rev = (db.query(RevisaoSCORM)
           .filter(RevisaoSCORM.status == StatusRevisao.CONCLUIDO)
           .order_by(RevisaoSCORM.id.desc()).first())
    if not checar(rev is not None, "ha uma revisao concluida para usar"):
        return

    def novo_apontamento(**kw):
        """Cria um apontamento nesta revisao, com padroes seguros."""
        base = dict(
            revisao_id=rev.id,
            arquivo="ppt/slides/slide1.xml",
            tipo_elemento="slide",
            trecho_original="texto de origem",
            sugestao="texto corrigido",
            justificativa="porque sim",
            severidade=SeveridadeApontamento.MEDIA,
            escopo=EscopoApontamento.TEXTO,
            status=StatusApontamento.PENDENTE,
            objetivo=True,
            ancora=json.dumps({"t": "span", "ini": 0, "fim": 5, "cod": "html"}),
            grupo_ocorrencia="g-teste",
        )
        base.update(kw)
        a = Apontamento(**base)
        db.add(a)
        db.commit()
        db.refresh(a)
        return a

    # --- Os quatro tipos que o pedido nomeia -----------------------------
    # 1. Sugestao EDITORIAL da IA marcada como objetiva. E o caso real do
    #    APL-1: 52 reescritas editoriais chegavam ao pacote porque a IA marcou
    #    um booleano. `objetivo=True` de proposito — a barreira nao pode
    #    depender desse campo.
    editorial = novo_apontamento(
        categoria=CategoriaApontamento.CLAREZA, objetivo=True,
        justificativa="reescrita para clareza",
    )
    # 2. ORT-1: correcao deterministica, e a CITACAO da regra e o criterio —
    #    uma correcao que nao explica qual regra aplicou nao e tratada como
    #    deterministica. Sem "o Acordo" na justificativa, isto cairia em
    #    ORIGEM_IA. (Meu primeiro fixture escrevia "[Vocabulario]" no comeco,
    #    que e o marcador do ORT-2 — outra camada, outro nivel. O teste
    #    acusou, e o codigo estava certo.)
    ort1 = novo_apontamento(
        categoria=CategoriaApontamento.ORTOGRAFIA, objetivo=True,
        justificativa="grafia abolida pelo Acordo Ortografico de 1990",
    )
    # 2b. ORT-2 (dicionario): parecido, e NAO e a mesma coisa. O VERO diz que
    #     a palavra nao existe; ele nao diz qual e a certa. Precisa de decisao.
    ort2 = novo_apontamento(
        categoria=CategoriaApontamento.ORTOGRAFIA, objetivo=True,
        justificativa="[Vocabulario] palavra ausente do dicionario",
    )
    # 3. Regra do cliente COM termo cadastrado.
    regra_cliente = novo_apontamento(
        categoria=CategoriaApontamento.REGRA_CLIENTE, objetivo=True,
        regra_origem="cliente", justificativa="Padrao do cliente",
    )
    # 4. Visual: nunca aplicavel, por nao haver texto onde escrever.
    visual = novo_apontamento(
        categoria=CategoriaApontamento.CLAREZA,
        escopo=EscopoApontamento.VISUAL, objetivo=True,
    )

    checar(editorial.permite_aprovacao_em_massa is False,
           "1. sugestao editorial da IA NAO pode ser aceita em massa — nem "
           "com objetivo=true, que era exatamente o furo do APL-1")
    checar(ort1.permite_aprovacao_em_massa is True,
           "3. correcao deterministica do ORT-1 PODE ser aceita em massa")
    checar(ort2.permite_aprovacao_em_massa is False,
           "3b. mas o ORT-2 (dicionario) NAO — o VERO diz que a palavra nao "
           "existe, nao diz qual e a certa. As duas sao 'Ortografia' e a "
           "politica as separa pela ORIGEM, nao pela categoria")
    checar(regra_cliente.permite_aprovacao_em_massa is True,
           "4. regra do cliente com termo cadastrado PODE ser aceita em massa")
    checar(visual.permite_aprovacao_em_massa is False
           and visual.auto_aplicavel is False,
           "5. apontamento visual nunca se torna aplicavel")

    # --- A barreira no ENDPOINT ------------------------------------------
    # Lote MISTO de proposito: e o caso que o pedido nomeia, e o unico em que
    # um bug parcial passaria despercebido.
    ids = [editorial.id, ort1.id, regra_cliente.id, visual.id]
    r = cli.post(f"/api/v1/revisoes/{rev.id}/triagem",
                 json={"ids": ids, "status": "Aceito"})
    if not checar(r.status_code == 200, "a triagem em lote responde 200",
                  f"{r.status_code}: {r.text[:150]}"):
        return
    corpo = r.json()

    # 2026-09-08 — decisao "b" do responsavel: o lote aceita TUDO que foi
    # selecionado; a barreira saiu da TRIAGEM e vive so na ESCRITA (item 7
    # abaixo). De 2026-08-28 a 2026-09-08 este bloco exigia 2 aceitos e 2
    # bloqueados; o que ele protege agora e que a resposta continue completa
    # (`ids_alterados`) e que nada seja contado como bloqueado.
    checar(corpo["atualizados"] == 4,
           "6. no lote misto, os 4 selecionados foram aceitos (decisao b, 2026-09-08)",
           f"atualizados={corpo['atualizados']}")
    checar(corpo["bloqueados"] == 0 and corpo["itens_bloqueados"] == [],
           "e nada e contado como bloqueado — o lote nao filtra mais por nivel",
           f"bloqueados={corpo.get('bloqueados')}")
    checar(corpo["ignorados"] == 0,
           "e nenhum id foi contado como de outra revisao")
    checar(set(corpo.get("ids_alterados", [])) == set(ids),
           "`ids_alterados` nomeia os 4 — e a lista que a tela usa para marcar o cache",
           str(sorted(corpo.get("ids_alterados", []))))

    for a in (editorial, ort1, regra_cliente, visual):
        db.refresh(a)
    checar(all(a.status is StatusApontamento.ACEITO
               for a in (editorial, ort1, regra_cliente, visual)),
           "e os 4 estao Aceito no banco — aceitar e concordar; escrever e outra decisao")

    # --- A rota INDIVIDUAL continua funcionando -------------------------
    r = cli.put(f"/api/v1/apontamentos/{editorial.id}",
                json={"status": "Aceito"})
    checar(r.status_code == 200, "2. a rota individual segue aceitando (idempotente)",
           f"{r.status_code}: {r.text[:150]}")

    # --- Rejeitar em lote continua livre ---------------------------------
    # A assimetria e o ponto: aceitar escreve no arquivo de outra pessoa,
    # rejeitar nao escreve em lugar nenhum.
    novo = novo_apontamento(categoria=CategoriaApontamento.CLAREZA)
    r = cli.post(f"/api/v1/revisoes/{rev.id}/triagem",
                 json={"ids": [novo.id], "status": "Rejeitado"})
    corpo = r.json()
    checar(corpo["atualizados"] == 1 and corpo["bloqueados"] == 0,
           "REJEITAR em lote continua alcancando tudo — rejeitar nao escreve "
           "no arquivo de ninguem, e exigir cuidado igual nos dois ensinaria "
           "a ignorar o cuidado", str(corpo))

    # --- 7. E o PACOTE so recebe o que a politica autoriza ---------------
    # Desde a decisao "b" (2026-09-08) esta e A barreira: o lote aceita tudo,
    # e e AQUI que "aceito" vira ou nao vira escrita no arquivo do cliente.
    # `editorial` esta ACEITO — e mesmo assim NAO pode ser escrito, porque a
    # politica o classifica como `apenas_sugestao`.
    from app.services import pacote as svc_pacote

    aplicaveis, bloqueados_pacote = svc_pacote.separar_aprovados(
        list(db.query(Apontamento)
             .filter(Apontamento.revisao_id == rev.id,
                     Apontamento.status == StatusApontamento.ACEITO).all())
    )
    ids_aplicaveis = {a.id for a in aplicaveis}
    checar(editorial.id not in ids_aplicaveis,
           "7. o editorial ACEITO nao entra no pacote — aceitar e concordar; "
           "escrever no arquivo do cliente e outra decisao",
           f"aplicaveis={ids_aplicaveis}")
    checar(visual.id not in ids_aplicaveis,
           "e o visual tambem nao, por nao haver texto onde escrever")
    checar({ort1.id, regra_cliente.id} <= ids_aplicaveis,
           "e os deterministicos entram", f"aplicaveis={ids_aplicaveis}")
    checar(any(a.id == editorial.id for a, _m in bloqueados_pacote),
           "e o bloqueado vem com motivo, para o revisor saber o que fazer "
           "com os que nao foram aplicados")

    # --- A tela usa a resposta ------------------------------------------
    # Campo que a tela ignora nao serve para nada — a licao do FEAT-13.
    _raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(_raiz, "app", "static", "app.js"),
              encoding="utf-8") as fh:
        js_bruto = fh.read()
    js = re.sub(r"/\*.*?\*/", " ", js_bruto, flags=re.S)
    js = re.sub(r"(?m)^\s*//.*$", " ", js)
    checar("itens_bloqueados" in js and "bloqueados" in js,
           "a TELA le os bloqueados da resposta (em codigo, nao em comentario)")
    # NAO basta o nome aparecer: a mutacao que apagou o FILTRO deixou a
    # declaracao `const bloqueadosIds = ...` intacta, e uma busca pelo nome
    # ficou verde. A verificacao passou a exigir que o conjunto seja usado NA
    # LINHA que monta o alvo — que e onde ele muda o comportamento.
    # 2026-09-07: a fonte do conjunto a marcar MUDOU. Deduzir dos bloqueados
    # (`bloqueadosIds`) era o defeito — a amostra e cortada em 50 e a tela
    # marcou 144 pendentes como Aceito na primeira revisao real. Agora o alvo
    # sai de `ids_alterados`, a lista completa do que o servidor mudou. A
    # verificacao exige o campo NA construcao do alvo, e a deducao antiga fora.
    # Dentro de `triarEmMassa`: ha outros `const alvo` no arquivo (abas de
    # entrada e do Cadastro), e o primeiro achado nao era este — a asercao
    # ficou vermelha com o codigo CERTO na primeira execucao.
    inicio = js.find("async function triarEmMassa")
    pos = js.find("const alvo", inicio if inicio >= 0 else 0)
    bloco_alvo = js[pos:pos + 240] if pos >= 0 else ""
    checar("Set(r.ids_alterados)" in bloco_alvo,
           "o conjunto a marcar e construido a partir de `ids_alterados` (o que o "
           "servidor DE FATO mudou), nao deduzido da amostra de bloqueados",
           f"bloco={bloco_alvo.strip()[:160]!r}")
    checar("bloqueadosIds" not in bloco_alvo,
           "a deducao antiga (selecionado e nao listado) nao volta a montar o alvo")



# ---------------------------------------------------------------------------
# P0.2 — o WORKER grava o registro da execucao visual
# ---------------------------------------------------------------------------
def teste_lote_truncado(db, cli) -> None:
    """
    O lote com MAIS de 50 bloqueados (2026-09-07).

    Na primeira revisao real no servidor: 228 apontamentos, lote de todos,
    194 bloqueados pela politica. O servidor devolvia `itens_bloqueados[:50]`
    (amostra para a tela) e a tela deduzia "aceito = selecionado e nao
    listado" — marcou 144 itens como Aceito que continuavam Pendente, e o
    revisor viu "98 de 178 aprovados" com 85 aceitos de verdade.

    A correcao e `ids_alterados`: a lista COMPLETA do que o servidor mudou,
    nunca truncada. Esta secao reproduz o cenario com 60 bloqueados + 3
    em_massa e exige que a amostra continue em 50 (nao e ela que mente) e que
    `ids_alterados` seja exatamente os 3 — e que a tela consuma ESSE campo.
    """
    secao("P0.1b. Lote com mais de 50 bloqueados: a tela nao pode deduzir da amostra")
    from app.db.models import (Apontamento, CategoriaApontamento,
                               EscopoApontamento, SeveridadeApontamento,
                               StatusApontamento)

    rev = (db.query(RevisaoSCORM)
           .filter(RevisaoSCORM.status == StatusRevisao.CONCLUIDO)
           .order_by(RevisaoSCORM.id.desc()).first())
    if not checar(rev is not None, "ha uma revisao concluida para usar"):
        return

    criados: list[Apontamento] = []

    def novo(**kw):
        base = dict(
            revisao_id=rev.id, arquivo="ppt/slides/slide1.xml", tipo_elemento="slide",
            trecho_original="texto de origem", sugestao="texto corrigido",
            justificativa="reescrita para clareza", severidade=SeveridadeApontamento.MEDIA,
            escopo=EscopoApontamento.TEXTO, status=StatusApontamento.PENDENTE,
            objetivo=True, ancora=json.dumps({"t": "span", "ini": 0, "fim": 5, "cod": "html"}),
            grupo_ocorrencia="g-lote",
        )
        base.update(kw)
        a = Apontamento(**base)
        db.add(a)
        criados.append(a)
        return a

    editoriais = [novo(categoria=CategoriaApontamento.CLAREZA, grupo_ocorrencia=f"g-ed-{i}")
                  for i in range(60)]
    em_massa = [novo(categoria=CategoriaApontamento.ORTOGRAFIA,
                     justificativa="grafia abolida pelo Acordo Ortografico de 1990",
                     grupo_ocorrencia=f"g-ort-{i}") for i in range(3)]
    db.commit()
    for a in criados:
        db.refresh(a)
    ids = [a.id for a in criados]

    r = cli.post(f"/api/v1/revisoes/{rev.id}/triagem",
                 json={"ids": ids, "status": StatusApontamento.ACEITO.value})
    if not checar(r.status_code == 200, "lote de 63 aceito pelo endpoint", r.text[:200]):
        return
    corpo = r.json()
    # 2026-09-08, decisao "b" do responsavel: o lote aceita TUDO que foi
    # selecionado. A barreira saiu da triagem e ficou so na ESCRITA (pacote).
    checar(corpo["bloqueados"] == 0 and corpo["itens_bloqueados"] == [],
           "o lote nao bloqueia mais nada (decisao b, 2026-09-08)",
           f"bloqueados={corpo['bloqueados']}")
    checar(corpo["atualizados"] == 63, "os 63 selecionados foram aceitos", f"{corpo['atualizados']}")
    checar(set(corpo.get("ids_alterados", [])) == set(ids),
           "`ids_alterados` e EXATAMENTE o que o servidor mudou — a fonte que nao mente "
           "(e o que a tela usa para marcar o cache; deduzir da amostra foi o defeito de 07/09)",
           f"{len(corpo.get('ids_alterados', []))} ids")

    db.expire_all()
    aceitos_db = {a.id for a in db.query(Apontamento).filter(
        Apontamento.id.in_(ids), Apontamento.status == StatusApontamento.ACEITO)}
    checar(aceitos_db == set(ids), "no BANCO os 63 estao Aceito", f"{len(aceitos_db)} aceitos")

    # A barreira que FICA: aceitar nao e escrever. Dos 63 aceitos, so os 3 do
    # Acordo Ortografico sao aplicaveis; os 60 editoriais aparecem como "nao
    # aplicados — corrigir manualmente", nunca no arquivo do cliente.
    from app.services import pacote as svc_pacote
    aplicaveis, nao_aplicaveis = svc_pacote.separar_aprovados(criados)
    checar({a.id for a in aplicaveis} == {a.id for a in em_massa},
           "dos 63 aceitos, so os 3 do Acordo sao ESCRITOS — a barreira vive na geracao do pacote",
           f"{len(aplicaveis)} aplicaveis")
    checar(len(nao_aplicaveis) == 60 and all(m for _, m in nao_aplicaveis),
           "os 60 editoriais aceitos ficam como 'corrigir manualmente', cada um com motivo")

    # --- A tela consome o campo certo (comentarios removidos) ----------------
    _raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(_raiz, "app", "static", "app.js"), encoding="utf-8") as fh:
        js = re.sub(r"(?m)^\s*//.*$", " ", re.sub(r"/\*.*?\*/", " ", fh.read(), flags=re.S))
    checar("r.ids_alterados" in js,
           "a tela marca o cache a partir de `ids_alterados`")
    checar("!bloqueadosIds.has" not in js,
           "a deducao antiga (selecionado e nao listado) SAIU do app.js")

    # Limpeza: estes 63 nao pertencem a nenhuma outra secao.
    for a in criados:
        db.delete(a)
    db.commit()


def teste_registro_visual_no_worker(db, cli, projeto) -> None:
    """
    A cobertura so pode declarar execucao se alguem gravar o que executou.

    O `testar_cobertura` prova o CONSUMIDOR: dado um registro, o quadro diz a
    coisa certa. Ele nao pode provar o PRODUTOR — os registros de la sao
    escritos a mao pelo proprio teste. Se o worker nunca gravar `visual_json`,
    aquelas 16 verificacoes continuam verdes e a tela volta a nao ter o que
    declarar. E a licao do FEAT-13 e da §4d do `testar_falhas`.

    Aqui a revisao roda de verdade (worker em processo, dublê de IA) com a
    caixa "Telas" MARCADA num formato que nao tem telas — que e o caminho mais
    provavel em producao, e o que o P0.3 acabou de tornar explicito.
    """
    secao("P0.2. O worker grava o registro da execucao visual")

    caminho = os.path.join(_TMP, "com-telas.srt")
    with open(caminho, "wb") as fh:
        fh.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                 b"O aumento dos prazos geram atraso.\r\n")
    codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain",
                            telas=True)
    if not checar(codigo == 202, "upload com 'Telas' marcado aceito",
                  f"{codigo}: {corpo}"):
        return

    rev = db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first()
    db.refresh(rev)

    registro = rev.visual()
    if not checar(registro is not None,
                  "a revisao GRAVOU `visual_json` — sem isso a cobertura nao "
                  "teria o que declarar e voltaria a supor",
                  f"visual_json={rev.visual_json!r}"):
        return

    checar(registro.get("pedido") is True,
           "o registro diz que a analise foi PEDIDA — mesmo nao tendo rodado, "
           "a etapa nao pode ficar invisivel no relatorio", str(registro))
    checar(registro.get("aplicavel_ao_formato") is False,
           "e que ela NAO SE APLICA a este formato (P0.3), que e diferente de "
           "'rodou e nao achou nada'", str(registro))
    checar(bool(registro.get("motivo")),
           "com o motivo escrito para o revisor ler", str(registro))

    # E a cobertura, lendo isso, nao promete tela nenhuma.
    from app.services import cobertura as mod_cobertura
    quadro = mod_cobertura.descrever(db, rev)
    checar(not any("renderizada" in x.lower() for x in quadro["revisado"]),
           "e o quadro NAO afirma ter renderizado nada", str(quadro["revisado"]))

    # --- Sem pedir telas, nao ha registro de execucao visual -------------
    # `pedido=False` seria uma afirmacao sobre uma etapa que ninguem pediu;
    # nulo e a verdade.
    caminho = os.path.join(_TMP, "sem-telas.srt")
    with open(caminho, "wb") as fh:
        fh.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\nTexto qualquer.\r\n")
    codigo, _ = revisar(cli, projeto.id, caminho, "text/plain", telas=False)
    if codigo == 202:
        rev2 = db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first()
        db.refresh(rev2)
        reg2 = rev2.visual()
        checar(reg2 is None or reg2.get("pedido") is False,
               "revisao que NAO pediu telas nao ganha registro de execucao "
               "visual — nao ha o que declarar sobre uma etapa nao pedida",
               str(reg2))


# ---------------------------------------------------------------------------
# P0.2 — escopo pedido que FALHOU nao pode terminar como sucesso total
# ---------------------------------------------------------------------------
def teste_escopo_que_falhou(db, cli, projeto) -> None:
    """
    O produtor: o WORKER grava o desfecho por escopo, e o status o respeita.

    `testar_cobertura` prova o consumidor — dado um registro, o quadro e o
    veredito dizem a coisa certa. Ele nao pode provar que alguem GRAVA o
    registro: os dicionarios de la sao escritos a mao pelo proprio teste. Se o
    worker nunca gravar `escopos_json`, aquelas 27 verificacoes continuam
    verdes e a revisao volta a dizer "Concluido" para quem pediu tres coisas e
    recebeu duas. E a licao do FEAT-13 e da §4d do `testar_falhas`.

    O escopo escolhido e o PARECER porque ele era o pior dos dois: falhava e
    nao deixava rastro nenhum — `parecer_json` continuava nulo, que e
    exatamente o mesmo valor de "nao foi pedido".
    """
    from app.services import andragogia as svc_andragogia
    from app.services import escopos as svc_escopos

    secao("P0.2. Escopo pedido que falhou nao termina como sucesso total")

    def explodir(*_a, **_k):
        raise RuntimeError("parecer indisponivel neste teste")

    avaliar_antes = svc_andragogia.avaliar
    ativo_antes = svc_andragogia.PARECER_ATIVO
    try:
        svc_andragogia.avaliar = explodir
        svc_andragogia.PARECER_ATIVO = True

        # O texto leva o defeito PLANTADO que o dublê reconhece: sem ele a
        # revisao de texto sai com zero apontamento, e a verificacao de "o
        # resultado parcial continua valendo" nao observaria nada.
        caminho = os.path.join(_TMP, "parecer-que-falha.srt")
        with open(caminho, "wb") as fh:
            fh.write(
                ("1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                 f"Damos {ERRADO} ao modulo seguinte.\r\n").encode("utf-8")
            )
        codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain",
                                parecer=True)
        if not checar(codigo == 202, "upload com parecer pedido aceito",
                      f"{codigo}: {corpo}"):
            return

        rev = db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first()
        db.refresh(rev)

        registro = rev.escopos()
        if not checar(registro is not None,
                      "o worker GRAVOU `escopos_json` — sem isso nao ha o que "
                      "declarar e nada distingue sucesso de falha silenciosa",
                      f"escopos_json={rev.escopos_json!r}"):
            return

        checar(registro.get("parecer", {}).get("estado") == svc_escopos.FALHOU,
               "o parecer ficou registrado como FALHOU",
               str(registro.get("parecer")))
        motivo = registro.get("parecer", {}).get("motivo") or ""
        # O NOME da classe, e nao a mensagem. QUAL classe exatamente nao
        # importa e nao deve importar: o teste substitui uma dependencia, e a
        # excecao pode nascer em qualquer ponto do bloco do parecer.
        checar(re.search(r"falhou \(\w*Error\)", motivo) is not None,
               "com o NOME da excecao, que basta para triar", motivo)
        checar("parecer indisponivel neste teste" not in motivo,
               "e SEM a mensagem do fornecedor — ela carrega URL, id de "
               "requisicao e as vezes trecho do proprio material, e este "
               "texto vai para a tela e para o banco", motivo)

        checar(rev.status == StatusRevisao.CONCLUIDO_PARCIAL,
               "e a revisao terminou PARCIAL, nao 'Concluido': quem pediu "
               "tres coisas e recebeu duas nao pode ler sucesso total",
               f"status={rev.status}")

        # --- Resultado parcial continua valendo --------------------------
        checar(registro.get("texto", {}).get("estado") == svc_escopos.CONCLUIDO,
               "o TEXTO, que rodou, continua registrado como concluido",
               str(registro.get("texto")))
        checar(bool(rev.apontamentos),
               "e os apontamentos de texto continuam la — falha de um escopo "
               "nao descarta o que os outros produziram",
               f"{len(rev.apontamentos)} apontamento(s)")

        r = cli.get(f"/api/v1/revisoes/{rev.id}/status")
        checar(r.status_code == 200 and r.json().get("terminal") is True,
               "o /status responde e a revisao e terminal", r.text[:120])

        from app.services import cobertura as mod_cobertura
        quadro = mod_cobertura.descrever(db, rev)
        checar(any("Parecer" in x for x in quadro["nao_revisado"]),
               "e a cobertura DECLARA o parecer que falhou",
               str(quadro["nao_revisado"]))
    finally:
        svc_andragogia.avaliar = avaliar_antes
        svc_andragogia.PARECER_ATIVO = ativo_antes


# ---------------------------------------------------------------------------
# P0.1 — nenhuma categoria ativa: a IA nao e chamada, e a tela DIZ isso
# ---------------------------------------------------------------------------
def teste_sem_categoria_de_ia(db, cli, projeto) -> None:
    """
    O elo que so o caminho inteiro prova: `categorias_ativas == []`.

    `testar_regras` prova a RESOLUCAO (a lista vazia sobrevive a precedencia e
    chega como `[]`) e prova que montar prompt com ela levanta. Nenhum dos dois
    prova o que o WORKER faz — e era exatamente ali que o contrato quebrava:
    ele lia `if ativas:` e uma lista vazia virava "todas as categorias".

    Tres coisas sao verificadas aqui, e as tres so existem em conjunto:

      1. NENHUMA chamada de IA acontece. Nao basta filtrar depois: pagar por um
         lote cujo resultado inteiro sera descartado e gastar por nada, e o
         contador do dublê e a unica forma de provar que nao houve chamada;
      2. a revisao termina bem, sem apontamento de texto. Falhar seria errado —
         o cadastro pediu isso;
      3. a COBERTURA declara o motivo. Sem esta metade, o relatorio sai com
         zero apontamento e nada distingue "revisamos e esta bom" de "nao
         revisamos nada" — a familia de 2026-08-02, num caminho que o Admin
         cria com um clique.
    """
    # `EscopoApontamento` e importado AQUI, e nao usado do escopo do modulo:
    # ele nao esta no import do topo, e a comprehension abaixo so o consulta
    # quando ha algum apontamento. No caminho feliz a lista vem vazia, o nome
    # nunca e resolvido e o `NameError` fica latente — apareceu na primeira
    # mutacao, como traceback em vez de causa. Mutacao acusada por traceback e
    # mutacao meio-acusada.
    from app.db.models import CriterioQualidade, EscopoApontamento
    from app.services import cobertura as mod_cobertura

    secao("P0.1. Nenhuma categoria ativa: sem chamada de IA, e declarado")

    chamadas: list[int] = []

    class DublaQueConta(ProvedorDubla):
        def revisar_lote(self, system_prompt, lote, numero_lote):
            chamadas.append(numero_lote)
            return super().revisar_lote(system_prompt, lote, numero_lote)

    criar_antes = tasks.criar_provedor
    criterio = CriterioQualidade(
        cliente_id=projeto.cliente_id, projeto_id=projeto.id,
        categorias_ativas=json.dumps([]),
    )
    db.add(criterio)
    db.commit()
    try:
        tasks.criar_provedor = lambda *a, **k: DublaQueConta()

        # O texto traz `ideia` com acento abolido pelo Acordo: e um achado do
        # ORT-1, que roda SEM IA e mesmo assim tem categoria (Ortografia).
        # Sem ele o filtro final nao teria o que descartar e a verificacao
        # abaixo ficaria verde sem observar o filtro — foi o que uma mutacao
        # mostrou: desligar `if ativas is not None` nao acusava nada.
        caminho = os.path.join(_TMP, "sem-categoria.srt")
        with open(caminho, "wb") as fh:
            fh.write(
                "1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                "A idéia central do curso.\r\n".encode("utf-8")
            )
        codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
        if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
            return

        rev = db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first()
        db.refresh(rev)

        checar(not chamadas,
               "NENHUM lote foi enviado a IA — sem categoria ativa, todo "
               "apontamento seria descartado, e pagar por isso e gastar por "
               "nada", f"lotes enviados: {chamadas}")
        checar(rev.status in (StatusRevisao.CONCLUIDO,
                              StatusRevisao.CONCLUIDO_PARCIAL),
               "a revisao termina bem: o cadastro pediu isto, nao e falha",
               f"status={rev.status}")
        de_texto = [a for a in rev.apontamentos
                    if a.escopo == EscopoApontamento.TEXTO]
        checar(not de_texto,
               "e nenhum apontamento de TEXTO foi gravado — nem os das camadas "
               "DETERMINISTICAS, que rodam sem IA e passam pelo mesmo filtro "
               "de categoria",
               f"{len(de_texto)} apontamento(s): "
               + ", ".join(f"{a.categoria.value}/{a.trecho_original!r}"
                           for a in de_texto[:3]))

        # O snapshot e a memoria do que valeu: sem ele a cobertura teria de
        # perguntar ao cadastro de HOJE, que e editavel.
        snap = json.loads(rev.criterios_snapshot or "{}")
        checar(snap.get("categorias_ativas") == [],
               "o snapshot da revisao registrou `categorias_ativas: []`",
               repr(snap.get("categorias_ativas")))

        quadro = mod_cobertura.descrever(db, rev)
        linha = [x for x in quadro["nao_revisado"]
                 if "categoria" in x.lower()]
        checar(bool(linha),
               "a cobertura DECLARA que nenhuma categoria estava ativa — "
               "ausencia de apontamento nao pode ser lida como aprovacao",
               str(quadro["nao_revisado"]))
        checar(any("não significa que o material está correto" in x
                   for x in linha),
               "e diz, com todas as letras, que isso nao aprova o material",
               str(linha))
        checar(not any("texto" in x.lower() for x in quadro["revisado"]),
               "e o quadro NAO afirma ter revisado o texto",
               str(quadro["revisado"]))
    finally:
        tasks.criar_provedor = criar_antes
        db.delete(criterio)
        db.commit()


# ---------------------------------------------------------------------------
# P0.5. Execucao unica da mesma revisao (lease com prazo)
# ---------------------------------------------------------------------------
def montar_scorm(caminho: str) -> None:
    """
    Pacote SCORM minimo: manifesto + duas telas HTML com o defeito.

    E o formato ORIGINAL do produto e o unico dos quatro aceitos que o
    `testar_e2e` nao atravessava — o caminho mais antigo do sistema era o
    menos coberto de ponta a ponta (P0.7).

    O manifesto e o que separa SCORM de "zip com html": `_validar_zip` o
    exige, e ele entra aqui como arquivo de verdade em vez de dublê, porque
    e por ele que a deteccao de formato decide.
    """
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "imsmanifest.xml",
            '<?xml version="1.0"?><manifest identifier="curso-e2e" '
            'version="1.2"><organizations/><resources><resource '
            'identifier="R1" href="tela1.html"/></resources></manifest>',
        )
        zf.writestr(
            "tela1.html",
            "<!doctype html><html lang=\"pt-BR\"><head><title>Tela 1</title>"
            "</head><body><h1>Bem-vindo ao curso</h1>"
            f"<p>Damos {ERRADO} ao modulo anterior.</p></body></html>",
        )
        zf.writestr(
            "tela2.html",
            "<!doctype html><html lang=\"pt-BR\"><head><title>Tela 2</title>"
            "</head><body><p>Uma boa " + ORTO_ERRADO + " para a proxima tela."
            "</p></body></html>",
        )
        # Testemunha: arquivo que a remontagem nao pode alterar.
        zf.writestr("assets/leia-me.txt", "testemunha")


# ---------------------------------------------------------------------------
# P0.7a. SCORM: o formato original, de ponta a ponta
# ---------------------------------------------------------------------------
def teste_scorm(db, cli, projeto, dubla, tarefa_processar, tarefa_aplicar) -> None:
    """SCORM/HTML: upload -> worker -> triagem -> pacote -> conferencia."""
    secao("P0.7a. SCORM/HTML: o caminho completo no formato original")

    caminho = os.path.join(_TMP, "curso.zip")
    montar_scorm(caminho)

    codigo, corpo = revisar(cli, projeto.id, caminho, "application/zip")
    if not checar(codigo == 202, "upload de SCORM aceito", f"{codigo}: {corpo}"):
        return
    rev_id = corpo.get("revisao_id") or corpo.get("id")
    if not checar(bool(rev_id), "a resposta traz o id da revisao", str(corpo)):
        return

    db.expire_all()
    rev = db.get(RevisaoSCORM, rev_id)
    if not checar(rev is not None and rev.status == StatusRevisao.CONCLUIDO,
                  "a revisao de SCORM concluiu",
                  f"status={rev.status.value if rev else None} "
                  f"erro={rev.erro if rev else None} "
                  f"{tarefa_processar.ultimo_erro()[:400]}"):
        return

    itens = [a for a in rev.apontamentos]
    checar(bool(itens), "o SCORM produziu apontamentos", f"{len(itens)}")
    arquivos = {a.arquivo for a in itens}
    checar(any(a.endswith(".html") for a in arquivos),
           "e eles apontam para os HTML do pacote, nao para o manifesto",
           str(arquivos))

    # Triagem pelo MESMO caminho do revisor: lote para o que a politica
    # permite, individual para o resto (o auxiliar do P0.1).
    aceitar_todos(cli, rev_id, [a.id for a in itens])
    db.expire_all()
    aceitos = [a for a in db.get(RevisaoSCORM, rev_id).apontamentos
               if a.status == StatusApontamento.ACEITO]
    if not checar(bool(aceitos),
                  "a triagem aceitou apontamentos do SCORM",
                  f"{len(aceitos)} de {len(itens)}"):
        return
    r = cli.post(f"/api/v1/revisoes/{rev_id}/aplicar")
    if not checar(r.status_code == 202, "aplicacao aceita",
                  f"{r.status_code}: {r.text}"):
        return

    db.expire_all()
    rev = db.get(RevisaoSCORM, rev_id)
    if not checar(bool(rev.caminho_pacote_revisado),
                  "o pacote revisado foi gerado",
                  f"status={rev.status.value} erro={rev.erro} "
                  f"{tarefa_aplicar.ultimo_erro()[:400]}"):
        return

    r = cli.get(f"/api/v1/revisoes/{rev_id}/pacote")
    if not checar(r.status_code == 200, "download autorizado",
                  f"{r.status_code}"):
        return

    entregue = os.path.join(_TMP, "curso-revisado.zip")
    with open(entregue, "wb") as f:
        f.write(r.content)
    checar(zipfile.is_zipfile(entregue),
           "o arquivo entregue continua sendo um zip valido")
    with zipfile.ZipFile(entregue) as zf:
        nomes = set(zf.namelist())
        tela1 = zf.read("tela1.html").decode("utf-8")
        testemunha = zf.read("assets/leia-me.txt").decode("utf-8")
        manifesto = zf.read("imsmanifest.xml").decode("utf-8")
    checar("imsmanifest.xml" in nomes and "assets/leia-me.txt" in nomes,
           "o pacote entregue preserva manifesto e demais membros",
           str(sorted(nomes)))
    checar(CERTO in tela1 and ERRADO not in tela1,
           "a correcao FOI escrita no HTML entregue",
           tela1[:200])
    checar(testemunha == "testemunha",
           "e o arquivo que ninguem corrigiu ficou intacto", testemunha)
    checar("curso-e2e" in manifesto,
           "o manifesto nao foi reescrito", manifesto[:120])


# ---------------------------------------------------------------------------
# P0.7b. Cancelamento no meio: o custo para de verdade
# ---------------------------------------------------------------------------
def teste_cancelamento(db, cli, projeto) -> None:
    """
    Cancelar durante o processamento interrompe os lotes SEGUINTES.

    O cancelamento e cooperativo: a API grava `Falha` e o worker checa nas
    fronteiras de lote. O que precisa de prova nao e o rotulo na tela — e que
    o lote 2 NAO foi enviado a IA. Um cancelamento que so pinta a tela de
    vermelho e continua pagando e pior que nenhum, porque afirma uma economia
    que nao aconteceu.

    E o pedido no Redis e DESLIGADO de proposito (`cancelamento_pedido`
    dublado para sempre False), que e o mundo depois de um restart do
    Redis: a chave tem TTL de 6 h e some. Nesse mundo so a leitura do
    BANCO no checkpoint pode parar os lotes seguintes — a protecao do
    M17. Sem o dublê a secao ficava verde pelo Redis da maquina de quem
    roda, e desligar a leitura do banco nao a deixava vermelha (medido).
    """
    secao("P0.7b. Cancelamento no meio: os lotes seguintes nao sao pagos")

    guardado = os.environ.get("IA_TAMANHO_LOTE")
    lotes_vistos: list[int] = []

    class DublaQueCancela(ProvedorDubla):
        """Pede o cancelamento de dentro do primeiro lote."""

        def __init__(self) -> None:
            super().__init__()
            self.revisao_id: int | None = None

        def revisar_lote(self, system_prompt, lote, numero_lote):
            lotes_vistos.append(numero_lote)
            if len(lotes_vistos) == 1 and self.revisao_id:
                r = cli.post(f"/api/v1/revisoes/{self.revisao_id}/cancelar")
                checar(r.status_code == 200,
                       "o cancelamento foi aceito com a revisao em andamento",
                       f"{r.status_code}: {r.text[:200]}")
            return super().revisar_lote(system_prompt, lote, numero_lote)

    dubla = DublaQueCancela()
    criar_antes = tasks.criar_provedor
    tasks.criar_provedor = lambda *a, **k: dubla
    # O Redis desta maquina existe e responde. Sem desliga-lo, quem
    # interrompe e o pedido no Redis, e a secao passaria a medir o
    # caminho rapido em vez do duravel.
    pedido_antes = tasks.cancelamento_pedido
    tasks.cancelamento_pedido = lambda _id: False

    # Lote de 1 fragmento para haver MAIS DE UM lote — sem isso nao existe
    # "lote seguinte" e a secao nao mede nada.
    os.environ["IA_TAMANHO_LOTE"] = "1"
    try:
        caminho = os.path.join(_TMP, "cancelar.srt")
        with open(caminho, "wb") as f:
            f.write(
                b"1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                + f"Damos {ERRADO} ao primeiro bloco.\r\n".encode()
                + b"\r\n2\r\n00:00:04,000 --> 00:00:06,000\r\n"
                + f"Damos {ERRADO} ao segundo bloco.\r\n".encode()
                + b"\r\n3\r\n00:00:07,000 --> 00:00:09,000\r\n"
                + f"Damos {ERRADO} ao terceiro bloco.\r\n".encode())

        # O id precisa existir ANTES de o worker rodar, e o upload roda o
        # worker em processo. Entao a revisao e criada com o enfileiramento
        # anotado, e a tarefa e disparada a mao depois.
        class Anotador:
            def __init__(self) -> None:
                self.chamadas: list = []

            def delay(self, *args, **kwargs):
                self.chamadas.append(args)

        anotador = Anotador()
        anterior = router_upload.processar_scorm_task
        router_upload.processar_scorm_task = anotador
        try:
            codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
            if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
                return
        finally:
            router_upload.processar_scorm_task = anterior

        rev_id = (
            db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first().id
        )
        dubla.revisao_id = rev_id
        tasks.processar_scorm_task.apply(args=(rev_id,))

        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.status == StatusRevisao.FALHA,
               "a revisao cancelada termina em Falha, nao em Concluido",
               f"status={rev.status.value}")
        checar(bool(rev.erro) and "cancel" in (rev.erro or "").lower(),
               "e o motivo na tela diz CANCELAMENTO, nao 'algo deu errado' — "
               "quem pediu para parar nao pode receber cara de defeito",
               f"erro={rev.erro!r}")
        checar(tasks.cancelamento_pedido(rev_id) is False,
               "o pedido no Redis esta DESLIGADO nesta secao: o que "
               "interrompeu foi a leitura do banco (M17), nao o "
               "caminho rapido")
        checar(len(lotes_vistos) == 1,
               "so o lote em curso foi enviado a IA; os seguintes nao foram "
               "pagos — a interrupcao e de CUSTO, nao de rotulo",
               f"lotes={lotes_vistos}")

        # O lease tambem tem de voltar: revisao cancelada nao pode ficar com
        # a execucao presa pelas 4 h do prazo.
        checar(rev.processamento_token is None,
               "e o lease de execucao foi devolvido no cancelamento (P0.5)",
               f"token={rev.processamento_token!r}")

        r = cli.post(f"/api/v1/revisoes/{rev_id}/cancelar")
        checar(r.status_code == 409,
               "cancelar de novo, ja terminada, recebe 409 em vez de mexer "
               "num estado terminal", f"{r.status_code}")
    finally:
        tasks.criar_provedor = criar_antes
        tasks.cancelamento_pedido = pedido_antes
        if guardado is None:
            os.environ.pop("IA_TAMANHO_LOTE", None)
        else:
            os.environ["IA_TAMANHO_LOTE"] = guardado


# ---------------------------------------------------------------------------
# P0.7c. Original ausente na hora de aplicar
# ---------------------------------------------------------------------------
def teste_original_ausente(db, cli, projeto, tarefa_aplicar) -> None:
    """
    O arquivo enviado sumiu do disco: a aplicacao recusa com motivo.

    Acontece de verdade — a retencao apaga o upload (24 h em producao) antes
    de o revisor terminar a triagem, e o OPS-7 registra 41 de 41 revisoes que
    perderam o material por o `SCORM_TEMP_DIR` cair na pasta temporaria do
    Windows. O que nao pode acontecer e a revisao ficar presa em
    `Aplicando Ajustes` para sempre, nem a tela dizer "erro inesperado".
    """
    secao("P0.7c. Original ausente: a aplicacao recusa sem prender a revisao")

    # A revisao precisa ter apontamento ACEITO — senao o endpoint recusa
    # por 'nenhum apontamento aprovado' e a secao mediria outra coisa,
    # ficando verde sem nunca chegar ao caminho do original ausente.
    rev = None
    candidatas = (
        db.query(RevisaoSCORM)
        .filter(RevisaoSCORM.status == StatusRevisao.CONCLUIDO)
        .order_by(RevisaoSCORM.id.desc())
        .all()
    )
    for candidata in candidatas:
        if any(a.status == StatusApontamento.ACEITO
               for a in candidata.apontamentos):
            rev = candidata
            break
    if not checar(rev is not None,
                  "ha revisao concluida COM ajuste aceito para exercitar",
                  f"{len(candidatas)} concluida(s) examinada(s)"):
        return
    rev_id = rev.id
    origem = rev.caminho_arquivo_temp

    # Some com o original, como a retencao faria.
    guardado = origem + ".guardado"
    if os.path.exists(origem):
        shutil.move(origem, guardado)
    checar(not os.path.exists(origem),
           "o arquivo enviado nao esta mais no disco", origem)

    try:
        r = cli.post(f"/api/v1/revisoes/{rev_id}/aplicar")
        checar(r.status_code < 500,
               "o pedido de aplicar NAO devolve 5xx — material expirado e "
               "desfecho previsto, nao defeito nosso",
               f"{r.status_code}: {r.text[:200]}")

        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.status != StatusRevisao.APLICANDO_AJUSTES,
               "e a revisao NAO fica presa em 'Aplicando Ajustes'",
               f"status={rev.status.value}")
        resumo = json.loads(rev.resumo_aplicacao or "{}")
        motivo = str(resumo.get("erro") or rev.erro or "")
        checar(bool(motivo),
               "com o motivo registrado para a tela",
               f"status={rev.status.value} resumo={rev.resumo_aplicacao!r} "
               f"{tarefa_aplicar.ultimo_erro()[:300]}")
        # A parte que importa, e a que estava quebrada: o motivo tem de
        # ser o ACIONAVEL. 'Falha inesperada ao gerar o pacote' e
        # tecnicamente um motivo, soa como defeito nosso e nao diz o que
        # fazer — e era o que a tela recebia, porque a excecao de
        # negocio caia no `except Exception`.
        checar("inesperada" not in motivo.lower(),
               "e ele NAO e o generico 'falha inesperada' — a causa de "
               "negocio nao pode ser engolida pelo except largo",
               motivo[:200])
        checar("envie o material novamente" in motivo.lower(),
               "a frase diz o que a pessoa pode FAZER (reenviar o "
               "material), em vez de mandar procurar o log",
               motivo[:200])
        checar(rev.caminho_pacote_revisado is None,
               "e nenhum caminho de pacote e gravado — nao ha pacote, e "
               "afirmar que ha daria 404 no download sem explicacao",
               f"{rev.caminho_pacote_revisado!r}")
        checar(rev.processamento_token is None,
               "e sem lease de execucao preso", f"{rev.processamento_token!r}")
    finally:
        if os.path.exists(guardado):
            shutil.move(guardado, origem)


# ---------------------------------------------------------------------------
# P0.7d. Autorizacao entre projetos
# ---------------------------------------------------------------------------
def teste_autorizacao_entre_projetos(db, cli, projeto) -> None:
    """
    Revisao de projeto a que o usuario nao esta vinculado e INVISIVEL.

    O acesso e concedido pelo PROJETO (RF-040), e o usuario deste arnes e
    `DI`, nao AdminGlobal — entao a regra vale para ele. Vale a pena provar
    isto no E2E e nao so no `testar_auth` porque a pergunta e sobre um objeto
    que atravessa upload, listagem, relatorio e download: proteger a
    listagem e esquecer o download entrega o pacote do cliente errado.
    """
    secao("P0.7d. Autorizacao entre projetos: o que nao e seu nao aparece")

    outro_cliente = Cliente(nome="Cliente de Outro Time", is_active=True)
    db.add(outro_cliente)
    db.commit()
    outro = ProjetoCurso(
        cliente_id=outro_cliente.id, nome="Projeto Alheio", is_active=True
    )
    db.add(outro)
    db.commit()

    # 1. Enviar PARA o projeto alheio tem de ser recusado na porta.
    caminho = os.path.join(_TMP, "alheio.srt")
    with open(caminho, "wb") as f:
        f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\nTexto alheio.\r\n")
    codigo, corpo = revisar(cli, outro.id, caminho, "text/plain")
    checar(codigo in (403, 404),
           "upload para projeto sem vinculo e recusado (403/404), e nao "
           "aceito para so depois sumir da lista",
           f"{codigo}: {str(corpo)[:200]}")

    # 2. Uma revisao que JA exista no projeto alheio nao pode ser alcancada
    #    por nenhuma das rotas que entregam conteudo.
    # O pacote precisa EXISTIR no disco. Sem isso `/pacote` devolve 404
    # por falta de arquivo, e a verificacao ficaria verde mesmo com a
    # autorizacao removida — medido por mutacao.
    pacote_alheio = os.path.join(_TMP, "pacote-do-outro-time.zip")
    with zipfile.ZipFile(pacote_alheio, "w") as zf:
        zf.writestr("segredo.txt", "curso de outro cliente")
    alheia = RevisaoSCORM(
        usuario_id=db.query(Usuario).first().id,
        projeto_id=outro.id,
        nome_arquivo_original="curso-do-outro-time.zip",
        caminho_arquivo_temp=pacote_alheio,
        caminho_pacote_revisado=pacote_alheio,
        status=StatusRevisao.CONCLUIDO,
    )
    db.add(alheia)
    db.commit()
    alheia_id = alheia.id

    # As rotas sao as REAIS, conferidas no roteador. Inventar caminho
    # aqui deixaria a secao verde por 404 de rota inexistente, sem
    # nunca ter passado pela autorizacao — o verde mais caro que existe.
    for rota, descricao in (
        (f"/api/v1/revisoes/{alheia_id}/status", "status"),
        (f"/api/v1/revisoes/{alheia_id}/apontamentos", "apontamentos"),
        (f"/api/v1/revisoes/{alheia_id}/exportar", "exportar (XLSX)"),
        (f"/api/v1/revisoes/{alheia_id}/pacote", "download do pacote"),
        # `/captura` fica FORA por decisao: exercita-la exigiria montar
        # container com imagem e `captura_ref` registrada, e sem isso ela
        # recusaria por recurso inexistente — verde sem provar nada. Ela
        # passa pelo mesmo `validar_acesso_revisao` das cinco acima.
    ):
        r = cli.get(rota)
        checar(r.status_code in (403, 404),
               f"a rota de {descricao} recusa revisao de projeto alheio",
               f"{rota} -> {r.status_code}")

    # Testemunha: as mesmas rotas, na revisao PROPRIA, respondem. Sem
    # isto, um roteador quebrado (ou um prefixo trocado) deixaria o
    # bloco acima inteiro verde afirmando protecao que nao existe.
    propria = (
        db.query(RevisaoSCORM)
        .filter(RevisaoSCORM.projeto_id == projeto.id)
        .order_by(RevisaoSCORM.id.desc())
        .first()
    )
    if propria is not None:
        r = cli.get(f"/api/v1/revisoes/{propria.id}/status")
        checar(r.status_code == 200,
               "e a MESMA rota, na revisao propria, responde 200 — a "
               "recusa acima e da autorizacao, nao de rota inexistente",
               f"{r.status_code}")

    r = cli.post(f"/api/v1/revisoes/{alheia_id}/aplicar")
    checar(r.status_code in (403, 404),
           "e aplicar ajustes em revisao alheia tambem e recusado",
           f"{r.status_code}: {r.text[:160]}")

    r = cli.get("/api/v1/revisoes")
    if r.status_code == 200:
        ids = {item.get("id") for item in r.json()}
        checar(alheia_id not in ids,
               "e ela nao aparece na lista de revisoes recentes",
               f"ids={sorted(i for i in ids if i)}")


def teste_execucao_unica(db, cli, projeto) -> None:
    """
    Duas invocacoes da MESMA tarefa: uma processa, a outra desiste sem estragar.

    Ate 2026-08-28 a unica guarda era `if revisao.status in (Concluido,
    Concluido Parcial)` — uma LEITURA. Duas entregas concorrentes liam o mesmo
    valor nao-terminal, as duas seguiam, as duas pagavam IA, e as duas
    trabalhavam na MESMA pasta `extract_<id>`.

    O criterio de aceite do pedido e "apenas uma prossegue". Mas o dano maior
    nao e a segunda prosseguir: e o `finally` dela apagar a pasta da primeira
    no meio da extracao. Por isso a secao verifica as DUAS coisas, e a segunda
    e a que exige a janela aberta — a perdedora precisa terminar ENQUANTO a
    vencedora ainda trabalha, senao a assercao nao distingue "nao apagou" de
    "apagou depois de a vencedora ja ter limpado".
    """
    secao("P0.5. Execucao unica da mesma revisao (lease com prazo)")

    from datetime import datetime, timedelta, timezone

    from app.core.celery_app import TIME_LIMIT
    from app.services import execucao as svc_execucao

    # --- a. A invariante que dispensa renovacao de lease -------------------
    # O lease nao e renovado durante a execucao, e o que torna isso correto e
    # o limite hard do M16 matar a tarefa ANTES de o prazo vencer. Se alguem
    # subir os limites de tempo (foi o que a revisao dupla exigiu em 28/08)
    # sem revisitar o lease, esta verificacao fica vermelha — como a do M16
    # ja fica.
    checar(TIME_LIMIT < svc_execucao.LEASE_SEGUNDOS,
           "o limite hard da tarefa e MENOR que o prazo do lease — execucao "
           "viva nunca tem o lease expirado debaixo dela",
           f"hard={TIME_LIMIT}s lease={svc_execucao.LEASE_SEGUNDOS}s")

    # --- b. Semantica do lease, direto no servico --------------------------
    caminho = os.path.join(_TMP, "lease.srt")
    with open(caminho, "wb") as f:
        f.write(b"1\r\n00:00:01,000 --> 00:00:03,000\r\n"
                b"Texto de teste para o lease.\r\n")

    class Gravador:
        """`.delay()` que so anota: a revisao nasce sem ser processada."""

        def __init__(self) -> None:
            self.chamadas: list = []

        def delay(self, *args, **kwargs):
            self.chamadas.append(args)

    anotador = Gravador()
    anterior = router_upload.processar_scorm_task
    router_upload.processar_scorm_task = anotador
    try:
        codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
        if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
            return
        rev_id = (
            db.query(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).first().id
        )
        checar(not anotador.chamadas or len(anotador.chamadas) == 1,
               "a revisao nasceu enfileirada, e nao processada",
               str(anotador.chamadas))
    finally:
        router_upload.processar_scorm_task = anterior

    sessao = SessionLocal()
    try:
        rev = sessao.get(RevisaoSCORM, rev_id)
        checar(rev.processamento_token is None,
               "revisao recem-criada nasce SEM lease — nulo significa "
               "'ninguem executando', nao 'lease vencido'",
               f"token={rev.processamento_token!r}")

        primeiro = svc_execucao.reivindicar(sessao, rev_id)
        checar(primeiro is not None, "a primeira reivindicacao assume")

        segundo = svc_execucao.reivindicar(sessao, rev_id)
        checar(segundo is None,
               "a segunda reivindicacao, com o lease vivo, e RECUSADA",
               f"token={segundo!r}")

        # Liberar com o token errado nao pode funcionar: uma execucao velha
        # que perdeu o lease para outra nao pode apagar o lease da nova.
        checar(svc_execucao.liberar(sessao, rev_id, "token-de-outra") is False,
               "liberar com token alheio NAO libera")
        sessao.expire_all()
        rev = sessao.get(RevisaoSCORM, rev_id)
        checar(rev.processamento_token == primeiro,
               "e o lease do dono continua intacto depois dessa tentativa",
               f"token={rev.processamento_token!r}")

        # Recuperacao: lease vencido pode ser tomado. E o que impede a
        # revisao de ficar presa para sempre quando o worker morre.
        vencido = datetime.now(timezone.utc) - timedelta(seconds=1)
        sessao.query(RevisaoSCORM).filter(RevisaoSCORM.id == rev_id).update(
            {"processamento_expira_em": vencido}, synchronize_session=False
        )
        sessao.commit()
        terceiro = svc_execucao.reivindicar(sessao, rev_id)
        checar(terceiro is not None and terceiro != primeiro,
               "lease VENCIDO e reivindicavel — worker morto nao prende a "
               "revisao para sempre (a diferenca entre lease e cadeado)",
               f"token={terceiro!r}")

        checar(svc_execucao.liberar(sessao, rev_id, terceiro) is True,
               "o dono libera o proprio lease")
        sessao.expire_all()
        rev = sessao.get(RevisaoSCORM, rev_id)
        checar(rev.processamento_token is None
               and rev.processamento_expira_em is None,
               "e as duas colunas voltam a nulo",
               f"token={rev.processamento_token!r} "
               f"expira={rev.processamento_expira_em!r}")
    finally:
        sessao.close()

    # --- c. Duas invocacoes CONCORRENTES da tarefa de verdade --------------
    # A vencedora fica presa dentro do provedor ate a perdedora terminar. Sem
    # essa janela, a perdedora encontraria a revisao ja `Concluido` e sairia
    # pela guarda de redelivery — que e outro caminho, e deixaria o lease sem
    # prova nenhuma.
    janela_aberta = threading.Event()
    pode_seguir = threading.Event()
    chamadas_ia: list[int] = []
    trava = threading.Lock()

    class DublaQueSegura(ProvedorDubla):
        """Segura a vencedora dentro da chamada de IA, com a pasta montada."""

        def revisar_lote(self, system_prompt, lote, numero_lote):
            with trava:
                chamadas_ia.append(numero_lote)
            janela_aberta.set()
            # Teto de seguranca: se algo der errado, o teste falha por
            # assercao e nao por travar a suite inteira.
            pode_seguir.wait(timeout=30)
            return super().revisar_lote(system_prompt, lote, numero_lote)

    dubla = DublaQueSegura()
    criar_antes = tasks.criar_provedor
    tasks.criar_provedor = lambda *a, **k: dubla

    pasta = os.path.join(tasks.SCORM_TEMP_DIR, f"extract_{rev_id}")
    resultados: list = []

    def _executar() -> None:
        for _ in range(4):
            try:
                r = tasks.processar_scorm_task.apply(args=(rev_id,))
                with trava:
                    resultados.append(r.result if r.successful() else
                                      f"exc:{r.result!r}"[:160])
                return
            except OperationalError:
                time.sleep(0.05)
            except Exception as e:  # fio morto mudo viraria "resultado sumido"
                with trava:
                    resultados.append(f"exc:{type(e).__name__}:{e}"[:160])
                return
        with trava:
            resultados.append("exc:OperationalError persistente")

    try:
        vencedora = threading.Thread(target=_executar)
        vencedora.start()
        # So solta a segunda depois de a primeira ter DE FATO comecado a
        # falar com a IA: nesse ponto o lease esta tomado e a pasta montada.
        if not checar(janela_aberta.wait(timeout=30),
                      "a primeira invocacao chegou a chamar a IA (janela "
                      "aberta com o lease tomado e a pasta montada)"):
            pode_seguir.set()
            vencedora.join(timeout=30)
            tasks.criar_provedor = criar_antes
            return

        checar(os.path.isdir(pasta),
               "a pasta de trabalho da vencedora existe neste instante",
               pasta)

        perdedora = threading.Thread(target=_executar)
        perdedora.start()
        perdedora.join(timeout=30)
        checar(not perdedora.is_alive(),
               "a segunda invocacao terminou sozinha, sem esperar a primeira")

        # A prova central do P0.5, e ela e sobre a PASTA: a perdedora ja
        # passou pelo proprio `finally` neste ponto. Se ele nao fosse
        # condicionado ao lease, o material da vencedora ja teria sido
        # apagado — e a vencedora, ainda dentro da IA, so descobriria isso ao
        # tentar ler o pacote de novo.
        checar(os.path.isdir(pasta),
               "e a pasta de trabalho da VENCEDORA continua intacta — a "
               "perdedora nao apagou o material de quem esta trabalhando",
               f"{pasta} existe={os.path.isdir(pasta)}")

        recusadas = [r for r in resultados
                     if isinstance(r, dict) and r.get("execucao_recusada")]
        checar(len(recusadas) == 1,
               "exatamente UMA invocacao foi recusada pelo lease",
               str(resultados)[:300])

        with trava:
            antes_de_soltar = list(chamadas_ia)
        checar(len(antes_de_soltar) == 1,
               "e a IA foi chamada por UMA execucao so — a recusada nao "
               "chega a primeira chamada paga",
               f"chamadas={antes_de_soltar}")

        pode_seguir.set()
        vencedora.join(timeout=60)
        checar(not vencedora.is_alive(), "a vencedora concluiu")
    finally:
        pode_seguir.set()
        tasks.criar_provedor = criar_antes

    # --- d. O lease e DEVOLVIDO no fim ------------------------------------
    # Sem devolucao, uma revisao que falha no minuto 2 ficaria com o lease
    # preso pelas 4 h do prazo, e uma retentativa legitima seria recusada.
    sessao = SessionLocal()
    try:
        rev = sessao.get(RevisaoSCORM, rev_id)
        checar(rev.processamento_token is None,
               "terminada a execucao, o lease foi devolvido — retentativa "
               "legitima nao espera o prazo vencer",
               f"token={rev.processamento_token!r}")
        checar(rev.status in (StatusRevisao.CONCLUIDO,
                              StatusRevisao.CONCLUIDO_PARCIAL),
               "e a revisao chegou a um desfecho normal",
               f"status={rev.status.value}")
    finally:
        sessao.close()

    checar(not os.path.isdir(pasta),
           "a pasta de trabalho foi removida pela vencedora ao terminar "
           "(RNF-006: conteudo de cliente nao fica residente)", pasta)


def teste_aplicacao_unica(db, cli, tarefa_aplicar, usuario) -> None:
    """
    Secao 8 — M14: aplicacao unica, transicao atomica e guarda de redelivery.

    O defeito (conferido no codigo em 2026-08-15): o endpoint lia, checava e
    enfileirava SEM escrever estado; quem gravava APLICANDO_AJUSTES era o
    worker, DEPOIS do `.delay()`. Na janela entre os dois, uma segunda
    requisicao enfileirava uma segunda tarefa — e as duas trabalham na MESMA
    pasta fixa (`aplicar_<id>`), com o `limpar_pasta` de uma apagando o
    trabalho da outra.

    O duble desta secao e um GRAVADOR, nao o sincrono das demais: o sincrono
    conclui a tarefa dentro do proprio `.delay()` e devolve o status ao
    terminal antes de a segunda requisicao existir — fecharia a janela por
    construcao, e a secao ficaria verde COM ou SEM a correcao, medindo outra
    coisa.
    """
    secao("8. M14: aplicacao unica, guarda de redelivery e reversao")

    rev = (
        db.query(RevisaoSCORM)
        .filter(
            RevisaoSCORM.status == StatusRevisao.CONCLUIDO,
            RevisaoSCORM.caminho_pacote_revisado.isnot(None),
        )
        .order_by(RevisaoSCORM.id.desc())
        .first()
    )
    if not checar(rev is not None,
                  "ha revisao concluida com pacote gerado para exercitar"):
        return
    rev_id = rev.id
    pacote_antes = rev.caminho_pacote_revisado

    class Gravador:
        """`.delay()` que so anota — deixa a janela aberta de proposito."""

        def __init__(self) -> None:
            self.chamadas: list = []

        def delay(self, *args, **kwargs):
            self.chamadas.append(args)

    gravador = Gravador()
    tasks.aplicar_ajustes_task = gravador
    try:
        # 8a. A reivindicacao e do ENDPOINT, antes do enfileiramento.
        r = cli.post(f"/api/v1/revisoes/{rev_id}/aplicar")
        checar(r.status_code == 202, "primeiro pedido aceito com 202",
               f"{r.status_code}: {r.text}")
        checar(len(gravador.chamadas) == 1, "uma tarefa enfileirada")
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.status == StatusRevisao.APLICANDO_AJUSTES,
               "o estado foi reivindicado pelo ENDPOINT, nao pelo worker",
               f"status={rev.status.value}")

        # 8b. Segundo pedido na janela: recusado, e nada e enfileirado.
        r = cli.post(f"/api/v1/revisoes/{rev_id}/aplicar")
        checar(r.status_code == 409, "segundo pedido na janela recebe 409",
               f"{r.status_code}: {r.text}")
        checar(len(gravador.chamadas) == 1,
               "e nenhuma segunda tarefa foi enfileirada")

        # 8c. Dez pedidos CONCORRENTES (criterio de aceite do M14): um 202,
        # nove 409, uma tarefa. Threads de verdade — quem decide e o UPDATE
        # condicional, nao a pre-checagem de leitura, que as dez passam.
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        rev.status = StatusRevisao.CONCLUIDO
        db.commit()
        # O commit acima expira TODOS os objetos da sessao compartilhada do
        # teste (`expire_on_commit`) — inclusive `usuario`, que o override de
        # autenticacao devolve a CADA requisicao. Sem este refresh, os dez
        # fios disparam dez lazy-loads concorrentes na MESMA sessao e 1-2
        # morrem em InvalidRequestError ("concurrent operations are not
        # permitted"), de forma intermitente. O defeito era do arnes, nao do
        # codigo medido — e passou tres diagnosticos parecendo lock de SQLite
        # ate a excecao ser CAPTURADA em vez de deduzida. (Levar o arnes para
        # WAL foi tentado no meio e descartado: PRAGMA por conexao SQLAlchemy
        # entra em transacao — autobegin, a armadilha do BD-1 — e quebra com
        # as conexoes abertas do teste.)
        db.refresh(usuario)
        gravador.chamadas.clear()
        codigos: list = []
        trava = threading.Lock()

        def _pedir() -> None:
            codigo = None
            for _ in range(4):
                try:
                    codigo = cli.post(
                        f"/api/v1/revisoes/{rev_id}/aplicar"
                    ).status_code
                    break
                except OperationalError:
                    time.sleep(0.05)
                except Exception as e:  # diagnostico: fio morto mudo viraria
                    codigo = f"exc:{type(e).__name__}:{e}"[:160]  # "codigo sumido"
                    break
            if codigo is None:
                codigo = "exc:OperationalError persistente"
            with trava:
                codigos.append(codigo)

        fios = [threading.Thread(target=_pedir) for _ in range(10)]
        for f in fios:
            f.start()
        for f in fios:
            f.join()
        checar(codigos.count(202) == 1 and codigos.count(409) == 9,
               "dez pedidos concorrentes: um 202 e nove 409",
               f"codigos={sorted(codigos, key=str)}")
        checar(len(gravador.chamadas) == 1,
               "dez pedidos concorrentes geram UMA tarefa")

        # 8d. Guarda de redelivery: tarefa reentregue com a revisao ja
        # terminal NAO regenera — e nao apaga o pacote disponivel, que o
        # usuario pode estar baixando.
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        rev.status = StatusRevisao.CONCLUIDO
        db.commit()
        resultado = tarefa_aplicar._tarefa.apply(args=(rev_id,))
        corpo = resultado.result
        checar(isinstance(corpo, dict)
               and corpo.get("redelivery_ignorado") is True,
               "tarefa reentregue com revisao concluida e IGNORADA",
               f"resultado={corpo!r}")
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.caminho_pacote_revisado == pacote_antes,
               "o caminho do pacote disponivel nao foi tocado")
        checar(os.path.exists(pacote_antes),
               "e o .zip continua em disco")

        # 8e. Fila indisponivel DEPOIS da reivindicacao: o estado volta —
        # senao a revisao ficaria presa em APLICANDO_AJUSTES sem tarefa
        # nenhuma, ate o watchdog dos 45 min encerra-la como abandonada.
        class DelayQueFalha:
            def delay(self, *args, **kwargs):
                raise RuntimeError("broker fora do ar (simulado)")

        tasks.aplicar_ajustes_task = DelayQueFalha()
        r = cli.post(f"/api/v1/revisoes/{rev_id}/aplicar")
        checar(r.status_code == 503, "fila indisponivel responde 503",
               f"{r.status_code}: {r.text}")
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.status == StatusRevisao.CONCLUIDO,
               "e o estado reivindicado foi REVERTIDO ao terminal anterior",
               f"status={rev.status.value}")

        from app.services import execucao as svc_execucao

        # 8f. M4 (2026-09-01): o lease do P0.5 cobre a APLICACAO.
        #
        # A guarda de redelivery da 8d fecha "tarefa reentregue com revisao
        # ja terminal". O que ela NAO fecha, e o que esta secao fecha, e
        # duas invocacoes VIVAS: com `acks_late`, a reentrega chega enquanto
        # a primeira ainda roda, e as duas encontram `GERANDO_PACOTE`, que a
        # guarda permite de proposito. Dai a pasta FIXA `aplicar_<id>` fica
        # com dois donos, e o `finally` de qualquer uma apaga o trabalho da
        # outra.
        #
        # O cenario e montado do jeito mais direto: alguem detem o lease (o
        # que uma execucao viva teria feito) e a segunda invocacao chega.
        tasks.aplicar_ajustes_task = tarefa_aplicar
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        rev.status = StatusRevisao.GERANDO_PACOTE
        db.commit()

        # O outro dono. `reivindicar` commita sozinho.
        token_do_outro = svc_execucao.reivindicar(db, rev_id)
        checar(token_do_outro is not None,
               "o arnes conseguiu tomar o lease (senao a secao mediria "
               "outra coisa)")

        # A pasta de trabalho da execucao VIVA, com material dentro. Se a
        # invocacao recusada limpar, este arquivo some — e e essa a
        # diferenca entre "gerou duas vezes" e "corrompeu o pacote do
        # cliente". Sem o arquivo, a asercao nao distinguiria "nao apagou"
        # de "nunca existiu".
        pasta_viva = os.path.join(tasks.SCORM_TEMP_DIR, f"aplicar_{rev_id}")
        os.makedirs(pasta_viva, exist_ok=True)
        testemunha = os.path.join(pasta_viva, "trabalho-da-execucao-viva.txt")
        with open(testemunha, "w", encoding="utf-8") as f:
            f.write("material da execucao que detem o lease")

        pacote_da_viva = rev.caminho_pacote_revisado

        resultado = tarefa_aplicar._tarefa.apply(args=(rev_id,))
        corpo = resultado.result
        checar(isinstance(corpo, dict) and corpo.get("lease_recusado") is True,
               "a segunda invocacao viva e RECUSADA pelo lease (M4)",
               f"resultado={corpo!r}")
        checar(os.path.exists(testemunha),
               "e ela NAO apagou a pasta de trabalho de quem detem o lease — "
               "e o `finally` dela que fazia isso",
               f"sumiu: {testemunha}")

        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.status == StatusRevisao.GERANDO_PACOTE,
               "nem tocou no status — mexer nele aqui seria a regressao que "
               "o M17 proibe", f"status={rev.status.value}")
        checar(rev.caminho_pacote_revisado == pacote_da_viva,
               "nem no caminho do pacote")
        checar(rev.processamento_token == token_do_outro,
               "e nao roubou nem devolveu o lease alheio — liberar sem token "
               "reabriria a porta para uma terceira execucao",
               f"token={rev.processamento_token!r}")

        # E o outro lado da moeda: com o lease LIVRE a mesma invocacao
        # trabalha. Sem esta metade, um `return` incondicional no comeco da
        # tarefa passaria por todas as asercoes acima.
        svc_execucao.liberar(db, rev_id, token_do_outro)
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        rev.status = StatusRevisao.GERANDO_PACOTE
        db.commit()
        resultado = tarefa_aplicar._tarefa.apply(args=(rev_id,))
        corpo = resultado.result
        checar(isinstance(corpo, dict) and not corpo.get("lease_recusado"),
               "com o lease livre a MESMA invocacao trabalha — senao a "
               "asercao acima estaria satisfeita por um return incondicional",
               f"resultado={corpo!r}")
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.processamento_token is None,
               "e ela DEVOLVE o lease ao terminar — lease nao devolvido "
               "prenderia a proxima aplicacao ate o prazo vencer",
               f"token={rev.processamento_token!r}")
    finally:
        # As secoes seguintes nao herdam nada desta: duble sincrono de volta
        # e estado terminal restaurado mesmo se uma checagem falhou no meio.
        tasks.aplicar_ajustes_task = tarefa_aplicar
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        if rev is not None and rev.status != StatusRevisao.CONCLUIDO:
            rev.status = StatusRevisao.CONCLUIDO
            db.commit()


def teste_parcial_continua_parcial(db, cli, tarefa_aplicar) -> None:
    """
    Secao 9 — decisao B do responsavel (2026-08-16): gerar o pacote nao apaga
    a parcialidade.

    O achado (v4.0, aberto ate aqui): revisao `Concluido Parcial` que gerava
    pacote terminava `Concluido` — o marcador sumia, e quem olhasse depois
    leria cobertura total numa revisao que nunca cobriu tudo. "Ausencia de
    marca = cobertura total" e a familia de leitura mais cara deste projeto
    (a mesma do 'Concluido Parcial com zero apontamentos').

    A informacao viaja como ARGUMENTO da tarefa (o M14 ja apagou o status de
    origem da tabela na reivindicacao, e o redelivery reentrega a mesma
    mensagem com os mesmos argumentos), entao esta secao usa a tarefa REAL
    em processo — o que ela prova e o caminho inteiro: endpoint le a origem,
    passa, e a tarefa volta para ela.
    """
    secao("9. Parcial que gera pacote CONTINUA parcial (decisao B)")

    rev = (
        db.query(RevisaoSCORM)
        .filter(
            RevisaoSCORM.status == StatusRevisao.CONCLUIDO,
            RevisaoSCORM.caminho_pacote_revisado.isnot(None),
        )
        .order_by(RevisaoSCORM.id.desc())
        .first()
    )
    if not checar(rev is not None,
                  "ha revisao concluida com pacote para exercitar"):
        return
    rev_id = rev.id
    try:
        # A mesma revisao, agora como PARCIAL (e o que a #34/#36 seriam se
        # tivessem relatorio): aplicar de novo deve REGERAR o pacote e voltar
        # ao MESMO terminal de origem.
        rev.status = StatusRevisao.CONCLUIDO_PARCIAL
        db.commit()

        r = cli.post(f"/api/v1/revisoes/{rev_id}/aplicar")
        checar(r.status_code == 202,
               "aplicar sobre um Concluido Parcial e aceito (esta em "
               "_ESTADOS_APLICAVEIS)", f"{r.status_code}: {r.text}")
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        checar(rev.status == StatusRevisao.CONCLUIDO_PARCIAL,
               "ao final, a revisao VOLTA a Concluido Parcial — o pacote nao "
               "muda quanto do material foi revisado",
               f"status={rev.status.value}")
        checar(bool(rev.caminho_pacote_revisado)
               and os.path.exists(rev.caminho_pacote_revisado),
               "e o pacote foi gerado e esta em disco")
        s = cli.get(f"/api/v1/revisoes/{rev_id}/status").json()
        checar(s["pacote_pronto"] is True and s["terminal"] is True,
               "a tela ve pacote pronto NUM terminal parcial — o download "
               "nao depende do status, depende do arquivo existir")
        pacote = cli.get(f"/api/v1/revisoes/{rev_id}/pacote")
        checar(pacote.status_code == 200,
               "o download do pacote funciona com a revisao parcial",
               f"{pacote.status_code}")
    finally:
        # As secoes seguintes nao herdam o estado desta.
        db.expire_all()
        rev = db.get(RevisaoSCORM, rev_id)
        if rev is not None and rev.status != StatusRevisao.CONCLUIDO:
            rev.status = StatusRevisao.CONCLUIDO
            db.commit()


# ---------------------------------------------------------------------------
# 14. Ancoras SOBREPOSTAS: aceitar os dois nao pode quebrar o arquivo
# ---------------------------------------------------------------------------
class ProvedorDublaSobrepostas(ProvedorDubla):
    """
    Devolve DOIS achados aninhados para o mesmo fragmento.

    Reproduz o que apareceu no primeiro uso real do servidor (2026-09-06): o
    ORT-1 apontou a PALAVRA e a IA apontou a FRASE INTEIRA que a contem. Sao
    ancoras aninhadas, e o revisor aceita as duas — porque "Aceitar
    selecionados" e um clique so e ninguem le trecho por trecho.

    O estreito vai PRIMEIRO de proposito: `separar_sobrepostos` mantem o
    primeiro na ordem recebida, e o modulo assume essa escolha como arbitraria.
    Travar qual dos dois vence faz uma mudanca silenciosa dessa politica ficar
    vermelha com o nome do que mudou, em vez de so trocar o arquivo entregue.
    """

    def revisar_lote(self, system_prompt, lote, numero_lote):
        super().revisar_lote(system_prompt, lote, numero_lote)
        achados = []
        for frag in lote:
            texto = frag["texto"]
            if ERRADO not in texto:
                continue
            achados.append({
                "arquivo": frag["arquivo"],
                "trecho_original": ERRADO,
                "sugestao": CERTO,
                "justificativa": "Erro de grafia: falta o 't'.",
                "categoria": "Ortografia",
                "severidade": "Alta",
                "objetivo": True,
                "regra_origem": "",
            })
            achados.append({
                "arquivo": frag["arquivo"],
                "trecho_original": texto,
                "sugestao": texto.replace(ERRADO, CERTO).replace(
                    "Damos", "Seguimos"),
                "justificativa": "Reescrita da frase inteira.",
                "categoria": "Ortografia",
                "severidade": "Media",
                "objetivo": True,
                "regra_origem": "",
            })
        return achados


def teste_ancoras_sobrepostas(db, cli, projeto, tarefa_aplicar) -> None:
    secao("14. Ancoras sobrepostas: aceitar os dois nao pode quebrar o arquivo")

    caminho = os.path.join(_TMP, "sobreposta.srt")
    montar_srt(caminho)

    codigo, corpo = revisar(cli, projeto.id, caminho, "text/plain")
    if not checar(codigo == 202, "upload aceito", f"{codigo}: {corpo}"):
        return
    revisao_id = corpo["revisao_id"]

    db.expire_all()
    rev = db.get(RevisaoSCORM, revisao_id)
    if not checar(rev.status == StatusRevisao.CONCLUIDO,
                  "revisao concluida", f"{rev.status.value} erro={rev.erro!r}"):
        return

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/apontamentos")
    dados = r.json()
    itens = dados["apontamentos"] if isinstance(dados, dict) else dados
    ids = [i["id"] for i in itens]
    if not checar(
        len(ids) == 2,
        "dois apontamentos ANINHADOS no mesmo trecho (a palavra e a frase)",
        f"{len(ids)}: {[i.get('trecho_original') for i in itens]}",
    ):
        return

    aceitar_todos(cli, revisao_id, ids)
    db.expire_all()
    aceitos = [
        a for a in db.query(Apontamento).filter(
            Apontamento.revisao_id == revisao_id).all()
        if a.status == StatusApontamento.ACEITO
    ]
    checar(len(aceitos) == 2,
           "o revisor aceitou os DOIS (e o que 'Aceitar selecionados' faz)",
           f"{len(aceitos)}")

    r = cli.post(f"/api/v1/revisoes/{revisao_id}/aplicar")
    checar(r.status_code == 202,
           "a aplicacao NAO e recusada por existir conflito", r.text[:200])

    db.expire_all()
    rev = db.get(RevisaoSCORM, revisao_id)
    if not checar(
        rev.caminho_pacote_revisado is not None,
        "o pacote FOI gerado — conflito nao vira falha da revisao",
        f"status={rev.status.value}\n{tarefa_aplicar.ultimo_erro()}",
    ):
        return

    resumo = json.loads(rev.resumo_aplicacao or "{}")
    checar(resumo.get("aplicados") == 1,
           "exatamente UM dos dois foi aplicado", f"{resumo}")
    checar(resumo.get("recusados") == 1,
           "o outro foi RECUSADO, e nao escrito por cima", f"{resumo}")
    motivos = " ".join(resumo.get("motivos") or [])
    checar("escolha um dos dois" in motivos,
           "o motivo diz ao revisor O QUE FAZER, nao 'conteudo divergente'",
           motivos[:200])

    r = cli.get(f"/api/v1/revisoes/{revisao_id}/pacote")
    if not checar(r.status_code == 200, "download responde 200",
                  str(r.status_code)):
        return
    entregue = r.content.decode("utf-8")

    # Os dois desfechos possiveis, inteiros. Comparar contra os DOIS e o que
    # distingue "aplicou um" de "aplicou os dois e embaralhou": uma mistura nao
    # e igual a nenhum deles.
    esperado_estreito = SRT_ORIGINAL.replace(ERRADO, CERTO)
    esperado_amplo = esperado_estreito.replace("Damos", "Seguimos")
    checar(entregue in (esperado_estreito, esperado_amplo),
           "o arquivo e EXATAMENTE um dos dois desfechos, nunca uma mistura",
           repr(entregue[:160]))
    checar(entregue == esperado_estreito,
           "venceu o PRIMEIRO da ordem recebida (politica assumida no modulo)",
           repr(entregue[:160]))
    checar(ERRADO not in entregue,
           "o erro plantado sumiu do arquivo entregue")

    tempos_antes = [ln for ln in SRT_ORIGINAL.splitlines() if "-->" in ln]
    tempos_depois = [ln for ln in entregue.splitlines() if "-->" in ln]
    checar(tempos_antes == tempos_depois,
           "as linhas de tempo continuam identicas mesmo com conflito",
           f"{tempos_depois}")

    # O ultimo elo: sem a tela mostrando o motivo, o ajuste recusado sumiria em
    # silencio e o revisor acharia que os dois entraram. Comentario nao conta —
    # e a licao do FEAT-13, e por isso os comentarios saem antes.
    _raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(_raiz, "app", "static", "app.js"),
              encoding="utf-8") as fh:
        js_bruto = fh.read()
    js = re.sub(r"/\*.*?\*/", " ", js_bruto, flags=re.S)
    js = re.sub(r"(?m)^\s*//.*$", " ", js)
    checar("resumo.motivos" in js and "pacote-recusas" in js,
           "a TELA mostra os motivos da recusa (senao o ajuste some calado)")


# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 70)
    print("CAMINHO INTEIRO COM DUBLA DE IA - CUSTO ZERO (ROB-1)")
    print("=" * 70)
    print(f"  banco e arquivos temporarios em: {_TMP}")

    # Celery fora do caminho: `.delay()` executa em processo.
    tarefa_processar = TarefaSincrona(tasks.processar_scorm_task)
    tarefa_aplicar = TarefaSincrona(tasks.aplicar_ajustes_task)
    router_upload.processar_scorm_task = tarefa_processar
    # `aplicar_ajustes_task` e importada DENTRO da rota, entao o alvo do duble
    # e o modulo do worker.
    tasks.aplicar_ajustes_task = tarefa_aplicar

    criar_provedor_real = tasks.criar_provedor
    db = None
    try:
        db, cli, _usuario, projeto = montar()

        dubla = ProvedorDubla()
        tasks.criar_provedor = lambda *a, **k: dubla
        teste_pptx(db, cli, projeto, dubla, tarefa_processar, tarefa_aplicar)

        dubla_docx = ProvedorDubla()
        tasks.criar_provedor = lambda *a, **k: dubla_docx
        teste_docx_ocorrencias(db, cli, projeto, dubla_docx, tarefa_aplicar)

        dubla_srt = ProvedorDubla()
        tasks.criar_provedor = lambda *a, **k: dubla_srt
        teste_srt(db, cli, projeto, dubla_srt, tarefa_processar, tarefa_aplicar)

        # Logo apos o SRT de proposito: a secao 8 reusa a revisao concluida
        # mais recente COM pacote gerado, e as secoes seguintes criam
        # revisoes sem pacote que mudariam o "mais recente".
        teste_aplicacao_unica(db, cli, tarefa_aplicar, _usuario)
        teste_parcial_continua_parcial(db, cli, tarefa_aplicar)
        teste_barreira_de_massa(db, cli, projeto, dubla, tarefa_aplicar)
        teste_lote_truncado(db, cli)
        teste_registro_visual_no_worker(db, cli, projeto)
        teste_sem_categoria_de_ia(db, cli, projeto)
        teste_escopo_que_falhou(db, cli, projeto)
        teste_execucao_unica(db, cli, projeto)
        dubla_scorm = ProvedorDubla()
        tasks.criar_provedor = lambda *a, **k: dubla_scorm
        teste_scorm(db, cli, projeto, dubla_scorm, tarefa_processar,
                    tarefa_aplicar)
        teste_cancelamento(db, cli, projeto)
        teste_original_ausente(db, cli, projeto, tarefa_aplicar)
        teste_autorizacao_entre_projetos(db, cli, projeto)

        teste_sem_achado(db, cli, projeto)
        teste_todos_os_lotes_perdidos(db, cli, projeto)

        dubla_volta = ProvedorDubla()
        tasks.criar_provedor = lambda *a, **k: dubla_volta
        teste_caminho_de_volta(db, cli, projeto)

        # Depois do `teste_caminho_de_volta` de proposito: aquela secao conta
        # as revisoes da lista, e uma revisao nova aqui mudaria a contagem.
        dubla_sobrepostas = ProvedorDublaSobrepostas()
        tasks.criar_provedor = lambda *a, **k: dubla_sobrepostas
        teste_ancoras_sobrepostas(db, cli, projeto, tarefa_aplicar)

        # Por ultimo: esta secao instala uma fabrica-espia propria e mexe na
        # tabela de configuracao. Vindo antes, deixaria a configuracao gravada
        # atras de si para as demais.
        teste_config_ia_chega_ao_worker(db, cli, projeto)
        teste_versao_do_prompt(db, cli, projeto)
        teste_revisao_dupla_no_worker(db, cli, projeto)
    finally:
        tasks.criar_provedor = criar_provedor_real
        tasks.aplicar_ajustes_task = tarefa_aplicar._tarefa
        router_upload.processar_scorm_task = tarefa_processar._tarefa
        app.dependency_overrides.clear()
        if db is not None:
            db.close()
        # Ambiente de quem roda restaurado — outro script na mesma sessao nao
        # deve herdar a tabela de precos nem o banco deste teste.
        for chave, valor in _ANTERIOR.items():
            if valor is None:
                os.environ.pop(chave, None)
            else:
                os.environ[chave] = valor
        try:
            engine.dispose()
            shutil.rmtree(_TMP, ignore_errors=True)
        except Exception:
            pass

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{len(_falhas)} FALHA(S) de {_ok + len(_falhas)} verificacoes:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM (caminho completo, custo zero).")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
