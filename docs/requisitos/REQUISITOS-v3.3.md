# Requisitos — adendo v3.3

> Data: 2026-08-06 (noite)
> Anterior: [v3.2](REQUISITOS-v3.2.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)
> Análise completa: [COMPARACAO-TRES-REVISOES.md](../produto/COMPARACAO-TRES-REVISOES.md)

Pedido do responsável:

> *"Fiz uma revisão usando o Gemini, outra usando a Anthropic e outra usando o
> ChatGPT. Compare as três revisões e melhore o nosso sistema com base nisso."*

Três planilhas do mesmo curso (**Operação Alpha**, SCORM publicado, 48 telas).
Duas saíram do nosso sistema; a terceira, do ChatGPT/Codex, com o curso navegado
tela a tela. A análise completa está no documento acima; aqui ficam as decisões.

---

## 1. O diagnóstico que mudou a rodada

**Metade do nosso relatório era código.** Das 45 linhas do Gemini, **23 (51%)**
eram identificador — `hud-player-name`, `stage-fg`, `titulo-bloco-id` — apontado
como erro de ortografia. No Claude, 22 de 43. Os mesmos.

A origem não é a IA nem o dicionário. É a **extração**: `_extrair_de_js` recolhe
as strings do JavaScript, e num curso de autoria própria boa parte delas é
template HTML. Depois disso a cadeia funciona como projetada — o ORT-2 não acha
"hud" no VERO, a IA confirma a suspeita, e o revisor recebe a linha.

**É a terceira vez que este projeto encontra a mesma forma**, sempre com fonte
diferente: mensagens do player e nome de arquivo de mídia no Storyline
(2026-08-01), instrução de produção no storyboard (PROD-1, 2026-08-06), e agora
sintaxe da própria linguagem. A regra que emerge:

> **Todo extrator novo traz ruído próprio, e o ruído é sempre da mesma natureza:
> texto que existe no arquivo e não existe para o aluno.**

---

## 2. MARC-1 — o filtro, e as duas tentativas que foram descartadas

`app/services/marcacao.py`. Duas condições, **as duas necessárias**:

1. o fragmento tem **sinal positivo** de marcação — atributo HTML, seletor CSS no
   início, tag aberta sem fechar, ou classe no padrão BEM (`--`/`__`);
2. removidas tags, atributos e seletores, **não sobra texto legível**.

As duas tentativas anteriores foram medidas e falharam, e ficaram registradas no
módulo para ninguém "simplificar" de volta:

| Tentativa | O que ela descartava indevidamente |
|---|---|
| só a condição 1 | `<p class="hud-missions-label">MISSÕES CONCLUÍDAS</p>` e o `alt="Santander Academia"` de um `<img>` — texto que o leitor de tela lê |
| exigir texto mínimo (≥12 caracteres, ≥2 palavras) | `MISSÃO 01`, `USINA DELTA`, `Seu nome`, `de riscos` — título de tela e rótulo de campo, curtos por natureza |

**O que o filtro não faz:** limpar. Descarta ou mantém, inteiro. Limpar a
marcação e deixar o texto mandaria para a IA um trecho que **não existe no
arquivo**, e a ancoragem — que casa `trecho_original` byte a byte para aplicar o
ajuste — pararia de encontrar o lugar. Trocaria ruído no relatório por ajuste que
não aplica.

**Uma via, dois detectores.** `producao.separar` passou a aceitar detectores
plugáveis, em vez de ganhar um `separar` gêmeo em outro módulo: o descarte é
declarado na tela pela coluna `ignorados_json`, e dois caminhos gravando ali
divergiriam na contagem — o revisor leria "12 descartados" com 30 fora da revisão.

### 2.1 Anotação de node do Figma (padrão novo no PROD-1)

O `config.js` carrega comentários de construção: *"Tela 16, node 130:75 — o node
ORIGINAL do template de estudo de caso"*. **7 fragmentos, 6% da entrada.**

As **duas** IAs os apontaram como `Qualidade Instrucional` Alta — e apontaram
**certo** pelo critério delas. O erro era mandar comentário de desenvolvedor para
a IA. Padrão acrescentado ao `producao.py`, exigindo o par `N:N` do Figma: só a
palavra "node" não basta, porque no mesmo material há `node tooling/build.js`.

### 2.2 Medição

| | antes | depois |
|---|---|---|
| Fragmentos | 522 | **460** |
| Caracteres de entrada | 39.300 | **33.910** (−14%) |
| Identificadores que viravam apontamento | 11 de 11 | **0** |
| Texto real perdido | — | **nenhum** (16 provas, inclusive `Raio-X`, `bem-vindo`, `e-mail`) |

Cinco mutações, cinco vermelhas.

---

## 3. O recall, que é o problema aberto

Sete erros textuais que o ChatGPT achou **foram extraídos e enviados à IA** pelo
nosso sistema, e não viraram apontamento:

- "…prazo de recebimento **geram**" (concordância)
- "faturamento e do EBITDA **são** consequências" (concordância)
- "risco de liquidez **observada**" (concordância nominal)
- "**O** DRE mostra" (artigo)
- "Alavancagem **super baixa**" (prefixo)
- "3 **Estudos de Casos** reais" (plural)
- "**Descontando o** Fluxo Operacional **das** despesas" (regência)

**Recall: 2 de 11 (Gemini), 1 de 11 (Claude).** Verificado nos três níveis: o
texto está no `config.js`, o extrator o produziu, o lote o continha.

Duas leituras, e a honesta é dizer que ainda não se sabe qual:

1. **atenção diluída** pelos 51% de ruído — o MARC-1 acabou de removê-lo;
2. **limite de prompt** — a instrução não pede análise sintática frase a frase.

**O system prompt não foi tocado.** Continua travado byte a byte na CI desde o
P1.5: mudá-lo agora invalidaria a comparabilidade de todo o histórico de medição
e, pior, misturaria duas variáveis na mesma rodada — não daria para saber se a
melhora veio do filtro ou do prompt. A hipótese (1) é testável de graça na próxima
revisão; a (2) só depois dela.

---

## 4. O que a comparação decidiu NÃO mudar

- **Não emitir parecer de publicação.** O ChatGPT devolveu *"REPROVADO PARA
  PUBLICAÇÃO"* com quatro bloqueadores. É útil, e é um veredito sobre coisas que
  não medimos (estado da aplicação, interação). Emitir isso lendo só o texto
  seria afirmar mais do que se sabe — a família de defeito que este projeto mais
  registrou.
- **Não construir navegação-como-aluno agora.** Os quatro bloqueadores que só o
  ChatGPT achou (progresso volta a 05/48, patente regride, conclusão prematura na
  tela 47, modal preso) são **P6.4**, decisão de produto ainda não tomada. A
  comparação muda o argumento: deixou de ser hipótese e virou demonstração.
- **Não trocar de modelo.** 62% de sobreposição entre Gemini e Anthropic, com
  ~15 achados exclusivos de cada. Confirma a execução dupla da v2.4 e o MED-2:
  sem gabarito, "qual é melhor" não tem resposta.

---

## 5. O ganho de lado: existe um gabarito parcial

As **13 correções textuais** do ChatGPT são erros verdadeiros, com trecho exato e
tela. É o primeiro insumo real para `scripts/gabarito.py` (MED-1) — recall
medível sem esperar o P2.7 inteiro, que segue sendo do Igor.

O procedimento: rodar a revisão de novo com o MARC-1 ligado e comparar contra
essas 13. Uma revisão paga, e responde a pergunta da §3.

---

## 6. Medição

**1.743 verificações numeradas** (29 scripts), contra 1.687 na rodada anterior:
**+53** do `testar_marcacao` (novo) e **+3** no `testar_producao` (o padrão de
node e as duas recusas conservadoras).

Suíte de custo zero: verde, nenhum script pulado.
