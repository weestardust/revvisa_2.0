"""
services/auditoria.py
=====================

Registro da trilha de auditoria (RNF-012, retencao de 180 dias).

Ponto UNICO de gravacao. Os endpoints chamam apenas `registrar()`, sem saber
como o dado e persistido — foi assim que a migracao de "log em arquivo" para
"tabela no banco" nao exigiu tocar em nenhum endpoint.

Decisao importante: uma falha ao auditar NUNCA derruba a operacao do usuario.
Se a gravacao da trilha falhar, o evento vai para o log da aplicacao e a
requisicao segue. O contrario — perder o trabalho do revisor porque a
auditoria falhou — seria pior.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import AcaoAuditoria, LogAuditoria, Usuario

logger = logging.getLogger(__name__)

# RNF-012: logs de auditoria retidos por 180 dias.
RETENCAO_DIAS = 180


def origem_da_requisicao(request) -> str | None:
    """
    O endereco de quem chamou, ou `None` quando nao da para saber.

    `None` e um resultado legitimo: chamada interna (worker, script) nao tem
    origem HTTP, e gravar "desconhecido" ali seria transformar ausencia em
    afirmacao. Nunca levanta — a trilha nao pode derrubar a operacao que ela
    descreve.

    RESSALVA que precisa acompanhar o campo: atras de proxy sem
    `--proxy-headers`, `request.client` e o PROXY. O valor gravado passa a ser
    verdadeiro sobre a rede e inutil sobre o usuario.
    """
    try:
        cliente = getattr(request, "client", None)
        return getattr(cliente, "host", None) if cliente else None
    except Exception:  # pragma: no cover - degradacao deliberada
        return None


def registrar(
    db: Session,
    usuario: Usuario,
    acao: AcaoAuditoria,
    recurso: str,
    detalhe: str | None = None,
    request=None,
) -> None:
    """
    Grava um evento auditavel.

    Args:
        recurso: no formato "tipo:id" (ex.: "revisao:42").
        detalhe: contexto livre (ex.: "status Pendente -> Aceito").
        request: a requisicao HTTP, quando houver. So dela sai o IP de
            origem; o id de correlacao vem do contexto de log, que o
            middleware ja preenche em toda chamada.

    **O detalhe nao carrega conteudo do curso** (P0.4, 2026-09-01). Esta
    tabela vive 180 dias e a revisao que a originou expira em 24 h em
    producao: copiar trecho para ca fazia o material sobreviver ao proprio
    material. E o `logger.info` abaixo espelha o detalhe, entao qualquer texto
    posto ali sai tambem por um caminho sem retencao nenhuma.
    """
    from app.core import log as svc_log

    try:
        db.add(
            LogAuditoria(
                usuario_id=usuario.id,
                usuario_email=usuario.email,
                acao=acao,
                recurso=recurso[:128],
                detalhe=detalhe,
                origem_ip=(origem_da_requisicao(request) or None),
                requisicao_id=(svc_log.contexto_atual().get("req") or None),
            )
        )
        db.commit()
    except Exception:  # pragma: no cover - a auditoria nao pode quebrar o fluxo
        logger.exception(
            "Falha ao gravar auditoria: usuario=%s acao=%s recurso=%s",
            usuario.email, acao.value, recurso,
        )
        db.rollback()

    # Espelha no log da aplicacao: util em producao para correlacionar com
    # requisicoes HTTP e para nao perder o evento se o banco recusar.
    logger.info(
        "AUDITORIA usuario=%s(%s) acao=%s recurso=%s origem=%s %s",
        usuario.id, usuario.email, acao.value, recurso,
        origem_da_requisicao(request) or "-", detalhe or "",
    )


def limpar_expirados(db: Session, aplicar: bool = False) -> int:
    """
    Remove registros com mais de 180 dias (RNF-012).

    Returns:
        Quantidade de registros afetados (ou que seriam afetados em simulacao).
    """
    limite = datetime.now(timezone.utc) - timedelta(days=RETENCAO_DIAS)
    if not aplicar:
        return (
            db.query(LogAuditoria).filter(LogAuditoria.data_evento < limite).count()
        )
    resultado = db.execute(
        delete(LogAuditoria).where(LogAuditoria.data_evento < limite)
    )
    db.commit()
    return resultado.rowcount or 0
