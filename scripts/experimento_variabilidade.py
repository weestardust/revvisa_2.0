"""
scripts/experimento_variabilidade.py
====================================

Mede a REPRODUTIBILIDADE da revisao: quanto duas execucoes do mesmo pacote,
com a mesma configuracao, encontram os mesmos problemas.

    python -m scripts.experimento_variabilidade <pacote.zip> --rodadas 3

Motivacao: ao comparar duas revisoes do mesmo curso observou-se apenas 52% de
sobreposicao. Isso tem tres consequencias praticas:

    1. uma rodada encontra menos do que o conjunto encontraria;
    2. dois revisores recebem relatorios diferentes do mesmo curso;
    3. comparacoes entre configuracoes (esforco, modelo) ficam sem significado
       se a variacao natural for maior que o efeito medido.

Este script quantifica isso. Executa N revisoes completas em sequencia, no
mesmo pacote, e calcula a sobreposicao par a par e a uniao.

ATENCAO: cada rodada consome credito da API. O custo aparece no resumo final.
As revisoes ficam no banco, marcadas no nome do arquivo com "[exp N]".
"""

import argparse
import difflib
import itertools
import os
import shutil
import sys
import time
import uuid

from sqlalchemy import select

from app.db.models import ProjetoCurso, RevisaoSCORM, Usuario
from app.db.database import SessionLocal
from app.worker.tasks import SCORM_TEMP_DIR, processar_scorm_task


def _normalizar(texto: str) -> str:
    return " ".join(texto.split()).lower()


def _equivalentes(a: str, b: str, limiar: float = 0.72) -> bool:
    """Dois trechos descrevem o mesmo problema?

    Casamento tolerante: a IA pode recortar o trecho com mais ou menos
    contexto em cada rodada. Comparar so por igualdade exata superestimaria
    a variabilidade.
    """
    if a in b or b in a:
        return True
    return difflib.SequenceMatcher(None, a[:120], b[:120]).ratio() >= limiar


def _sobreposicao(lista_a: list[str], lista_b: list[str]) -> int:
    """Quantos itens de A tem equivalente em B."""
    return sum(1 for a in lista_a if any(_equivalentes(a, b) for b in lista_b))


def preparar_revisao(db, caminho_pacote: str, rodada: int) -> int:
    """Cria o registro e copia o pacote para a area temporaria do worker."""
    usuario = db.execute(select(Usuario).order_by(Usuario.id)).scalars().first()
    projeto = db.execute(select(ProjetoCurso).order_by(ProjetoCurso.id)).scalars().first()
    if usuario is None or projeto is None:
        raise SystemExit("Rode antes: python -m scripts.inicializar")

    os.makedirs(SCORM_TEMP_DIR, exist_ok=True)
    destino = os.path.join(SCORM_TEMP_DIR, f"exp_{uuid.uuid4().hex}.zip")
    shutil.copy2(caminho_pacote, destino)

    revisao = RevisaoSCORM(
        usuario_id=usuario.id,
        projeto_id=projeto.id,
        nome_arquivo_original=f"[exp {rodada}] {os.path.basename(caminho_pacote)}",
        caminho_arquivo_temp=destino,
    )
    db.add(revisao)
    db.commit()
    db.refresh(revisao)
    return revisao.id


def main() -> None:
    p = argparse.ArgumentParser(description="Mede a reprodutibilidade da revisao.")
    p.add_argument("pacote", help="Caminho do .zip a revisar")
    p.add_argument("--rodadas", type=int, default=3, help="Quantas execucoes (default 3)")
    args = p.parse_args()

    if not os.path.isfile(args.pacote):
        raise SystemExit(f"Arquivo nao encontrado: {args.pacote}")

    print("=" * 72)
    print(f"EXPERIMENTO DE REPRODUTIBILIDADE — {args.rodadas} rodadas")
    print(f"pacote: {os.path.basename(args.pacote)}")
    print("=" * 72)

    ids: list[int] = []
    db = SessionLocal()
    try:
        for rodada in range(1, args.rodadas + 1):
            rid = preparar_revisao(db, args.pacote, rodada)
            print(f"\n--- rodada {rodada}/{args.rodadas} (revisao #{rid}) ---")
            inicio = time.monotonic()
            # `apply` executa a tarefa Celery localmente, de forma sincrona,
            # sem passar pela fila — nao interfere no worker em producao.
            resultado = processar_scorm_task.apply(args=[rid]).get()
            print(f"    {time.monotonic() - inicio:.0f}s -> {resultado}")
            ids.append(rid)
    finally:
        db.close()

    # --- Analise ---------------------------------------------------------
    db = SessionLocal()
    try:
        problemas: dict[int, list[str]] = {}
        for rid in ids:
            revisao = db.get(RevisaoSCORM, rid)
            vistos, lista = set(), []
            for a in revisao.apontamentos:
                chave = _normalizar(a.trecho_original)[:70]
                if chave in vistos:
                    continue
                vistos.add(chave)
                lista.append(chave)
            problemas[rid] = lista
    finally:
        db.close()

    print()
    print("=" * 72)
    print("RESULTADO")
    print("=" * 72)
    for rid, lista in problemas.items():
        print(f"  revisao #{rid}: {len(lista)} problemas distintos")

    print("\n  sobreposicao par a par:")
    taxas = []
    for a, b in itertools.combinations(ids, 2):
        comuns = _sobreposicao(problemas[a], problemas[b])
        base = min(len(problemas[a]), len(problemas[b])) or 1
        taxa = 100 * comuns / base
        taxas.append(taxa)
        print(f"    #{a} vs #{b}: {comuns} em comum  ({taxa:.0f}% do menor conjunto)")

    # Uniao aproximada: acumula problemas ainda nao vistos.
    uniao: list[str] = []
    for lista in problemas.values():
        for item in lista:
            if not any(_equivalentes(item, u) for u in uniao):
                uniao.append(item)

    media_individual = sum(len(l) for l in problemas.values()) / len(problemas)
    print(f"\n  uniao das {len(ids)} rodadas: {len(uniao)} problemas distintos")
    print(f"  media por rodada        : {media_individual:.1f}")
    print(f"  cobertura de UMA rodada : {100 * media_individual / max(len(uniao),1):.0f}% da uniao")
    if taxas:
        print(f"  sobreposicao media      : {sum(taxas)/len(taxas):.0f}%")

    print()
    print("  Interpretacao: se a cobertura de uma rodada for muito abaixo de 100%,")
    print("  executar duas vezes e unir os resultados aumenta a deteccao — ao custo")
    print("  de dobrar o valor gasto em IA.")
    print("=" * 72)


if __name__ == "__main__":
    sys.exit(main())
