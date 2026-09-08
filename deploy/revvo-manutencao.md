# Agendamentos da VM — backup, limpeza e reconciliador

Escrito em 2026-09-06. Até essa data **nada estava agendado** na VM — nem timer
nem cron —, só o `dpkg-db-backup.timer` do próprio Debian. As consequências,
medidas: não havia backup do banco em camada nenhuma, e a retenção de 24 h
declarada em `RETENCAO_RELATORIO_HORAS` estava **escrita e não executada**,
porque quem a cumpre é o `scripts/limpeza.py`.

Os três arquivos `.service`/`.timer` desta pasta e o `backup-postgres.sh` são a
correção. Ficam versionados, e não escritos direto na VM, para o dia em que a
máquina for reconstruída — foi a ausência disso que fez o servidor nascer sem
agendamento nenhum.

## A ordem importa

O backup roda às **03:00** e a limpeza às **03:30**. Se a limpeza errar num dia,
a cópia daquele dia já existe — é a mesma decisão do M12 (2026-08-16) no
Agendador do Windows, e vale igual aqui.

## A limpeza nasce em modo relatório

O `revvo-limpeza.service` **não** passa `--aplicar`. Ela registra o que
apagaria, e ligar o modo destrutivo é decisão explícita de quem opera, depois de
ler alguns dias de relatório. É a regra do M12, e ela existe porque em 2026-08-27
a §11 do `verificar.py` afirmava "modo RELATORIO" enquanto a tarefa real apagava
19 revisões por noite.

Para ligar o modo que apaga, edite a unidade e acrescente `--aplicar` — não há
atalho de propósito, porque o atalho é o que faz alguém ligar sem decidir.

## O que a limpeza apaga (e o que ela NUNCA apaga)

| Seção | Alvo | Janela | Registro no banco |
|---|---|---|---|
| 1 | `.zip` de revisão **falhada** | `RETENCAO_FALHA_HORAS` (24 h) | fica |
| 2 | material + capturas de revisão **expirada** | `data_expiracao` da revisão | a revisão sai |
| 3 | pastas de trabalho órfãs (`extract_`, `aplicar_`, `capturas_`) | 60 min de idade | — |
| 4 | **arquivo** do guia de estilo expirado | a mesma do relatório, do `data_envio` | **fica** |
| 5 | log de auditoria | `RETENCAO_DIAS` (180 d) | sai |

A seção 4 nasceu em 2026-09-08 e é a única em que o arquivo sai e a linha
fica. O motivo está na docstring de `limpar_guias_expirados`: `leitura_json` e
`total_candidatas` são a procedência das regras que alguém aprovou, e apagar a
linha orfanaria essa história sem liberar um byte — o peso está no PDF.

Dois comportamentos dela que valem saber antes de ligar o `--aplicar`:

- **guia com candidata aguardando decisão é ADIADO**, mesmo expirado (quem
  aprova pode precisar abrir o PDF). O relatório diz quantos, e o ciclo
  seguinte os pega depois de a decisão existir;
- **guia sem arquivo em disco não conta e não falha.** Em 2026-09-08 esse é o
  caso comum, não a borda: `GUIAS_DIR` cai no temporário do sistema (segunda
  metade do OPS-7), então o próprio sistema operacional já levou os arquivos.
  Consequência: o relatório **não distingue** "expirou e foi limpo" de
  "expirou e o arquivo nunca esteve lá". Distinguir exigiria coluna nova.

Ela também **não grava trilha de auditoria** da exclusão — um valor novo em
`AcaoAuditoria` recria a tabela `logs_auditoria` numa migração, e isto nasceu
na véspera de um lançamento. O `limpeza-estado.json` registra as contagens de
cada execução, que é o que a operação precisa hoje.

## O backup se autotesta (desde 2026-09-08)

O `revvo-backup.service` falhou **todas as noites entre 08/09 e o conserto**,
com `ERRO: dump sem alembic_version` — e o dump estava correto. Era
`set -o pipefail` + `grep -q`: o grep achava a linha, fechava o pipe, o
`gunzip` morria com SIGPIPE e o script lia isso como ausência, **apagando o
dump**. Funcionou em 06 e 07/09 porque o dump era pequeno o bastante para o
gunzip terminar antes; passou a falhar quando o banco cresceu, na primeira
triagem real. "Passou ontem" não era prova.

Depois de qualquer mexida no script, rode:

```
/usr/local/bin/revvo-backup --autoteste
```

Ele fabrica dumps em pasta temporária — sem PostgreSQL, sem `sudo`, sem
escrever em `/var/backups` — e confere os dois lados: dump bom passa (pequeno
**e grande**), e dump com poucas tabelas, gzip truncado ou arquivo que não é
gzip são recusados. **O caso que pega essa família é o "dump bom e GRANDE"**:
com o pequeno, a verificação antiga passava.

E o que o `list-timers` não responde: ele mostra que o timer **disparou**, não
que o serviço **deu certo**. A pergunta certa é
`journalctl -u revvo-backup -n 15` mais `ls -la /var/backups/revvo/`.

## Antes de ligar o `--aplicar`: dry-run, backup e critério de volta

A ordem abaixo não é zelo excessivo: a limpeza é o único agendamento que
**apaga material de cliente**, e o rollback dela não existe — arquivo removido
não volta do dump, porque o dump é do banco.

```
# 1. Dois ou três dias de relatório, lidos. O arquivo de estado responde
#    "rodou?" e "apagaria o quê?" sem interpretar prosa.
#    O caminho sai do SCORM_TEMP_DIR daquela máquina — na VM, medido no
#    log em 2026-09-08, é /var/lib/revvo/uploads. Na dúvida, o próprio
#    log imprime a linha "Estado da execução gravado em ...".
sudo -u revvo cat /var/lib/revvo/uploads/limpeza-estado.json
journalctl -u revvo-limpeza --since '3 days ago'

# 2. Backup do banco NA MÃO, conferido, antes da primeira execução real:
sudo /usr/local/bin/revvo-backup
ls -la /var/backups/revvo/

# 3. Uma execução real, à mão, com o resultado na tela:
sudo -u revvo /opt/revvo/sistema-revisao/.venv/bin/python \
    -m scripts.limpeza --aplicar

# 4. Só então a unidade ganha `--aplicar`.
```

**Critério de volta:** se o `limpeza-estado.json` trouxer
`falhas_de_remocao > 0` em duas execuções seguidas, ou se
`revisoes_expiradas` vier muito acima do esperado para o volume do dia, tire o
`--aplicar` da unidade antes de investigar. O `exit 1` já marca a falha no
`systemctl`, mas quem decide parar é uma pessoa.

## Instalação (na VM, uma vez)

Primeiro, trazer os arquivos para a VM:

```
sudo -u revvo git -C /opt/revvo/sistema-revisao pull
```

Depois instalar. **O `sudo bash -c` no segundo comando não é enfeite:** a pasta
`/opt/revvo/sistema-revisao` pertence ao usuário `revvo`, e quem entra por SSH
(`igor`) não consegue lê-la. O `*` é expandido pelo **shell de quem digita**,
antes de o `sudo` existir — sem permissão de listar, ele não expande nada e
entrega a string literal, e o `install` responde `cannot stat`. O `sudo` eleva o
programa, não a expansão do glob. (Erro cometido de verdade em 2026-09-06, na
primeira tentativa de instalação.)

```
sudo install -m 755 /opt/revvo/sistema-revisao/deploy/backup-postgres.sh \
     /usr/local/bin/revvo-backup
sudo bash -c 'install -m 644 /opt/revvo/sistema-revisao/deploy/*.service \
     /opt/revvo/sistema-revisao/deploy/*.timer /etc/systemd/system/'
sudo systemctl daemon-reload
sudo systemctl enable --now revvo-backup.timer revvo-limpeza.timer revvo-reconciliador.timer
```

Conferir que os seis chegaram antes de seguir — `enable` de unidade inexistente
falha com *"Unit file ... does not exist"*, que é o sintoma dessa mesma
armadilha:

```
ls -1 /etc/systemd/system/revvo-*
ls -l /usr/local/bin/revvo-backup
```

## Conferir que estão de pé — e que EXECUTARAM

```
systemctl list-timers 'revvo-*'
```

**Tarefa agendada não é tarefa executada.** A lição é de 03/09: aqui as três
tarefas do Windows estavam criadas e uma delas nunca rodava, devolvendo
`0x800710E0` sem mencionar a causa. Então a conferência que vale é a última
execução, não a existência:

```
systemctl status revvo-backup.service --no-pager | head -20
ls -lh /var/backups/revvo/
sudo journalctl -u revvo-backup.service --since '2 days ago' --no-pager
```

Um dump recente **e** com a linha `OK:` no log é a prova. O script recusa dump
que não abre, com menos de 10 tabelas ou sem `alembic_version`, e nesses casos
sai com erro em vez de deixar um arquivo com cara de backup bom.

## O que estes agendamentos NÃO resolvem

O dump fica **no mesmo disco** do banco. Ele cobre migração ruim, exclusão
acidental e corrupção lógica; **não cobre perder o disco ou a VM**. Para isso é
preciso ou o snapshot de disco (depende de quem administra o projeto no GCP) ou
puxar o dump para fora:

```
# do Windows, com o túnel IAP aberto:
scp -i ~/.ssh/gcp_ed25519 -P 2222 igor@localhost:/var/backups/revvo/dump-*.sql.gz D:\backups-revvo\
```
