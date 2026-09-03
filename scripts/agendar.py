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
import datetime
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

# (nome da tarefa, .bat alvo, horario)
_BACKUP = ("Revvo - backup diario", "backup-diario.bat", "03:00")
_LIMPEZA = ("Revvo - limpeza diaria", "limpeza-diaria.bat", "03:30")

# M6 (2026-09-01): o reconciliador do M15 existia e nao era chamado por
# ninguem. `scripts/reconciliar.py` foi escrito em 15/08 para re-enfileirar a
# revisao `Pendente` orfa — a que o processo web comitou e nao conseguiu
# enfileirar — e o unico gatilho dele era a rota `/status`, ou seja, alguem
# com a tela aberta. Quem fecha a aba e o caso que mais precisa: a revisao
# fica parada ate o watchdog de 45 min declarar abandono e mandar enviar o
# arquivo de novo, que custa uma revisao paga inteira.
#
# NAO e diaria, e o motivo e o desfecho: as outras duas sao higiene noturna e
# esta e recuperacao. Recuperar de madrugada uma revisao enviada as 10h nao
# recupera nada — o usuario ja recebeu a falha e ja reenviou. De 15 em 15
# minutos o pior caso vira 15 min de espera a mais, dentro do watchdog.
_RECONCILIAR = ("Revvo - reconciliar revisoes", "reconciliar-periodico.bat",
                None)
_RECONCILIAR_MINUTOS = 15


def comandos(limpeza_aplicar: bool = False,
             reconciliar_aplicar: bool = False) -> list[list[str]]:
    """
    Os tres `schtasks /Create`, como listas de argumentos.

    Separado do `main` para ser testavel sem tocar o Agendador de verdade —
    o que o teste trava e a CONSTRUCAO: limpeza e reconciliacao sem
    `--aplicar` por padrao (a trava do M12, estendida ao M6), `/F` para
    idempotencia, e a periodicidade certa de cada uma.

    **Os dois interruptores sao independentes de proposito.** Um so ligaria
    junto duas decisoes que nao tem nada a ver uma com a outra: apagar
    material de cliente e re-enfileirar tarefa. Quem decide uma nao decidiu a
    outra.
    """
    resultado = []
    for nome, bat, horario in (_BACKUP, _LIMPEZA, _RECONCILIAR):
        alvo = os.path.join(RAIZ, bat)
        ligar = ((bat == _LIMPEZA[1] and limpeza_aplicar)
                 or (bat == _RECONCILIAR[1] and reconciliar_aplicar))
        if ligar:
            alvo = f'"{alvo}" --aplicar'
        if horario is None:                      # periodica, nao diaria
            agenda = ["/SC", "MINUTE", "/MO", str(_RECONCILIAR_MINUTOS)]
        else:
            agenda = ["/SC", "DAILY", "/ST", horario]
        resultado.append([
            "schtasks", "/Create", "/F",
            *agenda,
            "/TN", nome,
            "/TR", alvo,
        ])
    return resultado


def ajuste_de_energia(nome: str) -> list[str]:
    """
    O comando que desfaz os padroes de ENERGIA do Agendador, para uma tarefa.

    `schtasks /Create` nao tem flag para condicao de energia, entao a tarefa
    nasce com os padroes do Windows: `DisallowStartIfOnBatteries` e
    `StopIfGoingOnBatteries` LIGADOS. Num desktop isso nunca aparece; num
    laptop significa que a tarefa das 03:00 e RECUSADA toda vez que a maquina
    estiver na bateria — e o codigo devolvido e `0x800710E0` ("o operador ou
    administrador recusou a solicitacao"), que nao menciona bateria em lugar
    nenhum e por isso nao leva ninguem a procurar ali.

    Medido nesta maquina em 2026-09-03: o backup rodou em 16/08, 21/08, 27/08
    e 02/09 — quatro execucoes em dezoito dias, exatamente as vezes em que a
    maquina estava na tomada, e duas delas fora do horario (06:00 e 13:33)
    porque foram execucoes atrasadas no boot. O `verificar.py` §11 relatava a
    tarefa como presente e pronta, e ela estava: o que nao acontecia era a
    EXECUCAO. Tarefa agendada nao e tarefa executada.

    `StartWhenAvailable` fecha a outra metade: sem ele a execucao perdida nao
    e recuperada quando a maquina volta, e um dia sem backup vira um buraco
    permanente na serie em vez de um atraso.

    Devolve o comando em vez de executa-lo, pela mesma razao de `comandos()`:
    da para travar a CONSTRUCAO em teste sem tocar o Agendador de verdade.
    """
    script = (
        f"$t = Get-ScheduledTask -TaskName '{nome}'; "
        "$t.Settings.DisallowStartIfOnBatteries = $false; "
        "$t.Settings.StopIfGoingOnBatteries = $false; "
        "$t.Settings.StartWhenAvailable = $true; "
        "Set-ScheduledTask -InputObject $t | Out-Null"
    )
    return ["powershell", "-NonInteractive", "-Command", script]


# Os codigos do Agendador que merecem frase em vez de numero. Os quatro
# primeiros sao estados normais e NAO sao defeito; o quinto e o de 2026-09-03.
#
# **As chaves sao UNSIGNED, e isso nao e detalhe de estilo.** As duas
# ferramentas devolvem o MESMO valor de bits em representacoes diferentes: o
# `schtasks` imprime `-2147020576` (int32 com sinal) e o
# `Get-ScheduledTaskInfo` devolve `2147946720` (uint32) — os dois sao
# `0x800710E0`. Um dicionario com a chave de uma das duas formas nao acha a
# outra, e o efeito seria o pior possivel aqui: o codigo de RECUSA cairia no
# ramo "desconhecido" e a §11 imprimiria um numero cru justamente no caso que
# ela existe para explicar. Achado ao testar contra a tarefa real, nao por
# leitura.
CODIGOS_TAREFA: dict[int, tuple[bool, str]] = {
    0x0: (True, "concluida sem erro"),
    0x41300: (True, "pronta, ainda nao executada neste ciclo"),
    0x41301: (True, "em execucao agora"),
    0x41303: (True, "nunca executada"),
    0x800710E0: (False, (
        "RECUSADA pelo Windows. Em maquina de bateria isto e quase sempre a "
        "condicao de energia: a tarefa nao roda fora da tomada"
    )),
    0x8004131F: (False, (
        "outra instancia da mesma tarefa ja estava em execucao"
    )),
}

_MAX_HORAS_SEM_RODAR = 48


def normalizar_codigo(codigo: int) -> int:
    """
    A mesma saida do Agendador em uma so representacao (uint32).

    `schtasks` devolve int32 com sinal e `Get-ScheduledTaskInfo` devolve
    uint32; sem esta normalizacao o mesmo defeito tem duas chaves e o
    `CODIGOS_TAREFA` erra em uma delas.
    """
    return codigo & 0xFFFFFFFF


def execucao_recente(nome: str) -> list[str]:
    """
    O comando que pergunta QUANDO a tarefa rodou e COM QUE resultado.

    Existe porque a §11 do `verificar.py` conferia a EXISTENCIA da tarefa, e
    existencia nao e execucao. Em 2026-09-03 as duas tarefas apareciam como
    presentes e "Pronto" enquanto o backup rodava quatro vezes em dezoito dias
    — o Agendador vinha recusando as demais por condicao de energia, e nada na
    verificacao olhava para o resultado.

    **Sai por `Get-ScheduledTaskInfo`, e nao por `schtasks /FO LIST /V`, de
    proposito.** O `/FO LIST` e TRADUZIDO — nesta maquina imprime "Ultimo
    resultado" —, e casar rotulo traduzido e a armadilha que o B2 ja custou uma
    vez. Os nomes de propriedade do PowerShell sao fixos em ingles.

    A data sai formatada pelo proprio PowerShell em ISO, em vez do
    `/Date(...)/` que o `ConvertTo-Json` produz no PS 5.1: menos uma conversao
    para errar. `LastRunTime` nulo vira string vazia, que o leitor distingue.
    """
    script = (
        f"$i = Get-ScheduledTaskInfo -TaskName '{nome}' -ErrorAction Stop; "
        "$d = if ($i.LastRunTime) "
        "{ $i.LastRunTime.ToString('yyyy-MM-ddTHH:mm:ss') } else { '' }; "
        "Write-Output \"$d|$($i.LastTaskResult)\""
    )
    return ["powershell", "-NonInteractive", "-Command", script]


def ler_execucao(nome: str) -> tuple[str, int] | None:
    """
    Executa `execucao_recente` e devolve `(quando_iso, codigo)`, ou `None`.

    `None` significa "nao deu para perguntar" — fora do Windows, sem
    PowerShell, tarefa inexistente. Nao poder ler nao e o mesmo que estar
    quebrada, e dobrar um no outro e o defeito do B2.
    """
    try:
        saida = subprocess.run(execucao_recente(nome), capture_output=True,
                               text=True, timeout=60)
        if saida.returncode != 0:
            return None
        bruto = (saida.stdout or "").strip()
        quando, _, codigo = bruto.partition("|")
        return quando.strip(), normalizar_codigo(int(codigo.strip()))
    except Exception:
        return None


def estado_de_energia(nome: str) -> list[str]:
    """O comando que LE as tres propriedades que o `ajuste_de_energia` grava."""
    script = (
        f"$t = Get-ScheduledTask -TaskName '{nome}' -ErrorAction Stop; "
        "Write-Output \"$($t.Settings.DisallowStartIfOnBatteries)|"
        "$($t.Settings.StopIfGoingOnBatteries)|"
        "$($t.Settings.StartWhenAvailable)\""
    )
    return ["powershell", "-NonInteractive", "-Command", script]


def ler_energia(nome: str) -> bool | None:
    """
    A tarefa esta configurada para rodar na bateria? `None` = nao deu para ler.

    Existe para separar dois estados que o codigo da ultima execucao nao
    separa: "esta recusando AGORA" e "recusou no passado e ja foi
    consertada". Sem esta leitura, a §11 continuaria vermelha entre o conserto
    e a proxima execucao agendada — alarme sobre defeito ja resolvido, que e a
    forma mais rapida de ensinar alguem a ignorar a verificacao.
    """
    try:
        saida = subprocess.run(estado_de_energia(nome), capture_output=True,
                               text=True, timeout=60)
        if saida.returncode != 0:
            return None
        partes = [p.strip().lower() for p in (saida.stdout or "").strip().split("|")]
        if len(partes) != 3:
            return None
        proibe, interrompe, recupera = partes
        return proibe == "false" and interrompe == "false" and recupera == "true"
    except Exception:
        return None


# O Agendador nao devolve data vazia para tarefa que nunca rodou: devolve esta
# SENTINELA. Sem trata-la, uma tarefa recem-criada e lida como "nao roda ha
# 9.774 dias" e o diagnostico sugere que a maquina passou 27 anos desligada —
# alarme falso no primeiro minuto de vida da tarefa, que e exatamente quando
# alguem esta olhando. Encontrado ao criar a tarefa do M6 em 2026-09-03.
SENTINELA_NUNCA_EXECUTADA = "1999-11-30T00:00:00"

CODIGO_NUNCA_EXECUTADA = 0x41303


def horas_desde(quando_iso: str) -> float | None:
    """
    Horas desde a execucao, ou `None` se a data nao for legivel OU sentinela.

    A sentinela devolve `None` (e nao um numero enorme) porque "nunca rodou"
    nao e um atraso: e a ausencia de historico, e quem consome precisa poder
    distinguir os dois.
    """
    if quando_iso.strip() == SENTINELA_NUNCA_EXECUTADA:
        return None
    try:
        return (datetime.datetime.now()
                - datetime.datetime.fromisoformat(quando_iso)).total_seconds() / 3600
    except Exception:
        return None


def estado_atual() -> dict[str, str]:
    """O que o Agendador diz de cada tarefa (ou por que nao disse)."""
    estados: dict[str, str] = {}
    for nome, _bat, _hora in (_BACKUP, _LIMPEZA, _RECONCILIAR):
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
    p.add_argument("--reconciliar-aplicar", action="store_true",
                   help="a tarefa de reconciliacao passa a RE-ENFILEIRAR a "
                        "revisao Pendente orfa (decisao do responsavel)")
    args = p.parse_args(argv)

    print("=" * 70)
    print("AGENDAMENTO — BACKUP, LIMPEZA E RECONCILIACAO (M12 + M8 + M6)")
    print("=" * 70)

    for flag, nome in ((args.limpeza_aplicar, "--limpeza-aplicar"),
                       (args.reconciliar_aplicar, "--reconciliar-aplicar")):
        if flag and not args.aplicar:
            print(f"\n  {nome} so faz sentido com --aplicar.")
            return 1

    print("\n  estado atual no Agendador:")
    for nome, estado in estado_atual().items():
        print(f"    {nome}: {estado}")

    lista = comandos(limpeza_aplicar=args.limpeza_aplicar,
                     reconciliar_aplicar=args.reconciliar_aplicar)
    modo = "APAGAR (--aplicar)" if args.limpeza_aplicar else "RELATORIO"
    print(f"\n  limpeza em modo: {modo}")
    modo_rec = ("RE-ENFILEIRAR (--aplicar)" if args.reconciliar_aplicar
                else "RELATORIO")
    print(f"  reconciliacao em modo: {modo_rec}")
    if not args.reconciliar_aplicar:
        # Dito aqui e nao so no .bat: em relatorio esta tarefa NAO recupera
        # nada, e o preco de nao recuperar e uma revisao paga de novo. E o
        # oposto da limpeza, cujo modo relatorio nao custa nada.
        print("       (em relatorio ela LISTA a revisao orfa e nao a "
              "re-enfileira —")
        print("        a orfa segue morrendo no watchdog de 45 min)")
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
            # Criar nao basta: sem este ajuste a tarefa nasce recusando rodar
            # na bateria, que num laptop e a maior parte das madrugadas.
            energia = subprocess.run(ajuste_de_energia(nome),
                                     capture_output=True, text=True,
                                     timeout=60)
            if energia.returncode == 0:
                print("       energia: roda na bateria e recupera execucao "
                      "perdida")
            else:
                falhas += 1
                motivo = (energia.stderr or energia.stdout).strip()[:200]
                print(f"       [FALHA] ajuste de energia: {motivo}")
                print("       (a tarefa existe, mas sera RECUSADA na bateria)")
        else:
            falhas += 1
            print(f"\n  [FALHA] {nome}: {(saida.stderr or saida.stdout).strip()[:200]}")

    print("=" * 70)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
