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
import re
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Os tres estados que `modo_da_limpeza` pode devolver. Sao TRES e nao dois de
# proposito: "nao consegui ler" nao pode ser dobrado em nenhum dos outros —
# afirmar "modo relatorio" sem ter lido a tarefa foi exatamente o defeito
# corrigido em 2026-08-27 (ver a docstring da funcao).
MODO_APAGA = "apaga"
MODO_RELATORIO = "relatorio"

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


def _acao_da_tarefa(nome: str) -> str | None:
    """
    O comando + argumentos que a tarefa `nome` REALMENTE executa, ou None.

    Le por `/XML`, e a escolha do formato importa: `/FO LIST /V` traz a mesma
    informacao sob um rotulo TRADUZIDO ("Tarefa a ser executada" nesta
    maquina, "Task To Run" numa em ingles), entao parsear por rotulo funciona
    aqui e falha na maquina de outra pessoa. As tags do XML (`<Command>`,
    `<Arguments>`) sao fixas em ingles em qualquer idioma do Windows.

    Le em BYTES e decodifica na mao porque o `/XML` do schtasks sai em
    UTF-16 — com `text=True` e a codificacao do console viria lixo, e um
    lixo que nao casa com "--aplicar" seria lido como "modo relatorio", que
    e justamente a conclusao errada e tranquilizadora.
    """
    try:
        saida = subprocess.run(
            ["schtasks", "/Query", "/TN", nome, "/XML", "ONE"],
            capture_output=True, timeout=15,
        )
    except Exception:
        return None
    if saida.returncode != 0:
        return None
    for codificacao in ("utf-16", "utf-8", "cp1252"):
        try:
            xml = saida.stdout.decode(codificacao)
        except (UnicodeDecodeError, LookupError):
            continue
        if "<Exec" in xml or "<Command>" in xml:
            break
    else:
        return None

    partes = re.findall(r"<(?:Command|Arguments)>(.*?)</(?:Command|Arguments)>",
                        xml, re.DOTALL)
    if not partes:
        return None
    return " ".join(p.strip() for p in partes)


def modo_da_limpeza() -> tuple[str, str]:
    """
    A limpeza agendada APAGA ou so relata? Lido da tarefa, nao afirmado.

    Nasceu de um defeito encontrado em 2026-08-27, no levantamento de
    prontidao para o lancamento: a secao 11 do `verificar.py` imprimia a
    frase FIXA "limpeza em modo RELATORIO" — e a tarefa real desta maquina
    passava `--aplicar` havia dias. O log daquela manha mostrava 19 revisoes
    apagadas de verdade, e os apontamentos do banco tinham caido de 2.230
    para 1.882.

    O tamanho do erro nao e cosmetico: em producao a retencao e de 24 h, e a
    diferenca entre as duas leituras e "nada e apagado" contra "material de
    cliente e apagado todos os dias". E o unico diagnostico que o operador
    consulta dizia o contrario do que acontecia — a familia que este projeto
    persegue desde 2026-08-02: *toda verificacao precisa provar que
    verificou, nao so que passou*.

    Devolve (modo, detalhe). O modo e MODO_APAGA, MODO_RELATORIO, ou uma
    frase comecando por "sem como consultar" — TRES estados, porque nao
    poder ler e diferente de estar em relatorio, e dobrar um no outro
    reconstruiria o defeito.
    """
    nome = _LIMPEZA[0]
    acao = _acao_da_tarefa(nome)
    if acao is None:
        return ("sem como consultar", "o Agendador nao respondeu o /XML")
    if "--aplicar" in acao:
        return (MODO_APAGA, acao)
    return (MODO_RELATORIO, acao)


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
