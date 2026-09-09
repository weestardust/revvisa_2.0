# Sistema de Revisão Linguística de SCORM/PPTX/DOCX/SRT por IA (Revvo)

Sistema interno da Revvo que revisa pacotes de e-learning (SCORM, PPTX, DOCX, SRT) usando a
API da Anthropic (Claude), sugere correções linguísticas e permite aplicar os ajustes
direto no pacote original para download.

Comunique-se sempre em português (pt-BR). O usuário é o responsável técnico do projeto,
já tem familiaridade com o código e prefere respostas diretas.

## Roadmap por fases (definido pelo usuário em 2026-08-01)

A diretoria **não quer o SCORM no momento** — ele é a etapa final do projeto, e a
prioridade é a entrega anterior. Daí a ordem abaixo, que **não** é a ordem de
dificuldade: a Fase 3 já estava pronta antes das outras começarem.

| Fase | Escopo | Situação |
|---|---|---|
| **1** | Roteiros: PPTX, DOCX e SRT — só texto, **com** aplicação de ajustes | ✅ **completa** (2026-08-01) |
| **2** | Primeira revisão gráfica: Storyline via **DOCX de tradução** (texto + prints) e pacote HTML publicado. Ajuste aplicado **só** no DOCX; pacote gera **apenas relatório** | ✅ **completa** (2026-08-01) |
| **3** | SCORM com download do pacote ajustado | ✅ já existia (é o produto original) |
| **4** | Revisão visual de vídeo + transcrição | ⬜ não iniciada |

**Entrada por link foi descartada** (decisão do usuário, 2026-08-01): para Storyline o
caminho é o Word, que entrega tudo que o link entregaria **e mais** — pelo link haveria só
relatório; pelo Word há relatório, prints e o ajuste voltando ao curso pela importação de
tradução do próprio Storyline. Links de **outras ferramentas** poderão ser testados depois;
o método de investigação está registrado na §4.3 da v2.0, e **nenhuma linha de código de
link chegou a ser escrita**.

Decisões e medições de cada fase em `docs/requisitos/REQUISITOS-v2.0.md`.

## A vespera, usada para fechar arestas: o veto simetrico, provedor unico conferido, e a CI que estava vermelha (✅ 2026-09-08, noite)

Segunda rodada do dia, pedida pelo responsavel — *"ja vale fazermos mesmo hoje
para deixar o mais redondo possivel sem ninguem testando ainda"* — com uma
decisao de operacao que reordenou a fila: **"so usaremos a chave da anthropic
nesse lancamento controlado, independente do estilo que sera revisado"**.
**Zero IA paga; `.env` e banco de dev intocados.** Registro na
[v5.1](docs/requisitos/REQUISITOS-v5.1.md).

**Uma hipotese minha morreu na medicao, e isso mudou a ordem.** Eu havia dito
que a inferencia de origem por marcador na justificativa
(`politica_aplicacao.py:128-149`, o `"o Acordo" in justificativa`) era o unico
item capaz de escrever texto errado no arquivo do cliente no dia seguinte.
Falso: `auto_aplicavel` e `nivel in (INDIVIDUAL, EM_MASSA)` — os dois escrevem
—, a tela nao recebe `origem` nem `permite_aprovacao_em_massa`, e o gate de
massa saiu do endpoint com a decisao "b". No banco de dev, **1 caso em 248**
casa o marcador sem ser do ORT-1, e a consequencia, hoje, e ganhar uma
validacao MAIS estrita. Fica latente, e volta a importar quando a etiqueta de
destino da direcao B entrar.

**O P0 real era outro, e estava nomeado desde 06/09: o `tecnes` -> `tecniques`.**
`dicionario.py:571` terminava em `else: continue`, entao quando NENHUMA das duas
palavras existia o ajuste ia para o arquivo — giria trocada por giria, com
`objetivo=true`, gravado no material do cliente na revisao paga daquele dia. O
veto do ORT-2 ganhou a **metade simetrica**: sugestao de Ortografia que nao
consta em pt_BR nem en_US perde a auto-aplicacao. **A isencao foi medida e a
segunda foi RECUSADA por medicao:** sem isentar mudanca de CAIXA a regra teria
rebaixado **7 de 7** correcoes objetivas reais do historico (`DTAS` -> `DTAs`,
`santander` -> `Santander`); com ela, rebaixa **0 de 152**. A isencao de ACENTO
foi desenhada e cortada — todo acerto de acentuacao que chega a palavra de
verdade ja e isento por a sugestao ser conhecida (o VERO lista `Fabiola`
acentuada), e o que sobraria e a IA inventando acentuado inexistente, onde
rebaixar esta certo.

**E a regra achou um defeito no proprio arnes.** O E2E ficou com **17
verificacoes vermelhas de uma vez**, todas "a correcao nao foi escrita": o
defeito plantado era `concinuacao` -> `continuacao`, e **`continuacao` sem
cedilha nao e palavra do portugues** — o arnes vinha plantando um ajuste da
forma exata do `tecnes`, com 282 verificacoes verdes por cima. O par virou
`concinuidade` -> `continuidade`, o criterio "o destino existe no dicionario"
entrou escrito ao lado das constantes, e uma verificacao nova faz o arnes
**acusar a si mesmo** antes de 17 linhas apontarem para o lugar errado. Tres
copias da palavra estavam escritas A MAO em vez da constante, e uma delas era o
apontamento CONCORDANTE da secao de revisao dupla — a licao do ARQ-1: a trava e
identidade, nao igualdade.

**A decisao de provedor unico virou verificacao.** `consumo_do_mes` agrega por
`revisoes_scorm.ia_provedor` (`custos.py:225`), coluna gravada na PRIMEIRA etapa
que consome: com texto num provedor e telas em outro, o teto do primeiro soma o
gasto de todas as etapas e o dos outros conta ZERO — o freio contra estouro fica
cego na configuracao que a tela do CFG-1 oferece. **Uma afirmacao do proprio
codigo estava velha e foi corrigida no lugar:** a docstring de
`registrar_consumo` dizia *"hoje isso nao acontece"*, verdade em 02/08 e falsa
desde o CFG-1 (06/08), que poe a escolha por tipo no BANCO. Nasce
`conferir_provedor_unico`, consumida em DOIS lugares (painel de custos e §13 do
`verificar.py`) — sem consumidor seria a familia do `progresso.tocar()`. Vai no
`aviso` que a tela JA renderiza com `textContent`: campo novo pediria id novo,
classe nova e `innerHTML`, tres superficies para uma frase na vespera.
**Aviso, nunca recusa de boot** — a licao de 04/09 e que guarda escrita para
proteger producao vira a interrupcao da estreia. Medido: os tres tipos ja estao
em `anthropic`, com o visual em `claude-opus-5` (mesmo provedor, modelo mais
caro; os dois com preco configurado).

**Os guias de estilo nao tinham retencao nenhuma.** `GuiaEstilo` aparece em
`models.py`, `guias.py`, `admin.py` e dois testes, e em nenhum caminho de
expiracao — PDF de cliente sobrevivendo indefinidamente enquanto o relatorio
morre em 24 h. Nasce a secao 4 da limpeza, em modo relatorio como o resto: a
janela e a MESMA do relatorio (do ponto unico que a define), **o arquivo sai e a
linha fica** (`leitura_json` e a proveniencia das regras aprovadas, e apagar a
linha nao libera byte), **candidata pendente ADIA** (a forma do M5), e **arquivo
ausente nao e falha** — aqui e o caso COMUM, porque `GUIAS_DIR` cai no
temporario do sistema (OPS-7). Dois limites declarados: nao grava auditoria da
exclusao (valor novo no enum recria `logs_auditoria` numa migracao) e nao
distingue "expirou e foi limpo" de "o arquivo nunca esteve la" (seria coluna
nova). O runbook ganhou a tabela do que cada secao apaga, o procedimento de
ativacao humana e o critério de volta.

**`scripts/verificar_segredos.py`** varre **so o que o `git ls-files` lista** —
o que garante que ele nunca abre `.env`, `backups/` nem `dados-cliente/` — e
**nunca imprime valor**, so arquivo, linha e o nome do padrao (o log da CI e
legivel por quem tem o repositorio, e mascara por tamanho e chute: em 04/08 uma
credencial de 16 caracteres passou inteira). Busca por prefixo PUBLICADO de
fornecedor, nao pela palavra "key". **A isencao do `app/core/log.py` nasceu
morta e foi removida** — o registro de 26/08 vinha de uma busca por prefixo
solto, e os padroes daqui exigem material de chave depois do prefixo; a
verificacao passou a exigir que cada isencao seja NECESSARIA, nao que o arquivo
exista. Primeira execucao: **270 arquivos lidos, zero achados**. O `pip-audit`
entrou com `continue-on-error` e o motivo datado (banco de avisos externo muda
sem o codigo mudar); SBOM e licencas ficaram de fora, declarados.

**Tres vermelhas que JA existiam no `HEAD`, provadas por worktree** — a CI estava
vermelha em `rc-31-08` = `master` = o que esta no ar: (1) a §4 do
`testar_marcacao` exigia o descarte antes do ORT-2, que **deixou de gerar
apontamento em 07/09** por decisao (o caso `Fabiola`) — asercao vermelha sem
defeito e o caminho mais curto para alguem desligar a suite; virou o par que
protege a decisao (o gerador nao pode voltar, o veto tem de continuar, e DEPOIS
da IA); (2) `CATALOGO_SENHA`, lida pelo `importar_catalogo.py` de 07/09, nao
estava no `.env.example` (OPS-6); (3) duas interpolacoes sem escape comprovado
no `app.js` — as duas seguras por construcao, entao **nao havia XSS vivo**, e o
custo do vermelho era o guarda do A.1 nao rodar no dia em que o formulario de
criar cliente entra em uso. `NP_NOVO_CLIENTE` ganhou `esc()` (no-op numa
constante, e resolve **sem conceder excecao nenhuma**) e `itens` foi renomeada
para `itensRecusa` antes de ser declarada, seguindo a regra do CFG-1: **nome
novo para HTML novo**.

**Continuacao da mesma noite: "tudo com sonnet", e o padrao que e Opus.** A
decisao virou *"vamos tudo com sonnet entao para manter o gasto
pre-definido"* — o que recupera a comparabilidade com toda a serie de
baselines e a margem de tempo (o soft limit tem 1,62x de folga sobre a revisao
mais longa medida, e ninguem mediu latencia de Opus aqui). **E ela expos uma
lacuna na Fatia 2:** `conferir_provedor_unico` olhava so PROVEDOR, e provedor
unico com modelos DIFERENTES passava como coerente — no banco de dev a linha
`visual` estava em `claude-opus-5` e nada avisava. A funcao passou a devolver
`modelo_por_tipo`/`modelo_unico`/`aviso_modelo`, **separados** dos de provedor
(uma pergunta e atribuicao de teto, a outra e quanto se gasta), e a §13 imprime
`provedor / modelo`. **O achado que vale mais que a fatia:
`MODELOS_PADRAO["anthropic"]` e `claude-opus-5` — o padrao do provedor e o
modelo MAIS CARO**, e ele vale quando `IA_VISUAL_MODELO`/`IA_GUIA_MODELO` estao
ausentes (a cadeia daqueles dois NAO cai no modelo de texto) e quando a tela
escolhe o provedor sem escolher o modelo. Consequencia pratica: **ter "tudo
sonnet" exige escolher o MODELO nos tres tipos**; deixar em branco entrega o
1,667x mais caro em silencio. O padrao nao foi trocado (e decisao de produto);
virou verificacao que DERIVA o mais caro da tabela de precos em vez de chumbar
o nome. **A mutacao que passou verde:** a asercao exigia os nomes dos modelos
no aviso e eles estavam la pela FRASE DE EXEMPLO, nao pela configuracao —
corrigida para exigir a forma `tipo=modelo`. `testar_custos` 95 -> **104**;
4 mutacoes, 4 acusadas.

**A noite inteira, depois disso: quatro consertos e o redesenho no ar.**
(1) **O backup de producao falhava TODA NOITE, e o defeito era meu.** `set -o
pipefail` + `grep -q`: o grep acha `alembic_version` (primeira tabela do dump,
por ordem alfabetica), fecha o pipe, o `gunzip` morre com SIGPIPE, e o script le
isso como ausencia — **apagando o dump**. Era uma CORRIDA: funcionou em 06 e
07/09 com o dump pequeno e passou a falhar quando o banco cresceu (a triagem
real de 07/09). O ultimo backup bom era de 07/09 03:00, anterior ao primeiro
dado real. Tres passadas de `gunzip` viraram UMA de `awk`, e nasceu o
`--autoteste`, cujo caso decisivo e o **dump bom e GRANDE** — com o pequeno, a
verificacao antiga passava. (2) **DELETE de catalogo VAZIO**: o self-service de
07/09 abriu a entrada de lixo sem criar a saida (o responsavel achou no servidor
um "ZZ TESTE - apagar" que nao criou). Apaga so catalogo vazio, recusa com 409
dizendo o que pende; `db.delete(cliente)` NAO cascateia (o ORM tenta anular uma
coluna NOT NULL), e duas mutacoes eram acusadas so por traceback. (3) **O
revisor cadastra regra DO PROJETO dele** — abre so esse nivel, porque regra de
cliente vale para os projetos de todo mundo; a asercao mais forte prova que ela
CHEGA a lista efetiva que vai para a IA e vence a do cliente. O
`verificar_nomes` acusou CINCO imports faltando. (4) **O medidor de
acessibilidade estava medindo a tela ERRADA**: com o redesenho o login passou a
cair na Visao geral, e a §5 media 11 controles dela chamando de `[upload]` —
onze verdes falsos, e o vermelho que apareceu (as setas) apontava para o lugar
errado.
Agora a secao navega **e exige a prova de que chegou**; 71 -> **73**
verificacoes, zero falhas.

**E o redesenho SUBIU, por decisao do responsavel** (*"eu quero subir tudo
hoje"*), revertendo o gate da analise externa depois de eu levantar a objecao.
O que a medicao cobre: 41 de 41 gratuitos e as 73 de navegador (teclado,
reflow 320 px, zoom 200%, foco no modal). O que ela **nao** cobre, e era o que
o gate protegia: se a direcao B e melhor de USAR com 109 linhas (densidade de
~9 para ~6 itens por tela).

**E a frente de frontend entregou mais duas coisas na mesma noite, e subiu:
`c333622` e o que esta NO AR.** Sem migracao e sem backend — so
`app/static/app.js` e `index.html`. Provado DE FORA pelos tres sinais de
sempre: `/ready` com `esquema: ok`, sha256 do `app.js` **servido** igual ao do
commit (`071024bf…`), e a tela servida trazendo `for="cliente"`,
`for="projeto"` e `bloco-regras-curso`.

- **O painel "Regras deste projeto" na tela de ENVIO** — e ele **deu consumidor
  as tres rotas de `/api/v1/projetos/{id}/regras`**, que nasceram poucas horas
  antes sem tela nenhuma. Era a familia "capacidade sem consumidor" outra vez,
  desta vez pega antes de virar defeito: o servidor aceitava, o banco guardava e
  ninguem tinha como usar.
- **Cliente e Projeto em DOIS campos**, com o segundo filtrando o primeiro em
  memoria (o `/meus-projetos` ja traz `cliente_id` por item, entao nao houve
  chamada nova). O pedido nasceu de um caso concreto: com os projetos de teste
  desativados, o campo unico mostrava "Nenhum projeto atribuido a voce" e nao
  havia como escolher o cliente para criar um.
- Antes disso, na mesma frente: **a lista de regras do Cadastro passou a filtrar
  por `cliente_id`**. O servidor aceitava esse filtro desde o P1.6 e a tela so
  usava `projeto_id`, entao com um cliente escolhido ela mostrava as **46 regras
  do catalogo inteiro**. Mais uma capacidade sem consumidor, e o conserto foi
  uma linha.

**Um defeito de familia NOVA, que vale escrito: atribuir `.value` nao dispara
`change`.** O painel de regras nao aparecia depois de criar um projeto pelo
self-service, porque o codigo escolhia o projeto novo no `<select>` por
atribuicao e o ouvinte de `change` nunca corria. O conserto foi **disparar o
evento** (`el('projeto').dispatchEvent(new Event('change'))`, `app.js:1179`) —
e a escolha importa: fazer o caminho passar pelo MESMO ponto que a escolha
manual, em vez de repetir ali a lista de quem precisa ser avisado. A segunda
opcao funciona hoje e envelhece no dia em que alguem acrescentar um terceiro
consumidor do evento.

**A visao do REVISOR COMUM foi verificada no navegador** (12 verificacoes pela
frente de frontend): a Gestao **desaparece da barra** (`mostrar('nav-admin',
false)`), `/gestao` digitado na URL cai em **"Area restrita"**, e o painel de
regras **aparece** para ele — porque as tres rotas sao de quem tem vinculo com
o projeto, nao do Admin.

**O que a repaginacao contem**, para o registro nao dizer so "repaginou":
identidade Revvisa, Montserrat **servida localmente** (sem CDN, restricao dura),
tokens de tema, tres modos de aparencia, rotas por hash, triagem em
**linhas-cartao com etiqueta de destino**, o **modo fila** da direcao C, Gestao
em cinco abas, e — divida antiga fechada — **modais proprios no lugar dos 15
dialogos nativos** (`prompt`/`confirm`/`alert`), um deles o "Editar", a unica
acao em que o revisor escreve o texto que vai para o arquivo do cliente.

**O painel de regras DECLARA o que nao faz, e isso e desenho:** nao oferece
`nao_negociavel` (a marca inverte a precedencia e fica com o Admin), nem escopo
(o servidor assume Texto), nem edicao da recomendacao (o contrato tem POST e
DELETE, nao PATCH). E declara na tela um limite do contrato: **o GET devolve so
as regras ATIVAS, entao desativar faz a linha SUMIR** — escrever isso e mais
honesto que deixar o revisor concluir que perdeu a regra.

**Nasceu o `TUTORIAL-DO-REVISOR`** (`.html`/`.pdf`): 22 paginas, **16 capturas
do proprio sistema** com dados sinteticos, recortadas no elemento por CDP em
escala 2. Ele ensina o CAMINHO pelas telas; o `GUIA-DO-REVISOR` segue ensinando
a DECISAO, e os dois se apontam em vez de repetir a regra — que e o que faz um
dos dois envelhecer sem ninguem notar. O guia foi corrigido nos quatro lugares
em que a repaginacao mudou a topografia, **cada correcao datada no proprio
paragrafo**, e ganhou a §7.4 (o revisor cria regra) e a §7b (modo fila, com a
ressalva escrita de que ninguem mediu se acelera).

**As duas excecoes do `.gitignore` sao por CAMINHO e com o motivo ao lado** — a
logo e a pasta `docs/produto/imagens/`. A regra que bloqueia `*.png` existe
porque print de CURSO e material de cliente (achado I.4); estas sao prints da
INTERFACE, com dados inventados. A excecao e da PASTA e nao de cada arquivo,
porque as imagens sao regeradas juntas quando a tela muda — em troca, aquela
pasta existe SO para isso.

**A outra metade da licao do dia: mudanca de assinatura sem perguntar quem
chama.** O `tema.css` nasceu, `gerar()` passou a exigir o tema, a CLI foi
atualizada e o consumidor em `verificar.py` nao — e a CI nao pegou porque ela
chama o gerador pela LINHA DE COMANDO. Consertado com `gerar_das_fontes()`, um
ponto usado pelos dois caminhos. **Registrado como acerto:** depois do merge,
`gerar_css --conferir` verde e zero classe sem regra.

**`frontend-2`, `frontend-3`, `redesign-b` e `regra-revisor` foram integradas e
APAGADAS dos dois espelhos**, o worktree do frontend foi removido depois de o
trabalho dele estar commitado, e voltou a haver **uma pasta so**.

**Nao ha deploy pendente, e e fato conferido:**
`git diff --name-only c333622 origin/master -- app/ alembic/` devolve VAZIO. O
codigo no ar e o `c333622` e continua atual; `master` esta a frente so em
documentacao, imagens e tres scripts de verificacao.

**Correcao de rumo sobre os numeros de commit:** o que esta no ar e `c333622`.
O `master` esta em `318ba58`, um commit a frente, e a diferenca e **so um
arquivo de teste** (`scripts/testar_custos.py`) — nao precisa de deploy.

**A CI estava VERMELHA em `master` havia quatro pushes, incluindo o commit que
foi para producao — e o defeito era meu.** Achado pela frente de frontend. A §9
do `testar_custos`, escrita naquela mesma noite, chamava `custos.tabela_precos()`
direto, que le `IA_PRECOS_USD` do ambiente: na maquina de quem programa a
variavel vem do `.env` e o teste passava; **na CI ela nao existe em lugar
nenhum**, entao a tabela vinha vazia e a asercao falhava. Terceira aparicao da
familia "teste que afirma o estado do ambiente de quem roda" — o
`testar_parecer` e o `testar_experimento_lote` foram as outras duas, e o
segundo recebeu ESTE MESMO conserto em 15/08.

**O custo nao e o vermelho, e o que ele esconde:** o passo e o **23o de 52**, e
os **29 seguintes nao rodaram** — entre eles `testar_admin`, `testar_falhas`, o
`testar_e2e` (o caminho inteiro) e o piso de cobertura. Consertado com a tabela
FIXA no proprio script (`com_precos`, o helper que todas as outras secoes ja
usavam), sem relaxar a asercao — ela continua DERIVANDO qual e o modelo mais
caro. E a derivacao passou a se autotestar com uma tabela invertida, porque
chumbar o nome passava verde: hoje o valor derivado e o mesmo, e a diferenca so
apareceria no dia em que a tabela mudasse. Conferido que nenhuma outra secao
herda o ambiente, pelo metodo registrado — `git clone` numa pasta temporaria e a
suite rodada la, sem `.env` e sem banco: 41 de 41 verdes. `testar_custos`
104 -> **105**.

**Fica de observacao:** ninguem viu a CI verde no remoto depois do conserto. A
§10 do `verificar.py` existe para essa pergunta e e ela que fecha o item.

**Achado que fica aberto:** `data_expiracao` e gravado num unico lugar, no
passo 7 do worker (conclusao). **Revisao que FALHA nunca recebe prazo**, entao
a limpeza remove o arquivo dela e nunca a linha — elas ficam para sempre, e foi
uma dessas que bloqueou apagar o ZZ TESTE. O conserto e gravar o prazo em
QUALQUER estado terminal.

Numeros: `testar_dicionario` 84 -> **96**, `testar_custos` 80 -> **104**,
`testar_admin` 248 -> **287**,
`verificar_acessibilidade_navegador` 71 -> **73**,
`testar_limpeza` 48 -> **61**, `testar_e2e` 282 -> **283**, `testar_marcacao`
53 -> **55**, `verificar_segredos` **17** (novo); 43 -> **44** scripts na CI,
cobertura 86,6% -> **87,2%** (piso 80%). **12 mutacoes, 12 acusadas com causa
nomeada, zero so por traceback.** 41 de 41 scripts gratuitos verdes; navegador e
PostgreSQL nao foram executados. **Nada foi commitado nem empurrado** — o brief
da rodada pedia isso, e o deploy e do responsavel.

## Vespera do lancamento: o lote aceita tudo (decisao "b"), e tres arestas do primeiro uso (✅ 2026-09-08)

Terca, um dia antes do lancamento. Rodada saida das perguntas do responsavel
depois da primeira triagem real no servidor. **Zero IA paga.** Registro na
§"Fase 3 no SERVIDOR" do
[PLANO-LANCAMENTO-09-09.md](docs/tecnico/PLANO-LANCAMENTO-09-09.md).

**A decisao "b": o lote aceita TUDO que foi selecionado.** Apresentei tres
opcoes — (a) manter o bloqueio por nivel do APL-1, (b) o lote aceita tambem
Ortografia/Gramatica/Pontuacao/Terminologia vindas da IA, (c) so quando as
duas passadas concordaram, que eu recomendava — e ele escolheu **b**, com o
fluxo dito em palavras: *"o revisor seleciona tudo e fica marcado; le tudo e o
que nao concordar desmarca; depois aceita tudo que foi marcado"*. O gate
`permite_aprovacao_em_massa` saiu do endpoint de triagem em lote
(`relatorio.py`, comentario historico mantido). **A barreira que protege o
arquivo do cliente passou a viver so na geracao do pacote**:
`separar_aprovados` escreve so o `auto_aplicavel` — editoriais aceitos vao
para "nao aplicados — corrigir manualmente", nunca para o arquivo. O que muda
de fato: correcao objetiva ERRADA da IA (o `tecnes -> tecniques` de 06/09)
entra no arquivo se o revisor nao desmarcar. **Risco aceito por escrito**, e o
guia (§2) passou a ensinar o fluxo com o risco nomeado. `teste_barreira_de_massa`
e a §P0.1b do `testar_e2e` foram reescritos: exigem lote completo, `ids_alterados`
igual ao selecionado, e a barreira na escrita.

**Tres arestas do primeiro uso, corrigidas:** (1) o `<select>` de papel na
lista de usuarios nascia **sem opcao nenhuma** — so a seta — quando
`desenharUsuarios` ganhava a corrida de `carregarPapeis` (as duas rodam em
paralelo no `allSettled` do M1); agora a dependencia e explicita
(`if (!options.length) await carregarPapeis()`). O responsavel viu "seta que
nao funciona" e estava certo. (2) O cabecalho mostra o **primeiro nome**
(derivado do `nome.sobrenome@` da casa; o e-mail fica no `title`) — o usuario
nao tem campo `nome`. (3) **Qualidade Instrucional continua funcionando**: a
remocao de 07/09 foi so do dicionario como gerador; nenhuma categoria da IA foi
tocada. Ele leu "sugestao, nao gravada" como "nao funciona mais" — o guia agora
distingue "aceito" de "gravado" numa tabela.

**Revisao dupla:** ja e o padrao (28/08) e faz o que ele descreveu — o que as
duas acharam igual vira um apontamento marcado "2 passadas"; o que so uma achou
e ACRESCENTADO, marcado "1 passada". Medido no Modulo 02: 10 concordantes, 54
divergentes, 10 colapsados.

**E o pedido de redesenho** — *"telas muito confusas e sem hierarquia"* —
virou um prompt completo em
[PROMPT-REDESIGN-TELAS.md](docs/produto/PROMPT-REDESIGN-TELAS.md): quem usa,
as seis telas, os problemas observados, as restricoes duras (sem CDN, CSS
por tabela fixa, acessibilidade medida em 320 px) e os entregaveis. **Para
depois de 09/09**, de proposito.

**O prompt foi CONFERIDO contra o codigo no mesmo dia, e a correcao que mais
importa foi uma REMOCAO.** Ele mandava atacar o "e-mail esmagado na lista de
usuarios" — que a propria rodada de 06/09 tinha resolvido, e o conserto foi
`w-full`. `flex-1 min-w-0`, a escolha instintiva de quem desenha, e
exatamente o que produzia o defeito: o e-mail disputava a linha com o
`<select>` e as acoes, e o navegador preferia encolhe-lo a quebrar. O prompt
estava pedindo a reversao; virou aviso com o motivo. O que faltava e decide o
resultado: **metade da interface nao esta no HTML** — `app.js` faz **55
escritas de `innerHTML`**, e a linha da tabela de triagem, que o proprio
prompt chama de bloco mais importante, e um template literal; "mockup em HTML
estatico" nao alcanca aquilo, entao o prompt passou a pedir o HTML de um
exemplo POR ESTADO de cada bloco gerado em JS. Mais tres restricoes que
existiam sem estar escritas: existe **um unico ponto de quebra** (`sm:`,
40rem — `md:`/`lg:` fazem `gerar_css --conferir` falhar, e ha tres classes
responsivas no CSS inteiro); ha **15 dialogos nativos** (4 `window.prompt`,
7 `alert`, 4 `confirm`), e um deles e **"Editar"**, a unica acao em que o
revisor escreve o texto que vai para o arquivo do cliente; e sao **185 ids no
HTML com 160 lidos pelo JS**. E duas coisas que os testes NAO pegam, agora
declaradas: a tabela ja rola de lado a 320 px **dentro do contorno**
(`overflow-x-auto`) e o teste mede a PAGINA, entao "reflow em 320 px" nao
cobre a decisao real; e o teste de navegador nao mede "processando", "custos"
nem "minha senha".

**Tres direcoes foram desenhadas e mostradas ANTES de qualquer codigo**
([prototipos/triagem-direcoes.html](docs/produto/prototipos/triagem-direcoes.html),
com a paleta e a fonte reais, em 1280 px e 320 px): **A** tabela calma,
**B** linhas-cartao com etiqueta de **destino** ("vai para o arquivo" x
"correcao manual"), **C** fila de decisao com teclas. **Decisao do responsavel
em 08/09: NAO havera versao de celular; B como base e C como modo; A fora; e
NAO construir — as duas passam antes por uma analise externa.** A consequencia
honesta de tirar o celular esta escrita nos dois documentos: **um dos tres
argumentos a favor de B caiu** (o refluxo deixou de ser desempate e A ficou
mais competitiva), e B venceu pelos outros dois. **Responsividade basica continua
obrigatoria, e ele foi explicito nisso** (08/09): os artboards de telefone
sairam dos prototipos, e no lugar deles ficou a faixa de trabalho de **~880 px
a 1920 px** — notebook de 1366, monitor dividido ao meio, painel lateral —,
onde nada pode quebrar. Achado que saiu dai: **com o celular fora, o unico
ponto de quebra que existe (`sm:`, 640 px) fica ABAIXO da faixa que interessa
e praticamente deixa de ter uso** — a faixa de 880 a 1280 se resolve com
layout fluido (`flex-wrap`, `min-w-0`, `max-width`), nao com breakpoint. **E o
que nao muda:** os 320 px continuam sendo *Must* da RNF-014 e continuam
reprovados pelo teste — nao usar no celular nao e permissao para a pagina
rolar de lado. A diferenca e que agora isso e conformidade que sai de graca do
mesmo layout fluido, e nao uma tela que alguem precise desenhar. O risco declarado de B
(densidade: ~6 itens por tela contra ~9 da tabela, com 109 linhas) e o
primeiro item a levar para a analise externa; se ela disser que perde, a saida
e uma variante compacta de B, nao voltar para A.

**Deploy `3970432` na VM em 08/09, provado de fora:** validacao do M19 a seco
aceita, API e worker `active`, `/ready` com `esquema: ok`, sha256 do `app.js`
servido igual ao do commit, e no JS servido o primeiro nome do cabecalho e o
`await carregarPapeis()` do select. `master` = `rc-31-08` = `3970432`.
Mutacao da decisao b (religar o bloqueio no lote): **12 falhas nomeadas**.
`testar_e2e` 285 -> **282** (as secoes reescritas tem menos asercoes).

## O primeiro uso real do Admin: abas, custo do revisor, e o catalogo com caminho para o servidor (✅ 2026-09-07)

Rodada pedida pelo responsavel depois de abrir a tela de Cadastro em producao
pela primeira vez, a dois dias do lancamento. **Zero IA paga, `.env` e banco de
dev intocados.** Registro no
[PLANO-LANCAMENTO-09-09.md](docs/tecnico/PLANO-LANCAMENTO-09-09.md) (4.2) e na
§3c do [ESTADO-DO-SERVIDOR-04-09.md](docs/tecnico/ESTADO-DO-SERVIDOR-04-09.md).

**Duas correcoes de fato antes de qualquer codigo.** (1) **DI, DG e
EquipeRevisao sao identicos em permissao**: as seis verificacoes de papel do
sistema (`admin.py:650,742`, `permissoes.py:54,131,156`) perguntam so
`== ADMIN_GLOBAL`; nenhuma linha pergunta por DI, DG ou EquipeRevisao. O que
decide o que a pessoa ve e o vinculo com o projeto. Decisao do responsavel:
so ele e Admin, todo o resto entra como `EquipeRevisao`. (2) **"Trocar a
propria senha" EXISTE desde 01/09** (`POST /auth/senha`, `auth.py:267`, botao
"Minha senha" em `index.html:108`, chamado em `app.js:3476`). Eu afirmei o
contrario duas vezes e escrevi isso no guia do revisor e em dois documentos —
os tres corrigidos, com a correcao datada dentro.

**O que mudou na tela, a pedido dele:**
- **Abas no Cadastro** (4: clientes e projetos · usuarios e acesso · regras,
  criterios e guias · qual IA revisa). Mesmo padrao de `abas-entrada`
  (role=tablist, setas, `tabIndex -1` nos inativos) e as MESMAS classes — o
  gerador de CSS e tabela fixa e classe nova o faz falhar. Paineis escondidos
  por `hidden` no CONTEINER: o lint reprova controle escondido, nao secao.
- **E-mail esmagado na lista de usuarios**: `flex-1 min-w-0` deixava o e-mail
  disputar a linha com o `<select>` e tres acoes, e o navegador preferia
  ENCOLHE-LO a quebrar — ~40 px, letra a letra, no print dele. Virou `w-full`:
  o e-mail toma a linha e as acoes caem para a de baixo.
- **Paleta de marca escondida** (nao apagada): zero paletas cadastradas desde
  30/07. O `form-paleta` fica no DOM porque o JS liga listeners nele.
- **Rotulo das categorias** passou a dizer o que e verdade: *deixe como esta
  para reportar todas*. Ausente = todas (P0.1); ninguem precisa marcar nada.
- **Custo da propria revisao** para quem a enviou: `custo_usd` no `/status` e
  na linha de titulo dos resultados ("custo estimado US$"). O painel agregado
  segue so do Admin porque expoe nomes de arquivo de todos os clientes.
  **Moeda fica em dolar** (decisao): os fornecedores cobram em USD e cotacao
  fixa envelhece e passa a mentir.

**O teste de navegador passou verde medindo o vazio, e isso foi a licao.** O
§5b do `verificar_acessibilidade_navegador` medida `lista-config-ia`, que
passou a viver numa aba ESCONDIDA — elemento escondido tem
`getBoundingClientRect()` zerado e e pulado, entao a primeira execucao depois
das abas deu OK sem medir nada. Agora ele clica cada aba e mede cada uma. E a
asercao do e-mail nasceu ERRADA: exigia >= 200 px e ficou vermelha com o botao
CERTO (156 de 156 uteis — a 320 px o grid deixa o `<li>` com ~170 px). Virou
relativa (>= 85% do `<li>`) mais a medicao em **1280 px**, que e onde o print
foi tirado e onde o defeito existia. **60 -> 71 verificacoes.**

**O servidor nao tinha catalogo.** Um cliente ("ZZ TESTE - apagar"), zero
regras, zero criterios; GOL (33 regras), Santander e as 12 regras da casa
vivem so no banco local. Nascem `scripts/exportar_catalogo.py` (por NOME, sem
ids/usuarios/revisoes/"Cliente Demonstracao") e `scripts/importar_catalogo.py`
(pelos endpoints do Admin, com auditoria; relatorio por padrao; senha nunca por
argumento; `--usuarios planilha.xlsx` cria as contas como `EquipeRevisao` com
senha inicial aleatoria num arquivo para entregar e APAGAR). **Provado em
servidor descartavel**: 2 clientes, 5 projetos, 46 regras, 6 contas, GOL
vinculada aos 4 projetos; **idempotente** (segunda `--aplicar` = zero criacoes,
vinculos nao duplicam). As quatro pessoas da **Arcelor** ficam sinalizadas: o
cliente nao existe em lugar nenhum. O modo relatorio da primeira versao
cascateava "pulado" (cliente inexistente -> projetos e regras pulados) e dizia
menos do que faria; corrigido com marcador de "novo".

**Executar em producao e do responsavel** (exige a senha do Admin): exportar,
relatorio, `--aplicar`, entregar senhas, apagar o arquivo. Comandos na §3c do
runbook.

**E a decisao de produto que veio em seguida: o REVISOR cria projeto.** *"Nao
pode ficar so em cima de mim. Cada pessoa e responsavel pelo que vai criar."*
Ate entao criar cliente/projeto era `get_current_admin`, e com um Admin so toda
revisao nova esperava por ele. Nascem `GET /api/v1/clientes` e
`POST /api/v1/projetos` (em `revisoes.py`, ao lado do `/meus-projetos`) para
qualquer usuario ativo: cliente existente pelo dropdown **ou** cliente novo
(nome ja existente, ignorando caixa e espacos, e REUSADO — um 409 ali so
ensinaria a criar "GOL " com espaco), **vinculo automatico** de quem criou
(sem ele a pessoa nao veria o proprio projeto no seletor), auditoria
`cliente.criar`/`projeto.criar` com o id de quem criou. **O que fica so do
Admin, de proposito:** renomear e desativar cliente ou projeto, usuarios,
regras, criterios, config de IA — um revisor desativar a GOL sumiria com o
trabalho de todo mundo. Na tela de envio: *"Nao esta na lista? Criar
projeto"*; depois de criar, o seletor recarrega com o projeto novo ja
escolhido. **Consequencia: a Arcelor nao precisa nascer pela mao do Admin.**
`testar_admin` §28 (21 verificacoes: 201, vinculo no banco e no seletor, 409
com instrucao, reuso de cliente por caixa, 404/422, e os TRES 403 que provam o
que continua fechado), `testar_rotas` +2. Registro na
[v5.0](docs/requisitos/REQUISITOS-v5.0.md).

Numeros: `testar_rotas` 51, `testar_admin` 227, `testar_falhas` 234,
`testar_e2e` 274, `verificar_acessibilidade_navegador` 60 -> **71**; CSS
regerado (233 regras) e conferido; lint de XSS e nomes limpos.

**Deploy desta rodada na VM em 07/09, `fc047d4`, provado de fora:** validacao
do M19 a seco antes do restart ("boot seria aceito"), `/ready` com
`esquema: ok`, sha256 do `app.js` SERVIDO igual ao do commit, `abas-cadastro`
no `index.html` servido, `custo_usd` no `app.js` servido. `master` = `rc-31-08`
= `fc047d4` nos dois espelhos.

**Segundo deploy do dia, `f17a75d` (o self-service de projeto), provado de
fora do mesmo jeito:** `/ready` com `esquema: ok`, sha256 do `app.js` servido
igual ao do commit, `form-novo-projeto` no `index.html` servido, e as rotas
novas respondendo **401 sem token** — 401 prova que a rota existe e exige
login; 404 seria rota ausente. `master` = `rc-31-08` = `f17a75d` nos dois
espelhos. **Licao de metodo da rodada:** a primeira versao da mutacao de
autorizacao trocou a dependencia por `get_current_admin`, que nao esta
importado em `revisoes.py` — o `testar_admin` morreu no import com **zero
`[FALHA]`**, e `exit=1` sem falha nomeada nao e prova, e a familia "mutacao que
nao se aplica parece prova" (terceira vez). Refeita com um 403 inline: 14
falhas, zero traceback. O que continua sendo do responsavel: rodar o
`importar_catalogo` em producao (precisa da senha do Admin) e repetir a Fase 3
no servidor. A Arcelor **nao** precisa mais dele — as revisoras criam o
projeto na tela de envio.

**A Fase 3 NO SERVIDOR foi feita pelo responsavel em 07/09, e o primeiro uso
real da triagem achou um defeito que nenhuma suite viu.** Revisao #3, 228
apontamentos (109 textos distintos), US$ 2,72, pacote com 66 de 85 aplicados em
39 arquivos. A tela mostrou *"98 de 178 aprovados"* e **178 nao existia no
banco** (85 aceitos, 141 pendentes, 2 rejeitados). Causa: o servidor devolve
`itens_bloqueados[:50]` — uma AMOSTRA para a tela — e a tela deduzia "aceito =
selecionado e nao listado": 228 − 50 = 178, com **144 itens marcados Aceito no
cache que continuavam Pendente**. O revisor decidia sobre numeros falsos.
Corrigido com `ids_alterados` (a lista completa do que o servidor mudou, nunca
truncada); sem o campo, a tela recarrega em vez de deduzir. Prova no §P0.1b do
`testar_e2e` (60 bloqueados + 3 em massa: amostra segue em 50, a deducao antiga
daria 13, o servidor diz 3). **E o `aceitar_todos` do proprio arnes herdava o
truncamento** — iterava a amostra; nenhuma secao tinha mais de 50 bloqueados,
entao nunca apareceu. Duas queixas dele viraram duas mudancas: **"Agrupar
repeticoes" nasce ligada** (um clique decide todas as ocorrencias; 228 → 109
linhas — ele nao sabia que existia) e a lista de "nao aplicados" **agrupa por
motivo e nasce recolhida**. Dos 19 aceitos nao gravados, **12 eram "sem
ancora"**: o mesmo trecho repetido no MESMO slide, e o sistema nao sabe qual
corrigir. **Fica com ele a decisao sobre aceitar em lote o nivel `individual`**
(a pergunta "por que nao aceita tudo se eu quero?" e sobre o APL-1; o
meio-termo proposto e lote so quando as duas passadas concordaram) — nao
implementado sem a palavra dele. E `Fabiola` apontada como "palavra fora do
dicionario": nome de pessoa passando pelo filtro de nome proprio do ORT-2.
**O dicionario deixou de GERAR apontamento e ficou so como VETO (decisao do
responsavel, 2026-09-07).** O gatilho foi `Fabiola` — nome de pessoa no comeco
da frase, onde a heuristica de maiuscula de `_e_nome_proprio` nao distingue
nada — apontada como "palavra fora do dicionario" com uma justificativa que
mandava *"cadastre-a como regra do cliente"*. Palavras dele: *"nao da pra ficar
cadastrando nomes proprios em regras, e inadmissivel"*. **Os dados ja diziam
isso:** na baseline de 12/08 os 6 apontamentos proprios do ORT-2 eram TODOS
falsos positivos, e na #43 os 2 reais a IA ja tinha achado — o valor do ORT-2
sempre esteve em `revisar_apontamentos_da_ia`, que rebaixa a correcao da IA
quando a palavra original existe (isso CONTINUA). `verificar_fragmentos` fica
no modulo, testada, sem chamador no worker. A IA nao apontou Fabiola: ela e a
fonte de conhecimento; o ruido era a camada offline. Aceitar uma suspeita sem
sugestao **nao escreve nada** (`sugestao=""`, `objetivo=False`) — a decisao
certa para nome proprio e **Rejeitar**, e o guia passou a dizer isso (§4b).

**Terceiro deploy do dia, `9645262`, provado de fora:** `/ready` ok, `app.js`
servido igual ao commit, `r.ids_alterados` no JS servido, `f-agrupar` nascendo
marcada no HTML servido; `master` = `rc-31-08` = `9645262`. `testar_e2e`
274 -> **285**.

**Quarto deploy do dia, `4d61b81` (o dicionario so como veto), provado de
fora:** o `tasks.py` da VM tem **0** chamadas a `verificar_fragmentos` e **1**
a `revisar_apontamentos_da_ia`, validacao do M19 a seco aceita, worker e API
`active`, `/ready` com `esquema: ok`. `master` = `rc-31-08` = `4d61b81`.
`testar_producao` 85 -> **86**.

## O `rc-31-08` subiu, e o `/ready` provou (✅ 2026-09-06)

Deploy feito em **domingo, 06/09**, tres dias antes do lancamento de 09/09. A
ordem seguida e o resultado de cada passo estao no
[PLANO-LANCAMENTO-09-09.md](docs/tecnico/PLANO-LANCAMENTO-09-09.md).

**O momento foi escolhido por medicao, nao por pressa:** o banco tinha **0
revisoes, 0 apontamentos e 2 usuarios**, entao o raio de dano era nulo — e esse
numero so cresce. Antes de tocar em qualquer coisa saiu um `pg_dump`
**conferido** (15 tabelas, `alembic_version=2f9513b8ad2c` gravada dentro) em
**tres lugares**: VM, `backups/` e `D:\backups-revvo`. O rollback do banco e
esse dump, nao o `alembic downgrade` — as seis migracoes tem `downgrade`
escrito, mas so tres foram exercitadas contra PostgreSQL real.

**Dois pre-voos evitaram surpresa:** o `requirements.txt` **nao mudou** entre as
duas branches (so o `.lock` ganhou as linhas do `psycopg`), entao nao havia
`pip install` no caminho; e a validacao do M19 foi rodada **A SECO** depois do
`checkout` e antes do `restart` — ela respondeu "o boot seria aceito", o que
converteu a duvida cara (descobrir com o servico fora do ar) em uma checagem de
segundos. As duas recusas de boot que dependiam de configuracao estavam
cobertas: `configuracoes_ia` aponta `claude-sonnet-5` nos tres tipos, e o modelo
**tem** preco.

**O que mudou no `.env` da VM:** `CONFIA_EM_PROXY=1` (o M3 recusaria o boot sem
ela) e `IA_PRECOS_USD` com o sonnet em **3/15**, corrigindo os 33% a menos que o
teto do OPS-1 vinha contando desde 01/09. Cache derivado em 0,3 / 3,75.

**A prova de que a versao trocou e o campo que ANTES faltava:** o `/ready`
passou a responder `{"pronto":true,"banco":"ok","redis":"ok","worker":"ok",
"esquema":"ok"}`. A ausencia do `esquema` identificou o `master` em 04/09; a
presenca dele com `ok` prova as duas metades de uma vez — codigo do `rc-31-08` e
banco na migracao dele. O sha256 do `app.js` **servido** passou a bater com
`rc-31-08` e deixou de bater com `master`.

**A Fase 2 PASSOU no mesmo dia, na segunda tentativa.** A primeira falhou por
**configuracao**: a chave da Anthropic era de ORGANIZACAO e nao de workspace, e
a API recusou com 400 (*"not scoped to a workspace"*). Corrigido trocando a
chave — sem tocar em codigo, porque `ia.py:690` constroi
`anthropic.Anthropic()` sem headers e nao ha suporte a `anthropic-workspace-id`
em `app/`; passar o header exigiria variavel nova, que sem entrar no
`.env.example` deixa a CI vermelha pelo OPS-6. **Aquela falha provou duas
garantias deste release em producao:** a causa chegou **na tela com o detalhe
tecnico** (OBS-1) e a revisao terminou em **`Falha`**, nao em "Concluido Parcial
com zero apontamentos". Custo zero — o 400 veio antes de qualquer token.
A segunda tentativa concluiu com 3 apontamentos e **as duas camadas acharam
sozinhas**: a IA pegou a concordancia plantada (`Os prazo` -> `Os prazos`) e o
ORT-1 pegou o trema declarando *"verificacao deterministica (nao veio da IA)"*.

**Sobreposicao de ancoras no primeiro uso real — e o sistema JA a trata.** O
trema foi apontado duas vezes: pelo ORT-1 (a palavra) e pela IA (a frase inteira
que a contem), ancoras aninhadas. **Aceitar as duas nao quebra nada:**
`ancoragem.separar_sobrepostos` e chamada em `pacote.py:245`, detecta a colisao
de intervalos, aplica o PRIMEIRO na ordem recebida e devolve o outro com a
explicacao *"outro ajuste aprovado altera o mesmo trecho... escolha um dos dois
e rejeite o outro"*; e `ordenar_para_aplicacao` aplica de TRAS PARA FRENTE, para
uma edicao nao deslocar as ancoras seguintes. O `testar_aplicacao` cobre as duas
(89 verificacoes, verdes em 06/09).

**Correcao de uma afirmacao minha:** eu disse ao responsavel que este cenario
estava "NAO testado" citando a v4.7. O texto de la e mais estreito e estava
certo: *"o `testar_aplicacao` §9 cobre ancora duplicada no nivel da funcao;
falta o caminho ponta a ponta"*. Ou seja, faltava o E2E, nao o mecanismo — e a
diferenca importa, porque a minha versao fazia parecer que o revisor podia
corromper o arquivo do cliente clicando em "Aceitar selecionados", o que e
falso.

**A lacuna do E2E foi FECHADA no mesmo dia** (§14 do `testar_e2e`, 15
verificacoes, custo zero): duble devolve dois achados aninhados, o revisor
aceita os dois, e o teste exige um aplicado, um recusado COM a explicacao
acionavel, o arquivo igual a **exatamente um** dos dois desfechos (nunca uma
mistura), os tempos do `.srt` intactos e a tela consumindo `resumo.motivos`.
`testar_e2e` 259 -> **274**. **E a mutacao ensinou mais que o verde:**
desligando `separar_sobrepostos`, as asercoes sobre o CONTEUDO continuaram
verdes — a ordenacao de tras para frente e a checagem de divergencia ja
protegem os bytes sozinhas —, e a vermelha foi so a da mensagem. A
integridade tem duas guardas independentes; o que a separacao acrescenta e a
EXPLICACAO.

**A Fase 3 foi EXECUTADA em 06/09, com IA real e material real de cliente** — em
banco descartavel, nao no servidor, porque criar projeto em producao exige
sessao Admin e a senha nao estava na sessao. Banco de dev e `.env` intocados
(sha identico antes e depois). Roteiro de 115 slides: **Concluido**, 69
apontamentos da IA -> 146 ocorrencias, 39 auto-aplicaveis, **35 aplicados em 31
arquivos**, zip integro. A fusao de runs rodou na aplicacao com **967 fusoes**,
o mesmo numero que a medicao offline previu.

**Custo real US$ 2,32 contra os US$ 0,61 que eu estimei — 4x baixo.** Errei a
SAIDA (previ ~18 mil tokens por passada, vieram 114 mil no total): justificativa
longa x 69 apontamentos x 2 passadas. A regua para orcar roteiro e **~US$ 2,3
por modulo de ~115 slides**.

**A sobreposicao de ancoras deixou de ser hipotese: 4 de 39 (10%)** foram
recusados por ela, com a mensagem *"escolha um dos dois e rejeite o outro"* — a
mesma que o §14 do `testar_e2e` passou a exigir horas antes. Vence o ajuste
ESTREITO, entao a melhoria extra do amplo se perde.

**E o achado que so a conferencia a mao pega: `tecnes` -> `tecniques` foi
GRAVADO no arquivo do cliente** com `objetivo=true`. E giria trocada por giria, e
qual e a certa e julgamento, nao ortografia. O veto do ORT-2 nao pega por
construcao — ele rebaixa a correcao da IA quando a palavra ORIGINAL esta no
VERO, e aqui nenhuma das duas esta. Candidato: estender o veto ao caso simetrico
(sugestao de Ortografia fora do dicionario perde a auto-aplicacao). **Nao
implementado a tres dias do lancamento**, de proposito.

**Fato operacional:** a triagem em lote aceitou ZERO dos 39 — *"39 bloqueado(s)
pela politica de aplicacao"*. Esta certo (APL-1), e significa que **"Aceitar
selecionados" nao aceita categoria editorial em massa**; o revisor decide item a
item. Quem nao souber vai achar que o botao quebrou.

**Fica pendente e depende do responsavel:** repetir a Fase 3 no servidor (a
revisao real de curso,
~US$ 1 a 2, com conferencia a mao do arquivo entregue — e o caminho que
exercita a fusao de runs do `ooxml.py`, que reescreve o arquivo do cliente) e a
Fase 4 (agendamentos, contas nomeadas). **O `master` continua sem uma linha
deste ciclo** — levar um ao outro segue em aberto.

## O servidor existe, o acesso funciona — e ate 06/09 o que estava no ar era o `master` (✅ 2026-09-04)

O Kinder liberou SSH e a senha do sistema, e a rodada foi **conferir entrando**
em vez de ler a mensagem. **Zero IA paga, zero segredo lido, zero escrita na
VM** (so os arquivos deste registro). Decisoes na
[v4.9](docs/requisitos/REQUISITOS-v4.9.md); o runbook, a ordem de subir e a
matriz de acesso em
[ESTADO-DO-SERVIDOR-04-09.md](docs/tecnico/ESTADO-DO-SERVIDOR-04-09.md).

**Funciona, as duas metades.** Entrei na VM pelo tunel IAP como `igor`
(`google-sudoers`), com `revvo-api` e `revvo-worker` `active`; Caddy termina TLS
e o uvicorn sobe com `--proxy-headers --forwarded-allow-ips=127.0.0.1`, entao o
rate limit do login ve o IP real. `/health` 200 e `/ready` verde nas tres
dependencias; `/docs` e `/openapi.json` dao 404 (`APP_ENV=homolog`, M19 ativo).
As contas confirmam a explicacao dele: `igor@revvo.com.br` **inativa**,
`igor.magalhaes@revvo.com.br` **ativa e AdminGlobal**, 11 respostas 401 e
**nenhuma 429** no log. A senha veio em separado e **nao foi testada** — as
tentativas de adivinhacao gastariam o orcamento de rate limit dele.

**Duas correcoes nas instrucoes dele:** `~/.ssh/id_ed25519` **nao existe** aqui
(a chave registrada e a `~/.ssh/gcp_ed25519`, conferida contra o metadata), e a
chave esta no metadata do **PROJETO**, nao da instancia — um grau mais largo que
o descrito, porque vale para toda VM daquele projeto, inclusive as futuras.

**O achado que muda a leitura do resto: o que esta no ar e `master` @ `e265bd1`,
28 commits atras do `rc-31-08`.** Provado por tres caminhos — sha256 do `app.js`
e do `index.html` **servidos** batendo byte a byte com `master`, `git rev-parse
HEAD` na VM, e o head do banco igual ao head do codigo no ar (`2f9513b8ad2c`).
**A pista veio por AUSENCIA:** o `/ready` respondeu sem o campo `esquema`, e o
`prontidao.py` do `rc-31-08` poe esse campo no corpo sempre — num sistema que
declara o que verificou, o campo que nao veio identifica a versao, e foi mais
rapido que perguntar. Consequencias: **o `alembic upgrade head` que ele
prescreveu e no-op** (banco e codigo no mesmo head, e as seis migracoes so ficam
pendentes quando o deploy virar `rc-31-08` — a branch ja esta fetchada na VM);
**nao esta no ar** nada do release candidate nem da auditoria de 01/09 (P0.5,
P0.1, P0.2, P0.4, A6, A3, EST-1, EST-2, P1.3, M5, M1, M3); e **a revisao dupla
ESTA no ar**, porque `2f9513b8ad2c` e a migracao `passadas_json` e
`IA_PASSADAS_TEXTO` ausente = 2 pela assimetria do MOD-1 — o sistema publicado
ja cobra o dobro por revisao.

**E o deploy do `rc-31-08` NAO SOBE como o `.env` esta.** O M3 fez
`CONFIA_EM_PROXY` condicao de boot fora de dev (ausencia recusa,
`app/core/ambiente.py:268`) e ela nao esta definida. Trocar a branch e
reiniciar derruba o que hoje funciona, e a recusa esta correta. Segunda vez que
uma guarda escrita para proteger producao viraria a interrupcao da estreia se
ninguem a lesse antes — a primeira foi a §5b prevendo a limpeza quebrando por
migracao pendente, que aconteceu em 03/09.

**Dois achados fora da mensagem dele:** **nada esta agendado na VM** (nenhum
timer nem cron para limpeza, backup ou reconciliador — so o `dpkg-db-backup` do
Debian), e com `RETENCAO_RELATORIO_HORAS=24` quem cumpre a retencao e o
`limpeza.py`, que nao roda: a promessa de 24 h esta **escrita e nao executada**
(latente em 04/09, porque `uploads` esta vazio). E o **`IA_PRECOS_USD` do
servidor ainda esta em 2/10** — 33% abaixo do real desde 01/09, composto com a
revisao dupla. Duas coisas nasceram **certas** lá e vale registrar: a
persistencia do Redis esta ligada (`aof_enabled:1`) e o IP externo e
**reservado**, entao reboot nao troca a URL nem o certificado.

**O banco divergiu da decisao da §6:** e **PostgreSQL 16 na propria VM**, nao
Cloud SQL. Ninguem errou — foi escolha de provisionamento que ninguem
registrou. O que ela troca e o backup: **nao existe nenhum** (`/var/backups` tem
so o `alternatives.tar` do Debian, sem dump e sem tarefa que produza um).

**A matriz de acesso, medida por `testIamPermissions` e nao suposta: soberano
dentro da VM, somente leitura no GCP.** De vinte permissoes testadas, **uma**
concedida (`compute.instances.get`). Tudo que o proximo passo exige acontece
dentro da VM com `sudo`; o que exige o Kinder e chave no metadata, snapshot de
disco, firewall, **ler a politica de IAM** (ou seja, nao da para auditar quem
tem acesso), habilitar API e o faturamento (conta pessoal dele). No GitHub:
`push` sim, `admin` nao. E **o projeto nao pertence a organizacao nenhuma**
(`parent` vazio), o que confirma o diagnostico dele sobre o OS Login palavra por
palavra.

**O acesso NAO e bloqueio para produzir, e isso foi testado ponta a ponta** (a
pergunta do responsavel: *"consigo construir ou atualizar o projeto e ja vai pro
ar? Criar logins?"*). Sim, sozinho: o `git push` alimenta os dois espelhos, **a
VM busca o codigo por conta propria** (ela buscou o commit `9dffe10` ao vivo,
com a chave `/opt/revvo/.ssh/id_ed25519` — o home do `revvo` e `/opt/revvo`, nao
`/home/revvo`), o `sudo` e irrestrito, o PyPI responde para dependencia nova, e
a tela servida chama `/api/v1/admin/usuarios|clientes|projetos` com a conta
AdminGlobal. **Nao existe script de deploy** — o ciclo e manual e esta no
runbook. O que falta nao e acesso: e que **no ar esta o codigo velho**, nao ha
backup em nenhuma camada (nem Cloud SQL, nem agenda de snapshot, nem snapshot
criado) e **nunca rodou uma revisao real naquela maquina**.

**Data de lancamento movida para quarta, 09/09 de manha** (decisao do
responsavel em 04/09). A ordem acordada, o estado de cada passo da §3 do piloto
e o item que exigia autorizacao em 04/09 (a **revisao paga na VM** — os 18 commits
que tocam codigo nunca viram IA real, inclusive a fusao de runs que reescreve o
arquivo do cliente) estao na §3b do
[ESTADO-DO-SERVIDOR-04-09.md](docs/tecnico/ESTADO-DO-SERVIDOR-04-09.md).
**O pedido ao Kinder foi enviado em 04/09** (backup/snapshot, `roles/owner` ou
`instanceAdmin`+`securityReviewer`, a migracao para a organizacao, e dois
combinados operacionais); sem resposta ainda. **O deploy do `rc-31-08` NAO foi
feito nesta sessao, de proposito:** e mudanca em producao e o responsavel saiu
para outra sessao.

**A inversao que responde "dependemos dele?":** o acesso do responsavel e
revogavel pelo Kinder em **tres** pontos (metadata, firewall, IAM) e ele nao
pode restaurar nenhum; o acesso do Kinder **nao** e revogavel pelo responsavel —
`felipekinder` esta em `google-sudoers` e o `google-guest-agent` (`active`,
`enabled`) **reescreve** o `authorized_keys` a partir do metadata, onde a conta
nao escreve. Os dois tem root na maquina que vai guardar material de cliente e
so um pode desligar o outro. **"Acesso liberado" nao e "acesso soberano"**, e a
saida e a que ele mesmo ofereceu: mover o projeto para a organizacao da Revvo.

## A auditoria de 01/09 e as duas rodadas que sairam dela (✅ 2026-09-01)

Auditoria completa pedida pelo responsavel **sem tocar em nada** (`git status`
identico antes e depois), seguida de duas rodadas de correcao autorizadas por
ele. **Zero IA paga, zero segredo lido, `.env` e `scorm_review.db` intocados.**
Branch **`rc-31-08`**; `master` continua sem uma linha deste ciclo.
**31 mutacoes, 30 acusadas** — a que passou verde virou correcao do teste.

**C1 — ninguem conseguia enviar arquivo, e o console estava limpo.**
`app.js:1681` chamava `selecionarAba`, funcao que **nao existe** (o nome real e
`selecionarTipoEntrada`). O `ReferenceError` matava `iniciarApp()` inteiro:
sem abas, sem `accept` no campo, sem Cadastro, sem painel de custo. E o console
tambem ficava vazio, porque o `catch` do login engolia. **O responsavel
contestou o achado** — *"eu testei e enviei"* — e a reconferencia deu razao aos
dois: o defeito e real no `app.js` de hoje e **nao alcanca** o `master`, nem
teste feito antes de 28/08 18:31, nem aba ja carregada, nem chamada direta a
API. Afirmacao corrigida no lugar em vez de defendida.

- **P0.1 — `categorias_ativas = []` significava "todas".** A lista vazia
  atravessava tres camadas sendo perdida: `criterios.py` (`if valor:`), o
  `app.js` (so mandava se houvesse marcada) e os filtros do worker
  (`if ativas:`). Quem desmarcasse tudo pagava revisao completa achando que
  tinha desligado a analise. Agora sao **tres estados** (ausente = todas,
  `[]` = nenhuma, lista = as marcadas) do formulario ate a cobertura, e a
  chamada paga **nao acontece** quando o projeto nao tem categoria de IA.
- **P0.2 — "Concluido" com a analise visual falhada.** O `parcial` so existia
  para texto: telas ou parecer podiam morrer e a revisao terminava
  `Concluido`. Nasce `app/services/escopos.py` (seis desfechos) e a coluna
  `escopos_json` (migracao `7c4e1b98d5a2`): cada escopo PEDIDO declara como
  terminou, e qualquer um que nao entregou puxa a revisao para
  `Concluido Parcial`.
- **P0.3 — a aplicacao nao sabia se o banco estava na migracao dela.**
  `app/core/esquema.py`, **somente leitura** (nao importa `alembic.command`
  de proposito: detectar nao pode virar migrar sozinho). Fora de dev o
  `/ready` bloqueia; em dev registra ERRO e deixa passar.
- **P0.4 — a trilha de 180 dias COPIAVA conteudo do curso.** O detalhe de
  `apontamento.editar` guardava o texto da sugestao — material de cliente
  sobrevivendo tres vezes a retencao de 24 h. Agora grava so
  `chars_ia`/`chars_revisor`: **comprimento e nao hash**, porque hash de frase
  curta se quebra por forca bruta.
- **A6 — o teto de gasto era cego a preco e a modelo.** Eram tres constantes
  em DOLAR medidas contra o Sonnet a 2/10. Agora o perfil e em TOKEN e o preco
  sai da tabela: 2/10 -> **US$ 9,62**, 3/15 -> **US$ 14,43**, Opus ->
  **US$ 24,05**; modelo sem preco devolve **NAO ESTIMAVEL**, nunca zero.
- **A3 — `=` no comeco de uma sugestao virava FORMULA no XLSX.** O openpyxl
  detecta pelo prefixo. `escrever_texto` forca `data_type='s'`; o texto **nao**
  e sanitizado, so o tipo da celula muda.
- **EST-2 — login que falha passou a existir.** `origem_ip` e `requisicao_id`
  na trilha, acao `login.falha`. A resposta HTTP continua **identica** nas tres
  recusas; o motivo fica so do lado de dentro. A senha nunca e gravada.
- **M5 — a limpeza apagava revisao em voo.** Expirada em estado nao-terminal
  agora e ADIADA e contada no estado; o ciclo seguinte a apaga.
- **M1 — um bloco que falhava sumia com a secao Cadastro inteira.** Uma
  chamada decide "e admin?"; as outras nove em `allSettled`.
- **M3 — `CONFIA_EM_PROXY` virou condicao de boot** fora de dev, com a
  consequencia na mensagem (sem `--proxy-headers` o rate limit do login
  colapsa num balde unico para o mundo inteiro).

**A segunda rodada (a lista que eu propus, com o que depende do responsavel
deixado para ele):**

- **M2 — a lista de scripts da cobertura era mantida A MAO, e divergia pela
  SEGUNDA vez.** `testar_marcacao` e `testar_ooxml` estavam na CI e fora da
  medicao — o segundo e o que reescreve o XML do arquivo do cliente, e o piso
  estava sendo avaliado sem o unico script que o exercita. O comentario de
  2026-08-06 previa: *"desta vez o modulo faltante ja tinha cobertura por
  outro caminho; na proxima pode nao ter"*. Agora a lista **sai do YAML da
  CI**; o que resta neste arquivo e a lista de EXCLUSOES, cada uma com o
  motivo. 36 -> **43 scripts**, cobertura 84,7% -> **86,6%**, e o numero subiu
  porque a lista parou de divergir, nao porque alguem escreveu teste novo.
- **M8 — os pisos por modulo foram de 3 para 10**, ~6 pontos abaixo do medido
  cada (piso colado no medido fica vermelho no primeiro refactor legitimo).
  Piso global 75% -> **80%**.
- **M4 — o lease do P0.5 nao cobria a APLICACAO.** A guarda do M14 fecha
  redelivery de tarefa ja concluida e nao fecha duas invocacoes VIVAS: com
  `acks_late` a reentrega chega enquanto a primeira roda, as duas acham
  `GERANDO_PACOTE` (que a guarda permite de proposito) e as duas limpam a
  MESMA pasta `aplicar_<id>`. Aqui ninguem paga IA dobrada — o que se corrompe
  e o pacote que o cliente vai baixar.
- **M6 — o reconciliador do M15 nao tinha gatilho proprio.** So a rota
  `/status` o acionava, ou seja, alguem com a tela aberta; quem fecha a aba e
  justamente quem precisa. Entrou no Agendador **de 15 em 15 min** e nao
  diario — diario chegaria depois do watchdog de 45 min, que e quando a
  revisao ja morreu. Nasce em modo relatorio como a limpeza, **e a assimetria
  esta escrita**: o relatorio da limpeza e gratuito, o daqui custa uma revisao
  paga de novo a cada orfa nao recuperada.
- **EST-1 — sessao revogavel.** Ate 01/09 a UNICA alavanca contra token vazado
  era desativar a conta, que derruba a pessoa junto com o atacante; trocar a
  senha nao derrubava nada, e a docstring do endpoint dizia isso desde 27/08.
  **O desenho mudou em relacao a proposta registrada**, e a diferenca decide:
  a proposta era `token_versao` + claim `tv`, que exigiria a renovacao **reler
  o banco** — e esquecer isso seria a implementacao parcial que a propria
  proposta chamava de "pior que nenhuma". Ficou um INSTANTE comparado com o
  `sli` que o token **ja carrega**: a renovacao preserva o `sli`, entao o token
  renovado ja nasce revogado e **nao ha o que esquecer**. Migracao
  `4e2a71c3f905`; gatilhos na troca da propria senha (corte no proprio `sli`,
  comparacao estrita — a sessao de quem trocou SOBREVIVE), na redefinicao pelo
  Admin, e no endpoint `POST /admin/usuarios/{id}/revogar-sessoes` com botao na
  tela. Revogar UM token especifico segue inexistente em 2026-09-01, por decisao.

**A terceira rodada (o que nao dependia do responsavel nem de credito):**

- **EST-3 — o teto do baixador limitava o RETIDO, nao o RECEBIDO.**
  `cliente.get()` virou `cliente.stream()`, com o laco de redirecionamento
  reescrito em volta. E o **DNS rebinding** fechou junto: `_conferir_endereco`
  passou a DEVOLVER o IP validado e a conexao vai NELE, com `Host` e
  `sni_hostname` preservados — nao ha segunda resolucao porque nao ha nome
  para resolver. A prova do fluxo e por **contagem na origem** (o servidor de
  mentira conta quantos blocos produziu: 512 com `get`, 16 com `stream`);
  contar do lado de ca nao distinguiria.
- **A11Y-1 fechado** — o painel de Cadastro rolava de lado a 320 px desde que
  foi escrito (448 px medidos). A causa era `min-width:auto` em item de flex e
  de grid, em cinco lugares. **O diagnostico teve de ser consertado antes da
  tela:** listar quem passa do viewport lista o painel inteiro; a medida util e
  `scrollWidth > clientWidth`, com filtro para `.apenas-leitor`, que transborda
  a si mesmo por construcao. O `[ACHADO]` virou asercao.
- **M9 parcial** — as duas linhas do `psycopg` entraram no `requirements.lock`
  a mao; instalar por ele dava PostgreSQL inexistente. A regeneracao por venv
  limpo continua pendente, e o motivo esta no arquivo: `freeze` novo mudaria
  varias versoes e invalidaria a serie de baselines de medicao.

- **TST-6 — as acoes da CI declaravam Node 20**, que a GitHub esta
  aposentando. Estava adiado DE PROPOSITO ate a semana da estreia (a CI e o
  instrumento em que se confia quando tudo o mais muda); a estreia passou e o
  adiamento venceu. `checkout` e `setup-python` em **v7**.
- **A auditoria nao existia em disco.** Ela foi entregue na conversa, e a v4.8
  chegou a citar *"a §23 do relatorio de auditoria de 01/09"* — documento que
  nunca existiu. Referencia a documento inexistente nao quebra nada: o texto
  continua legivel e so quem procura descobre. Nasce
  [AUDITORIA-01-09.md](docs/tecnico/AUDITORIA-01-09.md) com os 34 achados e o
  estado de cada um; a §16 da AUDITORIA-TECNICA registra o que ele move nos
  achados velhos (**T.3 fechou**; **I.2 VOLTOU** pelo procedimento de backup,
  de copia MANUAL antes de editar — a afirmacao de que o
  `backup.py` copiava o `.env` era FALSA e foi corrigida em 02/09).

**Quatro licoes de metodo:** (1) **o teste do botao do EST-1 era teatro** —
`"derrubar sess" in js` passa VERDE com o botao criado e nunca anexado ao DOM,
que e a forma exata do "capacidade sem consumidor" que ele existia para
impedir; agora exige criado **e** anexado. (2) **`testar_admin` afirmava um elo
por PROXIMIDADE no fonte** (900 caracteres entre duas linhas) e ficou vermelho
num refactor legitimo — asercao que quebra sem defeito ensina a desligar
verificacao. (3) **o `testar_postgres` recusou um valor de enum que eu inventei
ao transcrever** para a migracao; no Postgres aquele caminho substitui o CHECK
inteiro, entao teria removido um valor valido em producao. (4) **a primeira
versao da §10 do `testar_auth` era flake por construcao** — fazia login de
verdade e dormia entre um e outro, e o `sli` e epoch INTEIRO enquanto o corte
tem microssegundos; virou relogio controlado por `inicio_sessao` explicito.

**Fica aberto e e do responsavel:** as **6 copias de `.env` em `backups/`** com
`SECRET_KEY`, Anthropic e Gemini **vigentes** (o item mais grave em aberto); o
`IA_PRECOS_USD` ainda em 2/10 quando a tabela virou 3/15 em 01/09; **seis
migracoes pendentes** no banco real — as tres do release de 31/08 mais as
tres deste ciclo (`7c4e1b98d5a2`, `3b9f0c15ae47`, `4e2a71c3f905`);
procedimento na §5b do `PEDIDO-DE-INFRAESTRUTURA`;
`CONFIA_EM_PROXY` no `.env` do servidor; e levar `rc-31-08` para `master`.
**Atualizacao de 04/09, medida no servidor** (ver a secao do topo): as seis
migracoes **nao** estao pendentes na VM — banco e codigo estao os dois em
`2f9513b8ad2c`, porque **o que esta publicado e o `master`**; elas passam a ser
pendentes no momento do deploy do `rc-31-08`. O `CONFIA_EM_PROXY` continua
ausente no `.env` do servidor, e agora com consequencia dura: **o boot do
`rc-31-08` sera RECUSADO** enquanto ela nao for definida.
Continuam na fila: **EST-3** (streaming de verdade no baixador + DNS
rebinding), **EST-4** (o corpus da extracao segue descartado) e **B1**
(passlib/bcrypt, que exige mexer em dependencia).

**03/09 — o agendamento tinha DUAS causas, e uma afirmacao minha de 02/09 era
falsa.** O backup **esta** rodando: ha copia externa verificada de 02/09 em
`D:\backups-revvo`, e o log registra 16/08, 21/08, 27/08 e 02/09 — a frase
*"a ultima copia automatica e de 27/08"* era falsa, e falsa para o lado
alarmante. O que e doente e a PERIODICIDADE: quatro execucoes em dezoito dias,
duas fora do horario. Causa: `schtasks /Create` nao tem flag de energia, entao
as tarefas nasceram com `DisallowStartIfOnBatteries` ligado — nesta maquina de
bateria o Windows RECUSA a tarefa das 03:00, devolvendo `0x800710E0` (*"o
operador ou administrador recusou a solicitacao"*), frase que nao menciona
bateria e por isso nao leva ninguem a procurar ali. Corrigido nas duas tarefas
e no `scripts/agendar.py` (mais `StartWhenAvailable`, senao a execucao perdida
nunca e recuperada); 2 mutacoes, 2 acusadas, uma delas o ELO — sem ela a funcao
existiria correta e o `main` nunca a chamaria. **A limpeza e outro defeito e e
pior:** ela roda e QUEBRA com `no such column: revisoes_scorm.visual_json`
(coluna de `ce26106a03a9`, uma das seis migracoes pendentes) — o cenario que a
§5b previu por escrito, acontecendo num script agendado. **E isso muda a ordem
de trabalho:** as 9 revisoes expiradas nao sobreviveram por protecao, e sim
porque a limpeza esta quebrada; migrar o banco a destrava e ela as apaga na
primeira execucao, entao a decisao sobre elas vem ANTES do `upgrade head`.
A tarefa do reconciliador (M6) **nunca havia sido criada** aqui — existiam
duas das tres; criada em 03/09 em modo REAL, com `--limpeza-aplicar` junto
porque `schtasks /F` recria as tres e `--aplicar` sozinho devolveria a
limpeza ao modo relatorio, desligando em silencio o modo apaga autorizado
em 16/08. **E o A5 fechou junto:** o `RESUMO-E-CUSTOS.pdf` — o material que
SAI da casa — estava de 05/08 e dizia *"o passo 4 gasta uma vez por
revisao"*, metade do custo real desde a revisao dupla de 28/08; regerado e
conferido por extracao de texto, com o contraste provado (o antigo nao tem
`3/15`, `dupla` nem `duas passadas`; o novo tem os tres). **E os "dois PDFs
sujos" que apareciam no `git status` desde 28/08 tem explicacao:** regerar
o `COMPARATIVO` e o `PEDIDO-INFRA-KINDER` produz bytes diferentes com TEXTO
IDENTICO (mesmo sha do texto extraido) — e churn de timestamp interno, nao
conteudo, e por isso os dois foram RESTAURADOS em vez de commitados. A licao: **tarefa agendada nao e tarefa executada**, e a
§11 do `verificar.py` conferia a existencia, que nao e a mesma pergunta.

Numeros: `testar_auth` 111 -> **128**, `testar_admin` 212 -> **227**,
`testar_e2e` 233 -> **259**, `testar_ambiente` 35 -> **75**, `testar_baixador`
37 -> **66**, `testar_cobertura` 58 -> **85**, `testar_custos` 72 -> **80**,
`testar_operacao` 48 -> **61**, `testar_gabarito` 82 -> **90**,
`testar_limpeza` 42 -> **48**, `testar_edicao` 24 -> **32**, `testar_regras`
84 -> **89**. **43 scripts, 2.882 verificacoes numeradas, zero vermelhos**
(a lista sai da CI desde o M2; os 2.684 do ciclo anterior somavam 41 scripts e
nao sao comparaveis). Cobertura **86,6%** (piso 80%), 10 pisos por modulo.

## O release candidate de 31/08: sete P0, quatro P1, e o achado mais grave num documento (✅ 2026-08-28)

Ciclo pedido pelo responsável e registrado verbatim no
[PEDIDO-RELEASE-CANDIDATE-31-08.md](docs/tecnico/PEDIDO-RELEASE-CANDIDATE-31-08.md),
com análise prévia contra o código (a
[ANALISE](docs/tecnico/ANALISE-DO-PEDIDO-RELEASE-31-08.md) confirmou os sete
diagnósticos e achou dois **subestimados**). Branch **`rc-31-08`**, HEAD
`67a1805`; **`master` continua em `e265bd1` e não tem uma linha de código deste
ciclo** — o deploy sai de lá, então alguém precisa levar um ao outro antes de
segunda. **Zero IA paga, zero segredo acessado, `scorm_review.db` byte a byte
intocado. 77 mutações no ciclo, 77 acusadas.** Decisões na
[v4.7](docs/requisitos/REQUISITOS-v4.7.md); entrega dos 18 itens no
[relatório](docs/tecnico/RELATORIO-RELEASE-CANDIDATE-31-08.md); como operar a
primeira semana no [piloto](docs/produto/PILOTO-CONTROLADO-31-08.md).

**Veredito: GO apenas para piloto controlado.** E a frase que eu escrevi
primeiro — *"não há revogação de sessão"* — estava **incompleta**, de um jeito
que fazia o risco parecer maior: **desativar o usuário tem efeito imediato**
(`dependencies.py:98` relê o `Usuario` do banco a cada requisição e checa
`is_active`; JWT válido passa a devolver 403). Com token de 60 min, o pior caso
de vazamento é 60 min — ou zero, desativando a conta. O que **não** existe é
invalidar um token específico. **A alavanca existe; falta saber que precisa
puxá-la** — e é isso que o grupo pequeno compra: detecção, não mecanismo.

- **P0.5 — a única guarda era `if status`, uma LEITURA.** Duas entregas
  concorrentes passavam e as duas pagavam IA. **O custo dobrado é a parte
  visível e não é a cara:** as duas usam a MESMA pasta `extract_<id>`, e o
  `finally` de qualquer uma faz `rmtree` no material da outra — deixar a
  segunda "só gastar dinheiro" seria o desfecho BOM. Nasce
  `app/services/execucao.py`: **LEASE, não cadeado** (cadeado sem prazo troca
  "custo dobrado" por "revisão presa para sempre", que o pedido proíbe pelo
  nome). **O prazo NÃO é renovado, e isso dispensou thread, sessão por batida e
  contabilidade nova:** o hard do M16 (3 h 10) mata a tarefa ANTES de o lease
  vencer (4 h), então lease expirado significa que quem o tomou morreu — sem
  depender de heartbeat nem de Redis. A invariante `hard < TTL <= visibility`
  está travada em teste, junto dos números do M16. **O lease não toca em
  `status`** de propósito: revisão cancelada chega ao worker em `Falha`, e
  `Falha -> Extraindo` é a regressão que o M17 proíbe. Migração
  `a71f4d2c9e83`, testada em SQLite descartável (upgrade/downgrade/upgrade) e
  contra **PostgreSQL 16 real** — onde o lease compara `timestamptz` com
  datetime aware e decide por `rowcount`, as duas semânticas que mudam entre
  motores. **Limite declarado:** no pool `solo` os time limits são inertes, e
  uma tarefa pendurada pode passar das 4 h; risco nulo com um processo, escrito
  no módulo em vez de omitido. A prova exigiu **abrir a janela** (a vencedora
  fica presa no provedor até a perdedora terminar) — sem isso a asserção sobre
  a pasta não distinguiria "não apagou" de "apagou depois".
- **P0.7 — quatro cenários, um defeito real e TRÊS defeitos meus.** SCORM/HTML
  (o formato original, que o E2E não atravessava), cancelamento, original
  ausente e autorização entre projetos. **O defeito real:** a aplicação
  levantava `ErroProcessamento` com a frase acionável *"envie o material
  novamente"* e ela caía no `except Exception`, virando *"Falha inesperada"* —
  a família de 2026-08-01, a forma do OBS-1, num caminho que acontece de
  verdade (retenção de 24 h, triagem no dia seguinte). **Os três meus, todos
  "verde por motivo errado", dois só visíveis por mutação:** a seção de
  cancelamento afirmava testar o banco e era salva pelo **Redis desta
  máquina** (desligar `_terminal_no_banco` deixava tudo verde); a de
  autorização usava rotas **inexistentes** (`/download`, `/relatorio`), e 404
  de rota não é 404 de permissão; e `/pacote` continuava verde com a
  autorização removida porque recusava por *recurso* inexistente — a revisão
  alheia ganhou um `.zip` de verdade e a `/captura` **saiu da lista**,
  declarada como não coberta. **Ficam de fora, registrados como NÃO feitos:**
  conflito de âncoras e conteúdo divergente.
- **P1.3 — o número que eu escrevi "com folga" recusaria todo PPTX.** Medido
  com DEFLATE real: bomba **1.028:1**, XML repetitivo (o miolo de PPTX/DOCX)
  **396:1**, CSS 74:1. Meu limite de 200:1 barraria pacote legítimo com uma
  frase sobre bomba de descompactação — o defeito oposto e mais caro. Ficou
  800:1, **com a margem estreita declarada**: a razão não é a defesa
  principal, é recusa barata do caso grosseiro. **Segundo defeito meu:** o piso
  estava na coluna **comprimida**, que é justamente a que a bomba tem pequena —
  a checagem era pulada no único caso que existe para pegar.
- **P1.1 — a homônima que escondia a função sem chamador.**
  `auditoria.limpar_expirados` (180 dias) tinha zero chamadores, e havia uma
  **homônima em `scripts/limpeza.py`** que era chamada: procurar pelo nome
  levava a concluir que a retenção rodava. Renomeada para
  `limpar_revisoes_expiradas`. O teste prova o **elo** chamando o `main`, e
  carrega uma **testemunha que é condição de segurança** — `main()` abre sessão
  no banco REAL, e chamá-lo sem substituir isso apagaria auditoria de verdade.
- **P1.2 — o teto era mensal, e mensal só age depois.** Ele não impede que UMA
  revisão consuma o mês (aí bloqueia a segunda, tarde demais), e com a revisão
  dupla o pior caso por revisão **dobrou** sem ninguém mexer em configuração.
  `pior_caso_por_revisao()` deriva o teto dos limites configurados;
  `configuracao_absurda()` compara com o mensal e o M19 recusa o boot fora de
  dev. **Sem teto mensal a checagem fica calada** em vez de inventar orçamento.
- **P1.4 — o achado mais grave do ciclo não estava no código.** O
  `PEDIDO-DE-INFRAESTRUTURA.md` manda, **em segunda pessoa para quem provisiona
  a VM**, fixar `CELERY_VISIBILITY_TIMEOUT` em 3 h e afirma `soft (2 h) < hard
  (2 h 10) < visibility (3 h)`. Os três subiram 1 h em 28/08: **seguido ao pé
  da letra hoje, aquele parágrafo põe o visibility ABAIXO do hard**. Corrigidas
  também quatro famílias nos documentos vivos — "execução dupla" como pendência
  nº 1 em três deles (entregue há uma semana), "45% … aceitar todos é um
  clique" em quatro, retenção de auditoria "✅ implementado" em três, e o
  `RESUMO-E-CUSTOS` (o material que SAI da casa) afirmando PPTX e análise
  visual sem ressalva de formato. Nasce o
  [CAPACIDADES-RELEASE-31-08.md](docs/produto/CAPACIDADES-RELEASE-31-08.md).

**Cinco lições de método:** (1) **mutação separa teste de teatro, e três dos
meus eram teatro** — a asserção passava por motivo diferente do que a descrição
afirmava, e nenhum apareceria numa releitura. (2) **Número escrito "com folga"
é chute**; medir custou dez linhas. (3) **A árvore tem arquivos CRLF e arquivos
LF** — alvo na convenção errada dá zero ocorrências, e *mutação que não se
aplica parece prova*; o arnês passou a detectar a quebra do arquivo. (4)
**Substring de linha indentada casa a linha mais funda** (âncora de 8 espaços
dentro da de 12). (5) **`git add <pasta>` é largo demais** — levou ao índice os
dois `.pdf` sujos que não eram meus; conferir o `status` DEPOIS do `add`.

**Fica aberto e é decisão do responsável:** nada deste ciclo rodou com IA real
(inclusive a barreira de massa e o lease, que decidem o que é ESCRITO no
arquivo do cliente); a revisão dupla segue sem medição do ganho; as **baselines
expiram entre 30/08 e 11/09**, a primeira no dia do lançamento; e **o código
está em `rc-31-08` enquanto o deploy sai de `master`**. Números:
`testar_e2e` 173 → **233**, `testar_falhas` 223 → **234**, `testar_custos`
58 → **72**, `testar_limpeza` 32 → **42**, `testar_postgres` 11 → **14**;
41 de 41 scripts verdes, **2.684 verificações** (contagem não comparável com os
2.027 anteriores — conjuntos de scripts diferentes, nenhum recontado).

## O gabarito do Santander: mandávamos pedaços de frase para a IA, e a revisão passou a ser dupla (✅ 2026-08-28)

Pedido do responsável, com um gabarito real em mãos (`Santander/3929 - Onboarding
Especialista B1/Ajustes`): *"Teve ajuste de texto sobreposto. Analise, pois o
sistema não pegou esses ajustes. Quero melhorar e treinar a revisão. Foi feita
uma revisão dupla? Já quero por padrão que seja feita uma revisão dupla. Usuário
nem terá opção de escolher."* **Zero chamada de IA paga. 21 mutações, 21
acusadas.** Decisões na [v4.6](docs/requisitos/REQUISITOS-v4.6.md).

**Não havia revisão dupla** — `_executar_lotes` chamava a IA uma vez por lote, e
a "execução dupla" da v2.4 nunca saiu do papel. Agora é o padrão do sistema.

- **O gabarito: 87 edições à mão em cima do NOSSO pacote** (provado que o
  `-revisado.pptx` deriva dele: contém as 62 escritas da #55). **85 eram
  `cliente` → `Cliente`** — 117 ocorrências no deck, **zero** deixadas em
  minúscula, regra incondicional. E o motivo de não pegarmos não foi a IA: **a
  #55 rodou no projeto 1, do "Cliente Demonstração"**, porque o Santander estava
  no cadastro (id 2) com **zero projetos e zero regras**. É a segunda metade do
  B1 da v4.5 em uso real — o semeador de DEV não é só senha publicada, é um
  catálogo falso que o trabalho real acaba usando. **Cadastrado nesta rodada**
  pelos endpoints reais com auditoria (projeto **6**, regra **50**), precedência
  conferida depois: a GOL continua vendo a regra DELA para o mesmo termo.
- **`Now Now`: escrevemos texto errado no pacote do cliente.** No slide 52 o
  parágrafo estava partido em dois runs de formatação IDÊNTICA (`sz="1200"`),
  diferindo só por `err="1"` — **a marca do corretor ortográfico do
  PowerPoint**, que não conhece "Now". A IA recebeu só o primeiro run
  (`…B1 e `), disse com razão que o trecho *termina de forma abrupta com a
  conjunção* — **falso positivo que a nossa fragmentação fabricou** —, a sugestão
  foi completada à mão para `…e Now` e gravada sobre o primeiro run. O segundo
  continuava com `Now`.
- **A causa raiz, medida:** a extração manda **um run `<a:t>` por fragmento**
  (a decisão contrária à que o `.srt` tomou por escrito na Fase 1). No deck:
  1.068 parágrafos → **1.360 fragmentos**, 256 pares de runs colados, e **45
  dos 135 apontamentos (33%) nasceram de pedaço de frase** — com **45% de
  rejeição contra 21%** dos fragmentos inteiros. **15 apontamentos eram
  exatamente palavras que o PowerPoint marcou com `err="1"`**
  (`carteirizados`, `geocarteirização`, `Superforms`, `Pronampe`, `Getpay`,
  `Finimp`) e **11 dos 15 foram rejeitados**: era o corretor do PowerPoint
  decidindo o que a nossa IA revisava fora de contexto.
- **`app/services/ooxml.py`** — funde runs vizinhos de formatação **byte a byte
  idêntica** depois de remover o que NÃO é formatação (`err`, `dirty`,
  `smtClean`, `w:rsid*`). Medido nos 84 slides: **1.360 → 1.202 runs** (−11,6%),
  35 slides alterados, **texto do parágrafo byte a byte idêntico**, XML válido,
  idempotente, **zero problemas**. **Recusa** fundir: separados por `<a:br/>` ou
  `<a:fld>` (colar linhas diferentes inventaria texto que ninguém vê), negrito /
  corpo / cor / **hiperlink** (45% dos pares reais são deste caso), e run com
  mais de um filho (no Word a ORDEM desenha o parágrafo). O `xml:space="preserve"`
  é propagado. **Reescreve o arquivo, e roda na extração do PACOTE — não na do
  texto.** Essa diferença decide a correção, e eu errei nela primeiro: a
  aplicação REEXTRAI o zip original numa pasta nova, então fundir só no caminho
  da revisão deslocaria toda âncora depois da primeira fusão, e a suíte ficava
  verde (1.926 verificações). Agora a idempotência é condição de correção, não
  elegância: reextrair e fundir de novo dá bytes IDÊNTICOS aos que a revisão
  ancorou, e a §4 do teste extrai o mesmo pacote duas vezes para provar isso.
  Alcança `ppt/slides/slideN.xml` e `word/document.xml` — inclusive o DOCX de
  tradução do Storyline, que também é `docx` (eu havia escrito o contrário
  antes de conferir): aquele extrator ancora pelo MESMO intervalo de bytes no
  mesmo arquivo, então a byte-identidade da reextração vale para ele igual.
  Notas de slide, cabeçalho e rodapé ficam fora — e também não são extraídos.
- **Revisão dupla (`IA_PASSADAS_TEXTO`, padrão 2)** — escolha do responsável
  entre três alternativas: **mesmo provedor 2x**, não dois provedores (a OpenAI
  é a única que, nas medições até 2026-08-17, produziu `objetivo_indevido`, e isso é ESCRITO no pacote). O ganho
  está medido na v3.6: **27% dos casos perdidos mudam entre execuções
  idênticas**. Une por **concordância EXATA** (categoria + trecho + sugestão) —
  colapsar por (categoria, trecho) apagaria o segundo erro de um trecho longo;
  repetição na MESMA passada não conta como concordância. **Não é opção de quem
  envia**; a variável é a alavanca de quem opera, com a assimetria do MOD-1
  (ausência = 2; fora da faixa 1–3 RECUSA antes da primeira chamada paga).
- **"Lote perdido" virou CONJUNTO, não contagem:** com duas contagens de "1
  perdido" é impossível distinguir *"o lote 3 nunca respondeu"* (parcial de
  verdade) de *"cada passada perdeu um lote diferente"* (nada ficou sem revisão)
  — desfechos opostos, nenhum visível no log. Lote com **uma** passada não é
  "Parcial": é DECLARADO na cobertura.
- **`passadas_json`** (migração `2f9513b8ad2c`, nula sem retroativo): existe para
  o relatório poder declarar quantas vezes o texto foi olhado. Sem registro, a
  cobertura teria de afirmar a constante *"sempre duas"* e mentiria no dia em que
  alguém operasse com uma passada.
- **Os limites do M16 subiram 1 h** (soft 3 h < hard 3 h 10 < visibility 4 h): a
  revisão legítima mais longa (#43, 55,7 min) passa a ~**111 min** em dupla, e o
  soft de 2 h deixaria 8 minutos de margem. A verificação **amarra o limite ao
  número de passadas** — subir o padrão sem revisitar os limites fica vermelho.
- **O arnês de medição foi PINADO em 1 passada.** `experimento_lote` chama
  `_revisar_fragmentos` direto e herdaria o padrão novo: cada execução custaria o
  dobro e a comparação com **toda a série de baselines** (v3.5, v3.6, a
  BASELINE-PROMPT-V1, a Etapa 8) ficaria inválida **sem aviso**. Ganhou
  `--passadas 1,2` como dimensão **mais interna** do laço.

**"Texto sobreposto": o sistema não pega, e já dizia isso.** Para PPTX
`_montar_telas` devolve lista vazia — a caixa "Telas" da #55 foi marcada, custou
zero e não fez nada (135 apontamentos: 134 `Texto`, 1 `Interface`, **zero
`Visual`**). A cobertura declarava com a palavra exata: *"A aparência dos slides
(alinhamento, **sobreposição**, corte de texto): exigiria renderizar a
apresentação, o que o sistema ainda não faz."* **Tentei um detector estático por
geometria e ele NÃO presta** — 155 acusações num deck de 84 slides, dominadas por
falso positivo (acusa `SEJAM BEM-VINDOS` a 160 pt), e o parágrafo do slide 9 nem
apareceu. O caminho é renderizar, e a ferramenta é **LibreOffice headless**: esta
máquina tem PowerPoint e não tem `soffice`, mas a produção vai para VM Linux,
onde PowerPoint não existe. **Fica em aberto e depende do responsável: qual slide
tinha o texto sobreposto** — no arquivo ajustado nenhuma forma foi movida ou
redimensionada, então não há como saber por leitura.

**Também fica em aberto, e vale número:** a regra de padronização é aplicada pela
**IA**, que a recebe pelo system prompt — não existe camada determinística que
garanta as 117 ocorrências. `regras_estilo` tem `termo` e `recomendacao` e **não
tem coluna de substituto**. Para padronização mecânica de cliente, um casador
determinístico no molde do ORT-1 vale mais que qualquer prompt — e a GOL já tem
uma regra da mesma natureza (`Cliente` maiúsculo, id 20).

**Três lições de método:** (0) **a fusão no lugar errado passava por 1.926
verificações** — eu havia testado a âncora contra o único arquivo que a fusão
tocava, e a pergunta que faltava era *"quem mais abre este arquivo?"*. (1) a
verificação nova do M16 exigia
`soft > passadas × 56 min` e ficou **verde** com o soft de volta em 2 h — o
critério do M16 nunca foi "ficar acima", era *"acima com folga"*; corrigida
(× 1,5) e a mutação foi acusada. (2) **O meu primeiro levantamento inventou dois
erros que não existiam**: concluí que o deck tinha espaços faltando
(`deCLIENTESCOM`, `shareof wallet`) quando eram `<a:br/>` que o meu regex não
capturava. **Ao ler OOXML, quebra de linha é conteúdo** — ignorá-la não perde
informação neutra, **fabrica** texto que não existe.

Números: `testar_falhas` 168 → **218**, `testar_e2e` 127 → **139**,
`testar_ooxml` **36** (novo), 41 scripts, **1.933 verificações numeradas**.

## Prontidão para o lançamento de 31/08: quatro bloqueadores, três da mesma família (✅ 2026-08-27)

Pedido do responsável: *"Lanço o sistema na segunda, dia 31/08. Desconsiderando
o servidor, banco etc, pois isso estou aguardando o Kinder, o que falta fazermos
por aqui?"*. Levantamento primeiro, execução depois de autorização explícita.
**Zero migração, zero chamada de IA, `.env` intocado. 11 mutações, 11 acusadas.**

**O código estava em condição de lançar** — o `PEDIDO-DE-INFRAESTRUTURA.md` já
cobria as sete armadilhas de deploy e os 12 critérios de aceite, o Postgres é
testado contra motor real a cada push, a retenção conta em horas e o boot recusa
configuração quebrada. O que faltava era pequeno em esforço e desproporcional em
consequência — e **três dos quatro eram *verificação que afirma mais do que
sabe***, a família que este projeto persegue desde 2026-08-02.

- **B1 — não existia caminho para criar o primeiro acesso.** A ÚNICA forma de
  criar usuário era o `inicializar.py`, semeador de DEV: `Admin@123` no fonte
  (publicada no repositório) mais cliente, projeto e regras fictícios, protegido
  só pela frase *"nunca use em producao"* na docstring — **a documentação
  proibia o que a falta de alternativa obrigava**. Falha nos dois sentidos: sem
  rodar nada, **ninguém faz login na segunda**; rodando aquilo, uma máquina
  exposta na internet nasce com credencial conhecida e "Cliente Demonstração" ao
  lado da GOL. O **N.5** já provara o custo (senhas de semeadura válidas dez dias
  depois, em conta AdminGlobal ativa, num arquivo sincronizado). **Fecha o T.5.**
  Nasce `scripts/criar_admin.py`: senha por terminal ou variável — **nunca por
  argumento** (histórico do shell, `ps`, log do deploy) —, regra de senha
  IMPORTADA do Admin (duas regras = o elo fraco decide), nada fictício semeado,
  idempotente **sem trocar senha em silêncio**, trilha pelo mesmo
  `auditoria.registrar` do endpoint. O `inicializar.py` ganhou a guarda de
  `APP_ENV` com a assimetria do MOD-1/M19 (ausência = dev; `prod` digitado errado
  RECUSA) **e a recusa aponta a alternativa** — sem caminho, quem provisiona roda
  o semeador assim mesmo. O passo também não existia no documento que o Kinder
  vai seguir: virou a **§4.1** do pedido de infraestrutura.
- **B2 — o diagnóstico afirmava o modo da limpeza sem ler a tarefa.** A §11 do
  `verificar.py` imprimia *"limpeza em modo RELATORIO"* **fixo**, e a tarefa real
  passava `--aplicar`: o log daquela manhã tinha **19 revisões apagadas de
  verdade**, com os apontamentos caindo de 2.230 (o número da v3.5/v3.8) para
  **1.882**. Em produção, com 24 h de retenção, a diferença é *"nada é apagado"*
  contra *"material de cliente é apagado todo dia"*. `modo_da_limpeza()` lê a ação
  e devolve **TRÊS** estados — não poder ler ≠ estar em relatório, e dobrar um no
  outro reconstruiria o defeito. Lê por `/XML` (as tags são fixas em inglês; o
  `/FO LIST` é **traduzido**) e em **bytes** (o `/XML` sai em UTF-16, e lixo que
  não casa com `--aplicar` viraria "modo relatório", a conclusão errada e
  tranquilizadora). **A trava não é grep de fonte:** a §4 do `testar_operacao`
  exige que os dois modos produzam **saídas diferentes**.
- **B3 — o medidor de cobertura morria ao relatar a falha.**
  `UnicodeEncodeError` em `medir_cobertura.py:231`, sem número e sem causa: a
  captura usa `errors="replace"`, que PRODUZ U+FFFD, e o console do Windows é
  cp1252. A ferramenta que existe para relatar a falha era a que não sobrevivia a
  uma. `errors="replace"` na saída e não `encoding="utf-8"` (que daria mojibake
  em todo acento): **o diagnóstico degrada o caractere, não o diagnóstico**. O
  autoteste tem **controle** — sem ele, trocar o caractere por uma letra comum
  deixaria tudo verde provando nada, o tropeço do medidor de CSP de 04/08.
- **B4 — o vermelho era intermitente, e era isso o problema.** Falhou num giro
  (3 perfis sobrando) e passou no seguinte; os perfis restantes eram todos dos
  giros que falharam e o giro verde não deixou nenhum — **a §8 media certo, pelo
  delta**. A corrida é a remoção: o `taskkill` volta ANTES de o Windows liberar os
  arquivos, e 0,5 s perdia sob carga (118 s contra 85 s), que é a condição do
  worker em produção. Duas metades: **remoção com recuo progressivo** e
  **varredura de órfãos no `__enter__`** — sem varredura não há estado
  estacionário, e é ela que protege a VM (recolheu os 6 perfis encalhados aqui).
  Só toca pasta com mais de 1 h: apagar perfil de renderizador VIVO trocaria
  vazamento por captura quebrada. A **§9e reproduz a corrida** (thread segurando
  arquivo por 1,2 s) e exige o **contraste** — com a espera antiga a mesma corrida
  é perdida; sem isso o teste passaria com qualquer espera.

**Achado de prazo, em aberto e decisão do responsável:** as baselines de medição
**expiram entre 30/08 e 11/09** — #33 no próprio dia do lançamento, #45 (239
apontamentos, material do ORT-3/PROD-1) em 04/09, a baseline de três revisões do
MARC-1 entre 05 e 10/09. E já começou: a limpeza de 27/08 levou 19 revisões e 348
apontamentos. O plano dizia que o dev fica em 30 dias *"porque as baselines
dependem do material histórico"* — **trinta dias não bastam**, elas são mais
velhas que isso. Três saídas: exportar, isentar, ou aceitar a perda por escrito.

**Três lições de método:** (1) **mutação que não se aplica é pior que mutação
verde**, porque parece prova — duas do B4 "passaram" sem terem sido aplicadas
(os arquivos estão em **CRLF** e os padrões com `\n` não casavam); toda mutação
passou a conferir a contagem de ocorrência antes de rodar. (2) **O heredoc do
Bash desta máquina come um nível de barra invertida** — corrompeu duas emendas de
código; emenda com barra invertida vai por arquivo, sem shell no caminho. (3) A
primeira repro do B3 **não reproduzia nada**: a mensagem da exceção escapa o
caractere e chega como ASCII; o caminho real exige bytes inválidos em
`sys.stdout.buffer`.

**Fica aberto do relatório** (não bloqueia subir; o dia 31 é o gatilho): **M20**
(cookie `HttpOnly`, cujo gatilho é o M6 que acontece agora), **trocar a própria
senha** (em 2026-08-27 a redefinição é só pelo Admin, e o sistema nasce
exposto), **P0.10**
(navegador único), **guia do revisor** (não existe), **T.3** (a limpeza não checa
revisão em voo — com 24 h a probabilidade muda), **A11Y-1** e a **primeira
revisão real com as regras da GOL**, e o **TST-6** (as ações da CI
`actions/checkout@v4`/`setup-python@v5` declaram Node 20, que a GitHub está
aposentando — é aviso, a execução segue verde, e os majores atuais são v7.0.1
e v7.0.0 em `node24`; adiado de propósito, porque a CI é o instrumento em que
se confia na semana da estreia, e o risco de adiar está declarado: quando o
Node 20 sair, a CI fica vermelha sozinha). Números: `testar_operacao` 26 → **48**,
`testar_renderizador` 36 → **45**, cobertura **84,7%**. Decisões na
[v4.5](docs/requisitos/REQUISITOS-v4.5.md).

## A revisão supunha material publicado, em português (ORT-3 + PROD-1 — ✅ 2026-08-06)

Duas frases do responsável depois de triar a **#45** (storyboard em PPTX da
CAIXA — o `SB` do nome é *storyboard*): *"palavras estrangeiras não devem ser
mapeadas, a não ser que estejam escritas erradamente mesmo na outra língua"* e
*"instruções como `Nº Tela: xxxxx | Nível:` e `DG, usar uma foto...` não
precisam trazer revisão. Assim temos menos custo"*.

As duas apontam para a mesma suposição: **todo material que chega é o produto
final, em português**. A #45 não é nenhum dos dois. Das 239 linhas de triagem,
**70 (29%) eram ruído** — e ela tem só **44 trechos distintos**.

**A IA não errou.** O bloco `Qualidade Instrucional` do system prompt manda
*"reporte SEMPRE"* conteúdo não finalizado — regra certa para curso publicado,
errada para roteiro, onde a instrução de produção **é** o documento. Por isso o
**system prompt não foi tocado** (está travado byte a byte na CI desde o P1.5):
a correção tira o texto do caminho antes da IA, que é também a única forma de
atender o *"menos custo"*.

- **ORT-3 (`dicionario.py`)** — vetar a suspeita quando a palavra existe no
  **en_US** (SCOWL/Hunspell, o mesmo do LibreOffice, 551 KB, licença permissiva
  com atribuição, versionado em `app/data/hunspell/`). Medido nos 4 materiais
  em disco: **#45 8→1, #42 75→34, #43/#44 2→2 — 48 falsas vetadas e ZERO erro
  real perdido**. `feddback` continua sendo apontado, que é exatamente o caso
  que a regra manda manter. **Duas ligações, não uma:** além de parar de
  apontar, correção da IA sobre palavra inglesa válida **perde a
  auto-aplicação** — senão o sistema pararia de apontar `selling` e continuaria
  gravando `selling → vendas` no pacote do cliente.
  **Espanhol foi recusado por medição:** `profesor`, `necesario`, `comun`,
  `oficina` são espanhol perfeito e erro em pt-BR — vetá-los esconderia a
  família de erro mais comum em material traduzido.
- **PROD-1 (`app/services/producao.py`)** — dois padrões, ancorados em `^`:
  cabeçalho de roteiro (`Nº Tela: … | Nível:`, **33 variantes** de escrita no
  mesmo arquivo) e recado ao Designer Gráfico (`DG, …`). Roda **antes da IA, do
  ORT-1 e do ORT-2**, e a ordem é verificada. Medido na #45: **1.602 → 1.474
  fragmentos, 635 → 605 distintos (−4,7% de token de entrada), 63 dos 239
  apontamentos (26%) deixam de existir**. Nos outros três materiais: **zero
  descartado** — nenhum é roteiro.
- **Vale SEMPRE, e o preço foi aceito de olhos abertos** (decisão do
  responsável): se um dia uma instrução vazar para um SCORM publicado, ela não
  vira apontamento. O que impede isso de virar *"ausência de achado = ausência
  de verificação"* é o acordo que veio junto — **descartar pode, sumir não**. A
  cobertura declara quantos saíram, **com exemplos**: um número sem exemplo
  ninguém consegue conferir. Coluna `ignorados_json` (migração `854aec10ba9d`),
  **a primeira exceção à regra de "tudo derivado" do `cobertura.py`** — o filtro
  roda sobre os fragmentos, e o material morre na retenção de 30 dias.
- **Colchete ficou de fora por decisão, não esquecimento** (trava própria no
  teste): `[Percepção Inicial]` e `[BOM]` são 84 dos 239, mas `[Nome]` em
  `2. [Nome],` é personalização em tempo de execução — texto que o aluno lê.
- **Padrão da casa, no código:** `DG` é convenção da Revvo, não de cliente. Se
  aparecer jargão de cliente, o caminho é um `TipoRegra` novo (*"Trecho
  Ignorado"*) com os 4 níveis do P1.5.

**Nove mutações, três verdes — e as três eram falhas do meu próprio teste**
(oitava vez desta família, terceira seguida em que o tropeço é de quem mede):
o fragmento `"um Storyboard completo"` passava pelo filtro de **nome próprio**
antes de chegar ao veto de inglês, então a verificação media outra coisa; a
asserção sobre a cobertura era **grep de fonte**, e a mutação não apagou a
string, só fez a leitura nunca acontecer; e o caso da âncora `^` não casava o
padrão nem com nem sem ela. Decisões na
[v3.0](docs/requisitos/REQUISITOS-v3.0.md).

**Achado de lado:** `medir_cobertura.py` dizia rodar *"os mesmos scripts da
CI"* e não rodava — faltavam `testar_ortografia`, `testar_dicionario` e
`testar_imagem` desde 2026-08-05. Efeito medido pequeno (83,3% → 83,7%, porque
`testar_e2e` roda o worker em processo e já tocava esses módulos); o defeito é
a lista à mão divergir em silêncio.

**Nada disto rodou com IA real** — a economia é calculada sobre os fragmentos.

## A Fase 1 começou: plataforma respondida e um Postgres virgem verde do zero (✅ 2026-08-16, tarde)

As **quatro perguntas da §6 do plano** (abertas desde 03/08) foram respondidas
pelo responsável e estão registradas com consequências no próprio plano:
**exposto na internet** (HTTPS/M6 obrigatório desde o 1º dia; gatilho do M20),
**mais de 2 usuários** (M3/M2 deixam de ser opcionais), **retenção de
PRODUÇÃO 24 h, máx 48 h** (configurável por ambiente; o dev mantém 30 dias
porque as baselines dependem do material histórico; 24 h exige granularidade
de horas — fatia futura), **ele mesmo opera**. E a quinta: ele pensou em
Firebase (destino do revvodesk, outro produto dele) — **parecer registrado:
Firebase não roda este sistema** (worker de ~55 min, Redis, Postgres, 1 GB de
upload, Chromium); se a casa é Google, o caminho é **GCP: Compute Engine VM +
Cloud SQL Postgres**.

**M3.1 executado no mesmo dia — um Postgres virgem fica verde do zero:**

- `native_enum=False` em TUDO (56 `sa.Enum` das migrações + `_enum_col`):
  VARCHAR + CHECK nos dois motores — tipo nativo quebrava nas cinco migrações
  que recriam tabela para mudar enum. E `recreate="always"` virou **desvio de
  dialeto**: no Postgres, recriar tabela morre em `DependentObjectsStillExist`
  (visto ao vivo); lá a troca de enum é DDL direto no CHECK.
- **Driver decidido: psycopg v3** (`postgresql+psycopg://`), dependência
  real, os três lugares que divergiam alinhados.
- **`testar_postgres` novo (11 verificações)**: sobe um PostgreSQL 16 REAL
  embutido em modo usuário (`pgserver`, sem admin), roda a cadeia inteira de
  migrações e prova o esquema — **o mesmo caminho nesta máquina e na CI**.
  Prova inclusive **M17 e M18 no motor de produção**.
- **Defeito real capturado na primeira execução: o `_reivindicar` do M15
  reivindicava DUAS vezes no Postgres** — psycopg3 devolve `rowcount = -1`
  para `INSERT..FROM SELECT` e `bool(-1)` é `True`; no SQLite era 1/0 e o
  defeito ficava invisível. Consertado com `RETURNING` (determinístico nos
  dois motores). 3 mutações acusadas — uma delas repetiu a lição da v4.1 no
  teste novo (traceback mudo ganhou `except` que explica), e a mutação no
  penúltimo elo da cadeia ficou verde por motivo legítimo (as trocas
  posteriores curam o esquema final; o alvo justo é o último elo).
- **M3.2 também feita no mesmo dia**: `testar_e2e` (127) e `testar_admin`
  (212) rodam INTEIROS contra o Postgres a cada push (`testar_postgres_suite`,
  um banco recém-criado por script, com TESTEMUNHA de que os dados
  aterrissaram lá — sem ela, script que ignorasse a URL rodaria no sqlite e o
  verde não provaria nada; mutação própria acusa). **As duas suítes passaram
  de primeira** — o investimento em portabilidade pagou. E a **retenção
  passou a contar em HORAS** (`RETENCAO_RELATORIO_HORAS`, precedência sobre
  DIAS): produção nasce com 24 h (decisão da §6), dev segue em 30 dias.
  O corte real do banco vem com M8/M10, quando o Cloud SQL existir.
  Decisões na [v4.2 §6](docs/requisitos/REQUISITOS-v4.2.md).

**Também em 2026-08-16**: decisão B do responsável implementada (parcial que
gera pacote CONTINUA parcial — §9 do `testar_e2e`), backup externo ativo em
`D:\backups-revvo` (HD físico separado; `backup.py` passou a ler o `.env`,
que ele nunca lia), limpeza agendada LIGADA em modo real por autorização
explícita, e M4 parcial (AOF em runtime).

## A Fase 0b fechou: a operação parou de depender de alguém lembrar (✅ 2026-08-16)

Continuação da Fase 0a, na ordem do plano: **M12 + M8 parcial + M9**, mesmo
método (diagnóstico antes, mutação, suíte verde, um commit por assunto, CI
conferida). **8 mutações, 8 acusadas. Zero migração, zero IA, `.env` intocado.**

- **M12 (`scripts/agendar.py` + `verificar.py` §11)** — duas tarefas diárias
  no Agendador do Windows: backup às 03:00 **antes** da limpeza às 03:30 (se a
  limpeza errar um dia, a cópia daquele dia já existe). **A limpeza agendada
  nasce em MODO RELATÓRIO** — registra em `C:\revvo-dados\logs\limpeza.log` o
  que apagaria; ligar o modo destrutivo é `python -m scripts.agendar --aplicar
  --limpeza-aplicar`, decisão do responsável depois da semana de relatórios, e
  há mutação provando que nem o `.bat` nem o agendador o ligam sozinhos.
- **M8 parcial (`scripts/backup.py`)** — cópia externa para
  `BACKUP_DIR_EXTERNO`, **verificada NO DESTINO** (HD com setor ruim produz
  arquivo de tamanho plausível e conteúdo quebrado); falha externa é ALTA
  (exit 1) mas a cópia local fica; sem destino configurado o script avisa a
  cada execução que o backup segue no MESMO disco. **Pendente do responsável:
  escolher o destino** (outro disco) e definir a variável no `.env`.
- **M9 (`app/core/prontidao.py` + `/ready`)** — "posso receber tráfego?"
  olhando banco, Redis e worker, com cache curto (5 s, preço declarado) e o
  corpo do 503 dizendo QUAL dependência caiu. A nota do plano ("reusar a
  batida") **caiu pela metade na conferência**: a batida por revisão não
  atesta worker OCIOSO — nasceu a **batida global** (`worker:batida`, thread
  daemon do worker a cada 30 s, TTL 3×), extensão do mesmo mecanismo do
  `progresso.py`. `/ready` fica **fora do OpenAPI** por decisão: 503 é o
  contrato dele, e a varredura sem-5xx do `testar_rotas` enumera pelo schema;
  o comportamento tem teste dedicado com dublês (§6 do `testar_ambiente`).
  `/health` continua liveness puro — 200 mesmo com o Redis fora.

**Achado de lado, CONSERTADO no mesmo dia (2026-08-16, commit `5be152c`):**
o `testar_renderizador` falhava intermitente com "o navegador encerrou
sozinho ao iniciar", e a perda de ~30 GB relatada pelo responsável levou à
causa: **674 processos Edge headless órfãos e 13,9 GB de perfis
`render_edge_*`** acumulados pelas execuções da suíte. Raiz capturada em
repro: o `msedge.exe` do `Popen` é um **lançador** que sai com código 0 em
segundos — o `terminate()` nunca matou nada (`if poll() is None` pulava), e
a saída do lançador era lida como morte do navegador. Conserto: `Browser.
close` via CDP + varredura por PERFIL (a única identidade que sobrevive ao
lançador morto) + `__enter__` que limpa antes de subir. §8 do
`testar_renderizador` (32 → 36), por **delta** contra a linha de base (zero
absoluto acusou 173 processos herdados — a armadilha do `testar_parecer`,
pega na primeira execução); 2 mutações acusadas. Zero processos vivos após a
execução; 14,3 GB recuperados.

**M4 FECHADO (2026-08-16, fim do dia):** o responsável persistiu o
`memurai.conf` (`appendonly yes`, admin) e o runtime foi religado
(`aof_enabled: 1`) — a conferência pegou o runtime em 0 porque o serviço
havia reiniciado com a conf antiga, exatamente o buraco que a persistência
fecha. O `verificar.py` §1 segue vigiando.

**Fase 0 (0a + 0b) COMPLETA.** Próximo pela ordem do plano: **Fase 1** (M1
supervisão, M4 Redis persistente, M3 Postgres, M5 armazenamento — já dependem
de plataforma). A trilha linguística (PRO-3/Etapa 8) segue disponível em
sessão própria. Números: `testar_ambiente` 24 → **35**, `testar_operacao`
**26** (novo), 35 scripts, cobertura **84,7%**. Decisões na
[v4.2](docs/requisitos/REQUISITOS-v4.2.md).

## A trilha M15–M20 foi executada inteira, na ordem do plano (✅ 2026-08-15/16, noite e madrugada)

Continuação direta do M14: as cinco fatias restantes da Fase 0a, **um commit
por fatia** (M17 `752095c` → M15 `e730756` → M16 `43b91ed` → M18 `3f710bd` →
M19), suíte completa verde antes de cada push, CI verde depois de cada um.
**23 mutações aplicadas, 23 acusadas. Zero migração, zero chamada de IA, `.env`
intocado** — eram as restrições da rodada.

- **M17 (`services/transicao.py`)** — o ponto ÚNICO de escrita de status:
  UPDATE condicional por rowcount (a técnica do M14), **terminal não regride**,
  reafirmar o mesmo terminal é permitido (é como o cancelamento grava o motivo),
  conflito vira log. E o checkpoint do worker **relê o cancelamento do BANCO**
  quando o Redis não tem o pedido (TTL 6 h; restart o apagava e o worker
  concluía por cima da `Falha`) — o Redis acelera, o banco decide. A
  reivindicação do M14 fica FORA por desenho: em 2026-08-15 ela é a única
  saída legítima de um terminal (pedida pelo usuário, com arnês próprio).
  Sincronização em memória por `set_committed_value`, não `expire()`
  (lazy-load em outra thread da mesma sessão era o flake do arnês do M14).
- **M15 (`services/reconciliador.py` + `scripts/reconciliar.py`)** — `Pendente`
  órfã (processo web morto entre o commit e o `.delay()`) é **re-enfileirada
  UMA vez** em vez de virar "envie o arquivo de novo"; marcador atômico
  (`INSERT..SELECT..WHERE NOT EXISTS`) na auditoria — **primeiro uso real do
  `REVISAO_REPROCESSAR`**, órfão no enum desde julho (FEAT-13). Segunda janela
  decide pela idade do MARCADOR (senão o polling de 3 s depois encerraria a
  retentativa recém-nascida). Só `Pendente`: estado que já pagou lote nunca é
  re-enfileirado. Script operacional em modo relatório por padrão (regra do
  M12).
- **M16 (`core/celery_app.py`)** — `visibility_timeout` 3 h (o padrão era
  3.600 s e a #43 legítima levou ~55 min: reentrega em plena execução, paga em
  dobro), soft 2 h < hard 2 h 10, ordem travada por teste. **Achado do
  diagnóstico:** `SoftTimeLimitExceeded` seria ENGOLIDO pelo except largo de
  lote como "lote perdido" — a revisão rodaria até o hard matar sem causa. Três
  handlers: o sinal sobe nos dois pontos de lote e vira `Falha` explicada no
  nível da tarefa. No pool `solo` do Windows os time limits são inertes; valem
  no prefork (M1/M2).
- **M18 (`services/ia.py` + cobertura)** — a retentativa era ASSIMÉTRICA:
  Gemini/OpenAI retentavam 429/500/502/503/504 e a Anthropic não. Agora os três
  usam o mesmo mecanismo (`ErroTransienteIA`) e o teste trava a **igualdade dos
  três conjuntos**. E a causa dos lotes perdidos **sobrevive ao `Concluido
  Parcial`**: gravada em `erro` na mesma escrita condicional do status (M17) e
  exibida no quadro de cobertura — antes ela morria no log, e "parcial sem
  motivo" é primo do "Concluído Parcial com zero apontamentos".
- **M19 (`core/ambiente.py`)** — `APP_ENV` com a assimetria do MOD-1 três
  vezes: ausência = dev (a CI é o caso de uso permanente); valor errado
  (`prod`) recusa em QUALQUER ambiente (cair em dev por silêncio desligaria a
  validação onde ela mais importa); fora de dev o boot é RECUSADO com a lista
  INTEIRA — SECRET_KEY ausente/fraca (a efêmera por processo tornaria API e
  worker mutuamente inválidos), SQLite, banco/Redis inalcançáveis, diretório
  não gravável, modelo sem preço (o freio do OPS-1 pararia de contar). Valida
  na API (startup) E no worker (`worker_process_init`). `/docs` fora de dev:
  **fechado**, não atrás de autenticação. `release=` em toda linha de log
  (RELEASE_ID ou commit curto) e o `req=` ganhou o chamador que nunca teve
  (middleware ASGI). `testar_ambiente` novo: 24 verificações, na CI **e** no
  `medir_cobertura` (as duas listas — a lição da lista à mão).
- **M20 ([AVALIACAO-TOKEN-COOKIE.md](docs/tecnico/AVALIACAO-TOKEN-COOKIE.md))**
  — decisão escrita, zero código: migrar para cookie `HttpOnly` **no marco do
  M6 (HTTPS)**, nem antes (Secure sem HTTPS; re-testar o portão duas vezes) nem
  depois (o M6 é quando o modelo de ameaça muda). Até lá, `localStorage` é
  aceitável pelas mitigações medidas (lint A.1 + CSP self + token 60 min/12 h).
  Implementação só com decisão do responsável.

**A lição da rodada (11ª da família "verificação que não prova"):** duas
mutações do M18 eram acusadas só por TRACEBACK — o script morria antes das
checagens seguintes, vermelho sem explicação. Os ramos de `except` que faltavam
foram acrescentados e as mutações reaplicadas passaram a falhar com a causa
impressa. **Mutação acusada por traceback é mutação meio-acusada.** E a
armadilha do ambiente foi evitada ANTES do push desta vez: o checkpoint novo do
M17 leria o banco real da máquina na §4d do `testar_falhas` (verde só na CI —
a forma exata do `testar_experimento_lote`); ganhou dublê de sessão na primeira
execução local.

**Fase 0a do plano de produção: COMPLETA.** A Fase 0b (M12, M8 parcial, M9)
**foi executada em seguida** — ver a seção acima. Números da 0a:
`testar_falhas` 121 → **168**, `testar_ia` 152 → **162**, `testar_cobertura`
40 → **42**, `testar_ambiente` **24** (novo), 33 scripts, cobertura **84,7%**.
Decisões na [v4.1](docs/requisitos/REQUISITOS-v4.1.md).

## A auditoria externa foi conferida no código, e o M14 executado (✅ 2026-08-15, noite)

Uma ferramenta externa propôs, a pedido do responsável, um programa de 6 fases
para homologação/produção baseado em auditoria própria. **Cada alegação central
foi conferida no código antes de qualquer decisão** (4 agentes de leitura,
evidência arquivo:linha): **1 confirmada inteira, 4 parciais, 2 falsas nas
consequências** — redelivery NÃO duplica `AjusteAplicado` nem auditoria
(delete-before-insert deliberado dos achados W.1/W.3; o worker não grava
auditoria), e os uploads já tratam `.delay()` falho. A resposta virou **fusão,
não programa paralelo**: os itens reais são os **M14–M20** do
[PLANO-DE-PRODUCAO.md](docs/tecnico/PLANO-DE-PRODUCAO.md), com as correções de
diagnóstico registradas dentro de cada item. Outbox transacional **recusado por
desproporção** (M15 é um reconciliador); a Fase 5 da proposta (DOCX
programático) ficou **fora** — funcionalidade nova não entra em rodada de
infraestrutura; ordem com **M17 antes de M15/M16**, porque quem escreve estado
precisa da escrita condicional primeiro.

**M14 executado no mesmo dia — a aplicação passou a ser única.** O defeito
confirmado: `POST /aplicar` lia, checava e enfileirava **sem escrever estado**;
quem gravava `APLICANDO_AJUSTES` era o worker, depois do `.delay()` — duas
requisições na janela geravam duas tarefas sobre a **mesma pasta fixa**, com o
`limpar_pasta` de uma apagando o trabalho da outra. Três proteções:
**reivindicação atômica no endpoint** (UPDATE condicional conferindo linhas
afetadas; dez pedidos concorrentes = um 202, nove 409, **uma** tarefa),
**guarda de redelivery na tarefa de aplicação** (reentrega com revisão terminal
não regenera o pacote que o usuário pode estar baixando; `GERANDO_PACOTE` segue
reprocessável) e **reversão quando a fila cai depois da reivindicação** (senão
a revisão fica presa em `APLICANDO_AJUSTES` até o watchdog dos 45 min).

**A prova por mutação foi a mais limpa da série:** com o M14 **inteiro
revertido**, as seções 1–7 do `testar_e2e` ficam **verdes** e só a §8 nova
acusa, com 6 falhas — o defeito original passava por toda a suíte. E **o
tropeço da rodada foi do arnês, com três diagnósticos errados em sequência**
(lock de SQLite → journal mode → a verdade): 1–2 dos 10 fios concorrentes
morriam de forma intermitente, e só quando a exceção foi **capturada em vez de
deduzida** apareceu `InvalidRequestError` — o commit do próprio teste expirava
o `usuario` da sessão compartilhada (`expire_on_commit`) e os fios disparavam
lazy-loads concorrentes na mesma sessão. `db.refresh(usuario)` antes dos fios;
**cinco execuções seguidas verdes**. A tentativa de WAL no meio quebrou na
armadilha exata do BD-1 (PRAGMA por conexão SQLAlchemy entra em transação —
autobegin). **Alarme intermitente não se explica por plausibilidade — se
captura.**

`testar_e2e` 107 → **120**; suíte completa **32/32**; cobertura **84,2% →
84,4%**. **Achado de lado, não mexido:** revisão `Concluido Parcial` que gera
pacote termina como `Concluido` — o marcador de parcialidade some depois da
aplicação; pré-existente, registrado na v4.0 para decisão. **Decidido e
fechado em 2026-08-16 (decisão B do responsável): parcial continua parcial** —
o terminal de origem viaja como argumento da tarefa de aplicação e a revisão
volta para ele; §9 do `testar_e2e`. As fatias M17 → M15 → M16 → M18 → M19
**foram executadas na madrugada seguinte** — ver a seção acima. Decisões na
[v4.0](docs/requisitos/REQUISITOS-v4.0.md).

## O primeiro cliente real no catálogo: GOL, 33 regras, 488 ajustes mapeados (✅ 2026-08-18)

Pedido do responsável: analisar os 4 documentos de ajuste da GOL (em
`dados-cliente/gol/`, fora do Git), **registrar as regras do cliente** e mapear
tudo para o sistema. Zero IA, zero migração, zero mudança em `app/` — a rodada
usou o que o P1.5/P1.6 construíram. Decisões na
[v4.4](docs/requisitos/REQUISITOS-v4.4.md); análise completa (conteúdo de
cliente) em `dados-cliente/gol/ANALISE-GOL.md`.

- **Cliente `GOL` (id 3), 4 projetos, 33 regras (ids 17–49)** — extraídas dos
  slides de "Padronizações" dos documentos de ajuste e cadastradas pelos
  **endpoints reais do Admin com auditoria**, não por SQL. 32 no nível do
  cliente, 1 no do projeto Orange Cap. **Nada nasceu auto-aplicável em
  massa** (nenhum Termo Proibido com substituto: as maiúsculas do Tom de Voz
  dependem de contexto). Precedência conferida DEPOIS do cadastro: a regra
  GOL `horas` sobrepõe a homônima da casa só para a GOL; nada vazou entre
  projetos nem entre clientes.
- **488 cartões de ajuste classificados** (multi-rótulo, heurística
  declarada): linguístico 221 · padronização GOL 195 · áudio/vídeo 170 ·
  reescrita 139 · visual 49 · funcional 12. **83% tocam texto alcançável pela
  revisão de texto.** A padronização GOL protege nos dois sentidos: num
  cartão real a QA sugeriu caixa baixa em "companhias" e levou "Padrão da
  GOL." de resposta — sem as regras, a IA cometeria o mesmo falso positivo.
- **Pontuação em legenda (`LEG>>`) é revisável HOJE**: são vírgulas/pontos em
  legendas de vídeo e o `.srt` é aceito desde a Fase 1 — o próprio template
  GOL manda entregar srt. **Lettering/locução (170) é o maior bloco fora de
  alcance** — Fase 4, agora com número que a dimensiona.
- **Links da Articulate NÃO são entrada** (sondados em 2026-08-18: casca
  vazia sem JavaScript) — reconfirma a v2.0 §4.3; o caminho para os cursos
  corrigidos é o export ZIP/SCORM, que o pipeline já aceita. Nenhuma linha de
  código de link foi escrita.
- **Pendências do responsável:** exportar os 4 cursos (habilita o replantio →
  gabarito GOL e a 1ª revisão real com as regras, ~US$ 0,60/curso); enviar o
  "Tom de Voz GOL 2022.pdf" para virar guia (RF-011); ajustar severidades na
  tela se quiser.

## A trilha linguística rodou inteira: PRO-3 + Etapa 8, uma rodada, US$ 4,72 (✅ 2026-08-17)

Autorização do responsável na sessão (~US$ 2,30 + ~US$ 3–5, teto US$ 8).
**12 execuções pagas, zero lotes perdidos, gasto real US$ 4,7166** — fora do
teto mensal, declarado. Regras da v3.6/v3.7 aplicadas: mesma rodada, controle
repetido (`v1|anthropic|100`, 4ª medição, coerente com as três anteriores),
regressão de custo zero verde antes de pagar. Decisões na
[v4.3](docs/requisitos/REQUISITOS-v4.3.md); números completos também na
[baseline](docs/tecnico/BASELINE-PROMPT-V1.md).

- **PRO-3 — o v2 foi corrigido NO LUGAR** (nenhuma revisão real gravou
  `prompt_versao='v2'`; sha novo `8d5b8536…` travado na CI, o antigo
  preservado na baseline). O diagnóstico veio dos apontamentos brutos da
  Etapa 5: **o TERM-01 era VETADO pelo próprio v2** ("estrangeirismo grafado
  corretamente" + barra de evidência), e "concordância verbal" era rótulo sem
  regra. Quatro edições (regra do núcleo do sujeito com exemplo genérico —
  ensinar a família, não a resposta; exceção de Terminologia com
  `objetivo=false`, nada novo nasce auto-aplicável; erro gramatical é
  evidência por si só; construção sintática na lista, 14ª verificação).
- **O conserto entregou caso a caso** (TERM-01 0/2→**2/2**, CV-02 0/2→**1/2**
  com o v1 em 0/2 nesta rodada, CV-01 2/2, HIF-01 mantido 2/2, REG-01 achado
  **pela primeira vez em qualquer medição**; MAI-01 e TIP-02 caíram a 0/2) —
  **e a promoção continua sem base**: recall médio 34,8% × 37,0%, dentro dos
  8,7 pontos de ruído, e o v2 corrigido variou **34,8 pontos entre duas
  execuções idênticas** (17,4%–52,2%), o maior desvio da série. Zero
  regressão, zero objetivo indevido, zero falso positivo (v1 teve 1), −4% de
  custo. **O padrão segue v1**; promover exigirá n≥4 na mesma rodada.
- **Etapa 8 — os três provedores, mesma rodada, prompt v1:** anthropic
  **37,0%** (30,4–43,5) · openai 32,6% (26,1–39,1) · gemini 28,3%
  (26,1–30,4) — faixas sobrepostas, nenhuma troca justificada. **Cada um
  enxerga uma família que os outros não:** gemini acha concordância verbal
  2/2 e registrou o primeiro acerto de artigo da história (ART-01, uma vez);
  openai acha **construção sintática** (zero absoluto de todos até aqui) e
  tipografia, a US$ 0,25/execução — mas é **a única que produz objetivo
  indevido** (3 em 2 execuções), o que a desqualifica como principal
  enquanto não mudar; anthropic foi o único **2/2 em Regra do Cliente**
  na rodada de 2026-08-17.
  Recomendação registrada: anthropic segue principal; segunda opinião por
  tipo (openai: sintaxe/tipografia; gemini: concordância) é decisão de
  produto, sem código novo — o CFG-1 já escolhe provedor por tipo.
- **Primeira execução real da OpenAI no projeto:** o adaptador PROV-1
  (2026-08-06) estreou funcionando — Responses API ok, `usage` veio com o
  nome esperado, consumo contado, zero lotes perdidos. US$ 0,91.
- **Artigos: 0/3 nas 12 execuções** — insensível a provedor, prompt e ruído.
  Se a família importa, o caminho provável é camada determinística ou
  gabarito maior, não prompt.
- **O arnês ganhou a dimensão de provedor e um freio:** `--provedores
  nome:modelo` (embrulha a fábrica DE PRODUÇÃO — MOD-1 continua valendo, com
  TESTEMUNHA de que quem respondeu é quem foi pedido) e `--teto-usd` (freio
  de gasto REAL; as puladas são declaradas uma a uma). `testar_experimento_lote`
  64 → **81**; `testar_regras` 80 → **84**; 5 mutações, 5 acusadas com causa
  impressa.

## O v2 foi medido, e o resultado foi empate (Etapa 5 — ✅ 2026-08-15)

Quatro execucoes pagas na **mesma rodada**, lote 100, US$ 2,28, zero lotes
perdidos. O criterio de promocao que o responsavel definiu — *aumentar a
deteccao de erros reais* — **nao se sustenta**.

| | v1 | v2 |
|---|---|---|
| apontamentos | 24,5 | **20,0** |
| recall | 34,8% | 37,0% (faixas 30,4–39,1 e 30,4–43,5: **sobrepostas**) |
| **piso de precisao** | 32–33% | **42–44%** (a unica medida sem sobreposicao) |
| `objetivo_indevido` · regressoes | 0 · 0 | 0 · 0 |
| custo · latencia | 0,5703 · 244 s | **0,5110 · 215 s** |

- **O prompt maior nao custa entrada.** As quatro execucoes reportaram **50.441
  tokens identicos**: os 1.465 chars a mais do v2 foram inteiros para o cache
  (`cache_leitura` 13.600/17.000 → 16.036/20.045). Confirma a v3.6 por outro
  caminho — quem manda no custo e a saida.
- **O v2 fala menos e aponta melhor**, mas **troca o que acha**: passou a achar
  `PREF-01` (prefixacao, familia com zero absoluto ate aqui) e `HIF-01`, e
  perdeu `CV-02` (concordancia verbal) e `TERM-01`. **Artigo 0/3 e construcao
  sintatica 0/3 seguem em zero nas DUAS versoes** — a instrucao explicita nao
  bastou para elas.
- **Recomendacao: corrigir o v2, nao promover nem descartar.** O padrao continua
  **v1**. Ajustar o texto para recuperar `CV-02` e `TERM-01` sai mais barato que
  comprar repeticao para confirmar um empate. Ficha completa em
  [BASELINE-PROMPT-V1.md](docs/tecnico/BASELINE-PROMPT-V1.md).
  **Executada em 2026-08-17 (PRO-3)** — ver a seção acima: o conserto entregou
  caso a caso e a promoção continua sem base; o padrão segue v1.

## A CI estava vermelha havia seis pushes, e o defeito era do teste (✅ 2026-08-15)

`no such table: configuracoes_ia` de 12/08 a 15/08, enquanto a suite local
imprimia 35 de 35 verdes. **Dois defeitos, a mesma familia, o mesmo dia:** o
`testar_experimento_lote` resolvia provedor/modelo pelo **banco desta maquina**
(a CI nao tem banco) e depois lia `IA_PRECOS_USD` do **`.env` desta maquina** (a
CI nao tem `.env`), estourando `TypeError` entre dois `None`.

E a armadilha do `testar_parecer`, **terceira vez no projeto**: teste que afirma
o estado do ambiente de quem roda fica verde num lugar e vermelho no outro.
Corrigido com duble de `config_ia.resolver` e com a tabela de precos **fixada no
topo do script**, como o `testar_e2e` ja fazia desde o ROB-1.

**O custo nao foi o vermelho — foi que cinco passos SEGUINTES ficaram cinza por
seis execucoes**: piso de cobertura, `.env.example`, lint de documentos,
acessibilidade e renderizador nao rodaram. Mesma forma do CI-1 (2026-08-05).

**A verificacao que ficou nao repete a suite: ela LE o remoto.** A tentacao era
acrescentar um "rodar tudo com banco vazio" ao `verificar.bat`, mas **a CI ja e
o ambiente sem banco** — ela roda em maquina limpa a cada push, e o sinal
existia. O que faltou nao foi verificacao, foi alguem olhar o resultado. A
**secao 10 do `verificar.py`** mostra o status da ultima execucao em `master`, e
degrada com aviso quando nao ha `gh` ou rede (nao poder perguntar e diferente de
estar vermelho). Ela acusou o segundo defeito na primeira execucao.

Para reproduzir a CI antes do push: **`git clone` do proprio repositorio numa
pasta temporaria e rodar a suite la** — sem `.env`, sem banco, so o versionado.
Feito em 2026-08-15: **35 de 35 verdes**.

## A legenda saiu do worker, e um ciclo de import morreu junto (ARQ-1 — ✅ 2026-08-15)

Primeira extração da Etapa 13, com a ordem inteira em
[PLANO-DE-DECOMPOSICAO.md](docs/tecnico/PLANO-DE-DECOMPOSICAO.md). São 10.421
linhas em quatro módulos (`tasks.py` 3.443 · `app.js` 3.185 · `admin.py` 2.060 ·
`models.py` 1.733), e **a ordem de atacá-los não é por tamanho: é por contrato
existente** — extrair código sem teste que o cubra fica verde porque nada olhava
aquilo, e o defeito aparece na primeira revisão paga.

Por isso o primeiro foi o `.srt`: quatro funções, três pontos de chamada, o
único formato aceito que **não é container**, e **26 verificações já o cobriam**.

- **O ganho não foi mover 137 linhas — foi desfazer um ciclo.** `pacote.py`
  importava `_RE_SRT_TEMPO`, `_NOME_SRT_INTERNO` e `_ler_texto_srt` **de dentro
  das funções que os usam**, e o comentário de lá dizia o motivo: `tasks.py`
  importa `pacote.py`, então um import no topo fecharia o ciclo. Com o `.srt` em
  módulo próprio o ciclo não existe mais, e os três subiram para o topo — que é
  onde a dependência se enxerga.
- **Medido:** `tasks.py` 3.443 → **3.307**; cobertura total **84,2% → 84,2%**
  com as linhas cobertas subindo (7.602 → **7.607**); `extracao/srt.py` a 87,0%;
  `testar_legendas` 26 → **32**; **32 de 32 scripts verdes**. A queda de 0,9
  ponto **dentro** do `tasks.py` é aritmética: saíram 49 linhas executáveis, 42
  delas cobertas — um bloco a 86% num arquivo de média 61%.
- **A trava é IDENTIDADE DE OBJETO, não igualdade de resultado.** O defeito
  clássico da decomposição é copiar e esquecer de apagar o original: as duas
  cópias vivem, alguém edita uma, e divergem em silêncio. Igualdade não pega —
  duas cópias iguais dão o mesmo resultado no dia da cópia, que é exatamente
  quando ninguém procura. E a ausência da implementação no worker é conferida por
  **árvore sintática**, não por grep de fonte, que já passou verde em três
  mutações deste projeto.
- **Uma das minhas mutações passou verde** (décima vez desta família): a sonda de
  isolamento só **importava** o módulo, e ficou verde com
  `from app.worker.tasks import ...` escrito **dentro** de `extrair` — import
  adiado não aparece em `sys.modules` enquanto a função não roda. E o padrão não
  era hipotético: **era exatamente o que o `pacote.py` fazia**. A sonda passou a
  **executar as quatro funções** antes de perguntar.
- **Dois defeitos do meu próprio levantamento:** a varredura procurou pelas
  **funções** do SRT e não pelas **constantes**, então `_RE_SRT_TEMPO` em
  `pacote.py` não apareceu e o worker quebrou no primeiro teste depois da
  remoção; e escrevi "cobertura 84,2% → 84,3%" no plano **antes de medir**.

**Achado de lado:** `_EXT_SRT` estava definido e **nunca era lido** em lugar
nenhum da árvore. Saiu junto e não foi recriado — recriar seria mover lixo de
lugar.

## Duas pastas de material de cliente estavam fora do `.gitignore` (✅ 2026-08-15)

`outputs/` e `.tmp_alpha_review/`, nascidas na medição da Operação Alpha,
guardavam trechos do curso — a planilha de marcação, o `.ndjson` de inspeção e o
`values.json` da conferência visual. **Um `git add -A` as teria versionado.**

`*.png` cobria os prints e `*.xlsx` cobria a planilha; `values.json` e
`*.inspect.ndjson`, que carregam **o mesmo texto**, não eram cobertos por nada.
É o defeito que o comentário do próprio `.gitignore` descreve desde 2026-08-02, e
desta vez já tinha acontecido. As duas entraram **como pasta**; nada foi apagado.

## A CI ficou vermelha de novo, e a variável nova era minha (✅ 2026-08-15)

`LOG_MAX_CHARS` nasceu em `app/core/log.py` (Etapa 12) e não foi declarada no
`.env.example`. O `verificar_env` (OPS-6) acusou **no primeiro push** — que eu
não fui olhar. É o "botão invisível" que o próprio OPS-6 nomeia: existe, muda o
comportamento e quem faz deploy pelo repositório não sabe que existe.

**O dano foi pequeno, e o motivo vale mais que o defeito:** o passo falhou em
**46º de 50**, e só **um** passo real ficou cinza. Nas duas vezes anteriores
desta família (CI-1 em 05/08 e a de seis pushes em 12/08) o que quebrou era o 12º
de 39 e o 5º de 51, e dezenas de verificações não rodaram. A diferença é a ordem
estabelecida naquela lição — passos caros e de navegador no fim. **A ordem não
impede o vermelho; ela limita o que o vermelho esconde.** O que faltou continua
sendo olhar o resultado: a §10 do `verificar.py` existe para isso e não foi
rodada antes do push.

## O que o sistema faz com os dados, mapeado (Etapa 9 — ✅ 2026-08-14)

Inventario de 15 categorias, **sem apagar, mover ou rotacionar nada**:
[INVENTARIO-DE-DADOS.md](docs/tecnico/INVENTARIO-DE-DADOS.md). Tres achados:

- **dois backups de `.env` contem segredo AINDA VALIDO** — um deles com os tres
  (Anthropic, Gemini e `SECRET_KEY` atuais), e **criado por mim** ao fazer copia
  antes de editar o arquivo. O procedimento esta certo e o efeito colateral
  tambem e real: toda vez que se protege o `.env` de um erro de edicao, nasce
  uma segunda copia do segredo em texto puro. A saida nao e parar de fazer
  copia — e a copia nao conter o segredo;
- **o OPS-7 tem uma segunda metade**: `GUIAS_DIR` continuou em
  `tempfile.gettempdir()` quando o `SCORM_TEMP_DIR` saiu de la em 04/08. Os dois
  guias registrados apontam para **arquivos que o Windows ja apagou**;
- **retencao prometida ≠ executada**: 14 revisoes sem prazo (todas `Falha`, duas
  com 45 MB cada), e `limpeza.py` so roda a mao.

Plano de 8 acoes proposto, **nenhuma executada** — as que apagam dado esperam
autorizacao item a item.

## A IA marcava o que podia ser escrito no pacote (APL-1 — ✅ 2026-08-14)

Pedido do responsável: *"audite e fortaleça a política local que decide quais
sugestões podem ser aplicadas. Não confie somente no campo objetivo devolvido
pela IA"*. A auditoria achou o furo antes de escrever qualquer linha.

**`CATEGORIAS_OBJETIVAS` existia desde a v1.1 e nunca era consultada na decisão
de aplicar** — servia só para escolher a aba da tela. A barreira olhava o campo
`objetivo` **que a própria IA devolve**, mais visual, JavaScript e âncora.
Medido no banco, 2.230 apontamentos: **1.332 são editoriais** (Clareza, Tom,
Fluidez, Coerência, Repetição, Sintaxe, Qualidade Instrucional), **65 vieram com
`objetivo=true`** e **52 passavam todas as barreiras** — seriam gravados no
pacote do cliente com aprovação em massa. Entre eles, uma frase inteira
traduzida do inglês (`"Here are some useful links…"` → `"Aqui estão alguns
links…"`) e trocas de gênero de sigla (`o PDD` → `a PDD`).

**A regra que fica: um campo preenchido pelo modelo não pode ser a única
autorização para escrever no arquivo de outra pessoa.** O `objetivo` continua
valendo como sinal; deixou de valer como permissão.

- **`app/services/politica_aplicacao.py`** — matriz por **categoria × origem ×
  portador**, com **três níveis** em vez de sim/não: `apenas_sugestao`,
  `individual` (só com aprovação daquele item) e `em_massa`. O terceiro nível
  existe por causa do MED-2: a #33 tem 210 aceitos e **4** registros de auditoria
  de triagem — 210 decisões saídas de ~4 cliques.
- **Efeito medido: 52 → 0 editoriais aplicáveis.** Dos 2.230: 1.596 apenas
  sugestão, 514 individual, **120 em massa** (119 Regra do Cliente com termo
  cadastrado + 1 do ORT-1). A ação em massa deixou de alcançar tudo e passou a
  alcançar só onde a substituição foi definida por regra, não por julgamento.
- **A origem erra para o lado seguro:** detectada pelos marcadores que as camadas
  já escrevem (`[Vocabulario]`, `[Integridade]`, a citação da regra do Acordo);
  o que não for reconhecido vira `ia`, o tratamento mais restritivo. E **citar a
  regra É o critério do ORT-1** — correção determinística que não explica qual
  regra aplicou não ganha aprovação em massa.
- **Está no caminho real, e isso foi conferido:** `POST /revisoes/{id}/aplicar` →
  `pacote.separar_aprovados` → `auto_aplicavel` → `politica_aplicacao.avaliar`.
  Não é capacidade sem consumidor, que é defeito conhecido daqui.

`testar_politica_aplicacao` (**79 verificações**, na CI) planta `objetivo=true`
de propósito em cada categoria editorial e exige a recusa — inclusive nos dois
casos reais tirados do banco. Seis mutações, seis acusadas. **Nenhum teste
existente precisou mudar**: a política é compatível com tudo que já era esperado,
e só fecha o que ninguém havia escrito. Decisões na
[v3.8](docs/requisitos/REQUISITOS-v3.8.md).

## O system prompt passou a ter versão (PRO-1 — ✅ 2026-08-12)

Pedido do responsável, depois de congelar a baseline: versionar o prompt
linguístico, com o v1 preservado, um v2 novo, seleção explícita, gravação na
revisão e rollback. **Nada de schema, modelo, filtro, dedup ou agrupamento foi
tocado** — era exigência do pedido e é a condição para a comparação significar
algo.

**Por que agora, depois de meses de "o prompt NÃO foi tocado":** o que destravou
não foi coragem, foi ter contra o que comparar — o gabarito de regressão (MED-4)
e a [baseline congelada](docs/tecnico/BASELINE-PROMPT-V1.md), que fixou os
números do v1 antes de qualquer alteração (recall 47,8%, precisão 79,4%,
US$ 0,5417, lote 100, `claude-sonnet-5`, commit `0179da3`).

- **`app/services/prompts.py`** — o texto saiu de `tasks._montar_system_prompt`
  para um módulo próprio. O **v1 está byte a byte preservado** (sha256
  `8b45986c…`, conferido contra o valor congelado antes e depois do refactor) e
  **continua sendo o padrão**. O v2 tem sha256 `023d1c98…` e é 1.465 chars maior.
  A formatação de regras/categorias/critérios **não mudou de lugar** — é o que
  permitiu preservar o v1 sem mover mais nada.
- **O v2 acrescenta dois blocos e nada mais** (desde o PRO-3 de 2026-08-17 são
  **quatorze** verificações e o sha é `8d5b8536…` — ver a seção da trilha
  linguística acima)**:** as treze verificações que o modelo
  deve fazer **silenciosamente** por fragmento (com `uso e AUSÊNCIA de artigos`,
  `prefixação` e `regência nominal` nomeadas de propósito — são as famílias que
  deram **zero nas três revisões medidas**) e o núcleo de instrução sobre
  evidência, trecho mínimo, o que **não** é erro e quando `objetivo` pode ser
  `true`. Mais a linha que protege o schema: a verificação é silenciosa e a
  resposta não devolve nada além dos apontamentos.
- **Seleção por `IA_PROMPT_VERSAO`, lida a cada tarefa** — trocar não exige
  reiniciar o worker, e o rollback é uma palavra. **Versão inexistente FALHA a
  revisão** em vez de cair no v1 em silêncio (assimetria do MOD-1: ausência é
  estado legítimo, valor errado é engano que precisa aparecer), e nenhuma
  chamada paga acontece.
- **`revisoes_scorm.prompt_versao`** (migração `b53507dd5827`), resolvida e
  gravada **antes da primeira chamada**: se a IA falhar, a revisão ainda registra
  com qual prompt tentou. Nulo = revisão anterior ao versionamento, sem
  preenchimento retroativo. Reversibilidade provada numa cópia (54 revisões e
  2.230 apontamentos preservados, `integrity_check` ok, zero FK órfã).

**A trava do prompt deixou de ser relativa, e isso corrige uma afirmação antiga
deste arquivo.** O `testar_regras` §6 comparava banco × mock: provava que as duas
**origens de regra** dão o mesmo texto, não que o texto é o de sempre — editar o
corpo mudava os dois lados juntos e ficava verde. Agora a **§6b trava sha256
absoluto de cada versão, separadamente**, mais o padrão, a seleção, a recusa de
versão inválida e oito marcadores exclusivos do v2 que **não vazaram** para o v1.
E a **§7 do `testar_e2e`** compara o prompt que o dublê **recebeu** com o que
`prompts.montar` produz, nos dois sentidos, e exige a coluna preenchida.

`testar_regras` 59 → **80**; `testar_e2e` 95 → **107**; `testar_ia` segue **152**
(schema intocado, que é o que se queria).

**O v2 ainda NÃO rodou com IA real, e o padrão não mudou.** Medir exige v1 e v2
**na mesma rodada, com repetição** — senão o resultado cai dentro dos 8,7 pontos
de ruído de rodada medidos na v3.6. Decisões na
[v3.7](docs/requisitos/REQUISITOS-v3.7.md).

## O tamanho do lote medido: manter 100, e a hipótese caiu (MED-8 — ✅ 2026-08-12)

Experimento controlado pedido pelo responsável, executado com autorização dele
na conversa: 20 × 50 × 100 fragmentos por lote, **duas execuções cada**, mesmo
pacote, mesmo prompt (sha256 conferido), mesmo modelo, mesmos filtros, mesma
dedup, mesmo gabarito. **Custo real US$ 4,03** em 72 chamadas.

| | lote 20 | lote 50 | **lote 100** |
|---|---|---|---|
| apontamentos | **48,0** | 26,0 | **26,5** |
| recall médio | 37,0% | 32,6% | **39,1%** |
| desvio entre execuções | **9,2 pp** | 3,1 pp | **0,0 pp** |
| piso de precisão | **16–19%** | 26–32% | **32–36%** |
| entrada · saída (tokens) | 51.053 · **66.014** | 50.585 · 50.958 | 50.441 · 51.146 |
| custo · latência | **0,7811** · 150 s | 0,6169 · 170 s | **0,6157** · 280 s |
| lotes perdidos · `objetivo_indevido` | 0 · **1** | 0 · 0 | 0 · 0 |

**Decisão: manter 100 — nenhuma mudança de configuração.** E a justificativa não
é "acha mais", porque com n=2 a faixa do lote 20 (30,4–43,5%) **engloba** o ponto
do 100: é *empata em recall gastando 21% menos, emitindo metade das linhas para
triar, com a menor variabilidade dos três e zero risco de escrita indevida no
pacote*.

**A hipótese que motivou o pedido caiu, e as três surpresas valem mais que a
escolha:**

- **a entrada NÃO cresce com lotes pequenos** — 51.053 contra 50.441, 1,2% de
  diferença. O `cache_control: ephemeral` do prompt já resolvia; quem manda no
  custo é a **saída**, 5× mais cara. A conta que eu havia estimado estava errada
  pelo motivo certo: previa 22 reenvios de prompt caros, e o cache os torna
  irrelevantes;
- **o lote 20 é mais falador, não mais atento:** 48 apontamentos contra 26,5,
  achando menos por apontamento (piso de precisão 16–19% × 32–36%), e o **único
  `objetivo_indevido` das 6 execuções** — apontamento que nasceria
  auto-aplicável num caso sem correção única segura, logo seria **escrito no
  pacote do cliente**;
- **a latência inverteu:** o lote 100 é o mais lento (280 s × 150 s), porque com
  paralelismo 6 as 22 chamadas curtas terminam em 4 ondas enquanto as 5 longas
  gastam o tempo gerando saída serialmente.

**Segunda rodada (MED-9), acima de 100:** 100 (controle), 150 e 200, duas
execuções cada, US$ 3,12. **Acima de 100 não há ganho — há perda:** apontamentos
caem 28,5 → 20,0 → 17,0 e o recall cai com eles (30,4% → 21,7% → 23,9%). O custo
cai também, mas por motivo ruim: paga-se menos porque **se recebe menos
revisão**. Zero lotes perdidos até 200 — o truncamento que eu temia não
apareceu. **A hipótese original estava certa pela metade:** atenção diluída
acontece **acima** de 100; abaixo, o que aumenta é a verbosidade, não a atenção.

**O CONTROLE DIVERGIU, e é o achado mais importante das duas rodadas.** O mesmo
lote 100, mesmo pacote, mesmo prompt, ~35 min depois: **39,1% na rodada 1 e
30,4% na rodada 2** — 8,7 pontos, com a faixa da rodada 2 (26,1–34,8%) sem
alcançar o ponto da rodada 1. Sem o controle eu teria comparado 150 e 200 contra
os 39,1% da rodada anterior e concluído que lotes grandes são muito piores do que
são, atribuindo à variável do experimento uma diferença que é **de rodada**.

Duas regras de método que ficam, e valem para todo experimento futuro:
**comparação só vale dentro da mesma rodada**, e **todo experimento repete uma
configuração já medida como controle** — é o que separa "esta configuração é
diferente" de "hoje o modelo está diferente". Junto com a
variabilidade interna (27% dos casos perdidos mudam entre execuções idênticas),
isso enterra a possibilidade de decidir configuração com execução única — o que
inclui o MED-5, mexer no prompt.

**A validação do arnês veio antes de qualquer conclusão.** O experimento
reproduz a #53 real no volume (27 apontamentos da IA; 28 e 25 nas execuções) e
fica 2 casos abaixo no recall. Não é defeito do arnês: os fragmentos de
`TERM-01`/`TERM-02` (*"Ratios de Balanço"*) **foram enviados** nas duas execuções
(índices 73 e 103) e o modelo não os apontou, enquanto na revisão real apontou os
dois.

**Custo total da investigação: US$ 7,15** em 12 execuções e 94 chamadas. O 100
venceu em recall nas **duas rodadas independentes**, contra quatro alternativas
(20, 50, 150, 200), e tem o melhor custo por ponto de recall em ambas — o nível
absoluto muda entre rodadas, a **ordem** não mudou.

**O gasto não entra no teto mensal, e está declarado:** `registrar_consumo` soma
por revisão e o experimento não cria revisão. Agosto/2026 na Anthropic: US$ 10,50
no banco + US$ 4,03 do experimento = **US$ 14,53** de US$ 50.

Decisões e as duas correções do próprio arnês (gravação incremental depois de a
conta sem crédito matar a primeira tentativa; e o laço extraído de `main` porque
duas mutações passaram verdes contra **grep de fonte**) na
[v3.6](docs/requisitos/REQUISITOS-v3.6.md).

## O MARC-1 medido com IA real, e a baseline que substitui a anterior (✅ 2026-08-12)

Pedido do responsável: comparar a revisão nova (MARC-1 ativo) contra a anterior
ao MARC-1, contra o gabarito e contra as revisões Anthropic e Gemini, medindo 13
grandezas. **A comparação tem uma variável só, e isso foi verificado antes de
qualquer número:** o system prompt das quatro revisões tem o **mesmo sha256**
(`a4a85374…`, 5.497 chars, 16 regras, reconstruído do `regras_snapshot` de cada
uma), e em 2026-08-12 havia **um** commit em `app/` posterior à #49 — o PROV-1,
que não toca o caminho de texto. A diferença entre #49 e #53 é exatamente o
commit do MARC-1.

| | #46 Gemini | #49 sem MARC-1 | #53 com MARC-1 |
|---|---|---|---|
| **recall** (gabarito, 23 casos) | 17,4% | **13,0%** | **47,8%** |
| **recall** (marcação humana, 27) | 18,5% | 25,9% | **55,6%** |
| ruído nos apontamentos | 25 (55%) | 23 (53%) | **7 (20%)** |
| apontamentos da IA | 21 | 20 | **27** |
| tokens de entrada | 54.099 | 59.803 | **50.441** (−15,7%) |
| custo · duração | 0,39 · 2,2 min | 0,58 · 4,0 min | **0,54 · 4,3 min** |

- **O MARC-1 não reduziu apenas ruído — mudou o que a IA acha.** Jaccard de
  **20%** entre #49 e #53 (mesmo modelo, mesmo material, mesmo prompt), com **19
  lugares exclusivos da #53 contra 4 da #49**. Entre #46 e #49, ambas sem o
  filtro, o Jaccard é 57% — confirmando os 62% da v3.3. Ou seja: não é a mesma
  lista sem as linhas ruins.
- **Precisão 79,4% (27/34) e 100% considerando só a IA (27/27).** Os **7 falsos
  positivos são todos das camadas determinísticas** — 6 do ORT-2 (`config`,
  `json`, `missao-card`, `ilustracao`, `desalavancagem`, `hud-progress-label`) e
  1 da integridade (`assets/video/bg-capa.mp4`). Nenhum é auto-aplicável; o
  custo deles é linha na triagem. **Correção a uma leitura da v3.3:** o ruído
  daquela comparação vinha em maioria do ORT-2 (23 dos 25 na #46), não da IA.
- **A atenção diluída ganhou força como causa parcial e perdeu como explicação
  completa:** **artigo 0/3, construção sintática 0/3 e prefixação 0/1 nas TRÊS
  revisões**. Sete casos insensíveis a provedor e a ruído — o que resta ali é o
  limite de prompt (hipótese 2 da v3.3), agora **isolado e com os casos
  nomeados**, em vez de misturado.
- **Ainda há código chegando à IA, e está medido:** 13 dos 436 fragmentos
  enviados (2,8%) contêm marcação, contra 62 de 498 (12,4%). Os que sobram são
  os que o MARC-1 recusa descartar de propósito, por terem texto legível junto
  (`node tooling/build.js <id-da-pasta>`).
- **Existe texto real descartado: um caso.** `check-list` → `checklist` vive
  dentro de anotação de node do Figma, que o PROD-1 descarta — 1 dos 27 erros
  marcados. O comparador o classifica em lista própria, porque o conserto é no
  filtro, não no prompt.
- **Segundo material confirma a direção** (#54, `3971_pre-work`, 2026-08-12):
  566 → 492 fragmentos (−74 de marcação), 29 apontamentos, 31% de ruído — todo
  do ORT-2.

**A latência É derivável, e a ficha de 2026-08-11 errou ao dizer que não.**
`revisoes_scorm` não tem coluna de conclusão, mas `apontamentos.data_criacao`
existe: a diferença até o último apontamento dá a duração com precisão de
segundo. O erro foi não ter olhado a tabela filha.

**Nada de `app/` foi tocado nesta rodada** — prompt, schema, lote, modelo,
filtros e contexto estão como estavam, de propósito: a comparabilidade desta
baseline é o ativo mais novo do projeto. As três correções que a medição sugere
ficam registradas e não executadas na [v3.5](docs/requisitos/REQUISITOS-v3.5.md),
com a baseline completa e a lista dos **12 erros ainda perdidos**.

## O resultado humano virou gabarito de regressão (MED-4 — ✅ 2026-08-11)

A marcação às cegas das 522 linhas e a tabela da comparação de três revisões
existiam como planilha de cliente e prosa em `.md`. Nenhuma das duas responde,
na revisão seguinte, *"os erros que já sabemos que existem continuam sendo
achados, e continuam sendo corrigidos do jeito certo?"*.

- **`fixtures/gabarito-linguistico.json`** — 24 casos positivos e 17 negativos,
  cada um com trecho literal, correção esperada, se há **uma** correção segura,
  se pode nascer objetivo, alternativas aceitáveis e **as reescritas que devem
  ser recusadas**. Cobre concordância verbal e nominal, regência, artigo,
  singular/plural, prefixação e construção sintática.
- **O veredito não é binário:** `regressao` (propôs uma reescrita da lista de
  rejeitadas — pior que não achar, porque vem com aparência de conserto),
  `objetivo_indevido` (nasceria `objetivo=true` sem correção única segura, logo
  seria **escrito** no pacote), `achado_sem_correcao`, `achado`, `perdido`.
- **Duas correções ao resultado humano**, registradas no arquivo: o diagnóstico
  de CV-01 estava na **linha vizinha** à do erro (o que fazia o acerto da #53
  contar como falso positivo), e `Alavancagem super baixa` não havia sido
  marcado por ninguém — era o único caso de prefixação do material.
- **Três achados saíram da construção:** o gabarito exigia `checklist` como
  correção **objetiva**, e o VERO não lista a palavra (o sistema escreveria algo
  que a sua própria camada de dicionário contesta em seguida); medir o descarte
  pré-IA no fragmento mínimo dava verde sem provar nada, porque o PROD-1
  reconhece a anotação do Figma pelo cabeçalho ancorado em `^` (daí o campo
  `trecho_hospedeiro`); e `"…gera"` é substring de `"…geram"`, então a frase
  corrigida inteira "aparece" dentro da errada e o comparador aprovava uma
  sugestão que não mudou nada.
- `testar_regressao_linguistica` (106 → **109 verificações**, na CI), validado
  por **nove mutações**, todas acusadas.

**Antes disso, o arnês do MED-1 não casava nada no material real** (✅
2026-08-11, commit `e9b1c43`): **0 de 43** apontamentos da #49 e 0 de 74 da #52.
A âncora chega como **dict Python** no fragmento reextraído e como **string
JSON** no apontamento gravado, e a chave era montada com `str()` nos dois lados;
além disso o apontamento aponta um **pedaço de dentro** do fragmento (só 15 dos
39 coincidem exatamente). O comparador teria impresso *"recall 0%"* com
aparência de medição válida. Casamento passou a ser por **sobreposição de
intervalo**: 0% → **100% dos apontamentos com âncora** em #49, #52 e #45. O
`testar_gabarito` ficava verde porque fabricava as duas listas com a **mesma
convenção** — a família do ROB-1, e a segunda vez que ela aparece num arnês de
medição.

## OpenAI entra como terceiro provedor (PROV-1 — ✅ 2026-08-06, fim da noite)

Pedido do responsável: *"adicionar a OpenAI como terceiro provedor compatível
com a camada existente, inicialmente como segunda opinião especializada e
mensurável; depois, se o gabarito justificar, promovê-la a revisora principal
para determinados tipos de análise"*.

- **`ProvedorOpenAI` em `ia.py`, sem dependência nova** (`httpx`, mesma decisão
  do Gemini). Usa a **Responses API** (`POST /v1/responses`), que difere do
  Chat Completions em três pontos e cada um é um jeito diferente de errar: o
  turno vai em **`input`** (não `messages`), o schema em **`text.format`** (não
  `response_format`) e a resposta vem em **`output[]`**. O leitor **percorre**
  o array procurando o item `message` — pegar `output[0]` quebraria no primeiro
  modelo que devolve raciocínio antes, e o dublê do teste planta exatamente
  isso.
- **Modo strict:** exige `additionalProperties: false` e **todos** os campos em
  `required`, em todo objeto. Os nossos schemas já nascem assim, então
  `schema_para_openai` é idempotente hoje — ela existe para o dia em que alguém
  acrescentar campo opcional e a API recusar a requisição inteira com 400 na
  primeira revisão paga.
- **Recusa PDF em vez de fingir:** o formato de documento na Responses API não
  foi confirmado na documentação pública, e chutar o campo daria 400 pago.
  Escolher `openai` para leitura de guia levanta `NotImplementedError` dizendo
  qual provedor usar. Ignorar o documento faria a IA "ler" um guia que nunca
  recebeu e devolver regras inventadas — família do "Concluído Parcial com zero
  apontamentos".
- **`usage` foi o único campo do contrato que a documentação não mostrou por
  extenso.** Se vier com outro nome, o consumo fica **zero e o log avisa alto**
  — zero silencioso é o defeito que o P0.12 existe para impedir, porque é esse
  número que o teto mensal soma.
- **Entrou de graça na camada:** a tela do CFG-1 lista os provedores da
  **fábrica**, o teto `IA_TETO_USD_<PROVEDOR>` já era genérico, e o MOD-1 só
  precisou do prefixo `gpt-`. **`o` sozinho NÃO entrou** — uma letra casaria com
  modelo de qualquer fornecedor futuro.
- **Modelo padrão é o INTERMEDIÁRIO** (`gpt-5.6-terra`, US$ 2/12), não o topo de
  linha: comparar contra Sonnet 5 (US$ 2/10) e Gemini Flash (US$ 1,50/9) exige
  faixa de preço parecida, senão a medição diz qual orçamento é maior. Nome
  completo e não alias — alias muda de destino sem aviso.

**O papel é segunda opinião, e promover exige número.** Não precisa de código:
a OpenAI já é escolhível **por tipo** (texto/telas/guia) na tela, e
`ia_provedor`/`ia_modelo` congelam o que valeu em cada revisão. O que falta para
promovê-la a principal é o gabarito (P2.7) ou, como ponte, as 13 correções do
ChatGPT (MED-3) — sem isso seria trocar de fornecedor por impressão, que é o que
o MED-2 mostrou não funcionar.

**A navegação funcional fica em módulo separado** (diretriz do responsável, e
não limitação): custo de outra ordem, aprovação diferente e **autoridade
diferente** — "reprovado para publicação" fala de release, o nosso relatório
fala de redação. Continua sendo o P6.4.

**Dois testes afirmavam o mundo com dois provedores:** o `testar_custos` exigia
`["anthropic", "gemini"]` (o painel já mostrava três — era o teste que errava,
e passou a comparar contra a fábrica) e o `testar_admin` usava `openai` como
exemplo de *provedor inexistente*, escrito no dia anterior. **Exemplo de
inválido tem de ser inválido por construção**, não por ainda não termos chegado
lá. Decisões na [v3.4](docs/requisitos/REQUISITOS-v3.4.md).

## Metade do relatório era código (MARC-1 — ✅ 2026-08-06, noite)

Pedido do responsável: *"fiz uma revisão usando o Gemini, outra usando a
Anthropic e outra usando o ChatGPT. Compare as três e melhore o nosso sistema"*.
Mesmo curso (**Operação Alpha**, SCORM, 48 telas). Análise inteira em
[COMPARACAO-TRES-REVISOES.md](docs/produto/COMPARACAO-TRES-REVISOES.md).

**O achado:** das 45 linhas do Gemini, **23 (51%) eram identificador de código**
— `hud-player-name`, `stage-fg`, `titulo-bloco-id` — apontado como erro de
ortografia. No Claude, 22 de 43. Os mesmos.

**A origem não é a IA nem o dicionário: é a extração.** `_extrair_de_js` recolhe
as strings do JavaScript, e num curso de autoria própria boa parte delas é
template HTML (`'<p class="hud-player-name">'`). Depois disso a cadeia funciona
**como projetada** — o ORT-2 não acha "hud" no VERO, a IA confirma, o revisor
recebe a linha. **Terceira vez desta forma, sempre com fonte diferente:** player
do Storyline (08-01), instrução de produção (PROD-1), agora sintaxe da
linguagem. A regra: *todo extrator novo traz ruído próprio, e é sempre texto que
existe no arquivo e não existe para o aluno.*

- **`app/services/marcacao.py`** — duas condições, **as duas necessárias**:
  sinal positivo de marcação (atributo HTML, seletor CSS, tag aberta sem fechar,
  classe BEM) **e** não sobrar texto legível depois de removê-los. As **duas
  tentativas mais simples foram medidas e falharam**, e ficaram registradas no
  módulo: só o sinal levava junto `<p class="hud-missions-label">MISSÕES
  CONCLUÍDAS</p>` e o `alt` de imagem; exigir texto mínimo comia `MISSÃO 01`,
  `USINA DELTA` e `Seu nome`.
- **Descarta ou mantém, inteiro — nunca limpa.** Limpar mandaria à IA um trecho
  que **não existe no arquivo**, e a ancoragem pararia de achar o lugar: trocaria
  ruído no relatório por ajuste que não aplica.
- **Uma via, dois detectores.** `producao.separar` passou a aceitar detectores
  plugáveis em vez de ganhar um gêmeo: o descarte é declarado em
  `ignorados_json`, e dois caminhos gravando ali divergiriam na contagem.
- **Padrão novo no PROD-1:** anotação de node do Figma (*"Tela 16, node 130:75 —
  o node ORIGINAL do template…"*), 7 fragmentos, 6% da entrada. As **duas** IAs
  apontaram esses trechos, e apontaram **certo** pelo critério delas — o erro era
  mandar comentário de desenvolvedor para a IA. Exige o par `N:N`: só a palavra
  "node" não basta (`node tooling/build.js` fica de fora, por conservadorismo).
- **Medido:** 522 → 460 fragmentos, entrada de 39.300 → 33.910 caracteres
  (−14%), **11 de 11 identificadores removidos, zero texto real perdido** (16
  provas, incluindo `Raio-X`, `bem-vindo`, `e-mail`). Cinco mutações, cinco
  vermelhas.

**O problema que fica aberto, e é maior:** sete erros de concordância, regência
e artigo que o ChatGPT achou **foram extraídos e enviados à IA** e não viraram
apontamento — *"prazo de recebimento **geram**"*, *"**O** DRE"*, *"Alavancagem
**super baixa**"*. **Recall 2 de 11 (Gemini) e 1 de 11 (Claude)**, verificado nos
três níveis (está no arquivo, o extrator produziu, o lote continha). Duas
leituras possíveis — atenção diluída pelos 51% de ruído, ou limite de prompt — e
**o system prompt NÃO foi tocado**: mexer nele agora misturaria duas variáveis na
mesma rodada, e não daria para saber a qual atribuir a melhora. A hipótese do
ruído é testável de graça na próxima revisão.

**O que só o ChatGPT achou:** quatro **bloqueadores de publicação** invisíveis
para quem lê arquivo — o progresso volta a 05/48, a patente regride na tela
final, a tela 47 declara conclusão sem a missão 5 fechada, o modal da 07 fica
preso sobre a 08. É **P6.4** (QA funcional), decisão de produto ainda não tomada
— que deixou de ser hipótese e virou demonstração. **Gemini × Anthropic: 62% de
sobreposição**, ~15 achados exclusivos de cada, confirmando a execução dupla da
v2.4. Decisões na [v3.3](docs/requisitos/REQUISITOS-v3.3.md).

## Qual IA revisa o quê saiu do `.env` para a tela (CFG-1 — ✅ 2026-08-06, fim do dia)

Pergunta do responsável, logo depois de perder a #47 para o cruzamento:
*"posso configurar o modelo num sistema admin na própria plataforma? Poderia
alterar o provedor e modelo para texto ou tela"*. Escolha dele quando perguntei
o nível: **no Admin, valendo para o sistema, com pares independentes para texto,
tela e guia**.

**Era mais barato do que parecia, e o motivo decidiu o desenho:** provedor e
modelo já eram lidos **a cada tarefa** (`os.getenv` em tempo de chamada), ao
contrário de `IA_VISUAL_ATIVA`, `IA_TAMANHO_LOTE` e `IA_PARALELISMO`, que são
lidos no import. Trocar a origem para o banco não pediu rearquitetura — e a
configuração **passa a valer sem reiniciar o worker**.

- **Tabela `configuracoes_ia`** (migração `c660e12d3a5c`), **uma linha por
  tipo** e não seis colunas numa linha: a Fase 4 prevê transcrição, e um tipo
  novo passa a ser `INSERT`. **Nulo = "não configurado"** e cai para o `.env`;
  a tabela **nasce vazia** de propósito — semear `anthropic` faria o banco
  afirmar uma escolha que ninguém fez.
- **A regra que impede de repetir a #47:** quando o banco define o provedor, o
  modelo vem do banco ou do **padrão daquele provedor** — jamais do `.env`.
  Herdar `IA_TEXTO_MODELO` sob um provedor escolhido na tela reconstruiria o
  cruzamento exato que originou tudo isto.
- **`ia.py` continua sem conhecer o banco:** quem resolve é o chamador, e a
  fábrica recebe dois valores prontos. O MOD-1 segue como última defesa, e **a
  mesma função** recusa no `PUT` — 400 no campo, não revisão morta depois do
  upload.
- **Migração única** para a tabela **e** o valor novo do enum de auditoria:
  separá-las custaria duas recriações de `logs_auditoria` (178 linhas) e, na
  ordem errada, abriria uma janela em que a tela salva e a auditoria é recusada
  **em silêncio** (`auditoria.registrar` engole a falha para não derrubar a
  operação). Reversibilidade provada **numa cópia**.
- **A tela avisa sem bloquear** em dois casos que só apareceriam na próxima
  revisão real: provedor sem credencial (toda revisão daquele tipo falha) e
  modelo fora de `IA_PRECOS_USD` (a revisão fica **fora da soma do teto
  mensal** — o freio do OPS-1 para de contar o que se acabou de ligar). **A
  chave não migra para o banco:** segredo em tabela sai em backup e em dump de
  suporte.
- **Não há nível por cliente/projeto, por decisão:** o gabarito (P2.7) compara
  revisões entre si, e modelo por projeto faria de cada revisão uma
  configuração diferente. `ia_provedor`/`ia_modelo` seguem congelando o que
  valeu em cada uma.

**Duas mutações passaram verdes, e as duas ensinam.** (1) Plantar o defeito da
#47 **dentro do resolvedor** não deixou nada vermelho: o endpoint sempre grava
modelo preenchido, então aquele ramo é **defensivo e inalcançável por produção**
— código defensivo não exercitado é código que ninguém sabe se funciona. (2)
Apagar a consulta à configuração no bloco de texto do worker deixou o
`testar_ia` verde, porque a asserção era **grep de fonte** e a string sobrevivia
nos blocos visual e de parecer — terceira vez desta forma (v3.0). A trava certa
é a **§6 do `testar_e2e`**, que grava a configuração e captura **o que o worker
pede**, nos dois sentidos; a asserção de grep ficou rebaixada a documental, com
o motivo escrito ao lado.

**Achado de lado, e ele vale para todo o projeto:** a lista de exceções do lint
de XSS autoriza **por nome de variável**. Chamei de `selo` um HTML novo e ele
passou herdando a permissão dada em 2026-08-02 a outro código. Renomeado para
`seloOrigem`, e a regra ficou escrita dentro do script: **nome novo para HTML
novo**. Decisões na [v3.2](docs/requisitos/REQUISITOS-v3.2.md).

**A11Y-1 (aberto, declarado com número):** ao acrescentar UI, estendi o script
de navegador para medir a tela de **Cadastro**, que nunca havia sido medida — e
ela **rola de lado em 320 px** (609 px medidos, 45 elementos transbordando nos
formulários antigos). É WCAG 1.4.10, **Must** da RNF-014, e existe desde que o
painel foi escrito. A verificação que falha é escopada à seção nova (que passa);
o defeito do painel é impresso como `[ACHADO]`, para não virar nem falha
silenciosa nem verde enganoso. Corrigir são oito formulários pedindo
`flex-wrap` e `min-w-0` — outro trabalho.

## Trocar de provedor são duas linhas (MOD-1 / OBS-1 — ✅ 2026-08-06, tarde)

Relato do responsável: *"alterei o provedor para antrophic e tentei fazer nova
revisão, mas recebi esse erro"*. O `.env` estava com
`IA_TEXTO_PROVEDOR=anthropic` e **`IA_TEXTO_MODELO=gemini-3.5-flash`** — o
provedor foi trocado, o modelo não. O sistema mandou nome de modelo do Google
para a API da Anthropic: **HTTP 404 nos 5 lotes da #47, 0 token, US$ 0**. A #46,
quinze minutos antes, é o mesmo material no Gemini: `Concluido`, 54.099 tokens.

- **MOD-1 (`ia.py`)** — o cruzamento é recusado em `criar_provedor`, **antes da
  primeira chamada**, e esse é o **único** ponto que serve aos três caminhos
  (texto, visual e guia resolvem modelo sozinhos, mas todos constroem ali). A
  regra é **assimétrica de propósito**: recusa só o modelo cujo prefixo é
  comprovadamente de **outro** provedor conhecido — `claude-next-9` e qualquer
  nome desconhecido **passam**. Lista de modelos válidos seria o óbvio e seria
  pior: envelhece e passa a bloquear modelo novo e legítimo, que é o defeito
  oposto e mais caro. A frase é catalogada em `erros.py` porque sem isso a
  recusa vira **500** no caminho de guia, que responde a um clique. Mais uma
  rede para o que a trava não pega (`claude-sonnet-6` digitado errado, modelo
  aposentado): 404 do fornecedor nas duas formas — `NotFoundError` do SDK e
  `gemini respondeu HTTP 404`. **Sem a marca `"404"` solta**: três dígitos casam
  por acidente numa classificação por substring.
- **OBS-1 (`tasks.py`)** — a mensagem de "nenhum lote pôde ser revisado" era
  **fixa**: a mesma para conta sem crédito, modelo errado e lote grande demais,
  com um *"verifique o provedor"* vago. A causa existia num lugar só, o
  `logger.exception` do worker. Volta nova na família de 2026-08-01: a
  informação não deixou de ser registrada, foi **engolida por um `except` que
  existe por um bom motivo** — um lote perdido não pode descartar os outros.
  `_executar_lotes` passou a devolver as exceções, e a primeira é traduzida por
  `classificar_erro_de_ia`, o mesmo tradutor que o nível da tarefa usa e que ali
  ninguém chamaria, porque a exceção nunca sobe.
- **Não se adivinha o modelo ao trocar de provedor** (decisão): cair no padrão
  do provedor novo faria rodar `gemini-3.5-flash` em silêncio para quem
  configurou `claude-opus-5` — conta e qualidade que ninguém escolheu, e a
  comparabilidade de medição do P2.7 morrendo sem aviso. Recusar é ruidoso e
  reversível; adivinhar é silencioso e não é.

**A mutação que passou verde, e é estrutural:** apagar `causas.append(e)`
deixava o `testar_falhas` inteiro **verde**, porque as seções 4b/4c
**substituem `_executar_lotes`** por um dublê — elas provam o consumidor e não
podem provar o produtor. Quem pegava a coleta era só o `testar_e2e`, e lá o
material gera **um** lote: o `append` do **pool** — o ramo que a #47 percorreu
quatro vezes — não era exercitado por ninguém. Daí a §4d, que chama
`_executar_lotes` de verdade com três lotes.

**E o defeito no meu próprio dublê (nona vez desta família, quarta seguida de
quem mede):** o `testar_e2e` levantava `ErroFornecedorIA(..., status=400)` e o
parâmetro é **`status_http`**. O dublê quebrava na **construção da exceção** —
a seção ficou verde por três dias provando "todos os lotes perdidos = Falha"
com um lote que falhava pelo defeito do teste, não pela recusa de crédito que
ele simulava. `bool(rev.erro)` é verdadeiro nos dois mundos; **asserção sobre
presença não distingue o motivo certo do errado**, e foi só ao exigir a palavra
`credito` que ele apareceu. Decisões na
[v3.1](docs/requisitos/REQUISITOS-v3.1.md).

**Nada disto rodou com IA real.** A #47 é evidência colhida do banco. A primeira
revisão de verdade na Anthropic segue pendente — e é o teste que falta.

## Estado atual (última atualização: 2026-08-06)

- **Pasta do projeto foi movida** de `OneDrive\Desktop\...` para
  `C:\Users\igor_\Documents\Dev\sistema-revisao-ia` — de propósito, para sair da
  sincronização do OneDrive (achado I.2 da auditoria: segredos em `.env` replicados
  pela nuvem). A pasta antiga no OneDrive ainda existe (não foi apagada), mas não deve
  mais ser usada — pode haver dessincronia se alguém rodar os dois lugares ao mesmo tempo.
- **Git**: **dois remotos privados, espelhados, decisão do responsável em 2026-08-26.** A
  **base é `https://github.com/fkinder/sistema-revisao`** (conta do Kinder, quem provisiona
  e sobe para o servidor — é de lá que o deploy sai) e
  `https://github.com/igormag/sistema-revisao-ia` fica como **backup atualizado sempre
  junto**. Branch `master` nos dois. O arranjo é `origin` com **duas URLs de push**: um
  `git push` alimenta os dois, e se um falhar o git reclama — a alternativa (lembrar de
  empurrar em dois lugares) é a que falha em silêncio. `fetch` vem da base.
  **A ordem das URLs não é acidental: a base vem PRIMEIRO**, a pedido do responsável — se
  o backup falhar, o repositório de onde sai o deploy já está atualizado. O inverso
  deixaria o deploy esperando por um problema do backup.
  **Migração feita em 2026-08-26** (commit `ce8e512`): 135 commits, os três SHAs
  conferidos idênticos (local, base e backup) logo depois.
  **Actions fica LIGADO só na base:** o backup é cópia, e a CI ali seria a mesma
  verificação rodando de novo — ~6 min por push consumindo cota, e um segundo sinal
  verde/vermelho para alguém perguntar "qual dos dois é a verdade?". Desligado em
  2026-08-26; religar é
  `gh api -X PUT repos/igormag/sistema-revisao-ia/actions/permissions -F enabled=true`.
  **A §12 do `verificar.py` compara os espelhos** — a proteção contra o risco real do
  arranjo, que é o push ir pela metade e divergir em silêncio. Ela lê as URLs da
  CONFIGURAÇÃO, não de uma lista escrita no código; discordância ENTRE OS REMOTOS é
  vermelha, e commit local não empurrado é informativo — alarme falso ensina a ignorar
  verificação. Provada em cenário isolado com dois repositórios de mentira: 5 casos,
  inclusive a divergência forçada e o "sem espelho".
  **A dívida está declarada, não esquecida:** o repositório canônico mora numa conta
  pessoal de terceiro, então quem pode tornar público, arquivar ou apagar é o dono, não a
  Revvo — o espelho protege o histórico (se o outro sumir, o código continua aqui) e não
  protege o controle de acesso. Mesma família da chave do Gemini em conta pessoal.
  Migração conferida antes de acontecer: 134 commits auditados, **zero material de
  cliente e zero segredo no histórico** (as 117 ocorrências de prefixo de chave são os
  padrões de redação do `log.py` e fixtures do `testar_log.py`). E um achado de lado:
  `git gc` levou o pack de **90 MB para 3,9 MB** — estava sem delta compression.
  **Commit e push fazem parte do processo — ver a regra completa em
  "Commit e push" no fim deste arquivo.** A regra mudou em 2026-08-02: antes exigia pedido
  explícito a cada vez, e o efeito prático era trabalho de um dia inteiro parado em árvore
  suja, com 19 commits nunca enviados ao remoto.
- **Ambiente virtual**: `.venv/` foi recriado do zero nesta pasta (não foi copiado do
  local antigo — venvs do Windows não sobrevivem bem a mudança de caminho). Instalado a
  partir de `requirements.txt`, que inclui `alembic` (faltava antes, foi corrigido).
- **Banco de dados**: `scorm_review.db` (SQLite), migrações Alembic na cabeça
  (`4961ce7f09c5`). Dados históricos preservados (em 2026-08-02: 39 revisões, 812
  apontamentos, 158 logs de auditoria, conferidos antes e depois de cada migração).
- **Integridade referencial ligada (BD-1 / achado A.2 — ✅ 2026-08-02)**: o SQLite nasce
  com `PRAGMA foreign_keys` **desligado, por conexão** — até esta data **todas** as
  FOREIGN KEY do esquema eram decorativas em desenvolvimento, inclusive os
  `ondelete="RESTRICT"` que existem para a trilha de auditoria não virar órfã. Agora um
  listener de `connect` na **classe** `Engine` (`app/db/database.py`) liga o pragma em toda
  conexão SQLite — classe e não instância de propósito: os scripts de verificação criam
  engines próprios e ficariam testando um banco com regra diferente da do app. Só SQLite
  (`isinstance(..., sqlite3.Connection)`), então migrar para Postgres não exige tocar no
  arquivo. **`PRAGMA foreign_key_check` rodado numa cópia antes de ligar: zero órfãos** nas
  14 tabelas — nada de dado precisou ser corrigido. **Efeito colateral que quase passou:**
  o `alembic/env.py` usa `render_as_batch`, que **recria a tabela** para contornar o
  `ALTER TABLE` limitado do SQLite; com a FK ligada isso morre no meio. Ele agora desliga o
  pragma **no evento `connect` do engine de migração**. A primeira tentativa fez isso com
  `exec_driver_sql` depois de `connect()` e produziu uma **meia-migração**: statement pela
  conexão SQLAlchemy abre a transação ("autobegin"), o Alembic deixa de ser quem comita, o
  DDL entra (no SQLite não é transacional) e o `UPDATE alembic_version` volta atrás —
  índice criado no banco e versão dizendo que a migração não rodou. Travado por teste.
- **Índices do dashboard (BD-2 / achados D.3, D.4 — ✅ 2026-08-02)**: migração
  `4961ce7f09c5`, três índices, nenhuma coluna nova. `(usuario_id, status)` em
  `revisoes_scorm` e `(revisao_id, status)` em `apontamentos` — os de coluna única que já
  existiam resolviam metade de cada consulta (achavam as linhas pelo índice e abriam cada
  uma na tabela só para ler o status). Medido com `EXPLAIN QUERY PLAN`: o teto de revisões
  simultâneas passou de `SEARCH ... USING INDEX ix_revisoes_scorm_usuario_id (usuario_id=?)`
  para `SEARCH ... USING COVERING INDEX ix_revisoes_usuario_status (usuario_id=? AND
  status=?)`. O terceiro (`projeto_id` em `usuarios_projetos`) não é sobre dashboard: é a
  **coluna filha de uma FK**, e passou a importar junto com o BD-1 — com a FK ligada,
  apagar um projeto obriga o SQLite a varrer a tabela filha para o CASCADE. **Com o volume
  atual (1 vínculo) o plano não muda** — o planejador varre porque a tabela é minúscula;
  com 9.001 vínculos o índice é escolhido e substitui o *skip-scan* pelo índice da PK.
- **Portão de entrada sob teste (SEG-3/TST-1 / achado A.3 — ✅ 2026-08-02)**:
  `scripts/testar_auth.py`, **96 verificações** de custo zero (TestClient + SQLite em
  memória, sem Redis e sem rede). Era o módulo **menos** exercitado do projeto, e por um
  motivo que se retroalimentava: toda a suíte roda com a autenticação **substituída** por
  `dependency_overrides`, então quanto mais testes o projeto ganhava, menos alguém passava
  pelo login de verdade. O que ele trava não faz barulho: as **três recusas têm de ser
  indistinguíveis** (senha errada = usuário inexistente = conta inativa — comparadas corpo
  a corpo, senão dá para enumerar quem tem conta na Revvo), token de outra assinatura /
  `alg: none` / expirado / `sub` não numérico, usuário desativado perdendo acesso na hora
  (403, porque o estado é relido do banco), senha ausente de resposta, log **e** auditoria,
  e nove formas de header inválido devolvendo **401, nunca 500**. O rate limit (S.3) é
  exercitado com **dublê de Redis**: o Redis real existe na máquina do responsável e não
  na CI, e um teste que dependesse disso ficaria vermelho só num dos dois lugares — a
  mesma armadilha do `testar_parecer`.
- **Cabeçalhos de defesa (SEG-4 — ✅ 2026-08-02)**: `app/core/cabecalhos.py`, middleware
  **ASGI puro** (não `BaseHTTPMiddleware`: só o `http.response.start` é tocado, então o
  streaming do ZIP/XLSX e as `BackgroundTask` seguem intactos). CSP + `nosniff` +
  `X-Frame-Options: DENY` + `Referrer-Policy: no-referrer` + `Permissions-Policy`; HSTS
  **só** quando a requisição chega por HTTPS. **O `'unsafe-inline'` de `script-src` é
  dívida declarada, não descuido:** o JS da tela é um bloco `<script>` inline único, e uma
  CSP sem ele derrubaria a tela inteira — exatamente o efeito da crase perdida de
  2026-08-01. Consequência escrita no módulo: essa CSP **não impede** a execução do payload
  do A.1; impede o que ele faria depois (mandar o token do `localStorage` para fora,
  carregar script externo, postar formulário para outro host, sequestrar as URLs relativas
  com `<base>`). Quitar = extrair o JS para `/static/app.js` e trocar por `script-src
  'self'`. `/docs` e `/redoc` têm política própria (Swagger/ReDoc vêm de CDN) — furar a
  política do sistema inteiro por uma tela de desenvolvimento seria o troco errado.
  `testar_rotas` confere os 4 cabeçalhos nas 34 respostas; a prova de que a tela não
  quebrou foi feita **no navegador** (Edge headless por CDP), com servidor de controle de
  CSP estrita para provar que a detecção pega a violação quando ela existe.
- **Auditoria técnica** (`AUDITORIA-TECNICA.md`): **nota 7,8/10** na rodada de 2026-08-04
  (era 7,1 em 2026-08-01 e 6,4 em 2026-07-27) — a **§14 traz a nota**, e a **§15 é a
  continuação da tarde do mesmo dia** (P0.8 no navegador, N.3 e N.4 fechados; a nota **não**
  foi recalculada lá, de propósito: mexer nela na mesma sessão que escreveu o código seria a
  pior forma do conflito já declarado). A §14 traz o método, as
  12 medições por execução e a **declaração de conflito de interesse mais forte da série**:
  quem avaliou escreveu o código **horas antes**, então os números são evidência
  reproduzível, não veredito, e a confirmação externa continua pendente. A caça começou
  pelo código do próprio dia e achou **dois defeitos meus** — `progresso.tocar()` criado
  sem chamador (o mesmo padrão que eu havia criticado no FEAT-13 poucas horas antes, e o
  teste de `hasattr` foi o que deixou passar) e a **falta de `Cache-Control`**, forma de
  falha que o SEG-7 criou ao partir a tela em dois arquivos: "HTML novo com `app.js`
  velho" falha em silêncio. Os dois corrigidos na mesma rodada; os outros dois (N.3 e N.4)
  fecharam na rodada da tarde — ver a seção própria abaixo. **O que segura a nota
  deixou de ser código:** o `SECRET_KEY` replicado no OneDrive (SEG-5), o gabarito que não
  existe (P2.7) e onde o sistema mora (OPS-4/OPS-7).
  **A.1 (XSS armazenado) foi CORRIGIDO em 2026-08-02** — ver o item SEG-1/SEG-2 abaixo.
  Antes disso: 12 corrigidos, 1 parcial, 15 abertos
  (todo o Crítico, a maior parte do Alto, 3 do Médio) — ver seção 8 do arquivo para a
  tabela completa. Situação atual:
  - **I.2** (Alto) — único "Alto" inteiramente aberto: segredos reais em `.env` sem
    cofre (decisão de infraestrutura, não só código). Recomendação registrada: atacar
    junto com o P0.3 (HTTPS + criptografia em repouso), no marco de deploy real — antes
    disso é chutar a plataforma.
  - **T.2** (Alto) — 🟡 **parcial desde 2026-07-28.** A CI existe
    (`.github/workflows/verificacao.yml`) e roda a cada push as verificações de custo
    zero. O achado estava superestimado: só o `testar_fluxo.py` exige infra e crédito
    real, e ele segue fora da CI de propósito. **Um verde na CI significa "não quebrei o
    que dá para verificar de graça", não "está tudo certo".**
  - **W.4** (Médio) — ✅ corrigido em 2026-07-29, efeito colateral do P7.1.
  - Médios/Baixos ainda abertos: I.3, I.4, V.2, V.3, T.3, T.4, T.5. (D.3 e D.4 fecharam
    no BD-2; A.2 fechou no BD-1; A.3 fechou no SEG-3.)
- **XSS armazenado corrigido, e o defeito travado (SEG-1/SEG-2 — ✅ 2026-08-02)**: o
  achado **A.1** era o seletor de projeto montando `<option>` com `cliente_nome` e
  `projeto_nome` crus, mais `erro.message` cru no ramo de falha. Um cliente cadastrado
  como `<img src=x onerror=...>` executaria script no navegador de todo mundo que abrisse
  a tela de upload. **A causa não foi desconhecimento:** `esc()` já existia e era usada em
  dezenas de pontos — inclusive três linhas acima. Foi esquecimento num lugar, e
  esquecimento não se corrige com atenção. Daí `scripts/verificar_html_seguro.py`, na CI:
  varre os template literals que contêm HTML e exige que todo `${...}` seja
  comprovadamente seguro (`esc()`, `Number()`, literal nosso, consulta em mapa de
  constantes, ou literal aninhado cujas interpolações também passem). Os pontos que ele
  acusou viraram `esc()`/`Number()` de verdade — só três nomes entraram na lista de
  exceções declarada, cada um com o motivo ao lado. **O script se autotesta com 12 casos
  antes de varrer**, incluindo o padrão exato do A.1: lint que parou de reconhecer o
  defeito imprime verde, que é pior que não existir.
- **Teto de custo religado (OPS-1 — ✅ 2026-08-02)**: até aqui o sistema rodava com IA
  paga e **nenhum freio** — `IA_PRECOS_USD` e `IA_TETO_USD_*` estavam vazios, então as 4
  revisões já feitas no Gemini aparecem no painel como "sem preço" (`ia_custo_usd` é
  congelado no momento da revisão e não é recalculado — nulo ali significa "não havia
  preço configurado então", que é a verdade). Preços **conferidos em 2026-08-02 nas
  páginas oficiais**: `gemini-3.5-flash` US$ 1,50/9,00 por milhão (entrada/saída),
  `claude-sonnet-5` US$ 2/10 **em preço promocional até 31/08/2026** — a partir de
  01/09 vira US$ 3/15, e o número no `.env` precisa ser trocado na virada, senão a
  estimativa fica 33% abaixo da conta real. Teto de **US$ 50/mês por provedor**: as 4
  revisões medidas custaram US$ 0,51 no total (~US$ 0,13 cada), então US$ 50 comporta
  ~380 revisões de texto. É **rede de segurança contra engano** (análise visual ligada
  sem querer, laço de reprocessamento), não cota de trabalho — se o uso crescer, suba o
  número em vez de apagar a linha.
- **PPTX/DOCX (P5.1/P5.2)**: suporte completo — extração, aplicação de ajustes,
  validação, download com extensão/MIME corretos. Testado ponta a ponta com upload real
  via API/worker.
- **Regras e critérios (P1.5 — ✅ completo, 5 fatias)**: saíram do código
  para o banco. `regras_estilo` + `criterios_qualidade`, com **quatro níveis de
  precedência resolvidos no banco** — padrão da casa → cliente → projeto → regra efêmera
  da revisão (RF-014/013/051). Também: enum `TipoRegra` (RF-012), categorias ativáveis
  por projeto (RF-042), critérios com sobreposição **campo a campo**, marca
  **não-negociável** que inverte a precedência e **registra o conflito**, e
  `regras_snapshot`/`criterios_snapshot` congelando o que valeu em cada revisão (RF-041).
  O mock de 4 regras virou **seed de demonstração** no `inicializar.py` — migração nunca
  semeia dado fictício. **O system prompt continua byte a byte idêntico** ao anterior ao
  P1.5, travado por teste na CI: mudá-lo invalidaria a comparabilidade de todo o histórico
  de medição. Também: upload de guia de estilo nos 4 formatos **sem dependência nova** (PDF vai
  inteiro para a Claude como documento), com extração de regras candidatas por IA e
  **aprovação humana obrigatória** — candidata nunca vira regra sozinha (RF-011).
  Decisões fatia a fatia em `docs/requisitos/REQUISITOS-v1.6.md`. **O que falta é a UI: é o P1.6** —
  hoje cadastrar regra ainda exige SQL.
- **Documento de segurança e multi-provedor de IA**
  (`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` / `.pdf`): cobre a política de retenção de
  dados da Anthropic vs. Google Gemini e uma recomendação sobre usar (ou não) mais de um
  fornecedor de IA para tarefas diferentes (texto vs. imagem). Ainda não implementado —
  é só o documento de decisão.
- **Camada de provedor de IA (P7.1 / RF-052 — ✅ 2026-07-29)**: a chamada de IA saiu do
  worker para `app/services/ia.py`. `IA_TEXTO_PROVEDOR` (`anthropic` padrão | `gemini`) e
  `IA_TEXTO_MODELO`; `ANTHROPIC_MODEL` continua valendo por compatibilidade e é o que
  decide o modelo da leitura de guia (RF-011), que **não** acompanha a troca de provedor.
  **Comportamento idêntico ao anterior para quem não configura nada**, travado por
  `scripts/testar_ia.py` (78 verificações de custo zero, na CI) — inclusive o turno de
  usuário byte a byte. Também: `ErroProcessamento`/`RevisaoCancelada` desceram para
  `app/core/erros.py` (re-exportadas por `tasks.py`, nada quebrou), o schema é **traduzido**
  para o dialeto do Gemini em vez de duplicado, e o achado **W.4** fechou de brinde.
  **O adaptador do Gemini JÁ rodou contra a API real** (revisão #33, 2026-08-01: 64.467
  tokens de entrada, 26.453 de saída, 210 apontamentos num PPTX) — a afirmação anterior
  de que ele "nunca rodou" ficou desatualizada e foi corrigida em 2026-08-01. Decisões em `docs/requisitos/REQUISITOS-v1.8.md`;
  como trocar de provedor, na §6 de lá (atenção: **reiniciar o worker**).
- **Edição manual do ajuste (RF-035b — ✅ 2026-07-30)**: o revisor reescreve a sugestão na
  tela e **o texto dele entra no pacote**. `motivo_nao_aplicavel` passou a aceitar *objetivo*
  **ou** *editado por humano* — o bloqueio de subjetivo existia por não confiar na redação da
  IA, e isso cai quando quem escreveu foi uma pessoa. **Visual, JS e sem-âncora continuam
  bloqueados** (não são sobre redação, são sobre lugar seguro para escrever). `sugestao_original`
  guarda o texto da IA e vai para o XLSX. Auditoria própria (`apontamento.editar`). Migração
  `d3cbc6e0a5ed`; `testar_edicao.py` (24 verificações). Decisões em `docs/requisitos/REQUISITOS-v1.9.md`.
- **Cadastro administrativo (P1.6 — ✅ completo, 5 fatias, 2026-07-30)**: clientes e projetos
  ganharam API (`/api/v1/admin/clientes` e `/projetos`) e a seção **Cadastro** na tela, só
  para AdminGlobal. Migração `77b8955661a3` (vocabulário de auditoria do P1.6 inteiro, de
  uma vez — alterar esse enum recria a tabela de auditoria). **Corrigiu um buraco
  silencioso: desativar um cliente não desativava nada** — `validar_acesso_projeto` só
  olhava o projeto, então os projetos do cliente seguiam aceitando upload e gastando IA.
  **Não há DELETE** (desativar preserva histórico) e nome repetido devolve 409 com
  explicação. **Fatia 2:** usuários, papéis e vínculos, com duas travas (ninguém edita o próprio
  papel; o último Admin ativo não pode cair) e senha que nunca aparece em resposta, log
  ou auditoria. **Decisão registrada: NÃO converter `RoleUsuario` em tabela** — os 7
  pontos que olham papel fazem a mesma pergunta ("é admin?"), então um 5º perfil
  não-admin custa só migração de enum (v1.9 §2.1). **Fatia 3:** regras de estilo na tela, com os três níveis e quem vence — a precedência
  (`_obter_regras_ativas`) **mudou do worker para `app/services/regras.py`** para que tela
  e prompt não possam divergir, com teste exigindo conjuntos idênticos.
  **Fatia 4:** critérios de qualidade e categorias por projeto — combinação **campo a
  campo** (o projeto muda o tom e herda o resto), também movida do worker para
  `app/services/criterios.py`; endpoint upsert, campo ausente não apaga valor herdado;
  `categorias_ativas` nulo (todas) ≠ vazio (nenhuma).
  **Fatia 5:** guias de estilo e aprovação de candidatas (RF-011) — o upload **não**
  chama a IA (a extração é botão à parte, com aviso de custo explícito) e candidata
  **nunca** vira regra sozinha; migração `8f2c1a4b7d90` (o valor `guia.enviar` faltou
  no lote da fatia 1). `testar_admin.py` (172 verificações). **P1.6 COMPLETO:**
  cadastrar cliente, usuário, regra, critério e guia não exige mais SQL — ver `docs/requisitos/REQUISITOS-v1.9.md`.
- **Integridade estática do pacote (P6.2 — ✅ 2026-07-30)**: `app/services/integridade.py`
  aponta `src`/`href` para arquivo ausente, mídia com 0 byte, âncora órfã e handler
  chamando função inexistente. Roda para **todo** pacote (não há o que cadastrar), custo
  zero, escopo `Interface` e nunca objetivo. **Conservadora de propósito**: link externo,
  caminho montado por template, método de objeto e global do navegador ficam de fora —
  metade das 23 verificações confere o que **não** deve ser apontado. **Não é QA
  funcional**: não executa o curso nem fala com o LMS (P6.4 segue pendente).
- **Paleta de marca por verificação estática (P6.5 / RF-050 — ✅ 2026-07-30)**: tabela
  `paletas_marca` (migração `cfaaa1e796b7`) + `app/services/marca.py` + cadastro no Admin.
  Acha `#RGB`/`#RRGGBB`/`rgb()`/`val="RRGGBB"` **no fonte** do pacote, normalizando (a mesma
  cor escrita de outro jeito não escapa), e roda depois da IA sobre a pasta já extraída.
  **Nenhum enum novo** — usa `Regra do Cliente` + escopo `Visual`, então o **system prompt
  fica intocado** e o apontamento **nunca é auto-aplicável**. Precedência campo a campo
  (unir as listas impediria liberar uma cor no projeto). **Cobertura parcial declarada em
  três lugares** (apontamento, tela e API): não pega cor em imagem, cor calculada em JS nem
  a aparência final — isso é o P3. `testar_marca.py` (37 verificações).
- **Legendas .srt (Fase 1 — ✅ 2026-08-01)**: é o **único formato aceito que não é
  container** — entra como texto puro, é reconhecido pela **linha de tempo** (não por
  assinatura de bytes) e sai como `.srt`, não como `.zip`. Caminho próprio em quatro pontos:
  `_detectar_formato`/`_parece_srt`, `_extrair_de_srt`, `codificar(COD_TEXTO_SRT)` e
  `_entregar_srt`. **A unidade extraída é o bloco inteiro, não a linha**: legenda é quebrada
  em duas linhas por largura de tela, no meio da frase, e revisar meia frase daria revisão
  ruim. **Número e timestamp nunca são extraídos** — corrigir um tempo dessincroniza o vídeo
  dali em diante. Duas sequências são **recusadas** no texto novo (o formato não tem escape):
  **linha em branco**, que parte o bloco e desalinha toda a numeração seguinte, e `-->`, que
  pode ser lido como tempo. A validação final compara **todas** as linhas de tempo antes e
  depois e reprova o arquivo inteiro se qualquer uma mudou. `testar_legendas.py`
  (26 verificações). **Defeito encontrado no caminho:** a primeira versão da regex não
  reconhecia **nenhuma** legenda gerada no Windows (o `$` do modo MULTILINE não casa antes do
  `\r` do CRLF) — ou seja, teria falhado com quase todo arquivo real. **Ainda não rodou com
  IA de verdade:** o caminho está testado, a qualidade da revisão de legenda não. O system
  prompt não conhece as restrições próprias de legenda (caracteres por linha, tempo de
  leitura), então pode sugerir frase que não cabe na tela — se importar, é critério de
  qualidade por projeto (P1.6), não código.
- **Adaptador de análise visual (Fase 2 — 🔨 iniciado 2026-08-01)**: até aqui o sistema
  **só sabia mandar texto** — `ia.py` montava requisição exclusivamente textual e nenhuma
  linha lia um PNG. Os prints que o cliente já tem eram ignorados no primeiro passo. Agora
  há `Tela` (imagem + textos daquele slide), `SCHEMA_ACHADOS_VISUAIS` e `analisar_telas()`
  nos **dois** provedores: bloco `image` base64 na Anthropic, `inline_data` no Gemini.
  **Método separado de `revisar_lote`, não um parâmetro dele** — são tarefas diferentes,
  com schema e custo de outra ordem, e o caminho de texto está travado campo a campo por
  teste. O **schema visual é diferente de propósito**: não tem `trecho_original` nem
  `sugestao` (não há texto a reescrever), e sim `onde` na tela. Telas são **recusadas antes
  de enviar** (tipo não suportado, vazia, acima de `IA_VISUAL_MAX_BYTES_IMAGEM`) — sem
  isso, uma imagem ruim derruba um lote que já consumiu tokens das anteriores. Provedor sem
  visão levanta `NotImplementedError` em vez de devolver lista vazia, que seria lida como
  "nenhum problema visual encontrado". `IA_VISUAL_PROVEDOR`/`IA_VISUAL_MODELO` (caem para o
  provedor de texto) e `IA_VISUAL_TELAS_POR_CHAMADA` (padrão 4 — imagem custa muito mais
  token que texto). Nada rodou contra API real.
- **Export de tradução do Storyline (Fase 2 — ✅ 2026-08-01)**: `app/services/traducao.py`
  lê o `.docx` que o Storyline gera para tradução — tabela `ID | Type | Source Text |
  Translation` por slide, com o **print da tela** numa tabela de cabeçalho. Duas coisas
  resolvidas de uma vez: **só a coluna `Translation` é extraída** (as outras não são
  revisáveis, e duas são perigosas — o `ID` é o que o Storyline usa para casar o texto na
  reimportação, e o `Source Text` é a base de comparação de quem revisa), e **cada print sai
  casado com os textos daquele slide**. Medido no arquivo real (54 slides): **5.091 → 864
  fragmentos, 1.447 → 515 distintos**, 173 telas com print. O tipo da imagem vem da
  **assinatura**, não da extensão — o Storyline grava PNG como `.bin`. O `r:embed` é `R` +
  hash, **não** `rIdN`: um padrão `rId\d+` não acha imagem nenhuma neste arquivo.
  A análise visual roda no worker (bloco 5d), **desligada de fábrica** (`IA_VISUAL_ATIVA`) —
  173 telas valem várias revisões de texto e ninguém deve descobrir isso pela fatura — com
  teto próprio (`IA_VISUAL_MAX_TELAS`, 60) e consumo gravado no `finally`, como o texto.
  Achado visual vira apontamento de escopo `Visual` e **nunca objetivo**: corrigir layout
  exige CSS. `testar_visual.py` (53 verificações).
- **Pacote publicado para web + abas por tipo de entrega (Fase 2 — ✅ 2026-08-01)**: o
  subformato `html` aceita `.zip` **sem `imsmanifest.xml`** (a publicação "Web" não é SCORM
  e não tem manifesto), reconhecido por um critério simples — existir ao menos um `.html`.
  Não se tenta adivinhar a ferramenta de autoria: a varredura já é genérica, e uma lista de
  nomes conhecidos só recusaria cursos legítimos. `_validar_zip` não exige assinatura nesse
  formato. Na tela, **três abas agrupadas pelo que o usuário recebe de volta** (Roteiro →
  relatório + arquivo corrigido; Curso publicado → só relatório; SCORM → relatório +
  pacote), e não por extensão — antes era uma caixa só e o mesmo botão levava a resultados
  diferentes sem avisar. `testar_visual.py` compara as abas com `_EXTENSOES_ACEITAS`:
  divergir é silencioso nos dois sentidos.
- **Entrada por endereço web (Fase 2 — ✅ 2026-08-01)**: `app/services/baixador.py` +
  `POST /api/v1/upload/url` + campo na aba "Curso publicado". Baixa o curso e monta um
  `.zip`, que entra no **mesmo** pipeline — não há segundo caminho de processamento.
  **Só baixa `.html`, `.js` e `.json`**: imagem e vídeo são a quase totalidade do peso e
  nenhum byte deles seria revisado (curso real da CAIXA: **210 KB em 5 arquivos**).
  Consequência declarada: o pacote montado **não é um curso funcional**, é material de
  leitura. **Primeiro ponto do sistema em que o servidor busca endereço fornecido pelo
  usuário** — sem trava seria SSRF. Defesas: só http/https; o host é **resolvido e o IP
  conferido** antes de conectar (nome público apontando para IP privado é recusado); cada
  redirecionamento é reconferido; `BAIXADOR_HOSTS` opcional; tetos de arquivos, bytes e
  profundidade. Escopo restrito ao **prefixo** da URL — senão `.../gov/v02` arrastaria
  `v01` e `v03` junto. `testar_baixador.py` (30 verificações, **sem rede**).
  **Testado com curso real** (`somosrevvo.kinghost.net/CAIXA/proficiencia/gov/v02`):
  677 fragmentos, 623 distintos, 71% auto-aplicáveis.
  **Builder da Revvo (reconhecedor TEMPORÁRIO):** a página `/preview/project/<id>/public` é
  só uma casca — o curso vem de `/preview/get_page_content/<idioma>/<id>.html`, um por
  página, e o inventário sai do snapshot Livewire embutido no HTML. Usa o `.html` e **não** o
  `.json`: o JSON é a fonte, mas guarda o texto **dentro de HTML embutido**, que iria para a
  IA com marcação junto. A casca é descartada do pacote (não tem curso e viraria ruído). Se o
  formato mudar, devolve vazio e segue pelo caminho genérico — travado por teste. Medido no
  projeto 426: 5 páginas, 67 fragmentos, 55 distintos, ~US$ 0,04. **É contorno:** o destino
  acordado é o Builder expor endpoint próprio para revisão (v2.0 §4.9); quando existir, saem
  ~40 linhas isoladas e marcadas no módulo.
  **Armadilha encontrada nesse curso:** o `config.js` começa com
  `/* GERADO por build.js a partir de config.json — NÃO editar à mão. */`. Como link só
  gera relatório, hoje não há risco; se um dia a aplicação de ajustes valer para este
  formato, escrever no arquivo gerado seria perder o trabalho no próximo build.
- **Parecer andragógico (✅ 2026-08-01)**: as Partes 2 e 3 do prompt do responsável —
  13 critérios de educação de adultos e engajamento — viraram uma **avaliação separada do
  material como um todo**, não apontamentos. A razão: *"o gancho inicial ativa a experiência
  prévia do adulto?"* não tem trecho, não tem âncora e não tem correção a aplicar; como
  `Apontamento` seriam 13 linhas sem botão de aceitar no meio da triagem, e o revisor
  aprenderia a ignorar a seção. Consequências deliberadas: **o system prompt da revisão de
  texto fica intocado** (prompt próprio em `app/services/andragogia.py`), **nenhuma categoria
  nova no enum** e a triagem continua sendo só o que dá para corrigir. Coluna `parecer_json`
  (migração `4b713ba0bf3f`) — coluna e não tabela, porque é documento fechado sobre uma
  revisão, lido sempre inteiro. **Nulo = não gerado** ≠ gerado sem ressalvas. Critério que a
  IA não responde vira **"Não avaliado"**, nunca some nem vira "Atende"; situação fora do
  vocabulário idem; critério inventado é descartado. Material que não cabe é **cortado e o
  corte é declarado** na tela — parecer sobre metade do curso não pode parecer parecer do
  todo. **Desligado de fábrica** (`IA_PARECER_ATIVO`), consumo gravado no `finally`.
  **Cada avaliação tem de citar `evidencia`** — campo obrigatório do schema, mais a instrução
  "se serviria palavra por palavra para outro curso, não escreva". Sem isso o parecer sai
  verdadeiro, genérico e inútil: *"poderia trazer mais exemplos práticos"* vale para qualquer
  material, e uma tela cheia dessas frases custa uma chamada de IA para não dizer nada.
  "Não se aplica" é resposta preferível a avaliação vaga.
  `testar_parecer.py` (54 verificações). Também: `responder_json()` novo na camada de IA —
  método **genérico** ("texto → JSON") nos dois provedores, para não acrescentar um método
  por tarefa; `revisar_lote` e `analisar_telas` intocados.
- **Leitura do guia de estilo (✅ 2026-08-01)**: a extração agora devolve também **o que a
  IA entendeu do documento** — se reconheceu um guia de estilo, resumo, temas cobertos e
  **o que NÃO virou regra**. Existe porque a contagem de candidatas não responde a pergunta
  que quem aprova faz primeiro: *"ela leu o guia certo?"* — 40 regras extraídas de um
  contrato também são 40 regras. Vem na **mesma chamada** que já acontecia (sem requisição
  extra) e aparece **antes** da lista de propostas. Coluna `leitura_json` (migração
  `a3d1082c0226`). Duas travas de leitura: `e_guia_de_estilo` só vira `False` quando a IA
  disse `False` **explicitamente** (campo ausente não pode acender alarme falso), e resposta
  **sem** o bloco `leitura` continua extraindo regras normalmente. O campo `nao_extraido` é o
  mais honesto do bloco: mostra o tamanho do que ficou de fora, para "40 regras extraídas"
  não ser lido como "guia todo coberto".
- **Limite de guia de estilo alinhado à API (2026-08-01)**: 20 → **23 MB**, e o número não é
  escolha nossa: o request da API não passa de **32 MB** e o PDF viaja em **base64, que infla
  ~33%** — 24 MB de PDF já estouram. O valor anterior em `guias.py` (25 MB) era otimista e
  **falhava na API depois de passar pela nossa validação**. Para arquivo maior o caminho não é
  aumentar o número, é trocar o envio embutido pela **Files API** (500 MB) — mas o limite de
  **600 páginas** e o custo por página mordem antes. A explicação está na tela, antes de
  escolher o arquivo.
- **Calibração do ruído de Storyline (2026-08-01)**: `_parece_texto_json` passou a descartar
  duas coisas medidas em curso real de 54 slides — subárvores `stringTables`/`string_table`
  (mensagens **do player da Articulate**, em inglês: "Hide captions (Ctrl+Alt+C)") e valores
  que são **nome de arquivo de mídia** (`btn_home_n.png`, que o Storyline põe em `altText`
  por padrão). Efeito medido: **1.001 → 830 textos distintos (−17%)**, com auditoria
  confirmando **zero** texto de curso removido. O filtro é **por caminho do dado**, não por
  nome de arquivo — a primeira tentativa cortou `paths.js` inteiro por causa do nome e
  teria jogado fora o texto do curso, que é justamente onde ele mora. Um `alt` valendo
  `btn_home_n.png` **é** problema real, mas de **acessibilidade**, não de redação: se virar
  apontamento, o lugar é `services/integridade.py`.
- **A falha chega a quem clicou (✅ 2026-08-01)**: achado encontrado do jeito mais caro —
  o responsável enviou um guia de estilo, mandou extrair e **a tela não disse nada**. A
  causa era mundana: conta da Anthropic **sem crédito**, e a API devolveu 400 com essa
  frase. O serviço gravava `Falha` no banco e **re-levantava a exceção crua**, então o
  FastAPI respondia **500 "Internal Server Error"**. A explicação existia em dois lugares
  — coluna `erro` do guia e log do servidor — e nenhum deles é olhado por quem acabou de
  clicar num botão. **Na revisão era pior**: `revisoes_scorm` não tinha coluna de erro
  nenhuma, e a tela instruía literalmente *"Verifique o terminal do worker para o motivo"*,
  um terminal a que quem usa o sistema quase nunca tem acesso. Agora
  `app/core/erros.py` traduz a recusa do fornecedor (`ErroFornecedorIA` +
  `classificar_erro_de_ia`): **sem crédito → 502**, chave recusada → 502, limite de taxa →
  **429**, documento grande demais → **413**, fora do ar → 502 — e **nunca 500**, porque
  recusa de fornecedor não é defeito nosso. A classificação é por **texto, não
  `isinstance`**: são dois SDKs com hierarquias próprias, e importar ambos acoplaria o
  módulo de erros a bibliotecas que ele não usa. Mensagem não catalogada **degrada com o
  texto original junto** — pior que traduzida, muito melhor que muda. Coluna
  `revisoes_scorm.erro` (migração `47fd63d265f9`, nulável, **sem preenchimento
  retroativo**: nulo = "não registrado", que é a verdade para as 36 revisões anteriores).
  Cancelamento também ganhou motivo próprio — cai no mesmo status `Falha` e antes mostrava
  "algo deu errado" para quem tinha pedido o cancelamento.
  **Terceiro defeito da mesma família, achado no histórico do banco:** quando **todos** os
  lotes falhavam, a revisão terminava como **"Concluído Parcial" com zero apontamentos** —
  foi o que aconteceu com as revisões #34 e #36 (0 tokens, conta sem crédito). Na tela isso
  é indistinguível de *"revisamos e não achamos nada"*, a leitura mais perigosa possível:
  aprova-se material que ninguém revisou. Agora `lotes_perdidos == total` levanta
  `ErroProcessamento`; perda **parcial** continua parcial, porque o relatório existe e vale.
  `testar_falhas.py` (35 verificações).
- **Tudo no Gemini (2026-08-01, a pedido do usuário — sem crédito na Anthropic)**:
  na época o `.env` estava com `IA_TEXTO_PROVEDOR=gemini`. **Voltou para
  `anthropic` em 2026-08-06** (`IA_TEXTO_MODELO=claude-sonnet-5`), a pedido do
  responsável e depois de a conta da Anthropic voltar a ter crédito em 04/08 — a
  troca é o que originou o MOD-1, na seção do topo. Revisão de texto, análise visual e parecer já
  seguiam essa variável; **a leitura de guia (RF-011) não** — era o **único caminho de IA
  fora da camada de provedor**, falando com o SDK da Anthropic diretamente, o que tornava a
  funcionalidade **inalcançável** para quem só tem crédito no Google. Agora ela passa pela
  camada como todo o resto: `Documento` (PDF em bytes) + `responder_json(..., documento=)`
  nos dois dialetos — bloco `document` na Anthropic, **`inline_data` no Gemini (o mesmo
  campo da imagem; não existe bloco `document` lá)**. O PDF continua indo **inteiro**, não
  como texto extraído: guia de estilo guarda regra em tabela e caixa de exemplo, que a
  extração de texto achata. `IA_GUIA_PROVEDOR`/`IA_GUIA_MODELO` caem para o provedor de
  texto; `ANTHROPIC_MODEL` **não vaza** para o Gemini (mandaria nome de modelo Claude para
  a API do Google) e segue valendo na Anthropic. Sem documento, a requisição sai **byte a
  byte como antes** — o parecer usa o mesmo método e não podia mudar de forma.
- **Teto e alerta de custo de IA (P0.12 — ✅ 2026-07-29)**: cada revisão grava provedor,
  modelo, tokens e **custo estimado congelado** (migração `0af810e482bc`, 7 colunas
  nuláveis). `app/services/custos.py` soma o mês por provedor; **avisa em 80% e bloqueia
  em 100%** (429 no upload, antes de gravar o arquivo). Painel somente leitura do Admin em
  `GET /api/v1/admin/custos` + faixa na tela. **Teto vazio = desligado** (`IA_TETO_USD_*`)
  e **nenhuma tabela de preços no código** — vem de `IA_PRECOS_USD`, senão o sistema
  registra tokens e declara "sem preço" em vez de somar zero. Consumo gravado no `finally`:
  **cancelamento e falha também contam**, porque o lote em curso foi pago. `testar_custos.py`
  (54 verificações). Limite honesto, escrito na tela: é estimativa nossa, **não** o saldo do
  fornecedor.
- **Chave do Gemini (2026-07-29)**: criada no Google AI Studio para o **experimento** de
  comparação de provedor (pré-requisito do P7.1/RF-052). Projeto
  `revvo-revisao-ia-teste`. Faturamento habilitado de propósito — no Nível gratuito o
  Google usa prompt e resposta para melhorar produtos (§2.3 do
  `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`); confirmar "Tier 1" antes de qualquer teste com
  conteúdo real de cliente. **Dívida consciente:** a conta é o Gmail **pessoal** do
  responsável, não `@revvo.com.br` — decisão registrada no P7 do `BACKLOG.md`, a troca
  fica para quando/se o Gemini deixar de ser experimento. **De 2026-08-01 a
  2026-08-06 o sistema RODOU no Gemini** (`IA_TEXTO_PROVEDOR=gemini`) — a frase
  original aqui, "o sistema ainda não usa Gemini", envelheceu e foi corrigida em
  2026-08-02; **em 06/08 o `.env` voltou para a Anthropic** e esta linha
  envelheceu de novo. A chave do Gemini continua válida e o adaptador
  exercitado; o que mudou foi qual provedor está ligado.

## A ortografia ganhou base verificável (ORT-1 e ORT-2 — ✅ 2026-08-05)

Nasceu de uma pergunta do responsável: *"qual sua base para revisão ortográfica?
De onde vem essa revisão?"*. A resposta medida era **uma frase** no system prompt
(`tasks.py:1941` — *"grafia conforme o acordo ortografico vigente"*) mais o
conhecimento do modelo configurado. Zero dependência lexical, zero ocorrência de
"VOLP" na árvore. E `ORTOGRAFIA` está em `CATEGORIAS_OBJETIVAS`, ou seja: aquele
palpite era **escrito direto no pacote do cliente** — 131 apontamentos no
histórico, nenhum com segunda fonte.

**O VOLP não tem caminho legítimo de consulta automatizada** (apurado: a página
da ABL devolve **403**, não há API pública nem base distribuível; e
`servbib.academia.org.br/dlp/` é o **DLP**, outra obra, incompleta). O substituto
é o **VERO/hunspell pt_BR** (LibreOffice, LGPLv3+MPL, 3.2.15, 312.368 palavras),
versionado em `app/data/hunspell/` — **derivado do VOLP e NÃO o VOLP**. A frase
honesta para o cliente é *"dicionário oficial do LibreOffice, construído a partir
do VOLP"*, e ela está escrita no módulo, na justificativa de cada apontamento e
na saída do teste.

- **ORT-1 (`app/services/ortografia.py`)** — as grafias que o Acordo aboliu.
  **Duas famílias, e a distinção é o centro:** *padrão* só para sequências que
  **não existem mais** (`qü`/`gü`, `êem`, `ôo`, ditongo aberto + vogal), *lista
  fechada* para todo o resto. A proposta original era "abolir o acento
  diferencial" como regra geral, e **ele tem exceções que ficaram** — `pôde`,
  `pôr`, `fôrma`: por padrão, a regra escreveria `pôr`→`por` e **introduziria
  erro em texto correto**, que é pior que não achar o erro. Roda sobre os
  **fragmentos** (não sobre os arquivos, como `marca.py`) para herdar a ancoragem
  — sem âncora o apontamento não é aplicável, e aplicar é a razão de existir.
  **Três armadilhas recusadas:** `por tanto`→`portanto` (*"trabalhou por tanto
  tempo"*), `mal` + palavra por padrão (`mal-entendido` ≠ "foi mal entendido") e
  `pra`/`né`/`tá`, que são **registro, não ortografia** (ficam para o ORT-3).
- **ORT-2 (`app/services/dicionario.py`)** — o dicionário como **veto, nunca
  gerador**. `suggest()` **não é usado**, e há verificação no fonte exigindo isso:
  devolve `['Revivo','Revoo','Relvo']` para "Revvo" (trocaria o nome do cliente
  dentro do curso), `['Tolineiro','Nestoriano','Estenocline']` para "Storyline" —
  e custou **1.948 s (32 min) para 20 palavras**, o que num curso com centenas de
  nomes próprios não ficaria lento: não terminaria. **O que ele faz de mais
  valioso é conferir a IA:** correção ortográfica cuja palavra original o VERO
  aceita **perde a auto-aplicação** e espera decisão humana.
  **Calibrado no material real** (778 fragmentos da #43): 9 suspeitas, 7 falsas →
  três filtros novos → **2 suspeitas, ambas erro real**. Leitura honesta: os 2
  **a IA já havia achado**, então naquela amostra o ORT-2 não achou nada que ela
  perdeu — o valor está na conferência, e medir recall é o gabarito (P2.7).
  **Ganhou um quarto filtro em 2026-08-06** — o veto por dicionário de inglês
  (ORT-3, seção no topo deste arquivo): a calibração acima foi feita num DOCX de
  Storyline, e num PPTX de assessment corporativo o estrangeirismo voltou como
  **7 de 7 suspeitas falsas**.
- **As duas camadas se contradiziam sobre `fôrma`**: o VERO **não a conhece**, e
  o ORT-2 acusaria justamente a palavra que o ORT-1 protege. Corrigido com
  `EXCECOES_PROTEGIDAS` (uma lista, dois leitores) mais a **validação cruzada**:
  toda correção que o ORT-1 produz tem de existir no dicionário. **Cada camada
  estava verde com a contradição presente** — nenhum teste de peça isolada podia
  vê-la.
- **Dois defeitos meus achados pelo próprio teste:** o padrão de trema não
  reconhecia `freqüência` nem `conseqüência` (depois do trema vem `ê`, não `e`); e
  `IDÉIA` virava `IDeIA` — o apontamento auto-aplicável trocaria um erro de
  acento por um de caixa.
- **Não exercitado com IA real.** O ORT-1 nunca rodou numa revisão paga, e a
  primeira vai **escrever no pacote do cliente**: vale conferir uma amostra antes
  de aceitar em massa. Decisões na [v2.8](docs/requisitos/REQUISITOS-v2.8.md).

## O print do SCORM passa a existir, e a tela custa 1/3 (VIS-1 — ✅ 2026-08-05)

O renderizador capturava a tela, mandava para a IA e **descartava a imagem**.
Medido na revisão #42 (SCORM real): **7 achados visuais legítimos** —
*"contraste extremamente baixo no botão"*, *"botão sobreposto ao losango azul"* —
e **zero print**, nem na tela nem no relatório. Achado sobre a imagem sem a
imagem é inacionável, e indistinguível de "não foi analisado".

Agora vão para `<SCORM_TEMP_DIR>/capturas_<id>/`, com prefixo `render:` em
`captura_ref`. **Nada mudou na persistência**: as telas renderizadas entram no
mesmo mapa `{nome da tela: ref}` que só o DOCX preenchia — esse era o buraco.
`scripts/limpeza.py` conhece a pasta nova (mesma retenção do relatório).

**A conta que desfez o pedido de "compressão":** o custo de token de imagem é por
**RESOLUÇÃO**, não por tamanho de arquivo. O Gemini cobra 258 tokens por bloco de
768×768, e os prints do Storyline são **todos 1920×1080 = 6 blocos = 1.548
tokens**. Converter PNG para JPEG na mesma resolução mantém os 1.548 — economiza
rede, não dinheiro. Em **1280×720 são 2 blocos = 516**.

Medido no material real (40 das 173 telas): **29,0 MB → 2,4 MB (−92%) e 61.920 →
20.640 tokens (−67%)**. No curso inteiro, US$ 0,40 → US$ 0,13 de entrada.
`app/services/imagem.py`, com `IA_VISUAL_LARGURA_MAX` para voltar a 1920 — e
quem voltar deve saber que **triplica** o custo. **Limite declarado:** 1280×720
tem 44% dos pixels, e texto muito pequeno pode ficar ilegível para o modelo;
isso **não** foi julgado contra achado real.

A imagem que a IA analisa é a **mesma** que o revisor vê — guardar a grande e
mandar a pequena faria conferir um achado sobre uma imagem que o modelo não olhou.

**Defeito encontrado no caminho, e não era sobre imagem:** o middleware de
cabeçalhos **sobrescreve** `Cache-Control`, e a rota do print declarava
`private, max-age=3600` — apagado em silêncio desde 2026-08-04. Corrigido no
valor **global** (`no-cache, private`), não excetuando a rota: **toda** resposta
deste sistema é conteúdo de cliente. E a rota deixou de declarar o que não
controla, porque política sobrescrita **mente para quem lê o código**.

## Sair da tela deixou de custar uma revisão (✅ 2026-08-05, noite)

Relato do responsável: *"saí e voltei e perdi uma revisão"*. **Nada havia se
perdido.** A #44 estava íntegra no banco — `Concluido`, **176 apontamentos**
(175 com print), **US$ 1,60** já pagos, material em disco, retenção até
**04/09**. O que não existia era **como chegar até ela**: `revisaoAtual` é uma
variável em memória do JavaScript, e fechar a página a zera.

**`GET /api/v1/revisoes` (RF-022) estava no backend desde o início e a tela
nunca o chamava.** É a família do FEAT-13 (`progresso.tocar()` sem chamador) e
do `REVISAO_REPROCESSAR` no enum sem uso: **capacidade construída sem consumidor
escapa de toda asserção de API** — mil verificações ficam verdes com ela
inalcançável, porque cada uma testa a peça e o que falta é a ligação. Por isso a
verificação decisiva desta rodada **lê o `app.js`**, não a resposta HTTP.

Bloco **"Revisões recentes"** na tela de upload, com **o prazo em cada linha** —
a pergunta de quem chega ali não é "quais existem?", é *"a minha ainda dá?"*, e
um "sim" sem data não responde. Traz também **quantos faltam triar**
(`total_pendentes`, campo novo), que distingue as duas linhas idênticas de fora:
a já triada e a **interrompida no meio**, que é a procurada. Linha expirada
continua aparecendo dizendo "expirada" — sumir sem explicação é o problema que o
bloco existe para resolver. **Reabrir não ganhou caminho próprio:** chama
`iniciarProcessamento`, que já consulta o status e cai em `carregarResultados`;
duas montagens da tela de resultados divergiriam em silêncio.

**Segundo defeito, no mesmo caminho:** a inicialização por **token salvo** — a de
quem fecha e volta — montava a tela **pela metade**. Sem `montarAbasEntrada` (as
abas Roteiro/Curso publicado/SCORM saíam vazias e o `accept` do campo não era
definido), sem o menu Cadastro, sem o painel de custo, sem o e-mail no
cabeçalho. **Duas inicializações divergem em silêncio:** quem testa entrando pelo
login nunca vê o que falta na outra. Agora as duas chamam `iniciarApp()`.

**Terceiro defeito, pré-existente e exposto pela medição:** a tela de resultados
rolava de lado em **320 px** (WCAG 1.4.10, Must da RNF-014) — `468 px` medidos,
causados pelo **nome do arquivo do cliente**, palavra única de 58 caracteres como
`396801_CAIXA_SB_Assessment_RelacionamentoPJATACADO_V02.pptx`. Passava
despercebido porque `semear_banco` usava `curso-acessibilidade.zip`, nome curto
que nenhum cliente manda — **fixture bonito demais mede a tela com o único dado
que não a estressa**, a mesma lição do fixture de DOCX do ROB-1. A correção
exigiu `break-words` **e** `min-w-0`: item de flex nasce com `min-width:auto` e
recusa encolher abaixo do conteúdo, então o navegador nunca chega a tentar
quebrar a palavra. Por mutação, **as duas sustentam o critério** — diferente do
`truncate` do cabeçalho (2026-08-04), que era cosmético.

`testar_e2e` §5 (**+20**, de 68 para 88), validado por mutação: filtro de status
removido → 2 vermelhas; chamada da tela removida (o defeito original) → 1
vermelha. A asserção da tela usa regex exigindo `/api/v1/revisoes` **não seguido
de `/`** (a sub-rota `/{id}/status` sempre existiu) e **não** exige `?limite=20`
literal, que ficaria vermelho num refactor legítimo — alarme falso ensina a
desligar a verificação. Decisões na [v2.9](docs/requisitos/REQUISITOS-v2.9.md).

## A revisão que morria trabalhando (ROB-6/ROB-7 — ✅ 2026-08-05)

- **O watchdog media DURAÇÃO, não silêncio.** Medido na revisão #43: criada
  14:24:50, **declarada abandonada aos 45 min** com a mensagem *"o worker não
  está em execução, envie o arquivo de novo"*, e o worker **terminou às
  15:20:33** com 111 apontamentos e US$ 1,02 pagos. Seguir aquela instrução
  gastaria o dobro. `agora - data_criacao` confunde *"ninguém está trabalhando
  nisto"* com *"isto dá trabalho"*. **O irônico:** a medida certa já existia — o
  ROB-4, do dia anterior, criou `segundos_de_silencio()` e a ligou só no aviso
  dos 5 min. Agora as duas decisões leem o mesmo número, e a mensagem depende da
  fonte (com batida: "começou e parou"; sem: "rode o worker"). Validado por
  mutação — e as verificações que já existiam continuavam **verdes** com o
  defeito, porque "sem batida → encerra" passa nos dois desenhos.
- **A análise visual era uma fila de um** enquanto o texto rodava com
  paralelismo 6. `IA_VISUAL_PARALELISMO` (padrão 6, a pedido: *"a análise visual
  será rotina"*), com os achados remontados na **ordem dos lotes** — relatório
  que muda de ordem entre execuções iguais impede comparar duas revisões.
- **ROB-7:** achado visual era o **único sem print** (0 de 49, contra 59 de 61 no
  texto) — ele não tem trecho para ancorar, então caía no ramo "sem ancoragem"
  que gravava `tela=None` fixo. Duas linhas. O teste confere **os dois lados**:
  verificar só o dicionário ficaria verde com a persistência ignorando o campo.

## A CI verificava 11 de 39 passos e desistia (✅ 2026-08-05)

`verificar_acessibilidade_navegador` pulava quando não achava o Edge, com o motivo
escrito em três lugares: *"na CI não há Edge"*. **O runner `ubuntu-latest` passou
a ter Edge** — então o script decidia medir, e o Chromium não iniciava lá (sem
`--no-sandbox`), morrendo em silêncio porque o stderr vai para `DEVNULL`.

É a **sétima** repetição da família, com volta nova: o pulo não parou de provar
que pulou, **o motivo dele caducou**. A regra que fica: **premissa sobre ambiente
de terceiros não serve de condição de pulo** — *"não há a ferramenta"* é
afirmação sobre a máquina de outra pessoa, e ela muda sem avisar.

**O custo foi maior que a causa:** passo que falha aborta o job, e o de
acessibilidade era o **12º de 39** — os 26 seguintes não rodaram, aparecendo
**cinza, não vermelho**. Por cinco execuções, ROB-6, ROB-7 e ORT-1 foram para o
master com ~1.300 verificações sem rodar no remoto, inclusive o teste do próprio
commit sendo empurrado. A CI dizia "vermelho no item 12"; o que ela não dizia era
*"não verifiquei mais nada"*.

Quatro consertos: **`--no-sandbox` condicionado a root ou `GITHUB_ACTIONS`** (não
sempre — o flag remove isolamento real e este navegador abre conteúdo de cliente;
e a primeira versão, só com `geteuid()==0`, **estava errada**, porque no runner os
passos rodam como `runner`); acessibilidade **pulada por decisão** (reflow e zoom
são medidos em pixel, e pixel depende da fonte — as do Linux não são as do usuário
final); `testar_renderizador` passa a **rodar** na CI; e **os passos de navegador
foram para o fim, com a ordem VERIFICADA** (§0 do `testar_renderizador`, validada
por mutação) — essa é a trava do **dano**, não da causa. Run seguinte: **43 passos,
todos verdes, nenhum pulado**.

## Quem envia escolhe o que revisar (2026-08-02)

Até aqui, **o que** seria revisado era decisão de **ambiente** — `IA_VISUAL_ATIVA` e
`IA_PARECER_ATIVO` no `.env`, lidas pelo worker no import. Valia para todos, e mudar
exigia editar arquivo e reiniciar o worker. Agora há três caixas na tela de upload
(**Texto**, **Telas**, **Parecer**), gravadas em `revisoes_scorm.escopo_json`
(migração `b7e4c91d20a5`).

- **A escolha de quem envia vence a variável de ambiente**; a variável virou o *padrão*
  de quem não escolheu.
- **`escopo_json` nulo = revisão anterior a esta coluna**, não "escolheu o padrão". Sem
  preenchimento retroativo: inventar valor faria o histórico afirmar uma escolha que
  ninguém fez. As 40 revisões antigas continuam se comportando como antes.
- **Texto vem ligado por omissão.** Desligar exige ser explícito — uma revisão que não
  revisa texto nenhum não é uma revisão, é um pedido enganado.
- **Pedir nada é recusado com 400**, e o botão nem habilita — evita subir 1 GB para
  receber a recusa no fim.
- **O custo aparece ao lado da caixa**, não numa página de ajuda: a decisão é tomada ali.
  Os números são medidos, não estimados.
- **O quadro de cobertura distingue "não pedi" de "está desligado"** — mandar o revisor
  mexer no `.env` por causa de uma caixa que ele mesmo desmarcou é enviá-lo atrás de um
  problema que não existe.
- Provado de ponta a ponta na revisão **#41** (`texto=False, telas=True`): o log registra
  *"revisao de texto NAO pedida; nenhum lote de texto sera enviado a IA"* e **zero tokens
  de texto** foram gastos. `testar_escopo.py` (18 verificações).

**Lacuna conhecida:** a cobertura deduz o subtipo do DOCX (export de tradução × Word
comum) a partir dos apontamentos. Numa revisão que não gerou nenhum, não há do que
deduzir — e ela **diz isso** em vez de afirmar "Word comum".

## Análise de telas em TODOS os formatos que têm tela (2026-08-02)

Pedido do responsável: *"eu pedi exatamente para analisar e trazer as telas em todos os
formatos de revisão caso o revisor marque"*. Estava certo — o experimento já havia
renderizado 67 telas de um pacote SCORM, e eu não tinha ligado isso ao sistema.

`tasks._montar_telas()` resolve as telas por **duas origens, nesta ordem**:

| Formato | Origem das telas |
|---|---|
| **DOCX de tradução** | os prints que o **Storyline já gera**, 1920×1080, no estado real montado pelo autor. Melhor que qualquer render nosso — é a origem preferencial sempre que existir |
| **SCORM / `.zip` de web / link** | `renderizador.renderizar_pacote()`: serve a pasta extraída por HTTP local e captura cada tela |
| PPTX, DOCX comum, `.srt` | não há tela. A caixa marcada é **ignorada sem custo**, e o relatório declara isso |

**Duas estratégias de captura, escolhidas pelo pacote:** vários `.html` → uma tela por
página; um `.html` só → sonda `#1`, `#2`… e **para depois de duas telas repetidas**.
A identidade da tela é o **hash do texto**, não dos bytes da imagem: medido, 27 de 67
capturas diferem byte a byte entre duas rodadas idênticas, por animação e timing.

**Medido no pacote SCORM real:** 17 telas em 45 s, todas distintas, com layout, imagens e
tipografia corretos.

**Link agora baixa CSS e imagem** (`baixador.EXTENSOES_PARA_TELAS`) **só quando as telas
são pedidas** — sem elas a tela renderiza sem layout, e a IA analisaria uma aparência que
o aluno nunca vê. Para revisão de texto o download continua enxuto, como a v2.0 decidiu.

**Tela com rolagem interna é descartada da análise visual** (`RENDER_CORTE_MAXIMO`, 25%),
com o número no log — decisão do responsável. O texto dela é revisado pelo caminho normal
e o revisor recebe o nome da tela para conferir à mão.

**Limite honesto que fica:** a captura **não clica**. Tela que só existe depois de o aluno
responder algo não é capturada, em nenhum formato. Isso é QA funcional (P6.4), outro
produto.

## O print abre NO SISTEMA, com os comentários junto (2026-08-02)

Clicar em **"ver a tela"** abre a captura **e os apontamentos daquela tela**, com os
mesmos botões de Aceitar/Rejeitar da tabela — dá para triar sem sair do print e sem
procurar a linha de volta na lista. Pedido do responsável: *"o revisor precisa poder ver
os prints com seus comentários; ir para a pasta capturas não acho que o revisor
conseguirá"*.

Por que vale: medido na revisão #40, **27 telas têm mais de um apontamento**, somando
**95 dos 105** — e uma delas tem **25**. Sem isso, o revisor abriria o print, fecharia,
acharia a linha, decidiria, e repetiria 25 vezes para a mesma tela.

Detalhe que evitaria um defeito silencioso: as classes dos botões são escritas **por
extenso**, não montadas com `border-${cor}-300`. O gerador de CSS varre o HTML procurando
nomes literais — classe montada em tempo de execução não seria gerada, e o botão sairia
sem estilo em produção, sem nada acusar.

## Tela com rolagem interna: não se insiste no visual (2026-08-02)

Decisão do responsável, depois de ver a medição: *"são duas telas que têm barra de
rolagem. Nesse caso não precisa se preocupar com a parte visual, só veja o texto e traga
a informação de qual é a tela para o revisor verificar manualmente."*

`renderizador.renderizar_detalhado` mede quanto do texto ficou **fora** da captura e
**descarta** a imagem acima de `RENDER_CORTE_MAXIMO` (padrão 25%), com o número no log.
O texto dessas telas continua sendo revisado pelo caminho de texto, que não tem esse
limite, e o revisor recebe o nome da tela para conferir o visual à mão.

**Defeito encontrado ao medir, e ele importa:** a primeira versão dividia o texto oculto
pelo texto de *toda a página* e devolvia **8%** onde a verdade era **96%**. A causa é que
aquele curso mantém as 67 telas no DOM ao mesmo tempo (57.161 caracteres), mas só 4.855
são da tela visível. Sem o filtro `offsetParent !== null`, a medida errava **para menos**
— exatamente o lado que deixaria passar as telas que ela existe para barrar.

## Ver os prints sem gastar IA: `scripts/capturar.py`

    python -m scripts.capturar https://exemplo.com/curso
    python -m scripts.capturar C:\pasta\do\curso --pasta
    python -m scripts.capturar https://exemplo.com/curso --telas 1-20

Grava em `capturas/` (ignorada pelo Git — é o curso do cliente em forma de imagem).
Avisa quando as capturas saem **idênticas**, que é o sinal de que aquele curso não navega
por `#numero` e a captura pegou a mesma tela N vezes.

## Revisão de tela: existe, está medida e tem limite declarado (2026-08-02)

- **Print da tela no relatório (✅)**: cada apontamento mostra a tela onde o problema
  está. A imagem vem do **próprio material** — o export de tradução do Storyline já traz
  um print de cada tela em 1920×1080 —, e o que se guarda é a **referência do membro**
  (`Apontamento.captura_ref`, coluna que existia desde 2026-07-25 e estava **nula em
  812 de 812 linhas**). Copiar as imagens seria **+150 MB por revisão**, uma terceira
  cópia dos mesmos bytes e um tipo novo de órfão que o `limpeza.py` não conhece; o
  material enviado já sobrevive pelo mesmo prazo do relatório, então
  `GET /revisoes/{id}/captura?ref=...` reabre o container sob demanda. **A travessia de
  caminho é barrada exigindo que a referência esteja gravada em `captura_ref` daquela
  revisão** — sanitizar string erraria em `..%2f`, link simbólico e caminho relativo a
  unidade no Windows. Medido na revisão #40: **103 de 105 apontamentos (98%) com print**,
  incluindo os de texto. Na tela é **botão, não `<img>`**: 800 apontamentos × 887 KB
  travariam o navegador. `blob:` entrou no `img-src` da CSP — sem ele a imagem seria
  recusada **sem erro visível**, só aviso no console.
- **Análise visual rodou de verdade (✅)**: `IA_VISUAL_ATIVA=1`, curso real de 173 telas.
  **US$ 0,0077 por tela**; revisão completa (texto + telas + parecer) ≈ **US$ 1,90**
  (≈ R$ 10). Achou o que texto não acha: um **"ç" solto** flutuando abaixo do título em
  três telas, **bordas verdes** em volta dos ícones. Números no
  `docs/produto/RELATORIO-EXECUTIVO.md` §3.0.
- **Renderizador headless (`app/services/renderizador.py`, ✅ construído, ✅ ligado)**:
  Edge por CDP, **sem dependência nova** (`httpx` e `websockets` já existiam). Funciona
  para página comum, com perfil descartável, JPEG q80, e **endereço inválido é pulado** —
  a primeira versão capturava a *página de erro do navegador* e a entregava como tela do
  curso. **Está ligado ao pipeline desde 2026-08-02** (`tasks._montar_telas`, para SCORM /
  `.zip` de web / link) — a frase que estava aqui até 2026-08-03, *"não está ligado, de
  propósito"*, era verdade quando a fatia foi escrita e ficou falsa no mesmo dia; corrigida em
  2026-08-03, junto de mais três lugares que afirmavam o mesmo (§5.1 do relatório
  executivo, USO-9 do plano e um comentário **em cima da própria chamada**). Provado que a
  captura **não** cobre curso de autoria por inteiro: o curso real da CAIXA tem **68 telas
  num único HTML** e o "próximo" só libera
  depois de o aluno preencher tudo — um robô para na 7ª tela. E o Builder devolve
  **fragmento** sem CSS global; renderizar a casca dá a barra de título com a área do curso
  **em branco**. `testar_renderizador.py` (17 verificações; as que exigem navegador são
  puladas na CI **dizendo que foram**).
- **Experimento de navegação (2026-08-02, medido, ⬜ não implementado)**: o curso real da
  CAIXA foi varrido tela a tela pelo renderizador, sem IA. **67 telas, 67 capturadas com
  conteúdo, 122 s** — o deep link `#N` funciona porque as 67 telas estão no DOM desde o
  boot e `show(i)` só troca classe CSS. **Não é generalizável**: são três linhas escritas
  pela própria Revvo no `engine.js`; Storyline não tem equivalente. **O achado maior não
  foi a navegação: 20,5% do texto do curso não cabe em captura nenhuma** — o palco é
  1920×1080 escalado, com rolagem interna, e a tela de relatório esconde **83%** do próprio
  conteúdo. Descolar genericamente (`overflow:visible`) **destrói a tela**; rolar em tiras
  funciona mas leva o curso de 67 para ~86 imagens. **Alerta:** `IA_VISUAL_MAX_TELAS` tem
  padrão **60 no código**, abaixo das 67, e as cortadas seriam `report`/`panorama`/`end` —
  as de mais conteúdo. Recomendação registrada: **não construir como produto**; o motor é
  da casa, e pedir um `?telas=todas` custa menos que engenharia reversa. Detalhes na
  [v2.3 §4.2b](docs/requisitos/REQUISITOS-v2.3.md).
- **Consumo de IA somava errado (✅ corrigido)**: `registrar_consumo` **atribuía** em vez de
  somar. Inofensivo com uma chamada por revisão; com três (texto, visual, parecer) o banco
  guardava só a última. Medido na #40: custou **US$ 0,75** e o banco dizia **US$ 0,06** —
  e é esse número que o teto mensal do OPS-1 soma para decidir se bloqueia o upload. O
  freio anti-estouro subestimava o gasto em **12×**, em silêncio.
- **Um 503 transitório jogava fora trabalho pago (✅ corrigido)**: seis lotes visuais
  completaram, produziram 14 achados e custaram US$ 0,17; o sétimo levou um HTTP 503 e a
  exceção subiu, descartando a análise visual inteira. Agora lote que falha vira
  `parcial=True` e os anteriores ficam — mesma regra do texto.

## Lição de 2026-08-02 (segunda): verificador sem verificação de si mesmo

O lint de XSS criado no mesmo dia (`verificar_html_seguro.py`) **varria só 68% do
JavaScript** e imprimia verde. A causa está no `esc()` da própria tela:

```js
.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
```

A aspa **dentro da expressão regular** era lida como abertura de string; a varredura saía
procurando o fechamento, engolia 1.875 caracteres e dessincronizava. O trecho não varrido
incluía **a tabela de apontamentos** — exatamente onde conteúdo de cliente vira HTML.

Corrigido pela **regra da quebra de linha** (string JS não contém `\n` cru; se o fechamento
só aparece na linha seguinte, não era string) e travado por uma **conferência
independente**: toda crase-com-tag tem de estar dentro de algo que a varredura enxergou,
senão o script falha dizendo que não cobriu. Efeito: **44 → 88 interpolações**, e **7
achados reais** que estavam invisíveis.

É a quarta vez que este projeto encontra a mesma família — `NameError` sem teste, rota 500
sem chamada, JavaScript sem parser, agora verificador sem autoverificação. A regra:
**toda verificação precisa provar que verificou, não só que passou.**

## Lição de 2026-08-02: ausência de achado não é aprovação

Dois relatos do responsável, no mesmo dia, usuários diferentes, **mesma causa**:

1. *"Subi um DOCX e revisei. Aceitei os ajustes e gerei o pacote. Mas ao abrir o arquivo
   não veio nenhum ajuste aplicado."*
2. *"Na revisão do link não veio nenhum ajuste visual. Acabo achando suspeito: não foi
   revisado ou está bom mesmo?"*

**O primeiro não era defeito de aplicação.** Medição no arquivo entregue (revisão #39):
**35 linhas com a coluna `Translation` alterada, 0 na `Source Text`** — exatamente os
"35 de 40" que a tela informou. Aquele `Textos.docx` era um **export de tradução do
Storyline**: 1.442 linhas em que `Source Text` e `Translation` nascem IDÊNTICAS.
Corrigimos a segunda e preservamos a primeira **de propósito** (é a base de comparação, e
é por ela que o Storyline casa o texto na reimportação). Quem abre o Word lê a coluna da
esquerda, vê o texto errado ainda lá, e conclui que o sistema não fez nada.

**O segundo era verdade, e pior do que parecia.** A entrada por endereço baixa só
`.html`, `.js` e `.json` — nenhuma imagem, nem o CSS. Não havia o que olhar. E a análise
visual só sabe rodar sobre material que **traz as capturas prontas** (hoje, o Word de
tradução do Storyline): não existe renderização de curso neste sistema.

É a mesma família do *"Concluído Parcial com zero apontamentos"* da v2.1, e a leitura mais
cara que este sistema pode induzir: **aprova-se material que ninguém olhou.** A correção
não foi mexer no pipeline — foi fazer a tela declarar a cobertura:

- `app/services/cobertura.py` + bloco novo **acima da tabela** de apontamentos: o que foi
  revisado, o que **não** foi (com o motivo em cada linha) e **onde o ajuste entra**. Para
  o export de tradução, a frase diz para comparar as duas colunas ao abrir o Word — que é
  exatamente o que faltava no relato 1.
- Tudo **derivado** do que já está gravado (extensão do arquivo, `tipo_elemento='traducao'`,
  `url=` na trilha de auditoria, existência de paleta). **Sem coluna nova, sem flag nova
  para alguém esquecer de preencher — e vale retroativamente**, inclusive para as duas
  revisões que geraram os relatos.
- `aviso_visual` só aparece quando não houve achado visual, dizendo com todas as letras
  que isso não é aprovação.

**Dois defeitos reais apareceram no caminho da investigação:**

- **`tela_estimada` estava NULA em 100% dos 812 apontamentos do banco.** A coluna existia
  desde o início e **nenhum extrator a preenchia** — a coluna "Tela" do relatório mostrava
  um traço em toda linha, e num material de centenas de telas o revisor recebia a correção
  sem saber onde ela fica. Agora o extrator de tradução grava o nome real da tela do
  Storyline (medido: **987 de 987 fragmentos**, com nomes como "1.5 Missão"), e
  `Apontamento.tela_rotulo` **deriva** o resto do caminho do arquivo — "Slide 10",
  "Pagina 2235" —, o que faz o rótulo aparecer também nas revisões antigas. UUID interno
  do Storyline é descartado: não ajuda ninguém a procurar nada no editor.
- **A reexpansão de ocorrências colapsava tudo num DOCX.** A chave era
  `(arquivo, elemento)`, e num DOCX os dois são **constantes** (`word/document.xml`,
  `traducao`) — então a chave tinha um único valor possível e o dicionário descartava
  todas as ocorrências menos a última. Um termo repetido em 30 telas virava 1 apontamento,
  o pacote corrigia 1 lugar e os outros 29 saíam intactos, **sem log e com a tela dizendo
  "1 de 1 aplicado"**. Agora a chave é a **âncora** — que é, por construção, a identidade
  de "um lugar no arquivo". Não muda custo de IA: a deduplicação que economiza tokens
  acontece antes, ao montar os lotes.

Também nesta rodada, a pedido do responsável: **seletor explícito de cliente** no Cadastro
(a barra "Cadastrando para"). Antes, "Cliente" nos formulários significava "o que estiver
selecionado na lista lá em cima" — vínculo invisível, e a primeira pergunta de quem usou a
tela foi *"como escolho o cliente da regra?"*. Agora há **um** lugar que diz para quem o
cadastro vale, lido pelos quatro formulários (regra, critério, guia, paleta), e a lista
mostra **qual** cliente cada regra alcança, não só o nível. E o botão **"Gerar pacote
revisado" repetido no rodapé** da tabela: o revisor termina a triagem na última linha, e
rolar centenas de linhas de volta ao topo era o único caminho. Os botões do rodapé
**acionam os do topo** em vez de repetir a lógica, e o estado é espelhado — um habilitado
embaixo e desabilitado em cima seria pior que não ter o de baixo.

## O caminho inteiro passou a ter rede (ROB-1 — ✅ 2026-08-03)

`scripts/testar_e2e.py`, **68 verificações de custo zero, na CI**: upload por HTTP → worker
chamado **em processo** (sem Celery, sem Redis) → apontamentos → triagem → aplicação →
download, e a conferência do **arquivo entregue byte a byte**, em **PPTX, DOCX e SRT**.

Até aqui o projeto tinha mais de mil verificações e **nenhuma que atravessasse o pipeline**:
cada elo era provado sozinho e o **encaixe não**. É onde viviam os dois defeitos silenciosos
de 2026-08-02 — ocorrências colapsadas no DOCX e `tela_estimada` nula em 812 de 812 linhas.
O único teste que ligava tudo (`testar_fluxo`) cobra da conta de IA e por isso nunca entrou
na CI: o caminho que o usuário percorre era o menos verificado do sistema.

**A dublê responde a partir do lote que recebeu**, procurando o defeito plantado entre os
fragmentos que o worker extraiu de verdade e copiando o `trecho_original` exato. Dublê que
inventasse o trecho testaria a si mesma — a ancoragem passaria a receber texto que não
existe no arquivo e o teste ficaria verde com um pipeline que não localiza nada.

**O ambiente é fixado antes de importar `app`** (banco em arquivo temporário, `SCORM_TEMP_DIR`
próprio, tabela de preços conhecida, lote de 2 textos para gerar vários lotes). Não é
conveniência: metade da configuração é lida no import, e o `.env` da máquina de quem programa
tem provedor, preços e teto que a CI não tem — a armadilha do `testar_parecer`.

**Validado por mutação, e é aí que está a lição.** Quatro mutações no código deixam o teste
vermelho (chave da reexpansão, timestamp do `.srt`, `lotes_perdidos == total`, `tela_rotulo`).
**A primeira passou verde na primeira tentativa:** com só PPTX e SRT, o E2E percorria o
caminho inteiro e **não enxergava** a regressão de 2026-08-02, porque no PPTX o `arquivo`
varia por slide e a chave antiga ainda distinguia as ocorrências. Foi o que fez nascer o
fixture de DOCX — onde `arquivo` e `elemento` são **constantes**. *E2E que só exercita o
formato mais fácil dá o mesmo verde de um que exercita o pior, e custa a mesma confiança.*

**Um defeito nosso apareceu na primeira execução, do lado certo:** o fixture escrevia
`<p:presentation/>` sem declarar o namespace, e a validação pós-edição do `pacote.py`
**recusou a entrega** — barreira funcionando sobre um arquivo que ela nem havia alterado.

## O documento de diretoria afirmava o contrário do sistema (2026-08-03)

Rodada de documentação (DOC-1/DOC-2 do plano de evolução), depois de reler tudo para montar
a estratégia da semana. **O achado mais caro não estava no código:**

`docs/produto/RELATORIO-EXECUTIVO.md` §5.2 — seção intitulada *"principal risco de escopo do
projeto"*, num documento cujo propósito declarado é apresentar à diretoria — dizia **"o
sistema atende cursos feitos sob medida, mas não atende clientes que usam Storyline"** e
tratava P2.1/P2.2 como pendentes. Os dois fecharam em **2026-07-26**, no mesmo dia da
medição que gerou a frase. E hoje **Storyline é a origem melhor coberta**: é o melhor caso
da revisão de tela, porque o export de tradução traz texto e prints no mesmo arquivo.
(Esta linha dizia *"é a única com revisão de tela"* até 2026-08-03 — também falso, desde
que o renderizador foi ligado em 2026-08-02.)

A frase sobreviveu **sete dias**. Se a apresentação tivesse acontecido nesta semana, ela
teria declarado como maior risco justamente a capacidade que virou o produto da Fase 2.

Outras seis correções da mesma família: §6.1 dava Alembic, WCAG e teto de custo como
pendentes (os três fecharam); §6.3 e §7 listavam decisões já tomadas; o
`CADERNO-DEFINITIVO.md` dava **RF-044 a RF-047 como "não iniciado"** quando os quatro
andaram e o RF-045 **rodou com IA real**; e o `RESUMO-E-CUSTOS` (com `.html` e `.pdf`
regerados) dizia "teto desligado" e "Gemini não testado com dado real".

**A promessa do P3 foi corrigida nos dois documentos (USO-13):** renderizar a tela destrava
**uma** das cinco perguntas de negócio (texto × imagem), mais parte da segunda (UX da tela
parada). "O botão funciona", "o vídeo dá play" e "o modal abre" são **interação** — nem o P3
completo responde; é o P6.4, decisão de produto ainda não tomada.

**A contagem virou verificação, não acordo (DOC-2).** `verificar_docs.py` passou a recusar
contagem de verificação **sem data** nos documentos vivos, e a regra **se autotesta antes de
varrer** — foi o autoteste que revelou a segunda forma de afirmar contagem: as tabelas
escrevem `` `testar_rotas.py` (38) ``, número **sem** a palavra "verificação" ao lado. Um
lint que só procurasse "N verificações" passaria verde exatamente sobre a tabela que mais
divergiu. Os rótulos dos passos da CI **perderam o número** (quatro estavam errados ao mesmo
tempo) — cada script já imprime a própria contagem, que é sempre a verdadeira.

**Três achados novos, registrados no plano:**

- **`.env` não é reproduzível a partir do repositório** (OPS-6): 12 variáveis do
  `.env.example` faltam no `.env` **e 3 existem só no `.env`** — `IA_VISUAL_ATIVA`,
  `IA_PARECER_ATIVO` e `IA_VISUAL_MAX_TELAS=200`. Um deploy feito do `.env.example` nasce com
  teto de **60 telas** (padrão do código), abaixo das 67 do curso medido, e sem saber que
  essas chaves existem.
- **Reprocessar não existe** (FEAT-13): `AcaoAuditoria.REVISAO_REPROCESSAR` está no enum
  desde julho **sem um único chamador**. Sem ele, a mitigação que o próprio relatório
  recomenda — rodar duas vezes e unir — não tem como ser executada nem depois de decidida.
- **A janela barata do SEG-5 é agora**: a chave da Anthropic está fora do caminho crítico
  (rodamos no Gemini, conta sem crédito), então rotacionar hoje não interrompe nada. E a
  **pasta antiga no OneDrive continua existindo** com uma cópia do `.env` — essa metade do
  I.2 não depende de servidor nenhum.

**Responsabilidade registrada:** o **gabarito (P2.7)** é do Igor, assumido em 2026-08-03 —
o item de maior tempo de espera do projeto. O roteiro do que ele precisa entregar será
tratado em sessão própria. Onde o sistema vai morar tem roteiro em duas etapas na §6c do
plano; a Etapa 0 (endurecer a máquina atual) não depende de servidor.

## Construir a medição antes de esperar por ela (2026-08-03, tarde)

Rodada nascida de *"traga a estratégia de ataque"*. O diagnóstico que mudou a ordem:
**o projeto não tem mais déficit de verificação de código** — 26 scripts verdes. O que
trava valor é um segredo vivo fora do perímetro, uma medição de qualidade que não
existe, e documentos que erram sobre o próprio produto. Detalhes na
[v2.5](docs/requisitos/REQUISITOS-v2.5.md).

- **O gabarito deixou de ser trabalho de dias (MED-1)**: `scripts/gabarito.py` troca o
  enunciado de *escrever uma lista* para *preencher uma coluna*. `trechos` exporta os
  fragmentos para marcação **às cegas** (recall), `achados` exporta os apontamentos para
  julgamento explícito (precisão), `comparar` calcula os dois e **lista os erros que o
  sistema não achou** — que é o produto mais útil. Dois arquivos, não duas abas: com as
  listas juntas, quem marca lê os achados ao lado e o recall passa a medir concordância
  com a IA. **Precisa de uma revisão nova** — as 41 existentes perderam o material.
- **A triagem NÃO serve de gabarito (MED-2)**: 303 aceitos, **1 rejeitado**, 613
  pendentes → "precisão" de **99,7%**. E a revisão #33 tem **210 aceitos com 4 registros
  de auditoria de triagem** — saíram da ação em massa. **O FEAT-12 herda o furo** e não
  deve ser construído antes de haver triagem item a item.
- **A cobertura era 81%, não 41% (TST-2)**: `scripts/medir_cobertura.py` com piso que
  falha. O plano pedia piso de 40% herdado da auditoria; a primeira execução deu
  **81,1%** — a suíte crescera de 15 para 26 scripts, e o `testar_auth` levou `auth.py`
  de 0% para 92,3%. Piso em **75%**. `sys.monitoring` e não `settrace`, que é por thread
  e fez a auditoria descartar uma medição inteira.
- **ROB-2**: `ancoragem.py` de **47,7% para 96,6%** (a auditoria dizia 30%); o
  `testar_aplicacao` foi de 18 para 89 verificações.
- **Três defeitos apareceram por terem ido medir**: o exportador de XLSX quebrava com
  caractere de controle vindo do material do cliente (**ROB-5** — 0 dos 917 apontamentos
  tem hoje, por isso nunca estourou); **41 de 41 revisões perderam o material original**
  porque `SCORM_TEMP_DIR` cai na pasta temporária do Windows (**OPS-7**, "Gerar pacote
  revisado" não tem de onde extrair, decisão pendente de onde o material deve morar); e
  a capacidade negada em quatro lugares (abaixo).
- **"Não está ligado ao pipeline" sobreviveu em quatro lugares até 2026-08-03 (DOC-4)**:
  o renderizador foi ligado em 2026-08-02, e a §5.1 do relatório de diretoria, o USO-9, o `CLAUDE.md` e
  **um comentário em cima da própria chamada** diziam o contrário. Desta vez o erro era
  **para menos** — negava capacidade existente. Virou lint calibrado por medição:
  vocabulário amplo acusa 40+ linhas (trabalho burro, lint desligado), o estreito acusou
  **7, das quais 2 eram falsas de verdade**.
- **OPS-6**: `app/` lê **58** variáveis e o `.env.example` documentava **31** — faltavam
  `RENDER_*`, `IA_VISUAL_*` e **todos os limites que contêm o SSRF**.
- **BD-3** (`scripts/backup.py`, cópia verificada com `integrity_check` +
  `foreign_key_check`, cópia ruim apagada) e **OPS-2** (dois workers na fila viram aviso
  com PID).
- **SEG-5 pronto para executar**: [roteiro](docs/tecnico/ROTEIRO-SEG-5.md). Medido —
  `ANTHROPIC_API_KEY` e `SECRET_KEY` em uso têm impressão digital **idêntica** à cópia no
  OneDrive; o grave é o `SECRET_KEY`, que forja token de AdminGlobal sem senha e sem log.

## O JS saiu do HTML e a CSP fechou (SEG-7 — ✅ 2026-08-04)

A dívida declarada no SEG-4 foi quitada: o bloco `<script>` inline de 2.826 linhas saiu
para **`app/static/app.js`** e `script-src` virou **`'self'`**. Antes disso a CSP **não
impedia a execução** do XSS do A.1 — `'unsafe-inline'` autoriza `<img src=x onerror=...>`,
que é a forma exata do payload; ela continha só o que ele faria depois.

Barato e sem risco por duas coisas **medidas antes de mexer**: havia **um** único bloco
`<script>`, no fim do body (arquivo externo na mesma posição tem a mesma semântica de
execução), e **zero** atributos de evento inline na tela inteira, então nada dependia da
permissão que estava sendo retirada. `style-src` **continua** com `'unsafe-inline'`
(sobraram um `<style>` e dois `style=`) — dívida menor e de outra natureza, declarada no
módulo em vez de escondida.

**Seis verificações assumiam que o JavaScript morava dentro do HTML**, e três delas
passariam **verdes conferindo menos**:

| Verificação | O que aconteceria sem ajuste |
|---|---|
| `gerar_css.py` | classes escritas só no JS sairiam do CSS — elemento sem estilo em produção, sem erro nenhum. **Prova de que nada se perdeu: o `app.css` gerado é byte a byte idêntico ao anterior** |
| `verificar_acessibilidade.py` | caiu de **10 `<th>` para 6** e de **7 `<svg>` para 6** — quatro cabeçalhos de tabela e um ícone deixaram de ser olhados, em silêncio, com resultado verde |
| `verificar_html_seguro.py` | varreria zero interpolação; a trava de "varredura vazia" acusaria a extração como defeito. Com o ajuste: **as mesmas 88 de antes** |
| `verificar_js.py` | **falhava** por não achar bloco inline (a trava certa, pelo motivo errado) |
| `testar_visual.py` / `testar_falhas.py` | ficaram vermelhas procurando no HTML o que virou JS |
| `testar_auth.py` | exigia `'unsafe-inline'` **presente** — era a escolha deliberada da época. Agora exige o contrário, e é a asserção mais forte do bloco |

**Lição da rodada, e ela aconteceu na minha própria prova:** o primeiro teste no navegador
deu *"0 violações de CSP"* e eu quase registrei isso como evidência. O **controle** —
página com script inline sob `script-src 'self'`, onde a violação *tem* de aparecer —
também deu **0**, e foi o que revelou que meu coletor descartava as mensagens no laço de
espera. A CSP estava certa desde o início; a **medição** é que não media. Corrigido o
coletor: controle acusa 1, tela real 0, `esc` é função. É a quinta vez que este projeto
tropeça na mesma família — *toda verificação precisa provar que verificou, não só que
passou* —, e a primeira em que o tropeço foi de quem estava verificando.

## A revisão travada avisa em 5 min, não em 45 (ROB-4 — ✅ 2026-08-04)

Entre o worker morrer e os 45 minutos do encerramento por abandono, a tela mostrava barra
de progresso viva e nada mais: quem enviou o arquivo esperava **45 minutos** por uma falha
que já era certa no primeiro. Agora há aviso de "possivelmente travada" aos **5 minutos**
(`REVISAO_MINUTOS_SILENCIO`), em cor de aviso e não de erro — a revisão pode voltar a
andar sozinha, e o texto diz isso.

**A parte difícil era não dar falso positivo, e ela exigiu mexer no worker.** Medir
"detalhe parado" acusaria a análise visual de 173 telas: ela gravava `"Analisando as
telas"` **uma vez** para ~15 minutos de trabalho legítimo. O watchdog cairia sobre a
revisão mais ocupada do sistema. Então:

- o detalhe da análise visual passou a ser **por lote** (`Analisando telas: lote 3 de 44`);
- a captura passou a reportar **por tela** — `renderizar_pacote(..., ao_capturar=)`, por
  callback: o renderizador não conhece Redis nem revisão, recebe uma função e a chama;
- `progresso.py` ganhou `tocar()` (sinal de vida sem mudar o texto) e
  `segundos_de_silencio()`.

Duas fontes de silêncio, nesta ordem: a **batida do worker**; e, quando não houve batida
nenhuma, a **idade da revisão** — que cobre o caso mais comum de todos, o worker fora do ar
com a tarefa parada em `Pendente`.

**Defeito no meu próprio teste, e vale registrar:** a primeira versão dependia de o Redis
da máquina estar vazio. Passava sozinha e **falhava dentro do `medir_cobertura`**, porque um
script anterior da mesma execução havia gravado batida para a revisão 1 no Redis real.
É a armadilha do `testar_parecer` outra vez — teste que afirma o estado do ambiente de quem
roda fica vermelho num lugar e verde no outro. Agora usa dublê, e exercita os **dois**
caminhos: sem batida (cai para a idade) e com batida recente numa revisão de 40 minutos,
que é exatamente o caso que não pode alarmar.

## A acessibilidade saiu do fonte para o navegador (P0.8 — ✅ 2026-08-04, tarde)

`scripts/verificar_acessibilidade_navegador.py`: sobe a API numa porta de teste
(8190-8199), abre o **Edge headless por CDP** e mede **teclado ponta a ponta,
reflow em 320 px e zoom 200%** nas três telas do sistema. **Só o leitor de tela
(NVDA) continua pendente**, e continua sendo de humano.

A verificação estática existia desde 2026-07-26 e o cabeçalho dela sempre
declarou o que ficava de fora. O motivo de as três coisas não aparecerem no fonte
é o mesmo: **não são propriedades do texto do arquivo, são resultado do
navegador.** `<div onclick>` e `<button>` são idênticos para quem lê por regex, e
opostos para quem navega por Tab.

**Seis defeitos reais, todos em critério de nível Must (RNF-014):**

- **a barra de cabeçalho rolava de lado em 320 px, em TODAS as telas pós-login** —
  logo + menu + e-mail + Sair numa linha que não quebrava, **477 px medidos num
  viewport de 320**. Não era um elemento escapando: era a página inteira com
  rolagem horizontal, que é o que a 1.4.10 proíbe;
- o **modal do print** não levava o foco para dentro (quem abria por teclado
  seguia tabulando pela tabela atrás do fundo escuro), **não o prendia** (do
  último controle o Tab caía em "Aceitar"/"Rejeitar" invisíveis embaixo — decidir
  um apontamento que não se está vendo) e **não o devolvia** ao fechar. O
  `aria-modal="true"` já estava na marcação e **não** resolve: ele fala com o
  leitor de tela, não com o Tab do navegador;
- os dois achados N.3 e N.4 da auditoria da manhã (abaixo).

**O tropeço da rodada, e é o sexto da mesma família — o segundo seguido de quem
mede.** Das nove falhas da primeira execução, **três eram do medidor**. A pior:
quando o caminhamento por Tab passa do último controle, o foco sai da página para
a interface do navegador; dali em diante `elemento.focus()` continua mudando
`document.activeElement` (e o script lê isso e acredita estar medindo), `Tab`,
`Enter` e `Escape` continuam chegando, e **as setas não chegam mais**. O medidor
acusou "as abas não andam com as setas" sobre um `keydown` que a tela trata
corretamente — **falso negativo**, que é o pior tipo, porque alarme falso ensina a
desligar a verificação. `Emulation.setFocusEmulationEnabled` não resolve (cuida da
renderização, não do alvo do teclado); `Page.bringToFront` resolve. Consequência
de desenho: **toda medição de teclado afirma primeiro que as teclas CHEGARAM ao
documento** — zero tecla vista deixou de ser "a tela não reagiu" e passou a ser "a
medição não mediu".

**E uma mutação passou verde**, como o fixture de DOCX do ROB-1: reverter só o
`flex-wrap` externo do cabeçalho não deixava nada vermelho. Isso revelou que quem
sustenta a 1.4.10 é o `flex-wrap` do grupo da direita, e que o `truncate` do
e-mail é **cosmético** (sem ele o navegador quebra o e-mail nos hífens e o reflow
segue correto). As duas justificativas que eu havia escrito antes de mutar estavam
erradas e foram corrigidas.

**Na CI é pulado, dizendo que foi** — mesma decisão do `testar_renderizador`: Node
é ferramenta de build, o Edge é o navegador do usuário final. Cada detector se
autotesta contra defeito plantado antes de medir a tela real. Nunca toca `.env`
nem `scorm_review.db`. Decisões na [v2.6](docs/requisitos/REQUISITOS-v2.6.md).

## Os dois achados da auditoria fecharam no mesmo dia (N.3 e N.4 — ✅ 2026-08-04)

- **N.3 — `/status` afirmava duas coisas incompatíveis na mesma resposta.**
  `etapa`, `rotulo` e `terminal` eram derivados do status **antes** de
  `_encerrar_se_abandonada`, e `status` era relido **depois**: no ciclo em que o
  watchdog encerra a revisão, saía `status: "Falha"` com `terminal: false` e a
  etapa de um passo em andamento. O efeito era pequeno (a tela demorava um ciclo
  de 3 s a mais para mostrar o erro), **a forma da falha não**: quem consome não
  tem como escolher em qual dos dois campos acreditar, e dois outros já dependiam
  do `terminal` — `etapa_detalhe` mostrava "Analisando lote 3 de 12" embaixo de
  uma falha, e a cobertura não aparecia. **A correção é de ordem, não de lógica:**
  encerrar primeiro, derivar depois, e não sobra nada a recalcular abaixo.
  Travado na §8 do `testar_falhas` **pela rota**, com o watchdog disparando — o
  defeito vivia na ordem de duas chamadas dentro do endpoint, onde nenhuma
  verificação de peça isolada podia enxergá-lo. A invariante entrou como
  invariante: para **cada** valor de `StatusRevisao`, `terminal` e `status` têm de
  concordar. Validado por mutação (5 verificações vermelhas).
- **N.4 — "exigiria Redis na CI" estava errado.** `progresso.py` foi de **52,1%
  para 97,9%**. O módulo fala com **quatro** métodos (`set`/`get`/`delete`/
  `exists`) e um dicionário os implementa; faltava escrever o dublê, não uma
  dependência de infraestrutura. A §9 do `testar_falhas` exercita o caminho
  normal, o **Redis fora do ar** (as sete funções, nenhuma pode levantar — é a
  regra de ouro do módulo, e ela é feita de `except`), o cliente inexistente, a
  batida ilegível e a batida **no futuro** (relógio adiantado, que daria silêncio
  negativo). Importava mais que o número: este é o módulo do watchdog do ROB-4, e
  o teste do watchdog roda com `segundos_de_silencio` **substituída** — a única
  peça que ninguém exercitava era a fonte do número que decide se a tela avisa
  quem está esperando. Ganhou **piso de módulo em 85%** no `medir_cobertura`, o
  primeiro que não é sobre escrever no arquivo do cliente.

## O SEG-5 executado, e o que a conferência anterior não viu (2026-08-04)

O achado **I.2**, aberto desde 2026-07-27, fechou. Rotacionados: `SECRET_KEY`, chave da
Anthropic (antiga **revogada**) e chave do Gemini. Pasta antiga do OneDrive removida
(312,9 MB). Detalhes e método em [v2.7](docs/requisitos/REQUISITOS-v2.7.md).

**O roteiro tratava de um arquivo; havia um segundo, na pasta ao lado.** `API Key.txt`
(29/07, texto puro, sincronizado) trazia uma terceira chave do Gemini **e as senhas de
`admin@revvo.com.br` e `di@revvo.com.br` — testadas contra o hash do banco, ainda
autenticavam**. Isso é pior que o `SECRET_KEY`: senha em texto puro dispensa forjar
token — entra-se pelo login, e a auditoria registra um acesso legítimo, indistinguível do
verdadeiro. As duas foram trocadas na mesma transação, com `usuario.editar` na trilha.

**O achado T.5 estava subestimado.** Classificado como *Baixo* em julho olhando o script
(`inicializar.py` tem `Admin@123` fixo), quando o risco real tinha duas metades que não
estão no script: a senha de semeadura **continuava válida** dez dias depois numa conta
AdminGlobal ativa, **e** havia sido copiada para um arquivo sincronizado. Registrado como
**N.5** na §14.5 da auditoria.

**A lição é de método, e é a que fica.** Em 2026-08-03 a pasta foi conferida item por item
e o registro foi *"nada de único vive lá"* — verdade sobre a pasta, e irrelevante para a
pergunta certa. O enunciado do achado (*"segredos em `.env`"*) definiu o escopo da
conferência: conferiu-se o **artefato nomeado**, não o **risco descrito**. Segredo não mora
só onde o código o lê — mora onde alguém o anotou. A pergunta que responde é *"que
credencial deste sistema existe em algum lugar sincronizado?"*, e ela só se responde
**varrendo**: 1.467 arquivos de texto por prefixo publicado de fornecedor (não pela palavra
"key", que aparece em centenas de arquivos legítimos e daria um resultado indistinguível de
nenhum) e 11.267 por artefato deste sistema. Nada nosso restou.

**Duas decisões operacionais que ficaram:**

- **`SCORM_TEMP_DIR=C:\revvo-dados\uploads`** — fora do repositório e fora da sincronização.
  Fecha metade do OPS-7: os uploads pararam de morar na pasta temporária do Windows. **A
  outra metade nasceu junto:** naquela pasta nada apaga sozinho, e a retenção de 30 dias
  depende de `scripts/limpeza.py`, que é manual. Agendar `limpeza` e `backup` está em aberto.
- **Segredo em texto puro no `.env` continua** — a rotação fecha a exposição, não o desenho.
  Sair disso é a Etapa 0.3 da §6c (cofre do Windows/DPAPI).

**Resíduo declarado:** a lixeira online do OneDrive retém o apagado por ~30 dias (até
~2026-09-03). O conteúdo de credencial que está lá **já é inútil**; o que permanece é dado
de cliente — confidencialidade, não acesso.

**E uma lição sobre a ferramenta de conferência:** ao exibir o arquivo suspeito com máscara,
o limiar era 20 caracteres, e uma credencial de **16** passou inteira para a saída.
Mascarar por tamanho é chute — senha de aplicativo do Google tem 16. A regra: mascarar **o
valor de todo par `chave=valor`**, não a sequência que parece longa o bastante.

## CI (GitHub Actions)

`.github/workflows/verificacao.yml` roda a cada push/PR em `master`, tudo a custo zero e
sem API/worker/Redis.

**Este arquivo é a fonte única da contagem** (DOC-2, desde 2026-08-03). Os rótulos dos
passos da CI **deixaram de trazer número**: quatro estavam errados ao mesmo tempo em
2026-08-03, e cada script já imprime a própria contagem, que é sempre a verdadeira.
`verificar_docs.py` passou a **recusar contagem sem data** nos documentos vivos — número de
verificação envelhece mais rápido que qualquer outra afirmação deste projeto.

**Medição de 2026-09-01: os números da tabela abaixo foram recontados** (rodada de estabilização — `testar_auth`, `testar_admin`, `testar_e2e`, `testar_ambiente`, `testar_operacao`, `testar_cobertura`, `testar_custos`, `testar_baixador`, `testar_edicao`, `testar_limpeza`, `testar_regras` e `testar_falhas` mudaram). **A lista de scripts da cobertura passou a SAIR do YAML da CI (M2)** — antes era mantida a mão e divergia: `testar_marcacao` e `testar_ooxml` estavam na CI e fora da medição.

Anterior — **medição de 2026-08-06 (fim da noite): 1.783 verificações numeradas** (soma da
contagem que cada um dos **29** scripts numerados imprime no fim). O que mudou
nesta rodada (PROV-1): **+39** no `testar_ia` (as cinco seções da OpenAI) e
**+1** no `testar_admin`. Antes, na mesma noite (MARC-1): **+53** do
`testar_marcacao` (novo) e **+3** no `testar_producao`.
O `verificar_acessibilidade_navegador` (60) não entra nesta soma — é pulado na
CI por decisão.

Anteriores: **1.638 na tarde de 2026-08-06** (MOD-1/OBS-1) e **1.615 na manhã**
(**+82** do `testar_producao`, novo, e **+21** no `testar_dicionario`).

**Ao recontar, quatro números da tabela abaixo estavam desatualizados** e foram
corrigidos com o valor medido: `testar_visual` 53 → **61**, `testar_falhas`
95 → **111**, `testar_renderizador` 29 → **32**, `testar_dicionario` 63 → **84**.
É a deriva que o DOC-2 previu — número de verificação envelhece sozinho, e a
tabela só é conferida quando alguém vai somar. Os rótulos dos passos da CI não
têm número justamente por isso; a tabela aqui tem porque serve de mapa, e o
preço é este acerto periódico.

Anterior: **1.492 medidos em 2026-08-05**, somando a contagem que
cada um dos 28 scripts numerados imprime no fim. Antes disso, **1.343 em
2026-08-04 (tarde)**, com 25 scripts. Mais quatro passos que travam sem contar:
`verificar_nomes`, `verificar_js`, `verificar_html_seguro` (89 interpolações conferidas) e
`verificar_docs`.

O que mudou nesta rodada: **+57** do `verificar_acessibilidade_navegador` (novo) e **+42**
no `testar_falhas` (as seções 8 e 9, dos achados N.3 e N.4). Números anteriores, para
comparação: 1.107 medidos em 2026-08-04 (manhã, §14.1 da auditoria), 1.088 em 2026-08-03,
1.018 em 2026-08-02, 763 antes do
`testar_banco`/`testar_auth`/`testar_cobertura`/`testar_renderizador`. **Atenção ao
comparar:** os números não somam o mesmo conjunto de scripts em todas as datas, e nenhum
foi recontado retroativamente — servem para ordem de grandeza, não para aritmética.

| Passo | O que trava |
| --- | --- |
| `verificar_nomes.py` | nome usado sem import, **em toda a árvore de `app/`** |
| `testar_rotas.py` (53) | toda rota GET responde sem 5xx, como Admin e como comum; os 4 cabeçalhos de defesa saem nas 36 respostas (SEG-4); **e seletor, lista e detalhe concordam sobre o que cada um vê** (ARQ-2) |
| `verificar_js.py` | o `<script>` inline da tela **carrega** (`node --check`) |
| `verificar_html_seguro.py` | **A.1** — dado interpolado em HTML sem `esc()`. Autotesta-se com 12 casos antes de varrer: lint que parou de enxergar o defeito imprime verde, que é pior que não existir |
| imports + `alembic heads` + `gerar_css --conferir` | sintaxe, cabeça única de migração, CSS em dia |
| `testar_banco.py` (30) | BD-1/BD-2 — `PRAGMA foreign_keys` ligado, FK órfã recusada, índices na ordem certa |
| `verificar_acessibilidade.py` (15) | contraste calculado, rótulo, foco — o que se vê no fonte |
| `verificar_acessibilidade_navegador.py` (71) | **P0.8** — teclado ponta a ponta, reflow em 320 px e zoom 200% no **Edge headless**, sobre a API no ar, nas 3 telas; login **sem mouse**; o modal do print leva, prende e devolve o foco. Cada detector se autotesta contra defeito plantado antes de medir. **A semeadura usa um nome de arquivo REAL desde 2026-08-05** (58 caracteres, sem espaço): com o nome curto anterior, o reflow da tela de resultados ficava verde sobre um defeito de 468 px. **Na CI é pulado por DECISÃO (2026-08-05), e ele diz que foi**: o runner TEM Edge, mas reflow e zoom são medidos em pixel e pixel depende da fonte — as do Linux não são as do usuário final. **Desde 2026-08-06 mede também a tela de Cadastro** (§5b), que nunca havia sido medida: a seção nova do CFG-1 passa em 320 px, e o painel INTEIRO não — 609 px, defeito pré-existente impresso como `[ACHADO]` (A11Y-1) |
| `testar_aplicacao.py` (89) | RF-035 — aplica ajuste real e confere byte a byte; a **seção 9 é o ROB-2**: casos de borda da ancoragem (primeiro/último byte, multibyte, âncora duplicada, as duas recusas do `.srt`, a aspa simples do V.1) que levaram `ancoragem.py` de 47,7% para 96,6% |
| `testar_regras.py` (89) | RF-013/014/041/042/051 — precedência e trava do system prompt. A §6b trava sha256 ABSOLUTO de cada versão; desde o PRO-3 (2026-08-17) o sha do v2 é `8d5b8536…` (o antigo está em comentário, com a regra: a partir da primeira revisão real com v2, editar de novo exige versão nova) e há um marcador por família recuperada |
| `testar_guias.py` (56) | RF-011 — candidata **nunca** vira regra sozinha (dublê da API) |
| `testar_ia.py` (162) | RF-052 — requisição campo a campo, Anthropic, Gemini e **OpenAI** (dublê). A **§13 é o M18** (2026-08-15): status transiente da Anthropic vira `ErroTransienteIA` como nos outros dois, os três conjuntos de status são IGUAIS por asserção, 400 sobe cru sem repetição, e o lote com 503 é tentado 3 vezes pela camada. A **§12 é o PROV-1** (2026-08-06): Responses API com `input`/`text.format`/`output[]`, o dublê plantando um item de **raciocínio antes** da mensagem (quem pegar `output[0]` fica vermelho), o schema strict, o consumo que **não pode sair zero em silêncio** e a recusa explícita de PDF. **A §1 é o MOD-1** (2026-08-06): modelo de um provedor com o outro ligado é recusado **nos dois sentidos** — regra escrita de um lado só ficaria verde deixando passar o caso simétrico —, e o modelo de nome **desconhecido passa**, porque lista de modelos válidos envelhece e bloqueia modelo novo legítimo |
| `testar_custos.py` (80) | P0.12 — aritmética, limiares, recusa no upload e **as etapas somam** |
| `testar_edicao.py` (32) | RF-035b — o que pode ser gravado no pacote do cliente |
| `testar_integridade.py` (23) | P6.2 — metade confere o que **não** deve ser apontado |
| `testar_marca.py` (37) | RF-050 — normalização de cor no fonte |
| `testar_marcacao.py` (53) | **MARC-1** — a marcação de código que o extrator de JS entrega como texto. **Segundo filtro do sistema que DESCARTA antes de qualquer verificação**, e por isso desconfiado de si: *mais da metade confere o que NÃO pode ser descartado* — título curto (`MISSÃO 01`), texto dentro de tag, `alt` de imagem, e português com hífen (`Raio-X`, `bem-vindo`), que não pode ser confundido com classe CSS. A §3 exige que a via de descarte continue **uma só**, e a §4 que o worker chame os dois detectores **antes** da IA |
| `testar_ooxml.py` (36) | **A fusão de runs** (2026-08-28) — a primeira operação que REESCREVE o XML do arquivo do cliente antes de qualquer revisão — e ela roda na extração do PACOTE, não na do texto, porque a aplicação REEXTRAI o zip original e uma fusão só no caminho da revisão deslocaria todas as âncoras (a §4 extrai o mesmo pacote DUAS vezes e compara os bytes). Por isso *mais da metade confere o que ela NÃO pode fazer*: `<a:br/>` e `<a:fld>` entre os runs barram a fusão (colar linhas diferentes inventaria texto que ninguém vê), negrito/corpo/cor/hiperlink barram (45% dos pares do deck real), e run do Word com mais de um filho barra (ali a ORDEM desenha o parágrafo). As três invariantes: texto do parágrafo byte a byte idêntico, `rPr` sobrevivente verbatim, e idempotência — senão a segunda revisão do mesmo material entregaria arquivo diferente da primeira. A §4 exige que a extração CHAME a fusão e que a **âncora aponte para a frase dentro do arquivo já reescrito** |
| `testar_ortografia.py` (88) | **ORT-1** — as grafias que o Acordo aboliu. **Mais da metade confere o que NÃO deve ser apontado**, e a proporção é deliberada: em 2026-08-05 era o primeiro verificador estático cuja saída é `objetivo=True`, logo ela é ESCRITA no arquivo do cliente. `pôde`, `pôr` e `fôrma` têm verificação própria — uma regra por padrão as escreveria erradas. A última seção planta um representante de cada família: família que para de ser varrida imprime verde |
| `testar_dicionario.py` (84) | **ORT-2 e ORT-3** — o VERO como veto. Trava que `suggest()` continua FORA (devolve "Revivo" para "Revvo"; custou 1.948 s para 20 palavras) e que a conferência da IA funciona nos **dois** sentidos: rebaixar tudo destruiria a aplicação automática, e um teste só do caso positivo ficaria verde com esse defeito. A §6 é a **validação cruzada** entre as camadas, nascida de `fôrma`. A **§4b é o ORT-3** (2026-08-06): as 7 falsas da #45 uma a uma, mais `feddback`/`managment`, que NÃO existem em inglês e seguem apontáveis. As palavras vão em **minúscula de propósito** — com `Storyboard` maiúsculo o filtro de nome próprio engolia a palavra antes, e o teste passava medindo outra coisa |
| `testar_producao.py` (86) | **PROD-1** — o único filtro que DESCARTA material antes de qualquer verificação. Padrão largo demais aqui não levanta erro nem aparece na tela: faz o curso ser revisado pela metade com a revisão dizendo que terminou. **Mais da metade confere o que NÃO deve ser filtrado**; o colchete tem trava própria (é decisão, não esquecimento — `[Nome]` é personalização que o aluno lê); a §6 exige que o worker **chame** o filtro **e** que ele rode **antes** da IA, do ORT-1 e do ORT-2; e a §7 imprime tudo que cada padrão descarta, que é o procedimento de quem for acrescentar padrão |
| `testar_imagem.py` (28) | **VIS-1** — a conta de blocos de token (já foi feita errada uma vez: o custo é por resolução, não por tamanho de arquivo) e o PNG com transparência, que é o formato dos prints do Storyline e levanta `OSError` como JPEG sem conversão — sem isso a análise visual morreria no melhor caso de uso do produto |
| `testar_politica_aplicacao.py` (79) | **APL-1** — quem decide o que e ESCRITO no arquivo do cliente. A maior parte das verificacoes **planta `objetivo=true` de proposito** em categoria editorial e exige a recusa: era o furo real, com 52 reescritas que seriam gravadas no pacote. Tres niveis (apenas sugestao / individual / em massa), matriz por categoria x origem x portador |
| `testar_regressao_linguistica.py` (109) | **MED-4** — o gabarito de regressao: 24 casos positivos (as 7 familias) e 17 negativos, com as reescritas que devem ser RECUSADAS. Distingue conserto de troca de erro: trocar 'geram' por 'geraram' acerta o lugar e e pior que nao achar |
| `testar_experimento_lote.py` (81) | **MED-8/Etapa 5/Etapa 8** — o arnes do experimento (lote, prompt e provedor), com duble. Trava que o padrao do sistema e RESTAURADO mesmo quando a execucao levanta, que lote perdido nao vira zero em silencio, e que sem terminal a execucao paga e RECUSADA. **Nao pode depender do banco nem do `.env` de quem roda** — foi o defeito que deixou a CI vermelha por seis pushes. A **§7c e a Etapa 8** (2026-08-17): o par provedor:modelo pedido CHEGA a fabrica de producao, a TESTEMUNHA falha a execucao se quem respondeu nao for quem foi pedido (sem ela, os tres "provedores" rodariam no da configuracao com as tres colunas iguais), e a chave sem provedor sai IGUAL a de antes. A **§7d e o teto de gasto REAL** (`--teto-usd`): a primeira execucao roda, as demais sao puladas E declaradas uma a uma |
| `testar_auth.py` (128) | A.3/S.3 — login, token, sessão, rate limit e cabeçalhos: o portão de entrada |
| `testar_admin.py` (248) | RF-002 — cadastro, permissão e auditoria. **A §16 é o CFG-1** (2026-08-06): provedor e modelo por tipo de tarefa escolhidos na tela — precedência banco → `.env`, o cruzamento recusado **no campo** (400) e não na revisão, o aviso de modelo sem preço (que ficaria fora do teto do OPS-1), e a leitura do `app.js` provando que a **tela** chama o endpoint |
| `testar_legendas.py` (32) | Fase 1 — sincronia do `.srt` (linha em branco e `-->` recusados). A **§7 é o ARQ-1** (2026-08-15): a extração saiu para `app/services/extracao/srt.py`, e a trava é **identidade de objeto** mais **árvore sintática** — igualdade de resultado não pega cópia esquecida, e grep de fonte já passou verde três vezes neste projeto. A sonda de isolamento **executa** as quatro funções antes de perguntar se o worker veio junto: a versão que só importava ficou verde com um import adiado dentro da função |
| `testar_visual.py` (61) | Fase 2 — imagem nos dois dialetos + export de tradução |
| `testar_parecer.py` (54) | parecer — critério não respondido não vira "atende"; `evidencia` obrigatória |
| `testar_falhas.py` (234) | a causa da falha chega à tela; **todos os lotes perdidos = Falha**, não "Parcial" — e desde 2026-08-06 **com a CAUSA junto** (§4c: duas causas diferentes têm de produzir mensagens diferentes, senão texto chumbado passaria — e desde o M18 a causa sobrevive TAMBÉM no parcial; §4d: quem **coleta** as causas, exercitando os dois ramos, com dublê de sessão desde o M17 para o checkpoint novo não ler o banco real da máquina); o **watchdog do ROB-4** com dublê do sinal de vida — inclusive o caso que proíbe o falso positivo; a **§8 é o N.3** e a **§9 é o N.4**; a **§11 é o M17** (2026-08-15: estado terminal não regride — a corrida do watchdog reproduzida com objeto desatualizado de propósito, o cancelamento relido do BANCO quando o Redis reinicia, o conflito que vira log e não exceção); a **§12 é o M15** (Pendente órfã re-enfileirada UMA vez pela rota do `/status`, marcador atômico na auditoria, segunda janela pela idade do MARCADOR — senão o polling de 3 s depois mataria a retentativa); a **§13 é o M16** (soft < hard < visibility travados, e o `SoftTimeLimitExceeded` que SOBE nos dois pontos de lote em vez de virar "lote perdido") |
| `testar_baixador.py` (66) | Fase 2 — **SSRF**: o servidor busca endereço que o usuário deu |
| `testar_renderizador.py` (32) | P3 — captura por navegador, pacote extraído, sondagem por `#N`; tela com rolagem é descartada; **na CI as que exigem Edge RODAM desde 2026-08-05** — o runner tem Edge e o que faltava era `--no-sandbox` (o Chromium não inicia como root); onde não há navegador, são puladas e ele diz que foram |
| `testar_escopo.py` (18) | quem envia escolhe o que revisar; "não pedi" ≠ "está desligado" |
| `testar_cobertura.py` (85) | a tela **declara o que NÃO foi revisado**; rótulo de tela preenchido; reexpansão de ocorrências por âncora; a **§6b é o M18** (2026-08-15): `Concluido Parcial` mostra a CAUSA dos lotes perdidos, e `erro` num `Concluido` inteiro NÃO vira linha de perda |
| `testar_ambiente.py` (75) | **M19** (2026-08-15) — `APP_ENV` com a assimetria do MOD-1: ausência = dev, valor errado recusa em qualquer ambiente, fora de dev o boot é RECUSADO com a lista INTEIRA de problemas (SECRET_KEY, SQLite, Redis/banco, diretório, modelo sem preço). `/docs` fechado fora de dev (testado por subprocesso — a decisão é tomada na construção do app), `release=` no envelope e o middleware do `req=`. A **§6 é o M9** (2026-08-16): `/ready` com dublês das três dependências — worker sem batida global e batida velha dão 503 dizendo qual caiu, o cache curto segura a carga (e o preço declarado: queda demora até 5 s a aparecer), `/health` continua 200 com tudo fora, e o `/ready` fica FORA do OpenAPI porque 503 é o contrato dele. Toda variável mexida é salva e restaurada — este teste não pode afirmar o estado do `.env` de quem roda |
| `testar_operacao.py` (61) | **M12 + M8 parcial** (2026-08-16) — a limpeza agendada nasce em MODO RELATÓRIO (nem o `.bat` nem o agendador ligam `--aplicar` sozinhos, cada um com mutação própria); o backup roda ANTES da limpeza; a cópia externa é VERIFICADA NO DESTINO, reprovada não fica com nome de backup, falha externa é exit 1 com a cópia local mantida, e sem destino o script avisa que o backup segue no MESMO disco |
| `testar_gabarito.py` | **MED-1** — o arnês que mede recall e precisão: planilha escrita e lida de volta (o comparador acha as colunas pelo nome, e um rename silencioso viraria "precisão não medida"), branco nunca contado como "sem erro", e o caractere de controle que o XLSX proíbe |
| `testar_e2e.py` (282) | **ROB-1 — o caminho inteiro**: upload → worker em processo → apontamentos → triagem → aplicação → download, conferindo o arquivo entregue byte a byte, em PPTX, DOCX e SRT. Dublê de IA, sem Celery e sem Redis. **Validado por mutação** (4 mutações no cabeçalho do script). A **§5 é o caminho de volta** (2026-08-05): triagem parcial reaberta só a partir da lista, `total_pendentes` menor que o total (senão o filtro poderia estar desligado) e — a que pega o defeito real — **a TELA chama o endpoint**, conferido no `app.js`, porque endpoint sem chamador não aparece em asserção de API nenhuma. A **§6 é o CFG-1** (2026-08-06): a configuração escolhida na tela **chega ao worker** — fábrica-espiã capturando o par pedido, nos **dois** sentidos (com linha no banco, o par dela; sem linha, o `.env`). É a trava que o grep de fonte do `testar_ia` não dá: naquela, a string sobrevive nos outros blocos e a mutação passa verde. A **§8 é o M14** (2026-08-15): a aplicação é única — dez pedidos concorrentes com threads de verdade geram **uma** tarefa (um 202, nove 409), a reentrega com revisão terminal é ignorada sem apagar o pacote, e a fila caindo depois da reivindicação reverte o estado. O dublê da §8 é um **gravador**, não o síncrono: o síncrono fecharia a janela por construção e a seção mediria outra coisa. A **§9 é a decisão B** (2026-08-16): revisão `Concluido Parcial` que gera pacote VOLTA a `Concluido Parcial` — o terminal de origem viaja como argumento da tarefa, e o download não depende do status |
| `testar_postgres_suite.py` (4) | **M3.2** (2026-08-16) — `testar_e2e` e `testar_admin` INTEIROS contra o PostgreSQL real, cada um num banco recém-criado, com TESTEMUNHA (os dados aterrissaram no Postgres — senão, script que ignorasse a `TESTE_DATABASE_URL` rodaria no sqlite e o verde não provaria nada). As duas suítes passaram de primeira |
| `testar_postgres.py` (11) | **M3.1** (2026-08-16) — a cadeia INTEIRA de migrações contra um PostgreSQL 16 REAL (embutido via `pgserver`, o mesmo caminho local e na CI): as 14 tabelas nascem, TODO valor de enum grava (a falha prevista: 15 valores fora do CHECK), FK/CHECK valem, índices parciais existem, e **M17/M15 rodam no motor de produção** — foi ele que capturou o `rowcount = -1` do psycopg3 que fazia o reconciliador reivindicar em dobro. Sem pgserver e sem `TESTE_POSTGRES_URL`, pula dizendo que pulou |
| `verificar_env.py` (3) | **OPS-6** — o `.env.example` documenta **toda** variável que `app/` lê, e nenhuma que ele ignora. Achado de 2026-08-03: o código lia 58 e o exemplo documentava 31; faltavam blocos inteiros (`RENDER_*`, `IA_VISUAL_*`, os limites que contêm o SSRF) |
| `medir_cobertura.py` | **TST-2** — cobertura de linha de `app/` com **piso que falha**: 75% no total (medido 83,3% em 2026-08-04) e pisos por módulo onde uma linha não exercitada custa algo a alguém (`ancoragem.py` ≥90%, `pacote.py` ≥75%, `progresso.py` ≥85%). Roda os scripts de novo, um processo por script, com `sys.monitoring` — **não** `settrace`, que é por thread e fez a auditoria descartar uma medição inteira |
| `verificar_docs.py` | link quebrado entre os `.md` (não falha em lugar nenhum sozinho), **contagem de verificação sem data** (DOC-2) e, desde 2026-08-03, **afirmação de capacidade sem data** (DOC-4: "não está ligado", "é a única", "hoje só") — autotesta as duas regras antes de varrer |

**Teste não pode afirmar o estado do ambiente de quem roda.** O `testar_parecer` nasceu
com `PARECER_ATIVO is False` e ficou vermelho no dia em que o responsável ligou o parecer
para testá-lo — falso negativo que treina o time a ignorar a CI. Agora ele limpa a
variável, recarrega o módulo e testa a **regra** (ausente → desligado; `1`/`sim`/`true` →
ligado), restaurando tudo no `finally`.

## Lição de 2026-08-01: a CI não olhava o JavaScript

Ninguém conseguia logar. A causa era um comentário HTML **dentro de um template
literal**, em `index.html`:

```
<!-- Sem cor de borda: `border-color` nasce em `currentColor` ... -->
```

A crase **fecha o template literal**. A string acabou ali, o resto virou lixo
sintático, e o navegador descartou o bloco `<script>` **inteiro** — nenhum
`addEventListener` registrado, então o `<form id="form-login">` voltou ao envio
nativo e a página só recarregava com `?` na URL.

Três coisas a guardar:

- **O sintoma ficava a ~2.000 linhas da causa.** A linha quebrada só roda no
  parecer andragógico; o que morreu foi o login. Erro de sintaxe não derruba uma
  funcionalidade, derruba a tela toda.
- **As 763 verificações passavam verdes.** `verificar_nomes.py` varre a árvore
  sintática de `app/`, mas só o Python. Mesma família do `NameError` de
  2026-07-31, pior: lá a linha precisava executar, aqui nada executa.
- Agora `scripts/verificar_js.py` roda `node --check` em cada bloco inline, com
  as linhas alinhadas às do `.html`. **Sem Node ele falha, não pula** — foi a
  leitura "passou, então está bom" que deixou isso chegar ao navegador.

Só sintaxe: garante que o arquivo **carrega**, não que funciona.

**Nunca acrescente `testar_fluxo.py` a esse workflow** — ele cobra da conta real da
Anthropic a cada execução. Consequência: um verde na CI significa "não quebrei o que dá
para verificar de graça", **não** "está tudo certo".

## Lição de 2026-07-31: `import app.main` não é suficiente

Ao subir o sistema para ver a tela, `GET /api/v1/revisoes` devolveu **500** —
`NameError: name 'e_admin' is not defined`. A refatoração do P1.6 fatia 2 trocou a
comparação de papel por uma função e o import ficou faltando **num** dos quatro arquivos.

**As 508 verificações passaram.** Nenhuma delas chamava aquele endpoint, e
`import app.main` (que a CI já fazia) valida a **sintaxe** do módulo, não o corpo das
funções — um `NameError` dentro de uma função só aparece quando a linha executa.

Duas redes novas, ambas na CI:

- `scripts/verificar_nomes.py` — varre a árvore sintática de `app/` e acusa nome usado sem
  import/definição. Pega a classe inteira do erro, inclusive em código que nenhum teste
  alcança.
- `scripts/testar_rotas.py` — chama **toda rota GET** (lidas do esquema OpenAPI) como Admin
  e como usuário comum, exigindo que nenhuma devolva 5xx. 404 e 403 são respostas válidas;
  500 é sempre defeito nosso.

Detalhe que quase repetiu o erro: a primeira versão do `testar_rotas` varria `app.routes`,
encontrava **zero** rotas (nesta versão do FastAPI `include_router` embrulha tudo num
`_IncludedRouter` sem `.routes`) e passava com zero verificações. Agora ele **falha alto**
se a varredura não achar rota nenhuma.

## Lição de 2026-08-01: o JavaScript da tela não era verificado

Um comentário explicando CSS — com crases em volta de `border-color` — foi parar
dentro de um template literal do `index.html`. A crase fechou a string, o resto do
arquivo virou lixo sintático e o navegador descartou o bloco `<script>` **inteiro**:
**ninguém conseguia logar**, e o defeito estava ~2.000 linhas depois do login, num
trecho que só roda no parecer. As 763 verificações passaram verdes — nenhuma olhava
o JS. Corrigido em outra sessão, que criou `scripts/verificar_js.py` (`node --check`
por bloco, com a linha real do HTML no erro) e o pôs na CI. É a terceira rede da
mesma família (NameError de 2026-07-31 → `verificar_nomes`; rota 500 → `testar_rotas`);
a regra que fica: **linguagem embutida sem parser na CI é defeito esperando data**.

## Como rodar localmente

1. Redis precisa estar rodando em `localhost:6379` (dependência do Celery).
2. `iniciar-api.bat` — sobe a API (uvicorn, com `--reload`) em `http://127.0.0.1:8000`.
3. `iniciar-worker.bat` — sobe o worker do Celery (`--pool=solo`, obrigatório no Windows).
4. `verificar.bat` (ou `python -m scripts.verificar`) — diagnóstico completo do ambiente
   (Redis, API, worker, chave da Anthropic, banco, migrações, CSS). Rode isso primeiro
   sempre que algo parecer quebrado.

## Organização da pasta (documentação toda em `docs/` desde 2026-08-02)

```
app/              codigo da aplicacao (api, services, worker, db, static)
scripts/          verificacoes e ferramentas de linha de comando
alembic/          migracoes
deploy/           o que roda NO SERVIDOR: backup do Postgres e os tres timers
                  do systemd (backup, limpeza, reconciliador). Versionado, e
                  nao escrito direto na VM, porque foi a ausencia disso que fez
                  o servidor nascer sem agendamento nenhum (2026-09-06)
fixtures/         pacotes SCORM de teste (ver fixtures/LEIA-ME.md)
docs/             TODA a documentacao (ver docs/LEIA-ME.md) — nada de .md solto na raiz
  produto/          negocio: caderno, backlog, relatorio executivo, resumo e custos
  tecnico/          auditoria, plano de evolucao, seguranca e multi-provedor
  requisitos/       historico datado, um adendo por marco
backups/          copias do banco e do .env (ignorado pelo Git)
dados-cliente/    material real de cliente (ignorado pelo Git)
CLAUDE.md         unico .md da raiz — e onde o Claude Code procura por convencao
*.bat             atalhos: iniciar-api, iniciar-worker, verificar, perfilar, gerar-pdf
```

**Por que a raiz ficou quase vazia (2026-08-02):** eram 10 documentos soltos misturados a
`.bat`, `.db`, backups e material de cliente — o pedido foi literal, *"tem muito arquivo
solto e confuso"*. `CLAUDE.md` fica na raiz porque é lá que a ferramenta o procura; todo o
resto desceu para `docs/`. A mudança quebrou **59 links** de uma vez, todos consertados e
conferidos por `scripts/verificar_docs.py` — que existe exatamente para isso: link
quebrado em markdown **não falha em lugar nenhum**, o arquivo continua abrindo e só quem
clica descobre.

**Backups do banco e do `.env`:** agora em `backups/`. Foram **movidos, não apagados** —
apagar é irreversível e a política do projeto (uma cópia por migração, apagar as antigas
depois de verificada) continua valendo; o que mudou é que elas deixaram de poluir a raiz.
Havia 5 do banco e 2 do `.env` quando a pasta foi criada.

**Conteúdo de cliente:** `atendimento-pj-varejo-REAL-ZIP.zip` (45 MB) e
`relatorio-revisao-2.xlsx` saíram da raiz para `dados-cliente/`. O achado **I.4** continua
valendo — dado real de cliente não deveria morar na pasta de desenvolvimento —, mas agora
está num lugar só, com nome que diz o que é, e a pasta inteira está no `.gitignore`. Não
foram apagados por não haver como saber se existe outra cópia.

## Documentos do projeto (não duplicar conteúdo deles aqui, só consultar)

**Comece por [`docs/LEIA-ME.md`](docs/LEIA-ME.md)** — índice de tudo, com uma linha por
documento dizendo para que serve e para quem.

- `docs/tecnico/PLANO-EVOLUCAO.md` — **plano de ataque vigente** (2026-08-02): itens por
  dimensão da auditoria com critério de aceite, mais a dimensão de features.
- `docs/tecnico/AUDITORIA-TECNICA.md` — auditoria técnica completa, achados por severidade.
- `docs/produto/BACKLOG.md` — backlog de funcionalidades e status de cada item.
- `docs/produto/CADERNO-DEFINITIVO.md`, `docs/produto/RELATORIO-EXECUTIVO.md` — visão de
  produto/negócio. O relatório executivo é o documento de apresentação à diretoria e é
  onde moram as **medições de custo por tipo de revisão**.
- `docs/requisitos/` — histórico de requisitos, um adendo datado por marco.
  **Comece pelo `docs/requisitos/LEIA-ME.md`**: índice com uma linha por versão e um mapa
  dos outros documentos. Ficam numa pasta desde 2026-08-01 (eram 10 arquivos de nome quase
  igual na raiz); **não foram consolidados num só de propósito** — o valor deles é serem
  imutáveis e datados, e juntar tudo daria 3.000 linhas sem a cronologia, que é a parte
  útil quando alguém pergunta "por que isso é assim?".
  A **v5.0 é a vigente** (2026-09-07): o primeiro uso real do Admin e a decisão
  de produto que saiu dele — **o revisor cria projeto e cliente** na tela de
  envio, com vínculo automático e auditoria; abas no Cadastro, custo da própria
  revisão, catálogo com caminho para o servidor (`exportar`/`importar_catalogo`,
  provado em servidor descartável), e duas correções de fato: os três papéis
  não-admin são idênticos, e "trocar a própria senha" existe desde 01/09.
  A v4.9 (2026-09-04): o acesso ao servidor conferido entrando —
  funciona, e **o que está no ar é o `master`**, 28 commits atrás do
  `rc-31-08`; o `upgrade head` prescrito é no-op, o deploy do `rc-31-08` é
  recusado no boot sem `CONFIA_EM_PROXY`, não há backup do banco nem nada
  agendado na VM, e a matriz de acesso medida é soberana dentro da VM e somente
  leitura no GCP.
  A v4.8 (2026-09-01): a auditoria completa de 01/09 e as duas
  rodadas de correção que saíram dela — quatro P0, o teto de gasto que era cego
  a preço e a modelo, a lista de cobertura divergindo da CI pela segunda vez, o
  lease estendido à aplicação, o reconciliador agendado e o **EST-1** (sessão
  revogável, com desenho diferente do proposto na v4.7).
  A v4.7 (2026-08-28): o release candidate de 31/08, os sete P0 e os quatro P1.
  A v4.4 (2026-08-18): o primeiro cliente real no catálogo —
  GOL cadastrada (4 projetos, 33 regras via Admin com auditoria), os 488
  cartões de ajuste mapeados (83% alcançáveis pela revisão de texto) e os
  links da Articulate confirmados como não-entrada.
  A v4.3 (2026-08-17): a trilha de qualidade linguística —
  PRO-3 (o v2 corrigido no lugar, com o diagnóstico saído dos apontamentos
  brutos da Etapa 5) e Etapa 8 (os três provedores contra o gabarito) numa
  rodada só de 12 execuções, US$ 4,72. O conserto entregou caso a caso e a
  promoção continua sem base; **o padrão segue v1 + anthropic**.
  A v4.2 (2026-08-16): Fase 0b completa e o começo da Fase 1 no mesmo dia —
  respostas da §6, M3.1/M3.2 (Postgres real na CI), retenção em horas,
  decisão B, o vazamento do renderizador.
  A v4.1 (2026-08-15/16): a trilha M15–M20 executada inteira, um commit por
  fatia.
  A v4.0 (2026-08-15, noite): a auditoria de uma ferramenta
  externa conferida no código antes de entrar (1 confirmada, 4 parciais, 2
  falsas nas consequências), fundida como **M14–M20** do plano de produção em
  vez de programa paralelo; e o **M14 executado** — a aplicação passou a ser
  única, com prova por mutação em que só a seção nova acusa o código original.
  A v3.9 (2026-08-15): a Trilha 2 — o que o sistema faz com os
  dados (inventário de 15 categorias, sem tocar em nada), com o que ele é feito
  (quatro dependências diretas chegavam de carona), onde vai morar e como está
  partido por dentro (log estruturado e a 1ª extração do `tasks.py`). Registra
  os três achados fora do escopo pedido: a limpeza apagaria a captura de **três
  revisões vivas**, duas pastas de material de cliente estavam fora do
  `.gitignore`, e a CI estava vermelha por uma variável minha não declarada.
  A v3.8 (2026-08-14): a política de aplicação deixou de confiar no campo
  `objetivo` da IA — 52 reescritas editoriais seriam gravadas no pacote do
  cliente porque o modelo marcou um booleano (APL-1).
  A v3.4 (2026-08-06, fim da noite): OpenAI como terceiro
  provedor, no papel de segunda opinião mensurável — a promoção a principal é
  por tipo de análise e depende do gabarito. Registra também a diretriz de
  manter a navegação funcional como módulo separado.
  A v3.3 (2026-08-06, noite): a comparação de três revisões do
  mesmo curso — metade do nosso relatório era identificador de código, e sete
  erros de concordância chegaram à IA sem virar apontamento. Registra o
  **MARC-1** e o recall medido.
  A v3.2 (2026-08-06, fim do dia): provedor e modelo de IA
  saem do `.env` para a tela de Cadastro (CFG-1), com pares independentes para
  texto, tela e guia, valendo para o sistema. Registra as **duas mutações que
  passaram verdes** — código defensivo inalcançável por produção e grep de
  fonte confundido com trava —, a lista de exceções do lint de XSS que autoriza
  **por nome de variável**, e o **A11Y-1** (o painel de Cadastro rola de lado
  em 320 px desde sempre, declarado com número e não corrigido).
  A v3.1 (2026-08-06, tarde): trocar de provedor são duas
  linhas e só uma foi trocada — nome de modelo do Google mandado para a API da
  Anthropic, 404 nos 5 lotes da #47. Registra o **MOD-1** (o cruzamento
  recusado antes da chamada, com a regra assimétrica de propósito), o **OBS-1**
  (a causa de cada lote perdido deixa de morrer no log) e as duas lições de
  medição: a mutação que passou verde porque o teste do consumidor não podia
  cobrir o produtor, e o dublê que levantava `TypeError` havia três dias.
  A v3.0 (2026-08-06, manhã): a revisão supunha que todo material é o
  produto final, em português — e a #45 (storyboard PPTX) não é nenhum dos dois,
  com 70 dos 239 apontamentos sendo ruído. Registra o **ORT-3** (estrangeirismo
  escrito certo deixa de ser erro, por dicionário en_US; espanhol recusado por
  medição), o **PROD-1** (instrução de produção sai antes da IA, com o descarte
  declarado) e as **três mutações que passaram verdes** — todas falhas do meu
  próprio teste.
  A v2.9 (2026-08-05, noite): "saí e voltei e perdi uma revisão", e nada havia se
  perdido — faltava o caminho de volta, um endpoint que existia desde o início e a
  tela nunca chamou.
  A v2.8 (2026-08-05): a rodada mais longa da série — as duas
  camadas de ortografia (ORT-1 determinística e ORT-2 por dicionário), o print do
  SCORM que passou a existir, a análise visual a 1/3 do custo, o watchdog que
  matava a revisão trabalhando, o achado visual sem print e a CI que verificava 11
  de 39 passos. Fecha com o padrão da rodada: sete defeitos com a mesma forma —
  **algo que afirmava mais do que sabia**.
  A v2.6 (2026-08-04, tarde): registra o **P0.8 no navegador** (teclado
  ponta a ponta, reflow em 320 px e zoom 200% no Edge headless), os **seis defeitos reais de
  WCAG AA** que a medição achou, os **três defeitos do próprio medidor** — um deles um falso
  negativo, o sexto tropeço da mesma família e o segundo seguido de quem estava medindo — e
  o fechamento de **N.3** (`/status` contradizendo a si mesmo) e **N.4** (`progresso.py` de
  52% para 98%).
  A v2.5 registra o **MED-1** (o arnês que torna o gabarito barato), o **TST-2** (a
  cobertura era 81%, não 41%), o **ROB-2** e os três defeitos que apareceram por terem ido
  medir.
  A v2.4 registra o **ROB-1** (o caminho inteiro sob teste,
  validado por mutação — e a mutação que passou verde, revelando que faltava o fixture de
  DOCX), a **afirmação falsa no documento de apresentação à diretoria** (§5.2 dizia que
  Storyline não era atendido), o lint de contagem sem data, e três achados novos: `.env`
  não reproduzível, reprocessar que não existe e a janela barata do SEG-5. Também as
  respostas escritas para "onde o sistema vai morar" e "o que falta definir na execução
  dupla".
  A v2.3 registra a revisão de tela medida (US$ 0,0077/tela), o print em cada apontamento,
  o renderizador headless com os limites declarados e o consumo de IA que somava errado.
  A v2.2 registra os dois relatos de uso real de 2026-08-02 (o DOCX que
  "voltou sem ajuste" e o link "sem achado visual"), os dois defeitos silenciosos achados
  ao investigá-los e os primeiros itens do plano de evolução.
  A v2.1 registra os três defeitos de observabilidade encontrados em uso
  real (recusa de fornecedor virando 500, revisão sem coluna de erro, falha total
  registrada como "Concluído Parcial") e a saída da leitura de guia do SDK da Anthropic.
  A v2.0 registra o roadmap por fases definido pelo usuário, as decisões do SRT (Fase 1),
  a calibração do ruído de Storyline e tudo que se descobriu sobre o DOCX de tradução e o
  link do Review 360 antes de construir a Fase 2.
  A v1.8 registra as decisões do P7.1 (camada de provedor de IA, RF-052). **Atenção ao ler:
  ela afirma que o adaptador do Gemini nunca falou com a API real — isso era verdade em
  2026-07-29 e deixou de ser em 2026-08-01** (revisão #33, 64.467 tokens de entrada). O
  adendo é imutável por desenho; a correção está aqui e na v2.1.
  A v1.5 responde às perguntas de escopo sobre imagem, vídeo, UX e teste funcional;
  a v1.6 registra as decisões do P1.5 (regras e critérios reais), fatia por fatia;
  a v1.7 registra três pedidos ainda **não implementados** — cadastro de requisitos pelo
  Admin (RF-050, cor por verificação estática), padrão de revisão da própria Revvo
  (RF-051, nível que hoje não existe) e provedor de IA por tipo de revisão (RF-052).
- `docs/produto/RESUMO-E-CUSTOS.md` / `.html` / `.pdf` — resumo executivo para negócio (o `.html` é a
  versão de página/impressão e a **fonte do PDF**; regere com `gerar-pdf.bat`, que usa o
  Edge headless para o PDF não divergir da página). Conteúdo: como o sistema funciona, o que
  existe hoje, **custos de IA medidos e preços de tabela conferidos em 2026-07-30**,
  como os fornecedores cobram e roadmap. Atenção: registra que o Sonnet 5 sobe de
  US$ 2/10 para US$ 3/15 em **01/09/2026** (+50% por revisão).
- `docs/tecnico/SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`/`.pdf` — política de dados e estratégia de IA.

## Regras de segurança sempre válidas

- Nunca versionar conteúdo de cliente: `.gitignore` já bloqueia `*.zip`, `*.pptx`,
  `*.docx`, `*.xlsx`, `*.db`, `.env` — não remover essas linhas sem entender o motivo
  (ver achados I.1/I.4 da auditoria).
- Commit e push são parte do processo — **mas nunca com a verificação vermelha.** Ver
  "Commit e push" abaixo.
- **Nunca gastar crédito de API por conta própria — de nenhum provedor.** Vale para a
  Anthropic (`testar_fluxo.py`, `scripts/experimento_variabilidade.py`) e para o Gemini.
  Chamada real só quando o usuário pedir explicitamente naquela conversa; o gasto tem de
  vir de ele testar a ferramenta, não de verificação nossa. Para verificar código, usar os
  scripts de custo zero (`testar_aplicacao`, `testar_regras`, `testar_guias`,
  `verificar_acessibilidade`, `perfilar`) ou dublê de API, como o `testar_guias.py` já faz.

## Commit e push (regra vigente desde 2026-08-02)

**Commitar e empurrar fazem parte do trabalho, não são um passo extra a pedir.** Decisão
do responsável: *"O commit e push fazem parte do processo ideal? Se sim, sempre faça commit
e push."*

A regra anterior — pedido explícito a cada vez — tinha um custo que só apareceu na
prática: um dia inteiro de trabalho ficou em árvore suja, e o remoto estava **19 commits
atrás**. Código não commitado não tem histórico, não tem cópia fora da máquina e não dá
para bisseccionar.

### Quando

Ao **terminar uma unidade de trabalho coerente**, com a verificação verde. Não a cada
arquivo salvo, e nunca no meio de algo pela metade.

### Condições que continuam valendo

1. **Verificação verde primeiro.** Rodar a suíte de custo zero antes de commitar. Commit
   vermelho não serve para bisseccionar depois — e foi por isso que os dois commits de
   2026-08-02 foram conferidos separadamente, cada um num worktree próprio.
2. **Nada de segredo nem conteúdo de cliente.** O `.gitignore` é a rede (`.env`,
   `backups/`, `dados-cliente/`, `capturas/`, `*.db`, `*.zip`, `*.docx`), mas **conferir
   antes**: `git status --porcelain --ignored` e `git ls-files` mostram o que escapou. Uma
   pasta nova entra no `.gitignore` como PASTA, não só por extensão — basta salvar ali um
   `.png` de print de curso para o material do cliente escapar por uma extensão que
   ninguém listou.
3. **Push só quando for fast-forward.** Conferir com
   `git merge-base --is-ancestor origin/master HEAD`. Se o remoto tiver commit que não
   está aqui, buscar e integrar — nunca resolver com `--force`.
   **Desde 2026-08-26 um `git push` alimenta os DOIS remotos** (base na conta do Kinder,
   backup na do responsável — ver a linha "Git" no topo deste arquivo). Se a saída mostrar
   um dos dois falhando, **os espelhos divergiram e isso precisa ser resolvido na hora**:
   espelho que só é conferido no dia em que o principal cai não é backup, é esperança.
4. **Mensagem que explica o POR QUÊ.** O histórico deste projeto é usado para responder
   "por que isso é assim?"; um `git log` de "ajustes" não responde nada.
5. **Commits separados por assunto**, quando os arquivos permitirem. Quando não
   permitirem — `index.html` foi tocado por seis frentes em 2026-08-02 e não há como
   fatiar por trecho sem modo interativo —, é melhor um commit maior com mensagem
   detalhada que um commit que quebra a verificação.

### O que continua exigindo pedido explícito

- **Reescrever histórico já enviado**: `push --force`, `rebase` do que está no remoto,
  `reset --hard` sobre commit publicado.
- **Apagar branch ou tag** no remoto.
- **Pular hook ou assinatura** (`--no-verify`, `--no-gpg-sign`). Hook que falha se
  investiga, não se contorna.

### Branch

O trabalho vai direto em `master` — é a convenção do projeto e todo o histórico está lá,
com um único responsável. **Se o projeto ganhar mais de uma pessoa mexendo no código, isto
muda**: aí passa a ser branch por assunto + pull request, e esta seção precisa ser
reescrita.
