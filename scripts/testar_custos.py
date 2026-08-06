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
