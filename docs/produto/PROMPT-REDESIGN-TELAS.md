# Prompt para rediagramar as telas do sistema

Escrito em 2026-09-08, a pedido do responsável depois do primeiro uso real:
*"telas muito confusas e sem hierarquia; preciso de uma melhora grande na
visualização como um todo"*. É um prompt para ser dado a quem vai desenhar —
uma pessoa, o Claude Design, ou uma sessão deste mesmo assistente — **depois do
lançamento de 09/09**. Não é para executar na semana da estreia.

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
> (f) **Custos** (Admin).
>
> **Os problemas observados, para atacar nessa ordem.** 1. Falta de
> hierarquia: título, subtítulo, ação principal e informação secundária têm o
> mesmo peso; o olho não sabe por onde começar. 2. Na triagem, os elementos
> que decidem (Aceitar/Rejeitar/Editar) competem com metadados (arquivo XML,
> tipo de elemento) que quase nunca importam. 3. Listas longas sem
> agrupamento visível (a triagem chega a 228 linhas; agrupar repetições
> reduz para ~109 e precisa ser óbvio). 4. Na lista de usuários do Admin,
> e-mail, papel, contagem de projetos e três ações ficam numa linha só e
> viram texto esmagado. 5. Estados e feedbacks (bloqueado, pendente, aceito,
> aplicado, não aplicado) não têm uma linguagem visual consistente.
> 6. A relação Cliente → Projeto → Revisão não é visível em lugar nenhum; o
> revisor não entende o que é "projeto".
>
> **Restrições duras (não negociáveis).** Página única, HTML + JS puro,
> **sem framework e sem CDN** (a CSP é `script-src 'self'`; fontes e ícones
> externos não carregam). O CSS é gerado por uma **tabela fixa de classes
> utilitárias** (`scripts/gerar_css.py`, ~230 regras, estilo Tailwind): use as
> classes que já existem ou liste explicitamente as novas que propõe, cada
> uma com a regra CSS. **Acessibilidade medida por teste automático e
> obrigatória**: teclado ponta a ponta, sem controle interativo escondido com
> `hidden` (esconda o contêiner), foco visível, `role=tablist` com setas nas
> abas, **reflow em 320 px sem rolagem horizontal** e zoom 200%. Português do
> Brasil. A paleta atual usa `marca-900`/`marca-700`/`marca-100` (azul-marinho
> institucional), cinzas `slate`, e vermelho/verde/âmbar só para estado.
>
> **O que não pode mudar de lugar nem sumir.** O quadro de cobertura acima da
> tabela (é o que impede "não achou nada" de virar "está aprovado"); os
> motivos de "não aplicado" (é como o revisor termina o trabalho à mão); o
> custo estimado da revisão; o prazo de 24 h nas revisões recentes; o botão
> "Minha senha"; a mensagem técnica de falha.
>
> **Entregáveis.** 1. Mapa de navegação (revisor e admin). 2. Um mockup HTML
> por tela, responsivo, com os estados principais (vazio, carregando, erro,
> parcial). 3. Uma página de "sistema visual": tipografia (3 níveis no
> máximo), espaçamento, cores por estado, componentes (botão primário /
> secundário / perigoso, badge de status, cartão, tabela densa, aba). 4. Lista
> das classes novas com a regra CSS de cada uma. 5. Para cada mudança,
> **uma linha dizendo qual problema da lista acima ela resolve** — mudança
> sem problema nomeado não entra.

---

## Como usar

- **Depois de 09/09.** Redesenho na semana da estreia é a troca errada.
- Entregar junto com o prompt: um print de cada tela atual (login, envio,
  processando, resultados com uma revisão real, cadastro em cada aba, custos)
  e o [guia do revisor](GUIA-DO-REVISOR.md), que diz o que o revisor precisa
  entender em cada tela.
- O que voltar passa pelos mesmos verificadores de sempre antes de entrar:
  `gerar_css --conferir`, `verificar_html_seguro`, `verificar_acessibilidade` e
  o teste de navegador em 320 px. Mockup bonito que não passa neles não entra.
