#!/usr/bin/env bash
#
# Backup do PostgreSQL da VM — dump verificado, com rotacao.
#
# Por que este arquivo existe
# ---------------------------
# O `scripts/backup.py` RECUSA Postgres de proposito (ver a docstring dele: o
# backup consistente de Postgres e `pg_dump`, e fingir que um script de SQLite
# serve para os dois seria pior que recusar). Esta e a peca que faltava do lado
# do servidor.
#
# Ate 2026-09-06 nao existia backup do banco de producao em NENHUMA camada: nao
# e Cloud SQL, o disco nao tem agenda de snapshot e nao havia snapshot criado.
# O snapshot depende de quem administra o projeto no GCP; ESTE script nao, e
# cobre o que mais provavelmente da errado — migracao ruim, exclusao acidental,
# corrupcao logica.
#
# O que ele NAO cobre, declarado em vez de omitido: perder o disco ou a VM. Para
# isso o dump precisa sair da maquina (ver `--destino` e a §5 do runbook).
#
# A verificacao nao e opcional
# ----------------------------
# Um dump quebrado tem tamanho plausivel e so se descobre na hora de restaurar,
# que e a pior hora possivel. E a licao do M8 (2026-08-16): copia externa e
# conferida NO DESTINO, porque disco com setor ruim produz arquivo com tamanho
# certo e conteudo podre. Aqui isso e: o gzip tem de abrir, o dump tem de conter
# CREATE TABLE e tem de trazer a linha do `alembic_version` — sem ela, restaurar
# produziria um banco que o codigo nao reconhece.
#
# Uso:
#   backup-postgres.sh                 # dump em /var/backups/revvo
#   backup-postgres.sh --destino DIR   # outra pasta
#
set -euo pipefail

BANCO="${REVVO_DB:-scorm_review}"
DESTINO="${REVVO_BACKUP_DIR:-/var/backups/revvo}"
MANTER="${REVVO_BACKUP_MANTER:-14}"

while [ $# -gt 0 ]; do
    case "$1" in
        --destino) DESTINO="$2"; shift 2 ;;
        --manter)  MANTER="$2";  shift 2 ;;
        *) echo "argumento desconhecido: $1" >&2; exit 2 ;;
    esac
done

mkdir -p "$DESTINO"
CARIMBO="$(date +%Y%m%d-%H%M%S)"
ALVO="$DESTINO/dump-$CARIMBO.sql.gz"
PARCIAL="$ALVO.parcial"

registrar() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }

registrar "iniciando dump de '$BANCO' para $ALVO"

# `--no-owner --no-privileges`: o dump precisa restaurar numa VM nova, onde os
# papeis do Postgres podem nao existir com os mesmos nomes.
if ! sudo -u postgres pg_dump --no-owner --no-privileges "$BANCO" | gzip > "$PARCIAL"; then
    registrar "ERRO: pg_dump falhou"
    rm -f "$PARCIAL"
    exit 1
fi

# --- Verificacao. Nome definitivo so DEPOIS de passar --------------------
# Escrever direto no nome final deixaria um dump reprovado com cara de backup
# bom — quem procurasse o mais recente pegaria justamente o quebrado.
if ! gzip -t "$PARCIAL" 2>/dev/null; then
    registrar "ERRO: o gzip nao abre — dump descartado"
    rm -f "$PARCIAL"
    exit 1
fi

TABELAS="$(gunzip -c "$PARCIAL" | grep -c '^CREATE TABLE' || true)"
if [ "$TABELAS" -lt 10 ]; then
    registrar "ERRO: so $TABELAS CREATE TABLE no dump (esperado >= 10) — descartado"
    rm -f "$PARCIAL"
    exit 1
fi

if ! gunzip -c "$PARCIAL" | grep -q 'alembic_version'; then
    registrar "ERRO: dump sem alembic_version — restaurar daria banco sem versao"
    rm -f "$PARCIAL"
    exit 1
fi

VERSAO="$(gunzip -c "$PARCIAL" | grep -A3 'COPY public.alembic_version' \
          | sed -n '2p' | tr -d ' \r' || true)"

mv "$PARCIAL" "$ALVO"
chmod 600 "$ALVO"
registrar "OK: $(du -h "$ALVO" | cut -f1), $TABELAS tabelas, migracao ${VERSAO:-?}"

# --- Rotacao -------------------------------------------------------------
# Apaga por CONTAGEM e nao por idade: o backup de um sistema que ficou duas
# semanas parado continua sendo o unico que existe, e apagar por idade o
# levaria embora justamente quando nao ha substituto.
TOTAL="$(find "$DESTINO" -maxdepth 1 -name 'dump-*.sql.gz' | wc -l)"
if [ "$TOTAL" -gt "$MANTER" ]; then
    find "$DESTINO" -maxdepth 1 -name 'dump-*.sql.gz' -printf '%T@ %p\n' \
        | sort -n | head -n "$((TOTAL - MANTER))" | cut -d' ' -f2- \
        | while read -r velho; do
            registrar "rotacao: removendo $(basename "$velho")"
            rm -f "$velho"
        done
fi

registrar "concluido ($TOTAL dump(s) na pasta, mantendo $MANTER)"
