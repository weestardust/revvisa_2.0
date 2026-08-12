# Adendo v3.6 — O tamanho do lote medido, e a hipótese que o motivou caiu

> Data: **2026-08-12**
> Origem: pedido do responsável — experimento controlado do tamanho do lote (20, 50, 100),
> com regras explícitas de isolamento de variável, 13 métricas por tamanho e a exigência de
> não promover nenhum valor a padrão antes da medição.
> Execução paga autorizada por ele na conversa (*"Recarreguei a conta. Pode seguir."*).
> **Custo real: US$ 4,03** em 6 execuções e 72 chamadas.
> **Resultado: manter 100. Nenhuma mudança de configuração.**

## 1. Por que o experimento existia

`IA_TAMANHO_LOTE=100` veio de uma escolha de julho e nunca foi medido. A hipótese por trás
do pedido era razoável e explícita: **lote menor = menos texto por chamada = mais atenção =
melhor recall** — a mesma linha de raciocínio que o MARC-1 confirmou ao remover ruído
(v3.5). Se fosse verdade, valeria pagar mais por chamada.

## 2. A variável isolada — verificada, não suposta

| Preso | Como foi verificado |
|---|---|
| pacote | extraído uma vez; os três tamanhos receberam os **mesmos 436 representantes** |
| prompt v1 | montado uma vez do `regras_snapshot` da #53; o dublê guarda o que recebeu, e o teste exige **um único sha256** por execução e **entre** tamanhos |
| provedor · modelo | `anthropic` · `claude-sonnet-5`, resolvidos uma vez |
| raciocínio | `IA_EFFORT` e `IA_THINKING` vazios, lidos no import e não tocados |
| filtros | PROD-1 + MARC-1 aplicados **antes** de dividir |
| schema | `SCHEMA_APONTAMENTOS`, intocado |
| deduplicação | dentro de `_revisar_fragmentos`; 436 nos três |
| gabarito | `fixtures/gabarito-linguistico.json`, 23 casos no escopo |

## 3. Resultado

| Medida | lote 20 | lote 50 | **lote 100** |
|---|---|---|---|
| chamadas por execução | 22 | 9 | **5** |
| apontamentos (média) | **48,0** | 26,0 | **26,5** |
| recall médio | 37,0% | 32,6% | **39,1%** |
| desvio do recall entre execuções | **9,2 pp** | 3,1 pp | **0,0 pp** |
| Jaccard dos perdidos entre execuções | 62% | 65% | **73%** |
| piso de precisão | **16–19%** | 26–32% | **32–36%** |
| tokens de entrada | 51.053 | 50.585 | 50.441 |
| tokens de saída | **66.014** | 50.958 | 51.146 |
| custo médio | **US$ 0,7811** | US$ 0,6169 | **US$ 0,6157** |
| latência média | **150 s** | 170 s | **280 s** |
| lotes perdidos | 0 | 0 | 0 |
| `objetivo_indevido` | **1** | 0 | 0 |

## 4. As três coisas que contrariaram a expectativa

**1. A entrada não cresce com lotes pequenos.** A estimativa previa que 22 chamadas
reenviariam o system prompt 22 vezes e encareceriam a entrada. Medido: **51.053 contra
50.441 tokens, 1,2% de diferença**. O `cache_control: ephemeral` do prompt já resolvia
isso, e o cache de leitura custa uma fração. **Quem manda no custo é a saída**, 5× mais
cara — e ela variou de 50.958 a 66.014.

**2. O lote 20 é mais falador, não mais atento.** Emitiu **48 apontamentos contra 26,5** e
achou **menos** casos do gabarito por apontamento: piso de precisão de 16–19% contra 32–36%.
Dobrar as linhas da triagem sem dobrar os achados é o oposto do que a hipótese previa. E o
**único `objetivo_indevido` das 6 execuções apareceu nele** — um apontamento que nasceria
auto-aplicável num caso sem correção única segura, ou seja, seria **escrito no pacote do
cliente**.

**3. A latência inverteu.** O lote 100 é o **mais lento** (280 s contra 150 s), porque com
paralelismo 6 as 22 chamadas curtas terminam em 4 ondas rápidas, enquanto as 5 longas gastam
o tempo gerando saída serialmente dentro de cada chamada.

## 5. A decisão: manter 100

E a justificativa **não** é "acha mais", porque isso não se sustenta com n=2: a faixa do
lote 20 (30,4–43,5%) **engloba** o ponto do lote 100 (39,1%). O que se sustenta:

- **empata em recall gastando 21% menos** (US$ 0,616 contra 0,781) e emitindo **metade das
  linhas** para triar;
- **é o mais estável dos três** nos três indicadores de variabilidade — desvio 0,0 pp,
  maior Jaccard dos perdidos, maior piso de precisão;
- **é o de menor risco de escrita indevida** no pacote: zero `objetivo_indevido`;
- o preço é latência, e ela não é o gargalo: a revisão roda em background e depois espera
  triagem humana, que leva horas.

**Nenhuma ação de configuração.** O experimento confirmou o padrão vigente — e isso é
resultado, não empate por falta de conclusão.

### O que o experimento NÃO autoriza afirmar

- que 100 é **ótimo**: nada acima de 100 foi testado. Se a curva de custo continuar caindo,
  150 ou 200 podem ser melhores, e o arnês já aceita `--tamanhos 100,150,200`;
- que 50 é pior que 20: as faixas se sobrepõem;
- **precisão**: o experimento entrega o *piso* (fração que o gabarito reconhece). A precisão
  real exige julgamento item a item — foi assim que a #53 chegou a 79,4%.

## 6. A validação que veio antes da conclusão

Antes de comparar tamanhos, era preciso saber se o experimento reproduz a revisão real. A
#53 rodou com lote 100, mesmo pacote, mesmo prompt:

| | #53 real | experimento, lote 100 |
|---|---|---|
| apontamentos da IA | 27 | **28 e 25** |
| recall | 47,8% (11/23) | **39,1% (9/23), duas vezes** |

**Volume reproduz com fidelidade** — a real está entre as duas execuções. **O recall fica 2
casos abaixo**, e a investigação mostrou que não é defeito do arnês: os fragmentos de
`TERM-01`/`TERM-02` (*"Ratios de Balanço"* → *"Índices de Balanço"*) **foram enviados** nas
duas execuções (índices 73 e 103, lotes 1 e 2 de 5) e o modelo simplesmente não os apontou,
enquanto na revisão real apontou os dois.

Ou seja: **a variação é do modelo, não do experimento**. E ela é maior do que parecia — a
v3.5 já havia medido Jaccard de 20% entre #49 e #53; aqui, com **lote idêntico, prompt
idêntico e material idêntico**, 27% dos casos perdidos mudam entre duas execuções.

Consequência que vale mais que a escolha do lote: **qualquer comparação de configuração
neste sistema precisa de repetição.** Uma execução única pode diferir em 3 casos de outra
idêntica — mais do que a diferença entre dois tamanhos de lote.

## 7. O gasto não entra no teto mensal — declarado

US$ 4,03 reais (estimativa era US$ 2,98; a diferença veio da saída, que a estimativa
projetava constante e foi o que mais variou). **Esse valor não aparece no painel de custos**:
`registrar_consumo` soma por revisão, e o experimento não cria revisão — por desenho, foi o
que permitiu variar o lote sem reiniciar worker.

Situação real de agosto/2026 na Anthropic: **US$ 10,50 registrados no banco + US$ 4,03 do
experimento = US$ 14,53**, contra teto de US$ 50. O freio do OPS-1 continua funcionando,
contando menos do que se gastou.

## 8. Dois defeitos do próprio arnês, achados por rodá-lo

**Na tentativa anterior (conta sem crédito):** o script gravava o JSON só no fim e deixava a
exceção subir. Se o crédito tivesse acabado no meio, os tamanhos já medidos — **já pagos** —
teriam ido embora. É a família do USO-11. Corrigido para gravação incremental, falha por
execução registrada em `falhas`, e saída com erro quando **nenhum** tamanho foi medido (em
vez de tabela vazia com cara de resultado).

**Duas mutações passaram verdes** na primeira validação porque as asserções eram **grep de
fonte** — quarta vez desta forma no projeto (v3.0, v3.2). O laço saiu de dentro do `main`
para `rodar_experimento(...)` com fábrica injetável, e o teste passou a reproduzir o caso
real: uma fábrica que levanta *"sem crédito"* no lote 20 e funciona no 50.

`testar_experimento_lote`: **56 verificações**, na CI, validadas por 12 mutações ao todo.
