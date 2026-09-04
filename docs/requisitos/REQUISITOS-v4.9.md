# Requisitos — adendo v4.9 (2026-09-04)

> O acesso ao servidor foi liberado pelo Kinder e **conferido entrando**, não
> lendo a mensagem dele. As duas metades funcionam: SSH por IAP e o sistema no
> ar. O achado que muda a leitura de todo o resto é qual **versão** está
> publicada. **Zero IA paga, zero segredo lido, zero escrita na VM** — a rodada
> foi só leitura, exceto os arquivos de documentação deste registro.

Adendo imutável, como os anteriores. O que envelhecer aqui é corrigido no
`CLAUDE.md`, não neste arquivo.

---

## 1. Funciona — as duas coisas, verificadas de dentro

**SSH.** Entrei na VM pelo túnel IAP como `igor`, membro de `google-sudoers`.
`revvo-api` e `revvo-worker` os dois `active`. Caddy termina TLS em 80/443 e o
uvicorn escuta em `127.0.0.1:8000` com
`--proxy-headers --forwarded-allow-ips=127.0.0.1` — então o IP de origem que o
rate limit do login enxerga é o real, não o do proxy.

**Sistema.** `/health` 200; `/ready` devolve
`{"pronto":true,"banco":"ok","redis":"ok","worker":"ok"}`. Os sete cabeçalhos do
SEG-4 saem, HSTS incluído. `/docs` e `/openapi.json` dão **404** —
`APP_ENV=homolog`, então a validação de boot do M19 está ativa e a tela de
desenvolvimento está fechada, como o M19 decidiu.

**As contas.** A explicação dele confere no banco: `id=1 igor@revvo.com.br`
**inativa**, `id=2 igor.magalhaes@revvo.com.br` **ativa e AdminGlobal**. No log
da API, 11 respostas 401 e **nenhuma 429** — coerente com "foram todas senha
errada, não bloqueio por tentativas". A senha veio em separado e **não foi
testada por mim**: adivinhar senha de produção gastaria o orçamento de rate
limit do responsável na véspera de ele precisar entrar.

## 2. Duas correções nas instruções dele

**O caminho da chave está errado.** `~/.ssh/id_ed25519` **não existe** nesta
máquina; a chave registrada é a `~/.ssh/gcp_ed25519` — conferido comparando o
corpo base64 dela com o que está no metadata para o usuário `igor`: idênticos.
Os dois comandos que ele mandou precisam de
`--ssh-key-file=~/.ssh/gcp_ed25519` / `ssh -i ~/.ssh/gcp_ed25519`.

**A chave está no metadata do PROJETO, não da instância.** Na prática o acesso
funciona igual, e para governança é **pior**, não melhor: no nível do projeto a
chave vale para toda VM daquele projeto, inclusive as que ainda não existem.
Vale registrar porque o ponto de governança que o responsável levantou foi
respondido com "authorized_keys sai do controle do IAM", e o desenho real é um
grau mais largo que isso.

## 3. O achado que muda a leitura do resto: o que está no ar é `master`

**A VM roda `master` @ `e265bd1` — 28 commits atrás do `rc-31-08`.** Provado por
três caminhos independentes, porque um só não separaria "deploy antigo" de
"build diferente":

| Evidência | Resultado |
|---|---|
| sha256 do `app.js` e do `index.html` **servidos** | byte a byte iguais aos de `master`; diferentes dos de `rc-31-08` |
| `git rev-parse HEAD` na VM | `e265bd1ffcc4ab4ad37ac6961152c4e066e33685`, branch `master` |
| `alembic current` do banco × `alembic heads` do código no ar | os dois em `2f9513b8ad2c` |

**A pista apareceu antes do git, e por ausência:** o `/ready` respondeu **sem o
campo `esquema`**, e o `prontidao.py` do `rc-31-08` põe esse campo no corpo
*sempre* (no veredito, só fora de dev). Campo ausente = código anterior ao
P0.3. Fica como método: **num sistema que declara o que verificou, o campo que
não veio identifica a versão** — foi mais rápido que perguntar.

Três consequências:

- **O `alembic upgrade head` que ele prescreveu é no-op.** Banco e código estão
  no mesmo head. As seis migrações do `CLAUDE.md` (`ce26106a03a9`,
  `164e3457d19f`, `a71f4d2c9e83`, `7c4e1b98d5a2`, `3b9f0c15ae47`,
  `4e2a71c3f905`) só ficam pendentes **quando** o deploy virar `rc-31-08`. A
  branch já está fetchada na VM (`remotes/origin/rc-31-08`).
- **Não está no ar** nada do release candidate nem da auditoria de 01/09: o
  lease do P0.5 (duas entregas concorrentes pagam IA e o `finally` de uma faz
  `rmtree` no material da outra), o P0.1 (desmarcar todas as categorias paga
  revisão completa achando que desligou), o P0.2, o P0.4, o teto do A6, o A3, a
  sessão revogável do EST-1, o `login.falha` do EST-2, a barreira de massa do
  P1.3, o M5, o M1 e o M3.
- **A revisão dupla, porém, ESTÁ no ar.** `2f9513b8ad2c` é a migração
  `passadas_json`, e `IA_PASSADAS_TEXTO` não está definida — pela assimetria do
  MOD-1, ausência = 2. Ou seja: o sistema publicado já cobra o dobro por
  revisão, que é exatamente o que o A5 corrigiu no PDF em 03/09.

## 4. E o deploy do `rc-31-08` NÃO SOBE como o `.env` está hoje

O M3 fez `CONFIA_EM_PROXY` **condição de boot fora de dev** — ausência
**recusa**, valor ilegível **recusa**, e `0` é escolha legítima
(`app/core/ambiente.py:268`). A variável **não está** no `.env` da VM, e
`APP_ENV=homolog` não é dev.

Consequência: trocar a branch e dar `systemctl restart` **derruba o que hoje
funciona**, e a recusa está correta — sem `--proxy-headers` o rate limit do
login colapsaria num balde único para o mundo inteiro. Aqui o uvicorn já sobe
com `--proxy-headers`, então o valor certo é `CONFIA_EM_PROXY=1`, definido
**antes** do restart.

É a segunda vez neste projeto que uma guarda escrita para proteger produção
viraria a interrupção da estreia se ninguém a lesse antes: a primeira foi a §5b
do pedido de infraestrutura prevendo por escrito a limpeza quebrando por
migração pendente, o que aconteceu em 03/09 num script agendado.

## 5. Dois achados que não estavam na mensagem dele

**Não há nada agendado na VM.** Nenhum timer do systemd e nenhum cron para
limpeza, backup ou reconciliador — só o `dpkg-db-backup.timer` do próprio
Debian. Com `RETENCAO_RELATORIO_HORAS=24`, quem executa a retenção é o
`scripts/limpeza.py`, e ele não roda. Em 2026-09-04 é **latente**
(`/var/lib/revvo/uploads` vazio, nada processado ainda); na primeira revisão
real, material de cliente passa a acumular com a promessa de 24 h escrita e não
cumprida. É a lição de 03/09 um degrau antes: lá a tarefa existia e não
executava; aqui ela nunca foi criada.

**`IA_PRECOS_USD` no servidor ainda tem `claude-sonnet-5` a 2/10.** O preço
promocional venceu em 31/08 e desde 01/09 é 3/15. O teto mensal do OPS-1 está
contando **33% abaixo** da conta real — e agora isso está confirmado no
servidor, não só na máquina de desenvolvimento. Junto com a revisão dupla da
§3, o gasto real por revisão é o dobro do que o freio acredita estar somando.

## 6. Duas coisas que estão CERTAS na VM e vale registrar

- **A persistência do Redis está ligada** (`appendonly yes`, `aof_enabled:1`,
  `aof_last_write_status:ok`). O M4 nasceu certo aqui, sem ninguém precisar
  repetir a rodada de 16/08.
- **O IP externo é reservado** (`revisao-ip`, `34.123.115.137`, `IN_USE`), então
  reiniciar a VM **não** troca a URL. Um `sslip.io` sobre IP efêmero mudaria o
  endereço no primeiro reboot, e o certificado do Caddy junto.

## 7. O banco divergiu da decisão da §6, e isso tem consequência

A resposta de plataforma registrada na v4.2 foi **GCP: Compute Engine VM +
Cloud SQL Postgres**. O que existe é **PostgreSQL 16 rodando na própria VM**
(`127.0.0.1:5432`, `postgresql@16-main.service`), com o Redis também local.

Não é erro de ninguém — é uma escolha de provisionamento que ninguém registrou.
O que ela troca:

| | Cloud SQL | Postgres na VM (o que existe) |
|---|---|---|
| backup automático | do serviço | **não existe** |
| restauração para um ponto no tempo | do serviço | não existe |
| quem pode fazer backup | quem tem IAM | quem tem **sudo na VM** |

E o efeito medido: **não há nenhum backup do banco de produção.**
`/var/backups/` tem só o `alternatives.tar` do Debian, não há dump em disco e
não há tarefa que produza um. O responsável **pode** resolver isso sozinho
(`pg_dump` com o sudo que ele tem) e **não pode** tirar snapshot do disco — ver
a §8.

## 8. A matriz de acesso, medida e não suposta

Perguntei ao próprio GCP o que a conta do responsável pode fazer
(`projects:testIamPermissions` pela API do Resource Manager; o
`gcloud projects test-iam-permissions` não existe nesta versão do SDK).

**Dentro da VM: soberano.** `sudo` sem senha por `%google-sudoers`. Tudo que o
próximo passo exige — editar `.env`, trocar de branch, `alembic upgrade head`,
`systemctl restart`, criar os timers, `pg_dump` — acontece aqui.

**No plano de controle do GCP: somente leitura.** De vinte permissões testadas,
**uma** foi concedida: `compute.instances.get`. Negadas, entre outras:

| Não pode | Por que importa |
|---|---|
| `compute.instances.setMetadata` / `compute.projects.setCommonInstanceMetadata` | não pode **acrescentar nem remover chave SSH** |
| `compute.disks.createSnapshot` / `compute.snapshots.create` | não pode tirar snapshot — ver a §7 |
| `compute.instances.reset` / `stop` | não pode reiniciar a VM pelo painel (de dentro, `sudo reboot` funciona) |
| `compute.firewalls.create` / `update` | não pode alterar quem alcança 22/80/443 |
| `resourcemanager.projects.getIamPolicy` | **não pode auditar quem tem acesso ao projeto** |
| `serviceusage.services.enable` | não pode habilitar API nova |

O projeto **não pertence a organização nenhuma** — `parent` vazio, número
`888737158412`. Isso confirma o diagnóstico dele sobre o OS Login palavra por
palavra: sem organização não há onde conceder `compute.osLoginExternalUser`, e
por isso os papéis de projeto estavam todos certos e o `sshd` recusava.

O faturamento é legível: `billingEnabled: true`, conta `01619A-…` — a conta
dele, não da Revvo.

**No GitHub** (`fkinder/sistema-revisao`, de onde o deploy sai): `pull` e
**`push` sim**, `admin` e `maintain` **não**. O `git push` local alimenta os
dois espelhos e o dry-run deu `Everything up-to-date` nos dois. O que ele não
alcança é configuração do repositório: Actions, segredos, proteção de branch.

## 9. A inversão que decide a pergunta "dependemos dele?"

A resposta honesta não é uma lista de tarefas que precisam dele. É esta
assimetria:

- **O acesso do responsável é revogável pelo Kinder**, em três pontos
  independentes: a chave no metadata, a regra `allow-ssh-iap` do firewall e as
  ligações de IAM. Qualquer um dos três removido — de propósito ou por acidente
  — tranca o responsável fora, e ele **não pode restaurar nenhum deles**.
- **O acesso do Kinder não é revogável pelo responsável.** `felipekinder` está
  em `google-sudoers` com chave vinda do metadata, e o `google-guest-agent` está
  `active` e `enabled`: apagar a chave dentro da VM não resolve, porque o agente
  **reescreve** o `authorized_keys` a partir do metadata, que é justamente onde
  o responsável não tem permissão de escrever.

Ou seja: os dois têm root na máquina que vai guardar material de cliente, e só
um dos dois pode desligar o outro. **"Acesso liberado" não é "acesso
soberano"** — e é essa diferença, não a falta de comandos, que a migração para
a organização da Revvo resolve. A proposta que ele fez está certa no mérito e
resolve as três coisas de uma vez: o OS Login volta a funcionar nativamente, o
acesso passa a ser revogável pelo Workspace, e a infra deixa de morar numa
conta pessoal.

## 10. O que NÃO foi verificado, declarado

- **A senha** — não a tenho e não tentei nenhuma.
- **Uma revisão de ponta a ponta no servidor.** Nada foi enviado: `uploads`
  vazio e zero material processado. Então o que está provado é que o sistema
  **sobe, responde e autentica**, não que ele revisa naquela máquina. A primeira
  revisão real ali segue sendo o teste que falta — e ela custa IA.
- **O `.env` não foi lido além do necessário.** Só as chaves não-secretas
  (`APP_ENV`, `SCORM_TEMP_DIR`, `RETENCAO_RELATORIO_HORAS`, `IA_PRECOS_USD`) e a
  `DATABASE_URL` com a credencial removida por `sed` **antes** de a linha chegar
  até mim. Nenhuma chave de API, nenhum `SECRET_KEY`.
- **`BACKUP_DIR_EXTERNO` não está definida** na VM, então o aviso do M8 ("o
  backup segue no MESMO disco") vale — com o detalhe de que não há backup nenhum
  para ficar no mesmo disco.
