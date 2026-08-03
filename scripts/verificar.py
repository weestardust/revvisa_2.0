"""
scripts/verificar.py
====================

Diagnostico do ambiente: diz, em portugues claro, o que esta funcionando e o
que falta. Rode sempre que algo parecer errado.

    python -m scripts.verificar

Ou, no Windows, duplo clique em `verificar.bat`.
"""

import os
import socket
import sqlite3


VERDE = "  [OK]   "
VERMELHO = "  [FALTA]"
AVISO = "  [!]    "


def _porta_aberta(host: str, porta: int, timeout: float = 3.0) -> bool:
    """Tenta abrir uma conexao TCP — e como saber se um servico esta no ar."""
    try:
        with socket.create_connection((host, porta), timeout=timeout):
            return True
    except OSError:
        return False


def verificar_redis() -> bool:
    print("\n1. REDIS (a fila de tarefas)")
    if not _porta_aberta("127.0.0.1", 6379):
        print(f"{VERMELHO} Redis nao esta respondendo na porta 6379.")
        print("           -> Windows: Get-Service *memurai* | Start-Service")
        print("           -> Docker:  docker start redis-scorm")
        return False
    try:
        import redis

        r = redis.Redis(host="127.0.0.1", port=6379, db=0, socket_connect_timeout=3)
        r.ping()
        versao = r.info("server").get("redis_version", "?")
        print(f"{VERDE} Redis respondendo (versao {versao}).")
        return True
    except Exception as e:  # pragma: no cover - diagnostico
        print(f"{VERMELHO} Porta 6379 aberta, mas nao e um Redis valido: {e}")
        return False


def verificar_api() -> bool:
    print("\n2. JANELA 1 - API (uvicorn)")
    if _porta_aberta("127.0.0.1", 8000):
        print(f"{VERDE} API respondendo em http://127.0.0.1:8000/docs")
        return True
    print(f"{VERMELHO} API nao esta rodando.")
    print("           -> abra uma janela e rode: iniciar-api.bat")
    return False


def verificar_worker(tentativas: int = 4) -> bool:
    """
    Procura workers conectados a fila.

    Tenta varias vezes de proposito: o Celery gasta ~20s subindo (a etapa
    "mingle", em que procura outros workers, sozinha leva 10s). Uma unica
    tentativa daria "nenhum worker" para quem acabou de abrir a janela 2 —
    um falso negativo que confunde mais do que ajuda.
    """
    print("\n3. JANELA 2 - WORKER (celery)")
    try:
        from app.core.celery_app import celery_app
    except Exception as e:  # pragma: no cover - diagnostico
        print(f"{VERMELHO} Nao foi possivel carregar a configuracao da fila: {e}")
        return False

    for tentativa in range(1, tentativas + 1):
        try:
            respostas = celery_app.control.ping(timeout=5)
        except Exception as e:  # pragma: no cover - diagnostico
            print(f"{VERMELHO} Nao foi possivel consultar a fila: {e}")
            return False

        if respostas:
            nomes = ", ".join(sorted(n for r in respostas for n in r))
            print(f"{VERDE} {len(respostas)} worker(s) conectado(s): {nomes}")
            return True

        if tentativa < tentativas:
            print(f"{AVISO} Nenhuma resposta ainda (tentativa {tentativa}"
                  f"/{tentativas}) — o worker pode estar subindo. Aguardando...")

    print(f"{VERMELHO} Nenhum worker conectado a fila.")
    print("           Sem ele, os uploads ficam presos em 'Pendente' para sempre.")
    print("           -> abra OUTRA janela e rode: iniciar-worker.bat")
    print("           -> se a janela 2 estiver aberta, espere aparecer 'ready.'")
    print("              (o Celery leva ~20s para subir) e rode isto de novo.")
    return False


def verificar_chave_ia() -> bool:
    """
    Confere a credencial do provedor ATIVO (P7.1 / RF-052).

    Antes checava a Anthropic e nada mais. Com `IA_TEXTO_PROVEDOR=gemini`, isso
    daria verde com a chave errada e a revisao falharia depois — verificacao que
    passa quando o sistema nao funciona e pior do que verificacao nenhuma.

    O que este diagnostico NAO faz: chamar a API para provar que a chave vale.
    Seria a unica prova de verdade, mas custa credito. Aprendizado de
    2026-07-29: a chave estava valida e o MODELO nao estava liberado para o
    projeto (HTTP 404) — presenca de chave nunca significou "vai funcionar".
    """
    from app.services import ia

    provedor = ia.provedor_configurado()
    modelo = ia.modelo_configurado(provedor)
    print(f"\n4. CREDENCIAL DO PROVEDOR DE IA ({provedor})")

    if provedor not in ("anthropic", "gemini"):
        print(f"{VERMELHO} IA_TEXTO_PROVEDOR='{provedor}' nao e um provedor conhecido.")
        print("           -> use 'anthropic' (padrao) ou 'gemini'")
        return False

    if provedor == "anthropic":
        chave = os.getenv("ANTHROPIC_API_KEY", "")
        variavel, prefixo = "ANTHROPIC_API_KEY", "sk-ant-"
    else:
        chave = os.getenv("GEMINI_API_KEY", "")
        variavel, prefixo = "GEMINI_API_KEY", ""

    if not chave:
        print(f"{VERMELHO} {variavel} nao definida.")
        print("           -> confira o arquivo .env na pasta do projeto")
        return False
    if "cole-sua-chave" in chave or "cole-a-chave" in chave:
        print(f"{VERMELHO} A chave ainda e o texto de exemplo do .env.example.")
        return False
    if prefixo and not chave.startswith(prefixo):
        print(f"{AVISO} A chave nao comeca com '{prefixo}'. Confira se esta correta.")
        return False

    visivel = f"{chave[:11]}...{chave[-4:]}" if len(chave) > 20 else "***"
    print(f"{VERDE} Chave presente ({visivel}).")
    print(f"         Modelo configurado: {modelo}")
    if provedor != "anthropic":
        _relatar_uso_real(provedor, modelo)
    return True


def _relatar_uso_real(provedor: str, modelo: str) -> None:
    """
    Diz se ESTE provedor ja concluiu alguma revisao de verdade.

    Antes esta funcao afirmava, fixo no codigo, que "o provedor gemini nunca
    foi exercitado contra a API real". Virou mentira em 2026-08-01, quando a
    revisao #33 rodou no Gemini com 64.467 tokens de entrada — e um diagnostico
    que afirma o passado por texto fixo envelhece sem avisar ninguem. Agora ele
    PERGUNTA AO BANCO, que e quem sabe.
    """
    url = os.getenv("DATABASE_URL", "sqlite:///./scorm_review.db")
    if not url.startswith("sqlite"):
        return
    caminho = url.replace("sqlite:///", "").replace("./", "")
    if not os.path.exists(caminho):
        return
    try:
        import sqlite3

        conexao = sqlite3.connect(caminho)
        linha = conexao.execute(
            "select count(*), max(ia_tokens_entrada) from revisoes_scorm "
            "where ia_provedor = ? and ia_tokens_entrada > 0",
            (provedor,),
        ).fetchone()
        conexao.close()
    except Exception:  # pragma: no cover — diagnostico nao pode derrubar nada
        return

    quantas = linha[0] if linha else 0
    if quantas:
        print(f"{VERDE} Provedor {provedor} ja concluiu {quantas} revisao(oes) "
              f"real(is) (maior lote: {linha[1]:,} tokens de entrada).")
        print(f"           -> mas o modelo agora e '{modelo}'; se voce o trocou, "
              "isso ainda nao foi exercitado")
    else:
        print(f"{AVISO} Provedor {provedor} ainda nao concluiu nenhuma revisao "
              "real neste banco.")
        print("           -> presenca de chave nao garante modelo liberado")


def verificar_banco() -> bool:
    print("\n5. BANCO DE DADOS")
    caminho = os.getenv("DATABASE_URL", "sqlite:///./scorm_review.db")
    if not caminho.startswith("sqlite"):
        print(f"{AVISO} Banco nao-SQLite configurado; verificacao detalhada ignorada.")
        return True

    arquivo = caminho.split("///")[-1].lstrip("./")
    if not os.path.exists(arquivo):
        print(f"{VERMELHO} Arquivo '{arquivo}' nao existe.")
        print("           -> rode: python -m scripts.inicializar")
        return False

    con = sqlite3.connect(arquivo)
    try:
        tabelas = {
            t[0] for t in con.execute("select name from sqlite_master where type='table'")
        }
        faltando = {"usuarios", "projetos_cursos", "revisoes_scorm", "apontamentos"} - tabelas
        if faltando:
            print(f"{VERMELHO} Tabelas faltando: {', '.join(sorted(faltando))}")
            print("           -> rode: python -m scripts.inicializar")
            return False

        usuarios = con.execute("select count(*) from usuarios").fetchone()[0]
        projetos = con.execute("select count(*) from projetos_cursos").fetchone()[0]
        vinculos = con.execute("select count(*) from usuarios_projetos").fetchone()[0]
        print(f"{VERDE} Banco '{arquivo}' com as tabelas esperadas.")
        print(f"         usuarios={usuarios}  projetos={projetos}  vinculos={vinculos}")
        if usuarios == 0 or vinculos == 0:
            print(f"{AVISO} Sem usuario ou sem vinculo — rode: python -m scripts.inicializar")
            return False

        print("\n         Ultimas revisoes:")
        linhas = con.execute(
            "select id, status, nome_arquivo_original,"
            " (select count(*) from apontamentos a where a.revisao_id = r.id)"
            " from revisoes_scorm r order by id desc limit 5"
        ).fetchall()
        if not linhas:
            print("           (nenhuma revisao enviada ainda)")
        for rid, st, nome, qtd in linhas:
            print(f"           #{rid}  {st:<18} {nome}  ({qtd} apontamentos)")
        return True
    finally:
        con.close()


def verificar_migracoes() -> bool:
    """
    Confere se o banco esta na ultima migracao do Alembic.

    Um banco atras nas migracoes falha de um jeito enganoso: a coluna nova nao
    existe, e o erro aparece no meio de uma operacao qualquer ("no such column:
    ancora") longe da causa real. Melhor dizer aqui.
    """
    print("\n6. MIGRACOES DO BANCO (Alembic)")
    try:
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
        from sqlalchemy import create_engine

        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg = Config(os.path.join(raiz, "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(raiz, "alembic"))
        cabeca = ScriptDirectory.from_config(cfg).get_current_head()

        engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///./scorm_review.db"))
        with engine.connect() as conexao:
            atual = MigrationContext.configure(conexao).get_current_revision()
    except Exception as e:
        print(f"{AVISO} Nao foi possivel verificar: {e}")
        return True  # nao bloqueia o diagnostico do resto do ambiente

    if atual is None:
        print(f"{VERMELHO} Banco sem registro de versao.")
        print("           -> rode: .venv\\Scripts\\alembic stamp head")
        return False
    if atual != cabeca:
        print(f"{VERMELHO} Banco na revisao {atual}, mas a atual e {cabeca}.")
        print("           -> rode: .venv\\Scripts\\alembic upgrade head")
        return False

    print(f"{VERDE} Banco na ultima migracao ({atual}).")
    return True


def verificar_css() -> bool:
    """
    Confere se `app/static/app.css` cobre as classes usadas no HTML.

    Sem isto, acrescentar uma classe utilitaria nova no index.html so apareceria
    como elemento torto na tela — e provavelmente na frente de quem assiste a
    demonstracao. O gerador tambem acusa classe que ele nao sabe traduzir.
    """
    print("\n8. CSS DA INTERFACE")
    from scripts.gerar_css import CSS, gerar, HTML  # import local: evita ciclo

    if not os.path.exists(CSS):
        print(f"{VERMELHO} app/static/app.css nao existe.")
        print("           -> rode: python -m scripts.gerar_css")
        return False

    with open(HTML, encoding="utf-8") as f:
        esperado, desconhecidas = gerar(f.read())
    with open(CSS, encoding="utf-8") as f:
        atual = f.read()

    if desconhecidas:
        print(f"{VERMELHO} Classes sem regra no gerador: {', '.join(desconhecidas)}")
        print("           -> ajuste scripts/gerar_css.py")
        return False
    if atual != esperado:
        print(f"{VERMELHO} app.css desatualizado em relacao ao index.html.")
        print("           -> rode: python -m scripts.gerar_css")
        return False

    print(f"{VERDE} app.css em dia ({len(atual):,} bytes, sem dependencia de rede).")
    return True


def verificar_material_das_revisoes() -> bool:
    """
    As revisoes que ainda nao expiraram tem o material original em disco?

    Existe por um achado de 2026-08-03: **12 de 12 revisoes recentes tinham o
    arquivo ausente**, e nada no sistema dizia isso. A causa e o desenho:
    `SCORM_TEMP_DIR` cai, por padrao, na pasta temporaria do SISTEMA OPERACIONAL
    (`%TEMP%\\scorms`), que o Windows limpa quando quer — sem nenhuma relacao com
    a retencao de 30 dias que o produto promete para o relatorio.

    O efeito nao aparece na triagem: o revisor abre a revisao, le os 105
    apontamentos, aceita 40 e **so descobre no fim**, ao pedir o pacote ajustado,
    que nao ha de onde gerar. O relatorio segue valido; a entrega, nao.

    Nao falha o diagnostico (nao e defeito do ambiente de quem roda, e material
    antigo desaparecer e esperado): avisa, com a contagem. Perda silenciosa
    virando perda visivel.
    """
    from datetime import datetime, timezone

    from sqlalchemy import select

    from app.db.database import SessionLocal
    from app.db.models import RevisaoSCORM

    print("\n7. MATERIAL ORIGINAL DAS REVISOES")
    try:
        with SessionLocal() as db:
            revisoes = list(db.scalars(
                select(RevisaoSCORM).order_by(RevisaoSCORM.id.desc()).limit(50)
            ))
    except Exception as e:  # pragma: no cover - diagnostico
        print(f"{AVISO} Nao foi possivel consultar as revisoes: {e}")
        return True

    if not revisoes:
        print(f"{VERDE} Nenhuma revisao no banco ainda.")
        return True

    agora = datetime.now(timezone.utc)
    vigentes = ausentes = 0
    for r in revisoes:
        expira = getattr(r, "data_expiracao", None)
        if expira is not None:
            # O banco guarda datetime ingenuo; comparar direto explodiria.
            if expira.tzinfo is None:
                expira = expira.replace(tzinfo=timezone.utc)
            if expira < agora:
                continue                      # expirada: ausencia e o esperado
        vigentes += 1
        caminho = r.caminho_arquivo_temp or ""
        if not os.path.isfile(caminho):
            ausentes += 1

    if not vigentes:
        print(f"{VERDE} Nenhuma revisao dentro do prazo de retencao.")
        return True
    if ausentes:
        print(f"{AVISO} {ausentes} de {vigentes} revisoes DENTRO do prazo estao sem")
        print("           o material original em disco. Nelas, 'Gerar pacote")
        print("           revisado' nao tem de onde extrair — o relatorio")
        print("           continua valido, o arquivo corrigido nao sai.")
        print(f"           -> os uploads moram em: {_pasta_de_uploads()}")
        print("           -> se for a pasta temporaria do sistema, o proprio")
        print("              Windows a limpa; aponte SCORM_TEMP_DIR para uma")
        print("              pasta que voce controle (e mantenha fora do Git).")
        return True
    print(f"{VERDE} As {vigentes} revisoes no prazo tem o material em disco.")
    return True


def _pasta_de_uploads() -> str:
    """Onde os uploads caem hoje — lido do mesmo lugar que a API le."""
    import tempfile
    return os.getenv("SCORM_TEMP_DIR", os.path.join(tempfile.gettempdir(), "scorms"))


def main() -> None:
    print("=" * 68)
    print("DIAGNOSTICO DO AMBIENTE - Revisao Linguistica de SCORM")
    print("=" * 68)

    resultados = [
        verificar_redis(),
        verificar_api(),
        verificar_worker(),
        verificar_chave_ia(),
        verificar_banco(),
        verificar_migracoes(),
        verificar_material_das_revisoes(),
        verificar_css(),
    ]

    print("\n" + "=" * 68)
    if all(resultados):
        print("TUDO PRONTO. Abra http://127.0.0.1:8000/ e faca o upload.")
    else:
        print(f"{sum(resultados)} de {len(resultados)} verificacoes passaram.")
        print("Corrija os itens marcados com [FALTA] acima e rode de novo.")
    print("=" * 68 + "\n")


if __name__ == "__main__":
    main()
