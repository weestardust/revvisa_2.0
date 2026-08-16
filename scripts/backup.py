"""
scripts/backup.py
=================

Copia o banco, **verifica a copia** e apaga as antigas. BD-3 do plano de evolucao.

    python -m scripts.backup                 # copia, verifica, aplica retencao
    python -m scripts.backup --listar        # so mostra o que existe hoje
    python -m scripts.backup --reter 14      # muda a retencao desta execucao

Por que existe
--------------
O banco e **um arquivo num notebook**. E o retrato mais fiel do risco do projeto
hoje: 41 revisoes, 917 apontamentos e 158 registros de auditoria que existem em um
lugar so. Ate 2026-08-03 o backup era manual, feito antes de cada migracao — o que
protege contra migracao ruim e nao protege contra disco, pasta apagada ou Ctrl+Z
num arquivo errado.

Tres decisoes que fazem diferenca
---------------------------------
1. **Copia pela API do SQLite, nao `shutil.copy`.** `sqlite3.Connection.backup()`
   copia um banco EM USO de forma consistente. Copiar o arquivo com o worker
   escrevendo pode gravar uma pagina pela metade: o arquivo aparece, tem tamanho
   plausivel e esta corrompido — o pior tipo de backup, porque so falha no dia em
   que e usado.

2. **`PRAGMA integrity_check` NA COPIA, e falha alto se der ruim.** Backup que
   nao foi verificado e uma esperanca, nao uma copia. Se a verificacao falhar, a
   copia ruim e apagada e o script sai com erro — deixar um arquivo corrompido com
   nome de backup e pior que nao ter arquivo.

3. **A retencao apaga por IDADE e nunca deixa a pasta vazia.** Se todas as copias
   forem antigas, a mais recente fica. Retencao que apaga a ultima copia
   existente transforma politica de backup em politica de perda.

Sobre agendar
-------------
No Windows, o Agendador de Tarefas (`taskschd.msc`) chamando este modulo com o
Python do `.venv`. Uma vez por dia basta para o volume atual. O script e
idempotente: rodar duas vezes no mesmo dia gera duas copias com carimbo de hora
diferente, e a retencao cuida do resto.

    .venv\\Scripts\\python.exe -m scripts.backup
"""

import argparse
import glob
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Este script e standalone de proposito (nao importa `app`), entao ninguem
# carrega o `.env` por ele — e foi assim que o BACKUP_DIR_EXTERNO recem-criado
# ficou invisivel na primeira execucao real (2026-08-16): a variavel estava no
# arquivo que o script nao lia. Mesma carga do `app/__init__`, sem override:
# variavel ja definida no ambiente (o caso dos testes) continua valendo.
try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(RAIZ, ".env"))
except Exception:  # pragma: no cover - sem dotenv, o ambiente decide sozinho
    pass
PASTA_BACKUP = os.path.join(RAIZ, "backups")
DIAS_RETENCAO_PADRAO = 7
PREFIXO = "scorm_review.db.auto-"


def dir_externo() -> str:
    """
    Destino da copia FORA DA MAQUINA (M8 parcial, 2026-08-16).

    O plano de producao mediu o risco em uma frase: "8 copias no MESMO
    disco". Disco que morre leva o banco e os backups juntos. `BACKUP_DIR_
    EXTERNO` aponta para outro lugar — HD externo, pasta de rede — e quem o
    define e o responsavel (a escolha do destino e dele; este script so
    recusa trabalhar em silencio quando ele nao existe).

    Lido em funcao, nao no import: o agendador roda este modulo todo dia, e
    a variavel pode ganhar valor sem ninguem reiniciar nada.
    """
    return os.getenv("BACKUP_DIR_EXTERNO", "").strip()


def caminho_do_banco() -> str:
    """
    O arquivo do banco, lido da mesma configuracao que o app usa.

    Nao aceita banco que nao seja SQLite: em Postgres a copia consistente e
    `pg_dump`, e fingir que este script serve para os dois seria pior que recusar.
    """
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return os.path.join(RAIZ, "scorm_review.db")
    if not url.startswith("sqlite"):
        raise SystemExit(
            f"DATABASE_URL nao e SQLite ({url.split(':')[0]}). Para Postgres o "
            f"backup consistente e `pg_dump`, nao este script."
        )
    caminho = url.split("///")[-1]
    return caminho if os.path.isabs(caminho) else os.path.join(RAIZ, caminho)


def copias_existentes(pasta: str | None = None) -> list[tuple[str, float, int]]:
    """(caminho, mtime, bytes) de cada copia automatica, da mais nova para a antiga."""
    achadas = []
    for caminho in glob.glob(os.path.join(pasta or PASTA_BACKUP, PREFIXO + "*")):
        try:
            st = os.stat(caminho)
        except OSError:
            continue
        achadas.append((caminho, st.st_mtime, st.st_size))
    return sorted(achadas, key=lambda x: x[1], reverse=True)


def integridade_ok(caminho: str) -> tuple[bool, str]:
    """
    `PRAGMA integrity_check` + `foreign_key_check` na copia.

    A FK entra porque desde o BD-1 (2026-08-02) o esquema depende dela de verdade:
    um backup que restaurasse com orfao criaria exatamente o estado que o pragma
    existe para impedir.
    """
    try:
        con = sqlite3.connect(caminho)
        try:
            resultado = con.execute("PRAGMA integrity_check").fetchone()
            if not resultado or resultado[0] != "ok":
                return False, f"integrity_check: {resultado[0] if resultado else 'vazio'}"
            orfaos = con.execute("PRAGMA foreign_key_check").fetchall()
            if orfaos:
                return False, f"foreign_key_check: {len(orfaos)} violacao(oes)"
            tabelas = con.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
            ).fetchone()[0]
            if not tabelas:
                return False, "a copia nao tem tabela nenhuma"
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        return False, f"nao abriu como banco SQLite: {e}"
    return True, "ok"


def contagens(caminho: str) -> dict[str, int]:
    """Contagem das tabelas que importam, para comparar origem e copia."""
    resultado: dict[str, int] = {}
    con = sqlite3.connect(caminho)
    try:
        for tabela in ("revisoes_scorm", "apontamentos", "logs_auditoria", "usuarios"):
            try:
                resultado[tabela] = con.execute(
                    f"SELECT COUNT(*) FROM {tabela}"
                ).fetchone()[0]
            except sqlite3.DatabaseError:
                resultado[tabela] = -1
    finally:
        con.close()
    return resultado


def fazer_copia(origem: str) -> str:
    """Copia consistente pela API do SQLite. Devolve o caminho da copia."""
    os.makedirs(PASTA_BACKUP, exist_ok=True)
    carimbo = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    destino = os.path.join(PASTA_BACKUP, f"{PREFIXO}{carimbo}")

    con_origem = sqlite3.connect(f"file:{origem}?mode=ro", uri=True)
    try:
        con_destino = sqlite3.connect(destino)
        try:
            con_origem.backup(con_destino)
        finally:
            con_destino.close()
    finally:
        con_origem.close()
    return destino


def aplicar_retencao(dias: int, pasta: str | None = None) -> list[str]:
    """
    Apaga copias mais velhas que `dias`, **preservando sempre a mais recente**.

    A guarda da ultima copia nao e detalhe: se o script parar de rodar por duas
    semanas e alguem o executar depois, sem a guarda a retencao apagaria a unica
    copia que existe antes de a nova ser verificada.

    `pasta` (M8 parcial): a mesma politica vale para o destino EXTERNO — duas
    politicas de retencao divergiriam em silencio.
    """
    existentes = copias_existentes(pasta)
    if len(existentes) <= 1:
        return []
    limite = time.time() - dias * 86400
    apagadas = []
    for caminho, mtime, _tam in existentes[1:]:     # [0] e a mais nova: nunca
        if mtime < limite:
            try:
                os.remove(caminho)
                apagadas.append(os.path.basename(caminho))
            except OSError:
                pass
    return apagadas


def copiar_para_externo(copia_verificada: str) -> tuple[bool | None, str]:
    """
    Leva a copia JA VERIFICADA para fora da maquina (M8 parcial).

    Devolve (resultado, detalhe): `None` = destino nao configurado (o aviso e
    de quem chama); `False` = configurado e FALHOU — e falha tem de ser alta,
    porque "copia externa que nao aconteceu" so e descoberta no dia do
    desastre; `True` = copiada e verificada NO DESTINO.

    A verificacao roda na COPIA EXTERNA, nao na origem: um HD externo com
    setor ruim ou uma rede que corta a transferencia produzem um arquivo com
    tamanho plausivel e conteudo quebrado — o pior tipo de backup. So a copia
    local ja verificada entra aqui, entao qualquer diferenca e do transporte.
    """
    destino_dir = dir_externo()
    if not destino_dir:
        return None, (
            "BACKUP_DIR_EXTERNO nao configurado: o backup continua no MESMO "
            "disco do banco (M8 parcial pendente do destino, que e decisao "
            "do responsavel)."
        )
    try:
        os.makedirs(destino_dir, exist_ok=True)
        destino = os.path.join(destino_dir, os.path.basename(copia_verificada))
        shutil.copy2(copia_verificada, destino)
        ok, detalhe = integridade_ok(destino)
        if not ok:
            # Copia externa quebrada nao fica com nome de backup — mesma
            # regra da copia local.
            try:
                os.remove(destino)
            except OSError:
                pass
            return False, f"copia externa REPROVADA no destino ({detalhe})"
    except OSError as e:
        return False, f"nao foi possivel copiar para {destino_dir!r}: {e}"
    return True, destino


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.backup",
        description="Copia verificada do banco, com retencao (BD-3).",
    )
    p.add_argument("--reter", type=int, default=DIAS_RETENCAO_PADRAO,
                   help=f"dias de retencao (padrao {DIAS_RETENCAO_PADRAO})")
    p.add_argument("--listar", action="store_true", help="so lista as copias")
    args = p.parse_args(argv)

    print("=" * 70)
    print("BACKUP DO BANCO — COPIA VERIFICADA (BD-3)")
    print("=" * 70)

    if args.listar:
        existentes = copias_existentes()
        if not existentes:
            print("\n  Nenhuma copia automatica em backups/.")
            print("  (as copias manuais de migracao tem outro prefixo e ficam)")
            print("=" * 70)
            return 0
        print(f"\n  {len(existentes)} copia(s) automatica(s):\n")
        for caminho, mtime, tam in existentes:
            quando = datetime.fromtimestamp(mtime, timezone.utc)
            idade = datetime.now(timezone.utc) - quando
            print(f"    {os.path.basename(caminho):46s} {tam / 1_048_576:6.1f} MB"
                  f"  {idade.days}d atras")
        print("=" * 70)
        return 0

    origem = caminho_do_banco()
    if not os.path.exists(origem):
        raise SystemExit(f"Banco nao encontrado em {origem}.")

    antes = contagens(origem)
    print(f"\n  origem: {os.path.relpath(origem, RAIZ)} "
          f"({os.path.getsize(origem) / 1_048_576:.1f} MB)")
    print("  " + " · ".join(f"{t}={n}" for t, n in antes.items()))

    destino = fazer_copia(origem)
    print(f"\n  copia: backups/{os.path.basename(destino)}")

    ok, detalhe = integridade_ok(destino)
    if not ok:
        # Copia ruim nao fica com nome de backup: e a unica forma de o proximo
        # `--listar` nao mentir sobre quantas copias boas existem.
        os.remove(destino)
        print(f"\n  COPIA REPROVADA e APAGADA: {detalhe}")
        print("\n  Isto e um alarme, nao um aviso: ou o banco de origem esta")
        print("  danificado, ou o disco esta. Rode `PRAGMA integrity_check` no")
        print("  banco de origem antes de qualquer migracao.")
        print("=" * 70)
        return 1
    print(f"  integridade: {detalhe} (integrity_check + foreign_key_check)")

    depois = contagens(destino)
    if depois != antes:
        os.remove(destino)
        print("\n  COPIA REPROVADA e APAGADA: as contagens nao batem com a origem.")
        print(f"    origem: {antes}")
        print(f"    copia:  {depois}")
        print("=" * 70)
        return 1
    print("  contagens: identicas a origem")

    apagadas = aplicar_retencao(args.reter)
    if apagadas:
        print(f"\n  retencao de {args.reter} dia(s): {len(apagadas)} copia(s) "
              f"apagada(s)")
        for nome in apagadas:
            print(f"    - {nome}")
    else:
        print(f"\n  retencao de {args.reter} dia(s): nada a apagar")

    restantes = copias_existentes()
    print(f"\n  {len(restantes)} copia(s) automatica(s) em backups/")

    # ------------------------------------------------ M8 parcial (2026-08-16)
    # A copia externa acontece DEPOIS da verificacao local: so arquivo bom
    # viaja. Falha aqui nao apaga a copia local (uma copia e melhor que
    # nenhuma), mas o processo sai com erro — no Agendador de Tarefas, e o
    # historico da tarefa que acusa, e "copia externa que parou de acontecer"
    # nao pode ser silencioso.
    externo, detalhe = copiar_para_externo(destino)
    if externo is None:
        print(f"\n  ATENCAO: {detalhe}")
    elif externo is False:
        print(f"\n  FALHA NA COPIA EXTERNA: {detalhe}")
        print("  A copia LOCAL desta execucao esta integra e foi mantida.")
        print("=" * 70)
        return 1
    else:
        print(f"\n  copia externa verificada: {detalhe}")
        apagadas_fora = aplicar_retencao(args.reter, dir_externo())
        if apagadas_fora:
            print(f"  retencao externa: {len(apagadas_fora)} copia(s) "
                  f"apagada(s)")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
