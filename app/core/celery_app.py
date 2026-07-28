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

import os

from celery import Celery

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

    # --- Observabilidade --------------------------------------------------
    # Estado STARTED visivel no backend: o dashboard distingue "na fila"
    # de "em execucao".
    task_track_started=True,
    # Resultados expiram em 24h — o estado de negocio que importa fica na
    # tabela RevisaoSCORM, nao no Redis.
    result_expires=60 * 60 * 24,
)
