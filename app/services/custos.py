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
    Quando as etapas usam provedores diferentes, o custo somado continua
    correto — cada parcela e calculada com o preco do proprio modelo —, mas a
    atribuicao por provedor fica toda no primeiro, e `consumo_do_mes` agrega
    justamente por essa coluna: o teto de um provedor passa a contar o gasto
    dos outros, e o deles conta zero.

    **Correcao de 2026-09-08.** Este paragrafo terminava com *"hoje isso nao
    acontece: `IA_VISUAL_PROVEDOR` e `IA_GUIA_PROVEDOR` caem no provedor de
    texto quando nao configurados"*. A frase era verdadeira quando foi escrita
    (2026-08-02) e envelheceu no CFG-1 (2026-08-06), que poe a escolha por
    tipo no BANCO: uma linha em `configuracoes_ia` produz o cenario sem
    ninguem tocar no `.env`, pela tela que o Admin usa. O cenario passou a ser
    CONFERIDO em `conferir_provedor_unico`, no fim deste modulo.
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

# ---------------------------------------------------------------------------
# Pior caso de UMA revisao (P1.2, 2026-08-28)
# ---------------------------------------------------------------------------
# O teto deste modulo e MENSAL e por provedor. Ele responde "quanto ja
# gastamos" e nao responde "quanto UMA revisao pode custar" — e as duas
# perguntas se separaram em 2026-08-28, quando a revisao de texto passou a
# fazer duas passadas: o pior caso por revisao DOBROU e nada no sistema
# refletia isso.
#
# Por que isso importa mesmo havendo teto mensal: o teto mensal so age DEPOIS.
# Ele bloqueia o proximo upload quando o mes ja estourou; nao impede que uma
# unica revisao, com uma configuracao infeliz, consuma o mes inteiro de uma
# vez. Um `IA_MAX_LOTES=400` com tres passadas e analise visual ligada faz
# exatamente isso, e hoje nada avisa antes.
#
# O QUE ESTE CALCULO NAO E, e a distincao esta na saida para quem le:
#
#   - nao e cobranca, nem previsao do que a revisao VAI custar. E um TETO:
#     "com esta configuracao, nenhuma revisao passa de X". A revisao tipica
#     medida custa uma fracao disso, porque quase nenhum material enche todos
#     os lotes permitidos;
#   - nao substitui o teto mensal. Os dois medem coisas diferentes e o mensal
#     continua sendo quem bloqueia.
#
# Os custos por unidade vem de MEDICAO deste projeto, e estao nomeados aqui
# para que quem mudar de modelo saiba que precisa remedi-los:
#
#   texto:  ~US$ 0,11 por lote de 100 fragmentos, por passada — a #53
#           real gastou US$ 0,54 em 5 lotes numa passada so
#   tela:   ~US$ 0,0077 por tela (medido em 2026-08-02, 173 telas)
#   parecer: ~US$ 0,02 por revisao (uma chamada sobre o material recortado)
#
# --- A6 (2026-09-01): o perfil e em TOKEN, e o preco vem da tabela ---------
#
# Aqueles tres numeros eram DOLARES, medidos contra `claude-sonnet-5` a
# US$ 2/10 — o preco promocional que venceu em 31/08/2026. A partir de 01/09 o
# real e US$ 3/15, e a conta acima continuaria devolvendo exatamente o mesmo
# valor: o freio que existe para impedir que UMA revisao consuma o mes era
# cego ao preco. Trocar para `claude-opus-5` (2,5x o Sonnet) tambem nao mudava
# nada. O comentario original nomeava o risco ("quem mudar de modelo saiba que
# precisa remedi-los") e nada o aplicava.
#
# Agora o que e constante e o PERFIL DE TOKEN — que e o que a medicao de fato
# observou e o que nao muda quando o fornecedor reajusta a tabela —, e o preco
# sai de `IA_PRECOS_USD` pelo mesmo `calcular_custo` que grava o consumo real
# de cada revisao. Uma fonte de preco, dois consumidores.
#
# Os numeros vem das medicoes registradas, e a conferencia esta escrita para
# quem for mexer:
#
#   texto  10.000 entrada + 10.000 saida  -> a 2/10 da US$ 0,12 por lote
#          (a serie do MED-8 mediu 50.441 entrada e 51.146 saida em 5 lotes)
#   tela      600 entrada +    700 saida  -> a 1,5/9 da US$ 0,0072 por tela
#          (o `IA_VISUAL_LARGURA_MAX` de 1280x720 sao 2 blocos = 516 tokens)
#   parecer 5.000 entrada +  1.000 saida  -> a 2/10 da US$ 0,02
#
# Erram para CIMA de proposito: isto e um teto, e um teto que subestima nao e
# um teto. Continuam ajustaveis por ambiente para quem medir melhor.
TOKENS_LOTE_TEXTO_ENTRADA: int = int(
    os.getenv("IA_TOKENS_ESTIMADOS_LOTE_ENTRADA", "10000")
)
TOKENS_LOTE_TEXTO_SAIDA: int = int(
    os.getenv("IA_TOKENS_ESTIMADOS_LOTE_SAIDA", "10000")
)
TOKENS_TELA_ENTRADA: int = int(os.getenv("IA_TOKENS_ESTIMADOS_TELA_ENTRADA", "600"))
TOKENS_TELA_SAIDA: int = int(os.getenv("IA_TOKENS_ESTIMADOS_TELA_SAIDA", "700"))
TOKENS_PARECER_ENTRADA: int = int(
    os.getenv("IA_TOKENS_ESTIMADOS_PARECER_ENTRADA", "5000")
)
TOKENS_PARECER_SAIDA: int = int(
    os.getenv("IA_TOKENS_ESTIMADOS_PARECER_SAIDA", "1000")
)


@dataclass
class PiorCaso:
    """O teto de UMA revisao com a configuracao atual, e de onde ele vem."""

    lotes_texto: int
    passadas: int
    chamadas_texto: int
    telas: int
    chamadas_visual: int
    parecer: bool
    # `None` = nao da para estimar: o modelo configurado nao tem preco em
    # `IA_PRECOS_USD` (A6). Zero seria a pior resposta — diria 'cabe no
    # teto' sobre uma configuracao que ninguem consegue estimar.
    usd: float | None
    fatores: dict[str, object]

    @property
    def resumo(self) -> str:
        """Uma linha para log e para o painel do operador."""
        if self.usd is None:
            return (
                "pior caso por revisao: NAO ESTIMAVEL — o modelo configurado "
                f"({self.fatores.get('modelo_texto')!r}) nao tem preco em "
                "IA_PRECOS_USD"
            )
        return (
            f"pior caso por revisao: US$ {self.usd:.2f} "
            f"({self.chamadas_texto} chamadas de texto = {self.lotes_texto} "
            f"lotes x {self.passadas} passada(s)"
            + (f", {self.chamadas_visual} chamadas visuais de "
               f"{self.telas} telas" if self.chamadas_visual else "")
            + (", 1 parecer" if self.parecer else "")
            + ")"
        )


def pior_caso_por_revisao(
    *,
    max_lotes: int | None = None,
    passadas: int | None = None,
    max_telas: int | None = None,
    telas_por_chamada: int | None = None,
    visual_ativa: bool | None = None,
    parecer_ativo: bool | None = None,
    modelo: str | None = None,
) -> PiorCaso:
    """
    Teto de gasto de UMA revisao, derivado dos limites CONFIGURADOS.

    Le a configuracao no momento da chamada (e nao no import) de proposito:
    `IA_PASSADAS_TEXTO` e a alavanca de quem opera e muda sem reiniciar o
    worker — uma constante de import faria o painel mostrar o numero de ontem.

    Os argumentos existem para o teste poder exercitar combinacoes sem mexer
    no ambiente de quem roda. Nenhum deles e usado em producao.

    Returns:
        `PiorCaso`, com o valor e os fatores que o produziram. Os fatores vao
        junto porque um numero sozinho nao permite conferir nada — e este e um
        numero que ninguem consegue verificar de cabeca.
    """
    # Import adiado: `custos` e importado pela API no boot, e `worker.tasks`
    # puxa meio mundo. Adiar mantem a dependencia no sentido certo.
    from app.services import andragogia as svc_andragogia
    from app.services import config_ia as svc_config_ia
    from app.services import ia as svc_ia
    from app.worker import tasks as _tasks

    lotes = max_lotes if max_lotes is not None else _tasks._MAX_LOTES_IA
    if passadas is None:
        try:
            passadas = _tasks._passadas_de_texto()
        except Exception:
            # Configuracao invalida de passadas ja e recusada na revisao, com
            # mensagem propria. Aqui ela nao pode derrubar um painel: o pior
            # caso e calculado com o teto, que e o numero conservador.
            passadas = _tasks._PASSADAS_TEXTO_MAX
    telas_max = max_telas if max_telas is not None else _tasks._MAX_TELAS_VISUAL
    por_chamada = (
        telas_por_chamada if telas_por_chamada is not None
        else svc_ia.TELAS_POR_CHAMADA
    )
    visual = (
        visual_ativa if visual_ativa is not None else _tasks._IA_VISUAL_ATIVA
    )
    parecer = (
        parecer_ativo if parecer_ativo is not None
        else svc_andragogia.PARECER_ATIVO
    )

    chamadas_texto = lotes * passadas
    telas = telas_max if visual else 0
    chamadas_visual = -(-telas // por_chamada) if telas else 0

    # A6: o preco de CADA etapa sai da tabela, pelo modelo que aquela etapa
    # de fato usaria. Texto e parecer seguem `TIPO_TEXTO`; as telas tem
    # configuracao propria (CFG-1) e podem estar noutro fornecedor.
    modelo_texto = modelo or _modelo_do_tipo(svc_config_ia.TIPO_TEXTO)
    modelo_visual = _modelo_do_tipo(svc_config_ia.TIPO_VISUAL) if visual else None

    por_lote = calcular_custo(modelo_texto, Uso(
        entrada=TOKENS_LOTE_TEXTO_ENTRADA, saida=TOKENS_LOTE_TEXTO_SAIDA))
    por_parecer = calcular_custo(modelo_texto, Uso(
        entrada=TOKENS_PARECER_ENTRADA, saida=TOKENS_PARECER_SAIDA))
    por_tela = calcular_custo(modelo_visual, Uso(
        entrada=TOKENS_TELA_ENTRADA, saida=TOKENS_TELA_SAIDA))

    # Modelo sem preco em `IA_PRECOS_USD` devolve `None`, e o pior caso vira
    # DESCONHECIDO — nao zero. Zero seria a pior resposta possivel: diria
    # "cabe no teto" sobre uma configuracao que ninguem consegue estimar. O
    # M19 ja recusa o boot fora de dev nesse caso; aqui a checagem so cala.
    if por_lote is None or (visual and por_tela is None) \
            or (parecer and por_parecer is None):
        usd = None
    else:
        usd = (
            chamadas_texto * por_lote
            + telas * (por_tela or 0.0)
            + ((por_parecer or 0.0) if parecer else 0.0)
        )

    return PiorCaso(
        lotes_texto=lotes,
        passadas=passadas,
        chamadas_texto=chamadas_texto,
        telas=telas,
        chamadas_visual=chamadas_visual,
        parecer=bool(parecer),
        usd=usd,
        fatores={
            "usd_por_lote_texto": por_lote,
            "usd_por_tela": por_tela,
            "usd_parecer": por_parecer,
            "modelo_texto": modelo_texto,
            "modelo_visual": modelo_visual,
        },
    )


def _modelo_do_tipo(tipo: str) -> str | None:
    """
    Qual modelo aquele tipo de tarefa usaria HOJE, sem tocar no banco.

    `config_ia.resolver` aceita `db=None` e cai no `.env`, que e o que se quer
    aqui: este calculo roda no boot (M19) e num painel, e abrir sessao de
    banco para estimar custo seria pagar caro por um numero aproximado.
    Nunca levanta — configuracao quebrada vira "nao sei", nao excecao.

    O import e local pela mesma razao do resto deste modulo: `custos` e
    importado pela API no boot, e `config_ia` puxa os modelos e a camada de
    IA. Adiar mantem a dependencia no sentido certo.
    """
    try:
        from app.services import config_ia as svc_config_ia

        _provedor, modelo = svc_config_ia.resolver(tipo)
        return modelo or None
    except Exception:  # pragma: no cover - degradacao deliberada
        logger.warning(
            "Nao foi possivel resolver o modelo de '%s' para estimar o pior "
            "caso; a estimativa fica indisponivel.", tipo, exc_info=True,
        )
        return None


def configuracao_absurda(provedor: str = "anthropic") -> str | None:
    """
    A configuracao permite UMA revisao consumir o mes inteiro?

    Devolve a explicacao, ou `None` se estiver sa. Este e o unico limite deste
    modulo que olha para a frente: o teto mensal so age depois do gasto, e uma
    revisao que sozinha estoura o mes torna o teto mensal uma formalidade —
    ele bloquearia a SEGUNDA revisao do mes, depois de a primeira ja ter
    gasto tudo.

    Aviso, nao excecao: quem decide derrubar o boot por configuracao e o M19
    (`core/ambiente.py`), e ele consulta esta funcao. Levantar daqui faria um
    painel de custo derrubar a API.
    """
    teto = teto_do_provedor(provedor)
    if teto is None:
        # Teto mensal desligado. Sem ele nao ha com o que comparar, e inventar
        # um numero absoluto aqui seria escolher orcamento no lugar de quem
        # opera.
        return None
    caso = pior_caso_por_revisao()
    if caso.usd is None:
        # Sem preco nao ha comparacao possivel, e inventar uma seria pior que
        # calar. Quem recusa o boot nesse caso e o M19, que confere preco de
        # modelo por conta propria.
        return None
    if caso.usd <= teto:
        return None
    return (
        f"Uma unica revisao pode custar ate US$ {caso.usd:.2f} com a "
        f"configuracao atual, acima do teto MENSAL de US$ {teto:.2f} do "
        f"provedor {provedor}. O teto mensal so bloqueia a revisao SEGUINTE: "
        f"com esta configuracao, a primeira revisao do mes ja o estoura. "
        f"Reduza IA_MAX_LOTES, IA_PASSADAS_TEXTO ou IA_VISUAL_MAX_TELAS, ou "
        f"suba o teto conscientemente. ({caso.resumo})"
    )


def conferir_provedor_unico(db=None) -> dict:
    """
    Os tres tipos de tarefa de IA resolvem para o MESMO provedor?

    Por que isto vive em `custos` e nao em `config_ia`
    --------------------------------------------------
    A pergunta parece de configuracao e a consequencia e de dinheiro.
    `consumo_do_mes` agrega por `revisoes_scorm.ia_provedor`, coluna que
    `registrar_consumo` grava na PRIMEIRA etapa que consome. Com texto num
    provedor e telas em outro, o teto do primeiro soma o gasto de TODAS as
    etapas e o teto dos outros conta ZERO — o freio que existe para impedir
    estouro fica cego exatamente na configuracao que a tela do CFG-1 oferece.

    Nasceu de uma decisao de operacao (2026-09-08): *"so usaremos a chave da
    anthropic neste lancamento controlado, independente do estilo que sera
    revisado"*. Enquanto ela vale, deixa de ser combinado verbal e passa a ser
    coisa que o sistema confere e declara no painel do Admin.

    **Aviso, nunca recusa de boot.** A tentacao era transformar isto em
    condicao de inicializacao, como o M19 faz com `SECRET_KEY` e
    `CONFIA_EM_PROXY`. A licao de 2026-09-04 e o contrario: guarda escrita para
    proteger producao vira a interrupcao da estreia quando ninguem a leu antes
    — aconteceu duas vezes neste projeto. Provedor misto e uma escolha
    legitima (a Etapa 8 mediu os tres); o que nao pode e ela valer sem que
    quem paga a conta saiba o que acontece com o teto.

    `db=None` e deliberado: `config_ia.resolver` cai no `.env` sem sessao, e
    isso permite chamar daqui do `verificar.py` sem abrir banco.

    A metade do MODELO (acrescentada em 2026-09-08, fim da noite)
    -------------------------------------------------------------
    A primeira versao desta funcao olhava so PROVEDOR, porque a decisao daquela
    manha era sobre a chave. Horas depois a decisao virou **"tudo com sonnet,
    para manter o gasto pre-definido"** — e ai quem decide o gasto e o MODELO:
    `claude-opus-5` custa 5/25 contra 3/15 do `claude-sonnet-5`, exatamente
    1,667x, e leva o pior caso por revisao de US$ 14,43 para US$ 24,05.

    Com os tres tipos no mesmo provedor e modelos diferentes, a versao anterior
    respondia "esta coerente" — verdade sobre a pergunta dela, e irrelevante
    para a pergunta que passou a importar. No banco de desenvolvimento a linha
    `visual` estava justamente em `claude-opus-5`, e nada avisava.

    As duas unicidades ficam SEPARADAS de proposito: a de provedor e sobre
    ATRIBUICAO (o gasto conta no teto errado), a de modelo e sobre QUANTO se
    gasta. Um booleano so faria o aviso de uma falar pela outra.

    Devolve `por_tipo`, `provedores`, `unico` e `aviso` (provedor);
    `modelo_por_tipo`, `modelos`, `modelo_unico` e `aviso_modelo` (modelo).
    Os dois avisos sao `None` quando esta coerente, porque verificacao que
    grita com a configuracao certa ensina quem opera a ignorar o painel.
    """
    from app.db.models import ConfiguracaoIA

    por_tipo: dict[str, str] = {}
    modelo_por_tipo: dict[str, str] = {}
    for tipo in ConfiguracaoIA.TIPOS:
        try:
            from app.services import config_ia as svc_config_ia

            provedor, modelo = svc_config_ia.resolver(tipo, db=db)
        except Exception:  # pragma: no cover - degradacao deliberada
            logger.warning(
                "Nao foi possivel resolver o provedor de '%s' para conferir a "
                "unicidade; o tipo entra no quadro como desconhecido.",
                tipo, exc_info=True,
            )
            provedor, modelo = "", ""
        por_tipo[tipo] = (provedor or "").strip()
        modelo_por_tipo[tipo] = (modelo or "").strip()

    distintos = sorted({p for p in por_tipo.values() if p})
    modelos = sorted({m for m in modelo_por_tipo.values() if m})

    aviso = None
    if len(distintos) > 1:
        detalhe = ", ".join(f"{t}={por_tipo[t] or '?'}" for t in sorted(por_tipo))
        aviso = (
            f"ATENCAO: os tipos de tarefa de IA estao em provedores DIFERENTES "
            f"({detalhe}). O gasto do mes e somado por revisao na coluna "
            "`ia_provedor`, gravada na PRIMEIRA etapa que consome — entao o "
            "teto daquele provedor passa a contar o gasto de TODAS as etapas e "
            "o teto dos outros conta ZERO. Se a operacao e de provedor unico, "
            "alinhe os tres em 'qual IA revisa'; se e proposital, o numero "
            "deste painel nao atribui o gasto por provedor."
        )

    aviso_modelo = None
    if len(modelos) > 1:
        detalhe_m = ", ".join(
            f"{t}={modelo_por_tipo[t] or '?'}" for t in sorted(modelo_por_tipo)
        )
        aviso_modelo = (
            f"ATENCAO: os tipos de tarefa usam MODELOS diferentes "
            f"({detalhe_m}). Modelo e o que decide o gasto por token, e a "
            "diferenca nao e pequena: entre `claude-sonnet-5` (3/15) e "
            "`claude-opus-5` (5/25) sao 1,667x, o que leva o pior caso por "
            "revisao de US$ 14,43 para US$ 24,05. Se a operacao e de modelo "
            "unico, alinhe os tres em 'qual IA revisa'; se e proposital, o "
            "pior caso deste painel ja reflete cada modelo no seu tipo."
        )

    return {
        "por_tipo": por_tipo,
        "provedores": distintos,
        "unico": len(distintos) <= 1,
        "aviso": aviso,
        "modelo_por_tipo": modelo_por_tipo,
        "modelos": modelos,
        "modelo_unico": len(modelos) <= 1,
        "aviso_modelo": aviso_modelo,
    }
