# Adendo v3.7 — Versionamento do system prompt (PRO-1)

> Data: **2026-08-12**
> Origem: pedido do responsável — *"Implemente um sistema de versionamento do prompt
> linguístico"*, com o v1 preservado, um v2 novo, seleção explícita, gravação na revisão e
> rollback possível. Precedido pelo congelamento da
> [baseline do v1](../tecnico/BASELINE-PROMPT-V1.md).
> Nada de schema, modelo, filtro, deduplicação ou agrupamento foi tocado.

## 1. Por que versionar, e não editar

Mexer no prompt é a mudança de maior alcance que este sistema aceita: afeta toda revisão
futura e **não tem como ser desfeita depois do fato** — a revisão já rodou, o cliente já
recebeu o relatório. Era por isso que o prompt estava intocado desde o P1.5, e por isso
todo adendo desde a v3.3 registrava *"o system prompt NÃO foi tocado"*.

O que destravou a mudança não foi coragem: foi o **gabarito de regressão** (v3.5/MED-4) e a
**baseline congelada** — agora existe contra o que comparar. E o que a v3.6 acrescentou é o
limite do método: o mesmo prompt variou **8,7 pontos de recall entre duas rodadas** separadas
por 35 minutos, então *"o v2 pareceu melhor"* não é evidência de nada.

## 2. O que foi construído

**`app/services/prompts.py`** — o texto saiu de dentro de `tasks._montar_system_prompt` e
passou a viver num módulo próprio, com duas versões:

| | v1 | v2 |
|---|---|---|
| origem | o prompt histórico, **byte a byte** desde o P1.5 | v1 + dois blocos novos |
| tamanho (com as 4 regras do mock) | 3.548 chars | 5.013 chars (+1.465) |
| sha256 congelado | `8b45986c7737b7d90bad57c42ed7af514bd59dd253c54c54bcfb004f95e8fa24` | `023d1c9800297eccbb069134b744d041dc9805305d7143ec2f9c7126f6d1bdfc` |
| situação | **padrão** | disponível, escolhido explicitamente |

**A formatação não mudou de lugar.** `tasks._montar_system_prompt` continua montando as
regras, as categorias e os critérios, e passa os blocos prontos para `prompts.montar`. Foi
o que permitiu preservar o v1 byte a byte sem mover mais nada — o hash confirma.

### O que o v2 acrescenta

Dois blocos, e nada mais:

1. **item 4, verificação silenciosa por fragmento** — as treze categorias que o responsável
   listou (concordância verbal e nominal, regência verbal e nominal, uso **e ausência** de
   artigos, singular/plural, pronomes, crase, tempos e modos, pontuação, ortografia com
   hifenização e **prefixação**, terminologia, clareza e ambiguidade);
2. **o núcleo de instrução** — revisão completa e independente antes de decidir; apontamento
   só com evidência textual suficiente; `trecho_original` como o **menor** trecho que permita
   localizar e compreender; a lista explícita do que **não** é erro (nome próprio, marca,
   sigla, identificador técnico, caminho, classe CSS, chave de objeto, estrangeirismo
   correto, tom deliberado, preferência sem regra cadastrada); `objetivo=true` só com
   correção inequívoca; fragmento correto não gera apontamento.

Mais uma linha final que o pedido exigia e que protege o schema: a verificação do item 4 é
**silenciosa**, e a resposta não devolve nada além dos apontamentos no formato estruturado.
Pedir raciocínio na resposta mudaria schema e custo de saída na mesma rodada — e a v3.6
mostrou o que duas variáveis juntas fazem com um resultado.

**Por que aquelas três famílias aparecem nomeadas:** artigo, construção sintática e
prefixação deram **zero nas três revisões medidas** (#46 Gemini, #49 e #53), insensíveis a
provedor e a ruído. São o alvo declarado do v2, e o gabarito as nomeia caso a caso. Se o v2
não mexer nelas, ele não serviu para o que foi criado.

**Acentuação:** o v1 é escrito sem acentos e o v2 segue o mesmo padrão. O texto do núcleo
foi **transliterado, não reescrito** — mesma instrução, palavra por palavra, sem os
diacríticos.

## 3. Seleção, gravação e rollback

| Requisito | Como ficou |
|---|---|
| selecionar explicitamente | `IA_PROMPT_VERSAO` (`v1` ou `v2`), **lida a cada tarefa** — trocar não exige reiniciar o worker |
| gravar na revisão | coluna **`revisoes_scorm.prompt_versao`** (migração `b53507dd5827`), resolvida e gravada **antes da primeira chamada** |
| rollback | trocar uma palavra na configuração. O v1 continua no código e continua sendo o padrão |
| comparação | `prompt_versao` + `ia_provedor` + `ia_modelo` congelam as três variáveis de cada revisão |

**A resolução acontece no worker, não dentro de `_revisar_fragmentos`** — e a gravação vem
antes da IA de propósito: se a chamada falhar, a revisão ainda registra com qual prompt
tentou. A pergunta *"com qual prompt isto rodou?"* é justamente a que se faz quando o
resultado surpreende.

**Versão inexistente é recusada, não corrigida em silêncio.** `IA_PROMPT_VERSAO=v9` **falha
a revisão** com a causa, e nenhuma chamada paga é feita. A assimetria é a mesma do MOD-1:
ausência de configuração é estado legítimo (cai no v1); valor errado é engano que precisa
aparecer. Cair no v1 faria alguém medir o "v9" e concluir que ele não muda nada.

**Nulo em `prompt_versao` = revisão anterior ao versionamento**, e é a verdade sobre as 54
primeiras: quando rodaram, havia um prompt e nenhum registro dele. Sem preenchimento
retroativo — escrever `v1` nelas afirmaria um dado que ninguém gravou, a mesma decisão do
`escopo_json` e da coluna `erro`.

## 4. A trava do prompt deixou de ser relativa

O `testar_regras` §6 comparava `_montar_system_prompt(banco)` com
`_montar_system_prompt(mock)`: provava que as duas **origens de regra** produzem o mesmo
texto, e **não** que o texto é o de sempre. Editar o corpo do prompt mudava os dois lados
juntos e a verificação continuava verde — a leitura de 2026-08-11 já havia registrado que a
frase *"travado byte a byte na CI"* descrevia uma trava mais forte do que a existente.

Agora a §6b trava **sha256 absoluto de cada versão**, separadamente, mais:

- o padrão continua sendo o v1 (promover o v2 não pode acontecer por efeito colateral);
- sem configuração explícita, quem sai é o v1;
- `v2`, `V2 ` (caixa e espaço) selecionam o v2; vazio e ausente caem no v1; `v3` levanta;
- o v2 contém os oito marcadores do que ele foi criado para conter, e **nada disso vazou
  para o v1**.

E a `§7 do testar_e2e` fecha o que nenhum teste de peça alcança: com `IA_PROMPT_VERSAO=v1`
e depois `=v2`, o dublê guarda o system prompt e o teste compara **o que chegou** com o que
`prompts.montar` produz, byte a byte; a revisão grava a versão; e a versão inválida derruba
a revisão sem gastar chamada.

## 5. Contagens

| Script | Antes | Depois |
|---|---|---|
| `testar_regras` | 59 | **80** |
| `testar_e2e` | 95 | **107** |
| `testar_ia` | 152 | 152 (schema intocado — é o que se queria) |
| `testar_gabarito` | 82 | 82 |

`verificar_env` acusou a variável nova como *"botão invisível"* antes de ela ser
documentada, e o `.env.example` ganhou a chave com o que foi medido.

## 6. O que NÃO foi feito, e por quê

- **o v2 não rodou com IA real.** Ele existe, está selecionável e travado por teste; a
  medição é a rodada seguinte, e ela precisa de v1 e v2 **na mesma rodada, com repetição** —
  senão o resultado cai dentro dos 8,7 pontos de ruído de rodada;
- **o padrão não mudou.** Promover o v2 exige o número, não a expectativa;
- **nada de UI.** Escolher a versão é hoje configuração de ambiente. Levar para a tela do
  CFG-1 é trabalho de outra rodada, e só vale depois de haver uma versão vencedora;
- **schema, modelo, filtros, deduplicação e agrupamento intocados** — a exigência do pedido,
  e também a condição para a comparação significar algo.
