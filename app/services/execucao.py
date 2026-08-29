"""
services/execucao.py
====================

Quem esta EXECUTANDO uma revisao agora — a reivindicacao com prazo do P0.5
(2026-08-28).

O problema, conferido no codigo antes de escrever qualquer linha: a unica
guarda de `processar_scorm_task` era

    if revisao.status in (CONCLUIDO, CONCLUIDO_PARCIAL): return

que e uma LEITURA de status, nao uma reivindicacao. Duas entregas concorrentes
da mesma tarefa — redelivery do broker durante `Revisando IA`, ou dois
processos quando o prefork do M1/M2 chegar — leem o mesmo valor nao-terminal,
as duas passam, e as duas chamam IA sobre a mesma revisao. O custo dobrado e a
parte visivel; a parte cara e que ambas trabalham na MESMA pasta
`extract_<id>`, e o `finally` de qualquer uma faz `rmtree` no material da
outra no meio da extracao.

O M14 ja provou a tecnica neste projeto — UPDATE condicional decidido por
`rowcount` —, mas na APLICACAO de ajustes (`POST /aplicar`), nao no
processamento. O M17 protege o *estado* (terminal nao regride); nao protege a
*execucao*.


Por que LEASE e nao cadeado
---------------------------
Um cadeado sem prazo troca "custo dobrado" por "revisao presa para sempre":
worker morre com o cadeado na mao e ninguem mais consegue processar aquela
revisao, sem nenhum caminho de recuperacao alem de mexer no banco. Esse
desfecho e pior que o defeito original e mais dificil de diagnosticar — e o
pedido do release de 31/08 o proibe pelo nome ("nao deixar revisao eternamente
presa", "worker perdido deve permitir recuperacao depois do lease").

Entao a reivindicacao tem prazo, e quem chega depois do prazo pode tomar.


Por que o prazo NAO e renovado
------------------------------
Esta foi a decisao de desenho da fatia, e ela e o que dispensa uma thread de
renovacao, uma sessao de banco por batida e uma contabilidade nova.

O `task_time_limit` do M16 (hard, 3 h 10) mata a tarefa ANTES de o lease
vencer (4 h). Logo, enquanto a execucao esta viva o lease nunca expira, e um
lease expirado significa — sem depender de heartbeat, de Redis ou de relogio
de outra maquina — que quem o tomou ja nao existe. A invariante e:

    hard (3 h 10)  <  TTL do lease (4 h)  <=  visibility (4 h)

O lado esquerdo garante que nao se despeja execucao viva. O lado direito
garante que a reentrega do broker, que e a UNICA coisa capaz de criar uma
segunda execucao da mesma tarefa, chega com o lease ja vencido quando a
primeira morreu — ou seja, a recuperacao acontece pelo caminho que o proprio
Celery ja percorre, sem mecanismo novo.

Os tres numeros saem do mesmo lugar (`core/celery_app.py`) e a invariante e
verificada em teste, junto dos numeros do M16 — subir as passadas de texto e
os limites de tempo sem revisitar o lease fica vermelho, do mesmo jeito que o
M16 ja fica.

LIMITE DECLARADO: no pool `solo` do Windows os time limits sao inertes (isso
ja esta escrito no `celery_app.py`), entao uma tarefa pendurada pode passar
das 4 h e ver seu lease expirar enquanto ainda respira. O risco pratico e nulo
na configuracao de piloto — `--pool=solo` tem um processo so, que executa as
tarefas em serie —, mas ele existe no papel e fica registrado aqui em vez de
ser omitido.


Por que o lease NAO mexe no status
----------------------------------
Tentador: fazer a reivindicacao ser o proprio `-> Extraindo`. Seria errado por
dois motivos. Primeiro, uma revisao cancelada enquanto esperava na fila chega
ao worker ja marcada `Falha`, e mover `Falha -> Extraindo` e exatamente a
regressao de terminal que o M17 proibe — o cancelamento pararia de funcionar.
Segundo, misturar as duas semanticas faz o `transicionar` (M17) e este modulo
disputarem a mesma coluna com regras diferentes.

As duas protecoes ficam ortogonais: este modulo responde "quem executa", o
`transicao.py` responde "que estado e legitimo". A mesma separacao que a
docstring do `transicao.py` ja defende para a reivindicacao do M14.
"""

import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.celery_app import TIME_LIMIT, VISIBILITY_TIMEOUT
from app.db.models import RevisaoSCORM

logger = logging.getLogger(__name__)


# Prazo do lease. O padrao e o `visibility_timeout` do broker pela razao da
# docstring: e o relogio pelo qual o proprio Celery decide que uma execucao
# se perdeu, e ter dois relogios diferentes para a mesma pergunta so cria a
# janela em que um diz "vivo" e o outro "morto".
LEASE_SEGUNDOS: int = int(
    os.getenv("EXECUCAO_LEASE_SEGUNDOS", str(VISIBILITY_TIMEOUT))
)

if not (TIME_LIMIT < LEASE_SEGUNDOS):
    # Aviso e nao excecao, pela mesma razao do bloco equivalente no
    # `celery_app.py`: este modulo e importado pela API tambem, e derrubar o
    # boot por configuracao de fila e decisao do M19, nao daqui. O teste e
    # que trava.
    logger.warning(
        "Lease de execucao (%d s) nao e maior que o limite hard da tarefa "
        "(%d s): uma revisao legitima pode ter o lease expirado enquanto "
        "ainda esta rodando, e uma segunda execucao a assumiria em paralelo.",
        LEASE_SEGUNDOS, TIME_LIMIT,
    )


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def reivindicar(
    db: Session,
    revisao_id: int,
    *,
    agora: datetime | None = None,
    ttl_segundos: int | None = None,
) -> str | None:
    """
    Tenta assumir a execucao da revisao. Commita aqui.

    UPDATE condicional numa unica instrucao: grava token e prazo APENAS se
    ninguem detem o lease ou se o lease vigente ja venceu. Quem afetou 1
    linha assumiu; quem afetou 0 chegou depois. Ler-e-escrever em duas
    instrucoes deixaria aberta exatamente a janela que isto fecha — duas
    sessoes leem "livre" e as duas escrevem.

    Nao toca em `status`: ver a docstring do modulo.

    Returns:
        O token desta execucao, ou `None` se outra execucao viva detem o
        lease. O token e o que autoriza a liberacao no fim — quem nao
        reivindicou nao pode liberar o lease de quem reivindicou.
    """
    instante = agora or _agora()
    prazo = instante + timedelta(
        seconds=ttl_segundos if ttl_segundos is not None else LEASE_SEGUNDOS
    )
    token = str(uuid.uuid4())

    linhas = (
        db.query(RevisaoSCORM)
        .filter(
            RevisaoSCORM.id == revisao_id,
            or_(
                RevisaoSCORM.processamento_token.is_(None),
                RevisaoSCORM.processamento_expira_em.is_(None),
                RevisaoSCORM.processamento_expira_em <= instante,
            ),
        )
        .update(
            {
                "processamento_token": token,
                "processamento_expira_em": prazo,
            },
            synchronize_session=False,
        )
    )
    db.commit()

    if linhas:
        logger.info(
            "Revisao %s: execucao reivindicada (lease ate %s).",
            revisao_id, prazo.isoformat(timespec="seconds"),
        )
        return token

    logger.warning(
        "Revisao %s: execucao RECUSADA — outra execucao detem o lease e ele "
        "ainda nao venceu. Esta invocacao encerra sem tocar no status, na "
        "pasta de trabalho nem na IA (P0.5).",
        revisao_id,
    )
    return None


def liberar(db: Session, revisao_id: int, token: str | None) -> bool:
    """
    Devolve o lease ao terminar. Commita aqui.

    Condicionada ao token de proposito: se o lease ja expirou e outra
    execucao o tomou, a execucao velha que chega ao seu `finally` NAO pode
    apagar o lease da nova — seria reabrir a porta para uma terceira. Quem
    perdeu o lease so descobre aqui, e o log diz isso.

    Nunca levanta: isto roda no `finally` de uma tarefa que pode estar
    encerrando por excecao, e uma falha na devolucao do lease nao pode
    substituir a causa real do desfecho. O lease nao devolvido expira
    sozinho — e essa e a diferenca entre lease e cadeado.

    Returns:
        True se ESTA chamada liberou.
    """
    if not token:
        return False
    try:
        linhas = (
            db.query(RevisaoSCORM)
            .filter(
                RevisaoSCORM.id == revisao_id,
                RevisaoSCORM.processamento_token == token,
            )
            .update(
                {
                    "processamento_token": None,
                    "processamento_expira_em": None,
                },
                synchronize_session=False,
            )
        )
        db.commit()
    except Exception:  # pragma: no cover - degradacao deliberada
        logger.exception(
            "Revisao %s: falha ao liberar o lease de execucao. Ele expira "
            "sozinho em ate %d s.", revisao_id, LEASE_SEGUNDOS,
        )
        return False

    if linhas:
        logger.info("Revisao %s: lease de execucao liberado.", revisao_id)
        return True
    logger.warning(
        "Revisao %s: lease ja nao pertencia a esta execucao ao liberar "
        "(expirou e foi tomado por outra). Nada foi alterado.", revisao_id,
    )
    return False
