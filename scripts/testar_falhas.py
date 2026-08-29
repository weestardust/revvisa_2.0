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
import shutil
import sys
import tempfile
import time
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


# ---------------------------------------------------------------------------
# 10. A rota que serve o print, nas DUAS origens (2026-08-05)
# ---------------------------------------------------------------------------
def teste_rota_captura(db, usuario, projeto) -> None:
    """
    O print chega ao revisor, venha do container ou do disco.

    Contexto: ate 2026-08-05 o renderizador capturava a tela, mandava para a IA
    e **descartava a imagem**. A revisao #42 (SCORM real) produziu 7 achados
    visuais legitimos — "contraste extremamente baixo no botao", "botao
    sobreposto ao losango azul" — e ZERO print, nem na tela nem no relatorio.
    Achado sobre a imagem sem a imagem e inacionavel.

    Agora ha duas origens de `captura_ref`, e a rota precisa atender as duas:
    `render:<arquivo>` (guardado por nos) e sem prefixo (membro do container).
    """
    print("\n10. A rota do print serve as duas origens, e barra travessia")

    import os as _os

    from fastapi.testclient import TestClient

    from app.api.dependencies import get_current_active_user
    from app.api.routers import revisoes as mod_rev
    from app.core.armazenamento import PREFIXO_CAPTURA_SALVA
    from app.db.database import get_db
    from app.db.models import (
        Apontamento,
        CategoriaApontamento,
        EscopoApontamento,
        SeveridadeApontamento,
        StatusApontamento,
    )
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: usuario
    cliente = TestClient(app)

    # JPEG minimo de verdade: a rota confere a ASSINATURA e recusa o que nao e
    # imagem, para a referencia nao virar caminho de exfiltrar membro qualquer.
    jpeg = bytes.fromhex("ffd8ff") + b"\x00" * 40

    # --- Pasta TEMPORARIA, e nao a real (corrigido em 2026-08-05) ---------
    # A primeira versao usava o `SCORM_TEMP_DIR` do `.env` de quem roda, e o
    # efeito apareceu na pasta de producao: `capturas_1/` e `capturas_17/`
    # criadas por execucao de teste. As revisoes 1 e 17 EXISTEM no banco real —
    # os ids do banco em memoria comecam em 1 e colidem com os de verdade.
    #
    # Nao houve dano (nenhuma daquelas revisoes tem `captura_ref` gravada, entao
    # a rota nao serviria nada), mas o padrao e inaceitavel: teste que escreve na
    # pasta de DADOS DE CLIENTE, com id que colide, esta a um passo de
    # sobrescrever o print de uma revisao real. Mesma familia do `testar_parecer`:
    # teste nao toca o ambiente de quem roda.
    #
    # Substitui `mod_rev.SCORM_TEMP_DIR`, e nao a variavel do modulo de
    # armazenamento: `revisoes.py` faz `from ... import SCORM_TEMP_DIR`, o que
    # COPIA o valor para o namespace dele — mexer na origem nao teria efeito.
    tmp_capturas = tempfile.mkdtemp(prefix="teste_capturas_")
    scorm_dir_original = mod_rev.SCORM_TEMP_DIR
    mod_rev.SCORM_TEMP_DIR = tmp_capturas
    try:
        rev = nova_revisao(db, usuario, projeto, StatusRevisao.CONCLUIDO)
        pasta = _os.path.join(tmp_capturas, f"capturas_{rev.id}")
        _os.makedirs(pasta, exist_ok=True)
        with open(_os.path.join(pasta, "tela-001.jpg"), "wb") as fh:
            fh.write(jpeg)

        ref = f"{PREFIXO_CAPTURA_SALVA}tela-001.jpg"
        db.add(Apontamento(
            revisao_id=rev.id, arquivo="Tela 1", tela_estimada="Tela 1",
            captura_ref=ref, trecho_original="", sugestao="",
            justificativa="achado visual de teste",
            categoria=CategoriaApontamento.QUALIDADE_INSTRUCIONAL,
            severidade=SeveridadeApontamento.MEDIA,
            escopo=EscopoApontamento.VISUAL, objetivo=False,
            #  e NOT NULL: e a chave que agrupa as ocorrencias
            # do mesmo achado para a triagem em massa.
            grupo_ocorrencia="grupo-teste",
            status=StatusApontamento.PENDENTE,
        ))
        db.commit()

        r = cliente.get(f"/api/v1/revisoes/{rev.id}/captura", params={"ref": ref})
        checar(r.status_code == 200,
               "o print GUARDADO por nos e servido (SCORM, .zip de web, link)",
               f"{r.status_code}: {r.text[:120]} — sem isto o achado visual de "
               "SCORM chega sem imagem, que foi o caso da revisao #42")
        checar(r.content == jpeg,
               "e sao os bytes exatos do arquivo em disco")
        checar("image/jpeg" in r.headers.get("content-type", ""),
               "com o tipo de imagem correto",
               r.headers.get("content-type", ""))
        checar("private" in r.headers.get("cache-control", ""),
               "e `private` no cache: e a tela do curso do cliente, e um proxy "
               "corporativo nao pode guarda-la e servir para outra pessoa",
               r.headers.get("cache-control", ""))

        # --- Travessia de caminho -----------------------------------------
        # A defesa NAO e sanitizar a string: e exigir que a referencia esteja
        # gravada em `captura_ref` desta revisao. Nenhuma string inventada
        # passa, com prefixo ou sem.
        for malicioso in (
            f"{PREFIXO_CAPTURA_SALVA}../../.env",
            f"{PREFIXO_CAPTURA_SALVA}..%2f..%2f.env",
            f"{PREFIXO_CAPTURA_SALVA}C:\\Windows\\win.ini",
            "../../.env",
            "word/document.xml",
        ):
            r = cliente.get(
                f"/api/v1/revisoes/{rev.id}/captura", params={"ref": malicioso}
            )
            checar(r.status_code == 404,
                   f"referencia nao gravada e recusada: {malicioso[:34]!r}",
                   f"veio {r.status_code} — a trava e o SELECT por "
                   "`captura_ref` desta revisao, nao a limpeza da string")

        # Arquivo apagado pela limpeza: 404 com motivo proprio, e a tela trata
        # como "sem print" em vez de erro. O relatorio continua util.
        _os.remove(_os.path.join(pasta, "tela-001.jpg"))
        r = cliente.get(f"/api/v1/revisoes/{rev.id}/captura", params={"ref": ref})
        checar(r.status_code == 404,
               "print ja removido pela limpeza devolve 404, nao 500",
               f"veio {r.status_code}")
        checar("limpeza" in r.text.lower() or "removid" in r.text.lower(),
               "e o motivo diz que foi removido (nao 'nao encontrado', que "
               "sugere defeito nosso)", r.text[:120])
    finally:
        mod_rev.SCORM_TEMP_DIR = scorm_dir_original
        shutil.rmtree(tmp_capturas, ignore_errors=True)
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 8. `/status` nao pode afirmar duas coisas incompativeis (achado N.3)
# ---------------------------------------------------------------------------
def teste_status_coerente(db, usuario, projeto) -> None:
    """
    A resposta de `/status` tem de concordar consigo mesma.

    O defeito (N.3 da auditoria de 2026-08-04): `etapa`, `rotulo` e `terminal`
    eram derivados do status ANTES de `_encerrar_se_abandonada`, e `status` era
    relido do objeto DEPOIS. No unico ciclo em que o watchdog encerra a revisao,
    a resposta saia com `status: "Falha"`, `terminal: false` e a etapa de um
    passo em andamento — tres campos, duas verdades.

    Por que vale um teste em vez de "e so 3 segundos": o campo que a tela usa
    para decidir se para o polling e o `terminal`, e ele estava dizendo o
    contrario do `status` na mesma resposta. Quem consome a API nao tem como
    escolher em qual dos dois acreditar, e a proxima pessoa a ler `terminal`
    para outra decisao (esconder o botao de cancelar, mostrar a cobertura)
    herdaria o erro sem saber.

    Verificado pela ROTA, com o watchdog disparando de verdade — nao pela
    funcao isolada. O defeito vivia justamente na ORDEM de duas chamadas dentro
    do endpoint, e nenhuma verificacao de peca podia enxerga-lo.
    """
    print("\n8. `/status` concorda consigo mesmo (achado N.3)")

    from fastapi.testclient import TestClient

    from app.api.dependencies import get_current_active_user
    from app.api.routers import revisoes as mod_rev
    from app.db.database import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: usuario
    cliente = TestClient(app)

    # Duble das DUAS leituras de Redis, pelo mesmo motivo da secao 7: o Redis da
    # maquina de quem programa tem chaves de outros scripts da mesma execucao de
    # `medir_cobertura`, e as revisoes deste banco em memoria comecam no id 1 —
    # exatamente os ids que os outros scripts usaram.
    #
    # `segundos_de_silencio` -> None: nenhuma batida, o watchdog cai para a idade
    # da revisao, que e o caso real (worker fora do ar).
    #
    # `obter_detalhe` -> texto FIXO, e nao None: e o que torna a assercao de
    # `etapa_detalhe` uma prova. Com None ela passaria mesmo com o defeito
    # presente, porque nao havia detalhe nenhum para vazar.
    original = mod_rev.segundos_de_silencio
    original_detalhe = mod_rev.obter_detalhe
    mod_rev.segundos_de_silencio = lambda _id: None
    mod_rev.obter_detalhe = lambda _id: "Analisando lote 3 de 12"
    try:
        # --- A revisao abandonada: o ciclo exato em que o defeito aparecia ---
        # Criada ha mais tempo que MINUTOS_ABANDONO e ainda em estado de
        # andamento. Este `GET` e o que encerra a revisao; a resposta que ele
        # devolve e a que estava incoerente.
        presa = nova_revisao(db, usuario, projeto, StatusRevisao.REVISANDO_IA)
        presa.data_criacao = datetime.now(timezone.utc) - timedelta(
            minutes=mod_rev.MINUTOS_ABANDONO + 5
        )
        db.commit()

        s = cliente.get(f"/api/v1/revisoes/{presa.id}/status").json()

        checar(s["status"] == StatusRevisao.FALHA.value,
               "o watchdog encerrou a revisao abandonada nesta chamada",
               f"veio status={s['status']!r} — sem o encerramento, o resto "
               "desta secao nao testa nada")
        checar(s["terminal"] is True,
               "`terminal` acompanha o `status` na MESMA resposta (N.3)",
               f"status={s['status']!r} com terminal={s['terminal']!r}: a tela "
               "le `if (!s.terminal) return` e continuaria o polling de uma "
               "revisao que a propria resposta declara encerrada")
        checar(s["etapa"] == -1,
               "a etapa e a da falha (-1), nao a do passo que estava em curso",
               f"veio etapa={s['etapa']} rotulo={s['etapa_rotulo']!r}")
        checar("alha" in s["etapa_rotulo"],
               "o rotulo da etapa fala de falha, nao de 'Revisando com IA'",
               f"veio {s['etapa_rotulo']!r}")
        checar(s["etapa_detalhe"] is None,
               "revisao encerrada nao mostra detalhe de lote em andamento",
               f"veio {s['etapa_detalhe']!r} — o detalhe do Redis sobreviveu ao "
               "encerramento e a tela mostraria 'Analisando lote 3 de 12' "
               "embaixo de uma falha")
        checar(s["aviso_parada"] is None,
               "nao avisa 'possivelmente travada' sobre uma revisao que ACABOU "
               "de ser encerrada — seria pedir para esperar o que ja terminou")
        minutos_medidos = mod_rev.MINUTOS_ABANDONO + 5
        checar(s["erro"] and str(minutos_medidos) in s["erro"],
               "o motivo traz os minutos de silencio MEDIDOS, nao o limiar",
               f"veio erro={s['erro']!r} — esperava {minutos_medidos} min. "
               "Dizer '45' numa revisao parada ha 50 esconde ha quanto tempo "
               "aquilo esta assim")
        checar(s["erro"] and "iniciar-worker" in s["erro"],
               "sem batida nenhuma, a mensagem manda conferir o worker — e o "
               "caso comum (worker fora do ar, tarefa parada em Pendente)",
               f"veio erro={s['erro']!r}")

        # --- A invariante, e nao um caso ------------------------------------
        # Conferir a revisao abandonada prova que o defeito foi corrigido; esta
        # parte prova que ele nao volta por OUTRO estado. `terminal` e `status`
        # sao duas leituras da mesma coisa, e a unica forma de nunca divergirem
        # e derivarem da mesma fonte no mesmo instante.
        for estado in StatusRevisao:
            rev = nova_revisao(db, usuario, projeto, estado)
            resp = cliente.get(f"/api/v1/revisoes/{rev.id}/status").json()
            esperado = estado not in mod_rev._ESTADOS_EM_ANDAMENTO
            checar(resp["terminal"] is esperado and resp["status"] == estado.value,
                   f"status '{estado.value}' e terminal={esperado} concordam",
                   f"veio status={resp['status']!r} terminal={resp['terminal']!r}")
    finally:
        mod_rev.segundos_de_silencio = original
        mod_rev.obter_detalhe = original_detalhe
        app.dependency_overrides.clear()

    # --- O watchdog mede SILENCIO, nao duracao (2026-08-05) -----------------
    # Este e o caso que a revisao #43 sofreu: 55 min de trabalho legitimo,
    # US$ 1,02 gastos, 111 apontamentos produzidos, e aos 45 min o watchdog a
    # declarou abandonada mandando "envie o arquivo de novo" — o que gastaria
    # o dobro. A verificacao de cima (sem batida -> encerra) NAO pega isso:
    # ela fica verde tanto medindo silencio quanto medindo idade. Sem o par
    # abaixo, trocar de volta para `agora - data_criacao` passa despercebido.
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: usuario
    original = mod_rev.segundos_de_silencio
    try:
        # Revisao VELHA (o dobro do teto) mas com batida de 12 s: trabalhando.
        trabalhando = nova_revisao(db, usuario, projeto,
                                   StatusRevisao.REVISANDO_VISUAL)
        trabalhando.data_criacao = datetime.now(timezone.utc) - timedelta(
            minutes=mod_rev.MINUTOS_ABANDONO * 2
        )
        db.commit()
        mod_rev.segundos_de_silencio = lambda _id: 12.0

        s = cliente.get(f"/api/v1/revisoes/{trabalhando.id}/status").json()
        checar(s["status"] == StatusRevisao.REVISANDO_VISUAL.value,
               "revisao de 90 min COM batida de 12 s nao e encerrada: o "
               "watchdog mede silencio, nao duracao",
               f"veio status={s['status']!r} erro={s['erro']!r} — este e o "
               "defeito da revisao #43: analise visual de 173 telas morta no "
               "meio do proprio trabalho, com o dinheiro ja gasto")
        checar(s["erro"] is None and s["aviso_parada"] is None,
               "e ela nao ganha nem erro nem aviso — esta saudavel, so demora",
               f"veio erro={s['erro']!r} aviso={s['aviso_parada']!r}")

        # Mesma revisao velha, agora com silencio real acima do teto: encerra,
        # e a mensagem e a OUTRA — comecou e parou, nao 'worker fora do ar'.
        parada = nova_revisao(db, usuario, projeto, StatusRevisao.REVISANDO_IA)
        parada.data_criacao = datetime.now(timezone.utc) - timedelta(
            minutes=mod_rev.MINUTOS_ABANDONO * 2
        )
        db.commit()
        mod_rev.segundos_de_silencio = lambda _id: (
            mod_rev.MINUTOS_ABANDONO + 3) * 60.0

        s = cliente.get(f"/api/v1/revisoes/{parada.id}/status").json()
        checar(s["status"] == StatusRevisao.FALHA.value,
               "com batida ANTIGA (acima do teto), encerra normalmente",
               f"veio status={s['status']!r}")
        checar(s["erro"] and "iniciar-worker" not in s["erro"],
               "e a mensagem NAO manda rodar o iniciar-worker: houve batida, "
               "logo o worker rodou e parou depois — mandar procurar processo "
               "que esta no ar e mandar atras de problema que nao existe",
               f"veio erro={s['erro']!r}")
    finally:
        mod_rev.segundos_de_silencio = original
        app.dependency_overrides.clear()

    # A ordem dentro do endpoint E o conserto: derivar antes de encerrar era o
    # defeito. Se alguem mover a derivacao de volta para cima, os casos acima
    # ficam vermelhos — mas esta verificacao diz POR QUE, o que economiza a
    # investigacao.
    fonte = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "api", "routers", "revisoes.py"),
        encoding="utf-8").read()
    corpo = fonte[fonte.index("def status_revisao"):fonte.index("def _cobertura")]
    checar(corpo.index("_encerrar_se_abandonada(db, revisao)")
           < corpo.index("etapa, rotulo, terminal = _ETAPAS.get"),
           "no endpoint, encerrar vem ANTES de derivar do status",
           "invertido, `etapa`/`rotulo`/`terminal` voltam a descrever o estado "
           "anterior ao encerramento — que e o achado N.3")


# ---------------------------------------------------------------------------
# 9. O modulo do sinal de vida, exercitado com duble (achado N.4)
# ---------------------------------------------------------------------------
class _RedisFalso:
    """
    Redis de mentira: um dicionario com a interface que `progresso.py` usa.

    Por que duble e nao o Redis real, mesmo ele existindo na maquina do
    responsavel: um teste que dependesse dele ficaria verde aqui e vermelho na
    CI — e essa e a armadilha que este projeto ja pisou duas vezes
    (`testar_parecer`, e a primeira versao da secao 7 acima). Pior: o Redis
    real e COMPARTILHADO entre os scripts da mesma execucao de
    `medir_cobertura`, entao a batida de um script vazaria para o outro.

    `falhar` liga o outro caminho que importa: o Redis fora do ar. A regra de
    ouro do modulo e "nunca derrubar o processamento", e ela e feita de `except`
    — que so e verificado quando algo levanta de verdade.
    """

    def __init__(self, falhar: bool = False) -> None:
        self.dados: dict[str, str] = {}
        self.falhar = falhar
        self.expiracoes: dict[str, int] = {}

    def _talvez_falhar(self) -> None:
        if self.falhar:
            raise ConnectionError("Redis de mentira fora do ar (de proposito)")

    def set(self, chave, valor, ex=None):
        self._talvez_falhar()
        self.dados[chave] = str(valor)
        if ex is not None:
            self.expiracoes[chave] = ex
        return True

    def get(self, chave):
        self._talvez_falhar()
        return self.dados.get(chave)

    def delete(self, chave):
        self._talvez_falhar()
        return 1 if self.dados.pop(chave, None) is not None else 0

    def exists(self, chave):
        self._talvez_falhar()
        return 1 if chave in self.dados else 0


def teste_progresso_com_duble() -> None:
    """
    `app/core/progresso.py` inteiro, sem Redis (achado N.4).

    Por que existe: a auditoria de 2026-08-04 mediu **52,1%** de cobertura neste
    modulo e registrou N.4 como "aceito, exigiria Redis na CI". Nao exigia — o
    modulo fala com quatro metodos (`set`/`get`/`delete`/`exists`), e um
    dicionario os implementa. O que estava faltando era escrever o duble.

    Importa porque este e o modulo do watchdog do ROB-4: a decisao de dizer
    "possivelmente travada" a quem esta esperando sai de `segundos_de_silencio`,
    e a secao 7 acima testa o watchdog com essa funcao SUBSTITUIDA. Ou seja, a
    unica coisa que ninguem exercitava era exatamente a fonte do numero.

    As tres regras deste modulo, e o que acontece se cada uma cair:

    1. **Nunca derrubar o processamento.** Redis fora do ar tem de degradar em
       silencio — uma revisao paga nao pode morrer porque a barra de progresso
       nao atualizou.
    2. **Ignorancia se declara, nao se inventa.** `segundos_de_silencio`
       devolve `None` quando nao ha como saber. Devolver 0 afirmaria "vivinha" e
       o watchdog nunca avisaria; devolver infinito acusaria sem base.
    3. **Cancelamento falha para False.** Redis oscilando faz o worker concluir
       uma revisao que seria cancelada (custa centavos). Falhar para True
       abortaria trabalho legitimo e ja pago.
    """
    print("\n9. Sinal de vida e cancelamento, com duble de Redis (achado N.4)")

    from app.core import progresso as prog

    guardado = prog._cliente
    try:
        # --- Caminho normal: Redis respondendo ------------------------------
        falso = _RedisFalso()
        prog._cliente = falso

        prog.definir_detalhe(7, "Analisando lote 3 de 12")
        checar(prog.obter_detalhe(7) == "Analisando lote 3 de 12",
               "o detalhe publicado pelo worker e lido pela API")
        checar(prog.obter_detalhe(8) is None,
               "revisao sem detalhe devolve None, nao o detalhe de outra")

        # `definir_detalhe` bate de brinde — e o que faz o sinal de vida
        # existir sem exigir chamada extra do worker (ver secao 7).
        silencio = prog.segundos_de_silencio(7)
        checar(silencio is not None and silencio < 5,
               "publicar detalhe registra o sinal de vida na mesma chamada",
               f"veio {silencio!r}")
        checar(prog.segundos_de_silencio(8) is None,
               "revisao que nunca chegou ao worker devolve None (ignorancia "
               "declarada), nao 0 — 0 seria afirmar que esta viva")

        # Batida antiga: o numero que faz o watchdog avisar.
        falso.dados[prog._chave_batida(9)] = str(time.time() - 600)
        antigo = prog.segundos_de_silencio(9)
        checar(antigo is not None and 595 < antigo < 605,
               "o silencio e medido em segundos desde a ultima batida",
               f"veio {antigo!r}, esperado ~600")

        # Batida ilegivel (chave sobrescrita a mao, versao antiga do formato):
        # None, nunca excecao — a barra de progresso nao pode derrubar o polling.
        falso.dados[prog._chave_batida(10)] = "nao-e-numero"
        checar(prog.segundos_de_silencio(10) is None,
               "batida ilegivel vira None, nao ValueError subindo pela API")

        # Batida no FUTURO (relogio do worker adiantado, ou hora do sistema
        # mexida): silencio negativo seria lido como "avancou depois de agora".
        falso.dados[prog._chave_batida(11)] = str(time.time() + 3600)
        futuro = prog.segundos_de_silencio(11)
        checar(futuro == 0.0,
               "batida no futuro vira silencio zero, nao numero negativo",
               f"veio {futuro!r}")

        prog.limpar_detalhe(7)
        checar(prog.obter_detalhe(7) is None,
               "limpar remove o detalhe — residuo de 'Analisando lote 3 de 12' "
               "numa revisao concluida seria informacao falsa na tela")

        # --- Cancelamento cooperativo ---------------------------------------
        checar(prog.cancelamento_pedido(7) is False,
               "sem pedido, o worker nao para")
        checar(prog.pedir_cancelamento(7) is True,
               "o pedido devolve True quando ficou gravado — a API depende "
               "disso para nao prometer uma interrupcao que nao vira")
        checar(prog.cancelamento_pedido(7) is True,
               "o worker encontra o pedido depositado pela API")
        prog.limpar_cancelamento(7)
        checar(prog.cancelamento_pedido(7) is False,
               "limpar o pedido evita que um cancelamento antigo aborte o "
               "reenvio do mesmo pacote (a chave tem TTL de horas)")

        # Toda chave gravada expira sozinha: sem TTL, detalhe de revisao morta
        # ficaria no Redis para sempre.
        checar(all(v > 0 for v in falso.expiracoes.values()) and falso.expiracoes,
               "toda chave e gravada com expiracao",
               f"veio {falso.expiracoes!r}")

        # --- Redis fora do ar: degradacao silenciosa ------------------------
        # A regra de ouro do modulo. Cada chamada abaixo passaria pelo `except`
        # que existe para nao derrubar o processamento — e nenhuma delas era
        # exercitada em lugar nenhum antes desta secao.
        prog._cliente = _RedisFalso(falhar=True)
        quebrado = []
        for nome, chamada in (
            ("definir_detalhe", lambda: prog.definir_detalhe(7, "x")),
            ("obter_detalhe", lambda: prog.obter_detalhe(7)),
            ("limpar_detalhe", lambda: prog.limpar_detalhe(7)),
            ("segundos_de_silencio", lambda: prog.segundos_de_silencio(7)),
            ("pedir_cancelamento", lambda: prog.pedir_cancelamento(7)),
            ("cancelamento_pedido", lambda: prog.cancelamento_pedido(7)),
            ("limpar_cancelamento", lambda: prog.limpar_cancelamento(7)),
        ):
            try:
                chamada()
            except Exception as e:  # noqa: BLE001 - e exatamente o que nao pode
                quebrado.append(f"{nome}: {type(e).__name__}")
        checar(not quebrado,
               "com o Redis fora do ar, nenhuma das 7 funcoes levanta",
               "\n".join(quebrado) + "\n  a regra de ouro do modulo e nunca "
               "derrubar o processamento: a barra de progresso e enfeite, a "
               "revisao e o produto")

        prog._cliente = _RedisFalso(falhar=True)
        checar(prog.segundos_de_silencio(7) is None,
               "Redis fora do ar vira 'nao sei' (None), nao 'esta parada'",
               "um watchdog que lesse queda de Redis como revisao travada "
               "acusaria TODAS as revisoes em andamento de uma vez")
        prog._cliente = _RedisFalso(falhar=True)
        checar(prog.pedir_cancelamento(7) is False,
               "sem Redis, o pedido de cancelamento admite que nao foi "
               "entregue — a rota registra isso na auditoria em vez de "
               "prometer uma interrupcao que nao vai acontecer")
        prog._cliente = _RedisFalso(falhar=True)
        checar(prog.cancelamento_pedido(7) is False,
               "sem Redis, o worker segue trabalhando (falha para False): o "
               "pior resultado e gastar alguns centavos, contra abortar "
               "trabalho legitimo e ja pago")

        # --- Sem cliente nenhum: o caminho de `_conexao() is None` -----------
        # Acontece quando o `from_url` falha no import (URL invalida no .env).
        # As mesmas 7 funcoes tem de continuar mudas.
        original_conexao = prog._conexao
        prog._conexao = lambda: None
        try:
            prog.definir_detalhe(7, "x")
            prog.limpar_detalhe(7)
            prog.limpar_cancelamento(7)
            checar(prog.obter_detalhe(7) is None
                   and prog.segundos_de_silencio(7) is None
                   and prog.pedir_cancelamento(7) is False
                   and prog.cancelamento_pedido(7) is False,
                   "sem cliente Redis, todas as leituras degradam para o valor "
                   "seguro e nenhuma escrita levanta")
        finally:
            prog._conexao = original_conexao

        # --- A criacao do cliente, que e onde o modulo pode morrer no import --
        # `redis.Redis.from_url` NAO conecta: a conexao e preguicosa, aberta no
        # primeiro comando. Entao este trecho roda sem Redis nenhum e cobre o
        # unico caminho do modulo que ainda ficava de fora — o que decide se ha
        # ou nao com quem falar.
        prog._cliente = None
        criado = prog._conexao()
        checar(criado is not None,
               "sem cliente ainda, `_conexao` cria um (o `from_url` do redis-py "
               "e preguicoso: nao conecta aqui, so no primeiro comando)")
        checar(prog._conexao() is criado,
               "o cliente e REAPROVEITADO entre chamadas — uma conexao nova por "
               "leitura de progresso, a cada 3 s de polling, seria caro e "
               "esgotaria descritor de arquivo")

        # E o outro lado: URL invalida no `.env`. Tem de virar `None` e degradar,
        # nao explodir no import de `app.api.routers.revisoes`.
        import redis as mod_redis

        prog._cliente = None
        de_url = mod_redis.Redis.from_url
        mod_redis.Redis.from_url = staticmethod(
            lambda *_a, **_k: (_ for _ in ()).throw(ValueError("URL invalida"))
        )
        try:
            checar(prog._conexao() is None,
                   "URL de Redis invalida vira `None`, nao excecao subindo pelo "
                   "import — o modulo e importado por `revisoes.py`, e um erro "
                   "aqui derrubaria a API inteira por causa da barra de progresso")
        finally:
            mod_redis.Redis.from_url = de_url
            prog._cliente = None

        # As chaves de revisoes diferentes nao se misturam — obvio, e e por isso
        # que vale travar: o id entra por formatacao de string, e um `%s` no
        # lugar errado faria duas revisoes compartilharem progresso.
        checar(prog._chave(1) != prog._chave(2)
               and prog._chave_batida(1) != prog._chave(1)
               and prog._chave_cancelamento(1) != prog._chave_batida(1),
               "detalhe, batida e cancelamento tem chaves distintas por revisao",
               f"{prog._chave(1)} / {prog._chave_batida(1)} / "
               f"{prog._chave_cancelamento(1)}")
    finally:
        prog._cliente = guardado


# ---------------------------------------------------------------------------
# 11. Estados terminais nao regridem, e o banco decide o cancelamento (M17)
# ---------------------------------------------------------------------------
def teste_transicao_terminal(db, usuario, projeto) -> None:
    """
    M17 (2026-08-15). Dois defeitos conferidos no codigo antes da correcao:

    1. `_atualizar_status` (e mais quatro escritores) atribuia e commitava sem
       olhar o estado atual — o worker que terminava DEPOIS de um cancelamento
       sobrescrevia a `Falha` com `Concluido`, e a `Falha` do watchdog caia do
       mesmo jeito, por uma conclusao atrasada.
    2. O pedido de cancelamento vive so no Redis (TTL de 6 h). Um restart do
       Redis apaga o pedido, e o worker seguia ate o fim — pagando lotes de
       uma revisao que o usuario ja mandou parar.

    A correcao tem duas metades, e as duas sao testadas aqui: a escrita
    condicional num ponto unico (`services/transicao.py`), e o checkpoint do
    worker relendo o BANCO quando o Redis nao tem o pedido — o Redis acelera,
    o banco decide.
    """
    print("\n11. Estados terminais nao regridem (M17)")

    import logging as mod_logging

    from sqlalchemy.orm import sessionmaker as mod_sessionmaker

    import app.worker.tasks as tasks
    from app.api.routers import revisoes as mod_rev
    from app.core import progresso as prog
    from app.core.erros import RevisaoCancelada
    from app.services import transicao as svc_transicao

    # --- O ponto unico, caso a caso --------------------------------------
    # Cancelada (Falha) e o worker conclui depois: permanece Falha, e o
    # conflito vira LOG — nao excecao, que derrubaria o `finally` de limpeza
    # de quem chegou atrasado.
    registros: list[str] = []

    class _Coletor(mod_logging.Handler):
        def emit(self, record):
            registros.append(record.getMessage())

    coletor = _Coletor()
    log_transicao = mod_logging.getLogger("app.services.transicao")
    nivel_anterior = log_transicao.level
    log_transicao.addHandler(coletor)
    log_transicao.setLevel(mod_logging.INFO)
    try:
        cancelada = nova_revisao(db, usuario, projeto, StatusRevisao.FALHA)
        ok = svc_transicao.transicionar(db, cancelada, StatusRevisao.CONCLUIDO)
        checar(ok is False,
               "concluir uma revisao ja em Falha e RECUSADO (o defeito "
               "original: o worker ressuscitava a revisao cancelada)")
        db.expire_all()
        checar(db.get(RevisaoSCORM, cancelada.id).status is StatusRevisao.FALHA,
               "e o banco continua dizendo Falha")
        checar(cancelada.status is StatusRevisao.FALHA,
               "o objeto em memoria foi sincronizado com a verdade (a sessao "
               "do app nao expira no commit — sem isso, o leitor seguinte "
               "veria o valor velho)")
        checar(any("RECUSADA" in m for m in registros),
               "o conflito vira LOG — quem perdeu a corrida fica sabendo",
               f"registros={registros!r}")

        # Reafirmar o MESMO terminal e permitido: e como o desfecho do
        # cancelamento grava o motivo sobre a Falha que o endpoint escreveu.
        ok = svc_transicao.transicionar(
            db, cancelada, StatusRevisao.FALHA,
            valores={"erro": "Revisao cancelada a pedido do usuario."})
        db.expire_all()
        depois = db.get(RevisaoSCORM, cancelada.id)
        checar(ok is True
               and depois.erro == "Revisao cancelada a pedido do usuario.",
               "reafirmar a mesma Falha e permitido e grava o motivo "
               "(idempotente por desenho)", f"erro={depois.erro!r}")
    finally:
        log_transicao.removeHandler(coletor)
        log_transicao.setLevel(nivel_anterior)

    # Terminal DIFERENTE tambem nao regride — e a transicao recusada nao
    # grava NEM os valores extras: o motivo descreveria um desfecho que
    # nao aconteceu.
    concluida = nova_revisao(db, usuario, projeto, StatusRevisao.CONCLUIDO)
    ok = svc_transicao.transicionar(
        db, concluida, StatusRevisao.FALHA,
        valores={"erro": "isto nao pode ser gravado"})
    db.expire_all()
    depois = db.get(RevisaoSCORM, concluida.id)
    checar(ok is False and depois.status is StatusRevisao.CONCLUIDO,
           "um terminal nao vira OUTRO terminal (Concluido nao cai para "
           "Falha por watchdog atrasado)")
    checar(depois.erro is None,
           "transicao recusada nao grava nem o motivo",
           f"erro={depois.erro!r}")

    # O caminho feliz continua andando — o M17 nao pode travar o pipeline.
    andando = nova_revisao(db, usuario, projeto, StatusRevisao.EXTRAINDO)
    checar(svc_transicao.transicionar(
               db, andando, StatusRevisao.REVISANDO_IA) is True
           and andando.status is StatusRevisao.REVISANDO_IA,
           "transicao normal (nao-terminal -> nao-terminal) segue passando")

    # `apenas_de`: a arma do watchdog e do cancelamento, que so encerram o
    # que ainda anda.
    pronta = nova_revisao(db, usuario, projeto, StatusRevisao.CONCLUIDO)
    checar(svc_transicao.transicionar(
               db, pronta, StatusRevisao.FALHA,
               apenas_de=mod_rev._ESTADOS_EM_ANDAMENTO) is False,
           "`apenas_de` recusa origem fora da lista")

    # E o worker passa pelo ponto unico: `_atualizar_status` era o escritor
    # do defeito original.
    cancelada2 = nova_revisao(db, usuario, projeto, StatusRevisao.FALHA)
    tasks._atualizar_status(db, cancelada2, StatusRevisao.CONCLUIDO)
    db.expire_all()
    checar(db.get(RevisaoSCORM, cancelada2.id).status is StatusRevisao.FALHA,
           "`_atualizar_status` (worker) respeita o terminal")

    # --- O watchdog contra o worker que conclui na janela -----------------
    # A corrida real: o watchdog LE 'Revisando IA', o worker COMMITA
    # 'Concluido', o watchdog ESCREVE 'Falha' — regressao. Reproduzida com o
    # objeto DESATUALIZADO de proposito: o UPDATE por baixo do objeto deixa o
    # atributo em memoria para tras, que e exatamente o que a corrida faz.
    presa = nova_revisao(db, usuario, projeto, StatusRevisao.REVISANDO_IA)
    _ = presa.status  # carrega o atributo (vai ficar velho de proposito)
    db.query(RevisaoSCORM).filter(RevisaoSCORM.id == presa.id).update(
        {"status": StatusRevisao.CONCLUIDO}, synchronize_session=False)
    original_silencio = mod_rev.segundos_de_silencio
    mod_rev.segundos_de_silencio = (
        lambda _id: mod_rev.MINUTOS_ABANDONO * 60 * 10.0)
    try:
        encerrou = mod_rev._encerrar_se_abandonada(db, presa)
    finally:
        mod_rev.segundos_de_silencio = original_silencio
    db.expire_all()
    final = db.get(RevisaoSCORM, presa.id)
    checar(encerrou is False,
           "watchdog que perdeu a corrida NAO diz que encerrou")
    checar(final.status is StatusRevisao.CONCLUIDO,
           "a conclusao que chegou primeiro FICA — o watchdog nao a regride",
           f"status={final.status.value}")
    checar(final.erro is None,
           "e nenhum motivo de abandono foi gravado sobre a revisao concluida")

    # --- O checkpoint do worker: o Redis acelera, o banco decide ----------
    guardado_cliente = prog._cliente
    guardada_sessao = tasks.SessionLocal
    try:
        # Redis VIVO e SEM o pedido — e o estado depois de um restart.
        prog._cliente = _RedisFalso()
        tasks.SessionLocal = mod_sessionmaker(bind=db.get_bind())

        ja_falha = nova_revisao(db, usuario, projeto, StatusRevisao.FALHA)
        try:
            tasks._abortar_se_cancelada(ja_falha.id, "antes do lote 3")
            checar(False, "checkpoint aborta quando o banco diz Falha")
        except RevisaoCancelada:
            checar(True, "cancelamento sobrevive ao restart do Redis: o "
                         "pedido morre la, a Falha esta no banco")

        viva = nova_revisao(db, usuario, projeto, StatusRevisao.REVISANDO_IA)
        try:
            tasks._abortar_se_cancelada(viva.id, "antes do lote 3")
            checar(True, "revisao em andamento NAO e abortada pelo banco")
        except RevisaoCancelada:
            checar(False, "revisao em andamento NAO e abortada pelo banco",
                   "o checkpoint abortou uma revisao viva — todo lote de "
                   "toda revisao morreria no primeiro checkpoint")

        # O Redis continua ACELERANDO: pedido presente aborta na hora,
        # sem depender da leitura do banco.
        prog._cliente.dados[prog._chave_cancelamento(viva.id)] = "1"
        try:
            tasks._abortar_se_cancelada(viva.id, "antes do lote 4")
            checar(False, "pedido no Redis segue abortando (o caminho rapido)")
        except RevisaoCancelada:
            checar(True, "pedido no Redis segue abortando (o caminho rapido)")

        # Banco indisponivel NAO vira cancelamento: falha para False, como o
        # proprio Redis — abortar trabalho pago exige certeza.
        prog._cliente = _RedisFalso()
        tasks.SessionLocal = lambda: (_ for _ in ()).throw(
            RuntimeError("banco fora do ar (de proposito)"))
        try:
            tasks._abortar_se_cancelada(ja_falha.id, "antes do lote 5")
            checar(True, "banco indisponivel nao aborta (falha para False)")
        except Exception as e:  # noqa: BLE001 - e exatamente o que nao pode
            checar(False, "banco indisponivel nao aborta (falha para False)",
                   f"{type(e).__name__}: {e}")
    finally:
        prog._cliente = guardado_cliente
        tasks.SessionLocal = guardada_sessao

    # --- O desfecho do cancelamento nao apaga o motivo do watchdog --------
    do_watchdog = nova_revisao(db, usuario, projeto, StatusRevisao.FALHA)
    db.query(RevisaoSCORM).filter(RevisaoSCORM.id == do_watchdog.id).update(
        {"erro": "A revisao passou 45 minutos sem nenhum avanco e foi "
                 "encerrada."},
        synchronize_session=False)
    db.commit()
    tasks._registrar_cancelamento(db, do_watchdog.id)
    db.expire_all()
    depois = db.get(RevisaoSCORM, do_watchdog.id)
    checar("45 minutos" in (depois.erro or ""),
           "o motivo do watchdog NAO e trocado por 'cancelada a pedido' — "
           "nao foi o que houve", f"erro={depois.erro!r}")

    sem_motivo = nova_revisao(db, usuario, projeto, StatusRevisao.FALHA)
    tasks._registrar_cancelamento(db, sem_motivo.id)
    db.expire_all()
    checar(db.get(RevisaoSCORM, sem_motivo.id).erro
           == "Revisao cancelada a pedido do usuario.",
           "sem motivo anterior, o desfecho grava o do cancelamento")

    intacta = nova_revisao(db, usuario, projeto, StatusRevisao.CONCLUIDO)
    tasks._registrar_cancelamento(db, intacta.id)
    db.expire_all()
    depois = db.get(RevisaoSCORM, intacta.id)
    checar(depois.status is StatusRevisao.CONCLUIDO and depois.erro is None,
           "desfecho de cancelamento sobre revisao CONCLUIDA nao toca nada "
           "(redelivery atrasado)")

    # --- O endpoint de cancelar tambem perde a corrida com elegancia ------
    from fastapi.testclient import TestClient

    from app.api.dependencies import get_current_active_user
    from app.db.database import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: usuario
    cliente_http = TestClient(app)
    guardado_cliente = prog._cliente
    prog._cliente = _RedisFalso()
    try:
        corrida = nova_revisao(db, usuario, projeto, StatusRevisao.REVISANDO_IA)
        _ = corrida.status  # atributo carregado (vai ficar velho)
        db.query(RevisaoSCORM).filter(RevisaoSCORM.id == corrida.id).update(
            {"status": StatusRevisao.CONCLUIDO}, synchronize_session=False)
        # SEM commit e SEM expirar: a pre-checagem do endpoint le o objeto
        # velho do identity map e passa — como na corrida real. Quem decide
        # e o UPDATE condicional.
        r = cliente_http.post(f"/api/v1/revisoes/{corrida.id}/cancelar")
        checar(r.status_code == 409,
               "cancelamento que perdeu a corrida responde 409, nao um "
               "'cancelada' falso", f"{r.status_code}: {r.text}")
        db.expire_all()
        final = db.get(RevisaoSCORM, corrida.id)
        checar(final.status is StatusRevisao.CONCLUIDO,
               "e a conclusao NAO foi regredida para Falha")
        checar(prog._chave_cancelamento(corrida.id)
               not in prog._cliente.dados,
               "o pedido orfao depositado no Redis foi removido — senao "
               "abortaria um reprocessamento futuro desta revisao")
    finally:
        prog._cliente = guardado_cliente
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 12. O reconciliador da publicacao (M15)
# ---------------------------------------------------------------------------
def teste_reconciliador(db, usuario, projeto) -> None:
    """
    M15 (2026-08-15). O residuo que ele fecha: a ordem nos pontos que
    enfileiram e commit -> `.delay()`; o processo web morrendo ENTRE os dois
    deixa a revisao `Pendente` sem tarefa nenhuma. O watchdog a encerrava aos
    45 min mandando "envie o arquivo de novo" — e o arquivo esta integro, a
    unica coisa perdida foi a MENSAGEM da fila.

    O criterio de aceite do plano, palavra a palavra: matar o processo entre
    commit e publicacao (simulado: revisao Pendente velha, fila vazia) -> a
    revisao termina reconciliada; rodar o reconciliador duas vezes seguidas
    nao duplica tarefa.

    Tudo pela ROTA do /status — e o caminho do watchdog existente, e testar a
    funcao isolada nao provaria que o ramo `Pendente` esta LIGADO nela.
    """
    print("\n12. Reconciliador da publicacao (M15)")

    from fastapi.testclient import TestClient

    from app.api.dependencies import get_current_active_user
    from app.api.routers import revisoes as mod_rev
    from app.db.database import get_db
    from app.db.models import AcaoAuditoria, LogAuditoria
    from app.main import app
    from app.services import reconciliador as svc_rec

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: usuario
    cliente_http = TestClient(app)

    enfileiradas: list[int] = []
    original_silencio = mod_rev.segundos_de_silencio
    original_enfileirar = svc_rec._enfileirar_padrao
    try:
        # Sem batida (worker nunca tocou nela): o silencio cai para a idade.
        mod_rev.segundos_de_silencio = lambda _id: None
        svc_rec._enfileirar_padrao = enfileiradas.append

        orfa = nova_revisao(db, usuario, projeto, StatusRevisao.PENDENTE)
        orfa.data_criacao = datetime.now(timezone.utc) - timedelta(
            minutes=mod_rev.MINUTOS_ABANDONO + 5
        )
        db.commit()
        orfa_id = orfa.id

        # --- 12a. Primeira passada: re-enfileira, NAO encerra --------------
        s = cliente_http.get(f"/api/v1/revisoes/{orfa_id}/status").json()
        checar(s["status"] == StatusRevisao.PENDENTE.value,
               "Pendente orfa e RE-ENFILEIRADA, nao encerrada — o arquivo "
               "esta integro e so a mensagem da fila se perdeu",
               f"veio status={s['status']!r} erro={s.get('erro')!r}")
        checar(enfileiradas == [orfa_id],
               "a tarefa foi publicada de novo, uma vez",
               f"enfileiradas={enfileiradas!r}")
        marcador = svc_rec._marcador(db, orfa_id)
        checar(marcador is not None
               and marcador.acao is AcaoAuditoria.REVISAO_REPROCESSAR,
               "o re-enfileiramento fica na AUDITORIA (primeiro uso real do "
               "REVISAO_REPROCESSAR, no enum desde julho sem chamador)")
        checar(marcador is not None and marcador.usuario_id is None
               and "reconciliador" in (marcador.usuario_email or ""),
               "assinado pelo sistema, nao por uma pessoa",
               f"{marcador.usuario_email!r}" if marcador else "sem marcador")

        # --- 12b. Segunda passada IMEDIATA: nao duplica (criterio) ---------
        s = cliente_http.get(f"/api/v1/revisoes/{orfa_id}/status").json()
        checar(s["status"] == StatusRevisao.PENDENTE.value
               and enfileiradas == [orfa_id],
               "rodar o reconciliador de novo NAO duplica a tarefa — o "
               "marcador durou ao segundo polling")

        # --- 12c. A reivindicacao e atomica pelo rowcount ------------------
        outra = nova_revisao(db, usuario, projeto, StatusRevisao.PENDENTE)
        checar(svc_rec._reivindicar(db, outra.id, "teste") is True
               and svc_rec._reivindicar(db, outra.id, "teste") is False,
               "quem insere 1 linha reivindica; quem insere 0 chegou depois "
               "(INSERT..SELECT..WHERE NOT EXISTS, a familia do M14/M17)")

        # --- 12d. Retentativa tambem nao consumida: encerra com a causa ----
        db.query(LogAuditoria).filter(LogAuditoria.id == marcador.id).update(
            {"data_evento": datetime.now(timezone.utc) - timedelta(
                minutes=svc_rec.MINUTOS_RETENTATIVA + 5)},
            synchronize_session=False)
        db.commit()
        s = cliente_http.get(f"/api/v1/revisoes/{orfa_id}/status").json()
        checar(s["status"] == StatusRevisao.FALHA.value,
               "re-enfileirada ha mais de uma janela e ainda Pendente: "
               "agora sim encerra", f"veio status={s['status']!r}")
        checar(s["erro"] and "re-enfileirada" in s["erro"]
               and "iniciar-worker" in s["erro"],
               "e a causa DIZ que a retentativa ja aconteceu — 'envie de "
               "novo' sem isso faria o usuario pagar upload por problema "
               "de fila", f"erro={s.get('erro')!r}")
        checar(enfileiradas == [orfa_id],
               "e nada foi enfileirado pela terceira vez")

        # --- 12e. Fila indisponivel no re-enfileiramento: Falha explicada --
        def enfileirar_quebrado(_id):
            raise ConnectionError("broker fora do ar (de proposito)")

        svc_rec._enfileirar_padrao = enfileirar_quebrado
        sem_fila = nova_revisao(db, usuario, projeto, StatusRevisao.PENDENTE)
        sem_fila.data_criacao = datetime.now(timezone.utc) - timedelta(
            minutes=mod_rev.MINUTOS_ABANDONO + 5
        )
        db.commit()
        s = cliente_http.get(f"/api/v1/revisoes/{sem_fila.id}/status").json()
        checar(s["status"] == StatusRevisao.FALHA.value
               and s["erro"] and "indisponivel" in s["erro"],
               "fila fora do ar no re-enfileiramento vira Falha com a causa, "
               "nao Pendente eterna", f"{s['status']!r}: {s.get('erro')!r}")

        # --- 12f. Nao-Pendente NAO passa pelo reconciliador ----------------
        # Um `Revisando IA` travado ja pagou lotes; re-executar do zero
        # pagaria de novo. Para ele o encerramento do watchdog continua.
        pagando = nova_revisao(db, usuario, projeto, StatusRevisao.REVISANDO_IA)
        pagando.data_criacao = datetime.now(timezone.utc) - timedelta(
            minutes=mod_rev.MINUTOS_ABANDONO + 5
        )
        db.commit()
        svc_rec._enfileirar_padrao = enfileiradas.append
        s = cliente_http.get(f"/api/v1/revisoes/{pagando.id}/status").json()
        checar(s["status"] == StatusRevisao.FALHA.value
               and pagando.id not in enfileiradas,
               "Revisando IA abandonada e ENCERRADA (como sempre), nunca "
               "re-enfileirada — reprocessar do zero pagaria os lotes de novo")
    finally:
        mod_rev.segundos_de_silencio = original_silencio
        svc_rec._enfileirar_padrao = original_enfileirar
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 13. Tempo maximo de tarefa: config coerente e soft que nao vira silencio (M16)
# ---------------------------------------------------------------------------
def teste_limites_de_tempo(db, usuario, projeto) -> None:
    """
    M16 (2026-08-15). Medido antes da correcao: `broker_transport_options`
    nao era definido — valia o padrao do transporte Redis, 3.600 s de
    visibility_timeout — e nao havia time limit nenhum. Com `acks_late=True`,
    tarefa que passe de 1 h e REENTREGUE pelo broker enquanto a primeira
    ainda roda (a #43, legitima, levou ~55 min: a um fio), e as duas
    execucoes pagam IA de verdade.

    O defeito que quase nasceu junto, achado no diagnostico: o
    SoftTimeLimitExceeded do Celery dispara DENTRO do que estiver rodando —
    e o except largo de cada lote (que existe para um lote perdido nao
    descartar os outros) o engoliria como "lote perdido", e a revisao
    continuaria ate o limite HARD matar o processo sem causa gravada. O
    aviso de tempo virava exatamente o silencio que ele existe para evitar.
    """
    print("\n13. Limites de tempo do Celery (M16)")

    from celery.exceptions import SoftTimeLimitExceeded

    import app.worker.tasks as tasks
    from app.core import celery_app as mod_celery

    conf = mod_celery.celery_app.conf

    # --- A config existe e e coerente -----------------------------------
    visibility = (conf.broker_transport_options or {}).get("visibility_timeout")
    checar(visibility is not None,
           "visibility_timeout e definido (o padrao do transporte, 3600 s, "
           "reentrega a tarefa legitima mais longa em plena execucao)")
    checar(bool(conf.task_soft_time_limit) and bool(conf.task_time_limit),
           "soft e hard time limits definidos")
    checar(conf.task_soft_time_limit < conf.task_time_limit < (visibility or 0),
           "a ordem e invariante: soft < hard < visibility",
           f"soft={conf.task_soft_time_limit} hard={conf.task_time_limit} "
           f"visibility={visibility}")
    checar(conf.task_soft_time_limit > 60 * 60,
           "o soft fica ACIMA da revisao legitima mais longa medida "
           "(~55 min): limite que mata trabalho saudavel e o defeito da "
           "revisao #43, nao protecao")
    checar((visibility or 0) > 3600,
           "o visibility subiu do padrao de 1 h que causava a reentrega")
    # 2026-08-28: a premissa do M16 mudou. Com a revisao DUPLA, a fase de
    # texto multiplica pelo numero de passadas — a #43 (55,7 min) passa a
    # ~110 min.
    #
    # A assercao reproduz o CRITERIO do M16, e nao apenas o piso: "acima da
    # tarefa legitima mais longa COM FOLGA". Ficar so acima nao serve — o soft
    # de 2 h (7.200 s) fica acima dos ~6.700 s da #43 dupla e deixa 8 minutos
    # de margem, que e a situacao que este numero existe para evitar. A
    # primeira versao desta verificacao exigia apenas `> passadas * 56 min` e
    # ficou VERDE com o soft de volta em 2 h; a folga e o que faltava.
    #
    # Amarrada ao numero de passadas de proposito: subir
    # `_PASSADAS_TEXTO_PADRAO` sem revisitar os limites fica VERMELHO aqui, em
    # vez de ser descoberto por uma revisao morta no limite.
    MAIS_LONGA_S = 56 * 60      # #43, arredondada para cima
    FOLGA = 1.5
    minimo = int(tasks._PASSADAS_TEXTO_PADRAO * MAIS_LONGA_S * FOLGA)
    checar(conf.task_soft_time_limit > minimo,
           "e ACIMA da mais longa medida multiplicada pelas passadas da "
           "revisao dupla, COM FOLGA (o soft de 2 h deixaria a #43 dupla a 8 "
           "min do limite)",
           f"soft={conf.task_soft_time_limit} minimo={minimo} "
           f"passadas={tasks._PASSADAS_TEXTO_PADRAO}")

    # --- O soft NAO vira 'lote perdido' ----------------------------------
    # `_executar_lotes` real, provedor que estoura o tempo no lote: o sinal
    # tem de SUBIR, nao virar parcial. Duble de sessao e de Redis pelos
    # mesmos motivos da §12.
    from sqlalchemy.orm import sessionmaker as mod_sessionmaker

    from app.core import progresso as prog

    class ProvedorQueEstoura:
        """Estoura o tempo num lote escolhido — os outros passam vazios."""

        nome = "dubla"
        modelo = "dubla-1"
        ERROS_TRANSIENTES: tuple = ()

        def __init__(self, estoura_em: int) -> None:
            self.estoura_em = estoura_em

        def revisar_lote(self, system_prompt, lote, numero_lote):
            if numero_lote == self.estoura_em:
                raise SoftTimeLimitExceeded()
            return []

        def fechar(self):
            pass

    rev_13 = nova_revisao(db, usuario, projeto)
    guardada_sessao = tasks.SessionLocal
    guardado_cliente = prog._cliente
    tasks.SessionLocal = mod_sessionmaker(bind=db.get_bind())
    prog._cliente = _RedisFalso()
    try:
        lotes_falsos = [[{"id": 1, "arquivo": "a.html", "texto": "x"}],
                        [{"id": 2, "arquivo": "a.html", "texto": "y"}]]
        # Nos DOIS caminhos, porque sao dois `except` diferentes: o lote 1
        # roda sozinho antes do pool (cache do prompt) e os demais dentro
        # dele — a licao da §4d, onde so o primeiro tinha cobertura.
        for estoura_em, onde in ((1, "no lote 1, antes do pool"),
                                 (2, "no pool dos lotes 2+")):
            try:
                tasks._executar_lotes(
                    ProvedorQueEstoura(estoura_em), "PROMPT", lotes_falsos,
                    rev_13.id,
                )
                checar(False, f"SoftTimeLimitExceeded {onde} SOBE em vez "
                              "de virar 'lote perdido'")
            except SoftTimeLimitExceeded:
                checar(True, f"SoftTimeLimitExceeded {onde} SOBE em vez "
                             "de virar 'lote perdido'")

        # --- E no nivel da TAREFA, vira Falha com a causa ----------------
        # A tarefa inteira, em processo, com a extracao estourando o tempo:
        # o handler grava a causa que a tela mostra. Sem ele, o generico
        # de "erro inesperado" mandaria procurar o traceback no log — e o
        # hard limit nem traceback deixa.
        pendente = nova_revisao(db, usuario, projeto, StatusRevisao.PENDENTE)
        original_extrair = tasks._validar_e_extrair_pacote

        def extrair_que_estoura(*_a, **_k):
            raise SoftTimeLimitExceeded()

        tasks._validar_e_extrair_pacote = extrair_que_estoura
        try:
            resultado = tasks.processar_scorm_task.apply(args=[pendente.id])
            checar(resultado.failed(),
                   "a tarefa termina como FAILURE no Celery (o hard limit "
                   "que viria depois nao a encontraria fingindo sucesso)")
        finally:
            tasks._validar_e_extrair_pacote = original_extrair
        db.expire_all()
        depois = db.get(RevisaoSCORM, pendente.id)
        checar(depois.status is StatusRevisao.FALHA,
               "e a revisao termina Falha, nao presa em Extraindo",
               f"status={depois.status.value}")
        checar(bool(depois.erro) and "tempo maximo" in depois.erro,
               "com a CAUSA gravada — 'excedeu o tempo maximo', nao o "
               "generico de erro inesperado", f"erro={depois.erro!r}")
    finally:
        tasks.SessionLocal = guardada_sessao
        prog._cliente = guardado_cliente


# ---------------------------------------------------------------------------
# 15. Revisao DUPLA (2026-08-28)
# ---------------------------------------------------------------------------
def teste_limites_do_compactado() -> None:
    """
    Os quatro limites de pacote que o total descompactado nao cobre (P1.3).

    O sistema ja tinha anti-slip e teto de bytes REAIS durante a extracao —
    as duas defesas certas, e nenhuma das duas dispara nos tres pacotes
    hostis abaixo, que nao estouram byte nenhum: milhoes de membros
    minusculos, caminho fundo demais para o sistema de arquivos, e taxa de
    compressao de bomba.

    METADE DAS VERIFICACOES CONFERE O QUE **NAO** PODE SER RECUSADO, e a
    proporcao e deliberada: este e um filtro de ENTRADA, e um limite apertado
    demais nao levanta erro visivel nem aparece na tela — ele recusa o curso
    legitimo do cliente com uma frase sobre bomba de descompactacao. O PPTX
    real do arnes tem que continuar passando por todos os quatro.
    """
    print("\n--- 14. P1.3: os limites do arquivo compactado -----------------")

    import tempfile
    import zipfile as _zip

    import app.worker.tasks as tasks

    pasta = tempfile.mkdtemp(prefix="p13_")
    destino = os.path.join(pasta, "saida")

    def _extrair(caminho):
        """Roda a validacao de verdade e devolve (ok, mensagem)."""
        alvo = os.path.join(pasta, f"destino_{os.path.basename(caminho)}")
        try:
            tasks._validar_e_extrair_pacote(caminho, alvo)
            return True, ""
        except tasks.ErroProcessamento as e:
            return False, str(e)

    def _pacote(nome, membros):
        caminho = os.path.join(pasta, nome)
        with _zip.ZipFile(caminho, "w", _zip.ZIP_DEFLATED) as zf:
            zf.writestr("imsmanifest.xml", "<manifest/>")
            for interno, conteudo in membros:
                zf.writestr(interno, conteudo)
        return caminho

    try:
        # --- O que TEM de passar --------------------------------------
        ok, msg = _extrair(_pacote("normal.zip", [
            ("tela1.html", "<html><body><p>Bem-vindo</p></body></html>"),
            ("assets/css/estilo.css", "body{color:#000}" * 200),
            ("assets/js/curso.js", "var a=1;" * 500),
        ]))
        checar(ok, "um pacote normal continua passando pelos quatro limites",
               msg)

        # XML repetitivo comprime MUITO. E o miolo de todo PPTX e DOCX, e
        # seria o primeiro falso positivo de um limite de razao apertado.
        conteudo_repetitivo = "<a:t>texto igual</a:t>" * 20000
        ok, msg = _extrair(_pacote("xml_repetitivo.zip", [
            ("ppt/slides/slide1.xml", conteudo_repetitivo),
        ]))
        checar(ok,
               "XML repetitivo (o miolo de PPTX/DOCX, que comprime dezenas de "
               "vezes) NAO e confundido com bomba", msg)

        # Caminho no limite: 24 niveis exatos passam.
        no_limite = "/".join(["n"] * tasks.MAX_PROFUNDIDADE_CAMINHO) + ".html"
        ok, msg = _extrair(_pacote("no_limite.zip", [(no_limite, "<p>ok</p>")]))
        checar(ok, "caminho com exatamente o numero maximo de niveis passa — "
                   "o limite recusa ACIMA, nao no valor", msg)

        # --- O que TEM de ser recusado ---------------------------------
        fundo = "/".join(["n"] * (tasks.MAX_PROFUNDIDADE_CAMINHO + 3)) + ".html"
        ok, msg = _extrair(_pacote("fundo.zip", [(fundo, "<p>x</p>")]))
        checar(not ok, "caminho fundo demais e RECUSADO", msg)
        checar("niveis de pasta" in msg,
               "e a mensagem diz que o problema e a profundidade, nao 'erro "
               "inesperado'", msg)

        muitos = [(f"a/f{i}.html", "x") for i in range(tasks.MAX_MEMBROS + 5)]
        ok, msg = _extrair(_pacote("muitos.zip", muitos))
        checar(not ok,
               "pacote com membros demais e RECUSADO — o teto de BYTES nunca "
               "dispararia aqui, porque cada arquivo tem 1 byte", msg)
        checar("arquivos" in msg and str(tasks.MAX_MEMBROS) in msg,
               "e a mensagem traz o limite, para quem enviou saber o que "
               "mudar", msg)

        # Bomba: muito zero comprime perto de 1000:1.
        bomba = "0" * (40 * 1024 * 1024)
        ok, msg = _extrair(_pacote("bomba.zip", [("carga.bin", bomba)]))
        checar(not ok,
               "taxa de compressao de bomba e RECUSADA antes de a extracao "
               "escrever o arquivo inteiro em disco", msg)
        checar("compressao" in msg, "e a mensagem nomeia a taxa", msg)

        # --- A ordem importa: recusa ANTES de escrever ------------------
        # Se a validacao rodasse depois da extracao, o material ja teria
        # saido do container — e recusar depois de gravar nao e recusar.
        alvo_bomba = os.path.join(pasta, "destino_bomba.zip")
        escritos = []
        if os.path.isdir(alvo_bomba):
            for raiz, _dirs, arquivos in os.walk(alvo_bomba):
                escritos.extend(os.path.join(raiz, a) for a in arquivos)
        checar(not any(a.endswith("carga.bin") for a in escritos),
               "e o membro recusado NAO chegou a ser escrito em disco — "
               "recusar depois de gravar nao e recusar",
               str(escritos)[:200])

        # --- As constantes sao configuraveis, e a razao tem piso --------
        checar(tasks.MIN_BYTES_PARA_RAZAO > 0,
               "a razao so e avaliada acima de um piso de bytes: com poucos "
               "bytes de entrada qualquer razao e ruido, e recusar por ela "
               "barraria pacote legitimo")
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def teste_revisao_dupla(db, usuario, projeto) -> None:
    """
    A revisao de texto passa a olhar o material DUAS vezes e unir o resultado.

    Decisao do responsavel em 2026-08-28, depois do gabarito do Santander
    (#55). Nao e opcao de quem envia: e o padrao do sistema.

    O que esta secao existe para impedir, em ordem de dano:

    1. **A segunda passada nao acontecer.** Uma constante trocada, um `for`
       que roda uma vez, e o sistema volta a passada unica cobrando o mesmo e
       DECLARANDO duas na cobertura. Nenhuma assercao sobre o resultado pegaria
       isso — dois lotes iguais somam apontamentos parecidos. So contar as
       chamadas pega, e e por isso que a verificacao central aqui e um provedor
       que registra QUAL lote recebeu QUANTAS vezes.
    2. **Contar lote perdido errado.** "Este lote nao foi revisado" e perdido
       em TODAS as passadas. Com duas contagens em vez de dois conjuntos, uma
       passada que perde o lote 1 e outra que perde o lote 2 viram "1 perdido"
       e a revisao seria marcada PARCIAL — quando nenhum trecho ficou sem
       revisao. O oposto tambem: o mesmo lote perdido nas duas viraria "2 de 3
       perdidos". Os dois desfechos sao errados em direcoes opostas, e nenhum
       aparece no log.
    3. **A uniao engolir apontamento distinto.** Colapsar por (categoria,
       trecho) apagaria o segundo erro de pontuacao de um trecho longo. A
       chave e a concordancia EXATA, e ha verificacao do caso que ela precisa
       preservar.
    4. **A cobertura afirmar duas passadas quando rodou uma.** O numero vem do
       REGISTRO, nunca de uma constante no codigo.
    """
    print("\n15. Revisao dupla: duas passadas, unidas e declaradas")

    import json as _json

    import app.worker.tasks as tasks
    from app.services import cobertura as mod_cobertura

    # --- 15a. O dial: ausencia e padrao, valor errado RECUSA -------------
    guardado = os.environ.get("IA_PASSADAS_TEXTO")
    try:
        for valor, esperado, rotulo in ((None, 2, "ausente"), ("", 2, "vazia"),
                                        ("1", 1, "1"), ("2", 2, "2"),
                                        ("3", 3, "3")):
            if valor is None:
                os.environ.pop("IA_PASSADAS_TEXTO", None)
            else:
                os.environ["IA_PASSADAS_TEXTO"] = valor
            checar(tasks._passadas_de_texto() == esperado,
                   f"IA_PASSADAS_TEXTO {rotulo} -> {esperado} passada(s)",
                   f"deu {tasks._passadas_de_texto()}")
        checar(tasks._PASSADAS_TEXTO_PADRAO == 2,
               "o padrao da casa e DUAS passadas (a decisao de 2026-08-28)")

        # Assimetria do MOD-1: ausencia e estado legitimo, valor errado e
        # engano que precisa aparecer. `0` e `4` e `dois` NAO caem no padrao.
        for ruim in ("0", "4", "20", "dois", "-1", "2.5"):
            os.environ["IA_PASSADAS_TEXTO"] = ruim
            try:
                tasks._passadas_de_texto()
                checar(False, f"IA_PASSADAS_TEXTO={ruim} e RECUSADO "
                              "(nao cai no padrao em silencio)")
            except ErroProcessamento as e:
                checar(str(ruim) in str(e) or "faixa" in str(e),
                       f"IA_PASSADAS_TEXTO={ruim} e RECUSADO (nao cai no "
                       "padrao em silencio)", str(e))

        # E a recusa acontece ANTES de qualquer chamada paga. Sem isto, o
        # valor invalido seria descoberto com metade dos lotes cobrados.
        os.environ["IA_PASSADAS_TEXTO"] = "9"
        criou = []
        original_criar = tasks.criar_provedor
        tasks.criar_provedor = lambda *a, **k: criou.append(a) or original_criar(*a, **k)
        try:
            tasks._revisar_fragmentos(
                [{"id": 1, "arquivo": "a.html", "texto": "x"}],
                [], 1, criterios=None, ao_consumir=None,
            )
            checar(False, "valor invalido recusa a revisao")
        except ErroProcessamento:
            checar(True, "valor invalido recusa a revisao")
        finally:
            tasks.criar_provedor = original_criar
        checar(not criou,
               "e recusa ANTES de criar o provedor — nenhuma chamada paga "
               "acontece com a configuracao quebrada",
               f"criar_provedor chamado {len(criou)}x")
    finally:
        if guardado is None:
            os.environ.pop("IA_PASSADAS_TEXTO", None)
        else:
            os.environ["IA_PASSADAS_TEXTO"] = guardado

    # --- 15b. A uniao ----------------------------------------------------
    def ap(cat, trecho, sug):
        return {"categoria": cat, "trecho_original": trecho, "sugestao": sug}

    a1 = ap("Pontuacao", "ola  mundo", "ola mundo")
    iguais, resumo = tasks._unir_passadas([[a1], [dict(a1)]])
    checar(len(iguais) == 1,
           "apontamento que as DUAS passadas descreveram igual vira UMA linha",
           f"deu {len(iguais)}")
    checar(resumo["concordantes"] == 1 and resumo["divergentes"] == 0,
           "e e contado como CONFIRMADO por mais de uma passada", str(resumo))
    checar(resumo["colapsados"] == 1,
           "a linha de triagem economizada e contada", str(resumo))

    b1 = ap("Ortografia", "recibimento", "recebimento")
    somados, resumo = tasks._unir_passadas([[a1], [b1]])
    checar(len(somados) == 2 and resumo["concordantes"] == 0,
           "achado exclusivo de UMA passada entra no relatorio — e o ganho "
           "inteiro da revisao dupla",
           f"{len(somados)} apontamentos, resumo={resumo}")

    # O caso que a chave precisa PRESERVAR: mesmo trecho, mesma categoria,
    # sugestoes diferentes. Colapsar aqui apagaria o segundo erro de
    # pontuacao de um trecho longo, sem deixar rastro.
    c1 = ap("Pontuacao", "a, b, c", "a; b; c")
    c2 = ap("Pontuacao", "a, b, c", "a, b e c")
    dois, _ = tasks._unir_passadas([[c1], [c2]])
    checar(len(dois) == 2,
           "mesmo trecho e categoria com SUGESTOES diferentes continua sendo "
           "dois apontamentos (colapsar por (categoria, trecho) apagaria o "
           "segundo erro de um trecho longo)",
           f"deu {len(dois)}")

    # Repeticao DENTRO da mesma passada nao e concordancia: a IA que aponta o
    # mesmo trecho duas vezes numa resposta nao esta confirmando nada.
    _u, resumo = tasks._unir_passadas([[a1, dict(a1)], [b1]])
    checar(resumo["concordantes"] == 0,
           "repeticao dentro da MESMA passada nao conta como concordancia "
           "(senao o ruido de uma passada inflaria a confianca)", str(resumo))

    # A ordem da primeira passada e preservada: relatorio que muda de ordem
    # entre execucoes iguais impede comparar duas revisoes (razao do ROB-6).
    ordenados, _ = tasks._unir_passadas([[a1, b1], [b1, a1]])
    checar([x["trecho_original"] for x in ordenados] == ["ola  mundo",
                                                         "recibimento"],
           "a uniao preserva a ordem da primeira passada")

    tres, resumo = tasks._unir_passadas([[a1], [dict(a1)], [dict(a1)]])
    checar(len(tres) == 1 and resumo["concordantes"] == 1,
           "a uniao funciona com mais de duas passadas (o dial aceita ate 3)")


    # --- 15f. P0.6: a uniao MARCA quem foi confirmado por mais de uma passada
    # A politica sabe rebaixar o divergente (`testar_politica_aplicacao`), mas
    # ela le um campo. Quem PREENCHE o campo e a uniao — e se ela parar de
    # marcar, o rebaixamento nunca acontece e tudo fica verde la.
    a1 = ap("Pontuacao", "ola  mundo", "ola mundo")
    b1 = ap("Ortografia", "recibimento", "recebimento")

    unidos, _res = tasks._unir_passadas([[a1, b1], [dict(a1)]])
    por_trecho = {u["trecho_original"]: u for u in unidos}
    checar(por_trecho["ola  mundo"].get("passadas_que_acharam") == 2,
           "o achado que as DUAS passadas viram e marcado com 2",
           str(por_trecho["ola  mundo"]))
    checar(por_trecho["recibimento"].get("passadas_que_acharam") == 1,
           "e o que so UMA viu e marcado com 1 — sem essa marca a politica "
           "nao teria como rebaixar, e o divergente iria em massa",
           str(por_trecho["recibimento"]))

    # Com UMA passada, nao ha o que marcar: todo achado veio de uma so, e
    # gravar 1 rebaixaria a revisao inteira por uma pergunta que nao se aplica.
    unidos_uma, _r = tasks._unir_passadas([[a1, b1]])
    checar(all("passadas_que_acharam" not in u for u in unidos_uma),
           "com UMA passada nenhum apontamento e marcado — a pergunta 'as "
           "passadas concordaram?' nao existe quando ha uma passada so",
           str(unidos_uma))

    # Tres passadas: o numero e o real, nao um booleano disfarcado.
    unidos_tres, _r = tasks._unir_passadas([[a1], [dict(a1)], [dict(a1)]])
    checar(unidos_tres[0].get("passadas_que_acharam") == 3,
           "com tres passadas a marca e 3 — e contagem, nao 'sim/nao'",
           str(unidos_tres[0]))

    # E a uniao NAO carimba os dicionarios do chamador. Sem isto, a resposta
    # que o provedor devolveu chegaria marcada a uma segunda uniao, e a
    # contagem da segunda herdaria a da primeira. Foi assim que este defeito
    # apareceu: um teste reusando os mesmos fixtures em duas chamadas.
    checar("passadas_que_acharam" not in a1 and "passadas_que_acharam" not in b1,
           "e a uniao nao MUTA os apontamentos que recebeu — ela copia",
           f"a1={a1}")

    # --- 15c. A contabilidade do lote perdido ----------------------------
    # O cenario que uma implementacao por CONTAGEM erra: cada passada perde um
    # lote DIFERENTE. Nenhum trecho ficou sem revisao, e a revisao NAO e
    # parcial — mas duas contagens de "1 perdido" nao permitem descobrir isso.
    original_exec = tasks._executar_lotes
    chamadas = {"n": 0}

    def exec_alternado(*_a, **_k):
        chamadas["n"] += 1
        perdido = {1} if chamadas["n"] == 1 else {2}
        return [], perdido, 3, [Exception("pico transiente")]

    try:
        tasks._executar_lotes = exec_alternado
        _apont, parcial, perda, passadas = tasks._revisar_fragmentos(
            [{"id": 1, "arquivo": "a.html", "texto": "x"}],
            [], 1, criterios=None, ao_consumir=None,
        )
        checar(parcial is False,
               "cada passada perdendo um lote DIFERENTE nao e PARCIAL: os dois "
               "lotes foram revisados, cada um por uma passada",
               f"parcial={parcial} perda={perda!r}")
        checar(perda is None,
               "e nao ha texto de perda para exibir (nada ficou sem revisao)",
               f"perda={perda!r}")
        checar(passadas["lotes_com_uma_passada"] == 2,
               "mas os 2 lotes que tiveram UMA passada ficam DECLARADOS — "
               "revisado uma vez nao e igual a revisado duas",
               str(passadas))

        # O mesmo lote perdido nas DUAS passadas: agora sim, nao foi revisado.
        chamadas["n"] = 0
        tasks._executar_lotes = lambda *a, **k: (
            [], {2}, 3, [Exception("Your credit balance is too low.")])
        _apont, parcial, perda, passadas = tasks._revisar_fragmentos(
            [{"id": 1, "arquivo": "a.html", "texto": "x"}],
            [], 1, criterios=None, ao_consumir=None,
        )
        checar(parcial is True and perda is not None and "1 de 3" in perda,
               "lote perdido em TODAS as passadas e PARCIAL, com a contagem",
               f"parcial={parcial} perda={perda!r}")
        checar("credito" in (perda or ""),
               "e a causa classificada continua chegando (M18)", f"{perda!r}")

        # Todos perdidos nas duas: falha total, nao 'parcial com zero'.
        tasks._executar_lotes = lambda *a, **k: ([], {1, 2, 3}, 3, [])
        try:
            tasks._revisar_fragmentos(
                [{"id": 1, "arquivo": "a.html", "texto": "x"}],
                [], 1, criterios=None, ao_consumir=None,
            )
            checar(False, "todos os lotes perdidos nas duas passadas continua "
                          "sendo FALHA, nao 'Parcial com zero apontamentos'")
        except ErroProcessamento as e:
            checar("Nenhum dos 3 lote" in str(e),
                   "todos os lotes perdidos nas duas passadas continua sendo "
                   "FALHA, nao 'Parcial com zero apontamentos'", str(e))
    finally:
        tasks._executar_lotes = original_exec

    # --- 15d. A IA e chamada DUAS vezes por lote -------------------------
    # A verificacao central. As de cima provam o consumidor da contagem; esta
    # prova que a segunda passada EXISTE. Sem ela, trocar o `range` por uma
    # passada deixaria tudo acima verde: os dublês devolvem o que quiserem.
    from app.core import progresso as prog
    from sqlalchemy.orm import sessionmaker as mod_sessionmaker

    class ProvedorContador:
        """Registra quantas vezes cada numero de lote foi pedido."""

        nome = "dubla"
        modelo = "dubla-1"
        ERROS_TRANSIENTES: tuple = ()

        def __init__(self) -> None:
            self.por_lote: dict[int, int] = {}
            self.uso = None

        def revisar_lote(self, system_prompt, lote, numero_lote):
            self.por_lote[numero_lote] = self.por_lote.get(numero_lote, 0) + 1
            return []

        def fechar(self):
            pass

    rev_dupla = nova_revisao(db, usuario, projeto)
    guardada_sessao = tasks.SessionLocal
    guardado_cliente = prog._cliente
    guardado_dial = os.environ.get("IA_PASSADAS_TEXTO")
    tasks.SessionLocal = mod_sessionmaker(bind=db.get_bind())
    prog._cliente = _RedisFalso()
    try:
        lotes = [[{"id": 1, "arquivo": "a.html", "texto": "x"}],
                 [{"id": 2, "arquivo": "a.html", "texto": "y"}],
                 [{"id": 3, "arquivo": "a.html", "texto": "z"}]]
        contador = ProvedorContador()
        for n in (1, 2):
            tasks._executar_lotes(
                contador, "PROMPT", lotes, rev_dupla.id,
                passada=n, total_passadas=2,
            )
        checar(sorted(contador.por_lote) == [1, 2, 3],
               "as duas passadas cobrem TODOS os lotes (a segunda nao isola o "
               "lote 1, e por isso o numero 1 tambem passa pelo pool)",
               str(contador.por_lote))
        checar(all(v == 2 for v in contador.por_lote.values()),
               "cada lote foi enviado a IA EXATAMENTE duas vezes — a prova de "
               "que a segunda passada acontece de verdade",
               str(contador.por_lote))

        # E `_executar_lotes` devolve QUAIS lotes perdeu, nao quantos: e o
        # dado sem o qual a intersecao da 15c e impossivel.
        class ProvedorQuePerdeUm:
            nome = "dubla"
            modelo = "dubla-1"
            ERROS_TRANSIENTES: tuple = ()

            def revisar_lote(self, system_prompt, lote, numero_lote):
                if numero_lote == 2:
                    raise RuntimeError("estourou")
                return []

            def fechar(self):
                pass

        _ap, perdidos, total, _c = tasks._executar_lotes(
            ProvedorQuePerdeUm(), "PROMPT", lotes, rev_dupla.id,
        )
        checar(isinstance(perdidos, set) and perdidos == {2},
               "`_executar_lotes` devolve o CONJUNTO dos lotes perdidos "
               "(contagem nao permite calcular a intersecao entre passadas)",
               f"perdidos={perdidos!r}")
    finally:
        tasks.SessionLocal = guardada_sessao
        prog._cliente = guardado_cliente
        if guardado_dial is None:
            os.environ.pop("IA_PASSADAS_TEXTO", None)
        else:
            os.environ["IA_PASSADAS_TEXTO"] = guardado_dial

    # --- 15e. A cobertura DECLARA, lendo o registro ----------------------
    # Nunca afirma a constante "sempre duas": operar com
    # `IA_PASSADAS_TEXTO=1` tem de deixar a secao calada, senao o relatorio
    # promete o que nao houve.
    rev_cob = nova_revisao(db, usuario, projeto, StatusRevisao.CONCLUIDO)
    rev_cob.nome_arquivo_original = "curso.pptx"

    rev_cob.passadas_json = None
    db.commit()
    quadro = mod_cobertura.descrever(db, rev_cob)
    checar(not any("duas vezes" in x or "2 vezes" in x
                   for x in quadro["revisado"]),
           "revisao SEM registro de passadas (as 55 anteriores) nao afirma "
           "revisao dupla", str(quadro["revisado"]))
    checar(rev_cob.passadas() is None,
           "e o modelo devolve None, nao um dicionario de zeros — 'anterior a "
           "revisao dupla' e diferente de 'fez zero passadas'")

    rev_cob.passadas_json = _json.dumps(
        {"pedidas": 2, "lotes": 3, "lotes_com_uma_passada": 0,
         "concordantes": 7, "divergentes": 4, "colapsados": 7})
    db.commit()
    quadro = mod_cobertura.descrever(db, rev_cob)
    linha = " ".join(quadro["revisado"])
    checar("2 vezes" in linha,
           "com registro de 2 passadas, a cobertura DECLARA que o texto foi "
           "revisado duas vezes", linha)
    checar("7 apontamento" in linha,
           "e diz quantos foram confirmados por mais de uma passada", linha)
    checar(not any("segunda passada falhou" in x
                   for x in quadro["nao_revisado"]),
           "sem lote de meia passada, nao ha o que ressalvar",
           str(quadro["nao_revisado"]))

    rev_cob.passadas_json = _json.dumps(
        {"pedidas": 2, "lotes": 3, "lotes_com_uma_passada": 1,
         "concordantes": 2, "divergentes": 9, "colapsados": 2})
    db.commit()
    quadro = mod_cobertura.descrever(db, rev_cob)
    checar(any("segunda passada falhou" in x and "1 de 3" in x
               for x in quadro["nao_revisado"]),
           "lote que teve UMA passada aparece na coluna do que NAO foi "
           "coberto por inteiro — sem virar 'Parcial', que seria falso",
           str(quadro["nao_revisado"]))

    rev_cob.passadas_json = _json.dumps({"pedidas": 1, "lotes": 3})
    db.commit()
    quadro = mod_cobertura.descrever(db, rev_cob)
    checar(not any("vezes" in x for x in quadro["revisado"]),
           "operando com UMA passada, a cobertura fica CALADA em vez de "
           "prometer duas — o numero vem do registro, nao do codigo",
           str(quadro["revisado"]))

    rev_cob.passadas_json = "{isto nao e json"
    db.commit()
    checar(rev_cob.passadas() is None,
           "registro ilegivel vale como ausente: JSON corrompido nao derruba "
           "a tela de uma revisao que rodou e custou dinheiro")


# ---------------------------------------------------------------------------
# 14. Disco cheio recusa o upload — e nao vira 500 "tente novamente"
# ---------------------------------------------------------------------------
def teste_espaco_em_disco(db, usuario, projeto) -> None:
    """
    2026-08-26. Medido antes da correcao: `shutil.disk_usage` nao aparecia em
    lugar nenhum de `app/`. Com o disco cheio, a gravacao falhava DENTRO do
    streaming e a rota respondia **500 "Falha ao armazenar o arquivo. Tente
    novamente."** — o pior conselho possivel, porque tentar de novo grava de
    novo e enche mais. E o 500 afirma defeito nosso quando a verdade e "a
    maquina esta sem espaco", que exige outra acao e de outra pessoa.

    Sao DUAS camadas, e as duas sao exercitadas aqui: a checagem preventiva
    (antes de gravar, como o teto de custo do P0.12) e a traducao do `ENOSPC`
    que acontece durante a gravacao — porque a checagem nao e garantia: outro
    upload, o worker extraindo e o banco crescendo disputam a mesma particao
    na janela entre perguntar e escrever.

    O que este teste NAO faz: encher o disco de verdade. Os dois caminhos sao
    exercitados com duble — `disk_usage` devolvendo pouco espaco, e um `open`
    que levanta `OSError(ENOSPC)` no meio do stream.
    """
    print(chr(10) + "14. Espaco em disco: recusa limpa, nao 500 (2026-08-26)")

    import errno as _errno
    import shutil as _shutil

    from fastapi.testclient import TestClient

    from app.api.dependencies import get_current_active_user
    from app.api.routers import upload as mod_upload
    from app.db.database import get_db
    from app.main import app
    from app.services import disco as mod_disco

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: usuario
    cliente = TestClient(app)

    # Higiene de fixture, nao duble de comportamento: as secoes anteriores
    # deixam 13 revisoes EM ANDAMENTO para este usuario, e o limite de
    # simultaneas (3) recusaria com 429 antes de o disco ser consultado — a
    # secao mediria outra coisa e ficaria verde por engano. Fechar as
    # anteriores e o que um usuario real teria feito.
    from app.db.models import RevisaoSCORM as _Rev, StatusRevisao as _St
    db.query(_Rev).filter(_Rev.usuario_id == usuario.id).update(
        {_Rev.status: _St.CONCLUIDO}, synchronize_session=False)
    db.commit()

    # Assinatura ZIP montada por codigo de proposito: escrever o escape
    # literal aqui ja transformou o fonte em arquivo com byte nulo uma
    # vez, e o modulo parou de importar.
    # de importar).
    conteudo = bytes([0x50, 0x4B, 0x03, 0x04]) + bytes(2048)
    def enviar():
        return cliente.post(
            "/api/v1/upload/scorm",
            data={"projeto_id": projeto.id, "revisar_texto": "true"},
            files={"arquivo": ("curso.zip", conteudo, "application/zip")},
        )

    _uso = _shutil.disk_usage
    _reserva_original = mod_disco.RESERVA_BYTES

    # --- A conta: livre >= tamanho * FATOR + RESERVA ----------------------
    esp = mod_disco.avaliar(".", 1000)
    checar(esp.necessario_bytes == int(1000 * mod_disco.FATOR_EXTRACAO)
           + mod_disco.RESERVA_BYTES,
           "o necessario soma a expansao do pacote MAIS a reserva do sistema",
           f"necessario={esp.necessario_bytes}")
    checar(mod_disco.FATOR_EXTRACAO >= 2.0,
           "o fator cobre pacote + extraido (medido: expansao de 1,03x, "
           "entao o pico e ~2,03x o envio)")

    # --- Disco cheio: recusa ANTES de gravar, com 507 ---------------------
    class _UsoFalso:
        def __init__(self, livre): self.free = livre; self.total = 0; self.used = 0
    try:
        mod_disco.shutil.disk_usage = lambda _p: _UsoFalso(10 * 1024 ** 2)   # 10 MB
        r = enviar()
        checar(r.status_code == 507,
               "disco sem espaco recusa o upload com 507 (nao 500: 500 afirma "
               "defeito nosso e convida a repetir o que encheu o disco)",
               f"status={r.status_code} corpo={r.text[:160]}")
        corpo = r.text.lower()
        checar("espaco" in corpo and "reenviar nao resolve" in corpo,
               "a mensagem diz que o problema NAO e do arquivo e que reenviar "
               "nao adianta — senao o usuario repete o envio a tarde inteira")
        checar("gb" in corpo,
               "a mensagem traz os numeros (livre x necessario): recusa sem "
               "numero nao da a quem administra o que agir")
    finally:
        mod_disco.shutil.disk_usage = _uso

    # --- Disco farto: o upload passa (a checagem nao pode barrar o normal) -
    try:
        mod_disco.shutil.disk_usage = lambda _p: _UsoFalso(500 * 1024 ** 3)  # 500 GB
        r = enviar()
        checar(r.status_code != 507,
               "com espaco de sobra o upload NAO e barrado (verificacao que "
               "recusa trabalho saudavel e pior que verificacao nenhuma)",
               f"status={r.status_code} corpo={r.text[:160]}")
    finally:
        mod_disco.shutil.disk_usage = _uso

    # --- Nao da para medir: segue o jogo ----------------------------------
    try:
        def _explode(_p): raise OSError("particao exotica")
        mod_disco.shutil.disk_usage = _explode
        esp = mod_disco.avaliar(".", 1000)
        checar(esp.livre_bytes is None and esp.suficiente,
               "sem conseguir MEDIR o disco, nao se recusa nada — nao poder "
               "perguntar e diferente de estar cheio")
    finally:
        mod_disco.shutil.disk_usage = _uso

    # --- ENOSPC durante a gravacao: 507, nao 500 --------------------------
    # A segunda camada. Sem ela, encher o disco DEPOIS da checagem (outro
    # upload em voo, o worker extraindo) voltaria ao 500 "tente novamente".
    _salvar = mod_upload._salvar_zip_em_streaming
    try:
        def _sem_espaco(_arquivo):
            raise OSError(_errno.ENOSPC, "No space left on device")
        mod_upload._salvar_zip_em_streaming = _sem_espaco
        mod_disco.shutil.disk_usage = lambda _p: _UsoFalso(500 * 1024 ** 3)
        r = enviar()
        checar(r.status_code == 507,
               "ENOSPC no meio da gravacao tambem vira 507 — a checagem "
               "preventiva NAO e garantia, e a janela entre perguntar e "
               "escrever e real",
               f"status={r.status_code} corpo={r.text[:160]}")
        checar("tente novamente" not in r.text.lower(),
               "a mensagem do disco cheio nao manda 'tente novamente', que "
               "era exatamente o conselho errado do 500 anterior")
    finally:
        mod_upload._salvar_zip_em_streaming = _salvar
        mod_disco.shutil.disk_usage = _uso
        mod_disco.RESERVA_BYTES = _reserva_original

    # --- Outro erro de I/O continua sendo 500 ------------------------------
    # A traducao vale para falta de espaco, nao para tudo: erro nosso tem de
    # continuar aparecendo como erro nosso.
    try:
        def _outro(_arquivo):
            raise OSError(_errno.EACCES, "Permission denied")
        mod_upload._salvar_zip_em_streaming = _outro
        r = enviar()
        checar(r.status_code == 500,
               "erro de I/O que NAO e falta de espaco continua 500 — a "
               "traducao e para o caso especifico, nao um curinga")
    finally:
        mod_upload._salvar_zip_em_streaming = _salvar

    app.dependency_overrides.clear()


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

    def executar_falso(perdidos, total, causas=()):
        """
        Substitui `_executar_lotes` para simular N lotes perdidos.

        `perdidos` e a contagem, e o dubla a traduz para o CONJUNTO de numeros
        de lote que a funcao real devolve desde a revisao dupla. Os numeros
        sao os mesmos em toda passada de proposito: e o cenario "o lote 3 nao
        responde nunca", que e o unico que deve virar PARCIAL. O cenario
        oposto (cada passada perde um lote diferente) tem verificacao propria
        na secao 15.
        """
        conjunto = set(range(1, perdidos + 1))
        return lambda *a, **kw: ([], set(conjunto), total, list(causas))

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
                   "sem causa registrada, a mensagem ao menos diz onde olhar")

        # --- 4c. E quando HA causa, ela vai junto (2026-08-06) -------------
        # Achado em uso real: o responsavel trocou o provedor para `anthropic`
        # e deixou `IA_TEXTO_MODELO=gemini-3.5-flash`. Os 5 lotes da revisao
        # #47 levaram HTTP 404, e a tela disse so "a IA recusou ou nao
        # respondeu" — a causa existia unicamente no log do worker. O `except`
        # de cada lote e largo de proposito (um lote perdido nao pode
        # descartar os outros), e o preco era a causa morrer ali.
        #
        # Duas causas DIFERENTES no mesmo teste, porque a assercao que importa
        # nao e "tem texto a mais": e que o texto MUDA com o motivo. Uma causa
        # so ficaria verde com a mensagem chumbada.
        print("\n4c. Com todos os lotes perdidos, a CAUSA chega a quem clicou")
        from app.services.ia import ErroProvedorIA

        casos = [
            (ErroProvedorIA("gemini respondeu HTTP 404 para o modelo x",
                            provedor="gemini", status=404),
             "IA_TEXTO_MODELO", "modelo inexistente vira instrucao de .env"),
            (Exception("Your credit balance is too low to access the API."),
             "credito", "conta sem credito vira 'sem credito', nao 404"),
        ]
        mensagens = []
        for causa, esperado, descricao in casos:
            tasks._executar_lotes = executar_falso(2, 2, [causa])
            try:
                tasks._revisar_fragmentos(
                    [{"id": 1, "arquivo": "a.html", "texto": "x"}],
                    [], 1, criterios=None, ao_consumir=None,
                )
                checar(False, descricao, "nao levantou")
            except ErroProcessamento as e:
                mensagens.append(str(e))
                checar(esperado in str(e), descricao, str(e))
                checar("Nenhum dos 2 lote" in str(e),
                       f"{descricao}: a contagem de lotes continua na mensagem")

        checar(len(mensagens) == 2 and mensagens[0] != mensagens[1],
               "causas diferentes produzem mensagens diferentes "
               "(sem isto, texto chumbado passaria)")

        # Perda PARCIAL continua sendo parcial: o relatorio existe e vale,
        # so nao cobre tudo. Transformar isso em falha jogaria fora trabalho
        # ja pago. Causa registrada NAO muda isso — ha relatorio a entregar.
        tasks._executar_lotes = executar_falso(
            1, 3, [Exception("Your credit balance is too low.")])
        _apont, parcial, perda, _passadas = tasks._revisar_fragmentos(
            [{"id": 1, "arquivo": "a.html", "texto": "x"}],
            [], 1, criterios=None, ao_consumir=None,
        )
        checar(parcial is True,
               "1 de 3 lotes perdidos continua sendo PARCIAL (nao vira falha)")
        # M18: e a CAUSA nao morre mais no log — ela volta para quem chamou,
        # classificada, e o worker a grava em `erro` junto com o status.
        # Antes so a falha TOTAL tinha causa; o parcial dizia "parte nao foi
        # revisada" sem dizer por que, e a decisao de re-enviar ou aceitar o
        # relatorio depende exatamente disso.
        checar(perda is not None and "1 de 3" in perda,
               "a perda parcial volta com a contagem", f"perda={perda!r}")
        checar(perda is not None and "credito" in perda,
               "e com a causa CLASSIFICADA do primeiro lote perdido",
               f"perda={perda!r}")
        # Sem lote perdido, nao ha o que explicar.
        tasks._executar_lotes = executar_falso(0, 3)
        _apont, parcial, perda, _passadas = tasks._revisar_fragmentos(
            [{"id": 1, "arquivo": "a.html", "texto": "x"}],
            [], 1, criterios=None, ao_consumir=None,
        )
        checar(parcial is False and perda is None,
               "sem lote perdido, nao ha texto de perda (erro fica limpo)")
    finally:
        tasks._executar_lotes = original

    # --- 4d. Quem COLETA as causas, com mais de um lote ------------------
    # As verificacoes 4b/4c acima substituem `_executar_lotes` por um dubla:
    # elas provam o CONSUMIDOR (a mensagem usa a causa) e nao podem, por
    # construcao, provar o PRODUTOR. Descoberto por mutacao — apagar os dois
    # `causas.append(e)` deixava esta secao inteira VERDE.
    #
    # Os dois ramos importam, e sao codigo diferente: o lote 1 roda sozinho
    # antes do pool (para gravar o cache do prompt) e os demais no
    # ThreadPoolExecutor. A revisao #47 tinha CINCO lotes — exercitar so o
    # primeiro deixaria sem cobertura justamente o caminho do caso real.
    print("\n4d. `_executar_lotes` coleta a causa de CADA lote perdido")

    class ProvedorQueSempreQuebra:
        nome = "dubla"
        modelo = "dubla-1"
        ERROS_TRANSIENTES: tuple = ()  # nao transiente: sobe na 1a tentativa

        def __init__(self):
            self.chamadas = 0

        def revisar_lote(self, system_prompt, lote, numero_lote):
            self.chamadas += 1
            raise RuntimeError(f"lote {numero_lote} quebrou de proposito")

        def fechar(self):
            pass

    prov = ProvedorQueSempreQuebra()
    lotes_falsos = [[{"id": i, "arquivo": "a.html", "texto": "x"}]
                    for i in range(1, 4)]
    # O checkpoint de cancelamento dentro de `_executar_lotes` rele o BANCO
    # desde o M17 — e `tasks.SessionLocal` aponta para o banco REAL desta
    # maquina, onde a revisao de id igual ao passado aqui pode ser terminal
    # (na CI, sem banco, ficaria verde: a armadilha exata do
    # `testar_experimento_lote`). Duble de sessao para o banco DESTE teste,
    # e uma revisao propria, em andamento.
    from sqlalchemy.orm import sessionmaker as _sessionmaker
    rev_4d = nova_revisao(db, usuario, projeto)  # REVISANDO_IA
    _sessao_original = tasks.SessionLocal
    tasks.SessionLocal = _sessionmaker(bind=db.get_bind())
    try:
        _ap, perdidos, total_lotes, causas_reais = tasks._executar_lotes(
            prov, "PROMPT", lotes_falsos, rev_4d.id
        )
    finally:
        tasks.SessionLocal = _sessao_original
    # `perdidos` e o CONJUNTO dos numeros de lote desde a revisao dupla
    # (2026-08-28) — a assercao passou a exigir QUAIS, nao so quantos: um
    # conjunto errado com o tamanho certo era exatamente o que a contagem
    # deixava passar.
    checar(perdidos == {1, 2, 3} and total_lotes == 3,
           "os 3 lotes sao contados como perdidos, e nomeados",
           f"{perdidos}/{total_lotes}")
    checar(len(causas_reais) == 3,
           "e a causa de CADA um foi guardada (nao so a do primeiro)",
           f"{len(causas_reais)} causa(s)")
    textos = " | ".join(str(c) for c in causas_reais)
    for numero in (1, 2, 3):
        checar(f"lote {numero} quebrou" in textos,
               f"a causa do lote {numero} esta entre as guardadas "
               f"({'antes do pool' if numero == 1 else 'dentro do pool'})",
               textos)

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

    teste_status_coerente(db, usuario, projeto)
    teste_rota_captura(db, usuario, projeto)
    teste_progresso_com_duble()
    teste_transicao_terminal(db, usuario, projeto)
    teste_reconciliador(db, usuario, projeto)
    teste_limites_de_tempo(db, usuario, projeto)
    teste_espaco_em_disco(db, usuario, projeto)
    teste_revisao_dupla(db, usuario, projeto)
    teste_limites_do_compactado()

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
