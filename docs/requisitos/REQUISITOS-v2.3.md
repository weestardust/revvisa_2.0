# Requisitos — adendo v2.3

> Data: 2026-08-02
> Anterior: [v2.2](REQUISITOS-v2.2.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Registra a rodada da **revisão de tela**: o print no relatório, a análise
visual rodando com IA real e custo medido, o renderizador headless (P3) com o
que ele faz e o que não faz, e a reorganização das pastas.

---

## 1. Uma correção de registro, antes de tudo

Numa resposta anterior desta mesma sessão eu disse que o sistema **não**
renderiza telas e que isso é o P3, que não existe. O responsável entendeu o
contrário — que eu havia dito que dava para renderizar — e pediu a
funcionalidade com base nisso.

**O registro correto:** até 2026-08-02 o sistema nunca renderizou nada. O que
existia era o `gerar-pdf.bat` chamando o Edge headless para gerar **um PDF de
um documento nosso**, desde 2026-07-30. A capacidade de navegador estava na
máquina e no repositório; a de renderizar curso, não.

Fica registrado porque a diferença importa numa apresentação à diretoria:
prometer captura de tela de qualquer curso é diferente de entregar captura de
tela **onde ela é possível** — e a seção 4 diz exatamente onde.

---

## 2. O print da tela no relatório

Pedido: *"quero o print da tela para facilitar a localização do revisor"*.

### 2.1 De onde vem a imagem

Do próprio material enviado. O **export de tradução do Storyline traz um print
de cada tela**, gerado pelo próprio Storyline, em **1920×1080** — medido: 173
prints, 887 KB cada, 150 MB no total. É uma imagem melhor do que qualquer
renderização nossa, porque mostra a tela no estado real em que o autor a
montou.

### 2.2 Decisão: guardar a referência, não a imagem

A coluna `Apontamento.captura_ref` existe desde o esquema base (RF-047,
2026-07-25) e estava **nula em 812 de 812 apontamentos** — ninguém nunca a
escreveu. Ela foi dimensionada como `String(1024)`, ou seja, para um
caminho/chave, não para bytes. Agora recebe o **membro dentro do container**
(`media/image37.bin`).

Copiar as imagens para uma pasta permanente foi considerado e **descartado**:

| Custo de copiar | Medida |
|---|---|
| Espaço por revisão | **+150 MB** — uma terceira cópia dos mesmos bytes (o material enviado e o pacote revisado já são duas) |
| Órfãos | `scripts/limpeza.py` só conhece as pastas `extract_*` e `aplicar_*`; qualquer pasta nova seria invisível para ele **para sempre** |
| Ganho | nenhum: o arquivo enviado já é preservado **exatamente pelo mesmo prazo do relatório** |

Ler um membro isolado de um `.zip` é um *seek*, não uma descompactação. A rota
reabre o container sob demanda.

### 2.3 Como a travessia de caminho é barrada

`ref` vem da URL, então é o candidato clássico a `../../.env`. A defesa **não é
sanitizar a string** — isso erra em `..%2f`, link simbólico e caminho relativo
a unidade no Windows. É exigir que a referência **esteja gravada em
`captura_ref` de um apontamento daquela revisão**. Se ninguém gravou, não
existe; nenhuma string inventada passa. E se o membro não for imagem
(assinatura de bytes), a rota recusa — senão ela viraria um jeito de extrair
qualquer arquivo do pacote.

### 2.4 Detalhes que decidiram o desenho

- **Botão, não `<img>` na tabela.** 800 apontamentos × 887 KB derrubariam o
  navegador antes de a tabela desenhar. A imagem é buscada ao clicar e
  liberada (`revokeObjectURL`) ao fechar.
- **`blob:` na CSP.** `<img src="/api/...">` é navegação do navegador e **não
  envia o cabeçalho `Authorization`** — o mesmo motivo pelo qual o XLSX e o
  pacote são baixados por `fetch`. Sem `blob:` em `img-src`, o navegador
  recusaria a imagem **sem erro visível na tela**, só um aviso no console.
- **Vale para apontamento de texto.** Como o nome da tela passou a acompanhar
  cada fragmento (v2.2 §2.1), os **768 apontamentos de texto** também ganham
  print — e são justamente eles que o revisor precisa localizar.
- **Sem print, nada aparece.** PPTX, SRT e SCORM não trazem captura; um ícone
  quebrado sugeriria que a imagem falhou, em vez de nunca ter existido.

---

## 3. A análise visual rodando de verdade

Ligada com `IA_VISUAL_ATIVA=1` e teto de 200 telas, no curso real de 173.

### 3.1 Custo medido

| Medida | Valor |
|---|---|
| Amostra de calibração | 4 telas, 1 chamada |
| Tokens | 4.852 entrada + 2.597 saída |
| **Custo por tela** | **US$ 0,0077** |
| **Curso de 173 telas** | **US$ 1,33** |

Modelo `gemini-3.5-flash`, 4 telas por chamada, prints de 1920×1080.
Os números da revisão completa estão no
[RELATORIO-EXECUTIVO.md](../produto/RELATORIO-EXECUTIVO.md) §3.

### 3.2 O que ela encontrou que a revisão de texto jamais encontraria

Exemplos reais da primeira chamada:

- um **caractere "ç" solto**, flutuando abaixo da linha do título, em três
  telas diferentes;
- **bordas quadradas verdes** em volta dos ícones da barra superior.

Nenhum dos dois existe no texto: existem no *desenho* da tela. É a
justificativa da funcionalidade em uma linha.

---

## 4. O renderizador (P3, fatia 1) — o que faz e o que não faz

`app/services/renderizador.py`: Edge headless dirigido por Chrome DevTools
Protocol. **Nenhuma dependência nova de código** — `httpx` e `websockets` já
estavam instalados; o Edge já era usado pelo `gerar-pdf.bat`. Não há
`playwright install` baixando navegador.

### 4.1 O que foi provado que funciona

- Detecta o Edge (mesma ordem de caminhos do `gerar-pdf.bat`), sobe headless
  com **perfil descartável** — sem perfil próprio o navegador herdaria sessão,
  cookie e extensão do usuário, e um curso poderia renderizar logado como a
  pessoa que instalou o Edge.
- Captura em **JPEG q80**, não PNG: 1366×768 sai com ~12 KB em JPEG e passa de
  1 MB em PNG, e **não há Pillow no projeto** para reencodar depois. O teto da
  camada de IA é 4 MiB por imagem.
- **Endereço inválido é pulado, com o motivo no log.** Isto foi um defeito
  real encontrado no próprio teste: a primeira versão capturava a **página de
  erro do navegador** e a entregava como se fosse tela do curso — a IA
  analisaria o erro do Edge como conteúdo. Corrigido lendo o `errorText` que o
  CDP devolve.
- **Página que carrega vazia é recusada**, não capturada.

### 4.2 O que NÃO funciona — e não é questão de esforço

**Curso de autoria (Storyline, Rise) não se renderiza tela a tela.** Medido no
curso real da CAIXA (`js/engine.js`): **68 telas dentro de um único HTML**, e a
função `next()` só avança depois que `screenComplete()` aprova — que exige nome
digitado, avatar escolhido, cargo, certificações e autoavaliação completa. Um
robô que só clica em "próximo" **para na 7ª tela**. Chegar às demais é simular
o aluno, ou seja, QA funcional automatizado — outro produto (o P6.4).

**O pacote montado a partir de um endereço web não se renderiza com
qualidade.** O `baixador.py` baixa só `.html`, `.js` e `.json` — **sem CSS e
sem imagem**, por decisão registrada na v2.0. Renderizar aquilo daria texto
preto sobre fundo branco, e a IA apontaria "sem contraste" e "imagem quebrada"
em toda tela.

**O Builder da Revvo renderiza só a casca.** Verificado em 2026-08-02:
`/preview/get_page_content/pt-BR/<id>.html` devolve **fragmento**, sem
`<html>`, `<head>`, `<body>` ou folha de estilo global. E renderizar a página
pública `/preview/project/<id>/public` produz a barra de título correta com a
**área do curso em branco** — o Livewire carrega o conteúdo depois, e esperar o
DOM estabilizar não bastou. Fica registrado com a captura como evidência.

### 4.2b Experimento de navegação (2026-08-02) — mediu o que faltava

Depois de escrever a §4.2, o curso real da CAIXA foi de fato varrido tela a
tela, sem IA, para responder "dá ou não dá". **Dá — e apareceu um problema
maior que o da navegação.**

| Medida | Resultado |
|---|---|
| Telas do curso | **67** (não 68: `end2` é removido em runtime pelo tema) |
| Capturadas com conteúdo real | **67 de 67**, zero falhas |
| Tempo | **122 s** (1,8 s/tela) |
| Telas vazias | nenhuma |

O deep link `index.html#N` **não contorna** o `screenComplete` — entra por
outra porta: `show(startIdx)` é chamado direto e nunca consulta a trava. E o
motor tem até um `?demo=1` de QA que semeia nome, avatar, cargo e as 24
respostas.

**Por que funciona tão bem, e por que isso não se repete:** as 67 telas estão
no DOM desde o boot (20 no HTML, 48 criadas antes do primeiro `show()`);
`show(i)` só alterna classes CSS. Não há carregamento por tela. O deep link são
**três linhas escritas pela própria Revvo** (`engine.js:1627-1629`) — não é
padrão de SCORM nem de coisa nenhuma. A semeadura exige saber a chave
`motor_<projectId>`, o formato do `STATE` e os ids do `config.js`.

#### O achado que ninguém tinha medido: 20,5% do texto não cabe na captura

O curso é um palco 1920×1080 escalado, com containers de **altura fixa e
rolagem interna**. Aumentar a janela não ajuda — o palco escala junto.

| Tela | Texto fora da captura |
|---|---|
| `report` | **83,0%** (`.rp-scroll`: 5.940 px dentro de 521 px) |
| `self` / `selfdone` | **63,7%** |
| `clients` / `ciencia` | 34,8% |
| `ajuda` | 30,2% |

**Confirmado visualmente:** a captura do `report` mostra ~1,5 das 12 linhas da
tabela; o resto está abaixo do corte.

Duas saídas testadas:

- **Descolar genericamente** (`overflow:visible` em tudo): **destrói a tela** —
  a tabela do relatório some. Resultado negativo limpo, registrado.
- **Rolar em tiras**: funciona. Custo: `report` vira **12 tiras**, `self` 7. O
  curso passa de 67 para ~86 imagens, e alguém precisa decidir o que fazer com
  o mesmo achado repetido em 12 tiras da mesma tela — isso é design de produto,
  não captura.

#### A semeadura melhora e piora, dependendo da tela

- `report`: 5.521 → **10.404 caracteres**. Sem estado, as três colunas de
  resultado saem com `—`.
- `panorama`: sem estado, joga as 12 competências em "Desconheço". **Não é tela
  vazia — é tela errada com aparência de certa**, que é o pior caso para a IA
  de visão.
- Nas 24 questões, semear **piora**: mostra a alternativa já marcada e troca o
  botão. Para revisão linguística, o estado limpo é o certo.

Ou seja: o certo não é semear tudo, é **semear por tela** — mais uma decisão
acoplada a este motor.

#### Alerta operacional

`IA_VISUAL_MAX_TELAS` tem **padrão 60 no código**, abaixo das 67 — e as
cortadas seriam justamente `report`, `panorama` e os `end`, as de mais
conteúdo. Quem ligar a análise visual neste tipo de curso precisa subir o teto.

#### Recomendação registrada

**Não construir como funcionalidade de produto.** Vale como script de operação,
e só para cursos deste motor. É o mesmo formato do "reconhecedor TEMPORÁRIO do
Builder" (v2.0 §4.9): contorno isolado, marcado, com destino acordado de o motor
expor endpoint próprio. **O motor é da casa** — pedir `?telas=todas` custa menos
que engenharia reversa e não quebra na próxima versão. Esforço para fazer bem
feito neste motor: ~1 dia. Não existe versão "para qualquer curso".

**Storyline não foi medido**, e não há pacote dele nesta máquina. Para Storyline
a decisão registrada continua valendo: os prints vêm do DOCX de tradução, em
1920×1080 e com o estado real — construir renderizador ali seria refazer pior o
que já está resolvido.

### 4.3 Consequência para a apresentação à diretoria

O `CADERNO-DEFINITIVO.md` e o `BACKLOG.md` afirmam que renderizar destrava
cinco perguntas de negócio: texto×imagem, UX, "o botão funciona", "o vídeo dá
play" e "o modal abre".

**Renderização estática destrava, no máximo, a primeira.** "Botão funciona",
"vídeo dá play" e "modal abre" são *interação*, não captura. Isso precisa ser
corrigido no material antes da apresentação — senão a diretoria ouve uma
promessa que o P3.1 sozinho não cumpre.

### 4.4 Onde o renderizador entra ~~hoje~~

> **Esta seção ficou desatualizada no mesmo dia — ver §4f.** Ela dizia que o
> renderizador não estava ligado ao pipeline, e a justificativa era que "o
> único formato com telas é o export de tradução". Isso estava errado: o
> experimento da §4.2b já havia renderizado 67 telas de um pacote SCORM real.
> O responsável apontou a contradição e ela foi corrigida — o renderizador
> agora atende SCORM, `.zip` de web e link.
>
> Fica registrada em vez de apagada porque o erro é instrutivo: **medi a
> capacidade, documentei o resultado e ainda assim escrevi que ela não
> existia.** Documento e código podem discordar dentro da mesma sessão.

---

## 4b. Quem envia escolhe o que revisar

Pedido: *"podemos colocar opções do que o revisor quer que o sistema revise?
Exemplo: quero que revise só texto, quero que revise texto + imagem do word,
quero que revise só imagem do link..."*.

Três caixas na tela de upload — **Texto**, **Telas**, **Parecer** —, gravadas
em `revisoes_scorm.escopo_json` (migração `b7e4c91d20a5`).

### Decisões

**Uma coluna JSON, não três booleanos.** São aspectos de UMA decisão ("o que
revisar nesta revisão"), sempre lidos juntos e nunca consultados em `WHERE`.
Mesmo critério de `parecer_json` e `resumo_aplicacao`. E o próximo aspecto
(transcrição de vídeo, Fase 4) entra sem migração.

**A escolha vence o ambiente; o ambiente vira o padrão.** `IA_VISUAL_ATIVA` e
`IA_PARECER_ATIVO` continuam existindo, mas agora só valem para quem não
escolheu — revisões anteriores a esta coluna e chamadas de API que não informam
nada.

**`escopo_json` nulo significa "não registrado", não "escolheu o padrão".**
Sem preenchimento retroativo nas 40 revisões existentes: elas rodaram com o que
o ambiente mandava, e inventar um valor faria o histórico afirmar uma escolha
que ninguém fez. É a mesma distinção que a coluna `erro` e o `parecer_json`
protegem.

**Texto vem ligado por omissão.** Uma escolha que não fala de texto mantém o
texto ligado; desligar exige ser explícito. Uma revisão que não revisa texto
nenhum não é uma revisão — é um pedido enganado.

**Pedir nada é recusado com 400**, e o botão nem habilita. Barrar no navegador
evita subir 1 GB para receber a recusa no fim.

**O custo fica ao lado da caixa.** A decisão é tomada ali, e é ali que o número
precisa estar — não numa página de ajuda. Os valores são medidos (§3.1), não
estimados.

**O quadro de cobertura distingue "não pedi" de "está desligado".** Dizer
"desligada por controle de custo" para quem simplesmente desmarcou a caixa
mandaria a pessoa reabrir o `.env` atrás de um problema que não existe.

### Provado de ponta a ponta

Revisão **#41**, com `{"texto": false, "telas": true, "parecer": false}`. O log
do worker registra:

    Revisao 41: escopo pedido — texto=False telas=True parecer=False.
    Revisao 41: revisao de texto NAO pedida; nenhum lote de texto sera enviado a IA.

**Zero tokens de texto gastos.** E a mesma execução provou a correção do §6
abaixo: o lote visual 1 levou um HTTP 503, o worker registrou *"Os 0 achado(s)
dos lotes anteriores sao mantidos e a revisao segue como parcial"* e **seguiu
para o lote 2** — antes, a análise inteira teria sido descartada.

### Lacuna conhecida

A cobertura deduz o subtipo do DOCX (export de tradução × Word comum) a partir
dos apontamentos. Numa revisão que não gerou nenhum — o que acontece de verdade
quando só as telas são pedidas e nada é achado — **não há do que deduzir**, e
ela passou a dizer isso em vez de afirmar "Word comum".

`testar_escopo.py` (18 verificações).

## 4c. Ver os prints sem gastar IA

`scripts/capturar.py` grava capturas em `capturas/` (ignorada pelo Git — é o
curso do cliente em forma de imagem):

    python -m scripts.capturar https://exemplo.com/curso
    python -m scripts.capturar C:\pasta\do\curso --pasta
    python -m scripts.capturar https://exemplo.com/curso --telas 1-20

O modo `--pasta` sobe um HTTP local, porque muitos cursos quebram em `file://`
(o navegador bloqueia `fetch` de arquivo local). O script **avisa quando as
capturas saem idênticas** — que é o sinal de que aquele curso não navega por
`#numero` e a captura pegou a mesma tela N vezes, em vez de entregar 20
arquivos iguais sem comentário.

## 4d. O print abre no sistema, com os comentários

Pedido: *"o revisor precisa poder ver os prints com seus comentários. Ir para
pasta capturas não acho que o revisor conseguirá. Deve abrir no próprio sistema
para o revisor."*

Clicar em **"ver a tela"** passou a abrir a captura **e a lista de apontamentos
daquela tela**, com os mesmos botões de Aceitar/Rejeitar da tabela.

**Por que não bastava mostrar a imagem:** medido na revisão #40, **27 telas têm
mais de um apontamento**, somando **95 dos 105** — e uma delas tem **25**. Com
só a imagem, o revisor abriria o print, fecharia, procuraria a linha na tabela,
decidiria e repetiria 25 vezes para a mesma tela.

**Decisão: decidir dentro do print, sem fechar.** Os botões chamam a mesma
função `triar` da tabela — não há segundo caminho de decisão. Ao fechar, a
tabela e o bloco do pacote são redesenhados, porque as decisões tomadas ali
mudaram o estado por trás.

**Detalhe que evitaria um defeito silencioso:** as classes dos botões são
escritas por extenso, e não montadas com `border-${cor}-300`. O gerador de CSS
varre o HTML procurando nomes literais de classe; uma classe montada em tempo de
execução não seria gerada, e o botão sairia **sem estilo em produção, sem nada
acusar** — a mesma família do defeito que a CI já pega para o CSS.

## 4e. Tela com rolagem interna: não se insiste no visual

Decisão do responsável depois de ver a medição da §4.2b: *"são duas telas que
têm barra de rolagem. Nesse caso não precisa se preocupar com a parte visual, só
veja o texto e traga a informação de qual é a tela para o revisor verificar
manualmente."*

É a decisão certa, e por uma razão que a medição deixou clara: uma captura que
mostra 3% da tela **não é uma captura incompleta, é uma captura enganosa** — a
IA apontaria o que não está lá e deixaria passar o que está, sem ter como saber.

`renderizador.renderizar_detalhado()` mede a fração de texto que ficou fora e
**descarta** a imagem acima de `RENDER_CORTE_MAXIMO` (padrão 25%), registrando o
número no log. O texto dessas telas continua sendo revisado pelo caminho de
texto — que não tem esse limite — e o revisor recebe o nome da tela para
conferir o visual à mão.

### O defeito da primeira medição, e por que ele importa

A primeira versão dividia o texto oculto pelo texto de **toda a página** e
devolvia **8%** onde a verdade era **96%**.

A causa: aquele curso mantém as **67 telas no DOM ao mesmo tempo** (57.161
caracteres), mas só **4.855** são da tela visível. Sem filtrar por
`offsetParent !== null`, o denominador virava o curso inteiro.

O que torna isso grave não é o erro em si — é a **direção** dele: errava para
menos, ou seja, deixaria passar exatamente as telas que a medida existe para
barrar. Uma verificação que falha para o lado seguro é um incômodo; uma que
falha para o lado inseguro é pior que não existir.

Travado em `testar_renderizador.py` (21 verificações).

## 4f. Análise de telas em todos os formatos que têm tela

Pedido: *"eu pedi exatamente para analisar e trazer as telas em todos os
formatos de revisão caso o revisor marque. Você fez isso no teste do link
inclusive."*

**Estava certo, e a §4.4 acima estava errada.** O experimento da §4.2b tinha
renderizado 67 telas de um pacote SCORM real; eu documentei o resultado e não
liguei a capacidade ao sistema. Corrigido.

### Duas origens de tela, nesta ordem

`tasks._montar_telas()`:

| Formato | Origem |
|---|---|
| DOCX de tradução | os prints que o **Storyline já gera** — 1920×1080, no estado real montado pelo autor. Melhor que qualquer render nosso, e por isso preferencial sempre que existir |
| SCORM, `.zip` de web, link | `renderizador.renderizar_pacote()` — serve a pasta extraída por HTTP local e captura cada tela |
| PPTX, DOCX comum, `.srt` | não há tela. A caixa marcada é ignorada **sem custo**, e o quadro de cobertura declara isso |

### Duas estratégias de captura

Escolhidas pelo formato do pacote, não configuradas:

1. **Vários `.html`** → uma tela por página. Caso mais limpo, comum em curso
   publicado para web.
2. **Um `.html` só** → sonda `#1`, `#2`, … e **para depois de duas telas
   repetidas seguidas**. Cobre o curso de página única que navega por índice.

A estratégia 2 **falha de graça**: num curso que ignora o `#`, as capturas saem
iguais, a sondagem para na terceira e sobra uma tela — que é o resultado correto
para um curso com uma tela renderizável sem interação.

**A identidade da tela é o hash do TEXTO, não dos bytes da imagem.** Medido no
experimento: 27 de 67 capturas diferem byte a byte entre duas rodadas na
condição idêntica, por animação e timing de renderização. Comparar bytes
detectaria "novas" telas que são a mesma.

### Link passa a baixar CSS e imagem — só quando as telas são pedidas

`baixador.EXTENSOES_PARA_TELAS`. Sem CSS a página renderiza sem layout e com
fonte serifada de recuo — medido no Builder: o conteúdo aparece, a **aparência
não**, e a IA analisaria uma tela que o aluno nunca verá. Sem imagem, metade dos
defeitos visuais some.

Fica fora do download padrão porque, para revisão de texto, nenhum byte disso
seria lido — a decisão da v2.0 continua certa **para aquele caso**.

### Medições

| | |
|---|---|
| Pacote SCORM real, 20 telas pedidas | **17 telas em 45 s**, todas distintas |
| Descartadas por rolagem interna | 3 (76%, 100%, 100% do texto fora) |
| Conferência visual | layout, imagens e tipografia corretos |

### Um defeito corrigido no caminho

O guarda de "página vazia" recusava captura com **menos de 10 caracteres** de
texto. Isso descartava tela legítima — uma tela de encerramento com só
"Parabéns!" (9 caracteres) sumia sem aviso. Agora *vazia* é **zero texto E zero
imagem**: o guarda existe para pegar a casca que renderizou sem o conteúdo, não
a tela enxuta.

### Limite que fica, e é honesto

**A captura não clica.** Tela que só existe depois de o aluno responder algo não
é capturada, em formato nenhum. Isso é QA funcional automatizado (P6.4), que é
outro produto.

`testar_renderizador.py` (29 verificações).

## 5. Organização das pastas

Pedido: *"tem muito arquivo solto e confuso"*. Eram 10 documentos na raiz,
misturados a `.bat`, banco, backups e material de cliente.

```
docs/produto/     negocio: caderno, backlog, relatorio executivo, resumo e custos
docs/tecnico/     auditoria, plano de evolucao, seguranca e multi-provedor
docs/requisitos/  historico datado (ja existia)
backups/          copias do banco e do .env
dados-cliente/    material real que estava solto na raiz
```

`CLAUDE.md` **fica na raiz** — é onde a ferramenta o procura por convenção.

A mudança quebrou **59 links** de uma vez. Todos consertados e conferidos por
`scripts/verificar_docs.py`, que existe exatamente para isso: link quebrado em
markdown **não falha em lugar nenhum**, o arquivo continua abrindo e só quem
clica descobre. `backups/` e `dados-cliente/` entraram no `.gitignore` como
**pastas**, não só por extensão — basta alguém salvar ali um `.png` de print de
curso para o conteúdo escapar por uma extensão que ninguém listou.

---

## 6. Um defeito grave achado no nosso próprio verificador

O lint de XSS criado ontem (`verificar_html_seguro.py`, SEG-2) **varria só 68%
do JavaScript da tela** e imprimia verde.

**A causa:** o `esc()` da própria tela contém

```js
.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
```

A aspa **dentro da expressão regular** era lida como abertura de string
JavaScript. A varredura saía procurando o fechamento e engolia 1.875
caracteres até achar outra aspa adiante. Dali em diante tudo dessincronizava —
e o trecho não varrido incluía **a tabela de apontamentos**, que é exatamente
onde conteúdo de cliente vira HTML.

**A correção** é a regra da quebra de linha: em JavaScript, string com aspas
simples ou duplas não pode conter quebra de linha crua. Se o suposto fechamento
só aparece na linha seguinte, aquilo não era uma string. Custa três linhas e
evita escrever um lexer de JavaScript inteiro.

**A trava** é uma conferência independente: toda crase-seguida-de-tag tem de
estar dentro de algo que a varredura enxergou (literal de primeiro nível,
literal aninhado ou comentário). Fora disso, a varredura passou por cima e o
resultado dela não vale — e o script falha dizendo isso.

**Efeito da correção:** de 44 para **88 interpolações conferidas**, e **7
achados reais** que estavam invisíveis (ids e contagens interpolados sem
`Number()` na tabela e nas abas).

É a quarta vez que este projeto encontra a mesma família de defeito —
`NameError` sem teste, rota 500 sem chamada, JavaScript sem parser, e agora
**verificador sem verificação de si mesmo**. A regra que fica: *toda
verificação precisa provar que verificou, não só que passou.*
