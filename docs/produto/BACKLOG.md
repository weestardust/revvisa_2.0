# Backlog Técnico — Revisão de SCORM por IA

> Atualizado: 2026-08-03
> Base: Caderno v1.0 + os adendos datados de [`docs/requisitos/`](../requisitos/LEIA-ME.md) —
> **vigente: [v2.4](../requisitos/REQUISITOS-v2.4.md)** (2026-08-03). O índice de lá tem uma
> linha por versão; repetir a lista aqui criou dois lugares para envelhecer, e um deles
> parou em v2.1.

**Plano de ataque vigente (cronograma reescrito em 2026-08-03): [PLANO-EVOLUCAO.md](../tecnico/PLANO-EVOLUCAO.md)** — por
dimensão da auditoria, com critério de aceite por item. Este backlog segue sendo o
registro histórico; o plano diz o que atacar agora.

## Roadmap por fases (2026-08-01) — lê-se ANTES da priorização antiga

A diretoria não quer o SCORM agora: ele é a etapa **final** do projeto, e a prioridade é a
entrega anterior (os roteiros). A ordem abaixo **não** é a de dificuldade — a Fase 3 já
estava pronta antes de a Fase 1 começar.

| Fase | Escopo | Aplica ajuste? | Estado |
|---|---|---|---|
| 1 | Roteiros: PPTX, DOCX, SRT | Sim | ✅ completa (2026-08-01) |
| 2 | Revisão gráfica: DOCX de tradução do Storyline (texto + prints), pacote HTML publicado e ~~entrada por endereço web~~ | **Só no DOCX** | ✅ completa (2026-08-01) — **a entrada por endereço web nasce DESLIGADA fora de desenvolvimento desde 2026-08-28** (`ENTRADA_URL_ATIVA`); o código existe e o servidor recusa |
| 3 | SCORM com download ajustado | Sim | ✅ já existia (produto original) |
| 4 | Vídeo: revisão visual + transcrição | a definir | ⬜ |

**Sobre link (2026-08-01, com ressalva de 2026-08-28):** o **Review 360 foi descartado**
— para Storyline o caminho é o Word ([v2.0 §4.3](../requisitos/REQUISITOS-v2.0.md)). A
**entrada por endereço web** foi construída e testada com o curso da CAIXA no FTP
([v2.0 §4.9](../requisitos/REQUISITOS-v2.0.md)) — mas **está desligada por padrão desde
2026-08-28**: é o único ponto em que o servidor busca um endereço que o usuário forneceu,
e ligá-la é decisão consciente, não estado de fábrica. O **Builder** ficou
pendente de integração própria — decisão registrada: endpoint com contrato, não engenharia
reversa de sistema da própria casa.

**Efeito no P3 (revisão visual) — atualizado em 2026-08-03:** o P3.1 (renderização headless)
e o P3.3 (navegação automática) existem para **produzir** as capturas — e no DOCX de tradução
do Storyline elas **já vêm prontas**, um print por slide. Para esse formato, sobra só o P3.4,
que está feito. Para SCORM, `.zip` de web e link, o P3.1 foi construído em 2026-08-02 e
**saiu por M, não pelo G estimado** (o navegador já estava na máquina). O que continua caro é
o P3.3 em curso de autoria, e a recomendação registrada é **não** construí-lo: pedir à
ferramenta um modo de listagem de telas. Ver [v2.0 §4.2](../requisitos/REQUISITOS-v2.0.md) e
[v2.3 §4](../requisitos/REQUISITOS-v2.3.md).
> Legenda de esforço: **P** = pequeno (horas) · **M** = médio (dias) · **G** = grande (semanas)
> Legenda de estado: ✅ concluído · 🟡 parcial (o que falta está dito no item) · sem marca = não iniciado

## Como ler este documento

Cada item traz a **origem**: se veio de requisito do caderno (rastreável por ID) ou se foi
**descoberto na construção** — nesse caso com a evidência que o revelou. Itens descobertos
não estão em nenhum caderno e por isso são os mais fáceis de esquecer.

Estado atual do sistema: pipeline de texto completo e funcionando ponta a ponta
(upload → fila → extração → revisão por IA → relatório → triagem → XLSX), validado com
4 pacotes SCORM reais de origens diferentes.

O sistema **encontra, relata E corrige**: o RF-035 está implementado — o revisor aprova
os ajustes e o sistema gera o pacote SCORM revisado, com validação antes de entregar.
Ver [v1.4](../requisitos/REQUISITOS-v1.4.md).

### Verificações automatizadas disponíveis

> **A contagem de cada suíte mora na seção "CI (GitHub Actions)" do `CLAUDE.md`, e só
> lá.** Esta tabela diz *o que* cada script cobre; o *quanto* muda a cada entrega e as
> contagens já divergiram quatro vezes entre documentos. `scripts/verificar_docs.py`
> agora recusa número de verificação sem data nos documentos vivos (DOC-2). Tudo abaixo é
> **custo zero**, exceto onde estiver dito o contrário.

| Comando | O que cobre |
|---|---|
| `python -m scripts.verificar` | Ambiente: Redis, API, worker, chave da IA, banco, **migrações**, CSS. Diagnóstico local, não CI |
| `python -m scripts.testar_e2e` | **O caminho inteiro**: upload → worker em processo → apontamentos → triagem → aplicação → download, conferindo o arquivo entregue byte a byte em PPTX, DOCX e SRT. Dublê de IA, sem Celery e sem Redis. Validado por mutação |
| `python -m scripts.testar_fluxo` | Fluxo ponta a ponta pela **API de verdade, com IA de verdade**. **⚠️ Gasta centavos de IA real** — nunca entra na CI. O que ele cobre e o `testar_e2e` não: a fila do Celery, o Redis e a qualidade da revisão |
| `python -m scripts.testar_aplicacao` | Geração do pacote revisado: aplica ajuste real e confere byte a byte |
| `python -m scripts.testar_edicao` | Edição manual do ajuste (RF-035b): o que destrava e o que continua bloqueado |
| `python -m scripts.testar_guias` | Guia de estilo, leitura do documento e regras candidatas (RF-011), com dublê da camada de provedor |
| `python -m scripts.testar_regras` | Regras, critérios, precedência, perfil e padrão da casa (RF-013/014/041/042/051) |
| `python -m scripts.testar_ia` | Camada de provedor de IA (RF-052): requisição da Anthropic campo a campo, adaptador do Gemini, retentativa, PDF nos dois dialetos |
| `python -m scripts.testar_custos` | Teto e alerta de custo (P0.12): aritmética, limiares, recusa no upload, painel do Admin e **as três etapas somando** |
| `python -m scripts.testar_integridade` | Integridade do pacote (P6.2): links, mídia vazia, âncora órfã, handler órfão |
| `python -m scripts.testar_marca` | Paleta de marca (RF-050): normalização de cor, varredura do fonte e precedência |
| `python -m scripts.testar_auth` | Portão de entrada (A.3/S.3): login, hash, JWT, sessão, rate limit com dublê de Redis e cabeçalhos de defesa |
| `python -m scripts.testar_admin` | Cadastro administrativo (RF-002): clientes, projetos, usuários, papéis, vínculos, regras, critérios e guias |
| `python -m scripts.testar_banco` | Integridade referencial e índices (BD-1/BD-2): `PRAGMA foreign_keys`, FK órfã recusada, plano de consulta |
| `python -m scripts.testar_legendas` | Legendas .srt (Fase 1): detecção por linha de tempo, extração que ignora número e timestamp, recusas que protegem a sincronia |
| `python -m scripts.testar_parecer` | Parecer andragógico: os 13 critérios, "Não avaliado" para o que a IA não respondeu, corte declarado, `evidencia` obrigatória |
| `python -m scripts.testar_falhas` | A causa da falha chega a quem clicou: recusa de fornecedor **nunca vira 500**, motivo gravado com o status, todos os lotes perdidos = Falha (não "Parcial") |
| `python -m scripts.testar_baixador` | Entrada por endereço web (Fase 2): SSRF, escopo do download, caminho no zip, reconhecedor do Builder. Sem rede |
| `python -m scripts.testar_visual` | Análise visual (Fase 2): requisição com imagem nos dois dialetos, recusas antes de gastar, leitura do export de tradução, caminho de texto intacto |
| `python -m scripts.testar_renderizador` | Captura por navegador headless (P3): pacote extraído, sondagem por `#N`, tela com rolagem descartada. Na CI as que exigem Edge são **puladas dizendo que foram** |
| `python -m scripts.testar_escopo` | Quem envia escolhe o que revisar: "não pedi" ≠ "está desligado" |
| `python -m scripts.testar_cobertura` | A tela declara o que **não** foi revisado; rótulo de tela; reexpansão de ocorrências por âncora |
| `python -m scripts.testar_rotas` | Toda rota GET executa sem 5xx, como Admin e como usuário comum, **e os 4 cabeçalhos de defesa em cada resposta** |
| `python -m scripts.verificar_nomes` | Nome usado sem import em `app/` (o defeito que deu 500 em 2026-07-31) |
| `python -m scripts.verificar_js` | O `<script>` inline da tela **carrega** (`node --check`). Sem Node ele **falha**, não pula |
| `python -m scripts.verificar_html_seguro` | Dado interpolado em HTML sem `esc()` (A.1). Autotesta-se antes de varrer |
| `python -m scripts.verificar_docs` | Link quebrado entre `.md` e contagem de verificação sem data nos documentos vivos |
| `python -m scripts.verificar_acessibilidade` | WCAG 2.1 AA por análise estática: contraste calculado, rótulo, foco |
| `python -m scripts.gerar_css` | Regera o CSS; **falha** se houver classe sem regra |
| `python -m scripts.perfilar <pacote>` | Radiografa um pacote sem chamar a IA |
| `python -m scripts.capturar <url\|pasta>` | Grava os prints do renderizador em `capturas/`, **sem gastar IA** |

---

## P0 — Bloqueiam produção

Nada aqui impede a demonstração, mas tudo aqui impede colocar clientes reais.

| # | Item | Origem | Esforço | Por quê |
|---|------|--------|---------|---------|
| ✅ P0.1 | ~~**Paralelizar os lotes de IA**~~ **FEITO (2026-07-26)** | Descoberto: revisão real levou 11 min, sendo 10 min de chamadas sequenciais | P | **Ganho medido: 4,2×** (11 min 04 s → 2 min 37 s), sem custo extra. Lote 1 vai isolado (grava o cache do prompt), os demais em paralelo — 6 simultâneos por padrão (`IA_PARALELISMO`) |
| ✅ P0.2 | ~~**Migrações de esquema (Alembic)**~~ **FEITO (2026-07-27)** | Descoberto: `init_db()` só cria tabelas, não altera. **Entrou por necessidade real:** o RF-035 acrescenta colunas a tabelas com dados dentro | P | Duas revisões: `651a7cf673b5` (esquema anterior) e `92f97cfd3a31` (delta do RF-035). O banco existente foi adotado por `stamp` + `upgrade`, **preservando 19 revisões, 297 apontamentos e 18 registros de auditoria**. URL vem do ambiente (não do `.ini`, que ficaria com credencial no repo) e `render_as_batch` no SQLite. `verificar.py` avisa se o banco está atrás |
| P0.3 | **HTTPS + criptografia em repouso** | RNF-005, RNF-006 | **M** | Requisito de compliance. É configuração de infraestrutura, não código |
| ✅ P0.4 | ~~**Tabela `LogAuditoria`**~~ **FEITO (2026-07-26)** | RNF-012 | P | Tabela `logs_auditoria` + `app/services/auditoria.py`. Registra login, upload, triagem, exportação e cancelamento. Falha de auditoria não derruba a operação do usuário |
| ✅ P0.5 | ~~**Detector de revisão travada + botão cancelar**~~ **FEITO (2026-07-26)** | Descoberto: `Ctrl+C` no worker deixou a revisão #4 presa em `Revisando IA` para sempre | P | `POST /revisoes/{id}/cancelar` + botão na tela + encerramento automático após 45 min sem progresso (`REVISAO_MINUTOS_ABANDONO`). Interrompe o worker de verdade — ver P0.6b |
| P0.6 | **Retomada por lote** | Descoberto: retomar hoje reprocessa tudo e recobra a IA integralmente | **M** | Transforma um `Ctrl+C` acidental de "US$ 1,25 perdidos" em "continua de onde parou". Exige persistir apontamentos por lote |
| ✅ P0.6b | ~~**Interromper o worker ao cancelar**~~ **FEITO (2026-07-26)** | Descoberto ao implementar P0.5; **confirmado em teste**: as revisões #17–#19 foram canceladas e voltaram a `Concluido` sozinhas | P | Cancelamento **cooperativo**: a API grava o pedido no Redis, o worker o consulta na fronteira de cada lote e para por vontade própria. `revoke(terminate=True)` foi descartado — no Windows o pool é `solo` (mataria o worker inteiro) e com `task_acks_late` a tarefa voltaria à fila, **recobrando a API**. O lote em curso é pago; nenhum dos seguintes é. Teste de fluxo agora verifica se o cancelamento *gruda* |
| ✅ P0.7 | ~~**Máx. 3 revisões simultâneas por usuário**~~ **FEITO (2026-07-26)** | v1.1 §8 | P | Recusa com **429** e mensagem clara, antes de gravar o arquivo. Configurável (`MAX_REVISOES_SIMULTANEAS`) |
| 🟡 P0.8 | **Auditoria WCAG 2.1 AA** — *estática (2026-07-26) e com navegador (2026-08-04) feitas; **só NVDA pendente*** | RNF do caderno (Must) | **M** | **Estática** (`scripts/verificar_acessibilidade.py`): **razão de contraste calculada** de 27 pares; 8 defeitos reais corrigidos — borda de campo a 1,48:1 (norma pede 3:1), erro a 4,41:1, botão verde a 3,77:1, `<input type=file>` inalcançável por teclado, `<svg>` sem `aria-hidden`, progresso sem `aria-live`, `<th>` sem `scope`, foco perdendo de `.outline-none` na cascata. **Com navegador** (`scripts/verificar_acessibilidade_navegador.py`, Edge headless por CDP sobre a API no ar, nas 3 telas): teclado ponta a ponta (2.1.1/2.1.2/2.4.3/2.4.7), login **sem mouse**, reflow em 320 px (1.4.10) e zoom 200% (1.4.4). Achou 6 defeitos reais em 2026-08-04, todos corrigidos: o cabeçalho rolava de lado em 320 px em **todas** as telas pós-login (477 px medidos num viewport de 320), e o modal do print não levava o foco para dentro, não o prendia e não o devolvia. Cada detector se autotesta contra defeito plantado antes de medir. **Falta:** leitor de tela real (NVDA) — é de humano, o que um leitor anuncia não se deduz do DOM |
| ✅ P0.9 | ~~**Eliminar a CDN do Tailwind**~~ **FEITO (2026-07-26)** | Descoberto: usávamos a CDN Play | P | `scripts/gerar_css.py` emite `app/static/app.css` com **exatamente** as 180 classes usadas: **9,5 KB** contra ~3 MB de runtime da CDN, e a tela **funciona sem internet** — risco real numa sala de apresentação. Sem Node/npm: o projeto segue 100% Python. O gerador **falha** ao achar classe sem regra, em vez de emitir folha incompleta; `verificar.py` confere se está em dia |
| P0.10 | **Teste Chrome/Edge/Firefox** | RNF do caderno | **P** | Testado só num navegador |
| 🟡 P0.11 | **Renovação de sessão** — *feita; refresh token real pendente* (2026-07-26) | Descoberto: token de 60 min sem renovação derrubou o download do XLSX | P | `POST /auth/renovar` + renovação automática na tela quando o token passa da metade da validade (inclusive antes do upload, que não passa pelo `api()`). O que impede virar token eterno é o **teto absoluto** `SESSAO_MAXIMA_HORAS=12`, gravado na claim `sli` e carregado adiante em cada renovação. **Não é refresh token de verdade:** mesmo segredo, sem revogação por token — fica para produção |
| ✅ P0.12 | ~~**Teto e alerta de custo de IA**~~ **FEITO (2026-07-29)** | v1.1 §9 (risco "Custo de API") | **P** | Migração `0af810e482bc` (consumo por revisão), `app/services/custos.py`, painel do Admin (`GET /api/v1/admin/custos`) e `scripts/testar_custos.py` (**54 verificações de custo zero**, na CI). **Avisa em 80%, bloqueia em 100%**, em **US$ estimado por provedor**; teto vazio = desligado. Decisões: nulo é "não medido" e não zero; modelo sem preço é contado à parte em vez de somar zero; **nenhuma tabela de preços embutida no código** (vem de `IA_PRECOS_USD`); custo **congelado** na revisão; consumo gravado no `finally`, então **cancelamento e falha também contam** — o lote em curso foi pago. Limite honesto: é a nossa estimativa, **não** o saldo do fornecedor. Falta o alerta por e-mail (depende do P1.8). Detalhe em [v1.8](../requisitos/REQUISITOS-v1.8.md) §5 |

---

## P1 — Escopo de MVP ainda não construído

| # | Item | Origem | Esforço | Observações |
|---|------|--------|---------|-------------|
| ✅ P1.1 | ~~**Aplicar ajustes e gerar pacote revisado**~~ **FEITO (2026-07-27)** | RF-035 (Must na v1.1) | G | `POST /revisoes/{id}/aplicar` + `GET /revisoes/{id}/pacote`. Só escreve o que está **Aceito** e passa por `auto_aplicavel`. **7 barreiras de validação** antes de entregar; se o `.zip` reprova, o download não é oferecido. Saída sempre ZIP; o original nunca é tocado. Testado no pacote real de 43 MB: 72 arquivos preservados, manifesto válido. Ver [v1.4](../requisitos/REQUISITOS-v1.4.md) |
| ✅ P1.2 | ~~**Ancoragem na extração**~~ **FEITO (2026-07-27)** | Descoberto ao analisar o RF-035 | M | **Medição corrigiu a prioridade:** este item bloqueava só 1,5% do pacote real (13 de 868 fragmentos), não o RF-035 inteiro. Resolvido junto: extração passou a trabalhar sobre o texto BRUTO e gravar o intervalo exato. Três formatos de âncora (`span`, `json`, `json_js`). **Medido: 100% dos 868 fragmentos com âncora, 100% resolvendo byte a byte** |
| ✅ P1.3 | ~~**Tela de aprovação com abas + ação em massa**~~ **FEITO (2026-07-27)** | v1.3 §2 (fluxo invertido) | M | Abas por **tipo de decisão**, não por categoria — é isso que torna "aceitar todos" defensável na Objetiva e indefensável nas outras. `POST /revisoes/{id}/triagem` com **ids explícitos** (não filtros: o revisor assina embaixo do que viu). **Medido em 318 apontamentos reais: 45,3% caem na aba Objetiva.** Ressalva de 2026-08-28: cair na aba objetiva **não** é o mesmo que ser aprovável em lote — o servidor recorta dentro desses 45% e devolve para decisão individual o que não veio de regra determinística ou termo cadastrado. Escopo tem precedência sobre categoria; 39 combinações verificadas |
| ✅ P1.1b | ~~**Edição manual do ajuste pelo revisor**~~ **FEITO (2026-07-30)** | RF-035b (**novo**), pedido do responsável em 2026-07-30 | **P** | O revisor reescreve a sugestão na tela e **o texto dele entra no pacote**. Migração `d3cbc6e0a5ed` + `testar_edicao.py` (24 verificações). A regra de aplicabilidade passou a ser *objetivo* **ou** *editado por humano*: o bloqueio de ajuste subjetivo existia por não confiar na redação da IA, e isso deixa de valer quando quem escreveu foi uma pessoa. **Visual, JavaScript e sem-âncora continuam bloqueados** — não são sobre a redação, são sobre haver lugar seguro para escrever. O texto da IA fica guardado (`sugestao_original`) e vai para o XLSX, porque é o único jeito de medir onde a IA erra a REDAÇÃO em vez do diagnóstico |
| ✅ P1.4 | ~~**Diff dos ajustes aplicados**~~ **FEITO (2026-07-27)** | RF-043 | P | Aba "Ajustes no pacote" no XLSX: arquivo, aplicado, antes, depois, motivo da recusa, data. **Recusados primeiro** — são a ação pendente do revisor. A aba só existe depois de gerar o pacote: vazia, sugeriria que nada foi aplicado |
| ✅ P1.5 | ~~**Tabelas reais de regras e critérios**~~ **FEITO (2026-07-28)** — *5 fatias* | RF-011 a RF-014, RF-041/042 (**não** RF-028–030 — ver nota) | **M** | **Fatia 1 ✅:** tabela `regras_estilo`, enum `TipoRegra` (RF-012), precedência projeto → cliente (RF-014) e `regras_snapshot` (RF-041). Mock virou seed de demo. **Fatia 2 ✅:** tabela `criterios_qualidade` — tom, público-alvo, instruções livres, exemplos bom/ruim com precedência **campo a campo**, e categorias ativáveis por projeto (RF-042) com filtragem defensiva do resultado. Prompt **byte a byte idêntico** para quem não configurou nada, travado por teste. **Fatia 3 ✅:** `revisao_id` + `criado_por_id` em `regras_estilo` e `app/services/regras.py` — Admin cria catálogo, DI/DG/Equipe criam regra válida **só naquela revisão** (RF-013), com precedência revisão → projeto → cliente. 45 verificações de custo zero na CI. **Fatia 5 ✅:** `cliente_id` anulável nas duas tabelas (nulo = padrão da casa, RF-051), marca **não-negociável** que inverte a precedência e **registra o conflito** no snapshot, e índice único por expressão garantindo um só critério da casa. **Fatia 4 ✅:** `guias_estilo` + `regras_candidatas` + `services/guias.py` — upload de guia nos 4 formatos **sem dependência nova**, extração de regras candidatas por IA e aprovação humana obrigatória (RF-011). **P1.5 COMPLETO**; só falta a UI, que é o P1.6. Detalhe em [v1.6](../requisitos/REQUISITOS-v1.6.md) |
| ✅ P1.5.5 | ~~**Padrão de revisão da casa (nível global)**~~ **FEITO (2026-07-28)** — *fatia 5 do P1.5* | RF-051 (**novo**), [v1.7](../requisitos/REQUISITOS-v1.7.md) §2 | **P** | Hoje `cliente_id` é **NOT NULL** nas duas tabelas: não existe como cadastrar uma regra da **Revvo** que valha para todos os clientes — o padrão da casa vive dentro do system prompt, em Python. Fatia 1 tirou as regras do código para o cliente e deixou a casa para trás. Fatia 5: `cliente_id` anulável (nulo = casa), terceiro índice único parcial (`NULL ≠ NULL`, v1.6 §2.1), um degrau a mais na precedência (`projeto → cliente → casa`) e a marca **não-negociável** para regra de casa que não pode ser desligada em silêncio por regra de projeto. **Vale fazer antes do P1.6:** feito depois, a tela de cadastro nasce cega para o terceiro nível e é refeita |
| ✅ P1.6 | ~~**CRUD administrativo**~~ **FEITO (2026-07-30)** — *5 fatias* | RF-002 | **M** | Usuários, clientes, projetos, permissões, **regras e critérios**. **Prioridade subiu (2026-07-28):** o P1.5 tirou as regras do código, mas para o Admin nada mudou — antes era preciso um técnico para editar Python, agora é preciso um técnico para rodar SQL. O valor do P1.5 só chega ao usuário aqui ([v1.7](../requisitos/REQUISITOS-v1.7.md) §1.1). **Fatia 1 ✅:** clientes e projetos (API + tela + 38 verificações), migração `77b8955661a3`. Corrigiu um achado silencioso: **desativar um cliente não desativava nada** — os projetos dele seguiam aceitando upload e gastando IA. Sem DELETE de propósito (desativar preserva histórico); nome repetido vira 409 com explicação, não 500. **Fatia 2 ✅:** usuários, papéis e vínculos com projeto, com duas travas contra ficar trancado para fora (ninguém edita o próprio papel; o último Admin ativo não pode ser rebaixado nem desativado). Senha nunca aparece em resposta, log ou auditoria. **Decisão registrada sobre "papel é dado, não `if`": não converter o enum** — medição mostrou que os 7 pontos que olham papel fazem a MESMA pergunta ("é admin?"), então um 5º perfil não-admin já custa só uma migração de enum; converter entregaria o nome do papel sem o comportamento (v1.9 §2.1). No lugar disso: `permissoes.e_admin()` e `GET /admin/papeis` lido do enum. **Fatia 3 ✅:** regras de estilo na tela, com os três níveis do catálogo e quem vence marcado. A precedência **saiu do worker para o serviço** — tela e prompt agora usam a MESMA função, e um teste exige que os dois conjuntos sejam idênticos. Termo não é editável (é a identidade da regra e a chave do `regras_snapshot`). **Fatia 4 ✅:** critérios de qualidade e categorias por projeto, com a combinação **campo a campo** (o projeto muda o tom e herda o resto) e a resolução também **movida para o serviço**. Endpoint é upsert: campo ausente não apaga valor herdado. `categorias_ativas` nulo (todas) ≠ vazio (nenhuma). **Fatia 5 ✅:** guias de estilo e aprovação de candidatas (RF-011) — o upload **não** chama a IA (a extração é um botão à parte, com aviso de custo) e candidata **nunca** vira regra sozinha. Migração `8f2c1a4b7d90`. **P1.6 COMPLETO** — cadastrar cliente, usuário, regra, critério e guia não exige mais SQL. Detalhe em [v1.9](../requisitos/REQUISITOS-v1.9.md) |
| P1.7 | **Recuperação de senha** | RF-001 / UC-002 | **P** | Depende de P1.8 |
| P1.8 | **Notificações in-app e e-mail (SMTP)** | Fluxo §4.6 + v1.1 §8 | **M** | E-mails sem conteúdo sensível (RNF-017) |
| P1.9 | **Ciclo de vida completo dos arquivos** | v1.1 §8 e §10 | **P** | `scripts/limpeza.py` já cobre falhas (24 h), expirados (30 dias) e pastas órfãs. **Divergência deliberada:** o `.zip` original NÃO é apagado ao concluir, porque o RF-035(e) precisa dele para regenerar. Reavaliar quando P1.1 existir: apagar quando o pacote revisado for gerado **e** baixado, ou na expiração |
| P1.10 | **Perfis adicionais (acesso e critério de revisão)** | Pedido do cliente, 2026-07-27 | **M** | Duas coisas diferentes puxam o mesmo nome — ver análise completa em §"Perfis" abaixo da tabela P5. Resumo: perfil de **acesso** (5º/6º papel além de DI/DG/Equipe de Revisão/Admin) depende de tirar o enum de papel do código e do schema nativo do Postgres (ver D.2 na auditoria) e mover para P1.6; perfil de **critério de revisão** (um "modelo" de regras reaproveitável entre projetos, ex. "rigoroso" vs "leve") é uma extensão natural de P1.5, que já está no pipeline |

---

> **Correção de referência (2026-07-28).** Este backlog atribuía o P1.5 a "RF-028 a
> RF-030", e o mesmo erro estava copiado no cabeçalho de `app/worker/tasks.py`. Pelo
> caderno, esses números são outra coisa: RF-028 é log de auditoria, RF-029 e RF-030 são
> as metas de detecção e de falso positivo. Os requisitos reais de regras são **RF-011 a
> RF-014** (upload de guia, tipos de regra, validação por perfil, precedência) mais
> **RF-041/042** (critérios de qualidade). Corrigido nos dois lugares.

---

## P2 — Cobertura de extração e calibração

Descobertos ao perfilar 4 pacotes reais. **Esta seção é o que determina se o sistema
funciona com os cursos dos clientes ou só com os nossos.**

| # | Item | Evidência | Esforço | Impacto |
|---|------|-----------|---------|---------|
| ✅ P2.1 | ~~**Ler JSON dentro de strings JS**~~ **FEITO (2026-07-26)** | `storyline.zip`: o curso inteiro é um JSON gigante numa string. Extraíamos como **um** fragmento | M | **Storyline: 25 → 222 fragmentos, 92% elegíveis, US$ 0,12.** Ao percorrer a estrutura, sabemos com certeza o que é chave e o que é valor — o risco de reescrever chave desaparece por construção |
| ✅ P2.2 | ~~**Ler arquivos `.json` soltos**~~ **FEITO (2026-07-26)** | `gomo.zip`: 21 arquivos · `builder.zip`: 18 arquivos | P | **builder: 235 → 420 fragmentos.** `claude.zip` inalterado (868) |
| ✅ P2.3 | ~~**Filtrar texto de framework**~~ **PARCIAL (2026-07-26)** | `gomo.zip`: 231× `'This is the extras tooltip'` | P | Filtro em 3 camadas por chave JSON (técnica / conteúdo / genérico exigente) + rejeição de referência interna (`_player.x`), hex (`0xFFFFFF`), listas de números e tokens de hash. Calibrado com dados reais |
| P2.3b | **Detectar idioma do conteúdo** | `gomo.zip` produz 2.737 fragmentos com **2 acentos** — o conteúdo é inglês do player | **P** | Um curso em pt-BR não deveria pagar IA para revisar strings em inglês do framework. Filtro por idioma reduziria custo e ruído |
| P2.4 | **Ler `.xml` (Captivate) e `.vtt`/`.srt` (legendas)** — *estratégia de vídeo detalhada abaixo* | Legendas estão fora de escopo hoje (Won't have "revisão de áudio e vídeo"), mas **texto de legenda é texto** | **M** (Captivate + legenda) | Requer decisão de escopo antes de codificar — decisão proposta na análise de vídeo, abaixo |
| P2.5 | **Classificação conteúdo × código por projeto** | Hoje `JS_ARQUIVOS_CONTEUDO` é lista global por variável de ambiente | **P** | Deveria ser configuração de projeto (RF-041). Cada ferramenta nomeia diferente |
| P2.6 | **Calibrar `IA_EFFORT` / `IA_THINKING`** | Medido: 91% da saída do `claude.zip` foi raciocínio, não resposta | **P** | Os controles já existem no `.env`. Falta a medição comparativa (teste B) |
| 🔵 P2.7 | **Gabarito com 5 SCORMs reais** | v1.1, pendência #3 | **M** | **Ação da Revvo, não de código — e desde 2026-08-03 tem responsável: o Igor assumiu.** Sem ele, as metas de 80% de detecção e 95% de extração são incalculáveis, e a decisão de execução dupla não tem base. Ordem correta: entregar os `.zip` sem o gabarito → sistema produz sua análise → comparar às cegas. O passo a passo detalhado do que precisa ser entregue será tratado em sessão própria |

---

## P3 — Revisão visual (v1.2)

Escopo de MVP por decisão de 2026-07-26, a ser construído **após** o pipeline de texto.
Campos de ancoragem visual (`escopo`, `captura_ref`, `coordenadas`) já existem nulos em
`Apontamento`, para entrar sem migração.

> **Estado revisado em 2026-08-03.** Esta seção dizia "a ser construído **após** o pipeline
> de texto" e listava os 7 itens como não iniciados. Quatro andaram em 2026-08-01/02, e o
> P3.4 **rodou contra IA real**. O que sobrou não é o P3 original: é o que ficou de pé
> depois de medir onde a captura funciona — ver [v2.3 §4](../requisitos/REQUISITOS-v2.3.md).

| # | Item | Origem | Esforço | Estado |
|---|------|--------|---------|---|
| ✅ P3.1 | ~~Renderização das telas em navegador headless~~ **FEITO (2026-08-02)** | RF-044 | ~~G~~ **M** | `app/services/renderizador.py` — Edge por CDP, **sem dependência nova** (`httpx` e `websockets` já existiam; nada de `playwright install`). Saiu por M, não G, porque o navegador já estava na máquina desde o `gerar-pdf.bat`. Ligado ao pipeline para SCORM, `.zip` de web e link; para o export de tradução **não se usa**, porque os prints do Storyline são melhores. Tela com **rolagem interna acima de 25%** é descartada da análise visual, com o número no log, e o revisor recebe o nome da tela para conferir à mão. `testar_renderizador.py` (29 verificações; na CI as que exigem Edge são puladas **dizendo que foram**) |
| P3.2 | Stub de runtime SCORM (LMS falso) | RF-044(a) | **M** | **Deixou de ser o caminho principal** (2026-08-02): o que impede capturar curso de autoria não é a falta de API de LMS, é a navegação exigir interação do aluno. Só volta a importar se o P6.4 (QA funcional) for aprovado |
| 🟡 P3.3 | Navegação automática entre telas | RF-044(b,c) | **G** | **Medido, não construído como produto.** No curso do motor da própria Revvo: **67 de 67 telas capturadas em 122 s** — mas o atalho são 3 linhas escritas pela Revvo, não padrão de nada. Recomendação registrada: pedir `?telas=todas` ao motor em vez de engenharia reversa (USO-18). Para curso de página única, o pipeline sonda `#1`, `#2`… e **para depois de duas telas repetidas** |
| ✅ P3.4 | ~~Análise visual por modelo de visão~~ **FEITO (2026-08-02)** | RF-045 | **M** | Rodou com IA real: **US$ 0,0077/tela**, 173 telas por US$ 1,33. Achou um "ç" solto sob o título em 3 telas e bordas verdes nos ícones — nenhum dos dois existe no texto. Desligada de fábrica, escolhida por quem envia, teto próprio, consumo gravado no `finally`, e **lote que falha vira parcial** em vez de descartar o que já foi pago |
| P3.5 | Guia visual de referência por projeto | RF-046 | **M** | 🟡 A **paleta de marca** (RF-050/P6.5) cobre cor no fonte. O que falta é o guia com **tolerâncias e exemplos** para calibrar o modelo de visão — hoje o risco de falso positivo visual não tem contrapeso cadastrável |
| 🟡 P3.6 | Entidades `CapturaTela` e `GuiaVisual` | v1.2 §6 | **P** | **`CapturaTela` não foi criada, de propósito:** guardar a imagem custaria +150 MB por revisão (terceira cópia dos mesmos bytes) e criaria um tipo de órfão que o `limpeza.py` não conhece. Em vez disso, `Apontamento.captura_ref` guarda o **membro dentro do container** e a rota reabre sob demanda. `GuiaVisual` segue pendente, junto do P3.5 |
| P3.7 | Meta de cobertura de captura | RNF-021 (valor a definir) | **P** | Ficou **mensurável**: 17 de 20 telas num SCORM real, 3 descartadas por rolagem interna. Definir a meta exige decidir o que conta como "tela coberta" quando parte dela não cabe na imagem (USO-19) |

---

## P4 — Otimização de custo

| # | Item | Origem | Esforço | Ganho |
|---|------|--------|---------|-------|
| P4.1 | **Batch API para lotes noturnos** | v1.1 §9 | **M** | **Custo cai 50%**, latência sobe para até 24 h. Inútil para uso interativo, ótimo para revisar acervo |
| P4.2 | Triagem com modelo leve antes do profundo | v1.1 §8 e §9 | **M** | Haiku pré-filtra fragmentos sem problema aparente; só os suspeitos vão ao modelo capaz |
| P4.3 | Excluir `js:codigo` do envio à IA | Descoberto: 192 fragmentos de `engine.js` geraram 2 apontamentos de baixo valor | **P** | Economia real, mas há risco: `'Tenho Insegurança'` (conteúdo legítimo) estava em `config-loader.js`. Medir antes |

---

## P5 — Novos tipos de entrada (pedido do cliente, 2026-07-27)

Diferente do P2 (que é cobertura de ferramentas de autoria *dentro* do universo SCORM),
isto é ampliação de escopo: aceitar como entrada documentos que nunca foram um pacote
SCORM. As três demandas abaixo vieram na mesma conversa; a análise de cada uma está
detalhada nas seções em prosa que seguem a tabela.

| # | Item | Esforço | Estratégia (resumo) |
|---|------|---------|----------------------|
| ✅ P5.1 | ~~**Upload de PPTX como pacote de entrada**~~ **FEITO (2026-07-27)** | **M** | PPTX já é um ZIP com XML dentro — mesma arquitetura de extração/ancoragem/escrita que HTML e JSON hoje, um extrator novo, sem dependência nova. Verificado ponta a ponta com PPTX real mínimo (sem IA) |
| ✅ P5.2 | ~~**Upload de DOCX como pacote de entrada**~~ **FEITO (2026-07-27)** | **M** | Mesma lógica do P5.1, aplicada a `word/document.xml` em vez de `ppt/slides/slideN.xml`. Verificado ponta a ponta com DOCX real mínimo (sem IA) |
| P5.3 | **Revisão de vídeo** | Ver análise — fase 1 é **P**, fase 2 é **G**, fase 3 é maior que P3 inteiro | Fundida com P2.4: a estratégia é entrar por legenda (texto), não por áudio/vídeo em si |

### Análise — P5.1/P5.2: PPTX e DOCX

**Por que isso é mais barato do que parece.** PPTX e DOCX são Office Open XML: por baixo,
cada um já é um `.zip` com arquivos XML dentro (`ppt/slides/slide1.xml`,
`ppt/slides/slide2.xml`, ... para PPTX; `word/document.xml` para DOCX). O pipeline atual já
sabe abrir zip com segurança (zip-slip bloqueado, ver achado S.1 da auditoria — que ao ser
corrigido protege estes formatos novos de brinde), já sabe extrair texto de XML preservando
posição exata (é o que `_extrair_de_html` faz com `<p>`/`<span>` e o que a ancoragem `span`
grava), e já sabe **escrever de volta trocando só o trecho exato** sem reformatar o arquivo
inteiro (é a base do RF-035). Ou seja: isto não é uma capacidade nova, é a mesma capacidade
aplicada a uma tag diferente — `<a:t>` (texto de slide) no lugar de texto de `<p>`, `<w:t>`
(texto de parágrafo) no lugar do mesmo.

**O que de fato precisa ser construído:**

1. `_detectar_formato` (hoje distingue SCORM ZIP vs TAR pela presença de `imsmanifest.xml`)
   precisa reconhecer PPTX/DOCX como pacote de pleno direito, **sem** exigir manifesto SCORM
   — a assinatura de arquivo (`ppt/presentation.xml` ou `word/document.xml` dentro do zip)
   substitui o manifesto como critério de reconhecimento.
2. Dois extratores novos, `_extrair_de_pptx` e `_extrair_de_docx`, no mesmo padrão de
   `_extrair_de_html`: abrir o XML como texto bruto, localizar os intervalos de texto
   revisável, gravar âncora `span`. **Sem** adicionar `python-pptx`/`python-docx` como
   dependência — essas bibliotecas reescrevem o arquivo inteiro ao salvar, o que contradiz
   exatamente a decisão já tomada no RF-035 de nunca reformatar (ver v1.4 §2, substituição de
   trecho bruto).
3. Validação pós-edição no mesmo espírito da §4 da v1.4 (7 barreiras): reabrir o `.zip`,
   confirmar que o XML de cada slide/parágrafo ainda faz parse, e — o equivalente ao achado
   V.2 do HTML — checar que a contagem de tags de formatação não mudou, para não repetir em
   PPTX/DOCX o mesmo tipo de corrupção silenciosa que V.1 encontrou em atributo HTML.
4. `app/api/routers/upload.py` aceitar as extensões/MIME types novos na validação de upload.

**Status: feito e verificado em 2026-07-27.** Os 4 pontos acima estão implementados —
incluindo a decisão de manter `ET.fromstring` (bem-formação XML, mais estrito que a
contagem de tags do HTML) em vez de replicar a comparação de tags da §4 da v1.4. Também
corrigido, para o pacote revisado ser de fato usável: o nome/tipo do arquivo baixado agora
preserva `.pptx`/`.docx` (antes forçava `.zip`, o que impediria abrir por duplo clique no
Word/PowerPoint) e o seletor de arquivo da tela aceita os dois formatos. Verificado com
PPTX e DOCX reais mínimos, sem chamar IA — mesmo espírito do `scripts/testar_aplicacao.py`.
**Não coberto:** a decisão de produto (nome/proposta de valor do sistema ao aceitar entrada
que não é SCORM — "ainda se chama revisão de SCORM?") segue pendente, sem bloquear o código.

**Risco a favor, não contra:** a estrutura interna de slide/parágrafo do Office é mais
regular do que o HTML de authoring tools variadas (Storyline, Gomo, builder próprio) — o
problema que consumiu P1.2/P2.1/P2.2 (texto achatado, JSON embutido em string JS) não deve
se repetir aqui. Ancorar em PPTX/DOCX deve ser **mais fácil**, não mais difícil, do que o
que já foi resolvido.

**Decisão pendente, não técnica:** hoje `RevisaoSCORM`/`imsmanifest.xml` são nomes que
assumem SCORM em toda a modelagem (banco, UI, textos de tela). Aceitar PPTX/DOCX levanta a
pergunta de produto "isto ainda se chama 'revisão de SCORM'?" — vale decidir o nome/proposta
de valor antes de fazer o cliente escolher entre "SCORM" e "PPTX/DOCX" numa tela cujo
vocabulário, em 2026-07-27, conhecia apenas SCORM.

### Análise — P5.3: vídeo (fundida com P2.4)

O caderno original marca "revisão de áudio e vídeo" como **Won't have**. A pergunta do
cliente não pede para revogar essa decisão — pede para saber **como seria**, o que é
diferente e vale responder em fases de custo/risco crescente:

**Fase 1 — legenda, não vídeo (reaproveita 100% do pipeline de texto).** Se o pacote SCORM
já inclui `.vtt`/`.srt`, isso **é texto puro com timestamp** — a mesma revisão linguística
que já roda em HTML/JSON roda em legenda sem nenhuma capacidade de IA nova. É literalmente o
P2.4 já registrado no backlog, só faltando a decisão de escopo, que a análise abaixo já
resolve: **legenda não é "revisão de áudio e vídeo"** — o Won't have do caderno é sobre
analisar o conteúdo sonoro/visual do vídeo em si, não sobre o texto que o próprio cliente já
escreveu como legenda. Recomendo tratar P2.4 como dentro do escopo, com o mesmo padrão de
extrator dos outros formatos de texto. Esforço **P**, sem novo fornecedor, sem novo custo de
IA por minuto de vídeo.

**Fase 2 — transcrever o que não tem legenda (capacidade nova, fornecedor novo).** Vídeo sem
`.vtt`/`.srt` embutido não tem texto para revisar sem transcrição automática (speech-to-text).
A API da Claude **não transcreve áudio** — isso exigiria um serviço externo (ex.: Whisper,
AWS Transcribe, Google Speech-to-Text), com custo por minuto de áudio somado ao custo por
token já medido na seção 3 do relatório executivo, e uma decisão de fornecedor que hoje não
existe. Depois de transcrito, o texto resultante entra no MESMO pipeline da Fase 1. Esforço
**G** — é essencialmente um novo pipeline de ingestão, não uma extensão do atual.

**Fase 3 — revisão do vídeo em si (tela, sincronismo, pronúncia).** Detectar Lorem Ipsum
numa tela de vídeo, um slide fora de sincronia com a narração, ou pronúncia errada exige
análise de frame/áudio, não de texto — é a mesma classe de trabalho do P3 (revisão visual
por modelo de visão), aplicada a vídeo em vez de captura de tela estática, e maior em escopo
que o P3 inteiro (P3 já é **G** e trata só de imagem parada). Não recomendo priorizar antes
do P3 existir e provar valor.

**Recomendação:** aprovar a Fase 1 (mover P2.4 de "requer decisão" para o backlog priorizável,
esforço P) agora. Fases 2 e 3 ficam registradas aqui como resposta à pergunta "como
poderíamos fazer", mas não como compromisso de prazo — dependem de decisão de fornecedor
(Fase 2) e de o P3 já estar construído e validado (Fase 3).

### Análise — "Poderemos criar diversos perfis?"

A pergunta é ambígua no bom sentido — cobre duas coisas reais e distintas do sistema, e vale
responder as duas para não faltar contexto na decisão:

**(a) Perfis de acesso (papéis de usuário).** Hoje existem exatamente 4: Admin, DI, DG e
Equipe de Revisão — fixados desde a decisão de requisitos v1.1. Adicionar um 5º papel (ex.:
"Cliente" leitor, "Gerente") é possível, mas **não é configuração — é migração de esquema**:
o papel é um Enum do banco (`app/db/models.py`), e a auditoria técnica (achado D.2) já
registrou que esse Enum é reforçado de verdade em Postgres (`native_enum`) mas não em SQLite
— ou seja, cada novo papel precisa de migração Alembic + revisão de todo lugar que decide
comportamento por papel (a lógica de escopo DI×DG usada na triagem, por exemplo, ver v1.4
§8.1). Está coberto pelo mesmo trabalho do **P1.6** (CRUD administrativo) — a recomendação é
desenhar P1.6 já pensando em "papel é dado, não é `if`", para que o 5º e 6º perfil sejam
cadastro, não deploy.

**(b) Perfis de critério de revisão (um "modelo" de regras reaproveitável).** Esta é a
leitura mais provável dado o contexto do projeto: poder ter, por exemplo, um perfil
"educacional financeiro" e um perfil "onboarding corporativo", cada um com seu conjunto de
regras/critérios de qualidade, e **aplicar o mesmo perfil a vários projetos** sem reconfigurar
regra por regra a cada cliente novo. Isto não existe hoje nem como mock — o mock atual
(`_obter_regras_ativas`) devolve 4 regras fixas por projeto individual. É extensão direta do
**P1.5** (que já está no backlog: `RegraEstilo`, `GuiaEstilo`, `CriterioQualidade` reais):
adicionar uma tabela `PerfilDeRevisao` que agrupa regras/critérios e pode ser **atribuída**
a N projetos, em vez de cada projeto ter sua própria cópia solta. Esforço marginal sobre o
P1.5 já planejado — não é um item novo do zero.

**Recomendação:** se a pergunta era (a), a resposta prática é "sim, mas trate como parte do
P1.6, não como item isolado". Se era (b), a resposta é "sim, e é quase de graça em cima do
P1.5 já planejado — vale já desenhar P1.5 com essa tabela de perfil desde o início, para não
refatorar depois". Recomendo confirmar qual das duas leituras é a intenção antes de estimar
prazo, porque o esforço e a urgência são bem diferentes.

---

## P6 — Limites de escopo: imagem, vídeo, UX e funcionamento (perguntas de 2026-07-28)

Nove perguntas de capacidade trazidas pela área de negócio. A análise completa — com o
custo estimado de cada caminho e as decisões registradas — está em
[REQUISITOS-v1.5.md](../requisitos/REQUISITOS-v1.5.md). Aqui ficam só os itens novos que ela gerou.

**O achado que organizava o resto, e a correção de 2026-08-03:** cinco das nove perguntas
(texto × imagem, UX, botão, vídeo rodando, modal abrindo) foram registradas como dependentes
do **mesmo** pré-requisito — renderizar o curso em navegador headless, o **P3.1**. O P3.1 foi
construído em 2026-08-02 e **destrava uma dessas cinco** (texto × imagem), mais parte da
segunda (UX da tela parada: hierarquia, contraste, poluição).

> **Botão, vídeo e modal são interação, não fotografia.** Captura de tela não clica — e
> mesmo o P3 completo não responde essas três. Elas são o **P6.4** (decisão de produto
> sobre entrar em QA funcional), que segue não tomada. Corrigido também no
> [CADERNO-DEFINITIVO.md](CADERNO-DEFINITIVO.md), onde a promessa aparecia sem ressalva.

As demais estão respondidas abaixo ou já cobertas por P3/P5.3.

| # | Item | Origem | Esforço | Nota |
|---|------|--------|---------|------|
| P6.1 | **Roteiro de referência como segundo insumo** — comparar o DOCX/PPTX do roteiro com o texto extraído do SCORM | v1.5 §4.3 | **P/M** | Melhor retorno por esforço do lote: reaproveita a leitura de DOCX/PPTX do P5.1/P5.2 e a extração já existente. Pega parágrafo não implementado, texto trocado de tela, versão desatualizada. **Não** precisa de P3 |
| ✅ P6.2 | ~~**Verificação estática de integridade**~~ **FEITO (2026-07-30)** | v1.5 §6 | **P/M** | `app/services/integridade.py` + `testar_integridade.py` (**23 verificações**). Quatro checagens: `src`/`href` para arquivo ausente, mídia com 0 byte, âncora órfã e handler chamando função inexistente. Roda para todo pacote, sem cadastro. **Deliberadamente conservadora** — link externo, caminho montado por template, método de objeto e global do navegador ficam de fora: verificação barulhenta ensina o revisor a ignorar a seção inteira. **Não é QA funcional** (P6.4 segue pendente) |
| P6.3 | **Vídeo sem trilha de áudio / trilha silenciosa** | v1.5 §5.2 | **P** | `ffprobe`, custo zero, resultado binário. Não é revisão por IA — é checagem técnica, deve ficar ao lado da validação de pacote |
| P6.4 | **Decisão de produto: o sistema entra em QA funcional?** | v1.5 §6 | — | Não é código. "O botão funciona?" é outra disciplina; aceitar isso muda a proposta de valor. Mesma pergunta de posicionamento que P5.1/P5.2 levantou, numa dimensão maior. Bloqueia dimensionar o P3 runtime |
| ✅ P6.5 | ~~**Regra de marca verificável estaticamente (cor proibida)**~~ **FEITO (2026-07-30)** | RF-050, [v1.7](../requisitos/REQUISITOS-v1.7.md) §1.2 | **P** | Tabela `paletas_marca` (migração `cfaaa1e796b7`), `app/services/marca.py`, cadastro no Admin e `testar_marca.py` (**37 verificações**). Acha `#RGB`/`#RRGGBB`/`rgb()`/`val="RRGGBB"` no fonte, **normalizando** (a mesma cor escrita de outro jeito não escapa). **Nenhum enum novo** — usa `Regra do Cliente` + escopo `Visual`, então o system prompt fica intocado e o apontamento nunca é auto-aplicável. Precedência **campo a campo** (unir listas impediria liberar uma cor no projeto). A cobertura parcial é declarada em três lugares. Detalhe em [v1.9](../requisitos/REQUISITOS-v1.9.md) |

**Cadastro dos requisitos de texto do cliente/projeto** (nome da empresa em maiúscula,
"Cliente" com C maiúsculo) **não gera item novo**: o modelo existe desde o P1.5 fatias 1 e
2 — o que falta é tela, e isso é o **P1.6**. Ver [v1.7](../requisitos/REQUISITOS-v1.7.md) §1.1.

**Já coberto, não gera item novo:** texto × imagem e validação de UX → **P3.1–P3.4**
(análise visual; UX é diagnóstico, *nunca* auto-aplicável — v1.2 §5). Revisão de vídeo →
**P5.3** (as três fases seguem válidas). "A API dá conta de muita informação?" → **sim**,
o limite é a trava de custo `IA_MAX_LOTES=40`, não a API — ver v1.5 §3.

---

## P7 — Provedores de IA por tipo de revisão (pedido de 2026-07-28)

Hoje é **um** provedor, **um** modelo, configuração **global** no `.env`
(`ANTHROPIC_API_KEY` lida pelo SDK, `IA_EFFORT`, `IA_THINKING`, `IA_TAMANHO_LOTE`,
`IA_MAX_LOTES`, `IA_PARALELISMO`). Não há noção de "tipo de revisão" na configuração —
porque só existe um tipo. O `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` já responde **qual**
fornecedor por tarefa e a política de retenção de cada um; o que falta é o **mecanismo**.
Análise completa em [v1.7](../requisitos/REQUISITOS-v1.7.md) §3. Requisito: **RF-052 [NOVO]**.

| # | Item | Quando | Esforço | Nota |
|---|------|--------|---------|------|
| ✅ P7.1 | ~~**Camada de provedor para texto**~~ **FEITO (2026-07-29)** | ~~agora~~ | **P** | `app/services/ia.py` + `app/core/erros.py` + `scripts/testar_ia.py` (**78 verificações de custo zero**, na CI). `IA_TEXTO_PROVEDOR`/`IA_TEXTO_MODELO`, **dois** provedores implementados (Anthropic e Gemini) e **zero** mudança de comportamento para quem não configura nada. Provedor desconhecido **falha alto** em vez de cair na Anthropic em silêncio; o Gemini **não herda** `ANTHROPIC_MODEL`; o schema é **traduzido** (o `responseSchema` do Google não aceita `additionalProperties`), não duplicado; erro de negócio **não** é retentado. Fechou o achado **W.4** de brinde (provedor agora é fechado em `finally`). **Validado contra a API real do Gemini em 2026-08-01** (revisão #33: 64.467 tokens de entrada, 26.453 de saída, 210 apontamentos num PPTX) — a afirmação anterior de que nunca rodara ficou desatualizada. Desde 2026-08-01 a **leitura de guia também passa pela camada** ([v2.1](../requisitos/REQUISITOS-v2.1.md)). Decisões em [v1.8](../requisitos/REQUISITOS-v1.8.md) |
| P7.2 | **Provedor de visão** (`IA_VISUAL_*`) | depois do **P3** | **P** sobre o P3 | Antes do P3 existir, é campo de configuração que não faz nada — e que alguém vai preencher achando que fez |
| P7.3 | **Provedor de transcrição** (`IA_TRANSCRICAO_*`) | se a fase 2 do **P5.3** for aprovada | **P** sobre o P5.3 | Aqui há decisão real de fornecedor (Whisper/AWS/Google): a API da Claude não transcreve áudio |

**Duas restrições registradas com o requisito:** (a) a configuração é **por ambiente, não
por cliente** — por cliente multiplicaria a matriz de teste e ampliaria a superfície de
vazamento; (b) cada provedor novo é um **contrato** novo (retenção, treinamento,
jurisdição), decisão de negócio e segurança, não de código. **Dependência:** o teto de
custo do **P0.12** pressupõe um provedor só; com mais de um, precisa ser por provedor,
senão o alerta mede metade da conta.

### Dívida registrada (2026-07-29) — conta do Gemini em Gmail pessoal

A chave do Gemini para o experimento de comparação de provedor foi criada no Google AI
Studio (projeto `revvo-revisao-ia-teste`), com **faturamento habilitado** — obrigatório,
porque no Nível gratuito o Google usa prompt e resposta para melhorar produtos, o que
quebraria a mesma garantia que protegemos hoje na Anthropic (ver
`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` §2.3).

**A conta é o Gmail pessoal do responsável técnico, não `@revvo.com.br`.** Decisão
deliberada e aceita para a fase de experimento (US$ 10 de pré-pago, frases de teste, sem
conteúdo de cliente). O que ela cria de dívida: a credencial, a conta de faturamento e o
poder de revogar a chave ficam presos a uma conta pessoal — é a mesma classe do achado
**I.2** (segredo sem cofre, sem rotação testada) e o mesmo risco operacional que já se
materializou com a Anthropic (crédito esgotado, compra travada por permissão).

**Quando pagar a dívida:** no momento em que o Gemini deixar de ser experimento — ou seja,
junto com o P7.1 sendo promovido a caminho definitivo, ou no marco de deploy real (P0.3 +
I.2), o que vier primeiro. A troca é recriar projeto e chave sob conta corporativa e
apagar a antiga; não há migração de chave entre contas. **Regra que vale desde já:** nada
de conteúdo real de cliente nessa chave enquanto ela viver na conta pessoal.

---

## Medições de referência

Guardadas para comparação futura. Modelo `claude-sonnet-5`, esforço padrão do modelo.

| Pacote | Fragmentos | Distintos | Lotes | Apontamentos | Ocorrências | Tempo | Custo |
|---|---|---|---|---|---|---|---|
| `claude.zip` (CAIXA, 43 MB) | 868 | 821 | 9 | 29 | 30 | **11 min 04 s** | **US$ 1,25** |
| `builder.zip` (21 MB) | 235 | 119 | 2 | 14 | 57 | **1 min 01 s** | **US$ 0,115** |

Perfilamento (sem custo de IA), **antes e depois do suporte a JSON**:

| Pacote | Formato | Fragmentos antes → depois | Elegíveis | Custo estimado | Veredito |
|---|---|---|---|---|---|
| `claude.zip` | TAR (nomeado .zip) | 868 → **868** | 77% | US$ 0,74 | ✅ Ótimo (inalterado) |
| `builder.zip` | ZIP | 235 → **420** | 85% | US$ 0,15 | ✅ Ótimo |
| `storyline.zip` | ZIP | 25 → **222** | **92%** | US$ 0,12 | ✅ Viável (era inútil) |
| `gomo.zip` | ZIP | 2.004 → **2.737** | 39% | US$ 0,55 | ⚠️ Conteúdo em inglês — é export de **template**, não curso finalizado. Ver P2.3b |

---

## Sequência recomendada

### Já executado (2026-07-26)

Em ordem de conclusão: **P0.1** (paralelismo, 4,2×) → **P2.1 + P2.2 + P2.3** (JSON,
que abriu o Storyline) → **P0.4** (auditoria) → **P0.5 + P0.7** (cancelar, limite de
simultâneas) → tolerância a falha por lote → **P0.6b** (cancelamento efetivo) →
**P0.9** (fim da CDN) → **P0.11** (renovação de sessão) → **P0.8** (WCAG estático) →
**P0.2** (Alembic) → **P1.2 + P1.1** (ancoragem e geração do pacote revisado) →
**P1.3 + P1.4** (abas com ação em massa e diff no XLSX).

### Próximo (revisado em 2026-07-29)

O P1.5 fechou (5 fatias) e o **P7.1 fechou**, puxado para a frente porque ganhou motivo
real — a chave do Gemini criada em 2026-07-29 para o experimento de comparação. Ordem
vigente:

1. **P2.7** (gabarito) — depende de agenda de pessoas, não de código, e desbloqueia sozinho
   toda decisão de qualidade: metas de aceite, comparação entre modelos
   e quantificação da variabilidade. **É o maior item em aberto do projeto** — e agora
   também é o que falta para o experimento Claude × Gemini significar algo: sem gabarito,
   "o Gemini achou menos apontamentos" não distingue "é pior" de "é mais conservador"
2. ~~**P0.12**~~ ✅ **feito em 2026-07-29**, logo após o P7.1, como planejado
3. **P1.6** (CRUD administrativo) — o maior valor da lista: sem ele, cadastrar cliente,
   projeto **e regra** exige rodar SQL no servidor, e o ganho do P1.5 não chega ao Admin.
   Nasce já com os quatro níveis de precedência, "papel é dado, não `if`" e `PerfilDeRevisao`
   previsto (P1.10b)
4. **P6.5 + P6.2** (cor proibida e integridade estática) — depois do P1.6, de propósito:
   RF-050 é cadastro, e sem tela nasce inutilizável como as regras do P1.5 nasceram
5. **P6.1** (roteiro de referência como segundo insumo) — melhor retorno por esforço do
   lote P6, não depende do P3
6. **P0.3 + I.2 juntos · P0.6 · P0.10** e o que resta do **P0.8** (só NVDA, desde
   2026-08-04) — endurecimento antes
   de cliente real. A chave do Gemini **aumenta** o peso do I.2: agora são duas credenciais
   de fornecedor no mesmo `.env`
7. **P1.8** (notificações por SMTP) e **P1.7** (recuperação de senha, que depende dela)
8. **P3** — revisão visual, e só então **P7.2** (provedor de visão)
