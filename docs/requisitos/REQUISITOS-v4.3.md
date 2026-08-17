# Adendo v4.3 — PRO-3 e Etapa 8: o v2 corrigido, os três provedores medidos, uma rodada só

> **Data: 2026-08-17.** A trilha de qualidade linguística, executada em sessão
> própria por autorização do responsável nesta data: *"Autorizo o gasto desta
> sessão: ~US$ 2,30 do PRO-3 + ~US$ 3–5 da Etapa 8 (teto total: US$ 8)"*.
> Regras de método da [v3.6](REQUISITOS-v3.6.md)/[v3.7](REQUISITOS-v3.7.md)
> aplicadas sem exceção: mesma rodada, controle repetido, uma variável por
> candidato, regressão de custo zero verde ANTES de qualquer chamada paga,
> estimativa impressa antes e custo real depois. **Gasto real: US$ 4,7166**
> (estimado US$ 5,77; teto de gasto real de US$ 8, não atingido). 12 execuções
> pagas, 60 chamadas, zero lotes perdidos, zero falhas.

## 1. O diagnóstico veio dos apontamentos brutos, não de hipótese

A Etapa 5 (v3.7 e [baseline](../tecnico/BASELINE-PROMPT-V1.md)) terminou com a
recomendação "corrigir o v2, não promover nem descartar": o v2 ganhou `PREF-01`
e `HIF-01` e perdeu `CV-02` e `TERM-01`. Antes de editar qualquer linha, os
apontamentos brutos gravados no JSON da rodada de 2026-08-15 foram relidos, e
o mecanismo da perda apareceu **com forma diferente da esperada**:

- **TERM-01 não foi "perdido" — foi VETADO pelo próprio v2.** O v2 achava o
  `TERM-02` (*"Utilizando os Ratios (Indicadores)"*, com a glosa em português
  dentro do próprio fragmento) nas duas execuções, e perdia o `TERM-01`
  (*"Ratios de Balanço"*, título isolado) nas duas. A instrução *"não trate
  como erro … estrangeirismo grafado corretamente"* casa exatamente com um
  título em inglês bem grafado, e a barra *"evidência textual suficiente"*
  completa o veto: num título isolado, a evidência da inconsistência está nos
  OUTROS fragmentos do curso.
- **CV-02 é intermitente nas duas versões** (v1 1/2, v2 0/2 naquela rodada):
  o item *"concordância verbal"* da lista silenciosa era um rótulo sem regra,
  e o padrão do caso — núcleo singular + adjuntos no plural (*"O aumento do
  faturamento e do EBITDA **são**"*) — é precisamente o que rótulo nenhum
  ensina.
- **A edição no lugar foi decidida com medição, não por conveniência:**
  nenhuma revisão real gravou `prompt_versao='v2'` (54 revisões, todas nulas),
  então não há histórico a invalidar. O sha da Etapa 5 (`023d1c98…`) fica
  preservado na baseline; o novo (`8d5b8536…`) está travado no `testar_regras`
  com a regra escrita ao lado: **a partir da primeira revisão real com v2,
  editar de novo exige versão nova.**

## 2. As quatro edições do PRO-3 (só o texto do v2; v1 byte a byte intocado)

1. **Concordância verbal ganhou a regra do núcleo do sujeito**, com exemplo
   **genérico de propósito** (*"o crescimento das vendas e dos custos
   preocupa"*) — ensinar a família, não a resposta do gabarito. Um exemplo
   copiado do material mediria memorização.
2. **A exclusão de estrangeirismo foi qualificada:** bem grafado não é erro de
   *Ortografia*, mas **é** inconsistência de *Terminologia* quando o material
   usa o equivalente em português — com `objetivo=false` explícito, então a
   correção **não amplia** o que nasce auto-aplicável (a barreira APL-1 segue
   intocada e verde).
3. **Erro gramatical no próprio fragmento passou a ser declarado evidência
   suficiente.** A barra de evidência FICA (é a ela que se atribui o piso de
   precisão 42–44% da Etapa 5); o que muda é que ela não pode engolir
   concordância, regência e crase presentes no texto.
4. **Construção sintática entrou na lista silenciosa** (14ª verificação):
   0/3 nas duas versões e era a única família do gabarito sem item próprio.

`testar_regras` 80 → **84** (um marcador por família recuperada; sha do v2
atualizado com o antigo em comentário). Mutação de reversão do item de
concordância: acusada com causa dupla (sha + marcador).

## 3. O arnês ganhou a dimensão de provedor — e um freio de gasto real

`experimento_lote.py` já comparava tamanhos de lote (MED-8) e versões de
prompt (Etapa 5). A Etapa 8 entrou pela mesma técnica — trocar em memória,
restaurar no `finally`, banco e `.env` intocados:

- **`--provedores nome:modelo,…`** embrulha `tasks.criar_provedor` e constrói
  o par pedido **na fábrica de produção** — o MOD-1 (cruzamento
  provedor×modelo, o defeito da #47) continua valendo e é recusado já na
  linha de comando, antes de extrair qualquer coisa.
- **Testemunha do provedor:** `ao_consumir` reporta o nome da INSTÂNCIA que
  respondeu; divergir do pedido FALHA a execução. Sem ela, uma regressão no
  embrulho deixaria os três "provedores" rodando no da configuração e as três
  colunas sairiam iguais, com cara de medição válida. A mutação que quebra o
  embrulho é acusada **pela testemunha em tempo de execução**, além do teste.
- **A chave de configuração carrega o par completo** (`v1|gemini:…|100`). A
  mutação que a ignora fez os provedores COLAPSAREM numa chave só, um
  sobrescrevendo o resultado do outro em silêncio. Sem provedor, a chave sai
  igual à de antes — os JSONs de 2026-08-12/15 continuam legíveis.
- **`--teto-usd` é freio de GASTO REAL, não de estimativa:** somando o custo
  das execuções concluídas, a próxima só dispara abaixo do teto; as puladas
  entram em `falhas` uma a uma. A ordem dos laços põe o provedor FORA: um
  corte tira provedores inteiros do fim da fila, nunca a metade de uma
  comparação de prompt.

`testar_experimento_lote` 64 → **81**. Quatro mutações (embrulho repassando o
par resolvido, testemunha desligada, teto desligado, chave sem provedor),
**quatro acusadas com a causa impressa** — nenhuma por traceback mudo (lição
do M18, aplicada ao meu próprio teste antes de mutar).

## 4. PRO-3 medido: o conserto funcionou caso a caso, e a promoção continua sem base

v1 × v2 corrigido, anthropic/`claude-sonnet-5`, lote 100, mesma rodada, n=2:

| | **v1** | **v2 corrigido** |
|---|---|---|
| apontamentos (média) | 28,5 | 26,5 |
| recall médio | **37,0%** | 34,8% |
| faixa entre execuções | 30,4–43,5% | **17,4–52,2%** |
| piso de precisão | 28–31% | 17–40% |
| regressões · objetivo indevido | 0 · 0 | 0 · 0 |
| falsos positivos novos | 1 (NEG-07, numa exec.) | **0** |
| tokens de entrada | 50.441 (idênticos) | 50.441 |
| custo médio · latência | US$ 0,5986 · 227 s | **US$ 0,5725** · 253 s |

**Caso a caso, o PRO-3 entregou o que prometeu:**

| Caso | v2 da Etapa 5 | v2 corrigido | v1 nesta rodada |
|---|---|---|---|
| `TERM-01` | 0/2 | **2/2** | 1/2 |
| `CV-02` | 0/2 | **1/2** | **0/2** |
| `CV-01` | 1/2 | **2/2** | 1/2 |
| `HIF-01` (não perder) | 2/2 | **2/2** | 0/2 |
| `PREF-01` (não perder) | 1/2 | 1/2 | 1/2 |
| `REG-01` | 0/2 | **1/2 — primeiro acerto de todas as medições** | 0/2 |
| `MAI-01` | 1/2 | 0/2 (perda nova) | 1/2 |
| Artigos (`ART-01..03`) | 0/3 | 0/3 | 0/3 |

**E ainda assim o padrão segue v1.** O critério de promoção definido pelo
responsável é detecção maior **fora da faixa de 8,7 pontos** de ruído de
rodada; 34,8% × 37,0% é empate dentro dela. Pior: a faixa do v2 corrigido —
**34,8 pontos entre duas execuções idênticas** (17,4% e 52,2%, o pior e o
melhor números já medidos para lote 100 na Anthropic) — é o maior desvio da
série inteira. Com n=2, escolher entre v1 e v2 seria sorteio. O que se
sustenta a favor do v2 corrigido é o mesmo perfil da Etapa 5: fala menos,
zero falso positivo, zero objetivo indevido, ~4% mais barato.

**Risco declarado de método:** o gabarito é ao mesmo tempo o alvo da correção
e a régua da medição. As edições ensinam FAMÍLIAS (regra do núcleo, exceção
de terminologia), não respostas — o exemplo do prompt não é o do material —,
mas a validação definitiva do v2 é o gabarito crescer com casos novos
(P2.7, do Igor).

## 5. Etapa 8 medida: cada provedor enxerga uma família que os outros não

Os três provedores, prompt v1, lote 100, mesma rodada, n=2. O controle da
rodada é o próprio `v1|anthropic|100` — configuração medida pela quarta vez
(39,1% / 30,4% na v3.6; 34,8% na Etapa 5; 37,0% aqui — todas dentro do ruído,
o controle segue coerente).

| | anthropic `claude-sonnet-5` | gemini `gemini-3.5-flash` | openai `gpt-5.6-terra` |
|---|---|---|---|
| recall médio (faixa) | **37,0%** (30,4–43,5) | 28,3% (26,1–30,4) | 32,6% (26,1–39,1) |
| apontamentos (média) | 28,5 | 24,5 | 29,0 |
| piso de precisão | 28–31% | 24–29% | 19–33% |
| regressões | 0 | 0 | 0 |
| **objetivo indevido** | **0** | 0 | **3** (ANG-01; PREF-01, SINT-02) |
| Regra do Cliente (`RC-01`) | **2/2** | 1/2 | 0/2 |
| tokens saída (média) | ~49.000 | ~29.700 | ~13.400 |
| custo médio/execução | US$ 0,5986 | US$ 0,3395 (−43%) | US$ 0,2524 (−58%) |
| latência média | ~227 s | ~75 s | ~86 s |

- **Anthropic** tem o maior recall médio e é o único **2/2 em Regra do
  Cliente** — a família que carrega aprovação em massa e, com ela, escrita no
  pacote. Nenhuma diferença de recall entre provedores sai da faixa de ruído
  (as três faixas se sobrepõem).
- **Gemini** achou `CV-01` e `CV-02` **2/2** — concordância verbal, o ponto
  fraco do Sonnet nesta rodada — e registrou o **primeiro acerto de artigo de
  todas as medições** (`ART-01`, *"O DRE"*, uma vez). É também o de faixa mais
  estreita (26,1–30,4): o mais estável dos três.
- **OpenAI** (primeira vez com IA REAL — o adaptador PROV-1 de 2026-08-06
  estreou aqui: Responses API funcionou, o `usage` veio com o nome esperado e
  o consumo foi contado, zero lotes perdidos) achou **construção sintática**
  (`SINT-01/02/03`), zero absoluto em TODAS as medições anteriores de qualquer
  provedor, e a tipografia `TIP-01/02/03`. Fala 3,6× menos tokens que o Sonnet
  para o mesmo número de apontamentos. **Mas é a única que produz objetivo
  indevido** — 3 casos em 2 execuções: apontamento nascendo `objetivo=true`
  sem correção única segura, que é exatamente o campo que, aceito, é escrito
  no pacote do cliente. A política APL-1 é a barreira que fica entre isso e o
  arquivo — e é por rodadas como esta que ela não confia no campo da IA.

**Recomendação (a decisão é do responsável):** manter **anthropic como
revisora principal de texto**; nenhum provedor saiu da faixa de ruído para
justificar troca, e a OpenAI está desqualificada para o papel principal
enquanto marcar objetivo indevido. Para o papel de **segunda opinião por tipo
de análise** (o desenho do PROV-1), os números dão papéis claros: OpenAI para
construção sintática e tipografia (a US$ 0,25/execução), Gemini para
concordância verbal. Executar a segunda opinião não exige código novo — a
tela do CFG-1 já escolhe provedor por tipo; exige decisão de produto sobre
QUANDO uma segunda revisão vale o custo.

**O v2 corrigido nos outros provedores** (medido de carona, mesmo teto):
piora a média nos dois (gemini 28,3 → 23,9; openai 32,6 → 26,1, ambas dentro
do ruído, mas na mesma direção). O v2 foi escrito olhando o comportamento do
Sonnet; não há razão para promovê-lo em provedor nenhum hoje.

## 6. Custo, declarado

| Parcela | Valor |
|---|---|
| anthropic (4 execuções) | US$ 2,3421 |
| gemini (4 execuções) | US$ 1,4675 |
| openai (4 execuções) | US$ 0,9071 |
| **total da rodada** | **US$ 4,7166** (estimado: US$ 5,77; autorizado: até US$ 8) |

O gasto de experimento **não entra na soma do teto mensal** (não cria revisão;
aviso impresso na confirmação). Acumulado de experimentos anthropic em
agosto/2026: US$ 4,03 (MED-8/9) + US$ 2,28 (Etapa 5) + US$ 2,34 (hoje) =
**US$ 8,65**, além dos US$ 10,50 de revisões reais no banco até a v3.6.
Primeira despesa real da OpenAI no projeto: US$ 0,91. A autorização está
gravada no JSON da rodada (`--autorizado-por`), junto do resultado.

## 7. O que fica aberto

- **Artigos: 0/3 em TODAS as 12 execuções** — três provedores, duas versões
  de prompt, instrução explícita com método ("expanda a sigla"). A família é
  insensível a provedor, a prompt e a ruído. Se ela importa, o caminho
  provável não é prompt: é camada determinística (o dicionário conhece o
  gênero dos substantivos) ou gabarito maior para medir se é raridade
  estatística — decisão de produto, não desta rodada.
- **Construção sintática tem dono agora** (OpenAI acha), o que transforma o
  P6.4/segunda opinião de hipótese em opção concreta com preço.
- **n=2 é o limite do que US$ 5 compram.** A faixa de 34,8 pontos do v2
  corrigido diz que qualquer decisão de promoção de prompt vai exigir n≥4 na
  mesma rodada (~US$ 4,60 só para os dois candidatos anthropic).
