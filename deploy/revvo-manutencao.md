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
