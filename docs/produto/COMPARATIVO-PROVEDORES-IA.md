# Comparativo de provedores de IA — qualidade e custo da revisão de texto

> Escrito em **2026-08-18**, sobre a medição paga de **2026-08-17** (12 execuções,
> US$ 4,72, registro técnico na
> [REQUISITOS-v4.3.md](../requisitos/REQUISITOS-v4.3.md)). Todos os números de
> qualidade vêm do mesmo material real (curso SCORM de 48 telas, revisão #53) e
> do mesmo gabarito de **23 erros reais conhecidos**, catalogados por revisão
> humana. Câmbio de referência usado nos valores em reais: **R$ 5,30 por US$**.

---

## Resumo para a diretoria

**O que foi medido.** O mesmo curso real foi revisado pelas três IAs do mercado
que o sistema já sabe usar — **Anthropic (Claude Sonnet 5)**, **Google (Gemini
3.5 Flash)** e **OpenAI (GPT-5.6 Terra)** — duas vezes cada uma, na mesma
janela de tempo, contra uma lista de 23 erros reais que uma revisão humana já
havia catalogado nesse material. Mede-se: quantos desses erros cada IA acha,
quanto custa, e se ela comete o erro perigoso (marcar como "aplicável
automaticamente" algo que não tem correção segura).

**Qualidade e custo, por provedor (revisão de texto de um curso deste porte):**

| | Anthropic (Claude) | OpenAI (GPT) | Google (Gemini) |
|---|---|---|---|
| erros conhecidos achados (média) | **37%** | 33% | 28% |
| marcou como auto-aplicável sem segurança | **0** | **3 vezes** ⚠ | 0 |
| seguiu a regra cadastrada do cliente | **2 de 2** | 0 de 2 | 1 de 2 |
| custo por revisão de texto | US$ 0,60 (~R$ 3,20) | US$ 0,25 (~R$ 1,35) | US$ 0,34 (~R$ 1,80) |
| tempo de resposta | ~4 min | ~1,5 min | ~1,5 min |

**Sim: cada IA é boa numa coisa diferente — e isso foi confirmado com número.**
A Claude tem a melhor cobertura geral e foi a única a respeitar a regra
cadastrada do cliente nas duas execuções. O Gemini foi o único a achar os dois
erros de concordância verbal e o primeiro erro de artigo já detectado em
qualquer medição. O GPT foi o único a achar erros de construção de frase
(família que nenhuma IA havia achado até aqui) e é o mais barato — mas foi o
único a marcar sugestões inseguras como "aplicáveis automaticamente", o que o
**desqualifica como revisor principal** enquanto isso não mudar (a política de
aplicação do sistema bloqueia a escrita automática nesses casos; o risco é
contido, mas existe).

**A consequência prática: combinar vale mais que repetir.** Calculado sobre os
dados brutos da medição:

| Cenário (revisão de texto, mesmo curso) | erros conhecidos achados | custo |
|---|---|---|
| 1 provedor, 1 rodada (Claude, o padrão em 2026-08-18) | 37% (média) | US$ 0,60 (~R$ 3,20) |
| o mesmo provedor 2× + união dos achados (Claude) | 52% | US$ 1,20 (~R$ 6,40) |
| **os 3 provedores 1× cada + documento único deduplicado** | **60%** (52–65%) | **US$ 1,19 (~R$ 6,30)** |

Pelo **mesmo preço** de rodar a Claude duas vezes, a rodada tripla acha mais —
porque os erros que cada IA enxerga são **complementares**, não repetidos.

**Recomendação.** (1) A Claude segue como revisora principal — melhor
cobertura, zero risco de escrita indevida, única a seguir regra de cliente.
(2) O melhor upgrade de qualidade por real gasto é a **revisão tripla com
documento único** — os achados repetidos colapsam num item só (com a marca "3
IAs concordam", que é sinal de confiança para o revisor) e os exclusivos se
somam. Isso é **viável e ainda não construído** (2026-08-18): é decisão de
produto, estimada abaixo. (3) O custo de IA **não é o gargalo** — R$ 3 a R$ 6
por curso; o custo real é o **tempo do revisor na triagem**, que no cenário
triplo cresce de ~28 para ~66 itens por curso.

**Limite honesto desta medição:** os percentuais são sobre os 23 erros
conhecidos de UM material, com duas execuções por configuração — servem para
comparar provedores e cenários entre si, não como promessa de cobertura. E
mesmo o melhor cenário deixa erros na mesa: **7 dos 23 erros conhecidos (30%)
não foram achados por IA nenhuma** nesta rodada.

---

## 1. O que exatamente foi feito (a explicação de 5 minutos)

O sistema revisa cursos usando uma IA por vez, escolhida na tela de
configuração. Até 2026-08-16 só a Anthropic e o Google haviam feito revisões
reais; a OpenAI estava integrada desde 2026-08-06 mas nunca havia sido chamada
de verdade.

Em 2026-08-17, com autorização e teto de gasto (US$ 8), rodou-se um
experimento controlado:

- **mesmo material** (curso real de 48 telas, o mesmo usado em todas as
  medições desde 2026-08-12);
- **mesma lista de verificação**: um gabarito com 23 erros reais que a revisão
  humana já catalogou nesse curso (concordância, regência, artigos, hífen,
  terminologia, tipografia etc.), mais 17 "pegadinhas" — trechos corretos que
  a IA NÃO deve apontar;
- **três provedores, duas execuções cada** (IA varia de resposta entre
  execuções idênticas — medido em 2026-08-12: até 8,7 pontos percentuais —
  então execução única não serve para comparar);
- **duas versões do texto de instrução (prompt)** — a histórica (v1) e uma
  corrigida nesta rodada (v2). Resultado: empate técnico; o sistema segue com
  a v1. Detalhe técnico na v4.3.

Custo total do experimento: **US$ 4,72**, dentro do teto autorizado.

## 2. Perfil de cada provedor (medição de 2026-08-17, prompt v1)

| | Anthropic `claude-sonnet-5` | OpenAI `gpt-5.6-terra` | Google `gemini-3.5-flash` |
|---|---|---|---|
| erros achados (média das 2 execuções) | **37,0%** | 32,6% | 28,3% |
| faixa entre execuções | 30,4–43,5% | 26,1–39,1% | 26,1–30,4% |
| apontamentos por execução | ~28,5 | ~29,0 | ~24,5 |
| **objetivo indevido** (sugestão insegura marcada auto-aplicável) | **0** | **3 em 2 execuções** | 0 |
| regra cadastrada do cliente (caso RC-01) | **2/2** | 0/2 | 1/2 |
| reescrita errada com cara de conserto (regressão) | 0 | 0 | 0 |
| custo médio por execução | US$ 0,5986 | US$ 0,2524 | US$ 0,3395 |
| custo por ponto percentual de cobertura | US$ 0,0162 | **US$ 0,0077** | US$ 0,0120 |
| latência | ~227 s | ~86 s | ~75 s |

**O que só cada um achou** (considerando as duas execuções de cada):

- **Anthropic:** prefixação (`PREF-01`, *"super baixa"* → *"superbaixa"*). E é
  o de maior cobertura geral e o único 2/2 na regra do cliente — a família de
  apontamento que carrega aprovação em massa.
- **Google:** os dois casos de concordância verbal (`CV-01` e `CV-02`, achados
  2/2 — a família mais fraca da Claude nesta rodada) e o **primeiro acerto de
  artigo de todas as medições** (`ART-01`). É também o mais estável (menor
  variação entre execuções).
- **OpenAI:** construção sintática (`SINT-01`, `SINT-03`) — família com **zero
  absoluto** em todas as medições anteriores, de qualquer provedor — e a
  tipografia completa (`TIP-01/02/03`). Fala 3,6× menos tokens que a Claude
  para o mesmo número de apontamentos, por isso custa menos da metade.

**A ressalva do GPT, com todas as letras:** nas duas execuções ele marcou 3
sugestões como `objetivo=true` (auto-aplicável) em casos **sem correção única
segura** — algo que Claude e Gemini não fizeram nenhuma vez. No sistema, a
política de aplicação (APL-1, 2026-08-14) não confia nesse campo e bloqueia a
escrita automática — o dano é contido —, mas um provedor principal não pode
depender da rede de proteção. Enquanto esse comportamento não mudar, o papel
do GPT é segunda opinião.

**Achados por 2 ou mais provedores** (11 dos 23): concordância nominal, CV-01,
hífen, maiúscula, regra do cliente, regência nominal, singular/plural,
terminologia e as três tipografias. Concordância entre IAs independentes é um
sinal de confiança utilizável na triagem.

**Nenhum provedor achou** (7 dos 23, 30%): os dois estrangeirismos, dois dos
três artigos, a regência `comparar contra`, uma construção sintática e a
terminologia redundante. Artigos, em particular: **0/3 em 12 execuções**,
insensível a provedor e a prompt — se essa família importa, o caminho provável
é verificação determinística (código), não IA.

## 3. Os cenários de combinação, calculados dos dados brutos

Pergunta: *"é possível os três revisarem o mesmo projeto e sair um documento
único, com os repetidos colapsados?"* — **Sim, é viável; em 2026-08-18 ainda
não está construído.** Os números abaixo foram calculados unindo os achados
reais das execuções pagas de 2026-08-17 (deduplicação por arquivo + trecho
idêntico — piso conservador: provedores citam trechos com tamanhos diferentes,
então a sobreposição real tende a ser maior e a lista final, menor):

| Cenário | erros conhecidos achados | apontamentos na triagem | custo (texto) |
|---|---|---|---|
| Claude 1× (padrão em 2026-08-18) | 37,0% média (30–43) | ~28 | US$ 0,60 |
| Gemini 1× | 28,3% | ~25 | US$ 0,34 |
| GPT 1× | 32,6% | ~29 | US$ 0,25 |
| Claude 2× + união | 52,2% | ~44 | US$ 1,20 |
| Gemini 2× + união | 43,5% | ~41 | US$ 0,68 |
| GPT 2× + união | 43,5% | ~44 | US$ 0,50 |
| **os três 1× + união** | **59,8% média (52–65)** | ~66 (59–74) | **US$ 1,19** |

Duas leituras:

- **Repetir o mesmo provedor já rende** (a IA varia entre execuções, e a união
  captura a variação): Claude 2× sobe de 37% para 52%. Mas é o jeito caro de
  comprar cobertura: pelo mesmo US$ 1,19–1,20, **a rodada tripla rende mais
  (60%)**, porque soma famílias que o provedor repetido nunca acha (o Gemini
  traz concordância; o GPT traz sintaxe e tipografia).
- **O preço escondido é a triagem**: ~66 itens contra ~28. Na rodada tripla
  medida, em média ~15 apontamentos repetidos colapsam na deduplicação — e o
  item "achado por 2 ou 3 IAs" chega ao revisor com selo de consenso, o que
  tende a ACELERAR a decisão por item. Ainda assim, o volume total de triagem
  aproximadamente dobra.

**O que já existe para construir o documento único** (estado em 2026-08-18):
cada apontamento carrega uma âncora (a identidade de "um lugar no arquivo" —
é ela que já deduplica ocorrências dentro de uma revisão desde 2026-08-02); a
tela do CFG-1 já escolhe provedor por tipo de análise; a política APL-1 já
decide o que pode ser escrito sem confiar no campo da IA. **O que falta:**
disparar N provedores na mesma revisão, fundir os apontamentos por âncora,
marcar o consenso (1×/2×/3×) e apresentar uma lista só. É funcionalidade nova
— decisão de produto, não desta medição — e a recomendação técnica é
construí-la **depois** de decidido quem opera a triagem maior.

## 4. O detalhe financeiro

**Preços de tabela dos modelos (por milhão de tokens, conferidos em
2026-08-02/06):**

| Modelo | entrada | saída |
|---|---|---|
| `claude-sonnet-5` | US$ 2 | US$ 10 — **promocional até 31/08/2026; vira US$ 3/15 em 01/09** |
| `gemini-3.5-flash` | US$ 1,50 | US$ 9 |
| `gpt-5.6-terra` | US$ 2 | US$ 12 |

**Por que o GPT custa menos por execução mesmo com tabela mais cara:** o custo
é dominado pela SAÍDA, e o GPT escreve ~13 mil tokens onde a Claude escreve
~49 mil, para o mesmo número de apontamentos.

**Custo medido por revisão de texto (curso de 48 telas):** Claude US$ 0,60 ·
Gemini US$ 0,34 · GPT US$ 0,25 · tripla US$ 1,19. Em reais: R$ 3,20 / R$ 1,80
/ R$ 1,35 / R$ 6,30.

**Projeção mensal (20 revisões de texto/mês):**

| Cenário | US$/mês | R$/mês (aprox.) |
|---|---|---|
| Claude 1× (padrão) | 12,00 | 64 |
| Rodada tripla | 23,80 | 126 |
| Claude 1× após o reajuste de 01/09/2026 | ~18,00 | ~95 |
| Tripla após o reajuste | ~29,70 | ~157 |

O teto configurado é US$ 50/mês por provedor; nenhum cenário chega perto.
**Atenção ao 01/09/2026:** o preço do Sonnet 5 sobe ~50% — a execução típica
de texto vai de ~US$ 0,60 para ~US$ 0,90, e o número no `.env` precisa ser
trocado na virada (registrado desde 2026-08-02 no RESUMO-E-CUSTOS).

Nota de escopo: estes valores são da revisão de **texto**. Análise visual de
telas e parecer andragógico são opcionais e somam por fora (medido em
2026-08-02: revisão completa de um curso de 173 telas ≈ US$ 1,90 ≈ R$ 10).

## 5. Limites desta medição (para não vender o que não foi medido)

1. **O gabarito tem 23 erros de UM material.** Os percentuais comparam
   provedores e cenários entre si; não são promessa de cobertura geral. As
   famílias "exclusivas" de cada provedor têm 1–3 casos cada — é evidência
   direcional, não estatística.
2. **n=2 por configuração.** A variação entre execuções idênticas é real e
   medida (o prompt v2 variou 34,8 pontos entre duas execuções iguais nesta
   rodada). As diferenças de recall entre provedores estão DENTRO da faixa de
   ruído medida (8,7 pontos); as diferenças de comportamento (objetivo
   indevido, regra do cliente, famílias exclusivas) são qualitativas e mais
   confiáveis que os percentuais.
3. **Recall não é precisão.** A precisão item a item exige julgamento humano;
   ela foi medida em 2026-08-12 para a Claude (79,4% no total; 100%
   considerando só os apontamentos da IA) e não foi medida para Gemini e GPT.
4. **Os cenários de união foram CALCULADOS dos dados brutos**, não executados
   como produto — o documento único deduplicado é viável e não construído
   (2026-08-18).

## 6. Decisões em aberto (são do responsável/diretoria)

1. **Construir a revisão multi-provedor com documento único?** Custo de IA
   ~R$ 6,30/curso; triagem ~2× maior; ganho medido de +23 pontos de cobertura
   sobre o padrão. Alternativa menor: segunda opinião seletiva por tipo (GPT
   para sintaxe/tipografia, Gemini para concordância) — a tela já permite
   escolher provedor por tipo de análise desde 2026-08-06; falta apenas
   decidir o fluxo de quem consome duas revisões.
2. **Artigos e estrangeirismos**: nenhuma IA cobre (0/3 e 0/2 em todas as
   execuções). Se importam, o caminho é camada determinística (código), com
   custo zero por revisão — é trabalho de engenharia, não de IA.
3. **Reajuste do Sonnet em 01/09/2026**: manter Claude como principal custa
   +50% a partir daí (ainda irrisório em valor absoluto). A alternativa barata
   (GPT) está desqualificada como principal pelo objetivo indevido, enquanto
   não mudar.
