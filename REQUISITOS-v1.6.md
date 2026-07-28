# Adendo v1.6 — Regras e critérios reais (P1.5, RF-011 a RF-014 e RF-041/042)

> Data: 2026-07-28
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md) a [v1.5](REQUISITOS-v1.5.md)
> Status: **fatia 1 implementada e verificada**; fatias 2 a 4 em construção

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
- **Não tem critérios de qualidade** em texto livre — tom, público-alvo, exemplos
  bom/ruim, categorias ativáveis. É o RF-041/042, fatia 2.
- **Não distingue regra do Admin (persistente) da regra do DI (só nesta revisão).**
  É o RF-013, fatia 3.
- **Não versiona o catálogo** — ver a decisão da seção 3.
