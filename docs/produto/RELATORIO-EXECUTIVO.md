# Relatório Executivo — Sistema de Revisão de SCORM por IA

> Emissão: 2026-07-26 · **Adendo de custo da revisão de tela: 2026-08-02**
> Autor: sessão de desenvolvimento assistido
> Base de medição original: 8 revisões, 4 pacotes SCORM reais de origens distintas,
> modelo `claude-sonnet-5`
> Base do adendo: revisão #40, curso Storyline de 173 telas, modelo `gemini-3.5-flash`

---

## 0. Adendo de 2026-08-02 — a revisão de tela existe e está medida

**O que mudou desde a emissão original:** o sistema passou a analisar as
**telas** do curso, não só o texto. E o relatório passou a mostrar, em cada
apontamento, **o print da tela** onde o problema está — o revisor clica e vê.

| Indicador novo | Valor medido |
|---|---|
| Custo por tela analisada | **US$ 0,0077** |
| Revisão completa de um curso de 173 telas (texto + telas + parecer) | **≈ US$ 1,90** (≈ R$ 10) |
| Apontamentos com o print da tela disponível | **98%** (103 de 105) |
| Apontamentos com o nome da tela identificado | **98%** (103 de 105) |

Detalhamento na [seção 3.0](#30-revisão-de-tela--medição-de-2026-08-02).
Os limites honestos do que a revisão de tela alcança estão na
[seção 5.1](#51-o-que-a-revisão-de-tela-alcança-e-o-que-não-alcança) — **leia
essa seção antes de prometer a capacidade em reunião comercial.**

---

## 1. Sumário executivo

O sistema está **funcional de ponta a ponta**: o revisor faz login, seleciona cliente e
projeto, envia o pacote SCORM, acompanha o processamento em tempo real, analisa os
apontamentos na tela, aceita ou rejeita cada um e exporta o relatório em Excel.

**Três números que resumem o estado:**

| Indicador | Valor medido |
|---|---|
| Tempo de revisão de um curso médio (868 textos) | **2 min 37 s** |
| Custo por revisão desse curso | **US$ 0,74** (preço promocional vigente) |
| Sobreposição entre duas revisões do mesmo curso | **52%** |

Os dois primeiros são bons e melhoraram 4× nesta sessão. **O terceiro é o principal
achado deste relatório e exige decisão de produto** — está detalhado na seção 4.

> **Nota de 2026-08-03 sobre os números acima:** eles são a medição de 26/07 com
> `claude-sonnet-5`. Desde 2026-08-01 o sistema roda no **`gemini-3.5-flash`**, e a mesma
> revisão de texto custa **US$ 0,13 a US$ 0,52**. Os valores originais ficam porque são a
> base de comparação de tudo que veio depois; o custo atual está na seção 3.0.

---

## 2. Desempenho: tempo de execução

### 2.1 Onde o tempo é gasto

Medição do curso de 43 MB (868 fragmentos de texto):

| Etapa | Tempo | Proporção |
|---|---|---|
| Descompactar, varrer 72 arquivos e extrair 868 textos | **2 s** | 0,3% |
| Deduplicar e preparar lotes | < 1 s | — |
| **Chamadas à IA (9 lotes)** | **151 s** | **96%** |
| Gravar 37 apontamentos no banco | < 1 s | — |
| **Total** | **157 s** | |

**O código próprio não é o gargalo.** Praticamente todo o tempo é espera pela resposta
da IA. Qualquer otimização de tempo passa por como essas chamadas são feitas, não por
melhorar o processamento local.

### 2.2 O ganho obtido nesta sessão

A implementação original enviava um lote, esperava a resposta, enviava o próximo. Como os
lotes são independentes, passaram a ser enviados em paralelo:

| | Antes (em fila) | Depois (paralelo) | Ganho |
|---|---|---|---|
| Fase de IA | 625 s | **151 s** | 4,1× |
| Tempo total da revisão | 11 min 04 s | **2 min 37 s** | **4,2×** |
| Custo | US$ 1,25 | US$ 1,11 | igual (variação normal) |
| Qualidade | 29 achados | 36 achados | igual (ver seção 4) |

**Ganho de 4,2× sem custo adicional e sem perda de qualidade.**

Detalhe de implementação que preserva a economia: o primeiro lote é enviado **isolado**,
porque é ele que grava o cache do prompt (instruções + regras do cliente, ~2.500 tokens).
Os oito seguintes vão em paralelo e leem esse cache a 10% do preço. Se todos saíssem
juntos, nenhum encontraria o cache e o prefixo seria cobrado nove vezes.

### 2.3 Projeção por tamanho de curso

| Curso | Textos distintos | Lotes | Tempo estimado | Custo estimado¹ |
|---|---|---|---|---|
| Pequeno | ~120 | 2 | **~35 s** | US$ 0,08 |
| Médio | ~820 | 9 | **~2,5 min** | US$ 0,74 |
| Grande | ~3.000 | 30 | **~6 min** | US$ 2,70 |
| Muito grande | ~8.000 | 40² | **~8 min** | US$ 3,60 |

¹ Preço promocional vigente do Sonnet 5. Ver seção 3.2.
² Teto de segurança configurado: acima de 40 lotes a revisão conclui como **parcial**,
para evitar custo inesperado. O limite é ajustável.

### 2.4 Como acelerar ainda mais

| Alavanca | Ganho | Custo | Risco |
|---|---|---|---|
| ✅ **Paralelizar lotes** — *implementado* | **4,2×** | zero | nenhum |
| Aumentar o paralelismo (6 → 10) | ~1,3× | zero | erros 429 de limite de taxa |
| Reduzir o raciocínio do modelo | ~2× | −50% | **perda de qualidade — ver 4.3** |
| Lotes maiores (100 → 200 textos) | ~1,3× | pequena redução | resposta truncada |
| Triagem prévia com modelo leve | variável | −40% | complexidade de implementação |

**Meta proposta para o RNF-001:** 95% das revisões concluídas em até **10 minutos**. A meta
vigente no caderno é 12 horas, herdada da época em que o limite de upload era 10 GB.

---

## 3. Custo

> **Adendo de 2026-08-02 — revisão de tela (análise visual).** As seções 3.1 a
> 3.6 abaixo são da medição original de 2026-07-26, com `claude-sonnet-5`, e
> cobrem apenas a **revisão de texto**. A partir de 2026-08-02 o sistema
> também analisa as **telas do curso**, e o custo disso está medido na
> **[seção 3.0](#30-revisão-de-tela-medição-de-2026-08-02)**, logo abaixo.
> Desde 2026-08-01 o provedor em uso é o **Google Gemini**, não a Anthropic.

### 3.0 Revisão de tela — medição de 2026-08-02

A revisão de tela responde a uma pergunta que a revisão de texto não alcança:
**o material está certo do jeito que o aluno o vê?** Erro de layout, texto
cortado, elemento sobreposto e desalinhamento não existem no texto — existem no
desenho da tela.

#### O que foi medido

Curso real de e-learning, **173 telas**, feito em Articulate Storyline. As
capturas vêm do próprio Storyline (exportação de tradução), em 1920×1080 — não
há renderização nossa envolvida.

| Medida | Valor |
|---|---|
| Custo por tela analisada | **US$ 0,0077** |
| Curso de 173 telas | **US$ 1,33** |
| Curso de 60 telas (porte comum) | **US$ 0,46** |
| Tempo por lote de 4 telas | ~15 a 30 s |

Modelo `gemini-3.5-flash`, 4 telas por chamada.

#### Custo total de uma revisão completa (medido, revisão #40)

| Etapa | Tokens | Custo |
|---|---|---|
| Revisão de texto (864 fragmentos) | 106.046 | US$ 0,515 |
| Revisão de tela (24 telas analisadas¹) | 31.756 | US$ 0,122 |
| Parecer andragógico | 17.518 | US$ 0,062 |
| **Total da revisão** | **155.320** | **US$ 0,64** |

¹ A execução parou no 7º lote por uma indisponibilidade momentânea do
fornecedor (HTTP 503). Extrapolando para as 173 telas, a revisão completa sairia
por **≈ US$ 1,90**.

#### Em reais, para dimensionar

A **US$ 1 ≈ R$ 5,50**, uma revisão completa de um curso grande (texto + 173
telas + parecer) custa **cerca de R$ 10**. Uma hora de revisor custa múltiplos
disso.

#### O que a revisão de tela encontrou que a de texto não encontraria

Exemplos reais da primeira execução:

- um **caractere "ç" solto**, flutuando abaixo da linha do título — repetido em
  três telas diferentes;
- **bordas quadradas verdes** em volta dos ícones da barra superior.

Nenhum dos dois aparece no texto do curso. São defeitos de montagem visual — o
tipo de defeito que, antes desta medição de 2026-08-02, saía do sistema sem
apontamento e dependia de alguém abrir o curso tela a tela.

#### Limites que precisam ser ditos

1. **A revisão de tela depende de o material trazer as capturas.** Hoje isso
   vale para cursos feitos em **Storyline** (via exportação de tradução). PPTX,
   legendas e pacotes SCORM comuns **não trazem captura** e, portanto, não têm
   revisão de tela.
2. **O sistema não "abre" o curso para fotografá-lo.** Foi construída a
   capacidade técnica de capturar tela por navegador (seção 5.1), mas ela não
   funciona para cursos de autoria: um curso Storyline é uma aplicação que
   avança por interação, e chegar da tela 7 à tela 68 exigiria simular o aluno
   respondendo tudo — isso é automação de teste, um projeto próprio.
3. **O achado visual nunca é corrigido automaticamente.** Corrigir layout é
   mexer em código de estilo; o sistema aponta e o profissional decide.
4. **A revisão de tela vem desligada de fábrica** e é ligada por configuração.
   173 telas equivalem a várias revisões de texto em custo — ninguém deve
   descobrir isso pela fatura.

### 3.1 Medições reais (revisão de texto)

| Revisão | Pacote | Textos | Entrada | Cache lido | Saída | Custo¹ |
|---|---|---|---|---|---|---|
| #6 | builder (21 MB) | 119 | 7.718 | 2.486 | 6.036 | **US$ 0,08** |
| #8 | CAIXA (43 MB) | 821 | 75.472 | 19.888 | 58.566 | **US$ 0,74** |

¹ Preço promocional vigente. Com o preço cheio: US$ 0,115 e US$ 1,11.

**A saída domina o custo.** No curso médio, a saída representou 79% do valor. E há um dado
importante: com apenas 36 apontamentos gerados, os 58.566 tokens de saída significam
**~1.600 tokens por apontamento**, quando o texto de um apontamento ocupa ~200. Ou seja,
**cerca de 85% da saída é raciocínio interno do modelo**, não conteúdo entregue.

### 3.2 ⚠️ Alerta de preço

O Sonnet 5 está em **preço promocional até 31/08/2026**: US$ 2 / US$ 10 por milhão de
tokens, contra US$ 3 / US$ 15 do preço cheio.

**A partir de 01/09/2026 o custo por revisão sobe cerca de 50%** sem que nada mude no
sistema. Vale considerar isso em qualquer projeção comercial.

### 3.3 Comparação entre modelos

Mesmo volume de tokens do curso médio (821 textos), para comparação direta:

| Modelo | Preço (entrada/saída por Mtok) | Custo da revisão | Perfil |
|---|---|---|---|
| **Haiku 4.5** | US$ 1 / US$ 5 | **US$ 0,37** | Mais rápido e barato. Adequado a triagem, não a julgamento linguístico fino |
| **Sonnet 5** *(em uso)* | US$ 2 / US$ 10 promocional<br>US$ 3 / US$ 15 cheio | **US$ 0,74**<br>US$ 1,11 | Melhor equilíbrio. Entregou os achados de domínio (terminologia ANBIMA, semântica de "sócios PJ") |
| **Opus 5** | US$ 5 / US$ 25 | **US$ 1,85** | Maior capacidade de raciocínio. Indicado se a medição contra gabarito mostrar recall insuficiente |
| Fable 5 | US$ 10 / US$ 50 | US$ 3,70 | Fora de proporção para esta tarefa |

⚠️ **Ressalva metodológica:** a tabela mantém os tokens fixos para permitir comparação,
mas modelos diferentes geram volumes de saída diferentes (raciocinam mais ou menos). Os
valores são ordem de grandeza, não previsão exata. **Não medimos qualidade comparativa
entre modelos** — fazê-lo exige o gabarito (seção 6.2).

### 3.4 Projeção de custo mensal

Considerando distribuição de 50% cursos pequenos, 40% médios e 10% grandes:

| Volume mensal | Preço promocional | Preço cheio (após 31/08) | Com Batch API¹ |
|---|---|---|---|
| 10 cursos | US$ 5 | US$ 7 | US$ 4 |
| 50 cursos | US$ 24 | US$ 36 | US$ 18 |
| 200 cursos | US$ 96 | US$ 145 | US$ 72 |
| 1.000 cursos | US$ 480 | US$ 725 | US$ 363 |

¹ A Batch API oferece **50% de desconto** com latência de até 24 h. Inútil para revisão
interativa, adequada para processar acervo em lote durante a noite.

**Conclusão de custo: não é o fator limitante.** Mesmo a 200 cursos por mês, o gasto com
IA fica na ordem de US$ 150. O custo relevante do projeto continua sendo o
desenvolvimento e o tempo dos revisores.

### 3.5 Esclarecimento: "plano" da Anthropic e "revisão sem custo"

Pergunta recorrente: qual plano contratar, e se é possível zerar o custo de IA tendo uma
"IA revisora interna". Duas confusões valem desfazer.

**Não existe "plano" a escolher aqui — é billing por uso.** Os planos Pro/Team/Enterprise
da Claude.ai são assentos para uso humano na interface de chat (SSO, controles admin,
retenção de dados) e não se aplicam a um sistema que chama a API programaticamente. O que
o sistema usa — e o que está medido nas seções 2 e 3 — é a **API paga por token
consumido**, sem assinatura fixa. "Empresarial" nesse contexto (billing corporativo,
faturamento consolidado) é uma configuração de conta, não uma alavanca de custo por
revisão.

**"IA revisora interna" é exatamente o que já existe** — um serviço próprio, dentro da
infraestrutura da Revvo, que chama a API da Anthropic. É interno no sentido de pertencer
ao produto; o custo por token cobrado pela Anthropic continua existindo (é o que a seção 3
mede). **Custo zero de inferência só existiria trocando o Claude por um modelo open-weight
auto-hospedado** — troca-se custo por token por custo de GPU/infraestrutura própria, com
qualidade de detecção desconhecida (nada medido) e manutenção adicional. Não recomendado:
a conclusão da seção 3.4 já é que o custo de IA não é o fator limitante do projeto, então
essa troca reduziria previsibilidade sem resolver um problema real.

**Alavancas de redução de custo que já se aplicam aqui**, todas já registradas neste
relatório:

| Alavanca | Onde já está medido/decidido |
|---|---|
| Cache de prompt (instruções + regras do cliente) | §2.2 — 8 dos 9 lotes já leem do cache |
| Batch API (−50%, latência até 24h) | §3.4 — não serve para revisão interativa |
| Modelo mais barato por tipo de checagem (Haiku para objetiva, Sonnet/Opus para julgamento) | §3.3 — comparação feita, mas recall por modelo depende do gabarito (§6.2) |

Nenhuma alavanca nova além destas três é necessária agora; a pendência é medir recall por
modelo (item 6 da seção 7), não buscar mecanismo de custo zero.

### 3.6 Comparação com outros fabricantes (Google Gemini, OpenAI, GitHub Copilot)

Pesquisa feita em 2026-07-27 (preço vigente nessa data — todos os três fabricantes revisam
tabela com frequência; fontes ao final desta seção). Mesma metodologia da §3.3: tokens fixos
do curso médio medido (821 textos — 75.472 de entrada nova, 19.888 lidos de cache, 58.566 de
saída), preço de cache aproximado a 10% do preço de entrada nos três fabricantes (padrão que
os três praticam). **Validação do método:** aplicada ao Sonnet 5 promocional, a fórmula
reproduz exatamente os US$ 0,74 já medidos na §3.1.

| Fabricante | Modelo | Entrada / Saída (por Mtok) | Custo do curso médio |
|---|---|---|---|
| Anthropic *(em uso)* | Haiku 4.5 | $1 / $5 | US$ 0,37 |
| Anthropic *(em uso)* | **Sonnet 5** | $2 / $10 (promo) | **US$ 0,74** |
| Google | Gemini 3.5 Flash-Lite | $0,30 / $2,50 | US$ 0,17 |
| Google | Gemini 3.6 Flash | $1,50 / $7,50 | US$ 0,56 |
| OpenAI | GPT-5.6 Luna | $1 / $6 | US$ 0,43 |
| Google | Gemini 3.1 Pro | $2 / $12 | US$ 0,86 |
| OpenAI | GPT-5.6 Terra | $2,50 / $15 | US$ 1,07 |
| Anthropic | Opus 5 | $5 / $25 | US$ 1,85 |
| OpenAI | GPT-5.6 Sol | $5 / $30 | US$ 2,14 |
| Anthropic | Fable 5 | $10 / $50 | US$ 3,70 |

**Projeção mensal (200 cursos/mês, mesma mistura pequeno/médio/grande da §3.4)**, extrapolada
do custo do curso médio pela mesma razão observada entre o Sonnet promocional e o valor
blended da §3.4 (0,65×):

| Fabricante | Tier econômico | Tier equivalente ao Sonnet | Tier frontier |
|---|---|---|---|
| Anthropic | Haiku ≈ US$ 48 | **Sonnet ≈ US$ 96** *(em produção)* | Opus ≈ US$ 240 · Fable ≈ US$ 481 |
| Google | Flash-Lite ≈ US$ 22 | Gemini 3.6 Flash ≈ US$ 73 | Gemini 3.1 Pro ≈ US$ 112 |
| OpenAI | Luna ≈ US$ 56 | GPT-5.6 Terra ≈ US$ 139 | GPT-5.6 Sol ≈ US$ 278 |

**Leitura:** no tier equivalente ao que já roda em produção, Gemini 3.6 Flash sairia mais
barato (~US$ 73 vs. US$ 96) e GPT-5.6 Terra mais caro (~US$ 139). A diferença entre o extremo
mais barato e o mais caro da tabela toda (US$ 22 a US$ 481/mês) é pequena em impacto de
negócio frente à conclusão já registrada na §3.4 ("não é o fator limitante") — e, mais
importante, **nenhum desses fabricantes tem recall medido contra o gabarito** (§6.2): trocar
de fabricante por economia de dezenas de dólares por mês, sem medir qualidade, é o mesmo erro
metodológico já apontado na §3.3 para trocar de modelo dentro da própria Anthropic.

**GitHub Copilot não é comparável do mesmo jeito.** Desde 01/06/2026 o Copilot cobra por
token consumido via "AI Credits", ao preço do modelo por trás (pode ser GPT, Claude ou
Gemini) — mas esse consumo acontece **dentro do produto Copilot** (chat/agent mode no IDE,
chat no GitHub.com), não por uma API HTTP genérica que um worker Celery possa chamar em lote
como este sistema já faz com `anthropic.Anthropic()`. Não existe rota equivalente a
`POST /v1/messages` no Copilot para este tipo de automação de backend. Soma-se a assinatura
de assento obrigatória (Business US$ 19/usuário/mês, Enterprise US$ 39/usuário/mês — por
pessoa, não por revisão, o que não faz sentido para este caso de uso). Na prática, "usar
Copilot" aqui equivaleria a usar o fabricante por trás dele (ex. OpenAI, já na tabela acima)
direto pela API, só que com um markup de assento por cima, sem necessidade.
**Não recomendado como opção para este pipeline.**

**Fontes** (pesquisa web em 2026-07-27; preços mudam com frequência, revalidar antes de
decisão de compra): [Gemini API Pricing — Google (oficial)](https://ai.google.dev/gemini-api/docs/pricing) ·
[OpenAI API Pricing — BenchLM.ai](https://benchlm.ai/openai/api-pricing) ·
[Gemini API Pricing — BenchLM.ai](https://benchlm.ai/google/api-pricing) ·
[GitHub Copilot is moving to usage-based billing — GitHub Blog (oficial)](https://github.blog/news-insights/company-news/github-copilot-is-moving-to-usage-based-billing/).

---

## 4. Qualidade da revisão

### 4.1 O que o sistema encontra bem

Exemplos reais extraídos das revisões, em curso corporativo do setor financeiro:

**Conhecimento de domínio**
> `CPA – Certificado Profissional ANBIMA` → **`Certificação Profissional ANBIMA`**
> *O nome oficial da certificação da ANBIMA é "Certificação", não "Certificado".*

**Precisão semântica**
> `sócios PJ` → **`sócios de PJ`**
> *"Sócios PJ" sugere que os próprios sócios são Pessoa Jurídica, contradizendo o
> conteúdo posterior, que os trata como pessoas físicas.*

**Consistência interna do curso** — exigiu cruzar informação de todo o material:
> `Escala: Tenho Insegurança · Regular · Bom · Domínio`
> *Os rótulos não coincidem com as opções reais de autoavaliação ("Tenho insegurança",
> "Boa segurança", "Tenho domínio").*

Esse é um **defeito de conteúdo real**, não uma questão de estilo.

**Conteúdo não finalizado publicado** — em pacote de outra ferramenta, **52 apontamentos
de severidade Alta**: Lorem Ipsum em 5 telas, um modal inteiro de preenchimento e o
`<title>` da página com o valor padrão da ferramenta (`Document`). **Esse curso havia
passado por revisão humana.**

**Regras do cliente** aplicadas com generalização: a regra "o botão de avanço deve se
chamar Avançar" capturou as variações `Próximo Cliente`, `Próxima tela` e `Próxima Página`
em arquivos diferentes.

### 4.2 🔴 O achado crítico: as revisões não são reproduzíveis

**Experimento executado:** três revisões do **mesmo pacote**, com a **mesma configuração**
(revisões #8, #9 e #10).

| | #8 | #9 | #10 |
|---|---|---|---|
| Problemas distintos encontrados | 36 | 24 | 29 |

| Métrica | Valor |
|---|---|
| Média por execução | 29,7 |
| Amplitude | 24 a 36 (**variação de 50%**) |
| Sobreposição média entre pares | **58%** |
| **União das 3 execuções** | **54 problemas distintos** |
| **Núcleo — presentes nas 3** | **11 problemas (20% da união)** |
| Cobertura de UMA execução | **55% da união** |

A comparação usa casamento tolerante (texto semelhante), e a inspeção manual confirma que
são problemas genuinamente diferentes, não o mesmo achado reescrito.

**A descoberta mais útil é a existência de um núcleo estável.** Os 11 problemas
encontrados nas três execuções são justamente os de maior valor:

- os três marcadores de conteúdo não finalizado (`[DEFINIR COM DI]`, "rascunho da tela",
  "confirmar com o cliente");
- a escala que não coincide com as opções de autoavaliação;
- o anglicismo `INICIAR ASSESSMENT`;
- **as duas violações de regra do cliente** (`Próximo Cliente`, `Próxima tela`);
- a quebra de paralelismo entre as descrições de dimensão.

Ou seja: **o que importa é achado de forma confiável; a variação está nos apontamentos
marginais** — vírgulas, ajustes finos de clareza, preferências de estilo.

**Consequências práticas:**

1. **Uma execução encontra ~55% do que três execuções encontram.** O recall real contra a
   lista verdadeira de erros continua desconhecido — depende do gabarito.
2. **Dois revisores que processem o mesmo curso recebem relatórios diferentes.** Os
   achados graves coincidem; os menores, não.
3. **A meta "detectar 80% dos erros conhecidos" precisa ser medida em várias execuções**
   para não oscilar.
4. **Regenerar após rejeições trará achados novos**, não apenas os aprovados.

**Mitigação: execução múltipla com união dos resultados.** O sistema já deduplica por
conteúdo, então a união é automática.

| Estratégia | Problemas encontrados | Custo (curso médio) |
|---|---|---|
| 1 execução | ~30 | US$ 0,74 |
| 2 execuções | ~44 (+47%) | US$ 1,48 |
| 3 execuções | 54 (+80%) | US$ 2,22 |

Com o paralelismo já implementado, o tempo cresce pouco. **Recomendação: duas execuções**
— captura a maior parte do ganho com o menor acréscimo de custo.

Observação técnica: os modelos Claude 5 não expõem mais parâmetros de amostragem
(`temperature`), então não há como forçar determinismo por configuração.

### 4.3 Sobre a redução de esforço de raciocínio

Ao comparar o esforço padrão contra `medium` (pacote `builder.zip`), a contagem caiu de 13
para 8 achados. Os 8 mantidos eram **todos** de detecção por padrão (Lorem Ipsum); os 5
perdidos eram **todos** os que exigem julgamento — incluindo uma violação de regra do
cliente.

Cheguei a considerar essa comparação inconclusiva, por estar dentro da faixa de variação
medida na seção 4.2. **O dado do núcleo estável muda a leitura:** as violações de regra do
cliente aparecem nas **três** execuções com esforço padrão — são achado confiável, não
marginal. Perdê-las com `medium` é, portanto, sinal de efeito real do esforço, e não
flutuação.

**Decisão: manter o esforço padrão.** A economia de 52% não compensa perder justamente as
regras de estilo do cliente, que são o diferencial contratado. Uma medição definitiva
exigiria 3 execuções por configuração no mesmo pacote (~US$ 5); a evidência atual já
aponta na mesma direção.

### 4.4 Falsos positivos

Não houve falso positivo nas revisões analisadas — todos os apontamentos correspondiam a
problemas reais. Dois apontamentos vindos de arquivo de código (`engine.js`) tinham baixo
valor: fragmentos de texto fora de contexto, com sugestão vaga. São ruído, não erro.

O sistema já classifica esses casos como **não aplicáveis automaticamente**.

---

## 5. Cobertura por ferramenta de autoria

### 5.1 O que a revisão de tela alcança — e o que não alcança

*Seção acrescentada em 2026-08-02. É a que evita uma promessa que o produto não
cumpre.*

> **⚠️ Corrigida em 2026-08-03.** A versão anterior desta tabela dizia que SCORM e
> curso publicado por link **não** têm revisão de tela, e a 5.2b dizia que o
> Storyline era "a única" origem com ela. As duas afirmações deixaram de ser
> verdade em **2026-08-02**, quando o renderizador foi ligado ao pipeline
> (`_montar_telas`, no worker). Ficaram erradas por um dia — e o erro era **para
> menos**: negavam uma capacidade que existe. É a mesma classe do achado DOC-1 que
> a 5.2b registra, na direção oposta.

| Origem do material | Revisão de tela | Por quê |
|---|---|---|
| **Storyline**, via exportação de tradução | ✅ **melhor caso** | O Storyline já exporta um print de cada tela, em 1920×1080, no estado real montado pelo autor. Nenhuma renderização nossa chega perto — é a origem preferencial sempre que existir |
| **SCORM empacotado** | ✅ **com ressalva de navegação** | O pacote é servido num navegador automático e cada tela é capturada. Medido em SCORM real: **17 telas em 45 s**. A ressalva é a de sempre — telas que só existem depois de o aluno interagir não são alcançadas |
| **Curso publicado na web (link)** | ✅ **com ressalva de navegação** | Desde 2026-08-02 o download traz folha de estilo e imagem **quando as telas são pedidas** — sem isso a captura sairia sem layout, e a IA analisaria uma aparência que o aluno nunca vê |
| PPTX, DOCX comum, legenda | ❌ não | Não existe tela nesses formatos. A caixa "Telas" marcada aqui é **ignorada sem custo**, e o relatório declara que não havia o que olhar |

**A ressalva de navegação, que é a que importa numa reunião comercial:** o
sistema captura as telas que consegue **alcançar sem responder o curso**. A
captura não clica, não digita e não preenche.

> Um curso Storyline publicado é **uma aplicação**, não um conjunto de páginas.
> Medido no curso real da CAIXA: **68 telas dentro de um único arquivo**, e o botão
> "próximo" só libera depois que o aluno digitou o nome, escolheu avatar, cargo,
> certificações e completou a autoavaliação. Um robô que apenas clica em
> "próximo" **para na 7ª tela**. Chegar às outras 61 significa simular um aluno
> respondendo o curso inteiro — isso é automação de teste, que é outro projeto,
> com outro orçamento.

Duas consequências medidas, e nenhuma delas aparece na tabela acima:

1. **Quantas telas saem depende do curso, não da ferramenta.** Pacote com um
   `.html` por tela entrega uma captura por página; pacote com tudo num arquivo só
   depende de o curso aceitar um atalho de navegação (`#1`, `#2`…). Quando não
   aceita, a captura para onde o aluno pararia.
2. **Tela com rolagem interna é descartada da análise visual** acima de 25% de
   texto fora da imagem, por decisão registrada. O texto dela **continua sendo
   revisado** pelo caminho de texto, e o revisor recebe o nome da tela para
   conferir o visual à mão.

**O que isso significa na prática comercial:** a revisão de tela funciona hoje
para **Storyline via tradução** (o melhor caso, e a ferramenta principal da
Revvo), e para **SCORM e curso publicado** na medida em que as telas sejam
alcançáveis sem interação. Para PPTX, DOCX comum e legenda a entrega continua
sendo revisão de texto — que é o produto original e permanece intacto.

#### Uma exceção medida: o curso feito no motor da própria Revvo

Em 2026-08-02 o curso da CAIXA (motor próprio da Revvo) foi varrido tela a tela
para testar a hipótese. Resultado: **as 67 telas foram capturadas com conteúdo
real, em 2 minutos**. Funciona porque o motor é da casa e traz um atalho de
navegação que a própria Revvo escreveu.

Duas ressalvas que impedem transformar isso em promessa:

1. **A cobertura de 100% não se repete em outro curso.** O atalho são três linhas
   específicas deste motor; qualquer curso de outra ferramenta volta ao problema
   de navegação descrito acima. O que se repete é a captura em si: num SCORM real
   saíram **17 telas em 45 s** sem atalho nenhum — menos que o total do curso, e
   muito mais que zero.
2. **20,5% do texto do curso não cabe na captura.** As telas têm rolagem
   interna: a tela de relatório final esconde **83%** do próprio conteúdo abaixo
   da área visível. Uma análise visual dessa tela olharia menos de um quinto
   dela — e não teria como saber disso.

O caminho recomendado não é engenharia reversa: é **pedir à equipe do motor um
modo de listagem de telas**, do mesmo jeito que já está acordado para o Builder.
Custa menos e não quebra na próxima versão do curso.

**Correção de material anterior:** o caderno de requisitos e o backlog afirmam
que "renderizar a tela" destrava cinco perguntas — texto×imagem, UX, "o botão
funciona", "o vídeo dá play" e "o modal abre". **Capturar tela destrava, no
máximo, a primeira.** As outras três são interação, não fotografia. Esses
documentos precisam ser corrigidos antes de virarem material de apresentação.

### 5.2 Cobertura de extração de texto

> **⚠️ Esta seção foi corrigida em 2026-08-03. A medição de 26/07 abaixo continua válida
> como registro histórico, mas a conclusão que ela sustentava — "o sistema não atende
> clientes que usam Storyline" — deixou de ser verdade em 26/07 (mesmo dia) e hoje é o
> oposto do estado real: Storyline é a ferramenta MELHOR coberta do conjunto.** O texto
> antigo permaneceu no documento por sete dias e chegou a ser o "principal risco de escopo
> do projeto" de um material de apresentação. A correção está em **5.2b**, logo abaixo.

Quatro pacotes reais analisados sem custo de IA, por ferramenta de diagnóstico criada para
isso (`perfilar.bat`) — **medição de 2026-07-26, antes da leitura de JSON**:

| Pacote | Origem | Textos extraídos | Elegíveis a correção automática | Situação **naquela data** |
|---|---|---|---|---|
| CAIXA | Gerado por IA | 868 | **77%** | ✅ Coberto |
| builder | Ferramenta própria | 235 | **72%** | ✅ Coberto |
| gomo | Gomo | 2.004 | 17% | ⚠️ Conteúdo provável em arquivos `.json` não lidos |
| storyline | Articulate Storyline | 25 | 28% | 🔴 Conteúdo é um JSON dentro de string JavaScript |

O diagnóstico da época: o caderno de requisitos assumia implicitamente que ler HTML e
JavaScript bastava, e não bastava — o **Articulate Storyline** guarda o curso inteiro como
um JSON gigante dentro de uma variável JavaScript (extraído como *um único* fragmento
inutilizável), e o **Gomo** guarda conteúdo em 21 arquivos `.json` que o sistema não lia.

### 5.2b Estado real da cobertura (2026-08-03)

Os dois itens acima (P2.1 e P2.2 do backlog) foram **construídos em 2026-07-26**, no mesmo
dia da medição, e o Storyline ganhou um **segundo** caminho de entrada em 2026-08-01
(Fase 2). Medições depois de cada mudança:

| Pacote | Origem | Antes → depois | Elegíveis | Situação hoje |
|---|---|---|---|---|
| storyline (pacote publicado) | Articulate Storyline | 25 → **222** | **92%** | ✅ Coberto (P2.1) |
| builder | Ferramenta própria | 235 → **420** | 85% | ✅ Coberto (P2.2) |
| CAIXA | Gerado por IA | 868 → 868 | 77% | ✅ Coberto (não dependia de JSON) |
| gomo | Gomo | 2.004 → **2.737** | 39% | ⚠️ Extração resolvida; **o conteúdo é inglês do player** — é export de *template*, não curso finalizado. Filtro por idioma segue em aberto (P2.3b) |
| **Storyline via export de tradução** | Articulate Storyline | — → **864** fragmentos | — | ✅ **Melhor caminho do sistema**: texto **e** 173 prints de tela em 1920×1080 |

**A conclusão correta hoje é a inversa da anterior:** o Storyline é a origem melhor
atendida do conjunto, e o **melhor caso** da revisão de tela (seção 3.0) — porque o export
de tradução entrega o texto e as capturas no mesmo arquivo, prontas e no estado que o autor
montou. Desde 2026-08-02 ele deixou de ser o **único** caso: SCORM e curso publicado também
têm revisão de tela, por captura em navegador, com a ressalva de navegação da seção 5.1. O único caso ainda parcial é o
Gomo, e o que falta ali **não é extração**: é decidir se vale pagar IA para revisar as
strings em inglês do próprio player (P2.3b).

**O que ficou de lição, e não é sobre Storyline:** este documento afirmou por sete dias um
risco que já havia sido resolvido, porque a frase era fixa e o estado, não. É exatamente o
achado DOC-1 do plano de evolução — *"documentação boa que afirma o passado sem consultá-lo
apodrece em silêncio"* —, agora com um caso de dano concreto: se a apresentação à diretoria
tivesse acontecido nesta semana, ela teria declarado como principal risco justamente a
capacidade que virou o produto da Fase 2.

---

## 6. Riscos e recomendações

### 6.1 Riscos operacionais identificados em uso

| Risco | Evidência | Situação |
|---|---|---|
| **Revisão travada sem saída** | Interromper o worker deixou uma revisão presa em estado intermediário; só saiu com intervenção no banco | ✅ **Resolvido**: endpoint e botão de cancelar + encerramento automático após 45 min sem progresso |
| **Um lote instável derruba a revisão inteira** | Uma conexão caiu no meio da resposta (`incomplete chunked read`) e descartou o resultado dos outros 8 lotes já pagos | ✅ **Resolvido**: 3 tentativas por lote com espera progressiva; se ainda falhar, a revisão conclui como **parcial** em vez de perder tudo |
| **Um usuário pode monopolizar a fila** | Processamento é sequencial | ✅ **Resolvido**: máximo de 3 revisões em andamento por usuário (429 com mensagem clara) |
| **Sem trilha de auditoria** | RNF-012 exige 180 dias | ✅ **Resolvido**, em duas etapas: a tabela `logs_auditoria` registra upload, triagem, exportação e cancelamento desde o início — mas a **expiração aos 180 dias** existia como função **sem nenhum chamador** até 2026-08-28, quando entrou na limpeza operacional. Até aquela data, "180 dias" era o requisito, não o comportamento |
| **Reprocessamento cobra novamente** | Uma interrupção acidental gerou US$ 1,25 de trabalho duplicado | 🟡 **Contido, não resolvido**: uma queda do worker não duplica mais apontamento nem trilha, e revisão já concluída não é reprocessada (achado W.1, 27/07). Continua sem **retomada por lote** — cair no lote 7 de 12 recomeça do 1 (P0.6) |
| **Sem versionamento de esquema** | Qualquer alteração de coluna exige apagar o banco | ✅ **Resolvido em 2026-07-27**: Alembic adotado (P0.2). São 18 migrações com cabeça única, cada uma aplicada com contagem conferida antes e depois; a CI recusa duas cabeças |
| **Acessibilidade não verificada** | WCAG 2.1 AA é requisito Must e ninguém auditou | 🟡 **Quase fechado.** Estática desde 2026-07-26 (contraste calculado de 27 pares, **8 defeitos reais corrigidos**). **Com navegador desde 2026-08-04**: teclado ponta a ponta, reflow em 320 px e zoom 200% medidos no Edge headless sobre a API no ar, nas 3 telas — **6 defeitos reais corrigidos**, entre eles o cabeçalho rolando de lado em 320 px em todas as telas pós-login. Falta só **leitor de tela real (NVDA)**, que é trabalho de humano (P0.8) |
| **Custo sem teto por período** | Existe teto por revisão, não por mês | ✅ **Resolvido**: mecanismo em 2026-07-29 (P0.12), **ligado de fato em 2026-08-02** — avisa em 80% e recusa upload em 100%, com teto de US$ 50/mês por fornecedor. Entre as duas datas o mecanismo existia e estava desligado por falta da tabela de preços |
| **Ausência de achado lida como aprovação** | Dois relatos de uso real em 2026-08-02: um DOCX que "voltou sem ajuste" (voltou com 35) e um link "sem achado visual" (não havia imagem no material) | ✅ **Resolvido em 2026-08-02**, e **reforçado em 2026-08-28**: o relatório declara, acima da tabela, o que foi revisado, o que **não** foi *com o motivo* e onde o ajuste entra. A parte de texto é derivada do que já estava gravado e vale para as revisões antigas. **A parte visual deixou de ser derivada**: até 28/08 a cobertura declarava a análise de telas a partir da CAIXA MARCADA no envio — ou seja, do pedido, não da execução. Agora ela sai de um registro do que o worker de fato fez, e **revisão anterior a esse registro passa a dizer que não sabe**, em vez de afirmar |
| **Revisar de novo e unir os achados não existe** | Uma execução encontra ~55% do que três encontram (§4.2), e a mitigação recomendada é rodar duas vezes | ✅ **Resolvido em 2026-08-28**: a revisão de texto passou a fazer **duas passadas por padrão**, unidas por concordância exata num relatório só. Não é opção de quem envia — é o padrão do sistema. **Dobra o custo por revisão**, e a decisão foi tomada com esse preço declarado. Achado que só uma passada viu chega marcado e **não pode ser aceito em lote** |

### 6.2 A ação mais importante e que não depende de código

**Construir o gabarito com 5 SCORMs reais.** Sem ele:

- as metas de aceite (80% de detecção, 95% de extração) são **incalculáveis**;
- não há como comparar modelos ou configurações com objetividade;
- não há como quantificar o problema de reprodutibilidade da seção 4.2;
- a calibração do extrator para cada ferramenta de autoria segue sendo suposição.

Método recomendado: entregar os pacotes ao sistema **sem** o gabarito, gerar a análise
automática, e só então comparar com a lista feita pelo revisor especialista. Comparação às
cegas evita que a referência contamine o resultado.

### 6.3 Recomendações priorizadas

*Situação de cada recomendação revisada em 2026-08-03.*

| # | Recomendação | Prazo | Situação |
|---|---|---|---|
| 1 | Construir o gabarito (5 pacotes de ferramentas diferentes) | Imediato | ⏳ **Ainda a ação mais importante do projeto, e a mais antiga em aberto.** Assumida pelo responsável técnico em 2026-08-03 |
| 2 | Rodar 3 a 5 revisões por configuração e comparar uniões | Semana | ⏳ Aberta. **Ficou mais barata**: o provedor em uso passou a ser o Gemini, e uma revisão de texto custa US$ 0,13–0,52 em vez de US$ 0,74–1,11 |
| 3 | Decidir a política de execução dupla | Após #2 | ⏳ Aberta — e depende de duas coisas que não existem: o gabarito (#1) e a função de reprocessar com união (§6.1) |
| 4 | Implementar leitura de JSON | Sprint | ✅ **Feita em 2026-07-26** (P2.1/P2.2). Storyline foi de 25 para 222 fragmentos, Gomo de 2.004 para 2.737 — ver 5.2b |
| 5 | Endurecimento operacional (P0.2 a P0.12) | Antes de produção | 🟡 Em curso: Alembic, cancelamento, limite de simultâneas, auditoria, WCAG estático e teto de custo fechados; **HTTPS e segredos em cofre (P0.3 + I.2) seguem abertos** por dependerem de decisão de infraestrutura |
| 6 | Revisar RNF-001 de 12 h para 10 min | Documental | ⏳ Aberta. A medição sustenta a meta de 10 min: o curso médio leva 2 min 37 s |

---

## 7. Decisões pendentes de negócio

*Lista revisada em 2026-08-03: três das seis foram decididas e saem daqui com o registro
de como foram resolvidas — decisão tomada que continua na lista de pendências faz a lista
inteira parecer parada.*

**Ainda pendentes:**

1. ~~**Execução dupla para maior cobertura**~~ — **decidida e implementada em
   2026-08-28.** A revisão de texto faz duas passadas por padrão e une os achados. O
   custo por revisão de texto passou de ~US$ 0,13 para ~US$ 0,26, como esta linha
   previa, e a decisão foi do responsável, com o gabarito do Santander em mãos. Fica
   registrada aqui porque **toda estimativa de custo anterior a 28/08 neste documento
   vale metade do que o sistema gasta hoje**.
2. **Meta de tempo**: confirmar 10 minutos para 95% das revisões (o RNF-001 vigente diz
   12 horas, herdado de quando o limite de upload era 10 GB).
3. **Modelo padrão**: o sistema roda hoje no **`gemini-3.5-flash`**, não no Sonnet 5.
   Escolher com base em qualidade exige o gabarito. Lembrando que o Sonnet sobe ~50% em
   01/09/2026, o que muda a conta se houver volta à Anthropic.
4. **Onde o sistema vai morar** (novo, 2026-08-03): hoje é o notebook do responsável, com
   os segredos num `.env` local. Sem uma máquina de homologação com HTTPS não há como
   fechar os dois "Altos" de infraestrutura (P0.3 e I.2) nem abrir o sistema a mais gente.

**Decididas:**

| Decisão | Resolução |
|---|---|
| **Suporte a Storyline** | ✅ **É requisito, e foi atendido.** Dois caminhos: pacote publicado (2026-07-26) e export de tradução com texto + prints (2026-08-01, Fase 2). Hoje é a origem melhor coberta — ver 5.2b |
| **Legendas `.srt`** | ✅ **Estão no escopo.** O "Won't have" do caderno é sobre analisar áudio e vídeo, não o texto que o cliente já escreveu. Fase 1, concluída em 2026-08-01, com as travas que protegem a sincronia com o vídeo. `.vtt` continua fora |
| **Teto de custo mensal e política de alerta** | ✅ **US$ 50/mês por fornecedor**, avisando em 80% e recusando upload em 100%. É rede de segurança contra engano (análise visual ligada sem querer, laço de reprocessamento), não cota de trabalho — se o uso crescer, o certo é subir o número |

---

*Documentos relacionados: [BACKLOG.md](BACKLOG.md) · [REQUISITOS-v1.3.md](../requisitos/REQUISITOS-v1.3.md) · [REQUISITOS-v1.2.md](../requisitos/REQUISITOS-v1.2.md) · [REQUISITOS-v1.1.md](../requisitos/REQUISITOS-v1.1.md)*
