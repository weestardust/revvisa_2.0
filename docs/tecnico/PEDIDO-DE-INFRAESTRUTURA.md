# Pedido de infraestrutura — colocar o sistema no ar

> Escrito em **2026-08-26**, a pedido do responsável: *"traga tudo que preciso pedir para
> o Kinder para colocarmos o projeto no ar"*. Este documento é **para ser entregue a quem
> vai provisionar** — está escrito em segunda pessoa, endereçado a essa pessoa.
>
> Ele não inventa requisito: cada item vem de um marco já escrito do
> [PLANO-DE-PRODUCAO.md](PLANO-DE-PRODUCAO.md) (M1–M20) e das quatro respostas de negócio
> da §6 daquele plano (2026-08-16). O que **já está pronto no código** está marcado, para
> ninguém refazer o que existe.

---

## 0. Resumo de um minuto

**Uma máquina virtual Linux com 4 GB de RAM, e tudo roda dentro dela.** Banco, fila e
aplicação na mesma máquina — o banco deste sistema tem **2 MB**, não precisa de serviço
gerenciado.

| | |
|---|---|
| **O que pedir** | 1 VM `e2-medium` (2 vCPU, 4 GB), Ubuntu 24.04, **50 GB** de disco, IP fixo |
| **Custo estimado** | **~US$ 48/mês** em São Paulo (~US$ 37 em us-central1) |
| **Conta** | **já existe**: todo projeto Firebase É um projeto Google Cloud. Não precisa criar nada novo |
| **Não usar** | **Firebase Hosting/Functions** — este sistema tem tarefa de ~110 min, e Functions são processos curtos |
| **Prazo** | é meio dia de trabalho para quem conhece GCP |

**Duas decisões seguram o custo baixo:** o material do cliente é apagado automaticamente
em **24 h**, então o disco não acumula; e o banco roda na própria VM. Trocar para Cloud SQL
gerenciado depois é mudar **uma linha** de configuração — o código já é testado contra
PostgreSQL real a cada push.

**O limite de upload fica em 1 GB** (o padrão do sistema). Apertá-lo foi considerado e
**medido**: os pacotes quase não comprimem — 147 MB de zip viram 151 MB extraídos, 1,03x —,
então baixar o teto para 300 MB economizaria **US$ 3/mês** de disco e passaria a recusar
material legítimo. A Fase 4 do produto é revisão de vídeo, e curso com vídeo embutido
ultrapassa 300 MB sem esforço.

---

## 1. O que este sistema é, em uma tela

Sistema web interno da Revvo que revisa pacotes de e-learning (SCORM, PPTX, DOCX, SRT) com
IA e devolve relatório + arquivo corrigido. **Não é site estático e não é função curta.**

| Peça | O que é | Por que importa para a infraestrutura |
|---|---|---|
| **API** | Python 3.12 / FastAPI, servida por uvicorn | processo longo, precisa subir como serviço |
| **Worker** | Celery, tarefas de **até ~110 min** (a mais longa medida gastou 55,7 min por passada, e a revisão é dupla desde 28/08) | não cabe em serverless de requisição curta |
| **Fila** | Redis, com **append-only ligado** | é onde a tarefa vive; perder o Redis = perder revisão em andamento |
| **Banco** | PostgreSQL 16 | hoje SQLite no notebook; mais de 2 usuários simultâneos exige Postgres |
| **Disco** | upload de até **1 GB** por arquivo; extração mede **1,03x** o zip (medido) | material de cliente, apagado automaticamente em **24 h** — por isso 50 GB bastam |
| **Navegador** | Chromium/Edge headless instalado no SO | captura as telas do curso (renderizador por CDP) |
| **Saída para internet** | HTTPS para a API da Anthropic | é o que faz a revisão acontecer |

**Volume real hoje** (medido em 2026-08-26): banco de **2,0 MB**, material em disco de
**837 MB**, 54 revisões no histórico. O sistema é pequeno em dados e pesado em processo.

---

## 2. A plataforma já está decidida — e por quê

**Decisão registrada em 2026-08-16 (§6 do plano de produção): Google Cloud, com uma VM do
Compute Engine.** O banco começa **dentro dela** (ver A2) e migra para Cloud SQL quando o
uso justificar — a decisão original previa Cloud SQL desde o início, e o dimensionamento
de 2026-08-26 mostrou que seria pagar por capacidade ociosa num banco de 2 MB.

**Firebase foi avaliado e recusado com motivo técnico**, porque a pergunta foi feita:
Firebase Hosting serve páginas estáticas e Functions são processos curtos. Este sistema
precisa de worker Python de longa duração, Redis, Postgres, disco para os uploads e um
Chromium instalado. Nada disso cabe no modelo Firebase. O Firebase pode continuar sendo o
lugar do revvodesk — são formatos diferentes, não uma escolha errada lá.

**Se você preferir contêiner (Cloud Run / GKE), a conversa está aberta** — mas três pontos
precisam de resposta antes, e é por eles que a VM foi recomendada como caminho mais curto:

1. o **worker de ~110 min** e o disco local que ele usa entre etapas;
2. o **Chromium** dentro da imagem, que em Linux exige `--no-sandbox` — e este navegador
   abre **conteúdo de cliente**, então remover isolamento tem preço declarado;
3. **persistência**: contêiner é efêmero; banco, uploads e Redis precisam de serviço
   gerenciado ou volume nomeado.

---

## 3. O pedido, em duas fases

Peça a **Fase A agora**. A Fase B só faz sentido depois que A passar os critérios de
aceite da §6 — provisionar os dois juntos dobra o custo antes de haver o que operar.

### Fase A — homologação (agora)

| # | Recurso | Especificação pedida | Por quê |
|---|---|---|---|
| A1 | **VM Compute Engine** | `e2-medium` (2 vCPU, **4 GB RAM**); **Ubuntu 24.04 LTS**; disco **50 GB** `pd-balanced`; IP externo **estático** | 24.04 traz **Python 3.12 nativo**, que é a versão em uso (22.04 traz 3.10 e obrigaria PPA). 4 GB é o piso realista: abaixo disso o Chromium da captura de telas briga por memória com o worker |
| A2 | **PostgreSQL 16 na própria VM** | pacote do Ubuntu, banco `scorm_review`, **UTF-8**, acessível só em `localhost`. **Não** Cloud SQL, por ora | o banco tem **2 MB** e o uso é de poucas pessoas: serviço gerenciado custaria mais que a VM inteira. Trocar para Cloud SQL quando o uso crescer é mudar **uma linha** (`DATABASE_URL`) — o código já é testado contra PostgreSQL 16 real a cada push |
| A3 | **Redis** | na própria VM, `appendonly yes` **persistido no arquivo de conf** (não só em runtime) | a fila é o Redis. Já aconteceu aqui: religar em runtime se perde no reinício do serviço |
| A4 | **Domínio + TLS** | subdomínio (ex.: `revisao-homolog.revvo.com.br`), DNS apontando para o IP de A1, **certificado válido** (Let's Encrypt via Caddy/nginx, ou LB com certificado gerenciado) | **HTTPS é obrigatório desde o primeiro dia** — decisão da §6: o sistema fica exposto na internet |
| A5 | **Firewall (entrada)** | abrir **80 e 443** para a internet; **22 restrito** (IAP ou IP da Revvo); **Postgres e Redis nunca expostos** | Postgres por IP privado/proxy; Redis só em localhost |
| A6 | **Firewall (saída)** | permitir HTTPS de saída para `api.anthropic.com` (obrigatório) e, se usados, `generativelanguage.googleapis.com` e `api.openai.com` | sem egress a revisão não roda. **Ver o aviso de SSRF no fim da §5** |
| A7 | **Segredos** | Secret Manager, ou variável de ambiente do serviço com arquivo `0600` de dono exclusivo. **Nunca no repositório nem em pasta sincronizada** | M7. Um `SECRET_KEY` vazado forja token de AdminGlobal sem senha e sem log |
| A8 | **Serviços de sistema** | dois units systemd — `revvo-api` e `revvo-worker` — com `Restart=always` e habilitados no boot | M1. Hoje fechar a janela do terminal derruba o sistema |
| A9 | **Navegador + fontes** | `chromium-browser` (ou `microsoft-edge-stable`) **e** as fontes de texto latino (`fonts-liberation`, `fonts-dejavu`) | o renderizador acha o binário pelo PATH (`msedge`, `microsoft-edge`, `google-chrome`, `chromium`). Sem fonte, a captura sai com caixinhas em vez de acentos |
| A10 | **Tarefas agendadas** | timers/cron para `scripts/backup.py` (03:00) e `scripts/limpeza.py` (03:30), **nessa ordem**, mais um `pg_dump` diário para um bucket do Cloud Storage | M12. O backup roda antes da limpeza para que a cópia do dia já exista se a limpeza errar. Com o banco na VM, a cópia fora dela é o que substitui o backup gerenciado do Cloud SQL — e custa centavos, porque são 2 MB |
| A11 | **Monitoramento** | health check em **`/ready`** (não em `/health`); alerta de **disco em 80%**; alerta se um serviço reiniciar; logs do journald no Cloud Logging | M9/M11. `/health` é liveness puro: responde 200 até com o Redis fora — usá-lo no balanceador manda tráfego para instância que aceita upload e nunca processa |
| A12 | **Acesso para o responsável** | SSH para o Igor, e permissão de reiniciar os dois serviços e ler o log **sem depender de você** | resposta da §6: **quem opera é o próprio responsável** |

### Fase B — produção (depois que A passar)

**Não provisione nada disto agora.** Cresça quando o uso pedir — e quem avisa é o alerta,
não o calendário:

| # | Muda o quê | Gatilho |
|---|---|---|
| B1 | VM para `e2-standard-2` (8 GB) ou maior | duas revisões simultâneas ficarem lentas, ou o alerta de memória disparar |
| B2 | Banco sai da VM para **Cloud SQL** — uma linha (`DATABASE_URL`) | o banco passar de alguns GB, ou alta disponibilidade virar requisito |
| B3 | Disco maior que 30 GB | o alerta de 80% disparar. Com retenção de 24 h, isso demora |
| B4 | Domínio definitivo (ex.: `revisao.revvo.com.br`) | saída de homologação |
| B5 | **Uma restauração completa executada e cronometrada** | antes de virar produção de verdade. "Quanto tempo leva para voltar" é a pergunta do pior dia, e ela nunca foi respondida aqui |

**Região recomendada: `southamerica-east1` (São Paulo)** — o sistema processa conteúdo de
cliente, e manter o dado no Brasil simplifica a conversa de LGPD. O trade-off é honesto:
São Paulo custa mais que `us-central1`. Se a diretoria preferir o custo menor, é decisão
de negócio, não impedimento técnico.

---

## 4. Variáveis que o deploy precisa definir

O sistema lê **90 variáveis** e todas estão documentadas em `.env.example` (conferido
por verificação automática a cada push — é o `verificar_env`, e ele falha se alguém
acrescentar uma variável sem declará-la). Só estas mudam em relação ao padrão:

| Variável | Valor em produção | Quem fornece | Segredo? |
|---|---|---|---|
| `APP_ENV` | `homolog` ou `producao` | você | não |
| `SECRET_KEY` | 64 caracteres aleatórios, **um por ambiente** | você gera: `python -c "import secrets; print(secrets.token_urlsafe(64))"` | **sim** |
| `DATABASE_URL` | `postgresql+psycopg://usuario:senha@localhost:5432/scorm_review` | você | **sim** |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | `redis://localhost:6379/0` | você | não |
| `SCORM_TEMP_DIR` | caminho no disco de dados (ex.: `/var/lib/revvo/uploads`) | você | não |
| `RETENCAO_RELATORIO_HORAS` | **24** (máximo aceito: 48) | já decidido | não |
| `ANTHROPIC_API_KEY` | chave da conta da Revvo | **Igor** | **sim** |
| `IA_PRECOS_USD` | tabela de preços, em JSON de uma linha | **Igor** | não |
| `IA_TETO_USD_ANTHROPIC` | teto mensal (hoje US$ 50 em dev) | **Igor** | não |
| `RELEASE_ID` | tag ou commit do deploy | seu pipeline | não |
| `IA_PASSADAS_TEXTO` | **2** (o padrão; deixe em branco para herdá-lo) | já decidido | não |
| `ENTRADA_URL_ATIVA` | **não defina** — ausente significa desligada | já decidido | não |

**As duas últimas entraram em 2026-08-28 e mudam o custo e a superfície de ataque:**

- `IA_PASSADAS_TEXTO` é o número de vezes que cada lote vai à IA. O padrão é **2** desde a
  decisão do responsável de 28/08 (revisão dupla), e isso **dobra o custo por revisão** em
  relação a qualquer estimativa anterior a essa data. Valor fora da faixa 1–3 faz a revisão
  ser recusada antes da primeira chamada paga.
- `ENTRADA_URL_ATIVA` liga a entrada de curso por endereço web. **Deixe-a ausente.** Fora
  de `dev` ela nasce desligada e o backend recusa o endpoint na primeira linha — ver a §
  do aviso de egress mais abaixo, que descreve as defesas de SSRF em código: elas
  continuam valendo, mas hoje a mitigação mais forte é esta chave, e o risco só se
  materializa se alguém a ligar.

**A URL do banco tem uma pegadinha:** o driver é **psycopg v3**, então o prefixo é
`postgresql+psycopg://`. `postgresql+psycopg2://` **não** é intercambiável e falha no boot.

### 4.1 Criar o primeiro administrador (senão ninguém entra)

Depois do `alembic upgrade head`, o banco está com o esquema pronto e **sem
nenhum usuário**. Um passo, uma vez por ambiente:

```bash
python -m scripts.criar_admin --email igor@revvo.com.br
```

Ele pede a senha no terminal (sem eco, com confirmação), aplica a mesma regra
de senha da tela de Cadastro, registra a criação na trilha de auditoria e
**não exibe a senha em lugar nenhum** — nem na saída, nem no log. Para um
pipeline automatizado, `--senha-env NOME_DA_VARIAVEL` lê de variável de
ambiente; **não há** `--senha` por argumento, de propósito: argumento fica no
histórico do shell, no `ps` da máquina e no log do deploy.

**Não rode `python -m scripts.inicializar` num servidor.** Ele é o semeador de
desenvolvimento: senha fixa publicada neste repositório, mais um cliente, um
projeto e quatro regras fictícias que cairiam no catálogo ao lado dos clientes
reais. Desde 2026-08-27 ele **recusa** rodar com `APP_ENV` diferente de `dev`
e aponta o comando acima — mas o motivo de recusar é este, e vale saber.

Os demais usuários (a equipe de conteúdo) entram pela tela de **Cadastro**,
com auditoria. Lembre-se de **vincular cada pessoa ao projeto**: sem vínculo o
usuário recebe 404 ao enviar material, que é o comportamento correto do
sistema e parece defeito.


---

## 5. Sete detalhes que quebram o deploy — e não são óbvios

Esta é a parte que economiza um dia de trabalho. Todos vêm de código já escrito.

1. **O `uvicorn` precisa de `--proxy-headers`.** O sistema emite HSTS lendo o esquema da
   requisição (`scope["scheme"]`). Atrás de um proxy que termina TLS, o uvicorn vê `http`
   e **o HSTS não sai** — o critério de aceite do HTTPS falha sem nada parecer errado.
   Comando: `uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers
   --forwarded-allow-ips=<IP do proxy>`, com o proxy enviando `X-Forwarded-Proto`.
2. **O proxy precisa aceitar 1 GB de corpo.** `MAX_UPLOAD_BYTES` é 1 GB por requisito de
   produto (RF-005) e o nginx recusa em **1 MB** por padrão: `client_max_body_size 1100m`,
   mais `proxy_read_timeout` e `proxy_send_timeout` folgados — 1 GB numa conexão de 10 Mbps
   leva ~15 minutos, e o timeout padrão corta muito antes disso.
3. **`APP_ENV` fora de `dev` RECUSA subir com configuração quebrada** — de propósito
   (M19). O boot falha, com a lista inteira dos problemas, se: `SECRET_KEY` ausente ou com
   menos de 32 caracteres, `DATABASE_URL` apontando para SQLite, banco ou Redis
   inalcançáveis, `SCORM_TEMP_DIR` não gravável, ou modelo de IA configurado sem preço em
   `IA_PRECOS_USD`. **Um valor desconhecido (`APP_ENV=prod`) também recusa** — cair em
   `dev` por silêncio desligaria a validação onde ela mais importa. Fora de `dev`, `/docs` e
   `/openapi.json` ficam fechados.
4. **O worker no Linux muda de comando.** Hoje é `--pool=solo` (obrigatório no Windows) e
   processa **uma revisão por vez**. Em Linux:
   `celery -A app.core.celery_app.celery_app worker --pool=prefork --concurrency=2`.
   É o M2, e só depois do Postgres — paralelismo sobre SQLite dá `database is locked`.
5. **Não reduza o `CELERY_VISIBILITY_TIMEOUT` (4 h).** O padrão do Celery é 1 h, e uma
   revisão de texto legítima leva até ~110 min (a mais longa medida gastou 55,7 min por
   passada, e desde 2026-08-28 a revisão é **dupla**): abaixo do tempo real de tarefa, o
   broker reentrega a mesma revisão **em plena execução** e ela é paga duas vezes. A ordem
   é invariante e o sistema a verifica no boot:
   `soft (3 h) < hard (3 h 10) < visibility (4 h)`.

   **Os três subiram 1 h em 2026-08-28**, junto com a revisão dupla — os números antigos
   (2 h / 2 h 10 / 3 h) estão neste documento até aquela data e **não servem mais**: fixar
   `CELERY_VISIBILITY_TIMEOUT=10800` hoje o deixa **abaixo do limite hard**, que é
   exatamente a incoerência que o sistema avisa em log ao subir.

   E há um quarto número amarrado a estes: `EXECUCAO_LEASE_SEGUNDOS` (P0.5), o prazo da
   reivindicação que impede duas execuções da mesma revisão. Ele acompanha o
   `visibility` (padrão 4 h) e **precisa ser maior que o hard** — é o limite hard que
   garante que a tarefa morreu antes de o prazo vencer. Mexer nos três sem revisitar o
   lease reabre o processamento concorrente.
6. **A migração roda UMA vez, antes de a instância nova receber tráfego** (M10):
   `alembic upgrade head`. Duas instâncias subindo juntas e migrando em paralelo é o
   cenário que corrompe banco. Existe `downgrade` para a última migração, e o procedimento
   da casa é testar `upgrade`/`downgrade`/`upgrade` **numa cópia** antes.
   **O passo a passo completo está na §5b, e ele não é opcional** — em 01/09 a máquina de
   desenvolvimento estava três migrações atrasada sem ninguém saber, e terminou o dia com
   seis pendentes (as três novas são das rodadas de correção do mesmo dia).
7. **Os uploads NÃO precisam de backup.** A retenção é de 24 h por decisão de produto —
   fazer backup de material de cliente que deveria ter sido apagado cria exposição, não
   segurança. **Backup é do banco**, via Cloud SQL.

## 5b. Migração do banco — o procedimento, passo a passo

> Acrescentado em **2026-09-01** (P0.3). A auditoria daquele dia encontrou a
> máquina de desenvolvimento com o código na migração `a71f4d2c9e83` e o banco
> em `2f9513b8ad2c` — **três migrações atrás**, faltando quatro colunas, três
> delas do próprio ciclo de release. **Ao fim das duas rodadas de correção do
> mesmo dia são SEIS** (`ce26106a03a9`, `164e3457d19f`, `a71f4d2c9e83`,
> `7c4e1b98d5a2`, `3b9f0c15ae47`, `4e2a71c3f905`) — as três últimas nasceram
> naquelas rodadas, e nenhuma foi aplicada em banco nenhum além dos
> descartáveis do teste e do PostgreSQL 16 embutido. Nada quebrava no boot: quebraria no meio
> de uma revisão já paga, com `no such column`, sem nada dizendo que a causa
> era o esquema.

**A aplicação nunca migra sozinha, e isso é uma decisão.** `alembic upgrade` é
ato da operação, com o serviço parado. O que a aplicação faz é **conferir e
recusar tráfego**: fora de `dev`, `GET /ready` responde **503** quando o banco
não está na migração que o código espera, e o corpo diz qual é o estado
(`atrasado`, `adiantado`, `sem_versao`, `indisponivel`). O `/health` continua
200 — o processo respira; o que ele não pode é receber upload.

### Os sete passos

| # | Passo | Comando / prova |
|---|---|---|
| 1 | **Ver em que versão o banco está** | `curl -s localhost:8000/ready \| jq .esquema` — ou, sem serviço no ar, `python -m alembic current`. **Não** abra o banco à mão para "dar uma olhada": a leitura pelo `/ready` é a mesma que a aplicação usa |
| 2 | **Backup, antes de qualquer coisa** | `python -m scripts.backup` (verifica a cópia **no destino**, com `integrity_check` e `foreign_key_check`; cópia reprovada não fica com nome de backup). Em Cloud SQL, o snapshot sob demanda |
| 3 | **Provar que o backup restaura** | restaure num banco vazio e **confira as contagens** de `revisoes_scorm`, `apontamentos` e `logs_auditoria`. **Cronometre.** Backup verificado não é restauração ensaiada, e "quanto tempo leva para voltar" é a pergunta do pior dia |
| 4 | **Ensaiar a migração numa cópia** | `upgrade` → `downgrade` → `upgrade` na cópia restaurada. É o procedimento da casa desde o P1.5 e já pegou defeito real (o `recreate="always"` morrendo em `DependentObjectsStillExist` no Postgres) |
| 5 | **Parar o tráfego e migrar** | tire a instância do balanceador (ou pare `revvo-api` e `revvo-worker`), então `alembic upgrade head` — **uma vez, de um lugar só**. Duas instâncias migrando em paralelo é o cenário que corrompe banco |
| 6 | **Confirmar a nova cabeça** | `python -m alembic current` tem de imprimir a mesma revisão que `python -m alembic heads`. Suba os serviços e confira que `GET /ready` responde **200** com `"esquema": "ok"` |
| 7 | **Smoke test antes de liberar** | login → upload de um material pequeno → revisão concluída → download do relatório. Sem isso, o que se provou é que o esquema subiu, não que o sistema funciona |

### Se der errado

- **Parar é sempre uma opção, e é a certa.** Com o serviço já parado (passo 5),
  interromper não deixa ninguém sem sistema — deixa o sistema fora do ar, que é
  um estado conhecido e reversível.
- **Rollback:** `alembic downgrade -1` volta a última migração; existe
  `downgrade` para todas. Ele foi ensaiado no passo 4 — se você **pulou** o
  passo 4, não descubra agora se ele funciona: restaure o backup do passo 2.
- **`/ready` dizendo `adiantado`** significa que o banco foi migrado por uma
  versão mais nova da aplicação. **Suba o código, não reverta o banco** — o
  downgrade aí apagaria coluna que a versão nova já está usando.
- **`/ready` dizendo `sem_versao`** é banco sem `alembic_version`: ou é novo e
  nunca foi migrado (rode `upgrade head`), ou foi criado por `create_all` sem
  carimbo (aí `alembic stamp` **só** se você tiver certeza de qual versão o
  esquema representa — na dúvida, restaure).

### O que NÃO fazer

- Não ligue migração automática no boot. É o M10, e o motivo é o passo 5.
- Não rode `python -m scripts.inicializar` num servidor: é o semeador de
  desenvolvimento, com senha publicada no repositório. Ele recusa fora de
  `dev` desde 2026-08-27, e a alternativa é `python -m scripts.criar_admin`.
- Não use o `/ready` como monitor de migração em `dev`: lá o esquema aparece no
  corpo mas **não** bloqueia, de propósito — a suíte cria bancos por
  `create_all`, que não carimba versão.

### O aviso de segurança antes de liberar egress

O sistema tem uma funcionalidade que **busca um endereço web fornecido pelo usuário**
(entrada de curso publicado por link). Isso é SSRF por natureza, e está contido **no
código**: só `http`/`https`, o host é resolvido e o IP conferido antes de conectar (nome
público apontando para IP privado é recusado), cada redirecionamento é reconferido, e há
tetos de arquivos, bytes e profundidade. Se quiser uma segunda barreira na rede, a variável
`BAIXADOR_HOSTS` aceita lista branca de hosts — e a VM **não** precisa de acesso a nada da
rede interna da Revvo.

---

## 6. Critérios de aceite — como saber que está no ar

Não é "abriu a página". Cada linha é verificável, e vem do critério de aceite do marco
correspondente.

| # | Prova | Esperado |
|---|---|---|
| 1 | `curl https://<dominio>/health` | 200 |
| 2 | `curl https://<dominio>/ready` | 200 |
| 3 | Parar o Redis e repetir os dois | `/ready` = **503 dizendo qual dependência caiu**; `/health` = **200** |
| 4 | `kill -9` na API e no worker | os dois voltam sozinhos em **menos de 30 s** |
| 5 | Reiniciar a VM | os dois sobem sem ninguém logar |
| 6 | `curl -I http://<dominio>` | redireciona para `https://` |
| 7 | `curl -I https://<dominio>` | traz `Strict-Transport-Security` (é o teste do item 1 da §5) |
| 8 | Login pela tela, upload, revisão até o fim, download do pacote | funciona ponta a ponta |
| 9 | Upload de um arquivo perto de 1 GB | aceito, sem 413 e sem timeout do proxy |
| 10 | Dois uploads simultâneos | terminam em tempo próximo ao de um; nenhum apontamento duplicado |
| 11 | `python -m scripts.verificar` na VM | todas as seções verdes |
| 12 | Restaurar o backup num banco vazio e conferir as contagens | **cronometrado, com o número anotado** |

O item 11 é o atalho: esse script já checa Redis, API, worker, chave de IA, banco,
migrações, CSS, `.env` × `.env.example`, CI e tarefas agendadas — e diz qual falhou.

---

## 7. Divisão de responsabilidade

| Quem | Entrega |
|---|---|
| **Você (infra)** | tudo da §3; os units systemd; o proxy com TLS; as tarefas agendadas; o pipeline de deploy (`git pull` → `pip install -r requirements.txt` → `alembic upgrade head` → reiniciar serviços); os acessos do item A12 |
| **Igor / Revvo** | rodar `scripts.criar_admin` uma vez (§4.1) e cadastrar a equipe; acesso ao repositório privado; as chaves de IA e a tabela de preços; a decisão de domínio; a conta GCP e a aprovação de custo; o teste de aceite dos itens 8–10 |
| **Já pronto no código — não refazer** | Postgres (migrações testadas contra PostgreSQL 16 real a cada push), `/health` e `/ready`, HSTS e os 4 cabeçalhos de defesa, validação de boot, retenção em horas, backup verificado no destino, limpeza agendável, log com `release=`, aplicação única sob concorrência |

---

## 8. Perguntas para você responder de volta

1. **Uma VM ou duas** (homologação e produção separadas)? A recomendação é começar com uma
   de homologação e promover depois.
2. **Redis na VM ou Memorystore?** Se Memorystore, precisa ser com persistência.
3. **Cloud SQL por IP privado (VPC) ou Auth Proxy?** Só não pode ser IP público aberto.
4. **Quem cuida do certificado** — Caddy/certbot na VM, ou Load Balancer com certificado
   gerenciado?
5. **Qual o custo mensal estimado** dessa configuração na calculadora do GCP, em São Paulo
   e em `us-central1`, para a diretoria comparar?
6. **Qual a janela de manutenção** do Cloud SQL, e ela cai fora do horário de trabalho da
   equipe de conteúdo?
7. **O deploy será automático** (a partir de um push/tag) ou manual? A migração precisa
   rodar uma vez só, e isso muda o desenho.
8. **Existe padrão da casa** para nome de projeto, rótulos e controle de acesso no GCP que
   este sistema deva seguir?

---

## 9. Sobre custo

**Ordem de grandeza, para pedir a conta certa — não é cotação.** Confirme na calculadora do
GCP: preço de nuvem muda, e número desatualizado com cara de certo é pior que número nenhum.

| Item | São Paulo | us-central1 |
|---|---|---|
| VM `e2-medium` (2 vCPU, 4 GB) | ~US$ 36 | ~US$ 27 |
| Disco 50 GB `pd-balanced` | ~US$ 8 | ~US$ 5 |
| IP externo fixo | ~US$ 4 | ~US$ 4 |
| Backup do banco no Cloud Storage (2 MB/dia) | < US$ 1 | < US$ 1 |
| **Total** | **~US$ 48/mês** | **~US$ 37/mês** |

**O que foi cortado do desenho inicial, e por quê:** Cloud SQL gerenciado (~US$ 40/mês)
saiu porque o banco tem 2 MB e custaria mais que a VM inteira; a VM caiu de 8 GB para
4 GB; e o disco, de 100 GB para 50 GB, porque com retenção de 24 h o material não se
acumula. **De ~US$ 130 para ~US$ 48, sem perder funcionalidade e sem apertar limite
nenhum.**

**Disco cresce a quente no GCP** (aumentar é online; diminuir, não), então 50 GB é ponto de
partida seguro: se o alerta de 80% disparar, sobe-se sem parar o sistema.

Se a diretoria priorizar custo acima de "casa Google", um VPS comum (Hetzner, Vultr,
DigitalOcean) com 4 GB sai por **US$ 12 a 25/mês** e roda isto sem diferença técnica — muda
quem opera a máquina e onde o dado mora.

**O custo de IA é separado e já é conhecido:** ~US$ 0,54 por revisão de texto e ~US$ 1,90
numa revisão completa com telas (medido). O teto mensal por provedor é configurável e hoje
está em US$ 50; o consumo de agosto/2026 foi de **US$ 14,53**.

---

## 10. O que este pedido deliberadamente NÃO inclui

Para a conversa não inflar, e porque cada um destes é decisão própria:

- **SSO / login corporativo** — a autenticação continua a do próprio sistema (login + JWT),
  por decisão do responsável na §6. Não é pré-requisito.
- **Alta disponibilidade / réplica de leitura** — desproporcional a "mais de 2 usuários" e
  a um banco de 2 MB. Entra se e quando o uso justificar.
- **WAF / CDN** — nada aqui é conteúdo público em escala.
- **Cofre de segredos com rotação automática** — o M7 aceita variável de ambiente do
  serviço; Secret Manager é melhoria bem-vinda, não bloqueio.
- **Guia de operação para terceiros (DOC-3)** — quem opera é o responsável, então virou
  "bom ter".
