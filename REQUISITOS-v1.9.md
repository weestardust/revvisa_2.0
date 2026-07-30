# Adendo v1.9 — Cadastro administrativo (RF-002, P1.6)

> Data: 2026-07-30
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md) a [v1.8](REQUISITOS-v1.8.md)
> Status: **em construção, fatia a fatia** (mesmo método do P1.5, registrado na
> [v1.6](REQUISITOS-v1.6.md)). Este documento cresce a cada fatia entregue.

## Por que este item é o de maior valor da fila

O P1.5 tirou regras e critérios do código para o banco. Para o Admin, **a experiência não
mudou nada**: antes era preciso um técnico para editar Python, depois passou a ser preciso
um técnico para rodar SQL. O valor do P1.5 só chega ao usuário aqui — e o mesmo vale para o
RF-050 (paleta proibida), que sem tela nasceria inutilizável.

## Fatias

| # | Conteúdo | Estado |
|---|---|---|
| 1 | Clientes e projetos | ✅ 2026-07-30 |
| 2 | Usuários, papéis e vínculos com projeto | — |
| 3 | Regras de estilo (4 níveis + não-negociável) | — |
| 4 | Critérios de qualidade e categorias por projeto | — |
| 5 | Guias de estilo e aprovação de candidatas (RF-011) | — |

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
todos usam o `get_current_admin` que já existia. A conversão fica para a fatia 2, onde ela
é o assunto (usuários e papéis), com a decisão tomada ali e não por acidente aqui.

### 1.6 Verificação

`scripts/testar_admin.py` — **38 verificações de custo zero**, na CI. Cobrem criação,
normalização de nome, 409 de duplicado, unicidade por cliente, edição, ativação e
desativação, os seis endpoints recusando quem não é Admin, o ciclo completo do item 1.1 e
a trilha de auditoria com valor antes/depois.
