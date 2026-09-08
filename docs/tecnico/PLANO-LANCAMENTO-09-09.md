# Plano de lançamento — quarta, 2026-09-09 de manhã

> **Estado em 2026-09-06 (domingo): Fases 0 e 1 CONCLUÍDAS — o `rc-31-08` está
> no ar.** Provado por três caminhos: o `/ready` passou a responder
> `{"pronto":true,"banco":"ok","redis":"ok","worker":"ok","esquema":"ok"}` (o
> campo `esquema` só existe no `rc-31-08`, e `ok` prova que o banco está na
> migração do código), o sha256 do `app.js` **servido** passou a bater com
> `rc-31-08`, e o boot foi aceito pelo M19. Restam as Fases 2, 3 e 4, todas
> dependentes do responsável. **Faltam 3 dias.**
>
> Registro do que foi feito: dump conferido em três lugares (VM, `backups/`,
> `D:\backups-revvo`) com `alembic_version=2f9513b8ad2c` dentro; raio de dano
> medido antes de subir (**0 revisões, 0 apontamentos, 2 usuários**);
> `CONFIA_EM_PROXY=1` e `IA_PRECOS_USD` em 3/15 no `.env`; `checkout` para
> `147f53d`; **validação a seco aprovada antes do restart**; `alembic upgrade
> head` e `restart` executados pelo responsável (o passo bloqueado para
> automação, por ser migração em produção).

Plano de execução escrito em 2026-09-04. O estado medido do servidor e a matriz
de acesso estão no [ESTADO-DO-SERVIDOR-04-09.md](ESTADO-DO-SERVIDOR-04-09.md);
o smoke test e o rollback vêm da §13 e da §12 do
[relatório do release candidate](RELATORIO-RELEASE-CANDIDATE-31-08.md); quem
entra e o que olhar todo dia, da §4 e §5 do
[piloto](../produto/PILOTO-CONTROLADO-31-08.md).

## O princípio

**Falhar cedo e barato, e deixar o irreversível para depois de existir volta.**
Daí a ordem: reversibilidade primeiro, deploy depois, prova por centavos antes
da prova cara, e pessoas por último.

Duas coisas tornam este deploy mais barato do que parece, e as duas foram
medidas em 2026-09-04:

- **O raio de dano é quase nulo agora.** A VM não tem revisão nenhuma e
  `uploads` está vazio: ninguém perde trabalho se algo der errado hoje. Esse
  número só cresce, então **hoje é o dia mais barato para subir**.
- **`requirements.txt` não mudou** entre `master` e `rc-31-08` (só o
  `.lock` ganhou as duas linhas do `psycopg`), então **não há `pip install` no
  caminho** — uma classe inteira de falha de deploy não se aplica.

## Fase 0 — comprar a reversibilidade

| | Passo | Por quê |
|---|---|---|
| 0.1 | `pg_dump` do banco na VM | é o rollback de verdade |
| 0.2 | **Baixar o dump para fora da VM** | dump que só existe no disco que pode morrer não é backup |
| 0.3 | Guardar a **lista** de variáveis do `.env`, não os valores | copiar o `.env` cria mais uma cópia de segredo em texto puro — a família do I.2 e das 6 cópias ainda abertas em `backups/` |

**Rollback, para não ser inventado na hora:** o código volta com
`git checkout master` + `restart` (segundos, e `master` não recebeu uma linha
deste ciclo). O banco é o caminho menos testado — as seis migrações **têm**
`downgrade` escrito, e só três foram exercitadas contra PostgreSQL real —, então
**quem desfaz o banco é o dump da Fase 0**, não o `alembic downgrade`.

## Fase 1 — subir o `rc-31-08`

| | Passo | Armadilha |
|---|---|---|
| 1.1 | `CONFIA_EM_PROXY=1` no `.env` | **antes** do restart: o M3 fez dela condição de boot fora de dev, e a ausência **recusa subir** |
| 1.2 | `IA_PRECOS_USD` para 3/15 | o preço promocional venceu em 31/08; e o passo 1.4 valida contra este número |
| 1.3 | `git checkout rc-31-08` | não afeta o processo em execução (o Python já carregou os módulos), **mas troca os estáticos servidos** — mantenha a janela curta |
| 1.4 | **Validar a seco:** `ambiente.validar_startup()` sem reiniciar | o M19 recusa o boot por **modelo sem preço** e por **pior caso por revisão acima do teto** — descobrir isso com o serviço no ar é caro |
| 1.5 | `alembic upgrade head` | uma vez só, sem tráfego |
| 1.6 | `systemctl restart revvo-api revvo-worker` | |
| 1.7 | `/ready` tem de passar a trazer **`esquema: ok`** | é a prova de que o banco está na migração do código |

Se a API não voltar: `journalctl -u revvo-api -n 50` traz a lista **inteira** de
problemas de uma vez — o M19 recusa com todos juntos, não um por vez.

## Fase 2 — provar o encaixe por centavos (§13 do relatório)

| | Passo | Quem |
|---|---|---|
| 2.1 | `/health`, `/ready` | automático |
| 2.2 | **`/api/v1/capacidades` com `entrada_url` desligada** | exige sessão logada. **Se vier ligada, PARE** |
| 2.3 | Login | responsável (a senha não está na sessão de trabalho) |
| 2.4 | **`.srt` de duas linhas com um erro plantado** | responsável — **primeira chamada paga**, custa centavos e atravessa fila, worker e IA |
| 2.5 | Aceitar o apontamento, gerar o pacote, **abrir o `.srt` baixado**: texto corrigido e **tempos idênticos** | responsável |

O 2.4 é o momento em que os **18 commits do `rc-31-08` que tocam código veem IA
real pela primeira vez**.

### Resultado da Fase 2 (2026-09-06)

**Passou, na segunda tentativa — e as duas tentativas ensinaram.**

**A primeira falhou por configuração, não por código.** A chave da Anthropic no
servidor era de **organização**, não de workspace, e a API recusou com 400:
*"This API key is not scoped to a workspace"*. Corrigido trocando a chave por
uma criada **dentro de um workspace** — sem tocar em código: `ia.py:690`
constrói `anthropic.Anthropic()` sem headers próprios e não há suporte a
`anthropic-workspace-id` em lugar nenhum de `app/`. A alternativa (passar o
header) exigiria variável nova, que sem entrar no `.env.example` deixa a CI
vermelha pelo OPS-6 — troca ruim a três dias da estreia.

**Aquela falha provou duas garantias deste release, em produção:** a causa
chegou **na tela com o detalhe técnico** (OBS-1 — antes de 2026-08-01 isso seria
"Falha inesperada" ou um 500 mudo), e a revisão terminou em **`Falha`**, não em
"Concluído Parcial com zero apontamentos", que é a leitura que faz alguém
aprovar material não revisado. **Custo: zero** — o 400 veio antes de qualquer
token.

**A segunda tentativa concluiu, com 3 apontamentos, e as duas camadas acharam
de forma independente:** a IA pegou a concordância plantada (`Os prazo` →
`Os prazos`, severidade Alta) e o **ORT-1** pegou o trema (`freqüência` →
`frequência`) declarando na justificativa *"verificação determinística (não veio
da IA)"*. Os 18 commits do `rc-31-08` que tocam código viram IA real pela
primeira vez aqui.

**Sobreposição de âncoras no primeiro uso real — e o sistema já a trata.** O
trema foi apontado **duas vezes**: pelo ORT-1 (a palavra) e pela IA (a frase
inteira que a contém), âncoras aninhadas. A pergunta do responsável foi a certa
— *"as pessoas vão aceitar tudo, não pode dar erro"* — e a resposta, lida no
código, é que **não dá**:

- `ancoragem.separar_sobrepostos`, chamada em `pacote.py:245`, detecta a colisão
  de intervalos, aplica o **primeiro na ordem recebida** e devolve o outro com a
  explicação *"outro ajuste aprovado altera o mesmo trecho deste arquivo;
  aplicar os dois escreveria um sobre o outro — escolha um dos dois e rejeite o
  outro"*. Manter o primeiro é escolha arbitrária **assumida** no módulo:
  qualquer critério automático estaria adivinhando qual correção o revisor
  preferia.
- `ancoragem.ordenar_para_aplicacao` aplica de **trás para frente**, para que
  uma substituição não desloque as âncoras seguintes.
- `testar_aplicacao` cobre as duas funções; 89 verificações verdes em 2026-09-06.

**Correção de uma afirmação anterior deste documento:** a primeira versão desta
seção disse que o cenário estava "NÃO testado", citando a v4.7. O texto de lá é
mais estreito e estava certo: *"o `testar_aplicacao` §9 cobre âncora duplicada
no nível da função; falta o caminho ponta a ponta"*. Faltava o **E2E**, não o
mecanismo — e a diferença importa, porque a versão errada fazia parecer que o
revisor podia corromper o arquivo do cliente clicando em "Aceitar selecionados".

**A lacuna do E2E foi FECHADA em 2026-09-06** — §14 do `testar_e2e`, 15
verificações, custo zero: um dublê devolve dois achados aninhados (a palavra e a
frase que a contém), o revisor aceita os dois, e o teste exige um aplicado, um
recusado **com a explicação acionável**, o arquivo igual a **exatamente um** dos
dois desfechos possíveis (nunca uma mistura), os tempos do `.srt` intactos, e a
tela consumindo `resumo.motivos`. `testar_e2e` 259 → **274**.

**A mutação ensinou mais que o teste verde.** Desligando
`separar_sobrepostos`, as asserções sobre o **conteúdo continuaram verdes** — a
ordenação de trás para frente e a verificação de divergência já protegem os
bytes por conta própria. A única que ficou vermelha foi a da mensagem: o revisor
receberia `Conteudo divergente em 97:148: esperado 'Damos concinuacao...'` em
vez de *"escolha um dos dois e rejeite o outro"*. Ou seja: **a integridade do
arquivo tem duas guardas independentes, e o que a separação acrescenta é a
explicação** — exatamente o que a docstring do módulo afirmava, agora medido.

## Fase 3 — provar no material real (autorização explícita)

| | Passo |
|---|---|
| 3.1 | **Cadastrar cliente e projeto reais ANTES** — senão a revisão cai no "Cliente Demonstração", que foi o erro do Santander |
| 3.2 | Uma revisão de curso de verdade (~US$ 1 a 2 em texto dupla) |
| 3.3 | **Conferir à mão o arquivo entregue** — é a única forma de exercitar a fusão de runs do `ooxml.py`, que reescreve o arquivo do cliente |
| 3.4 | Painel de custos: conferir o **pior caso por revisão** contra o teto |

### Resultado da Fase 3 (2026-09-06) — executada, com dois achados

Rodada **num banco descartável**, não no servidor: criar o projeto em produção
exige sessão Admin autenticada, e a senha não estava na sessão de trabalho. O
que a Fase 3 existe para provar — PPTX com IA real, fusão de runs, ancoragem,
aplicação e arquivo entregue — independe da máquina. Banco de desenvolvimento e
servidor **não foram tocados** (sha do `scorm_review.db` idêntico antes e
depois; `.env` sem modificação).

Material: um roteiro real de cliente, 115 slides. **Concluído**, 69 apontamentos
da IA expandidos para 146 ocorrências, 39 auto-aplicáveis, **35 aplicados em 31
arquivos**, zip íntegro e 115 slides preservados. A fusão de runs rodou na
aplicação (`967 runs fundidos`), exatamente o número previsto pela medição
offline — o caminho medido é o caminho real.

**Custo real US$ 2,32, contra os US$ 0,61 que eu estimei — 4× baixo.** A entrada
ficou na ordem certa; a saída não: previ ~18 mil tokens por passada e vieram 114
mil no total, porque as justificativas são longas e multiplicam por 69
apontamentos e 2 passadas. **A régua para orçar roteiro é ~US$ 2,3 por módulo de
~115 slides.**

**A sobreposição de âncoras deixou de ser hipótese:** 4 dos 39 (**10%**) foram
recusados por ela, com a mensagem *"escolha um dos dois e rejeite o outro"* — a
mesma que o §14 do `testar_e2e` passou a exigir horas antes, agora observada em
material de cliente. Detalhe de produto: **vence o ajuste estreito**, então a
melhoria extra do ajuste amplo se perde (num caso o cliente recebeu `gifs` em
vez do `GIFs` com a pontuação corrigida).

**Achado que só a conferência à mão pega:** `tecnês` → `tecniquês` foi **gravado
no arquivo do cliente** com `objetivo=true`. É gíria trocada por gíria, e
qual é "a certa" é julgamento, não ortografia. O veto do ORT-2 não pega por
construção — ele rebaixa a correção da IA quando a palavra **original** está no
VERO, e aqui nenhuma das duas está. Candidato registrado: estender o veto ao
caso simétrico (sugestão de Ortografia fora do dicionário perde a
auto-aplicação). **Não implementado**: três dias antes do lançamento, mexer na
política que decide o que é escrito no arquivo do cliente é troca ruim.

**Fato operacional que muda a instrução ao revisor:** a triagem em lote aceitou
**zero** dos 39 — *"39 bloqueado(s) pela politica de aplicacao"*. Está certo (é
o APL-1, que impediu 52 reescritas editoriais de irem ao pacote em 14/08), mas
significa que **"Aceitar selecionados" não aceita categoria editorial em massa**;
o revisor decide item a item. Quem não souber vai achar que o botão quebrou.

### Fase 3 NO SERVIDOR (2026-09-07) — feita pelo responsável, e o que ela revelou

O mesmo roteiro de 115 slides, agora em produção, pelo responsável: revisão
**#3**, **Concluído**, **228 apontamentos** (109 textos distintos), **US$ 2,72**
(contra US$ 2,32 do dia anterior — a IA varia). Por categoria: Regra do Cliente
69, Qualidade Instrucional 49, Pontuação 35, Ortografia 22, Terminologia 21,
Coerência 10. Pacote gerado: **66 de 85 aplicados em 39 arquivos**.

Os números lidos direto do banco do servidor, porque os da tela não fechavam:
**85 aceitos, 141 pendentes, 2 rejeitados.** Dos 85 aceitos, 66 aplicáveis (os
gravados) e 19 não — **12 "sem âncora"** (o mesmo trecho aparece mais de uma
vez no mesmo slide e o sistema não sabe qual corrigir), 4 editoriais, 3 que a
própria IA marcou como subjetivos. O relato *"aprovei tudo"* não chegou ao
servidor: 141 continuavam pendentes.

**Defeito real, achado no primeiro uso:** a tela mostrou *"98 de 178 aprovados
podem ser escritos"* — e **178 não existia no banco**. Causa: o servidor
devolve `itens_bloqueados[:50]` (uma amostra para a tela não virar despejo) e a
tela deduzia *"aceito = selecionado e não listado"*. 228 selecionados − 50
listados = 178 "aceitos" no cache, com 34 aceitos de verdade — **144 itens
marcados como Aceito que continuavam Pendente**. O revisor decidia com base em
números falsos. Corrigido: o servidor passou a devolver **`ids_alterados`**, a
lista completa do que mudou, nunca truncada, e a tela marca só a partir dela
(sem o campo, recarrega do servidor em vez de deduzir). Prova: §P0.1b do
`testar_e2e` — 60 bloqueados + 3 em massa, amostra de 50 continua, a dedução
antiga daria 13 e o servidor diz 3; e o `aceitar_todos` do próprio arnês herdava
o mesmo truncamento (iterava a amostra) — corrigido pelo complemento de
`ids_alterados`.

**Duas queixas do responsável, e o que era cada uma:** *"vários itens
repetidos, por que não aprovo de uma vez?"* — **podia**: a caixa "Agrupar
repetições" já fazia um clique decidir todas as ocorrências (228 → 109 linhas);
ela estava desligada por padrão. **Agora nasce ligada.** *"Essa lista gigante
deve poder ser minimizada"* — a lista de "não aplicados" tinha um item por
ocorrência com o mesmo motivo dezenas de vezes; **agora agrupa por motivo, com
contagem, e nasce recolhida.**

**Decisão que fica com o responsável — aceitar em lote o nível `individual`.**
A pergunta *"por que não foram aceitos de uma vez se quero?"* é sobre a
política do APL-1: em lote só entra o que tem substituição definida por regra
(`em_massa`); Ortografia/Gramática/Pontuação/Terminologia vindas da IA são
`individual` porque nasceram de julgamento do modelo — e `tecnês → tecniquês`,
que a IA marcou como objetivo, é o exemplo do que iria para o arquivo com um
clique. Opções: (a) manter; (b) lote alcança `individual` também; (c) meio-termo:
lote alcança `individual` **só quando as duas passadas concordaram** (a marca
`passadas_que_acharam` já existe e já rebaixa os divergentes). **Não
implementado sem a palavra dele** — é a política que decide o que é escrito no
arquivo do cliente, a dois dias da estreia.

Achado menor: **`Fabíola`** apontada como *"palavra fora do dicionário"* — nome
de pessoa passando pelo filtro de nome próprio do ORT-2. Não é gravado (é só
sugestão), mas é ruído na triagem.

### Fase 3 NO SERVIDOR — feita pelo responsável (2026-09-07)

Revisão #3 em produção: **228 apontamentos, US$ 2,72, 66 de 85 aceitos gravados
em 39 arquivos**. **Atualização de 2026-09-08, com a decisão b no ar:** o responsável
marcou tudo, desmarcou 3 e aceitou — a auditoria registra o lote de 141 e depois o
de 225 (na véspera, a regra antiga tinha devolvido "0 aceitos, 48 bloqueados" ao
mesmo clique); pacote regerado com **114 gravados, 111 não aplicados, 60
arquivos**. Os 48 gravados a mais são exatamente as correções objetivas da IA
que a decisão b liberou. E o primeiro uso real da triagem achou três coisas que
nenhuma suíte viu:

1. **A tela mostrava "98 de 178 aprovados" com 85 aceitos no banco.** O
   servidor devolve `itens_bloqueados[:50]` (amostra) e a tela deduzia "aceito
   = selecionado e não listado": 228 − 50 = 178, com 144 pendentes marcados
   Aceito no cache. Corrigido com `ids_alterados` (lista completa do que
   mudou), prova no §P0.1b do `testar_e2e` (60 bloqueados + 3 em massa; a
   dedução antiga daria 13). O `aceitar_todos` do arnês herdava o mesmo
   truncamento — nenhuma seção passava de 50, por isso nunca apareceu.
2. **"Vários itens repetidos, por que não aprovo de uma vez?"** — podia:
   "Agrupar repetições" (228 → 109 linhas, um clique decide todas as
   ocorrências) estava desligada por padrão. Nasce ligada. E a lista de "não
   aplicados" agrupa por motivo e nasce recolhida.
3. **`Fabíola` apontada como "palavra fora do dicionário"**, com a instrução
   "cadastre como regra do cliente". Decisão do responsável: *"inadmissível"*.
   **O dicionário deixou de gerar apontamento e ficou só como veto** das
   correções da IA — a baseline de 12/08 já dizia que os 6 apontamentos
   próprios dele eram todos falsos positivos.

**Decisão do responsável (2026-09-08): opção b.** Palavras dele: *"Meu problema
é em ter que clicar um a um. Quero que o revisor selecione tudo e fique
marcado. Ele lê tudo e o que não concordar ele desmarca. Depois aceite tudo que
foi marcado."* Implementado: o lote aceita **tudo** que foi selecionado; a
barreira que protege o arquivo passou a viver só na **geração do pacote**
(`separar_aprovados` escreve só o `auto_aplicavel`). O que muda de fato:
correções objetivas da IA (Ortografia/Gramática/Pontuação/Terminologia) vão ao
arquivo com um clique de lote — o risco `tecnês → tecniquês` passa a depender
de o revisor desmarcar e de abrir o arquivo entregue. **Risco aceito por
escrito.** As opções (a) manter e (c) só concordantes das duas passadas foram
apresentadas e recusadas.

## Fase 4 — abrir

| | Passo |
|---|---|
| 4.1 | ✅ **feito em 2026-09-06** — ver o resultado abaixo |
| 4.2 | Contas nomeadas — **pelo `importar_catalogo --usuarios`** (preparado e provado em 2026-09-07; execução em produção é do responsável, exige a senha do Admin). Sem conta compartilhada, que destrói a trilha |
| 4.3 | Responsável nas primeiras revisões; revisores depois, **um por vez** (§4 do piloto) |
| 4.4 | §5 do piloto: o que olhar todo dia da primeira semana |

### Resultado do 4.1 — os agendamentos (2026-09-06)

**Os três timers estão de pé e o backup já produziu um dump verificado.**
`revvo-backup.timer` 03:00, `revvo-limpeza.timer` 03:30 (modo relatório) e
`revvo-reconciliador.timer` de 15 em 15 min. O reconciliador já rodou sozinho na
instalação e reportou *"0 revisao(oes) em estado nao-terminal"*.

O backup foi executado **na hora**, sem esperar as 03:00, porque *tarefa
agendada não é tarefa executada* — a lição de 03/09, quando três tarefas do
Windows existiam e uma nunca rodava. Saída: `OK: 8.0K, 15 tabelas, migracao
4e2a71c3f905`, arquivo com modo `600`. E uma cópia foi puxada **para fora da
VM** e conferida no destino (15 tabelas, migração `4e2a71c3f905`), em
`backups/` e no HD externo.

**Duas armadilhas apareceram na instalação, e as duas são de permissão:**

1. `sudo install .../deploy/*.service` falha com `cannot stat`. O `*` é
   expandido pelo shell de **quem digita**, antes de o `sudo` existir, e o
   usuário `igor` não consegue listar a pasta, que é do `revvo`. A correção é
   `sudo bash -c '...'`, para a expansão acontecer no shell do root. O sintoma
   seguinte engana: *"Unit file revvo-backup.timer does not exist"* parece
   problema do systemd, e é só a consequência de nada ter sido copiado.
2. `systemd-analyze verify` acusou *"Command ... python is not executable:
   Permission denied"* nas unidades que rodam como `revvo`. **Falso alarme pela
   mesma causa** — o verificador rodava como `igor`. Como root, as três passam
   sem reclamação, e `sudo -u revvo test -x` confirma que o dono real executa.

### Resultado do 4.2 — catálogo e contas, preparados (2026-09-07)

**O servidor estava vazio de catálogo.** Medido em 06/09: um cliente ("ZZ TESTE
- apagar"), um projeto, **zero regras, zero critérios**. Todo o catálogo real —
GOL com 4 projetos e 33 regras, Santander, 12 regras da casa — vive só no banco
de desenvolvimento. Redigitar pela tela é o caminho que erra.

Nasceram `scripts/exportar_catalogo.py` (banco local → JSON por **nome**, sem
ids, sem usuários, sem revisões, sem o "Cliente Demonstração") e
`scripts/importar_catalogo.py` (JSON → servidor **pelos endpoints do Admin**,
com auditoria; nunca por SQL). Modo relatório por padrão, `--aplicar` para
executar, senha por variável ou digitada — nunca por argumento.

**Provado num servidor descartável** (SQLite temporário, admin de teste):
2 clientes, 5 projetos, **46 regras**, 6 contas da planilha como
`EquipeRevisao`, as duas da GOL vinculadas aos 4 projetos. **Idempotente:** a
segunda `--aplicar` criou **zero** e os vínculos não duplicaram (4, não 8). As
quatro pessoas da **Arcelor** ficam sinalizadas: o cliente não existe em lugar
nenhum — precisa nascer, com projetos, antes de haver o que vincular.

**Contas:** todas como `EquipeRevisao` por decisão do responsável ("só eu serei
admin"). Senha inicial aleatória gravada em arquivo em `dados-cliente/` para
entrega e **apagamento**; cada pessoa troca a sua em "Minha senha". **DI, DG e
EquipeRevisao são idênticos em permissão** — as seis verificações de papel do
sistema perguntam só `== ADMIN_GLOBAL`; o que decide o que a pessoa vê é o
vínculo com o projeto.

**Decisão de produto do responsável em 2026-09-07 — o revisor cria projeto.**
*"O revisor precisa sim criar um projeto no sistema. Não pode ficar só em cima
de mim. Cada pessoa é responsável pelo que vai criar."* Até então criar cliente
e projeto era só do Admin, e com um Admin só toda revisão nova esperava por
ele. Implementado no mesmo dia: `GET /api/v1/clientes` e `POST
/api/v1/projetos` para qualquer usuário ativo (cliente existente **ou** novo),
com **vínculo automático** de quem criou (senão não veria o próprio projeto) e
auditoria com o id de quem criou. **O que fica só do Admin, de propósito:**
renomear e desativar cliente ou projeto, usuários, regras, critérios,
configuração de IA. Na tela de envio: *"Não está na lista? Criar projeto"*.
Consequência prática para a Arcelor: **não precisa mais nascer pela mão do
Admin** — as quatro revisoras criam o projeto delas ao primeiro envio.
`testar_admin` §28 (+21), `testar_rotas` +2.

Os comandos de produção estão na §3c do
[ESTADO-DO-SERVIDOR-04-09.md](ESTADO-DO-SERVIDOR-04-09.md).

## O que NÃO fazer antes de quarta

A11Y-1, EST-3, regenerar o `requirements.lock`, B1/passlib — nenhum muda o
lançamento e cada um é uma chance de quebrar o que está verde. E **não migrar o
banco local de desenvolvimento**: a limpeza de lá está quebrada por migração
pendente desde 03/09, e é só isso que preserva as baselines de medição.

## O que não estará pronto, e é decisão do responsável

Não existe guia do revisor *(escrito em 06/09 — ver `docs/produto/GUIA-DO-REVISOR.md`)*.
**Correção de 06/09:** "trocar a própria senha" **existe** desde 01/09
(`POST /auth/senha` + botão "Minha senha" no cabeçalho); a frase original abaixo
estava desatualizada. Não existe "trocar a própria senha" — a redefinição
é só pelo Admin. E o snapshot de disco depende do Kinder: o `pg_dump` da Fase 0
cobre o banco, não a VM.
