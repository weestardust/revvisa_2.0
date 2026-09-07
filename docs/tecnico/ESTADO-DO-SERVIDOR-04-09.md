# Estado do servidor e matriz de acesso (medido em 2026-09-04)

Documento operacional: como entrar, o que está publicado, e o que precisa
acontecer — **em qual ordem** — para levar o `rc-31-08` ao ar sem derrubar o que
funciona. Tudo aqui foi medido entrando na VM em 2026-09-04, não lido de
mensagem. As decisões da rodada estão na
[v4.9](../requisitos/REQUISITOS-v4.9.md).

## 1. Como entrar

A porta 22 **não** está aberta para a internet (`allow-ssh-iap` só aceita
`35.235.240.0/20`, a faixa do IAP). O acesso é pelo túnel.

A chave registrada é a **`~/.ssh/gcp_ed25519`** — os comandos que circularam
por e-mail citam `~/.ssh/id_ed25519`, que **não existe** nesta máquina.

```
gcloud compute start-iap-tunnel revisao-vm 22 --local-host-port=localhost:2222 \
  --zone=us-central1-a --project=revvo-sistema-revisao
# noutro terminal:
ssh -i ~/.ssh/gcp_ed25519 -p 2222 igor@localhost
```

O caminho `gcloud compute ssh --tunnel-through-iap` também serve, mas pode
tentar **escrever** metadata (que a conta não pode) — o túnel explícito não
tem esse risco. Detalhe do Windows: o processo do túnel aparece como
`python.exe`, não `gcloud.exe`; matar por `gcloud.exe` **não** o encerra.

Dentro da VM há `sudo` sem senha (grupo `google-sudoers`). A pasta da aplicação
é `/opt/revvo/sistema-revisao`, dona `revvo` — o usuário `igor` **não** entra
nela sem `sudo`, e o `git` reclama de *dubious ownership* se chamado como root:
use `sudo -u revvo git -C /opt/revvo/sistema-revisao ...`.

## 2. O que está publicado

| | |
|---|---|
| URL | `https://34-123-115-137.sslip.io` (IP **reservado** `revisao-ip` — reboot não troca) |
| branch / commit | **`rc-31-08` @ `147f53d` desde 2026-09-06** (até 05/09 era `master` @ `e265bd1`) |
| head do banco | **`4e2a71c3f905` desde 2026-09-06** (até 05/09, `2f9513b8ad2c`) |
| `APP_ENV` | `homolog` (M19 ativo; `/docs` e `/openapi.json` dão 404) |
| topologia | Caddy (TLS, 80/443) → uvicorn `127.0.0.1:8000` com `--proxy-headers --forwarded-allow-ips=127.0.0.1` |
| banco | **PostgreSQL 16 na própria VM** (`127.0.0.1:5432`) — não é Cloud SQL |
| Redis | local, `appendonly yes`, `aof_enabled:1` |
| retenção | `RETENCAO_RELATORIO_HORAS=24` |
| conta ativa | `igor.magalhaes@revvo.com.br`, AdminGlobal (a `igor@revvo.com.br` está inativa) |

**Como identificar a versão sem entrar:** `/ready` no `rc-31-08` traz o campo
`esquema` no corpo *sempre*. Se a resposta vier só com `banco`/`redis`/`worker`,
o código é anterior ao P0.3. Foi assim que o `master` foi identificado em
04/09 — e foi o aparecimento de `"esquema":"ok"` que confirmou o deploy em
06/09.

## 3. A ordem de subir o `rc-31-08`

A ordem importa: dois dos passos, feitos fora de hora, causam interrupção.

**1. `CONFIA_EM_PROXY=1` no `.env`, ANTES de qualquer restart.**
O M3 fez dela condição de boot fora de dev — ausência **recusa subir**
(`app/core/ambiente.py:268`). Ela não está definida hoje, então trocar a branch
e reiniciar derruba o serviço. O uvicorn já sobe com `--proxy-headers`, logo o
valor é `1`.

**2. Backup do banco antes de migrar.** Não existe nenhum (§5). São seis
migrações, três delas recriando estrutura; sem dump não há para onde voltar.
`pg_dump` roda com o `sudo` que a conta tem.

**3. Decidir o que fazer com as revisões expiradas — antes do `upgrade`.**
É a lição de 03/09: migrar destrava a limpeza, e a limpeza as apaga na primeira
execução. Em 2026-09-04 isso é vácuo na VM (zero revisão, `uploads` vazio), mas
a ordem vale a partir da primeira revisão real.

**4. Trocar a branch e migrar.** `rc-31-08` já está fetchada na VM.

```
sudo -u revvo git -C /opt/revvo/sistema-revisao checkout rc-31-08
sudo -u revvo bash -c 'cd /opt/revvo/sistema-revisao && .venv/bin/alembic upgrade head'
sudo systemctl restart revvo-api revvo-worker
```

**5. Conferir que subiu, não supor.** `/ready` deve passar a trazer `esquema`
(e `esquema: "ok"` prova que o banco está na migração do código). Se a API não
voltar, `journalctl -u revvo-api -n 50` traz a lista inteira de problemas — o
M19 recusa com todos de uma vez, não um por vez.

**6. Corrigir `IA_PRECOS_USD` para 3/15** (`claude-sonnet-5`). O preço
promocional venceu em 31/08; com 2/10 o teto do OPS-1 conta 33% abaixo do real.
Com a revisão dupla ligada (padrão desde 28/08), o erro composto é grande.

**7. Agendar limpeza, backup e reconciliador.** Nada disso existe na VM em
2026-09-04 — só o `dpkg-db-backup.timer` do Debian. A limpeza é quem cumpre a
retenção de 24 h; sem ela a promessa está escrita e não executada. Vale a regra
do M12: **nasce em modo relatório**, e o modo que apaga é decisão explícita
depois de ler o relatório.

## 3b. O lançamento de 09/09 e o que falta (definido em 2026-09-04)

A data foi movida para **quarta, 2026-09-09, de manhã**. De 04/09 (sexta)
sobram sexta, segunda e terça — e o pedido ao Kinder da §4 foi enviado nesse
dia, sem resposta ainda.

**O acesso deixou de ser bloqueio.** Verificado em 2026-09-04, ponta a ponta:
`git push` alimenta os dois espelhos, **a VM busca o código sozinha** (ela
buscou o commit `9dffe10` ao vivo, com a chave `/opt/revvo/.ssh/id_ed25519`),
o `sudo` é irrestrito, o PyPI responde para dependência nova, e a tela servida
chama `/api/v1/admin/usuarios|clientes|projetos` com a conta AdminGlobal — ou
seja, **criar login, cliente e projeto não depende de ninguém**.

O que falta não é acesso; é a lista abaixo, conferida contra a §3 do
[piloto](../produto/PILOTO-CONTROLADO-31-08.md).

| §3 do piloto | Passo | Estado em 2026-09-04 |
|---|---|---|
| 1 | HTTPS ligado | ✅ Caddy, HSTS emitido |
| 2 | Postgres e Redis persistente | ✅ PG16 na VM, `aof_enabled:1` |
| 3 | `alembic upgrade head` uma vez | ⬜ vem com o deploy do `rc-31-08` |
| 4 | Variáveis da §4 do pedido de infraestrutura | 🟡 `APP_ENV` e retenção ok; **`CONFIA_EM_PROXY` ausente** (recusa o boot), `IA_PRECOS_USD` em 2/10, `BACKUP_DIR_EXTERNO` ausente |
| 5 | Primeiro admin sem o semeador | ✅ `igor.magalhaes@revvo.com.br`, AdminGlobal, `igor@revvo.com.br` inativa |
| 6 | Cliente e projeto reais **antes** da 1ª revisão | ⬜ é a lição do Santander |
| 7 | `/api/v1/capacidades` com entrada por URL **desligada** | ⬜ **não verificado** — exige sessão logada, e a senha não está nesta sessão |
| 8 | Pior caso por revisão no painel de custos | ⬜ depende de corrigir o preço primeiro |

**Ordem acordada com o responsável em 2026-09-04:**

*Sexta (04/09), ~1 h:* (1) `pg_dump` e **baixar o dump para fora da VM**;
(2) `CONFIA_EM_PROXY=1` → deploy do `rc-31-08` → `alembic upgrade head` →
restart → conferir que o `/ready` passou a trazer `esquema: ok`;
(3) `IA_PRECOS_USD` para 3/15 e conferir o pior caso no painel;
(4) agendar limpeza (modo relatório), backup e reconciliador.

*Segunda (07/09):* (5) cadastrar cliente e projeto reais; (6) **uma revisão
real e paga na VM**, do upload ao download do pacote, conferida à mão;
(7) o passo 7 da tabela.

*Terça (08/09):* (8) criar as contas nomeadas, uma a uma; (9) seguir a §5 do
piloto (o que olhar todo dia da primeira semana).

**O item que exige autorização e não pode ser antecipado:** a revisão paga do
passo 6. Os 18 commits do `rc-31-08` que tocam código **nunca rodaram com IA
real** — inclusive a fusão de runs do `ooxml.py`, que reescreve o arquivo do
cliente, e o lease do P0.5. Custo estimado ~US$ 1 a 2 numa revisão de texto
dupla. Sem ela, 09/09 é a estreia **e** o primeiro teste ao mesmo tempo.

**Não estará pronto, e é decisão do responsável:** não existe guia do revisor,
e — **correção de 06/09** — "trocar a própria senha" **existe** desde 01/09
(`POST /auth/senha`, botão "Minha senha" no cabeçalho); esta linha dizia o
contrário e estava desatualizada.

**Cuidado que não é do servidor:** não migrar o banco **local** de
desenvolvimento antes de decidir sobre as 9 revisões expiradas. A limpeza de lá
está quebrada por migração pendente desde 03/09, e é só isso que está
preservando as baselines de medição.

## 3c. Levar o catálogo e as contas ao servidor (preparado em 2026-09-07)

O servidor nasceu sem catálogo (um cliente de teste, zero regras). O caminho é
pelos endpoints do Admin, com auditoria — os scripts fazem isso; a senha do
Admin é de quem opera, então **a execução em produção é do responsável**.

**Sobre a Arcelor:** o cliente não existe em lugar nenhum, e **não precisa
nascer pela mão do Admin** — desde 2026-09-07 qualquer usuário cria projeto (e
cliente) na tela de envio, e fica vinculado ao que criou. O importador vai
criar as quatro contas e avisar `[ATENCAO] cliente 'Arcelor' nao existe`; está
certo: elas criam o projeto delas ao primeiro envio.

```
# 1. na maquina de desenvolvimento — exporta o catalogo local
python -m scripts.exportar_catalogo
#    -> dados-cliente/catalogo-<data>.json

# 2. relatorio: lista o que faria, sem gravar
python -m scripts.importar_catalogo --url https://34-123-115-137.sslip.io ^
  --email igor.magalhaes@revvo.com.br --arquivo dados-cliente\catalogo-<data>.json ^
  --usuarios dados-cliente\cadastro_revisao.xlsx

# 3. executa (a senha e pedida no terminal; ou CATALOGO_SENHA no ambiente)
python -m scripts.importar_catalogo ... --aplicar
```

Depois: o arquivo `dados-cliente/senhas-iniciais-<data>.txt` tem a senha
inicial de cada conta. **Entregue a cada pessoa e apague o arquivo** — é cópia
de credencial em texto puro. Cada uma troca a sua em "Minha senha".

Rodar de novo não duplica (conferido em servidor descartável: segunda
`--aplicar` = zero criações).

## 4. Matriz de acesso (medida via `testIamPermissions`)

**Dentro da VM: soberano.** `sudo` sem senha. Tudo da §3 acontece aqui, sem
depender de ninguém.

**No plano de controle do GCP: somente leitura.** De vinte permissões testadas,
uma foi concedida (`compute.instances.get`).

| Precisa do Kinder | Consequência prática |
|---|---|
| chave SSH no metadata (`setMetadata`) | não dá para dar acesso a mais alguém, nem **retirar** de alguém |
| snapshot de disco | o backup só existe se for feito **de dentro** |
| firewall | não dá para mudar quem alcança 22/80/443 |
| ler a política de IAM | **não dá para auditar quem tem acesso ao projeto** |
| habilitar API nova, redimensionar a VM, parar/reiniciar pelo painel | — |
| faturamento | conta `01619A-…`, pessoal dele (legível, não administrável) |
| configuração do repositório de deploy | `push` sim; Actions, segredos e proteção de branch não |

## 5. Os riscos que ficam, em ordem de gravidade

1. **Não há backup do banco de produção.** Nem dump, nem snapshot, nem Cloud
   SQL. Antes da primeira revisão real isso custa zero; depois dela, custa o
   trabalho do cliente.
2. **A retenção de 24 h não está sendo executada** (§3, passo 7). É promessa de
   tratamento de dado de cliente, escrita e não cumprida.
3. **O acesso é assimétrico, e a assimetria é contra a Revvo.** O acesso do
   responsável é revogável pelo Kinder em três pontos (metadata, firewall, IAM)
   e ele não pode restaurar nenhum; o acesso do Kinder **não** é revogável pelo
   responsável — `felipekinder` está em `google-sudoers` e o
   `google-guest-agent` (`active`, `enabled`) reescreve o `authorized_keys` a
   partir do metadata, onde a conta não escreve. Os dois têm root na máquina que
   vai guardar material de cliente; só um pode desligar o outro.
4. **A infra mora numa conta pessoal sem organização** (`parent` vazio, projeto
   `888737158412`). É a mesma família da chave do Gemini em conta pessoal, agora
   valendo para o servidor inteiro.

A saída dos itens 3 e 4 é a mesma, e foi o próprio Kinder que a ofereceu:
**mover o projeto para a organização da Revvo no GCP**. Isso faz o OS Login
voltar a funcionar nativamente (o motivo do bloqueio original), torna o acesso
revogável pelo Workspace e tira a infra da conta pessoal. Depende de o
responsável ter direito de admin na organização.
