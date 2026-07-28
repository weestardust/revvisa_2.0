# Adendo v1.4 — Aprovação, aplicação de ajustes e pacote revisado (RF-035, RF-043)

> Data: 2026-07-27
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md), [v1.2](REQUISITOS-v1.2.md), [v1.3](REQUISITOS-v1.3.md)
> Status: **implementado e medido**

Este adendo registra as decisões tomadas ao construir o RF-035 — o Must que
separa "o sistema aponta erros" de "o sistema entrega o curso corrigido".

---

## 1. A medição que mudou o plano

O backlog registrava que **P1.2 (ancoragem por nó) era pré-requisito de
P1.1 (aplicar ajustes)**, com o argumento de que `get_text()` achata a página
e por isso nenhum ajuste seria localizável. O argumento estava certo, mas a
conclusão de prioridade estava errada — e isso só apareceu ao medir.

Radiografia do pacote real do cliente (43 MB, 868 fragmentos):

| Origem do texto | Fragmentos | % | Situação da ancoragem |
|---|---:|---:|---|
| Strings de JavaScript (`config.js`) | 803 | 92,5% | posição já calculada, e **descartada** |
| Atributos (`alt`, `title`, `aria-label`) | 52 | 6,0% | valor é o atributo inteiro; nunca houve problema |
| Texto de HTML achatado | **13** | **1,5%** | o caso difícil |

A reescrita caríssima bloqueava **1,5%** do pacote. O trabalho barato — parar
de descartar os deslocamentos do JS e guardar o caminho JSON inteiro —
desbloqueava 98,5%.

**Decisão:** construir a aplicação primeiro, e resolver o HTML no mesmo passo,
já que o extrator seria tocado de todo modo. Resultado medido depois de
implementar: **100% dos 868 fragmentos com âncora, e 100% delas resolvendo
byte a byte no arquivo de origem.**

---

## 2. Como a âncora funciona

A âncora é gravada na extração e responde "onde exatamente este texto vive".
Sem ela, corrigir seria buscar-e-substituir pelo texto — que troca a ocorrência
errada, ou todas, num arquivo onde o mesmo trecho aparece 30 vezes.

Três formatos, cada um exato para a sua origem:

| Tipo | Guarda | Usado em |
|---|---|---|
| `span` | intervalo bruto `(início, fim)` no texto do arquivo | JS, HTML, atributos |
| `json` | caminho na estrutura (`slides[3].children[0].texto`) | arquivos `.json` |
| `json_js` | intervalo da string no `.js` **+** caminho dentro dela | Articulate Storyline |

A estratégia principal é **substituição de trecho bruto**: troca-se apenas o
intervalo, e o resto do arquivo fica byte a byte idêntico. Isso evita
reformatar um arquivo inteiro — que produziria um diff ilegível e poderia
quebrar ferramentas sensíveis ao formato.

### 2.1 Coluna separada, e por quê

`tipo_elemento` (64 caracteres) já guardava o caminho JSON, mas **truncado**.
Inofensivo no relatório, fatal para escrever: um caminho profundo do Storyline
passa de 64 caracteres, e truncado aponta para o lugar errado. A âncora ganhou
coluna própria (`apontamentos.ancora`, texto livre).

### 2.2 Estreitamento

A IA raramente aponta o fragmento inteiro: devolve a palavra errada
(`Certifcação`), não o parágrafo onde ela está. A âncora bruta cobre o
parágrafo — escrever ali substituiria o parágrafo todo pela palavra.

A âncora é então **estreitada** ao trecho exato. Se o trecho aparece **mais de
uma vez** dentro do fragmento, a âncora é recusada: não há como saber qual
ocorrência a IA quis apontar, e escolher uma seria adivinhar.

---

## 3. O que o sistema se recusa a escrever

`Apontamento.auto_aplicavel` concentra todas as condições. Um ajuste só é
escrito se **todas** valerem:

1. está **Aceito** na triagem — decisão humana explícita (fluxo invertido da v1.3);
2. é **objetivo** (ortografia, gramática, termo proibido — não estilo);
3. **não é visual** — layout exige mexer em CSS, que é código (v1.2 §5);
4. **não é `js:codigo` nem `js:chave`** — reescrever quebraria a lógica do curso;
5. **tem âncora** utilizável.

### 3.1 Recusar em silêncio é o pior resultado possível

Cada recusa é registrada em `AjusteAplicado` **com o motivo**, exposto na tela
e na API (`motivo_nao_aplicavel`). A razão é prática: o revisor aprova 40
ajustes, recebe um pacote com 37 e precisa saber **quais 3 faltaram e por quê**
para corrigir à mão. Sem isso, ele descobriria no LMS — ou nunca.

Um defeito encontrado no próprio teste: a primeira versão filtrava os
apontamentos sem âncora *antes* de contabilizá-los, e eles simplesmente
desapareciam do resumo. Corrigido.

### 3.2 Conflito entre ajustes aprovados

Acontece e por bom motivo: a IA aponta "troque `Proximo` por `Avançar`" e
também "reescreva esta frase inteira", e o revisor aprova os dois. São
instruções incompatíveis.

O sistema detecta a sobreposição, aplica o primeiro e recusa o outro com a
mensagem *"outro ajuste aprovado altera o mesmo trecho deste arquivo; escolha
um dos dois e rejeite o outro"*. Antes dessa detecção o revisor recebia
`Conteudo divergente em 118:198` — tecnicamente verdadeiro e praticamente
inútil, além de parecer defeito do sistema quando é conflito entre duas
decisões dele próprio.

---

## 4. Validação: um SCORM corrompido é pior que nenhum pacote

O risco real não é a função faltar; é entregar um pacote que não abre no LMS
do cliente. Barreiras, em ordem:

| # | Verificação | O que impede |
|---|---|---|
| 1 | o intervalo ancorado ainda contém **exatamente** o trecho apontado | escrever no lugar errado |
| 2 | recusa de trecho que contém barra invertida (escape) | corromper texto ao reinterpretar escape |
| 3 | leitura precisa **reproduzir os bytes originais** | gravar `U+FFFD` no lugar de byte inválido |
| 4 | `.json` reparseia | JSON inválido |
| 5 | HTML: **contagem e sequência de tags idênticas** | ajuste que escapou e reescreveu marcação |
| 6 | `.zip` reabre, `testzip()` limpo | pacote corrompido |
| 7 | `imsmanifest.xml` presente **e** XML válido | pacote que o LMS não reconhece |

Se a validação de um arquivo reprova, **nenhum** ajuste daquele arquivo entra —
não sabemos qual deles quebrou a estrutura, e gravar "os outros" seria apostar.
Se o `.zip` reprova, o download **não é oferecido**.

**JavaScript não tem validador**, porque não há parser de JS aqui. A segurança
vem das barreiras 1, 2 e 3 mais o escape do texto novo, e é exatamente por
isso que `js:codigo` e `js:chave` seguem bloqueados.

### 4.1 A saída é sempre ZIP

Mesmo quando a entrada era TAR (caso já observado em pacote real, que o sistema
corretamente recusou). O LMS espera ZIP.

### 4.2 O original nunca é tocado

São dois arquivos distintos em disco. Uma aplicação ruim não pode destruir a
entrada.

---

## 5. Migrações de esquema (P0.2) — entrou por necessidade

O RF-035 acrescenta colunas a tabelas **com dados dentro**. `create_all()` sabe
criar tabela que falta; não sabe acrescentar coluna. A única alternativa sem
Alembic seria apagar o banco.

A adoção foi feita sem perder dados, em duas revisões:

- `651a7cf673b5` — retrato do esquema **anterior** ao RF-035;
- `92f97cfd3a31` — o delta: `apontamentos.ancora`, os três campos de pacote em
  `revisoes_scorm`, e a tabela `ajustes_aplicados`.

O banco existente foi marcado (`stamp`) na primeira e migrado para a segunda.
**Preservados: 19 revisões, 297 apontamentos, 18 registros de auditoria.**

Detalhes que fogem do template padrão: a URL vem do ambiente (não do
`alembic.ini`, que ficaria com credencial no repositório) e
`render_as_batch=True` no SQLite, que não implementa `ALTER TABLE` completo.

`scripts/verificar.py` passa a avisar quando o banco está atrás — sem isso o
sintoma seria um `no such column: ancora` no meio de outra operação.

---

## 6. Endpoints

| Método | Rota | Papel |
|---|---|---|
| `POST` | `/api/v1/revisoes/{id}/aplicar` | enfileira a geração; **422** com explicação se nada é aplicável |
| `GET` | `/api/v1/revisoes/{id}/pacote` | baixa o `.zip` revisado; **404** se ainda não gerado |

O `422` é verificado **antes** de enfileirar, para o usuário receber a
explicação no momento em que clicou — e não descobrir depois que a tarefa não
produziu nada.

A geração e o download são auditados **separadamente** (`pacote.gerar`,
`pacote.baixar`): quem gera e quem publica no LMS podem ser pessoas diferentes,
e o pacote é o artefato que chega ao cliente.

---

## 7. Retenção

O pacote revisado é conteúdo do cliente e segue as mesmas políticas
(`scripts/limpeza.py`): removido junto com o `.zip` original quando a revisão
falha (24 h) ou quando o relatório expira (30 dias, RNF-009). As pastas de
trabalho `aplicar_*` entram na varredura de pastas órfãs (RNF-006).

---

## 8. Tela de aprovação: abas e ação em massa (v1.3 §2)

Depois de o RF-035 funcionar, o gargalo deixou de ser técnico. O sistema sabia
gerar o pacote, mas aprovar centenas de apontamentos um clique por vez
consumiria mais tempo do que a revisão manual que ele deveria substituir — e a
meta do projeto é **reduzir 50% do tempo de revisão**.

### 8.1 As abas separam por tipo de decisão, não por categoria

Essa é a escolha que torna a ação em massa segura: "aceitar todos" é defensável
numa aba de correções inequívocas e indefensável numa aba de julgamento de
redação.

| Aba | O que reúne | Decisão |
|---|---|---|
| **Objetiva** | ortografia, gramática, pontuação, terminologia, regra do cliente | há resposta certa; revisar é conferir |
| **Qualidade** | clareza, coerência, tom, fluidez, repetição, sintaxe | exige ler o contexto e concordar |
| **Interface** | escopo Interface | domínio do DG (RF-040a), não do DI |
| **Visual** | escopo Visual | fase 2 (v1.2); nunca auto-aplicável |

`Regra do Cliente` fica na aba **Objetiva** de propósito: é substituição de termo
com resposta definida ("o botão se chama Avançar"), não questão de estilo — e na
prática são os apontamentos de maior valor.

**O escopo tem precedência sobre a categoria**, porque define de *quem* é a
decisão: um erro de ortografia num rótulo de botão é assunto do DG.

### 8.2 Medição sobre dados reais

Distribuição dos **318 apontamentos** já gravados no banco, de revisões pagas:

| Aba | Apontamentos | % |
|---|---:|---:|
| Qualidade | 171 | 53,8% |
| **Objetiva** | **144** | **45,3%** |
| Interface | 3 | 0,9% |

**45% da triagem virou um clique.** As 39 combinações escopo × categoria foram
verificadas e todas resolvem.

O `Regra do Cliente` aparece nas duas abas — 30 na Objetiva (escopo Texto) e 3 na
Interface (escopo Interface) — exatamente como a regra de precedência prevê.

### 8.3 Decisões de implementação

- **A aba é derivada, não coluna.** É decisão de apresentação sobre dados que já
  existem (`escopo` + `categoria`). Mudar o agrupamento amanhã não deve exigir
  migração nem reprocessar revisão antiga.
- **Calculada no servidor.** Tela e planilha precisam agrupar igual; duas
  implementações divergiriam com o tempo.
- **O rótulo da aba mostra os PENDENTES**, não o total: é o trabalho que resta.
  O total não muda conforme o revisor decide e portanto não informa progresso.
- **`POST /revisoes/{id}/triagem` recebe ids explícitos, não filtros.** Aceitar
  "todos os de severidade alta" deixaria o servidor escolher o conjunto, e o
  revisor assinaria embaixo de algo que talvez não fosse o que ele viu. Teto de
  2.000 ids por chamada.
- **Id de outra revisão é ignorado, não gera erro.** Devolver 404 pelo conjunto
  inteiro faria uma tela levemente dessincronizada perder todo o trabalho; e
  responder 403 confirmaria que aquele id existe (enumeração).
- **Um registro de auditoria por lote**, não por item: 400 linhas idênticas
  afogariam a trilha e esconderiam os eventos que importam.
- **Trocar de aba limpa a seleção.** Manter itens marcados fora da vista faria o
  revisor aplicar em massa sobre o que não está enxergando.
- **Agrupado, a caixa carrega os ids do grupo inteiro.** Sem isso o revisor
  aceitaria uma linha e o pacote corrigiria uma tela de 30.

---

## 9. Diff dos ajustes no XLSX (RF-043)

Segunda aba da planilha, **"Ajustes no pacote"**: arquivo, aplicado (Sim/Não),
texto antes, texto depois, motivo da recusa e data.

Duas decisões:

- **A aba só existe depois de gerar o pacote.** Uma aba vazia sugeriria que nada
  foi aplicado, quando o correto é "ainda não se pediu".
- **Recusados aparecem primeiro.** São a ação pendente do revisor; ordenar pelos
  aplicados enterraria no fim da planilha justamente o que exige trabalho manual.

---

## 10. O que ainda não está feito

| Item | Situação |
|---|---|
| **Reaplicar após rejeição** | gerar de novo funciona, mas o pacote anterior é descartado sem histórico |
| **Aba Visual** | fase 2 (v1.2 RF-044 a RF-047); a aba já existe e aparece sozinha quando houver conteúdo |
| **Observação em massa** | a triagem em lote aceita observação, mas a tela ainda não oferece o campo |

---

## 11. Verificação

`scripts/testar_aplicacao.py` — testa a geração **sem chamar a IA** (custo
zero): fabrica apontamentos sobre fragmentos reais, gera o pacote, reabre o
`.zip` e confere que o texto novo está lá e o antigo não. Exercita também os
casos que **devem** ser recusados: âncora deslocada, trecho divergente e
apontamento sem âncora — recusar corretamente é tão importante quanto aplicar.

Resultados:

| Pacote | Verificações | Tipos de âncora exercitados |
|---|---|---|
| `teste-multi.zip` | 14/14 | HTML |
| pacote real, 43 MB | 16/16 | `js:config`, HTML, `div[aria-label]` — 72 arquivos preservados |

`scripts/testar_fluxo.py` cobre o caminho completo pela API — classificação em
abas, aprovação em massa, geração, download, validação do `.zip`, aba de diff na
planilha e trilha de auditoria: **49/49**.

### 11.1 Endpoints acrescentados neste adendo

| Método | Rota | Papel |
|---|---|---|
| `POST` | `/api/v1/revisoes/{id}/triagem` | aplica a mesma decisão a até 2.000 apontamentos |
| `POST` | `/api/v1/revisoes/{id}/aplicar` | enfileira a geração do pacote |
| `GET` | `/api/v1/revisoes/{id}/pacote` | baixa o `.zip` revisado |
