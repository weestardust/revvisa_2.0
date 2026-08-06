# Três revisões do mesmo curso, três ferramentas

> Data: 2026-08-06 · Material: curso **Operação Alpha** (SCORM publicado, 48 telas)
> Fontes: `gemini.xlsx`, `claude.xlsx` (nosso sistema) e `chatgps.xlsx` (ChatGPT/Codex)
> Estado do sistema: [CLAUDE.md](../../CLAUDE.md) · Decisões: [v3.3](../requisitos/REQUISITOS-v3.3.md)

O responsável revisou o mesmo curso três vezes e pediu a comparação. A conclusão
que organiza todo o resto:

> **Não são três respostas para a mesma pergunta. São três perguntas
> diferentes** — e só duas delas são a que o nosso sistema faz.

---

## 1. O que cada uma entregou

| | Gemini (nosso) | Anthropic (nosso) | ChatGPT/Codex |
|---|---|---|---|
| Linhas no relatório | 45 | 43 | 34 problemas + 13 correções textuais |
| Como leu o curso | arquivos do pacote | arquivos do pacote | **navegou como aluno**, telas 01–47 |
| Telas/estados vistos | — | 1 print | **104 capturas** |
| Achou bug funcional | não | não | **sim, 4 bloqueadores** |
| Erros de concordância | 1 | 0 | **6** |
| Ruído de código | **23 (51%)** | **22 (51%)** | 0 |
| Parecer final | (não emite) | (não emite) | **REPROVADO PARA PUBLICAÇÃO** |

### O que só o ChatGPT achou, e por que importa

Quatro **bloqueadores de publicação**, todos invisíveis para quem lê o arquivo:

1. o contador de progresso **volta para 05/48** sempre que o menu é aberto;
2. a tela 47 afirma *"seu progresso foi registrado"* com o contador em 47/48 e a
   missão 5 sem marca de conclusão;
3. a patente **regride** de AGENTE GRADUADO para RECRUTA PRÉ-CRÉDITO na tela final;
4. o modal da tela 07 **fica aberto** sobre a tela 08.

Nenhum é erro de texto. Todos são **estado da aplicação** — só aparecem clicando.
Isso é o **P6.4** (QA funcional), que o nosso sistema declara não fazer, e o P3
completo. A comparação confirma que a declaração está certa e que a lacuna é real.

---

## 2. O achado que mudou o sistema: metade do relatório era código

Das 45 linhas do Gemini, **23 eram identificador de código** apontado como erro
de ortografia: `hud-player-name`, `stage-fg`, `fotohotspot-popup`,
`titulo-bloco-id`, `txt-a11y`. No Claude, **22 de 43**. Os mesmos.

A origem não é a IA nem o dicionário: é a **extração**. `_extrair_de_js` recolhe
as strings do JavaScript, e num curso de autoria própria boa parte delas é
template HTML — `'<p class="hud-player-name">'`, `'#stage-fg [data-scene="'`. O
texto do curso e a marcação saem do mesmo arquivo, pelo mesmo caminho.

Depois, a cadeia funciona **exatamente como projetada**, e é isso que torna o
caso instrutivo: o ORT-2 não encontra "hud" no VERO, marca como suspeita, a IA
confirma, e o revisor recebe "erro de ortografia em `hud-player-name`".

Havia ainda uma segunda família: **7 anotações de desenvolvimento** no
`config.js`, com referência a node do Figma (*"Tela 16, node 130:75 — o node
ORIGINAL do template de estudo de caso"*). As **duas** IAs as apontaram como
`Qualidade Instrucional` Alta — e apontaram **certo** pelo critério delas. O erro
era mandar comentário de desenvolvedor para a IA.

**Corrigido nesta rodada (MARC-1).** Medido no mesmo curso:

| | antes | depois |
|---|---|---|
| Fragmentos enviados | 522 | **460** |
| Caracteres de entrada | 39.300 | **33.910** (−14%) |
| Identificadores que viravam apontamento | 11 de 11 | **0** |
| Texto real perdido | — | **nenhum** |

O descarte é **declarado** na tela, com exemplos — a mesma regra do PROD-1:
descartar pode, sumir não.

---

## 3. O que o nosso sistema não achou, e estava no material

Aqui não há atenuante. Sete dos erros textuais do ChatGPT **foram extraídos e
enviados à IA**, e não viraram apontamento:

| Erro (tela) | Está no `config.js`? | Foi enviado à IA? | Gemini | Claude |
|---|---|---|---|---|
| "…prazo de recebimento **geram**" (14) | sim | sim | ✅ | ❌ |
| "faturamento e do EBITDA **são**" (17) | sim | sim | ❌ | ❌ |
| "risco de liquidez **observada**" (31) | sim | sim | ❌ | ❌ |
| "**O** DRE mostra" (19) | sim | sim | ❌ | ❌ |
| "Alavancagem **super baixa**" (33) | sim | sim | ❌ | ❌ |
| "3 **Estudos de Casos** reais" (15) | sim | sim | ❌ | ❌ |
| "**Descontando o** Fluxo Operacional **das** despesas" (13) | sim | sim | ❌ | ❌ |
| "ex:" → "ex.:" (23, 31) | sim | sim | ✅ | ✅ |

**Recall medido: 2 de 11 (Gemini), 1 de 11 (Claude).**

Todos são **concordância, regência e artigo** — a família que o system prompt
cobre e que o ORT-1/ORT-2 explicitamente **não** cobrem (eles tratam grafia, não
sintaxe). O material chegou. A análise não aconteceu.

Duas leituras possíveis, e a honesta é dizer que ainda não se sabe qual:

1. **atenção diluída** — 51% do lote era ruído, e o MARC-1 acabou de removê-lo.
   Se for isso, o recall melhora sozinho na próxima revisão;
2. **limite de prompt** — a instrução não pede análise sintática frase a frase.

**Nada foi mexido no system prompt**, que está travado byte a byte na CI desde o
P1.5: mudá-lo invalidaria a comparabilidade de todo o histórico. A hipótese (1) é
testável de graça agora; a (2) só depois dela.

---

## 4. Gemini × Anthropic: 62% de sobreposição

Dos apontamentos distintos, **28 são comuns** — cada modelo achou ~15 coisas que
o outro não achou.

**Só o Gemini:** espaçamento de moeda (`R$1,00` → `R$ 1,00`, 2 casos), a frase
incompleta *"Você concluiu com sucesso todas as etapas deste"* (Gramática, Alta),
uma quebra de coerência no fechamento.

**Só a Anthropic:** convergiu com o ChatGPT em **três** pontos de padronização
que o Gemini não viu — dois-pontos ausentes nos Casos 2 e 3, hífen no lugar de
travessão, `ex:` → `ex.:`. Também apontou repetição de termo e espaçamento em
`DFL / EBITDA`.

Isso confirma a decisão de **execução dupla** registrada na v2.4: os modelos são
complementares, não substituíveis. E confirma o MED-2 — sem gabarito, "qual é
melhor" não tem resposta; com 62% de sobreposição, cada um sozinho perde ~1/3.

---

## 5. O que o ChatGPT faz e nós não — separado por decisão e por lacuna

| Capacidade | Nosso sistema | Por quê |
|---|---|---|
| Navegar o curso e clicar | ❌ | **Lacuna** (P6.4). A captura não clica — declarado desde 2026-08-02 |
| Verificar estado (progresso, patente) | ❌ | **Lacuna**, mesma origem |
| Parecer de publicação (aprova/reprova) | ❌ | **Decisão**: o parecer andragógico avalia o material, não emite veredito de release |
| Prioridade por bloqueio de publicação | ❌ | **Lacuna barata** — hoje há severidade, não "impede publicar" |
| Cobertura por área do curso | parcial | Temos cobertura por formato; o ChatGPT declarou por missão e por tela |
| Aplicar a correção no pacote | ✅ | **Só nós.** O ChatGPT descreve a correção; nós escrevemos no arquivo |
| Custo por revisão | ~US$ 0,40 | O ChatGPT consumiu 104 capturas de navegador |

O último item é o que sustenta o produto: das 13 correções textuais do ChatGPT,
**nenhuma volta para o curso sozinha**. As nossas, sim.

---

## 6. O que ficou para depois

- **O recall é o problema aberto**, e agora ele tem insumo: as **13 correções
  textuais do ChatGPT são um gabarito parcial** — erros verdadeiros, com trecho e
  tela. Alimentar `scripts/gabarito.py` com elas dá a primeira medição de recall
  do projeto sem esperar o P2.7 inteiro.
- **Rodar de novo com o MARC-1 ligado** e comparar contra essas 13. É a medição
  que decide entre as duas leituras da §3, e custa uma revisão.
- **P6.4 (QA funcional)** deixou de ser hipótese: os quatro bloqueadores são a
  demonstração de valor. Continua sendo decisão de produto, não de código.
