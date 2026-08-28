"""
scripts/preservar_baselines.py
==============================

Tira da retencao as revisoes que sustentam as MEDICOES do projeto.

    python -m scripts.preservar_baselines              # relatorio: o que faria
    python -m scripts.preservar_baselines --aplicar    # marca como sem prazo
    python -m scripts.preservar_baselines --desfazer --aplicar   # devolve o prazo

Por que este script existe
--------------------------
Quando se muda algo que pode afetar a qualidade da revisao — o texto de
instrucao da IA, o fornecedor, o tamanho dos blocos —, a unica forma honesta de
saber se melhorou e comparar contra material FIXO, cujos erros ja foram
conferidos a mao. E o que o `experimento_lote.py` faz.

Para essa reexecucao funcionar, `preparar()` precisa de DUAS coisas, e as duas
morrem na retencao:

1. **o arquivo original em disco** — os fragmentos sao re-extraidos dele a cada
   rodada (`extrair_trechos(rev)`);
2. **a linha da revisao no banco** — que carrega `regras_snapshot` e
   `criterios_snapshot`, ou seja, o que valia na epoca.

O que se perde quando elas expiram nao sao os numeros ja publicados (esses
estao nos documentos) — e a **capacidade de fazer comparacao nova** contra o
mesmo material. Toda pergunta futura de "essa mudanca melhorou?" recomecaria do
zero: outro curso, outra marcacao a mao, dias de trabalho.

E nao e hipotese: **a #33 ja perdeu o arquivo**. Sobraram os 210 apontamentos,
que sozinhos nao rodam nada.

Como funciona, e por que assim
------------------------------
`limpar_expirados` so olha revisao com `data_expiracao` preenchida. Zerar essa
coluna tira a revisao do alcance da limpeza **sem tocar em uma linha de codigo
da limpeza** — e e reversivel com `--desfazer`.

O preco esta declarado e e do responsavel (decidido em 2026-08-27): o material
desses cursos de cliente (CAIXA, GOL, Santander) fica nesta maquina por tempo
indeterminado, em vez de sair em 30 dias. E excecao deliberada para medicao,
nao acumulo silencioso — por isso a lista mora AQUI, com o motivo de cada uma,
em vez de virar um UPDATE avulso que deixa 12 linhas sem prazo e ninguem sabe
por que.

**Vale so para a maquina de desenvolvimento.** Em producao a retencao e de 24 h
por decisao de produto, e nao ha baseline nenhuma para preservar la.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select  # noqa: E402

from app.db.database import SessionLocal  # noqa: E402
from app.db.models import RevisaoSCORM  # noqa: E402

# id -> por que esta revisao e material de medicao.
#
# Acrescentar aqui e o caminho certo quando nascer uma baseline nova. Tirar
# daqui e decisao consciente de que aquela medicao deixou de importar.
BASELINES: dict[int, str] = {
    33: "1a revisao real no Gemini (PPTX, 210 apontamentos). O ARQUIVO JA SE "
        "PERDEU — preservar aqui guarda so os apontamentos, que ainda valem "
        "como historico de provedor. Custo em disco: zero.",
    42: "SCORM real: 7 achados visuais legitimos que motivaram o VIS-1 (o "
        "print do SCORM passou a existir).",
    43: "a revisao de ~55 min que fixou o visibility_timeout do M16, e o "
        "material da calibracao do ORT-2 (dicionario como veto).",
    44: "176 apontamentos com print — material do caminho de volta (v2.9).",
    45: "storyboard PPTX da CAIXA: o material do ORT-3 e do PROD-1. E a "
        "revisao que mostrou que 29% da triagem era ruido.",
    46: "Gemini no curso Operacao Alpha — uma das TRES da comparacao de "
        "provedores que originou o MARC-1 (v3.3/v3.5).",
    49: "Anthropic SEM o MARC-1, mesmo curso — o meio da comparacao de tres.",
    50: "Textos.docx (284 apontamentos): export de traducao do Storyline, o "
        "melhor caso de revisao de tela.",
    51: "Textos.docx (270 apontamentos): o par do #50.",
    52: "curso baixado por endereco web — unico material desse caminho.",
    53: "**a referencia dos experimentos**: `experimento_lote` a usa como base "
        "(MED-8, MED-9, Etapa 5, PRO-3, Etapa 8). Se sobrar uma so, e esta.",
    54: "3971_pre-work: o segundo material que confirmou a direcao do MARC-1.",
}


def _linhas(db):
    return db.execute(
        select(RevisaoSCORM).where(RevisaoSCORM.id.in_(tuple(BASELINES)))
    ).scalars().all()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.preservar_baselines",
        description="Tira da retencao as revisoes que sustentam as medicoes.",
    )
    p.add_argument("--aplicar", action="store_true",
                   help="grava (sem isto, so relata o que faria)")
    p.add_argument("--desfazer", action="store_true",
                   help="devolve o prazo, usando a data de conclusao + retencao")
    args = p.parse_args(argv)

    print("=" * 74)
    print("BASELINES DE MEDICAO — " +
          ("DEVOLVER A RETENCAO" if args.desfazer else "TIRAR DA RETENCAO"))
    print("=" * 74)

    db = SessionLocal()
    try:
        achadas = {r.id: r for r in _linhas(db)}
        faltando = sorted(set(BASELINES) - set(achadas))
        if faltando:
            # Nao e erro: uma revisao ja apagada nao volta. Mas TEM de aparecer,
            # senao "preservadas: 9" seria lido como "as 12 estao seguras".
            print(f"\n  [!] {len(faltando)} ja nao existe(m) no banco: {faltando}")
            print("      (apagadas antes desta preservacao — nao ha o que fazer)")

        mudadas = 0
        print()
        for rid in sorted(achadas):
            rev = achadas[rid]
            tem_arquivo = bool(rev.caminho_arquivo_temp) and os.path.exists(
                rev.caminho_arquivo_temp or ""
            )
            if args.desfazer:
                alvo_precisa_mudar = rev.data_expiracao is None
                estado = "sem prazo" if rev.data_expiracao is None else "com prazo"
            else:
                alvo_precisa_mudar = rev.data_expiracao is not None
                estado = (f"expira {rev.data_expiracao:%Y-%m-%d}"
                          if rev.data_expiracao else "ja sem prazo")

            marca = "->" if alvo_precisa_mudar else "  "
            arquivo = "arquivo OK" if tem_arquivo else "SEM arquivo em disco"
            print(f"  {marca} #{rid:<3} {estado:<18} {arquivo}")
            if not tem_arquivo and not args.desfazer:
                print("        (so os apontamentos sobrevivem; nao da para "
                      "reexecutar o experimento com ela)")

            if alvo_precisa_mudar and args.aplicar:
                if args.desfazer:
                    # Devolve o prazo a partir da CONCLUSAO, e nao de "agora":
                    # contar de hoje daria sobrevida que a politica nunca
                    # concedeu, o que e o oposto de "desfazer".
                    #
                    # E a conclusao e derivada, nao lida: `revisoes_scorm` NAO
                    # tem coluna de conclusao — o projeto ja sabia disso (v3.5,
                    # ao medir latencia) e usa o ultimo apontamento como marco.
                    # A primeira versao deste script lia `rev.data_conclusao` e
                    # teria quebrado com AttributeError; foi o teste do desfazer
                    # numa COPIA que pegou, antes de tocar o banco de verdade.
                    from datetime import timedelta

                    marcos = [a.data_criacao for a in rev.apontamentos
                              if a.data_criacao]
                    base = max(marcos) if marcos else rev.data_criacao
                    dias = int(os.getenv("RETENCAO_RELATORIO_DIAS", "30"))
                    rev.data_expiracao = base + timedelta(days=dias)
                else:
                    rev.data_expiracao = None
                mudadas += 1

        if args.aplicar:
            db.commit()
            print(f"\n  {mudadas} revisao(oes) alterada(s).")
        else:
            pendentes = sum(
                1 for r in achadas.values()
                if (r.data_expiracao is None) == bool(args.desfazer)
            )
            print(f"\n  MODO RELATORIO: {pendentes} mudaria(m). "
                  "Rode com --aplicar para gravar.")

        print("=" * 74)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
