# Requisitos — adendo v2.8

> Data: 2026-08-05
> Anterior: [v2.7](REQUISITOS-v2.7.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

A rodada mais longa da série. Nasceu de uma pergunta simples do responsável —
*"qual sua base para revisão ortográfica? De onde vem essa revisão?"* — e a
resposta medida no código foi desconfortável o suficiente para virar duas camadas
novas, três defeitos consertados no pipeline e um conserto de CI que estava
escondendo a suíte inteira.

---

## 1. A pergunta, e a resposta que o código deu

**Antes desta rodada, a base da revisão ortográfica era uma frase.**

`tasks.py:1941`, dentro do system prompt:

```
- Ortografia: grafia conforme o acordo ortografico vigente;
```

Isso e o conhecimento do modelo configurado. Zero dependência lexical no
`requirements.txt`, zero ocorrência de "VOLP" na árvore, nenhuma verificação
determinística de grafia. As duas verificações estáticas que existiam
(`integridade.py`, `marca.py`) olham link quebrado e cor de marca — **nenhuma
olha texto**.

O que torna isso caro não é a lacuna de qualidade, é o que ela alimenta:
`ORTOGRAFIA` está em `CATEGORIAS_OBJETIVAS` ([models.py:234](../../app/db/models.py#L234)),
logo é **auto-aplicável** — escreve direto no pacote do cliente. São 131
apontamentos de Ortografia no histórico, nenhum com precisão medida, todos
escritos sem segunda fonte.

E como o `.env` aponta para `gemini-3.5-flash`, a autoridade ortográfica do
sistema era, na prática, a do Gemini — e trocar de provedor trocaria essa base
sem que nada medisse a diferença.

### 1.1 O VOLP não tem caminho legítimo de consulta

O responsável definiu o VOLP como requisito crítico e enviou dois links.
Apurado em 2026-08-05:

| Fonte | Resultado |
|---|---|
| `academia.org.br/nossa-lingua/lingua-portuguesa` | **HTTP 403** a acesso automatizado |
| `servbib.academia.org.br/dlp/` | é o **DLP** (Dicionário da Língua Portuguesa) e a própria página diz que **não é o VOLP**. Meta de ~200 mil verbetes com só os iniciais publicados |
| VOLP oficial (`busca-no-vocabulario`) | edição digital 2025-2026, +380 mil entradas. **Sem API pública, sem base distribuível** |

**Consequência registrada:** não há como consultar o VOLP em runtime. O
substituto é o **VERO / hunspell pt_BR** (LibreOffice, LGPLv3 + MPL, 3.2.15,
312.368 palavras), **derivado do VOLP e não o VOLP**.

A frase honesta para o cliente é *"usamos o dicionário oficial do LibreOffice
para português do Brasil, construído a partir do VOLP"* — nunca *"usamos o
VOLP"*. Está escrita no módulo, na justificativa de cada apontamento e na saída
do teste, em três lugares de propósito: é o tipo de precisão que se perde ao ser
repetida.

O DLP incompleto merece nota própria: usá-lo como autoridade acusaria **palavra
correta como erro** — em massa, e justamente nos termos menos comuns. Ferramenta
que grita demais é ferramenta desligada.

---

## 2. ORT-1 — a ortografia que não precisa de palpite

`app/services/ortografia.py`, custo zero, 88 verificações na CI.

Cobre as grafias que o Acordo Ortográfico de 1990 (vigente no Brasil desde 2009)
aboliu: trema (`freqüência`), hiatos (`crêem`, `vôo`), ditongos abertos em
paroxítona (`idéia`, `jóia`), acento diferencial (`pára`, `pêlo`, `pólo`), hífens
que caíram (`anti-social`, `co-autor`) e compostos (`mal estar`, `tal vez`).

### 2.1 Duas famílias, e a distinção é o coração da correção

**PADRÃO** para sequências que **não existem mais** no português — `qü`/`gü`,
`êem`, `ôo`, ditongo aberto seguido de vogal. Aqui o padrão é seguro *porque* o
alvo foi abolido: não há forma correta que o contenha.

**LISTA FECHADA** para todo o resto.

A proposta original do responsável incluía *"abolir o acento diferencial"* como
regra geral. **O acento diferencial tem exceções que ficaram:** `pôde` (≠ pode),
`pôr` (≠ por), `fôrma` (facultativo). Aplicada como padrão, a regra escreveria
`pôr` → `por` e **introduziria erro em texto correto** — que é pior que não achar
o erro, porque o resultado é escrito no arquivo entregue.

### 2.2 Três armadilhas recusadas, cada uma com o motivo no módulo

- **`por tanto` → `portanto`**: *"trabalhou por tanto tempo"* é legítimo, e a
  troca cega produz *"portanto tempo"*.
- **`mal` + palavra por padrão**: `mal-entendido` (substantivo) e *"foi mal
  entendido"* (particípio) coexistem com sentidos diferentes; só a análise
  sintática distingue.
- **`pra`/`né`/`tá`**: não são ortografia, são **registro**. Ficam para o ORT-3,
  com `objetivo=False` e ligados por origem — curso com tom informal deliberado
  não pode ter a voz reescrita, e depoimento de personagem menos ainda.

E a distinção oxítona × paroxítona: `ideia` perdeu o acento, `herói`/`papéis`/
`dói`/`lençóis` **não**. O lookahead exige vogal depois do ditongo; sem ele,
toda oxítona seria quebrada.

### 2.3 Dois defeitos meus, achados pelo próprio teste

1. O padrão de trema usava `[ei]` e **não reconhecia nenhuma** das duas palavras
   com trema mais comuns em curso — `freqüência` e `conseqüência` —, porque nas
   duas o que vem depois do trema é `ê`, não `e`.
2. A troca dos padrões escrevia a letra de reposição em minúscula, e `IDÉIA`
   virava `IDeIA`: o apontamento **auto-aplicável** trocaria um erro de acento
   por um de caixa. O molde da capitalização tem de ser a palavra **original** —
   `"IDeIA".isupper()` é `False`, e a decisão erraria justamente no caso que a
   exige.

### 2.4 O desenho: sobre fragmentos, não sobre arquivos

Diferente de `marca.py` e `integridade.py`, o ORT-1 roda sobre os **fragmentos
extraídos**. Assim herda a ancoragem e a reexpansão de ocorrências do caminho da
IA. Sobre arquivos o apontamento sairia sem âncora — e sem âncora ele não é
aplicável, o que anularia a razão de existir do módulo.

Segue a caixa "Texto" mesmo sendo grátis: quem desmarcou texto pediu para não
revisar texto, e "não pedi" não é "está desligado".

---

## 3. ORT-2 — o dicionário entra, e a primeira coisa que faz é conferir a IA

`app/services/dicionario.py` sobre o VERO versionado em `app/data/hunspell/`
(1,31 MB comprimidos no repositório — decisão do responsável). 63 verificações.

### 3.1 Duas medições mataram a ideia de aplicar sugestão automática

A proposta era *"aplicar a melhor sugestão, com filtro de distância ≤ 3"*.

```
suggest('Revvo')      -> ['Revivo', 'Revoo', 'Relvo']
suggest('SCORM')      -> ['SCORE', 'CORMOSO', 'COSCORAM']
suggest('Storyline')  -> ['Tolineiro', 'Nestoriano', 'Estenocline']
suggest('e-learning') -> ['pinguelear', 'engalear', 'Leningrado']
suggest('onboarding') -> ['gardingo', 'gardingato', 'bombardino']
```

O dicionário não conhece o nome da própria empresa. Aplicar a "melhor sugestão"
trocaria o nome do cliente dentro do curso entregue.

**E o custo é proibitivo:** 0,4 s para "Revvo", e **1.948 s — 32 minutos — para
20 palavras** (~139 s por palavra desconhecida), porque a busca por edição
explode em Python puro. Num curso com centenas de nomes próprios isso não
ficaria lento: **não terminaria**. E revisão travada foi o defeito do dia
anterior (ROB-4).

Então o módulo **nunca chama `suggest()`**, e há verificação no fonte exigindo
isso. O que ele produz por conta própria é **suspeita** (`objetivo=False`,
severidade Baixa), nunca correção.

### 3.2 O que ele faz de mais valioso

`revisar_apontamentos_da_ia()`: quando a IA quer trocar uma palavra que o VERO
**aceita**, a correção **perde o direito de ser auto-aplicável** e passa a
esperar decisão humana. O apontamento continua no relatório, com a explicação da
IA preservada e o motivo da segunda opinião acrescentado.

É o que ataca o problema de origem — as 131 correções ortográficas do histórico
foram escritas no pacote do cliente sem nenhuma segunda fonte.

### 3.3 Calibrado no material real: 9 suspeitas viraram 2

Rodado contra os 778 fragmentos da revisão #43 (material real de cliente):

| Acusada | Contexto | Veredito |
|---|---|---|
| `ScenesViewed` | `%Project.ScenesViewed%/14` | variável do Storyline |
| `financas`, `compact` | `3780_financas_video02_v2_compact.mp4` | nome de arquivo |
| `html` | "Academia de Finanças_v02 - teste html" | ruído |
| `useful`, `documents` | "Here are some useful links and documents:" | frase em inglês |
| `call` | "advogados e call center" | estrangeirismo |
| **`MIÇÃO`** | `MIÇÃO EXPLORER` (título de tela) | **erro real** |
| **`recomendacao`** | "apresentar a recomendacao final" | **erro real** |

Precisão de 22%. Três filtros novos (CamelCase = identificador técnico;
fragmento que é nome de arquivo descartado inteiro; fragmento que não está em
português não é revisado como português) levaram a **2 suspeitas, ambas erro
real, zero falso positivo**.

**Leitura honesta:** os 2 erros reais **a IA já havia achado** — `MIÇÃO →
MISSÃO` está entre os 5 apontamentos de Ortografia da #43. Com o filtro de
já-apontadas, no pipeline real o ORT-2 teria produzido **zero linha** nessa
revisão. Nesta amostra ele não encontrou nada que a IA tenha perdido. O valor
dele está na conferência (§3.2) e em não depender de a IA estar num dia bom. Uma
amostra de uma revisão **não mede recall** — isso é o gabarito (P2.7).

### 3.4 Um defeito que só apareceu ao corrigir o outro

A primeira versão do filtro de idioma usava a **fração** de palavras
desconhecidas (acima de 40% = não é português). A frase *"O corrrentista deve
apresentar a documentacao."* tem **dois erros em quatro palavras longas**, bateu
50% e foi descartada inteira.

Ou seja: **quanto mais erros o material tivesse, menos ele seria verificado** —
o inverso exato do que a verificação existe para fazer, e um defeito que só
apareceria em material ruim, que é justamente o que precisa de revisão.

Trocado por **palavra funcional**: frase em português quase sempre traz artigo,
preposição ou conjunção; frase em inglês não traz nenhuma.

### 3.5 As duas camadas se contradiziam sobre `fôrma`

Achado por uma medição que terminou em segundo plano, depois do commit: **o VERO
não conhece `fôrma`** (sugere "forma", "formá", "firma").

Efeito: o ORT-2 acusaria como "palavra desconhecida" exatamente a palavra que o
ORT-1 se esforça para **não** corrigir. O revisor veria duas linhas sobre
`fôrma`, cada uma com metade da razão.

Corrigido estruturalmente: `ortografia.py` expõe `EXCECOES_PROTEGIDAS` (22
formas) e `dicionario.py` a importa. Uma lista, dois leitores.

Das 39 formas conferidas, `fôrma` era a **única** com esse problema — e isso
rendeu a verificação cruzada: **toda palavra que o ORT-1 produz como correção
tem de existir no dicionário**. Se o ORT-1 "corrigir" para algo que o VERO não
conhece, uma das duas camadas está errada — e o ORT-1 é a que escreve no arquivo
do cliente. Conferido sobre 31 correções: todas existem.

**Cada camada estava verde (88 e 63 verificações) com a contradição presente.**
Nenhum teste de camada isolada podia vê-la.

---

## 4. VIS-1 — o print do SCORM passa a existir, e a análise visual custa 1/3

### 4.1 A imagem era descartada

Até esta data o renderizador capturava a tela do SCORM, mandava para a IA e
**jogava a imagem fora**. Medido na revisão #42 (SCORM real): **7 achados
visuais legítimos** — *"contraste extremamente baixo entre o texto do botão e o
fundo"*, *"botão sobreposto ao vértice do losango azul"*, *"recorte diagonal
preto no canto da imagem"* — e **zero print**, nem na tela nem no relatório
baixado.

Achado sobre a imagem, sem a imagem, é inacionável. E o revisor não tem como
distinguir isso de "não foi analisado".

Agora as capturas vão para `<SCORM_TEMP_DIR>/capturas_<id>/tela-NNN.jpg`, e
`captura_ref` ganha o prefixo `render:` para distinguir das refs que apontam
para membro do container do cliente. **Nada mudou na persistência**: as telas
renderizadas entram no mesmo mapa `{nome da tela: ref}` que o DOCX já preenchia
desde 2026-08-02 — só o DOCX o preenchia, e esse era o buraco.

Por que aqui pode copiar e no DOCX não: ~150 KB por tela em JPEG reduzido (2,5 a
10 MB por revisão), contra os 150 MB dos 173 prints PNG do Storyline. E aqui não
há alternativa: a imagem renderizada não existe em lugar nenhum senão na memória
do worker.

### 4.2 A conta que desfez o pedido de "compressão"

O pedido era comprimir. Medindo, **comprimir sozinho não economiza nada**:

> o custo de token de imagem é por **RESOLUÇÃO**, não por tamanho de arquivo.

O Gemini divide a imagem em blocos de 768×768 e cobra 258 tokens por bloco.
Medido nos prints reais (173 telas, **todas** 1920×1080):

| Resolução | Blocos | Tokens/imagem | No curso inteiro |
|---|---|---|---|
| 1920×1080 | 6 | 1.548 | 267.804 |
| **1280×720** | **2** | **516** | **89.268** |
| 768×432 | 1 | 258 | 44.634 |

Converter PNG de 887 KB para JPEG de 150 KB **na mesma resolução** mantém os
1.548 tokens: economiza rede, não dinheiro.

`app/services/imagem.py` reduz para 1280×720 e converte para JPEG. **Medido no
material real** (amostra de 40 das 173 telas):

```
bytes  : 29,0 MB -> 2,4 MB   (92% menos)
tokens : 61.920  -> 20.640   (67% menos)
```

Extrapolado: US$ 0,40 → US$ 0,13 só de entrada.

**A imagem que a IA analisa é a mesma que o revisor vê.** Guardar a grande e
mandar a pequena faria o revisor conferir um achado sobre uma imagem que o
modelo não olhou.

**Limite declarado:** 1280×720 tem 44% dos pixels de 1920×1080, e texto muito
pequeno pode ficar ilegível para o modelo. `IA_VISUAL_LARGURA_MAX` volta a 1920
sem tocar código — e quem voltar deve saber que **triplica** o custo.

### 4.3 O `Cache-Control` que a rota declarava e nunca chegava ao navegador

O middleware de cabeçalhos **sobrescreve** (`cabecalhos[nome] = valor`, não
`setdefault`). A rota que serve o print declarava `private, max-age=3600`, com
comentário explicando que é a tela do curso do cliente e que sem `private` um
proxy corporativo pode guardá-la e servi-la para outra pessoa.

Desde a entrada do `no-cache` (2026-08-04, na auditoria) esse `private` estava
sendo **apagado em silêncio**: a rota declarava uma política que nunca chegava
ao navegador.

Corrigido no valor **global**, e não deixando a rota vencer: **toda** resposta
deste sistema é conteúdo de cliente — o XLSX, o pacote ZIP, os apontamentos em
JSON, os prints. Não havia uma rota a excetuar, havia um padrão errado. Agora
`no-cache, private`.

E a rota deixou de declarar o que não controla: política declarada e
sobrescrita **mente para quem lê o código**.

---

## 5. Três defeitos do pipeline, encontrados em uso real

### 5.1 ROB-6 — o watchdog matava a revisão mais ocupada do sistema

O responsável rodou uma revisão, recebeu erro e reclamou da demora. As duas
coisas tinham a mesma causa.

```
14:24:50  criada
15:09:50  45 min -> o watchdog a declarou ABANDONADA e gravou
          "o worker nao esta em execucao, envie o arquivo de novo"
15:20:33  o worker TERMINOU, gravou Concluido Parcial e 111 apontamentos
--------------------------------------------------------------
duracao real: 55 min 43 s | US$ 1,02 | 182.715 tok entrada
```

O que chegou à tela: status "Concluído Parcial" **com uma mensagem de erro
mandando enviar o arquivo de novo**. Seguir aquela instrução gastaria outro
US$ 1,02 — e a revisão estava pronta.

`_encerrar_se_abandonada` calculava `agora - data_criacao`, o que confunde duas
coisas opostas: *"ninguém está trabalhando nisto"* e *"isto dá trabalho"*.

**O irônico:** a medida certa já existia. O ROB-4, do dia anterior, construiu
`progresso.segundos_de_silencio()` exatamente para isso — e a ligou só no
**aviso** dos 5 minutos. O encerramento dos 45 continuou olhando o relógio de
parede. Meia-correção que ficou de pé um dia.

Agora as duas decisões leem o mesmo número, e a mensagem depende da fonte: com
batida, *"o processamento começou e parou no meio"*; sem batida nenhuma, *"rode
o iniciar-worker.bat"*.

**Validado por mutação:** revertendo para medir idade, 3 verificações ficam
vermelhas — e as que já existiam continuavam **verdes** com o defeito presente.
"Sem batida → encerra" passa nos dois desenhos. O que pega o defeito é o par
oposto: revisão de 90 min **com batida de 12 s** não pode ser encerrada.

### 5.2 A análise visual era uma fila de um

O texto já usava `ThreadPoolExecutor` com `IA_PARALELISMO=6`; a análise visual
rodava ~44 chamadas em fila indiana ao lado. O comentário do bloco dizia
*"sequencial de propósito (...) se virar gargalo, medir antes de paralelizar"* —
a medição chegou pelo pior caminho.

`IA_VISUAL_PARALELISMO`, padrão 6 (a pedido do responsável: *"a análise visual
será rotina"*). Os achados são remontados na **ordem dos lotes**, não na de
chegada: relatório que muda de ordem entre duas execuções iguais impede comparar
duas revisões do mesmo material.

### 5.3 ROB-7 — o achado visual era o único sem print

```
escopo Visual : 49 apontamentos | com print:  0 | tela:  0
escopo Texto  : 61 apontamentos | com print: 59 | tela: 31
```

Os únicos apontamentos que **falam da imagem** eram os únicos sem coluna "Tela"
e sem botão de print. Causa: achado visual não tem trecho para ancorar, então
caía no ramo "sem ancoragem" da persistência, que gravava `tela=None` fixo — e o
`captura_ref` é resolvido a partir desse nome.

Correção de duas linhas. O teste confere **os dois lados**: verificar só o
dicionário ficaria verde com a persistência ignorando o campo, que era
exatamente o estado anterior.

---

## 6. A CI estava verificando 11 de 39 passos e desistindo

Diagnóstico trazido pelo responsável de outra sessão, confirmado no código.

**A causa: uma premissa sobre a máquina de outra pessoa ficou falsa.**

`verificar_acessibilidade_navegador` pulava quando não achava o Edge, com o
motivo escrito em três lugares: *"na CI não há Edge"*. O runner `ubuntu-latest`
**passou a ter Edge**. Dali em diante o script achava
`/usr/bin/microsoft-edge`, decidia medir, e o Chromium não iniciava naquele
ambiente (sem `--no-sandbox`) — morrendo em silêncio, porque o stderr vai para
`DEVNULL`. O sintoma que chegava era "Connection refused" no CDP.

É a **sétima** repetição da família que este projeto persegue, com uma volta
nova: aqui o pulo não parou de provar que pulou — **o motivo dele caducou**.

> **A lição, e ela é generalizável:** premissa sobre ambiente de terceiros não
> serve de condição de pulo. *"Não há a ferramenta"* é uma afirmação sobre a
> máquina de outra pessoa, e ela muda sem avisar ninguém.

### 6.1 O que custou, e é pior que a causa

Passo que falha **aborta o job**. O de acessibilidade era o **12º de 39**, então
os 26 seguintes não rodaram — e passo que não roda aparece **cinza, não
vermelho**. Ninguém olha o cinza.

Por cinco execuções, os commits **ROB-6, ROB-7 e ORT-1** foram para o master com
~1.300 verificações sem rodar no remoto, inclusive o `testar_ortografia`, que
era o teste do próprio commit sendo empurrado.

A CI dizia "vermelho no item 12". O que ela não dizia era **"não verifiquei mais
nada"**.

### 6.2 Quatro consertos, e o quarto é a trava do dano

1. **`--no-sandbox --disable-dev-shm-usage`** nos dois lugares, condicionados a
   root **ou** `GITHUB_ACTIONS` — nunca sempre: o flag remove isolamento real, e
   este navegador abre conteúdo de cliente, inclusive material baixado da
   internet. No Windows o sandbox funciona e fica ligado. **Não é só sobre CI:**
   é o defeito que derrubaria o renderizador no primeiro deploy em container
   Linux, que é o plano da §6c.

   A primeira versão condicionava só a `geteuid() == 0` e **estava errada** — no
   `ubuntu-latest` os passos rodam como `runner`, não root. O conserto pareceria
   feito com a CI continuando quebrada pelo mesmo motivo.

2. **O verificador de acessibilidade é pulado na CI por decisão**, com motivo
   que não caduca: reflow em 320 px e zoom 200% são medidos em **pixel**, e
   pixel depende da fonte. As do runner Linux não são as do usuário final, então
   o número medido lá descreveria uma tela que ninguém vê.

3. **`testar_renderizador` passa a rodar na CI.** O que ele mede não depende de
   fonte, e o sandbox era a única barreira.

4. **Os passos de navegador foram para o fim, e a ordem passou a ser
   VERIFICADA** (seção 0 do `testar_renderizador`, validada por mutação). Esta é
   a trava do **dano**, não da causa: falha de ambiente de navegador deixa de
   esconder a suíte, porque tudo que dá para verificar de graça já rodou quando o
   vermelho chega.

A afirmação falsa foi corrigida nos quatro lugares onde vivia: cabeçalho dos
dois scripts, dois comentários do workflow e as duas linhas da tabela do
`CLAUDE.md`.

**Confirmado depois:** o run seguinte fechou com **43 passos, todos `success`,
nenhum pulado ou falho** — inclusive o renderizador, que passou a medir de
verdade na CI.

---

## 7. Duas dependências novas, e por que cada uma

| Dependência | Por que, e por que não havia alternativa |
|---|---|
| `spylls` | Hunspell reimplementado em **Python puro**: lê `.aff`/`.dic` sem compilar nada, o que importa no Windows (o binding C exige toolchain de C++). Carga: 2,9 s uma vez por processo, sob trava porque o worker chama de dentro do pool de threads. Lookup: 0,5 ms |
| `Pillow` | Sem ela não há como **redimensionar** imagem, e reduzir resolução é a única forma de economizar de verdade na análise visual (§4.2). Também é o que permite guardar as capturas em disco sem desperdício |

Aprovadas pelo responsável. São as duas primeiras dependências novas em muitas
rodadas — o projeto tem histórico de evitá-las, e cada uma tem o motivo escrito
no `requirements.txt`.

---

## 8. O que fica aberto desta rodada

| ID | Item | Situação |
|---|---|---|
| **ORT-3** | `pra`/`né`/`tá` saem de Ortografia para tom/padrão de escrita, com `objetivo=False` e ligados por origem (`.srt`, transcrição da Fase 4) | ⬜ |
| **ORT-4** | A frase *"É um revisor ortográfico e gramatical, sim"* do `RESUMO-E-CUSTOS.md` evoca corretor de Word — base fechada e determinística. Não é mentira, mas sustentaria mal a pergunta de um cliente | ⬜ |
| **IA-2** | Anthropic × Gemini **medido**, não escolhido por intuição (~US$ 0,30) | ⬜ **bloqueado pelo P2.7** |
| **A11Y-CI** | Ligar a acessibilidade de verdade na CI: possível agora (o `--no-sandbox` era o que faltava), exige recalibrar limiares para as fontes do runner | ⬜ decisão aberta |

### 8.1 O que foi construído e **não** exercitado com IA real

Declarado porque é a diferença entre "testado" e "funciona":

- **ORT-1** nunca rodou numa revisão real. A primeira vai **escrever no pacote
  do cliente** — vale conferir uma amostra antes de aceitar em massa.
- **A redução a 1280×720** nunca foi julgada contra achado real: não sabemos se
  perde defeito visual fino.
- **O print salvo do SCORM** nunca foi aberto numa revisão real.

Os três estão provados por teste de custo zero, inclusive ponta a ponta com
dublê de IA. Nenhum está provado com o fornecedor.

---

## 9. O padrão desta rodada, em uma frase

Sete dos defeitos consertados hoje têm a mesma forma: **algo que afirmava mais
do que sabia**.

O prompt afirmando conformidade ortográfica que não consultava nada. O watchdog
afirmando "ninguém está trabalhando" quando media duração. O achado visual
afirmando um problema sem mostrar onde. A rota afirmando `private` que era
apagado. O script afirmando "não há Edge" na máquina de outro. O resumo afirmando
"por falta de navegador" onde havia navegador. E o filtro de idioma afirmando
"não é português" sobre uma frase portuguesa cheia de erros.

Em todos, o custo não foi o erro — foi a **aparência de certeza**.
