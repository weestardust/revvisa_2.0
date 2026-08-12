# Adendo v3.5 — O MARC-1 medido com IA real, e a nova baseline

> Data: **2026-08-12**
> Origem: pedido do responsável — *"Compare a nova revisão, feita com o MARC-1 ativo,
> contra a revisão anterior ao MARC-1, o gabarito dos erros reais e as revisões Anthropic
> e Gemini anteriores"*, com a lista de métricas a medir e cinco perguntas objetivas.
> Escopo: **medição e registro**. Nenhuma linha de `app/` foi tocada nesta rodada —
> prompt, schema, lote, modelo e filtros permanecem como estavam.

## 1. Por que esta comparação é limpa: uma variável

Antes de qualquer número, o que precisa estar verdadeiro para a comparação valer:

| Verificação | Resultado |
|---|---|
| System prompt efetivo das quatro revisões | **byte a byte idêntico** — sha256 `a4a853745faf66cea6c5bf8b…`, 5.497 caracteres, 16 regras, nenhum critério de qualidade, reconstruído do `regras_snapshot` de cada uma |
| Commits em `app/` depois da #49 | **um**: `cb9f466` (PROV-1, OpenAI) — não toca o caminho de texto da Anthropic |
| Modelo | #49 e #53: o mesmo `claude-sonnet-5`, do banco (`configuracoes_ia`) |
| Lote e teto | `IA_TAMANHO_LOTE=100`, `IA_MAX_LOTES=40`, inalterados |
| Parâmetros de raciocínio | `IA_EFFORT` e `IA_THINKING` vazios nas duas — nenhum campo enviado |

A diferença entre a #49 e a #53 é **exatamente o commit `af9ee81`** (MARC-1 mais o padrão de
anotação de node do Figma no PROD-1). A #49 rodou às 19:20 de 06/08, depois daquele commit
(16:59), com o worker antigo ainda carregado em memória — o que está provado pelo
`ignorados_json` **nulo** nela e preenchido na #53.

## 2. A cadeia de entrada — pacote Operação Alpha

| Medida | Antes (#46 e #49) | Depois (#53) | Δ |
|---|---|---|---|
| fragmentos extraídos | 522 | 522 | — |
| descartados pelos filtros | **0** | **62** (55 marcação de código + 7 anotação de Figma) | +62 |
| enviados após filtros | 522 | 460 | −11,9% |
| após deduplicação (o que a IA vê) | 498 | 436 | −12,4% |
| **fragmentos com marcação HTML entre os enviados** | **62** | **13** | **−79,0%** |
| identificadores isolados entre os enviados | 0 | 0 | — |
| caracteres de texto | 38.939 | 33.549 | −13,8% |
| caracteres de JSON efetivamente enviados | 118.387 | 102.901 | −13,1% |

Duas leituras que só aparecem com os números lado a lado:

- **o PROD-1 sozinho explica 7 dos 62 descartes.** Rodando apenas
  `e_instrucao_de_producao` sobre o mesmo material: 515 fragmentos (−7). Os outros 55 são
  do MARC-1;
- **identificador isolado não é fragmento.** O critério de medição independente (token
  único, não português, com hífen/ponto/underscore) encontra **zero** fragmentos assim, nos
  dois cenários. `config`, `json` e `hud-progress-label` chegam ao relatório como
  *palavras dentro de* fragmentos maiores, apontadas pelo ORT-2 — e é por isso que o
  MARC-1, que filtra fragmentos, não os elimina.

## 3. A saída — as três revisões do mesmo pacote

| Medida | #46 Gemini | #49 Sonnet, sem MARC-1 | #53 Sonnet, com MARC-1 |
|---|---|---|---|
| apontamentos | 45 | 43 | **34** |
| identificador isolado apontado | 24 | 23 | **7** |
| marcação pura apontada | 1 | 0 | 0 |
| **ruído (soma dos dois)** | **25 — 55%** | **23 — 53%** | **7 — 20%** |
| vindos da IA | 21 | 20 | **27** |
| vindos do ORT-2 (dicionário) | 23 | 22 | **6** |
| vindos da integridade (P6.2) | 1 | 1 | 1 |

Os 55% da #46 confirmam os 51% registrados na [v3.3](REQUISITOS-v3.3.md) com outro
critério de contagem — a ordem de grandeza é a mesma.

**Correção a uma leitura da v3.3:** aquele documento atribuiu o ruído à extração mais a IA.
A separação por camada mostra que a maior parte vinha do **ORT-2**: 23 dos 25 na #46, 22
dos 23 na #49. O MARC-1 melhorou os dois caminhos porque roda antes de ambos.

## 4. Recall

Duas fontes independentes, e as duas medem a mesma direção.

| Fonte | #46 Gemini | #49 sem MARC-1 | #53 com MARC-1 |
|---|---|---|---|
| **Gabarito de regressão** (23 casos no escopo, exige a correção certa) | 4 — 17,4% | 3 — 13,0% | **11 — 47,8%** |
| **Marcação humana às cegas** (27 trechos, exige só o lugar) | 5 — 18,5% | 7 — 25,9% | **15 — 55,6%** |

O gabarito é mais severo de propósito: ele exige que a **reescrita** seja aceitável, não só
que o lugar tenha sido achado.

### Por família — e é aqui que está o achado

| Família | #46 | #49 | #53 |
|---|---|---|---|
| concordância verbal | 1/2 | 0/2 | **2/2** |
| concordância nominal | 0/1 | 0/1 | **1/1** |
| singular/plural | 0/1 | 0/1 | **1/1** |
| regência | 0/2 | 0/2 | 1/2 |
| hifenização · maiúscula · terminologia · pontuação · regra do cliente | 1/5 | 2/5 | **5/5** |
| **artigo** | **0/3** | **0/3** | **0/3** |
| **construção sintática** | **0/3** | **0/3** | **0/3** |
| **prefixação** | **0/1** | **0/1** | **0/1** |
| tipografia · abreviação · estrangeirismo · grafia desatualizada | 2/4 | 1/4 | 1/4 |

**Três famílias com zero absoluto nas três revisões**, independentemente de provedor e de
ruído: artigo, construção sintática e prefixação. Sete casos que nenhuma configuração
achou.

## 5. Precisão e falsos positivos

Medida na #53, com a planilha de achados preenchida item a item (34 linhas julgadas, zero
em branco):

| Medida | Valor |
|---|---|
| precisão total | **27 de 34 = 79,4%** |
| **precisão dos apontamentos da IA** | **27 de 27 = 100%** |
| falsos positivos | 7 — **todos das camadas determinísticas** |

Os sete, um a um: `config`, `json`, `missao-card`, `ilustracao`, `desalavancagem` e
`hud-progress-label` (ORT-2, dicionário) e `assets/video/bg-capa.mp4` (integridade
estática). Nenhum vem da IA, e nenhum é auto-aplicável — todos nascem `objetivo=false` e
sem sugestão, então não escrevem no pacote. O custo deles é linha na triagem.

**Precisão não foi medida para #46 e #49** — a planilha de julgamento existe só para a #53.
Enquanto não houver, comparar precisão entre provedores é impossível, e a triagem do banco
continua não servindo (MED-2).

## 6. Tokens, custo e tempo

| Medida | #46 Gemini | #49 sem MARC-1 | #53 com MARC-1 | Δ (#53 − #49) |
|---|---|---|---|---|
| tokens de entrada | 54.099 | 59.803 | 50.441 | **−15,7%** |
| tokens de saída | 34.231 | 43.133 | 42.963 | −0,4% |
| cache de leitura | 0 | 13.600 | 13.600 | — |
| custo | US$ 0,3892 | US$ 0,5798 | US$ 0,5417 | **−6,6%** |
| duração | 2,2 min | 4,0 min | 4,3 min | +7,5% |

**O tempo é derivável, ao contrário do que a ficha de baseline de 2026-08-11 afirmou.**
Ali ficou escrito que a latência "não é instrumentada" porque `revisoes_scorm` não tem
coluna de conclusão. A tabela `apontamentos` tem `data_criacao`, e a diferença entre a
criação da revisão e o último apontamento gravado dá a duração com precisão de segundo. A
afirmação anterior estava errada por não ter olhado a tabela filha.

O custo caiu menos que os tokens de entrada porque a saída não mudou — 34 apontamentos mais
bem escritos custam quase o mesmo que 43 com ruído, e a saída é 5× mais cara que a entrada
neste modelo.

## 7. Sobreposição — e a surpresa da rodada

Lugares distintos apontados, casados com o trecho extraído:

| Par | Interseção | União | Jaccard |
|---|---|---|---|
| #46 × #49 (Gemini × Anthropic, **ambos sem MARC-1**) | 27 | 47 | **57%** |
| #49 × #53 (**mesmo modelo**, sem × com MARC-1) | 11 | 56 | **20%** |
| #46 × #53 | 7 | 62 | 11% |
| nos três | 6 | — | — |

Exclusivos: **#53 tem 19**, #46 tem 10, #49 tem 4. União das três: 66 lugares.

Os 57% entre Gemini e Anthropic confirmam os 62% da v3.3. O número que não era esperado é o
outro: **o mesmo modelo, no mesmo material, com o mesmo prompt, concorda consigo mesmo em
apenas 20%** quando o ruído sai. A #53 não é "a #49 com menos linhas" — é um conjunto
majoritariamente novo de achados.

## 8. Segundo material, mesma direção (#54)

Revisão de **2026-08-12** sobre `3971_pre-work_20260810_v01.zip`, material diferente, com o
MARC-1 ativo. Não entra na comparação (não há gabarito nem revisão anterior dele), mas
mostra que o filtro não é específico de um curso:

| Medida | Valor |
|---|---|
| fragmentos | 566 → **492** (−74, todos "marcação de código") |
| representantes | 533 → 459 |
| caracteres de texto | 38.179 → 34.162 (−10,5%) |
| apontamentos | 29 — 20 da IA, 9 do ORT-2, 0 da integridade |
| ruído | 9 — **31%** |
| custo · duração | US$ 0,5688 · 3,5 min |

Os 31% de ruído contra 20% na #53 vêm todos do ORT-2, e os exemplos são os mesmos
(`config`, `json`, `missao-card`, `hud-progress-label`). Reforça a conclusão da §3: o que
resta de ruído tem porta própria, e ela não é o filtro de fragmentos.

## 9. As cinco perguntas, respondidas

**1. O MARC-1 reduziu apenas ruído?**
**Não.** Reduziu ruído — de 55% para 20% dos apontamentos, de 62 para 13 fragmentos com
marcação entre os enviados — **e mudou o que a IA acha**. O Jaccard de 20% contra a #49, com
19 lugares exclusivos contra 4, diz que não se trata da mesma lista sem as linhas ruins.
Os apontamentos vindos da IA **subiram** de 20 para 27 enquanto o total caía de 43 para 34.

**2. O recall melhorou sem mudança de prompt?**
**Sim, e isso está verificado, não suposto.** O system prompt tem o mesmo sha256 nas quatro
revisões; o único commit em `app/` entre elas é o PROV-1, que não toca o caminho de texto.
Recall de 13,0% para 47,8% (gabarito) e de 25,9% para 55,6% (marcação humana) — 3,7× e 2,1×.

**3. A hipótese de atenção diluída ganhou ou perdeu força?**
**Ganhou força como causa parcial, e perdeu como explicação completa.** Ganhou: mesma
configuração, menos ruído, recall 3,7×. Perdeu: **artigo 0/3, construção sintática 0/3 e
prefixação 0/1 nas três revisões**. Sete casos insensíveis ao ruído e ao provedor — para
eles, o que resta é a hipótese (2) da v3.3, o limite do prompt, que não pede checagem de
gênero de sigla, de prefixação nem de ordem dos complementos. A diferença em relação à v3.3
é que agora as duas hipóteses estão **separadas**: uma foi confirmada e a outra ficou
isolada, com sete casos nomeados.

**4. Ainda há código chegando à IA?**
**Sim, e está medido.** 13 dos 436 fragmentos enviados (**2,8%**) contêm marcação — eram 62
de 498 (12,4%). Os que sobram são os que o MARC-1 **deliberadamente** não descarta, porque
têm texto legível junto: `node tooling/build.js <id-da-pasta>`,
`existir uma <section data-scene="…">`, `define a posição fixa; .missao-card--<fase>`.
Além disso, o ORT-2 continua apontando 6 identificadores e a integridade 1 caminho de
mídia — 7 dos 34 apontamentos, a porta que o filtro de fragmentos não fecha.

**5. Existe texto real descartado?**
**Sim, um caso, e ele está no gabarito.** O ANG-02 (`check-list` → `checklist`) vive dentro
de uma anotação de node do Figma, descartada pelo PROD-1: a IA nunca o vê. É **1 dos 27**
erros marcados pelo humano (3,7%), e o comparador o classifica em lista própria —
*"erro em trecho descartado antes da IA"* —, porque o conserto dele é no filtro, não no
prompt. Nenhum outro caso do gabarito é descartado, e nenhum dos 17 casos negativos de
texto legítimo (nome próprio, marca, sigla, título curto, interface, português com hífen)
é tocado pelos filtros.

## 10. Baseline pós-MARC-1

Substitui a ficha de 2026-08-11 (que media a mesma revisão sem o gabarito e sem a precisão).

| Campo | Valor |
|---|---|
| commit | `37c070d`; `app/` inalterado desde `cb9f466` |
| revisão de referência | **#53**, Operação Alpha SCORM (48 telas) |
| pacote | `0f90a11d572f49dda282769fc2cecb67.zip` |
| versão do prompt | sha256 `a4a853745faf66cea6c5bf8b5c6357599cf02312e59bfdb69a361ade550255f7` · 5.497 chars · 16 regras · 0 critérios |
| provedor · modelo | `anthropic` · `claude-sonnet-5` (do banco, `configuracoes_ia`) |
| raciocínio | `IA_EFFORT` e `IA_THINKING` vazios · `max_tokens` 64.000 · cache efêmero no prompt |
| lote · teto | 100 · 40 (5 lotes usados) |
| filtros | PROD-1 (`e_instrucao_de_producao`) + MARC-1 (`e_marcacao_de_codigo`) |
| fragmentos | 522 |
| após filtros | 460 (−62) |
| após deduplicação | 436 |
| caracteres enviados | 33.549 de texto · 102.901 de JSON |
| marcação residual enviada | 13 fragmentos (2,8%) |
| apontamentos | 34 — 27 IA, 6 ORT-2, 1 integridade · 33 com âncora · 12 objetivos |
| tokens | 50.441 entrada · 42.963 saída · 13.600 cache |
| custo | US$ 0,5417 |
| duração | 4,3 min |
| **recall** | **47,8%** (gabarito, 11/23) · **55,6%** (marcação humana, 15/27) |
| **precisão** | **79,4%** total (27/34) · **100%** só da IA (27/27) |
| falsos positivos | 7, todos determinísticos (6 ORT-2 + 1 integridade) |
| erros perdidos | 12 (lista na §11) |

## 11. Os 12 erros ainda perdidos — lista de trabalho

| ID | Família | Trecho | Correção esperada |
|---|---|---|---|
| ART-01 | artigo | `O DRE mostra` | `A DRE mostra` |
| ART-02 | artigo | `a Checklist Final do Banker` | `o Checklist Final do Banker` |
| ART-03 | artigo | `a Checklist de Ouro do Banker` | `o Checklist de Ouro do Banker` |
| SINT-01 | construção sintática | `Descontando o Fluxo Operacional das despesas…` | `Descontando do Fluxo Operacional as despesas…` |
| SINT-02 | construção sintática | `colocará a empresa em incapacidade de honrar os juros` | `tornará a empresa incapaz de honrar os juros` |
| SINT-03 | construção sintática | `nos 3 casos de estudo` | `nos 3 estudos de caso` |
| PREF-01 | prefixação | `Alavancagem super baixa` | `Alavancagem superbaixa` |
| REG-01 | regência | `comparar este volume contra a dívida` | `comparar este volume com a dívida` |
| ANG-01 | estrangeirismo | `num cenário de stress` | `num cenário de estresse` |
| TIP-01 | tipografia | `para cada R$1,00 de dívida` | `para cada R$ 1,00 de dívida` |
| TIP-02 | abreviação | `(ex: estoques de açúcar/etanol)` | `(ex.: …)` — **regressão**: #46 e #49 achavam |
| ANG-02 | grafia desatualizada | `um check-list de 3 itens` | `um checklist de 3 itens` — **descartado pelo filtro**, a IA não vê |

Fora do escopo declarado, e por isso fora do recall: **CONC-01**, a imprecisão conceitual de
`DFL/EBITDA` — o único erro que o revisor humano classificou como gravidade **alta**, e o
único que exige conhecimento de domínio, não redação.

## 12. O que esta rodada não fez, de propósito

Nada de `app/` foi tocado: prompt, schema, lote, modelo, filtros e contexto estão como
estavam. As três correções óbvias que a medição sugere ficam **registradas e não
executadas**, porque cada uma é uma variável nova e a comparabilidade desta baseline é o
ativo mais novo do projeto:

1. **as três famílias com zero** (artigo, sintática, prefixação) pedem instrução explícita
   no prompt — e mexer nele invalida a comparação com todo o histórico. Se for feito, o
   gabarito de regressão é o instrumento que mede se valeu;
2. **os 6 identificadores do ORT-2** pedem lista branca por cliente, não filtro novo;
3. **o `check-list` dentro da anotação do Figma** pede decidir se o padrão do PROD-1 está
   largo demais — hoje ele descarta 7 fragmentos e leva 1 erro real junto.
