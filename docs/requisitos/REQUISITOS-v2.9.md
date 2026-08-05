# Requisitos — adendo v2.9

> Data: 2026-08-05 (noite)
> Anterior: [v2.8](REQUISITOS-v2.8.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Rodada curta, nascida de uma frase do responsável:

> *"Saí e voltei e perdi uma revisão. Tem como recuperar revisões pelo menos
> durante um tempo?"*

A resposta medida foi que **nada havia se perdido** — e que a pergunta ainda
assim estava certa, porque o sistema não oferecia nenhuma forma de descobrir
isso. Três defeitos fecharam: o caminho de volta que não existia, a
inicialização que montava metade da tela, e uma rolagem horizontal de 320 px
que a medição não via por semear um nome de arquivo bonito demais.

---

## 1. O que estava realmente perdido: o caminho, não a revisão

Conferido no banco antes de escrever qualquer linha:

| Revisão #44 | |
|---|---|
| Status | `Concluido` |
| Apontamentos | **176**, todos `Pendente` |
| Com print | 175 de 176 |
| Custo de IA | **US$ 1,60** |
| Material original | presente em `C:\revvo-dados\uploads\` |
| Expira em | **2026-09-04** |

A revisão estava íntegra e continuaria íntegra por 30 dias. O que não existia
era **como chegar até ela**: `revisaoAtual` é uma variável em memória do
JavaScript ([app.js:28](../../app/static/app.js#L28)), e fechar a página a zera.

### 1.1 O endpoint existia desde o início

`GET /api/v1/revisoes` é o **RF-022**, está em
[revisoes.py](../../app/api/routers/revisoes.py) desde o começo do projeto, tem
permissão por projeto aplicada e é exercitado pelo `testar_rotas`. **Nenhuma
linha da tela o chamava.**

É a família do **FEAT-13** (`progresso.tocar()` criado sem chamador, achado em
2026-08-04) e do achado da auditoria sobre `AcaoAuditoria.REVISAO_REPROCESSAR`
no enum sem um único uso. A forma da falha é a mesma:

> **Capacidade construída e não ligada não aparece em nenhuma asserção de API.**
> Mil verificações ficam verdes com ela inalcançável, porque cada uma testa a
> peça, e o que falta é a ligação.

Foi por isso que a verificação decisiva desta rodada **lê o JavaScript**, e não
a resposta HTTP — ver §4.

### 1.2 O que a lista precisa dizer

A pergunta de quem chega ao bloco não é *"quais revisões existem?"*. É *"a minha
ainda dá?"*. Então cada linha traz:

- **o prazo** (`data_expiracao`, campo novo na resposta) — "até 04/09", "expira
  hoje", "expirada". Um "sim, dá para recuperar" sem data não responde nada;
- **quantos faltam triar** (`total_pendentes`, campo novo) — distingue as duas
  linhas que de fora parecem idênticas: a revisão já triada e a **interrompida
  no meio da triagem**, que é justamente a que alguém está procurando;
- nome do arquivo, status, projeto, data e total de apontamentos.

Linha expirada **continua aparecendo**, dizendo "expirada". Sumir sem explicação
é o problema que este bloco existe para resolver.

### 1.3 Reabrir não ganhou caminho próprio

`iniciarProcessamento(id, nome)` já consulta o status na hora e, sendo terminal,
para o polling e chama `carregarResultados`. Reabrir é chamá-lo — **zero lógica
nova de montagem de resultados**.

Duplicar aqui daria duas telas de resultado que divergem em silêncio, que é o
mesmo motivo que levou a precedência de regras para `services/regras.py` e que
faz os botões do rodapé **acionarem** os do topo em vez de repetir a lógica.
Efeito colateral bom: revisão ainda **em andamento** reabre no polling, sem
nenhum código a mais.

---

## 2. Segundo defeito: a volta montava metade da tela

Achado por causa do primeiro, e no mesmo caminho.

O sistema tem **duas** entradas: o formulário de login e a volta por token
salvo no `localStorage`. A segunda é exatamente a de quem fecha a página e
volta — o caminho do relato. Ela fazia:

```js
await apiJson('/api/v1/meus-projetos');   // valida o token
irPara('tela-upload');
await carregarProjetos();
```

E **só**. Ficavam de fora, todas as vezes:

| O que não rodava | Consequência visível |
|---|---|
| `montarAbasEntrada()` | as abas Roteiro / Curso publicado / SCORM saíam **vazias**, e o `accept` do campo de arquivo não era definido |
| `carregarCadastro()` | o menu **Cadastro** não aparecia nem para AdminGlobal |
| `carregarPainelCustos()` | painel de consumo ausente |
| `rotulo-usuario` | cabeçalho sem o e-mail de quem está logado |

**Duas inicializações divergem em silêncio.** Quem testa entrando pelo login —
que é o que se faz ao desenvolver — nunca vê o que falta na outra. Agora as duas
chamam `iniciarApp()`, e o e-mail é guardado ao lado do token (`scorm_email`)
porque `el('email').value` está vazio na volta. Não é segredo novo no
`localStorage`: o token, que já estava lá, é o que autentica; o e-mail só
rotula. Sai junto no `sair()`.

---

## 3. Terceiro defeito: o reflow que a medição não via

O `verificar_acessibilidade_navegador` (P0.8, criado em 2026-08-04) mede reflow
em 320 px nas três telas e vinha **verde**. Ao acrescentar a lista de revisões,
a semeadura do banco passou a usar um nome de arquivo **real**:

```
396801_CAIXA_SB_Assessment_RelacionamentoPJATACADO_V02.pptx
```

58 caracteres, **uma única palavra sem espaço** — o formato do que os clientes
mandam de verdade. A tela de **resultados** ficou vermelha na hora: `468 px num
viewport de 320`, causado por `#res-subtitulo`.

**O defeito era anterior à lista** e não tem nada a ver com ela. O que a
escondia era a semeadura: `curso-acessibilidade.zip`, nome curto e amigável que
nenhum cliente manda.

> **Fixture bonito demais mede a tela com o único dado que não a estressa.**
> É a mesma lição do fixture de DOCX do ROB-1 — lá a mutação passou verde porque
> o formato exercitado (PPTX) não continha o caso; aqui o verde vinha do nome do
> arquivo.

### 3.1 A correção exigiu duas classes, e as duas sustentam

`break-words` sozinho **não resolveu**: item de flex nasce com
`min-width:auto` e **recusa encolher** abaixo da largura do próprio conteúdo,
então o navegador nunca chega a tentar quebrar a palavra — ele alarga o item, e
a página inteira vai junto. Precisou de `min-w-0` no contêiner.

Validado por mutação, e o resultado é **diferente** do caso de 2026-08-04: lá o
`truncate` do e-mail no cabeçalho era cosmético e quem sustentava a 1.4.10 era o
`flex-wrap`. Aqui, remover **qualquer uma** das duas deixa a verificação
vermelha. As duas são estruturais, e o comentário no HTML diz isso.

**Nota de método:** o script de mutação desta rodada restaurou pela *primeira*
ocorrência do padrão no arquivo, não pela ocorrência mutada — e injetou as
classes na tela de **login**. Só apareceu ao conferir `git diff` linha a linha
antes do commit. Mutação que não confere o diff de volta deixa resíduo no lugar
errado, e resíduo de CSS não quebra nada visivelmente.

---

## 4. A verificação que pega o defeito de verdade

`testar_e2e.py` §5, **+20 verificações** (68 → 88 no script).

Sobe um PPTX pelo pipeline completo, decide **um** apontamento e deixa os demais
pendentes — o estado de quem foi interrompido no meio da triagem. Depois monta a
tela **só a partir da lista**, sem nenhum id em memória, que é o único caminho
que existe depois de um F5.

O que ela trava:

| Verificação | Por que não é redundante |
|---|---|
| a revisão aparece na lista, com o nome do arquivo | é por ele que a pessoa reconhece qual é a dela |
| `total_pendentes` == esperado | a lista diz quantos faltam, não só o total |
| `total_pendentes` **<** `total_apontamentos` | **prova que o filtro por status filtra.** Sem esta, um `total_pendentes` que fosse cópia do total passaria em toda revisão não triada |
| `data_expiracao` presente | a resposta útil não é "sim", é "sim, até tal dia" |
| reabrir cai em terminal e devolve tudo | reabrir não pode significar recomeçar |
| a triagem feita **volta como estava** | o um aceito continua aceito |
| **a TELA chama o endpoint** | endpoint sem chamador foi o defeito real, e ele não aparece em nenhuma asserção de API |

A última é feita por regex sobre `app/static/app.js`, exigindo `/api/v1/revisoes`
**não seguido de `/`** — a sub-rota `/{id}/status` é outra coisa e sempre
existiu. Não exige `?limite=20` literal: isso ficaria vermelho num refactor
legítimo do parâmetro, e **alarme falso ensina a desligar a verificação**.

### 4.1 Validação por mutação

| Mutação | Resultado |
|---|---|
| filtro `status == PENDENTE` removido da subquery | **2 vermelhas** |
| chamada da tela alterada (`?limite=20` → sem parâmetro) | 1 vermelha na versão frágil da asserção — **foi o que motivou trocá-la pela regex** |
| chamada da tela **removida** (o defeito original) | **1 vermelha** |
| `break-words` removido | 1 vermelha no reflow |
| `min-w-0` removido | 1 vermelha no reflow |

---

## 5. O que fica em aberto

- **A lista mostra 20 revisões** (`?limite=20`, teto de 100 na API). Com o volume
  atual (44 revisões em 11 dias) isso cobre semanas. Paginação só quando doer.
- **A retenção continua dependendo de `scripts/limpeza.py`, que é manual.** Na
  prática nada expirou ainda — nenhuma das 44 revisões passou dos 30 dias. Mas a
  data que a tela agora exibe é a de expiração *nominal*: quando a limpeza
  começar a rodar de fato (agendamento segue em aberto desde o SEG-5), o material
  some no prazo, e o apontamento continua no banco. A linha diria "expirada" e o
  print daria 404 — que é o comportamento correto e já tratado, mas nunca foi
  exercitado com dado real.
- **Reprocessar (FEAT-13) continua sem chamador.** Esta rodada ligou um endpoint
  órfão; o outro segue lá.
