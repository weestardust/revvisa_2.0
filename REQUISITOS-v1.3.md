# Caderno de Requisitos — v1.3 (Adendo)

> Projeto: IA para Revisão Linguística e de Qualidade de Pacotes SCORM
> Emissão: 2026-07-26 · Base: [v1.2](REQUISITOS-v1.2.md) → [v1.1](REQUISITOS-v1.1.md) → `01-caderno-de-requisitos_IA.pdf` (v1.0)
> Solicitante das alterações: Igor Magalhães (Revvo)
> Regra de leitura: para requisitos não mencionados aqui, prevalece a v1.2 e, na ausência, v1.1 e v1.0.

## 1. Motivo desta versão

As v1.1 e v1.2 foram escritas antes da construção. Esta v1.3 registra decisões tomadas
**durante** a implementação e validadas contra **4 pacotes SCORM reais** de origens
diferentes (ferramenta própria, Articulate Storyline, Gomo e um pacote gerado por IA).

Diferente das anteriores, cada item aqui tem **evidência de teste**, não apenas intenção.

## 2. Alteração central: aprovação ANTES da aplicação

**RF-035 [FLUXO ALTERADO]**

A v1.1 desenhou: o sistema aplica as correções objetivas → gera o pacote → o usuário
revisa (inclusive o que já foi aplicado) → se discordar, **regenera**.

Passa a ser: o usuário **aprova ou rejeita cada apontamento** → e só então o sistema
aplica os aprovados e gera **uma** versão do pacote.

**Justificativa:**

1. Nenhum pacote nasce com alteração não aprovada. A v1.1 §9 lista "Ajuste automático
   incorreto" como risco novo; aprovar antes **elimina** o risco em vez de mitigá-lo.
2. Uma geração em vez de duas (gerar → rejeitar → regenerar).
3. Adoção: é um sistema de IA novo. O humano como porteiro é o que faz a equipe confiar.
   Com meses de dados sobre taxa de rejeição, a política pode ser relaxada com evidência.
4. Auditoria: cada alteração no pacote fica ligada a uma aprovação humana explícita —
   defensável perante o cliente.

**Impacto no modelo de dados: nenhum.** O `status` do apontamento já tem os quatro
estados necessários (`Pendente`, `Aceito`, `Rejeitado`, `Ignorado`). A distinção entre
Rejeitado e Ignorado é relevante: só o **Rejeitado** conta como falso positivo na
métrica de calibração.

**Requisito derivado — RF-048 [NOVO] — Tela de aprovação por abas.**
A triagem deve ser organizada em abas por domínio, com **ação em massa** para as
categorias objetivas:

| Aba | Conteúdo | Ação |
|-----|----------|------|
| Ortografia e gramática | Ortografia, Gramática, Pontuação, Terminologia | "Aprovar todas" |
| Qualidade e clareza | Clareza, Coerência, Sintaxe, Repetição, Fluidez, Tom, Qualidade Instrucional, Inclusividade | item a item |
| Interface (DG) | `escopo = Interface` | item a item |
| Visual (fase 2) | `escopo = Visual` | item a item |

Sem a ação em massa, um pacote com 400 correções de ortografia exigiria 400 cliques e
anularia a meta de reduzir 50% do tempo de revisão. **Aba não é o mesmo que aplicável:**
um erro de ortografia dentro de arquivo de código aparece na aba de ortografia mas
precisa de etiqueta explícita de "corrigir manualmente".

## 3. Mecanismo da política conservadora

**RF-035 [DETALHADO] — campo `objetivo`**

A v1.1 determina "aplicar automaticamente apenas correções objetivas", mas não define
**como o sistema sabe** o que é objetivo. Sem mecanismo, a política é intenção.

Fica registrado: cada apontamento carrega um campo booleano `objetivo`, atribuído pela
IA sob instrução explícita de viés conservador ("em dúvida, marque falso"):

- `objetivo = true` — correção inequívoca: existe uma resposta certa (ortografia,
  gramática, pontuação, termo proibido com substituto definido em regra)
- `objetivo = false` — depende de julgamento editorial (clareza, tom, fluidez, reescrita)

**Validado:** na revisão do pacote da CAIXA, 9 de 30 apontamentos vieram como objetivos;
a sugestão de melhorar um texto alternativo de imagem para acessibilidade veio
corretamente como subjetiva.

## 4. Classificação do JavaScript

**v1.2 §5 [ALTERADO]**

A v1.2 determinou que apontamento em JavaScript **nunca** é auto-aplicável. Ao testar um
SCORM real de página única, ficou claro que a regra era boa mas grosseira: o conteúdo do
curso pode viver **inteiro** num arquivo de dados. No pacote da CAIXA, 607 dos 868
fragmentos estavam em `config.js` — bloquear tudo tornaria a geração do pacote revisado
inútil justamente no caso mais comum de curso feito sob medida.

A extração passa a classificar cada string em três categorias:

| Classificação | Critério | Auto-aplicável |
|---|---|---|
| `js:config` | Arquivo de conteúdo (`config.js`, `textos.js`, pastas `content/`, `i18n/`…) **e** uso como valor | **Sim** |
| `js:chave` | Uso estrutural: chave de objeto (`"texto":`), índice (`obj["texto"]`), comparação (`=== "texto"`, `case`) | Não |
| `js:codigo` | String em arquivo de lógica | Não |

**A segunda camada (`js:chave`) é o que torna isso seguro,** e o pacote real provou a
necessidade: a frase *"Já nas competências em que foram identificadas oportunidades…"*
está no `config.js` — aprovada pela regra de nome de arquivo — mas é usada como **chave
de objeto**. Corrigir a grafia quebraria o `lookup` e o curso pararia de encontrar o
texto. Cinco strings foram interceptadas por essa camada nesse único pacote.

**Requisito derivado — RF-049 [NOVO]:** a lista de arquivos de conteúdo deve ser
configurável **por projeto** (extensão natural do RF-041), porque cada ferramenta de
autoria usa nomenclatura própria.

## 5. Formatos de pacote aceitos

**RF-005 [DETALHADO]**

O requisito diz `.zip`. Encontramos em produção um pacote SCORM com extensão `.zip` que
era, por dentro, um **TAR** — e que funcionava normalmente no Moodle.

O sistema passa a **detectar o formato pelo conteúdo, não pela extensão**, aceitando ZIP
e TAR. A extração de TAR usa `filter="data"`, obrigatório para bloquear caminhos
absolutos e links simbólicos (CVE-2007-4559) — vulnerabilidade equivalente ao zip-slip
que já era tratado.

**Recomendação paralela:** corrigir na origem. Um `.zip` que não é ZIP é problema latente
em qualquer outro ponto da cadeia (ferramentas de QA, outros LMS, o próprio Explorador do
Windows não abre). O Moodle aceitou por tolerância, não por conformidade.

## 6. Detecção de conteúdo não finalizado

**RF-042 [AMPLIADO]**

Acrescentada à categoria *Qualidade Instrucional*: detectar conteúdo inacabado publicado
no curso — `[DEFINIR]`, `TODO`, `XXX`, `Lorem ipsum`, "Dummy text", "aguardando textos
oficiais", "confirmar com o cliente" — sempre com severidade **Alta**.

**Justificativa:** é falha grave de qualidade (o aluno enxerga rascunho) e não estava
coberta por nenhuma categoria da v1.0.

**Validado com resultado forte.** Em pacote real de ferramenta própria, a revisão
retornou **52 apontamentos de severidade Alta**: Lorem Ipsum em 5 telas, um modal inteiro
de preenchimento e — não previsto — o `<title>` da página com o valor padrão da
ferramenta de autoria (`Document`). Esse curso havia passado por revisão humana.

## 7. Exclusão de bibliotecas de terceiros

**RF-008/RF-009 [DETALHADO]**

A extração passa a ignorar arquivos de biblioteca e driver (`scormdriver.js`, `jquery.js`,
pastas `vendor/`, `lib/`, `node_modules/`…) e bundles minificados detectados por conteúdo.

**Justificativa medida:** num export do Articulate Storyline, o `lms/scormdriver.js`
sozinho produzia **2.589 dos 2.650 fragmentos (98%)** — mensagens internas do fornecedor
como *"Cannot make calls to the LMS before calling Start"*. Sem o filtro, a revisão
custaria US$ 1,28 para analisar código de terceiros. Com o filtro: 25 fragmentos.

⚠️ **Lição registrada:** a primeira versão do detector de minificação usava só o
comprimento de linha e descartou o `config.js` do pacote da CAIXA — o arquivo com todo o
conteúdo do curso, gerado numa única linha de 106 mil caracteres. Critério corrigido para
exigir linha longa **e** menos de 9% de espaços (prosa mantém espaços; minificação os
remove). Arquivos de conteúdo ficaram isentos da checagem.

## 8. RNF-001 — meta de tempo de processamento

**[REVISÃO PROPOSTA]**

A meta vigente é 12 horas, herdada da era dos pacotes de 10 GB. Medições reais:

| Pacote | Textos distintos | Lotes | Tempo | Custo (Sonnet 5) |
|---|---|---|---|---|
| 21 MB, 119 textos | 119 | 2 | **1 min 01 s** | US$ 0,115 |
| 43 MB, 821 textos | 821 | 9 | **11 min 04 s** | US$ 1,25 |

A extração local leva **2 segundos**; todo o resto é espera pela IA, em fila sequencial.

**Proposta de meta:** 95% das revisões concluídas em **até 10 minutos**, com paralelização
dos lotes (ganho medido de 3,4× — ver BACKLOG P0.1). Sem paralelização, um curso de 3.000
textos levaria ~35 minutos, o que nenhum revisor aguarda.

## 9. Robustez operacional — lacuna descoberta

**RNF [NOVO] — Recuperação de revisão interrompida**

Descoberto em uso: interromper o worker (`Ctrl+C`) no meio de uma revisão deixa o registro
preso em estado não-terminal (`Revisando IA`) **indefinidamente**. A interface fica em
polling eterno e a única saída foi intervenção manual no banco.

Agrava: por decisão de projeto (`task_acks_late=True`, para não perder trabalho se o
servidor cair), a tarefa retorna à fila e é **reprocessada do zero** — recobrando a IA
integralmente. Um `Ctrl+C` acidental custou US$ 1,25 em trabalho duplicado.

Requisitos derivados (BACKLOG P0.5 e P0.6):
1. Detector de revisão parada: marcar como `Falha` o que estiver há mais de N minutos sem progresso;
2. Botão de cancelar revisão na interface;
3. Retomada por lote, para que reprocessar não signifique repagar.

## 10. Cobertura por ferramenta de autoria

**RF-008/RF-009 [AMPLIADO] — leitura de JSON**

O caderno assume implicitamente que ler HTML e JavaScript basta. O perfilamento de 4
pacotes reais mostrou que não basta: duas das quatro ferramentas guardam o conteúdo em
JSON, e o sistema o ignorava por completo.

Passa a ser lido:

1. **Arquivos `.json` soltos** — usados pelo Gomo (21 arquivos) e por ferramenta própria
   (18 arquivos);
2. **JSON embutido em string JavaScript** — padrão do Articulate Storyline, que guarda o
   curso inteiro em `window.globalProvideData('slide', '{"title":...}')`. Antes esse bloco
   era capturado como **um único** fragmento de dezenas de milhares de caracteres, inútil.

**Resultado medido:**

| Pacote | Origem | Fragmentos antes → depois | Elegíveis | Situação |
|---|---|---|---|---|
| CAIXA | Gerado por IA | 868 → **868** | 77% | ✅ Coberto (inalterado) |
| builder | Ferramenta própria | 235 → **420** | 85% | ✅ Coberto |
| storyline | Articulate Storyline | 25 → **222** | **92%** | ✅ Coberto (era inviável) |
| gomo | Gomo | 2.004 → 2.737 | 39% | ⚠️ Ver observação abaixo |

**Ganho estrutural de segurança:** percorrer a estrutura JSON, em vez de aplicar expressão
regular sobre o texto, garante que **só valores são extraídos, nunca chaves**. O risco de
corrigir uma chave e quebrar a lógica do curso — que na v1.3 §4 exigiu uma camada de
detecção por contexto — deixa de existir por construção neste caminho.

**Sobre o pacote Gomo:** produz 2.737 fragmentos com apenas **2 caracteres acentuados**. O
arquivo de conteúdo é `content_..._en_GB_data.json` e as repetições (`'This is the extras
tooltip'`, 231 vezes) são texto de demonstração da ferramenta. **Conclusão: é um export de
template, não um curso finalizado em português.** Não é falha de cobertura. Recomenda-se
obter um curso Gomo real para avaliar a ferramenta.

**Requisito derivado — RNF [NOVO]: filtro por idioma.** Um curso em pt-BR não deveria
consumir IA revisando strings em inglês do framework. Registrado como P2.3b no backlog.

**Chaves de conteúdo observadas** (calibração que vale documentar, porque é conhecimento
obtido de dados reais e não de documentação de fornecedor): no Storyline o texto das telas
fica em `children`, `title`, `displaytext`, `slidetitle` e `altText`; o ruído fica em
`font-family`, `x`, `y`, `d` (vetores SVG) e `name` (nomes de fonte).

## 11. Pendências abertas após a v1.3

1. **Meta de tempo** (§8): confirmar a proposta de 10 minutos para 95% das revisões.
2. **Legendas** (`.vtt`, `.srt`): o Won't have exclui "revisão de áudio e vídeo", mas
   legenda é texto. Está dentro ou fora?
3. **Fronteira com OCR** (herdada da v1.2 §9.3): analisar uma captura de tela lê o texto
   contido em imagens. Erro de português dentro de imagem é revisão visual ou OCR?
4. **Política de auto-aplicação por projeto**: manter o padrão conservador ou permitir
   projetos com aplicação ampla?
5. **Teto de custo por período** e política de alerta.
6. Herdadas: gabarito com 5 SCORMs reais; meta de cobertura de captura (RNF-021);
   texto formal de não-treinamento; escopo definitivo do DG na fase 2.

---
Fim do documento — Caderno de Requisitos v1.3 · 2026-07-26 · Confidencial
