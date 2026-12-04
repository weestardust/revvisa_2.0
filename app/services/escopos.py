"""
services/escopos.py
===================

Como terminou CADA escopo pedido — texto, telas e parecer (P0.2, 2026-09-01).

O que motivou
-------------
Auditoria de 31/08. Duas formas do mesmo defeito:

- a analise **visual** podia falhar por inteiro (`_montar_telas` levantando,
  navegador ausente, renderizacao vazia) e a revisao terminava `Concluido`.
  A falha ficava registrada em `visual_json`, e o STATUS nao a refletia;
- o **parecer** podia falhar e nao deixava registro nenhum: `parecer_json`
  continuava nulo, que e exatamente o mesmo valor de "nao foi pedido". A
  etapa sumia da tela sem explicacao.

Nos dois casos o usuario pediu tres coisas, recebeu duas e leu "Concluido".
E a familia de 2026-08-02 — ausencia de resultado indistinguivel de ausencia
de problema —, agora no nivel do escopo em vez do apontamento.

Os seis estados, e por que seis
-------------------------------
    NAO_PEDIDO      quem enviou nao marcou esta caixa
    NAO_APLICAVEL   o formato nao tem isso (PPTX nao tem tela)
    CONCLUIDO       rodou inteiro
    PARCIAL         rodou e perdeu pedaco (lote, teto), com resultado valido
    FALHOU          foi pedido e nao produziu nada
    CANCELADO       o usuario mandou parar no meio

Revvisa 2.0 (2026-12-03) acrescenta um setimo, so para o escopo QA:

    AGUARDANDO      pedido, e roda fora do servidor (PC de quem revisa);
                    o worker terminou a parte dele e o QA ainda nao voltou

Dobrar qualquer par apagaria uma decisao de quem le. "Nao pedi" nao e "esta
desligado", que nao e "nao se aplica a este arquivo", que nao e "tentou e nao
deu" — sao quatro conversas diferentes com o revisor, e o sistema ja pagou
caro por confundi-las.

O que este modulo NAO faz
-------------------------
Nao decide nada sozinho: ele guarda o que o worker observou e traduz para uma
frase. Quem executa e quem sabe o que aconteceu; derivar estado a partir do
resultado (zero apontamento => falhou?) e justamente a adivinhacao que o P0.2
veio substituir por registro.
"""

from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

TEXTO = "texto"
VISUAL = "visual"
PARECER = "parecer"
# Revvisa 2.0 (2026-12-03): o QA do curso e o quarto escopo. Diferente dos
# outros tres, ele NAO roda no worker: roda no PC de quem revisa (kit do
# analista + Claude Code) e devolve o resultado pela API. Por isso tem um
# estado a mais, AGUARDANDO — ver abaixo.
QA = "qa"
ESCOPOS = (TEXTO, VISUAL, PARECER, QA)

NAO_PEDIDO = "nao_pedido"
NAO_APLICAVEL = "nao_aplicavel"
CONCLUIDO = "concluido"
PARCIAL = "parcial"
FALHOU = "falhou"
CANCELADO = "cancelado"
# Pedido e ainda sem desfecho porque roda FORA do servidor (so o QA usa).
# Nao e falha: o worker termina a parte dele e o QA continua no PC do
# analista. Mas tambem nao e "concluido" — o quadro de cobertura diz que
# falta, para ninguem ler o relatorio do servidor como se fosse o todo.
AGUARDANDO = "aguardando"

# Estados em que o escopo NAO entregou o que prometeu. E a unica lista que o
# status global consulta: se algum escopo PEDIDO estiver aqui, a revisao nao
# pode se apresentar como concluida por inteiro.
_NAO_ENTREGOU = frozenset({PARCIAL, FALHOU, CANCELADO})

_ROTULO = {
    TEXTO: "Revisão de texto",
    VISUAL: "Análise das telas",
    PARECER: "Parecer andragógico",
    QA: "Revisão de QA do curso",
}


def novo() -> dict:
    """Registro zerado: os tres escopos como 'nao pedido' ate alguem dizer."""
    return {e: {"estado": NAO_PEDIDO, "motivo": None} for e in ESCOPOS}


def marcar(registro: dict, escopo: str, estado: str,
           motivo: str | None = None) -> None:
    """
    Grava o desfecho de um escopo. Nunca levanta.

    Contabilidade nao pode derrubar a revisao que ela descreve — a mesma regra
    do consumo de IA (P0.12) e do `visual_json`.
    """
    try:
        if escopo not in ESCOPOS:
            logger.warning("escopos: escopo desconhecido %r ignorado.", escopo)
            return
        registro[escopo] = {"estado": estado, "motivo": motivo}
    except Exception:  # pragma: no cover - degradacao deliberada
        logger.exception("escopos: falha ao registrar %s=%s.", escopo, estado)


def ler(bruto: str | None) -> dict | None:
    """
    Le a coluna. `None` para ausente ou ilegivel — nao para inventado.

    Revisao anterior a esta coluna nao tem o que declarar, e um registro
    fabricado aqui seria pior que a ausencia: afirmaria desfecho sobre etapas
    que ninguem observou.
    """
    if not bruto:
        return None
    try:
        dados = json.loads(bruto)
    except (json.JSONDecodeError, TypeError):
        return None
    return dados if isinstance(dados, dict) else None


def algum_escopo_falhou(registro: dict | None) -> bool:
    """
    Algum escopo PEDIDO deixou de entregar?

    E a pergunta que decide o status global. `None` (revisao antiga) devolve
    `False`: sem registro nao ha o que afirmar, e transformar ausencia em
    falha marcaria de parcial todo o historico do banco.
    """
    if not registro:
        return False
    return any(
        isinstance(v, dict) and v.get("estado") in _NAO_ENTREGOU
        for v in registro.values()
    )


def linhas_para_cobertura(registro: dict | None) -> list[str]:
    """
    As frases do quadro, para os escopos que NAO entregaram.

    So os que falharam: o que deu certo ja e declarado pelas linhas de formato
    do proprio quadro, e repetir aqui viraria ruido que ensina a nao ler.

    O motivo vai junto quando existe — e ele e escrito pelo worker para o
    revisor ler, nunca com nome de excecao cru nem caminho de arquivo.
    """
    if not registro:
        return []
    linhas: list[str] = []
    for escopo in ESCOPOS:
        dado = registro.get(escopo)
        if not isinstance(dado, dict):
            continue
        estado = dado.get("estado")
        rotulo = _ROTULO[escopo]
        if estado == AGUARDANDO:
            # Nao e falha, mas tambem nao foi entregue ainda: dizer isso evita
            # que o relatorio do servidor seja lido como a revisao inteira.
            linhas.append(f"{rotulo}: pedida e ainda em andamento no PC de "
                          f"quem revisa. O resultado entra quando terminar.")
            continue
        if estado not in _NAO_ENTREGOU:
            continue
        if estado == FALHOU:
            frase = (f"{rotulo}: foi PEDIDA e não produziu resultado. Isto não "
                     f"significa que o material está correto.")
        elif estado == PARCIAL:
            frase = f"{rotulo}: rodou em parte — o resultado não cobre tudo."
        else:
            frase = f"{rotulo}: interrompida pelo cancelamento."
        motivo = dado.get("motivo")
        linhas.append(f"{frase} {motivo}" if motivo else frase)
    return linhas
