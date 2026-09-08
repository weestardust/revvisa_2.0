# Prompt para rediagramar as telas do sistema

Escrito em 2026-09-08, a pedido do responsável depois do primeiro uso real:
*"telas muito confusas e sem hierarquia; preciso de uma melhora grande na
visualização como um todo"*. É um prompt para ser dado a quem vai desenhar —
uma pessoa, o Claude Design, ou uma sessão deste mesmo assistente — **depois do
lançamento de 09/09**. Não é para executar na semana da estreia.

**Revisado em 2026-09-08 (mesma data), depois de conferir cada afirmação contra
o código.** A revisão tirou um problema que já estava resolvido, acrescentou um
sétimo que o primeiro uso real produziu, e — o que mais muda o resultado —
declarou que **metade da interface não está no HTML**.

## Decisões de 2026-09-08 (depois dos protótipos)

Três direções foram desenhadas e mostradas ao responsável antes de qualquer
código — os mockups estão em
[prototipos/triagem-direcoes.html](prototipos/triagem-direcoes.html), que é o
arquivo a entregar junto com este prompt.

| Decisão | O que fica valendo |
|---|---|
| **Não haverá versão de celular** | A triagem é trabalho de mesa, e os artboards de telefone saíram dos protótipos em 08/09. **Responsividade básica continua obrigatória:** a faixa de trabalho é ~880 px a 1920 px (notebook de 1366, monitor dividido, painel lateral), e nada pode quebrar nela. **Não relaxa os 320 px:** WCAG 1.4.10 é *Must* da RNF-014 e o teste de navegador continua reprovando página que rola de lado — mas isso é conformidade, não uma tela desenhada, e sai de graça do mesmo layout fluido. |
| **Direção B (linhas-cartão com destino), como base** | A tabela sai; cada apontamento vira bloco com a frase em destaque e uma etiqueta dizendo se aceitar **escreve no arquivo** ou **manda para correção manual** — é a resposta desenhada ao problema 6. |
| **Direção C (fila de decisão), como modo** | Um apontamento por vez, com teclas. Entra depois de B, sem refazer B. Muda comportamento, por isso é modo e não substituto. |
| **Direção A (tabela calma) fica fora** | Ficou mais competitiva quando o celular saiu de cena, e mesmo assim não resolve o problema 6. |
| **Não construir ainda** | As duas direções passam antes por uma **análise externa** contratada pelo responsável. Nenhuma linha de código até o retorno dela. |

**A consequência honesta de tirar o celular:** um dos três argumentos a favor
de B caiu. B continua vencendo pelos outros dois (problema 6 e hierarquia), e
o **risco declarado de B — densidade: ~6 itens por tela contra ~9 da tabela,
com 109 linhas para percorrer — é o primeiro item a levar para a análise
externa.** Se a análise disser que a densidade perde, a saída é uma variante
compacta de B, não voltar para A.

---

## O prompt

> Você vai redesenhar a interface de um sistema interno de **revisão
> linguística de material de e-learning por IA** (PPTX, DOCX, SRT e pacotes
> SCORM). Ele já funciona; o problema é **hierarquia visual e organização**,
> não funcionalidade. Trabalhe a partir dos arquivos reais
> (`app/static/index.html`, `app/static/app.js`) e entregue **mockups em HTML
> estático, uma tela por artboard**, mais um mapa de navegação. Não mude
> comportamento, ids de elementos, rotas nem textos de erro — só estrutura,
> hierarquia, agrupamento, espaçamento e linguagem visual.
>
> **Quem usa e o que cada um faz.** Dois perfis, e a diferença entre eles é
> pequena: (1) **Revisor** — entra, escolhe ou cria o projeto do cliente, envia
> um arquivo, espera a revisão (2 a 5 min), tria os apontamentos (aceita,
> rejeita, edita), gera e baixa o arquivo corrigido; troca a própria senha. É
> quem usa o sistema o dia inteiro. (2) **Admin** — tudo isso, mais o
> Cadastro: clientes, projetos, usuários e acesso, regras de estilo por
> cliente, critérios, guias de estilo, qual IA revisa; e o painel de custos.
> **Desenhe para o revisor primeiro.** O Admin é uma pessoa.
>
> **As telas.** (a) Login. (b) **Envio**: passo 1 cliente/projeto (com "criar
> projeto"), passo 2 tipo de material em três abas (Roteiro / Curso publicado /
> SCORM — cada uma diz o que se recebe de volta), passo 3 o que revisar (Texto,
> Telas, Parecer, cada caixa com custo), botão enviar; abaixo, a lista de
> **revisões recentes** com prazo e pendências. (c) **Processando**: cinco
> etapas, aviso de travamento aos 5 min, causa da falha em linguagem de
> revisor. (d) **Resultados/triagem** — a tela mais densa e a mais importante:
> cabeçalho (arquivo, total, custo), cartões por severidade, **quadro de
> cobertura** (o que foi e o que NÃO foi revisado — nunca pode sumir), abas
> por família (Ortografia e gramática / Qualidade do texto), filtros,
> "agrupar repetições", tabela de apontamentos (tela, categoria, trecho →
> sugestão, justificativa, status, ações), e o bloco do pacote ("X de Y
> aprovados podem ser escritos", lista recolhível de "não aplicados" com
> motivo, gerar/baixar). (e) **Cadastro** (Admin), hoje em quatro abas.
> (f) **Custos** (Admin). Mais três superfícies que não são "telas" e são
> onde o revisor decide: o **modal do print** (imagem + os apontamentos
> daquela tela, com Aceitar/Rejeitar dentro), o painel **"Minha senha"**, e
> os **quinze diálogos nativos do navegador** — ver a seção sobre eles abaixo.
>
> **Metade da interface não está no HTML, e é a metade que importa.**
> `index.html` tem ~1.160 linhas; `app.js` tem ~3.700 e faz **55 escritas de
> `innerHTML`**. São gerados em JavaScript, por template literal: a **linha da
> tabela de triagem** (`desenharTabela`, o bloco mais importante do sistema),
> a lista de usuários, o painel de custos, o conteúdo do modal do print, os
> cartões de severidade, as listas do quadro de cobertura e os itens do
> parecer. Mockup em HTML estático não alcança nada disso. Por isso, para
> **cada** bloco gerado em JS que você redesenhar, entregue o **HTML de um
> exemplo por estado** (pendente, aceito, rejeitado, auto-aplicável, "1 de 2
> passadas", agrupado com contador, com print, sem print, editado por humano),
> pronto para virar template literal. Todo dado interpolado passa por `esc()`
> — e **nome de variável novo para HTML novo**: a lista de exceções do lint de
> XSS autoriza por NOME, então reaproveitar um nome já autorizado faz HTML novo
> herdar permissão que ninguém lhe deu.
>
> **Os diálogos nativos.** Há **4 `window.prompt`, 7 `alert` e 4 `confirm`**.
> Um deles é **"Editar" a sugestão** (`editarSugestao`) — uma das três ações
> que o problema 2 abaixo nomeia, e a única em que o revisor escreve o texto
> que vai ser gravado no arquivo do cliente. Caixa do sistema não aceita CSS,
> não tem hierarquia, não é medida pelo teste de teclado e no celular é o
> diálogo do Android. **Desenhe o substituto dos quatro `prompt` e dos quatro
> `confirm`** (um padrão só, reutilizável); os `alert` podem virar a mesma
> faixa de aviso que já existe.
>
> **Os problemas observados, para atacar nessa ordem.** 1. Falta de
> hierarquia: título, subtítulo, ação principal e informação secundária têm o
> mesmo peso; o olho não sabe por onde começar. 2. Na triagem, os elementos
> que decidem (Aceitar/Rejeitar/Editar) competem com metadados (arquivo XML,
> tipo de elemento) que quase nunca importam. 3. Listas longas sem
> agrupamento visível (a triagem chega a 228 linhas; agrupar repetições
> reduz para ~109 e precisa ser óbvio). 4. Estados e feedbacks (bloqueado,
> pendente, aceito, aplicado, não aplicado) não têm uma linguagem visual
> consistente. 5. A relação Cliente → Projeto → Revisão não é visível em
> lugar nenhum; o revisor não entende o que é "projeto". 6. **"Aceito" e
> "vai ser gravado no arquivo" parecem a mesma coisa** — e não são: desde a
> decisão "b" de 08/09 o lote aceita tudo, e a barreira que protege o arquivo
> do cliente vive na geração do pacote, então apontamento editorial aceito
> vai para "não aplicados — corrigir manualmente". Hoje isso só é explicado
> por uma tabela em texto no guia do revisor. É o mal-entendido mais caro que
> o primeiro uso produziu, e é desenhável.
>
> **Um problema que NÃO está mais na lista, e não deve ser "arrumado":** a
> linha de usuário do Admin (e-mail, papel, três ações) foi corrigida em
> 2026-09-06. O e-mail é `w-full` **de propósito** — com `flex-1 min-w-0`, que
> é a escolha instintiva, ele disputa a linha com o `<select>` e as ações, e o
> navegador prefere ENCOLHÊ-LO a quebrar a linha: o resultado medido foi o
> e-mail partido letra a letra numa coluna de ~40 px. O motivo está escrito no
> código, acima da linha. Não reverta.
>
> **Restrições duras (não negociáveis).** Página única, HTML + JS puro,
> **sem framework e sem CDN** (a CSP é `script-src 'self'`; fontes e ícones
> externos não carregam — ícone é SVG inline ou nada). O CSS é gerado por uma
> **tabela fixa de classes utilitárias** (`scripts/gerar_css.py`, 234 regras,
> estilo Tailwind): use as classes que já existem ou liste explicitamente as
> novas que propõe, cada uma com a regra CSS — classe sem regra faz
> `gerar_css --conferir` FALHAR e o mockup não entra.
> **Responsividade é fluida, não por ponto de quebra.** A faixa de trabalho é
> **~880 px a 1920 px** — não há versão de celular (decisão de 08/09), mas a
> tela não pode quebrar quando a janela estreita: notebook de 1366, monitor
> dividido ao meio, painel lateral aberto. Resolva com `flex-wrap`,
> `min-w-0`, `max-width` e coluna que cede. **O único ponto de quebra que
> existe (`sm:`, 40rem) fica ABAIXO dessa faixa e praticamente deixa de ter
> uso** — o gerador não entende `md:` nem `lg:`, e hoje o CSS tem três
> classes responsivas ao todo (`sm:grid-cols-2`, `sm:grid-cols-4`,
> `sm:h-16`). Se precisar mesmo de um ponto de quebra na faixa de trabalho,
> diga qual e por quê — estender o gerador é decisão à parte.
> **Acessibilidade medida por teste automático e obrigatória**: teclado ponta a
> ponta, sem controle interativo escondido com `hidden` (esconda o contêiner),
> foco visível, `role=tablist` com setas nas abas, **reflow em 320 px sem
> rolagem horizontal** e zoom 200%. Português do Brasil. A paleta atual usa
> `marca-900`/`marca-700`/`marca-500`/`marca-100` (azul-marinho institucional),
> cinzas `slate`, `red`/`emerald`/`amber` para estado, e `purple-100/700` no
> selo de escopo não-textual.
>
> **Duas coisas que os testes NÃO pegam, e por isso você precisa decidir por
> escrito.** (i) A tabela de triagem já rola de lado a 320 px **dentro do
> próprio contêiner** (`overflow-x-auto`); o teste mede a PÁGINA, então isso
> passa hoje e passaria com qualquer tabela — verde ali não prova que a tela
> estreita bem. **Isto ficou decidido em 08/09:** a direção escolhida troca a
> tabela por blocos, que refluem sozinhos; se você propuser tabela em algum
> lugar, diga o que acontece com ela a 880 px. (ii) O teste de navegador
> mede login, envio, cadastro, resultados e o modal do print — **não mede
> "processando", "custos" nem "minha senha"**. Nessas três, verde não prova
> nada; entregue a conferência de teclado e de 320 px feita à mão.
>
> **O que não pode mudar de lugar nem sumir.** O quadro de cobertura acima da
> tabela (é o que impede "não achou nada" de virar "está aprovado"); os
> motivos de "não aplicado" (é como o revisor termina o trabalho à mão); o
> custo estimado da revisão; o prazo de 24 h nas revisões recentes; o botão
> "Minha senha"; a mensagem técnica de falha. E os **ids**: são 185 no HTML e
> **160 lidos pelo JS** por `el(id)`. Mover elemento pode; renomear id quebra a
> tela sem erro visível.
>
> **Entregáveis.** 1. Mapa de navegação (revisor e admin). 2. Um mockup HTML
> por tela, responsivo nos dois tamanhos, com os estados principais (vazio,
> carregando, erro, parcial). 3. O HTML de exemplo de cada bloco gerado em JS,
> um por estado (ver acima). 4. Uma página de "sistema visual": tipografia
> (3 níveis no máximo), espaçamento, cores por estado, componentes (botão
> primário / secundário / perigoso, badge de status, cartão, tabela densa,
> aba, e o diálogo que substitui `prompt`/`confirm`). 5. Lista das classes
> novas com a regra CSS de cada uma. 6. Para cada mudança, **uma linha dizendo
> qual problema da lista acima ela resolve** — mudança sem problema nomeado não
> entra.

---

## Como usar

- **Depois de 09/09, e depois da análise externa.** Redesenho na semana da
  estreia é a troca errada, e em 08/09 o responsável acrescentou um segundo
  portão: as direções B e C passam por análise externa antes de virarem
  código. Protótipo e escolha de direção já aconteceram — não tocam em
  produção.
- Entregar junto com o prompt: um print de cada tela atual (login, envio,
  processando, resultados com uma revisão real, cadastro em cada aba, custos)
  e o [guia do revisor](GUIA-DO-REVISOR.md), que diz o que o revisor precisa
  entender em cada tela.
  **Os prints saem da semeadura do teste de navegador, não de produção** — a
  tela de resultados só fica interessante com revisão real, e revisão real é
  material de cliente. O `verificar_acessibilidade_navegador` já cria uma
  revisão com nome de arquivo realista; é de lá que se fotografa.
- O que voltar passa pelos mesmos verificadores de sempre antes de entrar:
  `gerar_css --conferir`, `verificar_html_seguro`, `verificar_acessibilidade` e
  o teste de navegador em 320 px. Mockup bonito que não passa neles não entra.
