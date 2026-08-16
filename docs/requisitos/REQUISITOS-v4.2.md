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

## 6. O que fica aberto

- **`BACKUP_DIR_EXTERNO`**: mecanismo pronto; o destino é decisão do
  responsável (M8 completa quando definido — e uma restauração cronometrada
  continua sendo o critério final do M8).
- **Ligar a limpeza (`--aplicar`)**: depois da semana de relatórios em
  `C:\revvo-dados\logs\limpeza.log`, com o comando registrado na §1.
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
