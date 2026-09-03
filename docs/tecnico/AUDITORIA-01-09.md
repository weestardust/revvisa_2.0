# Auditoria de 01/09/2026 — achados e o que aconteceu com cada um

> **Por que este arquivo existe, e o defeito que ele conserta.** A auditoria de
> 2026-09-01 foi pedida **sem tocar em nada** e entregue na conversa, não em
> disco. Depois vieram três rodadas de correção, e a v4.8 chegou a citar *"a §23
> do relatório de auditoria de 01/09"* — **um documento que nunca existiu**.
> Referência a documento inexistente não quebra nada: o texto continua legível e
> só quem vai procurar descobre. É a mesma família do link quebrado em markdown
> que o `verificar_docs` existe para pegar, num formato que ele não alcança
> (prosa, não link).
>
> Escrito em **2026-09-01**, depois das três rodadas. Cada achado traz o estado
> **de hoje**, não o do dia da auditoria — e onde os dois diferem, os dois estão
> escritos.

**Condições da auditoria:** `git status` idêntico antes e depois; nenhuma chamada
de IA paga; nenhum segredo lido; `.env` e `scorm_review.db` intocados. Os testes
das categorias 2 e 3 rodaram em cópia descartável, com banco temporário e
provedores falsos.

---

## 1. Quadro geral

| | Achados | Fechados | Abertos |
|---|---|---|---|
| **Bloqueadores de uso (C)** | 1 | 1 | 0 |
| **P0 — corrompe ou mente sobre o resultado** | 5 | 5 | 0 |
| **P1 — limite ausente ou tardio** | 4 | 4 | 0 |
| **A — achados de comportamento** | 6 | 6 | 0 |
| **M — manutenção e operação** | 9 | 8 | **1** |
| **EST — estruturais** | 4 | 3 | **1** |
| **Do responsável** (decisão, credencial, infra) | 5 | 0 | **5** |
| **Total** | **34** | **27** | **7** |

Dos 7 abertos, **5 são do responsável** e 2 são técnicos com motivo escrito
(M9 e EST-4). O A5 fechou em 03/09 — ver abaixo.

---

## 2. O bloqueador, e a contestação que o corrigiu

**C1 — `app.js:1681` chamava `selecionarAba`, função que não existe.** ✅ fechado

O `ReferenceError` matava `iniciarApp()` inteiro: sem abas, sem `accept` no campo
de arquivo, sem a seção Cadastro, sem o painel de custo. O console também ficava
vazio, porque o `catch` do fluxo de login engolia.

**O responsável contestou** — *"eu testei e enviei"* — e a reconferência deu
razão aos dois. O defeito era real; **a minha afirmação é que tinha escopo maior
do que o defeito**:

| Alcança? | |
|---|---|
| `app.js` do branch `rc-31-08` | **sim** — reproduzido no navegador |
| `master` | não — a linha não existe lá |
| Teste feito antes de 28/08 18:31 | não — é quando a linha nasceu |
| Aba já carregada antes do erro | não |
| Chamada direta à API / `/docs` | não |

**A lição de método:** eu havia escrito *"ninguém consegue enviar"* sem
qualificar **qual código** e **desde quando**. Defeito real descrito com escopo
maior do que tem custa credibilidade na próxima vez. Corrigido no lugar, em vez
de defendido.

---

## 3. P0 — o que corrompe o arquivo do cliente ou mente sobre o resultado

| | Achado | Estado |
|---|---|---|
| **P0.1** | `categorias_ativas = []` significava "todas", perdido em **três camadas** | ✅ três estados do formulário até a cobertura |
| **P0.2** | "Concluído" com a análise visual falhada | ✅ `escopos.py`, seis desfechos, migração `7c4e1b98d5a2` |
| **P0.3** | A aplicação não sabia se o banco estava na migração dela | ✅ `esquema.py`, somente leitura |
| **P0.4** | A trilha de 180 dias **copiava** conteúdo do curso | ✅ grava comprimento, não texto nem hash |
| **P0.5** | Duas entregas concorrentes pagavam IA e apagavam a pasta uma da outra | ✅ (release de 31/08) e **estendido à aplicação** pelo M4 |

**O que cada um custava, em uma frase:** o P0.1 fazia quem desmarcasse tudo pagar
revisão completa achando que tinha desligado; o P0.2 fazia a tela dizer
"Concluído" sobre material que ninguém olhou — a leitura mais cara que este
sistema pode induzir; o P0.3 trocava um erro de deploy por `no such column` no
meio de uma revisão já paga; o P0.4 fazia material de cliente sobreviver **três
vezes** à retenção de 24 h.

**Detalhe do P0.4 que vale registrar:** grava `chars_ia`/`chars_revisor` —
**comprimento e não hash**. Hash de frase curta se quebra por força bruta em
minutos, então um hash daria a impressão de anonimato sem o anonimato.

---

## 4. P1 — limite ausente, tardio ou cego

| | Achado | Estado |
|---|---|---|
| **P1.1** | A retenção de 180 dias tinha função sem chamador, escondida por homônima | ✅ (release de 31/08) |
| **P1.2** | Três tetos ausentes no baixador: bytes por resposta, tempo total, saltos | ✅ e **superado pelo EST-3** |
| **P1.3** | Razão de compactação medida em vez de chutada | ✅ (release de 31/08) |
| **P1.4** | A limpeza não gravava estado — nenhuma prova de que rodou | ✅ arquivo de estado em JSON |

**O P1.2 tinha um limite declarado que o EST-3 fechou:** os tetos limitavam o que
era **retido**, não o que era **recebido**, porque `cliente.get()` já
materializava o corpo. Isso foi descoberto **por mutação** — trocar o laço por
`[resposta.content]` continuava verde — e ficou escrito no módulo em vez de
omitido. Fechado em seguida.

---

## 5. A — comportamento

| | Achado | Estado |
|---|---|---|
| **A1** | 6 cópias de `.env` em `backups/` com `SECRET_KEY`, Anthropic e Gemini **vigentes** | ⛔ **do responsável** |
| **A3** | `=` no começo de uma sugestão virava **fórmula** no XLSX | ✅ célula forçada a texto |
| **A5** | `RESUMO-E-CUSTOS` dizia "gasta uma vez por revisão" depois da revisão dupla | ✅ **fechado em 03/09** — `.md`, `.html` e o `.pdf` regerado e conferido |
| **A6** | O teto de gasto era **cego a preço e a modelo** | ✅ perfil em token, preço da tabela |
| **A10** | O reconciliador do M15 sem gatilho próprio | ✅ virou o M6 |
| **A11Y-1** | O painel de Cadastro rolava de lado a 320 px (448 px medidos) | ✅ fechado e **travado por asserção** |

**O A6 tinha um segundo lado, e quem o achou foi a CI.** O achado criou de
propósito o estado "pior caso **não estimável**" (`usd is None`) para modelo fora
da tabela de preços — zero diria "cabe no teto" sobre o que ninguém consegue
estimar. O consumidor não foi junto: `GET /admin/custos` fazia `round()` no nulo
e devolvia **500**. Na máquina de quem programa o `.env` tem tabela de preços,
então o ramo nunca era percorrido; a CI roda **sem `.env`**, e lá todo modelo
fica sem preço. Em produção aconteceria no dia em que alguém configurasse um
modelo novo pela tela — que é justamente quando se quer olhar o painel de custo.

**A1 é o único achado desta família ainda aberto, e é o mais grave de todos os
oito.** É o achado I.2 voltando por outro caminho: o procedimento de backup copia
o arquivo inteiro, então proteger o `.env` de um erro de edição **cria** uma
segunda cópia do segredo em texto puro. Fechar exige rotacionar **e** mudar o
procedimento — só rotacionar faz o problema voltar no backup seguinte.

---

## 6. M — manutenção e operação

| | Achado | Estado |
|---|---|---|
| **M1** | Um bloco que falhava sumia com a seção Cadastro inteira | ✅ `allSettled` |
| **M2** | A lista de scripts da cobertura divergia da CI pela **segunda vez** | ✅ derivada do YAML |
| **M3** | `CONFIA_EM_PROXY` não era condição de boot fora de dev | ✅ (a variável no servidor é do responsável) |
| **M4** | O lease do P0.5 não cobria a **aplicação** | ✅ |
| **M5** | A limpeza apagava revisão em voo | ✅ adia e conta |
| **M6** | O reconciliador sem gatilho | ✅ de 15 em 15 min — **a tarefa só foi criada nesta máquina em 03/09**, em modo real por decisão do responsável |
| **M8** | 3 pisos de cobertura por módulo para 10; global 75% → 80% | ✅ |
| **M9** | `requirements.lock` sem `psycopg` | 🟡 **parcial** — perigo fechado, regeneração pendente |
| **TST-6** | Ações da CI em Node 20, que a GitHub está aposentando | ✅ subidas para v7 |

**O M2 é o achado de maior alcance desta família.** `testar_marcacao` e
`testar_ooxml` estavam na CI e **fora da medição de cobertura** — o segundo é o
que **reescreve o XML do arquivo do cliente**, e o piso estava sendo avaliado sem
o único script que o exercita de propósito. O comentário escrito em 2026-08-06,
quando a lista divergiu pela primeira vez, previa exatamente isto: *"desta vez o
módulo faltante já tinha cobertura por outro caminho; na próxima pode não ter"*.
36 → 43 scripts; cobertura 84,7% → **86,6%**, e o número subiu **porque a lista
parou de divergir**, não porque alguém escreveu teste novo.

**O M9 fica parcial de propósito.** As duas linhas do `psycopg` entraram à mão,
na versão que produziu os testes verdes contra o PostgreSQL real. Um `pip freeze`
novo mudaria várias versões de uma vez, e a série de baselines de medição foi
produzida com **estas** versões — a comparação entre elas deixaria de valer sem
aviso, que é exatamente o que o lock existe para impedir.

---

## 7. EST — estruturais

| | Achado | Estado |
|---|---|---|
| **EST-1** | Não havia como derrubar sessão: a única alavanca era desativar a conta | ✅ com **desenho diferente do proposto** |
| **EST-2** | Login que falha não deixava rastro nenhum | ✅ `login.falha`, com IP e id de requisição |
| **EST-3** | O teto do baixador limitava o retido, não o recebido; e DNS rebinding | ✅ as duas metades |
| **EST-4** | O corpus da extração é descartado | ⬜ **aberto por decisão** — ver abaixo |

### EST-1 — o desenho mudou, e a diferença é o motivo de ter cabido

A proposta registrada na v4.7 era `token_versao` (inteiro) + claim `tv`. Ficou um
**instante** comparado com o `sli` que o token **já carrega** desde 27/08:

| | proposta (`tv`) | implementado (instante × `sli`) |
|---|---|---|
| Claim nova no JWT | sim | **nenhuma** |
| Renovação | exigia **reler o banco** | **nada a mudar** |
| Token antigo | regra de compatibilidade | recusado enquanto houver revogação — o lado seguro |

**A linha da renovação decidiu.** Com `tv`, esquecer de reler o banco ali seria a
implementação parcial que a própria proposta chamava de *"pior que nenhuma"*. Com
o corte por `sli` **não há o que esquecer**: a renovação preserva o início da
sessão por construção, então o token renovado já nasce revogado.

**O que continua não existindo, e é decisão:** revogar **um** token específico.
Isso exigiria `jti` por token e um lugar para a lista viver, com prazo de limpeza
próprio.

### EST-4 — aberto, e a decisão é de produto, não técnica

A pasta extraída morre no `finally` da tarefa; um curso com 868 trechos e 27
apontamentos deixa **~3% do texto** no banco. Persistir o corpus é o que a
funcionalidade de resumo em Word precisaria — e traz uma **segunda cópia do texto
do cliente no banco**, e portanto no backup, com a retenção de 24 h deixando de
valer para ela.

**Não construir foi a escolha certa, e continua sendo até haver decisão sua:** é
tradeoff de privacidade para uma funcionalidade que não foi pedida. O que as
rodadas fizeram foi **não fechar mais a porta** — nenhuma mudança descarta
informação que essa funcionalidade precisaria.

---

## 8. O que depende do responsável

Nenhum destes é técnico. Todos exigem credencial, acesso a infraestrutura, ou uma
decisão que não é minha de tomar.

| # | Item | Consequência de não fazer |
|---|---|---|
| 1 | **As 6 cópias de `.env` em `backups/`** com `SECRET_KEY`, Anthropic e Gemini vigentes | O `SECRET_KEY` forja token de AdminGlobal sem senha e **sem log**. É o mais grave em aberto |
| 2 | **`IA_PRECOS_USD` em 2/10**, quando a tabela virou 3/15 em 01/09 | Cada revisão registra ⅔ do custo real, e o erro **acumula** no teto mensal: o freio deixa passar 50% a mais |
| 3 | **Seis migrações pendentes** no banco real | O `/ready` já acusa fora de dev; em produção seria `no such column` no meio de revisão paga |
| 4 | **`CONFIA_EM_PROXY` no `.env` do servidor** | Sem ela o boot **recusa** fora de dev — de propósito, mas quem não souber vai achar que quebrou |
| 5 | **`rc-31-08` → `master`** | O deploy sai de `master`, e `master` não tem uma linha de nenhum destes ciclos |

**Achado de prazo — e ele mudou duas vezes ao ser conferido.** Vale registrar as
três versões, porque a diferença entre elas é toda de método:

1. **Alarme original (27/08):** *"as baselines expiram entre 30/08 e 11/09"*.
2. **Auditoria de 01/09:** a limpeza agendada está em **modo apaga** e há **9
   revisões já expiradas**, três com dado real — #37 (206 apontamentos), #40
   (105), #39 (40). **E as baselines nomeadas estão protegidas:** #33, #43, #45,
   #49, #50–#54 têm `data_expiracao` **nula**, e a limpeza por prazo não as
   alcança. O alarme original estava errado para o lado tranquilizador quanto ao
   **conjunto**, e certo quanto ao **mecanismo**.
3. **Conferência de 02/09, pedida pelo responsável:** o mecanismo **não está
   funcionando**. O Agendador diz que backup e limpeza rodaram *hoje, 09:07:06*
   — os dois no mesmo segundo, o que tem cara de execução atrasada no boot —, e
   **nenhum dos dois escreveu no log desde 27/08 03:00/03:30**. A prova
   independente são as próprias 9 revisões: venceram entre 30/08 e 01/09 e
   **continuam no banco**.
4. **Diagnóstico de 03/09 — e ele corrige a versão 3 em dois fatos.** A quarta
   saída ("descobrir por que as tarefas param") foi executada, e o que se achou
   não é uma causa, são **duas**, em camadas diferentes:

   - **O backup ESTÁ rodando, e a versão 3 errou ao dizer que não.** Há cópia
     externa verificada de **02/09** em `D:\backups-revvo`
     (`scorm_review.db.auto-20260902-133300`), e o `backup.log` registra
     execuções em 16/08, 21/08, 27/08 e **02/09**. A afirmação *"a última cópia
     automática é de 27/08"* era **falsa**, e falsa para o lado alarmante.
   - **Mas a periodicidade é a doença, não a saúde:** quatro execuções em
     dezoito dias, duas delas fora do horário (06:00 e 13:33). A causa está no
     Agendador: `schtasks /Create` não tem flag de energia, então as tarefas
     nasceram com `DisallowStartIfOnBatteries` e `StopIfGoingOnBatteries`
     **ligados**. Esta é máquina de bateria — às 03:00 o Windows **recusa** a
     tarefa, com o código `0x800710E0` (*"o operador ou administrador recusou a
     solicitação"*), que não menciona bateria e por isso não leva ninguém a
     procurar ali. Sem `StartWhenAvailable`, a execução perdida também não é
     recuperada depois. **Corrigido em 03/09** nas duas tarefas existentes e no
     `scripts/agendar.py`, para que as próximas nasçam certas; duas mutações
     acusadas, incluindo o elo (`main` chamar o ajuste).
   - **A limpeza é outro defeito, e é mais sério:** ela roda e **quebra**, com
     `sqlite3.OperationalError: no such column: revisoes_scorm.visual_json`. A
     coluna vem de `ce26106a03a9`, uma das seis migrações pendentes. É o cenário
     que a §5b previu por escrito — *"quebraria no meio de uma revisão já paga,
     com `no such column`"* — acontecendo de verdade, num script agendado.
   - **Achado de lado:** a terceira tarefa, a do reconciliador (M6, de 15 em 15
     min), **nunca foi criada** nesta máquina. Existem duas das três.

**A consequência que muda a ordem de trabalho.** As 9 revisões expiradas não
sobreviveram por proteção: sobreviveram porque a limpeza está quebrada. **No dia
em que o banco for migrado, a limpeza volta a funcionar e as apaga na primeira
execução** — inclusive #37 (206 apontamentos), #40 (105) e #39 (40). Portanto a
decisão sobre elas (exportar, isentar zerando `data_expiracao`, ou aceitar por
escrito) **precisa ser tomada antes do `alembic upgrade head`**, e não depois.

A lição de método: **tarefa agendada não é tarefa executada.** O `verificar.py`
§11 relatava as duas como presentes e prontas, e elas estavam — o que não
acontecia era a execução, e a verificação não olhava para lá.

---

## 9. As lições de método, que valem mais que os achados

**Nove mutações passaram verdes durante as três rodadas.** Cada uma é um teste
que afirmava mais do que provava, e nenhuma apareceria numa releitura.

1. **O teste do botão do EST-1 era teatro.** `"derrubar sess" in js` passa verde
   com o botão **criado e nunca anexado ao DOM** — a forma exata do "capacidade
   sem consumidor" que a asserção existia para impedir.
2. **A mutação do EST-3 passou verde duas vezes, por motivos diferentes.** Na
   primeira o cenário não tinha redirecionamento: a mutação se aplicava ao
   arquivo e **não alcançava caminho nenhum**. Na segunda o redirecionamento
   estava no endereço **base**, e quem recusava era **outra guarda** — a proteção
   existia em dois lugares e o teste media o errado.
3. **`testar_admin` afirmava um elo por proximidade no fonte** (900 caracteres
   entre duas linhas) e ficou vermelho num refactor legítimo. Asserção que quebra
   sem defeito ensina a desligar verificação.
4. **A §10 do `testar_auth` era flake por construção** — fazia login de verdade e
   dormia entre um e outro, e o `sli` é epoch **inteiro** enquanto o corte tem
   microssegundos.
5. **Dois testes liam o ambiente de quem roda**, e um deles lia o **banco real**:
   `pior_caso_por_revisao` resolve o modelo por `config_ia.resolver`, que com
   `db=None` abre sessão. É a quinta repetição da família do `testar_parecer`.
6. **O `testar_postgres` recusou um valor de enum que eu inventei ao
   transcrever.** No Postgres aquele caminho substitui o CHECK inteiro, então a
   migração teria **removido um valor válido em produção**.
7. **O diagnóstico do A11Y-1 precisou ser consertado antes da tela.** Listar quem
   passa do viewport lista o painel inteiro; a medida útil é
   `scrollWidth > clientWidth`. E ela precisou de um filtro: `.apenas-leitor` — a
   classe que existe **para** acessibilidade — transborda a si mesma por
   construção e escondia a causa.

**A regra que atravessa todas:** verificação precisa provar que **verificou**,
não só que passou. E mutação que não percorre o código que mutila é a forma mais
convincente de não provar nada.

---

## 10. Números

**43 scripts, 2.895 verificações numeradas, zero vermelhos.** Cobertura **86,6%**
(piso 80%), 10 pisos por módulo. Navegador 61/61. PostgreSQL 16 real 14/14, com a
cadeia inteira de migrações. **35 mutações, 34 acusadas** ao fim — as que passaram
verdes viraram correção do teste.

Três migrações novas (`7c4e1b98d5a2`, `3b9f0c15ae47`, `4e2a71c3f905`), testadas
`upgrade`/`downgrade`/`upgrade` em SQLite descartável **e** contra PostgreSQL 16.
**Nenhuma aplicada em banco real.**

Zero chamada de IA paga em todo o ciclo — inclusive nas barreiras que decidem o
que é **escrito** no arquivo do cliente. Continua sendo o teste que falta, e ele
custa crédito.
