# Requisitos v2.1 — a falha que chega a quem clicou, e tudo no Gemini

> Data: 2026-08-01 (mesmo dia da v2.0, à noite)
> Adendo à [v2.0](REQUISITOS-v2.0.md). Não a substitui — registra o que foi
> decidido depois que o responsável começou a testar o sistema de verdade.

Este adendo é diferente dos anteriores. Os outros registram funcionalidade
projetada; **este registra três defeitos encontrados em uso real, todos da
mesma família**, e a mudança de fornecedor de IA que os expôs.

O fio condutor: *o sistema sabia por que tinha falhado, e não contava a
ninguém.*

---

## 1. O achado

O responsável enviou um guia de estilo, clicou em "extrair regras" e **a tela
não disse nada**. Ele reportou como problema de feedback visual — *"preciso
ver isso sendo carregado"* — e a primeira correção foi exatamente essa: botão
desabilitado, rótulo "lendo com a IA…".

Estava incompleta. Na resposta seguinte ele foi direto ao ponto:

> "O guia antes eu subi e nao aconteceu nada entao nao deveria ser so uma
> questao de mensagem."

Estava certo. O banco tinha a resposta desde o começo:

```
status: Falha
erro:   BadRequestError: 400 — "Your credit balance is too low to access
        the Anthropic API. Please go to Plans & Billing..."
```

### O caminho do silêncio

1. A conta da Anthropic estava sem crédito.
2. A API devolveu 400 com a frase acima.
3. `services/guias.py` gravou `Falha` na coluna `erro` e **re-levantou a
   exceção crua**.
4. O FastAPI, sem handler para ela, respondeu **500 `Internal Server Error`**,
   corpo `{"detail":"Internal Server Error"}`.
5. A tela mostrou um erro genérico.

**A explicação existia em dois lugares — a coluna `erro` e o log do servidor —
e nenhum dos dois é olhado por quem acabou de clicar num botão.**

---

## 2. Decisão: recusa de fornecedor não é 500

Ficar sem crédito, chave recusada e limite de taxa **não são defeito de
software**. São condições operacionais previsíveis de depender de um terceiro,
e cada uma pede uma ação diferente de quem está na tela:

| Situação | HTTP | O que a pessoa faz |
|---|---|---|
| Conta sem crédito | 502 | recarrega a conta |
| Chave recusada | 502 | corrige o `.env` e reinicia |
| Limite de taxa | **429** | espera um minuto |
| Documento grande demais | **413** | envia arquivo menor |
| Fornecedor fora do ar | 502 | tenta de novo depois |
| Provedor inexistente no `.env` | 502 | corrige o nome da variável |
| **Qualquer uma delas** | **nunca 500** | — |

Responder 500 a essas cinco diz "o sistema quebrou" quando o certo é "o
fornecedor recusou, e por este motivo".

Implementação em `app/core/erros.py`: `ErroFornecedorIA` +
`classificar_erro_de_ia`.

### 2.1 Por que a classificação é por texto, e não por `isinstance`

São **dois SDKs** com hierarquias próprias, e um terceiro pode entrar depois.
Importar `anthropic` e `google.*` dentro do módulo de erros acoplaria a camada
mais básica do sistema a bibliotecas que ela não usa — e quebraria em quem tem
só uma das duas instaladas.

O custo aceito: uma mensagem nova do fornecedor cai no caso genérico. Isso é
degradação correta — o usuário recebe *"o fornecedor recusou"* **com o texto
original anexado**, que ainda é infinitamente melhor que `500`.

A ordem das regras importa e está travada por teste: `"quota"` aparece tanto em
falta de crédito quanto em limite de taxa, então o caso mais específico vem
primeiro.

---

## 3. O mesmo defeito, pior, na revisão

Ao verificar se o caminho da revisão tinha o mesmo problema: tinha, e mais
grave. A tabela `revisoes_scorm` **não tinha coluna de erro nenhuma**, e a tela
instruía, literalmente:

> "O processamento não foi concluído. **Verifique o terminal do worker** para o
> motivo (arquivo inválido, manifesto ausente, erro na chamada à IA — ou a
> revisão foi cancelada)."

Um terminal a que quem usa o sistema quase nunca tem acesso, e às vezes nem à
máquina. As quatro causas listadas na própria mensagem pedem ações diferentes, e
todas viravam a mesma tela cinza.

**Decisão:** coluna `revisoes_scorm.erro` (migração `47fd63d265f9`), nulável,
**sem preenchimento retroativo**. Nulo significa "sem motivo registrado", que é
a verdade tanto para as 36 revisões anteriores quanto para toda revisão que não
falhou. Inventar texto para as linhas históricas seria afirmar algo que ninguém
sabe.

Guarda **mensagem de exibição** já traduzida — nunca traceback, nunca trecho do
pacote do cliente (RNF-006).

### 3.1 Cancelamento ganhou nome próprio

Cancelar cai no mesmo status `Falha`. Antes disso, quem **pedia** o
cancelamento recebia a mesma mensagem de "algo deu errado". Agora:
*"Revisão cancelada a pedido do usuário."*

### 3.2 Abandono também

Revisão presa sem worker no ar era encerrada com o texto genérico. A causa é
quase sempre uma só e é acionável, então a mensagem passou a dizê-la: *"rode
iniciar-worker.bat e envie o arquivo de novo"*.

---

## 4. O terceiro defeito: "Concluído Parcial" com zero apontamentos

Encontrado olhando o histórico do banco, não o código:

```
#33  Concluido          gemini     gemini-3.5-flash   in=64467 out=26453
#34  Concluido Parcial  anthropic  claude-sonnet-5    in=0     out=0
#36  Concluido Parcial  anthropic  claude-sonnet-5    in=0     out=0
```

As revisões #34 e #36 **não revisaram nada**: zero tokens, zero apontamentos.
Todos os lotes falharam na primeira chamada, porque a conta estava sem crédito.
E o status final foi `Concluído Parcial`.

Na tela, isso é indistinguível de *"revisamos e não achamos nada"* — **a
leitura mais perigosa que este sistema pode produzir**: aprova-se um material
que ninguém revisou.

**Decisão:** `lotes_perdidos == total` levanta `ErroProcessamento`. Perda
**parcial** continua parcial, porque aí o relatório existe e vale — transformá-la
em falha jogaria fora trabalho já pago.

### 4.1 Por que #34 e #36 usaram a Anthropic com o `.env` já em Gemini

O `.env` dizia `gemini` desde antes das duas. O worker **lê o ambiente ao
subir** — ele estava no ar desde antes da mudança. É a mesma pegadinha já
registrada na §6 da v1.8, e ela reapareceu na primeira oportunidade.

Reforçado no `.env.example` e no `CLAUDE.md`: **trocar provedor exige reiniciar
o worker**, e é preciso conferir que só há um worker rodando.

---

## 5. Tudo no Gemini (a pedido do responsável)

> "coloque tudo com o Gemini pois nao tenho credito e nao consigo colocar na
> anthropic. Entao, por enquanto, faremos todos os testes usando a API do
> Gemini. Depois teremos os dois."

Revisão de texto, análise visual e parecer já seguiam `IA_TEXTO_PROVEDOR`.
**A leitura de guia (RF-011) não.**

### 5.1 A decisão que se provou errada

A v1.8 registrou, sobre `modelo_anthropic_direto()`:

> "Ela ficou fora do RF-052 de propósito — o requisito fala de tipos de REVISÃO
> (texto, visual, transcrição), e leitura de guia não é nenhum dos três."

O raciocínio está correto **e a consequência é um beco sem saída**: era o único
caminho de IA fora da camada de provedor, montando a requisição à mão com o SDK
da Anthropic. Para quem só tem crédito no Google, a funcionalidade inteira era
**inalcançável — nem trocando `IA_TEXTO_PROVEDOR`**.

A lição não é sobre guias de estilo. É que **"não se encaixa na taxonomia do
requisito" não é razão suficiente para ficar fora de uma camada de abstração**;
a pergunta certa é se o caminho tem a mesma dependência externa que a camada
existe para isolar. Este tinha.

### 5.2 O que mudou

`Documento` (bytes + mime) e `responder_json(..., documento=)` nos dois
provedores:

| | Anthropic | Gemini |
|---|---|---|
| Campo | bloco `type: "document"` | **`inline_data`** |
| Observação | `source.media_type` | **o mesmo campo da imagem** — não existe bloco `document` neste dialeto |
| Ordem | arquivo, depois texto | arquivo, depois texto |

O PDF continua indo **inteiro**, e não como texto extraído: guia de estilo
guarda regra em tabela, hierarquia de título e caixa de exemplo, e extrair texto
de PDF achata as três coisas.

**Sem documento, a requisição sai byte a byte como antes.** Isso não é detalhe:
o parecer andragógico usa o mesmo método, e mudar o formato de `content`
alteraria a resposta do modelo sem ninguém ter pedido. Travado por teste nos
dois provedores.

### 5.3 Precedência

- `IA_GUIA_PROVEDOR` / `IA_GUIA_MODELO` — vazios, acompanham o provedor de texto.
- `ANTHROPIC_MODEL` continua valendo **só quando o provedor ativo é a
  Anthropic**. Herdá-lo no Gemini mandaria um nome de modelo Claude para a API
  do Google.

As duas variáveis novas existem para o dia em que houver crédito nos dois e
valer a pena escolher fornecedor por tarefa.

### 5.4 Correção de uma afirmação repetida

O `CLAUDE.md` e a v1.8 diziam que **"o adaptador do Gemini nunca rodou contra a
API real"**. Ficou desatualizado: a revisão **#33** (2026-08-01, 17:23) rodou em
`gemini/gemini-3.5-flash` — 64.467 tokens de entrada, 26.453 de saída, 210
apontamentos num PPTX real. Corrigido nos dois documentos.

---

## 6. Auditoria da própria rodada

Uma varredura sobre o código escrito **no mesmo dia** encontrou o defeito de
novo, em versão menor: em `extrair_candidatas`, `criar_provedor()` ficava
**fora** do `try`. Um erro de digitação em `IA_GUIA_PROVEDOR` levantaria
`ErroProcessamento` antes do bloco protegido e voltaria a produzir **500 mudo**.

Corrigido (criação dentro do `try`) e ganhou vocabulário próprio: provedor
inexistente manda olhar o `.env`, não a conta de IA — que é onde o problema
está.

Registro honesto: **o mesmo erro foi cometido duas vezes no mesmo dia**, a
segunda enquanto se corrigia a primeira. Daí o teste dedicado.

---

## 7. O que ficou declarado e não resolvido

- **`IA_PRECOS_USD` está vazio.** Rodando no Gemini, o painel registra tokens e
  declara "sem preço" em vez de somar — comportamento projetado (P0.12: nenhuma
  tabela de preços no código), mas significa que **não há estimativa de custo
  nem teto ativo** hoje. Preencher exige os preços de tabela do
  `gemini-3.5-flash`, que não foram conferidos nesta rodada.
- **Mensagem genérica do fornecedor vai para a tela com 300 caracteres do texto
  original.** Se um fornecedor ecoar trecho do documento enviado numa mensagem
  de erro, esse trecho aparece. Risco baixo (quem vê é o Admin, e o documento é
  do próprio cliente), registrado por honestidade.
- **A leitura de guia não grava consumo de IA no banco** — só no log. A revisão
  grava (P0.12); o guia não. Não foi criada coluna nesta rodada.

---

## 8. Verificações

`scripts/testar_falhas.py` (36 verificações), na CI. O que ele trava:

- nenhuma causa conhecida vira 500;
- o motivo é gravado **junto** com o status, na mesma transação;
- o motivo sai no `/status`, que é o que a tela consulta;
- a tela usa o campo, e a frase "verifique o terminal do worker" **não volta**
  como texto principal;
- **todos os lotes perdidos = Falha**; perda parcial continua parcial;
- extração de guia repinta a lista **também** quando falha (sem isso a linha
  fica em "lendo com a IA…" para sempre, indistinguível de leitura em curso).

Somados: `testar_ia` foi de 78 para 99 (documento nos dois dialetos +
roteamento do guia) e `testar_guias` de 41 para 56 — este último com o dublê
**migrado do SDK da Anthropic para a camada de provedor**, que é a mudança
estrutural desta rodada.

Total da CI: **763 verificações + 34 chamadas de rota**, custo zero.
