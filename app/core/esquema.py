"""
core/esquema.py
===============

O banco esta na versao que este codigo espera? (P0.3, 2026-09-01)

O que motivou
-------------
Auditoria de 01/09: o codigo estava na migracao `a71f4d2c9e83` e o SQLite em
uso estava em `2f9513b8ad2c` — tres migracoes atras. Faltavam
`revisoes_scorm.visual_json`, `revisoes_scorm.processamento_token`,
`revisoes_scorm.processamento_expira_em` e
`apontamentos.passadas_que_acharam`, ou seja, as colunas dos P0.2, P0.5 e P0.6
do proprio ciclo de release.

O sintoma disso em producao nao e um erro claro: e `OperationalError: no such
column` no meio de uma revisao ja paga, num caminho qualquer, sem nada dizendo
que a causa e o esquema. E o pior tipo de falha deste sistema — a que nao se
explica sozinha.

Nada aqui MIGRA. Nunca.
-----------------------
Este modulo so LE. A migracao e ato da operacao, com o servico parado e backup
antes (§ do PEDIDO-DE-INFRAESTRUTURA). Aplicar `upgrade` automaticamente no
boot e o cenario que corrompe banco quando duas instancias sobem juntas, e o
M10 ja o proibia por escrito; o que faltava era alguem CONFERIR.

Por que nao chamar o comando `alembic`
--------------------------------------
Um `subprocess` por requisicao seria caro e fragil (depende do binario, do
`PATH`, do diretorio de trabalho). Aqui a cabeca do codigo sai da biblioteca,
lendo a pasta de versoes UMA vez por processo — ela nao muda em tempo de
execucao —, e a versao do banco sai de um `SELECT` numa tabela de uma linha.

Por que readiness e nao recusa de boot
--------------------------------------
Fora de dev, esquema fora de lugar tira a instancia de servico pelo `/ready` e
grava um ERRO no log com a versao dos dois lados. Nao derruba o processo, e a
escolha e deliberada: derrubar tiraria do ar justamente o endpoint que explica
o problema, e quem opera precisa poder perguntar "por que nao subiu?" a alguem
que ainda responde. A instancia fica de pe, fora do balanceador, dizendo o que
esta errado.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

# Os cinco estados possiveis. Sao CINCO e nao dois porque cada um pede uma acao
# diferente de quem opera, e dobrar um no outro reconstruiria o defeito que
# este modulo veio fechar — a mesma razao dos tres estados de `modo_da_limpeza`.
OK = "ok"                       # banco na cabeca do codigo
ATRASADO = "atrasado"           # falta rodar `alembic upgrade head`
ADIANTADO = "adiantado"         # banco a frente: codigo antigo, deploy pela metade
SEM_VERSAO = "sem_versao"       # nao ha `alembic_version` (banco cru ou create_all)
INDISPONIVEL = "indisponivel"   # nao deu para perguntar (banco fora, permissao)

_cabeca_do_codigo: str | None = None
_cabeca_lida = False


def cabeca_do_codigo() -> str | None:
    """
    A revisao mais recente da pasta `alembic/versions`, lida UMA vez.

    `None` quando a pasta nao existe ou tem mais de uma cabeca — os dois sao
    problemas de repositorio, nao de banco, e a CI ja os pega (`alembic heads`
    exige cabeca unica). Aqui degradam para "nao sei", que impede este modulo
    de afirmar atraso comparando com uma referencia que ele proprio nao tem.
    """
    global _cabeca_do_codigo, _cabeca_lida
    if _cabeca_lida:
        return _cabeca_do_codigo
    _cabeca_lida = True
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        raiz = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        ini = os.path.join(raiz, "alembic.ini")
        if not os.path.exists(ini):
            logger.warning(
                "esquema: alembic.ini nao encontrado em %s; a versao do banco "
                "nao sera conferida.", raiz,
            )
            return None
        cfg = Config(ini)
        cfg.set_main_option("script_location", os.path.join(raiz, "alembic"))
        cabecas = ScriptDirectory.from_config(cfg).get_heads()
        if len(cabecas) != 1:
            logger.warning(
                "esquema: esperava 1 cabeca de migracao, encontrei %d (%s); "
                "a versao do banco nao sera conferida.",
                len(cabecas), ", ".join(cabecas) or "nenhuma",
            )
            return None
        _cabeca_do_codigo = cabecas[0]
    except Exception:
        logger.warning(
            "esquema: nao foi possivel ler a pasta de migracoes; a versao do "
            "banco nao sera conferida.", exc_info=True,
        )
        _cabeca_do_codigo = None
    return _cabeca_do_codigo


def versao_do_banco() -> tuple[str | None, str | None]:
    """
    A revisao gravada em `alembic_version`, e o erro caso nao dê para ler.

    Returns:
        `(versao, None)` quando leu — `versao` e `None` se a tabela nao existe
        ou esta vazia, que e o estado SEM_VERSAO e nao um erro.
        `(None, motivo)` quando nao deu para perguntar.

    Consulta SOMENTE LEITURA numa tabela de uma linha, pela MESMA engine do
    app: testar por outra conexao poderia passar onde o app falha.
    """
    try:
        from alembic.runtime.migration import MigrationContext

        from app.db.database import engine

        with engine.connect() as conexao:
            return MigrationContext.configure(conexao).get_current_revision(), None
    except Exception as e:
        return None, f"{type(e).__name__}: {str(e)[:160]}"


def avaliar() -> dict:
    """
    O quadro do esquema: estado, as duas versoes e uma frase para o operador.

    Nunca levanta — este e um diagnostico, e diagnostico que derruba quem o
    consulta e pior que diagnostico nenhum (a licao do medidor de cobertura de
    2026-08-27).

    A mensagem e escrita para QUEM OPERA e nao vaza nada sensivel: ela cita
    identificadores de migracao, que sao publicos no repositorio, e nunca
    string de conexao, credencial ou caminho de arquivo.
    """
    codigo = cabeca_do_codigo()
    if codigo is None:
        return {
            "estado": INDISPONIVEL,
            "codigo": None,
            "banco": None,
            "mensagem": "Nao foi possivel determinar a versao esperada do "
                        "esquema (pasta de migracoes ausente ou com mais de "
                        "uma cabeca).",
        }

    banco, erro = versao_do_banco()
    if erro is not None:
        return {
            "estado": INDISPONIVEL, "codigo": codigo, "banco": None,
            "mensagem": f"Nao foi possivel ler a versao do esquema: {erro}",
        }
    if banco is None:
        return {
            "estado": SEM_VERSAO, "codigo": codigo, "banco": None,
            "mensagem": (
                "O banco nao tem a tabela `alembic_version`: ou e um banco "
                "novo que nunca foi migrado, ou foi criado por `create_all` "
                f"sem carimbo. Rode `alembic upgrade head` (cabeca: {codigo})."
            ),
        }
    if banco == codigo:
        return {
            "estado": OK, "codigo": codigo, "banco": banco,
            "mensagem": "Esquema na versao esperada.",
        }

    # Atrasado x adiantado: qual dos dois e decidido pela CADEIA, nao por
    # comparacao de texto. Se a versao do banco aparece na historia da cabeca
    # do codigo, o banco ficou para tras; se nao aparece, ele esta a frente
    # (ou numa linhagem que este codigo nao conhece), e ai reverter e a acao
    # errada — quem tem de subir e o codigo.
    if _banco_esta_atras(codigo, banco):
        return {
            "estado": ATRASADO, "codigo": codigo, "banco": banco,
            "mensagem": (
                f"O banco esta na migracao {banco} e este codigo espera "
                f"{codigo}. Colunas usadas pelo sistema podem nao existir. "
                "A operacao precisa rodar `alembic upgrade head` com o "
                "servico parado e backup feito antes."
            ),
        }
    return {
        "estado": ADIANTADO, "codigo": codigo, "banco": banco,
        "mensagem": (
            f"O banco esta na migracao {banco}, que este codigo nao conhece "
            f"(cabeca aqui: {codigo}). Isto costuma ser deploy pela metade: "
            "o banco foi migrado por uma versao mais nova da aplicacao. "
            "Suba o codigo em vez de reverter o banco."
        ),
    }


def _banco_esta_atras(codigo: str, banco: str) -> bool:
    """
    A versao do banco e ancestral da cabeca do codigo?

    Erro na leitura da cadeia devolve `True` — a leitura conservadora: pedir
    `upgrade` a quem ja esta em dia custa um comando; deixar de pedir a quem
    esta atrasado custa a falha que este modulo veio evitar.
    """
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        raiz = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        cfg = Config(os.path.join(raiz, "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(raiz, "alembic"))
        script = ScriptDirectory.from_config(cfg)
        for rev in script.walk_revisions("base", codigo):
            if rev.revision == banco:
                return True
        return False
    except Exception:
        logger.warning(
            "esquema: nao foi possivel percorrer a cadeia de migracoes; "
            "assumindo banco ATRASADO.", exc_info=True,
        )
        return True
