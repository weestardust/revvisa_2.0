"""
Teto e alerta de custo de IA (P0.12, v1.1 secao 9 — risco "Custo de API").

O problema que este modulo resolve
----------------------------------
Ate 2026-07-29 o unico teto existente era `IA_MAX_LOTES`: protege UMA revisao
de virar centenas de chamadas, e nao protege nada alem disso. Nao havia teto
por periodo, nem alerta, nem sequer soma — tokens e custo so existiam no log
do worker, entao "quanto gastamos este mes" era uma pergunta respondida apenas
pelo painel do fornecedor.

Como funciona, em uma frase
---------------------------
Cada revisao grava seu consumo (tokens + custo estimado congelado); este
modulo soma o mes corrente por provedor, compara com o teto configurado e
decide entre seguir, avisar (80%) ou bloquear (100%).

Tres decisoes que o leitor precisa conhecer
-------------------------------------------
1. **Teto vazio = desligado.** Sem `IA_TETO_USD_<PROVEDOR>` definido, nada
   bloqueia e nada avisa. Um teto mal calibrado trava o trabalho da equipe
   inteira, e hoje nao existe historico de consumo mensal para calibrar.

2. **Isto NAO e o saldo do fornecedor.** E a nossa estimativa, somada do nosso
   lado. Ela evita o estouro por nossa conta; nao impede que o credito acabe
   por outro motivo (outra aplicacao usando a mesma chave, preco alterado pelo
   fornecedor, cobranca de um recurso que nao contabilizamos). Quando o credito
   real acaba, quem recusa e a API — e a revisao morre no meio, com o lote em
   curso ja pago. Bloquear antes existe justamente para trocar essa falha feia
   por uma recusa limpa no upload.

3. **Modelo sem preco configurado nao vira custo zero.** Vira `None`, contado
   a parte como "revisoes sem preco". Somar zero informaria uma conta menor do
   que a real — exatamente o tipo de numero que da confianca errada.

Precos
------
NAO ha tabela de precos embutida no codigo. Preco de API muda, e um numero
desatualizado escondido no fonte produziria estimativa errada com cara de
certa. A tabela vem de `IA_PRECOS_USD` (JSON), em dolares por MILHAO de
tokens — ver `.env.example` para o formato e onde conferir os valores atuais.
"""

from __future__ import annotations

import calendar
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import RevisaoSCORM

logger = logging.getLogger(__name__)

# Percentual do teto a partir do qual o sistema avisa sem bloquear.
LIMIAR_ALERTA: float = float(os.getenv("IA_TETO_ALERTA_PERCENTUAL", "80"))

# Estados possiveis da avaliacao de teto.
DESLIGADO = "desligado"
OK = "ok"
ALERTA = "alerta"
BLOQUEADO = "bloqueado"


@dataclass(frozen=True)
class Uso:
    """Tokens consumidos. Espelha o que os dois provedores reportam."""

    entrada: int = 0
    saida: int = 0
    cache_leitura: int = 0
    cache_escrita: int = 0

    def somado(self, outro: "Uso") -> "Uso":
        return Uso(
            entrada=self.entrada + outro.entrada,
            saida=self.saida + outro.saida,
            cache_leitura=self.cache_leitura + outro.cache_leitura,
            cache_escrita=self.cache_escrita + outro.cache_escrita,
        )

    @property
    def total(self) -> int:
        return self.entrada + self.saida + self.cache_leitura + self.cache_escrita


@dataclass(frozen=True)
class Avaliacao:
    """Resultado da comparacao consumo x teto de um provedor, no mes."""

    provedor: str
    teto_usd: float | None
    consumido_usd: float
    revisoes: int
    revisoes_sem_preco: int
    estado: str

    @property
    def percentual(self) -> float | None:
        if not self.teto_usd:
            return None
        return 100.0 * self.consumido_usd / self.teto_usd

    @property
    def restante_usd(self) -> float | None:
        if self.teto_usd is None:
            return None
        return max(0.0, self.teto_usd - self.consumido_usd)


def tabela_precos() -> dict[str, dict[str, float]]:
    """
    Precos por modelo, em US$ por MILHAO de tokens, vindos de `IA_PRECOS_USD`.

    Formato (chaves em portugues, para nao depender do vocabulario de nenhum
    fornecedor):

        {"claude-sonnet-5": {"entrada": 3, "saida": 15,
                             "cache_leitura": 0.3, "cache_escrita": 3.75}}

    JSON invalido nao derruba o sistema nem inventa preco: registra erro e
    devolve tabela vazia — o efeito e "sem preco configurado", que o resto do
    modulo ja trata com honestidade.
    """
    bruto = os.getenv("IA_PRECOS_USD", "").strip()
    if not bruto:
        return {}
    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        logger.error(
            "IA_PRECOS_USD nao e um JSON valido; o custo ficara sem estimativa. "
            "Confira o formato no .env.example."
        )
        return {}
    if not isinstance(dados, dict):
        logger.error("IA_PRECOS_USD precisa ser um objeto {modelo: {...}}.")
        return {}
    return dados


def calcular_custo(modelo: str | None, uso: Uso) -> float | None:
    """
    Custo estimado em US$ de um consumo, ou None se o modelo nao tem preco.

    None e um resultado legitimo e importante: ver decisao 3 no cabecalho.
    """
    if not modelo:
        return None
    precos = tabela_precos().get(modelo)
    if not precos:
        logger.warning(
            "Modelo '%s' sem preco em IA_PRECOS_USD: a revisao ficara sem custo "
            "estimado e sera contada a parte no painel.", modelo,
        )
        return None

    def por_milhao(campo: str, tokens: int) -> float:
        return (float(precos.get(campo, 0.0)) * tokens) / 1_000_000

    return (
        por_milhao("entrada", uso.entrada)
        + por_milhao("saida", uso.saida)
        + por_milhao("cache_leitura", uso.cache_leitura)
        + por_milhao("cache_escrita", uso.cache_escrita)
    )


def teto_do_provedor(provedor: str) -> float | None:
    """
    Teto mensal em US$ do provedor, de `IA_TETO_USD_<PROVEDOR>`.

    Vazio, zero ou invalido = desligado (None). Recusar por valor invalido
    seria pior: uma variavel mal digitada bloquearia todos os uploads.
    """
    bruto = os.getenv(f"IA_TETO_USD_{provedor.upper()}", "").strip()
    if not bruto:
        return None
    try:
        valor = float(bruto.replace(",", "."))
    except ValueError:
        logger.error(
            "IA_TETO_USD_%s='%s' nao e um numero; teto tratado como desligado.",
            provedor.upper(), bruto,
        )
        return None
    return valor if valor > 0 else None


def _inicio_do_mes(referencia: datetime) -> datetime:
    return referencia.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )


def _fim_do_mes(referencia: datetime) -> datetime:
    ultimo = calendar.monthrange(referencia.year, referencia.month)[1]
    return referencia.replace(
        day=ultimo, hour=23, minute=59, second=59, microsecond=999999
    )


def consumo_do_mes(
    db: Session, provedor: str, referencia: datetime | None = None
) -> tuple[float, int, int]:
    """
    Soma o custo estimado do provedor no mes de `referencia`.

    O recorte e por `data_criacao` da revisao — a data que o usuario reconhece
    ("as revisoes de julho"), e a unica presente em toda linha, inclusive nas
    que falharam.

    Returns:
        (custo_usd, revisoes_com_custo, revisoes_sem_preco)
    """
    referencia = referencia or datetime.now(timezone.utc)
    inicio, fim = _inicio_do_mes(referencia), _fim_do_mes(referencia)

    filtro = (
        RevisaoSCORM.ia_provedor == provedor,
        RevisaoSCORM.data_criacao >= inicio,
        RevisaoSCORM.data_criacao <= fim,
    )

    custo, com_custo = db.execute(
        select(
            func.coalesce(func.sum(RevisaoSCORM.ia_custo_usd), 0.0),
            func.count(RevisaoSCORM.id),
        ).where(*filtro, RevisaoSCORM.ia_custo_usd.isnot(None))
    ).one()

    # Revisoes que consumiram IA mas cujo modelo nao tinha preco configurado.
    # Contadas a parte para o painel poder dizer "a conta esta incompleta".
    sem_preco = db.execute(
        select(func.count(RevisaoSCORM.id)).where(
            *filtro,
            RevisaoSCORM.ia_custo_usd.is_(None),
            RevisaoSCORM.ia_tokens_entrada.isnot(None),
        )
    ).scalar_one()

    return float(custo or 0.0), int(com_custo), int(sem_preco)


def avaliar(
    db: Session, provedor: str, referencia: datetime | None = None
) -> Avaliacao:
    """Compara o consumo do mes com o teto e classifica o estado."""
    teto = teto_do_provedor(provedor)
    custo, revisoes, sem_preco = consumo_do_mes(db, provedor, referencia)

    if teto is None:
        estado = DESLIGADO
    elif custo >= teto:
        estado = BLOQUEADO
    elif custo >= teto * (LIMIAR_ALERTA / 100.0):
        estado = ALERTA
    else:
        estado = OK

    return Avaliacao(
        provedor=provedor,
        teto_usd=teto,
        consumido_usd=custo,
        revisoes=revisoes,
        revisoes_sem_preco=sem_preco,
        estado=estado,
    )


def avaliar_todos(
    db: Session, referencia: datetime | None = None
) -> list[Avaliacao]:
    """
    Avaliacao de todos os provedores conhecidos — o que o painel mostra.

    Inclui provedores sem consumo: "o Gemini nao gastou nada este mes" e uma
    informacao, e o painel que so mostra quem gastou nao permite conferir isso.
    """
    from app.services.ia import MODELOS_PADRAO

    return [avaliar(db, nome, referencia) for nome in sorted(MODELOS_PADRAO)]


def garantir_dentro_do_teto(db: Session, usuario=None) -> Avaliacao:
    """
    Recusa o upload quando o teto do provedor ATIVO ja foi atingido no mes.

    Chamada no mesmo ponto e com o mesmo padrao do limite de revisoes
    simultaneas: **antes de gravar o arquivo**, com 429 e mensagem que diz o
    que aconteceu e o que fazer. O motivo de bloquear em vez de so avisar esta
    no cabecalho deste modulo (decisao 2): sem bloqueio, quem corta e o
    fornecedor, no meio de uma revisao, com o lote em curso ja pago.

    Nao bloqueia nada se o teto nao estiver configurado.

    Raises:
        HTTPException 429: teto do mes atingido.
    """
    from fastapi import HTTPException, status

    from app.services.ia import provedor_configurado

    provedor = provedor_configurado()
    avaliacao = avaliar(db, provedor)

    if avaliacao.estado == BLOQUEADO:
        logger.error(
            "Upload recusado: teto de custo de IA atingido (%s: US$ %.2f de "
            "US$ %.2f no mes).",
            provedor, avaliacao.consumido_usd, avaliacao.teto_usd or 0.0,
        )
        if usuario is not None:
            from app.db.models import AcaoAuditoria
            from app.services import auditoria

            auditoria.registrar(
                db, usuario, AcaoAuditoria.UPLOAD, f"provedor:{provedor}",
                detalhe=(
                    f"upload recusado — teto de custo atingido: "
                    f"US$ {avaliacao.consumido_usd:.2f} de "
                    f"US$ {avaliacao.teto_usd:.2f}"
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"O teto de custo de IA do mes foi atingido "
                f"(US$ {avaliacao.consumido_usd:.2f} de US$ "
                f"{avaliacao.teto_usd:.2f}, provedor {provedor}). "
                "Fale com o administrador para revisar o limite."
            ),
        )

    if avaliacao.estado == ALERTA:
        # Aviso, nao bloqueio: o upload segue. A faixa na tela do Admin e o
        # canal que alguem ve sem procurar; o log de auditoria e o que guarda
        # rastro. E-mail entra quando o P1.8 (SMTP) existir.
        logger.warning(
            "Consumo de IA em %.0f%% do teto do mes (%s: US$ %.2f de US$ %.2f).",
            avaliacao.percentual or 0.0, provedor,
            avaliacao.consumido_usd, avaliacao.teto_usd or 0.0,
        )

    return avaliacao


def registrar_consumo(
    revisao: RevisaoSCORM, provedor: str, modelo: str, uso: Uso
) -> float | None:
    """
    SOMA o consumo desta etapa ao da revisao e devolve o custo DA ETAPA.

    O custo e CONGELADO aqui, e nao recalculado na leitura, pela mesma razao do
    `regras_snapshot` (RF-041): preco de tabela muda, e recalcular depois faria
    o historico de custo mudar sozinho — uma revisao de marco passaria a
    "custar" o preco de setembro. Nao comita: quem chama decide a transacao.

    POR QUE SOMA, e nao atribui (corrigido em 2026-08-02)
    -----------------------------------------------------
    Ate aqui esta funcao fazia `revisao.ia_tokens_entrada = uso.entrada`. Isso
    estava certo enquanto havia UMA chamada de IA por revisao. Hoje ha ate
    tres — revisao de texto, analise visual e parecer andragogico — e cada uma
    chama isto no seu proprio `finally`. Resultado: **o banco guardava so a
    ultima**, que costuma ser a menor.

    Medido na revisao #40 (2026-08-02), com as tres etapas ligadas:

        texto   106.046 tokens  US$ 0,5149
        visual   46.203 tokens  US$ 0,1730
        parecer  17.518 tokens  US$ 0,0625   <- era so este que ficava gravado

    A revisao custou **US$ 0,75** e o banco dizia **US$ 0,06**, doze vezes
    menos. E o numero que o teto mensal (P0.12/OPS-1) soma para decidir se
    bloqueia o proximo upload — ou seja, o mecanismo que existe para impedir
    estouro de custo estava subestimando o gasto em uma ordem de grandeza,
    **em silencio e sem nada quebrar**.

    Somar tambem e o comportamento certo quando o Celery reentrega a tarefa
    (achado W.1): as duas execucoes gastaram dinheiro de verdade.

    Limite declarado: `ia_provedor` e `ia_modelo` guardam a PRIMEIRA etapa (a
    revisao de texto, que e a maior e a que o historico de medicao compara).
    Se um dia as etapas usarem provedores diferentes, o custo somado continua
    correto — cada parcela e calculada com o preco do proprio modelo —, mas a
    atribuicao por provedor no painel ficara toda no primeiro. Hoje isso nao
    acontece: `IA_VISUAL_PROVEDOR` e `IA_GUIA_PROVEDOR` caem no provedor de
    texto quando nao configurados.
    """
    # Primeira etapa define o provedor/modelo de referencia da revisao.
    if not revisao.ia_provedor:
        revisao.ia_provedor = provedor
        revisao.ia_modelo = modelo
    elif revisao.ia_modelo != modelo:
        logger.info(
            "Revisao %s: etapa em modelo diferente (%s vs %s registrado). O "
            "custo somado usa o preco de cada um; o painel atribui tudo ao "
            "primeiro.", revisao.id, modelo, revisao.ia_modelo,
        )

    revisao.ia_tokens_entrada = (revisao.ia_tokens_entrada or 0) + uso.entrada
    revisao.ia_tokens_saida = (revisao.ia_tokens_saida or 0) + uso.saida
    revisao.ia_tokens_cache_leitura = (
        revisao.ia_tokens_cache_leitura or 0
    ) + uso.cache_leitura
    revisao.ia_tokens_cache_escrita = (
        revisao.ia_tokens_cache_escrita or 0
    ) + uso.cache_escrita

    custo_da_etapa = calcular_custo(modelo, uso)
    if custo_da_etapa is not None:
        revisao.ia_custo_usd = (revisao.ia_custo_usd or 0.0) + custo_da_etapa
    return custo_da_etapa
