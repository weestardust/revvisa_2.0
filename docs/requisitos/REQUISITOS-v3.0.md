# Requisitos — adendo v3.0

> Data: 2026-08-06
> Anterior: [v2.9](REQUISITOS-v2.9.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Rodada nascida de duas frases do responsável, depois de triar a revisão **#45**
(um storyboard em PPTX de assessment da CAIXA):

> *"Storyboard ou outras palavras estrangeiras não devem ser mapeadas, a não ser
> que estejam escritas erradamente mesmo na outra língua."*

> *"Tem também instruções que não devem ser corrigidas como `Nº Tela: xxxxx |
> Nível:`, `DG, usar uma foto...`. O próprio sistema entendeu que é uma
> instrução interna. Isso não precisa trazer revisão. Assim temos menos custo."*

As duas apontam para a mesma coisa e ela não é um defeito de código: **o sistema
supunha que todo material que chega é o produto final, em português.** A #45 não
é nenhum dos dois — é um documento de produção, com jargão de produção e
vocabulário de mercado. Das 239 linhas de triagem que ela gerou, **70 (29%)
eram ruído das duas famílias**.

---

## 1. O diagnóstico, medido antes de escrever código

Revisão #45, `396801_CAIXA_SB_Assessment_RelacionamentoPJATACADO_V02.pptx`
(o `SB` do nome é *storyboard*): **1.602 fragmentos, 635 distintos, 239
apontamentos para apenas 44 trechos distintos.**

| Família | Apontamentos | O que é |
|---|---|---|
| `[Percepção Inicial]`, `[BOM]` | 84 | placeholder de célula de tabela |
| `DG, usar uma foto…` (8 variantes) | ~50 | recado ao Designer Gráfico |
| `Nº Tela: … \| Nível:` (33 variantes) | ~35 | cabeçalho da folha de roteiro |
| `Storyboard`, `Cross`, `selling`, `cross-selling`, `Badges` | 7 | inglês correto |

### 1.1 A IA não errou — o prompt é que não sabia o que estava lendo

O bloco `Qualidade Instrucional` do system prompt manda, com todas as letras:

> *"E TAMBÉM conteúdo não finalizado que chegou ao curso publicado — placeholders
> como `[DEFINIR]`, `TODO`, `XXX`, Lorem ipsum (…). Isso é falha grave de
> qualidade: o aluno enxerga rascunho. **Reporte SEMPRE que encontrar**, com
> severidade Alta."*

Num **curso publicado** essa regra está certa e é valiosa. Num **roteiro de
produção** ela é o propósito do documento: `DG, usar uma foto...` é uma ordem
para o designer, e `Nº Tela: 24 | Nível:` é o cabeçalho da página. A frase que a
IA escreveu — *"instrução interna/rascunho de design direcionado à equipe de
desenvolvimento gráfico (DG)"* — estava **correta**; ela simplesmente descrevia
o documento em vez de achar um defeito nele.

Isso importa para a escolha da correção: **o system prompt não foi tocado.** Ele
está travado byte a byte por teste na CI desde o P1.5, porque mudá-lo invalida a
comparabilidade de todo o histórico de medição. A correção foi tirar o texto do
caminho antes da IA — o que, de quebra, é a única forma que também atende o
*"assim temos menos custo"*.

### 1.2 O ORT-2 não achou nada, e achou 7 coisas erradas

As 7 suspeitas de vocabulário da #45 eram **7 palavras inglesas escritas
corretamente**. Zero erro real. Uma ferramenta com essa taxa não é imprecisa:
ela é a ferramenta que o revisor aprende a ignorar — e, no dia em que ela achar
o erro verdadeiro, ele passará direto por cima.

---

## 2. ORT-3 — estrangeirismo escrito certo não é erro de ortografia

`app/services/dicionario.py`.

### 2.1 A regra, implementada literalmente

O pedido tem duas metades e as duas viraram código: palavra estrangeira **não é
apontada**, *"a não ser que esteja escrita erradamente mesmo na outra língua"*.
Ou seja, o critério não é *"parece inglês"* — é **existir num dicionário de
inglês**.

Vendorizado `en_US` (SCOWL/Hunspell, o mesmo que o LibreOffice distribui) em
`app/data/hunspell/`: 551 KB, Copyright 2000-2018 Kevin Atkinson, licença
permissiva com atribuição, `README_en_US.txt` versionado junto. Carga medida:
**0,2 s**.

Duas ligações, e a segunda é a que faltaria se o pedido fosse lido pela metade:

1. **`verificar_fragmentos`** — palavra que o pt_BR recusa e o en_US aceita
   deixa de virar suspeita;
2. **`revisar_apontamentos_da_ia`** — correção da IA sobre palavra inglesa
   válida **perde a auto-aplicação**. Sem esta, o sistema pararia de *apontar*
   `selling` e continuaria gravando `selling → vendas` direto no pacote do
   cliente, que é exatamente o efeito que a regra existe para impedir.

### 2.2 Medido nos quatro materiais que ainda estavam em disco

| Material | ORT-2 antes | Vetadas (inglês) | Depois |
|---|---|---|---|
| #45 storyboard PPTX | 8 | 7 — `Storyboard`, `Cross`, `selling`, `cross-selling`, `Badges`, `rating`, `looping` | **1** (`xxxxx`) |
| #42 SCORM | 75 | 41 — `banking`, `broker`, `investment`, `redemption`… | 34 |
| #43 e #44 DOCX | 2 | 0 | 2 — `MIÇÃO`, `recomendacao` |

**Zero erro real perdido nos quatro.** `feddback` continua sendo apontado: não
existe em inglês também, que é precisamente o caso que a regra manda manter.

### 2.3 A recusa do espanhol é medida, não preguiça

Espanhol **não** entra, e a razão é forte o bastante para ficar escrita: as
formas que são erro em português são espanhol perfeito. `profesor`, `necesario`,
`comun`, `oficina` passariam intactas — e essa é justamente a família de erro
mais comum em material traduzido, que é boa parte do que a Revvo revisa. Um veto
por espanhol esconderia o que a camada existe para achar.

### 2.4 Limite declarado

Um erro de digitação em português que por acaso resulte numa palavra inglesa
válida deixa de ser apontado por esta camada. É o preço da regra, e ele é menor
que sete linhas de ruído por curso corporativo — que usa dezenas de
estrangeirismos por definição.

Um segundo limite apareceu na medição do #42 e **não** foi resolvido nesta
rodada: as 34 suspeitas que sobraram ali são quase todas **nomes de classe CSS**
(`rp-dots-lbl`, `pn-badge`, `qz-body`), extraídas como se fossem texto de um
SCORM em HTML. É outra família de falso positivo, com outra causa, e fica
registrada aqui para não ser confundida com o que esta rodada tratou.

---

## 3. Instrução interna de produção sai antes da IA

`app/services/producao.py` — módulo novo.

### 3.1 As três decisões do responsável

| Pergunta | Decisão |
|---|---|
| Vale só em roteiro, ou sempre? | **Sempre**, e declarado na cobertura |
| Colchetes (`[Percepção Inicial]`, `[BOM]`) entram? | **Não** — só `Nº Tela:` e `DG,` |
| Onde ficam os padrões? | **No código**, como padrão da casa |

**"Sempre" tem um preço, e ele foi aceito de olhos abertos:** se um dia uma
instrução de produção vazar para um SCORM publicado, ela deixa de virar
apontamento. O que impede isso de virar a família de defeito que este projeto
persegue desde julho — *ausência de achado não se distingue de ausência de
verificação* — é o acordo que veio junto: **descartar pode, sumir não.**

**O colchete ficou de fora por um caso concreto:** `[Nome]` em `2. [Nome],` é
personalização em tempo de execução — texto que o aluno lê. Uma regra de
colchete separa mal isso de `[BOM]`, e o custo de errar é descartar conteúdo
real sem ninguém notar. São 84 dos 239 apontamentos que continuam vindo, de
propósito.

**Padrão da casa e não cadastro por cliente** porque `DG` é convenção da própria
Revvo, não de um cliente. Se aparecer cliente com jargão próprio, o caminho já
está desenhado: um `TipoRegra` novo (*"Trecho Ignorado"*) com os quatro níveis
de precedência que o P1.5 construiu. Até lá, uma lista no código com teste é
mais honesta que uma tela de cadastro que ninguém preenche.

### 3.2 Onde o filtro roda, e por que ali

Logo depois de `_varrer_e_extrair`, **antes da IA, do ORT-1 e do ORT-2** — e a
ordem é verificada por teste. Filtrar depois limparia a tela e pagaria os tokens
do mesmo jeito; o pedido citava as duas coisas. E o ORT-2 acharia `xxxxx` dentro
de `Nº Tela: xxxxx | Nível:`, que é ruído sobre ruído.

### 3.3 Medido

| | #45 |
|---|---|
| Fragmentos | 1.602 → **1.474** |
| Distintos (o que vai à IA) | 635 → **605** (−4,7% de token de entrada) |
| Textos distintos descartados | **30** |
| Apontamentos que deixam de existir | **63 de 239 (26%)** |

Nos outros três materiais (#42 SCORM, #43 e #44 DOCX): **zero descartado** —
nenhum deles é roteiro de produção. O filtro não encontra o que não existe, que
é o comportamento certo e vale a medição.

### 3.4 A coluna nova, e por que ela é exceção

`revisoes_scorm.ignorados_json` (migração `854aec10ba9d`, nulável, sem
preenchimento retroativo). Guarda `{total, distintos, exemplos, motivos}`.

O módulo `cobertura.py` sempre declarou que **tudo ali é derivado** do que já
está gravado, sem coluna nova para alguém esquecer de preencher. Esta é a
primeira exceção, e ela tem motivo: o filtro roda sobre os **fragmentos**, e o
material do cliente é apagado na retenção de 30 dias. Não há de onde derivar
depois. Ou o worker grava na hora, ou o descarte só existe no log do worker —
que é exatamente onde o motivo da falha morava antes da coluna `erro`, e não
servia pelo mesmo motivo: **quem clicou não lê o terminal.**

A frase que aparece na tela traz o número **e os exemplos**. `213 trechos
ignorados` sem exemplo é um número que ninguém consegue conferir.

---

## 4. Nove mutações, três verdes — e as três eram falhas minhas

Validação por mutação, o padrão do projeto desde o ROB-1. Nove defeitos
plantados; **três passaram verdes na primeira rodada**, e cada um é uma lição
diferente:

### 4.1 O teste que media outro filtro e dizia medir este

Mutação: desligar o veto de inglês na varredura. **Verde.**

O fragmento do teste era `"O material traz um Storyboard completo..."`. Com
`Storyboard` em maiúscula depois de `um`, o filtro `_e_nome_proprio` — que já
existia — engolia a palavra antes de o veto de inglês ser consultado. A
verificação passava, e passava **pelo motivo errado**: ela nunca havia
exercitado a linha que dizia exercitar.

Corrigido usando `storyboard` e `cross-selling` em minúscula, onde o veto é o
único filtro que pode barrar.

### 4.2 Grep de fonte não é verificação de comportamento

Mutação: fazer `cobertura` nunca ler a coluna. **Verde.**

Minha verificação procurava a string `ignorados_json` no fonte de
`cobertura.py`. A mutação não apagou a string — só fez a leitura nunca
acontecer. Grep prova que a palavra existe, não que a função funciona.

Corrigido exercitando `_linha_de_instrucao_de_producao` de verdade, com um
objeto mínimo no lugar da revisão. O grep de fonte **continua**, mas só onde ele
é a ferramenta certa: provar que o worker *chama* o filtro.

### 4.3 A âncora que o teste não alcançava

Mutação: remover o `^` do padrão de cabeçalho. **Verde.**

Meu caso era `"Confira na tela: os dados aparecem..."` — que não casa o padrão
nem **com** nem **sem** a âncora. Eu havia escrito uma verificação sobre uma
propriedade que ela não conseguia tocar.

O caso real, e ele é concreto: no OOXML dois *runs* de texto vizinhos podem sair
no mesmo fragmento, e aí o cabeçalho aparece **depois** de conteúdo de verdade —
`"Resumo do módulo introdutório. Nº Tela: 12 | Nível: Básico"`. Sem a âncora, o
fragmento inteiro seria descartado, conteúdo junto.

> É a **oitava** vez que este projeto encontra a família *"toda verificação
> precisa provar que verificou, não só que passou"* — e a **terceira seguida** em
> que o tropeço é de quem estava medindo (SEG-7, P0.8, agora esta). A defesa que
> funcionou nas três foi a mesma: **mutar antes de acreditar no verde.**

Depois das correções, as nove mutações deixam algo vermelho.

---

## 5. Um achado de lado: a lista de cobertura tinha divergido da CI

`scripts/medir_cobertura.py` declara no comentário que roda *"os mesmos scripts
da CI, na mesma ordem"*. Não rodava: `testar_ortografia`, `testar_dicionario` e
`testar_imagem` entraram na CI em 2026-08-05 e ninguém os acrescentou na tupla.

**O efeito medido foi pequeno — 83,3% → 83,7%** — e vale dizer por quê, para não
registrar um susto que não houve: `testar_e2e` roda o worker **em processo**, e o
worker chama ortografia e dicionário; os módulos já estavam sendo exercitados de
lado. Sozinhos, os três cobrem `ortografia.py` a 96,9% e `dicionario.py` a 90,1%.

O defeito não é o percentual: é **a lista mantida à mão divergir da CI em
silêncio**. Desta vez o módulo faltante já tinha cobertura por outro caminho; na
próxima pode não ter, e o piso continuaria verde sobre um módulo que ninguém
exercita. Só apareceu porque um script novo foi somado.

---

## 6. O que fica em aberto

- **Nada disto rodou com IA real.** A economia de 4,7% de token de entrada e as
  63 linhas a menos de triagem são calculadas sobre os fragmentos, não medidas
  numa revisão paga. A primeira revisão nova confirma ou desmente.
- **`[Percepção Inicial]` e `[BOM]` continuam vindo** — 84 apontamentos, por
  decisão. Se incomodarem na próxima revisão, a conversa é sobre colchete, não
  sobre este filtro.
- **As 34 suspeitas de classe CSS do #42** (§2.4) são uma família própria de
  falso positivo do ORT-2, ainda aberta.
- **O prompt continua supondo material publicado.** Esta rodada tirou dois tipos
  de texto do caminho; ela não ensinou o sistema a distinguir *roteiro* de
  *curso*. Se essa distinção passar a valer para outras regras, o lugar dela é
  uma escolha explícita de quem envia, não uma dedução por extensão de arquivo.
