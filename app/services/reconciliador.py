"""
services/reconciliador.py
=========================

Reconciliador da publicacao (M15, 2026-08-15).

O buraco que ele fecha: a ordem nos tres pontos que enfileiram e
commit -> `.delay()`. Os dois uploads ja tratam o `.delay()` que FALHA
(revisao vira `Falha`, arquivo removido, 503) — o residuo real e o processo
web morrer ENTRE o commit e a publicacao: a revisao fica `Pendente` sem
nenhuma tarefa na fila, e o watchdog dos 45 minutos a encerrava mandando o
usuario enviar o arquivo de novo, quando o arquivo esta integro e bastaria
re-enfileirar.

**Outbox transacional foi avaliado e recusado por desproporcao** (decisao
registrada no plano de producao): na escala atual, este reconciliador entrega
a mesma garantia com um decimo do codigo.

O desenho, em tres regras:

1. **Re-enfileira UMA vez.** O marcador e a primeira utilizacao real do
   `AcaoAuditoria.REVISAO_REPROCESSAR` — no enum desde julho com zero
   chamadores (achado FEAT-13). A auditoria e a memoria DURAVEL: sobrevive a
   restart de Redis e de processo, e fica visivel para quem investigar depois.
2. **A reivindicacao e ATOMICA**: `INSERT ... SELECT ... WHERE NOT EXISTS`,
   decidida pelo rowcount — mesma familia do M14/M17. Escrever o marcador
   ANTES de enfileirar e deliberado: se o processo morrer entre os dois, a
   proxima passada ve o marcador e encerra como `Falha` explicada, em vez de
   re-enfileirar de novo (duas tarefas para a mesma revisao e a corrida de
   pasta compartilhada que o M14 fechou no `aplicar`).
   No SQLite o escritor unico serializa e o NOT EXISTS e a prova inteira; no
   Postgres (M3) ha janela teorica entre transacoes READ COMMITTED — fecha-la
   exige indice unico parcial, anotado para o corte. O dano da janela, depois
   do M17, e uma mensagem duplicada na fila cujo segundo processamento morre
   no primeiro checkpoint (worker unico a serializa; com o M2 — concorrencia
   real — revisitar).
3. **A segunda janela encerra com a causa escrita.** Marcador mais velho que
   `MINUTOS_RETENTATIVA` sem a revisao sair de `Pendente` = a retentativa
   tambem nao foi consumida; ai sim `Falha`, dizendo que a re-tentativa ja
   aconteceu — mandar "envie de novo" sem dizer isso faria o usuario pagar
   upload por um problema de fila.

Quem chama: o watchdog do `/status` (ramo `Pendente` de
`_encerrar_se_abandonada`) e o comando operacional `scripts/reconciliar.py` —
que cobre a revisao que ninguem esta consultando na tela.
"""

import logging
import os
from datetime import datetime, timezone

from sqlalchemy import literal, select
from sqlalchemy.orm import Session

from app.db.models import (
    AcaoAuditoria,
    LogAuditoria,
    RevisaoSCORM,
    StatusRevisao,
)
from app.services import transicao as svc_transicao

logger = logging.getLogger(__name__)

# Janela da retentativa: quanto tempo depois do re-enfileiramento a revisao
# ainda em `Pendente` e declarada perdida. A MESMA variavel do watchdog de
# abandono, de proposito: sao duas voltas do mesmo relogio, e dois numeros
# divergiriam em silencio.
MINUTOS_RETENTATIVA = int(os.getenv("REVISAO_MINUTOS_ABANDONO", "45"))

# Quem assina o marcador na trilha de auditoria. A coluna `usuario_id` aceita
# nulo por desenho (SET NULL na exclusao de usuario); o e-mail e obrigatorio e
# este nome diz exatamente quem agiu — nenhuma pessoa.
_ASSINATURA = "sistema (reconciliador)"


def _recurso(revisao_id: int) -> str:
    return f"revisao:{revisao_id}"


def _marcador(db: Session, revisao_id: int) -> LogAuditoria | None:
    """O re-enfileiramento anterior desta revisao, se houve."""
    return (
        db.query(LogAuditoria)
        .filter(
            LogAuditoria.acao == AcaoAuditoria.REVISAO_REPROCESSAR,
            LogAuditoria.recurso == _recurso(revisao_id),
        )
        .order_by(LogAuditoria.id.desc())
        .first()
    )


def _reivindicar(db: Session, revisao_id: int, detalhe: str) -> bool:
    """
    Grava o marcador SE ele ainda nao existe — atomicamente.

    `INSERT ... SELECT ... WHERE NOT EXISTS` numa unica instrucao: quem
    inseriu 1 linha reivindicou o re-enfileiramento; quem inseriu 0 chegou
    depois. Checar-e-inserir em duas instrucoes deixaria dois pollings
    concorrentes do `/status` enfileirarem a mesma revisao duas vezes.
    """
    ja_existe = (
        select(LogAuditoria.id)
        .where(
            LogAuditoria.acao == AcaoAuditoria.REVISAO_REPROCESSAR,
            LogAuditoria.recurso == literal(_recurso(revisao_id)),
        )
        .exists()
    )
    tabela = LogAuditoria.__table__
    origem = select(
        literal(_ASSINATURA, type_=tabela.c.usuario_email.type),
        # O valor legivel do enum, que e o que a coluna persiste
        # (`values_callable` em `_enum_col`).
        literal(
            AcaoAuditoria.REVISAO_REPROCESSAR.value, type_=tabela.c.acao.type
        ),
        literal(_recurso(revisao_id), type_=tabela.c.recurso.type),
        literal(detalhe, type_=tabela.c.detalhe.type),
    ).where(~ja_existe)
    stmt = tabela.insert().from_select(
        ["usuario_email", "acao", "recurso", "detalhe"], origem
    )
    # RETURNING, e nao rowcount (M3, capturado em 2026-08-16 no primeiro
    # Postgres de verdade): para INSERT..FROM SELECT o psycopg3 devolve
    # rowcount = -1, e `bool(-1)` e True — o reconciliador acharia que
    # reivindicou DUAS vezes e enfileiraria em dobro, exatamente a corrida
    # que este INSERT existe para impedir. No SQLite o rowcount era 1/0 e o
    # defeito ficava invisivel. Contar as linhas DEVOLVIDAS e deterministico
    # nos dois motores.
    inseridos = db.execute(stmt.returning(tabela.c.id)).fetchall()
    db.commit()
    return len(inseridos) == 1


def _enfileirar_padrao(revisao_id: int) -> None:
    """
    Publica a tarefa de processamento — o mesmo `.delay()` do upload.

    Import adiado pelo mesmo motivo do endpoint de aplicar: os routers (e este
    servico, que eles importam) nao podem exigir o Celery carregado no import.
    """
    from app.worker.tasks import processar_scorm_task

    processar_scorm_task.delay(revisao_id)


def reconciliar_pendente(
    db: Session,
    revisao: RevisaoSCORM,
    minutos_sem_processar: int,
    enfileirar=None,
) -> bool:
    """
    Trata uma revisao `Pendente` silenciosa alem do limiar de abandono.

    Retorna o mesmo contrato do watchdog: True quando ENCERROU a revisao
    agora; False quando ela continua viva (re-enfileirada, ou aguardando a
    retentativa ainda dentro da janela).

    So `Pendente`, de proposito: e o unico estado em que nada foi gasto — a
    tarefa nunca chegou ao worker — e re-executar do zero e gratis. Um
    `Revisando IA` travado ja pagou lotes; para ele o encerramento do watchdog
    continua sendo o tratamento certo.
    """
    if enfileirar is None:
        enfileirar = _enfileirar_padrao

    marcador = _marcador(db, revisao.id)

    if marcador is None:
        detalhe = (
            f"re-enfileirada pelo reconciliador apos {minutos_sem_processar} "
            "min em Pendente sem sinal de processamento (M15)"
        )
        if not _reivindicar(db, revisao.id, detalhe):
            # Outra passada reivindicou entre a leitura e a escrita. Nada a
            # fazer: quem reivindicou enfileirou (ou vai encerrar na proxima
            # janela). Duplicar aqui e exatamente o que o rowcount impede.
            logger.info(
                "Revisao %s: reconciliacao ja reivindicada por outra passada.",
                revisao.id,
            )
            return False
        try:
            enfileirar(revisao.id)
        except Exception:
            # Fila indisponivel. O marcador FICA — a proxima passada nao deve
            # re-enfileirar de novo — e a revisao encerra ja, com a causa: a
            # espera de mais uma janela nao consertaria um broker fora do ar.
            logger.exception(
                "Revisao %s: fila indisponivel ao re-enfileirar; encerrando.",
                revisao.id,
            )
            return svc_transicao.transicionar(
                db, revisao, StatusRevisao.FALHA,
                valores={"erro": (
                    f"A revisao ficou {minutos_sem_processar} minutos na fila "
                    "sem ser processada e o re-enfileiramento falhou (fila "
                    "indisponivel). Verifique o Redis e o worker e envie o "
                    "arquivo de novo."
                )},
                apenas_de=(StatusRevisao.PENDENTE,),
            )
        logger.warning(
            "Revisao %s: re-enfileirada pelo reconciliador apos %d min em "
            "Pendente (M15). Se nao for consumida em %d min, sera encerrada.",
            revisao.id, minutos_sem_processar, MINUTOS_RETENTATIVA,
        )
        return False

    # Ja houve retentativa: decide pela IDADE DO MARCADOR, nao pelo silencio
    # total — senao o polling seguinte (3 s depois do re-enfileiramento)
    # encerraria a revisao que acabou de ganhar uma nova chance.
    quando = marcador.data_evento
    if quando is not None and quando.tzinfo is None:
        # SQLite devolve datetime sem fuso; normaliza para comparar.
        quando = quando.replace(tzinfo=timezone.utc)
    idade_min = (
        (datetime.now(timezone.utc) - quando).total_seconds() / 60
        if quando is not None else float("inf")
    )
    if idade_min < MINUTOS_RETENTATIVA:
        return False

    encerrou = svc_transicao.transicionar(
        db, revisao, StatusRevisao.FALHA,
        valores={"erro": (
            f"A revisao foi re-enfileirada pelo sistema ha "
            f"{int(idade_min)} minutos e mesmo assim nao foi processada. "
            "A causa mais comum e o worker nao estar em execucao — rode "
            "iniciar-worker.bat e envie o arquivo de novo."
        )},
        apenas_de=(StatusRevisao.PENDENTE,),
    )
    if encerrou:
        logger.warning(
            "Revisao %s: encerrada pelo reconciliador — re-enfileirada ha "
            "%d min e nunca consumida.", revisao.id, int(idade_min),
        )
    return encerrou
