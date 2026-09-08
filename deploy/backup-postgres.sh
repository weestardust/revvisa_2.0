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

AUTOTESTE=0

while [ $# -gt 0 ]; do
    case "$1" in
        --destino)  DESTINO="$2"; shift 2 ;;
        --manter)   MANTER="$2";  shift 2 ;;
        --autoteste) AUTOTESTE=1; shift ;;
        *) echo "argumento desconhecido: $1" >&2; exit 2 ;;
    esac
done

registrar() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }

# --- Verificacao do dump, em UMA passada -------------------------------
#
# Por que uma passada, e por que NENHUM consumidor que sai antes do fim
# ---------------------------------------------------------------------
# A primeira versao deste arquivo (2026-09-06) conferia em tres passadas, e a
# do meio era `gunzip -c "$ARQ" | grep -q 'alembic_version'`. Isso quebrou em
# producao na noite de 07 para 08/09, e o modo de falha e didatico:
#
#   1. `alembic_version` e a PRIMEIRA tabela do dump (ordem alfabetica);
#   2. `grep -q` sai no primeiro casamento e FECHA o pipe;
#   3. o `gunzip`, com muito conteudo ainda por escrever, morre com SIGPIPE;
#   4. `set -o pipefail` faz o pipeline inteiro devolver o codigo do gunzip;
#   5. o `if !` le isso como "nao achou alembic_version", registra
#      "restaurar daria banco sem versao" e **APAGA o dump**.
#
# Ou seja: o diagnostico acusava a ausencia de uma coisa que estava lá, e a
# conclusao era destrutiva. Pior, era uma CORRIDA — funcionou por dois dias,
# enquanto o dump era pequeno o bastante para o gunzip terminar antes do grep
# sair, e passou a falhar todas as noites quando o banco cresceu (a primeira
# triagem real, 228 apontamentos, em 07/09). "Passou ontem" nao era prova.
#
# O conserto nao e remover o `pipefail` — ele esta certo e ja pegou coisa
# real. E nao usar consumidor que sai antes do fim: o `awk` abaixo le o dump
# INTEIRO e devolve as tres respostas de uma vez.
verificar_dump() {
    local arquivo="$1"
    local resumo tabelas tem_versao versao

    if ! gzip -t "$arquivo" 2>/dev/null; then
        echo "o gzip nao abre"
        return 1
    fi

    # `captura` vem ANTES da regra do COPY de proposito: o awk avalia as
    # regras na ordem, e a linha da versao e a seguinte a do COPY.
    resumo="$(gunzip -c "$arquivo" | awk '
        /^CREATE TABLE/          { tabelas++ }
        /alembic_version/        { tem_versao = 1 }
        captura                  { gsub(/[ \r]/, "", $0); versao = $0; captura = 0 }
        /^COPY public\.alembic_version/ { captura = 1 }
        END { printf "%d %d %s", tabelas + 0, tem_versao + 0, versao }
    ')"

    tabelas="$(echo "$resumo" | cut -d' ' -f1)"
    tem_versao="$(echo "$resumo" | cut -d' ' -f2)"
    versao="$(echo "$resumo" | cut -d' ' -f3)"

    if [ "$tabelas" -lt 10 ]; then
        echo "so $tabelas CREATE TABLE no dump (esperado >= 10)"
        return 1
    fi
    if [ "$tem_versao" != "1" ]; then
        echo "dump sem alembic_version — restaurar daria banco sem versao"
        return 1
    fi

    echo "${versao:-?}"
    return 0
}

# --- Autoteste: o script prova que a verificacao verifica ---------------
#
# Existe porque o defeito acima passou por uma releitura e por dois dias de
# execucao verde. Ele fabrica dumps em pasta temporaria — nao toca no
# PostgreSQL, nao precisa de `sudo` e nao escreve em /var/backups. Rode com
# `--autoteste` depois de qualquer mexida aqui.
#
# O caso que pega a familia do SIGPIPE e o **dump GRANDE e bom**: com o dump
# pequeno, a verificacao antiga passava.
autoteste() {
    local tmp ok=0 falhas=0
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' RETURN

    _checar() {  # _checar <descricao> <esperado: ok|erro> <arquivo>
        local desc="$1" esperado="$2" arq="$3" saida codigo
        saida="$(verificar_dump "$arq")" && codigo=0 || codigo=1
        if { [ "$esperado" = "ok" ] && [ "$codigo" = "0" ]; } ||
           { [ "$esperado" = "erro" ] && [ "$codigo" = "1" ]; }; then
            ok=$((ok + 1)); echo "  [OK]    $desc"
        else
            falhas=$((falhas + 1))
            echo "  [FALHA] $desc (esperado=$esperado, veio=$codigo: $saida)"
        fi
    }

    _cabecalho() {  # 12 CREATE TABLE + o COPY da versao
        echo "CREATE TABLE alembic_version (version_num character varying(32));"
        echo "COPY public.alembic_version (version_num) FROM stdin;"
        echo "4e2a71c3f905"
        echo "\\."
        local i
        for i in $(seq 2 12); do echo "CREATE TABLE tabela_$i (id integer);"; done
    }

    echo "--- autoteste da verificacao do dump (nenhum banco e tocado) ---"

    { _cabecalho; } | gzip > "$tmp/pequeno.sql.gz"
    _checar "dump bom e pequeno passa" ok "$tmp/pequeno.sql.gz"

    # O CASO QUE PEGA O DEFEITO DE 2026-09-08: grande o bastante para o
    # consumidor sair antes de o gunzip terminar de escrever.
    { _cabecalho
      for i in $(seq 1 200000); do
          echo "INSERT INTO tabela_2 VALUES ($i, 'enchimento para o dump crescer');"
      done; } | gzip > "$tmp/grande.sql.gz"
    _checar "dump bom e GRANDE passa (a corrida do SIGPIPE)" ok "$tmp/grande.sql.gz"

    { echo "CREATE TABLE alembic_version (version_num character varying(32));"
      local i; for i in $(seq 2 12); do echo "CREATE TABLE t_$i (id integer);"; done
      for i in $(seq 1 200000); do echo "INSERT INTO t_2 VALUES ($i, 'enchimento');"; done
    } | gzip > "$tmp/semversao.sql.gz"
    _checar "dump GRANDE sem a linha do COPY da versao ainda passa (a tabela existe)" \
            ok "$tmp/semversao.sql.gz"

    { echo "CREATE TABLE apenas_uma (id integer);"; } | gzip > "$tmp/poucas.sql.gz"
    _checar "dump com poucas tabelas e RECUSADO" erro "$tmp/poucas.sql.gz"

    { _cabecalho; } | gzip | head -c 40 > "$tmp/truncado.sql.gz"
    _checar "gzip truncado e RECUSADO" erro "$tmp/truncado.sql.gz"

    echo "nao_e_gzip" > "$tmp/lixo.sql.gz"
    _checar "arquivo que nao e gzip e RECUSADO" erro "$tmp/lixo.sql.gz"

    echo "--- $ok OK, $falhas falha(s) ---"
    [ "$falhas" -eq 0 ]
}

if [ "$AUTOTESTE" = "1" ]; then
    autoteste
    exit $?
fi

mkdir -p "$DESTINO"
CARIMBO="$(date +%Y%m%d-%H%M%S)"
ALVO="$DESTINO/dump-$CARIMBO.sql.gz"
PARCIAL="$ALVO.parcial"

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
if ! VERSAO="$(verificar_dump "$PARCIAL")"; then
    registrar "ERRO: $VERSAO — dump descartado"
    rm -f "$PARCIAL"
    exit 1
fi

mv "$PARCIAL" "$ALVO"
chmod 600 "$ALVO"
registrar "OK: $(du -h "$ALVO" | cut -f1), migracao ${VERSAO:-?}"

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
