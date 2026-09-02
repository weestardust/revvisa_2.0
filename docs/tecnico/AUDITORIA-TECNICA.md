# Auditoria Técnica — Sistema de Revisão de SCORM por IA

> Realizada em: 2026-07-27
> Escopo: infraestrutura do projeto, segurança, pipeline do worker, camada de serviços, banco de dados/migrações, ferramentas operacionais e verificação cruzada do [BACKLOG.md](../produto/BACKLOG.md).
> Método: leitura integral do código-fonte (`app/`, `alembic/`, `scripts/`) por múltiplos agentes especializados, com verificação de cada achado no arquivo real (`arquivo:linha`).

## Resumo executivo

O sistema está em estado bem mais maduro do que o comum para um projeto sem testes automatizados formais: a lógica de negócio (ancoragem de texto, remontagem de pacote, permissões, auditoria) é sólida, a autorização é centralizada e consistente, não há injeção de SQL, e a maior parte dos 7 itens verificados do BACKLOG como "✅ concluído" **de fato confere com o código**. Os problemas reais encontrados se concentram em três frentes:

1. **Infraestrutura do projeto** (fora do código): não há controle de versão, os segredos reais de produção estão em texto puro dentro de uma pasta sincronizada na nuvem (OneDrive), e há um arquivo de cliente real de 43 MB solto na raiz do projeto.
2. **Robustez do worker sob falha**: o mecanismo de redelivery do Celery (`task_acks_late`) pode duplicar apontamentos e **cobrar a IA em dobro** se o worker cair no meio de uma revisão — um risco de custo real, não teórico, já que o próprio backlog registra que isso já aconteceu uma vez (`Ctrl+C` na revisão #4).
3. **Um gap entre o que o BACKLOG.md declara e o que o código faz**: o log de auditoria de **login nunca é chamado**, apesar de estar listado como coberto.

Nenhum achado crítico de segurança clássica (SQLi, XSS, IDOR, zip-slip) foi confirmado — essas defesas existem e funcionam. Os achados de maior severidade são de **disponibilidade/custo** (zip bomb, duplicação de cobrança de IA) e de **integridade de dados sob concorrência/falha**, não de exposição de dados de terceiros.

---

## 1. Infraestrutura do projeto (achados fora do código)

| # | Achado | Severidade | Detalhe |
|---|---|---|---|
| I.1 | **Não é repositório Git** | Alto — ✅ **Corrigido em 2026-07-27** | `Sistema de RO-RQ` não está sob controle de versão (confirmado: nenhum `.git`). Existe um `.gitignore` bem escrito (cobre `.env`, `*.db`, `*.zip`, `validacao/`) mas ele não protege nada porque não há repositório para versionar. Não há histórico, não há como reverter uma mudança quebrada, não há como colaborar com outra pessoa sem trocar a pasta inteira. **Correção:** repositório Git **local** iniciado (commit inicial, 65 arquivos, 14.393 linhas). Antes do primeiro `git add`, o `.gitignore` foi corrigido — faltava `.venv-1/` (só `.venv/` estava listado) e `*.xlsx`/`*.pptx`/`*.docx` (relatórios exportados e os novos formatos de entrada P5.1/P5.2 são conteúdo de cliente, mesma classe do `*.zip` já protegido); `atendimento-pj-varejo-REAL-ZIP.zip` (45 MB, dado real de cliente) já caía no `*.zip` existente. Conferido manualmente antes do commit: `.env.example` só tem placeholder, nenhum segredo real. **Nenhum push foi feito** — é um repositório só local; decidir remoto (GitHub/GitLab privado) é passo separado, de time. |
| I.2 | **Segredos reais em texto puro numa pasta sincronizada na nuvem** | Alto | O `.env` real (não o `.env.example`) contém a chave de produção da API Anthropic e o `SECRET_KEY` de assinatura JWT em texto puro, dentro de `OneDrive\Desktop\...` — ou seja, esses segredos são replicados para qualquer outro dispositivo/conta vinculado ao mesmo OneDrive, ficam em cache do próprio serviço de sincronização, e não têm camada de criptografia adicional. Não há evidência de comprometimento, mas o desenho é frágil: rotação de chave nunca foi testada e não há cofre de segredos (Vault, Key Vault, etc.). |
| I.3 | **`.env` desatualizado em relação ao `.env.example`** | Médio | `.env.example` (26/07 20:53) já lista `SESSAO_MAXIMA_HORAS`, `CANCELAMENTO_TTL_SEGUNDOS`, `IA_PARALELISMO`, `RETENCAO_FALHA_HORAS`, `MAX_REVISOES_SIMULTANEAS`, `REVISAO_MINUTOS_ABANDONO`, `JS_ARQUIVOS_CONTEUDO/BIBLIOTECA`; o `.env` real (26/07 17:12) não tem nenhuma dessas variáveis. O sistema depende inteiramente dos defaults hardcoded em `os.getenv(..., "valor")` espalhados pelo código para não quebrar — funciona hoje, mas é fácil um novo default futuro divergir silenciosamente do que o time acha que está configurado. Recomendo consolidar todas as variáveis realmente ajustáveis em um único `.env`, com o valor efetivo explícito. |
| I.4 | **Arquivo de cliente real de 43 MB na raiz do projeto** | Médio | `atendimento-pj-varejo-REAL-ZIP.zip` (43 MB, nome sugere conteúdo real de cliente) está na raiz, junto com `relatorio-revisao-2.xlsx`. O `.gitignore` exclui `*.zip`, mas — de novo — não há Git. Esse conteúdo potencialmente confidencial vive só na sincronização do OneDrive, sem controle de acesso próprio. |
| I.5 | **Dois ambientes virtuais duplicados** | Baixo | `.venv/` (104 MB) e `.venv-1/` (55 MB) coexistem — provavelmente um resquício de recriação do ambiente. Não é um risco, mas é 150+ MB de lixo e uma fonte plausível de "funciona no meu venv mas não no outro". |
| I.6 | **Banco de produção/dev é SQLite num único arquivo local** | Info | Esperado para o estágio atual (o próprio `.env.example` já documenta a URL de Postgres para produção), mas reforça que hoje não há backup automatizado do `scorm_review.db` — a cópia `scorm_review.db.antes-alembic` existe só porque foi feita manualmente antes da migração. |

---

## 2. Segurança (API, autenticação, upload)

| # | Achado | Severidade | Local |
|---|---|---|---|
| S.1 | **Proteção contra zip bomb pode ser contornada** | Alto — ✅ **Corrigido em 2026-07-27** | `app/worker/tasks.py:355-364`. A checagem soma `file_size` do cabeçalho do ZIP (dado não confiável, controlado pelo atacante) e compara a `MAX_EXTRACTED_BYTES` **antes** de `extractall()`. O `zipfile` do Python não trunca a descompressão pelo `file_size` declarado — só é limitado pelo `compress_size`. Um ZIP malicioso pode declarar `file_size` pequeno e ter um stream DEFLATE que expande para gigabytes, passando pela checagem e estourando disco durante a extração real. (O caminho TAR, linhas 367-380, não tem esse problema porque `tarfile` respeita o tamanho do cabeçalho mesmo com compressão.) **Correção:** a checagem de `file_size` declarado foi mantida como rejeição rápida e barata, mas a defesa real agora é extrair membro a membro contando os bytes REAIS que saem do stream DEFLATE (blocos de 1 MiB), abortando no meio da extração se o total ultrapassar `MAX_EXTRACTED_BYTES` — em vez de confiar no valor declarado e chamar `extractall()` de uma vez. |
| S.2 | **Corrida (TOCTOU) no limite de 3 revisões simultâneas** | Médio — ✅ **Corrigido em 2026-07-27** | `app/api/routers/upload.py:83-107` conta revisões em andamento e só depois insere a nova linha, sem lock/constraint no banco entre as duas operações. Uploads paralelos do mesmo usuário podem furar o limite de `MAX_REVISOES_SIMULTANEAS`. **Correção:** `SELECT ... FOR UPDATE` na linha do próprio usuário antes de contar, travando pela duração da transação (até o commit do INSERT) — serializa uploads simultâneos do MESMO usuário sem afetar usuários diferentes entre si. Real em Postgres; no-op em SQLite (dev), onde o próprio arquivo já serializa escritores. |
| S.3 | **Sem rate limiting em nenhum endpoint, inclusive `/auth/login`** | Médio — ✅ **Corrigido em 2026-07-27** | `app/api/routers/auth.py:68-107`, `app/main.py` (geral). A comparação de hash em tempo constante (linhas 91-93) evita side-channel de tempo, mas não impede força bruta/credential stuffing ilimitados — não há throttling nem bloqueio de conta. **Correção:** `app/core/rate_limit.py` (novo módulo, janela fixa via Redis — sem biblioteca nova, reaproveita a dependência já obrigatória do Celery) aplicado em `/auth/login`: 10 tentativas/IP a cada 5 min, 429 acima disso. Testado ao vivo: 10 tentativas passam, a 11ª bloqueia. Fail-open se o Redis cair (mesma filosofia de `app/core/progresso.py`). Demais endpoints seguem sem limite — este era o caso mais crítico (login). |
| S.4 | **Sem CORS/security headers explícitos** | Baixo/Info | `app/main.py` não define `CORSMiddleware` nem `X-Frame-Options`/`CSP`/`HSTS`. Não é explorável no desenho atual (SPA same-origin), mas é ausência de defesa em profundidade caso a infraestrutura na frente mude. |
| S.5 | **Truncamento de senha do bcrypt sem tratamento explícito** | Info | `app/core/security.py:77`. Sem `truncate_error=False` explícito; senha muito longa pode gerar erro em vez de comportamento previsível. Baixo risco prático. |

**Pontos verificados e sólidos** (não precisam de ação): autorização por projeto (`validar_acesso_projeto`/`validar_acesso_revisao`) aplicada de forma consistente, com 404 (não 403) contra enumeração; JWT com algoritmo fixo, assinatura e expiração validadas em toda requisição; proteção contra zip-slip (`_validar_caminhos`, realpath) antes de qualquer `extractall`; upload em streaming de 1 MB com limite real de bytes (não `Content-Length` mentido); nomes de arquivo temporário por UUID; nenhuma SQL crua, nenhum `eval`/`exec`/`pickle`; Celery configurado para rejeitar pickle; nenhum `except:` mudo; nenhuma stack trace vazada ao cliente; nenhuma credencial hardcoded.

---

## 3. Pipeline do worker (`app/worker/tasks.py`, ~2000 linhas)

| # | Achado | Severidade | Local |
|---|---|---|---|
| W.1 | **Redelivery do Celery pode duplicar apontamentos e cobrar a IA em dobro** | **Crítico** — ✅ **Corrigido em 2026-07-27** | `app/core/celery_app.py:59,64` (`task_acks_late=True` + `task_reject_on_worker_lost=True`) + `app/worker/tasks.py:1597-1706` (`_persistir_apontamentos` só faz `add_all`/`commit`, nunca verifica/limpa apontamentos existentes da mesma revisão). Se o worker morrer (OOM, `kill -9`) depois do commit dos apontamentos mas antes do ACK da mensagem, o Celery reentrega a tarefa inteira: reextrai, **chama a IA de novo em todos os lotes** (custo pago duas vezes) e insere um segundo conjunto completo de apontamentos para a mesma revisão. Não é hipotético — é exatamente a classe de bug que já causou a revisão #4 travada (registrada no BACKLOG). |
| W.2 | **Lote 1 sem isolamento de falha** | Alto — ✅ **Corrigido em 2026-07-27** | `app/worker/tasks.py:1479`. Só os lotes 2+ têm tratamento de "um lote ruim não derruba a revisão inteira" (linhas 1519-1529). Uma exceção no lote 1 (ex.: resposta da IA sem bloco de texto, JSON malformado) aborta a revisão inteira com zero apontamentos — contradiz a intenção de resiliência do resto do código. **Correção:** lote 1 agora tem o mesmo `try/except` dos lotes 2+ (conta como lote perdido, revisão segue PARCIAL). Efeito colateral aceito: se o lote 1 falhar antes de gravar o cache do prompt, os lotes seguintes rodam em paralelo sem o desconto de cache — mais caro nesse cenário raro, mas nunca mais perde a revisão inteira. |
| W.3 | **Reaplicação de ajustes também duplica trilha em redelivery** | Alto — ✅ **Corrigido em 2026-07-27** | `app/services/pacote.py:351-375` (`gerar`) sempre insere novas linhas de `AjusteAplicado` sem apagar as anteriores da mesma revisão — mesmo cenário de redelivery do item W.1, aplicado ao histórico de ajustes. **Correção:** mesmo padrão `delete()`-antes-de-`add_all()` do W.1, aplicado a `AjusteAplicado`; o dublê de sessão de `scripts/testar_aplicacao.py` foi atualizado para suportar a nova chamada (`.query().filter().delete()`) sem custo de banco. |
| W.4 | **Cliente Anthropic nunca fechado explicitamente** | Médio — ✅ **Corrigido em 2026-07-29** | `app/worker/tasks.py:1438`. `anthropic.Anthropic()` criado por invocação sem `with`/`.close()`; em um worker de vida longa processando muitas revisões, pode acumular conexões abertas. **Correção (efeito colateral do P7.1):** o cliente deixou de ser criado no worker. A camada de provedor (`app/services/ia.py`) expõe `fechar()` — e também serve como gerenciador de contexto —, e `_revisar_fragmentos` o chama num `finally`, portanto as conexões são liberadas inclusive quando a revisão termina por cancelamento ou falha. Travado por teste em `scripts/testar_ia.py`. |
| W.5 | **Log de auditoria de LOGIN nunca é chamado, apesar de listado como coberto** | Alto (discrepância de documentação) — ✅ **Corrigido em 2026-07-27** | `app/db/models.py` define `AcaoAuditoria.LOGIN` e `REVISAO_REPROCESSAR`, mas nenhum dos dois tem chamada real em lugar nenhum do código — `auth.py` nem importa `auditoria`. O BACKLOG.md (item P0.4) afirma explicitamente "Registra login, upload, triagem, exportação e cancelamento". Login é o único da lista que **não é** registrado de fato. **Correção:** `POST /auth/login` agora chama `registrar_auditoria(..., AcaoAuditoria.LOGIN, recurso=f"usuario:{usuario.id}")` após emitir o token. `REVISAO_REPROCESSAR` continua sem chamada — não existe funcionalidade de reprocessamento no código hoje (backlog P0.6). |

**Pontos sólidos**: paralelismo de lotes via `ThreadPoolExecutor` sem estado mutável compartilhado além de um contador protegido por `Lock`; teto de custo (`IA_MAX_LOTES`) aplicado antes de qualquer lote rodar; cancelamento cooperativo checado em todas as fronteiras razoáveis (antes/depois da extração, antes do lote 1, dentro de cada lote paralelo antes da chamada paga); pasta de extração sempre limpa via `finally`; sessão de banco sempre fechada; zip-slip e limite de tamanho tratados antes da extração real (mitigado pelo achado S.1 acima, que é sobre o *tamanho declarado* mentir, não sobre o *caminho*).

---

## 4. Camada de serviços (ancoragem, remontagem de pacote, permissões, auditoria)

| # | Achado | Severidade | Local |
|---|---|---|---|
| V.1 | **Apóstrofo não escapado em atributo HTML âncora** | Alto — ✅ **Corrigido em 2026-07-27** | `app/services/ancoragem.py:185-188` + `app/worker/tasks.py:500-501,516`. `codificar()` só escapa `&` e `"` no ramo `COD_ATRIBUTO`, nunca `'`. Um atributo delimitado por aspas simples (`alt='...'`) corrigido para um texto com apóstrofo — comum em português ("d'água") — grava o `'` cru e fecha o atributo prematuramente, corrompendo a tag. **Correção:** novo código `COD_ATRIBUTO_SIMPLES` (escapa `'` → `&#39;`), gravado na extração conforme o delimitador REAL do atributo (grupo 2 = aspas duplas → `COD_ATRIBUTO`; grupo 3 = simples → `COD_ATRIBUTO_SIMPLES`). `COD_ATRIBUTO` original preservado sem alteração, para não invalidar âncoras já persistidas de revisões antigas. |
| V.2 | **Validação de HTML pós-edição não pega corrupção de atributo** | Médio | `app/services/pacote.py:115-123`. `_validar_html` só compara a lista ordenada de nomes de tag antes/depois; não valida atributos nem aninhamento. O bug V.1 passa por essa validação sem ser detectado. |
| V.3 | **Regra de autorização duplicada fora da fonte única** | Médio | `app/api/routers/revisoes.py:229-232, 277-280` reimplementam inline a mesma regra que `permissoes.py` centraliza, para dois endpoints de listagem. Uma mudança futura de política aplicada só em `permissoes.py` não propagaria para esses dois pontos. |
| V.4 | **Detecção de conflito não cobre âncoras estruturais (JSON)** | Baixo | `app/services/ancoragem.py:450-464`. `separar_sobrepostos` só compara `ini`/`fim` (âncoras tipo `span`); dois ajustes aprovados no mesmo caminho JSON não são pegos aqui, e só falham depois com uma mensagem genérica ("Conteúdo divergente") — seguro, mas inconsistente com a UX pretendida. |

**Pontos sólidos**: o zip original nunca é mutado (a remontagem sempre extrai para uma pasta de trabalho separada); offsets calculados de forma consistente em codepoints Python (sem mistura byte/codepoint); reaplicação em ordem reversa evita drift de offset; permissões aplicadas de forma uniforme e escopadas por projeto (não por dono) em `upload.py`/`revisoes.py`/`relatorio.py`; falha ao gravar log de auditoria (quando o evento *é* chamado) nunca desfaz a operação de negócio já commitada — a invariante declarada no BACKLOG se confirma nesse ponto.

---

## 5. Banco de dados e migrações

| # | Achado | Severidade | Local |
|---|---|---|---|
| D.1 | **Cascade de `Cliente` pode falhar em runtime se houver revisões** | Alto — ✅ **Corrigido em 2026-07-27** | `app/db/models.py:316` define cascade `all, delete-orphan` de `Cliente` para `ProjetoCurso`, mas a FK `revisoes_scorm.projeto_id` é `ondelete="RESTRICT"` (`models.py:437`, migração `651a7cf673b5:105`). Apagar um `Cliente` cujo projeto ainda tem revisões dispara `IntegrityError` no meio do cascade, em vez de uma falha limpa e previsível. **Correção:** removido `cascade="all, delete-orphan"` do relacionamento `Cliente.projetos` — o RF-002 nunca pede exclusão definitiva de cliente/projeto, só ativar/inativar, então o cascade nunca correspondia a uma operação real do produto. Mudança só de ORM (sem migração: não altera o schema do banco); nenhum código hoje chama `db.delete(cliente)`, então era um risco latente, não um bug em produção. |
| D.2 | **Enums não são reforçados no nível do banco em SQLite** | Médio-Alto — ✅ **Corrigido em 2026-07-27** | `app/db/models.py:236-238` (`_enum_col`) não usa `create_constraint=True`; em SQLite os campos de status/categoria/role viram `VARCHAR` livre, sem CHECK. Em Postgres (`native_enum=True` por padrão) o mesmo campo vira um ENUM real que rejeita valores inválidos. Ou seja: um bug que grava um status inválido passa silenciosamente em dev (SQLite) e só quebra em produção (Postgres) — divergência de ambiente que esconde bugs até o pior momento. **Correção:** `create_constraint=True` no modelo + migração `c0a844379d17` (escrita à mão — `autogenerate` não detecta CHECK embutido em Enum), testada numa cópia do banco antes de aplicar no real: CHECK confirmado nas 4 tabelas (`usuarios`, `revisoes_scorm`, `apontamentos`, `logs_auditoria`), índices preservados, 100% das linhas intactas (30 revisões, 348 apontamentos, 95 logs), inserção de status inválido agora rejeitada pelo SQLite. |
| D.3 | **Índices faltando para consultas de dashboard declaradas no próprio código** | Baixo | `app/db/models.py:448-449` comenta que o dashboard filtra por status "com frequência", mas só há índices simples em `usuario_id`, `projeto_id`, `status` — não um composto `(usuario_id, status)`. Mesmo padrão em `apontamentos` (linhas 560-592): índices individuais em vez de um composto `(revisao_id, status)`. |
| D.4 | **`UsuarioProjeto` sem índice utilizável por `projeto_id` isolado** | Médio | `app/db/models.py:389-394`. PK composta `(usuario_id, projeto_id)` só serve buscas que começam por `usuario_id`; "quais usuários têm acesso ao projeto X" faz varredura completa. |
| D.5 | **Conteúdo de cliente armazenado em texto puro** | Info | `app/db/models.py:556-558` (`trecho_original`, `sugestao`, `justificativa`) guardam texto de curso do cliente sem criptografia em repouso — provavelmente aceitável para o produto, mas vale confirmar contra qualquer cláusula contratual de confidencialidade. |

**Pontos sólidos**: as duas migrações Alembic reproduzem `models.py` campo a campo, sem divergência, para as 8 tabelas; `render_as_batch` corretamente condicionado a SQLite; a migração do RF-035 só adiciona colunas anuláveis (segura contra tabela não vazia, e de fato já foi aplicada preservando 19 revisões/297 apontamentos/18 registros de auditoria reais); `alembic.ini` não contém credencial real, só o placeholder padrão — a URL vem do ambiente, como o próprio código documenta.

---

## 6. Cobertura de testes e ferramentas operacionais

Confirmado: **não existe suíte pytest/unittest no projeto** (nenhum `test_*.py`, `*_test.py` ou pasta `tests/` fora do `.venv`). Toda verificação depende de scripts manuais em `scripts/`.

| # | Achado | Severidade | Local |
|---|---|---|---|
| T.1 | **Limpeza de pastas órfãs sem checagem de idade** | Alto — ✅ **Corrigido em 2026-07-27** | `scripts/limpeza.py:135-163` (`limpar_pastas_orfas`) apaga qualquer subpasta `extract_*`/`aplicar_*` só por existir, sem checar `mtime`. Rodado (ex.: cron diário) enquanto um worker está extraindo/aplicando de verdade, derruba a tarefa em andamento. **Correção:** nova variável `LIMPEZA_IDADE_MINIMA_PASTA_MINUTOS` (default 60 — maior que o pior tempo de processamento já medido e que o teto do detector de abandono); pastas mais recentes que o limite são puladas, não apagadas. |
| T.2 | ~~**Sem CI real possível hoje**~~ 🟡 **PARCIALMENTE CORRIGIDO (2026-07-28)** | Alto | Diagnóstico original: `testar_fluxo.py`, `testar_aplicacao.py` e `verificar.py` exigem API rodando manualmente, worker Celery ativo, Redis real e (para `testar_fluxo.py`) uma chave real da Anthropic que gasta dinheiro a cada execução. **O achado estava superestimado** — ver a nota logo abaixo da tabela. |
| T.3 | **`limpar_expirados` não exclui status em andamento** | Médio | `scripts/limpeza.py:106-132` apaga por `data_expiracao < now` sem checar se o status ainda é ativo (ex.: "Aplicando Ajustes"), podendo apagar uma revisão em voo cujo prazo apenas coincidiu. |
| T.4 | **`testar_fluxo.py` polui o banco real a cada execução** | Médio | Nenhuma limpeza da revisão/apontamentos/log de auditoria/pacote criados no teste; 5 uploads extras do passo 8 só são marcados "Falha", nunca removidos. Acúmulo permanente a cada rodada. |
| T.5 | **Credenciais hardcoded em `scripts/inicializar.py`** | Baixo | Senhas fixas (`Admin@123`, `Designer@123`) protegidas só por comentário, sem guarda de execução (ex.: recusar se `DATABASE_URL` parecer produção). O script em si é idempotente (bom). |

### Correção do achado T.2 (2026-07-28)

A premissa "os scripts de verificação exigem infraestrutura" vale para **um**
deles, não para os três. Ao conferir as dependências reais:

| Script | Precisa de quê | Custo | Roda em CI? |
|---|---|---|---|
| `testar_aplicacao.py` | Só imports de `app/` — sem DB, sem Redis, sem HTTP | zero | ✅ sim |
| `verificar_acessibilidade.py` | Só `os`/`re`/`sys` | zero | ✅ sim |
| `gerar_css.py --conferir` | Nada; falha se o CSS estiver desatualizado | zero | ✅ sim |
| `alembic heads` | Lê a pasta de versões; **não** conecta no banco | zero | ✅ sim |
| `verificar.py` | Redis, API, worker, banco | zero | ❌ diagnóstico local |
| `testar_fluxo.py` | API + worker + Redis + **crédito real** | centavos | ❌ manual |

`.github/workflows/verificacao.yml` roda todas as de custo zero a cada push e
pull request — **763 verificações mais 34 chamadas de rota** na data desta
revisão. A lista atual, passo a passo, está na seção "CI (GitHub Actions)" do
`CLAUDE.md`; repeti-la aqui só criaria duas contagens para manter.

**O que continua em aberto, e por quê:** `testar_fluxo.py` — o teste de fumaça
ponta a ponta, e o mais valioso que existe — segue fora da CI de propósito:
cobra da conta da Anthropic a cada execução, e rodá-lo a cada push viraria uma
fatura. Enquanto ele for manual, um verde na CI significa "não quebrei o que dá
para verificar de graça", **não** "está tudo certo". Fechar os 100% do T.2
exigiria um dublê da API da Anthropic (gravar/reproduzir respostas), que é
trabalho de porte médio ainda não feito.

> **Atualização de 2026-08-03 — o dublê foi feito (ROB-1).**
> `scripts/testar_e2e.py` entrou na CI: upload por HTTP → worker chamado **em
> processo** → apontamentos → triagem → aplicação → download, com conferência do
> arquivo entregue **byte a byte** em PPTX, DOCX e SRT, sem Celery, sem Redis e
> sem rede. O parágrafo acima subestimava o esforço: o dublê não precisou de
> gravar/reproduzir respostas reais — responder a partir do lote recebido é
> suficiente e mais robusto, porque não envelhece junto com o formato da API.
>
> **O que o T.2 ainda não cobre, e agora é o resíduo exato:** a fila do Celery, o
> Redis e a **qualidade** da revisão. O `testar_e2e` prova a mecânica do caminho;
> `testar_fluxo` continua sendo o único que exercita a infraestrutura real e a IA
> real, e continua fora da CI por custo.
>
> Este é também o item que sustentava a nota de Robustez em 7,0 na §13.3 (*"o
> caminho ponta a ponta continua sem teste automatizado"*). A nota nova sai da
> próxima rodada de auditoria, não daqui — quem implementou não se auto-avalia.

**Pontos sólidos**: `scripts/testar_aplicacao.py` usa fakes em memória — zero custo, zero poluição, e ainda assim testa conteúdo real do zip gerado (o mais confiável do conjunto); `scripts/verificar.py` faz checagem real de migração (compara `alembic heads` com o estado do banco, não só "processo rodando") e diff de conteúdo do CSS gerado; as asserções de `testar_fluxo.py`, apesar de não terem teardown, são genuinamente específicas (códigos HTTP, campos exatos, integridade do XLSX, presença de log de auditoria, corrida de cancelamento) — não são testes de fachada.

---

## 7. Verificação cruzada: BACKLOG.md "✅ concluído" vs. código real

Sete itens marcados como concluídos foram verificados linha a linha:

| Item | Veredito | Observação |
|---|---|---|
| P0.1 Paralelizar lotes de IA | ✅ Confirmado | `IA_PARALELISMO`, lote 1 isolado, `ThreadPoolExecutor` — bate exatamente com a descrição. |
| P0.4 Tabela `LogAuditoria` | 🟡 Parcialmente confirmado | Tabela e mecanismo existem e a falha é isolada corretamente **(W.5 acima é a exceção)** — login está listado mas nunca é chamado na prática. |
| P0.5/P0.6b Cancelar + detector de abandono | ✅ Confirmado | Endpoint, Redis, checagem cooperativa em fronteiras de lote, abandono lazy no polling — tudo bate. |
| P0.7 Máx. 3 revisões simultâneas | ✅ Confirmado (com ressalva S.2) | Refusal antes da gravação do arquivo confere; a corrida TOCTOU é uma lacuna não mencionada no backlog. |
| P0.9 Fim da CDN do Tailwind | ✅ Confirmado | Nenhuma referência viva a `cdn.tailwindcss` — só comentários históricos explicando a remoção. |
| P0.11 Renovação de sessão | ✅ Confirmado, inclusive a ressalva que o próprio backlog já assume | `POST /auth/renovar`, claim `sli`, teto absoluto, renovação automática no cliente — "não é refresh token de verdade" é reconhecido no próprio backlog. |
| P1.1 Aplicar ajustes / RF-035 | ✅ Confirmado | Endpoints existem, só grava `Aceito` + `auto_aplicavel`, zip original nunca tocado; contei **9** barreiras de validação distintas antes do download (o backlog diz "7" — diferença de agrupamento, não uma alegação falsa). |

**Conclusão da verificação cruzada:** o BACKLOG.md é confiável — 6 dos 7 itens conferem integralmente, e o único desvio real (auditoria de login) é pontual e fácil de corrigir. Isso é um sinal positivo sobre a disciplina de documentação do projeto, não um padrão de exagero.

---

## 8. Tabela consolidada de achados por severidade

| Severidade | Qtde | Itens |
|---|---|---|
| **Crítico** | 1 | W.1 (duplicação de apontamentos + cobrança dupla de IA em redelivery do Celery) — ✅ corrigido |
| **Alto** | 8 | I.1 ✅, I.2, S.1 ✅, W.2 ✅, W.3 ✅, W.5 ✅, V.1 ✅, D.1 ✅, T.1 ✅, T.2 *(9 no total contando infraestrutura — só I.2/T.2 seguem abertos)* |
| **Médio** | 9 | I.3, I.4, S.2 ✅, S.3 ✅, W.4, V.2, V.3, D.2 ✅, D.4, T.3, T.4 |
| **Baixo/Info** | 10 | I.5, I.6, S.4, S.5, V.4, D.3, D.5, T.5 *(I.5, os dois `.venv` duplicados, resolvido de fato pelo `.gitignore` — nenhum dos dois entra no repositório)* |

**Estado em 2026-07-27, fim do dia: 12 dos 28 achados corrigidos e verificados** (o crítico inteiro, 7 dos 8 "Alto" contando infraestrutura, e 3 dos 9 "Médio"). Abertos e sem mudança: I.2 (Alto/infraestrutura — decisão de time, não código), T.2 (sem CI), I.3, I.4, W.4, V.2, V.3, D.4, T.3, T.4 (Médio), e todos os Baixo/Info exceto I.5.

**Atualização 2026-07-28: T.2 passou a 🟡 parcial.** A CI existe
(`.github/workflows/verificacao.yml`) e roda a cada push as verificações de
custo zero — o achado tinha superestimado a dependência de infraestrutura, que
valia só para `testar_fluxo.py`. Ver a nota de correção na seção 6. Placar
revisado: **12 corrigidos, 1 parcial, 15 abertos.** Único "Alto" inteiramente em
aberto agora é o **I.2** (cofre de segredos).

**Atualização 2026-07-29: W.4 corrigido** como efeito colateral do P7.1 (camada
de provedor de IA — ver [REQUISITOS-v1.8.md](../requisitos/REQUISITOS-v1.8.md) §2.9). O
cliente da Anthropic não é mais criado no worker; o provedor tem `fechar()`,
chamado num `finally`. Placar revisado: **13 corrigidos, 1 parcial, 14
abertos.** Médios/Baixos ainda abertos: I.3, I.4, V.2, V.3, D.3, D.4, T.3, T.4,
T.5.

**Nota sobre o I.2 (2026-07-29):** o achado ganhou superfície. Uma chave do
Google Gemini foi criada para o experimento de comparação de provedor, então
agora são **duas** credenciais de fornecedor de IA no mesmo `.env` sem cofre —
e a do Gemini está numa conta Google pessoal, não corporativa (dívida
registrada de propósito na seção P7 do [BACKLOG.md](../produto/BACKLOG.md)). A
recomendação não muda: atacar junto com o P0.3, no marco de deploy real.

---

## 9. Recomendação de ordem de ataque

1. **W.1** (duplicação/cobrança dupla de IA) — é o único achado crítico e afeta dinheiro real a cada crash de worker. Corrigir exige tornar `_persistir_apontamentos` e `pacote.gerar` idempotentes (apagar/`upsert` por `revisao_id` antes de gravar) ou trocar para `task_acks_late=False` com uma estratégia de idempotência mais simples.

   **✅ Corrigido em 2026-07-27** (`app/worker/tasks.py`), mantendo `task_acks_late=True` — o auto-recovery em crash do worker continua existindo, só ficou seguro:
   - `_persistir_apontamentos` agora apaga qualquer `Apontamento` pré-existente do mesmo `revisao_id` antes de inserir o novo conjunto (`delete()` + `add_all()` no mesmo commit). Isso zera a duplicação de linhas em qualquer redelivery, independente de em qual ponto o worker morreu. Seguro porque, por desenho, nenhum apontamento fica visível para triagem humana antes deste método retornar e o status virar Concluído/Concluído Parcial — logo, uma linha pré-existente aqui só pode vir de uma tentativa anterior que nunca terminou com sucesso.
   - `processar_scorm_task` agora sai imediatamente, sem reprocessar nada, se a revisão buscada no banco já está `CONCLUIDO`/`CONCLUIDO_PARCIAL` — cobre o caso em que a tentativa anterior chegou a terminar (commit final feito) e só o ACK que faltou, evitando uma chamada de IA inteiramente redundante.
   - **Residual conhecido, não corrigido aqui:** se o crash acontece *depois* da IA responder mas *antes* do commit de `_persistir_apontamentos` (janela estreita), a IA ainda é cobrada duas vezes na redelivery — só não duplica mais os dados. Fechar esse último trecho exigiria persistir um checkpoint de "IA já concluída para este `revisao_id`" (novo campo/coluna), o que é mudança de esquema, não o ajuste barato pedido aqui. Vale registrar como item de backlog se o time quiser fechar 100% do custo.
   - **✅ W.3 também corrigido em 2026-07-27** — mesmo padrão `delete()`-antes-de-`add_all()`, aplicado a `AjusteAplicado`.
2. **✅ S.1 corrigido em 2026-07-27** (zip bomb real) — a checagem de `file_size` declarado foi mantida como rejeição rápida, mas a defesa real agora e um contador cumulativo de bytes REAIS durante a extração membro a membro, abortando ao ultrapassar `MAX_EXTRACTED_BYTES`.
3. **✅ W.5 corrigido em 2026-07-27** (login não auditado) — `registrar_auditoria(..., AcaoAuditoria.LOGIN, ...)` chamado em `auth.py` após emitir o token.
4. **✅ I.1 corrigido em 2026-07-27** — repositório Git local iniciado, `.gitignore` corrigido antes do primeiro commit. **I.2 ainda aberto** (segredos reais em pasta de nuvem) — decisão de time, não código: mover para um cofre (mesmo que simples, tipo variável de ambiente do servidor de produção em vez de arquivo `.env`). Git local não resolve I.2 por si só — o `.env` real segue fora do repositório (correto, por design), mas continua vivendo em disco na pasta sincronizada.
5. **✅ V.1 corrigido em 2026-07-27** (apóstrofo não escapado) — novo código `COD_ATRIBUTO_SIMPLES`, gravado conforme o delimitador real do atributo. V.2 (validação que não pega corrupção de atributo) segue aberto como hardening geral, mas o caso concreto que V.1 descrevia não corrompe mais.
6. **✅ D.1 e T.1 também corrigidos em 2026-07-27** — ver detalhe nas seções 5 e 6. Os demais achados de médio/baixo impacto (D.2–D.4, T.2–T.5, S.2/S.3, V.2/V.3/V.4) seguem abertos e podem entrar no P0/P1 do próprio BACKLOG.md conforme prioridade do time.

---

## 10. Nota geral do projeto

Escala 0–10 por dimensão. Nota reflete o estado **hoje**, não o potencial — um item com boa
solução pendente de aplicar (ex.: retomada por lote, já mapeada no backlog) pontua pelo que
está implementado, não pelo plano.

| Dimensão | Nota | Justificativa |
|---|---|---|
| Arquitetura e qualidade de código | **8,0** | Camadas bem separadas (routers / services / worker), permissões centralizadas e reutilizadas quase em toda parte, sem gambiarra visível. Perde ponto pela duplicação pontual de regra de autorização (V.3) e pela ausência de teste automatizado para travar essa qualidade ao longo do tempo. |
| Segurança | **7,0** | Fundamentos corretos e verificados: zero SQLi, zero IDOR, JWT bem implementado, zip-slip bloqueado, sem segredo hardcoded. Perde ponto por uma proteção de zip bomb que pode ser contornada (S.1), ausência total de rate limiting (S.3) e uma corrida TOCTOU no limite de concorrência (S.2) — nenhum é trivial de explorar de fora, mas nenhum está de fato fechado. |
| Robustez do pipeline / integridade de dados | **5,0** | É a dimensão mais frágil. O bug de duplicação em redelivery do Celery (W.1) é crítico porque combina dinheiro real com um gatilho banal (queda do worker) e já tem precedente registrado no próprio backlog. Some a isso o lote 1 sem isolamento de falha (W.2) e a mesma classe de duplicação na trilha de ajustes aplicados (W.3). |
| Banco de dados e migrações | **7,5** | Migrações corretas e já validadas em banco real com dados de produção preservados — trabalho sério. Perde ponto pela divergência de enforcement de enum entre SQLite e Postgres (D.2, esconde bug em dev até estourar em produção) e pelo conflito cascade/RESTRICT não tratado (D.1). |
| Testes e integração contínua | **4,0** | Não existe suíte automatizada, e os três scripts que têm valor real de verificação exigem infraestrutura manual (API, worker, Redis, chave paga) — na prática não rodam a cada mudança. Compensa parcialmente a qualidade real das asserções em `testar_fluxo.py` e o design em memória de `testar_aplicacao.py`, que são bons exemplos apesar do contexto. |
| Disciplina operacional e infraestrutura | **4,0** | Sem controle de versão é o achado mais estrutural da auditoria — não é um bug, é a ausência da rede de segurança que tornaria qualquer outro bug reversível. Some a isso segredos reais em pasta de nuvem sem cofre e `.env` desatualizado em relação ao `.env.example`. |
| Documentação e honestidade do backlog | **9,0** | Ponto mais forte do projeto. BACKLOG.md e RELATORIO-EXECUTIVO.md são específicos, datados, mensuráveis e — confirmado nesta auditoria — **precisos**: 6 de 7 alegações de "concluído" conferem exatamente com o código, com a única exceção (auditoria de login) sendo pequena e de baixo esforço para corrigir. |

### Nota final: **6,4 / 10**

**Leitura da nota:** o sistema é um **MVP tecnicamente bem construído, mas não pronto para
produção com cliente real** — exatamente o diagnóstico que o próprio BACKLOG.md já fazia em
sua seção "P0 — Bloqueiam produção", agora com evidência de código para cada bloqueio. Os
fundamentos (arquitetura, segurança de acesso, modelagem de dados, disciplina de
documentação) são consistentemente bons a muito bons. O que puxa a nota para baixo não é
qualidade de engenharia — é **ausência de rede de segurança**: sem Git, sem CI, sem
idempotência garantida sob falha do worker. São exatamente os três tipos de proteção que
só aparecem quando um projeto já level up de protótipo para produto, e é para lá que este
projeto está indo, não de onde ele partiu mal.

### Nota de atualização — 2026-07-27, mesmo dia

Sete achados foram corrigidos e verificados nesta sessão: **W.1, W.3, W.5, S.1, V.1, D.1 e
T.1** — o crítico inteiro e a maior parte dos "Alto" que ancoravam as notas de Robustez,
Segurança, Banco de dados e Testes/operacional acima. Verificação feita com os próprios
scripts de custo zero do projeto (`scripts/testar_aplicacao.py`, ampliado com dublê de sessão
para o novo `delete()` do W.3, mais um script equivalente para os dois novos formatos PPTX/
DOCX do item 11 abaixo) — não com chamada real a IA nem com a suíte completa `testar_fluxo.py`.

**Deliberadamente não recalculei as notas numéricas da tabela acima.** Quem corrigiu o achado
não é a fonte independente que deveria reavaliar a nota — isso pediria uma nova passada de
auditoria (leitura do código do zero, como a original), não uma autoavaliação de quem fez a
correção. Ficam registrados os achados como corrigidos, com o resíduo conhecido em cada um
(ex.: W.1/W.3 ainda tem uma janela estreita onde a IA pode ser cobrada em dobro sem duplicar
dados — ver seção 9, item 1), para quem for reauditar decidir a nota com informação completa.

---

## 11. PPTX e DOCX como pacote de entrada (P5.1/P5.2, construído em 2026-07-27)

Pedido do cliente, analisado e estrategizado em [BACKLOG.md](../produto/BACKLOG.md) §"P5", e implementado
nesta sessão. Registro rápido do que foi feito, para a próxima auditoria não precisar
redescobrir:

- **Deteccão**: `_validar_e_extrair_pacote` (worker) reconhece PPTX (`ppt/presentation.xml`)
  e DOCX (`word/document.xml`) como pacote de pleno direito, sem exigir `imsmanifest.xml` —
  ambos já passam pela mesma defesa anti-zip-bomb do achado S.1, de brinde, por serem `.zip`.
- **Extração**: dois extratores novos (`_extrair_de_pptx_slide`, `_extrair_de_docx_documento`)
  seguem o mesmo padrão de âncora por intervalo bruto (`span`) já usado em HTML — sem
  dependência nova (`python-pptx`/`python-docx` foram deliberadamente evitados: reescrevem o
  arquivo inteiro ao salvar, o que contradiria a decisão do RF-035 de nunca reformatar).
- **Escrita/validação**: `pacote.gerar`/`_validar_zip` passam a saber qual arquivo-assinatura
  exigir no pacote remontado conforme o formato de origem; a validação pós-edição usa
  `ET.fromstring` (bem-formação XML), mais estrita que a comparação de tags do HTML.
- **Nome/tipo do arquivo baixado**: corrigido para preservar `.pptx`/`.docx` (e o
  `Content-Type` correspondente) em vez de forçar `.zip` — sem isso, o Word/PowerPoint não
  abririam o arquivo revisado por duplo clique.
- **Verificado ponta a ponta** com PPTX e DOCX reais mínimos (fabricados por
  `zipfile.ZipFile`, sem chamar IA): detecção → extração → aplicação de ajuste fabricado →
  validação → reabertura confirmando texto novo presente e antigo ausente.
- **Não coberto nesta rodada**: leitura de outros XML do PPTX (notas do apresentador,
  `layout`/`master`), e a decisão de produto sobre o nome/proposta de valor do sistema ao
  aceitar entrada que não é SCORM (`BACKLOG.md` §P5 já registra a pendência).

**Se eu tivesse que escolher UM item para justificar a nota não ser mais alta:** W.1 (duplicação
de apontamentos e cobrança dupla de IA em redelivery do worker) — é o único achado desta
auditoria que é simultaneamente crítico, barato de corrigir e já tem precedente real
registrado no histórico do próprio projeto.

---

## 12. Rodada de 2026-08-01 (noite) — observabilidade de falha

> Escopo desta rodada, declarado para não ser lido como mais do que foi: varredura
> **dirigida** sobre os caminhos de erro (`except`, escrita de status, mensagens que
> chegam à tela), sobre o código alterado no mesmo dia (camada de IA, guias, worker)
> e sobre o **histórico real do banco** — não uma releitura integral de `app/` como
> a rodada de 2026-07-27. O que ela achou veio do banco e do uso real, não de
> inspeção teórica.

### 12.1 Achados

| # | Achado | Severidade | Situação |
|---|---|---|---|
| O.1 | **Recusa do fornecedor de IA virava `500 Internal Server Error`** | Alto | ✅ Corrigido |
| O.2 | **`revisoes_scorm` não tinha coluna de erro** — a tela mandava o usuário "verificar o terminal do worker" | Alto | ✅ Corrigido |
| O.3 | **Falha total de IA registrada como "Concluído Parcial"** com zero apontamentos | Alto | ✅ Corrigido |
| O.4 | `criar_provedor()` fora do `try` em `extrair_candidatas` — erro de digitação no `.env` voltaria a produzir 500 mudo | Médio | ✅ Corrigido |
| O.5 | Leitura de guia fincada no SDK da Anthropic — funcionalidade **inalcançável** para quem só tem crédito no Gemini | Médio | ✅ Corrigido |
| O.6 | Sem `IA_PRECOS_USD`, não há estimativa de custo **nem teto ativo** | Baixo | ⬜ Aberto (decisão de configuração) |
| O.7 | Mensagem genérica leva 300 caracteres do texto do fornecedor para a tela | Baixo | ⬜ Aberto (aceito) |
| O.8 | Leitura de guia não grava consumo de IA no banco (só em log) | Baixo | ⬜ Aberto |

### 12.2 O que une O.1, O.2 e O.3

Os três são a mesma falha de desenho: **o sistema sabia por que tinha falhado e não
contava a ninguém**. Em O.1 a explicação ficou na coluna `erro` e no log; em O.2 não
havia sequer onde gravá-la; em O.3 o estado final tinha nome de sucesso.

Nenhum dos três aparece em log de erro, quebra teste ou dispara alarme. O sintoma é
sempre o mesmo relato do usuário: **"não aconteceu nada"**. E O.3 é o mais perigoso
dos três porque não parece falha nenhuma: uma revisão com zero apontamentos lê-se como
"revisamos e não achamos nada", e o revisor aprova material que ninguém revisou.

Detalhe que merece registro: **O.1 foi reportado como problema de interface** ("preciso
ver isso sendo carregado") e a primeira correção foi só de interface. O defeito real só
apareceu porque o usuário insistiu — *"não deveria ser só uma questão de mensagem"*.
Feedback de usuário sobre sintoma não determina onde está a causa.

### 12.3 O.4 — o mesmo erro, duas vezes, no mesmo dia

A varredura que produziu esta rodada encontrou o defeito de O.1 **no código escrito
para corrigir O.1**. `criar_provedor()` ficou fora do bloco protegido, então um valor
inválido em `IA_GUIA_PROVEDOR` voltaria a subir cru até o FastAPI.

É a justificativa mais concreta possível para o teste dedicado
(`scripts/testar_falhas.py`): a classe de erro é fácil de reintroduzir justamente
porque não dói na hora.

### 12.4 O.6 — o teto de custo está desligado hoje

`IA_PRECOS_USD` e `IA_TETO_USD_*` estão vazios. É o comportamento projetado no P0.12
(**"teto vazio = desligado"**, e nenhuma tabela de preços no código), mas com o Gemini
ativo o efeito prático é: tokens são registrados, dinheiro não é somado e **nenhum
limite bloqueia upload**. Não é regressão — é uma configuração que ninguém preencheu, e
que fica mais visível agora que o provedor mudou.

### 12.5 O que esta rodada NÃO cobriu

- Releitura integral de `app/` (a de 2026-07-27 segue sendo a auditoria de referência).
- Os achados abertos da rodada anterior: **I.2** (segredos sem cofre) continua sendo o
  único "Alto" inteiramente aberto, e **W.1** (redelivery do Celery duplicando
  apontamentos e cobrança de IA) segue sendo o item que mais pesa contra a nota.
- Qualquer verificação que exija chamada paga de API. O adaptador do Gemini agora tem
  **evidência de funcionamento real** (revisão #33, 64.467 tokens de entrada), o que
  corrige a afirmação anterior de que ele nunca havia rodado — mas o caminho de
  **documento** (PDF do guia) no Gemini foi verificado só contra dublê.

---

## 13. Auditoria de 2026-08-01 (noite) — reavaliação com nota

### 13.0 Declaração de conflito de interesse — leia antes da nota

**Esta auditoria NÃO é independente no sentido pleno.** Quem a executou escreveu boa
parte do código auditado, incluindo as correções desta mesma data. A seção 10 registra,
com razão, que *"quem corrigiu o achado não é a fonte independente que deveria reavaliar
a nota"*.

O que foi feito para reduzir — não eliminar — o viés:

- **Medição, não impressão.** Cobertura de linha obtida por instrumentação real
  (`sys.settrace` + `threading.settrace` sobre os 15 scripts), enumeração de rotas pelo
  esquema OpenAPI, leitura de `PRAGMA` no banco de verdade. Nenhuma nota apoiada em
  "parece bom".
- **Duas medições foram descartadas por estarem erradas** antes de virar número: a
  primeira passada de cobertura rodou os scripts sem executar `main()` (deu 25%, valor
  sem sentido) e a segunda não instrumentava as threads do TestClient (routers em 0%).
  Ambas ficam registradas aqui porque um número errado de cobertura é pior que nenhum.
- **A busca priorizou achar defeito, não confirmar acerto** — e achou: o item **A.1**
  abaixo é um XSS armazenado que sobreviveu a todas as rodadas anteriores.

Ainda assim, quem quiser a nota com validade externa precisa de outra pessoa (ou outro
modelo, em contexto limpo) refazendo a leitura. Este documento entrega a **evidência**
para isso, com métodos reproduzíveis.

### 13.1 O que foi verificado por execução

| Verificação | Método | Resultado |
|---|---|---|
| Rotas sem autenticação | OpenAPI + inspeção de `dependant` | **2 de 43**: `/` e `/health` — correto |
| Rotas `/admin/` sem `get_current_admin` | idem | **nenhuma** |
| IDOR em revisão/apontamento | leitura das 8 rotas com `{revisao_id}` | **todas** passam por `validar_acesso_revisao` |
| Idempotência de redelivery (W.1) | leitura de `tasks.py:2369` | presente e correta |
| Cobertura de linha de `app/` | `settrace` nos 15 scripts | **41%** (1.732 / 4.259) |
| Verificações que inspecionam texto-fonte | análise das chamadas `checar()` | **2%** (11 de 708) — o resto testa comportamento |
| FKs aplicadas no SQLite | `PRAGMA foreign_keys` | **desligadas** → achado A.2 |
| Escape de HTML na tela | interpolações em `innerHTML` | **1 real** → achado A.1 |

### 13.2 Achados novos

| # | Achado | Severidade | Local |
|---|---|---|---|
| ~~**A.1**~~ ✅ | **XSS armazenado via nome de cliente/projeto** — corrigido em 2026-08-02 (SEG-1), com lint na CI (SEG-2) | **Médio-Alto** | `app/static/index.html:1971` |
| A.2 | FKs declaradas **não são aplicadas** — `PRAGMA foreign_keys` nunca é ligado | Médio | toda conexão SQLite |
| A.3 | **Login, JWT e rate limit sem nenhuma verificação automatizada** | Médio-Alto | `auth.py` 0%, `security.py` 5%, `rate_limit.py` 0% |
| A.4 | `ancoragem.py` a **30%** — é o módulo que decide onde escrever no pacote do cliente | Médio | `app/services/ancoragem.py` |
| ~~A.5~~ ✅ | `erro.message` interpolado em `innerHTML` sem escape — corrigido em 2026-08-02 (SEG-1) | Baixo | `app/static/index.html:1975` |

#### A.1 — XSS armazenado (o mais grave desta rodada)

A linha monta `<option>` por concatenação e joga em `innerHTML`:

    seletor.innerHTML = '<option value="">Selecione…</option>' + projetos.map(
      (p) => `<option value="${p.projeto_id}">${p.cliente_nome} — ${p.projeto_nome}</option>`
    ).join('');

`cliente_nome` vem de `Cliente.nome`, cadastrado pelo AdminGlobal e validado apenas por
`Field(min_length=1, max_length=255)` — sem sanitização de HTML. A função de escape
**existe e é correta** (`esc()`, linha 2496) e é usada em quase toda a tela; aqui, não.

Um cliente cadastrado como `</option><img src=x onerror=...>` executa JavaScript no
navegador de **todo usuário** que abre a tela de upload, não só de quem cadastrou.

**Mitigante:** exige privilégio de AdminGlobal para plantar. **Agravante:** o payload
executa em sessões de usuários comuns — é escalada lateral. E o vetor mais provável nem
é ataque: é um nome legítimo com `&` ou `<` quebrando a tela em silêncio.

Correção: uma linha (`${esc(p.cliente_nome)}`). **Não aplicada nesta rodada de
propósito** — corrigir e reavaliar no mesmo ato é exatamente a mistura de papéis que a
§13.0 tenta conter.

> **✅ Corrigido em 2026-08-02 (SEG-1/SEG-2).** `esc()` nos dois nomes, `Number()` no
> `value`, `esc()` no `erro.message` do A.5. A parte que importa não é a correção — é a
> rede: `scripts/verificar_html_seguro.py` entrou na CI e **acusou 7 pontos, não os 3 que
> a auditoria nomeara**. O script se autotesta com 12 casos antes de varrer (incluindo o
> padrão exato deste achado), porque um lint que parou de enxergar o defeito imprime
> verde. Isto atende ao diagnóstico registrado acima: *"o problema é ausência de
> verificação, não desconhecimento"*.
>
> **Ressalva do SEG-4:** a CSP adotada usa `script-src 'unsafe-inline'` (o JS da tela é
> inline), e `unsafe-inline` autoriza `<img onerror=...>` — a forma exata deste payload.
> Logo a CSP **não bloqueia a execução** deste XSS; ela contém o que ele faria depois
> (exfiltrar o token via `connect-src 'self'`, carregar script externo, sequestrar URLs
> relativas via `base-uri`). Quitar de vez exige extrair o `<script>` para arquivo
> próprio e trocar para `script-src 'self'`.

#### A.2 — as chaves estrangeiras são decorativas em dev

`PRAGMA foreign_keys` volta **0** no banco real, e o pragma não é ligado em lugar nenhum
do código. Todos os `ondelete` declarados nos modelos (`RESTRICT` em
`revisoes_scorm.usuario_id`, `CASCADE` em `apontamentos`, `SET NULL` em `editado_por_id`)
**não são aplicados pelo SQLite**. Em Postgres passam a valer.

É a mesma classe do D.2 — divergência dev/prod que esconde bug até o pior momento —
corrigida para enums em julho e não estendida às FKs. O cascade de apontamentos funciona
hoje só porque o SQLAlchemy o faz em ORM; qualquer operação fora do ORM não tem rede.

> **✅ Corrigido em 2026-08-02 (BD-1 do `PLANO-EVOLUCAO.md`).** Listener de `connect` na
> classe `Engine`, em `app/db/database.py`, ligando `PRAGMA foreign_keys=ON` em toda
> conexão SQLite — classe e não instância, para que os scripts de verificação (que criam
> engines próprios) não rodem com regra diferente da do app. Só SQLite, por
> `isinstance(..., sqlite3.Connection)`.
>
> **`PRAGMA foreign_key_check` foi rodado numa cópia ANTES de ligar: nenhum órfão** nas 14
> tabelas, e `integrity_check` = `ok`. Nenhum dado histórico precisou de correção, e a
> suíte inteira continuou verde — ou seja, a violação latente que se temia não existia.
>
> Efeito colateral que quase passou: o `render_as_batch` do Alembic **recria tabela**, e
> com a FK ligada isso morre no meio de um `upgrade`. O `alembic/env.py` agora desliga o
> pragma no evento `connect` do engine de migração. A primeira tentativa fez isso com
> `exec_driver_sql` depois de `connect()` e produziu uma **meia-migração** — statement pela
> conexão SQLAlchemy abre a transação ("autobegin"), o Alembic deixa de ser quem comita, o
> DDL entra (no SQLite não é transacional) e o `UPDATE alembic_version` volta atrás.
> Travado por `scripts/testar_banco.py` (30 verificações, na CI).
>
> **✅ D.3 e D.4 também corrigidos em 2026-08-02 (BD-2)**, migração `4961ce7f09c5`:
> `(usuario_id, status)` em `revisoes_scorm`, `(revisao_id, status)` em `apontamentos` e
> `projeto_id` em `usuarios_projetos`. `EXPLAIN QUERY PLAN` medido antes e depois — ver o
> item BD-2 no `PLANO-EVOLUCAO.md`. Ressalva honesta: o índice de `projeto_id` **não muda
> o plano com o volume atual** (1 vínculo; o planejador varre porque a tabela é minúscula);
> com 9.001 vínculos ele é escolhido e substitui o *skip-scan* pelo índice da PK.

#### A.3 — o portão de entrada não tem teste

`app/api/routers/auth.py` tem **0%** de cobertura e `app/core/security.py`, **5%**.
Emissão de token, expiração, assinatura e o rate limit de login (achado S.3, marcado como
corrigido) não são exercitados por nenhuma verificação da CI. `verificar_senha` é tocada
de raspão por `testar_admin.py`.

O único script que faz login de verdade é `testar_fluxo.py` — que **não roda na CI** por
cobrar da conta de IA. Ou seja: a autenticação é verificada apenas quando alguém roda
manualmente o teste pago.

### 13.3 Notas por dimensão

Escala 0–10, estado **hoje**. Entre parênteses, a nota de 2026-07-27.

| Dimensão | Nota | Justificativa |
|---|---|---|
| Arquitetura e qualidade de código | **8,0** (8,0) | Camadas seguem limpas, e o último caminho fora da camada de IA (leitura de guia) entrou nela hoje. A densidade de comentário explicando *por quê* está acima da média de mercado. Não sobe porque `tasks.py` chegou a **2.836 linhas** concentrando o pipeline inteiro, e porque V.3 (duplicação de regra de autorização) segue aberto. |
| Segurança | **6,5** (7,0) | **Cai.** O que já era bom continua verificado por execução: 41 de 43 rotas exigem autenticação, nenhuma rota `/admin/` sem guarda, nenhum IDOR nas 8 rotas de revisão, SSRF tratado com resolução de IP, zip bomb corrigido. Mas **A.1 é um XSS armazenado real e aberto**, num arquivo revisado várias vezes — e `esc()` ser usada em todo lugar menos ali mostra que o problema é ausência de verificação, não desconhecimento. |
| Robustez do pipeline / integridade | **7,0** (5,0) | **Maior salto.** W.1/W.2/W.3 corrigidos, com idempotência de redelivery confirmada em código; e os três achados de observabilidade de hoje (O.1–O.3) fecharam a lacuna mais perigosa: falha que se apresentava como sucesso. Não vai além de 7,0 porque a cobertura de `tasks.py` é **30%** e o caminho ponta a ponta continua sem teste automatizado. |
| Banco de dados e migrações | **7,0** (7,5) | **Cai levemente.** As migrações seguem exemplares — 14 revisões, cabeça única, contagens conferidas antes e depois de cada uma, e a de hoje (`47fd63d265f9`) preservou 36/558/124. Mas **A.2**: as FKs declaradas não valem nada em SQLite, porque o pragma nunca é ligado — a mesma divergência dev/prod do D.2, corrigida para enums e não estendida às FKs. |
| Testes e integração contínua | **6,5** (4,0) | **Segundo maior salto.** De "não existe suíte" para **763 verificações + 34 chamadas de rota** na CI, custo zero, com **41%** de cobertura de linha medida — e, o que importa mais que o número, **98% delas testam comportamento**, não presença de string no fonte. Trava em 6,5 por A.3 (autenticação sem teste), A.4 (ancoragem a 30%) e porque o teste mais valioso (`testar_fluxo.py`) segue fora da CI por decisão de custo. |
| Disciplina operacional e infraestrutura | **6,0** (4,0) | **Sobe.** Git com remoto privado, CI a cada push, backup antes de cada migração com verificação de integridade, e um `verificar.bat` que hoje deixou de **afirmar** o passado por texto fixo e passou a consultar o banco. Não passa de 6,0 com **I.2 aberto** (segredos em `.env` sem cofre), sem HTTPS, sem deploy real e com o **teto de custo efetivamente desligado** (`IA_PRECOS_USD` vazio). |
| Documentação e honestidade do backlog | **8,5** (9,0) | **Cai levemente, e o motivo interessa.** O conteúdo continua específico, datado e rastreável, agora com o histórico organizado em `docs/requisitos/`. Mas esta sessão encontrou **duas afirmações que envelheceram para falsas** — "o adaptador do Gemini nunca rodou contra a API real" (rodou: revisão #33), repetida em três documentos, e o texto fixo do `verificar.bat` dizendo o mesmo. Documentação boa que afirma o passado sem consultá-lo apodrece em silêncio. |

### Nota final: **7,1 / 10** (era 6,4)

Média simples das sete dimensões, mesmo método da seção 10.

**Leitura:** o projeto saiu de *"MVP bem construído sem rede de segurança"* para
*"produto com rede de segurança montada e duas lacunas conhecidas"*. As duas dimensões
que mais puxavam a nota para baixo — testes/CI e disciplina operacional — subiram 2
pontos cada, e por motivo verificável, não declarado.

O que impede ir além de 7,1 não mudou de natureza: **continua sendo o que não é
verificado**. A.1 (XSS) e A.3 (login sem teste) são a mesma história do W.1 de julho —
código correto na maior parte, com um ponto que ninguém exercita. E as duas maiores
dimensões de risco de produção (segredos sem cofre, sem HTTPS) seguem exatamente onde
estavam, porque são decisão de infraestrutura, não de código.

**Se eu tivesse que escolher UM item para justificar a nota não ser mais alta:** **A.1**
— um XSS armazenado, com correção de uma linha, num arquivo que passou por várias
revisões sem ninguém notar. Ele mede exatamente o que a nota de Testes tenta medir: a
diferença entre código revisado e código verificado.

---

## 14. Auditoria de 2026-08-04 — reavaliação com nota

### 14.0 Declaração de conflito de interesse — o pior desta série, leia antes da nota

**Esta rodada é a MENOS independente de todas.** A §13.0 já registrava que quem
auditava havia escrito parte do código; aqui o intervalo é de **horas**: os itens
SEG-7, ARQ-2, ROB-4, MED-1, TST-2, ROB-2, OPS-6, BD-3, OPS-2 e DOC-4 foram
escritos hoje, pela mesma sessão que assina esta avaliação.

Ou seja: **os números abaixo são evidência, não veredito.** A nota precisa de
confirmação externa — outra pessoa, ou outro modelo em contexto limpo, lendo o
código do zero. O que esta seção entrega é o material reproduzível para isso.

O que foi feito para reduzir — não eliminar — o viés:

- **A caça começou pelo código de hoje**, não pelo antigo, e achou **dois
  defeitos meus** (§14.2, itens N.1 e N.2). Um deles é literalmente o padrão que
  eu havia criticado no plano poucas horas antes.
- **Medição por execução:** rotas inspecionadas pelo `dependant` real, cobertura
  por `sys.monitoring`, `PRAGMA` no banco de verdade, cabeçalhos lidos de uma API
  no ar, impressão digital dos segredos comparada por SHA-256.
- **Nenhum número herdado.** Onde a §13 dizia 41% de cobertura e 30% em
  `ancoragem.py`, esta rodada mediu de novo — e os dois estavam errados.

### 14.1 O que foi verificado por execução

| Verificação | Método | Resultado |
|---|---|---|
| Rotas sem autenticação | `dependant` de cada `APIRoute` | **2**: `/` e `/health` — correto |
| Rotas `/admin/` sem guarda de admin | idem | **nenhuma** |
| IDOR em rotas com `{revisao_id}` | leitura do corpo de cada endpoint | **nenhuma** sem `validar_acesso_revisao` |
| CSP servida | requisição real a uma API no ar | `script-src 'self'` — **sem `unsafe-inline`** |
| Violação de CSP no navegador | Edge headless por CDP, com **controle** | **0** na tela real; **1** no controle (a detecção detecta) |
| Cobertura de linha de `app/` | `sys.monitoring`, 23 scripts | **82,6%** |
| Verificações que inspecionam texto-fonte | análise das asserções | **1,8%** (20 de 1.107) — o resto testa comportamento |
| FK aplicada no SQLite | `PRAGMA foreign_keys` pelo engine do app | **1** (ligada) |
| Integridade do banco | `integrity_check` + `foreign_key_check` | **ok**, **0 órfãos** em 41/917/158 linhas |
| Migrações | `alembic heads` | **cabeça única** (`b7e4c91d20a5`) |
| `.env.example` × código | AST de `app/` e `scripts/` | **completo nos dois sentidos** |
| Segredos no OneDrive | SHA-256 de `.env` × cópia na nuvem | **`ANTHROPIC_API_KEY` e `SECRET_KEY` ainda idênticos** |

### 14.2 Achados novos

| # | Achado | Severidade | Situação |
|---|---|---|---|
| **N.1** | **`progresso.tocar()` criado hoje e sem nenhum chamador** | Baixo | ✅ Corrigido nesta rodada |
| **N.2** | **`Cache-Control` ausente**: o SEG-7 partiu a tela em dois arquivos e criou a combinação "HTML novo com `app.js` velho" | **Médio** | ✅ Corrigido nesta rodada |
| **N.3** | **`/status` pode responder de forma internamente contraditória**: `status: "Falha"` com `terminal: false` e `etapa` de passo em andamento | Baixo | ✅ Corrigido em 2026-08-04 (rodada seguinte) |
| **N.4** | `progresso.py` caiu para **52,1%** de cobertura — o watchdog do ROB-4 não é exercitado contra Redis real em lugar nenhum | Baixo | ✅ Corrigido em 2026-08-04 (rodada seguinte) — **97,9%**, com dublê |

#### N.1 — o defeito que eu havia criticado horas antes

Criei `progresso.tocar()` como "sinal de vida para laços longos", documentei o
porquê, escrevi um teste — `hasattr(mod_prog, "tocar")` — e **nunca a chamei**. O
problema real acabou resolvido por outro caminho (detalhe por lote, que já bate),
e a função ficou como código morto.

É exatamente o achado que o próprio plano registra contra o
`AcaoAuditoria.REVISAO_REPROCESSAR` (no enum desde julho, zero chamadores), e o
teste de `hasattr` é o que deixou passar: **presença não é uso**. A função foi
apagada e a verificação passou a exigir que o batimento aconteça dentro de
`definir_detalhe`, que é quem o worker realmente chama — mais uma que exige
`not hasattr`, para o código morto não voltar.

#### N.2 — uma forma de falha que o SEG-7 criou

Antes do SEG-7, HTML e JavaScript eram **um** arquivo: cache velho trazia os dois
juntos, coerentes. Depois, são dois, e nenhum tinha `Cache-Control` — só `ETag` e
`Last-Modified`. Sem `Cache-Control` o navegador aplica frescor heurístico e pode
servir do cache **sem revalidar**, o que permite `index.html` novo com `app.js`
velho (ou o inverso).

O sintoma dessa divergência é o pior possível de diagnosticar: uma função que
"não existe", um campo da API que a tela ignora, um botão que não responde — sem
erro visível e sem nada no servidor. Corrigido com `Cache-Control: no-cache`
("pode guardar, mas pergunte antes de usar"), que preserva o 304 barato do
ETag; conferido em execução e travado no `testar_rotas`, junto dos outros quatro
cabeçalhos.

#### N.3 — o payload contraditório de `/status`

`etapa`, `rotulo` e `terminal` são calculados **antes** de
`_encerrar_se_abandonada`, e `status` é relido do objeto **depois**. No ciclo em
que o watchdog encerra a revisão, a resposta sai com `status: "Falha"`,
`terminal: false` e a etapa de um passo em andamento.

Efeito prático medido: a tela lê `if (!s.terminal) return` e **continua o
polling**, então a mensagem de erro aparece um ciclo depois — 3 segundos. Pequeno,
mas é a classe de defeito que este projeto persegue: a API afirmando duas coisas
incompatíveis na mesma resposta. Não corrigido aqui por não ter sido escrito nesta
rodada e por já haver correção óbvia (recalcular as três variáveis depois do
encerramento) que merece o seu próprio teste.

**Fechado na rodada seguinte, no mesmo dia.** A correção foi de ordem, não de
lógica: `_encerrar_se_abandonada` passou a rodar **antes** de qualquer derivação
do status, e não há mais nada a recalcular depois dela. Travado na §8 do
`testar_falhas`, com a rota chamada de verdade e o watchdog disparando — o defeito
vivia na ordem de duas chamadas dentro do endpoint, que nenhuma verificação de
peça isolada podia enxergar. **Validado por mutação:** devolver a derivação para
cima deixa 5 verificações vermelhas. A invariante também entrou como tal — para
**cada** valor de `StatusRevisao`, `terminal` e `status` têm de concordar na mesma
resposta.

#### N.4 — fechado, e o "exigiria Redis na CI" estava errado

Também fechado na rodada seguinte: `progresso.py` foi de **52,1% para 97,9%**.

O que a situação original dizia — *"aceito: exigiria Redis na CI"* — não se
sustentou. O módulo conversa com **quatro** métodos (`set`/`get`/`delete`/
`exists`), e um dicionário os implementa; o que faltava era escrever o dublê, não
uma dependência de infraestrutura. A §9 do `testar_falhas` exercita o caminho
normal, o Redis fora do ar (as sete funções, nenhuma pode levantar — é a regra de
ouro do módulo), o cliente inexistente, a batida ilegível e a batida **no futuro**
(relógio adiantado, que daria silêncio negativo).

Por que importava mais do que "um número baixo": este é o módulo do watchdog do
ROB-4, e o teste do watchdog roda com `segundos_de_silencio` **substituída**. A
única peça que ninguém exercitava era exatamente a fonte do número que decide se
a tela avisa quem está esperando. Agora há **piso de módulo em 85%** no
`medir_cobertura`, ao lado dos dois de `ancoragem.py` e `pacote.py`.

### 14.3 Notas por dimensão

Escala 0–10, estado **hoje**. Entre parênteses, a nota de 2026-08-01.

| Dimensão | Nota | Justificativa |
|---|---|---|
| Arquitetura e qualidade de código | **8,0** (8,0) | **Mantém, e o motivo é honesto: subiu e desceu.** O V.3 fechou (ARQ-2) — a regra de visibilidade existe uma vez só, com a coluna do projeto explícita —, e o JavaScript saiu do HTML, o que separou duas linguagens que estavam misturadas num arquivo de 3.768 linhas. Mas **`tasks.py` cresceu para 3.024 linhas** (eram 2.836) e o ARQ-1 não foi tocado: o módulo que faz tudo continua fazendo tudo, e piora sozinho a cada formato novo. |
| Segurança | **7,5** (6,5) | **Maior salto, e por medição.** O A.1 fechou em duas camadas: `esc()` nos pontos (SEG-1) e o lint que se autotesta (SEG-2). E o SEG-7 quitou a dívida que a própria auditoria anterior declarava: `script-src` virou `'self'`, então a CSP passou a **impedir** o payload, não só conter o que ele faria depois — provado no navegador, **com controle**. Some N.2 corrigido. Não vai a 8,0 por um motivo que não é código: **`SECRET_KEY` e a chave da Anthropic continuam replicados no OneDrive, com impressão digital idêntica à do `.env` em uso** (I.2/SEG-5, verificado hoje). Com o `SECRET_KEY` se forja token de AdminGlobal sem senha e sem log — é a maior exposição do sistema, e a única que não depende de escrever código. |
| Robustez do pipeline / integridade | **8,0** (7,0) | **Sobe.** O caminho ponta a ponta passou a ter teste (ROB-1), validado por **mutação** — e a mutação que passou verde revelou que faltava o fixture de DOCX, o que diz mais sobre o teste que o teste em si. `ancoragem.py`, o único módulo que escreve no arquivo do cliente, foi de 47,7% para **96,6%** (ROB-2). O ROB-4 encurtou de 45 min para 5 o tempo até a tela admitir que algo travou. Não chega a 8,5 porque o ROB-3 (retomada por lote) segue aberto e `tasks.py` está em **60,5%** — é o módulo mais crítico e o terceiro menos coberto. |
| Banco de dados e migrações | **8,0** (7,0) | **Sobe.** A.2 fechou (BD-1: pragma ligado por listener de classe, `foreign_key_check` numa cópia antes, zero órfãos) e D.3/D.4 fecharam (BD-2, com `EXPLAIN QUERY PLAN` medido antes e depois). O BD-3 deu ao banco um backup que **se verifica e apaga a cópia ruim** — antes era manual, feito só antes de migração. Verificado hoje: `integrity_check` ok, 0 órfãos, cabeça única. Não passa de 8,0 porque BD-4 segue aberto e porque o SQLite num arquivo de notebook continua sendo o retrato do risco. |
| Testes e integração contínua | **8,0** (6,5) | **Segundo maior salto.** De 763 para **1.107 verificações**, 29 passos na CI, **82,6%** de cobertura de linha — e, o que importa mais, **1,8%** delas inspecionam texto-fonte: 98% testam comportamento. O que muda de natureza é o **piso** (TST-2): a cobertura deixou de ser um número num documento e passou a ser um portão que falha, com pisos por módulo para quem escreve no arquivo do cliente. O A.3 fechou com folga (`auth.py` de 0% para **92,3%**). Não vai a 8,5 por N.4, por `testar_fluxo` seguir fora da CI (decisão de custo) e porque a **qualidade** da revisão continua sem gabarito — o arnês existe (MED-1), o número não. |
| Disciplina operacional e infraestrutura | **6,5** (6,0) | **Sobe pouco, e é a dimensão mais teimosa.** OPS-1 (teto de custo ligado, com preços conferidos na fonte), OPS-2, OPS-6 (o `.env.example` documentava 31 de 58 variáveis — faltavam blocos inteiros, inclusive **todos** os limites que contêm o SSRF), BD-3. E o OPS-7 apareceu: **41 de 41 revisões perderam o material original**, porque os uploads moram na pasta temporária do Windows — "Gerar pacote revisado" não tem de onde extrair em nenhuma revisão existente. Continua sem HTTPS, sem deploy, com segredo em texto puro e com o I.2 aberto desde julho. |
| Documentação e honestidade | **8,5** (8,5) | **Mantém, e o empate esconde as duas metades.** Sobe porque a honestidade virou **verificação**: `verificar_docs` passou a recusar contagem sem data (DOC-2) e afirmação de capacidade sem data (DOC-4) — e o DOC-4 achou **duas afirmações falsas** que a revisão humana não pegou. Cai porque a rodada precisou desse lint: "não está ligado ao pipeline" sobreviveu em **quatro** lugares, um deles um comentário **em cima da chamada que renderiza**, e a §5.1 do documento de diretoria negava capacidade existente. Documentação boa que afirma estado sem consultá-lo apodrece — agora com dois alarmes em vez de nenhum. |

### Nota final: **7,8 / 10** (era 7,1)

Média simples das sete dimensões, mesmo método das §10 e §13.

**Leitura:** o projeto saiu de *"produto com rede de segurança montada e duas
lacunas conhecidas"* para *"produto verificado, cujo risco maior deixou de ser
código"*. As três dimensões que mais subiram — Segurança, Testes, Robustez — não
subiram por opinião: subiram porque o que antes era declarado agora é medido por
portão que falha (piso de cobertura, lint de capacidade, CSP provada no navegador
com controle).

**O que impede ir além de 7,8 mudou de natureza, e isso é a informação mais útil
desta rodada.** Não é mais *"o que não é verificado"* — é:

1. **Um segredo vivo fora do perímetro** (I.2/SEG-5). `SECRET_KEY` e chave de IA
   replicados no OneDrive, com impressão digital idêntica à do `.env` em uso,
   conferido hoje. Não depende de código; depende de 20 minutos de execução.
2. **Uma medição de qualidade que não existe** (P2.7). O arnês foi construído
   (MED-1), mas nenhum número de recall ou precisão foi produzido — e sem ele
   *"a revisão é boa?"* segue sem resposta, oito dias depois de ser a pergunta
   mais importante do projeto.
3. **Onde o sistema mora** (OPS-4/OPS-7). O material de cliente vive numa pasta
   que o Windows limpa, e o banco é um arquivo num notebook.

**Se eu tivesse que escolher UM item para justificar a nota não ser mais alta:**
o **SEG-5**. É o único achado que combina impacto máximo (forjar token de
AdminGlobal sem senha e sem log), custo mínimo (minutos), e janela que se fecha
(hoje a chave da Anthropic está fora do caminho crítico; quando houver crédito,
não estará). Está aberto desde julho, e a única razão para continuar aberto é que
ninguém executou o roteiro — que existe, conferido, em
[ROTEIRO-SEG-5.md](ROTEIRO-SEG-5.md).

### 14.4 O que esta rodada NÃO cobriu

- **Releitura integral de `app/`.** A auditoria de referência continua sendo a de
  2026-07-27. Esta foi dirigida: código escrito hoje, medições da §14.1 e caça
  adversarial nos itens fechados.
- **Qualquer chamada paga de IA.** Nada aqui gastou centavo.
- **A qualidade da revisão.** Nenhum número de recall ou precisão foi produzido:
  o gabarito não existe, e o arnês sozinho não substitui a leitura humana.
- **Navegador além da CSP.** Teclado ponta a ponta, leitor de tela, reflow em
  320 px e zoom 200% (P0.8) seguem sem verificação — a acessibilidade medida é
  estática.
  **Deixou de valer no mesmo dia, para três das quatro** (2026-08-04, rodada
  seguinte): `scripts/verificar_acessibilidade_navegador.py` mede teclado ponta a
  ponta, reflow em 320 px e zoom 200% no Edge headless, sobre a API no ar, nas três
  telas do sistema — e achou **seis defeitos reais**, todos corrigidos. Ver a §15.
  **Leitor de tela (NVDA) continua sem verificação e continua sendo de humano.**
- **Concorrência real.** Dois usuários revisando ao mesmo tempo, SQLite com dois
  escritores, worker duplicado processando a mesma fila: nada disso foi exercitado.

## 15. Rodada de 2026-08-04 (tarde) — P0.8 no navegador, N.3 e N.4 fechados

Continuação direta da §14, mesma sessão e mesmo conflito de interesse: **quem
escreveu o código desta seção também a escreveu.** Os números são reproduzíveis
(uma linha de comando cada), o veredito não é independente.

### 15.1 O que passou a ser medido

| Verificação | Método | Resultado |
|---|---|---|
| Teclado ponta a ponta | Edge headless por CDP, tecla real (`Input.dispatchKeyEvent`), 3 telas | **57 verificações**, todas verdes ao fim |
| Login sem mouse | Tab → digitar → Tab → digitar → Enter | entra |
| Reflow em 320 px CSS (1.4.10) | viewport CSS de 320, `scrollWidth` da página | sem rolagem horizontal nas 3 telas |
| Zoom 200% (1.4.4) | viewport CSS de 640 (metade de 1280) | sem rolagem horizontal; nenhum controle desaparece |
| Foco do modal (2.4.3) | Enter abre, Tab circula, Escape fecha | entra, prende e devolve |
| Cobertura de linha de `app/` | `sys.monitoring`, 23 scripts | **83,3%** (era 82,6%) |
| `app/core/progresso.py` | idem | **97,9%** (era 52,1%) |
| Verificações numeradas | soma da contagem impressa por 25 scripts | **1.343** |

### 15.2 Os seis defeitos reais que a medição achou

Todos em WCAG 2.1 AA, nível **Must** pelo RNF-014 do caderno, e nenhum deles
visível na análise estática — que passava verde nos mesmos arquivos.

1. **A barra de cabeçalho rolava de lado em 320 px, em TODAS as telas
   pós-login.** Logo + menu + e-mail + Sair numa linha que não quebrava: **477 px
   medidos num viewport de 320**. Corrigido com `flex-wrap` e altura fixa apenas
   de 640 px para cima. Provado por mutação: o markup anterior deixa 4
   verificações vermelhas.
2. **O modal do print não levava o foco para dentro.** Quem abria por teclado
   continuava tabulando pelas linhas da tabela, atrás do fundo escuro.
3. **O modal não prendia o foco.** Do último controle dele, o Tab seguia para os
   botões "Aceitar"/"Rejeitar"/"Editar" invisíveis embaixo — decidir um
   apontamento que não se está vendo. `aria-modal="true"` já estava na marcação e
   **não** resolve isto: ele fala com o leitor de tela em modo virtual, não com o
   Tab do navegador.
4. **O modal não devolvia o foco ao fechar.** O foco caía no `<body>` e a pessoa
   recomeçava do topo — numa tabela de centenas de apontamentos, a cada print.
5. e 6. Os dois defeitos meus da §14.2 (N.3 e N.4), fechados aqui.

### 15.3 O tropeço da rodada, e é o sexto da mesma família

A primeira execução acusou **nove** falhas. Seis eram do produto; **três eram do
próprio medidor**, e a terceira é a que vale registrar:

> Quando o caminhamento por Tab passa do último controle, o foco sai da página
> para a interface do navegador. Dali em diante `elemento.focus()` continua
> mudando `document.activeElement` — e o script lê isso e acredita estar medindo
> —, `Tab`, `Enter` e `Escape` continuam chegando, e **as setas não chegam mais**.

Ou seja: o medidor acusou "as abas não andam com as setas" sobre um `keydown` que
a tela trata corretamente. **Falso negativo**, que é o pior tipo — alarme falso
ensina a desligar a verificação. `Emulation.setFocusEmulationEnabled` não resolve
(cuida da renderização, não do alvo do teclado); `Page.bringToFront` resolve, e
isso está travado por um passo do autoteste.

A consequência de desenho é a parte reaproveitável: **toda medição de teclado
deste script afirma primeiro que as teclas CHEGARAM ao documento.** Zero tecla
vista deixou de ser "a tela não reagiu" e passou a ser, com todas as letras, "a
medição não mediu".

Também nesta rodada, o mesmo padrão do fixture de DOCX do ROB-1: **uma mutação
passou verde.** Reverter só o `flex-wrap` externo do cabeçalho não deixava nada
vermelho, o que revelou qual metade da correção sustenta o critério (o `flex-wrap`
do grupo da direita) e qual é cosmética (o `truncate` do e-mail). As duas
justificativas escritas antes da mutação estavam erradas e foram corrigidas no
código.

### 15.4 O que esta rodada NÃO cobriu

- **Leitor de tela real.** NVDA/VoiceOver seguem pendentes, e seguem sendo de
  humano: o que um leitor anuncia depende do mapeamento para a API de
  acessibilidade da plataforma, não do DOM.
- **Julgamento de conteúdo.** Se o rótulo diz o que o controle faz, se a mensagem
  de erro orienta, se a ordem de leitura faz sentido para quem não vê a tela.
- **A nota da §14.3 não foi recalculada.** Testes e Robustez subiriam; mudar a
  nota na mesma sessão que escreveu o código seria a pior forma do conflito já
  declarado na §14.0. Fica para a confirmação externa que continua pendente.
- **Nada mais da §14.4** mudou: releitura integral de `app/`, qualidade da
  revisão, concorrência real e chamada paga de IA continuam de fora.

### 14.5 Adendo do mesmo dia: o SEG-5 foi executado, e achou mais do que o §14.3 supunha

Escrito **depois** das notas da §14.3, e por isso não as recalcula — muda o que se
sabe sobre uma delas.

A §14.3 fechou a justificativa de Segurança em **7,5** dizendo que o que segurava
a nota não era código: *"`SECRET_KEY` e a chave da Anthropic continuam replicados
no OneDrive"*. Naquela tarde o SEG-5 foi executado, e o achado era maior:

**N.5 — credencial deste sistema fora do `.env`, em arquivo de anotação.**
Severidade: **Alto**. Situação: ✅ corrigido no mesmo dia.

Na pasta **ao lado** da que o roteiro mandava apagar havia `API Key.txt`
(2026-07-29, texto puro, sincronizado pelo OneDrive) contendo:

- uma terceira chave do Gemini, diferente da que estava no `.env`;
- **as senhas de `admin@revvo.com.br` (AdminGlobal) e `di@revvo.com.br`** — testadas
  contra o hash do banco: **ainda autenticavam**.

Por que isso é mais grave que o item que o §14.3 nomeou: rotacionar o `SECRET_KEY`
impede **forjar** token de AdminGlobal. Senha em texto puro dispensa a forja — o
acesso entra pelo login e o registro de auditoria mostra um acesso legítimo. Não
há assinatura que distinga.

**Consequência para o achado T.5**, classificado como **Baixo** desde 2026-07-27
("credenciais hardcoded em `scripts/inicializar.py`"): estava subestimado. O risco
não era o script conter `Admin@123` — era **a senha de semeadura continuar válida**
meses depois, em conta AdminGlobal ativa, **e** ter sido copiada para um arquivo de
anotações sincronizado. As duas metades juntas fazem um Alto, e nenhuma das duas
aparece lendo só o script.

> **T.5 FECHADO em 2026-08-27** (v4.5). O que faltava não era um aviso melhor no
> script: era **a alternativa**. Enquanto `inicializar.py` foi o único jeito de
> criar usuário, a docstring proibia exatamente o que a falta de caminho
> obrigava — e o levantamento de prontidão para o lançamento mostrou o outro
> lado do mesmo buraco: sem rodar nada, **ninguém faz login** num ambiente novo.
> Agora existe `scripts/criar_admin.py` (senha escolhida por quem roda, nunca por
> argumento de linha de comando, nada fictício semeado, sem trocar senha em
> silêncio, com trilha de auditoria pelo mesmo serviço do endpoint), o
> `inicializar.py` **recusa** rodar fora de `APP_ENV=dev` apontando a
> alternativa, e o passo entrou na §4.1 do `PEDIDO-DE-INFRAESTRUTURA.md`, que é
> o documento que quem provisiona segue. Travado pela §5 do `testar_operacao`
> (33 → 48 verificações), inteira contra banco descartável, com três mutações
> acusadas — inclusive a guarda sem chamador.

**Causa do erro de escopo, que é o que importa reter:** em 2026-08-03 a pasta
antiga foi conferida item por item e o resultado registrado foi *"nada de único
vive lá"* — verdade sobre a pasta, e irrelevante para a pergunta certa. O achado
I.2 dizia *"segredos em `.env`"*, e o enunciado do achado definiu o escopo da
conferência. Segredo não mora só onde o código o lê: mora onde uma pessoa o anotou.
A pergunta que responde de verdade é **"que credencial deste sistema existe em
algum lugar sincronizado?"**, e ela só se responde varrendo.

Feito depois: **1.467** arquivos de texto de todo o OneDrive varridos por prefixo
publicado de fornecedor (Anthropic, OpenAI, Google, GitHub, Slack, AWS, chave
privada) e pelas duas senhas da casa; mais **11.267** por artefato deste sistema
(banco, código, `.env`, relatórios). Resultado: **nada deste sistema restou**.

**O que a próxima auditoria deve levar em conta:** a justificativa de Segurança da
§14.3 foi escrita com o SEG-5 aberto e hoje está **desatualizada para o lado
conservador**. Não recalculo a nota aqui — quem implementou não se auto-avalia, e
menos ainda duas vezes no mesmo dia. Fica o registro de que o item que a §14.3
elegeu como *"o UM item que justifica a nota não ser mais alta"* está fechado, e de
que apareceu um Alto novo (N.5) que também está fechado.

**Resíduo declarado:** a lixeira online do OneDrive retém o que foi apagado por
~30 dias (até ~2026-09-03). O conteúdo de credencial que está lá **já é inútil** —
tudo foi rotacionado. O que permanece é **dado de cliente** (banco antigo com 30
revisões, ZIP de 43 MB): é confidencialidade, não acesso.

## 16. Rodada de 2026-09-01 — auditoria nova, e o que dela alcança este arquivo

A auditoria de 2026-09-01 e as três rodadas de correção que saíram dela estão em
**[AUDITORIA-01-09.md](AUDITORIA-01-09.md)** (34 achados, 26 fechados). Esta
seção registra só o que ela move **nos achados deste arquivo** — e não recalcula
a nota, pela mesma razão da §15: quem implementou não se auto-avalia, menos ainda
no mesmo dia.

**Fecharam:**

- **T.3** (*a limpeza não checa revisão em voo*) — o **M5** fez a expirada em
  estado não-terminal ser **adiada** e contada no arquivo de estado; o ciclo
  seguinte a apaga. Com retenção de 24 h em produção a probabilidade era o que a
  própria nota do achado apontava.
- **A.3** já constava fechado (SEG-3); o **EST-2** o estende — login que **falha**
  passou a deixar rastro, com IP e id de requisição, e a resposta HTTP continua
  idêntica nas três recusas.

**Continua aberto, e voltou por outro caminho:**

- **I.2** (*segredos sem cofre*). O SEG-5 rotacionou tudo em 04/08 e a §15
  registrou o item como fechado. Ele **voltou** — não por regressão de código, e
  sim porque há **6 cópias em `backups/`** — feitas **à mão, antes de editar o
  arquivo** — com `SECRET_KEY`, Anthropic e Gemini. É o achado **A1** da auditoria
  nova, e o mais grave dos oito em aberto.

  **CORREÇÃO de 2026-09-02, ao conferir com o responsável:** a primeira versão
  deste parágrafo dizia que *"o procedimento de backup copia o `.env` inteiro"*.
  **É falso.** `scripts/backup.py` **lê** o `.env` (para achar
  `BACKUP_DIR_EXTERNO` e `DATABASE_URL`) e copia **só o banco** — conferido no
  código e no destino externo, que não tem nenhum arquivo com `env` no nome. As
  cópias são manuais, exatamente como o inventário de 14/08 já havia registrado:
  *"criado por mim ao fazer cópia antes de editar o arquivo"*.

  A diferença muda a correção, e é por isso que vale o registro: **não há
  procedimento automático para consertar.** O que muda é a disciplina de quem
  edita — cópia de segurança do `.env` não pode ficar dentro do repositório, e o
  `.gitignore` protege contra o `git push`, não contra o disco.

  **A lição da §15 continua valendo:** proteger o `.env` de um erro de edição
  **cria** uma segunda cópia do segredo em texto puro. Rotacionar sem mudar o
  hábito faz o problema voltar na próxima edição.

**Continua parcial:**

- **T.2** (*CI*). Segue verificando o que é de custo zero, e agora com a lista de
  scripts da cobertura **derivada do próprio YAML** (M2) em vez de mantida à mão —
  antes ela divergia em silêncio, e divergiu duas vezes. Um verde na CI continua
  significando *"não quebrei o que dá para verificar de graça"*.

**Achado novo que este arquivo deveria ter tido e não teve:** a auditoria de
01/09 foi entregue **na conversa**, não em disco, e um documento vivo chegou a
citar uma seção dela. Referência a documento inexistente não quebra nada — o
texto continua legível, e só quem vai procurar descobre. Corrigido criando o
arquivo; a regra que fica é que **auditoria sem arquivo não é auditoria, é
conversa**.
