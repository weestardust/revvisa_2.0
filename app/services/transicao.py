"""
services/transicao.py
=====================

Ponto UNICO de escrita do status de uma revisao (M17, 2026-08-15).

Por que existir: ate o M17, `_atualizar_status` (worker), o endpoint de
cancelamento, o watchdog de abandono e os dois uploads atribuiam
`revisao.status` e commitavam SEM olhar o estado atual. Duas consequencias
reais, conferidas no codigo: o worker que terminava DEPOIS de um cancelamento
sobrescrevia a `Falha` com `Concluido` (o pedido de cancelar vive no Redis,
com TTL de 6 h — um restart do Redis o apaga e o worker nunca fica sabendo), e
a `Falha` gravada pelo watchdog de abandono era igualmente sobrescrita por uma
conclusao atrasada.

A regra: **estado terminal nao regride.** Reafirmar o MESMO estado terminal e
permitido — e idempotente, e e como o desfecho do cancelamento grava o motivo
sobre a `Falha` que o endpoint ja escreveu. Qualquer outra escrita sobre um
terminal e recusada, e o conflito vira LOG, nao excecao: quem perdeu a corrida
nao tem o que fazer alem de saber que perdeu, e uma excecao aqui derrubaria
justamente o `finally` de limpeza de quem chegou atrasado.

A UNICA transicao legitima PARA FORA de um terminal e a reivindicacao do M14
(`Concluido`/`Concluido Parcial` -> `Aplicando Ajustes`, pedida pelo usuario
no endpoint de aplicar). Ela NAO passa por aqui de proposito: e um UPDATE
condicional proprio, com semantica propria (quem afeta 0 linhas recebe 409) e
com arnes proprio (a §8 do `testar_e2e`, dez requisicoes concorrentes) —
rotea-la por este modulo nao acrescentaria protecao, so acoplaria os dois
desenhos.

Por que UPDATE condicional e nao ler-e-escrever: `with_for_update` e ignorado
em silencio no SQLite, e ler antes de escrever deixa aberta exatamente a
janela que o M17 fecha. O rowcount decide quem escreveu — a mesma tecnica que
o M14 provou no endpoint de aplicar.
"""

import logging

from sqlalchemy import or_
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.db.models import RevisaoSCORM, StatusRevisao

logger = logging.getLogger(__name__)

# Os tres desfechos de uma revisao. Daqui ninguem sai — exceto pela
# reivindicacao do M14, que e deliberada, pedida pelo usuario e nao passa por
# este modulo (ver docstring).
ESTADOS_TERMINAIS = frozenset(
    {
        StatusRevisao.CONCLUIDO,
        StatusRevisao.CONCLUIDO_PARCIAL,
        StatusRevisao.FALHA,
    }
)


def transicionar(
    db: Session,
    revisao: RevisaoSCORM,
    novo: StatusRevisao,
    *,
    valores: dict | None = None,
    apenas_de=None,
) -> bool:
    """
    Escreve `status = novo` de forma condicional e atomica. Commita aqui.

    Args:
        db: sessao ativa. O commit acontece nesta funcao — a transicao e a
            unidade de trabalho, e deixa-la pendente permitiria a um commit
            posterior gravar outra coisa junto.
        revisao: o objeto ORM. Usado pelo `id` no filtro e SINCRONIZADO em
            memoria depois da escrita: a sessao do app nao expira no commit
            (`expire_on_commit=False`), e sem a sincronizacao quem lesse
            `revisao.status` em seguida veria o valor anterior.
        novo: o status desejado.
        valores: colunas extras gravadas NA MESMA escrita condicional, por
            nome (ex.: `{"erro": ...}`). Transicao recusada nao grava nada
            disto — o motivo de um desfecho que perdeu a corrida descreveria
            um desfecho que nao aconteceu.
        apenas_de: colecao de estados de ORIGEM aceitos (a arma do watchdog e
            do cancelamento, que so podem encerrar o que ainda anda). `None`
            usa a regra padrao do M17: qualquer nao-terminal, ou o proprio
            `novo` (reafirmacao idempotente).

    Returns:
        True se ESTA chamada escreveu; False se a transicao foi recusada.
        O conflito ja esta no log quando devolve False.
    """
    if apenas_de is not None:
        condicao_origem = RevisaoSCORM.status.in_(tuple(apenas_de))
    else:
        condicao_origem = or_(
            RevisaoSCORM.status.notin_(tuple(ESTADOS_TERMINAIS)),
            RevisaoSCORM.status == novo,
        )

    atualizacao: dict = {"status": novo}
    if valores:
        atualizacao.update(valores)

    linhas = (
        db.query(RevisaoSCORM)
        .filter(RevisaoSCORM.id == revisao.id, condicao_origem)
        .update(atualizacao, synchronize_session=False)
    )
    db.commit()

    if linhas:
        # `synchronize_session=False` + `expire_on_commit=False`: o objeto em
        # memoria ficou para tras. `set_committed_value` o sincroniza SEM
        # marcar sujeira (atributo sujo seria re-gravado, incondicionalmente,
        # no proximo commit de quem chamou — o oposto deste modulo) e SEM
        # emitir SQL — `expire()` dispararia um lazy-load no proximo leitor,
        # e esse leitor pode ser outra thread da MESMA sessao (o defeito
        # intermitente que o arnes do M14 levou tres diagnosticos para achar).
        set_committed_value(revisao, "status", novo)
        for coluna, valor in (valores or {}).items():
            set_committed_value(revisao, coluna, valor)
        logger.info("Revisao %s -> status '%s'", revisao.id, novo.value)
        return True

    atual = (
        db.query(RevisaoSCORM.status)
        .filter(RevisaoSCORM.id == revisao.id)
        .scalar()
    )
    if atual is not None:
        set_committed_value(revisao, "status", atual)
    logger.warning(
        "Revisao %s: transicao de status para '%s' RECUSADA — status atual "
        "'%s' (M17: estado terminal nao regride; quem perdeu a corrida fica "
        "sabendo por este log, nao por excecao).",
        revisao.id,
        novo.value,
        atual.value if atual is not None else "inexistente",
    )
    return False
