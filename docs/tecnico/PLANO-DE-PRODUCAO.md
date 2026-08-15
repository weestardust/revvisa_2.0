# Plano de prontidão para produção

> Escrito em **2026-08-15** (Etapa 11), a pedido do responsável: *"em breve subirei o
> sistema para um banco na nuvem. Inclusive depois precisarei de um plano bem estruturado
> e do que é necessário para colocar em homologação e produção."*
>
> **Esta rodada planeja. Não migra nada.** Verificações rodadas antes: `testar_banco` (30),
> `testar_auth` (97), `testar_falhas` (121), `verificar_env` (3) — todas verdes.

## 1. O que existe hoje, medido

| Peça | Hoje | Pronto para produção? |
|---|---|---|
| API | `uvicorn app.main:app --reload`, numa janela de terminal | **não** — `--reload` reinicia a cada arquivo tocado e roda um processo supervisor extra |
| Worker | `celery --pool=solo`, em outra janela | **não** — `solo` processa **uma tarefa por vez**, e fechar a janela mata o worker |
| Banco | SQLite, 2,0 MB, arquivo local | **não** — escritor concorrente é o limite dele |
| Redis | local, **`aof_enabled: 0`** (sem append-only) | **não** — a fila mora só em memória + snapshot |
| Armazenamento | `C:\revvo-dados`, disco do notebook | **não** — 837 MB de curso de cliente sem réplica |
| HTTPS | não existe (`127.0.0.1`) | aceitável **só** enquanto for local |
| Segredos | `.env` em texto puro | **não** |
| Backup | 8 cópias no **mesmo disco**, manual | **não** — e restauração nunca testada |
| Liveness | `GET /health` existe, responde `{"status":"ok"}` | **parcial** — não olha banco nem Redis, e isso é deliberado |
| Readiness | **não existe** | **não** |
| Migrações | Alembic, cabeça única | ✅ o que está mais pronto |
| Retenção | 30 dias, `limpeza.py` **manual** | **não** |

## 2. Os três ambientes

| | Desenvolvimento | Homologação | Produção |
|---|---|---|---|
| Onde | notebook | servidor/nuvem | servidor/nuvem |
| Banco | SQLite | **PostgreSQL** (mesmo motor da produção) | PostgreSQL |
| Dados | fixtures e material real do responsável | **cópia anonimizada ou material próprio** — nunca curso de cliente real | real |
| Chaves de IA | as atuais | **chave própria, com teto baixo** (US$ 5) | chave de produção |
| `--reload` | sim | não | não |
| Quem acessa | responsável | equipe de conteúdo | equipe |

**A regra que evita o pior erro:** o `.env` do notebook **deixa de ser o de produção no
primeiro dia**, não no último. Dois ambientes lendo o mesmo arquivo de segredo é o jeito
mais rápido de um apagar o outro.

**Homologação com banco igual ao de produção não é purismo:** SQLite aceita em silêncio
coisas que o Postgres recusa (tipos frouxos, enum como texto, FK que só passou a valer em
2026-08-02 com o BD-1). Homologar em SQLite e produzir em Postgres é descobrir a diferença
com o cliente na frente.

## 3. As mudanças, uma a uma

Formato: **motivo · dependências · risco · critério de aceite · teste · rollback · esforço**.

---

### M1 — Tirar o `--reload` e supervisionar os processos

- **Motivo:** `--reload` existe para desenvolvimento; em produção ele reinicia a aplicação
  quando um arquivo muda (inclusive um upload gravado no lugar errado) e mantém um
  processo supervisor que ninguém monitora. E hoje **fechar a janela derruba o sistema**.
- **Dependências:** nenhuma.
- **Risco:** baixo. É trocar o comando de inicialização.
- **Critério de aceite:** API e worker sobem como **serviço**, reiniciam sozinhos após
  `kill -9` e após reboot da máquina; nenhuma janela de terminal precisa ficar aberta.
- **Teste:** matar o processo e conferir que volta em menos de 30 s; reiniciar a máquina e
  conferir que os dois sobem.
- **Rollback:** voltar aos `.bat`.
- **Esforço:** P — `systemd` no Linux, NSSM ou Serviço do Windows se ficar no Windows.

---

### M2 — Worker com concorrência real

- **Motivo:** `--pool=solo` processa **uma revisão por vez**. Duas pessoas enviando material
  ao mesmo tempo formam fila, e a segunda espera a primeira inteira (medido: 4,3 min por
  revisão de texto; com telas, ~15 min).
- **Dependências:** M1, e **Linux** (o `solo` é obrigatório no Windows por causa do modelo
  de processos).
- **Risco:** médio. Paralelismo real expõe corrida no acesso ao SQLite — some com o M3.
- **Critério de aceite:** duas revisões simultâneas terminam em tempo próximo ao de uma;
  nenhum apontamento duplicado; nenhum lote perdido.
- **Teste:** `testar_e2e` continua verde; dois uploads simultâneos em homologação.
- **Rollback:** voltar a `--pool=solo`.
- **Esforço:** P depois do M1.

---

### M3 — PostgreSQL

- **Motivo:** o limite do SQLite não é volume, é **escritor concorrente**. Com o worker
  paralelo (M2) e mais de uma pessoa triando, `database is locked` aparece. Além disso,
  homologar no mesmo motor da produção elimina uma classe inteira de surpresa.
- **Dependências:** driver — **nenhum instalado hoje** (`psycopg`, `psycopg2`, `asyncpg`, os
  três ausentes; já registrado no `requirements.txt` com o comando).
- **Risco:** **médio-alto**, e o detalhe que costuma morder: as migrações usam
  `render_as_batch` (contorno do `ALTER TABLE` limitado do SQLite). No Postgres isso é
  desnecessário e algumas migrações antigas podem se comportar diferente ao rodar do zero.
- **Critério de aceite:** `alembic upgrade head` do zero cria o esquema completo no
  Postgres; a suíte roda contra Postgres; `PRAGMA`-equivalentes de FK ativos por padrão
  (no Postgres, FK sempre valem — o BD-1 vira automático).
- **Teste:** subir um Postgres vazio, `upgrade head`, rodar `testar_banco`, `testar_e2e` e
  `testar_admin` apontando para ele; restaurar um dump e conferir contagens.
- **Rollback:** manter o SQLite como está até o corte; o `.env` alterna com uma linha
  (`DATABASE_URL`). **Não apagar o arquivo `.db` por pelo menos 30 dias depois do corte.**
- **Esforço:** M.

**Sobre "banco na nuvem" (o que você citou):** um Postgres gerenciado (RDS, Cloud SQL,
Neon, Supabase) resolve backup automático, réplica e atualização de versão — e traz três
coisas que precisam de decisão explícita: **latência** (cada consulta atravessa a internet;
o worker faz muitas), **custo mensal fixo** e **onde o dado fica** (região). Não é
"resolve o banco": é trocar operação por dependência de terceiro, o que costuma valer a
pena quando não há quem opere.

---

### M4 — Redis persistente

- **Motivo:** medido hoje: **`aof_enabled: 0`**. A fila do Celery e as batidas de progresso
  vivem em memória com snapshot periódico. Um restart perde tarefas **enfileiradas e ainda
  não pegas** — e a revisão fica em `Pendente` para sempre, que é exatamente o sintoma que
  o watchdog do ROB-4 aprendeu a avisar.
- **Dependências:** M1.
- **Risco:** baixo.
- **Critério de aceite:** reiniciar o Redis com tarefas na fila e vê-las processadas depois.
- **Teste:** enfileirar 3 revisões, `restart` do Redis, conferir que as 3 terminam.
- **Rollback:** desligar AOF.
- **Esforço:** P — `appendonly yes`.

---

### M5 — Armazenamento durável

- **Motivo:** 837 MB de curso de cliente num disco de notebook, sem réplica. E o histórico
  já mostrou o custo: **41 de 41 revisões perderam o material** quando ele morava na pasta
  temporária do Windows (OPS-7).
- **Dependências:** decisão de plataforma.
- **Risco:** médio — mudar caminho quebra `caminho_arquivo_temp` das revisões existentes.
- **Critério de aceite:** upload, geração de pacote e download funcionam com o volume novo;
  revisões antigas continuam acessíveis ou são declaradas como não migradas.
- **Teste:** `testar_e2e` com `SCORM_TEMP_DIR` apontando para o volume novo.
- **Rollback:** voltar a variável.
- **Esforço:** P (volume montado) a M (armazenamento de objetos, que exige mudar o código
  de leitura/escrita).

---

### M6 — HTTPS

- **Motivo:** hoje o tráfego não sai da máquina. **No minuto em que a URL deixar de ser
  `127.0.0.1`, TLS passa a ser obrigatório** — token de sessão e conteúdo de cliente
  trafegando em claro numa rede corporativa é exposição desnecessária.
- **Dependências:** domínio interno e certificado.
- **Risco:** baixo com proxy reverso (Caddy/nginx/Traefik) terminando TLS.
- **Critério de aceite:** `http://` redireciona para `https://`; HSTS aparece (o middleware
  do SEG-4 **já emite HSTS quando a requisição chega por HTTPS** — não há código a
  escrever).
- **Teste:** `testar_rotas` continua verde atrás do proxy; conferir os 4 cabeçalhos.
- **Rollback:** desligar o proxy.
- **Esforço:** P–M.

**Não use certificado autoassinado em homologação.** Ele treina as pessoas a clicar em
"avançar mesmo assim", que é o hábito exato que o HTTPS existe para não criar.

---

### M7 — Cofre de segredos

- **Motivo:** `.env` em texto puro, e o inventário achou **duas cópias com segredo válido**.
  Um `SECRET_KEY` vazado forja token de AdminGlobal sem senha e sem log.
- **Dependências:** plataforma escolhida.
- **Risco:** médio — segredo mal injetado derruba tudo no boot, e o erro aparece como
  "chave inválida", não como "faltou variável".
- **Critério de aceite:** nenhum segredo em arquivo no servidor; rotação testada **antes**
  do primeiro incidente.
- **Teste:** subir com o cofre, conferir `verificar`; rotacionar uma chave e ver o sistema
  continuar.
- **Rollback:** `.env` com permissão restrita, como hoje.
- **Esforço:** P (variáveis de ambiente do serviço) a M (Key Vault/Secrets Manager).

---

### M8 — Backup externo e **restauração testada**

- **Motivo:** hoje há 8 cópias **no mesmo disco** e **nenhuma restauração jamais testada**.
  Backup não restaurado é backup não verificado.
- **Dependências:** M3 (o procedimento muda com Postgres: `pg_dump`).
- **Risco:** baixo de fazer, **alto de não ter**.
- **Critério de aceite:** cópia diária **fora da máquina**, retida 30 dias, e **uma
  restauração completa executada e cronometrada** — com o número anotado, porque "quanto
  tempo leva para voltar" é a pergunta que se faz no pior dia.
- **Teste:** restaurar num banco vazio e conferir contagens (54 revisões, 2.230
  apontamentos) e `integrity_check`.
- **Rollback:** não se aplica.
- **Esforço:** P–M.

---

### M9 — Liveness e readiness

- **Motivo:** `GET /health` existe e responde `{"status":"ok"}` **sem olhar banco nem
  Redis** — e isso está certo para *liveness* (o processo respira). O que falta é
  *readiness*: "posso receber tráfego?" exige banco alcançável, Redis alcançável e **worker
  vivo**. Sem isso, um balanceador manda requisição para uma instância que aceita upload e
  nunca processa.
- **Dependências:** nenhuma.
- **Risco:** baixo — mas **readiness que consulta o banco a cada segundo vira carga**;
  precisa de cache curto.
- **Critério de aceite:** `/ready` devolve 503 quando o banco, o Redis ou o worker estão
  fora; `/health` continua respondendo mesmo assim.
- **Teste:** derrubar o Redis e conferir 503 em `/ready` e 200 em `/health`.
- **Rollback:** remover a rota.
- **Esforço:** P.

---

### M10 — Migrações e rollback no deploy

- **Motivo:** hoje a migração é manual. Em produção, deploy sem migração automática
  esquece; com migração automática e sem cuidado, duas instâncias sobem ao mesmo tempo e
  rodam `upgrade` em paralelo.
- **Dependências:** M3.
- **Risco:** **alto** — é o passo que corrompe banco quando dá errado.
- **Critério de aceite:** `upgrade` roda **uma vez**, antes das instâncias novas receberem
  tráfego; existe `downgrade` testado para a última migração.
- **Teste:** `upgrade`/`downgrade`/`upgrade` numa **cópia**, conferindo contagens — o
  procedimento que este projeto já usa desde o BD-1.
- **Rollback:** `alembic downgrade -1` + voltar a versão anterior da aplicação.
- **Esforço:** M.

---

### M11 — Capacidade, concorrência e disco

- **Motivo:** ninguém mediu quantas revisões simultâneas o sistema aguenta. O que se sabe:
  uma revisão de texto leva ~4,3 min e consome ~50 mil tokens de entrada; com telas, ~15
  min; o paralelismo de IA é 6 chamadas; e o disco encheu uma vez.
- **Critério de aceite:** número declarado de revisões simultâneas suportadas, e alerta de
  disco em 80%.
- **Teste:** teste de carga em homologação com 5 uploads simultâneos.
- **Esforço:** M.

---

### M12 — Retenção executada

- **Motivo:** a promessa é 30 dias; o executor é manual. E hoje sabemos que ele **tinha um
  defeito destrutivo** (apagaria capturas de revisões vivas), corrigido em 2026-08-15 com
  teste.
- **Dependências:** nenhuma.
- **Risco:** médio — é o único processo automático que **apaga material de cliente**.
- **Critério de aceite:** roda diariamente, registra o que apagou, e **uma semana em modo
  relatório antes de aplicar**.
- **Teste:** `testar_limpeza` (26 verificações, na CI).
- **Rollback:** desagendar.
- **Esforço:** P.

**Regra de retenção proposta para produção** — mais curta que hoje, e derivada da sua
observação: **o material original sai quando o pacote revisado for baixado, ou em 15 dias,
o que vier primeiro.** O relatório (apontamentos no banco) fica os 30 dias. Isso reduz o
volume e a exposição, mantendo o que o revisor consulta.

---

### M13 — Recuperação de desastre

- **Motivo:** não existe procedimento escrito para "a máquina morreu".
- **Critério de aceite:** documento de uma página respondendo: onde está o backup, como
  restaurar, quanto tempo leva, quem avisa o cliente, e o que se perde no pior caso.
- **Esforço:** P — mas depende de M8 estar pronto e testado.

## 4. Ordem recomendada

| Fase | Itens | Por quê |
|---|---|---|
| **0 — agora, sem servidor** | M12 (retenção), M8 parcial (cópia fora da máquina), M9 (readiness) | não dependem de plataforma e reduzem risco hoje |
| **1 — montar homologação** | M1, M4, M3, M5 | a ordem importa: supervisão antes de concorrência, banco antes de armazenamento |
| **2 — endurecer** | M6, M7, M10 | HTTPS e segredos antes de qualquer acesso de terceiros |
| **3 — operar** | M2, M11, M8 completo, M13 | concorrência só depois de Postgres; DR só depois de backup testado |

## 5. Sobre "Docker resolve" — e por que não resolve sozinho

Container empacota a aplicação. Ele **não** resolve, e cada um destes exige decisão própria:

- **persistência** — container é efêmero por natureza. O banco, os uploads e o Redis
  precisam de volume nomeado ou serviço gerenciado. Subir tudo em container sem volume é
  perder os dados no primeiro `docker compose down`;
- **segurança** — imagem com `.env` embutido vaza segredo para quem puxar a imagem;
- **operação** — quem reinicia quando cai, quem olha o log, quem aplica atualização de
  segurança da imagem base;
- **restauração** — `docker compose up` não traz seus dados de volta;
- **o navegador** — o renderizador e a acessibilidade dependem de **Edge/Chromium instalado
  no sistema**. Numa imagem Linux isso significa acrescentar o Chromium e lidar com
  `--no-sandbox`, que remove isolamento real — e este navegador abre conteúdo de cliente.

O mesmo vale para "nuvem" e "Postgres gerenciado": são boas escolhas que **trocam trabalho
de operação por dependência e custo mensal**, e nenhuma delas responde sozinha às perguntas
de backup, segredo e restauração.

## 6. As quatro perguntas que decidem o tamanho de tudo

Já estavam na §6c do plano de evolução e continuam sem resposta:

1. **fica na rede da Revvo ou exposto na internet?** — exposto: HTTPS obrigatório, SSO sobe
   de prioridade, rate limit em mais rotas;
2. **quantas pessoas usam ao mesmo tempo?** — mais de duas: Postgres deixa de ser opcional;
3. **por quanto tempo o conteúdo de cliente fica no servidor?** — contrato exigindo
   criptografia em repouso muda o requisito de disco;
4. **quem opera quando falhar?** — se não for você, o guia de operação (DOC-3) passa de
   "bom ter" a pré-requisito.
