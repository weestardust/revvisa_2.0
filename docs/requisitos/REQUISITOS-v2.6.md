# Requisitos v2.6 — 2026-08-04 (tarde)

**Adendo datado.** Registra o que foi decidido e medido nesta rodada; não reescreve os
anteriores. Para o estado atual do sistema, ver [CLAUDE.md](../../CLAUDE.md).

Rodada nascida do item 4 do plano da semana: fechar o **P0.8** na parte que dá para
automatizar, e fechar os dois achados que a [auditoria da manhã](../tecnico/AUDITORIA-TECNICA.md)
deixou abertos (**N.3** e **N.4**).

---

## 1. Acessibilidade com navegador (P0.8) — o que era estático passou a ser medido

### 1.1 Por que não dava para deixar como estava

`scripts/verificar_acessibilidade.py` existe desde 2026-07-26 e é bom no que faz: calcula
razão de contraste de 27 pares, exige `<th scope>`, campo com nome acessível, `aria-live`
em região que muda sozinha. Ele achou e fez corrigir 8 defeitos reais.

E o **próprio cabeçalho dele** dizia, desde o primeiro dia, que três coisas ficavam de
fora: teclado ponta a ponta, reflow em 320 px e zoom 200%. A §14.4 da auditoria repetiu a
frase oito dias depois: *"a acessibilidade medida é estática"*.

O motivo de nenhuma das três aparecer no fonte é o mesmo: **elas não são propriedades do
texto do arquivo, são resultado do navegador.**

- Um `<div>` com `onclick` e um `<button>` são indistinguíveis para quem lê por expressão
  regular, e são mundos diferentes para quem navega por Tab. Ordem de tabulação, armadilha
  de foco e anel de foco visível saem do navegador resolvendo cascata, `tabindex` e ordem
  de DOM.
- Reflow depende de layout calculado: uma classe responsiva escrita certo transborda por
  causa de um `min-width` três níveis acima.
- Zoom 200% é fonte, container e quebra de linha juntos.

### 1.2 O que foi construído

`scripts/verificar_acessibilidade_navegador.py`. Sobe a API de verdade numa porta de
teste, abre o **Edge headless por CDP** e mede com tecla de verdade
(`Input.dispatchKeyEvent`), nas **três telas** do sistema:

| Tela | Como se chega |
|---|---|
| Login | primeira carga |
| Upload | **login só por teclado**: Tab, digitar, Tab, digitar, Enter — nenhum clique |
| Resultados | revisão concluída com 12 apontamentos semeados no banco temporário |
| Modal do print | Enter no botão "ver a tela" de um apontamento com `captura_ref` |

E o que é medido em cada uma:

- **2.1.1 Teclado** — todo controle visível e operável é alcançável por Tab.
- **2.1.2 Sem armadilha** — nenhum elemento retém o foco em três Tabs seguidos.
- **2.4.3 Ordem de foco** — a ordem de tabulação é a ordem do DOM (aceitando rotação, ver
  §1.4).
- **2.4.7 Foco visível** — todo controle focado **por teclado** mostra anel, e o anel cai
  em lugar que se vê (um elemento de 1×1 px com `clip` recebe anel que ninguém enxerga).
- **1.4.10 Reflow** — viewport CSS de **320 px**: a página não pode rolar de lado. Tabela
  de dados dentro de container com `overflow-x` é isenta pela própria norma e não entra na
  conta.
- **1.4.4 Zoom 200%** — viewport CSS de **640 px** (metade de 1280, que é exatamente o que
  o zoom de página do navegador faz — não é aproximação): sem rolagem horizontal, e
  **nenhum controle desaparece**, porque perder controle no zoom é perda de
  funcionalidade, não de estética.
- **Modal** — o foco entra, fica preso e volta ao botão que abriu.

**Decisões de ambiente**, todas para não tocar em nada de quem roda: banco SQLite em
arquivo temporário fixado antes de importar `app` (o `scorm_review.db` nunca é aberto),
`SCORM_TEMP_DIR` próprio, `.env` nunca lido, portas **8190-8199**, nenhuma chamada de IA.

**Na CI é PULADO, dizendo que foi** — mesma decisão e mesmo motivo do
`testar_renderizador.py`: o Node é ferramenta de build e existe em qualquer runner; o Edge
é o navegador do usuário final, e exigi-lo a cada push seria instalar navegador para
verificar o que hoje se verifica na mesa de quem programa. O que não se pode é imprimir
verde fingindo que rodou.

### 1.3 Os seis defeitos reais, e por que a análise estática não os via

Todos em WCAG 2.1 AA, que o RNF-014 do caderno classifica como **Must**. A verificação
estática passava verde nos mesmos arquivos, e passava com razão: nenhum deles está no
texto.

**1. A barra de cabeçalho rolava de lado em 320 px, em TODAS as telas pós-login.**
Logo + menu + e-mail + Sair numa única linha que não quebrava: **477 px medidos num
viewport de 320**. Não era um elemento escapando — era a página inteira com rolagem
horizontal, o que a 1.4.10 proíbe justamente porque obriga a rolagem em duas dimensões
para ler uma linha de texto. A altura fixa (`h-16`) era a outra metade: com ela, conteúdo
que quebrasse vazaria para fora da barra.

Corrigido com `flex-wrap` e altura fixa **só de 640 px para cima** (`sm:h-16`), mais
`flex-wrap` no grupo da direita. De 640 px para cima nada muda visualmente.

**2, 3 e 4 — o modal do print, três falhas de foco.** Este é o caminho que o revisor
percorre dezenas de vezes por revisão (medido na revisão #40: 27 telas com mais de um
apontamento, uma delas com 25):

- **o foco não entrava no modal.** Quem abria por teclado continuava tabulando pelas
  linhas da tabela — atrás do fundo escuro;
- **o foco não ficava preso.** Do último controle do modal, o Tab seguia para os botões
  "Aceitar"/"Rejeitar"/"Editar" invisíveis embaixo. A pessoa decidiria um apontamento que
  não está vendo. **`aria-modal="true"` já estava na marcação e não resolve isto** — ele
  fala com o leitor de tela em modo virtual, não com o Tab do navegador; são duas medidas
  diferentes e as duas são necessárias;
- **o foco não voltava ao fechar.** Caía no `<body>`, e a pessoa recomeçava do topo da
  página, tabulando de novo até a linha em que estava.

A volta do foco tem um detalhe que só aparece ao implementar: `fecharTela()` chama
`desenharTabela()`, que **reconstrói as linhas**. Guardar a referência ao nó não serve — o
nó morre. A volta é pelo `data-apontamento`, que sobrevive à repintura.

**5 e 6 — N.3 e N.4**, ver §2.

### 1.4 O tropeço da rodada: três dos nove "defeitos" eram do medidor

A primeira execução acusou **nove** falhas. Seis eram do produto. **Três eram do próprio
script**, e as três são armadilhas de quem mede navegador:

**(a) Marcas de identidade colidindo.** O medidor é reinjetado a cada troca de tela, e o
contador de marcas era local ao closure: recomeçava em `m1` enquanto os elementos da tela
anterior ainda carregavam `m1`. A ordem de tabulação saiu com marcas repetidas e a
verificação acusou defeito inexistente. O contador passou a viver em `window`.

**(b) Ordem de tabulação comparada como lista, não como ciclo.** O Tab depois do último
controle volta ao primeiro. Se a medição começa no meio, a sequência é uma **rotação** da
ordem do DOM, não um erro. Exigir início no primeiro elemento confundia "ordem trocada"
(defeito real) com "medição começou no meio" (irrelevante). A comparação passou a aceitar
rotação — e a medição passou a recomeçar do topo do documento, para não depender disso.
Recomeçar exige `document.body.tabIndex = -1; body.focus()`: um `blur()` limpa o
`activeElement` mas **deixa o ponto de partida sequencial onde estava**.

**(c) A tecla que não chega — e o falso NEGATIVO que ela produz.** Este é o que vale
guardar.

> Quando o caminhamento por Tab passa do último controle, o foco sai da página para a
> interface do navegador. Dali em diante `elemento.focus()` continua mudando
> `document.activeElement` — e o script lê isso e acredita estar medindo —, `Tab`, `Enter`
> e `Escape` continuam chegando, e **as setas não chegam mais**.

O medidor acusou *"as abas de tipo de material não andam com as setas"* sobre um `keydown`
que a tela trata corretamente. Falso negativo é o pior tipo: alarme falso ensina a
desligar a verificação, e o próximo alarme será o verdadeiro.

`Emulation.setFocusEmulationEnabled` **não** resolve — ele faz a página se comportar como
se estivesse em foco para efeito de renderização (`:focus-visible`,
`document.hasFocus()`), e não traz o alvo do teclado de volta. `Page.bringToFront` traz, e
isso está travado por um passo do autoteste.

**A consequência de desenho é a parte reaproveitável:** toda medição de teclado deste
script **afirma primeiro que as teclas chegaram ao documento** (espião de `keydown` em
fase de captura). Zero tecla vista deixou de ser "a tela não reagiu" e passou a ser, com
todas as letras, *"a medição não mediu"*.

É a sexta vez que este projeto encontra a mesma família — `NameError` sem teste, rota 500
sem chamada, JavaScript sem parser, verificador sem autoverificação, coletor de CSP que
descartava as mensagens, agora medidor de teclado sem teclado. **E é a segunda seguida em
que o tropeço é de quem está medindo, não do produto.** A regra não mudou: *toda
verificação precisa provar que verificou, não só que passou.*

### 1.5 O autoteste, e a mutação que passou verde

A seção 2 do script monta uma **página de controle** com os defeitos plantados de
propósito e exige que cada detector os acuse, **antes** de medir a tela real:

| Detector | Defeito plantado no controle |
|---|---|
| reflow | `div` de 2000 px de largura |
| foco visível | botão com `outline:none !important` — e um botão com anel ao lado, porque detector que reprova tudo não mede nada |
| armadilha de teclado | `keydown` que dá `preventDefault` no Tab |
| controle inalcançável | botão visível com `tabindex="-1"`, e o mesmo botão sem o atributo |
| entrega de tecla | volta completa de Tab, e a exigência de que `Page.bringToFront` devolva o teclado |

Depois de corrigir tudo, as correções foram **validadas por mutação**. Três das quatro
mutações deixam o script vermelho na verificação certa. **A quarta passou verde**, e é o
mesmo padrão do fixture de DOCX do ROB-1:

> Reverter só o `flex-wrap` **externo** do cabeçalho não deixava nada vermelho.

O que isso revelou: das três mudanças do cabeçalho, quem sustenta o critério 1.4.10 é o
`flex-wrap` do **grupo da direita** (revertê-lo deixa 4 verificações vermelhas). O
`truncate` do e-mail é **cosmético** — sem ele o reflow continua correto, porque o
navegador quebra o e-mail nos hífens e ele ocupa duas linhas. As duas justificativas que
eu havia escrito antes de mutar estavam erradas e foram corrigidas no código, no
`index.html` e no cabeçalho do script.

**Reverter o markup original inteiro deixa as 4 verificações de reflow vermelhas** — ou
seja, o medidor pega o defeito que existia.

---

## 2. N.3 e N.4 — os dois achados da auditoria da manhã

### 2.1 N.3 — `/status` afirmando duas coisas incompatíveis

`etapa`, `rotulo` e `terminal` eram derivados do status **antes** de
`_encerrar_se_abandonada`, e `status` era relido do objeto **depois**. No único ciclo em
que o watchdog encerra a revisão, a resposta saía com `status: "Falha"`,
`terminal: false` e a etapa de um passo em andamento.

O efeito medido era pequeno — a tela lê `if (!s.terminal) return` e demorava um ciclo de
3 s a mais para mostrar o erro. **A forma da falha é que importa:** a API afirmando o
contrário de si mesma na mesma resposta, e quem consome não tem como escolher em qual das
duas acreditar. A próxima pessoa a usar `terminal` para outra decisão (esconder o botão de
cancelar, mostrar a cobertura) herdaria o erro sem saber. E de fato dois campos já
dependiam dele: `etapa_detalhe` (mostrava "Analisando lote 3 de 12" embaixo de uma falha)
e `cobertura` (não aparecia no ciclo em que a revisão foi encerrada).

**A correção é de ordem, não de lógica:** encerrar primeiro, derivar depois. Não sobrou
nada a recalcular abaixo, e é isso que impede a próxima derivação de nascer
dessincronizada.

Travado na **§8 do `testar_falhas`**, com a rota chamada de verdade e o watchdog
disparando — o defeito vivia na ordem de duas chamadas dentro do endpoint, e nenhuma
verificação de peça isolada podia enxergá-lo. A invariante entrou como invariante: para
**cada** valor de `StatusRevisao`, `terminal` e `status` têm de concordar na mesma
resposta. **Validado por mutação:** devolver a derivação para cima deixa 5 verificações
vermelhas.

Detalhe de teste que evitou um falso verde: `obter_detalhe` é dublada devolvendo texto
**fixo**, não `None`. Com `None` a asserção de `etapa_detalhe` passaria mesmo com o defeito
presente, porque não havia detalhe nenhum para vazar.

### 2.2 N.4 — "exigiria Redis na CI" não se sustentou

A situação registrada era *"⬜ Aberto (aceito: exigiria Redis na CI)"*. Estava errado:
`app/core/progresso.py` conversa com **quatro** métodos (`set`, `get`, `delete`,
`exists`), e um dicionário os implementa. O que faltava era escrever o dublê.

**52,1% → 97,9%.** A §9 do `testar_falhas` exercita:

- o caminho normal (publicar detalhe, ler, limpar, pedir e limpar cancelamento);
- **o Redis fora do ar**: as sete funções, e nenhuma pode levantar — essa é a regra de
  ouro do módulo, e ela é feita de `except`, que só se verifica quando algo levanta de
  verdade;
- o cliente inexistente (`URL` inválida no `.env`), que não pode explodir no import de
  `revisoes.py` e derrubar a API por causa da barra de progresso;
- a batida ilegível e a batida **no futuro** (relógio do worker adiantado), que daria
  silêncio negativo;
- o TTL em toda chave gravada, e chaves distintas por revisão.

**Por que isso importava mais que o número:** este é o módulo do watchdog do ROB-4, e o
teste do watchdog roda com `segundos_de_silencio` **substituída**. A única peça que
ninguém exercitava era exatamente a fonte do número que decide se a tela avisa quem está
esperando.

Entrou **piso de módulo em 85%** no `medir_cobertura`, ao lado de `ancoragem.py` (90%) e
`pacote.py` (75%). É o primeiro piso que não é sobre escrever no arquivo do cliente, e o
critério ficou escrito ao lado: entra aqui o módulo em que uma linha não exercitada custa
algo a alguém — o material, ou a informação de que algo deu errado.

---

## 3. Efeitos colaterais desta rodada

- **`gerar_css.py` aprendeu `gap-x` / `gap-y`.** O gerador partia a classe pelo primeiro
  hífen, então `gap-x-4` dava eixo `gap` e valor `x-4`, que não está na escala — e ele
  acusava classe desconhecida, como foi desenhado para fazer. Agora tenta os dois cortes.
  O `gap` separado por eixo é o que permite a barra quebrar em duas linhas sem ficar alta:
  com `gap` único, afastar os itens afasta as linhas na mesma medida.
- **`verificar_acessibilidade.py` parou de afirmar o que deixou de ser verdade.** O
  cabeçalho e a mensagem final diziam que teclado, reflow e zoom ficavam de fora; agora
  apontam para o script novo e declaram **só o NVDA** como pendente. Mesma família do
  DOC-4: documento que afirma estado sem consultá-lo apodrece — aqui em menos de um dia.
- **`app.js` ganhou `focaveisDoModal()`** e a lista é lida do DOM **a cada Tab**, não
  guardada: os botões de decisão de cada apontamento são recriados quando o revisor decide
  dentro do print, e uma lista guardada apontaria para nós mortos.

## 4. O que continua pendente, e é de humano

- **Leitor de tela real (NVDA no Windows, VoiceOver no macOS).** O que um leitor
  **anuncia**, e em que ordem, não se deduz do DOM: depende do mapeamento da árvore de
  acessibilidade para a API da plataforma, do modo de navegação (foco × virtual) e do
  próprio leitor. Nada neste script substitui isso, e o script diz isso na saída.
- **Julgamento de conteúdo.** Se o rótulo diz o que o controle faz, se a mensagem de erro
  orienta, se a ordem de leitura faz sentido para quem não vê a tela.
- **A nota da auditoria não foi recalculada.** Testes e Robustez subiriam; mexer na nota
  na mesma sessão que escreveu o código seria a pior forma do conflito de interesse que a
  §14.0 já declara. Fica para a confirmação externa, que continua pendente.
