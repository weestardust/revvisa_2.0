"""
scripts/verificar.py
====================

Diagnostico do ambiente: diz, em portugues claro, o que esta funcionando e o
que falta. Rode sempre que algo parecer errado.

    python -m scripts.verificar

Ou, no Windows, duplo clique em `verificar.bat`.
"""

import json
import os
import re
import socket
import sqlite3
import subprocess


VERDE = "  [OK]   "
VERMELHO = "  [FALTA]"
AVISO = "  [!]    "

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pids_dos_workers(nomes: list[str]) -> list[tuple[str, int | None]]:
    """
    Pareia cada worker com o PID dele, para dar o que encerrar.

    O `ping` do Celery devolve so o nome do no (`celery@MAQUINA`), e com dois
    workers na mesma maquina os nomes sao IGUAIS — o que nao ajuda a escolher qual
    fechar. O PID vem de `inspect().stats()`. Se a consulta falhar, devolve None em
    vez de esconder o aviso: saber que ha dois workers ja e a informacao principal.
    """
    pids: dict[str, int | None] = {}
    try:
        from app.core.celery_app import celery_app
        estatisticas = celery_app.control.inspect(timeout=3).stats() or {}
        for no, dados in estatisticas.items():
            pids[no] = (dados or {}).get("pid")
    except Exception:      # pragma: no cover - diagnostico
        pass
    return [(nome, pids.get(nome)) for nome in nomes]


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
        # M4 (2026-08-16): sem AOF, a fila vive em memoria + snapshot — um
        # restart perde tarefas enfileiradas e a revisao fica Pendente para
        # sempre (o sintoma que o watchdog avisa e o M15 reconcilia). O AOF
        # foi ligado em runtime; se ele aparecer desligado aqui, ou o servico
        # reiniciou sem a config persistida, ou alguem o desligou.
        if r.info("persistence").get("aof_enabled") != 1:
            print(f"{AVISO} AOF desligado: a fila NAO sobrevive a restart do "
                  "Redis (M4).")
            print("           -> agora:      CONFIG SET appendonly yes")
            print("           -> persistir:  edite memurai.conf (admin): "
                  "appendonly yes")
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
            nomes = sorted(n for r in respostas for n in r)
            if len(nomes) > 1:
                # OPS-2. Dois workers na mesma fila nao dao erro em lugar nenhum:
                # os dois pegam tarefas, e a revisao roda no que pegou primeiro.
                # O sintoma e indireto e caro — foi a pegadinha das revisoes #34 e
                # #36, que terminaram com zero apontamentos enquanto o log da
                # janela aberta nao mostrava nada de errado (estava tudo
                # acontecendo na outra). Duplo consumo de fila tambem significa
                # duplo consumo de IA se os dois processarem lotes.
                print(f"{AVISO} {len(nomes)} workers conectados a MESMA fila:")
                for nome, pid in _pids_dos_workers(nomes):
                    print(f"           - {nome}{f'  (PID {pid})' if pid else ''}")
                print("           Provavelmente ha uma janela de worker antiga")
                print("           aberta. A revisao roda em QUALQUER um deles, e o")
                print("           log aparece so na janela que pegou a tarefa —")
                print("           foi o que fez as revisoes #34/#36 parecerem")
                print("           silenciosas. Feche as janelas extras (ou encerre")
                print("           os PIDs acima) e deixe UM worker.")
                return True
            print(f"{VERDE} {len(nomes)} worker(s) conectado(s): {', '.join(nomes)}")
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
    # `FONTES` e nao `HTML`: desde o SEG-7 (2026-08-04) o JS da tela mora em
    # `app.js`, e centenas de classes so aparecem la. Ler so o index.html
    # geraria um CSS menor que o real e este diagnostico acusaria
    # "desatualizado" TODA vez, mandando rodar um gerador que responde "OK" —
    # alarme falso ensina a ignorar o verificador, e de quebra ele perde a
    # capacidade de acusar o dia em que o CSS estiver desatualizado de verdade.
    # `gerar_das_fontes` e nao `gerar`: a separacao entre marcacao e tema vive
    # num ponto so desde 2026-09-09, quando esta secao morreu com um
    # `TypeError` por chamar `gerar` com a assinatura antiga — e levou as
    # secoes 9 a 13 com ela.
    from scripts.gerar_css import (  # import local: evita ciclo
        CSS,
        FONTES,
        gerar_das_fontes,
    )

    if not os.path.exists(CSS):
        print(f"{VERMELHO} app/static/app.css nao existe.")
        print("           -> rode: python -m scripts.gerar_css")
        return False

    faltando = [c for c in FONTES if not os.path.exists(c)]
    if faltando:
        print(f"{VERMELHO} Fonte de classes nao encontrada: {', '.join(faltando)}")
        return False

    esperado, desconhecidas = gerar_das_fontes()
    with open(CSS, encoding="utf-8") as f:
        atual = f.read()

    if desconhecidas:
        print(f"{VERMELHO} Classes sem regra no gerador: {', '.join(desconhecidas)}")
        print("           -> ajuste scripts/gerar_css.py")
        return False
    if atual != esperado:
        print(f"{VERMELHO} app.css desatualizado em relacao a tela "
              f"({os.path.basename(FONTES[0])} + {os.path.basename(FONTES[1])}).")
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


def verificar_env_da_maquina() -> bool:
    """
    O `.env` desta maquina esta em dia com o `.env.example`? (OPS-6, metade local)

    A outra metade — "o `.env.example` documenta tudo que o codigo le" — e portao
    de CI (`scripts/verificar_env.py`), porque o exemplo esta no repositorio. Esta
    aqui nao pode ser: o `.env` real nao e versionado, e um portao que dependesse
    dele ficaria verde ou vermelho conforme a maquina.

    O que se procura e a divergencia que engana em silencio: a maquina onde a Fase
    2 foi medida rodava com `IA_VISUAL_MAX_TELAS=200` e o padrao do codigo e 60 —
    quem reproduzir o ambiente pelo repositorio corta as telas de mais conteudo e
    nao entende por que os numeros nao batem com os do relatorio.

    Nao falha o diagnostico: chave comentada e uso legitimo (aceitar o padrao). O
    que ela faz e mostrar a diferenca, que hoje nao aparece em lugar nenhum.
    """
    import re

    print("\n9. .env DESTA MAQUINA x .env.example")
    caminho_env = os.path.join(RAIZ, ".env")
    caminho_ex = os.path.join(RAIZ, ".env.example")
    if not os.path.exists(caminho_env):
        print(f"{AVISO} Nao ha .env nesta pasta; o sistema roda nos padroes do codigo.")
        return True

    def _definidas(caminho: str, com_comentario: bool) -> set[str]:
        padrao = r"^#?\s*([A-Z][A-Z0-9_]*)\s*=" if com_comentario else r"^([A-Z][A-Z0-9_]*)\s*="
        with open(caminho, encoding="utf-8") as f:
            return set(re.findall(padrao, f.read(), re.M))

    reais = _definidas(caminho_env, False)
    exemplo = _definidas(caminho_ex, True)

    so_no_env = sorted(reais - exemplo)
    if so_no_env:
        print(f"{AVISO} {len(so_no_env)} chave(s) so no .env desta maquina, sem")
        print("           equivalente no .env.example — outro ambiente nao tem como")
        print(f"           saber que existem: {', '.join(so_no_env)}")
    else:
        print(f"{VERDE} Toda chave do .env desta maquina existe no .env.example.")

    nao_definidas = sorted(exemplo - reais)
    print(f"{VERDE} {len(reais)} chave(s) definida(s) aqui; {len(nao_definidas)} "
          f"no padrao do codigo.")
    return True


def _pasta_de_uploads() -> str:
    """Onde os uploads caem hoje — lido do mesmo lugar que a API le."""
    import tempfile
    return os.getenv("SCORM_TEMP_DIR", os.path.join(tempfile.gettempdir(), "scorms"))


def verificar_ci_no_remoto() -> bool:
    """
    A ULTIMA execucao da CI em `master` passou?

    Existe por um defeito de 2026-08-15, e a licao nao e a que parecia. A CI
    ficou VERMELHA por SEIS pushes (12/08 a 15/08) com
    `no such table: configuracoes_ia`, enquanto a suite local imprimia 35 de 35
    verdes — um teste novo consultava o banco desta maquina, e a CI nao tem
    banco nenhum.

    A tentacao era acrescentar aqui um "rodar a suite com banco vazio". Mas **a
    CI JA E o ambiente sem banco**: ela roda em maquina limpa a cada push, e o
    sinal existia. O que faltou nao foi verificacao — foi alguem OLHAR o
    resultado dela. Duplicar a suite localmente resolveria o sintoma daquele
    caso e nao o problema, que e sinal produzido e nao lido.
    Por isso esta secao le o status do remoto, em vez de repetir o trabalho.

    Degrada com aviso quando o `gh` nao esta instalado ou nao ha rede: nao ter
    como perguntar e diferente de estar vermelho, e um diagnostico local nao
    pode falhar por causa da internet de quem roda.
    """
    print("\n10. ULTIMA EXECUCAO DA CI (remoto)")
    try:
        saida = subprocess.run(
            ["gh", "run", "list", "--branch", "master", "--limit", "1",
             "--json", "conclusion,displayTitle,createdAt"],
            capture_output=True, text=True, timeout=20, encoding="utf-8",
            errors="replace",
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        print(f"{AVISO} Nao consegui consultar (o `gh` nao esta instalado ou")
        print("           nao ha rede). Isto NAO e uma falha — mas confira em")
        print("           https://github.com/fkinder/sistema-revisao/actions")
        return True

    if saida.returncode != 0 or not saida.stdout.strip():
        print(f"{AVISO} O `gh` respondeu vazio (sem autenticacao?).")
        print("           -> rode: gh auth login")
        return True

    try:
        dados = json.loads(saida.stdout)[0]
    except (json.JSONDecodeError, IndexError, KeyError):
        print(f"{AVISO} Resposta do `gh` em formato inesperado.")
        return True

    conclusao = (dados.get("conclusion") or "em andamento").lower()
    titulo = (dados.get("displayTitle") or "")[:52]
    quando = (dados.get("createdAt") or "")[:16].replace("T", " ")

    if conclusao == "success":
        print(f"{VERDE} Verde em {quando} — {titulo}")
        return True
    if conclusao in ("", "em andamento", "none"):
        print(f"{AVISO} Ainda rodando ({quando}) — {titulo}")
        return True

    print(f"{VERMELHO} A CI de `master` esta {conclusao.upper()} ({quando}).")
    print(f"           commit: {titulo}")
    print("           -> um passo vermelho ABORTA os seguintes, e eles aparecem")
    print("              CINZA, nao vermelhos: 5 passos ficaram sem rodar por")
    print("              seis execucoes em agosto/2026 sem ninguem notar.")
    print("           -> veja qual passo caiu: gh run view --log-failed")
    return False


def _relatar_execucao(nome, codigos, ler, horas, max_horas, energia=None,
                      nunca=None) -> bool:
    """
    A tarefa nao so existe: ela RODOU? Devolve False so no defeito de verdade.

    A severidade e deliberadamente assimetrica, pela regra que este projeto
    aprendeu com o §12 dos espelhos do git — alarme falso ensina a ignorar a
    verificacao:

    - **codigo de erro e VERMELHO.** E defeito concreto e acionavel: a tarefa
      tentou rodar e o Windows recusou.
    - **atraso sem erro e AVISO.** Maquina desligada uma semana de ferias
      produz exatamente esta leitura, e nao e defeito.
    - **nao conseguir ler e AVISO**, nunca vermelho — nao poder perguntar e
      diferente de estar quebrado, que e a licao do B2.
    """
    leitura = ler(nome)
    if leitura is None:
        print(f"{AVISO}   ultima execucao: nao foi possivel ler")
        return True

    quando, codigo = leitura
    conhecido, frase = codigos.get(codigo, (False, None))
    if frase is None:
        frase = f"codigo 0x{codigo:08X} nao catalogado"

    if not conhecido:
        # O codigo conta o PASSADO. Antes de acusar, pergunte se a causa ainda
        # esta la — senao a secao fica vermelha entre o conserto e a proxima
        # execucao agendada, acusando defeito que ja nao existe.
        if energia is not None and energia(nome) is True:
            print(f"{AVISO}   ultima execucao {quando or 'desconhecida'}: {frase}")
            print("           a configuracao de energia JA foi corrigida —")
            print("           isto e o registro da falha anterior, e some na")
            print("           proxima execucao bem-sucedida")
            return True
        print(f"{VERMELHO}   ultima execucao {quando or 'desconhecida'}: {frase}")
        print("           -> `python -m scripts.agendar --aplicar` reaplica o")
        print("              ajuste de energia junto com a tarefa")
        return False

    idade = horas(quando) if quando else None

    # "Nunca executada" nao e atraso, e ausencia de historico — e o Agendador
    # a expressa por uma data sentinela, nao por campo vazio. Sem este ramo, a
    # tarefa recem-criada aparece com um atraso de milhares de dias.
    if not quando or codigo == nunca or idade is None:
        print(f"           ultima execucao: {frase}")
        return True
    if idade > max_horas:
        print(f"{AVISO}   ultima execucao ha {idade / 24:.1f} dias ({quando})")
        print(f"           esperado ao menos uma a cada {max_horas}h — a")
        print("           maquina pode ter ficado desligada")
        return True

    print(f"           ultima execucao ha {idade:.0f}h: {frase}")
    return True


def verificar_tarefas_agendadas() -> bool:
    """
    As tarefas diarias do M12/M8 existem no Agendador? (2026-08-16)

    A retencao de 30 dias era promessa com executor MANUAL — o inventario de
    dados achou 14 revisoes sem prazo e 837 MB sem replica. As tarefas
    `Revvo - backup diario` (03:00) e `Revvo - limpeza diaria` (03:30, modo
    relatorio) fecham metade disso; esta secao acusa quando elas sumirem
    (formatacao da maquina, troca de usuario), porque tarefa agendada e
    exatamente o tipo de coisa que some sem barulho.

    Degrada com aviso fora do Windows ou sem `schtasks` — nao poder perguntar
    e diferente de nao existir.
    """
    print("\n11. TAREFAS AGENDADAS (M12 retencao + M8 backup)")
    try:
        from scripts.agendar import (
            CODIGOS_TAREFA,
            CODIGO_NUNCA_EXECUTADA,
            MODO_APAGA,
            MODO_RELATORIO,
            _MAX_HORAS_SEM_RODAR,
            estado_atual,
            horas_desde,
            ler_energia,
            ler_execucao,
            modo_da_limpeza,
        )
    except Exception as e:  # pragma: no cover - import quebrado e falha real
        print(f"{VERMELHO} scripts/agendar.py nao importa: {e}")
        return False

    estados = estado_atual()
    tudo_ok = True
    for nome, estado in estados.items():
        if estado == "criada":
            print(f"{VERDE} {nome}: agendada")
            # Existir nao e rodar (2026-09-03). Ate esta data a secao parava na
            # linha acima, e as duas tarefas estavam presentes e "Pronto"
            # enquanto o backup rodava quatro vezes em dezoito dias: o Windows
            # vinha RECUSANDO as demais por condicao de energia, com um codigo
            # que ninguem lia.
            if not _relatar_execucao(nome, CODIGOS_TAREFA, ler_execucao,
                                     horas_desde, _MAX_HORAS_SEM_RODAR,
                                     ler_energia,
                                     CODIGO_NUNCA_EXECUTADA):
                tudo_ok = False
        elif estado.startswith("sem como consultar"):
            print(f"{AVISO} {nome}: {estado} (fora do Windows?)")
        else:
            tudo_ok = False
            print(f"{VERMELHO} {nome}: {estado}")
            print("           -> rode: python -m scripts.agendar --aplicar")
    if tudo_ok:
        # O MODO da limpeza e LIDO da tarefa, nunca afirmado (2026-08-27).
        #
        # Ate esta data as tres linhas abaixo eram uma frase fixa dizendo
        # "limpeza em modo RELATORIO" — e a tarefa desta maquina passava
        # `--aplicar` havia dias: o log daquela manha registrava 19 revisoes
        # apagadas de verdade. Em producao a retencao e de 24 h, e a
        # diferenca entre as duas leituras e "nada e apagado" contra
        # "material de cliente e apagado todos os dias".
        modo, detalhe = modo_da_limpeza()
        print("           logs em C:\\revvo-dados\\logs\\")
        if modo == MODO_APAGA:
            print(f"{VERDE} limpeza em modo APAGA: ela remove material de")
            print("           cliente de verdade, todos os dias as 03:30.")
            print("           -> confira o que saiu: limpeza.log")
        elif modo == MODO_RELATORIO:
            print(f"{VERDE} limpeza em modo RELATORIO: registra o que")
            print("           apagaria e nao apaga nada. Ligar o modo real e")
            print("           decisao do responsavel, depois da semana de")
            print("           relatorios: python -m scripts.agendar")
            print("              --aplicar --limpeza-aplicar")
        else:
            # Nao poder ler NAO e o mesmo que estar em relatorio. Dobrar um
            # no outro reconstruiria exatamente o defeito de 2026-08-27.
            print(f"{AVISO} nao foi possivel LER o modo da limpeza")
            print(f"           ({detalhe}) — o modo nao esta sendo afirmado.")
    return tudo_ok


def verificar_espelhos_do_git() -> bool:
    """
    Os remotos de push estao no mesmo commit? (2026-08-26)

    Desde 2026-08-26 um `git push` alimenta DOIS repositorios: a base, na conta
    de quem provisiona o servidor, e o backup, na do responsavel. O git empurra
    as URLs em SEQUENCIA — se a segunda falhar (token expirado, rede, 2FA), a
    primeira JA FOI, e o aviso passa uma vez no meio de uma saida que ninguem
    le duas vezes. Dai esta secao: espelho conferido so no dia em que o
    principal cai nao e backup, e esperanca.

    As URLs vem da CONFIGURACAO, nao de uma lista escrita aqui — acrescentar ou
    tirar um espelho passa a ser refletido sozinho. Lista a mao divergindo em
    silencio da realidade e defeito que este projeto ja teve (a lista de
    scripts do `medir_cobertura`, achada em 2026-08-06).

    O que e VERMELHO: os remotos discordarem ENTRE SI. Commit local ainda nao
    empurrado e INFORMATIVO, nao falha — trabalho em andamento e o estado
    normal de quem programa, e alarme falso ensina a ignorar a verificacao.
    Degrada com aviso sem rede ou sem acesso: nao poder perguntar e diferente
    de estar divergente (a regra que a secao 10 ja segue).
    """
    print("\n12. ESPELHOS DO GIT (base + backup)")

    def _git(*args: str) -> str | None:
        try:
            r = subprocess.run(
                ["git", *args], capture_output=True, text=True,
                timeout=25, encoding="utf-8", errors="replace",
            )
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    def _nome(url: str) -> str:
        # Separa por "/" E por "\": um espelho pode ser um caminho local (HD
        # externo, pasta de rede), e ali o separador do Windows e a barra
        # invertida — sem isto a linha da divergencia sai com o caminho
        # inteiro, justamente quando ela precisa ser lida rapido.
        pedaco = re.split(r"[\\/]", url.rstrip("/\\"))[-1]
        return pedaco.removesuffix(".git") or url

    local = _git("rev-parse", "HEAD")
    if local is None:
        print(f"{AVISO} Nao consegui falar com o `git` nesta pasta.")
        return True

    linhas = _git("config", "--get-all", "remote.origin.pushurl") or ""
    urls = [u.strip() for u in linhas.splitlines() if u.strip()]
    if not urls:
        # Sem pushurl proprio, o push usa a URL de fetch — um remoto so.
        unica = _git("config", "--get", "remote.origin.url")
        urls = [unica] if unica else []

    if len(urls) < 2:
        print(f"{AVISO} Ha apenas UM destino de push configurado: nao existe")
        print("           espelho fora desta maquina. Ver a linha \"Git\" do")
        print("           CLAUDE.md para o arranjo esperado.")
        return True

    achados = {url: (_git("ls-remote", url, "refs/heads/master") or "") for url in urls}
    shas = {url: (saida.split()[0] if saida else None) for url, saida in achados.items()}

    mudos = [u for u, s in shas.items() if s is None]
    for u in mudos:
        print(f"{AVISO} Nao consegui consultar {_nome(u)} (sem rede ou sem acesso).")
    if len(mudos) == len(urls):
        print("           Isto NAO e uma falha — nao poder perguntar e")
        print("           diferente de estar divergente.")
        return True

    distintos = {s for s in shas.values() if s}
    if len(distintos) > 1:
        print(f"{VERMELHO} Os espelhos DIVERGIRAM — um push foi pela metade:")
        for u, s in shas.items():
            print(f"           {_nome(u):26s} {s[:8] if s else '(nao consultado)'}")
        print("           -> rode: git push origin master")
        print("           -> se um deles recusar, o motivo esta na saida do push;")
        print("              deploy feito do espelho atrasado sobe versao ANTIGA.")
        return False

    remoto = distintos.pop()
    quantos = len(urls) - len(mudos)
    if remoto == local:
        print(f"{VERDE} Os {quantos} destino(s) de push conferido(s) estao no")
        print(f"           mesmo commit deste clone ({local[:8]}).")
    else:
        pendentes = _git("rev-list", "--count", f"{remoto}..{local}")
        if pendentes and pendentes != "0":
            print(f"{VERDE} Os remotos concordam ({remoto[:8]}); ha {pendentes} commit(s)")
            print("           aqui ainda nao empurrado(s) — normal durante o trabalho.")
        else:
            print(f"{AVISO} Os remotos concordam ({remoto[:8]}) e estao ADIANTE deste")
            print("           clone: alguem empurrou de outro lugar. Rode: git pull")
    for u, s in shas.items():
        if s is None:
            print(f"           (o espelho {_nome(u)} ficou SEM conferir)")
    return True


def verificar_coerencia_da_ia() -> bool:
    """
    Os tres tipos de tarefa de IA estao no MESMO provedor?

    Nasceu da decisao de operacao de 2026-09-08 — *"so usaremos a chave da
    anthropic neste lancamento controlado, independente do estilo que sera
    revisado"* — para que ela pare de ser combinado verbal.

    A consequencia de divergir e de dinheiro, nao de funcionamento: o gasto do
    mes e somado por revisao em `ia_provedor`, gravada na PRIMEIRA etapa que
    consome, entao o teto de um provedor passa a contar o gasto de todas as
    etapas e o dos outros conta zero. Explicacao completa em
    `custos.conferir_provedor_unico`.

    **Devolve True mesmo divergente, de proposito.** Provedor misto e escolha
    legitima — a Etapa 8 (2026-08-17) mediu os tres e a recomendacao registrada
    e usar segunda opiniao por tipo. O que nao pode e a escolha valer sem
    ninguem saber o que ela faz com o teto. Um [FALTA] aqui mandaria "corrija"
    sobre uma configuracao possivelmente correta, e alarme falso ensina a
    ignorar o diagnostico — a licao que o §12 (espelhos do git) tambem seguiu.
    """
    print("\n13. COERENCIA DA CONFIGURACAO DE IA (provedor e modelo por tipo)")
    try:
        from app.services import custos

        quadro = custos.conferir_provedor_unico()
    except Exception as e:  # pragma: no cover - diagnostico nao derruba
        print(f"{AVISO} nao foi possivel ler a configuracao de IA: {e}")
        return True

    modelos = quadro["modelo_por_tipo"]
    for tipo, provedor in sorted(quadro["por_tipo"].items()):
        modelo = modelos.get(tipo) or "(nao resolvido)"
        print(f"           {tipo:<7} -> {provedor or '(nao resolvido)'} / {modelo}")

    if quadro["unico"]:
        unico = quadro["provedores"][0] if quadro["provedores"] else "(nenhum)"
        print(f"{VERDE} os tres tipos usam o mesmo provedor ({unico}); o teto "
              "mensal atribui o gasto corretamente.")
    else:
        print(f"{AVISO} provedores DIFERENTES entre os tipos.")
        print("           -> o teto do provedor da primeira etapa soma o gasto de")
        print("              TODAS as etapas; o teto dos outros conta ZERO.")
        print("           -> alinhe em Cadastro > 'qual IA revisa', ou aceite que")
        print("              o painel de custos nao atribui gasto por provedor.")

    # O MODELO e uma pergunta separada, e virou a que mais importa com a
    # decisao de 2026-09-08 ("tudo com sonnet, para manter o gasto
    # pre-definido"): provedor unico com modelos diferentes passava por esta
    # secao como coerente.
    if quadro["modelo_unico"]:
        unico_m = quadro["modelos"][0] if quadro["modelos"] else "(nenhum)"
        print(f"{VERDE} e o mesmo modelo nos tres ({unico_m}); o gasto por "
              "token e o mesmo em toda etapa.")
    else:
        print(f"{AVISO} MODELOS diferentes entre os tipos.")
        print("           -> modelo e o que decide o gasto por token: entre")
        print("              sonnet (3/15) e opus (5/25) sao 1,667x, e o pior")
        print("              caso por revisao vai de US$ 14,43 a US$ 24,05.")
        print("           -> alinhe em Cadastro > 'qual IA revisa'.")

    if not (quadro["unico"] and quadro["modelo_unico"]):
        print("           (isto e AVISO: configuracao mista e escolha "
              "legitima)")
    return True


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
        verificar_env_da_maquina(),
        verificar_ci_no_remoto(),
        verificar_tarefas_agendadas(),
        verificar_espelhos_do_git(),
        verificar_coerencia_da_ia(),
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
