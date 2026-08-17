# Plano de prontidão para produção

> Escrito em **2026-08-15** (Etapa 11), a pedido do responsável: *"em breve subirei o
> sistema para um banco na nuvem. Inclusive depois precisarei de um plano bem estruturado
> e do que é necessário para colocar em homologação e produção."*
>
> **Esta rodada planeja. Não migra nada.** Verificações rodadas antes: `testar_banco` (30),
> `testar_auth` (97), `testar_falhas` (121), `verificar_env` (3) — todas verdes.

> **Atualizado em 2026-08-15 (rodada seguinte à escrita):** fusão dos itens de uma
> auditoria externa, **com cada alegação conferida no código antes de entrar** — uma
> confirmada inteira (virou o M14), quatro parciais e duas falsas nas consequências.
> O que a auditoria alegou e o código desmentiu fica registrado **dentro do item
> correspondente**, para este plano nunca mandar consertar o que já existe: o
> delete-before-insert já protege `AjusteAplicado` e apontamentos contra duplicação
> (achados W.1/W.3), o worker não grava auditoria, os dois uploads já marcam `Falha`
> e devolvem 503 quando o enfileiramento falha, e **outbox transacional foi recusado
> por desproporção à escala atual** (o M15 é um reconciliador). Itens novos:
> **M14–M20**. Enriquecidos: **M3, M8, M9**. A ordem da §4 foi refeita.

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

### M3 — PostgreSQL (🟡 FATIA 1 FEITA em 2026-08-16)

> **M3.1 executado (v4.2 §6):** driver decidido e instalado (psycopg v3,
> URLs alinhadas nos três lugares); `native_enum=False` em todas as
> migrações e no modelo (VARCHAR + CHECK nos dois motores); as cinco
> migrações de enum ganharam desvio de dialeto (no Postgres, troca de CHECK
> por DDL direto — recriar tabela morre nas FKs dependentes, visto ao vivo);
> e o `testar_postgres` roda a cadeia inteira contra um PostgreSQL 16 real
> (embutido, mesmo caminho local e CI). Capturou e consertou o
> `rowcount = -1` do psycopg no reconciliador (M15).
>
> **M3.2 também FEITA (mesmo dia):** `testar_e2e` (127) e `testar_admin`
> (212) rodam INTEIROS contra o Postgres a cada push, cada um num banco
> recém-criado, com testemunha de que os dados aterrissaram lá
> (`testar_postgres_suite`). As duas suítes passaram de primeira. **Falta
> (corte):** backup `pg_dump` (M8), migração dos dados e o corte real com
> M10 — depende do Cloud SQL existir (decisão de plataforma da §6).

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

**Conferido no código em 2026-08-15, para o corte não descobrir na hora:**

- **o ORM já é portável** — `database.py` lê `DATABASE_URL` do ambiente, o listener de
  PRAGMA é guardado por `isinstance` (vira no-op no Postgres), o `render_as_batch` do
  `alembic/env.py` é **condicionado ao dialeto**, e todos os índices parciais já trazem
  `sqlite_where` **e** `postgresql_where`. A portabilidade do ORM **não elimina** os
  três problemas abaixo — eles moram nas migrações, no backup e nos testes;
- **cinco migrações usam `recreate="always"` para mudar enum** (`c0a844379d17`,
  `d3cbc6e0a5ed`, `77b8955661a3`, `8f2c1a4b7d90`, `c660e12d3a5c`). No SQLite isso troca
  o CHECK; no Postgres o enum é **tipo nativo**, e recriar a tabela não acrescenta
  rótulo ao tipo — num Postgres virgem, `upgrade head` ou falha ou entrega um esquema em
  que 15 valores de `AcaoAuditoria` (as 14 ações do P1.6 mais `guia.enviar`) **não
  existem no tipo**, e a auditoria falha na primeira gravação. Duas saídas mapeadas, a
  decidir **antes** de qualquer corte: `ALTER TYPE ... ADD VALUE` por dialeto nessas
  cinco, ou `native_enum=False` em `models.py` (VARCHAR + CHECK — uma linha, abrindo mão
  do tipo nativo que a docstring do modelo cita como garantia);
- **o driver diverge entre três lugares**: o `requirements.txt` recomenda psycopg3
  (`postgresql+psycopg://`) e o `.env.example`/`database.py` exemplificam psycopg2
  (`postgresql+psycopg2://`). Escolher **um** e alinhar os três — a URL não é
  intercambiável;
- **a suíte certificaria o banco errado**: 16 scripts de teste fixam `sqlite://` e a CI
  não tem serviço Postgres (medido em 2026-08-15). Sem parametrizar a URL desses scripts
  e acrescentar o serviço na CI, a migração fica sem rede **exatamente onde os dois
  bancos divergem** (enum, CHECK, FK, `ILIKE`, `with_for_update` — que no SQLite é
  ignorado em silêncio e no Postgres passa a travar de verdade).

**Sobre "banco na nuvem" (o que você citou):** um Postgres gerenciado (RDS, Cloud SQL,
Neon, Supabase) resolve backup automático, réplica e atualização de versão — e traz três
coisas que precisam de decisão explícita: **latência** (cada consulta atravessa a internet;
o worker faz muitas), **custo mensal fixo** e **onde o dado fica** (região). Não é
"resolve o banco": é trocar operação por dependência de terceiro, o que costuma valer a
pena quando não há quem opere.

---

### M4 — Redis persistente (✅ FEITO em 2026-08-16)

> AOF ligado em runtime E persistido: o responsável editou o `memurai.conf`
> (`appendonly yes`, admin) no fim do dia, e o runtime foi religado em
> seguida (`aof_enabled: 1`, escritas ok) — a conferência pegou o runtime em
> 0 porque o serviço havia reiniciado com a conf antiga, o caso exato que a
> persistência fecha. O `verificar.py` §1 segue vigiando (avisa se o AOF
> aparecer desligado). O ensaio completo de fila-sobrevive-restart fica para
> a homologação, com o Redis da VM.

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

### M8 — Backup externo e **restauração testada** (🟡 PARCIAL em 2026-08-16)

> **Parcial executado em 2026-08-16 (v4.2):** `backup.py` ganhou a cópia
> externa para `BACKUP_DIR_EXTERNO`, VERIFICADA no destino, com falha alta e
> aviso diário quando o destino não está definido; agendado junto do M12.
> **Pendente do responsável:** escolher o destino (outro disco) e definir a
> variável no `.env`. A restauração completa cronometrada continua sendo o
> critério final deste item — entra com o M3 (Postgres/`pg_dump`).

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

**Nota de 2026-08-15:** o `backup.py` atual **recusa URL não-SQLite por desenho** (a
mensagem manda usar `pg_dump`) e usa `sqlite3.Connection.backup()` + PRAGMAs. O
substituto para Postgres é **escrita nova, não adaptação** — entra no escopo do M3/M8,
não como surpresa do dia do corte.

---

### M9 — Liveness e readiness (✅ FEITO em 2026-08-16)

> **Executado em 2026-08-16 (v4.2).** `GET /ready` responde 503 dizendo QUAL
> dependência caiu (banco, Redis, worker), com cache curto; `/health` segue
> liveness puro. A nota de "reusar a batida" caiu pela metade na conferência:
> a batida por revisão não atesta worker OCIOSO — nasceu a batida GLOBAL
> (thread do worker, 30 s, TTL 3×), extensão do mesmo mecanismo do
> `progresso.py`. `/ready` fora do OpenAPI por decisão (503 é o contrato
> dele; a varredura sem-5xx enumera pelo schema). §6 do `testar_ambiente`,
> 4 mutações acusadas.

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

**Enriquecido em 2026-08-15:** "worker vivo" deve **reusar a batida** que o
`progresso.py` já grava — nenhuma sonda nova —, e o `/ready` responde do cache curto.
As duas decisões saem de graça do que existe.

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

### M12 — Retenção executada (✅ AGENDADA em 2026-08-16, em modo relatório)

> **Executado em 2026-08-16 (v4.2):** tarefa diária `Revvo - limpeza diaria`
> (03:30) no Agendador do Windows, **em modo relatório** — registra em
> `C:\revvo-dados\logs\limpeza.log` o que apagaria. Depois da semana de
> relatórios, ligar o modo real é decisão do responsável:
> `python -m scripts.agendar --aplicar --limpeza-aplicar`. A §11 do
> `verificar.py` acusa se as tarefas sumirem. `testar_operacao` (26
> verificações, na CI), 4 mutações acusadas.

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

---

### M14 — Aplicação única e transição atômica (novo, 2026-08-15 — ✅ FEITO na mesma noite)

> **Executado em 2026-08-15:** as três proteções abaixo estão no código, com a
> §8 do `testar_e2e` como trava (120 verificações no script; dez pedidos
> concorrentes com threads de verdade). Prova por mutação: com o M14 inteiro
> revertido, as seções 1–7 ficam verdes e só a §8 acusa (6 falhas). Detalhes e
> o tropeço do arnês na [v4.0](../requisitos/REQUISITOS-v4.0.md).

- **Motivo:** conferido no código — `POST /revisoes/{id}/aplicar` lê, checa e enfileira
  **sem nunca escrever estado**; quem grava `APLICANDO_AJUSTES` é o worker, depois do
  `.delay()`. O 409 só protege contra a requisição que chega **depois** dessa gravação;
  na janela, duas requisições geram duas tarefas que trabalham na **mesma pasta fixa**
  (`aplicar_{id}`) e ambas chamam `limpar_pasta` — **uma apaga o trabalho da outra**. E
  `aplicar_ajustes_task` não tem a guarda de redelivery que `processar_scorm_task`
  ganhou no W.1.
- **O que a auditoria alegou e o código desmente** (registrado para ninguém "consertar"
  de novo): redelivery **não** duplica `AjusteAplicado` nem apontamentos — o
  delete-before-insert é deliberado (W.1/W.3) — e o worker **não grava auditoria**. O
  furo é a corrida e a pasta compartilhada, não duplicação de linha.
- **Dependências:** nenhuma.
- **Risco:** médio — a transição atômica tem de valer em SQLite **e** Postgres. O
  desenho é `UPDATE ... WHERE status IN (...)` conferindo linhas afetadas, **não** lock
  de leitura: `with_for_update` é ignorado em silêncio no SQLite, como o próprio código
  do limite de uploads documenta.
- **Critério de aceite:** dez requisições concorrentes de `aplicar` geram **uma** tarefa
  e nove 409; redelivery da tarefa de aplicação com revisão já concluída não regenera o
  pacote.
- **Teste:** seção nova no `testar_e2e` (ou script próprio) com requisições
  concorrentes; validado por mutação — remover a condição do UPDATE tem de deixar
  vermelho.
- **Rollback:** reverter o commit; nenhuma migração envolvida.
- **Esforço:** P–M.

---

### M15 — Reconciliador da publicação (novo, 2026-08-15 — ✅ FEITO na madrugada seguinte)

> **Executado em 2026-08-15 (commit `e730756`), depois do M17 como a ordem
> exigia.** `Pendente` órfã é re-enfileirada UMA vez (marcador atômico na
> auditoria — primeiro uso real do `REVISAO_REPROCESSAR`, órfão desde julho) e
> encerrada com causa se a retentativa não for consumida. Acionável pelo
> watchdog do `/status` e por `scripts/reconciliar.py` (modo relatório por
> padrão). Prova: §12 do `testar_falhas`, 3 mutações acusadas. Detalhes na
> [v4.1](../requisitos/REQUISITOS-v4.1.md).

- **Motivo:** a ordem é commit → `.delay()` nos três pontos que enfileiram. Os dois
  uploads **já tratam** a falha do `.delay()` — revisão vira `Falha`, arquivo removido,
  503 — o que a auditoria externa não viu e fica registrado aqui. O resíduo real: o
  processo web morrer **entre** o commit e a publicação deixa revisão `Pendente` sem
  tarefa, e o watchdog só roda quando alguém faz polling do `/status`.
- **Decisão registrada:** outbox transacional foi avaliado e **recusado por
  desproporção** — na escala atual, um reconciliador entrega a mesma garantia com um
  décimo do código.
- **Desenho:** varredura **idempotente** de revisões em estado não-terminal sem batida
  há mais de N minutos — re-enfileira **uma vez** ou encerra como `Falha` com a causa
  escrita. Idempotente **por estado** (a segunda passada não re-enfileira o que a
  primeira já tratou), acionável pelo caminho do watchdog existente e por comando
  operacional.
- **Dependências:** **M17** — sem a escrita condicional de status, o reconciliador pode
  brigar com um worker atrasado.
- **Critério de aceite:** matar o processo entre commit e publicação (simulado) → a
  revisão termina reconciliada; rodar o reconciliador duas vezes seguidas não duplica
  tarefa.
- **Teste:** dublê de fila (sem Redis real na CI); mutação na condição de idempotência.
- **Rollback:** desligar a varredura.
- **Esforço:** P.

---

### M16 — `visibility_timeout` e time limits explícitos (novo, 2026-08-15 — ✅ FEITO na madrugada seguinte)

> **Executado em 2026-08-15 (commit `43b91ed`).** soft 2 h < hard 2 h 10 <
> visibility 3 h, sobrescrevíveis por env e com a ordem travada por teste. O
> achado do diagnóstico: `SoftTimeLimitExceeded` seria ENGOLIDO como "lote
> perdido" pelo except largo — três handlers novos fazem o sinal subir e virar
> `Falha` com causa (via M17). No pool `solo` do Windows os time limits são
> inertes; valem no prefork (M1/M2). §13 do `testar_falhas`, 4 mutações
> acusadas. Detalhes na [v4.1](../requisitos/REQUISITOS-v4.1.md).

- **Motivo:** medido — `broker_transport_options` não é definido, então vale o padrão do
  transporte Redis: **3.600 s**. O projeto já registrou revisão legítima de ~55 min
  (a #43); tarefa que passe de 1 h é **reentregue pelo broker enquanto a primeira ainda
  roda** — com `task_acks_late=True`, esse é o caminho normal, e o consumo é somado duas
  vezes. A soma em redelivery é deliberada (as duas execuções gastaram dinheiro de
  verdade); o que este item ataca é a **ocorrência** do redelivery, não a contabilidade.
  `task_time_limit`/`soft_time_limit` também não existem (conferido em 2026-08-15).
- **Mudança:** `visibility_timeout` dimensionado acima da tarefa legítima mais longa
  (com folga, ex.: 3×); `soft_time_limit` e `time_limit` dimensionados
  **separadamente** — o soft permite gravar a causa e encerrar como `Falha` explicável;
  o hard é a rede contra processo pendurado.
- **Dependências:** config, nenhuma; o encerramento pelo soft precisa do **M17** para
  gravar estado sem regressão.
- **Critério de aceite:** tarefa longa **saudável** (simulada acima do limiar) termina
  **sem redelivery paralelo**; tarefa que estoura o soft grava causa e vira `Falha`,
  não silêncio.
- **Teste:** unidade sobre a config (valores presentes e coerentes: soft < hard <
  visibility) + dublê para o caminho do soft. A tarefa longa de verdade é ensaio de
  homologação, não de CI.
- **Rollback:** remover as chaves de config.
- **Esforço:** P.

---

### M17 — Estados terminais não regridem (novo, 2026-08-15 — ✅ FEITO na madrugada seguinte)

> **Executado em 2026-08-15 (commit `752095c`), primeiro da sequência porque
> M15 e M16 escrevem estado.** Ponto único de escrita condicional em
> `services/transicao.py` (terminal não regride; reafirmação idempotente
> permitida; conflito vira log); o checkpoint do worker relê o BANCO quando o
> Redis não tem o pedido — o Redis acelera, o banco decide. A reivindicação do
> M14 fica fora por desenho (é a única saída legítima de um terminal). §11 do
> `testar_falhas`, 5 mutações acusadas. Detalhes na
> [v4.1](../requisitos/REQUISITOS-v4.1.md).

- **Motivo:** conferido — `_atualizar_status` atribui e commita **sem olhar o estado
  atual**. Duas consequências reais, as duas medidas no código: o worker que termina
  depois de um cancelamento **sobrescreve a `Falha` com `Concluido`** (o sinal de
  cancelar vive só no Redis, com TTL de 6 h — o worker nunca relê o status do banco), e
  a `Falha` gravada pelo watchdog é igualmente sobrescrita por uma conclusão atrasada.
- **Mudança:** escrita condicional num ponto único — estado terminal **não regride**, e
  o conflito vira log, não exceção — e o worker passa a **reler o cancelamento de fonte
  durável**: o Redis acelera, o banco decide.
- **Dependências:** nenhuma. M15 e M16 dependem dele.
- **Critério de aceite:** cancelar + Redis reiniciado → a revisão permanece `Falha`
  mesmo com o worker concluindo depois; watchdog encerra → conclusão tardia não regride
  o status e o conflito aparece no log.
- **Teste:** seções novas no `testar_falhas` (o dublê de Redis já existe lá); mutação —
  remover a condição da escrita deixa vermelho.
- **Rollback:** reverter o commit.
- **Esforço:** P–M.

---

### M18 — Retentativa simétrica e causa na perda parcial (novo, 2026-08-15 — ✅ FEITO na madrugada seguinte)

> **Executado em 2026-08-15 (commit `3f710bd`).** A Anthropic ganhou o MESMO
> mecanismo do Gemini/OpenAI (`ErroTransienteIA` para 429/500/502/503/504,
> igualdade dos três conjuntos travada por teste; multiplicação com o retry do
> SDK aceita e documentada). E a causa dos lotes perdidos passou a persistir
> em `erro` TAMBÉM no `Concluido Parcial` — na mesma escrita condicional do
> status (M17) — e a aparecer no quadro de cobertura. §13 do `testar_ia`, §4c
> do `testar_falhas`, §6b do `testar_cobertura`; 4 mutações acusadas (duas
> melhoraram o teste antes de morrer). Detalhes na
> [v4.1](../requisitos/REQUISITOS-v4.1.md).

- **Motivo:** a retentativa por lote **existe** — 3 tentativas com backoff exponencial —
  outra alegação da auditoria que o código desmente pela metade. O que é real
  (conferido em 2026-08-15): ela é **assimétrica** — Gemini e OpenAI retentam
  429/500/502/503/504; na Anthropic esses status **não estão** em `ERROS_TRANSIENTES`
  (ficam por conta do retry interno do SDK e, esgotado ele, o lote morre de vez). E as
  causas por lote que o OBS-1 coleta são **descartadas na perda parcial** — só chegam à
  tela quando todos os lotes caem; num `Concluido Parcial` a causa morre no log.
- **Mudança:** incluir os status transientes da Anthropic no conjunto (coordenado com o
  retry do SDK, para não multiplicar esperas); persistir e exibir a causa dos lotes
  perdidos **também no parcial**.
- **Dependências:** nenhuma.
- **Critério de aceite:** dublê da Anthropic devolvendo 503 → lote retentado com
  backoff; revisão parcial mostra a causa de cada lote perdido.
- **Teste:** `testar_falhas` e `testar_ia` (dublês); mutação — tirar um status do
  conjunto deixa vermelho.
- **Rollback:** reverter o commit.
- **Esforço:** P.

---

### M19 — Validação de startup, ambiente explícito e `release_id` (novo, 2026-08-15 — ✅ FEITO na madrugada seguinte)

> **Executado em 2026-08-15.** `app/core/ambiente.py`: APP_ENV com a
> assimetria do MOD-1 aplicada três vezes (ausência = dev; valor errado recusa
> em qualquer ambiente; fora de dev falha alto com a lista INTEIRA de
> problemas). Valida na API (evento de startup) E no worker
> (`worker_process_init`) — o caso da SECRET_KEY efêmera divergente exige os
> dois. `/docs` fora de dev: FECHADO, não atrás de autenticação (decisão no
> código). `release=` em toda linha de log e o `req=` com o chamador que nunca
> teve (middleware ASGI). `testar_ambiente` novo (24 verificações, na CI e no
> `medir_cobertura`); 7 mutações acusadas. Detalhes na
> [v4.1](../requisitos/REQUISITOS-v4.1.md).

- **Motivo:** conferido — não há validação nenhuma no startup; `SECRET_KEY` ausente vira
  **chave efêmera por processo** com um `warnings.warn` — em produção, API e worker
  gerariam chaves **diferentes**, e todo token seria inválido entre processos, um
  sintoma incompreensível de fora; não existe noção de ambiente; `/docs`, `/redoc` e
  `/openapi.json` são públicos incondicionalmente; o log estruturado não carrega
  release, e o `req=` do envelope existe **sem nenhum chamador na API**.
- **Mudança:** `APP_ENV` (`dev`/`homolog`/`producao`). **Fora de dev, falha alto no
  boot:** `SECRET_KEY` ausente ou fraca, SQLite como banco, Redis/banco inalcançáveis,
  diretórios de trabalho não graváveis, modelo configurado sem preço (senão o freio do
  OPS-1 para de contar o gasto). **Em dev degrada com aviso** — validação de startup
  não pode impedir a máquina de desenvolvimento de subir; é a assimetria do MOD-1
  (ausência é estado legítimo, valor errado é engano que precisa aparecer). Mais:
  `release_id` (commit curto) no envelope do log, middleware que preenche o `req=`, e
  **decisão explícita** sobre `/docs` por ambiente — fora de dev, fechado ou atrás de
  autenticação.
- **Dependências:** nenhuma; o M7 (cofre) consome o `APP_ENV` depois.
- **Critério de aceite:** `APP_ENV=producao` + `SECRET_KEY` fraca → o processo **recusa
  subir** com mensagem clara; toda linha de log traz `release=`; `/docs` fora de dev
  não responde anônimo.
- **Teste:** script novo de custo zero que sobe a app com ambiente controlado — limpando
  e restaurando variáveis, como o `testar_parecer` faz; mutação por variável validada.
- **Rollback:** `APP_ENV=dev` (ou ausente) restaura o comportamento atual.
- **Esforço:** M.

---

### M20 — Avaliação documentada: token em `localStorage` × cookie `HttpOnly` (novo, 2026-08-15 — ✅ AVALIAÇÃO ESCRITA na madrugada seguinte)

> **Documento de decisão em
> [AVALIACAO-TOKEN-COOKIE.md](AVALIACAO-TOKEN-COOKIE.md)** (2026-08-15),
> nenhuma linha de código alterada — que é o critério de aceite. Proposta:
> migrar para cookie `HttpOnly`+`SameSite`+`Secure` **no marco do M6 (HTTPS)**,
> nem antes nem depois, com o plano de migração em cinco passos. A
> implementação depende de decisão do responsável.

- **Motivo:** o token JWT vive em `localStorage`, e o próprio `app.js` documenta desde a
  criação que o padrão de produção é cookie `HttpOnly`+`SameSite`. Migrar não é troca de
  lugar: o token deixa de ser legível por JS, o header `Authorization` morre, nasce a
  necessidade de proteção CSRF própria, e renovação/logout mudam de forma.
- **Entregável:** **decisão escrita, não código** — os dois desenhos com custo, o que
  muda em renovação/expiração/logout, e o plano de migração se aprovada. Implementação
  só com decisão do responsável.
- **Dependências:** M6 — cookie `Secure` sem HTTPS não faz sentido.
- **Critério de aceite:** documento de decisão datado; nenhuma linha de código muda
  nesta avaliação.
- **Esforço:** P.

## 4. Ordem recomendada (refeita em 2026-08-15, com os itens novos)

| Fase | Itens | Por quê |
|---|---|---|
| **0a — agora, sem servidor (código)** | **M14 → M17 → M15 → M16 → M18 → M19 — ✅ COMPLETA (2026-08-15)** | bloqueadores de concorrência e configuração; não dependem de plataforma. M17 veio antes de M15/M16 porque os dois **escrevem estado** e precisam da escrita condicional para não brigar com worker atrasado. O M20 (avaliação) também está escrito — implementação junto do M6, se aprovada |
| **0b — agora, sem servidor (operação)** | M12 (retenção), M8 parcial (cópia fora da máquina), M9 (readiness) — **✅ COMPLETA (2026-08-16)**, pendências do responsável: destino do `BACKUP_DIR_EXTERNO` e ligar a limpeza após a semana de relatórios | não dependem de plataforma e reduzem risco hoje |
| **1 — montar homologação** | M1, M4, M3, M5 | a ordem importa: supervisão antes de concorrência, banco antes de armazenamento |
| **2 — endurecer** | M6, M7, M10, M20 (avaliação) | HTTPS e segredos antes de qualquer acesso de terceiros |
| **3 — operar** | M2, M11, M8 completo, M13 | concorrência só depois de Postgres; DR só depois de backup testado |
| **4 — homologação privada** | primeira subida, tratada como homologação fechada | os achados da primeira semana entram como itens novos deste plano, não como correção improvisada |

**A trilha de qualidade linguística corre em paralelo e não é item deste plano.** O
PRO-3 (corrigir o v2 — recuperar `CV-02` e `TERM-01` primeiro; artigos, regência e
construção sintática depois — e remedir, ~US$ 2,30, já autorizado) e a Etapa 8 (três
provedores contra o gabarito, ~US$ 3–5, já autorizada) seguem as regras de método
registradas na v3.6/v3.7: mesma rodada, controle repetido, **uma variável por
candidato**, regressão de custo zero antes de qualquer chamada paga, estimativa e
autorização de custo antes da rodada real, e **promoção só fora da faixa de
variabilidade** — o v1 continua campeão até número em contrário. Mudança de prompt
**não pode ampliar** o que nasce auto-aplicável: a barreira é a política do APL-1, que
não confia no campo `objetivo` da IA. Sequência sugerida: depois do M18 e antes da
homologação privada, para a primeira subida estrear com o prompt decidido.

**✅ EXECUTADA em 2026-08-17, numa rodada só (US$ 4,72 de US$ 8 autorizados):**
o conserto do v2 entregou caso a caso (TERM-01 0/2→2/2, CV-02 recuperado) e a
promoção continua sem base (34,8% × 37,0%, dentro do ruído; o v2 variou 34,8
pontos entre duas execuções idênticas). Os três provedores medidos: anthropic
lidera e é o único 2/2 em Regra do Cliente; a OpenAI (1ª execução real) acha
construção sintática — zero absoluto de todos até aqui — mas produz objetivo
indevido, o que a desqualifica como principal. **O prompt decidido para a
primeira subida é o v1, com anthropic.** Decisões e tabelas na
[v4.3](../requisitos/REQUISITOS-v4.3.md).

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

## 6. As quatro perguntas que decidem o tamanho de tudo — RESPONDIDAS (2026-08-16)

Estavam na §6c do plano de evolução desde 2026-08-03; o responsável respondeu
em 2026-08-16, e cada resposta muda um pedaço do plano:

1. **fica na rede da Revvo ou exposto na internet?** → **"servidor da empresa,
   mas online"** — exposto. Consequências: **HTTPS (M6) é obrigatório desde o
   primeiro dia** da homologação; o M20 (cookie `HttpOnly`) ganha o gatilho
   que a avaliação previu; rate limit em mais rotas sobe de prioridade. A
   autenticação continua a própria do sistema (login/JWT), por decisão dele —
   SSO não exigido por ora.
2. **quantas pessoas usam ao mesmo tempo?** → **"mais do que 2"** — **M3
   (Postgres) e M2 (worker concorrente) deixam de ser opcionais** e passam à
   frente na prática: o SQLite e o pool `solo` não atendem o requisito.
3. **por quanto tempo o conteúdo de cliente fica no servidor?** → **24 h, com
   gordura máxima de 48 h** (decisão de produto: *"a ideia é que tudo seja
   feito na hora — revisou, conferiu, aprovou, gerou; se quiser rodar de novo
   depois, sobe outro arquivo"*). MUITO mais curto que os 30 dias atuais.
   Implementação: retenção **configurável por ambiente** — produção nasce com
   24 h para material e pacote; o dev desta máquina mantém 30 dias, porque as
   baselines de medição (v3.5/v3.6) dependem do material das revisões
   históricas. Item de trabalho: a retenção hoje é contada em DIAS
   (`RETENCAO_RELATORIO_DIAS`); 24 h exige granularidade de horas no
   `limpeza.py`/`tasks.py` — entra como fatia própria antes da homologação.
4. **quem opera quando falhar?** → **o próprio responsável.** O guia de
   operação (DOC-3) volta a ser "bom ter", não pré-requisito.

**5 (plataforma): "vai para o mesmo lugar do revvodesk — acho que Firebase."**
Registro do parecer técnico dado na hora: **Firebase não roda este sistema**.
Firebase Hosting serve páginas estáticas e Functions são processos curtos —
este sistema precisa de worker Python de longa duração (revisão legítima de
~55 min), Redis, Postgres, disco para uploads de até 1 GB e um
Chromium/Edge instalado para o renderizador. Nada disso cabe no modelo
Firebase. **Se a casa é Google, o caminho natural é o Google Cloud da mesma
conta**: uma **VM (Compute Engine)** rodando API + worker + Redis (M1 vira
systemd), **Cloud SQL (Postgres)** respondendo M3/M8 com backup gerenciado, e
o Chromium na VM para o renderizador (a §5 deste plano já anota o custo do
`--no-sandbox` em Linux). O Firebase pode continuar sendo o lugar do
revvodesk — são produtos com formatos diferentes, não uma escolha errada lá.
