# Sistema de Revisão Linguística de SCORM/PPTX/DOCX por IA (Revvo)

Sistema interno da Revvo que revisa pacotes de e-learning (SCORM, PPTX, DOCX) usando a
API da Anthropic (Claude), sugere correções linguísticas e permite aplicar os ajustes
direto no pacote original para download.

Comunique-se sempre em português (pt-BR). O usuário é o responsável técnico do projeto,
já tem familiaridade com o código e prefere respostas diretas.

## Estado atual (última atualização: 2026-07-30)

- **Pasta do projeto foi movida** de `OneDrive\Desktop\...` para
  `C:\Users\igor_\Documents\Dev\sistema-revisao-ia` — de propósito, para sair da
  sincronização do OneDrive (achado I.2 da auditoria: segredos em `.env` replicados
  pela nuvem). A pasta antiga no OneDrive ainda existe (não foi apagada), mas não deve
  mais ser usada — pode haver dessincronia se alguém rodar os dois lugares ao mesmo tempo.
- **Git**: repositório local + remoto privado em `https://github.com/igormag/sistema-revisao-ia`
  (branch `master`). Só faça commit/push quando o usuário pedir explicitamente — nunca
  por conta própria.
- **Ambiente virtual**: `.venv/` foi recriado do zero nesta pasta (não foi copiado do
  local antigo — venvs do Windows não sobrevivem bem a mudança de caminho). Instalado a
  partir de `requirements.txt`, que inclui `alembic` (faltava antes, foi corrigido).
- **Banco de dados**: `scorm_review.db` (SQLite), migrações Alembic na cabeça
  (`d3cbc6e0a5ed`). Dados históricos preservados (30 revisões, 348 apontamentos, 96 logs
  de auditoria, conferidos antes e depois de cada uma das 5 migrações do P1.5, da do P0.12 e da do P1.6).
- **Auditoria técnica** (`AUDITORIA-TECNICA.md`): 12 corrigidos, 1 parcial, 15 abertos
  (todo o Crítico, a maior parte do Alto, 3 do Médio) — ver seção 8 do arquivo para a
  tabela completa. Situação atual:
  - **I.2** (Alto) — único "Alto" inteiramente aberto: segredos reais em `.env` sem
    cofre (decisão de infraestrutura, não só código). Recomendação registrada: atacar
    junto com o P0.3 (HTTPS + criptografia em repouso), no marco de deploy real — antes
    disso é chutar a plataforma.
  - **T.2** (Alto) — 🟡 **parcial desde 2026-07-28.** A CI existe
    (`.github/workflows/verificacao.yml`) e roda a cada push as verificações de custo
    zero. O achado estava superestimado: só o `testar_fluxo.py` exige infra e crédito
    real, e ele segue fora da CI de propósito. **Um verde na CI significa "não quebrei o
    que dá para verificar de graça", não "está tudo certo".**
  - **W.4** (Médio) — ✅ corrigido em 2026-07-29, efeito colateral do P7.1.
  - Médios/Baixos ainda abertos: I.3, I.4, V.2, V.3, D.3, D.4, T.3, T.4, T.5.
- **PPTX/DOCX (P5.1/P5.2)**: suporte completo — extração, aplicação de ajustes,
  validação, download com extensão/MIME corretos. Testado ponta a ponta com upload real
  via API/worker.
- **Regras e critérios (P1.5 — ✅ completo, 5 fatias)**: saíram do código
  para o banco. `regras_estilo` + `criterios_qualidade`, com **quatro níveis de
  precedência resolvidos no banco** — padrão da casa → cliente → projeto → regra efêmera
  da revisão (RF-014/013/051). Também: enum `TipoRegra` (RF-012), categorias ativáveis
  por projeto (RF-042), critérios com sobreposição **campo a campo**, marca
  **não-negociável** que inverte a precedência e **registra o conflito**, e
  `regras_snapshot`/`criterios_snapshot` congelando o que valeu em cada revisão (RF-041).
  O mock de 4 regras virou **seed de demonstração** no `inicializar.py` — migração nunca
  semeia dado fictício. **O system prompt continua byte a byte idêntico** ao anterior ao
  P1.5, travado por teste na CI: mudá-lo invalidaria a comparabilidade de todo o histórico
  de medição. Também: upload de guia de estilo nos 4 formatos **sem dependência nova** (PDF vai
  inteiro para a Claude como documento), com extração de regras candidatas por IA e
  **aprovação humana obrigatória** — candidata nunca vira regra sozinha (RF-011).
  Decisões fatia a fatia em `REQUISITOS-v1.6.md`. **O que falta é a UI: é o P1.6** —
  hoje cadastrar regra ainda exige SQL.
- **Documento de segurança e multi-provedor de IA**
  (`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` / `.pdf`): cobre a política de retenção de
  dados da Anthropic vs. Google Gemini e uma recomendação sobre usar (ou não) mais de um
  fornecedor de IA para tarefas diferentes (texto vs. imagem). Ainda não implementado —
  é só o documento de decisão.
- **Camada de provedor de IA (P7.1 / RF-052 — ✅ 2026-07-29)**: a chamada de IA saiu do
  worker para `app/services/ia.py`. `IA_TEXTO_PROVEDOR` (`anthropic` padrão | `gemini`) e
  `IA_TEXTO_MODELO`; `ANTHROPIC_MODEL` continua valendo por compatibilidade e é o que
  decide o modelo da leitura de guia (RF-011), que **não** acompanha a troca de provedor.
  **Comportamento idêntico ao anterior para quem não configura nada**, travado por
  `scripts/testar_ia.py` (78 verificações de custo zero, na CI) — inclusive o turno de
  usuário byte a byte. Também: `ErroProcessamento`/`RevisaoCancelada` desceram para
  `app/core/erros.py` (re-exportadas por `tasks.py`, nada quebrou), o schema é **traduzido**
  para o dialeto do Gemini em vez de duplicado, e o achado **W.4** fechou de brinde.
  **O adaptador do Gemini nunca rodou contra a API real** — verificado só contra dublê;
  a primeira chamada paga é decisão do usuário. Decisões em `REQUISITOS-v1.8.md`;
  como trocar de provedor, na §6 de lá (atenção: **reiniciar o worker**).
- **Edição manual do ajuste (RF-035b — ✅ 2026-07-30)**: o revisor reescreve a sugestão na
  tela e **o texto dele entra no pacote**. `motivo_nao_aplicavel` passou a aceitar *objetivo*
  **ou** *editado por humano* — o bloqueio de subjetivo existia por não confiar na redação da
  IA, e isso cai quando quem escreveu foi uma pessoa. **Visual, JS e sem-âncora continuam
  bloqueados** (não são sobre redação, são sobre lugar seguro para escrever). `sugestao_original`
  guarda o texto da IA e vai para o XLSX. Auditoria própria (`apontamento.editar`). Migração
  `d3cbc6e0a5ed`; `testar_edicao.py` (24 verificações). Decisões em `REQUISITOS-v1.9.md`.
- **Cadastro administrativo (P1.6 — ✅ completo, 5 fatias, 2026-07-30)**: clientes e projetos
  ganharam API (`/api/v1/admin/clientes` e `/projetos`) e a seção **Cadastro** na tela, só
  para AdminGlobal. Migração `77b8955661a3` (vocabulário de auditoria do P1.6 inteiro, de
  uma vez — alterar esse enum recria a tabela de auditoria). **Corrigiu um buraco
  silencioso: desativar um cliente não desativava nada** — `validar_acesso_projeto` só
  olhava o projeto, então os projetos do cliente seguiam aceitando upload e gastando IA.
  **Não há DELETE** (desativar preserva histórico) e nome repetido devolve 409 com
  explicação. **Fatia 2:** usuários, papéis e vínculos, com duas travas (ninguém edita o próprio
  papel; o último Admin ativo não pode cair) e senha que nunca aparece em resposta, log
  ou auditoria. **Decisão registrada: NÃO converter `RoleUsuario` em tabela** — os 7
  pontos que olham papel fazem a mesma pergunta ("é admin?"), então um 5º perfil
  não-admin custa só migração de enum (v1.9 §2.1). **Fatia 3:** regras de estilo na tela, com os três níveis e quem vence — a precedência
  (`_obter_regras_ativas`) **mudou do worker para `app/services/regras.py`** para que tela
  e prompt não possam divergir, com teste exigindo conjuntos idênticos.
  **Fatia 4:** critérios de qualidade e categorias por projeto — combinação **campo a
  campo** (o projeto muda o tom e herda o resto), também movida do worker para
  `app/services/criterios.py`; endpoint upsert, campo ausente não apaga valor herdado;
  `categorias_ativas` nulo (todas) ≠ vazio (nenhuma).
  **Fatia 5:** guias de estilo e aprovação de candidatas (RF-011) — o upload **não**
  chama a IA (a extração é botão à parte, com aviso de custo explícito) e candidata
  **nunca** vira regra sozinha; migração `8f2c1a4b7d90` (o valor `guia.enviar` faltou
  no lote da fatia 1). `testar_admin.py` (172 verificações). **P1.6 COMPLETO:**
  cadastrar cliente, usuário, regra, critério e guia não exige mais SQL — ver `REQUISITOS-v1.9.md`.
- **Integridade estática do pacote (P6.2 — ✅ 2026-07-30)**: `app/services/integridade.py`
  aponta `src`/`href` para arquivo ausente, mídia com 0 byte, âncora órfã e handler
  chamando função inexistente. Roda para **todo** pacote (não há o que cadastrar), custo
  zero, escopo `Interface` e nunca objetivo. **Conservadora de propósito**: link externo,
  caminho montado por template, método de objeto e global do navegador ficam de fora —
  metade das 23 verificações confere o que **não** deve ser apontado. **Não é QA
  funcional**: não executa o curso nem fala com o LMS (P6.4 segue pendente).
- **Paleta de marca por verificação estática (P6.5 / RF-050 — ✅ 2026-07-30)**: tabela
  `paletas_marca` (migração `cfaaa1e796b7`) + `app/services/marca.py` + cadastro no Admin.
  Acha `#RGB`/`#RRGGBB`/`rgb()`/`val="RRGGBB"` **no fonte** do pacote, normalizando (a mesma
  cor escrita de outro jeito não escapa), e roda depois da IA sobre a pasta já extraída.
  **Nenhum enum novo** — usa `Regra do Cliente` + escopo `Visual`, então o **system prompt
  fica intocado** e o apontamento **nunca é auto-aplicável**. Precedência campo a campo
  (unir as listas impediria liberar uma cor no projeto). **Cobertura parcial declarada em
  três lugares** (apontamento, tela e API): não pega cor em imagem, cor calculada em JS nem
  a aparência final — isso é o P3. `testar_marca.py` (37 verificações).
- **Teto e alerta de custo de IA (P0.12 — ✅ 2026-07-29)**: cada revisão grava provedor,
  modelo, tokens e **custo estimado congelado** (migração `0af810e482bc`, 7 colunas
  nuláveis). `app/services/custos.py` soma o mês por provedor; **avisa em 80% e bloqueia
  em 100%** (429 no upload, antes de gravar o arquivo). Painel somente leitura do Admin em
  `GET /api/v1/admin/custos` + faixa na tela. **Teto vazio = desligado** (`IA_TETO_USD_*`)
  e **nenhuma tabela de preços no código** — vem de `IA_PRECOS_USD`, senão o sistema
  registra tokens e declara "sem preço" em vez de somar zero. Consumo gravado no `finally`:
  **cancelamento e falha também contam**, porque o lote em curso foi pago. `testar_custos.py`
  (54 verificações). Limite honesto, escrito na tela: é estimativa nossa, **não** o saldo do
  fornecedor.
- **Chave do Gemini (2026-07-29)**: criada no Google AI Studio para o **experimento** de
  comparação de provedor (pré-requisito do P7.1/RF-052). Projeto
  `revvo-revisao-ia-teste`. Faturamento habilitado de propósito — no Nível gratuito o
  Google usa prompt e resposta para melhorar produtos (§2.3 do
  `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`); confirmar "Tier 1" antes de qualquer teste com
  conteúdo real de cliente. **Dívida consciente:** a conta é o Gmail **pessoal** do
  responsável, não `@revvo.com.br` — decisão registrada no P7 do `BACKLOG.md`, a troca
  fica para quando/se o Gemini deixar de ser experimento. O sistema **ainda não usa
  Gemini**: a chamada de IA segue fincada no SDK da Anthropic (`app/worker/tasks.py`,
  `app/services/guias.py`) até alguém trocar `IA_TEXTO_PROVEDOR` — ver o item do P7.1 acima.

## CI (GitHub Actions)

`.github/workflows/verificacao.yml` roda a cada push/PR em `master`, tudo a custo zero e
sem API/worker/Redis: imports do app, cabeça única de migração (`alembic heads`),
`gerar_css.py --conferir`, `verificar_acessibilidade.py` (15 checagens),
`testar_aplicacao.py` (14 checagens do RF-035), `testar_regras.py` (59 checagens de
regras, critérios e precedência), `testar_guias.py` (32 checagens do RF-011, com dublê
da API da Anthropic) e `testar_ia.py` (78 checagens do RF-052 — requisição da Anthropic
campo a campo, adaptador do Gemini e retentativa, com dublê dos dois provedores) e
`testar_custos.py` (54 checagens do P0.12 — aritmética de custo, limiares, recusa no
upload e painel do Admin) e `testar_admin.py` (172 checagens do RF-002 — clientes,
projetos, usuários, papéis, vínculos, regras, critérios, guias, permissão e auditoria).

**Nunca acrescente `testar_fluxo.py` a esse workflow** — ele cobra da conta real da
Anthropic a cada execução. Consequência: um verde na CI significa "não quebrei o que dá
para verificar de graça", **não** "está tudo certo".

## Lição de 2026-07-31: `import app.main` não é suficiente

Ao subir o sistema para ver a tela, `GET /api/v1/revisoes` devolveu **500** —
`NameError: name 'e_admin' is not defined`. A refatoração do P1.6 fatia 2 trocou a
comparação de papel por uma função e o import ficou faltando **num** dos quatro arquivos.

**As 508 verificações passaram.** Nenhuma delas chamava aquele endpoint, e
`import app.main` (que a CI já fazia) valida a **sintaxe** do módulo, não o corpo das
funções — um `NameError` dentro de uma função só aparece quando a linha executa.

Duas redes novas, ambas na CI:

- `scripts/verificar_nomes.py` — varre a árvore sintática de `app/` e acusa nome usado sem
  import/definição. Pega a classe inteira do erro, inclusive em código que nenhum teste
  alcança.
- `scripts/testar_rotas.py` — chama **toda rota GET** (lidas do esquema OpenAPI) como Admin
  e como usuário comum, exigindo que nenhuma devolva 5xx. 404 e 403 são respostas válidas;
  500 é sempre defeito nosso.

Detalhe que quase repetiu o erro: a primeira versão do `testar_rotas` varria `app.routes`,
encontrava **zero** rotas (nesta versão do FastAPI `include_router` embrulha tudo num
`_IncludedRouter` sem `.routes`) e passava com zero verificações. Agora ele **falha alto**
se a varredura não achar rota nenhuma.

## Como rodar localmente

1. Redis precisa estar rodando em `localhost:6379` (dependência do Celery).
2. `iniciar-api.bat` — sobe a API (uvicorn, com `--reload`) em `http://127.0.0.1:8000`.
3. `iniciar-worker.bat` — sobe o worker do Celery (`--pool=solo`, obrigatório no Windows).
4. `verificar.bat` (ou `python -m scripts.verificar`) — diagnóstico completo do ambiente
   (Redis, API, worker, chave da Anthropic, banco, migrações, CSS). Rode isso primeiro
   sempre que algo parecer quebrado.

## Organização da pasta (arrumada em 2026-07-30)

```
app/         codigo da aplicacao (api, services, worker, db, static)
scripts/     verificacoes e ferramentas de linha de comando
alembic/     migracoes
fixtures/    pacotes SCORM de teste (ver fixtures/LEIA-ME.md)
*.md / *.pdf documentos do projeto, na raiz
*.bat        atalhos: iniciar-api, iniciar-worker, verificar, perfilar, gerar-pdf
```

**Backups do banco:** mantido só o mais recente (`scorm_review.db.bak-*`). Os 10 anteriores
foram apagados em 2026-07-30 depois de conferir `PRAGMA integrity_check` e as contagens do
banco atual. Continue fazendo cópia antes de cada migração — e apague as antigas quando a
migração estiver verificada, senão voltam a acumular 5 MB.

**Conteúdo de cliente na raiz:** `atendimento-pj-varejo-REAL-ZIP.zip` (45 MB) e
`relatorio-revisao-2.xlsx` seguem lá. Ambos são ignorados pelo Git, mas o achado **I.4** da
auditoria continua valendo: dado real de cliente não deveria morar na pasta de
desenvolvimento. Não foram apagados por não haver como saber se existe outra cópia.

## Documentos do projeto (não duplicar conteúdo deles aqui, só consultar)

- `AUDITORIA-TECNICA.md` — auditoria técnica completa, achados por severidade.
- `BACKLOG.md` — backlog de funcionalidades e status de cada item.
- `CADERNO-DEFINITIVO.md`, `RELATORIO-EXECUTIVO.md` — visão de produto/negócio.
- `REQUISITOS-v1.1.md` a `v1.9.md` — histórico de requisitos (o mais recente é o vigente).
  A v1.8 registra as decisões do P7.1 (camada de provedor de IA, RF-052), incluindo o que
  **não** está provado: o adaptador do Gemini nunca falou com a API real.
  A v1.5 responde às perguntas de escopo sobre imagem, vídeo, UX e teste funcional;
  a v1.6 registra as decisões do P1.5 (regras e critérios reais), fatia por fatia;
  a v1.7 registra três pedidos ainda **não implementados** — cadastro de requisitos pelo
  Admin (RF-050, cor por verificação estática), padrão de revisão da própria Revvo
  (RF-051, nível que hoje não existe) e provedor de IA por tipo de revisão (RF-052).
- `RESUMO-E-CUSTOS.md` / `.html` / `.pdf` — resumo executivo para negócio (o `.html` é a
  versão de página/impressão e a **fonte do PDF**; regere com `gerar-pdf.bat`, que usa o
  Edge headless para o PDF não divergir da página). Conteúdo: como o sistema funciona, o que
  existe hoje, **custos de IA medidos e preços de tabela conferidos em 2026-07-30**,
  como os fornecedores cobram e roadmap. Atenção: registra que o Sonnet 5 sobe de
  US$ 2/10 para US$ 3/15 em **01/09/2026** (+50% por revisão).
- `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`/`.pdf` — política de dados e estratégia de IA.

## Regras de segurança sempre válidas

- Nunca versionar conteúdo de cliente: `.gitignore` já bloqueia `*.zip`, `*.pptx`,
  `*.docx`, `*.xlsx`, `*.db`, `.env` — não remover essas linhas sem entender o motivo
  (ver achados I.1/I.4 da auditoria).
- Nunca fazer commit ou push sem o usuário pedir explicitamente.
- **Nunca gastar crédito de API por conta própria — de nenhum provedor.** Vale para a
  Anthropic (`testar_fluxo.py`, `scripts/experimento_variabilidade.py`) e para o Gemini.
  Chamada real só quando o usuário pedir explicitamente naquela conversa; o gasto tem de
  vir de ele testar a ferramenta, não de verificação nossa. Para verificar código, usar os
  scripts de custo zero (`testar_aplicacao`, `testar_regras`, `testar_guias`,
  `verificar_acessibilidade`, `perfilar`) ou dublê de API, como o `testar_guias.py` já faz.
