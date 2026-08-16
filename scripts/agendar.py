"""
scripts/agendar.py
==================

Cria as tarefas diarias no Agendador de Tarefas do Windows (M12 + M8 parcial).

    python -m scripts.agendar                      # relatorio: o que criaria
    python -m scripts.agendar --aplicar            # cria/atualiza as tarefas
    python -m scripts.agendar --aplicar --limpeza-aplicar
                                                   # limpeza passa a APAGAR

Duas tarefas, e a ordem dos horarios e deliberada:

    03:00  Revvo - backup diario     -> backup-diario.bat
    03:30  Revvo - limpeza diaria    -> limpeza-diaria.bat

O backup roda ANTES da limpeza: se um dia a limpeza apagar o que nao devia,
a copia daquele mesmo dia ja existe.

A trava do M12, que este script existe para manter: **a limpeza nasce em MODO
RELATORIO** — a tarefa criada por padrao nao passa `--aplicar`, entao ela
apenas registra no log o que apagaria. O criterio de aceite do plano exige
"uma semana em modo relatorio antes de aplicar", e trocar para o modo que
APAGA material de cliente e decisao do responsavel: quando ele decidir, roda
`--aplicar --limpeza-aplicar` e a tarefa e recriada com o argumento. Este
script nunca liga o modo destrutivo sozinho.

Por que .bat como alvo, e nao o comando python direto no /TR: o alvo precisa
de tres coisas que nao cabem num /TR legivel — mudar para a pasta do projeto,
garantir a pasta de log e anexar a saida com carimbo de data. E o log e a
UNICA janela para uma tarefa que roda as 3 da manha: "roda diariamente e
REGISTRA o que apagou" e metade do criterio do M12.

Idempotente: `schtasks /F` sobrescreve a tarefa existente — rodar duas vezes
nao duplica nada.
"""

import argparse
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (nome da tarefa, .bat alvo, horario, argumentos extras)
_BACKUP = ("Revvo - backup diario", "backup-diario.bat", "03:00")
_LIMPEZA = ("Revvo - limpeza diaria", "limpeza-diaria.bat", "03:30")


def comandos(limpeza_aplicar: bool = False) -> list[list[str]]:
    """
    Os dois `schtasks /Create`, como listas de argumentos.

    Separado do `main` para ser testavel sem tocar o Agendador de verdade —
    o que o teste trava e a CONSTRUCAO: limpeza sem `--aplicar` por padrao
    (a trava do M12), `/F` para idempotencia, `/SC DAILY` nos dois.
    """
    resultado = []
    for nome, bat, horario in (_BACKUP, _LIMPEZA):
        alvo = os.path.join(RAIZ, bat)
        if bat == _LIMPEZA[1] and limpeza_aplicar:
            alvo = f'"{alvo}" --aplicar'
        resultado.append([
            "schtasks", "/Create", "/F",
            "/SC", "DAILY",
            "/ST", horario,
            "/TN", nome,
            "/TR", alvo,
        ])
    return resultado


def estado_atual() -> dict[str, str]:
    """O que o Agendador diz de cada tarefa (ou por que nao disse)."""
    estados: dict[str, str] = {}
    for nome, _bat, _hora in (_BACKUP, _LIMPEZA):
        try:
            saida = subprocess.run(
                ["schtasks", "/Query", "/TN", nome, "/FO", "LIST"],
                capture_output=True, text=True, timeout=15,
            )
            if saida.returncode == 0:
                estados[nome] = "criada"
            else:
                estados[nome] = "NAO criada"
        except Exception as e:  # sem schtasks (nao-Windows) nao e erro daqui
            estados[nome] = f"sem como consultar ({type(e).__name__})"
    return estados


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.agendar",
        description="Agenda backup e limpeza diarios (M12 + M8 parcial).",
    )
    p.add_argument("--aplicar", action="store_true",
                   help="cria/atualiza as tarefas (sem isto, so relata)")
    p.add_argument("--limpeza-aplicar", action="store_true",
                   help="a tarefa de limpeza passa a APAGAR (decisao do "
                        "responsavel, depois da semana em modo relatorio)")
    args = p.parse_args(argv)

    print("=" * 70)
    print("AGENDAMENTO DIARIO — BACKUP E LIMPEZA (M12 + M8 parcial)")
    print("=" * 70)

    if args.limpeza_aplicar and not args.aplicar:
        print("\n  --limpeza-aplicar so faz sentido com --aplicar.")
        return 1

    print("\n  estado atual no Agendador:")
    for nome, estado in estado_atual().items():
        print(f"    {nome}: {estado}")

    lista = comandos(limpeza_aplicar=args.limpeza_aplicar)
    modo = "APAGAR (--aplicar)" if args.limpeza_aplicar else "RELATORIO"
    print(f"\n  limpeza em modo: {modo}")
    for cmd in lista:
        print(f"    {' '.join(cmd)}")

    if not args.aplicar:
        print("\n  Nada foi criado (modo relatorio). Rode com --aplicar.")
        print("=" * 70)
        return 0

    falhas = 0
    for cmd in lista:
        saida = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        nome = cmd[cmd.index("/TN") + 1]
        if saida.returncode == 0:
            print(f"\n  [OK] {nome}")
        else:
            falhas += 1
            print(f"\n  [FALHA] {nome}: {(saida.stderr or saida.stdout).strip()[:200]}")

    print("=" * 70)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
