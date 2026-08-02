# Adendo v1.9 — Cadastro administrativo (RF-002, P1.6)

> Data: 2026-07-30
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md) a [v1.8](REQUISITOS-v1.8.md)
> Status: **completo — as 5 fatias** (mesmo método do P1.5, registrado na
> [v1.6](REQUISITOS-v1.6.md)).

## Por que este item é o de maior valor da fila

O P1.5 tirou regras e critérios do código para o banco. Para o Admin, **a experiência não
mudou nada**: antes era preciso um técnico para editar Python, depois passou a ser preciso
um técnico para rodar SQL. O valor do P1.5 só chega ao usuário aqui — e o mesmo vale para o
RF-050 (paleta proibida), que sem tela nasceria inutilizável.

## Fatias

| # | Conteúdo | Estado |
|---|---|---|
| 1 | Clientes e projetos | ✅ 2026-07-30 |
| 2 | Usuários, papéis e vínculos com projeto | ✅ 2026-07-30 |
| 3 | Regras de estilo (4 níveis + não-negociável) | ✅ 2026-07-30 |
| 4 | Critérios de qualidade e categorias por projeto | ✅ 2026-07-30 |
| 5 | Guias de estilo e aprovação de candidatas (RF-011) | ✅ 2026-07-30 |

---

## Fatia 1 — clientes e projetos (2026-07-30)

`GET/POST/PATCH` em `/api/v1/admin/clientes` e `/api/v1/admin/projetos`, mais a seção
**Cadastro** na tela, visível só para o AdminGlobal. Migração `77b8955661a3`.

### 1.1 O achado da fatia: desativar não desativava

`validar_acesso_projeto` conferia `projeto.is_active` e **não** olhava o cliente. Como não
havia tela de cadastro, ninguém tinha exercitado o caminho "desativar um cliente" — e ele
não fazia nada: os projetos do cliente desativado continuavam aceitando upload, rodando
revisão e **gastando IA**, enquanto o Admin acreditava tê-lo encerrado.

É a classe de falha que este projeto vem tratando como a mais perigosa: sem exceção, sem
log, sem sintoma. Corrigido na mesma fatia — o cliente inativo agora derruba o acesso ao
projeto (404, o mesmo código usado para "não existe ou não é seu", pelo princípio
anti-enumeração já adotado). Três verificações cobrem ativo → inativo → reativado.

**Consequência assumida:** desativar um cliente é uma ação de efeito amplo. A tela avisa
antes de confirmar, com o que acontece e o que continua funcionando (histórico e
relatórios permanecem).

### 1.2 Não existe DELETE, e isso é deliberado

Cliente e projeto são referenciados por revisões, regras, critérios e trilha de auditoria,
vários com `ondelete="RESTRICT"` — precisamente para que um cadastro não apague histórico.
Um DELETE aqui teria só dois desfechos: erro de chave estrangeira (confuso para quem só
queria tirar da lista) ou destruição da rastreabilidade que o RF-041 existe para garantir.

A operação correta é **desativar**. Por isso a lista do Admin mostra também os inativos:
uma tela que esconde o que foi desativado transforma "desativar" em exclusão sem volta.

### 1.3 Nome repetido é 409 com explicação, não 500

`clientes.nome` é único, e `(cliente_id, nome)` de projeto também. Sem tratamento, um nome
repetido estouraria `IntegrityError` e chegaria ao Admin como "erro interno". Agora devolve
409 dizendo o que houve. Nomes são normalizados antes de comparar: `" Caixa   Seguradora "`
e `"Caixa Seguradora"` são o mesmo cliente, e deixar os dois cadastrados criaria duas
árvores de regras que ninguém consegue distinguir na tela.

Projeto novo em cliente desativado também é recusado, com o motivo: ele nasceria
inacessível (pelo item 1.1) e o Admin veria um cadastro "sumir" sem explicação.

### 1.4 Auditoria: vocabulário novo, e uma armadilha de migração

As ações do cadastro (`cliente.criar`, `projeto.editar`, …) são valores novos do enum
`AcaoAuditoria`, que no banco vira um **CHECK constraint**. Duas coisas registradas:

- **`--autogenerate` não detecta mudança de valor de enum.** A migração saiu vazia. Se
  tivesse ficado assim, gravar a auditoria falharia no banco — e, como a auditoria por
  desenho **não derruba a operação do usuário**, o cadastro funcionaria e a trilha ficaria
  vazia. Falha silenciosa perfeita.
- **Duas tentativas erradas antes da certa**, ambas "passando" no console: (a) o batch
  refletiu a tabela e recriou o **CHECK antigo**, sem alterar nada; (b) com `copy_from`, o
  CHECK sumiu por completo — `Enum(create_constraint=...)` tem padrão **False** no
  SQLAlchemy 2.0 — e os quatro índices foram perdidos na recriação da tabela. A versão
  final passa `create_constraint=True` (a mesma flag que o `_enum_col` do modelo usa, pelo
  achado D.2) e recria os índices explicitamente. Conferido: CHECK com os valores novos,
  4 índices, 96 registros de auditoria, ida e volta (`downgrade` + `upgrade`).

**Todo o vocabulário do P1.6 entrou de uma vez**, incluindo o das fatias 2 a 5. Motivo:
alterar esse CHECK **recria a tabela de auditoria**; fazer isso uma vez é mais seguro do
que cinco. Valor de enum sem uso não produz comportamento — diferente de campo de
configuração vazio, que alguém preenche achando que fez.

Detalhe de higiene: requisição de edição **sem mudança real** não vira registro. Uma trilha
cheia de "editou (nada)" esconde as edições que importam.

### 1.5 Sobre "papel é dado, não `if`"

O backlog recomendava desenhar o P1.6 já pensando nisso, para que um 5º ou 6º perfil fosse
cadastro e não deploy. **Esta fatia não converte papel em dado** — seria migrar o enum
`RoleUsuario` (achado D.2) e revisar todo lugar que decide comportamento por papel, o que é
maior que a fatia inteira e não é pré-requisito dela.

O que ela faz é não piorar: nenhuma decisão de papel nova foi espalhada pelos endpoints —
todos usam o `get_current_admin` que já existia. A análise e a decisão ficaram para a
fatia 2, onde papel é o assunto — ver §2.1, que traz a medição e a recomendação final.

### 1.6 Verificação

`scripts/testar_admin.py` — **38 verificações de custo zero**, na CI. Cobrem criação,
normalização de nome, 409 de duplicado, unicidade por cliente, edição, ativação e
desativação, os seis endpoints recusando quem não é Admin, o ciclo completo do item 1.1 e
a trilha de auditoria com valor antes/depois.

---

## Fatia 2 — usuários, papéis e vínculos (2026-07-30)

`GET/POST/PATCH` em `/api/v1/admin/usuarios`, `GET /api/v1/admin/papeis` e
`GET/POST/DELETE` em `/api/v1/admin/usuarios/{id}/projetos`, com a tela correspondente.
**Sem migração:** o modelo já tinha tudo (`Usuario`, `UsuarioProjeto`); faltava a porta.

### 2.1 A recomendação prometida sobre "papel é dado, não `if`"

**Recomendação: não converter o enum agora — e o motivo é uma medição, não uma preferência.**

Contei todos os pontos do código que decidem comportamento por papel. São sete, e **todos
fazem a mesma pergunta**: `role == ADMIN_GLOBAL`. Nenhum distingue DI de DG de Equipe de
Revisão — essa diferença vive no `escopo` do apontamento (`models.py`), não no papel.

O que isso significa na prática:

| Pergunta | Resposta |
|---|---|
| Um 5º perfil que se comporte como não-admin (ex.: "Gerente", "Cliente leitor") custa quanto? | Uma migração de enum, **zero** mudança de lógica: ele já cai no caminho "precisa de vínculo" |
| E converter `RoleUsuario` numa tabela resolveria o quê? | Permitiria **cadastrar o nome** de um papel. Não permitiria definir o que ele pode fazer |
| E definir o que ele pode fazer? | Exige matriz de permissões — item novo, muito maior, e que hoje não tem caso de uso concreto |

Ou seja: converter o enum entregaria a metade barata e sem valor (o nome) e deixaria a
metade cara (o comportamento) exatamente onde está. Fazer isso "para ficar preparado"
custaria migração, refatoração de sete pontos e uma tabela a manter — em troca de nada que
alguém tenha pedido.

**O que a fatia fez em vez disso**, que era a parte que valia:

- `permissoes.e_admin(usuario)` dá **um nome** à pergunta que estava repetida em sete
  lugares. Se um dia a regra deixar de ser "é admin?", há um lugar para mudar.
- `GET /api/v1/admin/papeis` devolve os papéis **lidos do enum**, e a tela monta o
  formulário a partir dessa lista. Um papel novo aparece no cadastro assim que existir no
  modelo, sem editar HTML. É o máximo de "papel é dado" que hoje tem valor real.

Registrado como **P1.10(a)** no backlog: se um cliente exigir um perfil com comportamento
próprio, aí a matriz de permissões vira item com caso de uso, e não especulação.

### 2.2 Duas travas contra ficar trancado para fora

Ambas verificadas antes de qualquer escrita:

1. **Ninguém edita o próprio papel nem se desativa.** Um Admin que se rebaixa por engano
   perde acesso à tela que desfaria o engano — e a recuperação seria um script no servidor,
   exatamente o que o P1.6 existe para eliminar.
2. **O último Admin ativo não pode ser rebaixado nem desativado.** Sem isso o sistema fica
   sem nenhum administrador e o cadastro inteiro vira inalcançável pela interface.

A segunda é mais sutil do que parece: ela não pode ser "não mexa em Admin", senão dois
administradores nunca poderiam se corrigir mutuamente. A regra é sobre o **resultado** —
recusa só quando a operação deixaria zero admins ativos. Quatro verificações cobrem isso,
incluindo o caso legítimo (com outro Admin ativo, rebaixar um administrador é permitido).

### 2.3 Senha: o que entra, o que sai e o que nunca aparece

- Mínimo de 8 caracteres, gravada com o `gerar_hash_senha` (bcrypt) que o login já usa.
- **Nunca** volta na resposta — nem a senha, nem o hash.
- A auditoria registra `senha redefinida`, jamais o valor. Duas verificações procuram as
  senhas de teste dentro de todos os detalhes de auditoria para garantir que não vazaram.
- E-mail é normalizado (minúsculas, sem espaços): `Igor@Revvo.com.br` e
  `igor@revvo.com.br` são a mesma pessoa, e permitir os dois criaria um cadastro que falha
  no login de forma inexplicável.

**Sem dependência nova para validar e-mail.** `email-validator` não está instalado e não
foi acrescentado só para isto — mesma decisão do P5.1/P5.2. A validação recusa erro
grosseiro (sem `@`, sem domínio, com espaço); a prova real de que o endereço existe seria
mandar mensagem, que é o P1.8.

### 2.4 Aqui o DELETE é correto — e na fatia 1 não era

Vínculo **pode** ser apagado, diferente de cliente e projeto. O critério é o mesmo dos dois
casos: vínculo não é histórico, é **permissão vigente**. Revogá-lo não apaga revisão,
apontamento nem trilha — e a revogação em si fica registrada na auditoria. Já um cliente
apagado levaria junto a explicação de relatórios antigos.

Vincular duas vezes é **idempotente** de propósito: o estado final é o pedido, repetir não
é erro do Admin, e não gera registro novo de auditoria.

Detalhe da tela: vínculo cujo projeto **ou cliente** esteja inativo aparece riscado. O
vínculo continua existindo, mas não dá acesso a nada (fatia 1) — exibi-lo como se estivesse
valendo enganaria.

### 2.5 Verificação

`scripts/testar_admin.py` passou de 38 para **86 verificações**, todas na CI. As 48 novas
cobrem criação e normalização, recusa de e-mail inválido e senha curta, papel fora do enum,
as duas travas, redefinição de senha (a nova vale, a antiga não), ausência de senha na
auditoria, o ciclo completo de vínculo — inclusive o efeito real, medido por
`validar_acesso_projeto` antes e depois — e os sete endpoints recusando quem não é Admin.

---

## Fatia 3 — regras de estilo (2026-07-30)

`GET/POST/PATCH` em `/api/v1/admin/regras` e o bloco **Regras de estilo** na tela. **Sem
migração.** É a fatia que faz o P1.5 chegar ao Admin: até aqui, cadastrar uma regra exigia
SQL no servidor — o problema que a [v1.7 §1.1](REQUISITOS-v1.7.md) descreveu como "o valor
do P1.5 só chega ao usuário no P1.6".

### 3.1 A decisão estrutural: a precedência mudou de casa

`_obter_regras_ativas` e `_nivel_regra` **saíram de `app/worker/tasks.py` para
`app/services/regras.py`**. O motivo não é organização:

> A tela precisa mostrar **qual regra vale**; o worker precisa **mandar essa regra** para a
> IA. Se cada lado calculasse a precedência por conta própria, um dia divergiriam — e o
> sintoma seria a tela dizendo "a regra do projeto vence" enquanto o prompt usa a do
> cliente. Sem erro, sem log, sem ninguém perceber.

`tasks.py` continua expondo os dois nomes (importa do serviço), então
`scripts/testar_regras.py` e suas **59 verificações seguem valendo sem uma linha alterada**
— e agora cobrem a lógica no lugar novo. Rodadas antes e depois da mudança: 59/59 nas duas.

Uma verificação nova fecha o círculo: o teste 13 compara o conjunto marcado como
**vigente na tela** com o que `_obter_regras_ativas` devolve **para o worker**, e exige que
sejam idênticos.

### 3.2 O que a tela mostra que o banco já sabia

Os três níveis do catálogo aparecem **juntos**, com selo de nível (casa / cliente /
projeto) e, quando um projeto é escolhido em "ver como no projeto":

- a regra que **vence** aparece marcada como *vigente* e diz o que sobrepõe;
- as sobrepostas dizem **por qual nível** perderam;
- regra da casa **não-negociável** aparece destacada.

Sem projeto escolhido, `vigente` vem nulo e a tela **não mostra selo nenhum** — "quem
vence" depende do alvo, e um selo sem alvo insinuaria uma vigência que não existe.

### 3.3 O que não foi feito, e por quê

- **O termo não é editável.** Ele é a identidade da regra e a chave dos índices únicos.
  Trocá-lo equivaleria a criar outra regra mantendo o histórico da primeira — e o
  `regras_snapshot` de revisões passadas passaria a apontar para uma regra que hoje diz
  outra coisa (RF-041). Para mudar o termo: desative e crie a nova.
- **Não há DELETE**, pelo mesmo motivo da fatia 1.
- **Regras efêmeras (RF-013) ficam fora do catálogo.** Pertencem a uma revisão específica;
  apareceriam aqui como ruído permanente de algo que valeu uma vez só.
- **Nenhuma validação foi reimplementada no router.** Criar regra chama
  `services.regras.criar_regra`, que já carrega as regras de perfil do RF-013, a do RF-051
  e a do `nao_negociavel`. Duplicá-las criaria duas versões da mesma regra de negócio, e a
  cópia esquecida seria a que autoriza demais.

### 3.4 Verificação

`scripts/testar_admin.py` passou de 86 para **115 verificações**. As 29 novas cobrem os
três níveis para o mesmo termo com desempate correto, a igualdade tela × worker, a marca
não-negociável (aceita na casa, recusada com explicação no cliente), edição e desativação
com auditoria antes/depois, termo duplicado no mesmo nível devolvendo 409, tipo fora do
enum, ausência de DELETE e os três endpoints recusando quem não é Admin.

---

## Fatia 4 — critérios de qualidade e categorias por projeto (2026-07-30)

`GET/PUT` em `/api/v1/admin/criterios` e `PATCH /criterios/{id}?ativo=`, com o bloco
**Critérios de qualidade** na tela. **Sem migração.**

### 4.1 Mesma mudança estrutural da fatia 3, por um motivo mais forte

`_obter_criterios_ativos` saiu de `app/worker/tasks.py` para `app/services/criterios.py`
— pela mesma razão que a precedência de regras saiu na fatia 3, mas aqui o risco é maior:
a combinação é **campo a campo**. Uma divergência entre tela e worker não apagaria o
critério inteiro; trocaria só o tom, ou só o público-alvo. O prompt continuaria parecendo
correto, e o erro apareceria como "a IA calibrou estranho" meses depois.

A verificação 19 exige que o dicionário combinado mostrado na tela seja **idêntico** ao que
o worker monta.

### 4.2 Por que o endpoint é `PUT` (upsert) e não `POST`

O banco garante **um critério por nível** (`uq_criterio_casa` / `_cliente` / `_projeto`).
Um `POST` devolveria 409 na segunda edição e obrigaria a tela a descobrir sozinha se o
registro já existe — enquanto a resposta certa para "definir o tom do projeto X" é sempre a
mesma, seja a primeira vez ou a décima.

**Campo ausente não apaga o valor existente.** Mandar só `tom` altera o tom e **preserva** o
público-alvo. Isso não é conveniência: é o que mantém a semântica campo a campo coerente
entre o cadastro e a resolução. Uma tela que zerasse o que não foi digitado desfaria, a cada
edição, exatamente o que o RF-041 construiu. Para apagar de fato, manda-se string vazia.

### 4.3 `categorias_ativas`: nulo e vazio são coisas diferentes

- **Nulo** = não configurado → todas as categorias valem.
- **Lista vazia** = nenhuma categoria → a revisão não reporta nada.

Tratar os dois como a mesma coisa desligaria a revisão de um cliente inteiro sem ninguém
ter pedido. Por isso o campo é opcional em vez de ter default `[]`, e a tela diz por
extenso: *"nenhuma marcada significa todas"*.

Categoria fora do enum é recusada com 422. Aceitar em silêncio seria pior do que parece: o
filtro nunca casaria com a categoria inventada, e a categoria **real** correspondente
ficaria desligada sem explicação. A lista de categorias válidas vem do servidor
(`categorias_disponiveis`), então uma categoria nova no enum aparece na tela sozinha.

### 4.4 Desativar ≠ esvaziar

Desativar um critério mantém o texto gravado e apenas o tira da combinação — quem desativa
por engano não perde o que escreveu, e o nível de cima volta a valer. Uma verificação cobre
exatamente isso: com o critério do projeto desativado, o tom do cliente volta a ser o
vigente.

### 4.5 Verificação

`scripts/testar_admin.py` passou de 115 para **140 verificações**. As 25 novas cobrem
herança campo a campo (o projeto muda o tom e herda público-alvo e instruções), igualdade
tela × worker, upsert sem criar registro duplicado, campo não enviado que não apaga nada,
categorias válidas e inválidas, desativação com retorno ao nível superior, auditoria de
criação e edição, e os três endpoints recusando quem não é Admin.

---

## Fatia 5 — guias de estilo e aprovação de candidatas (2026-07-30)

`GET/POST /api/v1/admin/guias`, `POST /guias/{id}/extrair`, `GET /guias/{id}/candidatas` e
`POST /candidatas/{id}/aprovar|rejeitar`, com o bloco **Guias de estilo** na tela.
Migração `8f2c1a4b7d90`.

O serviço (`app/services/guias.py`) já existia inteiro desde o P1.5 fatia 4, com 32
verificações próprias. O que faltava era a porta — e ela dá acesso ao **único passo do
sistema que exige decisão humana obrigatória**.

### 5.1 A extração é um passo separado do upload, e o motivo é dinheiro

Ler o guia manda o documento inteiro para a IA. Se o upload disparasse a extração sozinho:

- clicar em "enviar" viraria uma cobrança sem aviso;
- reenviar o mesmo arquivo por engano cobraria de novo.

Por isso o upload apenas guarda o arquivo (status `Pendente`), e a chamada paga acontece num
botão próprio — que na tela pede confirmação dizendo, com todas as letras, que **gasta
crédito de IA**. É o único botão do cadastro com esse aviso, porque é o único que gasta.

Guia já processado **não** é reprocessado (409): duplicaria as candidatas e cobraria a IA
de novo pelo mesmo documento. Para extrair outra vez, envia-se o arquivo de novo — uma
ação deliberada, não um clique repetido.

### 5.2 Candidata não é regra

Nenhuma proposta da IA passa a valer sozinha. A aprovação cria a `RegraEstilo` de verdade,
pela mesma `criar_regra()` do RF-013 — inclusive com a checagem de termo duplicado, que
recusa com 409 em vez de criar uma segunda regra concorrente para o mesmo termo.

A **rejeitada permanece na lista**, marcada. Saber que a IA propôs algo e que uma pessoa
disse não evita reprocessar o mesmo guia esperando resultado diferente, e mostra onde a
extração erra. Na tela, o `trecho_origem` fica no `title` de cada proposta: é o que permite
conferir a sugestão contra o guia antes de decidir — sem ele, aprovar vira aposta.

### 5.3 Um esquecimento registrado como esquecimento

A migração `77b8955661a3` (fatia 1) acrescentou "todo o vocabulário de auditoria do P1.6 de
uma vez" justamente para não repetir uma operação que **recria a tabela de auditoria**.
`guia.enviar` passou batido nesse lote e só apareceu aqui — daí a migração
`8f2c1a4b7d90`, que existe só por causa disso.

Ficou registrado no próprio enum e na migração como o que é: um esquecimento, não uma
decisão. A alternativa seria não auditar o envio do guia, o que é pior — o guia define
regras que vão corrigir o curso do cliente, e quem o enviou é informação que a trilha
precisa ter. A mecânica da fatia 1 (`copy_from` + `create_constraint=True` + recriação dos
índices) foi reaproveitada sem surpresas: 96 registros intactos.

### 5.4 Verificação

`scripts/testar_admin.py` passou de 140 para **172 verificações** — e a extração por IA
**nunca é executada de verdade** nelas: as candidatas são inseridas no estado em que a
extração as deixaria, porque o que esta fatia precisa provar é a decisão humana, não a
chamada paga (essa já tem 32 verificações com dublê em `testar_guias.py`).

As 32 novas cobrem: upload que guarda sem chamar IA, formato recusado, guia herdando o
nível do alvo, candidatas nascendo pendentes, aprovação criando exatamente uma regra,
rejeição não criando nenhuma, dupla decisão recusada, contagem por status no resumo do
guia, guia processado não reprocessável, 404s, auditoria distinguindo aprovação de
rejeição e os seis endpoints recusando quem não é Admin.

---

## P1.6 completo — o que mudou para o Admin

| Antes | Depois |
|---|---|
| Cadastrar cliente/projeto: SQL no servidor | Tela, com desativação que **de fato** desativa |
| Criar usuário e dar acesso a projeto: SQL | Tela, com travas contra ficar sem administrador |
| Cadastrar regra: SQL | Tela, com os níveis e quem vence visíveis |
| Configurar tom/público/categorias: SQL | Tela, com herança campo a campo explicada |
| Aprovar regra proposta por IA: SQL | Tela, com o trecho de origem à vista |

**Três achados silenciosos corrigidos no caminho**, nenhum deles previsto no backlog:
desativar cliente não desativava nada (fatia 1); a precedência de regras e a de critérios
viviam só no worker, onde a tela não podia alcançá-las sem reimplementar — e reimplementar
significaria divergir em silêncio (fatias 3 e 4).

**O que o P1.6 não fez:** converter `RoleUsuario` em tabela (§2.1 explica por que não vale
hoje), editar teto e preços de IA pela tela (é configuração de ambiente, RF-052 §3.3), e
qualquer coisa em navegador real — todas as 172 verificações são de servidor mais a
análise estática de acessibilidade.

---

## P6.5 — paleta de marca por verificação estática (RF-050, 2026-07-30)

Fora do P1.6, mas entregue logo em seguida por dependência direta: o RF-050 é **cadastro**,
e sem a tela do P1.6 ele nasceria inutilizável — o mesmo erro que o P1.5 cometeu.

Tabela `paletas_marca` (migração `cfaaa1e796b7`), `app/services/marca.py`,
`GET/PUT /api/v1/admin/paletas`, bloco na tela e `scripts/testar_marca.py`
(**37 verificações de custo zero**).

### O que ele faz, e o que deliberadamente não faz

Procura cores proibidas (ou fora da paleta permitida) **no fonte** do pacote: `#RRGGBB`,
`#RGB`, `rgb()/rgba()` e o `val="RRGGBB"` do XML de PPTX/DOCX. Sem navegador, sem modelo de
visão, custo zero por execução.

**Não pega** cor dentro de imagem raster, cor calculada em JavaScript, cor de biblioteca de
terceiros, nem a aparência final da tela. Para isso continua valendo o RF-046/P3. Essa
limitação está escrita em **três lugares** de propósito — na justificativa de cada
apontamento, no aviso da tela e no retorno da API — porque a leitura errada mais cara aqui
é "nenhuma cor proibida encontrada" virar "identidade visual aprovada".

### Quatro decisões

**Não cabe em `regras_estilo`.** Aquela tabela alimenta exclusivamente o prompt de texto, e
nenhum `TipoRegra` é cromático: uma regra de cor cadastrada ali seria aceita pelo banco e
nunca produziria apontamento — falha silenciosa e plausível (v1.7 §1.2). Daí a tabela nova.

**Nenhum enum novo.** O apontamento usa `CategoriaApontamento.REGRA_CLIENTE` e
`EscopoApontamento.VISUAL`, ambos já existentes. Criar uma categoria "Marca" mudaria a lista
de categorias **dentro do system prompt** e quebraria a comparabilidade de todo o histórico
de medição — o mesmo motivo que trava o prompt desde o P1.5.

**Escopo Visual, portanto nunca auto-aplicável.** Já era regra do `Apontamento.auto_aplicavel`
(v1.2 §5). Trocar uma cor no CSS é alterar layout, e nada garante que a substituta caiba no
desenho. Uma verificação confirma que nem marcando `objetivo=True` com âncora o apontamento
passa a ser aplicável.

**Precedência campo a campo, e não união das listas.** Projeto sobrepõe cliente, que
sobrepõe a casa — só nas listas que preencheu. Unir as listas seria tentador ("a casa proíbe
X, o cliente proíbe Y, então ambos"), mas tornaria **impossível liberar** no projeto uma cor
proibida acima. "Não consigo desligar isso" é exatamente o que a marca de não-negociável
(RF-051) resolve de forma deliberada — não pode ser efeito colateral de acúmulo silencioso.

### Onde roda no pipeline

Depois da revisão por IA, sobre a **mesma pasta já extraída**, dentro de um `try` próprio:
uma falha na verificação de cor não pode derrubar um relatório de IA que já foi pago. E sem
paleta cadastrada, não abre um único arquivo.

Também entrou um ajuste em `_persistir_apontamentos`: **escopo explícito vence**. Apontamento
que não veio da IA já sabe o seu escopo, e o "trecho não localizado" deixou de ser avisado
para achados visuais — eles não têm âncora por natureza (apontam um valor no CSS, não um
fragmento de texto), e o alarme falso esconderia os casos que importam.

---

## P6.2 — integridade estática do pacote (2026-07-30)

`app/services/integridade.py` + `scripts/testar_integridade.py`
(**23 verificações de custo zero**). Sem migração, sem cadastro, sem tela: roda para todo
pacote, porque arquivo ausente é arquivo ausente para qualquer cliente.

### Quatro checagens

1. `src`/`href` local apontando para arquivo que **não existe** no pacote;
2. arquivo de mídia com **0 byte** — existe, passa por qualquer checagem de link, e não
   toca nem aparece;
3. **âncora órfã**: `href="#id"` sem `id`/`name` correspondente na mesma página;
4. **handler órfão**: `onclick="funcao()"` sem `function funcao` em nenhum arquivo.

### O risco aqui é achar demais, não de menos

Um SCORM real tem caminho montado em JavaScript, biblioteca de terceiros e link externo aos
montes. Apontar tudo o que *parece* quebrado encheria o relatório de ruído e ensinaria o
revisor a ignorar a seção — e **seção ignorada é pior que seção ausente**, porque dá a
impressão de que alguém conferiu.

Por isso ficam de fora, com o motivo escrito no código: link externo (`http`, `//cdn`,
`mailto:`, `data:`), caminho com `{{x}}`/`${x}`, método de objeto (`player.play()`),
globais do navegador e do runtime SCORM (`window`, `API`, `pipwerks`…), e o idioma
`href="#"`. **Metade das 23 verificações confere justamente o que não deve ser apontado.**

### O que ele não é

**Não é QA funcional.** Não executa o curso, não clica em botão, não valida a navegação nem
a conversa com o LMS. Isso exige o P3 e, antes dele, a decisão de produto **P6.4** — que
segue pendente (v1.5 §6). O apontamento se identifica com o prefixo `[Integridade]`
justamente para o revisor saber o que está lendo.

Categoria `Qualidade Instrucional` e escopo `Interface` por falta de opção melhor: criar
uma categoria "Integridade" alteraria o enum que alimenta o schema da resposta da IA, e essa
troca não vale o risco de mexer no contrato de medição. É um compromisso consciente, não
uma escolha semântica.

---

## RF-035b — edição manual do ajuste pelo revisor (2026-07-30)

> Pedido do responsável do projeto: *"o que você sugerir e o revisor não concordar, ele pode
> editar manualmente no sistema e já alterar no SCORM?"* — a resposta era **não**; agora é
> **sim**.

Três colunas em `apontamentos` (`sugestao_original`, `editado_por_id`, `data_edicao`),
o campo `sugestao` no `PUT /api/v1/apontamentos/{id}`, botão **Editar** na tela de triagem
e `scripts/testar_edicao.py` (**24 verificações**). Migração `d3cbc6e0a5ed`.

### A regra que mudou, e por quê

Até aqui, `motivo_nao_aplicavel` bloqueava todo apontamento **subjetivo**. O motivo real
desse bloqueio nunca foi "subjetivo é intocável" — era **não confiar no julgamento de
redação da IA**. Quando o revisor reescreve o texto com as próprias mãos, esse motivo deixa
de existir: quem assina a redação é uma pessoa.

Então a condição virou: *objetivo* **ou** *editado por humano*.

**As outras três barreiras sobreviveram intactas**, e a distinção é o coração da fatia:

| Barreira | Sobrevive à edição? | Por quê |
|---|---|---|
| Ajuste subjetivo | **Não** — a edição destrava | É sobre confiar na redação, e agora a redação é humana |
| Apontamento visual | **Sim** | Corrigir exige alterar CSS, que é código de layout |
| Texto em código JavaScript | **Sim** | Reescrever quebraria a lógica do curso |
| Sem âncora | **Sim** | O mesmo texto aparece várias vezes no arquivo e não há como saber qual trocar |

As três que sobrevivem não são sobre **o que** escrever — são sobre **haver um lugar
seguro onde escrever**. O revisor decide a redação; ele não pode decidir que existe âncora
onde não existe. Cinco das 24 verificações cobrem exatamente isso, porque destravar demais
aqui significa reescrever o pedaço errado do curso do cliente.

### O texto da IA é preservado

`sugestao` passa a ser o texto do revisor e `sugestao_original` guarda o que a IA propôs.
Numa segunda edição, o "original" **continua sendo o da IA**, não a versão anterior do
revisor — senão a comparação se perderia na terceira volta.

Isso não é sentimentalismo com o dado: é a única forma de medir **onde a IA erra a
redação**, que é diferente de errar o diagnóstico. A IA pode acertar que há um problema e
propor um texto ruim; sem guardar os dois, esses dois casos ficam indistinguíveis. O Excel
ganhou a coluna *Sugestão Original da IA* por isso.

### Auditoria própria

Editar gera `apontamento.editar`, separado de `apontamento.triagem`. Triar é concordar ou
não; **editar é assumir a autoria do texto que vai para o curso do cliente**. O registro
guarda os dois textos, para a trilha responder quem escreveu o quê.

### Detalhe de tela

Editar **também aceita** o apontamento. Quem reescreveu o texto está dizendo que quer aquele
ajuste no pacote; exigir um segundo clique só criaria a chance de esquecê-lo. E a linha
passa a mostrar o texto da IA em cinza abaixo do texto novo — o revisor vê o que trocou.
