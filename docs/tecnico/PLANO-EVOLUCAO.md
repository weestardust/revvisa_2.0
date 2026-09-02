# Plano de Evolução — de 6,4 a 7,8, e o que falta para produção

> Criado: 2026-08-02 · Cronograma e situação revisados: 2026-08-03
> Origem: auditoria de 2026-08-01 (`AUDITORIA-TECNICA.md` §13, nota **7,1/10**) e pedido
> do responsável: *"quero evoluir muito essa semana"*.
> Relação com o `BACKLOG.md`: o backlog é o registro histórico por prioridade (P0–P7);
> **este documento é o plano de ataque por dimensão da auditoria**, com critério de
> aceite por item. Quando um item daqui já existe lá, o ID antigo vem junto (ex.: I.2,
> P0.3). Ao concluir um item, marcar aqui **e** lá.

## Como ler

- **Esforço**: P = horas · M = 1–2 dias · G = semana+
- **Custo de IA**: quase tudo aqui é custo zero. Os poucos itens que exigem chamada
  paga estão marcados com 💰 e **só rodam com pedido explícito do responsável**.
- **Critério de aceite**: o que tem de ser verdade (e verificável) para o item fechar.
  Item sem critério de aceite não entra no plano — foi assim que "Concluído Parcial
  com zero apontamentos" passou dois dias parecendo sucesso.

## A régua da semana

Notas de 2026-08-01 (auditoria §13). A coluna "feito até 03/08" registra a alavanca que já
foi acionada — **não** uma nota nova: nota nova sai só da auditoria de sexta.

| Dimensão | Nota de 01/08 | Meta da semana | Alavanca principal | Feito até 03/08 |
|---|---|---|---|---|
| Segurança | 6,5 | 7,5+ | SEG-1 a SEG-4 (todos P) | ✅ os quatro; falta SEG-5 (rotação é P e não depende de infra) |
| Arquitetura | 8,0 | 8,0 (manter) | ARQ-1 se sobrar tempo | ARQ-2 pela metade; `tasks.py` **cresceu** para 3.024 linhas |
| Robustez | 7,0 | 7,5+ | ROB-1 (E2E com dublê) | ✅ **ROB-1 fechado**, com 4 mutações provando que ele pega defeito; faltam ROB-2/3/4 |
| Banco | 7,0 | 7,5+ | BD-1 e BD-2 (ambos P) | ✅ os dois; faltam BD-3 e BD-4 |
| Testes/CI | 6,5 | 7,5+ | TST-1 a TST-3 | ✅ TST-1 e **TST-3 (o E2E, o item mais valioso em aberto)**; falta TST-2 |
| Operacional | 6,0 | 7,0 | OPS-1 (teto de custo!) | ✅ OPS-1; OPS-2/3/6 na quinta |
| Documentação | 8,5 | 8,5 (manter) | DOC-1 | ✅ DOC-2 (com lint); DOC-1 parcial — **e a caça achou uma afirmação falsa no documento de diretoria** |

A nota só vale se **outra rodada de auditoria** (fim da semana, método da §13) a
confirmar — quem implementa não se auto-avalia.

---

## 1. Segurança (6,5 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ~~**SEG-1**~~ ✅ | **Corrigir o XSS armazenado**: `esc()` nas 3 interpolações de `innerHTML` sem escape (`cliente_nome`/`projeto_nome` no seletor, `erro.message`) | A.1, A.5 | **P (1 linha cada)** | ✅ **2026-08-02.** `esc()` em `cliente_nome`/`projeto_nome`, `Number()` no `value` do `<option>` e `esc()` no `erro.message`. Também os `p.id` dos outros seletores e a contagem do painel de custos — o A.1 nomeava 3 pontos, a varredura do SEG-2 achou 7 |
| ~~**SEG-2**~~ ✅ | **Lint de `innerHTML` na CI**: script custo-zero que varre `index.html` e acusa interpolação `${...}` em `innerHTML`/`insertAdjacentHTML` sem `esc(`, com lista explícita de exceções seguras (ids numéricos, ternários de literal) | A.1 (a causa raiz: `esc()` existia e não foi usada) | P | ✅ **2026-08-02.** `scripts/verificar_html_seguro.py`, na CI. Varre os **template literals que contêm tag HTML** (literal sem tag é mensagem de texto e não interessa) e exige que todo `${...}` seja comprovadamente seguro: `esc()`, `Number()`/formatador numérico, literal escrito por nós, ternário só de literais, consulta em mapa de constantes, ou **literal aninhado cujas interpolações também passem** (recursivo). 44 interpolações conferidas, 3 exceções declaradas com motivo. **O padrão do A.1 reintroduzido de propósito falha** — provado de duas formas: nos 12 casos do autoteste embutido e reescrevendo o trecho no arquivo real (o lint saiu com código 1). O autoteste roda **antes** da varredura: lint que parou de enxergar o defeito imprime verde, que é pior que não existir |
| ~~**SEG-3**~~ ✅ | **`testar_auth.py` na CI**: login certo/errado, usuário inativo, token expirado, token de assinatura errada, rate limit de login excedido (S.3), senha nunca em resposta | A.3 (`auth.py` 0%, `security.py` 5%) | P–M | ✅ **2026-08-02.** `scripts/testar_auth.py`, **96 verificações** (pedido: ≥25), custo zero: TestClient + SQLite em memória, sem Redis e sem rede. Cobre hash, JWT (expirado, outra chave, `alg: none`, malformado), teto de sessão, as **três recusas indistinguíveis** (senha errada = inexistente = inativo, comparadas byte a byte), senha ausente de resposta/log/auditoria, 429 do rate limit **antes** do bcrypt e 9 formas de header inválido dando 401 — nunca 500. O limitador real é trocado por **dublê** durante o login: o Redis existe na máquina do responsável e não na CI, e um teste que dependesse disso ficaria vermelho só numa das duas |
| ~~**SEG-4**~~ ✅ | **Cabeçalhos de defesa**: `Content-Security-Policy` (sem `unsafe-inline` de script de terceiros — o JS é inline hoje, então começar com `default-src 'self'` + inline permitido e documentar o porquê), `X-Content-Type-Options`, `X-Frame-Options` | contenção do A.1 | P | ✅ **2026-08-02.** `app/core/cabecalhos.py` (middleware ASGI puro, para não bufferizar os downloads) + CSP, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`; HSTS só sobre TLS. `testar_rotas` confere os 4 nas **34** respostas. **Provado no navegador** (Edge headless por CDP): tela real com **0 violações**, script inline executou, login submetido sem navegação nativa e `fetch` passando pelo `connect-src`; e um servidor de controle com `script-src 'self'` foi usado para provar que a detecção pega a violação quando ela existe. `/docs` e `/redoc` têm política própria (Swagger vem de CDN) |
| ~~**SEG-5**~~ ✅ | **Rotação das chaves expostas no OneDrive** (a parte do cofre em deploy segue no OPS-4) | I.2 (único "Alto" aberto desde julho) | **P** | ✅ **2026-08-04, executado — e o achado era maior que o registrado.** Rotacionados: `SECRET_KEY`, chave da Anthropic (antiga **revogada** no console) e chave do Gemini. **O roteiro tratava de um arquivo; havia um segundo, na pasta ao lado:** `API Key.txt` (29/07, texto puro, sincronizado) com uma terceira chave do Gemini **e as senhas de `admin@revvo.com.br` e `di@revvo.com.br` — testadas no banco, ainda autenticavam**. Isso é pior que o `SECRET_KEY`: com senha não é preciso forjar token, entra-se pela porta da frente e o log registra um login legítimo. As duas foram trocadas na mesma transação, com auditoria (`usuario.editar`); a antiga não autentica mais. Varredura de **1.467** arquivos de texto do OneDrive por prefixo de fornecedor + **11.267** por artefato deste sistema: **nada nosso restou**. Pasta removida (312,9 MB), `API Key.txt` removido, 3 relatórios de cliente movidos para `dados-cliente/`. **Resíduo declarado:** a lixeira online guarda **dado de cliente** por ~30 dias (expira até ~2026-09-03) — o conteúdo de credencial que está lá já é inútil. Método e lição em [ROTEIRO-SEG-5.md](ROTEIRO-SEG-5.md) |
| ~~**SEG-7**~~ ✅ | **Quitar o `'unsafe-inline'` de `script-src`**: extrair o JS da tela para `/static/app.js` e endurecer a CSP | dívida declarada no SEG-4; é o que faltava para a CSP **impedir** o A.1 em vez de contê-lo | M | ✅ **2026-08-04.** O bloco inline (2.826 linhas) saiu para `app/static/app.js` e `script-src` virou `'self'`. Barato e sem risco por duas coisas medidas antes: havia **um** único bloco `<script>`, no fim do body (arquivo externo na mesma posição = mesma semântica), e **zero** atributos de evento inline, então nada dependia da permissão retirada. `style-src` **continua** com inline — sobrou um `<style>` e dois `style=`, dívida menor e de outra natureza (CSS injetado não executa código), declarada no módulo. Provado no navegador (Edge headless por CDP): **0 violações de CSP, 0 erros de JS**, `typeof esc === 'function'`. **E provado que a detecção detecta** — ver a lição abaixo |
| SEG-6 | HTTPS em deploy real | P0.3 | M–G (junto com OPS-4) | Tela servida só por TLS; cookie/token nunca em claro |

**Ordem:** SEG-1 e SEG-2 fecharam em 2026-08-02, junto de SEG-3 e SEG-4.

**Sobre o SEG-5, e por que a janela é AGORA (registrado em 2026-08-03):** a parte que
depende de decisão de infraestrutura é o **cofre**; a **rotação** não depende de nada. E
neste momento ela é gratuita em risco operacional, por uma coincidência que não vai durar:
o sistema roda no Gemini desde 2026-08-01 e a conta da Anthropic está sem crédito — ou
seja, **a chave da Anthropic não está no caminho crítico de nada**. Revogá-la e emitir
outra hoje não interrompe uma revisão em andamento nem trava ninguém. Quando houver
crédito de novo, o mesmo ato passa a ter custo de coordenação.

O outro lado do I.2 é mais concreto do que "sem cofre": **a pasta antiga no OneDrive
continua existindo**, com uma cópia do `.env` de quando o projeto morava lá. Enquanto ela
existir, os dois segredos (chave de IA e `SECRET_KEY` do JWT) seguem replicados por um
serviço de nuvem, em texto puro, com rotação nunca testada. Apagar aquela pasta é **P**, e
é a metade do achado que não precisa de servidor nenhum.

## 2. Arquitetura (8,0 → manter)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ARQ-1 | **Fatiar `tasks.py`**: extração por formato sai para `app/services/extracao/` (um módulo por formato: html, pptx, docx, srt, traducao), worker fica só com orquestração. **Em 2026-08-03 são 3.024 linhas** — eram 2.836 na auditoria: este item piora sozinho a cada formato novo | §13.3 | M–G | Toda a suíte passa **sem alterar nenhuma verificação**; nenhum teste travado por byte muda; `tasks.py` < 1.500 linhas |
| ~~**ARQ-2**~~ ✅ | Unificar a regra de autorização duplicada | V.3 (aberto desde julho) | P | ✅ **2026-08-04.** `permissoes.restringir_aos_projetos_visiveis(stmt, usuario, coluna_projeto)` — a outra metade da mesma política: as funções que já existiam respondem *"pode ver ESTE registro?"*, esta responde *"quais registros aparecem na lista?"*. Os dois `join` inline de `revisoes.py` saíram. A coluna do projeto é **argumento explícito** (`ProjetoCurso.id` × `RevisaoSCORM.projeto_id`): adivinhá-la exigiria inspecionar o `select`, e errar ali vazaria dado de outro cliente sem levantar erro nenhum. **Travado por teste em `testar_rotas`** (6 asserções): o fixture ganhou um **segundo projeto, de outro cliente, sem vínculo** — sem ele um filtro quebrado passaria verde, porque tudo que existe seria visível para todos. As asserções exigem que seletor e lista concordem, que o Admin veja os dois **e que a diferença entre admin e comum exista** |
| ARQ-3 | `mypy` (ou pyright) em modo gradual na CI — começar por `app/services/ia.py` e `app/core/` | dívida nova | M | CI roda type-check nos módulos anotados; lista de módulos cresce por PR |

**Não fazer esta semana:** ARQ-1 inteiro. É o item mais arriscado do plano (mexe no
módulo que faz tudo) e a nota de arquitetura já é 8,0 — o retorno está nas outras
dimensões. Se sobrar tempo, extrair **um** formato (SRT, o mais isolado) como prova.

## 3. Robustez do pipeline (7,0 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ~~**ROB-1**~~ ✅ | **E2E com dublê de IA na CI**: upload → worker (chamado em processo, sem Celery) → apontamentos → triagem → aplicação → pacote. É o `testar_fluxo.py` sem custo e sem infra | §13.3 ("o caminho ponta a ponta continua sem teste automatizado") | M | ✅ **2026-08-03.** `scripts/testar_e2e.py`, **68 verificações**, na CI: PPTX, **DOCX** e SRT, com conferência do arquivo entregue byte a byte, trilha de auditoria das quatro ações e aritmética de custo dentro do pipeline real. Sem Celery, sem Redis, sem rede. **O critério "quebra se qualquer elo quebrar" foi provado por mutação** — quatro mutações no código, todas acusadas (registro no cabeçalho do script). **A primeira mutação passou verde**, e foi o que revelou a lacuna: com só PPTX e SRT o teste não enxergava a regressão de 2026-08-02, porque no PPTX o `arquivo` varia por slide. Daí o fixture de DOCX, onde `arquivo` e `elemento` são constantes — a condição exata do defeito |
| ~~**ROB-2**~~ ✅ | **Cobertura de `ancoragem.py`**: CRLF, multibyte, âncora no primeiro/último byte, âncora duplicada, texto novo maior/menor que o original | A.4 (é o módulo que escreve no pacote do cliente) | P–M | ✅ **2026-08-03.** Seção 9 do `testar_aplicacao.py`; o script foi de 18 para **89 verificações** e `ancoragem.py` de **47,7% para 96,6%** — a meta era 70%. O ponto de partida também corrigiu a auditoria: ela registrava 30%, e a medição do TST-2 mostrou 47,7%. Além dos casos pedidos: intervalo vazio (`ini==fim`), posição negativa que **não** pode virar índice do fim, posição gravada como texto (`"0"`), a aspa simples do achado V.1 (`d'agua`), as duas recusas do `.srt`, JSON dentro de string JavaScript (Storyline) e a fronteira em que dois intervalos **se encostam** sem conflitar. **Piso do módulo subiu de 45% para 90% no mesmo dia** — piso que fica atrás da realidade para de acusar queda |
| ROB-3 | Checkpoint/retomada por lote: revisão que caiu no lote 7 de 12 retoma do 7, não do 1 | seção 9 item 1 da auditoria (resíduo do W.1: janela de cobrança dupla) | M–G | Derrubar o worker no meio (teste com dublê) e religar não repete lote pago nem duplica apontamento |
| ~~**ROB-4**~~ ✅ | Watchdog: revisão sem sinal de vida do worker aparece na tela como "possivelmente travada" antes dos 45 min do abandono | O.2 (família) | P | ✅ **2026-08-04.** Aviso em **5 min** (`REVISAO_MINUTOS_SILENCIO`), na cor de aviso e não de erro. **A segunda metade do critério é a difícil, e ela exigiu mudar o worker:** medir "detalhe parado" acusaria a análise visual de 173 telas, que gravava `"Analisando as telas"` **uma vez** para ~15 minutos de trabalho legítimo — o watchdog cairia justamente sobre a revisão mais ocupada. Então o detalhe passou a ser **por lote** (`Analisando telas: lote 3 de 44`), a captura passou a reportar **por tela** (`renderizar_pacote(..., ao_capturar=)`, callback — o renderizador não conhece Redis nem revisão) e `progresso.py` ganhou `tocar()` + `segundos_de_silencio()`. Duas fontes, nesta ordem: batida do worker; e, quando não houve batida nenhuma, a **idade da revisão** — que cobre o caso mais comum de todos, o worker fora do ar com a tarefa parada em `Pendente`. 14 asserções em `testar_falhas` |

## 4. Banco de dados (7,0 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ~~**BD-1**~~ ✅ | **Ligar `PRAGMA foreign_keys` em toda conexão SQLite** (event listener no engine) | A.2 (FKs decorativas em dev) | **P** | ✅ **2026-08-02.** `foreign_key_check` numa cópia **antes** de ligar: **zero órfãos** — nenhum dado precisou de correção. Listener na classe `Engine`, só SQLite. `scripts/testar_banco.py` (30 verificações, na CI) prova o pragma =1, a recusa da FK órfã, o RESTRICT e o CASCADE. **Efeito colateral tratado:** `alembic/env.py` desliga a FK durante a migração (o `render_as_batch` recria tabela) |
| ~~BD-2~~ ✅ | Índices: composto `(usuario_id, status)` em revisões, `(revisao_id, status)` em apontamentos, e índice por `projeto_id` em `usuarios_projetos` | D.3, D.4 | P | ✅ **2026-08-02**, migração única `4961ce7f09c5`. `EXPLAIN QUERY PLAN`: teto de simultâneas virou `COVERING INDEX ix_revisoes_usuario_status (usuario_id=? AND status=?)`; triagem virou `ix_apontamentos_revisao_status (revisao_id=? AND status=?)`. O de `projeto_id` **não muda o plano com 1 vínculo** (tabela pequena demais) — com volume, troca o *skip-scan* por busca direta |
| ~~BD-3~~ ✅ | Backup automatizado do banco: cópia diária com `PRAGMA integrity_check` + retenção de 7 dias | I.6 | P | ✅ **2026-08-03.** `scripts/backup.py`, agendável. Três decisões que fazem a diferença: cópia pela **API do SQLite** (`Connection.backup()`) e não `shutil.copy` — copiar arquivo com o worker escrevendo pode gravar página pela metade, e o resultado é um arquivo de tamanho plausível que só falha no dia do uso; **verificação na cópia** (`integrity_check` **e** `foreign_key_check`, que passou a importar com o BD-1) com a cópia ruim sendo **apagada** e o script saindo com erro, porque arquivo corrompido com nome de backup é pior que nenhum; e retenção que **nunca apaga a última cópia** — se o agendamento parar por duas semanas, a retenção não pode remover a única cópia existente antes de a nova ser verificada. Confere também as contagens contra a origem |
| BD-4 | Guia grava consumo de IA no banco (em 2026-08-03 o consumo ia apenas para o log) | O.8 | P | Colunas de consumo no guia; painel de custos soma guias |

**Atenção no BD-1:** ligar FK num banco que viveu sem enforcement pode revelar órfãos
históricos. Rodar `PRAGMA foreign_key_check` ANTES, na cópia, e tratar o que aparecer.
*Resultado em 2026-08-02: cópia conferida, `integrity_check` **ok** e `foreign_key_check`
**vazio** — nenhum órfão nas 14 tabelas. Não houve dado a tratar, e o pragma foi ligado sem
ressalva. Contagens idênticas antes e depois da migração (39 revisões, 812 apontamentos,
158 logs de auditoria).*

## 5. Testes e CI (6,5 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ~~**TST-1**~~ ✅ | `testar_auth.py` (= SEG-3, contado uma vez) | A.3 | P–M | ✅ **2026-08-02** — 96 verificações na CI, entre `testar_marca` e `testar_admin` (primeiro quem entra, depois o que pode fazer). Ver SEG-3 |
| ~~**TST-2**~~ ✅ | **Cobertura medida na CI**: `scripts/medir_cobertura.py`, roda na CI e **falha se a cobertura de `app/` cair abaixo do piso** | §13.1 | P–M | ✅ **2026-08-03.** Um processo por script (metade da configuração deste sistema é lida no import — rodar os 27 juntos mediria um ambiente que nenhum script pediu) e **`sys.monitoring` em vez de `settrace`**: além de mais rápido, não é *por thread*, que é exatamente o motivo pelo qual a auditoria teve de **descartar uma medição inteira** (routers em 0% porque as threads do `TestClient` não eram instrumentadas). **O piso previsto era 40%, a partir dos 41% da auditoria; a primeira execução deu 81,1%** — a suíte havia crescido de 15 para 26 scripts, entre eles o `testar_auth` (que tirou `auth.py` de 0% para **92,3%**) e o `testar_e2e`. Piso de 40% nunca acusaria nada, então ficou em **75%**, ~6 pontos de folga. Mais **pisos por módulo** (TST-5) para os dois que escrevem no arquivo do cliente. Provado que dispara: rodar um subconjunto derruba a cobertura e o script sai com código 1 |
| ~~TST-3~~ ✅ | E2E com dublê (= ROB-1, contado uma vez) | §13.3 | M | ✅ **2026-08-03** — ver ROB-1. A CI passou de 25 para 26 scripts e de 1.020 para 1.088 verificações |
| TST-4 | Lint de `innerHTML` (= SEG-2) | A.1 | P | ver SEG-2 |
| TST-5 | Metas de módulo: `ancoragem.py` ≥70% (ROB-2), `auth.py` >0% (SEG-3), `upload.py` ≥40% (hoje 6% — o E2E do ROB-1 puxa isso de graça) | §13.1 | — | tabela de cobertura da CI confirma |
| **TST-6** | **Subir `actions/checkout` e `actions/setup-python`** — as duas declaram **Node 20**, que a GitHub esta aposentando, e o runner ja as esta **forcando para o Node 24** (aviso na execucao de 2026-08-27). Nada do projeto usa Node em execucao: sao as acoes da propria GitHub. Medido no mesmo dia: estamos em `checkout@v4` e `setup-python@v5`; os majores atuais sao **v7.0.1** e **v7.0.0**, os dois com `using: node24` | aviso da CI, 2026-08-27 | P | a execucao fica verde **sem o aviso**, e a suite continua com o mesmo numero de passos. **Adiado de proposito para depois do lancamento de 31/08**: sao tres majores de salto em cada acao (o `checkout` ja mudou padroes entre majores), e a CI e justamente o instrumento em que confiamos na semana da estreia — trocar a regua na vespera nao se paga por um aviso que hoje nao quebra nada. **O risco de adiar esta declarado:** quando a GitHub remover o Node 20, a CI vira vermelha sozinha, sem ninguem ter mexido em nada — a mesma forma do Edge que apareceu no runner em 2026-08-05 e caducou uma premissa nossa. Reverter e duas linhas |

## 6. Operacional (6,0 → 7,0)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ~~**OPS-1**~~ ✅ | **Religar o teto de custo**: preencher `IA_PRECOS_USD` com preço de tabela do `gemini-3.5-flash` (conferido na página oficial do Google na data, como foi feito para a Anthropic em 30/07) e definir `IA_TETO_USD_*` | O.6 — **hoje NÃO há teto nem estimativa: o sistema aceita upload ilimitado sem somar um centavo** | **P** | ✅ **2026-08-02.** Preços conferidos nas páginas oficiais na data: `gemini-3.5-flash` **US$ 1,50/9,00** por milhão (entrada/saída, cache 0,15), `gemini-3.5-flash-lite` 0,30/2,50, `claude-sonnet-5` 2/10, `claude-opus-5` 5/25. Teto de **US$ 50/mês por provedor**, verificado em execução (`teto_do_provedor` devolve 50,0; `calcular_custo` recalcula as 4 revisões do Gemini em **US$ 0,5071**, ~US$ 0,13 cada — US$ 50 comporta ~380 revisões de texto). É rede de segurança contra engano, não cota de trabalho. **Prazo com data:** `claude-sonnet-5` está em preço promocional **até 31/08/2026**; em 01/09 vai a US$ 3/15 e o `.env` precisa ser atualizado, senão a estimativa fica 33% abaixo da real. Backup do `.env` criado antes da edição |
| ~~OPS-2~~ ✅ | `verificar.bat` ganha checagem de worker DUPLICADO (dois workers na fila = a pegadinha das revisões #34/#36) | v2.1 §4.1 | P | ✅ **2026-08-03.** O diagnóstico já contava os workers e **tratava qualquer número como sucesso**. Agora `>1` vira aviso com o PID de cada um (vindo de `inspect().stats()` — o `ping` devolve só o nome do nó, e com dois workers na mesma máquina os nomes são iguais, o que não ajuda a escolher qual fechar) |
| OPS-3 | Rotação de log do worker + API (hoje o log cresce sem limite no terminal) | higiene | P | Log em arquivo com rotação; instrução no CLAUDE.md |
| OPS-4 | **Deploy de homologação**: uma máquina (ou container) fora do notebook, com HTTPS (SEG-6) e segredos fora de pasta sincronizada (SEG-5) | P0.3 + I.2 — os dois "Altos" de infra abertos desde julho | G (e decisão de negócio) | Sistema acessível por URL interna da Revvo; `.env` do notebook deixa de ser o de produção. **Ver o roteiro em duas etapas na §6c** |
| OPS-5 | Migrar a chave do Gemini da conta pessoal para conta da empresa | dívida registrada no P7 do BACKLOG | P (quando a conta existir) | Chave nova em projeto da empresa, Tier 1 confirmado; pessoal revogada |
| ~~**OPS-6**~~ ✅ | **`.env` reproduzível** | I.3, ampliado | P | ✅ **2026-08-03, e o buraco era o dobro do registrado.** O achado dizia "12 variáveis faltam no `.env`"; a conta pelo **código** mostrou o oposto e maior: `app/` lia **58** variáveis e o `.env.example` documentava **31**. As 27 ausentes eram blocos inteiros — todo o `RENDER_*` (7), todo o `IA_VISUAL_*` (6), **todos os limites que contêm o SSRF** do baixador (5) e o critério de minificado. Não era o `.env` atrasado em relação ao exemplo: era o **exemplo** atrasado em relação ao código. `scripts/verificar_env.py` na CI, pela árvore sintática (busca textual acharia `getenv` em comentário e docstring — este projeto tem prosa demais para isso), nos **dois sentidos**, com autoteste das 3 formas de leitura e das armadilhas. Nome montado em execução (`IA_TETO_USD_<PROVEDOR>`) tem prefixo declarado; sem isso o lint mandaria apagar a chave que liga o teto de custo. A metade local — `.env` da máquina × exemplo — entrou no `verificar.bat`, porque `.env` não é versionado e um portão de CI que dependesse dele seria verde ou vermelho conforme a máquina |

~~**OPS-1 é o item mais urgente do plano inteiro** depois do SEG-1: o sistema está
rodando com IA paga e **nenhum freio de custo ativo**.~~ — resolvido em 2026-08-02.
**Fica um lembrete com data: trocar o preço do `claude-sonnet-5` em 01/09/2026.**

## 6b. Achados de uso real (2026-08-02) — dimensão nova

Nasceu dos dois relatos do responsável no mesmo dia. Não estavam no plano porque
ninguém sabia que existiam; ver [v2.2](../requisitos/REQUISITOS-v2.2.md).

| ID | Item | Situação |
|---|---|---|
| **USO-1** ✅ | **Cobertura declarada na tela**: o relatório diz o que foi revisado, o que **não** foi (com o motivo) e **onde o ajuste entra**. Deriva do que já está gravado — sem coluna nova — e por isso **vale retroativamente** | ✅ 2026-08-02, `testar_cobertura.py` (38) |
| **USO-2** ✅ | **`tela_estimada` estava NULA em 100% dos 812 apontamentos.** Extrator de tradução passou a gravar o nome real da tela (987/987 fragmentos); demais formatos derivam do caminho ("Slide 10", "Pagina 2235"), o que vale para o histórico | ✅ 2026-08-02 |
| **USO-3** ✅ | **Ocorrências colapsadas no DOCX**: a chave `(arquivo, elemento)` tinha um único valor possível num DOCX, então 30 ocorrências viravam 1 e o pacote corrigia 1 lugar dizendo "1 de 1 aplicado". A chave passou a ser a **âncora** | ✅ 2026-08-02 |
| **USO-4** ✅ | **Seletor explícito de cliente** ("Cadastrando para"), lido pelos 4 formulários; a lista mostra **qual** cliente cada regra alcança | ✅ 2026-08-02 |
| **USO-5** ✅ | **Botão de gerar pacote também no rodapé** da tabela, espelhando o estado do topo | ✅ 2026-08-02 |
| ~~USO-6~~ ✅ | **Reprocessar** para que os apontamentos ganhem o nome da tela | ✅ 2026-08-02, revisão **#40**: 103 de 105 (98%) com nome de tela |
| ~~USO-7~~ ✅ | **Análise visual no Word de tradução** (`IA_VISUAL_ATIVA=1`) | ✅ 2026-08-02: **US$ 0,0077/tela**, achou "ç" solto e bordas verdes que a revisão de texto não vê |
| ~~USO-8~~ ✅ | **Print da tela em cada apontamento**, servido por rota autenticada a partir do material original | ✅ 2026-08-02: 98% dos apontamentos; travessia de caminho barrada por lista branca de referências gravadas |
| ~~USO-9~~ ✅ | **Renderizador headless (P3, fatia 1)** — construído, testado **e ligado ao pipeline** (`_montar_telas`, para SCORM / `.zip` de web / link) | ✅ 2026-08-02; escopo e limites em [v2.3 §4](../requisitos/REQUISITOS-v2.3.md). **O texto "não ligado ao pipeline" ficou nesta linha até 2026-08-03** — era verdade quando a fatia foi escrita, deixou de ser horas depois, no mesmo dia |
| ~~USO-10~~ ✅ | **Consumo de IA somava errado**: 3 etapas, só a última ficava gravada — o teto do OPS-1 subestimava o gasto em 12× | ✅ 2026-08-02, `testar_custos` (58) |
| ~~USO-11~~ ✅ | **Um 503 transitório descartava a análise visual inteira**, já paga | ✅ 2026-08-02: lote que falha vira parcial, os anteriores ficam |
| ~~USO-12~~ ✅ | **O lint de XSS varria só 68% do JavaScript** e imprimia verde | ✅ 2026-08-02: 44 → 88 interpolações, 7 achados que estavam invisíveis |
| ~~USO-14~~ ✅ | **Escolha do que revisar no upload** (texto / telas / parecer), por revisão | ✅ 2026-08-02, migração `b7e4c91d20a5`, `testar_escopo.py` (18); provado na revisão #41 |
| ~~USO-15~~ ✅ | **`scripts/capturar.py`**: ver os prints do renderizador sem gastar IA | ✅ 2026-08-02 |
| ~~USO-16~~ ✅ | **Experimento de navegação** no curso real: dá para capturar as 67 telas? | ✅ 2026-08-02: **dá** (122 s), mas **não é generalizável** e **20,5% do texto não cabe na captura** — ver [v2.3 §4.2b](../requisitos/REQUISITOS-v2.3.md) |
| USO-17 | **Subir o padrão de `IA_VISUAL_MAX_TELAS`** (60 no código, abaixo das 67 telas do curso real — as cortadas seriam `report`/`panorama`/`end`, as de mais conteúdo) | ⬜ decisão de custo: subir o teto sobe a fatura |
| USO-18 | **Levar à equipe do motor da Revvo**: um `?telas=todas` no próprio curso torna a captura trivial e resistente a mudança de versão. Mesmo formato do FEAT-4 (endpoint do Builder) | ⬜ conversa, não código |
| USO-19 | **Texto que não cabe na captura**: decidir se vale rolar em tiras (67 → ~86 imagens, `report` vira 12 tiras) e o que fazer com achado repetido na mesma tela | ⬜ design de produto |
| USO-13 | **Corrigir a promessa do P3 no `CADERNO-DEFINITIVO.md` e no `BACKLOG.md`**: os dois dizem que renderizar destrava "botão funciona", "vídeo dá play" e "modal abre". Captura de tela destrava **texto×imagem** e mais nada — o resto é interação | ⬜ antes de virar material de apresentação |

## 6c. Onde o sistema vai morar — roteiro em duas etapas (2026-08-03)

Escrito porque a pergunta foi feita e a resposta não pode viver só numa conversa. A
decisão registrada do responsável: **por ora a máquina dele; servidor e banco depois, se
for necessário.** Isso é uma decisão legítima e barata — e muda o plano de um jeito útil:
**a Etapa 0 abaixo não depende de servidor nenhum e fecha metade dos dois achados de
infraestrutura.**

### Etapa 0 — endurecer o que já existe (agora, sem comprar nada)

| # | O que fazer | Por que | Esforço |
|---|---|---|---|
| 0.1 | **Apagar a pasta antiga no OneDrive** (`OneDrive\Desktop\...`), depois de conferir que nada de único vive lá | É onde o `.env` com a chave de IA e o `SECRET_KEY` seguem replicados pela nuvem. É a metade do I.2 que não precisa de infraestrutura | P |
| 0.2 | **Rotacionar as duas chaves de IA e o `SECRET_KEY`** | Rotação nunca foi testada — e "não sei rotacionar" é pior que "a chave vazou". Janela barata: a Anthropic está fora do caminho crítico hoje (§1, SEG-5). Trocar o `SECRET_KEY` **desloga todo mundo**, então é para fazer num momento escolhido, não de surpresa | P |
| 0.3 | **Sair do `.env` em texto puro para o cofre do próprio Windows** (variável de ambiente do usuário ou DPAPI), mantendo o `.env` só para valores não secretos | Cofre "de verdade" (Key Vault, Vault) é decisão de nuvem; isto não é, e já tira o segredo de um arquivo que qualquer script, backup ou sincronização copia inteiro | P–M |
| 0.4 | **OPS-6** (`.env` reproduzível) | Hoje a máquina onde a Fase 2 foi medida **não é reproduzível a partir do repositório**: três variáveis existem só ali. Sem isso, o dia do servidor começa com um sistema que se comporta diferente e ninguém sabe por quê | P |
| 0.5 | **BD-3** (backup automatizado com `integrity_check`) | Um único arquivo `.db` num notebook é o retrato mais fiel do risco atual. Hoje o backup é manual, feito antes de migração | P |
| 0.6 | **OPS-3** (rotação de log) | Log só existe no terminal aberto; fechou a janela, perdeu o histórico da falha | P |

**HTTPS (SEG-6) fica fora da Etapa 0 de propósito.** Em `127.0.0.1` o tráfego não sai da
máquina, e certificado autoassinado em `localhost` treina as pessoas a clicar em "avançar
mesmo assim" — que é o hábito exato que o HTTPS existe para não criar. **A regra a
registrar:** no minuto em que a URL deixar de ser `127.0.0.1`, TLS passa a ser obrigatório,
sem exceção de "é só interno".

### Etapa 1 — quando houver servidor (o que perguntar antes de escolher)

Não é decisão técnica pura; são quatro perguntas de negócio, e cada resposta muda o
tamanho do trabalho:

| Pergunta | Por que ela decide | Impacto se a resposta for "sim" |
|---|---|---|
| **Vai ficar dentro da rede da Revvo ou na internet?** | Interno permite adiar login corporativo e WAF; exposto na internet não | Exposto: HTTPS obrigatório, SSO (FEAT-11) sobe de prioridade, rate limit em mais rotas |
| **Quantas pessoas usam ao mesmo tempo?** | O SQLite aguenta uso de uma pessoa por vez com folga; **escritor concorrente é o limite dele**, não o volume de dados | Mais de ~2 pessoas revisando junto: migrar para **Postgres** — o caminho já está no `.env.example` e as migrações rodam nos dois. Some de brinde a divergência de enum/FK entre dev e prod |
| **Conteúdo de cliente fica no servidor por quanto tempo?** | Hoje a retenção é de 30 dias por configuração, num disco não criptografado | Contrato exigindo criptografia em repouso: disco criptografado no servidor (RNF-006), que é configuração de máquina, não de código |
| **Quem opera quando falhar?** | Hoje é o responsável técnico, e o manual está na cabeça dele | Outra pessoa: **DOC-3** (guia de operação de 1 página) passa de "bom ter" a pré-requisito |

**Ordem recomendada quando a etapa 1 começar:** Postgres → HTTPS → segredos no cofre da
plataforma → deploy → DOC-3. E o `.env` do notebook **deixa de ser o de produção** no
primeiro dia, não no último: dois ambientes lendo o mesmo arquivo de segredo é o jeito
mais rápido de um deles apagar o outro.

## 6d. Execução dupla — o que exatamente precisa ser definido (2026-08-03)

A pendência existe desde 2026-07-26 e está travada por não ter sido enunciada como
decisão. São **quatro** definições, e as duas primeiras dependem do gabarito:

| # | O que definir | Por que não dá para chutar |
|---|---|---|
| 1 | **A segunda passada acha erro ou acha ruído?** | Está medido que uma execução encontra ~55% do que três encontram, e que os achados **graves** aparecem nas três. Ou seja: a variação está na margem. Sem o gabarito não se sabe se os 45% restantes são erro verdadeiro que escapou ou apontamento marginal que o revisor rejeitaria |
| 2 | **Quantas passadas** — 2 ou 3 | A terceira custa o mesmo que a segunda e rende menos (medido: +47% na segunda, +80% acumulado na terceira). A resposta depende de #1 |
| 3 | **Quem decide, e quando** — política fixa da casa, escolha por projeto, ou caixa no upload ao lado das que já existem | Hoje já existe o lugar natural: as caixas de escopo por revisão (texto/telas/parecer). Uma quarta caixa "revisar duas vezes" cabe ali sem migração — `escopo_json` foi feito para isso |
| 4 | **O que a tela mostra quando o mesmo trecho vem das duas passadas** | A união é automática por conteúdo, mas o revisor precisa saber se "achado que apareceu nas duas" vale mais que "achado que apareceu numa". É informação de confiança, e hoje o relatório não tem esse campo |

**E há um pré-requisito de código que não é decisão:** *revisar de novo* não existe.
`AcaoAuditoria.REVISAO_REPROCESSAR` está no enum desde julho **sem um único chamador**, e
hoje o jeito de rodar outra vez é subir o arquivo de novo — o que produz duas revisões
separadas, sem união. Está registrado como **FEAT-13**.

**Recomendação:** não decidir agora. Definir #3 e #4 sai de graça junto do FEAT-13; #1 e #2
esperam o gabarito — a fonte que responde "os achados a mais são bons?", e não há
substituto para ela.

## 7. Documentação (8,5 → manter)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ~~**DOC-1**~~ 🟡 | **Caça a afirmações que envelhecem**: varrer os `.md` por afirmações fixas sobre estado ("nunca rodou", "não existe", "X verificações") e trocar por consulta ou por afirmação datada | §13.3 (duas afirmações viraram falsas em silêncio) | P | 🟡 **2026-08-03, os documentos de negócio.** Sete correções, e **a mais grave era a mais visível**: o `RELATORIO-EXECUTIVO.md` §5.2 — intitulada "principal risco de escopo do projeto" — dizia *"o sistema não atende clientes que usam Storyline"* e tratava P2.1/P2.2 como pendentes. Os dois fecharam em **2026-07-26**, e Storyline é hoje a origem **melhor coberta**. A frase sobreviveu sete dias num documento de apresentação à diretoria. Também: §6.1 dava três pendências já fechadas (Alembic, WCAG, teto), §6.3 e §7 listavam decisões já tomadas, o `CADERNO-DEFINITIVO.md` dava RF-044 a RF-047 como "não iniciado" (os quatro andaram, e o RF-045 **rodou com IA real**) e o `RESUMO-E-CUSTOS` dizia "teto desligado" e "Gemini não testado com dado real". **Falta:** varrer os `.md` de `docs/tecnico/` com o mesmo critério |
| ~~**DOC-2**~~ ✅ | Contagem de verificações em UM lugar só (CLAUDE.md), demais documentos apontam para lá | as contagens divergiram 3 vezes nesta semana | P | ✅ **2026-08-03, e virou verificação em vez de acordo.** `verificar_docs.py` passou a **recusar contagem de verificação sem data** nos 7 documentos vivos (o `CLAUDE.md` é a fonte e fica de fora; os adendos datados de `docs/requisitos/` também, porque o número deles já é datado pelo cabeçalho e reescrever histórico para satisfazer um lint seria o inverso do que ele quer). **A regra se autotesta com 7 casos antes de varrer** — e foi o autoteste que encontrou a segunda forma de afirmar contagem: as tabelas escrevem `` `testar_rotas.py` (38) ``, número **sem** a palavra "verificação" ao lado. Um lint que só procurasse "N verificações" passaria verde exatamente sobre a tabela que mais divergiu. Achou 19 pontos; os **rótulos dos passos da CI perderam o número** (quatro estavam errados ao mesmo tempo, e cada script já imprime a própria contagem) |
| DOC-3 | Guia de operação de 1 página para quem não é o responsável técnico: como subir, como ler a tela de falha, o que fazer em cada mensagem de erro nova | O.1–O.3 (as mensagens agora existem; falta o manual de resposta) | P | Uma pessoa de conteúdo resolve "sem crédito" e "worker parado" sem chamar o responsável |

## 8. Melhorias e novas features

Dimensão nova, a pedido. Separada em **destravar valor já construído** (barato,
o código existe) e **construir valor novo**.

### 8a. Destravar o que já existe

| ID | Item | O que destrava | Esforço | Observação |
|---|---|---|---|---|
| ~~**FEAT-1**~~ ✅ 💰 | **Ligar a análise visual num curso real** e medir custo/qualidade no DOCX de 173 telas | A Fase 2 inteira — o código estava pronto e nunca havia rodado com IA real | P (rodar) | ✅ **2026-08-02: US$ 0,0077 por tela**, US$ 1,33 no curso de 173. Achou um "ç" solto sob o título em 3 telas e bordas verdes nos ícones — defeitos que não existem no texto |
| **FEAT-2** 💰 | **Parecer andragógico em material real** e calibrar: as evidências citam ESTE curso ou saíram genéricas? | O prompt apertado nunca foi exercitado pago | P (rodar) | 🟡 O parecer **rodou** (US$ 0,062 na revisão #40), mas **ninguém leu critério a critério** para julgar se a `evidencia` é do curso ou genérica. É leitura humana, não código |
| FEAT-3 | **Parecer no XLSX**: hoje o parecer só existe na tela; anexar como aba no relatório exportado | Revisor manda o parecer para o cliente sem print de tela | P | Aba "Parecer" com critério, situação, evidência e recomendação |
| FEAT-4 | **Builder da Revvo — endpoint próprio**: levar à equipe do Builder o contrato registrado na v2.0 §4.9 (inventário JSON + conteúdo por página) | Aposenta as ~40 linhas de engenharia reversa marcadas como TEMPORÁRIAS | conversa + P | Quando existir, o reconhecedor atual sai |
| FEAT-5 | Guia de estilo >23 MB via Files API da Anthropic (500 MB) — **só quando houver crédito Anthropic de novo** | Guias grandes hoje são recusados com explicação | M | Limite de 600 páginas continua; declarar na tela |

### 8b. Construir valor novo

| ID | Item | Por quê | Esforço |
|---|---|---|---|
| FEAT-6 | **Notificação de conclusão** (e-mail ou webhook Teams/Slack): revisão de curso grande leva minutos — ninguém deveria ficar olhando a barra | A tela de "processando" é hoje o único aviso | M |
| FEAT-7 | **Comparação lado a lado** na triagem: trecho original e sugestão com diff destacado por palavra (hoje é texto corrido) | Acelera a decisão do revisor, que é o gargalo humano do fluxo | M |
| FEAT-8 | **Dashboard de qualidade por cliente/projeto**: apontamentos por severidade ao longo do tempo, taxa de aceite das sugestões, custo por revisão | Transforma o histórico (36 revisões, 558 apontamentos) em argumento comercial da Revvo | M |
| FEAT-9 | **Lote de arquivos**: subir N roteiros de uma vez (um curso real tem vários DOCX/SRT) e receber um relatório consolidado | Hoje é um upload por arquivo — atrito para o caso de uso mais comum da Fase 1 | M–G |
| FEAT-10 | **Fase 4 do roadmap** (vídeo + transcrição): revisar SRT junto do vídeo, com IA visual amostrando frames | Já é o próximo marco do roadmap oficial | G (planejar antes) |
| FEAT-11 | **Login corporativo (Microsoft/SSO)**: a Revvo usa Microsoft 365; senha própria é atrito e risco | Elimina gestão de senha local; pré-requisito prático para abrir a mais usuários | M–G |
| FEAT-12 | **Taxa de aceite por regra**: quantas sugestões de cada regra o revisor aceita/rejeita — regra com aceite baixo é regra ruim ou mal escrita | Fecha o ciclo do P1.5: hoje regras entram, mas nada mede se ajudam | M |
| ~~**FEAT-13**~~ ✅ | **Revisar de novo e unir os achados** — resolvido por outro caminho que o previsto aqui. `AcaoAuditoria.REVISAO_REPROCESSAR` ganhou chamador no **M15** (reconciliador, 2026-08-15), e a **união** chegou em 2026-08-28 dentro da própria revisão: a revisão de texto faz duas passadas e une por concordância exata, em vez de exigir duas revisões separadas | A pendência de negócio mais antiga (§6d) está **fechada**: o padrão é duas passadas, o custo dobrou com a decisão declarada, e achado visto por uma passada só é rebaixado para decisão individual | ✅ 2026-08-28 |

---

## 9. Rodada de 2026-08-03 (tarde) — o arnês de medição e três achados

Nasceu da estratégia da semana: em vez de esperar o gabarito, construir o que faz
o gabarito ser barato de produzir. Os três achados abaixo apareceram **no caminho**,
nenhum estava no plano.

| ID | Item | Situação |
|---|---|---|
| **MED-1** ✅ | **Arnês do gabarito** (`scripts/gabarito.py`): `trechos` exporta os fragmentos extraídos para marcação **às cegas** (mede recall), `achados` exporta os apontamentos para julgamento explícito (mede precisão), `comparar` calcula os dois e **lista os erros que o sistema não achou** — que é o produto mais útil da medição. Dois arquivos e dois comandos de propósito: aba única deixaria quem marca os trechos ler os achados ao lado, e o recall passaria a medir concordância com a IA em vez de detecção independente | ✅ 2026-08-03, `testar_gabarito.py` na CI |
| **MED-2** ⚠️ | **A triagem NÃO serve de gabarito, e o número seria uma mentira confortável.** Medido no banco: 303 Aceito, **1 Rejeitado**, 613 Pendente → "precisão" aparente de **99,7%**. E a revisão #33 tem **210 apontamentos aceitos com 4 registros de auditoria de triagem** — as aceitações saíram de cliques na ação em massa, não de 210 julgamentos (no banco inteiro: 53 registros para 304 mudanças de status) | ⚠️ achado registrado; **o FEAT-12 herda o furo** (ver abaixo) |
| **ROB-5** ✅ | **A exportação do relatório podia falhar por causa do texto do cliente.** O `openpyxl` **levanta exceção** com caractere de controle numa célula (não substitui: recusa), e o exportador escrevia `trecho_original`/`sugestao`/`justificativa` sem filtro. Um curso com `\x0b` (tab vertical, que conversor de PDF produz) derrubaria o XLSX — que é o arquivo que o revisor manda para o cliente. Medido: **0 dos 917 apontamentos** têm o caractere hoje, e é por isso que nunca estourou e não havia sinal de que estouraria | ✅ 2026-08-03, `app/services/planilha.py` |
| **OPS-7** ⬜ | **O material original de TODAS as revisões já foi apagado — 41 de 41.** Os uploads moram em `SCORM_TEMP_DIR`, cujo padrão é a pasta temporária do **sistema operacional**; o Windows a limpa quando quer, sem nenhuma relação com a retenção de 30 dias que o produto promete. Efeito: "Gerar pacote revisado" (RF-035e) **não tem de onde extrair** em nenhuma revisão existente | ⬜ **decisão do Igor**: onde o material de cliente deve morar |
| **DOC-4** ✅ | **Lint de afirmação de capacidade sem data** — ver §7 | ✅ 2026-08-03 |

### O que o OPS-7 exige decidir (é decisão, não código)

O conserto técnico é uma linha: apontar `SCORM_TEMP_DIR` para uma pasta que não
seja a temporária do sistema. **A pergunta que não é técnica** é qual pasta —
porque ali dorme material real de cliente, e isso encosta nos achados I.2 e I.4:

| Opção | A favor | Contra |
|---|---|---|
| Pasta dentro do projeto (`dados-cliente/uploads/`) | simples; já há `.gitignore` para a pasta | põe conteúdo de cliente na pasta de desenvolvimento, que é exatamente o I.4 |
| Pasta fora do repositório (ex.: `C:\revvo-uploads`) | separa código de dado de cliente | mais um lugar para lembrar de apagar e de conferir permissão |
| Manter como está | nenhum trabalho | a promessa de 30 dias continua não sendo verdade, e o revisor descobre ao pedir o pacote |

Enquanto não houver decisão, duas coisas **já valem** (feitas em 2026-08-03): a
mensagem de erro deixou de ser *"Arquivo temporario nao encontrado no servidor"* e
passou a dizer o que fazer, e `verificar.bat` conta quantas revisões no prazo
perderam o material — perda silenciosa virando perda visível.

### Correção ao FEAT-12, por causa do MED-2

O FEAT-12 (taxa de aceite por regra: *"regra com aceite baixo é regra ruim"*) está
montado sobre a premissa de que Aceito/Rejeitado é julgamento por item. **Não é**,
enquanto existir ação em massa e a rejeição for 1 em 917. Construí-lo hoje
produziria um painel onde toda regra tem ~100% de aceite — e a leitura seria "todas
as regras são boas", que é o oposto de medir. Ele volta a fazer sentido depois de
uma rodada de triagem item a item (que o arnês do MED-1 agora sabe registrar
separadamente da triagem de trabalho).

---

## 10. Rodada de 2026-08-04 (tarde) — P0.8 no navegador, e os dois achados da manhã

Item 4 da semana. A auditoria da manhã (§14) deixou dois achados abertos e listou,
na §14.4, "teclado ponta a ponta, leitor de tela, reflow em 320 px e zoom 200%"
como o que ela não cobriu. Três dos quatro saíram do fonte para o navegador aqui.

| ID | Item | Situação |
|---|---|---|
| **A11Y-1** ✅ | **Acessibilidade com navegador** (`scripts/verificar_acessibilidade_navegador.py`): sobe a API numa porta de teste (8190-8199), abre o **Edge headless por CDP** e mede **teclado ponta a ponta** (2.1.1/2.1.2/2.4.3/2.4.7), **reflow em 320 px** (1.4.10) e **zoom 200%** (1.4.4) nas três telas do sistema, com tecla de verdade e **login sem mouse**. Cada detector se autotesta contra defeito plantado antes de medir a tela real | ✅ 2026-08-04, na CI (pulado onde não há Edge, **dizendo que foi**) |
| **A11Y-2** ✅ | **Seis defeitos reais de WCAG AA corrigidos.** O maior: **a barra de cabeçalho rolava de lado em 320 px em TODAS as telas pós-login** — 477 px medidos num viewport de 320, ou seja a página inteira com rolagem horizontal. Os outros três: o **modal do print** não levava o foco para dentro, **não o prendia** (do último controle o Tab caía em "Aceitar"/"Rejeitar" atrás do fundo escuro) e **não o devolvia** ao fechar. `aria-modal="true"` já estava lá e não resolve — ele fala com o leitor de tela, não com o Tab | ✅ 2026-08-04, validado por mutação |
| **A11Y-3** ⬜ | **Leitor de tela real (NVDA/VoiceOver).** É o que resta do P0.8, e continua sendo de humano: o que um leitor **anuncia**, e em que ordem, depende do mapeamento para a API de acessibilidade da plataforma e do modo de navegação, não do DOM | ⬜ **de humano**, declarado na saída do script |
| **N.3** ✅ | **`/status` afirmava duas coisas incompatíveis na mesma resposta.** `etapa`/`rotulo`/`terminal` eram derivados **antes** de `_encerrar_se_abandonada` e `status` relido **depois**. Correção de **ordem**, não de lógica. Travado pela rota, com o watchdog disparando, mais a invariante para os 10 valores do enum. Validado por mutação (5 vermelhas) | ✅ 2026-08-04, §8 do `testar_falhas` |
| **N.4** ✅ | **`progresso.py` de 52,1% para 97,9%**, e a situação original — *"aceito: exigiria Redis na CI"* — estava errada: o módulo fala com **quatro** métodos e um dicionário os implementa. Exercita o Redis fora do ar (as 7 funções, nenhuma pode levantar), o cliente inexistente, a batida ilegível e a batida no futuro. **Piso de módulo em 85%** | ✅ 2026-08-04, §9 do `testar_falhas` |

### O tropeço, e por que ele entra no plano

Das nove falhas da primeira execução, **três eram do próprio medidor** — e uma
delas era um **falso negativo**: acusou "as abas não andam com as setas" sobre um
`keydown` que a tela trata corretamente. A causa é específica de medir navegador e
vale registrada para a próxima vez:

> Quando o caminhamento por Tab passa do último controle, o foco sai da página
> para a interface do navegador. `elemento.focus()` continua mudando
> `document.activeElement` — e o script lê isso e acredita estar medindo —,
> `Tab`/`Enter`/`Escape` continuam chegando, e **as setas não chegam mais**.
> `Emulation.setFocusEmulationEnabled` não resolve; `Page.bringToFront` resolve.

É a **sexta** repetição da família que este plano já persegue, e a **segunda
seguida** em que o tropeço é de quem mede, não do produto (a primeira foi o
coletor de CSP do SEG-7). A regra que fica, agora aplicada a teclado: **toda
medição afirma primeiro que mediu.** Zero tecla vista deixou de ser "a tela não
reagiu" e passou a ser "a medição não mediu".

E, como no fixture de DOCX do ROB-1, **uma mutação passou verde** — o que revelou
qual metade da correção do cabeçalho sustenta o critério e qual é cosmética. As
duas justificativas escritas antes de mutar estavam erradas e foram corrigidas.

**A nota da auditoria não foi recalculada nesta rodada, de propósito:** Testes e
Robustez subiriam, e mexer na nota na mesma sessão que escreveu o código seria a
pior forma do conflito de interesse que a §14.0 declara.

## 11. Ortografia com base verificável (2026-08-05) — dimensão nova, a pedido

Pedido do responsável, com a palavra **crítico**: a revisão ortográfica deve ter o
**VOLP** como base. A pergunta que abriu a rodada foi *"de onde vem essa revisão?"*,
e a resposta medida no código é desconfortável:

> A base da revisão ortográfica é **uma frase** no system prompt
> (`tasks.py:1941` — *"grafia conforme o acordo ortografico vigente"*) e o
> conhecimento do modelo que estiver configurado. **Zero** dependência lexical no
> `requirements.txt`; **zero** ocorrência de "VOLP" na árvore. E `ORTOGRAFIA` está
> em `CATEGORIAS_OBJETIVAS`, ou seja: **é auto-aplicável — escreve direto no
> pacote do cliente**, sem segunda fonte. São 131 apontamentos de Ortografia no
> histórico, nenhum com precisão medida.

Hoje o provedor de texto é o **Gemini 3.5 Flash** (`.env`), então a autoridade
ortográfica do sistema é, na prática, a do Gemini — e trocar de provedor troca essa
base **sem que nada no sistema meça a diferença**.

### O que foi apurado sobre o acesso ao VOLP (2026-08-05)

| Fonte | Resultado |
|---|---|
| `academia.org.br/nossa-lingua/lingua-portuguesa` | **HTTP 403** para acesso automatizado |
| `servbib.academia.org.br/dlp/` | é o **DLP (Dicionário da Língua Portuguesa)** e a própria página diz que **não é o VOLP**. Meta de ~200 mil verbetes com **só os iniciais publicados** — dicionário incompleto usado como autoridade acusa palavra correta como erro |
| VOLP oficial (`busca-no-vocabulario`) | edição digital **2025-2026, +380 mil entradas**. **Sem API pública e sem download em massa**; o app oficial baixa a base uma vez |

**Conclusão registrada: não há caminho legítimo para consultar o VOLP em runtime.**
Raspar 380 mil verbetes de um site que devolve 403 é frágil e é problema de termos
de uso. O substituto é o **VERO / hunspell pt_BR** (LibreOffice, LGPLv3 + MPL,
3.2.15), **derivado do VOLP e não o VOLP** — e essa distinção tem de estar escrita
no relatório executivo, senão o produto promete conformidade normativa que não tem.

### Os itens

| ID | Item | Por quê | Esforço |
|---|---|---|---|
| **ORT-1** ✅ | **Camada determinística do Acordo Ortográfico**: lista **fechada** de grafias abolidas em 2009 (para, pela/pelo, polo, pera, coa + hiatos `ee`/`oo`: creem, leem, veem, deem, voo, enjoo, zoo, perdoo), junções (`tal vez`, `em bora`) e compostos hifenizados por **lista**, não por padrão | É a metade da ortografia que **não** precisa de IA nem de dicionário: é regra com resposta única. Custo zero, auditável, e sustenta `objetivo=true` sem depender de julgamento de ninguém | M |
| **ORT-2** ✅ | **Camada de dicionário (VERO/hunspell) como VETO, não como gerador**: palavra desconhecida vira apontamento `objetivo=false`; só é objetiva com distância **≤1** e **uma única** sugestão; lista branca por cliente. E, principalmente, **confere a IA**: correção que o VERO aceita perde o direito de ser auto-aplicável | Ataca o problema de origem — as 131 correções ortográficas do histórico foram escritas no pacote do cliente **sem segunda fonte** | M–G |
| **ORT-3** ⬜ | **`pra`/`né`/`tá` saem de Ortografia**: são registro, não grafia. Vão para `criterios_qualidade.tom` / `TipoRegra.PADRAO_ESCRITA`, com `objetivo=false`, e ligadas **por origem** (`.srt` da Fase 1, transcrição da Fase 4) | Curso com tom informal deliberado teria a voz reescrita sem ninguém pedir; depoimento e fala de personagem, destruídos. E como Ortografia isso seria **auto-aplicado** | P |
| **ORT-4** ⬜ | **Frase do resumo executivo**: *"É um revisor ortográfico e gramatical, sim"* (§ do `RESUMO-E-CUSTOS.md`) evoca corretor de Word — base fechada e determinística. Não é mentira (a linha seguinte diz que a revisão sai da IA), mas é a frase que sustentaria mal a pergunta de um cliente | P |
| **IA-2** ⬜ 💰 | **Anthropic × Gemini medido, não escolhido por intuição**: mesma revisão nos dois provedores, comparada contra gabarito. ~US$ 0,30 o experimento | O responsável perguntou se deve trocar. **Não há medição** — e a partir de **01/09/2026** o Sonnet 5 vai de US$ 2/10 para US$ 3/15, então a escolha passa a ser de dinheiro, não só de qualidade | P (rodar) — **bloqueado pelo P2.7** |

### Três armadilhas encontradas na proposta original, antes de escrever código

A arquitetura proposta pelo responsável (duas camadas, hunspell via Typo.js,
download na primeira revisão, "aplica a melhor sugestão com distância ≤3") está
certa no desenho e tem três pontos que **introduziriam defeito**:

1. **Acento diferencial abolido tem exceções que ficaram** — `pôde` (≠ pode),
   `pôr` (≠ por), `fôrma` (facultativo). A regra aplicada como *padrão* escreve
   `pôr`→`por`: **introduz erro em texto correto**. Daí a lista fechada do ORT-1.
2. **`por tanto→portanto` é falso positivo garantido** (*"trabalhou por tanto
   tempo"*), e **`mal + palavra` também** — `mal-entendido` (substantivo) e *"foi
   mal entendido"* (particípio) coexistem com sentidos diferentes. Compostos por
   lista, nunca por padrão.
3. **"Aplica a melhor sugestão, distância ≤3" somado a `CATEGORIAS_OBJETIVAS`
   destrói texto**: o dicionário não conhece Revvo, SCORM, Storyline, LMS, CAIXA
   nem nome de pessoa, e distância 3 numa palavra de 6 letras é metade dela.

E dois ajustes de implementação: **Typo.js é JavaScript** e o pipeline é Python
(o equivalente é `spylls`, Python puro, que lê `.aff`/`.dic` sem compilar nada —
o que importa no Windows); e **"baixa na primeira revisão" deve ser recusado** —
download em runtime sem hash fixado quebra a comparabilidade histórica e, se
falhar, *"nenhum erro ortográfico"* fica **indistinguível de "não verifiquei"**,
que é a família de defeito que este plano já persegue sete vezes. Dicionário
versionado no repositório, e ausência dele **falha alto**.

---

---

## 12. Rodada de 2026-08-05 — o que foi feito, e o que ela abriu

Detalhes em [v2.8](../requisitos/REQUISITOS-v2.8.md).

| ID | Item | Situação |
|---|---|---|
| **ORT-1** ✅ | Ortografia determinística do Acordo, sobre os fragmentos (herda a ancoragem, logo é aplicável). Padrão só para sequências abolidas; lista fechada para o resto — `pôde`/`pôr`/`fôrma` mantêm o acento, e uma regra por padrão as escreveria erradas | ✅ 2026-08-05, `testar_ortografia` (88), na CI |
| **ORT-2** ✅ | Dicionário VERO/hunspell (312.368 palavras, versionado) como **veto**. `suggest()` fora: devolve "Revivo" para "Revvo" e custou 1.948 s para 20 palavras. O valor está em **retirar a auto-aplicação** das correções da IA que o dicionário contesta | ✅ 2026-08-05, `testar_dicionario` (63), na CI |
| **VIS-1** ✅ | O print do SCORM passa a existir (era capturado, enviado à IA e **descartado** — 7 achados visuais sem imagem na #42), e a análise visual cai **67%** de custo: o token de imagem é por RESOLUÇÃO, não por tamanho de arquivo | ✅ 2026-08-05, `testar_imagem` (28), na CI |
| **ROB-6** ✅ | O watchdog media **duração**, não silêncio, e encerrou a #43 aos 45 min com 111 apontamentos prontos e US$ 1,02 pagos, mandando "envie o arquivo de novo". A medida certa existia desde o dia anterior e estava ligada só no aviso dos 5 min | ✅ validado por mutação |
| **ROB-7** ✅ | Achado visual era o único sem print (0 de 49, contra 59 de 61 no texto) | ✅ 2 linhas |
| **CI-1** ✅ | A CI verificava **11 de 39 passos** e desistia, há 5 execuções: o runner ganhou Edge e a condição de pulo ("não achei o executável") virou falha dura, abortando 26 passos que aparecem **cinza**. Os passos de navegador foram para o fim, **com a ordem verificada** — a trava é do dano, não da causa | ✅ run seguinte: 43 passos verdes |

### O que esta rodada ABRIU

| ID | Item | Por quê |
|---|---|---|
| **ORT-3** ⬜ | `pra`/`né`/`tá` saem de Ortografia para tom/padrão de escrita, `objetivo=False`, ligados por origem | Como Ortografia seriam **auto-aplicados**: curso com tom informal deliberado teria a voz reescrita, e depoimento de personagem destruído |
| **ORT-4** ⬜ | A frase *"É um revisor ortográfico e gramatical, sim"* do `RESUMO-E-CUSTOS.md` | Evoca corretor de Word — base fechada. Não é mentira (a linha seguinte diz que a revisão sai da IA), mas sustentaria mal a pergunta de um cliente |
| **A11Y-CI** ⬜ | Ligar a acessibilidade de verdade na CI | Possível agora (o `--no-sandbox` era o que faltava). Exige recalibrar limiares para as fontes do runner: é rodada de trabalho, não ajuste de três linhas |
| **VAL-1** ⬜ | **Exercitar ORT-1, a redução a 1280×720 e o print salvo numa revisão REAL** | Os três estão provados a custo zero, inclusive ponta a ponta com dublê. Nenhum foi exercitado com o fornecedor — e o ORT-1 **escreve no pacote do cliente** |

### A lição que generaliza, e ela é sobre condição de pulo

O CI-1 é a **sétima** repetição da família que este plano persegue, com uma volta
nova: o pulo não parou de provar que pulou — **o motivo dele caducou**.

> **Premissa sobre ambiente de terceiros não serve de condição de pulo.**
> *"Não há a ferramenta"* é uma afirmação sobre a máquina de outra pessoa, e ela
> muda sem avisar ninguém. `GITHUB_ACTIONS=true` é uma afirmação sobre **onde
> estamos**, que é do que a decisão realmente depende.

E o custo veio da **ordem**, não da causa: passo frágil no meio esconde tudo que
vem depois, porque passo que não roda aparece cinza e ninguém olha o cinza.

### O padrão dos sete defeitos desta rodada

Todos têm a mesma forma: **algo que afirmava mais do que sabia.** O prompt
afirmando conformidade ortográfica sem consultar nada; o watchdog afirmando
"ninguém está trabalhando" quando media duração; o achado visual afirmando um
problema sem mostrar onde; a rota afirmando `private` que era apagado; o script
afirmando "não há Edge" na máquina de outro; o resumo afirmando "por falta de
navegador" onde havia navegador; e o filtro de idioma afirmando "não é português"
sobre frase portuguesa cheia de erros.

Em todos, o custo não foi o erro — foi a **aparência de certeza**.


## Cronograma

### O que a proposta original previa para segunda e terça — e por que ela venceu

A primeira versão deste plano propunha a semana de **2026-08-03 a 08-07** começando por
SEG-1, SEG-2, OPS-1, BD-1, OPS-2 na segunda e SEG-3/4, BD-2, BD-3 na terça. **Nove desses
dez itens foram executados no domingo, 2026-08-02**, junto de doze achados de uso real que
não estavam no plano. Sobraram OPS-2 e BD-3.

Fica registrado em vez de apagado por dois motivos: é a prova de que a semana começou
adiantada, e porque **plano que descreve trabalho já feito como "a fazer" é a mesma classe
de defeito que o DOC-1 persegue** — a diferença é que aqui o documento envelheceu para o
lado otimista, não para o pessimista.

### Semana revisada (2026-08-03 → 08-07)

Critério da ordem, atualizado agora que os sangramentos fecharam: **primeiro o que a
próxima entrega vai afirmar em público** (documento de diretoria com afirmação falsa é
caro e barato de consertar), **depois o que ainda não é verificado**, depois **o que
ninguém mediu** — e o que depende de outras pessoas entra na fila delas **hoje**, não na
sexta.

| Dia | Bloco | Itens |
|---|---|---|
| **Seg (03/08)** | ✅ **Documentos + o pedido com prazo de terceiros** | DOC-1 (parcial: negócio), **DOC-2 fechado com lint**, USO-13, este cronograma. E o **gabarito (P2.7) assumido pelo responsável** — o item com maior tempo de espera do projeto entrou na fila dele no primeiro dia |
| ~~**Ter (04/08)**~~ | ✅ **Antecipado para segunda** | **ROB-1/TST-3 fechado em 2026-08-03**: E2E com dublê, 68 verificações, PPTX + DOCX + SRT, validado por mutação. Terça fica para **TST-2** (piso de cobertura) e **ROB-2** (ancoragem), que era o bloco de quarta |
| **Qua (05/08)** | Robustez fina | **ROB-4** (watchdog de detalhe), **ARQ-2** (fechar a metade que falta) e, se o TST-2 revelar módulo descoberto, subir o piso |
| **Qui (06/08)** | Endurecimento que não depende de ninguém | **Etapa 0 da §6c**: SEG-5 (rotação + apagar a pasta do OneDrive), OPS-6 (`.env` reproduzível), BD-3 (backup), OPS-2 (worker duplicado), OPS-3 (log com rotação), BD-4 |
| **Sex (07/08)** | Valor + medição da semana | FEAT-3 (parecer no XLSX), USO-17 (teto de telas no **código**, não só no `.env` desta máquina), ARQ-2 (fechar a metade que falta); **nova rodada de auditoria** pelo método da §13; levar OPS-4 (§6c) e FEAT-4 (Builder) para decisão |

O que **não** cabe na semana e fica agendado: ARQ-1 inteiro (fatiar `tasks.py` — se sobrar
tempo, extrair **só o SRT** como prova), ROB-3 (checkpoint por lote), FEAT-13 (reprocessar
com união — depende da decisão da §6d), Fase 4 do roadmap (vídeo: exige decisão de
fornecedor de transcrição antes de qualquer linha), FEAT-9/10/11.

### Itens com data no calendário

| Data | O que |
|---|---|
| ~~2026-08-07~~ | **Antecipada para 2026-08-04**: rodada feita, nota **7,8** (§14 da auditoria). **Continua valendo a ressalva, e ela ficou mais forte:** quem avaliou escreveu o código **horas antes**, então a §14.0 declara o conflito e entrega a evidência reproduzível em vez de pedir crédito. A confirmação externa segue pendente |
| **2026-08-31** | Último dia do preço promocional do `claude-sonnet-5` (US$ 2/10 por milhão) |
| **2026-09-01** | Trocar o preço no `IA_PRECOS_USD` para **US$ 3/15**. Sem isso a estimativa fica 33% abaixo da conta real. Hoje o impacto é só na estimativa — rodamos no Gemini —, e volta a ser dinheiro no dia em que houver crédito Anthropic |

## Quem é responsável por quê

| Item | Responsável | Registrado em |
|---|---|---|
| **P2.7 — gabarito de 5 pacotes** (lista de erros verdadeiros, para medir recall e precisão) | **Igor** — assumido explicitamente. O passo a passo detalhado do que ele precisa entregar será pedido em sessão própria | 2026-08-03 |
| Decisão sobre **onde o sistema vai morar** (§6c) | Igor, com a diretoria quando virar servidor. Decisão vigente: **a máquina dele por ora**, e a Etapa 0 vale desde já | 2026-08-03 |
| Decisão sobre **execução dupla** (§6d) | Igor, depois do gabarito. As definições #3 e #4 saem de graça junto do FEAT-13 | 2026-08-03 |
| Tudo o mais deste plano | sessão de desenvolvimento | — |

## 10. Rodada de 2026-08-06 — configuração de IA na tela, e um achado de WCAG

Nasceu de duas perguntas do responsável no mesmo dia: *"alterei o provedor e
recebi esse erro"* e, depois de resolvido, *"posso configurar isso na própria
plataforma?"*. Ver [v3.1](../requisitos/REQUISITOS-v3.1.md) e
[v3.2](../requisitos/REQUISITOS-v3.2.md).

| ID | Item | Situação |
|---|---|---|
| **MOD-1** ✅ | Cruzamento provedor × modelo recusado **antes da chamada**, nos três caminhos de IA. Assimétrico de propósito: nome desconhecido passa | ✅ 2026-08-06, `testar_ia` |
| **OBS-1** ✅ | A causa de cada lote perdido chega a quem clicou, em vez de morrer no `logger.exception` | ✅ 2026-08-06, `testar_falhas` §4c/§4d + `testar_e2e` |
| **CFG-1** ✅ | Provedor e modelo por tipo de tarefa (texto/tela/guia) escolhidos no Admin, valendo para o sistema, sem reiniciar o worker | ✅ 2026-08-06, `testar_admin` §16 + `testar_e2e` §6 |
| **A11Y-1** ⬜ | **O painel de Cadastro rola de lado em 320 px** — 609 px medidos, 45 elementos transbordando nos formulários antigos (Clientes, Projetos, Usuários). **WCAG 1.4.10, Must da RNF-014**, existe desde que o painel foi escrito e nunca havia sido medido | ⬜ **aberto** |

### O que o A11Y-1 exige

Descoberto porque a rodada acrescentou UI ao painel e, para medi-la, o script de
navegador passou a cobrir a tela de Cadastro — que estava fora das três telas
medidas desde o P0.8. **A medição existia e não alcançava o caso que importava**,
o mesmo padrão do fixture de nome curto (v2.9).

Critério de aceite: `verificar_acessibilidade_navegador` mede o **painel
inteiro** com `medir_reflow` (não a versão escopada de hoje) e passa em 320 px,
mais `medir_zoom200`. O trabalho é conhecido: cerca de oito formulários pedindo
`flex-wrap` no contêiner e `min-w-0` no campo que deve encolher — a mesma
família da correção de 2026-08-05, em que **as duas** classes eram necessárias
(item de flex nasce com `min-width:auto` e recusa encolher abaixo do conteúdo).

Não foi corrigido junto porque é outro trabalho e commitar vermelho é pior que
declarar. Hoje o script imprime `[ACHADO]` com o número medido: não regride em
silêncio, e não finge estar resolvido.

## 11. Rodada de 2026-08-06 (noite) — ruído de extração e o terceiro provedor

| ID | Item | Situação |
|---|---|---|
| **MARC-1** ✅ | Marcação de código que o extrator de JS entrega como texto. Era **51% do relatório** naquele curso | ✅ 2026-08-06, `testar_marcacao` |
| **PROV-1** ✅ | **OpenAI como terceiro provedor** da camada, via Responses API e sem dependência nova | ✅ 2026-08-06, `testar_ia` §12 |
| **MED-3** ✅ | Rodar a revisão com o MARC-1 ligado e medir recall | ✅ **2026-08-12, revisão #53.** Recall **13,0% → 47,8%** (gabarito) e 25,9% → 55,6% (marcação humana), com o system prompt de sha256 **idêntico** — uma variável só. Precisão 79,4% total e **100% só da IA**. Ruído de 53% para 20%. Detalhes na [v3.5](../requisitos/REQUISITOS-v3.5.md) |
| **A11Y-1** ⬜ | Painel de Cadastro rola de lado em 320 px (§10) | ⬜ aberto |

## 12. Rodada de 2026-08-11/12 — a medição que faltava desde julho

| ID | Item | Situação |
|---|---|---|
| **MED-1b** ✅ | **O arnês do gabarito não casava NADA no material real**: 0 de 43 apontamentos da #49. Âncora como dict num lado e string JSON no outro, mais apontamento que é subtrecho do fragmento. Casamento passou a ser por sobreposição de intervalo — 0% → 100% dos apontamentos com âncora | ✅ 2026-08-11, `testar_gabarito` (82) |
| **P2.7 (1º pacote)** ✅ | **Primeiro recall e primeira precisão medidos do projeto**, com marcação humana às cegas das 522 linhas e julgamento item a item dos 34 apontamentos | ✅ 2026-08-12: recall 55,6%, precisão 79,4% (100% da IA) |
| **MED-4** ✅ | **Gabarito de regressão linguística**: 24 casos positivos (as 7 famílias pedidas) e 17 negativos, com as reescritas que devem ser RECUSADAS. Distingue conserto de troca de erro — trocar "geram" por "geraram" acerta o lugar e é pior que não achar | ✅ 2026-08-11, `testar_regressao_linguistica` (109), na CI, 9 mutações |
| **APL-1** ✅ | **Política de aplicação: a IA deixou de decidir o que é escrito no pacote.** Auditoria mediu 52 reescritas editoriais que seriam gravadas por terem `objetivo=true` do próprio modelo. Matriz categoria × origem × portador, três níveis, 52 → 0 | ✅ 2026-08-14, [v3.8](../requisitos/REQUISITOS-v3.8.md) · `testar_politica_aplicacao` (79) |
| **APL-2** ✅ | **A barreira de massa passou a existir no SERVIDOR** (P0.1 do release de 31/08): `permite_aprovacao_em_massa` deixou de ser propriedade sem consumidor e é consultada pelo endpoint de triagem. A resposta separa **atualizados**, **ignorados** e **bloqueados pela política**, com o motivo, e a tela marca só o que o servidor mudou | ✅ 2026-08-28, `testar_e2e` §P0.1 |
| **APL-3** ⬜ | **Coluna de origem** em `apontamentos`, para a detecção não depender de texto de justificativa | ⬜ migração P |
| **PRO-1** ✅ | **Versionamento do system prompt**: v1 preservado byte a byte (sha256 travado, ainda padrão), v2 criado com as 13 verificações silenciosas, seleção por `IA_PROMPT_VERSAO` a cada tarefa, `prompt_versao` gravada por revisão, rollback de uma palavra. Trava do prompt passou de relativa a **sha256 absoluto por versão**. Schema/modelo/filtros/dedup intocados | ✅ 2026-08-12, [v3.7](../requisitos/REQUISITOS-v3.7.md) · `testar_regras` (80) + `testar_e2e` (107) |
| **PRO-2** ✅ | **v2 medido contra v1** (4 execucoes, mesma rodada, US$ 2,28): **empate em recall** (34,8% x 37,0%, faixas sobrepostas), v2 com piso de precisao maior (42-44% x 32-33%), −10,4% de custo e −11,8% de latencia, zero `objetivo_indevido` nos dois. **Recomendacao: corrigir o v2** — ele troca o que acha (ganhou PREF-01 e HIF-01, perdeu CV-02 e TERM-01). Padrao continua v1 | ✅ 2026-08-15, [BASELINE-PROMPT-V1.md](BASELINE-PROMPT-V1.md) |
| **PRO-3** ⬜ | **v2.1**: recuperar `CV-02` (concordancia verbal) e `TERM-01` (terminologia), que cairam junto com a instrucao nova, sem perder `PREF-01`/`HIF-01`. Depois medir de novo com 4 repeticoes por versao | ⬜ ~US$ 2,30 quando medir |
| **DADOS-1** ✅ | **Inventario do ciclo de vida dos dados** (Etapa 9): 15 categorias, nada apagado. Dois backups de `.env` com segredo valido, `GUIAS_DIR` ainda na temp do SO (segunda metade do OPS-7), 14 revisoes sem prazo, banco e 8 backups no mesmo disco | ✅ 2026-08-14, [INVENTARIO-DE-DADOS.md](INVENTARIO-DE-DADOS.md) |
| **DADOS-2** ⬜ | **Executar o plano do inventario** — 8 acoes, tres delas destrutivas (apagar copias de `.env`, agendar limpeza, dar prazo as revisoes `Falha`). **Cada uma exige autorizacao item a item** | ⬜ decisao do Igor |
| **CI-2** ✅ | **A CI ficou vermelha por seis pushes** com o teste dependendo do banco e do `.env` desta maquina. Corrigido, e `verificar.py` ganhou a secao 10: status da ultima execucao em `master` — porque o sinal existia e ninguem olhava | ✅ 2026-08-15 |

| **MED-5** ⬜ | **As três famílias em zero** (artigo 0/3, construção sintática 0/3, prefixação 0/1 nas três revisões) pedem instrução explícita no prompt. **Não executado de propósito:** mexer no prompt invalida a comparabilidade de todo o histórico, e agora existe o instrumento que mede se valeu | ⬜ decisão: é a primeira mudança de prompt do projeto |
| **MED-6** ⬜ | **Lista branca de vocabulário por cliente**: os 6 identificadores do ORT-2 são 100% dos falsos positivos da IA-mais-camadas (`config`, `json`, `missao-card`, `ilustracao`, `desalavancagem`, `hud-progress-label`) | ⬜ P, e fecha o resto do ruído |
| **MED-7** ⬜ | **O padrão de anotação do Figma no PROD-1 leva 1 erro real junto** (`check-list` → `checklist`): descarta 7 fragmentos e um deles contém erro. Decidir se está largo demais | ⬜ decisão de filtro |
| **MED-8** ✅ | **Tamanho do lote medido** (20 × 50 × 100, 2 execuções cada, US$ 4,03): **manter 100**. Empata em recall gastando 21% menos e emitindo metade das linhas; menor variabilidade; zero `objetivo_indevido`. A hipótese "lote menor = mais atento" caiu — o lote 20 é mais **falador** (48 apontamentos, piso de precisão 16–19% contra 32–36%). Ver [v3.6](../requisitos/REQUISITOS-v3.6.md) | ✅ 2026-08-12, `testar_experimento_lote` (56) |
| **MED-9** ✅ | **Testado acima de 100** (100 como controle, 150, 200; US$ 3,12): **acima de 100 há perda** — apontamentos caem 28,5 → 20,0 → 17,0 e o recall cai com eles. O custo cai por motivo ruim: paga-se menos porque se recebe menos revisão. Zero lotes perdidos até 200. **O controle divergiu 8,7 pp** no mesmo tamanho, ~35 min depois — sem ele, 150 e 200 pareceriam muito piores do que são | ✅ 2026-08-12, [v3.6 §7b](../requisitos/REQUISITOS-v3.6.md) |
| **MED-10** ⬜ | **Repetição E controle viraram requisito de método.** Duas medidas de ruído, e a segunda é maior: 27% dos casos perdidos mudam entre execuções idênticas, e o **mesmo tamanho variou 8,7 pp entre rodadas separadas por 35 min**. Daqui em diante: comparação só dentro da mesma rodada, e toda rodada repete uma configuração já medida como controle. Vale para o MED-5 (prompt), para troca de provedor e para promoção da OpenAI | ⬜ regra a aplicar, não item a fechar |

### PROV-1 — o papel da OpenAI, e o que decide a promoção

Decisão do responsável (2026-08-06), registrada porque muda o critério de
sucesso: a OpenAI entra **como segunda opinião especializada e mensurável**, não
como revisora principal. A promoção a principal — e **por tipo de análise**, não
em bloco — depende de o gabarito mostrar que ela ganha *naquele tipo*.

Consequências que já valem:

- ela é **escolhível por tipo de tarefa** (texto / telas / guia) na tela do
  CFG-1, então "segunda opinião" não pede código novo: é configuração;
- `revisoes_scorm.ia_provedor` / `ia_modelo` já congelam o que valeu em cada
  revisão, então a comparação depois do fato é possível sem instrumentação nova;
- o modelo padrão é o **intermediário** (`gpt-5.6-terra`, US$ 2/12), e não o topo
  de linha: comparar contra Sonnet 5 (US$ 2/10) e Gemini 3.5 Flash (US$ 1,50/9)
  exige faixa de preço parecida, senão a comparação mede orçamento e não
  qualidade.

**O que falta para promover:** o gabarito (P2.7, do Igor) ou, como ponte, as 13
correções textuais do ChatGPT já disponíveis (MED-3). Sem número, "promover"
seria trocar de fornecedor por impressão — exatamente o que o MED-2 mostrou não
funcionar.

**Limite declarado:** a OpenAI **não envia documento (PDF)** neste adaptador — o
formato não foi confirmado na documentação pública, e chutar o campo produziria
400 na primeira execução paga. Escolher `openai` para *leitura de guia* levanta
`NotImplementedError` com a mensagem dizendo qual provedor usar. Texto e telas
funcionam.

### A navegação funcional é módulo separado — diretriz

Decisão do responsável na mesma conversa: **a navegação funcional permanece um
módulo separado, com escopo e aprovação próprios.** Ela não entra na camada de
provedor nem no pipeline de revisão.

O motivo é o que a comparação de três revisões mostrou: os quatro bloqueadores
que só o ChatGPT achou (progresso volta a 05/48, patente regride, conclusão
prematura, modal preso) são **estado da aplicação**, não texto. Misturar isso na
revisão linguística teria três efeitos ruins:

1. **custo de outra ordem** — navegar 47 telas custa capturas e tempo de
   navegador, não tokens de texto; embutir isso na revisão faria toda revisão
   pagar por uma capacidade que a maioria não pede;
2. **aprovação diferente** — apontamento de texto tem sugestão aplicável ao
   pacote; bug funcional tem correção que exige CSS, JS ou lógica do curso, e o
   revisor de texto não é quem decide;
3. **o veredito não é o mesmo** — "REPROVADO PARA PUBLICAÇÃO" fala de release, e
   o nosso relatório fala de redação. Um relatório único misturaria as duas
   autoridades.

Continua sendo o **P6.4**, decisão de produto ainda não tomada — com a diferença
de que agora existe demonstração de valor, e não só hipótese.

## Regras que continuam valendo durante o plano

1. **Nenhuma chamada paga sem pedido explícito** — os itens 💰 são executados por você
   ou com seu "pode rodar" na conversa.
2. **Commit e push fazem parte do processo desde 2026-08-02** — ao terminar uma unidade de
   trabalho coerente, com a verificação verde. A regra anterior ("nada de commit sem
   pedido") custou um dia inteiro de trabalho em árvore suja e 19 commits nunca enviados.
   Continuam exigindo pedido explícito: reescrever histórico já enviado, apagar branch no
   remoto e pular hook ou assinatura.
3. Todo item fecha **com verificação na CI**, não com "testei na mão e funcionou" —
   a lição da semana foi exatamente essa, quatro vezes.
4. A nota nova só existe depois de **auditoria que não seja de quem implementou** ou,
   no mínimo, com o método medido e declarado da §13.

## Pendências registradas na rodada de estabilização de 2026-09-01

Itens **conscientemente não implementados** naquela rodada, com o motivo e a
proposta técnica. Nenhum deles é esquecimento; todos são "grande demais para
uma janela de estabilização", que é uma decisão diferente de "não importa".

### ~~EST-1~~ ✅ — Sessões revogáveis (era o P1.3 do pedido)

**Feito em 2026-09-01, em janela própria**, como a pendência pedia. Migração
`4e2a71c3f905` (`usuarios.sessoes_revogadas_em`, nulável), a checagem em
`dependencies.get_current_user`, dois gatilhos e um endpoint. `testar_auth`
118 → **128**, `testar_admin` 215 → **227**; 7 mutações, 7 acusadas — **uma
delas só depois de o teste ser corrigido** (abaixo).

**O desenho mudou em relação à proposta desta seção, e a diferença importa.**
A proposta era `token_versao` (inteiro) + claim `tv`. Ficou **um INSTANTE**
(`sessoes_revogadas_em`) comparado com o `sli` que o token **já carrega** desde
27/08:

| | proposta (`tv` inteiro) | o que ficou (instante × `sli`) |
|---|---|---|
| Claim nova no JWT | sim (`tv`) | **nenhuma** — o `sli` já existe |
| Token antigo | precisa de regra de compatibilidade (`tv` ausente = 0) | recusado enquanto houver revogação, e é o lado seguro |
| Renovação | exigia `renovar_access_token` **reler o banco** — mudança no caminho mais quente | **nada a mudar**: a renovação preserva o `sli`, então o token renovado já nasce revogado |
| Migração | coluna não-nulável com default | coluna nulável, `NULL` = nunca revogado |

A linha da renovação é a que decidiu. Com `tv`, esquecer de reler o banco ali
seria a implementação parcial que esta própria seção chamava de "pior que
nenhuma". Com o corte por `sli` **não há o que esquecer** — a propriedade sai
de graça, porque a renovação preserva o início da sessão por construção. É
menos código no lugar onde o código erra mais.

**Os dois gatilhos, e por que são diferentes:**

- `POST /auth/senha` (a própria pessoa) grava o corte no **`sli` do próprio
  token**, e a comparação é estrita. Toda sessão anterior cai; a de quem
  trocou continua. Cortar em "agora" deslogaria quem acabou de trocar — o que
  parece defeito e ensina a não usar a função;
- `PATCH /admin/usuarios/{id}` com senha, e o endpoint próprio
  `POST /admin/usuarios/{id}/revogar-sessoes`, gravam **"agora"**: quem revoga
  é outra pessoa, não há sessão a preservar.

**O endpoint próprio existe porque a alavanca que havia era grossa demais.**
Desativar a conta funciona e derruba a pessoa junto com o atacante — ela fica
sem trabalhar até alguém reativar. Numa *suspeita* (notebook perdido, sessão
aberta em máquina emprestada) o custo de agir era alto demais para o tamanho
da suspeita, e o resultado previsível é ninguém agir. Aqui as sessões caem, a
conta continua ativa, a pessoa entra de novo — custo de agir quase zero, que é
a condição para alguém agir na dúvida em vez de esperar a certeza.

**O que em 2026-09-01 continua NÃO existindo, e é decisão:** revogar **um** token específico.
A coluna guarda um instante, não uma lista — isso exigiria `jti` por token e um
lugar para a lista viver, com prazo de limpeza próprio. Desproporcional para o
caso que existe.

**Limite declarado:** o `sli` é epoch **inteiro** e o corte tem microssegundos,
então um login no **mesmo segundo** da revogação é recusado. Erra para o lado
seguro e custa uma tentativa a mais dentro do primeiro segundo.

**A lição da rodada, e ela é da família de sempre: o teste do botão era
teatro.** A asserção era `"derrubar sess" in js`. A mutação que tira o botão do
`append` deixa o objeto sendo **criado**, com texto e listener, e nunca
chegando ao DOM — a string continua no arquivo e o usuário nunca vê o botão,
que é exatamente a "capacidade sem consumidor" que a asserção existia para
impedir. Passou **verde**. Agora exige-se o elo: criado **e** anexado.

<details>
<summary>A proposta original, preservada (o desenho que NÃO foi seguido)</summary>

| Peça | Decisão |
|---|---|
| Coluna | `usuarios.token_versao` (inteiro, `default=0`, **não** nulável) |
| Claim | `tv` no JWT, gravada na emissão |
| Verificação | em `get_current_user`, **depois** de carregar o usuário: `payload["tv"] != usuario.token_versao` ⇒ 401. O usuário já é relido do banco a cada requisição — o custo é uma comparação |
| Renovação | `renovar_access_token` **relê o banco**. Hoje ela não toca no banco, e é exatamente aí que uma revogação seria contornada |
| Incremento | troca de senha, desativação, mudança de papel, e uma ação administrativa explícita ("encerrar todas as sessões") |
| Token antigo | `tv` ausente (emitido antes da coluna) ⇒ tratar como `0`, que casa com o padrão. Sem isso, publicar a mudança desconecta todo mundo de uma vez |
| Migração | uma só, junto com a de `logs_auditoria` do EST-2 — alterar o enum de auditoria **recria** a tabela, e recriá-la duas vezes é dobrar o risco |
| Auditoria | ação nova `SESSAO_REVOGAR`; **nunca** registrar o token, nem prefixo dele |
| Teste | os três caminhos, e um quarto que costuma faltar: token antigo continua valendo até o incremento acontecer |

</details>

**A mitigação anterior continua valendo como camada de baixo**, e agora não é
a única: token de 60 min, teto absoluto de sessão de 12 h, e desativar a conta
com efeito imediato. O pior caso de um token vazado passou de "60 minutos, ou
zero desativando a conta" para "60 minutos, ou zero **sem** desativar a conta".

### EST-2 — Auditoria com origem, e login falho registrado

**Não implementado.** A trilha não guarda IP nem agente, e **login que falha não
deixa rastro nenhum**: `auth.py` levanta 401 e sai, sem auditoria e sem log. A
assimetria denuncia que a decisão não foi tomada — troca de senha com senha
errada *é* auditada desde 27/08.

Isso importa porque é a premissa do piloto: o argumento que sustenta o GO é que
*"a alavanca existe; falta saber que precisa puxá-la — é isso que o grupo
pequeno compra: detecção, não mecanismo"*. Detecção é justamente o que falta.

**Proposta:** colunas `origem_ip` e `requisicao_id` (nuláveis, sem retroativo:
nulo = "não registrado", que é a verdade) e ação `LOGIN_FALHA`, com o e-mail
tentado no detalhe e **nunca** a senha. Numa migração só com o EST-1.

**Dependência que não é opcional:** com `uvicorn` atrás de proxy sem
`--proxy-headers`, o IP registrado é o do **proxy**, e o campo novo passa a
mentir — e o mesmo defeito já está ativo hoje no rate limit do login, que
colapsa num balde único para o mundo inteiro. O item 1 da §5 do
`PEDIDO-DE-INFRAESTRUTURA` pede o flag, mas justifica só pelo HSTS.

### ~~EST-3~~ ✅ — Download por fluxo de verdade no baixador

**Feito em 2026-09-01, as duas metades.** `testar_baixador` 66 → **75**;
4 mutações, 4 acusadas — **uma delas só na terceira versão do cenário**
(abaixo).

**1. O corpo deixou de chegar inteiro.** `cliente.get()` virou
`cliente.stream("GET", ...)`, com o laço de redirecionamento reescrito em volta
dele (`_abrir_em_fluxo`). O teto passou a limitar o que é **recebido**, e não só
o que é **retido**: passar do limite interrompe a leitura e o resto nunca chega.

A prova é por **contagem na origem** — o servidor de mentira conta quantos
blocos chegou a produzir. Com o corpo materializado ele produz os 512; com
fluxo, para em 16. Contar do lado de cá não distinguiria os dois casos, porque
de cá o número de blocos *lidos* é o mesmo. E o número é 16, não 3: `iter_bytes`
foi chamado com 64 KiB, então a granularidade do corte é a do **pedido de
leitura**, não a do servidor — está escrito no teste, porque um número
"quase certo" sem explicação vira asserção frouxa no dia em que alguém mexer no
tamanho do bloco.

**2. DNS rebinding.** `_conferir_endereco` passou a **devolver** o IP validado,
e `_fixar_ip` reescreve a URL para conectar nele — com `Host` e `sni_hostname`
preservados. Não há segunda resolução de nome porque não há nome para resolver.

O `sni_hostname` faz duas coisas e as duas são necessárias: escolhe o
certificado no servidor **e** é o nome contra o qual o certificado é
verificado. Sem ele, conectar por IP faria a verificação comparar o certificado
com o IP, e toda origem HTTPS seria recusada — trocar "rebinding possível" por
"HTTPS quebrado" não seria conserto.

**Limite declarado:** dos IPs devolvidos pela resolução, todos são validados e o
**primeiro** é fixado; não há tentativa nos demais se ele não conectar. Tentar o
próximo exigiria repetir a conferência a cada tentativa (o conjunto pode mudar
entre consultas, que é justamente o ataque), e o ganho seria resiliência num
caminho que já nasce desligado fora de dev.

**A lição, e ela é da família "mutação que parece prova":** a mutação que
desliga a reconferência por salto passou **verde duas vezes**, por motivos
diferentes. Na primeira o cenário não tinha redirecionamento nenhum — a mutação
se aplicava ao arquivo e não alcançava caminho nenhum. Na segunda o
redirecionamento estava no endereço **base**, e quem recusava era outra guarda:
`_resolver_url_final` já reconfere o salto dele. A proteção existia em dois
lugares e o teste media o lugar errado. O cenário que funciona é o salto de um
**recurso interno** para **outro host** — o único caminho que só o laço de
download protege.

**Continua valendo:** a entrada por endereço **nasce desligada** fora de
desenvolvimento (P0.4), e o endpoint recusa na primeira linha.

### ~~A11Y-1~~ ✅ — O painel de Cadastro rolava de lado a 320 px

**Corrigido em 2026-09-01**, aberto desde que o painel foi escrito e declarado
com número desde 2026-08-06. **448 px medidos num viewport de 320** (WCAG
1.4.10, nível Must da RNF-014).

**A causa foi sempre a mesma, em cinco lugares:** item de flex e de grid nasce
com `min-width: auto` e **recusa encolher abaixo do conteúdo** — o navegador
nem chega a tentar quebrar. É a lição de 2026-08-05, onde `break-words` sozinho
não resolveu.

| Onde | O que faltava |
|---|---|
| 10 campos de formulário | `min-w-0` |
| 5 agrupadores `flex gap-2` e 8 cartões do grid | `min-w-0` |
| `<input type="file">` do guia | `max-w-full` — ele tem largura intrínseca grande (botão + nome do arquivo) |
| 2 listas desenhadas pelo JS | `flex-wrap` nos itens |
| a barra de ações da lista de usuários | perdeu o `shrink-0`, que **proibia** o navegador de tentar |

**O diagnóstico teve de ser consertado antes da tela**, e essa parte vale mais
que a correção. A primeira versão listava todo elemento cuja borda direita
passava do viewport — e isso lista o painel inteiro, porque filho dentro de pai
largo demais também passa: a causa ficava escondida no meio da consequência. A
medida certa é `scrollWidth > clientWidth`, o elemento que não acomoda o próprio
conteúdo. E ela precisou de um filtro: `.apenas-leitor` (o rótulo de leitor de
tela) tem 1 px de largura com o texto inteiro dentro e `overflow:hidden` — ele
transborda a si mesmo **por construção** e aparecia no topo da lista.

**O `[ACHADO]` virou asserção**, validada por mutação: devolver o `shrink-0`
deixa a verificação vermelha. Achado que não vira trava volta em silêncio no
primeiro campo novo.

### ~~M9~~ 🟡 — O `requirements.lock` sem `psycopg`

**Fechado o perigo em 2026-09-01, e a regeneração continua pendente.** O lock
foi congelado em 15/08; o `psycopg` virou dependência direta no dia seguinte
(M3.1) e o `pip freeze` nunca foi refeito. Instalar por ele dava um sistema que
sobe, com SQLite funcionando e **PostgreSQL inexistente** — com um erro de
import que não diz que a causa é o arquivo.

As duas linhas (`psycopg==3.3.4`, `psycopg-binary==3.3.4`) foram
**acrescentadas à mão**, na versão que produziu os testes verdes contra o
PostgreSQL 16 real. Nenhum dos 58 pacotes que já estavam lá foi tocado.

**Por que não um `pip freeze` novo:** ele muda várias versões de uma vez, e a
série de baselines de medição (v3.5, v3.6, BASELINE-PROMPT-V1, Etapa 8) foi
produzida com **estas** versões — a comparação entre elas deixaria de valer sem
aviso, que é exatamente o que este arquivo existe para impedir.

**O que continua pendente e está escrito no próprio arquivo:** o lock foi
editado, não **resolvido** por instalação limpa. Dependência transitiva nova
desde 15/08 não está ali. A regeneração de verdade quer um venv novo, a suíte
verde nele, e o `freeze` desse venv.

### EST-4 — O corpus da extração continua sendo descartado

**Não é defeito; é uma decisão que fecha uma porta.** A pasta extraída morre no
`finally` da tarefa e só os fragmentos que viraram apontamento sobrevivem
(`trecho_original`). Medido: um curso com 868 trechos e 27 apontamentos deixa
~3% do texto no banco.

Registrado aqui porque a funcionalidade de **resumo e conteúdo programático em
Word**, se for construída, precisa do corpus — e em 2026-09-01 o único caminho
para obtê-lo era reabrir o arquivo original, que em produção existe por
**24 h**. Um botão que
dependa disso falha no dia seguinte com a mesma frase de "envie o material
novamente" que o P0.7 acabou de consertar.

**Nada foi construído para isso nesta rodada**, por escopo. O que a rodada fez
foi **não fechar mais a porta**: nenhuma mudança de 01/09 descarta informação
que a funcionalidade futura precisaria. A proposta de persistência
(`fragmentos_revisao`, com a consequência de privacidade que ela traz — uma
segunda cópia do texto do cliente no banco, e portanto no backup) está na §7 do
[relatório de auditoria de 01/09](AUDITORIA-01-09.md) — que, até esse
arquivo existir, era uma referência a documento inexistente.
