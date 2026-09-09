"""
scripts/testar_custos.py
========================

Testa o teto e o alerta de custo de IA (P0.12) — custo zero, sem chamar
nenhuma API.

    python -m scripts.testar_custos

Por que este teste existe
-------------------------
Este e o unico mecanismo do sistema que **recusa trabalho do usuario**, e ele
decide isso a partir de uma conta de dinheiro. Os dois modos de falha sao
igualmente ruins e silenciosos:

- **Bloquear cedo demais** (soma errada para mais, teto lido errado) trava a
  equipe inteira sem que nada esteja errado de fato.
- **Bloquear tarde demais** (soma que ignora revisao sem preco, mes trocado,
  provedor trocado) deixa o estouro acontecer — e ai quem corta e o
  fornecedor, no meio de uma revisao, com o lote em curso ja pago.

Nenhum dos dois levanta excecao nem aparece em log de erro. So aparece na
fatura ou no reclame de quem nao conseguiu enviar. Por isso a aritmetica, os
limiares e o recorte de mes/provedor sao verificados um a um.

Um grupo merece destaque: **o consumo e registrado mesmo quando a revisao e
cancelada ou falha** (grupo 7). Cancelamento nao devolve dinheiro; um teto que
so conta revisao bem-sucedida subestima exatamente os casos em que mais se
gasta sem resultado.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.erros import RevisaoCancelada  # noqa: E402
from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    Cliente,
    LogAuditoria,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    StatusRevisao,
    Usuario,
)
from app.services import custos  # noqa: E402

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            print(f"          {detalhe}")
    return condicao


def secao(titulo: str) -> None:
    print(f"\n--- {titulo} " + "-" * max(0, 62 - len(titulo)))


PRECOS = {
    # Valores FICTICIOS, escolhidos para a aritmetica ser conferivel de cabeca.
    # Nao sao os precos reais de ninguem — a tabela real vive no `.env`.
    "modelo-caro": {"entrada": 10, "saida": 100, "cache_leitura": 1, "cache_escrita": 20},
    "modelo-barato": {"entrada": 1, "saida": 2},
}

# Os DOIS modelos claude, com os precos publicados (por milhao de tokens).
# Diferente da `PRECOS` acima, aqui os valores sao os REAIS, porque a §9
# compara qual deles e o mais caro — e a comparacao tem de refletir a tabela
# que a operacao usa. Fica FIXA no teste, nunca herdada do `.env`: ver o
# comentario no topo da §9.
PRECOS_CLAUDE = {
    "claude-sonnet-5": {"entrada": 3, "saida": 15,
                        "cache_leitura": 0.3, "cache_escrita": 3.75},
    "claude-opus-5": {"entrada": 5, "saida": 25,
                      "cache_leitura": 0.5, "cache_escrita": 6.25},
}

AGORA = datetime(2026, 7, 29, 12, 0, tzinfo=timezone.utc)


def com_precos(tabela: dict | str | None = None):
    """Define IA_PRECOS_USD e devolve o valor anterior, para restaurar."""
    antes = os.environ.get("IA_PRECOS_USD")
    if tabela is None:
        os.environ.pop("IA_PRECOS_USD", None)
    else:
        os.environ["IA_PRECOS_USD"] = (
            tabela if isinstance(tabela, str) else json.dumps(tabela)
        )
    return antes


def restaurar(nome: str, valor: str | None) -> None:
    if valor is None:
        os.environ.pop(nome, None)
    else:
        os.environ[nome] = valor


# ---------------------------------------------------------------------------
def montar_banco():
    """Banco em memoria com um usuario, um cliente e um projeto."""
    # StaticPool: sem ele, cada thread recebe uma CONEXAO nova — e um SQLite em
    # memoria e privado da conexao, entao o TestClient (que roda em outra
    # thread) veria um banco vazio, com "no such table: usuarios".
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    admin = Usuario(
        email="admin@revvo.com.br", senha_hash="x",
        role=RoleUsuario.ADMIN_GLOBAL, is_active=True,
    )
    db.add(admin)
    cliente = Cliente(nome="Cliente Teste")
    db.add(cliente)
    db.flush()
    projeto = ProjetoCurso(nome="Projeto Teste", cliente_id=cliente.id)
    db.add(projeto)
    db.commit()
    return db, admin, projeto


def revisao(db, projeto, usuario, *, provedor, modelo, custo, quando,
            entrada=1000, saida=500):
    """Cria uma revisao ja com consumo gravado."""
    r = RevisaoSCORM(
        usuario_id=usuario.id, projeto_id=projeto.id,
        nome_arquivo_original="curso.zip", caminho_arquivo_temp="/tmp/x.zip",
        status=StatusRevisao.CONCLUIDO, data_criacao=quando,
        ia_provedor=provedor, ia_modelo=modelo,
        ia_tokens_entrada=entrada, ia_tokens_saida=saida,
        ia_tokens_cache_leitura=0, ia_tokens_cache_escrita=0,
        ia_custo_usd=custo,
    )
    db.add(r)
    db.commit()
    return r


# ---------------------------------------------------------------------------
# 1. Tabela de precos
# ---------------------------------------------------------------------------
def teste_precos() -> None:
    secao("1. Tabela de precos: configuravel, e tolerante a lixo")

    antes = com_precos(None)
    try:
        checar(custos.tabela_precos() == {},
               "sem IA_PRECOS_USD, a tabela e vazia (nenhum preco embutido no codigo)")

        com_precos(PRECOS)
        checar(custos.tabela_precos() == PRECOS,
               "IA_PRECOS_USD e lido como JSON")

        com_precos("{isso nao e json")
        checar(custos.tabela_precos() == {},
               "JSON invalido nao derruba nada: vira tabela vazia (e log de erro)")

        com_precos("[1, 2, 3]")
        checar(custos.tabela_precos() == {},
               "JSON que nao e objeto {modelo: precos} tambem e recusado")
    finally:
        restaurar("IA_PRECOS_USD", antes)


# ---------------------------------------------------------------------------
# 2. Aritmetica do custo
# ---------------------------------------------------------------------------
def teste_calculo() -> None:
    secao("2. Calculo do custo (US$ por milhao de tokens)")

    antes = com_precos(PRECOS)
    try:
        u = custos.Uso
        checar(custos.calcular_custo("modelo-caro", u(entrada=1_000_000)) == 10.0,
               "1 milhao de tokens de entrada a US$10/milhao custa US$10")
        checar(custos.calcular_custo("modelo-caro", u(saida=500_000)) == 50.0,
               "meio milhao de saida a US$100/milhao custa US$50")

        total = custos.calcular_custo(
            "modelo-caro",
            u(entrada=1_000_000, saida=1_000_000,
              cache_leitura=1_000_000, cache_escrita=1_000_000),
        )
        checar(total == 131.0,
               "os quatro componentes somam (10+100+1+20)",
               f"veio {total}")

        # cache nao configurado no modelo barato: conta como zero para ESSE
        # componente, e nao invalida o custo inteiro.
        parcial = custos.calcular_custo(
            "modelo-barato", u(entrada=1_000_000, cache_leitura=9_999_999)
        )
        checar(parcial == 1.0,
               "componente sem preco no modelo vale zero, sem anular o resto")

        checar(custos.calcular_custo("modelo-inexistente", u(entrada=1_000)) is None,
               "modelo sem preco devolve None — NUNCA zero (senao subestima a conta)")
        checar(custos.calcular_custo(None, u(entrada=1_000)) is None,
               "modelo ausente devolve None")
        checar(custos.calcular_custo("modelo-caro", u()) == 0.0,
               "consumo zero custa zero (diferente de 'sem preco')")
    finally:
        restaurar("IA_PRECOS_USD", antes)


# ---------------------------------------------------------------------------
# 3. Leitura do teto
# ---------------------------------------------------------------------------
def teste_teto() -> None:
    secao("3. Leitura do teto por provedor")

    nome = "IA_TETO_USD_ANTHROPIC"
    antes = os.environ.get(nome)
    try:
        os.environ.pop(nome, None)
        checar(custos.teto_do_provedor("anthropic") is None,
               "sem a variavel, o teto e DESLIGADO (nada bloqueia)")

        os.environ[nome] = "100"
        checar(custos.teto_do_provedor("anthropic") == 100.0, "valor numerico e lido")

        os.environ[nome] = "100,50"
        checar(custos.teto_do_provedor("anthropic") == 100.5,
               "virgula decimal e aceita (teclado pt-BR)")

        os.environ[nome] = "0"
        checar(custos.teto_do_provedor("anthropic") is None,
               "zero significa desligado, nao 'bloqueie tudo'")

        os.environ[nome] = "cem dolares"
        checar(custos.teto_do_provedor("anthropic") is None,
               "valor invalido vira desligado — variavel mal digitada nao pode "
               "bloquear todos os uploads")

        os.environ["IA_TETO_USD_GEMINI"] = "7"
        checar(custos.teto_do_provedor("gemini") == 7.0,
               "cada provedor tem o seu teto, lido pelo nome")
        os.environ.pop("IA_TETO_USD_GEMINI")
    finally:
        restaurar(nome, antes)


# ---------------------------------------------------------------------------
# 4. Soma do mes
# ---------------------------------------------------------------------------
def teste_consumo() -> None:
    secao("4. Soma do mes: recorte por provedor e por periodo")

    db, admin, projeto = montar_banco()
    mes_passado = AGORA - timedelta(days=40)

    revisao(db, projeto, admin, provedor="anthropic", modelo="modelo-caro",
            custo=10.0, quando=AGORA)
    revisao(db, projeto, admin, provedor="anthropic", modelo="modelo-caro",
            custo=5.0, quando=AGORA - timedelta(days=2))
    revisao(db, projeto, admin, provedor="gemini", modelo="modelo-barato",
            custo=1.0, quando=AGORA)
    revisao(db, projeto, admin, provedor="anthropic", modelo="modelo-caro",
            custo=999.0, quando=mes_passado)
    # Consumiu, mas o modelo nao tinha preco: entra na contagem "sem preco".
    revisao(db, projeto, admin, provedor="anthropic", modelo="modelo-sumido",
            custo=None, quando=AGORA)
    # Revisao anterior ao P0.12: tudo nulo. Nao e "sem preco", e "nao medida".
    db.add(RevisaoSCORM(
        usuario_id=admin.id, projeto_id=projeto.id,
        nome_arquivo_original="antiga.zip", caminho_arquivo_temp="/tmp/a.zip",
        status=StatusRevisao.CONCLUIDO, data_criacao=AGORA,
    ))
    db.commit()

    custo, com_custo, sem_preco = custos.consumo_do_mes(db, "anthropic", AGORA)
    checar(custo == 15.0, "soma so o provedor e o mes pedidos", f"veio {custo}")
    checar(com_custo == 2, "conta as revisoes que entraram na soma")
    checar(sem_preco == 1,
           "revisao com tokens e sem preco e contada A PARTE, nao como zero")

    custo_g, _, _ = custos.consumo_do_mes(db, "gemini", AGORA)
    checar(custo_g == 1.0, "o consumo de um provedor nao contamina o do outro")

    custo_ant, _, _ = custos.consumo_do_mes(db, "anthropic", mes_passado)
    checar(custo_ant == 999.0, "o mes anterior continua consultavel, separado")

    db.close()


# ---------------------------------------------------------------------------
# 5. Limiares
# ---------------------------------------------------------------------------
def teste_limiares() -> None:
    secao("5. Limiares: ok -> alerta (80%) -> bloqueado (100%)")

    nome = "IA_TETO_USD_ANTHROPIC"
    antes = os.environ.get(nome)
    try:
        os.environ.pop(nome, None)
        db, admin, projeto = montar_banco()
        revisao(db, projeto, admin, provedor="anthropic", modelo="m",
                custo=79.0, quando=AGORA)

        checar(custos.avaliar(db, "anthropic", AGORA).estado == custos.DESLIGADO,
               "sem teto configurado, o estado e 'desligado'")

        os.environ[nome] = "100"
        checar(custos.avaliar(db, "anthropic", AGORA).estado == custos.OK,
               "79% do teto ainda e 'ok'")

        revisao(db, projeto, admin, provedor="anthropic", modelo="m",
                custo=1.0, quando=AGORA)
        a = custos.avaliar(db, "anthropic", AGORA)
        checar(a.estado == custos.ALERTA, "exatamente 80% ja e 'alerta'")
        checar(a.percentual == 80.0, "o percentual e calculado sobre o teto")
        checar(a.restante_usd == 20.0, "o restante e informado para a tela")

        revisao(db, projeto, admin, provedor="anthropic", modelo="m",
                custo=19.99, quando=AGORA)
        checar(custos.avaliar(db, "anthropic", AGORA).estado == custos.ALERTA,
               "99,99% ainda e alerta — bloquear antes da hora trava a equipe")

        revisao(db, projeto, admin, provedor="anthropic", modelo="m",
                custo=0.01, quando=AGORA)
        checar(custos.avaliar(db, "anthropic", AGORA).estado == custos.BLOQUEADO,
               "atingir 100% bloqueia")

        checar(custos.avaliar(db, "gemini", AGORA).estado == custos.DESLIGADO,
               "o estouro de um provedor nao bloqueia o outro")
        db.close()
    finally:
        restaurar(nome, antes)


# ---------------------------------------------------------------------------
# 6. Recusa no upload
# ---------------------------------------------------------------------------
def teste_bloqueio() -> None:
    secao("6. Recusa do upload e trilha de auditoria")

    nome = "IA_TETO_USD_ANTHROPIC"
    antes = os.environ.get(nome)
    antes_prov = os.environ.get("IA_TEXTO_PROVEDOR")
    try:
        os.environ.pop("IA_TEXTO_PROVEDOR", None)  # provedor ativo = anthropic
        db, admin, projeto = montar_banco()

        os.environ.pop(nome, None)
        custos.garantir_dentro_do_teto(db, admin)
        checar(True, "sem teto configurado, o upload passa sem consultar nada")

        os.environ[nome] = "100"
        revisao(db, projeto, admin, provedor="anthropic", modelo="m",
                custo=85.0, quando=datetime.now(timezone.utc))
        a = custos.garantir_dentro_do_teto(db, admin)
        checar(a.estado == custos.ALERTA,
               "em 85% o upload PASSA (alerta nao bloqueia)")

        revisao(db, projeto, admin, provedor="anthropic", modelo="m",
                custo=20.0, quando=datetime.now(timezone.utc))
        try:
            custos.garantir_dentro_do_teto(db, admin)
            checar(False, "acima do teto o upload deveria ser recusado")
        except HTTPException as e:
            checar(e.status_code == 429,
                   "recusa com HTTP 429, igual ao limite de simultaneas")
            checar("105.00" in e.detail and "100.00" in e.detail,
                   "a mensagem diz quanto foi gasto e qual era o teto", e.detail)
            checar("administrador" in e.detail.lower(),
                   "a mensagem diz a quem recorrer")

        registros = db.query(LogAuditoria).all()
        checar(len(registros) == 1,
               "a recusa por custo fica registrada na auditoria")
        checar(registros and "teto de custo" in (registros[0].detalhe or ""),
               "o registro diz o motivo da recusa",
               registros[0].detalhe if registros else "")
        db.close()
    finally:
        restaurar(nome, antes)
        restaurar("IA_TEXTO_PROVEDOR", antes_prov)


# ---------------------------------------------------------------------------
# 7. Gravacao do consumo — inclusive quando a revisao nao termina bem
# ---------------------------------------------------------------------------
class ProvedorDeTeste:
    """Dublê minimo com a interface que o worker consome."""

    nome = "anthropic"
    ERROS_TRANSIENTES = ()

    def __init__(self, uso, erro=None):
        self.modelo = "modelo-caro"
        self.uso = uso
        self._erro = erro
        self.fechado = False

    def revisar_lote(self, system_prompt, lote, numero_lote):
        if self._erro:
            raise self._erro("falha simulada")
        return []

    def fechar(self):
        self.fechado = True


def teste_registro_consumo() -> None:
    secao("7. Consumo gravado sempre — cancelamento nao devolve dinheiro")

    antes = com_precos(PRECOS)
    try:
        db, admin, projeto = montar_banco()
        r = RevisaoSCORM(
            usuario_id=admin.id, projeto_id=projeto.id,
            nome_arquivo_original="c.zip", caminho_arquivo_temp="/tmp/c.zip",
            status=StatusRevisao.REVISANDO_IA,
        )
        db.add(r)
        db.commit()

        uso = custos.Uso(entrada=1_000_000, saida=100_000)
        custo = custos.registrar_consumo(r, "anthropic", "modelo-caro", uso)
        db.commit()

        checar(custo == 20.0, "custo estimado gravado (10 + 10)", f"veio {custo}")
        checar(r.ia_provedor == "anthropic" and r.ia_modelo == "modelo-caro",
               "provedor e modelo ficam gravados na revisao")
        checar(r.ia_tokens_entrada == 1_000_000 and r.ia_tokens_saida == 100_000,
               "os tokens ficam gravados separados por tipo")

        # O custo e CONGELADO: mudar o preco depois nao reescreve o historico.
        com_precos({"modelo-caro": {"entrada": 1000, "saida": 1000}})
        checar(r.ia_custo_usd == 20.0,
               "preco alterado depois NAO muda o custo ja gravado (congelado)")
        com_precos(PRECOS)

        # --- ETAPAS SOMAM, nao se sobrescrevem ------------------------------
        # Defeito encontrado em 2026-08-02 rodando a revisao #40 de verdade:
        # com texto + visual + parecer ligados, cada etapa chamava esta funcao
        # no seu proprio `finally` e a ULTIMA apagava as anteriores. A revisao
        # custou US$ 0,75 e o banco registrou US$ 0,06 — e e esse numero que o
        # teto mensal soma para decidir se bloqueia o proximo upload. Nada
        # quebrava: o mecanismo anti-estouro so subestimava o gasto em 12x.
        r3 = RevisaoSCORM(
            usuario_id=admin.id, projeto_id=projeto.id,
            nome_arquivo_original="tres-etapas.docx",
            caminho_arquivo_temp="/tmp/e.zip",
            status=StatusRevisao.REVISANDO_IA,
        )
        db.add(r3)
        db.commit()

        # Tres etapas, como numa revisao real de DOCX com visual e parecer.
        etapa = custos.Uso(entrada=1_000_000, saida=100_000)   # US$ 20 cada
        for _ in range(3):
            custos.registrar_consumo(r3, "anthropic", "modelo-caro", etapa)
        db.commit()

        checar(r3.ia_custo_usd == 60.0,
               "tres etapas somam o custo (20 + 20 + 20), nao sobrescrevem",
               f"veio {r3.ia_custo_usd} — se vier 20, a ultima etapa apagou as "
               "anteriores e o teto de custo esta subestimando o gasto")
        checar(r3.ia_tokens_entrada == 3_000_000 and r3.ia_tokens_saida == 300_000,
               "os tokens das tres etapas somam",
               f"veio {r3.ia_tokens_entrada}/{r3.ia_tokens_saida}")
        checar(r3.ia_provedor == "anthropic" and r3.ia_modelo == "modelo-caro",
               "o provedor/modelo de referencia continua sendo o da 1a etapa")

        # Etapa num modelo diferente: o custo de cada parcela usa o preco do
        # PROPRIO modelo, senao a soma ficaria errada nos dois sentidos.
        # Nome proprio: `antes` ja e usado nesta funcao para guardar o valor
        # original de IA_PRECOS_USD, e reaproveita-lo quebrava o `restaurar`
        # no fim (str esperado, int recebido).
        custo_antes = r3.ia_custo_usd
        custos.registrar_consumo(r3, "anthropic", "modelo-barato", etapa)
        db.commit()
        esperado = custo_antes + custos.calcular_custo("modelo-barato", etapa)
        checar(abs(r3.ia_custo_usd - esperado) < 1e-9,
               "etapa em modelo diferente soma pelo preco DELE",
               f"veio {r3.ia_custo_usd}, esperado {esperado}")

        r2 = RevisaoSCORM(
            usuario_id=admin.id, projeto_id=projeto.id,
            nome_arquivo_original="d.zip", caminho_arquivo_temp="/tmp/d.zip",
            status=StatusRevisao.REVISANDO_IA,
        )
        db.add(r2)
        db.commit()
        custos.registrar_consumo(r2, "anthropic", "modelo-sem-preco", uso)
        db.commit()
        checar(r2.ia_custo_usd is None and r2.ia_tokens_entrada == 1_000_000,
               "modelo sem preco: tokens gravados, custo nulo (nao zero)")

        # --- o ponto central: cancelamento e falha TAMBEM registram ---------
        import logging

        from app.worker import tasks

        # As falhas abaixo sao PROVOCADAS; o `logger.exception` do worker
        # imprimiria tracebacks assustadores no meio de um teste que passa.
        logging.getLogger("app.worker.tasks").setLevel(logging.CRITICAL)

        originais = (tasks.criar_provedor, tasks._abortar_se_cancelada,
                     tasks.definir_detalhe)
        capturado: list[tuple] = []
        try:
            tasks._abortar_se_cancelada = lambda *a, **k: None
            tasks.definir_detalhe = lambda *a, **k: None
            fragmentos = [{"id": 1, "arquivo": "a.html", "texto": "ola"}]

            for descricao, erro in (
                ("concluida", None),
                ("cancelada pelo usuario", RevisaoCancelada),
                ("falha do provedor", RuntimeError),
            ):
                capturado.clear()
                provedor = ProvedorDeTeste(uso, erro)
                # `*a, **kw`: o dubla nao deve afirmar a ASSINATURA de
                # `criar_provedor`, so devolver um provedor. A versao anterior
                # (`lambda p=provedor: p`) aceitava no maximo um argumento
                # posicional e quebrou com TypeError quando o CFG-1 passou a
                # resolver provedor e modelo antes de chamar — seis
                # verificacoes vermelhas por uma mudanca que nao tinha nada a
                # ver com custo.
                tasks.criar_provedor = lambda *a, **kw: provedor
                try:
                    tasks._revisar_fragmentos(
                        fragmentos, [], 1,
                        ao_consumir=lambda *args: capturado.append(args),
                    )
                except Exception:
                    pass
                checar(len(capturado) == 1 and capturado[0][2].total == uso.total,
                       f"revisao {descricao}: o consumo foi registrado mesmo assim")
                checar(provedor.fechado,
                       f"revisao {descricao}: o provedor foi fechado (W.4)")
        finally:
            (tasks.criar_provedor, tasks._abortar_se_cancelada,
             tasks.definir_detalhe) = originais
        db.close()
    finally:
        restaurar("IA_PRECOS_USD", antes)


# ---------------------------------------------------------------------------
# 8. Painel do Admin
# ---------------------------------------------------------------------------
def teste_pior_caso_por_revisao() -> None:
    """
    O teto de UMA revisao (P1.2) — a pergunta que o teto MENSAL nao responde.

    O teto do OPS-1 e mensal e so age DEPOIS: ele bloqueia o proximo upload
    quando o mes ja estourou, e nao impede que uma unica revisao consuma o mes
    de uma vez. E em 2026-08-28 a conta mudou sozinha, sem ninguem mexer em
    configuracao nenhuma: a revisao de texto passou a fazer duas passadas, e o
    pior caso por revisao DOBROU.

    O que esta secao trava, em ordem de dano:

    1. **As passadas entrarem na conta.** Uma estimativa que ignore
       `IA_PASSADAS_TEXTO` diz metade do valor e continua parecendo certa —
       e o pedido do release exige explicitamente que as duas passadas entrem.
    2. **A comparacao com o teto mensal.** Configuracao em que uma revisao
       sozinha estoura o mes torna o freio uma formalidade.
    3. **Nao apresentar estimativa como cobranca.** O texto que vai para quem
       le tem de dizer que e teto, nao previsao.
    """
    secao("P1.2. Pior caso de UMA revisao (o que o teto mensal nao ve)")

    # O PRECO E O MODELO SAO FIXADOS AQUI, e nao e conveniencia.
    #
    # Esta secao ficou VERMELHA SO NA CI em 2026-09-01: desde o A6 o pior caso
    # deriva do preco de tabela, e sem `IA_PRECOS_USD` ele e NAO ESTIMAVEL
    # (`usd is None`) — entao `2 * uma.usd` estourava `TypeError`. Na maquina
    # de quem programa o `.env` tem a tabela e o ramo nulo nunca era
    # percorrido. E a armadilha do `testar_parecer` outra vez: teste que
    # afirma o ambiente de quem roda fica verde num lugar e vermelho no outro.
    #
    # **O dubla de `resolver` e a parte que importa, e nao a variavel de
    # ambiente.** `pior_caso_por_revisao` resolve o modelo por
    # `config_ia.resolver(tipo)`, e `resolver` com `db=None` ABRE SESSAO NO
    # BANCO REAL — entao esta secao estava lendo a configuracao de IA da
    # maquina de quem roda. Aqui, com um `claude-opus-5` gravado na tabela
    # `configuracoes_ia` para 'visual', o pior caso saia nulo; na CI, sem banco
    # e sem `.env`, saia nulo por outro caminho. Verde em lugar nenhum pelo
    # motivo certo. E a mesma correcao que o `testar_experimento_lote` recebeu
    # em 2026-08-15, depois de seis pushes com a CI vermelha.
    def _resolver_fixo(tipo, db=None):
        return ("anthropic", "claude-sonnet-5")

    precos_antes = com_precos({"claude-sonnet-5": {"entrada": 3.0,
                                                   "saida": 15.0}})
    from app.services import config_ia as _cfg
    resolver_antes = _cfg.resolver
    _cfg.resolver = _resolver_fixo
    try:
        _teste_pior_caso_com_preco_fixo()
    finally:
        _cfg.resolver = resolver_antes
        restaurar("IA_PRECOS_USD", precos_antes)

    # --- E o estado que a CI descobriu, agora com asercao PROPRIA ---------
    #
    # Sem preco na tabela, o pior caso NAO E ZERO: e nao estimavel. Zero diria
    # "cabe no teto" sobre o que ninguem consegue estimar, que e exatamente o
    # freio do OPS-1 parando de contar em silencio. Isto tinha de ser
    # verificado de proposito — ate 2026-09-01 o unico lugar que exercitava o
    # ramo era a CI, por acidente de nao ter `.env`, e o acidente derrubava o
    # script antes de chegar a qualquer conclusao.
    def _resolver_sem_preco(tipo, db=None):
        return ("anthropic", "modelo-que-nao-esta-na-tabela")

    precos_antes = com_precos(None)
    resolver_antes = _cfg.resolver
    _cfg.resolver = _resolver_sem_preco
    try:
        sem_preco = custos.pior_caso_por_revisao(
            max_lotes=10, passadas=2, visual_ativa=False, parecer_ativo=False,
        )
        checar(sem_preco.usd is None,
               "modelo fora de IA_PRECOS_USD torna o pior caso NAO ESTIMAVEL "
               "(nulo), e nao zero — zero diria 'cabe no teto' sobre o que "
               "ninguem consegue estimar", f"usd={sem_preco.usd!r}")
        checar(sem_preco.chamadas_texto == 20,
               "e as CHAMADAS continuam sendo contadas — o que falta e o "
               "preco, nao o trabalho; sem isto o painel diria que a revisao "
               "nao faz nada", f"chamadas={sem_preco.chamadas_texto}")
        checar("estim" in (sem_preco.resumo or "").lower()
               or "preco" in (sem_preco.resumo or "").lower(),
               "e o resumo DIZ que nao da para estimar, em vez de omitir",
               f"resumo={sem_preco.resumo!r}")
        # A configuracao absurda nao pode acusar sobre um numero que nao
        # existe: sem preco, ela fica CALADA em vez de inventar orcamento.
        absurda = custos.configuracao_absurda()
        checar(absurda is None,
               "e `configuracao_absurda` fica CALADA sem preco (devolve None), "
               "em vez de acusar comparando com nulo — sem numero para "
               "comparar ela nao inventa orcamento", f"absurda={absurda!r}")
    finally:
        _cfg.resolver = resolver_antes
        restaurar("IA_PRECOS_USD", precos_antes)


def _teste_pior_caso_com_preco_fixo() -> None:
    """O corpo original da P1.2, agora com preco garantido pelo chamador."""
    # --- As passadas MULTIPLICAM ------------------------------------------
    uma = custos.pior_caso_por_revisao(
        max_lotes=10, passadas=1, visual_ativa=False, parecer_ativo=False,
    )
    duas = custos.pior_caso_por_revisao(
        max_lotes=10, passadas=2, visual_ativa=False, parecer_ativo=False,
    )
    checar(uma.chamadas_texto == 10,
           "uma passada com 10 lotes = 10 chamadas de texto",
           str(uma.chamadas_texto))
    checar(duas.chamadas_texto == 20,
           "duas passadas com os MESMOS 10 lotes = 20 chamadas — a passada "
           "multiplica, e e o que dobrou o pior caso em 28/08",
           str(duas.chamadas_texto))
    checar(abs(duas.usd - 2 * uma.usd) < 1e-9,
           "e o custo do pior caso dobra junto — uma estimativa que ignore "
           "as passadas diz METADE e continua parecendo certa",
           f"{uma.usd} -> {duas.usd}")

    # --- Visual e parecer entram, e so quando ligados ----------------------
    sem_visual = custos.pior_caso_por_revisao(
        max_lotes=1, passadas=1, visual_ativa=False, parecer_ativo=False,
    )
    com_visual = custos.pior_caso_por_revisao(
        max_lotes=1, passadas=1, max_telas=60, telas_por_chamada=4,
        visual_ativa=True, parecer_ativo=False,
    )
    checar(sem_visual.telas == 0 and sem_visual.chamadas_visual == 0,
           "analise visual desligada nao entra na conta",
           f"telas={sem_visual.telas}")
    checar(com_visual.telas == 60 and com_visual.chamadas_visual == 15,
           "ligada, entra pelo TETO de telas e pelo agrupamento por chamada "
           "(60 telas / 4 por chamada = 15)",
           f"telas={com_visual.telas} chamadas={com_visual.chamadas_visual}")
    checar(com_visual.usd > sem_visual.usd,
           "e o pior caso sobe com ela", f"{sem_visual.usd} -> {com_visual.usd}")

    com_parecer = custos.pior_caso_por_revisao(
        max_lotes=1, passadas=1, visual_ativa=False, parecer_ativo=True,
    )
    checar(com_parecer.usd > sem_visual.usd and com_parecer.parecer,
           "o parecer tambem entra quando ligado",
           f"{sem_visual.usd} -> {com_parecer.usd}")

    # --- Os fatores viajam junto ------------------------------------------
    # Um numero sozinho nao permite conferir nada, e este e um numero que
    # ninguem verifica de cabeca.
    # A6 (2026-09-01): os fatores passaram a incluir o MODELO de cada etapa.
    # Antes eram tres constantes em dolar, e o numero nao mudava quando o
    # preco ou o modelo mudavam — o freio era cego justamente as duas coisas
    # que determinam o custo. Agora o preco por unidade e DERIVADO, entao ele
    # so pode ser conferido junto do modelo de onde saiu.
    checar(set(duas.fatores) == {"usd_por_lote_texto", "usd_por_tela",
                                 "usd_parecer", "modelo_texto",
                                 "modelo_visual"},
           "o resultado carrega os fatores que o produziram — inclusive o "
           "MODELO de cada etapa, sem o qual o preco derivado nao e "
           "conferivel", str(duas.fatores))
    checar("passada" in duas.resumo and "chamadas de texto" in duas.resumo,
           "e o resumo em uma linha diz de onde o valor veio", duas.resumo)


    # --- A6 (2026-09-01): o pior caso DEPENDE do preco e do modelo --------
    #
    # Ate esta data ele somava tres constantes em DOLAR, medidas contra o
    # Sonnet 5 a US$ 2/10 — o preco promocional que venceu em 31/08. Trocar a
    # tabela no `.env` nao mudava o resultado; trocar para o Opus (2,5x)
    # tambem nao. O freio que existe para impedir que UMA revisao consuma o
    # mes era cego exatamente as duas coisas que determinam o custo.
    #
    # Estas verificacoes so fazem sentido juntas: a primeira prova que o
    # numero se move, e a segunda, que ele se move na PROPORCAO certa. Sem a
    # segunda, uma implementacao que somasse um centavo por engano passaria.
    secao("A6. O pior caso responde ao preco e ao modelo")

    guardados = {k: os.environ.get(k) for k in
                 ("IA_PRECOS_USD", "IA_TEXTO_MODELO", "IA_VISUAL_MODELO")}
    try:
        os.environ["IA_TEXTO_MODELO"] = "claude-sonnet-5"
        os.environ.pop("IA_VISUAL_MODELO", None)

        def com_preco(entrada: float, saida: float):
            os.environ["IA_PRECOS_USD"] = json.dumps(
                {"claude-sonnet-5": {"entrada": entrada, "saida": saida}}
            )
            return custos.pior_caso_por_revisao(
                max_lotes=10, passadas=2, visual_ativa=False,
                parecer_ativo=False, modelo="claude-sonnet-5",
            )

        promocional = com_preco(2, 10)     # ate 31/08/2026
        vigente = com_preco(3, 15)         # a partir de 01/09/2026

        checar(promocional.usd is not None and vigente.usd is not None,
               "os dois cenarios sao estimaveis", f"{promocional.usd} / {vigente.usd}")
        checar(vigente.usd > promocional.usd,
               "o preco NOVO produz um pior caso MAIOR — antes o numero era o "
               "mesmo nos dois, e o freio nao percebia o reajuste",
               f"{promocional.usd:.2f} -> {vigente.usd:.2f}")
        checar(abs(vigente.usd - 1.5 * promocional.usd) < 1e-6,
               "e na proporcao exata do reajuste (+50%): um numero que so "
               "'sobe um pouco' esconderia um erro de derivacao",
               f"{promocional.usd:.4f} * 1,5 = {1.5 * promocional.usd:.4f}, "
               f"deu {vigente.usd:.4f}")

        # Modelo mais caro, mesma configuracao.
        os.environ["IA_PRECOS_USD"] = json.dumps({
            "claude-sonnet-5": {"entrada": 3, "saida": 15},
            "claude-opus-5": {"entrada": 5, "saida": 25},
        })
        opus = custos.pior_caso_por_revisao(
            max_lotes=10, passadas=2, visual_ativa=False, parecer_ativo=False,
            modelo="claude-opus-5",
        )
        checar(opus.usd > vigente.usd,
               "trocar para um modelo mais caro sobe o pior caso — antes nao "
               "mudava nada", f"{vigente.usd:.2f} -> {opus.usd:.2f}")
        checar(opus.fatores["modelo_texto"] == "claude-opus-5",
               "e o modelo usado na conta fica registrado nos fatores",
               str(opus.fatores.get("modelo_texto")))

        # --- Modelo SEM preco: nao estimavel, e nunca zero ---------------
        # Zero seria a pior resposta possivel: diria "cabe no teto" sobre uma
        # configuracao que ninguem consegue estimar. E o mesmo raciocinio de
        # `ia_custo_usd` nulo — "sem preco configurado" nao e "de graca".
        os.environ["IA_PRECOS_USD"] = "{}"
        sem_preco = custos.pior_caso_por_revisao(
            max_lotes=10, passadas=2, visual_ativa=False, parecer_ativo=False,
            modelo="modelo-que-ninguem-precificou",
        )
        checar(sem_preco.usd is None,
               "modelo sem preco em IA_PRECOS_USD devolve NAO ESTIMAVEL, e "
               "nao zero — zero diria 'cabe no teto' sobre o que ninguem "
               "consegue estimar", str(sem_preco.usd))
        checar("NAO ESTIMAVEL" in sem_preco.resumo,
               "e o resumo diz isso em vez de imprimir US$ 0,00",
               sem_preco.resumo[:110])

        os.environ["IA_TETO_USD_ANTHROPIC"] = "0.01"
        checar(custos.configuracao_absurda("anthropic") is None,
               "e a checagem de configuracao absurda fica CALADA quando nao "
               "da para estimar — acusar sem numero seria alarme sem base")
    finally:
        for chave, valor in guardados.items():
            if valor is None:
                os.environ.pop(chave, None)
            else:
                os.environ[chave] = valor

    # --- Configuracao absurda ---------------------------------------------
    guardado = os.environ.get("IA_TETO_USD_ANTHROPIC")
    guardadas_lotes = os.environ.get("IA_MAX_LOTES")
    try:
        os.environ["IA_TETO_USD_ANTHROPIC"] = "50"
        checar(custos.configuracao_absurda("anthropic") is None,
               "configuracao normal contra teto de US$ 50: nada a declarar",
               str(custos.configuracao_absurda("anthropic")))

        # Teto minusculo: qualquer revisao o estoura.
        os.environ["IA_TETO_USD_ANTHROPIC"] = "0.01"
        aviso = custos.configuracao_absurda("anthropic")
        if checar(aviso is not None,
                  "uma revisao que sozinha passa do teto MENSAL e acusada — "
                  "senao o freio bloquearia so a SEGUNDA revisao, depois de a "
                  "primeira ja ter gasto o mes"):
            checar("mensal" in aviso.lower(),
                   "e a mensagem explica que o teto comparado e o do MES",
                   aviso[:160])
            checar("IA_PASSADAS_TEXTO" in aviso,
                   "e nomeia as alavancas que reduzem o pior caso, incluindo "
                   "as passadas", aviso[:200])

        # Sem teto mensal nao ha com o que comparar, e inventar um numero
        # absoluto seria escolher orcamento no lugar de quem opera.
        os.environ.pop("IA_TETO_USD_ANTHROPIC", None)
        checar(custos.configuracao_absurda("anthropic") is None,
               "sem teto mensal configurado, a checagem fica CALADA em vez de "
               "inventar um orcamento")
    finally:
        if guardado is None:
            os.environ.pop("IA_TETO_USD_ANTHROPIC", None)
        else:
            os.environ["IA_TETO_USD_ANTHROPIC"] = guardado
        if guardadas_lotes is None:
            os.environ.pop("IA_MAX_LOTES", None)
        else:
            os.environ["IA_MAX_LOTES"] = guardadas_lotes


def teste_provedor_unico() -> None:
    """
    A decisao de operacao de 2026-09-08: *"so usaremos a chave da anthropic
    neste lancamento controlado, independente do estilo que sera revisado"*.

    Por que isto e uma verificacao de CUSTO e nao de configuracao
    -------------------------------------------------------------
    `consumo_do_mes` agrega por `revisoes_scorm.ia_provedor`, e
    `registrar_consumo` grava essa coluna na PRIMEIRA etapa que consome (o
    limite esta declarado na docstring dela desde 2026-08-02). Com texto num
    provedor e telas em outro, a revisao inteira — as duas parcelas — conta no
    teto de um so, e o teto do outro conta ZERO. O freio que existe para
    impedir estouro fica cego exatamente na configuracao que a tela do CFG-1
    oferece desde 2026-08-06.

    A docstring de `registrar_consumo` dizia *"hoje isso nao acontece:
    IA_VISUAL_PROVEDOR e IA_GUIA_PROVEDOR caem no provedor de texto quando nao
    configurados"*. A frase envelheceu com o CFG-1: hoje a escolha por tipo
    tambem mora no BANCO, e uma linha em `configuracoes_ia` produz o cenario
    sem ninguem tocar no `.env`.

    Enquanto a decisao vale, ela deixa de ser combinado verbal e passa a ser
    coisa que o sistema confere e declara. **Aviso, nunca recusa de boot**: a
    licao de 2026-09-04 e que guarda escrita para proteger producao vira a
    interrupcao da estreia quando ninguem a leu antes.

    As DUAS origens sao exercitadas, porque sao dois caminhos diferentes para o
    mesmo estado e um teste de um so ficaria verde com o outro quebrado.
    """
    secao("9. Provedor unico: a decisao de operacao virou verificacao")

    from app.db.models import ConfiguracaoIA
    from app.services import ia as svc_ia

    # A TABELA DE PRECOS E FIXADA AQUI, e isto e o conserto de um defeito
    # real desta secao (2026-09-09)
    # ----------------------------------------------------------------------
    # A primeira versao chamava `custos.tabela_precos()` direto, que le
    # `IA_PRECOS_USD` do ambiente. Na maquina de quem programa a variavel
    # existe (vem do `.env`) e o teste passava; **na CI ela nao existe em
    # lugar nenhum** — zero ocorrencias no `verificacao.yml`, e nao ha `.env`
    # —, entao a tabela vinha vazia, `candidatos` ficava com zero itens e a
    # asercao falhava.
    #
    # Custo do descuido: a CI ficou VERMELHA em `master` por quatro pushes,
    # incluindo o commit que foi para producao. E o vermelho nao e o custo —
    # o custo e o que ele esconde: este e o **23o de 52 passos**, e os **29
    # seguintes nao rodaram**, entre eles `testar_admin`, `testar_falhas`, o
    # `testar_e2e` (o caminho inteiro com duble de IA) e o piso de cobertura.
    # E a licao do CI-1 (2026-08-05) e da vermelha de seis pushes (12/08),
    # acontecendo pela terceira vez.
    #
    # E a familia e a mesma das duas anteriores: **teste que afirma o estado
    # do ambiente de quem roda**. O `testar_parecer` ficou vermelho no dia em
    # que o responsavel ligou o parecer; o `testar_experimento_lote` resolveu
    # exatamente isto em 15/08, fixando a tabela no topo do script. O helper
    # `com_precos()` existe neste arquivo desde sempre e todas as outras
    # secoes o usam — esta simplesmente nao usava.
    #
    # Fixar a tabela NAO relaxa a asercao: ela continua DERIVANDO qual e o
    # modelo mais caro em vez de chumbar o nome, entao segue pegando o dia em
    # que `MODELOS_PADRAO["anthropic"]` deixar de ser ele — que e o risco de
    # 1,667x em silencio que ela existe para vigiar.
    precos_antes = com_precos(PRECOS_CLAUDE)

    guardados = {
        v: os.environ.get(v)
        for v in ("IA_TEXTO_PROVEDOR", "IA_VISUAL_PROVEDOR", "IA_GUIA_PROVEDOR",
                  "IA_TEXTO_MODELO", "IA_VISUAL_MODELO", "IA_GUIA_MODELO")
    }
    db, admin, projeto = montar_banco()
    try:
        # Este teste NAO pode afirmar o estado do `.env` de quem roda — e a
        # armadilha do `testar_parecer`, que ficou vermelho no dia em que o
        # responsavel ligou o parecer. Os tres valores sao fixados aqui.
        os.environ["IA_TEXTO_PROVEDOR"] = "anthropic"
        os.environ.pop("IA_VISUAL_PROVEDOR", None)
        os.environ.pop("IA_GUIA_PROVEDOR", None)

        quadro = custos.conferir_provedor_unico(db)
        checar(set(quadro["por_tipo"]) == set(ConfiguracaoIA.TIPOS),
               "o quadro cobre TODO tipo de tarefa que o sistema conhece",
               f"quadro={sorted(quadro['por_tipo'])} "
               f"tipos={sorted(ConfiguracaoIA.TIPOS)}")
        checar(quadro["unico"] is True,
               "com so o provedor de texto definido, os tres tipos caem nele "
               "e a configuracao e UNICA", str(quadro))
        checar(quadro["aviso"] is None,
               "e nao ha aviso: configuracao coerente nao pode gritar, senao "
               "quem opera aprende a ignorar o painel", str(quadro["aviso"]))

        # --- Origem 1: o `.env` --------------------------------------------
        os.environ["IA_VISUAL_PROVEDOR"] = "gemini"
        quadro = custos.conferir_provedor_unico(db)
        checar(quadro["unico"] is False,
               "telas em outro provedor pelo `.env` quebra a unicidade",
               str(quadro))
        aviso = quadro["aviso"] or ""
        checar("gemini" in aviso and "anthropic" in aviso,
               "e o aviso NOMEIA os dois provedores em jogo",
               "sem os nomes, quem le nao sabe onde mexer")
        checar("teto" in aviso.lower(),
               "e diz que a consequencia e no TETO, nao so que esta diferente",
               "'configuracao divergente' nao explica por que importa")
        os.environ.pop("IA_VISUAL_PROVEDOR", None)

        # --- Origem 2: o BANCO (o vetor que o CFG-1 abriu) -----------------
        checar(custos.conferir_provedor_unico(db)["unico"] is True,
               "removida a variavel, a unicidade volta — o quadro le a "
               "configuracao viva, nao um valor congelado no import")
        db.add(ConfiguracaoIA(tipo="visual", provedor="gemini",
                              modelo="gemini-3.5-flash"))
        db.commit()
        quadro = custos.conferir_provedor_unico(db)
        checar(quadro["unico"] is False,
               "uma linha em `configuracoes_ia` produz o MESMO estado sem "
               "ninguem tocar no `.env` — e o caminho que a tela oferece",
               str(quadro))
        checar(quadro["por_tipo"].get("visual") == "gemini",
               "e o quadro atribui o provedor ao tipo certo",
               str(quadro["por_tipo"]))

        # --- A metade do MODELO (2026-09-08, fim da noite) -----------------
        # A primeira versao desta funcao olhava so PROVEDOR, porque a decisao
        # daquela manha era sobre a chave ("so a anthropic"). Horas depois a
        # decisao virou **"tudo com sonnet, para manter o gasto
        # pre-definido"** — e ai quem decide o gasto e o MODELO, nao o
        # provedor: `claude-opus-5` custa 5/25 contra 3/15, exatamente 1,667x,
        # e leva o pior caso por revisao de US$ 14,43 para US$ 24,05.
        #
        # Com os tres tipos no mesmo provedor e modelos diferentes, a
        # verificacao anterior dizia "esta coerente" — verdade sobre a
        # pergunta dela, e irrelevante para a pergunta que passou a importar.
        # No banco de desenvolvimento a linha `visual` estava justamente em
        # `claude-opus-5`, e nada avisava.
        #
        # A unicidade de PROVEDOR e a de MODELO ficam SEPARADAS de proposito:
        # a primeira e sobre atribuicao de teto (o gasto conta no provedor
        # errado), a segunda e sobre quanto se gasta. Juntar as duas num
        # booleano faria o aviso de uma falar pela outra.
        # Bloco AUTOCONTIDO: o bloco anterior deixou uma linha `visual`
        # no banco, e ela venceria o `.env` (precedencia do CFG-1) — o
        # teste mediria a heranca em vez da regra. Vazamento de estado
        # entre blocos do mesmo teste e a forma silenciosa de medir outra
        # coisa, e foi o que aconteceu na primeira execucao desta secao.
        db.query(ConfiguracaoIA).delete()
        db.commit()
        # Os TRES sao fixados, e a razao e um achado desta rodada (abaixo):
        # ausencia de `IA_VISUAL_MODELO`/`IA_GUIA_MODELO` NAO cai no modelo de
        # texto — cai no padrao do provedor. Um teste que so definisse o de
        # texto mediria o padrao e chamaria isso de "modelo unico".
        for _v in ("IA_TEXTO_MODELO", "IA_VISUAL_MODELO", "IA_GUIA_MODELO"):
            os.environ[_v] = "claude-sonnet-5"

        quadro = custos.conferir_provedor_unico(db)
        checar(set(quadro["modelo_por_tipo"]) == set(ConfiguracaoIA.TIPOS),
               "o quadro traz o MODELO de cada tipo, nao so o provedor",
               str(quadro.get("modelo_por_tipo")))
        checar(quadro["modelo_unico"] is True,
               "com um modelo so definido, os tres tipos caem nele",
               str(quadro["modelo_por_tipo"]))
        checar(quadro["aviso_modelo"] is None,
               "e nao ha aviso de modelo quando estao todos iguais")

        os.environ["IA_VISUAL_MODELO"] = "claude-opus-5"
        quadro = custos.conferir_provedor_unico(db)
        checar(quadro["modelo_unico"] is False,
               "telas num modelo mais caro quebra a unicidade de MODELO",
               str(quadro["modelo_por_tipo"]))
        checar(quadro["unico"] is True,
               "e o PROVEDOR continua unico — as duas perguntas sao "
               "separadas, e confundi-las faria o aviso de uma falar pela "
               "outra", str(quadro))
        aviso_m = quadro["aviso_modelo"] or ""
        # Exige a forma `tipo=modelo`, e nao os nomes soltos. A primeira
        # versao pedia "claude-opus-5" e "claude-sonnet-5" no texto, e
        # passou VERDE com a mutacao que troca a lista por literal
        # "varios": os dois nomes continuavam na mensagem porque a frase
        # explicativa os cita como EXEMPLO de preco. A assercao media a
        # frase fixa, nao a configuracao lida — verde pelo motivo errado,
        # a familia que este projeto persegue desde 2026-08-02.
        checar("visual=claude-opus-5" in aviso_m
               and "texto=claude-sonnet-5" in aviso_m,
               "e o aviso de modelo diz QUAL tipo esta em QUAL modelo",
               f"aviso={aviso_m[:160]!r}")
        checar("gast" in aviso_m.lower() or "custo" in aviso_m.lower(),
               "e diz que a consequencia e de GASTO, nao so que esta "
               "diferente",
               "'configuracao divergente' nao explica por que importa")
        os.environ["IA_VISUAL_MODELO"] = "claude-sonnet-5"

        # --- O padrao do provedor e o modelo MAIS CARO (achado, 2026-09-08) -
        # `MODELOS_PADRAO["anthropic"]` e `claude-opus-5`. Isso decide dinheiro
        # em dois caminhos que ninguem percorre de proposito:
        #
        #   1. `IA_VISUAL_MODELO` / `IA_GUIA_MODELO` ausentes — a cadeia
        #      daqueles dois NAO cai no modelo de texto, cai no padrao;
        #   2. a tela do CFG-1 escolhendo o PROVEDOR sem escolher o modelo —
        #      ali o modelo vem do banco ou do padrao do provedor, jamais do
        #      `.env` (a regra que impede de reconstruir o cruzamento da #47).
        #
        # Nos dois, o caminho de menor esforco entrega o modelo 1,667x mais
        # caro em silencio. E provavelmente por isso que a linha `visual` do
        # banco de desenvolvimento estava em `claude-opus-5`: ninguem escolheu.
        #
        # A verificacao NAO chumba o nome do modelo: ela DERIVA quem e o mais
        # caro da tabela de precos. Assim ela continua verdadeira se o padrao
        # mudar ou se a tabela mudar — e fica vermelha no dia em que a
        # afirmacao deixar de valer, que e quando alguem precisa reler isto.
        def mais_caro_de(tabela: dict) -> str:
            """O modelo claude de saida mais caro da tabela dada."""
            claudes = {m: p for m, p in tabela.items() if m.startswith("claude-")}
            return max(claudes, key=lambda m: claudes[m]["saida"], default="")

        # A DERIVACAO se autotesta, com uma tabela INVERTIDA
        # ---------------------------------------------------
        # Uma mutacao de 2026-09-09 chumbou `mais_caro = "claude-opus-5"` e
        # passou VERDE: hoje o valor derivado e o mesmo, entao a asercao
        # principal nao distingue "derivou" de "adivinhou". A diferenca so
        # aparece no dia em que a tabela mudar — que e exatamente o dia em que
        # ela precisa funcionar. Com a tabela invertida, quem chuta um nome
        # fica vermelho aqui.
        invertida = {"claude-sonnet-5": {"entrada": 9, "saida": 99},
                     "claude-opus-5": {"entrada": 1, "saida": 2}}
        checar(mais_caro_de(invertida) == "claude-sonnet-5",
               "a regra do 'mais caro' segue a TABELA e nao um nome chumbado "
               "(conferido com os precos invertidos)",
               f"com a tabela invertida deu {mais_caro_de(invertida)!r}")

        precos = custos.tabela_precos()
        padrao_anthropic = svc_ia.MODELOS_PADRAO.get("anthropic", "")
        candidatos = {m: p for m, p in precos.items() if m.startswith("claude-")}
        if checar(len(candidatos) >= 2,
                  f"ha {len(candidatos)} modelos claude com preco, entao da "
                  "para dizer qual e o mais caro",
                  "com um modelo so a comparacao nao significa nada"):
            mais_caro = mais_caro_de(precos)
            checar(padrao_anthropic == mais_caro,
                   f"o padrao do provedor anthropic ({padrao_anthropic}) e o "
                   f"modelo MAIS CARO com preco configurado — quem escolhe o "
                   f"provedor sem escolher o modelo paga o mais alto",
                   f"padrao={padrao_anthropic} mais_caro={mais_caro}; se isto "
                   "mudou, a decisao de 2026-09-08 ('tudo sonnet') deixou de "
                   "exigir escolha explicita de modelo e o comentario acima "
                   "precisa ser reescrito")

        # --- O ELO: o painel CARREGA o aviso -------------------------------
        # A divergencia de PROVEDOR e recriada aqui: o bloco do modelo apagou
        # as linhas da configuracao, e sem isto o painel estaria coerente e a
        # verificacao mediria o silencio em vez do aviso.
        db.add(ConfiguracaoIA(tipo="visual", provedor="gemini",
                              modelo="gemini-3.5-flash"))
        db.commit()
        # Sem esta parte, `conferir_provedor_unico` seria capacidade sem
        # consumidor — a familia do `progresso.tocar()` e do
        # `REVISAO_REPROCESSAR`, que passa por toda assercao de API.
        from fastapi.testclient import TestClient

        from app.api.dependencies import get_current_active_user
        from app.db.database import get_db
        from app.main import app

        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_active_user] = lambda: admin
        try:
            dados = TestClient(app).get("/api/v1/admin/custos").json()
            checar("provedores DIFERENTES" in dados["aviso"],
                   "o painel do Admin CARREGA o aviso — a verificacao chega a "
                   "quem opera, e nao so ao log",
                   f"aviso={dados['aviso'][:160]!r}")
            checar("nao e o saldo" in dados["aviso"],
                   "sem apagar o aviso que ja estava la (estimativa != saldo)")
        finally:
            app.dependency_overrides.clear()
    finally:
        restaurar("IA_PRECOS_USD", precos_antes)
        for v, antigo in guardados.items():
            if antigo is None:
                os.environ.pop(v, None)
            else:
                os.environ[v] = antigo
        db.close()


def teste_painel() -> None:
    secao("8. Painel de custos: so o Admin ve")

    from fastapi.testclient import TestClient

    from app.api.dependencies import get_current_active_user
    from app.db.database import get_db
    from app.main import app

    db, admin, projeto = montar_banco()
    revisao(db, projeto, admin, provedor="anthropic", modelo="modelo-caro",
            custo=3.5, quando=datetime.now(timezone.utc))

    comum = Usuario(email="di@revvo.com.br", senha_hash="x",
                    role=RoleUsuario.DI, is_active=True)
    db.add(comum)
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    try:
        app.dependency_overrides[get_current_active_user] = lambda: comum
        cliente = TestClient(app)
        r = cliente.get("/api/v1/admin/custos")
        checar(r.status_code == 403,
               "usuario nao-admin recebe 403 (a tela some sozinha)",
               f"veio {r.status_code}")

        app.dependency_overrides[get_current_active_user] = lambda: admin
        r = cliente.get("/api/v1/admin/custos")
        checar(r.status_code == 200, "admin recebe o painel", f"veio {r.status_code}")
        dados = r.json()
        nomes = [p["provedor"] for p in dados["provedores"]]
        # Comparado contra a FABRICA, e nao contra uma lista escrita aqui: o
        # painel de custo tem de crescer junto com os provedores suportados. A
        # lista chumbada (`["anthropic", "gemini"]`) ficou vermelha no dia em
        # que a OpenAI entrou — e o vermelho estava certo pelo motivo errado: o
        # painel JA mostrava os tres, era o teste que afirmava dois.
        from app.services.ia import provedores_conhecidos

        checar(sorted(nomes) == sorted(provedores_conhecidos()),
               "TODO provedor que a fabrica conhece aparece no painel, mesmo o "
               "que nao gastou nada — provedor invisivel e gasto que ninguem "
               "soma", f"painel={nomes} fabrica={list(provedores_conhecidos())}")
        checar(sum(1 for p in dados["provedores"] if p["ativo"]) == 1,
               "exatamente um provedor e marcado como ativo")
        checar(dados["ultimas_revisoes"] and
               dados["ultimas_revisoes"][0]["custo_usd"] == 3.5,
               "a revisao com consumo aparece na lista")
        checar("nao e o saldo" in dados["aviso"],
               "o painel avisa que o numero e estimativa, nao saldo do fornecedor")
    finally:
        app.dependency_overrides.clear()
        db.close()


# ---------------------------------------------------------------------------
def main() -> int:
    print("=" * 70)
    print("TESTE DO TETO E ALERTA DE CUSTO DE IA (P0.12) — CUSTO ZERO")
    print("=" * 70)

    teste_precos()
    teste_calculo()
    teste_teto()
    teste_consumo()
    teste_limiares()
    teste_bloqueio()
    teste_registro_consumo()
    teste_painel()
    teste_provedor_unico()
    teste_pior_caso_por_revisao()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{len(_falhas)} VERIFICACAO(OES) FALHARAM de {_ok + len(_falhas)}:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1

    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
