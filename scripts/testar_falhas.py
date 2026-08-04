"""
scripts/testar_falhas.py
========================

Testa que uma falha CHEGA A QUEM CLICOU — custo zero, sem chamar nenhuma API.

    python -m scripts.testar_falhas

Por que este teste existe
-------------------------
Encontrado em 2026-08-01, do jeito mais caro: o responsavel enviou um guia de
estilo, mandou extrair, e a tela nao disse nada. Ele reportou como problema de
feedback visual — "preciso ver isso sendo carregado". Era mais que isso.

O que realmente acontecia:

1. A conta da Anthropic estava sem credito.
2. A API devolveu 400 com "Your credit balance is too low to access the
   Anthropic API".
3. `services/guias.py` gravava `Falha` no banco e **re-levantava a excecao
   crua**.
4. O FastAPI, sem handler para ela, respondia `500 Internal Server Error` com
   corpo `{"detail":"Internal Server Error"}`.
5. A tela mostrava um erro generico — ou nada.

A explicacao existia em DOIS lugares: a coluna `erro` do guia e o log do
servidor. Nenhum dos dois e olhado por quem acabou de clicar num botao.

A mesma falha existia, pior, na revisao: `revisoes_scorm` **nao tinha coluna de
erro nenhuma**, e a tela dizia com todas as letras "Verifique o terminal do
worker para o motivo" — um terminal a que quem usa o sistema quase nunca tem
acesso, e as vezes nem a maquina.

O que este teste trava
----------------------
- Ficar sem credito, chave recusada e limite de taxa **nao viram 500**. Nao sao
  defeito nosso: sao condicoes operacionais previsiveis de depender de um
  terceiro, e cada uma pede uma acao diferente de quem esta na tela.
- O motivo e gravado **junto** com o status `Falha`, na mesma transacao.
- O motivo sai no `/status`, que e o que a tela consulta.
- A tela usa esse campo, e a frase "verifique o terminal do worker" **nao volta**
  como texto principal.

O modo de falha aqui e silencioso: nada quebra, nada aparece vermelho. O
sistema so passa a responder "erro interno" para uma pergunta que ele sabe
responder — e o usuario conclui que "nao aconteceu nada".
"""

import os
import re
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.erros import (  # noqa: E402
    ErroFornecedorIA,
    ErroProcessamento,
    classificar_erro_de_ia,
)
from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    Cliente,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    StatusRevisao,
    Usuario,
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


def montar_banco():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    usuario = Usuario(
        email="admin@revvo.com.br", senha_hash="x",
        role=RoleUsuario.ADMIN_GLOBAL, is_active=True,
    )
    db.add(usuario)
    cliente = Cliente(nome="Cliente Teste")
    db.add(cliente)
    db.flush()
    projeto = ProjetoCurso(nome="Projeto Teste", cliente_id=cliente.id)
    db.add(projeto)
    db.commit()
    return db, usuario, projeto


def nova_revisao(db, usuario, projeto, status=StatusRevisao.REVISANDO_IA):
    r = RevisaoSCORM(
        usuario_id=usuario.id, projeto_id=projeto.id,
        nome_arquivo_original="curso.zip", caminho_arquivo_temp="/tmp/x.zip",
        status=status,
    )
    db.add(r)
    db.commit()
    return r


def main() -> int:
    print("=" * 70)
    print("FALHA QUE CHEGA A QUEM CLICOU")
    print("=" * 70)

    # --- 1. Cada causa vira acao diferente --------------------------------
    print("\n1. A causa vira uma acao possivel, nao 'erro interno'")
    # (texto do fornecedor, HTTP esperado, palavra que prova a traducao, rotulo)
    casos = (
        ("BadRequestError: Error code: 400 - {'type': 'error', 'error': "
         "{'message': 'Your credit balance is too low to access the Anthropic "
         "API. Please go to Plans & Billing to upgrade or purchase credits.'}}",
         502, "credito", "sem credito (o caso real de 2026-08-01)"),
        ("AuthenticationError: Error code: 401 - invalid x-api-key",
         502, "chave", "chave recusada"),
        ("PermissionDenied: API key not valid. Please pass a valid API key.",
         502, "chave", "chave recusada (dialeto do Gemini)"),
        ("RateLimitError: Error code: 429 - rate_limit_error",
         429, "taxa", "limite de taxa"),
        ("ResourceExhausted: 429 quota exceeded",
         429, "taxa", "limite de taxa (dialeto do Gemini)"),
        ("BadRequestError: request_too_large - 40 MB",
         413, "grande", "documento grande demais"),
        ("APIConnectionError: Connection timed out",
         502, "respondeu", "fornecedor sem resposta"),
        ("InternalServerError: Error code: 503 - overloaded_error",
         502, "respondeu", "fornecedor sobrecarregado"),
    )
    for texto, http_esperado, palavra, rotulo in casos:
        t = classificar_erro_de_ia(RuntimeError(texto))
        checar(t.status_http == http_esperado,
               f"{rotulo} -> HTTP {http_esperado}", f"deu {t.status_http}")
        checar(palavra in t.mensagem.lower(),
               f"{rotulo}: a mensagem diz o que fazer", t.mensagem)

    checar(
        all(classificar_erro_de_ia(RuntimeError(c[0])).status_http != 500
            for c in casos),
        "NENHUMA causa conhecida vira 500 — recusa do fornecedor nao e "
        "defeito nosso",
    )

    # A ordem das regras importa: "quota" aparece nos dois vocabularios.
    credito = classificar_erro_de_ia(
        RuntimeError("insufficient_quota: você excedeu sua cota atual"))
    checar(
        "credito" in credito.mensagem.lower(),
        "'insufficient_quota' e lido como falta de credito, nao como taxa",
        credito.mensagem,
    )

    # Erro de CONFIGURACAO nossa (nome de provedor errado no .env) tambem
    # precisa de mensagem propria: "o fornecedor recusou" mandaria o usuario
    # olhar a conta de IA quando o problema esta a uma linha de distancia, no
    # arquivo .env. Achado na auditoria de 2026-08-01, no codigo escrito no
    # mesmo dia: `criar_provedor` ficava FORA do try de `extrair_candidatas`.
    conf = classificar_erro_de_ia(ErroProcessamento(
        "IA_TEXTO_PROVEDOR='gemniiii' nao e um provedor conhecido "
        "(disponiveis: anthropic, gemini)."))
    checar(".env" in conf.mensagem and "IA_GUIA_PROVEDOR" in conf.mensagem,
           "provedor inexistente manda olhar o .env, nao a conta de IA",
           conf.mensagem)

    # --- 2. Degradacao honesta -------------------------------------------
    print("\n2. Mensagem que ninguem previu")
    novo = classificar_erro_de_ia(RuntimeError("XptoError: falha nao catalogada"))
    checar(novo.status_http == 502,
           "cai no generico do fornecedor, nao em 500")
    checar("falha nao catalogada" in novo.mensagem,
           "e leva o texto ORIGINAL junto — pior que traduzido, melhor que mudo",
           novo.mensagem)
    checar(isinstance(novo, ErroFornecedorIA),
           "continua sendo ErroFornecedorIA (o endpoint sabe tratar)")

    # --- 3. Status e motivo na MESMA transacao ---------------------------
    print("\n3. O motivo e gravado junto com a Falha")
    from app.worker.tasks import _marcar_falha

    db, usuario, projeto = montar_banco()

    r1 = nova_revisao(db, usuario, projeto)
    _marcar_falha(db, r1, "A conta de IA esta sem credito.")
    checar(r1.status is StatusRevisao.FALHA, "status vira Falha")
    checar(r1.erro == "A conta de IA esta sem credito.",
           "o motivo fica no banco, nao so no log", str(r1.erro))

    # 500 caracteres e o limite da coluna. Truncar e melhor que estourar a
    # gravacao — perder o motivo inteiro por causa do tamanho seria voltar ao
    # problema que esta coluna existe para resolver.
    r2 = nova_revisao(db, usuario, projeto)
    _marcar_falha(db, r2, "x" * 900)
    checar(len(r2.erro) == 500,
           "motivo gigante e truncado, nao estoura a gravacao",
           f"len={len(r2.erro or '')}")

    # `revisao is None` acontece quando a falha ocorre antes de a revisao ser
    # carregada. Nao pode virar AttributeError DENTRO do except — isso trocaria
    # a causa real por uma secundaria no log.
    _marcar_falha(db, None, "sem revisao")
    checar(True, "revisao ausente nao quebra o tratamento de erro")

    # --- 4. Falha de negocio tambem explica ------------------------------
    print("\n4. Falha de negocio (arquivo invalido) tambem chega inteira")
    r3 = nova_revisao(db, usuario, projeto)
    _marcar_falha(db, r3, str(ErroProcessamento(
        "O .zip nao contem imsmanifest.xml.")))
    checar("imsmanifest" in (r3.erro or ""),
           "a mensagem de dominio vai inteira para a tela", str(r3.erro))

    # --- 4b. Falha total nao pode se chamar "Concluido Parcial" ----------
    # Achado em 2026-08-01 olhando o historico do banco: as revisoes #34 e #36
    # constavam como "Concluido Parcial" com ZERO tokens e ZERO apontamentos —
    # a conta estava sem credito e TODOS os lotes falharam na primeira chamada.
    # Na tela isso e indistinguivel de "revisamos e nao achamos nada", que e a
    # leitura mais perigosa possivel: aprova-se um material que ninguem revisou.
    print("\n4b. Todos os lotes perdidos = Falha, nao 'Parcial'")
    import app.worker.tasks as tasks

    def executar_falso(perdidos, total):
        """Substitui `_executar_lotes` para simular N lotes perdidos."""
        return lambda *a, **kw: ([], perdidos, total)

    original = tasks._executar_lotes
    try:
        tasks._executar_lotes = executar_falso(3, 3)
        try:
            tasks._revisar_fragmentos(
                [{"id": 1, "arquivo": "a.html", "texto": "x"}],
                [], 1, criterios=None, ao_consumir=None,
            )
            checar(False, "3 de 3 lotes perdidos levanta ErroProcessamento")
        except ErroProcessamento as e:
            checar("Nenhum dos 3 lote" in str(e),
                   "3 de 3 lotes perdidos levanta ErroProcessamento", str(e))
            checar("provedor de IA" in str(e),
                   "e a mensagem aponta para onde olhar")

        # Perda PARCIAL continua sendo parcial: o relatorio existe e vale,
        # so nao cobre tudo. Transformar isso em falha jogaria fora trabalho
        # ja pago.
        tasks._executar_lotes = executar_falso(1, 3)
        _apont, parcial = tasks._revisar_fragmentos(
            [{"id": 1, "arquivo": "a.html", "texto": "x"}],
            [], 1, criterios=None, ao_consumir=None,
        )
        checar(parcial is True,
               "1 de 3 lotes perdidos continua sendo PARCIAL (nao vira falha)")
    finally:
        tasks._executar_lotes = original

    # --- 5. O campo sai no /status ---------------------------------------
    print("\n5. O motivo sai no endpoint que a tela consulta")
    from app.api.routers.revisoes import StatusOut

    checar("erro" in StatusOut.model_fields,
           "StatusOut expoe `erro` — sem isto a tela nunca o veria")
    checar(StatusOut.model_fields["erro"].default is None,
           "e opcional: revisao antiga (sem motivo gravado) nao quebra a API")

    fonte_rotas = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "api", "routers", "revisoes.py"),
        encoding="utf-8").read()
    checar("erro=revisao.erro" in fonte_rotas,
           "o endpoint preenche o campo (declarar sem preencher seria pior: "
           "a API prometeria o motivo e devolveria sempre nulo)")

    # --- 6. A tela usa o campo -------------------------------------------
    print("\n6. A tela mostra o motivo")
    # Marcacao E comportamento: o JavaScript da tela saiu do `index.html` para
    # `app.js` em 2026-08-04 (SEG-7), e as tres verificacoes abaixo sao sobre o
    # que o JS faz com o campo `erro`. Ler so o HTML as deixou vermelhas sem
    # nenhum defeito de produto por tras.
    _est = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "app", "static")
    html = "\n".join(
        open(os.path.join(_est, nome), encoding="utf-8").read()
        for nome in ("index.html", "app.js")
    )

    checar("s.erro" in html, "a tela le `s.erro` do status")
    checar(
        not re.search(r"textContent\s*=\s*['\"]O processamento não foi "
                      r"concluído\. Verifique o terminal", html),
        "a frase 'Verifique o terminal do worker' nao volta como texto "
        "principal (quem usa o sistema nao tem esse terminal)",
    )

    # O guia tem o mesmo problema e a mesma cura: a linha precisa ser repintada
    # tambem quando a extracao falha, senao fica em "lendo com a IA…" para
    # sempre — indistinguivel de uma leitura em curso.
    trecho_guia = html[html.find("guias/${g.id}/extrair") - 400:
                       html.find("guias/${g.id}/extrair") + 700]
    checar("finally" in trecho_guia and "desenharGuias" in trecho_guia,
           "extracao de guia repinta a lista TAMBEM quando falha")

    # --- 7. Watchdog de etapa parada (ROB-4) ------------------------------
    #
    # O que ele existe para resolver: entre o worker morrer e os 45 minutos do
    # encerramento por abandono, a tela mostrava barra de progresso viva e nada
    # mais. Quem enviou esperava 45 minutos por uma falha que ja era certa no
    # primeiro minuto.
    #
    # O criterio de aceite do ROB-4 tem DUAS metades, e a segunda e a dificil:
    # "tela mostra o aviso" **e** "nenhum falso positivo em revisao de lote
    # longo". A analise visual de 173 telas leva ~15 minutos, e ate hoje gravava
    # o detalhe UMA vez ("Analisando as telas") — um watchdog ingenuo acusaria
    # justamente a revisao que trabalha mais. Dai o batimento por lote.
    print("\n7. Watchdog de etapa parada (ROB-4)")

    from app.api.routers import revisoes as mod_rev

    class _RevFalsa:
        def __init__(self, status, criada, ident=1):
            self.id = ident
            self.status = status
            self.data_criacao = criada

    agora = datetime.now(timezone.utc)
    limiar = mod_rev.MINUTOS_SILENCIO_AVISO

    checar(limiar < mod_rev.MINUTOS_ABANDONO,
           f"o aviso ({limiar} min) vem ANTES do encerramento "
           f"({mod_rev.MINUTOS_ABANDONO} min) — depois seria inutil")

    # DUBLE do sinal de vida, e nao o Redis real. A primeira versao deste bloco
    # dependia de o Redis estar vazio: ela passava sozinha e FALHAVA dentro do
    # `medir_cobertura`, porque um script anterior da mesma execucao havia
    # gravado batida para a revisao 1 no Redis da maquina — o silencio virava
    # zero e o aviso, correto, nao aparecia. Mesma armadilha do `testar_parecer`:
    # teste que afirma o estado do ambiente de quem roda fica vermelho num lugar
    # e verde no outro, o que treina o time a ignorar a CI.
    original = mod_rev.segundos_de_silencio
    try:
        # --- Caminho 1: nenhuma batida (worker nunca pegou a tarefa) --------
        mod_rev.segundos_de_silencio = lambda _id: None

        nova = _RevFalsa(StatusRevisao.PENDENTE, agora - timedelta(minutes=1))
        checar(mod_rev._aviso_de_parada(nova, terminal=False) is None,
               "revisao de 1 minuto NAO recebe aviso (falso positivo seria o "
               "defeito, nao o silencio)")

        quase = _RevFalsa(StatusRevisao.REVISANDO_IA,
                          agora - timedelta(minutes=limiar - 1))
        checar(mod_rev._aviso_de_parada(quase, terminal=False) is None,
               f"a {limiar - 1} min ainda nao avisa — o limiar e limiar")

        parada = _RevFalsa(StatusRevisao.REVISANDO_IA,
                           agora - timedelta(minutes=limiar + 3))
        aviso = mod_rev._aviso_de_parada(parada, terminal=False)
        checar(aviso is not None, f"sem batida, a {limiar + 3} min avisa")

        # --- Caminho 2: o worker BATEU agora --------------------------------
        # A verificacao que o criterio de aceite do ROB-4 exige: revisao ANTIGA,
        # mas viva. E o caso da analise visual de 173 telas — 15 minutos de
        # trabalho legitimo. Se o aviso aparecesse aqui, o watchdog estaria
        # acusando a revisao que trabalha mais.
        mod_rev.segundos_de_silencio = lambda _id: 12.0
        antiga_mas_viva = _RevFalsa(StatusRevisao.REVISANDO_VISUAL,
                                    agora - timedelta(minutes=40))
        checar(mod_rev._aviso_de_parada(antiga_mas_viva, terminal=False) is None,
               "revisao de 40 min com batida de 12 s NAO recebe aviso — lote "
               "longo e legitimo nao pode virar alarme (criterio do ROB-4)")

        # E o inverso: recem-criada, mas o worker calado ha muito tempo.
        mod_rev.segundos_de_silencio = lambda _id: (limiar + 2) * 60
        recente_e_calada = _RevFalsa(StatusRevisao.REVISANDO_IA,
                                     agora - timedelta(seconds=30))
        avisa = mod_rev._aviso_de_parada(recente_e_calada, terminal=False)
        checar(avisa is not None,
               "a batida vence a idade: revisao criada ha 30 s com worker "
               "calado ha muito tempo recebe aviso")
        checar(avisa is not None and "sem avanco" in avisa,
               "com batida, a mensagem diz 'sem avanco'; sem batida, 'sem "
               "sinal do processamento' — sao situacoes diferentes")

        mod_rev.segundos_de_silencio = lambda _id: None
        aviso = mod_rev._aviso_de_parada(parada, terminal=False)

        # Sem batida E sem data de criacao nao ha como medir silencio. Avisar
        # seria acusar sem base; devolver None e admitir a ignorancia.
        #
        # Esta assercao estava FORA do bloco do duble na primeira versao e
        # falhou por isso: com o Redis real, a revisao 1 tinha batida antiga de
        # outro script e o silencio media horas. Mesmo defeito que este bloco
        # acabou de consertar, cometido duas linhas abaixo — o duble so vale
        # dentro do `try`.
        checar(mod_rev._aviso_de_parada(
            _RevFalsa(StatusRevisao.PENDENTE, None), terminal=False) is None,
            "sem data de criacao e sem batida, nao inventa um aviso")
    finally:
        mod_rev.segundos_de_silencio = original
    checar(aviso is not None and "worker" in aviso,
           "o aviso nomeia a causa mais comum (worker fora do ar), em vez de "
           "dizer so 'algo pode estar errado'")
    checar(aviso is not None and str(mod_rev.MINUTOS_ABANDONO) in aviso,
           "o aviso diz QUANDO a revisao sera encerrada — quem le decide se "
           "espera ou se vai conferir o worker")
    checar(aviso is not None and "pode simplesmente estar" in aviso,
           "o aviso admite a possibilidade de estar tudo bem: e aviso, nao "
           "veredito, e a revisao pode voltar a andar sozinha")

    # Terminou: nao ha o que esperar, e um aviso aqui seria ruido puro.
    for status in (StatusRevisao.CONCLUIDO, StatusRevisao.FALHA):
        velha = _RevFalsa(status, agora - timedelta(hours=5))
        checar(mod_rev._aviso_de_parada(velha, terminal=True) is None,
               f"revisao {status.value} nao recebe aviso de parada")

    # O batimento existe e e chamado nos dois lacos longos — sem isso o aviso
    # apareceria durante a analise visual e a captura de telas, que sao as
    # etapas mais demoradas e mais saudaveis do sistema.
    from app.core import progresso as mod_prog
    # A versao anterior desta verificacao era `hasattr(mod_prog, "tocar")` —
    # presenca, nao uso. Ela passou verde sobre uma funcao que eu havia criado e
    # NUNCA chamado, que e o mesmo defeito que o plano registra contra o
    # `REVISAO_REPROCESSAR` (no enum desde julho, zero chamadores). A funcao foi
    # apagada; a verificacao passou a exigir que o batimento REALMENTE aconteca
    # dentro de `definir_detalhe`, que e quem o worker chama.
    fonte_prog = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "core", "progresso.py"), encoding="utf-8").read()
    corpo_definir = fonte_prog[fonte_prog.index("def definir_detalhe"):
                               fonte_prog.index("def _bater")]
    checar("_bater(" in corpo_definir,
           "`definir_detalhe` grava o batimento — e por ele que o sinal de vida "
           "chega ao watchdog, sem exigir chamada extra do worker")
    checar(hasattr(mod_prog, "segundos_de_silencio"),
           "progresso.py expoe a leitura do silencio")
    checar(not hasattr(mod_prog, "tocar"),
           "nao ha funcao de batimento sem chamador (codigo morto que um "
           "`hasattr` faria passar por implementado)")

    fonte_tasks = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "worker", "tasks.py"), encoding="utf-8").read()
    checar("Analisando telas: lote" in fonte_tasks,
           "a analise visual publica o detalhe POR LOTE (antes era uma vez "
           "para uma etapa de ~15 min em 173 telas)")
    checar("Abrindo as telas do curso" in fonte_tasks,
           "a captura de telas publica progresso por tela (capturar 60 telas "
           "leva minutos)")

    checar("aviso_parada" in html,
           "a tela mostra o aviso — campo na API que a tela ignora nao serve "
           "para nada")

    db.close()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
