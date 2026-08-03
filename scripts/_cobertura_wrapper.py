"""
scripts/_cobertura_wrapper.py
=============================

Roda UM script de verificacao com a cobertura de linha ligada e grava as linhas
executadas num arquivo. Chamado por `scripts/medir_cobertura.py`, nao a mao.

    python -m scripts._cobertura_wrapper <modulo> <arquivo_de_saida>

Por que subprocesso, e nao tudo no mesmo processo
-------------------------------------------------
Porque metade da configuracao deste sistema e lida no import. `testar_e2e` fixa
banco, `SCORM_TEMP_DIR` e tabela de precos **antes** de importar `app`;
`testar_parecer` limpa uma variavel e recarrega o modulo. Rodar os 27 scripts no
mesmo processo faria o primeiro import de `app` decidir o ambiente de todos os
outros — e o resultado seria uma medicao de cobertura obtida num ambiente que
nenhum script pediu. Um processo por script mantem cada um no ambiente dele; o
merge acontece no pai.

Por que `sys.monitoring` e nao `sys.settrace`
--------------------------------------------
Duas razoes, e a segunda e um defeito registrado da auditoria de 2026-08-01:

1. **Velocidade.** `sys.monitoring` (Python 3.12+) permite responder `DISABLE` num
   evento de linha, e o interpretador para de notificar aquela linha. Cobertura so
   precisa saber se a linha rodou **uma vez**, entao o custo cai a cada linha ja
   vista, em vez de pagar em todo laco.

2. **Threads.** `settrace` e *por thread*: quem liga no principal nao ve o que
   roda nas threads do `TestClient`, e a auditoria teve de **descartar uma medicao
   inteira** por causa disso (os routers apareceram com 0%). `sys.monitoring` e do
   interpretador, entao thread nova ja nasce instrumentada — sem `threading.settrace`
   e sem o risco de esquecer.

Nenhuma dependencia nova: e biblioteca padrao.
"""

import json
import os
import runpy
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALVO_PREFIXO = os.path.join(RAIZ, "app") + os.sep


def main() -> int:
    if len(sys.argv) != 3:
        print("uso: python -m scripts._cobertura_wrapper <modulo> <saida.json>")
        return 2
    modulo, saida = sys.argv[1], sys.argv[2]

    mon = sys.monitoring
    ferramenta = mon.COVERAGE_ID
    mon.use_tool_id(ferramenta, "medir_cobertura")

    vistas: dict[str, set[int]] = {}

    def em_linha(code, numero_da_linha):
        arquivo = code.co_filename
        # Só `app/`: instrumentar os proprios scripts inflaria o numero com
        # codigo de teste, que e exatamente o que a medicao NAO quer saber.
        if not arquivo.startswith(ALVO_PREFIXO):
            return mon.DISABLE
        alvo = vistas.setdefault(arquivo, set())
        alvo.add(numero_da_linha)
        # Ja registrada: o interpretador pode parar de avisar sobre ela.
        return mon.DISABLE

    mon.register_callback(ferramenta, mon.events.LINE, em_linha)
    mon.set_events(ferramenta, mon.events.LINE)

    # Os nossos dois argumentos saem de `sys.argv` antes de o alvo rodar: varios
    # scripts usam `argparse`, e `testar_aplicacao` recusou os argumentos do
    # wrapper com "unrecognized arguments" — o alvo tem de ver a mesma linha de
    # comando que veria se fosse chamado direto. `alter_sys` troca so o argv[0].
    sys.argv = [modulo]

    codigo_de_saida = 0
    try:
        runpy.run_module(f"scripts.{modulo}", run_name="__main__", alter_sys=True)
    except SystemExit as e:
        codigo_de_saida = e.code if isinstance(e.code, int) else (0 if not e.code else 1)
    except BaseException:
        # O pai decide o que fazer com script que explode; aqui o que importa e
        # nao perder a medicao do que rodou ATE explodir.
        import traceback
        traceback.print_exc()
        codigo_de_saida = 1
    finally:
        try:
            mon.set_events(ferramenta, 0)
            mon.free_tool_id(ferramenta)
        except Exception:      # pragma: no cover - encerramento
            pass
        with open(saida, "w", encoding="utf-8") as f:
            json.dump(
                {arq: sorted(linhas) for arq, linhas in vistas.items()},
                f,
            )

    return codigo_de_saida


if __name__ == "__main__":
    raise SystemExit(main())
