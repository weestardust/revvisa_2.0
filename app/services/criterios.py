"""
services/criterios.py
=====================

Criterios de qualidade vigentes (RF-041/042) — precedencia CAMPO A CAMPO.

Movido de `app/worker/tasks.py` no P1.6 fatia 4, pelo mesmo motivo da
precedencia de regras na fatia 3: a tela de cadastro precisa mostrar o que
de fato vale, e o worker precisa mandar isso para a IA. Duas implementacoes
divergiriam em silencio — e aqui o risco e ainda maior que nas regras,
porque a combinacao e campo a campo: um erro nao apaga o criterio inteiro,
so troca o tom ou o publico-alvo, e o prompt continua parecendo correto.

`tasks.py` continua expondo o nome (importa daqui), entao as verificacoes
existentes de `scripts/testar_regras.py` seguem valendo sem alteracao.
"""

import json
import logging

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db.models import CriterioQualidade

logger = logging.getLogger(__name__)


def _obter_criterios_ativos(db: Session, projeto_id: int, cliente_id: int) -> dict:
    """
    Criterios de qualidade vigentes para o par cliente/projeto (RF-041/042).

    Precedencia CAMPO A CAMPO, nao registro a registro: parte do criterio do
    cliente e sobrepoe apenas os campos que o criterio do projeto preencheu.

    Por que campo a campo. Um cliente costuma definir publico-alvo e tom uma
    vez; um curso especifico quer mudar so o tom. Se a sobreposicao fosse do
    registro inteiro, esse curso perderia o publico-alvo do cliente por nao
    te-lo repetido — e ninguem perceberia, porque nada quebra: o prompt so
    fica um pouco pior e a IA calibra errado.

    Devolve dicionario pronto para o prompt e para o snapshot. Chaves ausentes
    ou vazias significam "nao configurado", e o prompt simplesmente omite o
    bloco — e isso que mantem identico o prompt de quem nunca configurou nada.
    """
    registros = (
        db.query(CriterioQualidade)
        .filter(
            # `cliente_id IS NULL` = criterio da CASA (RF-051).
            or_(
                CriterioQualidade.cliente_id == cliente_id,
                CriterioQualidade.cliente_id.is_(None),
            ),
            CriterioQualidade.is_active.is_(True),
            or_(
                CriterioQualidade.projeto_id == projeto_id,
                CriterioQualidade.projeto_id.is_(None),
            ),
        )
        .all()
    )
    if not registros:
        return {}

    # Casa, cliente, projeto — nesta ordem: quem vem depois sobrepoe campo a
    # campo, entao o mais especifico fica por ultimo.
    def _nivel(c: CriterioQualidade) -> int:
        if c.projeto_id is not None:
            return 2
        return 1 if c.cliente_id is not None else 0

    registros.sort(key=_nivel)

    resultado: dict = {}
    for reg in registros:
        for campo in ("instrucoes", "tom", "publico_alvo"):
            valor = getattr(reg, campo)
            if valor:  # so sobrepoe o que foi de fato preenchido
                resultado[campo] = valor
        for campo in ("exemplos", "categorias_ativas"):
            bruto = getattr(reg, campo)
            if not bruto:
                continue
            try:
                valor = json.loads(bruto)
            except json.JSONDecodeError:
                # Campo corrompido nao pode derrubar a revisao inteira: o
                # resto dos criterios continua util. Fica no log para quem
                # cuidar do cadastro.
                logger.warning(
                    "Criterio %s tem '%s' com JSON invalido; campo ignorado.",
                    reg.id, campo,
                )
                continue
            # P0.1 (2026-09-01): `categorias_ativas` distingue LISTA VAZIA de
            # AUSENTE, e essa e a unica diferenca entre "nao configurado, vale
            # o de cima" e "nenhuma categoria de IA neste alvo".
            #
            # O `if valor:` que estava aqui apagava a segunda: uma lista vazia
            # nao sobrepunha o nivel de cima, o worker recebia a configuracao
            # herdada (ou nenhuma) e a revisao voltava a reportar TODAS as
            # categorias. O `admin.py` ja documentava o contrato certo desde o
            # P1.5 ("Lista VAZIA e 'nenhuma categoria', que nao e o mesmo que
            # NULO") e ja PERSISTIA `[]` corretamente — quem o quebrava era a
            # leitura, aqui.
            #
            # `exemplos` mantem o comportamento antigo de proposito: uma lista
            # vazia de exemplos nao e uma escolha de produto, e trata-la como
            # sobreposicao so apagaria os exemplos herdados sem ninguem pedir.
            if campo == "categorias_ativas" and isinstance(valor, list):
                resultado[campo] = valor
            elif valor:
                resultado[campo] = valor

    logger.info(
        "Criterios de qualidade para cliente=%s projeto=%s: %s "
        "(%d registro(s) combinado(s)).",
        cliente_id, projeto_id, sorted(resultado) or "nenhum", len(registros),
    )
    return resultado
