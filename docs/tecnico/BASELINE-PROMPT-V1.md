# Baseline congelada — prompt v1

> Congelada em **2026-08-12**, antes de qualquer alteração de prompt.
> Existe para uma coisa só: **o prompt v2 tem de ser comparado contra estes números**, e
> não contra memória ou impressão. Nada aqui é recalculado — se um número mudar, ele muda
> num documento novo, não neste.

## A ficha

| Campo | Valor congelado |
|---|---|
| **tamanho de lote escolhido** | **100** fragmentos por chamada |
| **prompt** | **v1** — o que existia desde o P1.5, nunca alterado |
| sha256 do v1, com as 4 regras do `MOCK_HISTORICO` | `8b45986c7737b7d90bad57c42ed7af514bd59dd253c54c54bcfb004f95e8fa24` (3.548 chars) |
| sha256 do v1, sem regra nenhuma | `2f94f83e6e845f6f1c579b9259f1b4853f3c9aa51f51fe8eaf416ad0c4cd1bd5` (3.212 chars) |
| sha256 do v1, com o snapshot da revisão #53 (16 regras) | `a4a853745faf66cea6c5bf8b5c6357599cf02312e59bfdb69a361ade550255f7` (5.497 chars) |
| **modelo** | `claude-sonnet-5`, provedor `anthropic` (de `configuracoes_ia`, tipo `texto`) |
| parâmetros de raciocínio | `IA_EFFORT` e `IA_THINKING` **vazios** — nenhum campo enviado · `max_tokens` 64.000 · cache efêmero no prompt |
| **commit** | **`0179da3`** — `app/` inalterado desde `cb9f466` (PROV-1) |
| pacote de referência | revisão **#53**, Operação Alpha SCORM, `0f90a11d572f49dda282769fc2cecb67.zip` |
| cadeia de entrada | 522 fragmentos → 460 após filtros → **436 representantes** · 33.549 chars de texto |
| **recall** | **47,8%** (11/23 do gabarito de regressão) · **55,6%** (15/27 da marcação humana às cegas) |
| **precisão** | **79,4%** total (27/34 julgados item a item) · **100%** considerando só a IA (27/27) |
| falsos positivos | 7 — **todos** das camadas determinísticas (6 do ORT-2, 1 da integridade) |
| **custo** | **US$ 0,5417** na revisão #53 · US$ 0,6157 e US$ 0,5708 nas duas rodadas do experimento |
| latência | 4,3 min (#53) · 251–280 s no experimento |
| apontamentos | 34 na #53 (27 da IA, 6 ORT-2, 1 integridade) · 26,5 e 28,5 no experimento |

## Por que o lote é 100, em uma linha

Venceu em recall nas **duas rodadas independentes** do experimento, contra quatro
alternativas (20, 50, 150, 200), com o melhor custo por ponto de recall em ambas —
US$ 0,0157 e 0,0188 por ponto, contra 0,0189 (50), 0,0194 (200), 0,0211 (20) e 0,0241 (150).
Medição completa na [v3.6](../requisitos/REQUISITOS-v3.6.md); custo da investigação:
US$ 7,15.

## O ruído que qualquer comparação futura tem de respeitar

Dois números medidos, e o segundo é maior que a diferença entre tamanhos de lote:

- **entre execuções da mesma configuração:** 27% dos casos perdidos mudam;
- **entre rodadas separadas por 35 minutos, mesma configuração:** o recall do lote 100 foi
  **39,1% e depois 30,4%** — 8,7 pontos.

Consequência para o v2: **comparar v1 × v2 exige as duas versões na mesma rodada, com
repetição.** Um v2 que marque 35% não é melhor que um v1 de 30% medido ontem — está dentro
do ruído de rodada.

## Os 12 casos que o v1 não acha

A lista de trabalho do v2, do [gabarito de regressão](../../fixtures/gabarito-linguistico.json):

| Família | Casos perdidos pelo v1 |
|---|---|
| **artigo** | ART-01 (`O DRE` → `A DRE`), ART-02 e ART-03 (`a Checklist` → `o Checklist`) — **0 de 3** |
| **construção sintática** | SINT-01, SINT-02, SINT-03 — **0 de 3** |
| **prefixação** | PREF-01 (`super baixa` → `superbaixa`) — **0 de 1** |
| regência | REG-01 (`comparar contra` → `comparar com`) |
| estrangeirismo | ANG-01 (`stress` → `estresse`) |
| grafia desatualizada | ANG-02 (`check-list`) — **descartado pelo filtro; a IA não o vê** |
| tipografia | TIP-01 (`R$1,00` → `R$ 1,00`) |
| abreviação | TIP-02 (`ex:` → `ex.:`) — o v1 achou nas rodadas anteriores e perdeu na #53 |

Artigo, construção sintática e prefixação deram **zero nas três revisões** (#46 Gemini, #49
e #53) — insensíveis a provedor e a ruído de extração. São o alvo declarado do v2.

---

## Comparação v1 × v2 — medida em 2026-08-15 (Etapa 5)

Quatro execuções pagas, **mesma rodada**, lote 100, mesmo pacote, mesmo modelo, mesmo
gabarito. Custo: **US$ 2,28**. Zero lotes perdidos.

| | **v1** | **v2** |
|---|---|---|
| apontamentos (média) | 24,5 | **20,0** |
| recall médio | 34,8% | **37,0%** |
| faixa entre execuções | 30,4–39,1% | 30,4–43,5% |
| desvio | 6,1 pp | 9,2 pp |
| **piso de precisão** | 32–33% | **42–44%** |
| regressões (reescrita da lista de rejeitadas) | **0** | **0** |
| **objetivo indevido** | **0** | **0** |
| falsos positivos novos | 1 (numa execução) | **0** |
| tokens de entrada | 50.441 | **50.441** |
| tokens de saída | 46.209 | **40.146** |
| custo | US$ 0,5703 | **US$ 0,5110** (−10,4%) |
| latência | 243,7 s | **215,0 s** (−11,8%) |

### Os cinco critérios de promoção, um a um

| Critério | Resultado |
|---|---|
| aumentar a detecção de erros reais | **NÃO comprovado** — 2,2 pp de diferença contra 6,1 e 9,2 pp de desvio; as faixas se sobrepõem inteiras |
| não inflar falsos positivos | ✅ v2 teve **zero** nas duas execuções; v1 teve 1 |
| não classificar editorial como objetivo | ✅ **zero `objetivo_indevido` nas quatro execuções**, nas duas versões |
| preservar trecho original literal | ✅ zero regressões nas quatro; `achado_sem_correcao` equivalente (1 × 1) |
| custo e latência aceitáveis | ✅ v2 é **melhor**: −10,4% de custo e −11,8% de tempo |

### Três achados

**O prompt maior não custa entrada.** As quatro execuções reportaram **50.441 tokens de
entrada, idênticos** — o v2 tem 1.465 caracteres a mais, e eles foram inteiros para o cache
(`cache_leitura` subiu de 13.600/17.000 no v1 para 16.036/20.045 no v2). Confirma o achado
da v3.6 por outro caminho: o `cache_control` absorve o tamanho do prompt, e quem manda no
custo é a saída.

**O v2 fala menos e aponta melhor.** 20,0 apontamentos contra 24,5, com o piso de precisão
subindo de 32–33% para **42–44%** — e esta é a única medida em que as duas execuções de cada
versão **não se sobrepõem**. É o efeito esperado da instrução *"só gere apontamento quando
houver evidência textual suficiente"*.

**Mas ele troca o que acha, não acumula.** Perdidos nas **duas** execuções de cada versão:

```
v1: ANG-01 ANG-02 ART-01 ART-02 ART-03 HIF-01 PREF-01 REG-01 SINT-01 SINT-02 SINT-03
v2: ANG-01 ANG-02 ART-01 ART-02 ART-03 CV-02  REG-01  SINT-01 SINT-02 SINT-03 TERM-01
```

O v2 **passou a achar PREF-01 e HIF-01** — prefixação era uma das três famílias com zero
absoluto em todas as revisões anteriores, e é alvo declarado do v2. Em troca, **perdeu CV-02
(concordância verbal) e TERM-01 (terminologia)**, que o v1 achava.

**Artigo (0/3) e construção sintática (0/3) continuam em zero nas duas versões.** A
instrução explícita não bastou para essas duas famílias.

### Recomendação: **corrigir o v2 — não promover, não descartar**

O critério de promoção é aumentar a detecção, e isso não se sustenta com n=2. O que se
sustenta é: **mais barato, mais rápido, mais preciso por apontamento, sem nenhum efeito
adverso** — e com um ganho real numa família-alvo, pago com perda em outra.

O padrão continua **v1**. Dois caminhos, e o segundo é o que eu faria:

1. **mais repetições** (4 por versão, ~US$ 2,30) para sair do empate estatístico;
2. **v2.1 antes de medir de novo**: manter o que funcionou e recuperar o que se perdeu —
   `CV-02` e `TERM-01` caíram junto com a instrução nova, e o texto do v2 não diz nada que
   justifique perder concordância verbal. É mais barato ajustar o texto do que comprar
   repetição para confirmar um empate.

---

## PRO-3 + Etapa 8 — medidos em 2026-08-17, na mesma rodada

O caminho 2 foi executado: o v2 foi **corrigido no lugar** (possível porque nenhuma
revisão real gravou `prompt_versao='v2'` — 54 revisões, todas nulas; sha novo
`8d5b8536…`, o antigo `023d1c98…` fica registrado acima) e remedido contra o v1 na
mesma rodada em que os **três provedores** rodaram contra o gabarito. 12 execuções
pagas, lote 100, mesmo pacote (#53), zero lotes perdidos, **US$ 4,72** (teto de gasto
real de US$ 8, não atingido). Decisões e leituras na
[v4.3](../requisitos/REQUISITOS-v4.3.md).

### v1 × v2 corrigido (anthropic/claude-sonnet-5, n=2)

| | **v1** | **v2 corrigido** |
|---|---|---|
| apontamentos (média) | 28,5 | 26,5 |
| recall médio | **37,0%** | 34,8% |
| faixa entre execuções | 30,4–43,5% | **17,4–52,2%** |
| piso de precisão | 28–31% | 17–40% |
| regressões · objetivo indevido | 0 · 0 | 0 · 0 |
| falsos positivos novos | 1 (NEG-07, numa exec.) | **0** |
| tokens de entrada | 50.441 (idênticos) | 50.441 |
| custo médio | US$ 0,5986 | **US$ 0,5725** |

**O PRO-3 fez o que prometeu, caso a caso:** `TERM-01` 0/2 → **2/2** (o v1 nesta
rodada: 1/2), `CV-02` 0/2 → **1/2** (o v1 nesta rodada: **0/2**), `CV-01` → 2/2,
`HIF-01` mantido 2/2, `PREF-01` mantido 1/2 — e `REG-01` achado **pela primeira vez
em qualquer medição** (1/2). Em troca, `MAI-01` caiu a 0/2 e `TIP-02` a 0/2.

**E a promoção continua sem base:** 34,8% × 37,0% é empate dentro dos 8,7 pontos de
ruído, e a faixa do v2 corrigido — **34,8 pontos entre duas execuções idênticas**
(17,4% e 52,2%, o pior e o melhor números já medidos para lote 100) — é o maior
desvio da série. Com n=2, escolher entre v1 e v2 seria sorteio. **O padrão segue v1.**

### Os três provedores contra o gabarito (prompt v1, n=2)

| | anthropic `claude-sonnet-5` | gemini `gemini-3.5-flash` | openai `gpt-5.6-terra` |
|---|---|---|---|
| recall médio (faixa) | **37,0%** (30,4–43,5) | 28,3% (26,1–30,4) | 32,6% (26,1–39,1) |
| apontamentos (média) | 28,5 | 24,5 | 29,0 |
| piso de precisão | 28–31% | 24–29% | 19–33% |
| regressões | 0 | 0 | 0 |
| **objetivo indevido** | **0** | 0 | **3** (ANG-01; PREF-01, SINT-02) |
| Regra do Cliente (RC-01) | **2/2** | 1/2 | 0/2 |
| tokens de saída (média) | ~49.000 | ~29.700 | ~13.400 |
| custo médio por execução | US$ 0,5986 | US$ 0,3395 (−43%) | US$ 0,2524 (−58%) |
| latência média | ~227 s | ~75 s | ~86 s |

**Cada um enxerga uma família que os outros não:** o Gemini achou `CV-01` e `CV-02`
**2/2** (concordância verbal — o ponto fraco do Sonnet nesta rodada) e registrou o
**primeiro acerto de artigo de todas as medições** (`ART-01`, uma vez); a OpenAI achou
`SINT-01/02/03` (construção sintática, **zero absoluto** em todas as medições
anteriores de qualquer provedor) e a tipografia `TIP-01/02/03`. Nenhuma diferença de
recall sai da faixa de ruído. A OpenAI é a única que produz **objetivo indevido** —
apontamento que nasceria auto-aplicável sem correção única segura — o que a
desqualifica como revisora principal enquanto isso não mudar; como segunda opinião,
é a mais barata da mesa.
