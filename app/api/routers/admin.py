"""
routers/admin.py
================

Endpoints restritos ao AdminGlobal. Hoje: visao de custo de IA (P0.12).

Por que somente leitura
-----------------------
O teto e a tabela de precos sao configuracao de AMBIENTE, nao de cliente —
restricao registrada com o RF-052 (v1.7 §3.3): configuracao por cliente
multiplicaria a matriz de teste e ampliaria a superficie de vazamento. Editar
esses valores pela tela e assunto do P1.6 (CRUD administrativo), junto com o
resto do cadastro.

O que este painel deliberadamente NAO e
---------------------------------------
Nao e o saldo da conta do fornecedor. E a soma das nossas estimativas, e a
resposta pode divergir da fatura — se divergir, a fatura esta certa. O texto
que a tela exibe diz isso, porque um numero de dinheiro sem essa ressalva vira
"saldo" na cabeca de quem le.
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin
from app.db.database import get_db
from app.db.models import RevisaoSCORM, Usuario
from app.services import custos

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["Administracao"])


class ProvedorCusto(BaseModel):
    provedor: str
    ativo: bool
    teto_usd: float | None
    consumido_usd: float
    restante_usd: float | None
    percentual: float | None
    revisoes: int
    revisoes_sem_preco: int
    estado: str


class RevisaoCusto(BaseModel):
    id: int
    arquivo: str
    data: datetime
    provedor: str | None
    modelo: str | None
    tokens: int | None
    custo_usd: float | None


class PainelCustos(BaseModel):
    mes: str
    provedor_ativo: str
    limiar_alerta: float
    precos_configurados: int
    provedores: list[ProvedorCusto]
    ultimas_revisoes: list[RevisaoCusto]
    aviso: str


@router.get("/custos", response_model=PainelCustos)
def painel_custos(
    db: Session = Depends(get_db),
    _admin: Usuario = Depends(get_current_admin),
) -> PainelCustos:
    """
    Consumo de IA do mes corrente, por provedor, com o teto configurado.

    Restrito ao AdminGlobal: custo agregado da operacao nao e informacao de
    revisor, e o painel mostra nomes de arquivo de todos os clientes.
    """
    from app.services.ia import provedor_configurado

    agora = datetime.now(timezone.utc)
    ativo = provedor_configurado()

    avaliacoes = custos.avaliar_todos(db, agora)

    # As ultimas revisoes COM consumo medido. As anteriores ao P0.12 tem tudo
    # nulo e sairiam como linhas vazias, sugerindo custo zero onde ha apenas
    # ausencia de medicao.
    linhas = db.execute(
        select(RevisaoSCORM)
        .where(RevisaoSCORM.ia_provedor.isnot(None))
        .order_by(desc(RevisaoSCORM.data_criacao))
        .limit(20)
    ).scalars().all()

    def tokens_de(r: RevisaoSCORM) -> int | None:
        partes = [
            r.ia_tokens_entrada, r.ia_tokens_saida,
            r.ia_tokens_cache_leitura, r.ia_tokens_cache_escrita,
        ]
        return sum(p or 0 for p in partes) if any(p is not None for p in partes) else None

    return PainelCustos(
        mes=agora.strftime("%Y-%m"),
        provedor_ativo=ativo,
        limiar_alerta=custos.LIMIAR_ALERTA,
        precos_configurados=len(custos.tabela_precos()),
        provedores=[
            ProvedorCusto(
                provedor=a.provedor,
                ativo=a.provedor == ativo,
                teto_usd=a.teto_usd,
                consumido_usd=round(a.consumido_usd, 4),
                restante_usd=None if a.restante_usd is None else round(a.restante_usd, 4),
                percentual=None if a.percentual is None else round(a.percentual, 1),
                revisoes=a.revisoes,
                revisoes_sem_preco=a.revisoes_sem_preco,
                estado=a.estado,
            )
            for a in avaliacoes
        ],
        ultimas_revisoes=[
            RevisaoCusto(
                id=r.id,
                arquivo=r.nome_arquivo_original,
                data=r.data_criacao,
                provedor=r.ia_provedor,
                modelo=r.ia_modelo,
                tokens=tokens_de(r),
                custo_usd=None if r.ia_custo_usd is None else round(r.ia_custo_usd, 4),
            )
            for r in linhas
        ],
        aviso=(
            "Estimativa calculada a partir dos tokens registrados e da tabela de "
            "precos configurada — nao e o saldo da conta do fornecedor. Se "
            "divergir da fatura, a fatura esta correta."
        ),
    )
