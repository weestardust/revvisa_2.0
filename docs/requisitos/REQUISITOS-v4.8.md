# Requisitos — adendo v4.8 (2026-09-01)

> A auditoria completa de 01/09 e as **duas rodadas de correção** que saíram
> dela. A auditoria não tocou em nada (`git status` idêntico antes e depois); as
> rodadas foram autorizadas item a item pelo responsável. **Zero IA paga, zero
> segredo lido, `.env` e `scorm_review.db` intocados. 31 mutações, 30 acusadas.**
> Branch **`rc-31-08`**; `master` continua sem uma linha deste ciclo.

Adendo imutável, como os anteriores. O que envelhecer aqui é corrigido no
`CLAUDE.md`, não neste arquivo.

---

## 1. O achado que o responsável contestou, e a reconferência deu razão aos dois

**C1 — ninguém conseguia enviar arquivo, e o console estava limpo.**
`app.js:1681` chamava `selecionarAba`, função que **não existe** — o nome real é
`selecionarTipoEntrada`. O `ReferenceError` matava `iniciarApp()` inteiro: sem
abas, sem `accept` no campo de arquivo, sem a seção Cadastro, sem o painel de
custo. E o console também ficava vazio, porque o `catch` do fluxo de login
engolia a exceção.

O responsável contestou: *"Como assim ninguém consegue enviar arquivo? Eu testei
e enviei."* A reconferência deu razão aos dois, e o que mudou foi o **escopo da
minha afirmação**, não o diagnóstico:

| Onde | O defeito alcança? |
|---|---|
| `app.js` do branch `rc-31-08`, hoje | **sim** — reproduzido no navegador |
| `master` | **não** — a linha não existe lá |
| Teste feito antes de 28/08 18:31 | **não** — é quando a linha nasceu |
| Aba já carregada antes do erro | **não** |
| Chamada direta à API / `/docs` | **não** |

A lição de método é a que fica: eu havia escrito *"ninguém consegue enviar"* sem
qualificar **qual código** e **desde quando**. Um defeito real descrito com
escopo maior do que ele tem custa credibilidade na próxima vez. A afirmação foi
corrigida no lugar, em vez de defendida.

Verificado depois do conserto: o script de acessibilidade por navegador voltou de
57/58 para **60/60**.

---

## 2. Primeira rodada — os quatro P0 e o que veio junto

### P0.1 — `categorias_ativas = []` significava "todas"

A lista vazia atravessava **três camadas** sendo perdida, cada uma por um motivo
diferente:

| Camada | Como perdia |
|---|---|
| `criterios.py` | `if valor:` — `[]` é falsy, então não entrava no dicionário combinado |
| `app.js` | só mandava o campo **se houvesse caixa marcada** |
| filtros do worker | `if ativas:` — mesma armadilha, três vezes |

Quem desmarcasse todas as categorias pagava revisão completa achando que tinha
desligado a análise. **Agora são três estados, do formulário até a cobertura:**
ausente = todas, `[]` = nenhuma, lista = as marcadas. E a **chamada paga não
acontece** quando o projeto não tem categoria de IA — o quadro de cobertura
declara a linha em vez de a revisão terminar em silêncio.

O `_formatar_categorias` levanta `ValueError` e **não** `assert`: `python -O`
remove asserts, e a barreira sumiria em produção exatamente onde ela importa.

### P0.2 — "Concluído" com a análise visual falhada

O `parcial` só existia para texto. Telas ou parecer podiam morrer por inteiro e a
revisão terminava **`Concluído`** — que na tela é indistinguível de *"revisamos
tudo e está bom"*, a leitura mais cara que este sistema pode induzir (a família
de 2026-08-02).

Nasce **`app/services/escopos.py`**, com **seis desfechos** — `NAO_PEDIDO`,
`NAO_APLICAVEL`, `CONCLUIDO`, `PARCIAL`, `FALHOU`, `CANCELADO` — e a coluna
`escopos_json` (migração `7c4e1b98d5a2`). Cada escopo **pedido** declara como
terminou, e qualquer um que não entregou puxa a revisão para `Concluído
Parcial`.

São seis e não dois de propósito: `NAO_PEDIDO` e `NAO_APLICAVEL` são estados
legítimos que **não** podem virar falha (o revisor marcou "Telas" num PPTX, que
não tem tela), e dobrá-los em "falhou" faria toda revisão de PPTX terminar
parcial.

### P0.3 — a aplicação não sabia se o banco estava na migração dela

`app/core/esquema.py`, **somente leitura**. Ele **não importa `alembic.command`
de propósito**: detectar não pode virar migrar sozinho, que é o M10. Cinco
estados (`OK`, `ATRASADO`, `ADIANTADO`, `SEM_VERSAO`, `INDISPONIVEL`), e
`_banco_esta_atras` erra para `True` quando não consegue caminhar a cadeia —
"não sei" não pode virar "está tudo certo".

Fora de dev o `/ready` **bloqueia**; em dev registra ERRO e deixa passar (a CI e
a máquina de quem programa criam esquema por `create_all`, e recusar ali
quebraria a suíte inteira sem nenhum ganho).

**A auditoria daquele dia achou a própria máquina três migrações atrás**, com
quatro colunas faltando. Nada quebrava no boot: quebraria no meio de uma revisão
já paga, com `no such column`, sem nada dizendo que a causa era o esquema. Daí
também a **§5b** do `PEDIDO-DE-INFRAESTRUTURA` — o procedimento de migração,
passo a passo, com rollback e com o que **não** fazer.

### P0.4 — a trilha de 180 dias COPIAVA conteúdo do curso

O detalhe de `apontamento.editar` guardava **o texto da sugestão da IA e o do
revisor**, 120 caracteres de cada. Material de cliente sobrevivendo **três vezes**
à retenção de 24 h, numa tabela que existe para dizer *quem fez o quê*, não *o
quê*.

Agora grava `chars_ia`/`chars_revisor` — **comprimento e não hash**, e a escolha
tem motivo: hash de frase curta se quebra por força bruta em minutos, então um
hash daria a impressão de anonimato sem o anonimato.

### O que veio junto na mesma rodada

- **A6 — o teto de gasto era cego a preço e a modelo.** Eram três constantes em
  **dólar**, medidas contra o Sonnet a 2/10. Trocar a tabela de preço não mudava
  o número; trocar para o Opus (2,5×) também não. Agora a constante é o **perfil
  de token** (que é o que a medição observou e o que não muda quando o
  fornecedor reajusta) e o preço sai da tabela: 2/10 → **US$ 9,62** · 3/15 →
  **US$ 14,43** · Opus → **US$ 24,05**. Modelo sem preço devolve **NÃO
  ESTIMÁVEL**, nunca zero — zero diria "cabe no teto" sobre o que ninguém
  consegue estimar.
- **A3 — `=` no começo de uma sugestão virava FÓRMULA no XLSX.** O openpyxl
  detecta pelo prefixo, e o Excel mostrava `#NAME?` no lugar do texto.
  `escrever_texto` força `data_type='s'`. **O texto não é higienizado** — o `=`
  chega inteiro; o que muda é o tipo da célula.
- **EST-2 — login que falha passou a existir.** `origem_ip` e `requisicao_id` na
  trilha, ação `login.falha`. **A resposta HTTP continua idêntica nas três
  recusas** (senha errada, e-mail inexistente, conta inativa) — o motivo fica só
  do lado de dentro, senão a trilha nova desfaria a proteção contra enumeração
  de contas. A senha nunca é gravada, em campo nenhum, nem truncada, nem em
  hash.
- **M5 — a limpeza apagava revisão em voo.** Expirada em estado não-terminal
  agora é **adiada** e contada no arquivo de estado; o ciclo seguinte a apaga.
  Adiar não vira "nunca apagar".
- **M1 — um bloco que falhava sumia com a seção Cadastro inteira.** Uma chamada
  decide "é admin?"; as outras nove em `allSettled`, com erro por bloco.
- **M3 — `CONFIA_EM_PROXY` virou condição de boot** fora de dev, com a
  consequência escrita na mensagem: sem `--proxy-headers` o rate limit do login
  colapsa num balde único para o mundo inteiro, e o IP da trilha nova passa a
  ser o do proxy.
- **P1.2 — três tetos que faltavam no baixador** (bytes por resposta, tempo
  total, redirecionamentos). **Limite declarado no código:** isso limita o que é
  **retido**, não o que é **recebido** — `cliente.get()` já materializou o corpo.
  Streaming de verdade é o EST-3.

---

## 3. Segunda rodada — a lista que eu propus

### M2 — a lista de scripts da cobertura divergia pela SEGUNDA vez

`testar_marcacao` e `testar_ooxml` estavam na CI e **fora da medição de
cobertura**. O segundo é o que **reescreve o XML do arquivo do cliente**, e o
piso estava sendo avaliado sem o único script que o exercita de propósito.

O comentário escrito em 2026-08-06, quando a lista divergiu pela primeira vez,
previa exatamente isto: *"desta vez o módulo faltante já tinha cobertura por
outro caminho; na próxima pode não ter"*.

Agora **a lista sai do YAML da CI**. O que resta no `medir_cobertura.py` é a
lista de **exclusões**, cada uma com o motivo ao lado — que é a única parte que
exige julgamento:

| Excluído | Motivo |
|---|---|
| `medir_cobertura` | é o próprio medidor (recursão) |
| `verificar_acessibilidade_navegador` | exige Edge; a cobertura ficaria dependente da máquina, e o piso deixaria de significar a mesma coisa na CI e aqui |
| `gerar_css` | na CI roda com `--conferir`; sem o argumento ele **reescreve** o `app.css` |

`scripts_da_ci()` **falha alto quando não acha nada** — zero script casado
significa que o formato do YAML mudou, e o desfecho tranquilizador (medir zero e
imprimir 0%) é o defeito que a função existe para impedir. É a lição do
`testar_rotas`, que na primeira versão varria zero rota e passava com zero
verificações.

**36 → 43 scripts. Cobertura 84,7% → 86,6%** — e o número subiu **porque a lista
parou de divergir**, não porque alguém escreveu teste novo.

### M8 — pisos por módulo de 3 para 10

O critério não mudou: piso onde uma linha não exercitada custa algo a alguém.
Mudou o que se sabe que existe. Cada piso fica **~6 pontos abaixo do medido** —
piso colado no medido fica vermelho no primeiro refactor legítimo, e alarme falso
ensina a desligar verificação.

| Grupo | Módulos |
|---|---|
| escrevem no arquivo do cliente | `ancoragem` 90 · `pacote` 75 · `ooxml` 90 · `politica_aplicacao` 90 |
| decidem o que o sistema **afirma** ter feito | `transicao` 90 · `escopos` 80 · `cobertura` 85 |
| freios | `custos` 90 · `execucao` 80 |
| sinal de vida | `progresso` 85 |

Piso global 75% → **80%**.

### M4 — o lease do P0.5 não cobria a APLICAÇÃO

A guarda do M14 fecha **redelivery de tarefa já concluída**. Ela não fecha duas
invocações **vivas**: com `acks_late`, a reentrega chega enquanto a primeira
ainda roda, e as duas encontram a revisão em `GERANDO_PACOTE` — que a guarda
permite **de propósito**, porque é por ali que a retomada legítima acontece.

Daí em diante é o P0.5 letra por letra: as duas usam a pasta **fixa**
`aplicar_<id>`, e o `finally` de qualquer uma apaga o trabalho da outra. **Aqui é
diferente do P0.5 num ponto que importa:** não há IA paga no caminho, então
ninguém paga dobrado — o que se corrompe é **o pacote que o cliente vai
baixar**, e o `limpar_pacote` já apagou o `.zip` anterior.

A recusa **não toca em `status`**, pela mesma razão do P0.5: a revisão fica sob o
dono do lease, que é quem vai concluí-la, e mexer no status aqui seria a
regressão que o M17 proíbe.

A prova (§8f do `testar_e2e`) planta **um arquivo dentro da pasta da execução
viva**: sem ele, a asserção não distinguiria *"não apagou"* de *"nunca existiu"*.
E exige a metade oposta — com o lease livre, a **mesma** invocação trabalha —,
senão um `return` incondicional no começo da tarefa passaria por tudo.

### M6 — o reconciliador do M15 não tinha gatilho próprio

`scripts/reconciliar.py` foi escrito em 15/08 para re-enfileirar a revisão
`Pendente` órfã — a que o processo web comitou e não conseguiu enfileirar. O
**único** gatilho era a rota `/status`, ou seja: alguém com a tela aberta. **Quem
fecha a aba é justamente quem precisa** — a revisão fica parada até o watchdog de
45 min mandar enviar o arquivo de novo, e o reenvio custa uma revisão paga
inteira.

Entrou no Agendador **de 15 em 15 minutos**, e não diário. Diário chegaria
**depois** do watchdog: recuperar de madrugada uma revisão enviada às 10h não
recupera nada, porque o usuário já recebeu a falha e já reenviou.

Nasce em **modo relatório**, como a limpeza (a trava do M12) — e **a assimetria
está escrita no `.bat` e na saída do agendador**, porque ela é o que quem decide
precisa saber:

> O modo relatório da limpeza é **gratuito** — nada é apagado, nada se perde. O
> daqui **não é**: enquanto ficar em relatório, cada órfã não recuperada é uma
> revisão paga de novo. O modo seguro de um não é o modo seguro do outro.

Os dois interruptores (`--limpeza-aplicar` e `--reconciliar-aplicar`) são
**independentes** de propósito: apagar material de cliente e re-enfileirar tarefa
são decisões que não têm nada a ver uma com a outra.

### EST-1 — sessão revogável, e o desenho mudou no caminho

Até 01/09 a **única** alavanca contra um token vazado era **desativar a conta**.
Ela funciona — o `Usuario` é relido do banco a cada requisição — e derruba a
pessoa junto com o atacante: ela fica sem trabalhar até alguém reativar. Trocar a
senha não derrubava nada, e a docstring do próprio endpoint dizia isso desde
27/08. Numa conta comprometida, *"troque a senha"* é o primeiro conselho que
qualquer um dá, e ele não alcançava quem já estava dentro.

**O desenho implementado é diferente da proposta que a v4.7 registrou**, e a
diferença é o motivo de ele ter cabido numa rodada:

| | proposta (`tv` inteiro) | o que ficou (instante × `sli`) |
|---|---|---|
| Claim nova no JWT | sim (`tv`) | **nenhuma** — o `sli` já existe desde 27/08 |
| Token antigo | precisa de regra de compatibilidade | recusado enquanto houver revogação, e é o lado seguro |
| Renovação | exigia `renovar_access_token` **reler o banco** | **nada a mudar** — a renovação preserva o `sli`, então o token renovado já nasce revogado |
| Migração | coluna não-nulável com default | nulável; `NULL` = nunca revogado |

**A linha da renovação é a que decidiu.** Com `tv`, esquecer de reler o banco ali
seria a implementação parcial que a própria proposta chamava de *"pior que
nenhuma"*. Com o corte por `sli` **não há o que esquecer**: a propriedade sai de
graça, porque a renovação preserva o início da sessão por construção.

**Os três gatilhos, e por que dois deles são diferentes:**

- `POST /auth/senha` (a própria pessoa) grava o corte no **`sli` do próprio
  token**, e a comparação em `dependencies` é **estrita**. Toda sessão anterior
  cai; **a de quem trocou sobrevive**. Cortar em "agora" deslogaria quem acabou
  de trocar — o que parece defeito e ensina a não usar a função;
- `PATCH /admin/usuarios/{id}` **com senha** grava "agora": quem revoga é outra
  pessoa, não há sessão a preservar. Uma edição **sem** senha (trocar o papel)
  **não** revoga de carona — deslogaria a pessoa sem motivo;
- `POST /admin/usuarios/{id}/revogar-sessoes`, com botão na tela.

**O endpoint próprio existe porque a alavanca que havia era grossa demais.** Numa
*suspeita* (notebook perdido, sessão aberta em máquina emprestada) o custo de
desativar a conta era alto demais para o tamanho da suspeita, e o resultado
previsível é ninguém agir. Aqui as sessões caem, a conta continua ativa, a pessoa
entra de novo — custo de agir quase zero, que é a condição para alguém agir na
dúvida em vez de esperar a certeza.

**O que continua não existindo, e é decisão:** revogar **um** token específico. A
coluna guarda um instante, não uma lista — isso exigiria `jti` por token e um
lugar para a lista viver, com prazo de limpeza próprio. Desproporcional para o
caso que existe.

**Limite declarado:** o `sli` é epoch **inteiro** e o corte tem microssegundos,
então um login no **mesmo segundo** da revogação é recusado. Erra para o lado
seguro e custa uma tentativa a mais dentro do primeiro segundo.

---

## 3b. Terceira rodada — o que não dependia de decisão nem de crédito

### EST-3 — o teto limitava o retido, não o recebido

`cliente.get()` materializa o corpo **antes** de qualquer conta: o teto de bytes
valia para o que ficava retido, e uma resposta de 5 GB ainda passava pela
memória do processo da API. Virou `cliente.stream()`, com o laço de
redirecionamento reescrito em volta (`_abrir_em_fluxo`) — o `httpx` não sabe
fazer, entre um salto e outro, as duas coisas que este download precisa:
reconferir o destino e reconectar no IP validado.

**A prova é por contagem NA ORIGEM.** O servidor de mentira conta quantos blocos
chegou a produzir: 512 com o corpo materializado, 16 com fluxo. Contar do lado
de cá não distinguiria — de cá o número de blocos *lidos* é o mesmo. E são 16 e
não 3 porque `iter_bytes` foi chamado com 64 KiB: a granularidade do corte é a
do **pedido de leitura**, não a do servidor. Está escrito no teste, porque um
número "quase certo" sem explicação vira asserção frouxa no dia em que alguém
mexer no tamanho do bloco.

**E o DNS rebinding fechou junto.** `_conferir_endereco` resolvia e validava; o
`httpx` resolvia **de novo** ao conectar. Entre as duas resoluções cabe um
servidor de DNS que devolve IP público na primeira e `169.254.169.254` na
segunda — o endereço de metadados da nuvem buscado com a nossa conferência tendo
dito "é público". Nenhum teto alcança isso: é mecanismo. Agora a função
**devolve** o IP e `_fixar_ip` reescreve a URL para conectar nele, com `Host` e
`sni_hostname` preservados. O `sni_hostname` faz duas coisas necessárias:
escolhe o certificado no servidor **e** é o nome contra o qual ele é verificado
— sem ele, conectar por IP faria toda origem HTTPS ser recusada, e trocar
"rebinding possível" por "HTTPS quebrado" não é conserto.

**A mutação que desliga a reconferência por salto passou verde duas vezes**, por
motivos diferentes: na primeira o cenário não tinha redirecionamento nenhum (a
mutação se aplicava ao arquivo e não alcançava caminho nenhum); na segunda o
redirecionamento estava no endereço **base**, e quem recusava era outra guarda —
`_resolver_url_final` já reconfere o salto dele. A proteção existia em dois
lugares e o teste media o errado. O cenário que funciona é o salto de um
**recurso interno** para **outro host**.

### A11Y-1 — o painel de Cadastro rolava de lado desde sempre

448 px num viewport de 320 (WCAG 1.4.10, Must). A causa foi a mesma em cinco
lugares: item de flex e de grid nasce com `min-width: auto` e **recusa encolher
abaixo do conteúdo** — o navegador nem chega a tentar quebrar.

**O diagnóstico teve de ser consertado antes da tela, e essa parte vale mais.**
Listar todo elemento cuja borda direita passa do viewport lista o painel
inteiro, porque filho dentro de pai largo demais também passa: a causa fica
escondida no meio da consequência. A medida certa é `scrollWidth > clientWidth`
— quem não acomoda o próprio conteúdo. E ela precisou de um filtro:
`.apenas-leitor`, o rótulo de leitor de tela, tem 1 px de largura com o texto
inteiro dentro e `overflow:hidden` — transborda a si mesmo **por construção** e
aparecia no topo da lista.

O `[ACHADO]` virou asserção, validada por mutação. Achado que não vira trava
volta em silêncio no primeiro campo novo.

### M9 — o lock sem `psycopg`

Congelado em 15/08; o `psycopg` virou dependência direta no dia seguinte e o
`freeze` nunca foi refeito. Instalar por ele dava um sistema que sobe, com
SQLite funcionando e **PostgreSQL inexistente**. As duas linhas foram
acrescentadas à mão, na versão que produziu os testes verdes contra o Postgres
real; nenhum dos 58 pacotes existentes foi tocado, porque um `freeze` novo
mudaria várias versões e invalidaria a série de baselines de medição. **A
regeneração por venv limpo continua pendente, e está escrita no próprio
arquivo.**

---

### TST-6 — as ações da CI em Node 20

`actions/checkout@v4` e `actions/setup-python@v5` declaram **Node 20**, que a
GitHub está aposentando. Estava adiado **de propósito** desde 27/08, e o motivo
era bom: a CI é o instrumento em que se confia na semana em que tudo o mais está
mudando. O risco de adiar estava declarado — *quando o Node 20 sair, a CI fica
vermelha sozinha, sem ninguém ter mexido em nada*. A estreia passou; o adiamento
venceu. Ambas em **v7**, com a CI verde depois.

### O relatório da auditoria não existia

A auditoria foi entregue **na conversa**, porque o pedido era não tocar em nada.
Depois as rodadas citaram-na: a v4.8 chegou a apontar *"a §23 do relatório de
auditoria de 01/09"* — **um documento que nunca existiu**.

Referência a documento inexistente não quebra em lugar nenhum: o texto continua
legível, o `verificar_docs` não a alcança (é prosa, não link), e só quem vai
procurar descobre. É a mesma família do link quebrado em markdown, num formato
que o lint não cobre.

Nasce [AUDITORIA-01-09.md](../tecnico/AUDITORIA-01-09.md), com os 34 achados e o
estado de cada um **depois** das três rodadas — e a §16 da `AUDITORIA-TECNICA`
registra o que ele move nos achados antigos: **T.3 fechou** (a limpeza deixou de
apagar revisão em voo) e **I.2 voltou**, não por regressão de código, mas porque
há 6 cópias de `.env` feitas à mão antes de editá-lo.
(A afirmação de que *"o procedimento de backup copia o `.env`"* foi **corrigida em 02/09**: o
`backup.py` copia só o banco — ver a §16 da `AUDITORIA-TECNICA`.)

**A regra que fica: auditoria sem arquivo não é auditoria, é conversa.**

---

## 4. Cinco lições de método

1. **O teste do botão do EST-1 era teatro.** A asserção era `"derrubar sess" in
   js`. A mutação que tira o botão do `append` deixa o objeto sendo **criado**,
   com texto e listener, e nunca chegando ao DOM — a string continua no arquivo e
   o usuário nunca vê o botão, que é **exatamente** a "capacidade sem consumidor"
   que a asserção existia para impedir. Passou **verde**. Agora exige-se o elo:
   criado **e** anexado.
2. **`testar_admin` afirmava um elo por PROXIMIDADE no fonte** — 900 caracteres
   entre `carregarCadastro` e `desenharConfigIA`. O refactor do M1 afastou as
   linhas sem quebrar a chamada, e o teste ficou vermelho. Asserção que quebra
   sem defeito ensina a desligar verificação; virou "está dentro do corpo da
   função", com a observação de que a prova forte é a do navegador.
3. **O `testar_postgres` recusou um valor de enum que eu inventei ao
   transcrever** (`config_ia.definir`, quando o real é `config_ia.editar`). No
   Postgres aquele caminho **substitui o CHECK inteiro**, então a migração teria
   removido um valor válido em produção. Conferido depois contra o modelo: 26 de
   26.
4. **A primeira versão da §10 do `testar_auth` era flake por construção** — fazia
   login de verdade e dormia entre um e outro, e o `sli` é epoch **inteiro**
   enquanto o corte tem microssegundos. O resultado dependia da fração de segundo
   em que a execução caía. Virou relógio controlado por `inicio_sessao`
   explícito, que é um parâmetro que `criar_access_token` já aceitava.
5. **O botão novo piorou um defeito pré-existente, e isso só apareceu porque foi
   medido.** O A11Y-1 (o painel de Cadastro rolando de lado a 320 px) foi de 609
   para **697 px**. Mitigado com `flex-wrap` + `min-w-0` — as duas juntas, que é
   a lição de 2026-08-05 — e ficou em **448 px**, melhor que antes. **O A11Y-1
   continua aberto**: os formulários antigos seguem transbordando.

---

## 5. Números

**43 scripts, 2.882 verificações numeradas, zero vermelhos.** A lista sai da CI
desde o M2; os 2.684 do ciclo anterior somavam 41 scripts e **não são
comparáveis**.

| Script | Antes | Depois |
|---|---|---|
| `testar_e2e` | 233 | **259** |
| `testar_admin` | 212 | **227** |
| `testar_auth` | 111 | **128** |
| `testar_cobertura` | 58 | **85** |
| `testar_custos` | 72 | **80** |
| `testar_ambiente` | 35 | **75** |
| `testar_baixador` | 37 | **66** |
| `testar_operacao` | 48 | **61** |
| `testar_gabarito` | 82 | **90** |
| `testar_regras` | 84 | **89** |
| `testar_limpeza` | 42 | **48** |
| `testar_edicao` | 24 | **32** |

Cobertura **86,6%** (piso 80%), **10 pisos por módulo**. Navegador 60/60.
PostgreSQL 16 real 14/14, com a cadeia inteira de migrações. **31 mutações, 30
acusadas** — a que passou verde virou correção do teste.

Três migrações novas (`7c4e1b98d5a2`, `3b9f0c15ae47`, `4e2a71c3f905`), testadas
`upgrade`/`downgrade`/`upgrade` em SQLite descartável **e** contra PostgreSQL 16
embutido. **Nenhuma foi aplicada em banco real.**

---

## 6. O que fica aberto, e de quem é

**Do responsável (decisão, credencial ou infraestrutura):**

1. **As 6 cópias de `.env` em `backups/`** com `SECRET_KEY`, Anthropic e Gemini
   **vigentes**. É o item mais grave em aberto, e é o mesmo achado I.2 que já
   fechou uma vez em 04/08 — voltou por outro caminho, o do procedimento de
   backup que copia o arquivo inteiro.
2. **`IA_PRECOS_USD` ainda em 2/10** quando a tabela virou 3/15 em 01/09. O
   código agora reage ao preço; o `.env` não foi atualizado, então cada revisão
   registra ⅔ do custo real.
3. **Seis migrações pendentes** no banco real — as três do release de 31/08
   (`ce26106a03a9`, `164e3457d19f`, `a71f4d2c9e83`) mais as três deste ciclo.
   Procedimento na §5b do `PEDIDO-DE-INFRAESTRUTURA`.
4. **`CONFIA_EM_PROXY` no `.env` do servidor** — sem ela o boot recusa fora de
   dev, de propósito.
5. **Levar `rc-31-08` para `master`**, de onde o deploy sai.
6. **Ligar (ou não) o modo `--aplicar` da reconciliação**, sabendo que aqui o
   modo relatório custa.

**Na fila técnica:** **EST-3** (streaming de verdade no baixador + DNS
rebinding), **EST-4** (o corpus da extração segue descartado), **B1**
(passlib/bcrypt, que exige mexer em dependência), **A11Y-1** (os formulários
antigos do Cadastro), **M9** (o `requirements.lock` está desatualizado desde
16/08 — `psycopg[binary]` virou dependência direta e não foi congelada).

**Decisões de produto, sem código pendente:** o gabarito P2.7, medir o ganho da
revisão dupla, a revisão gráfica de PPTX (nota técnica em
`NOTA-REVISAO-VISUAL-PPTX.md`, sem uma linha de código) e o resumo em Word.
