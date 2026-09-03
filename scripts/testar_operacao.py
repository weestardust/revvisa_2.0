"""
scripts/testar_operacao.py
==========================

M12 (retencao agendada) e M8 parcial (copia de backup fora da maquina) —
custo zero, sem tocar o Agendador de Tarefas de verdade e sem tocar o banco
real.

    python -m scripts.testar_operacao

O que este teste trava, e por que cada trava importa:

1. **A limpeza agendada nasce em MODO RELATORIO.** O M12 exige uma semana de
   relatorios antes de o modo que APAGA material de cliente ser ligado — e a
   troca e decisao do responsavel. O defeito que esta secao impede e o mais
   barato de cometer: alguem "simplifica" o agendamento passando `--aplicar`
   direto, e a primeira noticia e material apagado as 3 da manha.

2. **A copia externa e VERIFICADA no destino.** Um HD externo com setor ruim
   ou uma rede que corta a transferencia produzem arquivo com tamanho
   plausivel e conteudo quebrado — o backup que so falha no dia em que e
   usado. E a falha da copia externa e ALTA (exit 1), porque "copia externa
   que parou de acontecer" e invisivel ate o desastre.

3. **Destino nao configurado avisa, nao finge.** Sem `BACKUP_DIR_EXTERNO` o
   backup continua no MESMO disco do banco — o script diz isso em toda
   execucao, em vez de deixar "backup roda todo dia" soar como "backup esta
   fora da maquina".

Disciplina de ambiente (a armadilha do `testar_parecer`): toda variavel e
todo atributo de modulo mexidos aqui sao salvos e restaurados no `finally`.
"""

import contextlib
import io
import os
import shutil
import sqlite3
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
            print(f"          {detalhe}")
    return condicao


def teste_agendamento() -> None:
    print("\n1. O agendamento constroi as tarefas certas (M12)")
    from scripts import agendar

    lista = agendar.comandos()
    checar(len(lista) == 3,
           "tres tarefas: backup, limpeza e reconciliacao (M6)")

    por_nome = {cmd[cmd.index("/TN") + 1]: cmd for cmd in lista}
    backup = next((c for n, c in por_nome.items() if "backup" in n.lower()), None)
    limpeza = next((c for n, c in por_nome.items() if "limpeza" in n.lower()), None)
    checar(backup is not None and limpeza is not None,
           "uma tarefa de backup e uma de limpeza, com nome que diz o que sao")

    # `/F` vale para as tres; DAILY nao — a reconciliacao do M6 e periodica,
    # e exigir DAILY dela seria exigir o defeito (chegar depois do watchdog).
    for cmd in lista:
        checar("/F" in cmd,
               f"{cmd[cmd.index('/TN') + 1]}: idempotente (/F — rodar o "
               "agendador duas vezes nao duplica tarefa)")
    for cmd in (backup, limpeza):
        checar("DAILY" in cmd,
               f"{cmd[cmd.index('/TN') + 1]}: diaria")

    # A TRAVA DO M12: a limpeza agendada NAO apaga por padrao.
    alvo_limpeza = limpeza[limpeza.index("/TR") + 1]
    checar("--aplicar" not in alvo_limpeza,
           "a limpeza agendada nasce em MODO RELATORIO (sem --aplicar) — a "
           "semana de relatorios do criterio do M12",
           f"/TR={alvo_limpeza!r}")

    # E o modo destrutivo existe, mas so EXPLICITAMENTE.
    lista_aplicar = agendar.comandos(limpeza_aplicar=True)
    limpeza_aplicar = next(
        c for c in lista_aplicar
        if "limpeza" in c[c.index("/TN") + 1].lower()
    )
    checar("--aplicar" in limpeza_aplicar[limpeza_aplicar.index("/TR") + 1],
           "a troca para o modo que APAGA e explicita (--limpeza-aplicar)")
    alvo_backup = next(
        c for c in lista_aplicar if "backup" in c[c.index("/TN") + 1].lower()
    )
    checar("--aplicar" not in alvo_backup[alvo_backup.index("/TR") + 1],
           "e ela nao vaza para a tarefa de backup")

    # O backup roda ANTES da limpeza: se a limpeza apagar errado um dia, a
    # copia daquele dia ja existe.
    hora = {c[c.index("/TN") + 1]: c[c.index("/ST") + 1]
            for c in lista if "/ST" in c}
    horas = sorted(hora.items(), key=lambda kv: kv[1])
    checar("backup" in horas[0][0].lower(),
           "o backup roda ANTES da limpeza", f"{hora!r}")


def teste_energia_da_tarefa() -> None:
    """
    A tarefa criada tem de RODAR, e criar nao basta para isso.

    Nasceu de defeito real medido em 2026-09-03: o backup havia rodado quatro
    vezes em dezoito dias — 16/08, 21/08, 27/08 e 02/09 — porque `schtasks
    /Create` deixa `DisallowStartIfOnBatteries` ligado por padrao e esta e
    uma maquina de bateria. O Agendador relatava a tarefa como "Pronto" com
    ultimo resultado `0x800710E0`, uma frase generica sobre o operador ter
    recusado a solicitacao. **A verificacao antiga olhava a EXISTENCIA da
    tarefa, e existencia nao e execucao.**
    """
    print("\n2. A tarefa criada roda mesmo na bateria (2026-09-03)")
    from scripts import agendar

    cmd = agendar.ajuste_de_energia("Revvo - backup diario")
    junto = " ".join(cmd)

    checar("powershell" in cmd[0].lower(),
           "o ajuste sai por PowerShell (o `schtasks` nao tem flag de energia)")
    checar("Revvo - backup diario" in junto,
           "o comando nomeia a tarefa que vai ajustar")

    # As tres propriedades, com o VALOR exigido. Conferir so o nome deixaria
    # passar o ajuste que liga de novo o que devia desligar.
    for prop, valor in (("DisallowStartIfOnBatteries", "$false"),
                        ("StopIfGoingOnBatteries", "$false"),
                        ("StartWhenAvailable", "$true")):
        checar(f"{prop} = {valor}" in junto,
               f"{prop} recebe {valor}")

    checar("Set-ScheduledTask" in junto,
           "o ajuste e GRAVADO (sem isto muda o objeto em memoria e nada mais)")

    # O elo. Sem esta verificacao a funcao existiria correta e nunca seria
    # chamada — que e a forma exata do `progresso.tocar()` do FEAT-13 e do
    # `GET /revisoes` que a tela nunca chamava. Aqui doi mais: a tarefa fica
    # criada, o script imprime [OK], e a execucao continua recusada.
    fonte = open(agendar.__file__, encoding="utf-8").read()
    corpo_main = fonte[fonte.index("def main("):]
    checar("ajuste_de_energia(" in corpo_main,
           "o `main` CHAMA o ajuste depois de criar a tarefa")


def teste_execucao_lida_nao_suposta() -> None:
    """
    A §11 pergunta se a tarefa ROD OU, e le a resposta em campo nao traduzido.

    Fecha a lacuna que deixou o defeito de 2026-09-03 passar: a verificacao
    olhava a existencia da tarefa e parava ali.
    """
    print("\n3. A execucao da tarefa e LIDA, nao suposta (2026-09-03)")
    from scripts import agendar

    cmd = agendar.execucao_recente("Revvo - backup diario")
    junto = " ".join(cmd)

    # A escolha da ferramenta E o conteudo desta verificacao. O `/FO LIST /V`
    # do schtasks traz os mesmos dados com o rotulo TRADUZIDO ("Ultimo
    # resultado"), e casar rotulo traduzido e a armadilha que o B2 ja custou.
    checar("Get-ScheduledTaskInfo" in junto,
           "le por `Get-ScheduledTaskInfo` (nome de propriedade fixo em ingles)")
    checar("/FO" not in junto.upper() and "schtasks" not in junto.lower(),
           "NAO cai no `schtasks /FO LIST`, cujo rotulo e traduzido (licao do B2)")
    checar("LastTaskResult" in junto and "LastRunTime" in junto,
           "pede o resultado E o instante da ultima execucao")

    # As duas representacoes do MESMO codigo. O `schtasks` devolve int32 com
    # sinal e o `Get-ScheduledTaskInfo` uint32; sem normalizar, metade das
    # leituras nao acha a entrada no catalogo — e a que se perderia e
    # justamente a da recusa por energia.
    com_sinal, sem_sinal = -2147020576, 0x800710E0
    checar(agendar.normalizar_codigo(com_sinal)
           == agendar.normalizar_codigo(sem_sinal) == sem_sinal,
           "as duas representacoes de 0x800710E0 normalizam para a mesma")

    catalogado = agendar.CODIGOS_TAREFA.get(
        agendar.normalizar_codigo(com_sinal))
    checar(catalogado is not None and catalogado[0] is False,
           "a recusa por energia esta catalogada COMO DEFEITO, nao como estado ok")

    for codigo, rotulo in ((0x0, "sucesso"), (0x41301, "em execucao"),
                           (0x41303, "nunca executada")):
        entrada = agendar.CODIGOS_TAREFA.get(codigo)
        checar(entrada is not None and entrada[0] is True,
               f"{rotulo} (0x{codigo:X}) NAO e tratado como defeito")

    # A SENTINELA. O Agendador nao devolve campo vazio para tarefa que nunca
    # rodou — devolve `1999-11-30T00:00:00`. Sem trata-la, a tarefa criada no
    # minuto anterior e relatada como "sem rodar ha 9.774 dias, a maquina pode
    # ter ficado desligada". Achado ao criar a tarefa do M6, e nao por leitura:
    # nenhuma das tarefas existentes tinha historico vazio para revelar isto.
    checar(agendar.horas_desde(agendar.SENTINELA_NUNCA_EXECUTADA) is None,
           "a data sentinela do Windows NAO vira atraso de milhares de dias")
    checar(agendar.CODIGO_NUNCA_EXECUTADA == 0x41303,
           "o codigo de `nunca executada` e o do Agendador (0x41303)")
    recente = agendar.horas_desde("2026-09-03T00:00:00")
    checar(recente is not None and recente >= 0,
           "e uma data de verdade continua produzindo idade em horas")

    energia = " ".join(agendar.estado_de_energia("Revvo - backup diario"))
    for prop in ("DisallowStartIfOnBatteries", "StopIfGoingOnBatteries",
                 "StartWhenAvailable"):
        checar(prop in energia, f"a leitura de energia inclui {prop}")

    # O elo, de novo — e aqui ele vale duas vezes: sem a chamada, a §11 volta
    # a conferir so a existencia, que e exatamente o defeito que isto fecha.
    fonte_v = open(os.path.join(RAIZ, "scripts", "verificar.py"),
                   encoding="utf-8").read()
    secao = fonte_v[fonte_v.index("def verificar_tarefas_agendadas"):]
    checar("_relatar_execucao(" in secao,
           "a §11 do `verificar.py` CHAMA a leitura da execucao")

    # A primeira versao desta verificacao era `"ler_energia" in secao`, e uma
    # mutacao a passou VERDE: o nome sobrevive na linha do IMPORT mesmo quando
    # o argumento deixa de ser passado. E a quarta vez que grep de fonte falha
    # neste projeto pelo mesmo motivo. Agora o alvo sao os ARGUMENTOS da
    # chamada, recortados por parenteses balanceados.
    inicio = secao.index("_relatar_execucao(") + len("_relatar_execucao(")
    profundidade, fim = 1, inicio
    while profundidade and fim < len(secao):
        if secao[fim] == "(":
            profundidade += 1
        elif secao[fim] == ")":
            profundidade -= 1
        fim += 1
    argumentos = secao[inicio:fim - 1]
    checar("ler_energia" in argumentos,
           "e passa o leitor de energia NOS ARGUMENTOS, para nao acusar "
           "defeito ja corrigido",
           f"argumentos={argumentos.split()!r}")


def teste_reconciliacao_agendada() -> None:
    """
    M6 (2026-09-01): o reconciliador do M15 passa a ter gatilho proprio.

    Ate esta data `scripts/reconciliar.py` so era acionado pela rota
    `/status` — ou seja, por alguem com a tela aberta. Quem fecha a aba e
    justamente o caso que precisa dele: a revisao `Pendente` orfa fica parada
    ate o watchdog de 45 min mandar enviar o arquivo de novo, e o reenvio
    custa uma revisao paga inteira.

    O que esta secao trava e a CONSTRUCAO da tarefa, como a secao 1 faz com a
    limpeza — nada e criado no Agendador de verdade.
    """
    print("\n1b. A reconciliacao entrou no Agendador (M6)")
    from scripts import agendar

    lista = agendar.comandos()
    rec = next((c for c in lista
                if "reconcil" in c[c.index("/TN") + 1].lower()), None)
    checar(rec is not None,
           "existe uma tarefa de reconciliacao, com nome que diz o que e",
           f"nomes={[c[c.index('/TN') + 1] for c in lista]!r}")
    if rec is None:
        return

    # NAO e diaria: recuperar de madrugada uma revisao enviada as 10h nao
    # recupera nada — o usuario ja recebeu a falha e ja reenviou. Esta
    # asercao e o que separa "agendado" de "agendado a tempo".
    checar("MINUTE" in rec and "DAILY" not in rec,
           "ela e PERIODICA e nao diaria — diaria chegaria depois do watchdog "
           "de 45 min, que e quando a revisao ja morreu",
           f"agenda={rec!r}")
    if "/MO" in rec:
        minutos = int(rec[rec.index("/MO") + 1])
        checar(0 < minutos < 45,
               f"o intervalo ({minutos} min) cabe dentro do watchdog de 45 "
               "min — senao a tarefa chegaria sempre atrasada",
               "o watchdog esta em REVISAO_MINUTOS_ABANDONO")

    # A trava do M12 estendida: nasce sem --aplicar.
    alvo = rec[rec.index("/TR") + 1]
    checar("--aplicar" not in alvo,
           "ela nasce em MODO RELATORIO (sem --aplicar), como a limpeza",
           f"/TR={alvo!r}")

    # E os dois interruptores sao INDEPENDENTES: ligar um nao pode ligar o
    # outro. Sao decisoes diferentes — apagar material de cliente nao tem
    # nada a ver com re-enfileirar tarefa.
    so_limpeza = agendar.comandos(limpeza_aplicar=True)
    rec_sl = next(c for c in so_limpeza
                  if "reconcil" in c[c.index("/TN") + 1].lower())
    checar("--aplicar" not in rec_sl[rec_sl.index("/TR") + 1],
           "--limpeza-aplicar NAO liga a reconciliacao de carona",
           f"/TR={rec_sl[rec_sl.index('/TR') + 1]!r}")

    so_rec = agendar.comandos(reconciliar_aplicar=True)
    lim_sr = next(c for c in so_rec
                  if "limpeza" in c[c.index("/TN") + 1].lower())
    checar("--aplicar" not in lim_sr[lim_sr.index("/TR") + 1],
           "e --reconciliar-aplicar NAO liga a limpeza destrutiva de carona — "
           "o sentido que APAGA material de cliente",
           f"/TR={lim_sr[lim_sr.index('/TR') + 1]!r}")
    rec_sr = next(c for c in so_rec
                  if "reconcil" in c[c.index("/TN") + 1].lower())
    checar("--aplicar" in rec_sr[rec_sr.index("/TR") + 1],
           "e a troca explicita (--reconciliar-aplicar) funciona")

    # O .bat existe e nao fixa --aplicar. Sem esta asercao, a tarefa poderia
    # nascer "em relatorio" apontando para um .bat que apaga por dentro — o
    # mesmo angulo que a mutacao do M12 cobre para a limpeza.
    bat = os.path.join(RAIZ, "reconciliar-periodico.bat")
    checar(os.path.exists(bat), "o `reconciliar-periodico.bat` existe", bat)
    if os.path.exists(bat):
        with open(bat, encoding="utf-8", errors="replace") as f:
            conteudo = f.read()
        linhas_uteis = [l for l in conteudo.splitlines()
                        if l.strip() and not l.strip().lower().startswith("rem")]
        checar(not any("--aplicar" in l for l in linhas_uteis),
               "e ele NUNCA fixa --aplicar por dentro — o modo vem do "
               "Agendador, nao do .bat",
               f"{[l for l in linhas_uteis if '--aplicar' in l]!r}")
        checar(any("%*" in l for l in linhas_uteis),
               "e repassa os argumentos (%*), senao o --aplicar da tarefa "
               "seria descartado em silencio e o modo ligado nao ligaria nada")


def teste_alvos_bat() -> None:
    print("\n2. Os alvos .bat existem e registram no log")
    for nome, modulo in (("backup-diario.bat", "scripts.backup"),
                         ("limpeza-diaria.bat", "scripts.limpeza")):
        caminho = os.path.join(RAIZ, nome)
        if not checar(os.path.isfile(caminho), f"{nome} existe na raiz"):
            continue
        with open(caminho, encoding="utf-8") as f:
            corpo = f.read()
        checar(f"-m {modulo}" in corpo, f"{nome} chama {modulo}")
        checar(">>" in corpo and "%time%" in corpo,
               f"{nome} ANEXA ao log com carimbo — 'registra o que apagou' e "
               "metade do criterio do M12, e uma tarefa das 3h so fala por log")
        checar("%*" in corpo,
               f"{nome} repassa argumentos — e o agendador quem decide o modo")
    with open(os.path.join(RAIZ, "limpeza-diaria.bat"), encoding="utf-8") as f:
        corpo = f.read()
    # O .bat pode CITAR --aplicar em comentario (rem) — o que nao pode e
    # passa-lo no comando. Olha-se so a linha que executa o python.
    linha_exec = next(l for l in corpo.splitlines()
                      if "-m scripts.limpeza" in l)
    checar("--aplicar" not in linha_exec,
           "o .bat da limpeza nao fixa --aplicar — o modo vem da tarefa",
           linha_exec)


def teste_modo_lido_nao_afirmado() -> None:
    """
    O modo da limpeza e LIDO da tarefa, e o diagnostico repete o que leu.

    Defeito de origem (2026-08-27): a secao 11 do `verificar.py` imprimia a
    frase FIXA "limpeza em modo RELATORIO" enquanto a tarefa real desta
    maquina passava `--aplicar` — e o log daquela manha registrava 19
    revisoes apagadas de verdade, com os apontamentos do banco caindo de
    2.230 para 1.882. Em producao, com retencao de 24 h, a diferenca entre as
    duas leituras e "nada e apagado" contra "material de cliente e apagado
    todos os dias".

    A trava NAO e grep de fonte: procurar a string "RELATORIO" no arquivo
    ficaria verde com a frase de volta em qualquer outro lugar, e este
    projeto tem tres mutacoes que passaram verdes exatamente assim. O que
    esta secao exige e COMPORTAMENTO — dois modos diferentes tem de produzir
    SAIDAS diferentes. Texto chumbado imprime o mesmo nos dois e cai aqui.
    E a mesma tecnica da secao 4c do `testar_falhas`, pelo mesmo motivo.
    """
    print("\n4. O modo da limpeza e lido da tarefa, nao afirmado (2026-08-27)")
    from scripts import agendar, verificar

    original_acao = agendar._acao_da_tarefa
    original_estado = agendar.estado_atual
    original_modo = agendar.modo_da_limpeza
    try:
        # 1) A leitura em si: a acao REAL da tarefa decide o modo.
        agendar._acao_da_tarefa = lambda nome: '"C:\\x\\limpeza.bat" --aplicar'
        checar(agendar.modo_da_limpeza()[0] == agendar.MODO_APAGA,
               "acao com --aplicar e lida como modo APAGA")

        agendar._acao_da_tarefa = lambda nome: '"C:\\x\\limpeza.bat"'
        checar(agendar.modo_da_limpeza()[0] == agendar.MODO_RELATORIO,
               "acao sem --aplicar e lida como modo RELATORIO")

        # 2) O terceiro estado, e o motivo de ele existir: nao poder ler NAO
        #    e o mesmo que estar em relatorio. Dobrar um no outro
        #    reconstruiria o defeito original, so com outra frase.
        agendar._acao_da_tarefa = lambda nome: None
        modo, _ = agendar.modo_da_limpeza()
        checar(modo not in (agendar.MODO_APAGA, agendar.MODO_RELATORIO),
               "tarefa ilegivel NAO e reportada como relatorio nem como "
               "apaga — sao TRES estados",
               f"modo={modo!r}")

        # 3) O diagnostico REPETE o que leu. Duas saidas capturadas, e a
        #    exigencia e que sejam diferentes entre si.
        agendar.estado_atual = lambda: {
            n: "criada" for n in (agendar._BACKUP[0], agendar._LIMPEZA[0])
        }
        saidas = {}
        for modo_forcado in (agendar.MODO_APAGA, agendar.MODO_RELATORIO):
            agendar.modo_da_limpeza = (
                lambda m=modo_forcado: (m, "acao de mentira")
            )
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                verificar.verificar_tarefas_agendadas()
            saidas[modo_forcado] = buffer.getvalue()

        checar(saidas[agendar.MODO_APAGA] != saidas[agendar.MODO_RELATORIO],
               "a secao 11 imprime textos DIFERENTES para APAGA e para "
               "RELATORIO — texto fixo cai aqui, que era o defeito original")
        checar("APAGA" in saidas[agendar.MODO_APAGA],
               "no modo APAGA o diagnostico diz que a limpeza APAGA")
        # O modo relatorio pode CITAR o comando `--limpeza-aplicar` (e a
        # instrucao de como ligar); o que ele nao pode e ALEGAR que apaga.
        checar("APAGA" not in saidas[agendar.MODO_RELATORIO].replace(
                   "--limpeza-aplicar", ""),
               "e no modo RELATORIO ele nao alega que apaga",
               saidas[agendar.MODO_RELATORIO])

        # 4) O terceiro estado tambem chega ao diagnostico, sem virar palpite.
        agendar.modo_da_limpeza = lambda: ("sem como consultar", "schtasks mudo")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            verificar.verificar_tarefas_agendadas()
        texto = buffer.getvalue()
        checar("LER" in texto or "ler o modo" in texto,
               "quando nao consegue ler, o diagnostico DIZ que nao leu em "
               "vez de afirmar um modo",
               texto)
    finally:
        agendar._acao_da_tarefa = original_acao
        agendar.estado_atual = original_estado
        agendar.modo_da_limpeza = original_modo


def _banco_valido(caminho: str) -> None:
    con = sqlite3.connect(caminho)
    try:
        con.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, x TEXT)")
        con.execute("INSERT INTO demo (x) VALUES ('ola')")
        con.commit()
    finally:
        con.close()


def teste_copia_externa() -> None:
    print("\n3. A copia externa e verificada no destino (M8 parcial)")
    from scripts import backup

    guardado_pasta = backup.PASTA_BACKUP
    guardado_db = os.environ.get("DATABASE_URL")
    guardado_ext = os.environ.get("BACKUP_DIR_EXTERNO")
    tmp = tempfile.mkdtemp(prefix="teste-operacao-")
    try:
        origem = os.path.join(tmp, "banco.db")
        _banco_valido(origem)
        local = os.path.join(tmp, "local")
        externo = os.path.join(tmp, "externo")
        os.makedirs(local)
        backup.PASTA_BACKUP = local
        os.environ["DATABASE_URL"] = "sqlite:///" + origem.replace("\\", "/")

        # --- Caminho feliz: local + externa, as duas verificadas ----------
        os.environ["BACKUP_DIR_EXTERNO"] = externo
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = backup.main([])
        checar(codigo == 0, "backup com destino externo configurado sai 0",
               saida.getvalue()[-300:])
        checar(len(backup.copias_existentes(local)) == 1
               and len(backup.copias_existentes(externo)) == 1,
               "a copia existe NOS DOIS lugares")
        copia_ext = backup.copias_existentes(externo)[0][0]
        ok, _ = backup.integridade_ok(copia_ext)
        checar(ok, "e a copia externa abre e passa no integrity_check")

        # --- Sem destino: avisa alto, nao finge ---------------------------
        del os.environ["BACKUP_DIR_EXTERNO"]
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = backup.main([])
        checar(codigo == 0
               and "BACKUP_DIR_EXTERNO nao configurado" in saida.getvalue()
               and "MESMO disco" in saida.getvalue(),
               "sem destino externo o backup local segue, e o aviso diz que "
               "a copia esta no MESMO disco do banco", saida.getvalue()[-300:])

        # --- Transporte que corrompe: reprovada e removida ----------------
        os.environ["BACKUP_DIR_EXTERNO"] = externo
        lixo = os.path.join(tmp, backup.PREFIXO + "lixo")
        with open(lixo, "w", encoding="utf-8") as f:
            f.write("isto nao e um banco")
        resultado, detalhe = backup.copiar_para_externo(lixo)
        checar(resultado is False and "REPROVADA" in detalhe,
               "arquivo que chega quebrado ao destino e REPROVADO — a "
               "verificacao roda NA COPIA EXTERNA, nao na origem", detalhe)
        checar(not os.path.exists(os.path.join(externo, os.path.basename(lixo))),
               "e a copia quebrada nao fica com nome de backup no destino")

        # --- Destino inalcancavel: falha ALTA, copia local fica -----------
        bloqueio = os.path.join(tmp, "arquivo-no-lugar-da-pasta")
        with open(bloqueio, "w", encoding="utf-8") as f:
            f.write("x")
        os.environ["BACKUP_DIR_EXTERNO"] = os.path.join(bloqueio, "sub")
        antes = len(backup.copias_existentes(local))
        # O carimbo do nome tem precisao de SEGUNDO (o script e desenhado
        # para rodar uma vez por dia); duas execucoes no mesmo segundo
        # sobrescrevem o mesmo nome e a contagem nao sobe — defeito do
        # arnes, nao do produto.
        import time as mod_time
        mod_time.sleep(1.1)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = backup.main([])
        checar(codigo == 1 and "FALHA NA COPIA EXTERNA" in saida.getvalue(),
               "destino inalcancavel sai 1 — no Agendador, e o historico da "
               "tarefa que acusa a copia externa parada", saida.getvalue()[-300:])
        checar(len(backup.copias_existentes(local)) == antes + 1,
               "e a copia LOCAL daquela execucao foi mantida (uma copia e "
               "melhor que nenhuma)")

        # --- Retencao externa nunca esvazia a pasta ------------------------
        os.environ["BACKUP_DIR_EXTERNO"] = externo
        apagadas = backup.aplicar_retencao(0, externo)
        checar(len(backup.copias_existentes(externo)) >= 1,
               "a retencao externa preserva sempre a copia mais recente",
               f"apagadas={apagadas!r}")
    finally:
        backup.PASTA_BACKUP = guardado_pasta
        for nome, valor in (("DATABASE_URL", guardado_db),
                            ("BACKUP_DIR_EXTERNO", guardado_ext)):
            if valor is None:
                os.environ.pop(nome, None)
            else:
                os.environ[nome] = valor


def _rodar_script(args: list[str], banco: str, extra: dict) -> subprocess.CompletedProcess:
    """Roda um script do projeto contra um banco DESCARTAVEL, em subprocesso.

    Subprocesso e nao import: a guarda de ambiente do `inicializar.py` decide
    no boot, e importar o modulo neste processo carregaria o `app` com o
    `.env` desta maquina — a armadilha do `testar_parecer`.
    """
    env = dict(os.environ)
    env["DATABASE_URL"] = "sqlite:///" + banco.replace("\\", "/")
    env.update(extra)
    return subprocess.run(
        [sys.executable, "-m"] + args, cwd=RAIZ, env=env,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def teste_primeiro_admin() -> None:
    """
    Um ambiente novo tem como criar o primeiro acesso — e nao pela porta errada.

    Defeito de origem (2026-08-27, levantamento de prontidao): a UNICA forma
    de criar usuario era o `scripts/inicializar.py`, que e o semeador de
    DESENVOLVIMENTO — senha fixa `Admin@123` publicada neste repositorio,
    mais cliente, projeto e regras ficticios. Isso falhava nos dois sentidos
    num servidor: sem rodar nada, NINGUEM faz login no dia do lancamento;
    rodando aquilo, uma maquina exposta na internet nasce com credencial
    conhecida e "Cliente Demonstracao" ao lado dos clientes reais.

    Nao era teorico: o achado N.5 (2026-08-04) encontrou as senhas de
    semeadura AINDA VALIDAS dez dias depois, numa conta AdminGlobal ativa e
    anotadas num arquivo sincronizado na nuvem.

    Tudo aqui roda contra um banco descartavel — o `scorm_review.db` desta
    maquina nao e tocado.
    """
    print("\n5. O primeiro admin de um ambiente novo (2026-08-27)")
    pasta = tempfile.mkdtemp(prefix="teste_primeiro_admin_")
    banco = os.path.join(pasta, "descartavel.db")
    senha = "uma-senha-longa-o-bastante"
    try:
        # 5a. O semeador de dev RECUSA fora de dev, e aponta a alternativa.
        r = _rodar_script(["scripts.inicializar"], banco, {"APP_ENV": "producao"})
        saida = r.stdout + r.stderr
        checar(r.returncode != 0,
               "inicializar.py RECUSA rodar com APP_ENV=producao — a senha "
               "fixa dele esta publicada no repositorio",
               f"exit={r.returncode}")
        checar("criar_admin" in saida,
               "e a recusa APONTA a alternativa, em vez de so barrar — "
               "sem caminho, quem provisiona roda o semeador assim mesmo")
        checar(not os.path.exists(banco),
               "a recusa acontece ANTES de criar banco ou semear qualquer "
               "coisa")

        # 5b. A assimetria do MOD-1/M19: valor errado nao cai em dev.
        r = _rodar_script(["scripts.inicializar"], banco, {"APP_ENV": "prod"})
        checar(r.returncode != 0,
               "APP_ENV=prod (valor errado) tambem recusa — cair em dev por "
               "silencio desligaria a guarda onde ela mais importa")

        # 5c. O caminho certo cria o admin, e a senha NAO aparece na saida.
        r = _rodar_script(
            ["scripts.criar_admin", "--email", "Igor@Revvo.com.BR",
             "--senha-env", "SENHA_DO_TESTE"],
            banco, {"APP_ENV": "producao", "SENHA_DO_TESTE": senha},
        )
        saida = r.stdout + r.stderr
        checar(r.returncode == 0, "criar_admin cria o administrador", saida[-300:])
        checar(senha not in saida,
               "e a senha NAO aparece na saida — saida de deploy vira anexo "
               "de chamado")

        # 5d. A regra de senha e a MESMA da tela: uma so, senao o elo fraco
        #     decide qual vale.
        r = _rodar_script(
            ["scripts.criar_admin", "--email", "curto@revvo.com.br",
             "--senha-env", "SENHA_DO_TESTE"],
            banco, {"APP_ENV": "producao", "SENHA_DO_TESTE": "abc"},
        )
        checar(r.returncode != 0,
               "senha curta e recusada, pela mesma regra do Cadastro "
               "(SENHA_MINIMA vem do modulo do Admin)")

        # 5e. Rodar de novo NAO troca a senha de quem ja entra.
        r = _rodar_script(
            ["scripts.criar_admin", "--email", "igor@revvo.com.br",
             "--senha-env", "SENHA_DO_TESTE"],
            banco, {"APP_ENV": "producao", "SENHA_DO_TESTE": "outra-senha-diferente"},
        )
        checar(r.returncode == 0 and "ja existe" in r.stdout,
               "rodar de novo e idempotente e nao troca senha em silencio",
               r.stdout[-200:])

        # 5f. O que ficou no banco: so o admin, com a senha certa, e a trilha.
        from sqlalchemy import create_engine, select
        from sqlalchemy.orm import Session

        from app.core.security import verificar_senha
        from app.db.models import LogAuditoria, Usuario

        url = "sqlite:///" + banco.replace("\\", "/")
        with Session(create_engine(url)) as db:
            usuarios = db.execute(select(Usuario)).scalars().all()
            checar(len(usuarios) == 1,
                   "so o administrador foi criado — nenhum cliente, projeto "
                   "ou regra ficticia entrou no catalogo",
                   f"usuarios={[u.email for u in usuarios]}")
            u = usuarios[0]
            checar(u.email == "igor@revvo.com.br",
                   "o e-mail e normalizado para minusculas, como na tela")
            checar(verificar_senha(senha, u.senha_hash),
                   "a senha ESCOLHIDA e a que vale")
            checar(not verificar_senha("outra-senha-diferente", u.senha_hash),
                   "e a segunda execucao nao trocou a senha por baixo")
            checar(not verificar_senha("Admin@123", u.senha_hash),
                   "a senha fixa do semeador de dev NAO abre esta conta")

            logs = db.execute(select(LogAuditoria)).scalars().all()
            checar(len(logs) == 1 and logs[0].recurso == f"usuario:{u.id}",
                   "a criacao do primeiro acesso entra na trilha de auditoria",
                   f"logs={[(l.acao.value, l.recurso) for l in logs]}")
            checar(senha not in (logs[0].detalhe or ""),
                   "e a trilha registra o ATO, nunca o valor da credencial")
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def main() -> int:
    print("=" * 70)
    print("OPERACAO AGENDADA: RETENCAO E BACKUP FORA DA MAQUINA (M12 + M8)")
    print("=" * 70)

    teste_agendamento()
    teste_energia_da_tarefa()
    teste_execucao_lida_nao_suposta()
    teste_reconciliacao_agendada()
    teste_alvos_bat()
    teste_copia_externa()
    teste_modo_lido_nao_afirmado()
    teste_primeiro_admin()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
