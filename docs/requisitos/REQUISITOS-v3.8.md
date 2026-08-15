# Adendo v3.8 — A política de aplicação deixou de confiar na IA (APL-1)

> Data: **2026-08-14**
> Origem: pedido do responsável (Etapa 7) — *"Audite e fortaleça a política local que
> decide quais sugestões podem ser aplicadas no arquivo final. Não confie somente no campo
> objetivo devolvido pela IA."*
> Custo de IA: **zero**. Nenhuma chamada paga.

## 1. O furo, medido antes de escrever qualquer linha

A barreira de aplicação olhava quatro coisas: o campo `objetivo` **que a própria IA
devolve**, escopo visual, JavaScript de lógica e ausência de âncora.

`CATEGORIAS_OBJETIVAS` existia em `models.py` desde a v1.1 — e **nunca era consultada na
decisão de aplicar**. Servia só para escolher a aba da tela.

Medido no banco de produção, 2.230 apontamentos:

| | |
|---|---|
| de categoria **editorial** (Clareza, Tom, Fluidez, Coerência, Repetição, Sintaxe, Qualidade Instrucional) | **1.332** |
| destes, com `objetivo=true` marcado pela IA | **65** |
| que passavam **todas** as barreiras e seriam gravados no pacote | **52** |

Três dos 52, literais:

```
[Qualidade Instrucional] "Here are some useful links and documents:"
                      -> "Aqui estão alguns links e documentos úteis:"
[Coerencia] "o PDD acompanha o ativo baixado…"  ->  "a PDD acompanha…"
[Sintaxe]   "ou ainda tentado calcular"          ->  "ou ainda tenha tentado calcular"
```

Uma frase inteira traduzida do inglês e trocas de gênero de sigla — **escritas
automaticamente no pacote do cliente**, com aprovação em massa, porque o modelo marcou um
booleano.

**A regra que fica:** um campo preenchido pelo modelo não pode ser a única autorização para
escrever no arquivo de outra pessoa. O `objetivo` continua valendo como sinal; deixou de
valer como permissão.

## 2. Três níveis, e por que não dois

`auto_aplicavel` respondia sim/não. É pouco: a diferença entre *"pode ir junto com 300
outros num clique"* e *"pode ir, mas alguém tem de olhar este aqui"* é onde o risco mora — e
o MED-2 já mediu o tamanho disso: a revisão #33 tem **210 apontamentos aceitos e 4 registros
de auditoria de triagem**, ou seja, 210 decisões que saíram de ~4 cliques em ação em massa.

| Nível | O que significa |
|---|---|
| `apenas_sugestao` | **nunca** é escrito, mesmo aprovado, mesmo com `objetivo=true` |
| `individual` | só vai ao pacote com aprovação **daquele item**, um a um |
| `em_massa` | pode ser aprovado em lote e aplicado |

## 3. A matriz

Em ordem de precedência. As barreiras absolutas vêm primeiro, porque a explicação útil para
quem lê é a primeira razão do não — a âncora seria uma segunda razão para o mesmo não.

| Origem | Categoria / condição | Nível | Por quê |
|---|---|---|---|
| qualquer | escopo **Visual** | `apenas_sugestao` | layout é código |
| qualquer | **JavaScript** (`js`, `js:codigo`, `js:chave`) | `apenas_sugestao` | reescrever quebra a lógica do curso |
| qualquer | **sem âncora** | `apenas_sugestao` | não se sabe qual ocorrência corrigir |
| integridade (P6.2) | qualquer | `apenas_sugestao` | o conserto é no arquivo que falta, não no texto |
| marca (RF-050) | qualquer | `apenas_sugestao` | cor exige CSS |
| vocabulário (ORT-2) | Ortografia | `apenas_sugestao` | aponta **sem propor substituto** — `suggest()` está fora do sistema por decisão |
| qualquer | **sem sugestão** | `apenas_sugestao` | não há o que gravar no lugar |
| edição humana | qualquer | `individual` | quem escreveu foi uma pessoa; exige âncora válida |
| qualquer | **editorial** (Clareza, Tom, Fluidez, Coerência, Repetição, Sintaxe, Qualidade Instrucional) | `apenas_sugestao` | **nunca automática, mesmo com `objetivo=true`** |
| qualquer | `objetivo=false` | `apenas_sugestao` | a própria IA marcou como subjetiva |
| qualquer | portador **não catalogado** | `individual` | pode ir, com aprovação item a item |
| **ORT-1** | Ortografia (regra do Acordo) | `em_massa` | lista fechada, resposta única, auditável |
| IA | **Regra do Cliente com substituto explícito** | `em_massa` | o cliente definiu o termo e a troca |
| IA | Ortografia · Gramática · Pontuação · Terminologia | `individual` | objetiva por categoria, mas produzida por julgamento do modelo |

## 4. Efeito medido sobre o banco real

| | antes | depois |
|---|---|---|
| editoriais com `objetivo=true` aplicáveis | **52** | **0** |
| `apenas_sugestao` | — | 1.596 |
| `individual` | — | 514 |
| `em_massa` | — | **120** (119 Regra do Cliente com termo cadastrado + 1 do ORT-1) |

A aprovação em massa deixou de alcançar 2.230 apontamentos e passou a alcançar 120 — só
onde existe substituição definida por regra, não por julgamento.

## 5. Duas decisões de desenho

**A origem entra na matriz, e é detectada pelos marcadores que as camadas já escrevem**
(`[Vocabulario]`, `[Integridade]`, a citação da regra do Acordo). Coluna própria seria mais
robusta e fica registrada como pendência; enquanto não existe, **a detecção erra para o lado
seguro**: origem não reconhecida vira `ia`, que é o tratamento mais restritivo entre as
automáticas. Errar na detecção pede mais aprovação humana, nunca libera escrita.

**Citar a regra é o critério do ORT-1.** Uma correção "determinística" que não explica qual
regra aplicou não é tratada como determinística — cai em `individual`. Sem isso, bastaria
categoria `Ortografia` para ganhar aprovação em massa.

## 6. Verificação

`scripts/testar_politica_aplicacao.py`, **79 verificações**, na CI. A maior parte **planta
`objetivo=true` de propósito** e exige que a política recuse assim mesmo — inclusive os dois
casos reais tirados do banco (a frase traduzida e a troca de gênero de sigla).

Validado por **seis mutações**, todas acusadas:

| Mutação | Vermelhas |
|---|---|
| remover a barreira editorial (o furo original) | 11 |
| origem desconhecida virando determinística | 9 |
| edição humana furando barreiras de lugar | 2 |
| portador desconhecido liberado para massa | 2 |
| aceitar sugestão vazia | 4 |
| ORT-1 sem citar a regra ganhando massa | 5 |

**A política está no caminho real**, e isso foi conferido em vez de suposto:
`POST /revisoes/{id}/aplicar` → `pacote.separar_aprovados` (linha 409) → `auto_aplicavel` →
`politica_aplicacao.avaliar`. Não é código sem consumidor — a família do FEAT-13 e do
`GET /revisoes` que a tela nunca chamava.

Nenhum teste existente precisou mudar: `testar_aplicacao` (89), `testar_edicao` (24),
`testar_ortografia` (88), `testar_dicionario` (84), `testar_e2e` (107), `testar_cobertura`
(40) e `testar_rotas` (49) seguem verdes. A política nova é compatível com tudo que já era
esperado — ela só fecha o que ninguém havia escrito.

## 7. O que fica aberto

- **coluna de origem** em `apontamentos`, para a detecção não depender de texto de
  justificativa;
- **a tela ainda não mostra o nível.** Hoje ela usa `auto_aplicavel` (sim/não) e já se
  beneficia da política; mostrar "exige aprovação individual" e desabilitar a ação em massa
  para esses é a próxima fatia, e é o que fecha o MED-2 na prática;
- **`permite_aprovacao_em_massa` existe no modelo e ainda não tem consumidor** — está
  declarado aqui para não virar capacidade esquecida, que é defeito conhecido deste projeto.
