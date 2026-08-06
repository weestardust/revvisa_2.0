# Requisitos — adendo v3.1

> Data: 2026-08-06 (tarde)
> Anterior: [v3.0](REQUISITOS-v3.0.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Rodada nascida de uma frase do responsável:

> *"Alterei o provedor para antrophic e tentei fazer nova revisão. Mas recebi
> esse erro."*

O texto do erro não veio junto. Ele não precisou vir: o sistema grava o motivo
em `revisoes_scorm.erro` desde 2026-08-01, e a resposta estava a uma consulta de
distância. **A causa levou uma leitura do `.env` para aparecer, e a rodada
inteira saiu do que ela revelou depois.**

---

## 1. A causa: trocar de provedor são duas linhas, e só uma foi trocada

```
IA_TEXTO_PROVEDOR=anthropic     <- trocado
IA_TEXTO_MODELO=gemini-3.5-flash <- ficou como estava
```

O sistema montou a requisição corretamente e mandou `model:
"gemini-3.5-flash"` **para a API da Anthropic**. Estado da revisão **#47** no
banco:

| Campo | Valor |
|---|---|
| `status` | `Falha` |
| `ia_provedor` / `ia_modelo` | `anthropic` / `gemini-3.5-flash` |
| tokens entrada / saída | **0 / 0** |
| `ia_custo_usd` | 0 |
| `erro` | *"Nenhum dos 5 lote(s) pode ser revisado — a IA recusou ou nao respondeu a todas as chamadas. Verifique o provedor de IA configurado e tente de novo."* |

Nada foi cobrado — os cinco lotes levaram **HTTP 404** antes de qualquer token.
A revisão **#46**, quinze minutos antes, é o mesmo material rodando no Gemini:
`Concluido`, 54.099 tokens de entrada, US$ 0,39. A troca de provedor é a única
diferença entre as duas.

**A correção imediata é uma linha** (`IA_TEXTO_MODELO=claude-sonnet-5`, que é o
valor que `ANTHROPIC_MODEL` já tinha). O resto deste documento é sobre por que
isso conseguiu acontecer, e por que a mensagem não disse.

---

## 2. MOD-1 — o cruzamento provedor × modelo é recusado antes da chamada

`app/services/ia.py`, em `criar_provedor`. É o **único** ponto que serve aos
três caminhos de IA: texto, análise visual e leitura de guia resolvem nome e
modelo por conta própria, mas todos constroem pela mesma fábrica.

### 2.1 A regra é assimétrica de propósito

Recusa **apenas** o modelo cujo prefixo pertence, comprovadamente, a **outro**
provedor conhecido:

| Provedor configurado | Modelo | Resultado |
|---|---|---|
| `anthropic` | `gemini-3.5-flash` | **recusado** — prefixo do Google |
| `gemini` | `claude-sonnet-5` | **recusado** — prefixo da Anthropic |
| `anthropic` | `claude-sonnet-5` | passa |
| `anthropic` | `claude-next-9` (ainda não existe) | **passa** |
| `anthropic` | `modelo-que-nao-reconheco` | **passa** |

As duas últimas linhas são a decisão que importa. Uma **lista de modelos
válidos** seria a implementação óbvia e seria pior: ela envelhece sozinha e
passa a recusar modelo novo e legítimo — bloquear trabalho que funciona é o
defeito oposto e mais caro que o que se está corrigindo. `provedor_dono_do_modelo`
devolve `None` para nome desconhecido, e `None` significa *"não reconheço"*,
nunca *"inválido"*. Aqui só se afirma o que se sabe: `claude-*` não é do Google.

### 2.2 A recusa é catalogada, senão vira 500

`app/core/erros.py` ganhou a marca `"pertence ao provedor"`. Sem ela, a recusa
pelo caminho da **leitura de guia** — que responde a um clique de botão —
subiria crua e o FastAPI devolveria `500 Internal Server Error`: exatamente a
forma de falha corrigida em 2026-08-01. Erro de configuração nossa devolve
**502**, como o de provedor desconhecido, e nunca 500.

### 2.3 E uma rede para o que a trava não pega

Nome no formato certo e inexistente de fato — `claude-sonnet-6` digitado
errado, modelo aposentado, modelo não liberado para a conta — passa pela trava
e o fornecedor recusa. Segunda marca em `_SINAIS`, cobrindo as duas formas:
`NotFoundError` / `Error code: 404` (SDK da Anthropic) e `gemini respondeu HTTP
404 para o modelo X` (`ProvedorGemini._conferir_status`, sem SDK).

**Deliberadamente sem a marca `"404"` solta:** número de três dígitos casa por
acidente dentro de texto de terceiro, e a classificação é por substring.

---

## 3. OBS-1 — a causa de cada lote perdido deixou de morrer no log

O segundo defeito, e o mais caro dos dois: a mensagem acima é **fixa**. Ela é a
mesma para conta sem crédito, para modelo de outro provedor e para lote grande
demais, e a instrução que oferece — *"verifique o provedor de IA configurado"* —
é vaga o bastante para mandar o revisor procurar no lugar errado.

A causa real existia. Estava **num lugar só**: o `logger.exception` do worker,
um terminal a que quem clicou quase nunca tem acesso. É a mesma família de
2026-08-01, com uma volta nova — desta vez a informação não deixou de ser
registrada, ela foi **engolida por um `except` que existe por um bom motivo**:
um lote perdido não pode descartar os outros.

`_executar_lotes` passou a devolver as exceções coletadas, e o consumidor
traduz a primeira com `classificar_erro_de_ia` — o mesmo tradutor que o nível da
tarefa já usava, e que ali ninguém chamaria, porque a exceção nunca subiu.

| Antes | Depois |
|---|---|
| *"…a IA recusou ou nao respondeu. Verifique o provedor de IA configurado."* | *"…**O modelo de IA configurado nao existe no fornecedor (404). Confira IA_TEXTO_MODELO…**"* |
| *"…a IA recusou ou nao respondeu. Verifique o provedor de IA configurado."* | *"…**A conta de IA esta sem credito.** Recarregue a conta e tente de novo."* |

Perda **parcial** não mudou: o relatório existe e vale, e causa registrada não
transforma isso em falha.

---

## 4. O que a validação por mutação encontrou

Quatro mutações, e a segunda é a que ensina.

| # | Mutação | Resultado |
|---|---|---|
| 1 | trava de cruzamento desligada | `testar_ia`: 2 vermelhas |
| 2 | `causas.append(e)` apagado (2 lugares) | **`testar_falhas` VERDE**, `testar_e2e` 1 vermelha |
| 3 | marca `"pertence ao provedor"` fora do catálogo | `testar_ia`: 2 vermelhas |
| 4 | marcas de 404 fora do catálogo | `testar_falhas`: 1 vermelha |

**A mutação 2 passou verde no teste que parecia cobri-la.** O motivo é
estrutural, não descuido: as seções 4b/4c do `testar_falhas` **substituem
`_executar_lotes` inteiro** por um dublê. Elas provam o *consumidor* — a
mensagem usa a causa — e não podem, por construção, provar o *produtor*. Quem
pegava a coleta era só o `testar_e2e`, e lá o material gera **um** lote: o
`append` do **pool** — o ramo que roda para revisão real, e o que a #47
percorreu quatro vezes — não era exercitado por ninguém.

Daí a seção **4d**: chama `_executar_lotes` de verdade, com três lotes e um
provedor que sempre quebra, exigindo a causa **de cada um** — e nomeando na
descrição qual ramo cada uma cobre (o lote 1 roda antes do pool, os demais
dentro dele). Com ela, a mutação 2 dá **4 vermelhas**.

---

## 5. O defeito no dublê do meu próprio teste

Nona vez desta família no projeto, e a quarta seguida em que o tropeço é de
quem mede. Ao exigir a **causa** no texto entregue, o `testar_e2e` ficou
vermelho com isto:

```
TypeError: ErroFornecedorIA.__init__() got an unexpected keyword argument 'status'
```

O dublê da seção 4, escrito em 2026-08-03, levantava
`ErroFornecedorIA(..., status=400)`. O parâmetro chama-se **`status_http`**. O
dublê não simulava recusa por falta de crédito coisa nenhuma: ele quebrava na
**construção da própria exceção**.

A seção ficou **verde por três dias** provando que "todos os lotes perdidos =
Falha" — o que é verdade — com um lote que falhava pelo defeito do dublê, não
pela causa que ele existia para simular. O que a deixou passar foi a asserção:
`bool(rev.erro)` é verdadeiro nos dois mundos.

**A regra que fica:** asserção sobre *presença* não distingue o motivo certo do
motivo errado. Onde o teste planta uma causa específica, ele tem de exigir
**aquela** causa na saída — foi só ao pedir a palavra `credito` que o dublê
quebrado apareceu.

---

## 6. O que NÃO foi feito, e por quê

- **Não se adivinha o modelo ao trocar de provedor.** Seria possível cair no
  padrão do provedor novo em vez de recusar. Foi recusado: quem configurou
  `claude-opus-5` e vê o sistema rodar `gemini-3.5-flash` em silêncio recebe
  uma conta e uma qualidade que não escolheu — e a comparabilidade de medição
  entre provedores, que o P2.7 depende, morre sem aviso. Recusar é ruidoso e
  reversível; adivinhar é silencioso e não é.
- **O system prompt não foi tocado.** Continua travado byte a byte na CI.
- **Nenhuma migração, nenhuma coluna nova.** `revisoes_scorm.erro` já existia; o
  que mudou é o que se escreve nela.
- **Nada rodou com IA real.** A #47 é evidência de produção coletada do banco,
  não uma chamada nova. A primeira revisão de verdade na Anthropic segue
  pendente, e ela é o teste que falta.

---

## 7. Medição

**1.638 verificações numeradas** (28 scripts), contra 1.615 na rodada da manhã.
As três que cresceram:

| Script | Antes | Depois | O quê |
|---|---|---|---|
| `testar_ia` | 99 | **111** | MOD-1 nos dois sentidos, o par certo, o modelo desconhecido, a caixa alta e a catalogação em `erros.py` |
| `testar_falhas` | 111 | **121** | §4c (a causa chega, e muda com o motivo) e §4d (quem coleta, nos dois ramos) |
| `testar_e2e` | 88 | **89** | a causa atravessa worker → banco → rota |

Suíte completa de custo zero: **verde**, nenhum script pulado.
