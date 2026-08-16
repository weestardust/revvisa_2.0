"""
scripts/testar_postgres_suite.py
================================

M3.2 — as suítes de COMPORTAMENTO contra um PostgreSQL de verdade.

    python -m scripts.testar_postgres_suite

O `testar_postgres` (M3.1) prova que o ESQUEMA nasce certo num Postgres
virgem. Este orquestrador responde a pergunta seguinte: **o sistema se
comporta igual lá?** — rodando `testar_e2e` (o caminho inteiro: upload →
worker em processo → triagem → aplicação → download) e `testar_admin` (o
cadastro, 212 verificações) contra um PostgreSQL 16 real, cada um em um
banco RECÉM-CRIADO.

Por que isso importa: 16 scripts da suíte fixam `sqlite://`, e SQLite aceita
em silêncio coisas que o Postgres recusa (LIKE case-insensitive, tipos
frouxos, `with_for_update` ignorado, locking diferente). Certificar só o
motor de dev é certificar o banco errado — a frase é do próprio plano (M3).

Como roda:
- **nesta máquina e na CI**: PostgreSQL embutido em modo usuário
  (`pgserver`), um servidor, um banco novo POR SCRIPT (`DROP/CREATE
  DATABASE` — resto de execução anterior mudaria o resultado);
- **`TESTE_POSTGRES_URL`**: usa esse servidor (os bancos `m32_*` são
  criados e destruídos nele);
- **sem pgserver e sem URL**: PULA, dizendo que pulou.

Os scripts-alvo leem `TESTE_DATABASE_URL` (M3.2) e trocam o sqlite deles
pelo banco recebido — o resto do script é byte a byte o mesmo que roda no
SQLite, que é o ponto: mesma suíte, outro motor.
"""

import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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
            for linha in detalhe.splitlines():
                print(f"          {linha}")
    return condicao


# (script, banco proprio, tabela-testemunha) — cada um num banco recem-criado,
# porque os dois assumem mundo vazio e resto de execucao anterior mudaria o
# resultado. A testemunha e a prova de que o script USOU o banco recebido:
# sem ela, um script que ignorasse TESTE_DATABASE_URL rodaria no sqlite de
# sempre e este orquestrador imprimiria "passa no Postgres" sobre uma
# execucao que nunca tocou o Postgres — verde com cara de prova.
_ALVOS = (
    ("testar_e2e", "m32_e2e", "revisoes_scorm"),
    ("testar_admin", "m32_admin", "usuarios"),
)


def _url_do_banco(url_servidor: str, banco: str) -> str:
    """
    Troca SO o banco na URL, preservando o resto.

    Pelo parser do SQLAlchemy, e nao por corte de string (a primeira versao
    fazia `rpartition("/")` e passou no Windows — onde o pgserver fala TCP e
    a URL termina em `/postgres` — e QUEBROU na CI, onde o pgserver do Linux
    entrega socket Unix com o caminho em query string:
    `postgresql://...@/postgres?host=/tmp/pg-...`. O corte no ultimo `/`
    mutilava o caminho do socket, e a testemunha do orquestrador acusou).
    `render_as_string(hide_password=False)` porque `str(URL)` mascara a
    senha com `***` — e `***` viraria a senha literal do subprocesso.
    """
    from sqlalchemy.engine import make_url

    return (
        make_url(url_servidor)
        .set(database=banco)
        .render_as_string(hide_password=False)
    )


def main() -> int:
    print("=" * 70)
    print("SUITES DE COMPORTAMENTO CONTRA POSTGRES DE VERDADE (M3.2)")
    print("=" * 70)

    servidor = None
    pasta_dados = None
    url = os.getenv("TESTE_POSTGRES_URL", "").strip()

    if not url:
        try:
            import pgserver
        except ImportError:
            print("\n  PULADO: sem TESTE_POSTGRES_URL e sem `pgserver`.")
            print("  Para rodar de verdade: pip install pgserver")
            print("  (a CI instala e roda; pular aqui NAO e um verde completo)")
            print("=" * 70)
            return 0
        pasta_dados = os.path.join(tempfile.mkdtemp(prefix="pg-m32-"), "dados")
        servidor = pgserver.get_server(pasta_dados)
        url = servidor.get_uri()
        print(f"\n  Postgres embutido em modo usuario ({pasta_dados})")

    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)

    try:
        from sqlalchemy import create_engine, text

        motor = create_engine(url, isolation_level="AUTOCOMMIT")

        for script, banco, testemunha in _ALVOS:
            with motor.connect() as con:
                con.execute(text(f"DROP DATABASE IF EXISTS {banco}"))
                con.execute(text(f"CREATE DATABASE {banco}"))

            ambiente = dict(os.environ)
            url_banco = _url_do_banco(url, banco)
            ambiente["TESTE_DATABASE_URL"] = url_banco
            print(f"\n  rodando {script} contra {banco}...")
            saida = subprocess.run(
                [sys.executable, "-m", f"scripts.{script}"],
                capture_output=True, text=True, timeout=1200, cwd=RAIZ,
                env=ambiente, encoding="utf-8", errors="replace",
            )
            resumo = (saida.stdout or "").strip().splitlines()
            ultima = resumo[-2] if len(resumo) >= 2 else "(sem saida)"
            checar(saida.returncode == 0,
                   f"{script} passa INTEIRO contra o Postgres",
                   "ultimas linhas do script:\n"
                   + "\n".join(resumo[-25:])
                   + "\n--- stderr ---\n"
                   + (saida.stderr or "")[-1500:])
            if saida.returncode == 0:
                print(f"          ({ultima.strip()})")

            # A testemunha: os dados do script ATERRISSARAM neste banco.
            motor_banco = create_engine(url_banco)
            try:
                with motor_banco.connect() as con:
                    linhas = con.execute(text(
                        f"SELECT count(*) FROM {testemunha}"
                    )).scalar()
            except Exception:
                linhas = -1
            finally:
                motor_banco.dispose()
            checar(linhas and linhas > 0,
                   f"{script}: os dados aterrissaram NO POSTGRES "
                   f"({testemunha} tem {linhas} linha(s)) — sem isto, um "
                   "script que ignorasse a URL rodaria no sqlite e este "
                   "verde nao provaria nada")

        motor.dispose()
    finally:
        if servidor is not None:
            try:
                servidor.cleanup()
            except Exception:
                pass
        if pasta_dados:
            shutil.rmtree(os.path.dirname(pasta_dados), ignore_errors=True)

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("(cada uma e uma suite INTEIRA rodando em outro motor)")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
