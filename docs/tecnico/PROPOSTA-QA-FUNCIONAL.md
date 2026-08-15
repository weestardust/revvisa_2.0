# Proposta: o sistema entra em QA funcional? (P6.4)

**Data:** 2026-08-15 · **Etapa 14 da Trilha 2** · **proposta, nada implementado**
**Custo de IA gasto para escrevê-la: zero.**

O P6.4 está aberto desde a v1.5 como *"decisão de produto ainda não tomada"*.
Esta é a proposta que faltava para a decisão ser tomada com números em vez de
impressão — e ela **recomenda algo diferente** do que o nome "QA funcional"
sugere.

---

## 1. A pergunta, e por que ela voltou

Em 2026-08-06 o responsável comparou três revisões do mesmo curso (Operação
Alpha, SCORM, 48 telas). O ChatGPT achou quatro coisas que **nenhuma das nossas
revisões acharia nunca**, porque não são texto:

| # | O que ele achou | Natureza |
|---|---|---|
| 1 | o progresso volta de 08/48 para **05/48** ao avançar | estado que **regride** |
| 2 | a **patente regride** na tela final | estado que **regride** |
| 3 | a tela 47 declara conclusão com a **missão 5 aberta** | estado **incoerente** |
| 4 | o modal da tela 07 fica **preso** sobre a 08 | interação |

Os quatro são **bloqueadores de publicação**. Nenhum é erro de redação, e é por
isso que o P6.4 existe: aceitar esse trabalho muda o que o produto promete.

## 2. Por que isso não entra na revisão linguística (decisão já registrada)

Três razões, da v3.3 e do plano de evolução, que continuam valendo:

1. **custo de outra ordem** — navegar 47 telas custa navegador e tempo, não
   tokens; embutir isso faria toda revisão pagar por algo que a maioria não pede;
2. **aprovação diferente** — apontamento de texto tem sugestão aplicável ao
   pacote; bug funcional exige CSS, JS ou lógica do curso, e o revisor de texto
   não é quem decide;
3. **autoridade diferente** — *"reprovado para publicação"* fala de release; o
   nosso relatório fala de redação. Um relatório único misturaria as duas.

**A proposta abaixo não desfaz nada disso.** O que ela questiona é outra coisa: a
suposição de que a única alternativa a "não fazer" é "fazer QA funcional
completo".

---

## 3. O obstáculo real, medido — e o que ele NÃO impede

O experimento de 2026-08-02 mediu o que um robô consegue percorrer sozinho:

- **no curso da CAIXA** (autoria da Revvo): as 68 telas vivem no DOM desde o
  boot e `show(i)` só troca classe CSS, então o deep link `#N` funciona e as **67
  telas foram capturadas em 122 s**. Mas isso são **três linhas escritas pela
  própria Revvo** no `engine.js` — não é padrão de mercado;
- **no mesmo curso, navegando de verdade**: o "próximo" só libera depois de o
  aluno preencher tudo, e **um robô para na 7ª tela**;
- **no Storyline**: não há equivalente ao `#N`.

A leitura que se costuma tirar disso é *"QA funcional não é viável"*. Ela é
verdadeira para **interação** — clicar, responder, esperar o modal. E é **falsa
para os itens 1, 2 e 3 da tabela acima**, que são invariantes de **estado**, não
de interação:

> *o progresso nunca decresce · a patente nunca regride · não se declara conclusão
> com missão aberta*

Essas três se verificam **lendo o estado declarado em cada tela**, na ordem em
que o curso as apresenta. Não exigem clicar em nada.

### E a capacidade base já existe

`renderizador.py` já abre o Edge por CDP, serve a pasta extraída, navega por
`#N` e — o ponto que decide a viabilidade — **já executa JavaScript na página e
traz o valor de volta** (`Runtime.evaluate` com `returnByValue`, usado hoje para
medir texto oculto por rolagem). Ler `progresso`, `patente` ou `missões
concluídas` de cada tela é a **mesma chamada com outra expressão**.

---

## 4. A proposta: três fatias, e só a primeira é recomendada agora

### Fatia 1 — Invariantes de estado (recomendada)

**O que é:** percorrer as telas que o curso já expõe por deep link, ler o estado
declarado em cada uma e verificar invariantes monotônicas.

- **pega 3 dos 4 achados** do ChatGPT (progresso, patente, conclusão incoerente);
- **custo de IA: zero.** É navegador e comparação de números — nenhuma chamada
  paga. O custo é ~2 min de máquina por curso, o mesmo do renderizador de hoje;
- **relatório SEPARADO**, com veredito próprio. Não entra na tabela de
  apontamentos, não tem botão de aceitar, não vai para o pacote — as três razões
  da §2 ficam de pé;
- **cobertura declarada, como manda a casa:** só roda em curso que expõe
  navegação por estado. Onde não expõe, diz **"não verificado"** e por quê —
  jamais "nenhum problema encontrado", que é a família de defeito mais cara deste
  projeto (*"aprova-se material que ninguém olhou"*).

**O que precisa ser resolvido antes de escrever código**, e é onde está o risco
real: **como o sistema descobre o que é "progresso" num curso que ele nunca
viu?** Três caminhos, em ordem de preferência:

| | Como | Preço |
|---|---|---|
| **a** | o curso declara (`window.__revvo_estado()` ou `data-*`) | exige mudança no **motor da Revvo**, e só vale para curso da casa |
| **b** | cadastro por projeto: uma expressão JS por grandeza | funciona para qualquer curso, mas é configuração por cliente |
| **c** | heurística (procurar `05/48`, "Nível", "Missão") | não exige nada de ninguém — e **erra**, que aqui significa reprovar curso bom |

**Recomendação: (b), com (a) como atalho para curso da Revvo.** O (c) é o que
parece mais esperto e é o que transforma a fatia num gerador de alarme falso —
e alarme falso ensina a desligar a verificação, que é lição registrada deste
projeto desde o P0.8.

### Fatia 2 — Interação guiada (não agora)

Clicar, responder, esperar. Resolve o item 4 (modal preso) e destrava o resto do
curso da CAIXA. **Exige roteiro por curso** — o robô não adivinha o que responder
—, o que significa trabalho humano por material. Só faz sentido se a Fatia 1
provar valor e a diretoria decidir entrar em QA.

### Fatia 3 — Runtime SCORM (não agora)

O P3.2 do backlog (LMS falso) só volta a importar se a Fatia 2 for aprovada.

---

## 5. Recomendação

**Não construir QA funcional como produto.** Construir a **Fatia 1**, que:

- custa **zero de IA** e reaproveita o renderizador que já existe;
- pega **3 dos 4 bloqueadores** demonstrados em curso real;
- **não mistura autoridades**: relatório separado, sem aplicar nada no pacote;
- e **falha declarando o que não verificou**, que é a única forma de não
  reproduzir o defeito de 2026-08-02.

**O que decide se ela é construída não é técnico, e é do responsável:** aceitar
a Fatia 1 significa que o sistema passa a emitir uma frase do tipo *"o progresso
regride entre as telas 8 e 9"*. Isso é um passo dentro do território de QA, ainda
que pequeno e barato. Se a resposta for *"o nosso relatório fala de redação,
ponto"*, a proposta morre aqui — e essa também é uma decisão legítima, que este
documento não tenta contornar.

**Estimativa, se aprovada:** uma rodada. `app/services/invariantes.py` +
cadastro por projeto + relatório separado + `testar_invariantes`, com o curso da
Operação Alpha como caso real (os três achados são o gabarito pronto — sabe-se a
resposta certa antes de escrever o código, que é a melhor posição possível para
construir uma verificação).

---

## 6. O que esta proposta NÃO faz

- não implementa nada — nenhuma linha de `app/` foi tocada;
- não altera a revisão linguística, o prompt, o schema nem o relatório atual;
- não decide pelo responsável: as três razões da §2 continuam registradas como
  argumento **contra** entrar em QA, e estão aqui inteiras de propósito.
