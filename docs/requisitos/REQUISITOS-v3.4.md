# Requisitos — adendo v3.4

> Data: 2026-08-06 (fim da noite)
> Anterior: [v3.3](REQUISITOS-v3.3.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Três pedidos do responsável, na sequência da comparação da v3.3:

> *"Adicionar a OpenAI como terceiro provedor compatível com a camada
> existente, inicialmente como segunda opinião especializada e mensurável;
> depois, se o gabarito justificar, promovê-la a revisora principal para
> determinados tipos de análise. A navegação funcional deve permanecer um módulo
> separado, com escopo e aprovação próprios."*

---

## 1. PROV-1 — OpenAI na camada, sem caso especial

`ProvedorOpenAI` em `app/services/ia.py`. **Sem dependência nova**: `httpx`, a
mesma decisão do Gemini e do P5.1/P5.2 — biblioteca de fornecedor entra quando
paga a própria conta, e a chamada de que precisamos é um POST com JSON.

### 1.1 Responses API, não Chat Completions

Usa `POST /v1/responses`, que é a interface atual. Isso aparece no código em
três lugares, e cada um é um jeito diferente de errar:

| | Chat Completions (o que **não** usamos) | Responses API |
|---|---|---|
| turno | `messages` | **`input`** |
| schema | `response_format` | **`text.format`** |
| resposta | `choices[0].message.content` | **`output[]`** → item `message` → `content[].output_text` |

O leitor de resposta **não pega `output[0]`**: a Responses API intercala itens de
raciocínio e de chamada de ferramenta, e assumir a posição quebraria no primeiro
modelo que pensa. O dublê do teste coloca um item `reasoning` **antes** da
mensagem justamente para travar isso — e a mutação que reintroduz `output[0]`
deixa a verificação vermelha.

### 1.2 Modo strict, e por que o conversor de schema existe

O strict da OpenAI exige, em **todo** objeto, `additionalProperties: false` e
`required` listando **todos** os campos. Os nossos schemas já nascem assim
(conferido), então `schema_para_openai` é **idempotente hoje**.

Ela existe para o dia em que alguém acrescentar um campo opcional: sem ela, a
API recusaria a requisição inteira com 400 na primeira revisão paga. Preferir a
correção aqui, previsível e testável, a descobrir na fatura. Copia em vez de
mutar — `SCHEMA_APONTAMENTOS` é constante de módulo compartilhada com os outros
provedores.

### 1.3 O que o adaptador recusa, em vez de fingir

**Documento (PDF) não é enviado.** O formato de arquivo na Responses API não foi
confirmado na documentação pública em 2026-08-06, e chutar o campo produziria
400 na primeira execução paga. Escolher `openai` para *leitura de guia* levanta
`NotImplementedError` dizendo qual provedor usar.

A alternativa — ignorar o documento e mandar só a pergunta — faria a IA "ler" um
guia que nunca recebeu e devolver regras inventadas com cara de extração
legítima. É a família do *"Concluído Parcial com zero apontamentos"*: saída
plausível sobre material que ninguém olhou.

### 1.4 O campo que a documentação não mostrou

`usage` foi o único campo do contrato que a documentação pública não exibiu por
extenso. O adaptador lê `input_tokens` / `output_tokens` /
`input_tokens_details.cached_tokens` — o padrão da Responses API — e, **se o
bloco não vier, o consumo fica zero e o log avisa alto, uma vez por provedor**.

Zero silencioso seria o defeito que o P0.12 existe para impedir: é esse número
que o teto mensal soma para decidir se bloqueia o upload. Travado por
verificação própria.

### 1.5 O que entrou de graça

Nada em `custos.py`, `config_ia.py` ou na tela precisou de caso especial:

| Peça | Por que já funcionava |
|---|---|
| Tela do CFG-1 | lista os provedores da **fábrica**, não de uma lista repetida |
| Teto mensal | `IA_TETO_USD_<PROVEDOR>` já era genérico |
| MOD-1 (cruzamento) | bastou declarar o prefixo `gpt-` |
| Painel de custo | passou a mostrar os três — e o teste que dizia "os dois" foi corrigido para comparar **contra a fábrica** |

`o` sozinho **não** entrou como prefixo: uma letra casaria com nome de modelo de
qualquer fornecedor futuro, e a regra do MOD-1 só afirma o que se sabe.

### 1.6 O modelo padrão é o do meio, de propósito

`gpt-5.6-terra` (US$ 2/12 por milhão), e não o topo de linha `gpt-5.6-sol`
(US$ 5/30). O papel inicial é **comparação**, e comparar contra Claude Sonnet 5
(US$ 2/10) e Gemini 3.5 Flash (US$ 1,50/9) exige faixa de preço parecida —
senão a medição diz qual orçamento é maior, não qual revisão é melhor.

O nome completo, e não o alias `gpt-5.6`: alias muda de destino sem aviso, e
isso invalidaria a comparabilidade de que o P2.7 depende.

---

## 2. Segunda opinião: o que isso exige, e o que não exige

**Não exige código novo.** A OpenAI é escolhível por tipo de tarefa na tela do
CFG-1, e `revisoes_scorm.ia_provedor`/`ia_modelo` já congelam o que valeu em cada
revisão. "Segunda opinião" é rodar a mesma revisão com outro provedor e comparar
— o que a v3.3 acabou de fazer à mão com três planilhas.

**O que falta para PROMOVER a principal** é número, não código: o gabarito
(P2.7) ou, como ponte, as 13 correções textuais do ChatGPT já disponíveis
(MED-3). Sem isso, promover seria trocar de fornecedor por impressão —
exatamente o que o MED-2 mostrou não funcionar quando 303 aceitos e 1 rejeitado
produziram uma "precisão" de 99,7% que não media nada.

A promoção pedida é **por tipo de análise**, e a arquitetura já suporta: os três
pares (texto / telas / guia) são independentes desde o CFG-1. Promover a OpenAI
só para telas, por exemplo, é uma linha na tela de Cadastro.

---

## 3. A navegação funcional fica separada — diretriz registrada

Decisão do responsável: **módulo separado, com escopo e aprovação próprios.**
Não entra na camada de provedor nem no pipeline de revisão.

Os quatro bloqueadores que só o ChatGPT achou são **estado da aplicação**, não
texto. Misturar teria três efeitos ruins, e os três são sobre quem paga e quem
decide:

1. **custo de outra ordem** — navegar 47 telas custa captura e tempo de
   navegador; embutir isso faria toda revisão pagar por uma capacidade que a
   maioria não pede;
2. **aprovação diferente** — apontamento de texto tem sugestão aplicável ao
   pacote; bug funcional exige CSS, JS ou lógica do curso, e quem revisa texto
   não é quem decide isso;
3. **autoridades diferentes** — *"REPROVADO PARA PUBLICAÇÃO"* fala de release; o
   nosso relatório fala de redação. Um documento só misturaria as duas.

Continua sendo o **P6.4**, decisão de produto não tomada — com a diferença de
que agora há demonstração de valor, e não hipótese.

---

## 4. Dois testes afirmavam o mundo com dois provedores

Apareceram ao rodar a suíte, e os dois são da mesma família:

- **`testar_custos`** exigia `nomes == ["anthropic", "gemini"]`. O painel **já**
  mostrava os três — era o teste que afirmava dois. Corrigido para comparar
  **contra a fábrica**, que é a fonte da verdade;
- **`testar_admin`** usava `openai` como exemplo de *provedor inexistente* na
  §16.6 — escrito ontem, quando ele não existia. Trocado por
  `provedor-que-nao-existe`: **exemplo de inválido tem de ser inválido por
  construção**, não por ainda não termos chegado lá. Ganhou também a verificação
  simétrica: provedor novo da fábrica é aceito sem tocar na API.

---

## 5. Medição

**1.783 verificações numeradas** (29 scripts), contra 1.743 na rodada anterior:
**+39** no `testar_ia` (as cinco seções da OpenAI) e **+1** no `testar_admin`.

Seis mutações, seis vermelhas — e três delas, na primeira tentativa, morriam por
**exceção** em vez de falhar na asserção. Vermelho nos dois casos, mas só um diz
o que quebrou; corrigido antes de commitar.

**Nada rodou com IA real.** O adaptador foi verificado contra o contrato
**documentado** (endpoint, `text.format`, forma de `output[]`, header
`Authorization: Bearer`), como foi feito com o Gemini. A primeira chamada real é
do responsável.
