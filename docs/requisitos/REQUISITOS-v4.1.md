# Adendo v4.1 — A trilha M15–M20 executada: o estado ganhou dono, a fila ganhou relógio, o boot ganhou porteiro

> **Data: 2026-08-15 (noite) a 2026-08-16 (madrugada).** Continuação direta da
> [v4.0](REQUISITOS-v4.0.md): o M14 havia sido executado na mesma noite da
> fusão da auditoria externa, e esta rodada executa **as cinco fatias
> restantes da Fase 0a, na ordem que o plano fixou** — M17 → M15 → M16 → M18
> → M19 — mais o M20, que é documento de decisão, não código. Cada fatia foi
> commitada sozinha, com a suíte completa verde antes do push e a CI conferida
> depois (verde nas cinco). Decisões e medições abaixo, fatia por fatia.
>
> **Nada aqui rodou com IA real, nenhuma migração de banco aconteceu e o
> `.env` não foi tocado** — só o `.env.example` ganhou as variáveis novas
> (OPS-6). Autorização do responsável: a sequência inteira, dada de uma vez;
> migração, exclusão, segredo e gasto continuariam exigindo pedido item a item
> e **nenhum dos quatro foi necessário**.

## 1. M17 — Estados terminais não regridem (commit `752095c`)

### O defeito, conferido antes de mexer

`_atualizar_status` **e mais quatro escritores** (o endpoint de cancelar, o
watchdog de abandono, os dois uploads e os handlers da tarefa de aplicação)
atribuíam `revisao.status` e commitavam **sem olhar o estado atual**. Duas
consequências reais, as duas alcançáveis por operação normal:

- **cancelar + Redis reiniciado = dinheiro gasto e cancelamento desfeito.** O
  pedido de cancelamento vive só no Redis (TTL de 6 h). Um restart o apaga; o
  worker nunca fica sabendo, termina a revisão e grava `Concluido` **por cima
  da `Falha`** que o endpoint escreveu — o usuário mandou parar, pagou até o
  fim e recebeu um "concluído" que desdiz o próprio cancelamento;
- **watchdog atropelado por conclusão atrasada** — e o simétrico: um watchdog
  que lê "em andamento", perde a corrida para o worker e grava `Falha` por
  cima de um `Concluido` legítimo.

### O desenho

- **`app/services/transicao.py` — o ponto ÚNICO de escrita de status.**
  UPDATE condicional conferindo linhas afetadas (a técnica que o M14 provou),
  porque `with_for_update` é ignorado em silêncio no SQLite e ler-antes-de-
  escrever deixa aberta exatamente a janela que se quer fechar. A regra:
  **terminal não regride; reafirmar o MESMO terminal é permitido** (é como o
  desfecho do cancelamento grava o motivo sobre a `Falha` que o endpoint já
  escreveu — sem apagar motivo que um watchdog tenha gravado antes, e essa
  preservação tem teste próprio); **o conflito vira log, não exceção** — quem
  perdeu a corrida não tem o que fazer além de saber que perdeu, e uma exceção
  derrubaria o `finally` de limpeza de quem chegou atrasado.
- **A reivindicação do M14 ficou FORA do ponto único, de propósito.** Ela é a
  única transição legítima *para fora* de um terminal (`Concluido` →
  `Aplicando Ajustes`, pedida pelo usuário), tem semântica própria (0 linhas
  = 409) e arnês próprio (§8 do `testar_e2e`, dez threads). Roteá-la pelo
  módulo não acrescentaria proteção — só acoplaria os dois desenhos.
- **O worker relê o cancelamento de fonte DURÁVEL.** O endpoint grava `Falha`
  no banco **antes** de avisar o Redis; o checkpoint de cada lote passou a
  consultar o banco quando o Redis não tem o pedido — **o Redis acelera, o
  banco decide**. Sessão própria e curta no checkpoint (ele roda dentro das
  threads do paralelismo de IA, e sessão compartilhada entre threads foi o
  defeito intermitente do arnês do M14). Banco indisponível **não** aborta —
  falha para False, como o Redis: abortar trabalho pago exige certeza.
- **Sincronização em memória por `set_committed_value`, não `expire()`.** A
  sessão do app não expira no commit (`expire_on_commit=False`) e o
  `synchronize_session=False` deixa o objeto para trás; `expire()` dispararia
  um lazy-load no próximo leitor — que pode ser **outra thread da mesma
  sessão** (os dez fios da §8). `set_committed_value` sincroniza sem marcar
  sujeira e sem emitir SQL.
- **Efeito colateral assumido:** redelivery de tarefa cuja revisão já está
  `Falha` deixa de reprocessar (o checkpoint aborta no primeiro passo). Antes,
  um worker que morresse depois do `_marcar_falha` e fosse reentregue rodava
  tudo de novo — pagando IA por uma revisão que o usuário já vê como morta.

### A prova

§11 nova do `testar_falhas` (121 → 144 verificações), incluindo a corrida do
watchdog reproduzida com **objeto desatualizado de propósito** (o UPDATE por
baixo do objeto deixa o atributo em memória para trás — que é exatamente o que
a corrida faz) e o endpoint de cancelar perdendo a corrida com **409 em vez de
regressão** — com o pedido órfão do Redis removido, senão ele abortaria um
reprocessamento futuro. **Cinco mutações, cinco acusadas**: UPDATE sem condição
(15 falhas), checkpoint sem a leitura do banco (1), watchdog por atribuição
direta (3), endpoint por atribuição direta (3), desfecho que sobrescreve motivo
alheio (1).

**A armadilha evitada antes do push, desta vez:** o checkpoint novo consulta
`tasks.SessionLocal`, e a §4d do `testar_falhas` chamava `_executar_lotes`
real com `revisao_id=1` **literal** — na primeira execução o checkpoint leu o
**banco real desta máquina**, onde a revisão 1 é terminal, e abortou o teste.
Na CI (sem banco) ficaria verde: é **a forma exata** do defeito que deixou a
CI vermelha por seis pushes (`testar_experimento_lote`, 2026-08-15). A §4d
ganhou dublê de sessão e revisão própria — o tropeço da família aconteceu, mas
foi pego na primeira execução local, não no sexto push.

## 2. M15 — Reconciliador da publicação (commit `e730756`)

### O resíduo real (a auditoria externa alegava mais; o código desmentiu)

A ordem nos três pontos que enfileiram é commit → `.delay()`, e os dois
uploads **já tratavam** o `.delay()` que falha. O que ninguém tratava: o
processo web morrer **entre** o commit e a publicação. A revisão fica
`Pendente` sem tarefa nenhuma, e o watchdog a encerrava aos 45 min mandando
*"envie o arquivo de novo"* — quando o arquivo está íntegro e só a mensagem da
fila se perdeu. **Outbox transacional foi avaliado e recusado por
desproporção** (decisão registrada no plano): na escala atual, um
reconciliador entrega a mesma garantia com um décimo do código.

### O desenho

- **`Pendente` órfã é RE-ENFILEIRADA uma única vez** — é o único estado em que
  nada foi gasto (a tarefa nunca chegou ao worker). `Revisando IA` travada já
  pagou lotes: para ela o encerramento do watchdog continua sendo o
  tratamento certo, e o teste trava que ela **nunca** é re-enfileirada.
- **O marcador é a primeira utilização real do
  `AcaoAuditoria.REVISAO_REPROCESSAR`** — no enum desde julho com zero
  chamadores (o achado FEAT-13 da v2.4). A auditoria é a memória durável:
  sobrevive a restart de Redis e de processo, e fica legível para quem
  investigar. Assinada por `sistema (reconciliador)` com `usuario_id` nulo —
  nenhuma pessoa agiu.
- **A reivindicação é atômica**: `INSERT ... SELECT ... WHERE NOT EXISTS`
  decidido por rowcount (a família do M14/M17). O marcador é escrito **antes**
  do `.delay()`, deliberadamente: morrer entre os dois produz uma `Falha`
  explicada na janela seguinte, nunca uma segunda tarefa — duas tarefas para a
  mesma revisão é a corrida de pasta compartilhada que o M14 fechou no
  `aplicar` e que o `processar` também tem (`extract_<id>`). *Caveat anotado
  para o M3/M2:* no Postgres em READ COMMITTED há janela teórica entre
  transações simultâneas; fechá-la exige índice único parcial. Depois do M17 o
  dano da janela é uma mensagem duplicada cujo segundo processamento morre no
  primeiro checkpoint — com worker único (hoje), serializado e inofensivo; com
  o M2 (concorrência real), revisitar.
- **A segunda janela decide pela IDADE DO MARCADOR, não pelo silêncio total**
  — senão o polling seguinte, 3 segundos depois da retentativa, encerraria a
  revisão que acabou de ganhar nova chance. Mutação própria prova isso.
- **Dois acionadores, uma implementação**: o ramo `Pendente` do watchdog do
  `/status` delega ao serviço; e `scripts/reconciliar.py` cobre a revisão que
  **ninguém** está olhando na tela (o watchdog só roda no polling). Modo
  relatório por padrão, `--aplicar` executa — a regra do `limpeza.py` (M12)
  para processo automático que mexe em estado. Primeira execução real, em modo
  relatório, no banco desta máquina: *"0 revisões em estado não-terminal"*.

### A prova

§12 nova do `testar_falhas` (144 → 155), **pela rota do `/status`** — o
critério de aceite do plano palavra a palavra: processo morto entre commit e
publicação termina reconciliado, e rodar duas vezes não duplica tarefa. Três
mutações, três acusadas: reivindicação sem `NOT EXISTS` (1), ramo `Pendente`
desligado (5), janela da retentativa removida (1).

**Mudança de comportamento visível:** a `Pendente` presa que antes virava
`Falha` aos 45 min agora é re-enfileirada em silêncio aos 45 e, se a
retentativa também não for consumida, vira `Falha` aos ~90 — com a causa
dizendo que a retentativa já aconteceu. Com o worker fora do ar, o desfecho
claro demora mais; em troca, worker que volte a subir **completa a revisão**
em vez de exigir novo upload.

## 3. M16 — `visibility_timeout` e time limits explícitos (commit `43b91ed`)

### Medido antes de mexer

`broker_transport_options` não era definido — valia o padrão do transporte
Redis, **3.600 s** de `visibility_timeout`. Com `task_acks_late=True`, tarefa
que passe de 1 h é **reentregue pelo broker enquanto a primeira ainda roda**,
e o projeto já registrou revisão legítima de ~55 min (a #43): a um fio.
`task_time_limit`/`soft_time_limit` também não existiam.

### O desenho

- Três números dimensionados **juntos**, com ordem invariante e teste que a
  trava: **soft (2 h) < hard (2 h 10) < visibility (3 h ≈ 3× a tarefa mais
  longa)**. Sobrescrevíveis por `CELERY_SOFT_TIME_LIMIT`, `CELERY_TIME_LIMIT`
  e `CELERY_VISIBILITY_TIMEOUT` (documentadas no `.env.example`). Incoerência
  vira **warning, não exceção**: o módulo é importado pela API, e derrubar
  boot por configuração é decisão do M19, por ambiente.
- **Limite declarado:** no pool `solo` do Windows (dev) os limites de tempo
  são **inertes**; valem no prefork do Linux (M1/M2). O `visibility_timeout`
  vale em qualquer pool — quem reentrega é o broker.

### O defeito que quase nasceu junto (achado no diagnóstico, não depois)

`SoftTimeLimitExceeded` dispara **dentro do que estiver rodando na thread
principal** — e o `except` largo de cada lote (que existe para um lote perdido
não descartar os outros) o **engoliria como "lote perdido"**: a revisão
continuaria até o limite hard matar o processo **sem causa gravada**. O aviso
de tempo viraria exatamente o silêncio que ele existe para evitar. Três
handlers: o sinal **sobe** nos dois pontos de lote (o lote 1 roda antes do
pool e os demais dentro — a lição da §4d, onde só o primeiro tinha cobertura)
e, no nível da tarefa, vira `Falha` com a causa escrita, via M17.

### A prova

§13 nova do `testar_falhas` (155 → 165), incluindo a tarefa **inteira** em
processo com a extração estourando o tempo — `Falha` com *"excedeu o tempo
máximo"*, não o genérico de erro inesperado. Quatro mutações, quatro acusadas:
soft engolido no pool (1), soft engolido no lote 1 (1), config removida (2),
handler da tarefa removido (1).

## 4. M18 — Retentativa simétrica e causa na perda parcial (commit `3f710bd`)

### As duas metades, conferidas no código

1. **A retentativa era assimétrica.** Gemini e OpenAI traduziam
   429/500/502/503/504 em `ErroTransienteIA` e a camada repetia o lote com
   backoff; a Anthropic **não** — esses status ficavam por conta do retry
   interno do SDK e, esgotado ele, o lote morria de vez. O mesmo pico de 503
   era repetido num provedor e definitivo no outro, sem ninguém ter escolhido
   isso. Agora a Anthropic usa o **mesmo mecanismo e o mesmo conjunto** dos
   outros dois — e o teste trava a igualdade dos três conjuntos, porque três
   listas divergem em silêncio. A multiplicação de esperas com o retry do SDK
   (2× por dentro, 3× por fora) é conhecida e **aceita**: é a que os erros de
   conexão já tinham, e o pior caso são 9 requisições baratas de resposta
   rápida. Status não transiente (400 de crédito, 401 de chave) segue subindo
   cru — repeti-lo pagaria três vezes pela mesma recusa.
2. **As causas por lote morriam no parcial.** O OBS-1 as coleta desde
   2026-08-06, mas elas só chegavam à tela quando **todos** os lotes caíam;
   num `Concluido Parcial` a causa vivia só no log do worker — e "parcial sem
   motivo" é primo do *"Concluído Parcial com zero apontamentos"*. Agora
   `_revisar_fragmentos` devolve também o texto da perda (contagem + primeira
   causa **classificada**), o worker o grava em `erro` **na mesma escrita
   condicional do status** (M17: transição recusada não grava nada), e o
   **quadro de cobertura** o exibe no parcial — derivado do que está gravado,
   como todo o resto de lá. A causa muda a decisão de quem lê: pico transiente
   que já passou pede re-envio; conta sem crédito vai repetir. `erro`
   preenchido num `Concluido` **inteiro** não ganha linha — seria inventar
   perda que não houve, e isso também tem teste.

### A prova — e a lição, que é a 11ª da mesma família

§13 nova do `testar_ia` (152 → 162), §4c ampliada do `testar_falhas`
(165 → 168), §6b nova do `testar_cobertura` (40 → 42). Quatro mutações, quatro
acusadas — **e duas delas melhoraram o teste antes de morrer**: tirar
`ErroTransienteIA` do conjunto e tirar um status da lista derrubavam o script
em **traceback antes das checagens seguintes** — vermelho só pelo exit code,
sem nenhuma linha dizendo o quê. Os dois ramos de `except` que faltavam foram
acrescentados e as mutações reaplicadas passaram a ser acusadas **com a causa
impressa**. A regra da casa ganhou um corolário: *mutação acusada por
traceback é mutação meio-acusada — o vermelho precisa explicar, senão o
próximo a ver a falha começa a investigação do zero.*

## 5. M19 — Ambiente explícito e validação de startup (commit desta rodada)

### O que não existia

Nenhuma validação no boot. O caso mais caro: `SECRET_KEY` ausente virava
**chave efêmera por processo** com um `warnings.warn` — em produção, API e
worker subiriam com chaves **diferentes** e todo token seria inválido entre
processos: *"login funciona, upload dá 401"*, um sintoma a quilômetros da
causa. Não havia noção de ambiente; `/docs`, `/redoc` e `/openapi.json` eram
públicos incondicionalmente; o `req=` do envelope de log existia **sem nenhum
chamador na API** (família FEAT-13); e nenhuma linha de log dizia **qual
versão** estava no ar.

### O desenho (`app/core/ambiente.py`)

- **`APP_ENV`** = `dev` (padrão quando ausente) | `homolog` | `producao`, com
  a assimetria do MOD-1 aplicada três vezes:
  - **ausência é estado legítimo** — sem `APP_ENV` é dev, e em dev a validação
    não impede a máquina de subir (nem roda checagem de conexão: cada timeout
    de 2 s, vezes os 30+ scripts que importam a app, viraria minutos de
    suíte). A CI é o caso de uso permanente do modo dev;
  - **valor errado aparece** — `APP_ENV=prod` (digitado errado) recusa o boot
    em qualquer ambiente, em vez de cair em dev por silêncio: cair em dev
    abriria o `/docs` e desligaria a validação exatamente na máquina que mais
    precisa dela;
  - **fora de dev, falha alto e com a lista INTEIRA** — SECRET_KEY
    ausente/fraca (mínimo 32 chars), banco SQLite, banco/Redis inalcançáveis,
    `SCORM_TEMP_DIR` não gravável, modelo configurado sem preço em
    `IA_PRECOS_USD` (senão o freio do OPS-1 para de contar o gasto). Reportar
    só o primeiro problema transformaria o boot num ciclo de
    tentativa-e-erro; a lista inteira tem mutação própria.
- **Onde valida:** a API no **evento de startup** (não no import — os scripts
  importam `app.main` às dezenas, e o uvicorn aborta o boot quando o evento
  levanta); o worker no sinal `worker_process_init`. Os **dois** processos,
  porque o caso da chave efêmera divergente só aparece quando ambos sobem.
- **`/docs` fora de dev: FECHADO, não atrás de autenticação** (decisão
  explícita, escrita no código): o `/openapi.json` descreve o contorno inteiro
  da API e é material de reconhecimento para quem nem senha tem; Swagger
  atrás de login exigiria rota própria com sessão — custo que não se paga por
  uma tela de desenvolvimento. Quem precisar dela em homologação roda cópia
  local com `APP_ENV=dev`.
- **`release=` em toda linha de log**: `RELEASE_ID` do ambiente (o deploy
  define) ou o commit curto do git como fallback; sem nenhum dos dois, o campo
  **não sai** — release vazio seria afirmação de versão que ninguém fez.
- **`req=` ganhou o chamador**: middleware ASGI puro (como o
  `CabecalhosDeSeguranca`, para não interferir no streaming) carimba um id por
  requisição HTTP via o `nova_requisicao()` que existia órfão desde a
  Etapa 12.

### A prova

`scripts/testar_ambiente.py`, novo (24 verificações), **na CI e no
`medir_cobertura`** — as duas listas, porque a lição de 2026-08-15 é
exatamente a lista à mão que diverge em silêncio. Testa inclusive o `/docs`
por subprocesso (a decisão é tomada na construção do app, e o processo da
suíte já importou em dev). **Sete mutações, sete acusadas**: valor
desconhecido aceito (2 falhas), checagem de SECRET_KEY removida (1), lista
cortada no primeiro problema (5), validação desligada fora de dev (1),
`release=` fora do formatador (2), middleware inerte (2), `/docs` sempre
aberto (1).

## 6. M20 — Avaliação documentada: `localStorage` × cookie `HttpOnly`

Documento de decisão em
[AVALIACAO-TOKEN-COOKIE.md](../tecnico/AVALIACAO-TOKEN-COOKIE.md) — **nenhuma
linha de código mudou**, que é o critério de aceite. O essencial:

- **os dois desenhos com custo**: cookie tira o token do alcance do JS (um
  XSS residual ainda age *em nome* do usuário na aba aberta — o que ele perde
  é levar o token para usar depois), mas mata o header `Authorization`, exige
  defesa CSRF própria, muda renovação (o cliente não consegue mais ler o
  `exp`) e logout (JS não apaga cookie `HttpOnly`; nasce um endpoint);
- **decisão proposta: migrar NO MARCO DO M6 (HTTPS)** — não antes (`Secure`
  sem HTTPS não faz sentido; o custo dominante é re-testar o portão de
  entrada de 97 verificações e seria pago duas vezes), não depois (o M6 é
  quando o modelo de ameaça muda de verdade);
- **enquanto isso, `localStorage` é aceitável pelas mitigações já medidas**:
  lint do A.1 + CSP `script-src 'self'`/`connect-src 'self'` + token de
  60 min com teto de 12 h. Qualquer mudança que enfraqueça uma delas reabre a
  avaliação.

## 7. Números da rodada

| Métrica | Antes | Depois |
|---|---|---|
| `testar_falhas` | 121 | **168** (§11 M17, §12 M15, §13 M16, §4c ampliada M18) |
| `testar_ia` | 152 | **162** (§13 M18) |
| `testar_cobertura` | 40 | **42** (§6b M18) |
| `testar_ambiente` | — | **24** (novo, M19) |
| Scripts na suíte | 32 | **33** |
| Cobertura de linha | 84,4% | **84,7%+** (piso 75%) |
| Mutações aplicadas/acusadas | — | **23/23** (5 M17, 3 M15, 4 M16, 4 M18, 7 M19) |
| Módulos novos em `app/` | — | `services/transicao.py`, `services/reconciliador.py`, `core/ambiente.py` |
| Migrações | — | **nenhuma** (era restrição da rodada) |
| Chamadas de IA reais | — | **nenhuma** (era restrição da rodada) |

*(A cobertura final exata do último commit está na saída do `medir_cobertura`
da CI; os valores intermediários medidos foram 84,5% → 84,6% → 84,7%.)*

## 8. O que fica registrado e NÃO foi executado

- **O achado de lado da v4.0 continua intocado, por decisão de produto
  pendente**: revisão `Concluido Parcial` que gera pacote termina como
  `Concluido` — o marcador de parcialidade some depois da aplicação. O M18
  torna isso um pouco mais visível (o motivo da perda está em `erro` e
  sobrevive), mas o status ainda troca. Decisão do responsável.
- **Postgres (M3)**: o `INSERT ... WHERE NOT EXISTS` do reconciliador ganha
  janela teórica em READ COMMITTED; anotado aqui e no módulo — a solução é
  índice único parcial no dia do corte.
- **M2 (concorrência real do worker)**: o dano de uma mensagem duplicada na
  fila hoje é zero (worker único serializa; o segundo processamento morre no
  checkpoint do M17). Com prefork, duas execuções simultâneas da mesma revisão
  compartilhariam `extract_<id>` — o M2 precisa revisitar a pasta por tarefa.
- **Time limits no Windows**: inertes no pool `solo`; a config existe e está
  testada, e passa a valer no primeiro worker Linux (M1/M2).
- **A trilha de qualidade linguística** (PRO-3, Etapa 8) segue em paralelo,
  como o plano registra — nenhuma variável dela foi tocada aqui.
