# Requisitos v2.0 — Entrega por fases

**Data:** 2026-08-01
**Documento vigente.** Substitui a v1.9 como referência corrente; a v1.9 e anteriores
continuam valendo como histórico das decisões que descrevem.

---

## 1. Por que fases, e por que nesta ordem

A diretoria da Revvo **não quer o SCORM no momento**. O SCORM é a etapa **final** do
projeto de e-learning, e o que se quer revisar primeiro é a entrega **anterior** — os
roteiros. Isso inverte a ordem natural de dificuldade:

| Fase | Escopo | Aplica ajuste? | Situação |
|---|---|---|---|
| 1 | Roteiros: PPTX, DOCX, SRT | Sim | ✅ completa |
| 2 | Revisão gráfica: DOCX de tradução (Storyline) e pacote HTML publicado | **Só no DOCX** | ✅ completa |
| 3 | SCORM com download ajustado | Sim | ✅ já existia |
| 4 | Vídeo: revisão visual + transcrição | a definir | ⬜ não iniciada |

**Entrada por link foi descartada da Fase 2** (§4.3): para Storyline, o caminho é o Word.
Outras ferramentas de autoria poderão ser testadas por link mais adiante.

**A Fase 3 já estava pronta antes de a Fase 1 começar** — é o produto original. Vale
registrar para ninguém reconstruir o que existe.

---

## 2. Fase 1 — roteiros (completa)

### 2.1 O que já existia

PPTX e DOCX funcionavam ponta a ponta desde o P5.1/P5.2. A Fase 1 exigiu **apenas** o SRT.

### 2.2 SRT: a decisão estrutural

O `.srt` é o **primeiro formato aceito que não é um container**. Todos os outros são ZIP
por dentro (SCORM, PPTX, DOCX são todos `.zip`); o SRT é texto puro. Consequências:

- **Detecção não pode ser por assinatura de bytes.** O que identifica uma legenda é a
  presença de **linha de tempo** (`00:00:01,000 --> 00:00:04,000`), que nenhum outro tipo
  de texto tem. Um `.txt` qualquer é recusado — sem linha de tempo não há legenda, e
  aceitar geraria revisão sem âncoras.
- **"Extrair" é copiar.** Não há membro que possa escapar da pasta (zip-slip), porque não
  há membro. O teto de tamanho continua valendo.
- **A entrega é o próprio arquivo.** Compactar obrigaria quem recebe a descompactar para
  usar no player, e o `.srt` já é o artefato final.

### 2.3 Unidade de extração: o bloco, não a linha

Uma legenda é quebrada em duas linhas por **limite de largura na tela**, tipicamente no
meio da frase:

```
2
00:00:05,120 --> 00:00:08,900
Aki voce vai aprender sobre os
procedimentos da empresa.
```

Extrair por linha mandaria `"Aki voce vai aprender sobre os"` sozinho para a IA — revisão
sobre meia frase. **Decisão: o bloco inteiro é um fragmento**, com as quebras internas.

**Custo aceito:** uma sugestão pode voltar sem a quebra, juntando as duas linhas. É
visível para quem revisa, e preferível a revisar picado.

### 2.4 O que NUNCA é extraído

Número da legenda e linha de tempo. Não há nada de linguístico ali, e corrigir um
timestamp **dessincroniza a legenda do vídeo inteiro a partir daquele ponto**.

### 2.5 As duas recusas (o formato não tem escape)

Diferente de HTML, JSON ou XML, o SRT **não tem mecanismo de escape**. Duas sequências
mudam a estrutura e não podem ser neutralizadas:

| Sequência | O que causa | Decisão |
|---|---|---|
| Linha em branco | Encerra o bloco. A legenda vira duas, e **toda a numeração seguinte desalinha** | Recusa com motivo |
| `-->` | Pode ser lido como linha de tempo por parte dos reprodutores | Recusa com motivo |

Remover ou "consertar" alteraria o texto que a pessoa aprovou. **Recusar deixa o ajuste
para a mão** — o padrão da casa quando a alternativa é corromper em silêncio.

### 2.6 A validação final

`_validar_srt` compara **todas** as linhas de tempo antes e depois. Qualquer diferença
reprova o arquivo inteiro. O texto das falas não é comparado — mudá-lo é o que se pediu.

Justificativa: **legenda dessincronizada é pior que legenda com erro de português**. O
erro de português é local; a dessincronia estraga o vídeo inteiro dali para a frente.

### 2.7 Defeito encontrado durante a implementação

A primeira versão da regex de linha de tempo terminava em `$` sob `re.MULTILINE`. Em
arquivo **CRLF**, o `$` casa antes do `\n`, deixando o `\r` no meio — e a regex não
reconhecia **nenhuma** legenda gerada no Windows, que são quase todas. Corrigido com
`\r?$`, e o caso está travado por teste com CRLF explícito.

### 2.8 O que NÃO está provado

O **caminho** está testado (26 verificações, custo zero, na CI). A **qualidade da revisão
de legenda, não** — nada rodou com IA de verdade.

O system prompt foi escrito para curso e desconhece as restrições próprias de legenda:
caracteres por linha, tempo de leitura, onde quebrar a frase. Ele revisa o português
corretamente, mas pode sugerir frase mais longa do que caberia na tela no tempo
disponível. **Se isso importar, é critério de qualidade por projeto (P1.6) — não código.**

---

## 3. Calibração do ruído de Storyline (2026-08-01)

### 3.1 O erro que quase entrou

A primeira análise classificou `paths.js` como "geometria vetorial" e concluiu que **87%
do que ia para a IA era ruído**. Estava errado: a classificação foi feita pelo **nome do
arquivo**, sem olhar o conteúdo. `paths.js` é justamente onde o texto do curso mora:

```
[Lib.commandset-14.children[0]]  'Analise a operacao, desbloqueie etapas e construa...'
```

Cortá-lo teria removido o conteúdo do curso. **Lição: filtrar por caminho do dado, nunca
por nome de arquivo.**

### 3.2 O que foi de fato removido

Medido em curso real (54 slides, 2.140 fragmentos → 1.001 distintos):

| Removido | Quantidade | Por quê |
|---|---|---|
| `stringTables` / `string_table` | 88 | Mensagens **do player da Articulate**, em inglês ("Hide captions (Ctrl+Alt+C)"). Não são texto da Revvo nem do cliente, e um apontamento ali seria inaplicável |
| Nome de arquivo de mídia | 86 | O Storyline preenche `altText` com o nome do arquivo por padrão |

**Resultado: 1.001 → 830 (−17%).** Auditoria do conjunto removido confirma **zero**
textos de curso.

### 3.3 O `alt` ruim continua sendo um problema

Um `altText` valendo `btn_home_n.png` **é** um defeito real — de **acessibilidade**, não
de redação. Mandá-lo para a revisão linguística produz "corrija a grafia de
btn_home_n.png", que não ajuda ninguém. Se um dia virar apontamento, o lugar é a
verificação estática (`services/integridade.py`), com texto próprio.

---

## 4. Fase 2 — o que foi descoberto antes de construir

### 4.1 O DOCX de tradução do Storyline é o melhor caminho

O arquivo que o cliente chamou de "textos com prints" é um **Articulate Storyline
Translation export**:

```
| ID 🔒 |      Type       |   Source Text    |   Translation    |
| 9j4   | Text Box 1      | MISSÃO EXPLORER  | MISSÃO EXPLORER  |
```

Com tabelas `Preview Image` intercaladas — **um print por slide**, casado com os textos
daquele slide pela estrutura do documento.

Medido: 5.091 fragmentos → 1.447 distintos, **38% conteúdo real** (contra 13% na primeira
medição do pacote Web, número depois corrigido para 79% — ver §3.1).

**Por que é o melhor caminho de aplicação já encontrado:** o ajuste volta ao curso pela
função de **importação de tradução do próprio Storyline**. Ninguém precisa mexer em
JavaScript, e o risco de quebrar o curso desaparece.

**Pendência conhecida:** o sistema hoje corrigiria **as duas** colunas (`Source Text` e
`Translation`). O certo é mexer **só na `Translation`** e preservar o original como
referência.

### 4.2 Por que os prints saem barato aqui

O P3 do backlog está dimensionado como caro porque assume que **nós** produzimos as
capturas: renderizar em navegador headless (P3.1, `G`) e navegar entre telas (P3.3, `G`).

**No DOCX de tradução essas duas etapas não existem** — o Storyline já exportou os
prints. Sobra o miolo (P3.4, `M`): mandar imagem junto do texto e interpretar a resposta.

**Ressalva:** isso vale para **este formato**. Um SCORM comum não traz print nenhum, e aí
volta a ser o P3 caro.

### 4.3 Link do Review 360 — ❌ DESCARTADO em 2026-08-01

**Decisão do usuário: para Storyline, a entrada é o Word (export de tradução).** O link do
Review 360 sai do escopo. Outras ferramentas de autoria poderão ser testadas por link mais
adiante, e é por isso que a investigação fica registrada abaixo — não como pendência, mas
como **método** para o próximo teste.

Por que a decisão faz sentido: o Word entrega tudo que o link entregaria **e mais**. Pelo
link haveria só relatório; pelo Word há relatório, prints e o ajuste voltando ao curso pela
função de importação do próprio Storyline. O link era o caminho mais cômodo e o mais pobre.

**Nenhuma linha de código de link foi escrita.** A investigação foi toda por linha de
comando; não há nada a remover.

#### Método, para quando outra ferramenta for testada

O que funcionou para descobrir como um curso publicado serve seu conteúdo:

1. Abrir o link em **janela anônima** (é o que força o caminho público) com o DevTools em
   **Fetch/XHR**, recarregar e usar **`Copy all listed URLs`**.
2. Procurar na lista o host de conteúdo estático (aqui, `articulateusercontent.com`) — é
   ele que serve os arquivos, e não o domínio do link.
3. Procurar um **manifesto** que liste as telas (aqui, `html5/data/js/data.js`). É o que
   diz se dá para pegar o curso inteiro ou só o que carregou.
4. Baixar e rodar `python -m scripts.perfilar <pasta>` para medir quanto texto sai.

Dois avisos que custaram tempo nesta investigação:
- **O HAR do DevTools é sanitizado**: remove `Authorization` e cookies. Uma requisição
  autenticada parece anônima nele, e isso gerou uma conclusão errada no meio do caminho.
- **Colar HAR em conversa não funciona** — 95% do arquivo são stack traces de JavaScript.
  `Copy all listed URLs` dá a mesma informação útil em algumas dezenas de linhas.

#### O que se descobriu (registro)

Investigação completa em 2026-07-31/08-01. O que ficou **provado**, tudo sem autenticação:

```
story.html                       → 200
html5/data/js/data.js            → 200   (lista os slides)
html5/data/js/<slide>.js         → 200   (um por slide)
```

E `data.js` lista **54 de 54** slides — o risco de "cobertura silenciosamente incompleta"
que se temia **não se confirmou** para Storyline.

**O elo aberto:** o caminho usa uma chave de conteúdo (`WRKa-Ola1gBfdlFd`) que **não é
derivável do link**. O oembed público devolve uma chave *diferente* (a do thumbnail). Pela
captura de rede, ela chega via `socket.io` — replicável, mas é engenharia reversa de
protocolo. Hoje a chave só se obtém abrindo o DevTools, o que é teste de laboratório, não
produto.

Outros achados da investigação:
- `api.articulate.com/review/items/<id>` → **401** (`null token not allowed`)
- `review-requests/bootstrap/<id>` → 200, mas **sem** a chave de conteúdo
- Oito variações de endpoint público → 404
- O HAR do DevTools é **sanitizado**: remove `Authorization` e cookies, o que fez uma
  requisição autenticada parecer anônima e gerou uma conclusão errada no meio do caminho

**Riscos levantados — valem para QUALQUER ferramenta que venha a ser testada por link,**
e é por isso que continuam aqui depois do descarte:

| Risco | Gravidade |
|---|---|
| API sem contrato — o fornecedor muda quando quiser, e quebra em silêncio | Alta |
| Distinguir "sem texto" de "sem acesso" — relatório vazio não pode parecer curso impecável | Alta |
| SSRF: o servidor passa a buscar URL fornecida por usuário; exige lista branca | Alta |
| Sem snapshot do que foi revisado (o pacote fica guardado; o link não) | Média |
| Sem aplicação de ajuste — link entrega só relatório | Média |
| Termos de uso do fornecedor sobre acesso automatizado | A conferir — não é decisão técnica |

Os três primeiros são de **produto**, não de implementação: valem igual para Rise, Captivate
ou qualquer outra. O segundo é o mais traiçoeiro — um relatório vazio por falta de acesso é
indistinguível, para quem lê, de um curso sem problemas.

### 4.4 Decisão registrada do usuário

> "Aqui só precisa aplicar ajuste se for DOCX, se for link ou pacote só traz o relatório."

Isso simplifica a Fase 2: link e pacote HTML **não** precisam de âncora utilizável nem de
geração de pacote revisado.

---

### 4.5 Pacote publicado para web, sem manifesto (feito)

A publicação "Web" das ferramentas de autoria **não gera `imsmanifest.xml`** — ela não é
SCORM e não há LMS envolvido. Antes o pacote era recusado com uma mensagem sobre manifesto,
que não diz nada a quem só publicou do Storyline e nunca pediu SCORM.

Agora existe o subformato `html`, reconhecido por um critério **deliberadamente simples**:
existir ao menos um arquivo `.html`. Não se tenta adivinhar a ferramenta de autoria
(`story.html`, `index.html`, e o que mais vier) — a varredura seguinte já é genérica sobre
HTML/JS/JSON, e uma lista de nomes conhecidos só criaria manutenção para recusar cursos
legítimos de ferramentas que ninguém mapeou. O que o teste precisa garantir é não confundir
com outro tipo de `.zip` que chegue por engano, e um `.zip` de fotos não tem HTML.

`_validar_zip` deixa de exigir arquivo-assinatura nesse formato — cobrar `imsmanifest.xml`
na saída reprovaria um pacote que o sistema acabou de aceitar na entrada.

### 4.6 Abas por tipo de entrega (feito)

**Agrupadas pelo que a pessoa recebe de volta, não pela extensão do arquivo.** Agrupar por
extensão daria sete itens quase iguais; o que muda de verdade — e o que ela precisa saber
**antes** de subir — é o resultado:

| Aba | Aceita | O que devolve |
|---|---|---|
| Roteiro | `.pptx`, `.docx`, `.srt` | Relatório **e** arquivo corrigido |
| Curso publicado | `.zip` (web, sem manifesto) | **Só** relatório |
| Pacote SCORM | `.zip` com `imsmanifest.xml` | Relatório **e** pacote corrigido |

O problema que isso resolve: era uma caixa só aceitando quatro extensões, e o mesmo botão
levava a resultados muito diferentes sem avisar. Quem subia um curso publicado ficava
esperando um download que nunca vem.

`testar_visual.py` compara as abas da tela com `_EXTENSOES_ACEITAS` do servidor: divergir é
silencioso **nos dois sentidos** — formato novo no servidor que nenhuma aba oferece fica
inalcançável, e extensão oferecida na tela que o servidor recusa só falha depois de a
pessoa escolher o arquivo e clicar em enviar.

---

### 4.9 Entrada por endereço web (feito) — e a decisão sobre o Builder

**Link voltou ao escopo em 2026-08-01**, mas não o do Review 360: o que entra são cursos
publicados que **servem os arquivos diretamente**.

Testados dois endereços da Revvo:

| Origem | Resultado |
|---|---|
| `somosrevvo.kinghost.net/CAIXA/proficiencia/gov/v02` (FTP) | ✅ **implementado.** 677 fragmentos, 623 distintos, 71% auto-aplicáveis |
| `builder.revvo.com.br/preview/project/425/public` | ⏸️ inventário obtido, endpoint de conteúdo pendente |

**Por que o FTP é fácil e o Review 360 não era:** o `index.html` linka tudo com
`<script src>`. A descoberta dos arquivos é trivial — o gargalo que inviabilizou o Review
360 simplesmente não existe em curso feito à mão.

**O que é baixado:** só `.html`, `.js` e `.json`. Imagem e vídeo são quase todo o peso e
nenhum byte deles seria revisado — o curso da CAIXA são **210 KB em 5 arquivos**. O pacote
montado **não é um curso funcional**, e isso está declarado no módulo.

**SSRF.** É o primeiro ponto do sistema em que o servidor busca um endereço que o usuário
digitou. Sem trava, bastaria pedir `http://169.254.169.254/...` para ele ler credenciais de
nuvem e devolvê-las no relatório. Defesas: só http/https; o host é **resolvido e o IP
conferido antes de conectar** (nome público que aponta para IP privado — rebinding — é
recusado); cada redirecionamento é reconferido; lista branca opcional; tetos de arquivos,
bytes e profundidade.

**Escopo pelo prefixo, não pelo host.** `.../gov/v02/` não pode arrastar `v01` e `v03`
junto. Por isso o baixador segue o redirecionamento da URL inicial antes de fixar a base: 
`.../v02` redireciona para `.../v02/`, e sem a barra o diretório de referência viraria
`/gov`, alargando o escopo para todas as versões do curso.

#### Armadilha encontrada no curso da CAIXA

A primeira linha do `config.js`:

```js
/* GERADO por build.js a partir de config.json — NÃO editar à mão. */
```

Como link gera **apenas relatório**, hoje não há risco. Mas se a aplicação de ajustes valer
para este formato um dia, escrever no arquivo gerado **seria perder o trabalho no próximo
build** da equipe. A fonte é o `config.json`.

Também há um campo `_PENDENTE_CONTEUDO` com notas internas de produção ("confirmar com o
cliente do GOV"). Não é texto do aluno; mandá-lo para a revisão linguística gera apontamento
inútil. Filtrar é possível, e ficou como pendência.

#### Builder — implementado como reconhecedor TEMPORÁRIO

A rota veio da captura de rede do usuário (2026-08-01), navegando entre páginas do preview:

```
/preview/get_page_content/<idioma>/<id>.html     ← usado (texto limpo)
/preview/get_page_content/<idioma>/<id>.json     ← a fonte, com HTML embutido
/preview/get_page_content/<id>.json              ← 302, redireciona para a de idioma
```

**Por que sete tentativas anteriores deram 404:** faltava a **extensão**. `/2198` não
existe; `/pt-BR/2198.html` existe. Um caractere de diferença entre "impossível" e "pronto".

**Usa o `.html`, não o `.json`.** O JSON é a fonte, mas guarda o texto **dentro de HTML
embutido** (`content.text` com `<div class="component-wrapper">…`), e mandar isso para a IA
levaria marcação junto. O `.html` é o mesmo conteúdo já renderizado, e cai no extrator de
HTML — o mais maduro do sistema, com âncora precisa e leitura de `alt`/`title`/`aria-label`.

**A casca inicial é descartada.** A página `/preview/project/<id>/public` não contém curso
nenhum — só o inventário. Mantê-la no pacote geraria ruído e faria o relatório parecer ter
analisado algo que não analisou.

**Se o Builder mudar o formato, o baixador não quebra:** `_paginas_do_builder` devolve lista
vazia e o download segue pelo caminho genérico. Travado por teste (snapshot ausente,
ilegível e sem `previewPages`).

Medido no projeto 426: **5 páginas, 67 fragmentos, 55 distintos, ~US$ 0,04**. Já apareceu um
`Lorem ipsum dolor` — placeholder publicado, que é apontamento de severidade Alta.

**Isto continua sendo contorno.** A decisão de destino, preferida pelo usuário, é a
**opção 2**:

> O time do Builder expõe um endpoint pensado para revisão — algo como
> `/api/projeto/<id>/textos`, devolvendo os textos com identificador de página. Não é
> engenharia reversa, é **integração**: com contrato, estável, e sem os riscos de §4.3. Se o
> Builder aceitar **receber** texto corrigido, o ajuste volta pela ferramenta, como já
> acontece com o Word do Storyline.

Quando esse endpoint existir, `_paginas_do_builder` e o bloco que o chama saem — são ~40
linhas isoladas, marcadas como temporárias no módulo.

---

## 5. Organização dos documentos (2026-08-01)

Os 10 arquivos `REQUISITOS-v*.md` saíram da raiz para `docs/requisitos/`, com índice em
`docs/requisitos/LEIA-ME.md`.

**Não foram consolidados num arquivo só, e isso foi decisão, não preguiça.** São 3.039
linhas: um arquivo único seria pior de navegar que dez, e são registros **datados e
imutáveis** — cada um documenta o que foi decidido num marco, como um histórico de commits.
Juntar tudo apagaria a cronologia, que é justamente a parte útil quando alguém pergunta "por
que isso é assim?". A dor real não era "muitos arquivos", era "não sei qual olhar" — e isso
o índice resolve.

**Nada foi apagado.** `RELATORIO-EXECUTIVO.md` (2026-07-26) e `RESUMO-E-CUSTOS.md`
(2026-07-30) se sobrepõem em custo e riscos, mas o primeiro é o **único** com medição de
*qualidade da revisão* e de *cobertura por ferramenta de autoria*, e o segundo é o único com
preços conferidos na fonte e modelo de cobrança.

`scripts/verificar_docs.py` entrou na CI: link quebrado em markdown não falha em lugar
nenhum — o arquivo continua abrindo e só quem clica descobre. Eram 43 referências movidas de
uma vez.

---

### 4.7 Leitura do export de tradução (feito)

`app/services/traducao.py`. Três descobertas que valem registro, porque nenhuma está
documentada pela Articulate e todas quebrariam uma implementação ingênua:

| Descoberta | Por que importa |
|---|---|
| O `r:embed` é `R` + hash, **não** `rIdN` | Um padrão `rId\d+` — que é o da maioria dos DOCX — não encontra **nenhuma** imagem neste arquivo |
| As imagens são PNG gravadas como `.bin` | O tipo tem de vir da **assinatura**; a extensão não diz nada |
| O print fica na tabela de cabeçalho (`Slide ID` + `Preview Image`), não na de textos | É o que permite casar print ↔ slide |

E `wp:docPr name` traz o **nome legível** da tela ("1.1 Capa", "Slide Layer: barra
superior") — o melhor identificador possível para o relatório, porque é como o autor vê a
tela dentro da ferramenta.

**Resultado medido** no arquivo real de 54 slides:

| | Antes | Depois |
|---|---|---|
| Fragmentos | 5.091 | **864** |
| Textos distintos | 1.447 | **515** |
| Telas com print | — | **173** |

A queda vem de deixar de extrair `ID`, `Type` e `Source Text` — que eram 47% + 13% do total
e nenhum deles revisável.

### 4.8 Análise visual no worker (feito, desligada)

Bloco 5d de `processar_scorm_task`, ao lado da paleta (P6.5) e da integridade (P6.2). Três
decisões:

- **Desligada de fábrica** (`IA_VISUAL_ATIVA`). Diferente das outras duas verificações, esta
  **custa dinheiro**: 173 telas valem várias revisões de texto. Ninguém deve descobrir isso
  pela fatura.
- **Teto próprio** (`IA_VISUAL_MAX_TELAS`, 60) e consumo gravado no `finally` — cancelamento
  e falha também contam, porque as chamadas já foram pagas. Mesma regra do P0.12.
- **Sequencial**, diferente dos lotes de texto: cada chamada leva várias imagens em base64, e
  paralelizar multiplicaria o pico de memória sem ganho medido.

O achado vira apontamento de escopo `Visual` e **nunca objetivo** — corrigir layout exige
CSS ou reposicionar elemento no editor, e nenhuma das duas se faz reescrevendo texto.

**Só funciona onde o pacote traz as capturas prontas.** Não há renderização: se o arquivo não
traz print, não há o que analisar — isso é o P3, e continua não existindo.

---

## 6. Pendências de produto

- **Validar o Gemini contra a API real.** O adaptador existe desde o P7.1 e **nunca falou
  com a API de verdade** — só com dublê. Deve ser validado no texto, com uma revisão
  pequena, **antes** de servir de base para análise de imagem.
- **Fase 2 está completa.** O link do Review 360 foi **descartado** em 2026-08-01 (§4.3):
  para Storyline, a entrada é o Word. Links de **outras ferramentas** poderão ser testados
  depois, e o método está registrado em §4.3.
- **A qualidade da análise visual não está provada.** O caminho está testado com dublê;
  se o modelo aponta bem, e com que taxa de falso positivo, só se sabe gastando. O prompt
  pede explicitamente para ser conservador, mas isso é pedido, não garantia.
