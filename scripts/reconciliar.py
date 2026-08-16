"""
scripts/reconciliar.py
======================

Varredura operacional do reconciliador (M15) — cobre a revisao que NINGUEM
esta olhando na tela.

    python -m scripts.reconciliar             # relatorio: o que seria feito
    python -m scripts.reconciliar --aplicar   # executa

Por que existir alem do watchdog: o watchdog roda dentro do `GET /status`,
ou seja, so quando alguem faz polling daquela revisao. Quem fechou a aba
depois do upload deixa a revisao presa sem tratamento ate abrir a tela de
novo. Esta varredura passa por TODAS as revisoes em estado nao-terminal e
aplica exatamente o mesmo tratamento do watchdog — a mesma funcao, nao uma
copia: duas implementacoes da mesma pergunta divergem em silencio.

O modo relatorio e o padrao pela mesma regra do `limpeza.py` (M12): processo
automatico que mexe em estado de revisao roda primeiro dizendo o que faria.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.api.routers.revisoes import (  # noqa: E402
    MINUTOS_ABANDONO,
    _ESTADOS_EM_ANDAMENTO,
    _encerrar_se_abandonada,
    _silencio_segundos,
)
from app.db.database import SessionLocal  # noqa: E402
from app.db.models import RevisaoSCORM, StatusRevisao  # noqa: E402
from app.services import reconciliador as svc_reconciliador  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reconcilia revisoes presas em estado nao-terminal (M15)."
    )
    parser.add_argument(
        "--aplicar", action="store_true",
        help="executa o tratamento (sem esta flag, so relata o que faria)",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        presas = (
            db.query(RevisaoSCORM)
            .filter(RevisaoSCORM.status.in_(tuple(_ESTADOS_EM_ANDAMENTO)))
            .order_by(RevisaoSCORM.id)
            .all()
        )
        print(f"{len(presas)} revisao(oes) em estado nao-terminal.")
        tratadas = 0
        for revisao in presas:
            silencio, fonte = _silencio_segundos(revisao)
            if silencio is None:
                print(f"  #{revisao.id} [{revisao.status.value}] sem como "
                      "medir o silencio — nada a fazer.")
                continue
            minutos = int(silencio // 60)
            if silencio < MINUTOS_ABANDONO * 60:
                print(f"  #{revisao.id} [{revisao.status.value}] "
                      f"{minutos} min ({fonte}) — dentro do limiar de "
                      f"{MINUTOS_ABANDONO} min, nada a fazer.")
                continue

            if not args.aplicar:
                if revisao.status is StatusRevisao.PENDENTE:
                    marcador = svc_reconciliador._marcador(db, revisao.id)
                    acao = ("encerraria (ja re-enfileirada antes)"
                            if marcador is not None
                            else "RE-ENFILEIRARIA (uma vez)")
                else:
                    acao = "encerraria como Falha por abandono"
                print(f"  #{revisao.id} [{revisao.status.value}] "
                      f"{minutos} min ({fonte}) — {acao}.")
                tratadas += 1
                continue

            # O MESMO tratamento do watchdog do /status, pela mesma funcao.
            encerrou = _encerrar_se_abandonada(db, revisao)
            db.refresh(revisao)
            desfecho = (
                f"encerrada como {revisao.status.value}" if encerrou
                else f"segue {revisao.status.value} (re-enfileirada ou "
                     "aguardando a retentativa)"
            )
            print(f"  #{revisao.id}: {desfecho}.")
            tratadas += 1

        if not args.aplicar and tratadas:
            print(f"\n{tratadas} revisao(oes) seriam tratadas. "
                  "Rode com --aplicar para executar.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
