# Requisitos — adendo v5.1 (2026-09-08, noite)

> A véspera do lançamento usada para fechar arestas com ninguém testando
> ainda. Quatro fatias pedidas pelo responsável, mais **três vermelhas que já
> existiam no `HEAD`** e que a suíte obrigou a consertar. O achado de método da
> rodada é que **uma hipótese minha morreu na medição** e outra tomou o lugar
> dela. **Zero IA paga; `.env` e banco de dev intocados; nada foi commitado nem
> empurrado sem pedido.**

Adendo imutável, como os anteriores. O que envelhecer aqui é corrigido no
`CLAUDE.md`, não neste arquivo.

---

## 0. A decisão de operação que reordenou a rodada

**"Só usaremos a chave da anthropic nesse lançamento controlado, independente
do estilo que será revisado"** (responsável, 2026-09-08).

Isso mudou a prioridade que eu havia proposto horas antes. O furo de atribuição
de custo entre provedores — real, confirmado em `custos.py:225` — passa a ser
**latente**, porque exige dois provedores ativos. Deixou de ser o item nº 1 e
virou a Fatia 2, na forma de **verificação da própria decisão**.

## 1. A hipótese que morreu na medição (e a correção do que eu afirmei)

Eu havia dito que a inferência de origem por marcador na justificativa
(`politica_aplicacao.py:128-149`) era *"o único item que pode escrever texto
errado no arquivo do cliente amanhã"*. **Medi, e é falso.**

O detector casa `"o Acordo" in justificativa` + categoria Ortografia e devolve
`ORIGEM_ORT1`, que no passo 6 da política vale `EM_MASSA`. Só que:

- `auto_aplicavel` é `nivel in (INDIVIDUAL, EM_MASSA)`
  (`politica_aplicacao.py:116`) — os dois níveis escrevem;
- a tela **não recebe** `origem` nem `permite_aprovacao_em_massa`;
- o gate de massa saiu do endpoint de triagem com a decisão "b", em 07/09.

No banco de desenvolvimento: **1 caso em 248** apontamentos de Ortografia casa
`"o Acordo"` sem ser do ORT-1 — e **zero** apontamentos com o prefixo
`[Ortografia]` existem lá, ou seja, nas únicas vezes em que aquele ramo casou,
casou com a coisa errada. A consequência hoje é o item ganhar a validação extra
`dicionario_aceita`, que é **mais** estrita.

**Fica latente e volta a importar** no dia em que a etiqueta de destino da
direção B ("vai para o arquivo" × "correção manual") entrar, porque ela mostra
ao revisor uma procedência que o sistema estaria inferindo errado.

## 2. Fatia 1 — a metade simétrica do veto do ORT-2

`dicionario.py:571` terminava em `else: continue  # a IA tem razao: a palavra
nao existe em lingua nenhuma`. Era por ali que, em 06/09, com IA real e
material real, **`tecnes` → `tecniques` foi gravado no arquivo do cliente** com
`objetivo=true`. Gíria trocada por gíria: qual é a certa é julgamento, não
ortografia. O caso foi nomeado naquele dia e adiado de propósito, a três dias
do lançamento.

Agora o **destino** também é conferido: sugestão de Ortografia que não consta
em pt_BR nem em en_US perde a auto-aplicação.

**A isenção foi medida; a segunda foi recusada por medição.** A primeira versão
da regra não tinha isenção nenhuma e teria rebaixado **7 de 7** correções
objetivas reais do histórico — todas de **caixa** (`DTAS` → `DTAs`,
`santander` → `Santander`), legítimas, e cujo resultado o dicionário
naturalmente não lista. Com a isenção de caixa, a regra rebaixa **0 de 152**.

Uma isenção para diferença de **acento** foi desenhada e cortada: todo acerto
de acentuação que chega a uma palavra de verdade já é isento por a sugestão ser
conhecida — o VERO lista `Fabíola` acentuada, inclusive. O que a isenção
protegeria seria apenas a IA inventando um acentuado inexistente, onde
rebaixar é a decisão certa. Virou caso **positivo** no teste.

**O elo que faltava:** `tasks.py:3696` afirma que o veto roda sobre a lista
inteira, ORT-1 incluído, e que *"o ORT-1 passa intacto por construção, porque
as formas dele foram abolidas e não constam no dicionário"*. Aquela garantia
falava da palavra **original**; a regra nova olha a **sugestão**, e a garantia
passa a ser outra — a forma moderna que o ORT-1 escreve tem de constar no
dicionário, que é exatamente o que a validação cruzada da §6 do
`testar_dicionario` já exigia. A §4c passa o resultado do ORT-1 pelo veto novo
e exige zero rebaixamentos.

**E o defeito que a regra achou no próprio arnês.** O E2E ficou com **17
verificações vermelhas de uma vez**, todas do tipo "a correção não foi
escrita": o defeito plantado era `concinuacao` → `continuacao`, e
`continuacao` **sem cedilha não é palavra do português** — o arnês vinha
plantando um ajuste da forma exata do `tecnes` → `tecniques`, com 282
verificações verdes por cima. O par virou `concinuidade` → `continuidade`, o
critério "o destino existe no dicionário" entrou escrito ao lado das
constantes, e uma verificação nova faz o arnês **acusar a si mesmo** antes de
17 linhas vermelhas apontarem para o lugar errado.

Três cópias da palavra estavam **escritas à mão** em vez de usarem a
constante, e uma delas foi a que ficou vermelha depois da troca: a dublê base
só responde sobre `ERRADO`, então o apontamento **concordante** da seção de
revisão dupla deixou de existir. É a lição do ARQ-1 — a trava é identidade, não
igualdade.

**4 mutações, 4 acusadas.** A que remove o portão "sugestão conhecida" derruba
6 verificações, incluindo a do elo do ORT-1: rebaixar tudo passaria numa
verificação que só olhasse o caso positivo.

## 3. Fatia 2 — a decisão de provedor único virou verificação

`consumo_do_mes` agrega por `revisoes_scorm.ia_provedor` (`custos.py:225`), e
`registrar_consumo` grava essa coluna na **primeira** etapa que consome. Com
texto num provedor e telas em outro, o teto do primeiro soma o gasto de todas
as etapas e o teto dos outros conta **zero** — o freio que existe para impedir
estouro fica cego exatamente na configuração que a tela do CFG-1 oferece.

**Uma afirmação do próprio código estava velha e foi corrigida no lugar.** A
docstring de `registrar_consumo` dizia *"hoje isso não acontece:
`IA_VISUAL_PROVEDOR` e `IA_GUIA_PROVEDOR` caem no provedor de texto quando não
configurados"*. Era verdade em 02/08 e envelheceu no CFG-1 (06/08), que põe a
escolha por tipo no **banco**: uma linha em `configuracoes_ia` produz o cenário
sem ninguém tocar no `.env`.

Nasce `custos.conferir_provedor_unico(db=None)`, e ela é consumida em dois
lugares — sem consumidor seria a família do `progresso.tocar()`:

- **o painel de custos do Admin**, acrescentando ao `aviso` que a tela **já**
  renderiza com `textContent`. Campo novo pediria id novo, classe nova (o
  gerador de CSS é tabela fixa) e `innerHTML`: três superfícies para uma frase,
  na véspera de um lançamento;
- **a §13 do `verificar.py`**, que imprime o provedor de cada tipo.

**Aviso, nunca recusa de boot** — e isso é decisão, não esquecimento. A lição
de 04/09 é que guarda escrita para proteger produção vira a interrupção da
estreia quando ninguém a leu antes; aconteceu duas vezes. Provedor misto é
escolha legítima: a Etapa 8 (17/08) mediu os três e a recomendação registrada é
segunda opinião por tipo.

Medido no banco de desenvolvimento: os três tipos **já** estão em `anthropic`,
com o visual em `claude-opus-5` — mesmo provedor, modelo mais caro. Os dois
modelos têm preço configurado.

**4 mutações, 4 acusadas.**

## 4. Fatia 3 — a retenção dos guias de estilo

O ciclo do `GuiaEstilo` não tinha retenção **nenhuma**: o nome aparece em
`models.py`, `guias.py`, `admin.py` e em dois testes, e em nenhum caminho de
expiração. Material de cliente (PDF de até 23 MB) sobrevivendo
indefinidamente enquanto o relatório da revisão morre em 24 h em produção. Não
era descuido de código: era política que ninguém havia escrito.

`limpar_guias_expirados` nasce como a **seção 4** da limpeza, em modo relatório
como todo o resto:

- **janela**: a mesma do relatório, do ponto único que a define
  (`_retencao_relatorio_horas`), contada do `data_envio`. Janela própria seria
  uma segunda promessa ao cliente sobre o mesmo material;
- **o arquivo sai, a linha fica**: `leitura_json` e `total_candidatas` são a
  procedência das regras aprovadas (no dev, 12 aprovadas vieram de um guia), e
  apagar a linha não libera um byte;
- **candidata pendente adia**, como o M5 faz com revisão em andamento — quem
  aprova pode precisar abrir o PDF;
- **arquivo ausente não é falha**, e aqui é o caso **comum**: `GUIAS_DIR` cai no
  temporário do sistema (segunda metade do OPS-7), então o próprio sistema
  operacional já levou os arquivos.

**Dois limites declarados em vez de omitidos:** não grava trilha de auditoria
da exclusão (valor novo em `AcaoAuditoria` recria `logs_auditoria` numa
migração, e isto nasceu na véspera de um lançamento) e não marca a linha como
"arquivo removido" (seria coluna nova) — então o relatório não distingue
"expirou e foi limpo" de "expirou e o arquivo nunca esteve lá".

O runbook (`deploy/revvo-manutencao.md`) ganhou a tabela do que cada seção
apaga, o procedimento de ativação humana (relatório lido → backup à mão →
execução real à mão → só então a unidade) e o **critério de volta**.

**4 mutações, 4 acusadas.**

## 5. Fatia 4 — detector de segredo no que está versionado

`scripts/verificar_segredos.py`, na CI. Três decisões de desenho:

1. **só o que o `git ls-files` lista** — o que garante que ele **nunca abre**
   `.env`, `backups/` nem `dados-cliente/`, porque nenhum é rastreado. Uma
   ferramenta que varre o disco para achar segredo precisa ler segredo;
2. **nunca imprime valor**, só arquivo, linha e o nome do padrão. O log da CI é
   legível por quem tem o repositório, e a lição de 04/08 é que máscara por
   tamanho é chute — uma credencial de 16 caracteres passou inteira;
3. **prefixo publicado de fornecedor**, não a palavra "key": a varredura de
   04/08 mediu os dois, e centenas de linhas legítimas são indistinguíveis de
   nenhum resultado.

**A isenção de `app/core/log.py` nasceu morta e foi removida.** O registro de
26/08 dizia que as 117 ocorrências de prefixo de chave eram os padrões de
redação daquele módulo — mas aquela contagem veio de uma busca por prefixo
solto, e os padrões daqui exigem material de chave depois do prefixo. Medido: o
`log.py` não casa com nada. A verificação passou a exigir que cada isenção seja
**necessária**, não apenas que o arquivo exista: isenção morta é permissão
esperando por um arquivo novo com o mesmo nome.

Resultado da primeira execução: **270 arquivos lidos, zero achados**.

A auditoria de dependência (`pip-audit`) entrou com `continue-on-error`, e o
motivo está datado no YAML: ela depende de um banco de avisos externo que muda
sem o nosso código mudar, e um vermelho que não decorre do commit ensina a
ignorar o painel. Torná-la bloqueante é decisão de depois do lançamento, junto
com a regeneração do `requirements.lock`. **SBOM e licenças ficaram de fora**,
declarados: exigem escolha de ferramenta e o lock regenerado, que está
entrelaçado com a série de baselines de medição.

## 6. As três vermelhas que já existiam

A suíte completa acusou três falhas, e o worktree em `HEAD` provou que
**nenhuma era desta rodada**: a CI estava vermelha em `rc-31-08` = `master` = o
que está no ar.

- **`testar_marcacao` §4** exigia que o descarte viesse antes do ORT-2, e o
  ORT-2 **deixou de gerar apontamento em 07/09**, por decisão (o caso
  `Fabiola`). A asserção ficou vermelha sem defeito — o caminho mais curto para
  alguém desligar a suíte. Virou o par que protege a decisão: o gerador não
  pode voltar, e o veto tem de continuar sendo chamado **depois** da IA.
- **`verificar_env`** (OPS-6): `CATALOGO_SENHA`, lida pelo
  `importar_catalogo.py` que nasceu em 07/09, não estava no `.env.example`.
  Declarada, com o motivo de a senha não ir por argumento.
- **`verificar_html_seguro`**: duas interpolações sem escape comprovado em
  `app.js`. As duas eram seguras por construção — uma constante do próprio
  arquivo e um fragmento com `esc()` dentro —, então **não havia XSS vivo**; o
  custo do vermelho era o guarda do A.1 **não rodar**, no dia em que o
  formulário de criar cliente entra em uso real. `NP_NOVO_CLIENTE` ganhou
  `esc()` (no-op numa constante, e resolve **sem conceder exceção nenhuma**) e
  `itens` foi renomeada para `itensRecusa` antes de ser declarada, seguindo a
  regra que o CFG-1 deixou escrita ali: **nome novo para HTML novo**, porque
  declarar um nome genérico dá a permissão a qualquer HTML futuro que reuse a
  palavra.

## 7. Números

| | antes | agora |
|---|---|---|
| `testar_dicionario` | 84 | **96** |
| `testar_custos` | 80 | **95** |
| `testar_limpeza` | 48 | **61** |
| `testar_e2e` | 282 | **283** |
| `testar_marcacao` | 53 | **55** |
| `verificar_segredos` | — | **17** |
| scripts na CI (derivados) | 43 | **44** |
| cobertura de linha | 86,6% | **87,2%** (piso 80%) |

**12 mutações no ciclo, 12 acusadas com causa nomeada, zero acusada só por
traceback.** 41 de 41 scripts gratuitos verdes; os de navegador e os de
PostgreSQL não foram executados nesta rodada.

## 8b. Continuação da mesma noite: "tudo com sonnet", e o padrão que é Opus

Seção acrescentada horas depois das outras, no molde da §15 da
`AUDITORIA-TECNICA` — continuação do mesmo dia, não reescrita do que está
acima.

**A decisão mudou:** *"vamos tudo com sonnet então para manter o gasto
pré-definido"*. Ela recupera as duas coisas que eu havia listado como preço do
Opus: a comparabilidade com toda a série de baselines, e a margem de tempo (o
soft limit tem 1,62× de folga sobre a revisão mais longa medida, e ninguém
mediu latência de Opus aqui). O que se abre mão é de um ganho de qualidade
**não medido** — e o que não foi medido não era um ativo.

**E ela expôs uma lacuna no que a Fatia 2 construiu.** `conferir_provedor_unico`
olhava só **provedor**, porque a decisão da manhã era sobre a chave. Com "tudo
sonnet", quem decide o gasto é o **modelo** — e provedor único com modelos
diferentes passava pela verificação como coerente. No banco de desenvolvimento
a linha `visual` estava justamente em `claude-opus-5`, e nada avisava.

A função passou a devolver `modelo_por_tipo`, `modelos`, `modelo_unico` e
`aviso_modelo`, **separados** dos de provedor: a unicidade de provedor é sobre
atribuição de teto (o gasto conta no provedor errado) e a de modelo é sobre
quanto se gasta. Um booleano só faria o aviso de uma falar pela outra. A §13 do
diagnóstico passou a imprimir `provedor / modelo` e a avisar sobre os dois.

**O achado que vale mais que a fatia: o padrão da Anthropic é o modelo mais
caro.** `MODELOS_PADRAO["anthropic"]` é `claude-opus-5`, e ele vale em dois
caminhos que ninguém percorre de propósito:

1. `IA_VISUAL_MODELO` / `IA_GUIA_MODELO` ausentes — a cadeia daqueles dois
   **não** cai no modelo de texto, cai no padrão do provedor;
2. a tela do CFG-1 escolhendo o **provedor sem escolher o modelo** — ali o
   modelo vem do banco ou do padrão do provedor, jamais do `.env` (a regra que
   impede de reconstruir o cruzamento da #47).

Nos dois, o caminho de menor esforço entrega o modelo **1,667× mais caro** em
silêncio. **Consequência prática para a decisão:** ter "tudo sonnet" exige
escolher o **modelo** explicitamente nos três tipos; deixar em branco não
herda o sonnet do texto. É provavelmente por isso que o `visual` do banco de
dev estava em Opus — ninguém escolheu.

O padrão **não foi trocado**: qual modelo é o padrão do provedor é decisão de
produto, e mudá-lo alteraria em silêncio o comportamento de quem já configurou.
Virou verificação que **deriva** quem é o mais caro da tabela de preços, em vez
de chumbar o nome — assim ela continua verdadeira se o padrão ou a tabela
mudarem, e fica vermelha no dia em que a afirmação deixar de valer.

**A mutação que passou verde, e é a lição da noite.** A asserção sobre o aviso
de modelo exigia `"claude-opus-5"` e `"claude-sonnet-5"` no texto, e passou
**verde** com a mutação que troca a lista de configuração pelo literal
`"varios"` — porque os dois nomes continuavam na mensagem, citados como
**exemplo de preço** na frase explicativa. A asserção media a frase fixa, não a
configuração lida. Corrigida para exigir a forma `tipo=modelo`
(`visual=claude-opus-5`), a mutação passou a ser acusada. É a mesma família de
2026-08-02, e desta vez o tropeço foi de quem media.

Números desta continuação: `testar_custos` 95 -> **104**. 4 mutações, 4
acusadas — incluindo uma em `app/services/ia.py` que troca o padrão da
Anthropic pelo modelo barato e faz a verificação do achado ficar vermelha,
provando que ela está viva.

## 8c. A noite inteira: quatro consertos, um deles meu, e o redesenho no ar

Seção acrescentada de madrugada, continuação da §8b. O que aconteceu depois
não estava em plano nenhum: cada item veio de uma pergunta do responsável
enquanto ele operava o sistema pela primeira vez de verdade.

### O backup de produção falhava todas as noites, e o defeito era meu

Pedido para conferir se os três timers da VM tinham **executado**, e não só
disparado. O log respondeu: `Finished` em 07/09 e `status=1/FAILURE` em 08/09,
com `gzip: stdout: Broken pipe` e `ERRO: dump sem alembic_version`.

O modo de falha, reproduzido antes de qualquer conserto: `alembic_version` é a
primeira tabela do dump (ordem alfabética), `grep -q` sai no primeiro
casamento e **fecha o pipe**, o `gunzip` morre com SIGPIPE, o
`set -o pipefail` devolve o código dele, e o `if !` lê isso como "não achou" —
registrando "restaurar daria banco sem versão" e **apagando o dump**.

O diagnóstico acusava a ausência de uma coisa que estava lá, e a conclusão era
destrutiva. E era uma **corrida**: funcionou em 06 e 07/09, enquanto o dump era
pequeno o bastante para o `gunzip` terminar antes, e passou a falhar toda noite
quando o banco cresceu — a primeira triagem real, 228 apontamentos, em 07/09.
**"Passou ontem" não era prova.** O último backup bom era de 07/09 03:00,
anterior ao primeiro dado real de cliente.

O conserto não foi remover o `pipefail` — ele está certo e já pegou coisa real.
Foi parar de usar consumidor que sai antes do fim: três passadas de `gunzip`
viraram **uma** de `awk`, que lê o dump inteiro e devolve as três respostas
juntas. E nasceu `backup-postgres.sh --autoteste`, que fabrica dumps em pasta
temporária — sem PostgreSQL, sem `sudo` — e confere os dois lados. **O caso que
pega esta família é o "dump bom e GRANDE"**: com o pequeno, a verificação antiga
passava. Provado por mutação, com a mensagem exata da produção.

Nota de método: a primeira tentativa de rodar essa mutação usou caminho
`/c/...` do git bash com o Python do Windows, o arquivo não foi encontrado, e o
autoteste rodou **verde sobre a cópia intocada**. Mutação que não se aplica
parece prova — quarta vez desta família.

### Excluir catálogo vazio: o self-service abriu a entrada e não criou a saída

O responsável encontrou no servidor um `ZZ TESTE - apagar` que ele não criou,
que ninguém usa, e que só podia ser **desativado**. Até então não havia DELETE
de cliente nem de projeto, e a razão de julho continua boa: apagar cliente com
revisões destruiria a trilha do que foi entregue a ele.

O que mudou foi a **porta de entrada**. Desde 07/09 qualquer revisor cria
cliente e projeto digitando o nome na tela de envio — decisão certa — e isso
abriu uma entrada de lixo sem saída: erro de digitação vira cliente
permanente. Vai se repetir com "GOl", "Arcelor Mittal" contra "ArcelorMittal".

Nascem `DELETE /admin/clientes/{id}` e `/admin/projetos/{id}`, e **a guarda é o
desenho**: apagam somente catálogo vazio e recusam com **409 dizendo o que
pende e quantos**. Revisão, regra, critério, guia ou paleta bloqueiam. A
contagem de revisões do cliente passa pelos **projetos** dele — não existe
`revisoes_scorm.cliente_id`, e contar só o que pende direto do cliente
deixaria passar o caso que mais importa. Mais o `scripts/excluir_catalogo.py`,
no molde do `importar_catalogo`, porque o botão na tela pertencia à outra
frente.

Dois achados: **`db.delete(cliente)` não cascateia** — o ORM tenta
`UPDATE projetos_cursos SET cliente_id = NULL`, a coluna é NOT NULL, e o
resultado é IntegrityError; os projetos vazios passaram a ser apagados
explicitamente. E **duas das três mutações eram acusadas só por traceback**, a
"mutação meio-acusada" do M18: com a guarda removida o banco levanta, o
TestClient repropaga e o script morre antes de qualquer `checar`. A seção ganhou
um embrulho que transforma exceção em status 500.

**E a tentativa de apagar o ZZ TESTE foi RECUSADA pela própria guarda**, com
"1 revisão(ões) nos projetos deste cliente" — funcionando como projetado.

### O revisor cadastra regra do projeto dele

*"Quero que revisor possa cadastrar regra. NÃO pode depender de mim."* Três
rotas em `revisoes.py` para quem tem vínculo: listar o catálogo que alcança o
projeto, criar **no nível do projeto**, e desativar a própria.

Abre só o nível do projeto, e a razão é de **alcance**: regra de cliente vale
para os projetos de todo mundo. A precedência do RF-014 é o que faz funcionar —
projeto vence cliente — e a verificação mais forte da seção prova que a regra
criada pelo revisor **chega à lista efetiva que o worker manda para a IA** e
vence a do cliente. Sem isso seria capacidade sem consumidor, a família que
este projeto já pegou cinco vezes.

`nao_negociavel` ficou fora de propósito: a marca **inverte** a precedência e
existe para o Admin proteger o padrão da casa contra o projeto. E o DELETE
**desativa**, não apaga.

O `verificar_nomes` acusou **cinco** nomes usados sem import (`or_`, `and_`,
`RegraEstilo`, `validar_acesso_projeto`, `Field`). Cada um seria um 500 na
primeira execução, e `import app.main` não pegaria nenhum — é exatamente a
lição de 2026-07-31 que criou aquele lint.

### Um achado que fica aberto: revisão que falha nunca recebe prazo

`data_expiracao` é gravado em **um único lugar**, no passo "7. Conclusão" do
worker. Revisão que termina em `Falha` nunca recebe prazo, então a limpeza
remove o **arquivo** dela (seção 1, depois de 24 h) e **nunca a linha**. Elas
ficam para sempre.

Já havia sido medido — o inventário de 14/08 registrou *"14 revisões sem prazo,
todas Falha"* — e o que faltava era ligar à consequência. Foi essa a revisão
que bloqueou apagar o ZZ TESTE. O conserto certo é gravar o prazo ao terminar
em **qualquer** estado terminal: fecha a retenção, faz as falhadas pararem de
acumular, e destrava o ZZ TESTE sem endpoint novo. **Não feito nesta noite.**

### O medidor de acessibilidade estava medindo a tela ERRADA

Achado ao integrar o redesenho. Até então o login caía na tela de envio, e
medir "logo após entrar" era medir o upload. O redesenho põe uma **Visão geral**
no lugar, e a §5 continuou medindo o que estava na frente: **11 controles**,
reflow e zoom da Visão geral, tudo rotulado `[upload]` e tudo **verde**. A tela
de envio não foi medida em nenhum dos quatro critérios.

O único sinal vermelho era a asserção das setas do tablist, e apontava para o
lugar errado: ela lê `document.activeElement.id`, o `#abas-entrada` estava
escondido, o `.focus()` não pegou, e a comparação ficou `'' != ''`. O tratador
de seta existia e funcionava. **As onze verificações verdes ao lado eram as
falsas.**

O conserto tem duas partes, e a segunda é a que importa: a seção navega até a
tela **e exige a prova de que chegou** (tela visível e ao menos duas abas
`role=tab` desenhadas). Navegar sem provar consertaria o caso e deixaria a
classe aberta. Depois do conserto: **73 verificações, zero falhas**, com 16
controles em vez de 11 e o reflow em 320 px da tela de envio medido pela
primeira vez desde o redesenho.

### O redesenho subiu, com o risco declarado

Decisão do responsável: *"eu quero subir tudo hoje"* — o que reverte o gate de
08/09 (análise externa antes de construir). Reafirmado depois de eu levantar a
objeção, e executado.

O que a medição **cobre**: 41 de 41 scripts gratuitos verdes, e as 73
verificações de navegador — teclado ponta a ponta, reflow em 320 px, zoom 200%
e o foco preso no modal, nas quatro telas medidas. O que ela **não cobre**, e é
justamente o que o gate protegia: se a direção B é melhor de **usar** com 109
linhas, com a densidade caindo de ~9 para ~6 itens por tela. Subiu com esse
risco nomeado.

`master` = `rc-31-08` = `9dd0722` nos dois espelhos.

### Operação, feita pelo responsável na mesma noite

Catálogo importado (GOL com 33 regras, Santander, 12 da casa — conferido na
tela: 32 no nível do cliente mais 1 no do projeto Orange Cap). Revisões de
teste apagadas pela limpeza com `--aplicar`, inclusive a #3 real — **e ela
tinha prazo**, o que confirma que a retenção funciona em produção. `ZZ TESTE`
desativado e fora do alcance dos revisores. Projetos de teste desativados **de
propósito** — e o seletor de envio vazio que isso produziu é a demonstração do
pedido dele de separar cliente e projeto em dois campos: com zero projetos
ativos, ainda é preciso escolher o cliente para criar um.

### O arranjo de duas sessões

Uma segunda sessão trabalhou no frontend em paralelo. O primeiro arranjo falhou
do jeito previsto — as duas dividindo a mesma pasta e a mesma branch, com o
redesenho commitado na branch de release. Corrigido: branch própria, empurrada
para os dois espelhos, e a regra de propriedade de arquivos (`app/static/` e o
gerador de CSS de um lado; `app/services/`, `app/worker/`, `alembic/` e
`scripts/testar_*` do outro). A ferramenta certa para isso é `git worktree` —
duas pastas, um repositório — e não disciplina.

Números da noite: `testar_admin` 248 -> **287**, `testar_custos` 95 -> **104**,
`verificar_acessibilidade_navegador` 71 -> **73**, `verificar_segredos` **17**;
44 scripts na CI. **17 mutações no ciclo inteiro, 17 acusadas com causa
nomeada** — três delas só depois de o teste ser consertado para nomear a falha
em vez de morrer por traceback.

## 8d. O que a frente de frontend entregou, e a CI que estava vermelha

Seção acrescentada em 2026-09-09, depois de a frente de frontend reportar o
achado da CI. Registra o que ela entregou na noite de 08/09 — que o `CLAUDE.md`
ainda não mencionava — e o defeito que ela encontrou no meu trabalho.

### Duas entregas, e as duas fecharam "capacidade sem consumidor"

**`c333622` é o que está no ar.** Sem migração e sem backend: só
`app/static/app.js` e `index.html`. Provado de fora pelos três sinais —
`/ready` com `esquema: ok`, sha256 do `app.js` servido igual ao do commit
(`071024bf…`, conferido), e a tela servida trazendo `for="cliente"`,
`for="projeto"` e `bloco-regras-curso`.

1. **O painel "Regras deste projeto" na tela de envio.** Ele deu consumidor às
   três rotas de `/api/v1/projetos/{id}/regras`, que haviam nascido poucas horas
   antes **sem tela nenhuma**. É a família que este projeto já pegou cinco
   vezes — servidor aceita, banco guarda, ninguém usa —, desta vez fechada antes
   de virar defeito.
2. **Cliente e Projeto em dois campos**, com o segundo filtrando o primeiro em
   memória (o `/meus-projetos` já traz `cliente_id` por item; nenhuma chamada
   nova). O pedido veio de um caso concreto: com os projetos de teste
   desativados, o campo único mostrava "Nenhum projeto atribuído a você" e não
   havia como escolher o cliente para criar um. O `0` que o diagnóstico
   devolveu estava **certo**, e era a demonstração do argumento.

Antes dessas duas, na mesma frente: **a lista de regras do Cadastro passou a
filtrar por `cliente_id`**. O servidor aceitava o filtro desde o P1.6 e a tela
só usava `projeto_id` — então, com um cliente escolhido, ela mostrava as 46
regras do catálogo inteiro. Terceira capacidade sem consumidor da mesma noite, e
o conserto foi uma linha.

### O que a repaginação contém, para o registro não dizer só "repaginou"

Identidade **Revvisa**: Montserrat **servida localmente** (sem CDN, que é
restrição dura do projeto), tokens de tema, **três modos de aparência**, rotas
por hash, a triagem em **linhas-cartão com etiqueta de destino** ("vai para o
arquivo" × "correção manual"), o **modo fila** da direção C, e a Gestão em cinco
abas. E — item que fecha uma dívida antiga — **modais próprios no lugar de
`prompt`/`confirm`/`alert`**: eram 15 diálogos nativos, um deles o "Editar", a
única ação em que o revisor escreve o texto que vai para o arquivo do cliente.

### O painel de regras declara o que NÃO faz, e isso é desenho

Ele **não oferece** `nao_negociavel` (a marca inverte a precedência e fica com o
Admin), **não oferece escopo** (o servidor assume `Texto`) e **não permite
editar a recomendação** — o contrato tem `POST` e `DELETE`, não `PATCH`. Cada
ausência corresponde a uma decisão do servidor, em vez de a tela oferecer um
campo que a rota ignoraria.

E ele **declara na tela um limite do contrato**: o `GET` devolve só as regras
**ATIVAS**, então desativar **faz a linha sumir**. Escrever isso na interface é
mais honesto que deixar o revisor concluir que perdeu a regra — é a mesma
disciplina do quadro de cobertura, que declara o que não foi revisado.

### O tutorial e o guia se apontam em vez de repetir

Nasceu o **`TUTORIAL-DO-REVISOR`** (`.html` e `.pdf`): 22 páginas, **16
capturas do próprio sistema** com dados sintéticos, recortadas no elemento por
CDP com escala 2. Ele ensina o **caminho** pelas telas; o `GUIA-DO-REVISOR`
continua ensinando a **decisão** — o que aceitar, o que rejeitar, o que editar.
Os dois se referenciam em vez de duplicar a regra, que é o que faz um dos dois
envelhecer sem ninguém notar.

O guia foi corrigido nos **quatro lugares** em que a repaginação mudou a
topografia — o seletor virou dois campos, as revisões recentes saíram da tela de
envio para a Visão geral, o quadro de cobertura virou faixa de três blocos, e
"Minha senha" entrou no menu do perfil — **cada correção datada no próprio
parágrafo**, como manda o DOC-2. Ganhou a §7.4 (o revisor cria regra do projeto)
e a §7b (o modo fila, **com a ressalva escrita de que ninguém mediu se ele
acelera**).

### As duas exceções do `.gitignore`, e por que são nominais

A regra que bloqueia `*.png` existe porque **print de curso é material de
cliente** (achado I.4). As duas exceções são **por caminho e com o motivo ao
lado**: a logo da marca e a pasta `docs/produto/imagens/`. As 16 capturas são
prints da **interface**, geradas contra um banco descartável com dados
inventados — nenhum byte de cliente passa por ali. E a exceção é da **pasta**, e
não de cada arquivo, porque as imagens são regeradas juntas quando a tela muda:
listar uma a uma faria a lista envelhecer no primeiro redesenho. Em troca, a
pasta existe **só** para isso.

### Uma família de defeito nova: atribuir `.value` não dispara `change`

O painel de regras não aparecia depois de criar um projeto pelo self-service,
porque o código escolhia o projeto novo no `<select>` por atribuição e o
ouvinte de `change` nunca corria.

O conserto foi **disparar o evento**
(`el('projeto').dispatchEvent(new Event('change'))`), e a escolha entre as duas
saídas possíveis é o que vale registro: fazer o caminho passar pelo **mesmo
ponto** que a escolha manual, em vez de repetir ali a lista de quem precisa ser
avisado. A segunda funciona hoje e envelhece no dia em que alguém acrescentar um
terceiro consumidor do evento — é a mesma razão pela qual a precedência de
regras vive em `services/regras.py` e não em dois lugares.

### A visão do revisor comum, medida no navegador

12 verificações pela frente de frontend: a Gestão **desaparece da barra**,
`/gestao` digitado na URL cai em **"Área restrita"**, e o painel de regras
**aparece** para ele — porque as três rotas são de quem tem vínculo com o
projeto, não do Admin. Isso fecha o pedido de 08/09 (*"não pode ficar só em
cima de mim"*) do lado de quem usa.

`frontend-2` e `redesign-b` foram integradas e podem ser aposentadas.

### A outra metade da mesma lição: mudança de assinatura sem perguntar quem chama

O `verificar.bat` morreu no §8 de 13 com
`TypeError: gerar() missing 1 required positional argument: 'tema'`, levando as
seções 9 a 13 com ele — inclusive a §10, que é a que responde "a CI está verde
no remoto?".

A causa foi cruzar uma fronteira: o `tema.css` nasceu, `gerar()` passou a exigir
o tema, a CLI foi atualizada e **o consumidor em `verificar.py` não** — e a CI
não pegou porque ela chama o gerador pela **linha de comando**, que era a forma
verificada. A forma não verificada era a do diagnóstico local.

Consertado em `cfdf3ff` com `gerar_das_fontes()`, um ponto usado pelos dois
caminhos — reimplementar a separação no `verificar.py` consertaria o sintoma e
garantiria a próxima quebra. **Registrado como acerto, não como pendência:**
depois do merge, `gerar_css --conferir` verde e zero classe sem regra.

E a §8 acusou um defeito **meu** minutos depois: a primeira versão de
`gerar_das_fontes` iterou `FONTES` e tomou o último item como tema, mas `FONTES`
guarda só as fontes de marcação e o tema entra como `FONTES + (TEMA,)` — o
`app.js` virou "tema" e as ~90 classes `rv-*` saíram como sem regra. É para isso
que a seção existe, e foi o que faltou quando o defeito original passou.

### A CI estava vermelha havia quatro pushes, e o defeito era meu

A §9 do `testar_custos` — escrita por mim na mesma noite — chamava
`custos.tabela_precos()` direto, que lê `IA_PRECOS_USD` do ambiente. Na máquina
de quem programa a variável vem do `.env` e o teste passava; **na CI ela não
existe em lugar nenhum** (zero ocorrências no `verificacao.yml`, e não há
`.env`), então a tabela vinha vazia e a asserção falhava.

Terceira aparição da família **"teste que afirma o estado do ambiente de quem
roda"**: o `testar_parecer` ficou vermelho no dia em que o responsável ligou o
parecer, e o `testar_experimento_lote` deixou a CI vermelha por seis pushes em
12/08 — e recebeu, em 15/08, exatamente este conserto. O helper `com_precos()`
existe naquele arquivo desde sempre e todas as outras seções o usam.

**O custo não é o vermelho: é o que ele esconde.** O passo é o **23º de 52**, e
os **29 seguintes não rodaram** — entre eles `testar_admin`, `testar_falhas`, o
`testar_e2e` (o caminho inteiro com dublê de IA) e o piso de cobertura. Por
quatro pushes, incluindo o commit que foi para produção, a CI não verificou o
caminho que o usuário percorre. É o CI-1 (05/08) pela terceira vez, e a ordem
dos passos limita o dano sem eliminá-lo.

Consertado com a tabela fixa no próprio script, **sem relaxar a asserção** —
ela continua derivando qual é o modelo mais caro em vez de chumbar o nome, e
segue pegando o dia em que o padrão da Anthropic deixar de ser ele.

**E a derivação passou a se autotestar.** Uma mutação chumbando
`mais_caro = "claude-opus-5"` no ponto de uso passou **verde**, e a leitura
correta é que ela era uma **mutação equivalente**: hoje o valor derivado é esse
mesmo, então não havia defeito para acusar. Mas o episódio mostrou que a
asserção não distinguia "derivou" de "adivinhou", e a diferença só apareceria no
dia em que a tabela mudasse — o dia em que ela precisa funcionar. A derivação
virou função própria, exercitada também com uma tabela **invertida** (sonnet
mais caro que opus); com o alvo certo, a mutação é acusada.

Conferido que **nenhuma outra seção** herda o ambiente sem querer, pelo método
registrado no projeto: `git clone` numa pasta temporária e a suíte rodada lá,
sem `.env` e sem banco — **41 de 41 verdes**. `testar_custos` 104 → **105**.

**Fica de observação:** ninguém viu a CI verde no remoto depois do conserto. A
§10 do `verificar.py` existe para essa pergunta, e é ela que fecha o item.

### Onde cada commit está

| ref | commit | observação |
|---|---|---|
| **código no ar (VM)** | `c333622` | e **continua atual** |
| `master` = `rc-31-08` | `e02b60e` | à frente **só** em documentação, imagens e três scripts de verificação |

**Não há deploy pendente, e isso é fato conferido e não suposição:**
`git diff --name-only c333622 origin/master -- app/ alembic/` devolve **vazio**.

As branches `frontend-2`, `frontend-3`, `redesign-b` e `regra-revisor` foram
integradas e **apagadas dos dois espelhos**; o worktree do frontend foi removido
depois de o trabalho dele estar commitado, e voltou a haver **uma pasta só**.

## 8e. O que fica aberto do lado do frontend

- **A análise externa de densidade da direção B** — era o gate, e foi pulado
  para subir. O risco declarado: ~6 itens por tela contra ~9 da tabela anterior,
  com 109 linhas numa revisão real. Se a análise disser que perde, a saída
  acordada é uma **variante compacta de B**, não voltar para a tabela.
- **O modo fila nunca foi usado em revisão real.** Medir se ele acelera vale
  mais que qualquer ajuste nele — e a §7b do guia já diz isso por escrito, em vez
  de prometer.
- **Telas para observabilidade e para o ledger de custo por chamada** dependem
  das duas pendências de servidor. Hoje a Gestão **declara a ausência** dos dois
  em vez de mostrar "OK": mostrar saúde sem medição seria inventar, e é a mesma
  regra do "ausência de achado não é aprovação".
- **"Resumo e conteúdo programático em Word" aparece no protótipo e não existe
  no backend** — lacuna declarada e não simulada.
- **Leitor de tela real (NVDA)** continua pendente de humano, como desde o P0.8.

## 8. O que fica aberto

- **O deploy.** Nada disto chega ao lançamento sem subir: a VM serve
  `3970432`, e as Fatias 1 e 2 só protegem amanhã se houver deploy.
- **Origem estruturada** (Fase 2.1 do pedido): medida como latente, e o
  gatilho para retomá-la é a etiqueta de destino da direção B.
- **Ledger de IA por chamada**: a fatia mínima foi feita (a atribuição agora é
  conferida e declarada); a entidade por chamada continua não existindo.
- **Regenerar o `requirements.lock`**, com a decisão sobre as baselines tomada
  por escrito antes.
- **SBOM, licenças e `pip-audit` bloqueante.**
- **`verificar_chave_ia` (§4 do diagnóstico) só conhece anthropic e gemini** —
  achado de lado desta rodada, não corrigido: com `openai` configurado ele diz
  "não é um provedor conhecido", o que é falso desde o PROV-1 (06/08). Latente
  enquanto a operação for de provedor único.
