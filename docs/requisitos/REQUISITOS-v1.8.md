# Adendo v1.8 — Camada de provedor de IA (RF-052, P7.1) e teto de custo (P0.12)

> Data: 2026-07-29
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md) a [v1.7](REQUISITOS-v1.7.md)
> Status: **implementado.** Registra as decisões da primeira fatia do RF-052 — a que a
> [v1.7 §3.2](REQUISITOS-v1.7.md) chamou de "passo 1: agora, esforço P, sem mudança de
> comportamento".

O pedido original era "configurar as diversas APIs para cada tipo de revisão". A v1.7
respondeu que o pedido é fácil de construir *cedo demais*, e ordenou em três passos. Este
adendo cobre o passo 1 e **nada além dele**: existe um lugar onde se declara quem atende a
revisão de texto, e o worker obedece. Visual (P7.2) e transcrição (P7.3) continuam sem
campo de configuração, de propósito — campo que não faz nada é campo que alguém preenche
achando que fez.

O que disparou a fatia agora, e não em outra ordem: o responsável do projeto criou uma
chave do Gemini em 2026-07-29 para experimentar comparação de provedor. Sem esta camada, o
experimento exigiria editar o worker.

---

## 1. O que passou a existir

| Variável | Papel | Vazio significa |
|---|---|---|
| `IA_TEXTO_PROVEDOR` | quem atende a revisão de texto: `anthropic` \| `gemini` | `anthropic` |
| `IA_TEXTO_MODELO` | modelo do provedor escolhido | `ANTHROPIC_MODEL`, senão o padrão do provedor |
| `GEMINI_API_KEY` | credencial do Gemini (só usada se o provedor for `gemini`) | — |

Código: `app/services/ia.py` (novo), `app/core/erros.py` (novo),
`scripts/testar_ia.py` (novo, **78 verificações de custo zero**, na CI).

**Comportamento para quem não configurar nada: idêntico ao de antes.** É o requisito mais
importante da fatia, e está travado por teste — ver §4.

---

## 2. Decisões de implementação

### 2.1 A camada isola o fornecedor, não a orquestração

Ficou em `services/ia.py`: montagem da requisição, contrato de saída (schema), guardas de
resposta, retentativa, credencial. Ficou no worker: tamanho de lote, teto de lotes,
paralelismo, ordem deliberada do lote 1, tratamento de lote perdido.

O corte é esse porque **orquestração não depende de fornecedor**. `IA_TAMANHO_LOTE` e
`IA_PARALELISMO` continuam significando a mesma coisa com Gemini ou Claude; já
`cache_control` e `output_config` não existem fora da Anthropic.

### 2.2 O system prompt não se mexeu — nem um byte

A tentação registrada na [v1.7 §2.3](REQUISITOS-v1.7.md) vale igual aqui: era possível
"aproveitar e melhorar o prompt de uma vez". Não foi feito. `_montar_system_prompt`
continua em `app/worker/tasks.py`, com a mesma trava de igualdade byte a byte que
`testar_regras.py` já aplicava. Motivo inalterado desde a v1.6 §6: qualquer alteração
invalida a comparabilidade de todo o histórico de medição (US$ 1,25 / 11 min / 821 textos).

O que o P7.1 acrescenta a essa proteção: o **turno de usuário** também passou a ser
travado. Ele nunca tinha sido — e a refatoração o moveu de lugar, então virou risco novo.

### 2.3 As exceções de domínio desceram para `app/core/erros.py`

`ErroProcessamento` e `RevisaoCancelada` viviam dentro de `tasks.py`. A camada de IA
precisa levantar **as mesmas** — é isso que faz o tratamento de erro do worker continuar
valendo palavra por palavra — e `services` importando `worker` seria inversão de camada
(além de import circular). Ficaram re-exportadas por `tasks.py`, então
`scripts/perfilar.py` e qualquer outro `from app.worker.tasks import ErroProcessamento`
seguem funcionando.

Na mesma varredura, `services/guias.py` deixou de importar `ANTHROPIC_MODEL` do worker.
Sobrou **uma** importação legada de serviço para worker (`_RE_DOCX_TEXTO`, regex de texto
de DOCX): é anterior ao P7.1, é de extração e não de IA, e mexer nela tocaria o caminho
verificado do P5.2 sem necessidade. Fica registrada — e contada por teste, para não ser
confundida com regressão.

### 2.4 Cada provedor declara como ele falha

A retentativa não conhece fornecedor: ela lê `provedor.ERROS_TRANSIENTES`. A Anthropic
declara os erros de stream do `httpx` mais `anthropic.APIConnectionError`; o Gemini declara
`ErroTransienteIA` (HTTP 429/500/502/503/504) mais os de conexão.

**Isso não é abstração por elegância — é consequência de um erro observado.** Na primeira
chamada de teste ao Gemini, em 2026-07-29, a resposta foi `HTTP 503 UNAVAILABLE — "This
model is currently experiencing high demand"`. O SDK da Anthropic retenta 429/5xx por
conta própria; o Gemini, falado por HTTP cru, não tem ninguém retentando por baixo. Sem
essa classificação, **um pico de demanda do Google viraria "lote perdido" e revisão
PARCIAL** — falha silenciosa cujo sintoma é um relatório incompleto, não um erro.

Decisão simétrica: **erro de negócio não é retentado.** Uma recusa (`refusal`,
`finishReason=SAFETY`) ou um HTTP 404 repetidos três vezes custariam três chamadas pagas
para chegar ao mesmo não.

### 2.5 Provedor desconhecido falha alto, e cedo

`IA_TEXTO_PROVEDOR=gemni` (erro de digitação) **não** cai em silêncio na Anthropic: levanta
`ErroProcessamento` listando os provedores válidos. Fallback silencioso mandaria conteúdo
de cliente para um fornecedor diferente do que o time acredita ter configurado — o risco
que a v1.7 §3.3 manda evitar. O provedor é construído **depois** do teto de lotes e
**antes** do primeiro lote, para o erro de configuração aparecer antes de qualquer
chamada paga.

### 2.6 O modelo do Gemini não herda `ANTHROPIC_MODEL`

`ANTHROPIC_MODEL` continua sendo lido (compatibilidade: quem já o configurou não muda de
modelo por causa do P7.1), mas **só quando o provedor é a Anthropic**. Herdar de forma
cega mandaria `claude-sonnet-5` para a API do Google, e o erro apareceria só na primeira
revisão real.

Pela mesma lógica, a leitura de guia de estilo (RF-011) usa `modelo_anthropic_direto()` e
**não** acompanha `IA_TEXTO_MODELO`: ela sempre fala com a Claude, porque o RF-052 é sobre
tipos de **revisão** (texto, visual, transcrição) e leitura de guia não é nenhum dos três.

### 2.7 O schema é traduzido, não duplicado

Existe **um** schema canônico (`SCHEMA_APONTAMENTOS`), com os enums vindo direto dos enums
do ORM — o que torna impossível a IA devolver uma categoria que o banco recusaria (RF-042).
O `responseSchema` do Gemini é um subconjunto do OpenAPI Schema e **não aceita
`additionalProperties`**, então há uma função de tradução que remove só o que não é
suportado, recursivamente, preservando `enum`, `required` e `description`.

Duplicar o schema seria mais simples de escrever e garantiria divergência: o dia em que
uma categoria nova entrar no ORM, uma das duas cópias ficaria para trás.

### 2.8 `IA_EFFORT`/`IA_THINKING` são ignorados pelo Gemini — e ele avisa

Os controles de raciocínio não têm equivalente 1:1 entre os fornecedores. Mapear no chute
produziria uma comparação Claude × Gemini inválida, que é exatamente o que o P2.7
(gabarito) existe para tornar possível. O provedor Gemini registra um aviso em log se as
variáveis estiverem definidas, uma vez por revisão — silêncio aqui levaria alguém a
"calibrar" um parâmetro que não está sendo enviado.

### 2.9 O achado W.4 fechou de brinde

A auditoria registrava: `anthropic.Anthropic()` criado por invocação, sem `with`/`.close()`
— um worker de vida longa acumulando conexões. Agora o provedor tem `fechar()`, chamado num
`finally`, inclusive quando a revisão termina por cancelamento ou falha. **W.4 sai de
aberto para corrigido**, sem ter sido o objetivo da fatia.

---

## 3. O que a fatia deliberadamente NÃO faz

- **Não muda o system prompt** (§2.2), nem propõe mudar.
- **Não escolhe provedor.** O padrão continua Anthropic; a v1.7 §2.5 do documento de
  segurança recomenda manter Claude no texto até haver medição.
- **Não cria configuração por cliente.** Segue por ambiente (v1.7 §3.3).
- **Não cria `IA_VISUAL_*` nem `IA_TRANSCRICAO_*`** — P7.2 depende do P3, P7.3 depende da
  fase 2 do P5.3.
- **Não implementa cache de prefixo no Gemini.** Não há equivalente direto de
  `cache_control`, e por isso o ganho medido de rodar o lote 1 isolado **não se transfere
  automaticamente** para o Gemini. Consequência prática a considerar na medição: o custo
  por lote no Gemini não cai depois do primeiro lote como cai na Anthropic.

---

## 4. Como isso é verificado sem gastar crédito

`scripts/testar_ia.py` — **78 verificações**, na CI, sem chave e sem chamada paga de
nenhum provedor. `ProvedorAnthropic` recebe o client do SDK por parâmetro e
`ProvedorGemini` recebe o cliente HTTP; os dublês registram o que receberam. Mesma
disciplina de `testar_guias.py` (RF-011).

O que as verificações travam, em grupos:

| Grupo | O que garante |
|---|---|
| Fábrica e configuração (12) | precedência de modelo, compatibilidade com `ANTHROPIC_MODEL`, provedor desconhecido recusado, modelo vazio recusado |
| Requisição da Anthropic (16) | `model`, `max_tokens=64000`, `system` com `cache_control` ephemeral, `output_config`, `effort`/`thinking` presentes **só** quando configurados, e o turno de usuário **byte a byte** |
| Guardas e fechamento (5) | `refusal` e `max_tokens` viram `ErroProcessamento`; `fechar()` fecha o client (W.4) |
| Retentativa (6) | transiente repete com espera de 2 s e 4 s; permanente para no teto; **erro de negócio não é retentado** |
| Tradução de schema (7) | `additionalProperties` removido em todos os níveis, enums/required/descrições preservados, canônico não mutado |
| Requisição do Gemini (11) | URL do `generateContent`, chave no cabeçalho e **nunca na URL**, `systemInstruction`, `responseMimeType`, `maxOutputTokens` |
| Erros do Gemini (10) | 429/500/503 transientes; 404 com o nome do modelo e **sem** retentativa; `MAX_TOKENS`/`SAFETY`/sem candidato |
| Vazamento (2) | nenhuma mensagem de erro repete o texto do curso |
| Integração com o worker (9) | o worker não fala mais com o SDK, fecha o provedor em `finally`, e o schema não ficou duplicado |

### 4.1 O que NÃO está provado, e precisa ser dito

**O adaptador do Gemini nunca foi exercitado contra a API real.** As verificações provam
que o corpo montado corresponde ao contrato documentado, não que a API o aceita. Isso é
consequência de uma decisão explícita do responsável do projeto em 2026-07-29 — chamada
paga só acontece quando ele mesmo dispara, na ferramenta.

Dois riscos concretos que só a primeira execução real resolve: (a) o nome exato dos campos
de saída estruturada do Gemini (`generationConfig.responseSchema` é o contrato documentado
em `/v1beta`, mas a documentação da família 3.x descreve também um formato alternativo);
(b) se o `responseSchema` traduzido é aceito integralmente ou se algum construtor ainda
precisa ser removido.

### 4.2 Aprendizado de campo que virou requisito de desenho

Ao criar a chave, dois fatos apareceram e mudaram o código:

1. **`GET /v1beta/models` não é a lista do que a chave pode chamar.** `gemini-2.5-flash`
   aparece na listagem e responde `404 — "no longer available to new users"` para projetos
   criados agora. Consequência adotada: validação de configuração **não pode** ser
   "está na listagem"; a única prova é uma chamada de teste. `scripts/verificar.py` diz
   isso explicitamente em vez de dar verde por presença de chave.
2. **503 por demanda alta é resposta normal** e precisa de retentativa própria (§2.4).

---

## 5. P0.12 — teto e alerta de custo, feito na sequência (2026-07-29)

O P0.12 estava registrado como dependente do P7.1, e a dependência se confirmou: o único
teto que existia (`IA_MAX_LOTES`) é **por revisão e por provedor implícito**. Com dois
provedores possíveis, um teto por período precisa ser **por provedor**, senão o alerta mede
metade da conta. Com a camada pronta, o item foi feito em seguida.

**Decisões tomadas com o responsável do projeto:**

| Pergunta | Decisão |
|---|---|
| O que fazer ao atingir o teto? | **Avisar em 80%, bloquear em 100%** |
| Medir em quê? | **US$ estimado, por provedor** |
| Onde o Admin vê? | **Painel somente leitura** na tela (`GET /api/v1/admin/custos`) |

O que decidiu o bloqueio: sem ele, quem corta é o fornecedor — e o corte acontece **no meio
de uma revisão**, com o lote em curso já pago e a revisão terminando em `Falha`. Bloquear
antes troca isso por uma recusa limpa no upload (429, antes de gravar o arquivo, mesmo
padrão do limite de 3 revisões simultâneas).

### 5.1 O que foi construído

- **Consumo por revisão no banco** (migração `0af810e482bc`): provedor, modelo, tokens de
  entrada/saída/cache-leitura/cache-escrita e o custo estimado. Sete colunas, **todas
  nuláveis**.
- **`app/services/custos.py`**: tabela de preços por configuração, cálculo, soma do mês por
  provedor, limiares e a recusa no upload.
- **`app/api/routers/admin.py`**: painel somente leitura, restrito ao AdminGlobal.
- **`scripts/testar_custos.py`**: 54 verificações de custo zero, na CI.

### 5.2 Cinco decisões que valem registro

**Nulo é "não medido", não zero.** As 30 revisões anteriores à migração ficam com tudo
nulo. Preencher 0 seria mentira aritmética — elas consumiram IA, só não foi registrado — e
faria o painel informar uma conta menor que a real.

**Modelo sem preço configurado também não vira zero.** Vira `None`, contado à parte como
"N revisões sem preço" e exibido assim no painel. A soma que engole silenciosamente o que
não sabe precificar é exatamente o número que dá confiança errada.

**Não há tabela de preços embutida no código.** Preço de API muda; um número desatualizado
escondido no fonte produz estimativa errada com cara de certa. A tabela vem de
`IA_PRECOS_USD` (JSON), e o `.env.example` aponta onde conferir os valores vigentes de cada
fornecedor. Sem tabela, o sistema registra tokens e não estima custo — e diz isso.

**O custo é congelado no momento da revisão**, como o `regras_snapshot` do RF-041. Se fosse
recalculado na leitura, uma revisão de março passaria a "custar" o preço de setembro, e o
histórico mudaria sozinho.

**O consumo é gravado no `finally`** — vale para revisão cancelada e para revisão que
falhou. Cancelamento não devolve dinheiro: o lote em curso foi pago. Um teto que só conta
revisão bem-sucedida subestima justamente os casos em que mais se gasta sem resultado.
Três verificações cobrem os três desfechos.

**Teto vazio = desligado**, e valor inválido também. Uma variável mal digitada não pode
bloquear todos os uploads do dia.

### 5.3 O limite honesto deste teto

Ele mede **a nossa estimativa**, não o saldo do fornecedor. Evita o estouro por nossa
conta; não impede que o crédito acabe por outro motivo — outra aplicação usando a mesma
chave, preço alterado pelo fornecedor, cobrança de um recurso que não contabilizamos. O
painel diz isso na tela, com todas as letras, porque um número de dinheiro sem essa
ressalva vira "saldo" na cabeça de quem lê. Se a estimativa divergir da fatura, a fatura
está certa.

### 5.4 O que ficou de fora

- **Alerta por e-mail** — depende do P1.8 (SMTP). Os canais hoje são log, log de auditoria
  e a faixa na tela do Admin. O código está organizado para o e-mail entrar como mais um
  canal, não como reescrita.
- **Editar teto e preços pela tela** — é configuração de ambiente (RF-052 §3.3); a edição
  por interface é assunto do P1.6.
- **Teto por cliente ou por projeto** — mesma restrição: por ambiente, não por cliente.

---

## 6. Como trocar de provedor, na prática

1. `IA_TEXTO_PROVEDOR=gemini` e `IA_TEXTO_MODELO=gemini-3.5-flash` no `.env`;
2. `GEMINI_API_KEY=` com a chave, **projeto em Tier 1** (no Nível gratuito o Google usa o
   conteúdo para melhorar produtos — `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` §2.3);
3. **reiniciar o worker** (`iniciar-worker.bat`) — ele lê o ambiente ao subir; sem isso a
   troca não tem efeito e o log continuará dizendo `anthropic`;
4. `python -m scripts.verificar` para confirmar que o diagnóstico enxerga o provedor certo;
5. rodar uma revisão real pequena. O log da etapa de IA diz
   `Revisando N textos distintos em M lote(s) com gemini/gemini-3.5-flash` — é a
   confirmação de que a troca pegou.

Para voltar: apagar as duas variáveis e reiniciar o worker. Não há migração, não há estado
persistido de provedor — a escolha é de ambiente, e o `regras_snapshot` do RF-041 continua
registrando o que valeu em cada revisão independentemente disso.

> **Nota de comparabilidade.** Trocar de provedor invalida a comparação direta com as
> medições da tabela de referência do `BACKLOG.md`, que foram feitas com
> `claude-sonnet-5`. Comparar provedores exige o gabarito do **P2.7** — sem ele, "o Gemini
> achou menos apontamentos" não distingue "é pior" de "é mais conservador".
