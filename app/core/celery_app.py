"""
core/celery_app.py
==================

Instancia unica do Celery — coracao do processamento assincrono.

Por que Celery + Redis (RNF de nao travar a interface):
    O upload de um SCORM de ate 10GB ja e custoso; a extracao e a revisao
    por IA sao MUITO mais. Nada disso pode rodar no ciclo request/response
    do FastAPI. O endpoint apenas registra a revisao e ENFILEIRA a tarefa;
    quem processa e um worker separado (outro processo/maquina).

Como subir o worker (a partir da raiz do projeto):

    celery -A app.core.celery_app.celery_app worker --loglevel=info
    # Windows (dev): acrescentar --pool=solo (o pool prefork exige fork())

Variaveis de ambiente:
    CELERY_BROKER_URL     -> fila de mensagens     (default: redis://localhost:6379/0)
    CELERY_RESULT_BACKEND -> resultados de tarefas (default: redis://localhost:6379/0)
"""

import logging
import os
import time

from celery import Celery
from celery.signals import worker_process_init

logger = logging.getLogger(__name__)

# Broker e backend no MESMO Redis local (db 0), conforme definido para o MVP.
# Em producao, basta apontar as variaveis de ambiente para o Redis gerenciado.
BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
RESULT_BACKEND: str = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/0")

celery_app = Celery(
    "scorm_review",
    broker=BROKER_URL,
    backend=RESULT_BACKEND,
    # `include` registra os modulos de tarefas no worker sem depender de
    # autodiscovery — explicito e a prova de erros de import.
    include=["app.worker.tasks"],
)

# ---------------------------------------------------------------------------
# Tempo maximo de tarefa e reentrega (M16, 2026-08-15)
# ---------------------------------------------------------------------------
# Ate o M16 nada disto era definido, e o padrao do transporte Redis e
# visibility_timeout de 3.600 s. Com `task_acks_late=True`, tarefa que passe
# de 1 h e REENTREGUE pelo broker enquanto a primeira ainda roda — e o projeto
# ja registrou revisao legitima de ~55 min (a #43, US$ 1,02, 111 apontamentos),
# a um fio do teto. As duas execucoes gastariam dinheiro de verdade, e a soma
# dupla do consumo em redelivery e deliberada (as duas foram pagas): o que se
# ataca aqui e a OCORRENCIA da reentrega, nao a contabilidade.
#
# Os tres numeros sao dimensionados juntos, e a ordem e invariante:
#
#     soft (3 h)  <  hard (3 h 10)  <  visibility (4 h)
#
# - `soft`: acima da tarefa legitima mais longa PREVISTA, com folga de ~1,6x.
#   Ao estourar, o worker recebe SoftTimeLimitExceeded DENTRO da tarefa e
#   consegue gravar a causa e encerrar como Falha explicavel — ver o handler
#   em `worker/tasks.py`.
# - `hard`: a rede contra processo pendurado que nem o soft acorda. Vem logo
#   acima do soft: a diferenca e so o tempo de gravar o desfecho.
# - `visibility`: ~2x a tarefa mais longa prevista. Precisa ser MAIOR que o
#   hard, senao o broker reentrega uma tarefa que ainda vai ser morta pelo
#   limite.
#
# SUBIRAM 1 h em 2026-08-28, e o motivo e a REVISAO DUPLA. O M16 calibrou o
# soft "acima da tarefa legitima mais longa medida (~55 min) com folga de ~2x";
# com cada lote indo a IA duas vezes, essa tarefa passa a ~110 min e a folga
# que justificava o numero desaparece — 2 h deixariam a revisao mais longa
# conhecida a 10 min do limite. Deixar como estava seria manter a aparencia da
# calibragem depois de a premissa dela mudar.
#
# A conta esta escrita para quem for mexer: com `IA_PASSADAS_TEXTO=N` a fase de
# texto multiplica por N, e a mais longa medida (#43, 55,7 min) e a referencia.
# Mexer em `_PASSADAS_TEXTO_MAX` (hoje 3) sem revisitar estes numeros recria o
# defeito que o M16 fechou.
#
# ATENCAO (Windows/dev): o pool `solo` nao implementa time limits — aqui eles
# sao inertes e valem no prefork do Linux (M1/M2). O visibility_timeout vale
# em qualquer pool, porque quem reentrega e o broker.
VISIBILITY_TIMEOUT: int = int(os.getenv("CELERY_VISIBILITY_TIMEOUT", str(4 * 60 * 60)))
SOFT_TIME_LIMIT: int = int(os.getenv("CELERY_SOFT_TIME_LIMIT", str(3 * 60 * 60)))
TIME_LIMIT: int = int(os.getenv("CELERY_TIME_LIMIT", str(3 * 60 * 60 + 10 * 60)))

if not (SOFT_TIME_LIMIT < TIME_LIMIT < VISIBILITY_TIMEOUT):
    # Aviso, nao excecao: este modulo e importado tambem pela API (via
    # routers -> worker.tasks), e derrubar o boot por configuracao de fila e
    # decisao do M19 (validacao de startup por ambiente), nao daqui.
    logger.warning(
        "Limites de tempo do Celery incoerentes: esperado soft (%d) < hard "
        "(%d) < visibility (%d). Tarefa longa pode ser reentregue em "
        "paralelo ou morta sem causa gravada.",
        SOFT_TIME_LIMIT, TIME_LIMIT, VISIBILITY_TIMEOUT,
    )

# ---------------------------------------------------------------------------
# Configuracao
# ---------------------------------------------------------------------------
celery_app.conf.update(
    # --- Serializacao -----------------------------------------------------
    # JSON em tudo: NUNCA aceitar pickle — desserializar pickle de uma fila
    # comprometida permite execucao remota de codigo no worker.
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],

    # --- Fuso horario -----------------------------------------------------
    timezone="America/Sao_Paulo",
    enable_utc=True,  # internamente tudo em UTC; timezone so para exibicao

    # --- Confiabilidade ---------------------------------------------------
    # `acks_late`: a mensagem so e confirmada APOS a tarefa terminar.
    # Se o worker morrer no meio de um SCORM, outro worker reprocessa.
    task_acks_late=True,
    # Nao pre-buscar varias tarefas por worker: processamento de SCORM e
    # longo e pesado — 1 tarefa por vez por processo evita fila "presa".
    worker_prefetch_multiplier=1,
    # Se o processo do worker for morto (OOM, etc.), devolve a tarefa a fila.
    task_reject_on_worker_lost=True,
    # M16: reentrega do broker e limites de tempo — numeros e porques no
    # bloco acima. `soft` avisa dentro da tarefa; `hard` mata; `visibility`
    # e o prazo do broker para considerar a mensagem perdida.
    # M16: reentrega do broker e limites de tempo — numeros e porques no
    # bloco acima. `soft` avisa dentro da tarefa; `hard` mata; `visibility`
    # e o prazo do broker para considerar a mensagem perdida.
    broker_transport_options={"visibility_timeout": VISIBILITY_TIMEOUT},
    task_soft_time_limit=SOFT_TIME_LIMIT,
    task_time_limit=TIME_LIMIT,

    # --- Observabilidade --------------------------------------------------
    # Estado STARTED visivel no backend: o dashboard distingue "na fila"
    # de "em execucao".
    task_track_started=True,
    # Resultados expiram em 24h — o estado de negocio que importa fica na
    # tabela RevisaoSCORM, nao no Redis.
    result_expires=60 * 60 * 24,
)


@worker_process_init.connect
def _iniciar_batida_do_worker(**_kwargs) -> None:
    """
    M9: a thread que mantem a batida GLOBAL do worker no Redis.

    O readiness (`/ready`) precisa responder "ha worker para o proximo
    upload?", e a batida por revisao nao cobre worker OCIOSO — ele nao
    escreve nada. Uma thread daemon bate a cada `BATIDA_WORKER_INTERVALO`
    (TTL de 3x): worker morto deixa a chave expirar e o /ready acusa em ate
    ~2 intervalos, sem nenhuma sonda ativa contra o processo.

    Daemon de proposito: ela nao pode segurar o shutdown do worker. E toda
    escrita passa pelo `progresso`, cuja regra de ouro — nunca levantar —
    vale aqui dobrado: uma thread que morre por oscilacao de Redis apagaria
    o sinal de vida de um worker perfeitamente saudavel.
    """
    import threading

    from app.core import progresso

    def _bater_para_sempre() -> None:
        while True:
            progresso.bater_worker()
            time.sleep(progresso.BATIDA_WORKER_INTERVALO)

    progresso.bater_worker()  # a primeira batida sai ja no boot
    threading.Thread(
        target=_bater_para_sempre, name="batida-worker", daemon=True
    ).start()


@worker_process_init.connect
def _validar_ambiente_do_worker(**_kwargs) -> None:
    """
    M19: o worker valida o ambiente ao subir, como a API no evento de startup.

    No SINAL, e nao no import: este modulo e importado tambem pela API e pelos
    scripts de verificacao, e a validacao no import rodaria as checagens de
    conexao dezenas de vezes por suite. O sinal dispara so no processo do
    worker de verdade. O caso que exige validar os DOIS processos e o mais
    caro do M19: SECRET_KEY ausente gera chave efemera POR PROCESSO, e API e
    worker subiriam com chaves diferentes — sintoma incompreensivel de fora.
    """
    from app.core import ambiente as amb

    amb.validar_startup()
