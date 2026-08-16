# Adendo v4.2 — Fase 0b: a operação parou de depender de alguém lembrar

> **Data: 2026-08-16.** Continuação da [v4.1](REQUISITOS-v4.1.md), na ordem do
> plano de produção: **Fase 0b = M12 (retenção agendada) + M8 parcial (cópia
> fora da máquina) + M9 (readiness)**. Mesmo método das seis fatias
> anteriores: diagnóstico no código antes de mexer, mutação
> aplicada/rodada/revertida, suíte completa verde antes de cada push, CI
> conferida depois. **Zero migração, zero chamada de IA, `.env` intocado.**

## 1. M12 — Retenção executada (agendada, em modo relatório)

A promessa era 30 dias; o executor era manual — o inventário de dados (Etapa
9) achou 14 revisões sem prazo. Agora existem **duas tarefas diárias no
Agendador do Windows**, criadas por `python -m scripts.agendar --aplicar`
(idempotente: `schtasks /F`):

| Hora | Tarefa | Alvo |
|---|---|---|
| 03:00 | `Revvo - backup diario` | `backup-diario.bat` |
| 03:30 | `Revvo - limpeza diaria` | `limpeza-diaria.bat` |

- **O backup roda ANTES da limpeza, de propósito**: se um dia a limpeza
  apagar o que não devia, a cópia daquele mesmo dia já existe.
- **A trava central: a limpeza agendada nasce em MODO RELATÓRIO** — registra
  no log o que apagaria e não apaga nada. O critério de aceite do M12 exige
  "uma semana em modo relatório antes de aplicar", e ligar o modo destrutivo
  é decisão do responsável: `python -m scripts.agendar --aplicar
  --limpeza-aplicar`, quando ele decidir. Nem o `.bat` nem o agendador ligam
  o modo sozinhos — **cada um tem mutação provando isso**.
- **"Registra o que apagou" é metade do critério**: os alvos anexam a saída
  com carimbo de data em `C:\revvo-dados\logs\` (`limpeza.log`,
  `backup.log`) — tarefa das 3h da manhã só fala por log.
- **A §11 nova do `verificar.py`** acusa quando as tarefas sumirem
  (formatação, troca de usuário): tarefa agendada é exatamente o tipo de
  coisa que some sem barulho. Degrada com aviso fora do Windows.
- **Executado de verdade**: tarefas criadas nesta máquina, os dois `.bat`
  rodados uma vez, logs conferidos — limpeza em relatório (0 itens a apagar
  hoje), backup com cópia verificada. **Transparência**: nessa primeira
  execução, a retenção de 7 dias que o próprio `backup.py` tem desde o BD-3
  apagou 2 cópias automáticas antigas (03/08 e 06/08) — comportamento
  pré-existente e documentado do script, cópias manuais de migração
  intocadas (prefixo diferente).

## 2. M8 parcial — A cópia que sai da máquina

O risco, medido no plano: *"8 cópias no MESMO disco"* — disco que morre leva
o banco e os backups juntos. O `backup.py` ganhou a cópia externa para
`BACKUP_DIR_EXTERNO`, com três regras, cada uma com teste e mutação:

1. **A cópia externa é VERIFICADA NO DESTINO** (`integrity_check` +
   `foreign_key_check` na cópia que chegou, não na origem): HD com setor ruim
   ou rede que corta a transferência produzem arquivo com tamanho plausível e
   conteúdo quebrado — o backup que só falha no dia em que é usado. Cópia
   reprovada é removida; não fica com nome de backup.
2. **Falha da cópia externa é ALTA** (exit 1, visível no histórico da tarefa
   agendada), mas a cópia **local** daquela execução fica — uma cópia é
   melhor que nenhuma.
3. **Destino não configurado avisa, não finge**: sem a variável, o script diz
   a cada execução que o backup continua no mesmo disco do banco — "backup
   roda todo dia" não pode soar como "backup está fora da máquina".

A retenção externa usa a **mesma função** da local (nunca esvazia a pasta) —
duas políticas divergiriam em silêncio.

**O que fica pendente, e é decisão do responsável**: escolher o destino e
definir `BACKUP_DIR_EXTERNO` no `.env` (HD externo, pasta de rede — em OUTRO
disco). O mecanismo está pronto e testado; sem o destino, o M8 segue
*parcial* — e o script lembra disso diariamente no log.

## 3. M9 — Readiness: "posso receber tráfego?"

`GET /health` responde "o processo respira" sem olhar nada — certo para
liveness, e continua assim. O que faltava: **`GET /ready`**, que responde 503
quando **banco, Redis ou worker** estão fora — sem ele, um balanceador (ou o
próprio uso) manda upload para uma instância que aceita o arquivo e nunca o
processa.

- **A nota do plano foi conferida e caiu pela metade.** O enriquecimento de
  2026-08-15 dizia *"worker vivo deve reusar a batida que o `progresso.py` já
  grava — nenhuma sonda nova"*. A conferência no código mostrou o limite: a
  batida existente é **por revisão**, e um worker **ocioso** não escreve
  nada — pela batida por revisão, todo worker parado entre revisões seria
  dado como morto. A saída **estende o mesmo mecanismo** em vez de criar
  sonda ativa: uma **batida GLOBAL** (`worker:batida`), escrita por uma
  thread daemon do próprio worker a cada 30 s com TTL de 3× — worker morto
  deixa a chave expirar e o `/ready` acusa em ~2 intervalos, sem ninguém
  perguntar nada ao processo.
- **Cache curto com preço declarado** (`READY_CACHE_SEGUNDOS`, 5 s):
  readiness consultado a cada segundo viraria carga no banco — o check
  criaria o problema que mede. Em troca, uma queda demora até 5 s para
  aparecer, e isso está escrito no módulo e no `.env.example`.
- **O corpo do 503 diz QUAL dependência caiu** — um 503 mudo mandaria o
  operador procurar as três.
- **`/ready` fica FORA do OpenAPI** (`include_in_schema=False`), por duas
  decisões: é endpoint de infraestrutura, não API de produto (mesma razão da
  página inicial); e 503 é o **contrato** dele, enquanto a varredura sem-5xx
  do `testar_rotas` enumera pelo schema — o comportamento tem teste dedicado
  (§6 do `testar_ambiente`, com dublês das três dependências, porque o Redis
  real desta máquina deixaria o teste verde aqui e vermelho na CI).
- **`/health` continua 200 com tudo fora** — um supervisor que reiniciasse o
  processo por causa do Redis derrubaria uma instância saudável.

## 4. Achado de lado: 674 navegadores órfãos

Durante o gate do M12, o `testar_renderizador` falhou duas vezes com *"o
navegador encerrou sozinho ao iniciar"* (ConnectError no DevTools). A
investigação achou **674 processos `msedge.exe` headless órfãos**, todos com
perfil descartável `render_edge_*` — acumulados pelas execuções da suíte ao
longo dos dias, degradando a máquina até derrubar intermitentemente o
navegador NOVO. É a causa provável dos "timeouts transitórios" locais do
`testar_renderizador` que vinham sendo tratados como ruído de ambiente.

Foram encerrados **apenas** os processos do perfil de teste (conferido pela
linha de comando antes de matar — o Edge de navegação do responsável não usa
esse perfil); o `testar_renderizador` voltou a verde na execução seguinte.

**Atualização de 2026-08-16, horas depois: o conserto foi feito na mesma
data** (commit `5be152c`), quando o responsável relatou a perda de ~30 GB e a
investigação capturou a causa raiz em repro: o `msedge.exe` que o `Popen`
inicia é um **lançador** — sai com código 0 em segundos, entregando ao
processo-navegador real. O `terminate()` do `__exit__` nunca matou nada (o
`if poll() is None` via o lançador já morto e pulava), a família inteira
ficava viva segurando o perfil, e o `__enter__` tratava a saída do lançador
como "encerrou sozinho" — o falso "timeout transitório". Conserto em três
peças: `Browser.close` via CDP (o navegador derruba a própria família),
varredura por PERFIL no Windows (a única identidade que sobrevive ao
lançador morto) e `__enter__` que limpa antes de subir a exceção. §8 nova do
`testar_renderizador` (32 → 36), medindo por **delta** — a primeira versão
comparou com zero absoluto e acusou 173 processos herdados: a armadilha do
`testar_parecer`, pega na primeira execução. Duas mutações, duas acusadas.
Verificado: **zero** processos de teste vivos após a execução completa
(antes: ~170 por execução); **14,3 GB recuperados**.

## 5. Números e prova

| Métrica | Antes | Depois |
|---|---|---|
| `testar_ambiente` | 24 | **35** (§6 readiness) |
| `testar_operacao` | — | **26** (novo: M12 + M8 parcial) |
| Scripts na suíte | 33 | **35** |
| Mutações aplicadas/acusadas | 23/23 (v4.1) | **+8/8** (4 M12/M8, 4 M9) |
| Cobertura de linha | 84,7% | **84,7%** (piso 75%) |
| Tarefas no Agendador | 0 | **2** (backup 03:00, limpeza 03:30 em relatório) |

Mutações da fase: agendador ligando `--aplicar` por padrão; cópia externa sem
verificação no destino; falha externa silenciada em exit 0; `.bat` fixando
`--aplicar`; worker fora do quadro do `/ready`; cache removido; `/ready`
sempre 200; batida global sem TTL. **Todas acusadas com a causa impressa.**

## 6. M3.1 (mesmo dia, à tarde) — um Postgres virgem fica verde do zero

Com as respostas da §6 do plano (">2 usuários" → Postgres obrigatório), a
primeira fatia do M3 foi executada — **sem servidor nenhum**: o
`testar_postgres` novo sobe um **PostgreSQL 16 real embutido, em modo
usuário** (`pgserver`, sem instalação e sem admin), roda a cadeia INTEIRA de
migrações do zero e prova o esquema — **o mesmo caminho nesta máquina e na
CI**, para o teste não ficar verde só onde ninguém olha.

- **`native_enum=False` em tudo** (56 `sa.Enum` nas migrações + `_enum_col`
  do models): VARCHAR + CHECK nos dois motores. A alternativa (tipo nativo)
  quebrava exatamente onde o plano previu: as cinco migrações que recriam
  tabela para mudar enum não acrescentam rótulo a tipo nativo.
- **`recreate="always"` virou desvio de dialeto**: no SQLite continua o
  batch-recreate histórico; no Postgres, recriar tabela morre em
  `DependentObjectsStillExist` (FKs dependentes — **visto ao vivo** no
  primeiro `upgrade head`), então lá a troca de enum é DDL direto no CHECK,
  que carrega o nome do próprio enum.
- **Driver decidido e alinhado: psycopg v3** (`postgresql+psycopg://`) — os
  três lugares que divergiam (requirements, `.env.example`, `database.py`)
  dizem a mesma coisa, e o driver virou dependência real.
- **Dois defeitos reais capturados na primeira execução contra o motor de
  produção** — o motivo de o teste existir:
  1. o `recreate="always"` derrubando `usuarios` com FKs dependentes (a
     falha prevista pelo plano, agora com stack trace);
  2. **o `_reivindicar` do M15 reivindicava DUAS vezes no Postgres**: o
     psycopg3 devolve `rowcount = -1` para `INSERT..FROM SELECT`, e
     `bool(-1)` é `True` — o reconciliador enfileiraria em dobro, a corrida
     exata que o INSERT atômico existe para impedir. No SQLite o rowcount
     era 1/0 e escondia o defeito. Consertado com `RETURNING` (determinístico
     nos dois motores), e o `testar_falhas` §12 continua verde no SQLite.
- **O que o script prova** (11 verificações): cadeia inteira de migrações do
  zero; as 14 tabelas; **todos os 24 valores de `AcaoAuditoria` e os 10 de
  `StatusRevisao` graváveis** (a falha prevista: 15 valores fora do CHECK);
  FK e CHECK valendo; os 3 índices parciais (`postgresql_where`); e **M17 e
  M15 rodando no motor de produção** (rowcount do UPDATE condicional e
  atomicidade do INSERT condicional).
- **Três mutações, três acusadas** — e uma delas repetiu a lição da v4.1 em
  cima do teste novo: a primeira versão da seção de enums morria em
  traceback mudo; ganhou o `except` que diz QUAL valor o CHECK recusou. E a
  mutação no penúltimo elo da cadeia (77b) ficou **verde por motivo
  legítimo**: as trocas posteriores recriam o CHECK completo e curam o
  esquema final — o alvo justo é o último elo (c660), e isso está anotado no
  próprio teste da rodada.
- **Fica para o M3.2**: a suíte de comportamento (e2e, admin) rodando contra
  Postgres, e o corte real do banco (com backup/`pg_dump`, M8/M10).

## 6b. M3.2 e a retenção em horas (mesmo dia, fim da tarde)

**M3.2 — as suítes de comportamento no outro motor.** O M3.1 provou o
esquema; faltava a pergunta seguinte: *o sistema se comporta igual lá?* O
`testar_postgres_suite` (novo) roda **`testar_e2e` inteiro (127
verificações — inclusive os dez fios concorrentes do M14) e `testar_admin`
inteiro (212)** contra um PostgreSQL 16 real, cada um num banco
**recém-criado** (`DROP/CREATE DATABASE` por script — resto de execução
anterior mudaria o resultado). Os dois scripts ganharam a variável
`TESTE_DATABASE_URL`: com ela, trocam o sqlite pelo banco recebido; sem ela,
nada muda — **é a mesma suíte, byte a byte, noutro motor**.

- **Resultado da primeira execução: as duas suítes passam inteiras.** O
  investimento anterior em portabilidade (índices com `postgresql_where`,
  escrita condicional por rowcount, nada de SQL cru) pagou — a única
  divergência real entre motores encontrada até aqui foi o `rowcount = -1`
  do M3.1, já consertada.
- **A testemunha é a parte que não é opcional**: o orquestrador confere que
  os dados **aterrissaram no Postgres** (`revisoes_scorm`/`usuarios` com
  linhas) — sem isso, um script que ignorasse a URL rodaria no sqlite de
  sempre e o "passa no Postgres" não provaria nada. As duas mutações da
  fatia (cada script ignorando a URL) são acusadas exatamente por ela.
- Mesmo desenho do M3.1: roda **nesta máquina e na CI** pelo mesmo caminho
  (`pgserver`); sem ele e sem `TESTE_POSTGRES_URL`, pula dizendo.
- **A CI ficou vermelha no primeiro push do M3.2, e o vermelho era o desenho
  funcionando**: o orquestrador trocava o banco na URL cortando no último
  `/` — funciona no Windows (pgserver fala TCP) e mutila a URL de **socket
  Unix** que o pgserver do Linux entrega (`?host=/tmp/...`). Quem acusou foi
  a própria testemunha, no primeiro push, com a causa legível no log.
  Conserto pelo parser de URL do SQLAlchemy (provado contra as duas formas
  antes do push), com `render_as_string(hide_password=False)` — `str(URL)`
  mascara a senha com `***`, e o subprocesso a receberia como senha literal.
  Commit `a780843`, CI verde em seguida.

**Retenção em horas** — o trabalho que a resposta 3 da §6 criou ("24 h em
produção, máx 48 h"): a retenção contava em DIAS, e 24 h não se escreve
nisso. `RETENCAO_RELATORIO_HORAS` (nova, precedência sobre a antiga; a
antiga segue valendo sozinha — quebrar quem configurou dias seria regressão
grátis; vazia não vira 0 h de retenção) e o carimbo de `data_expiracao`
passou a contar horas. O dev continua nos 30 dias (720 h) por padrão — as
baselines dependem do material histórico; **produção nasce com
`RETENCAO_RELATORIO_HORAS=24` no `.env` de lá**. Testes: seção 6 do
`testar_limpeza` (precedência, 26 → 30) e o delta do carimbo no `testar_e2e`
(126 → 127). Quatro mutações da dupla M3.2+retenção, todas acusadas.

## 7. O que fica aberto

- ~~**`BACKUP_DIR_EXTERNO`**~~ **definido no mesmo dia** (decisão do
  responsável: `D:\backups-revvo`, HD USB físico separado) — primeira cópia
  externa gravada e verificada. De carona, o defeito: `backup.py` é
  standalone e nunca lia o `.env`; passou a carregar. A restauração
  cronometrada continua sendo o critério final do M8.
- ~~**Ligar a limpeza (`--aplicar`)**~~ **ligada no mesmo dia, por
  autorização explícita do responsável** (antes da semana de relatórios —
  decisão dele; o relatório do dia mostrava 0 itens).
- **Renderizador órfão** (§4): ~~pendência~~ **consertado em 2026-08-16**
  (commit `5be152c`) — ver a atualização na própria §4.
- **M4 (Redis persistente), adiantado da Fase 1 em 2026-08-16**: AOF
  **ligado em runtime** (`CONFIG SET appendonly yes`, `aof_enabled: 1`,
  escritas ok) no Memurai 7.2.5 desta máquina. O `CONFIG REWRITE` falhou e a
  edição direta do `memurai.conf` exige admin — **persistir a config é passo
  do responsável** (uma linha, em PowerShell admin); sem isso, um restart do
  serviço volta ao `no`. O `verificar.py` §1 passou a AVISAR quando o AOF
  aparecer desligado. O teste completo do critério (fila sobrevivendo a
  restart) fica para depois da persistência.
- **`Concluido Parcial` → `Concluido` após aplicar** (v4.0): **decidido em
  2026-08-16 — opção B do responsável, parcial continua parcial.** Gerar o
  pacote não muda quanto do material foi revisado, e o `Concluido` de antes
  apagava exatamente essa marca ("ausência de marca = cobertura total", a
  família de leitura mais cara do projeto). O terminal de ORIGEM viaja como
  argumento da tarefa de aplicação — o M14 já apagou o status de origem da
  tabela na reivindicação, e o redelivery do Celery reentrega a mesma
  mensagem com os mesmos argumentos, então a informação sobrevive a crash de
  worker sem coluna nova (zero migração). O download não depende do status
  (`pacote_pronto` = arquivo em disco), conferido antes de mexer. §9 nova do
  `testar_e2e` (120 → 126) com a tarefa REAL em processo; 1 mutação acusada.
- **Fase 0 completa (0a + 0b).** Próximo pela ordem do plano: **Fase 1**
  (M1 supervisão, M4 Redis persistente, M3 Postgres, M5 armazenamento) — já
  com dependência de plataforma; e a **trilha linguística** (PRO-3/Etapa 8)
  segue disponível em sessão própria, com gasto autorizado.
