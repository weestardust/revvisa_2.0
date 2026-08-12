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
