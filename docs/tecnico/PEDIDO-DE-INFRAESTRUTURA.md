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

## 1. O que este sistema é, em uma tela

Sistema web interno da Revvo que revisa pacotes de e-learning (SCORM, PPTX, DOCX, SRT) com
IA e devolve relatório + arquivo corrigido. **Não é site estático e não é função curta.**

| Peça | O que é | Por que importa para a infraestrutura |
|---|---|---|
| **API** | Python 3.12 / FastAPI, servida por uvicorn | processo longo, precisa subir como serviço |
| **Worker** | Celery, tarefas de **até ~55 min** (medido na revisão #43) | não cabe em serverless de requisição curta |
| **Fila** | Redis, com **append-only ligado** | é onde a tarefa vive; perder o Redis = perder revisão em andamento |
| **Banco** | PostgreSQL 16 | hoje SQLite no notebook; mais de 2 usuários simultâneos exige Postgres |
| **Disco** | uploads de **até 1 GB** por arquivo, até 5 GB descompactado | material de cliente, com retenção curta (24 h) |
| **Navegador** | Chromium/Edge headless instalado no SO | captura as telas do curso (renderizador por CDP) |
| **Saída para internet** | HTTPS para a API da Anthropic | é o que faz a revisão acontecer |

**Volume real hoje** (medido em 2026-08-26): banco de **2,0 MB**, material em disco de
**837 MB**, 54 revisões no histórico. O sistema é pequeno em dados e pesado em processo.

---

## 2. A plataforma já está decidida — e por quê

**Decisão registrada em 2026-08-16 (§6 do plano de produção): Google Cloud, com
Compute Engine (VM) + Cloud SQL PostgreSQL.**

**Firebase foi avaliado e recusado com motivo técnico**, porque a pergunta foi feita:
Firebase Hosting serve páginas estáticas e Functions são processos curtos. Este sistema
precisa de worker Python de longa duração, Redis, Postgres, disco para 1 GB de upload e um
Chromium instalado. Nada disso cabe no modelo Firebase. O Firebase pode continuar sendo o
lugar do revvodesk — são formatos diferentes, não uma escolha errada lá.

**Se você preferir contêiner (Cloud Run / GKE), a conversa está aberta** — mas três pontos
precisam de resposta antes, e é por eles que a VM foi recomendada como caminho mais curto:

1. o **worker de ~55 min** e o disco local que ele usa entre etapas;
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
| A1 | **VM Compute Engine** | `e2-standard-2` (2 vCPU, 8 GB RAM); **Ubuntu 24.04 LTS**; disco **100 GB SSD**; IP externo **estático** | 24.04 traz **Python 3.12 nativo**, que é a versão em uso (22.04 traz 3.10 e obrigaria PPA). Disco: uma revisão pode extrair até 5 GB |
| A2 | **Cloud SQL PostgreSQL** | **versão 16**, menor tier que atenda (`db-g1-small` basta), **20 GB SSD com autoexpansão**, encoding **UTF-8**, backup automático diário + **PITR ligado** | 16 é a versão contra a qual as migrações são testadas a cada push. O banco é minúsculo (2 MB): o gargalo é conexão concorrente, não tamanho |
| A3 | **Redis** | na própria VM, `appendonly yes` **persistido no arquivo de conf** (não só em runtime) | a fila é o Redis. Memorystore também serve, e aí é só passar a URL. Já aconteceu aqui: religar em runtime se perde no reinício do serviço |
| A4 | **Domínio + TLS** | subdomínio (ex.: `revisao-homolog.revvo.com.br`), DNS apontando para o IP de A1, **certificado válido** (Let's Encrypt via Caddy/nginx, ou LB com certificado gerenciado) | **HTTPS é obrigatório desde o primeiro dia** — decisão da §6: o sistema fica exposto na internet |
| A5 | **Firewall (entrada)** | abrir **80 e 443** para a internet; **22 restrito** (IAP ou IP da Revvo); **Postgres e Redis nunca expostos** | Postgres por IP privado/proxy; Redis só em localhost |
| A6 | **Firewall (saída)** | permitir HTTPS de saída para `api.anthropic.com` (obrigatório) e, se usados, `generativelanguage.googleapis.com` e `api.openai.com` | sem egress a revisão não roda. **Ver o aviso de SSRF no fim da §5** |
| A7 | **Segredos** | Secret Manager, ou variável de ambiente do serviço com arquivo `0600` de dono exclusivo. **Nunca no repositório nem em pasta sincronizada** | M7. Um `SECRET_KEY` vazado forja token de AdminGlobal sem senha e sem log |
| A8 | **Serviços de sistema** | dois units systemd — `revvo-api` e `revvo-worker` — com `Restart=always` e habilitados no boot | M1. Hoje fechar a janela do terminal derruba o sistema |
| A9 | **Navegador + fontes** | `chromium-browser` (ou `microsoft-edge-stable`) **e** as fontes de texto latino (`fonts-liberation`, `fonts-dejavu`) | o renderizador acha o binário pelo PATH (`msedge`, `microsoft-edge`, `google-chrome`, `chromium`). Sem fonte, a captura sai com caixinhas em vez de acentos |
| A10 | **Tarefas agendadas** | timers/cron para `scripts/backup.py` (03:00) e `scripts/limpeza.py` (03:30), **nessa ordem** | M12. O backup roda antes da limpeza para que a cópia do dia já exista se a limpeza errar |
| A11 | **Monitoramento** | health check em **`/ready`** (não em `/health`); alerta de **disco em 80%**; alerta se um serviço reiniciar; logs do journald no Cloud Logging | M9/M11. `/health` é liveness puro: responde 200 até com o Redis fora — usá-lo no balanceador manda tráfego para instância que aceita upload e nunca processa |
| A12 | **Acesso para o responsável** | SSH para o Igor, e permissão de reiniciar os dois serviços e ler o log **sem depender de você** | resposta da §6: **quem opera é o próprio responsável** |

### Fase B — produção (depois que A passar)

Mesma lista, com quatro diferenças:

| # | Muda o quê | Para quê |
|---|---|---|
| B1 | VM `e2-standard-4` (4 vCPU, 16 GB), disco **200 GB SSD** | worker com concorrência real (M2) + Chromium + pico de extração |
| B2 | Cloud SQL com **mais 1 vCPU** e retenção de backup de **30 dias** | M8: cópia diária fora da máquina, retida 30 dias |
| B3 | Domínio definitivo (ex.: `revisao.revvo.com.br`) | — |
| B4 | **Uma restauração completa executada e cronometrada**, com o número anotado | M8/M13. "Quanto tempo leva para voltar" é a pergunta do pior dia, e ela nunca foi respondida aqui |

**Região recomendada: `southamerica-east1` (São Paulo)** — o sistema processa conteúdo de
cliente, e manter o dado no Brasil simplifica a conversa de LGPD. O trade-off é honesto:
São Paulo custa mais que `us-central1`. Se a diretoria preferir o custo menor, é decisão
de negócio, não impedimento técnico.

---

## 4. Variáveis que o deploy precisa definir

O sistema lê 58 variáveis e todas estão documentadas em `.env.example` (conferido por
verificação automática a cada push). Só estas mudam em relação ao padrão:

| Variável | Valor em produção | Quem fornece | Segredo? |
|---|---|---|---|
| `APP_ENV` | `homolog` ou `producao` | você | não |
| `SECRET_KEY` | 64 caracteres aleatórios, **um por ambiente** | você gera: `python -c "import secrets; print(secrets.token_urlsafe(64))"` | **sim** |
| `DATABASE_URL` | `postgresql+psycopg://usuario:senha@host:5432/scorm_review` | você | **sim** |
| `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | `redis://localhost:6379/0` | você | não |
| `SCORM_TEMP_DIR` | caminho no disco de dados (ex.: `/var/lib/revvo/uploads`) | você | não |
| `RETENCAO_RELATORIO_HORAS` | **24** (máximo aceito: 48) | já decidido | não |
| `ANTHROPIC_API_KEY` | chave da conta da Revvo | **Igor** | **sim** |
| `IA_PRECOS_USD` | tabela de preços, em JSON de uma linha | **Igor** | não |
| `IA_TETO_USD_ANTHROPIC` | teto mensal (hoje US$ 50 em dev) | **Igor** | não |
| `RELEASE_ID` | tag ou commit do deploy | seu pipeline | não |

**A URL do banco tem uma pegadinha:** o driver é **psycopg v3**, então o prefixo é
`postgresql+psycopg://`. `postgresql+psycopg2://` **não** é intercambiável e falha no boot.

---

## 5. Sete detalhes que quebram o deploy — e não são óbvios

Esta é a parte que economiza um dia de trabalho. Todos vêm de código já escrito.

1. **O `uvicorn` precisa de `--proxy-headers`.** O sistema emite HSTS lendo o esquema da
   requisição (`scope["scheme"]`). Atrás de um proxy que termina TLS, o uvicorn vê `http`
   e **o HSTS não sai** — o critério de aceite do HTTPS falha sem nada parecer errado.
   Comando: `uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers
   --forwarded-allow-ips=<IP do proxy>`, com o proxy enviando `X-Forwarded-Proto`.
2. **O proxy precisa aceitar 1 GB de corpo.** `MAX_UPLOAD_BYTES=1073741824` é requisito de
   produto (RF-005), e o nginx recusa em **1 MB** por padrão: `client_max_body_size 1100m`,
   mais `proxy_read_timeout` e `proxy_send_timeout` folgados para o tempo de upload.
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
5. **Não reduza o `CELERY_VISIBILITY_TIMEOUT` (3 h).** O padrão do Celery é 1 h, e uma
   revisão legítima já levou ~55 min: abaixo do tempo real de tarefa, o broker reentrega a
   mesma revisão **em plena execução** e ela é paga duas vezes. A ordem é invariante e o
   sistema a verifica: `soft (2 h) < hard (2 h 10) < visibility (3 h)`.
6. **A migração roda UMA vez, antes de a instância nova receber tráfego** (M10):
   `alembic upgrade head`. Duas instâncias subindo juntas e migrando em paralelo é o
   cenário que corrompe banco. Existe `downgrade` para a última migração, e o procedimento
   da casa é testar `upgrade`/`downgrade`/`upgrade` **numa cópia** antes.
7. **Os uploads NÃO precisam de backup.** A retenção é de 24 h por decisão de produto —
   fazer backup de material de cliente que deveria ter sido apagado cria exposição, não
   segurança. **Backup é do banco**, via Cloud SQL.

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
| 9 | Upload de um arquivo perto de 1 GB | aceito, sem 413 do proxy |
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
| **Igor / Revvo** | acesso ao repositório privado; as chaves de IA e a tabela de preços; a decisão de domínio; a conta GCP e a aprovação de custo; o teste de aceite dos itens 8–10 |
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

**Ordem de grandeza, para pedir a conta certa — não é cotação.** A configuração da Fase A
(VM `e2-standard-2` + Cloud SQL `db-g1-small` + 100 GB SSD + IP estático) fica na casa de
**US$ 100–150/mês** em São Paulo, e menos em `us-central1`. Quem fecha o número é você, na
calculadora do GCP — preço de nuvem muda, e número desatualizado com cara de certo é pior
que número nenhum.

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
