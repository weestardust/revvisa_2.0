# Adendo v1.6 — Regras e critérios reais (P1.5, RF-011 a RF-014, RF-041/042 e RF-051)

> Data: 2026-07-28
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md) a [v1.5](REQUISITOS-v1.5.md)
> Status: **P1.5 completo** — as cinco fatias implementadas e verificadas (2026-07-28)

Este adendo registra as decisões de tirar as regras de estilo de dentro do código.
É escrito por fatias, e cresce conforme cada uma entra.

---

## 0. Antes de tudo: as referências de requisito estavam erradas

O `BACKLOG.md` atribuía o P1.5 a "RF-028 a RF-030", e o mesmo texto estava copiado no
cabeçalho de `app/worker/tasks.py`. Pelo caderno, esses números são outra coisa:

| Número | O que realmente é |
|---|---|
| RF-028 | Logs técnicos e de auditoria |
| RF-029 | Aprovação do MVP por ≥80% de detecção |
| RF-030 | Medição de falso positivo |

Os requisitos de regras são **RF-011** (upload de guia + extração de regras candidatas),
**RF-012** (tipos de regra estruturada), **RF-013** (validação por perfil), **RF-014**
(precedência) e **RF-041/042** (critérios de qualidade e categorias por projeto).

Isso não é detalhe de catalogação: com os números errados, o P1.5 parecia "criar três
tabelas" quando na verdade são **cinco requisitos**, e o RF-011 sozinho — ler um PDF de
guia de estilo e extrair regras com IA — é uma funcionalidade inteira com custo de API
próprio. Foi o que motivou fatiar em vez de fazer de uma vez.

---

## 1. O problema que a fatia 1 resolve

`_obter_regras_ativas()` devolvia quatro dicionários fixos em Python:

```
Empregado          -> Colaborador
Subordinado        -> Liderado
voce/tu misturados -> Usar sempre 'voce'
Proximo            -> O botao de avanco deve se chamar 'Avancar'
```

O diferencial do produto contra um corretor gramatical genérico é *"revisa segundo as
regras do **seu** cliente"*. Enquanto essas regras viviam no código, cadastrar um cliente
novo exigia **editar Python e reiniciar o worker** — e todos os clientes compartilhavam
as mesmas quatro regras. Na prática, o diferencial era um mock.

---

## 2. Modelagem: uma tabela, dois níveis

`regras_estilo` carrega os dois níveis de precedência do RF-014 em uma tabela só:

| `cliente_id` | `projeto_id` | Significado |
|---|---|---|
| preenchido | **nulo** | regra vale para **todos** os projetos do cliente |
| preenchido | preenchido | regra vale **só** para aquele projeto/curso |

Duas tabelas separadas dobrariam a consulta sem ganhar expressividade. Com uma, a
precedência é um único `SELECT` com `projeto_id = :projeto OR projeto_id IS NULL`, e o
desempate acontece em memória: quando o **mesmo termo** existe nos dois níveis, a regra
do projeto vence e a do cliente é descartada.

**Por que o desempate importa mais do que parece:** sem ele, o prompt receberia o mesmo
termo duas vezes com recomendações possivelmente conflitantes, e a IA escolheria sozinha
qual seguir — silenciosamente, sem erro, sem log.

Os outros três níveis do RF-014 (`guia da revisão → PT-BR geral → sugestão da IA`) **não**
são linhas desta tabela: o guia chega com o RF-011 (fatia 4) e os dois últimos já vivem
no texto do system prompt.

### 2.1 Dois índices únicos parciais, e por quê

Este é o tipo de detalhe que passa despercebido e depois vira bug de produção. Em SQL,
**NULL nunca é igual a NULL**. Um `UNIQUE (cliente_id, projeto_id, termo)` *não* impede
duas regras de cliente com o mesmo termo — ambas teriam `projeto_id` nulo, e o banco as
trataria como linhas distintas. Resultado: termo repetido no prompt.

Por isso, dois índices parciais em vez de um constraint:

```
uq_regra_projeto_termo  UNIQUE (projeto_id, termo)  WHERE projeto_id IS NOT NULL
uq_regra_cliente_termo  UNIQUE (cliente_id, termo)  WHERE projeto_id IS NULL
```

> **Atualizado na fatia 3:** os dois predicados acima ganharam `AND revisao_id IS NULL`, e
> um terceiro índice entrou para as regras efêmeras. Sem isso, o caso de uso principal do
> RF-013 colidia com o catálogo — ver seção 18.

Verificado em SQLite com os seis casos: duplicata de cliente **bloqueada**, duplicata de
projeto **bloqueada**, regra de projeto sobrepondo a de cliente **aceita**, e termos
iguais em outro projeto ou outro cliente **aceitos**.

---

## 3. Decisão: snapshot por revisão, não versionamento do catálogo

O RF-041 pede regras "versionadas e auditáveis". Havia três caminhos:

| Caminho | Custo | O que responde |
|---|---|---|
| Versionar o catálogo inteiro (tabela de versões imutável) | alto | "como esta regra mudou ao longo do tempo" |
| **Snapshot por revisão** (escolhido) | baixo | **"que regras produziram este apontamento"** |
| Nada agora | zero | nada |

**Escolhido o snapshot**, gravado em `revisoes_scorm.regras_snapshot` (JSON).

O raciocínio decisivo não foi custo, foi **reversibilidade**. Versionamento do catálogo
pode ser acrescentado depois, quando existir UI de edição de regra (P1.6) — a informação
necessária estará lá. Mas uma revisão que rodou **sem** registrar as regras vigentes
naquele momento perde essa história **para sempre**: consultar `regras_estilo` meses
depois responde "o que vale hoje", nunca "o que valia naquele dia", e é a segunda
pergunta que uma auditoria faz.

Efeito colateral útil: torna o system prompt reproduzível a partir do banco, o que ajuda
a responder "por que a IA apontou isso?".

Gravado **antes** da chamada à IA, de propósito: se a revisão falhar no meio, ainda se
sabe com que regras ela foi tentada.

---

## 4. Decisão: `regra_origem` continua string, sem chave estrangeira

`Apontamento.regra_origem` é hoje um `String(255)` com o termo copiado pela IA. A opção
óbvia seria trocar por FK para `regras_estilo.id`.

**Não feito, e não por preguiça.** Uma FK para uma tabela cujas linhas serão editadas e
desativadas traz de volta exatamente a dor do achado D.1 da auditoria (conflito
cascade/RESTRICT), e o apontamento passaria a depender da sobrevivência da regra. O
snapshot da seção 3 já entrega a rastreabilidade que a FK daria, sem acoplar o histórico
ao catálogo vivo. Fica registrado como opção futura, não como dívida.

---

## 5. Decisão: as 4 regras de demonstração não entram por migração

Migração Alembic **não semeia dados**. As quatro regras do antigo mock foram para
`scripts/inicializar.py`.

O motivo: `Empregado → Colaborador` é dado fictício de demonstração, não regra universal.
Uma migração que insere dado fictício contamina **todo** banco que rodar o `upgrade`,
inclusive produção — e alguém teria de descobrir e limpar depois. Com o seed no
inicializador, a demo continua funcionando e um deploy real começa limpo.

O seed é idempotente: rodar duas vezes cria zero regras na segunda.

---

## 6. Garantia de não-regressão: o prompt não pode mudar

A troca do mock pelo banco tinha um risco silencioso: alterar o system prompt sem
querer. Se o prompt muda, **todo o histórico de medição de custo e qualidade perde
comparabilidade** — a medição de US$ 1,25 / 11 min / 821 textos deixa de ser base válida.

Por isso `RegraEstilo.como_dict()` devolve exatamente o mesmo formato de dicionário que o
mock devolvia, e os valores do enum `TipoRegra` são as mesmas strings de antes
("Termo Proibido", "Padrao de Escrita"...).

**Verificado:** com as mesmas quatro regras, o prompt gerado a partir do banco é
**byte a byte idêntico** ao gerado pelo mock (mesmo SHA-256). A verificação 6 de
`scripts/testar_regras.py` trava isso permanentemente na CI.

---

## 7. Verificação

`scripts/testar_regras.py` — **15 verificações, custo zero**, SQLite em memória, sem
API/worker/Redis e sem chamada de IA. Roda na CI a cada push.

| # | O que cobre |
|---|---|
| 1 | Regra de nível cliente alcança todos os projetos dele |
| 2 | Precedência: regra de projeto vence a de cliente, sem duplicar o termo |
| 3 | Isolamento: regra de um cliente não vaza para outro |
| 4 | Regra com `is_active=False` fica fora do prompt |
| 5 | Cliente sem regra nenhuma não quebra a revisão |
| 6 | **Regressão do prompt** — byte a byte igual ao de antes do P1.5 |
| 7 | Snapshot faz round-trip em JSON |

A precedência é regra de negócio **silenciosa**: quando quebra, não há exception nem log
vermelho — a IA apenas passa a receber a recomendação errada e aponta a coisa errada no
curso do cliente. Só apareceria em conferência manual do relatório. É a justificativa
para o teste existir.

**Migração** (`6e8373239582`): puramente aditiva — cria uma tabela e acrescenta uma coluna
anulável. Aplicada no banco real com **30 revisões, 348 apontamentos e 96 logs de
auditoria preservados** (contagem conferida antes e depois), e com backup feito antes.

---

## 8. O que a fatia 1 deliberadamente não faz

- **Não tem UI.** Cadastrar regra hoje é via `inicializar.py` ou SQL. O CRUD é o P1.6.
- **Não lê guia de estilo** (PDF/DOCX/XLSX/CSV). É o RF-011, fatia 4.
- ~~Não tem critérios de qualidade~~ → **feito na fatia 2**, abaixo.
- **Não distingue regra do Admin (persistente) da regra do DI (só nesta revisão).**
  É o RF-013, fatia 3.
- **Não versiona o catálogo** — ver a decisão da seção 3.

---

# Fatia 2 — Critérios de qualidade e categorias por projeto (RF-041, RF-042)

> Implementada e verificada em 2026-07-28. Migração `a63f38532d8d`.

## 9. Regra e critério são coisas diferentes

A distinção que orienta toda a modelagem desta fatia:

| | `RegraEstilo` (fatia 1) | `CriterioQualidade` (fatia 2) |
|---|---|---|
| Natureza | **lista** de itens objetivos | **registro único** por escopo |
| Responde | "não escreva X, escreva Y" | "*como* revisar este curso" |
| Conteúdo | termo, recomendação, severidade | tom, público-alvo, instruções livres, exemplos |
| Precedência | combina **por termo** | sobrepõe **campo a campo** |

## 10. Decisão: precedência campo a campo, não registro a registro

Nas regras, a precedência combina itens: a regra de projeto para o termo *X* vence a
regra de cliente para o mesmo *X*, e as demais convivem. Nos critérios, seria natural
copiar isso como "se existe critério de projeto, ele substitui o do cliente".

**Não foi feito assim, e o motivo é concreto.** Um cliente define o público-alvo uma vez
("colaboradores administrativos") e um curso específico quer mudar só o tom
("direto e técnico"). Com substituição do registro inteiro, esse curso **perderia o
público-alvo** por não tê-lo repetido — e ninguém notaria, porque nada quebra: o prompt
só fica um pouco pior e a IA calibra o julgamento errado.

Então: parte-se do critério do cliente e sobrepõem-se **apenas os campos preenchidos** no
critério do projeto.

## 11. Decisão: guardar as categorias ATIVAS, não as desativadas

`categorias_ativas` é um JSON com as categorias que valem (RF-042). Guardar a lista
inversa — as desativadas — pareceria equivalente, mas tem uma consequência ruim: uma
categoria nova criada no futuro apareceria **automaticamente ligada** no relatório de um
cliente que nunca pediu por ela.

Guardando as ativas, categoria nova nasce **desligada** para quem tem lista explícita, e
ligada para quem nunca configurou nada (lista nula/vazia = todas). O comportamento
conservador é o padrão.

## 12. Decisão: filtrar o resultado, não restringir o schema

Para não reportar categoria desativada havia duas opções:

| Opção | Efeito |
|---|---|
| Tirar a categoria do `enum` do schema de saída | A IA **não consegue** emitir aquele valor |
| **Filtrar os apontamentos depois** (escolhido) | O achado é descartado após vir |

A primeira parece mais forte, e é justamente o problema: com o enum restrito, um achado
de *Fluidez* não some — a IA tende a **reetiquetá-lo** como *Clareza* para caber no
schema. O ruído continuaria no relatório, agora com rótulo errado.

Filtrando depois, o achado é descartado de verdade. O prompt continua pedindo para não
reportar a categoria (economiza tokens de saída) e o filtro é a garantia — porque
instrução em prompt é pedido, não contrato.

## 13. Compatibilidade: o prompt de quem não configurou nada não mudou

Esta fatia reestruturou o bloco 2 do system prompt (as categorias saíram de texto fixo
para constante filtrável) e acrescentou um bloco 4. Ambos os riscos de regressão estão
travados por teste:

- `categorias_ativas` nulo/vazio → todas as categorias, **na mesma ordem e com o mesmo
  texto** de antes;
- sem critério cadastrado → o bloco 4 **não aparece**, e `_montar_system_prompt(regras)`
  produz saída idêntica a `_montar_system_prompt(regras, {})`.

Detalhe de acabamento coberto por teste: o último item do bloco fecha com "." e os demais
com ";", inclusive quando a última categoria da lista foi desligada.

## 14. Verificação da fatia 2

`scripts/testar_regras.py` passou de 15 para **34 verificações**, todas a custo zero.
As novas:

| # | O que cobre |
|---|---|
| 8 | Sobreposição campo a campo: projeto muda o tom e **herda** público-alvo e instruções |
| 9 | Categoria desativada sai do prompt; bloco encolhe; fecha com ponto; lista inválida cai no padrão |
| 10 | Bloco 4 ausente sem critério, presente com critério, e carregando tom/público/instruções/exemplos |

Migração `a63f38532d8d`, aditiva, aplicada com **30 revisões, 348 apontamentos e 96 logs
preservados**.

## 15. O que a fatia 2 não faz (continua no fim do documento)

- **Sem UI** — cadastrar critério é via SQL até o P1.6.
- **Não valida os nomes das categorias** no cadastro. Uma categoria escrita errada em
  `categorias_ativas` simplesmente não casa com nada; se nenhuma casar, cai no padrão
  (todas) com aviso no log. Validação de verdade entra com o CRUD.
- **Não versiona o catálogo de critérios** — mesma decisão da seção 3, com o
  `criterios_snapshot` cumprindo o papel de auditoria.

---

# Fatia 3 — Regra efêmera do DI vs. permanente do Admin (RF-013)

> Implementada e verificada em 2026-07-28. Migração `7b274d2b1316`.

## 16. O problema de produto

O RF-013 pede: **Admin cria regra permanente; DI cria regra que vale só na revisão
atual.** A razão é concreta — um DI revisando um curso percebe que, *naquele* material,
"Empregado" deve virar "Servidor" por exigência do órgão. Ele precisa disso agora, mas
não tem autoridade para mudar o padrão do cliente para todos os cursos futuros.

Sem essa distinção, só há dois caminhos ruins: ou o DI espera o Admin (trava o trabalho),
ou o DI edita o catálogo (muda o padrão de todo mundo sem querer).

## 17. Modelagem: um terceiro nível, não uma tabela nova

`regras_estilo` ganhou `revisao_id` (anulável) e `criado_por_id`. A precedência do RF-014
passa a ter três degraus:

| `revisao_id` | `projeto_id` | Nível | Quem cria |
|---|---|---|---|
| nulo | nulo | 0 — catálogo do cliente | Admin |
| nulo | preenchido | 1 — catálogo do projeto | Admin |
| **preenchido** | nulo | **2 — efêmera da revisão** | DI, DG, Equipe de Revisão |

Mais específico vence. Uma tabela separada duplicaria colunas e obrigaria a unir dois
`SELECT`s para montar o mesmo prompt.

`criado_por_id` usa `RESTRICT` (não `CASCADE`), pelo mesmo motivo de
`revisoes_scorm.usuario_id`: a trilha de "quem mandou apontar isso" não some junto com o
usuário — desative-o, não o apague. Já `revisao_id` usa `CASCADE`: regra efêmera não
sobrevive à revisão que a criou, porque perde o único contexto em que existia.

## 18. A armadilha dos índices parciais (encontrada em execução)

O caso de uso principal do RF-013 é justamente criar uma regra efêmera **para um termo
que já está no catálogo**. Mas os índices únicos da fatia 1 eram:

```
uq_regra_cliente_termo  UNIQUE (cliente_id, termo)  WHERE projeto_id IS NULL
```

Uma regra efêmera tem `projeto_id` nulo — então ela caía nesse índice e colidia com a
regra de catálogo do mesmo termo. O DI receberia **409 exatamente no cenário que a fatia
existe para resolver**.

Correção: os dois índices do catálogo ganharam `AND revisao_id IS NULL`, e um terceiro
índice (`uq_regra_revisao_termo`) impede o DI de duplicar o mesmo termo dentro da própria
revisão.

**Dois aprendizados operacionais registrados:**

1. **O `--autogenerate` do Alembic não detecta mudança de predicado de índice.** Ele
   compara nome e colunas, não a cláusula `WHERE`. O `drop_index` + `create_index` teve
   de ser escrito à mão — e, sem isso, a migração passaria "verde" deixando o bug de pé.
2. **`batch_alter_table` no SQLite exige constraint nomeada.** O autogenerate emite
   `create_foreign_key(None, ...)`, o que falha com `ValueError: Constraint must have a
   name`. A migração abortou de forma limpa (transação atômica, versão intacta, zero
   perda) e as FKs receberam nome explícito.

## 19. Decisão: a validação de perfil vive num serviço, antes de existir endpoint

`app/services/regras.py::criar_regra()` concentra a decisão do RF-013, seguindo o mesmo
padrão de `services/permissoes.py` — cuja justificativa vale igual aqui: **regra de
autorização duplicada em dois lugares é como se abre brecha**, porque uma cópia é
corrigida e a outra fica para trás.

O endpoint só chega no P1.6. A camada entra antes de propósito, para que a UI, quando
vier, apenas exponha a decisão em vez de reimplementá-la.

O serviço também:

- **força a coerência** da regra efêmera: `cliente_id` vem da própria revisão (não do
  request, que poderia apontar para o cliente errado) e `projeto_id` fica nulo, para não
  existirem dois caminhos dizendo a mesma coisa com risco de discordarem;
- **recusa regra em revisão já processada** com 409, em vez de aceitar em silêncio uma
  regra que nunca teria efeito;
- **traduz colisão de índice em 409** com mensagem útil, em vez de deixar vazar um 500.

## 20. Verificação da fatia 3

`scripts/testar_regras.py` subiu de 34 para **45 verificações**. As novas:

| # | O que cobre |
|---|---|
| 11 | Efêmera vence catálogo; **não vaza** para outra revisão; sem revisão no contexto, só o catálogo responde |
| 12 | DI não cria permanente (403); Admin cria; termo repetido na revisão (409); termo vazio (422); revisão inexistente (404); revisão já processada (409) |

O teste 11 cria a regra efêmera para o termo `"Empregado"`, **que já existe no catálogo** —
é a verificação que teria pegado a armadilha da seção 18.

## 21. O que a fatia 3 não faz

- **Sem endpoint e sem UI** — só a camada de serviço. Ambos vêm no P1.6.
- **Não limpa regras efêmeras** de revisões antigas por idade: elas somem junto com a
  revisão (`CASCADE`), e o `scripts/limpeza.py` já remove revisões expiradas.
- **Não permite ao DI editar ou desativar** regra de catálogo — só criar a própria
  efêmera. Editar catálogo é do Admin, por definição do RF-013.

---

# Fatia 5 — Padrão de revisão da casa (RF-051)

> Implementada e verificada em 2026-07-28. Migração `92194d4c9291`.
> Requisito e decisões de produto originais: [v1.7](REQUISITOS-v1.7.md) §2.

## 22. O nível que faltava

A fatia 1 tirou as regras do código **para o cliente** e deixou a casa para trás. Como
`cliente_id` era `NOT NULL`, não havia como cadastrar uma regra da **Revvo** válida para
todos os clientes — o que a casa considera boa revisão continuava escrito dentro do
system prompt, em Python. Mesmo problema que a §1 descreveu, um nível acima.

A precedência passa a ter quatro degraus resolvidos no banco:

| Nível | `cliente_id` | `projeto_id` | `revisao_id` | Quem cria |
|---|---|---|---|---|
| 0 — **padrão da casa** | **nulo** | nulo | nulo | Admin |
| 1 — cliente | preenchido | nulo | nulo | Admin |
| 2 — projeto | preenchido | preenchido | nulo | Admin |
| 3 — efêmera da revisão | preenchido | nulo | **preenchido** | DI, DG, Equipe |

A casa é o nível **menos** específico de propósito: o cliente conhece o próprio
vocabulário melhor que a Revvo.

## 23. A exceção: regra não-negociável

Há uma classe em que o padrão inverso é o certo — inclusividade, acessibilidade e
conformidade não deveriam ser desligadas por uma regra de projeto. A marca
`nao_negociavel` cobre isso, com **duas** consequências, e a segunda importa tanto quanto
a primeira:

1. a regra da casa **vence** a mais específica;
2. o conflito é **registrado**, não decidido em silêncio.

O item 2 é o mesmo princípio da §2: quando a precedência resolve sozinha, nada quebra —
não há exception nem log vermelho, só um apontamento errado no curso do cliente.

**Onde o conflito aparece:** ele viaja **dentro do dicionário da regra vencedora**, na
chave `conflito`, em vez de sair por um segundo valor de retorno. Assim cai sozinho no
`regras_snapshot` (RF-041) e fica auditável depois — *"por que a regra do projeto não
valeu nesta revisão?"* passa a ter resposta gravada, não apenas uma linha de log que
alguém talvez tenha guardado. Chaves extras não afetam o prompt, que lê somente
`tipo`/`termo`/`recomendacao`/`severidade`.

`nao_negociavel` em regra de cliente ou projeto é recusado com **422**: ali o campo não
teria efeito nenhum, e aceitar em silêncio faria o usuário acreditar que protegeu algo que
segue sobreponível.

## 24. O índice por expressão, e por que ele foi preciso

Regras da casa se distinguem pelo `termo` — não há cliente nem projeto para compor a
chave —, então bastou mais um índice parcial (`uq_regra_casa_termo`).

Critérios são diferentes: existe **no máximo um** registro da casa, e "no máximo um" não
se expressa com índice sobre coluna. A solução é um índice único sobre a **expressão**
`(cliente_id IS NULL)` — constante para as linhas cobertas pelo filtro, portanto só
admite uma delas. Funciona em SQLite (3.9+) e Postgres.

Também foi preciso acrescentar `cliente_id IS NOT NULL` aos predicados de
`uq_regra_cliente_termo` e `uq_criterio_cliente`: sem isso eles cobriam as linhas da casa
sem deduplicá-las (`NULL ≠ NULL` outra vez).

## 25. Três armadilhas de migração encontradas em execução

Nenhuma apareceu em revisão de código — só ao rodar. Todas as três abortaram de forma
limpa (transação atômica, versão do Alembic intacta, **zero perda de dado**):

| # | Erro | Causa | Correção |
|---|---|---|---|
| 1 | `nao_negociavel` NOT NULL falharia | Coluna obrigatória em tabela **com linhas** | `server_default='0'` |
| 2 | `KeyError: '(cliente_id IS NULL)'` | `batch_alter_table` recria a tabela no SQLite e mapeia índices **por nome de coluna**; expressão não é coluna | Criar o índice **fora** do bloco batch, com `op.create_index` — não precisa de batch |
| 3 | `table _alembic_tmp_criterios_qualidade already exists` | Resíduo deixado pela tentativa anterior que falhou no meio do batch | Conferir que a temporária estava **vazia** e removê-la antes de repetir |

Somadas às duas da fatia 3 (predicado de índice invisível ao autogenerate; FK sem nome em
batch), são **cinco armadilhas de migração** neste P1.5. O padrão comum: *o `--autogenerate`
acerta colunas e erra tudo o que é predicado, expressão ou nome de constraint.* Vale ler a
migração gerada antes de aplicar, sempre.

## 26. Verificação da fatia 5

`scripts/testar_regras.py` subiu de 45 para **59 verificações**. As novas:

| # | O que cobre |
|---|---|
| 13 | Regra da casa alcança cliente sem regra própria; regra de cliente vence a da casa (caso comum) |
| 14 | Não-negociável vence a do cliente **e** registra o conflito, com o que foi ignorado e de que nível veio; conflito chega ao snapshot |
| 15 | DI não cadastra padrão da casa (403); `nao_negociavel` fora da casa (422); termo repetido na casa (409) |
| 16 | Critério da casa alcança cliente sem critério; cliente sobrepõe o tom e **herda** o público-alvo da casa |

Migração `92194d4c9291`, aplicada com backup: **30 revisões, 348 apontamentos, 96 logs
preservados**, e os 7 predicados de índice conferidos no banco depois.

## 27. O que a fatia 5 deliberadamente não faz

**Não moveu o conteúdo do system prompt para a tabela.** É tentador aproveitar o nível novo
e migrar tom, instruções gerais e critérios da casa do código para o banco de uma vez —
a [v1.7](REQUISITOS-v1.7.md) §2.3 registra por que não, e a §6 deste documento dá o motivo
de fundo: qualquer alteração de byte no prompt invalida a comparabilidade de todo o
histórico de medição. A ordem segura é a mesma da fatia 1 — mover **sem alterar conteúdo**,
travar por teste byte a byte, e só então editar, com medição antes e depois.

Continuam de fora: UI de cadastro (P1.6) e versionamento do catálogo (§3).

---

# Fatia 4 — Guia de estilo e regras candidatas (RF-011)

> Implementada e verificada em 2026-07-28. Migração `642b7b3b40fb`.
> **Fecha o P1.5.**

## 28. O fluxo tem três passos, e o terceiro não é burocracia

```
1. Admin envia o guia (PDF/DOCX/XLSX/CSV)  ->  GuiaEstilo
2. a IA lê o guia e PROPÕE regras          ->  RegraCandidata (Pendente)
3. uma pessoa aprova ou rejeita cada uma   ->  RegraEstilo
```

Guia de estilo de cliente é prosa escrita para humanos: cheia de exemplo,
ressalva e "salvo quando". Extrair regra dali é **interpretação**, e interpretação de IA
erra. O ponto decisivo é o custo do erro: uma regra errada no catálogo **não falha
ruidosamente** — ela passa a mandar a revisão corrigir o curso do cliente para o lado
errado, em toda revisão futura, até alguém notar.

Por isso o passo 3 existe, e por isso ele é obrigatório: **nada vira regra sem decisão
humana.**

## 29. Decisão: tabela separada, não `is_active=False`

Reaproveitar `RegraEstilo` com `is_active=False` para guardar candidatas foi descartado.
"Inativa" já significa **"regra que alguém revisou e desligou"**. Misturar isso com
**"saída de IA que ninguém leu ainda"** apaga a distinção que mais importa na tela de
administração — e convida a aprovar em massa o que nunca foi lido.

## 30. Decisão: cada candidata guarda o trecho literal do guia

`RegraCandidata.trecho_origem` armazena a citação **literal** do guia que sustenta a
proposta, e o prompt exige explicitamente que a IA copie sem parafrasear.

Sem esse campo, aprovar seria confiar na palavra da IA sem poder conferir — revisão
humana só no nome. Com ele, quem aprova compara a regra proposta com o que o documento
realmente diz.

## 31. Decisão: quatro formatos, zero dependência nova

| Formato | Como é lido | Custo de dependência |
|---|---|---|
| **PDF** | Vai **inteiro** para a Claude como bloco `document` — a API lê PDF nativamente | nenhum |
| **DOCX** | Reusa o extrator OOXML que o P5.2 já construiu | nenhum |
| **XLSX** | `openpyxl`, já no `requirements.txt` por causa da exportação do XLSX | nenhum |
| **CSV** | Biblioteca padrão, com detecção automática de separador | nenhum |

O PDF é o caso interessante: em vez de instalar um leitor de PDF e mandar texto achatado
(perdendo tabelas e estrutura, que é justamente onde guias põem as listas de termos),
mandamos o arquivo como está e deixamos a leitura com o modelo.

Dois tetos protegem o custo: **200 mil caracteres** de texto e **25 MB** de PDF. Um guia
real tem dezenas de páginas; algo muito maior é quase sempre outro documento enviado por
engano, e mandar tudo seria pagar caro para descobrir.

Detalhe do XLSX que não é acidental: as células de uma linha são unidas por `" | "`. Guia
em planilha costuma ser *coluna do termo proibido* + *coluna do substituto* — preservar a
linha inteira mantém essa relação visível para a IA.

## 32. Aprovação passa pela mesma porta do RF-013

`aprovar_candidata()` não escreve na tabela de regras: chama a `criar_regra()` da fatia 3.
Consequência útil — a aprovação herda **toda** a validação já existente, inclusive a de
termo duplicado. Se o catálogo já tem aquele termo, a aprovação falha com **409** em vez
de criar uma segunda regra concorrente para o mesmo termo.

A regra nasce no escopo do **guia** (cliente/projeto de onde ele veio), não num escopo
informado à parte que poderia divergir.

Candidata rejeitada **não é apagada**: saber que a IA propôs algo e que uma pessoa disse
não evita reprocessar o mesmo guia esperando resultado diferente, e mostra onde a extração
erra.

## 33. Falha de IA não deixa o guia preso

Se a chamada falhar, o guia vai para `Falha` com o motivo gravado — não fica em
`Processando` para sempre. É a mesma lição do achado P0.5, quando um `Ctrl+C` no worker
deixou uma revisão presa em "Revisando IA" indefinidamente.

## 34. Verificação: a extração inteira roda a custo zero

`scripts/testar_guias.py` — **32 verificações**, na CI. `extrair_candidatas()` recebe o
cliente da Anthropic **por parâmetro**, e o teste injeta um dublê que devolve uma resposta
fabricada no formato real. O caminho todo é exercitado — montagem do conteúdo, leitura dos
quatro formatos, parsing, gravação, aprovação, rejeição — e a única coisa que não acontece
é a cobrança.

| # | O que cobre |
|---|---|
| 1 | Detecção de formato; `.txt` recusado com 422 |
| 2 | DOCX/XLSX/CSV lidos de verdade (relação entre colunas, aba, separador `;`, BOM do Excel) |
| 3 | Candidatas nascem **Pendentes**; proposta com termo vazio é descartada; **nenhuma `RegraEstilo` é criada**; o texto do guia chega ao prompt |
| 4 | Aprovar cria a regra no escopo do guia e liga candidata ↔ regra |
| 5 | Rejeitar não cria regra e mantém o registro |
| 6 | DI não aprova nem rejeita (403); termo já existente (409); decidir duas vezes (409); inexistente (404) |
| 7 | Falha de IA → `Falha` com motivo, não `Processando` eterno; arquivo sem texto → 422 |

Migração `642b7b3b40fb`, puramente aditiva (duas tabelas novas, nenhuma coluna existente
tocada), aplicada com backup: **30 revisões, 348 apontamentos, 96 logs preservados**.

## 35. O que a fatia 4 não faz

- **Sem endpoint de upload e sem UI.** O serviço está pronto; o `POST` e a tela vêm no
  P1.6, como nas outras fatias.
- **Não roda a extração em background.** Hoje é chamada síncrona; para guia grande, o
  natural é virar tarefa Celery como a revisão — mas isso só importa quando houver tela.
- **Não extrai critérios de qualidade** (tom, público-alvo) do guia — só regras
  estruturadas. O guia costuma trazer os dois, e isso fica registrado como extensão
  natural.
- **Não deduplica candidatas entre guias.** Reenviar o mesmo guia gera candidatas novas;
  a colisão só aparece na aprovação, como 409.
