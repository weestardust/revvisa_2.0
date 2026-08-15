# Plano de decomposição dos módulos grandes (ARQ-1)

**Data:** 2026-08-15 · **Etapa 13 da Trilha 2** · situação: **primeira extração feita**

Este documento existe porque decomposição sem ordem escrita vira reescrita. O
pedido foi explícito: *"proponha uma decomposição incremental, uma
responsabilidade por rodada, sem alterar comportamento"* — e o que segue é a
ordem, o critério de aceite de cada movimento e o que **não** será mexido.

---

## 1. O que é grande hoje, medido

| Arquivo | Linhas | O que virou |
|---|---:|---|
| `app/worker/tasks.py` | **3.443** | worker, extração de 7 formatos, montagem de prompt, orquestração de lotes, análise de telas, persistência |
| `app/static/app.js` | **3.185** | a tela inteira: login, upload, triagem, cadastro, modal de print |
| `app/api/routers/admin.py` | **2.060** | 8 recursos de cadastro num router só |
| `app/db/models.py` | **1.733** | 14 tabelas + enums + docstrings de decisão |
| | **10.421** | |

Nenhum deles é grande por descuido: cada um cresceu por acréscimo justificado,
uma fatia de cada vez. O problema não é a linha, é o **raio de alcance de uma
mudança** — hoje mexer na extração de legenda obriga a reimportar o worker
inteiro, com Celery, Redis e a API junto.

### O que há dentro do `tasks.py`, por grupo funcional

| Grupo | Linhas | Funções | As maiores |
|---|---:|---:|---|
| outros | 898 | 31 | `_persistir_apontamentos` (216), `_validar_e_extrair_pacote` (148) |
| tarefas Celery | 693 | 2 | **`processar_scorm_task` (603)** |
| extração | 428 | 12 | `_extrair_de_html` (92), `_extrair_de_js` (85), `_extrair_de_srt` (66) |
| telas | 334 | 3 | `_montar_telas` (150), `_analisar_telas_por_ia` (126) |
| orquestração de IA | 258 | 2 | `_revisar_fragmentos` (131), `_executar_lotes` (127) |
| prompt | 102 | 4 | `_montar_system_prompt` (36) |

---

## 2. A regra que ordena a fila: contrato antes de mover

Extrair código sem teste que o cubra é refatorar no escuro — o movimento fica
verde porque **nada olhava aquilo**, e o defeito aparece na primeira revisão
paga. Então a ordem **não** é por tamanho nem por incômodo: é por **cobertura
de contrato existente**.

| Bloco | Contrato que já existe | Pronto para mover? |
|---|---|---|
| SRT | `testar_legendas` (26) + `testar_e2e` (SRT ponta a ponta) | ✅ **movido** |
| telas / visual | `testar_visual` (61), `testar_renderizador` (32) | sim |
| orquestração de lotes | `testar_falhas` §4b/4c/4d (121), `testar_e2e` | sim |
| prompt | `testar_regras` §6/§6b (80), `testar_e2e` §7 | sim |
| persistência | `testar_e2e` (95), `testar_cobertura` (40) | sim |
| extração HTML/JS/JSON | `testar_marcacao` (53), `testar_producao` (85) — **indiretos** | **escrever contrato antes** |
| extração PPTX/DOCX | `testar_e2e` (PPTX e DOCX ponta a ponta) | sim |

---

## 3. Ordem recomendada

### ✅ 1ª — legenda `.srt` → `app/services/extracao/srt.py` (feita nesta rodada)

**Por que primeiro:** é o formato mais isolado do sistema. Quatro funções, três
pontos de chamada, e o único formato aceito que **não é container** — não passa
por `zipfile`, por varredura de pasta nem pelos filtros de arquivo ignorado.
Serve de prova do padrão a custo mínimo.

**Resultado medido**, contra a linha de base congelada **antes** do primeiro
movimento:

| | antes | depois |
|---|---:|---:|
| `tasks.py` (linhas do arquivo) | 3.443 | **3.307** |
| cobertura **total** de `app/` | 84,2% | **84,2%** |
| linhas cobertas | 7.602 | **7.607** |
| módulos medidos | 43 | 44 |
| `app/services/extracao/srt.py` | — | **87,0%** (47/54) |
| `app/worker/tasks.py` | 61,0% (860/1409) | 60,1% (818/1360) |
| `testar_legendas` | 26 | **32** |

**A queda de 0,9 ponto no `tasks.py` é aritmética, não perda de verificação**, e
vale explicar porque um número caindo costuma ser lido como regressão: saíram 49
linhas executáveis, das quais **42 eram cobertas** — um bloco a 86%, muito acima
da média de 61% do arquivo. Tirar da média algo acima da média baixa a média. A
prova de que nada deixou de ser exercitado é o **total**, que subiu: 7.602 →
7.607 linhas cobertas.

**O ganho não foi mover 137 linhas — foi desfazer um ciclo.** `pacote.py`
importava `_RE_SRT_TEMPO`, `_NOME_SRT_INTERNO` e `_ler_texto_srt` **de dentro
das funções que os usavam**, e o comentário no código dizia o motivo: `tasks.py`
importa `pacote.py`, então um import no topo fecharia o ciclo. Com o `.srt` em
módulo próprio o ciclo não existe mais, e os três subiram para o topo — que é
onde a dependência se enxerga.

**Três mutações, três acusadas — e a segunda passou verde na primeira
tentativa.** A cópia esquecida no worker foi acusada por duas verificações, e
quebrar a regex do módulo novo derrubou o teste logo na detecção (prova de que
ele exercita o módulo novo, não um resto). Mas a sonda de isolamento, que só
**importava** o módulo, ficou **verde** com `from app.worker.tasks import ...`
escrito **dentro** de `extrair`: import adiado não aparece em `sys.modules`
enquanto a função não roda. E o padrão não era hipotético — era exatamente o que
o `pacote.py` fazia até esta rodada. A sonda passou a **executar as quatro
funções** antes de perguntar, e aí acusou.

**Achado do levantamento, e a lição vale para as próximas extrações:** a busca
inicial procurou pelas **funções** (`_extrair_de_srt`, `_varrer_srt`…) e não
pelas **constantes**, então `_RE_SRT_TEMPO` em `pacote.py` não apareceu — e o
worker quebrou no primeiro teste depois da remoção. Quem for extrair o próximo
formato procura os dois, e procura também **import dentro de função**, que
nenhuma leitura do topo do arquivo revela.

### 2ª — extração dos demais formatos → `app/services/extracao/`

`html.py`, `js.py`, `json.py`, `pptx.py`, `docx.py`, `storyline.py`, com
`__init__.py` expondo `varrer(pasta)` por formato. **HTML e JS exigem contrato
próprio antes** — hoje são exercitados só de lado, pelo `testar_marcacao` e pelo
`testar_producao`, que olham o filtro e não o extrator.

### 3ª — montagem do prompt → `app/services/prompts.py` (já existe)

O PRO-1 tirou o **texto** do worker; sobrou a **formatação** de regras,
categorias e critérios (102 linhas em 4 funções). Movimento pequeno, e o
contrato é o mais forte do projeto: sha256 absoluto por versão.

### 4ª — análise de telas → `app/services/telas.py`

334 linhas, três funções, uma responsabilidade clara (Fase 2). Depende do
renderizador e do provedor de visão, ambos já em módulos próprios.

### 5ª — orquestração de lotes → `app/services/orquestracao.py`

`_revisar_fragmentos` e `_executar_lotes` (258 linhas). É o coração do custo e
da coleta de causas do OBS-1; move-se com o `testar_falhas` §4d como rede.

### 6ª — persistência de apontamentos → `app/services/persistencia.py`

`_persistir_apontamentos` (216 linhas numa função) é o maior bloco de "outros" e
onde vivem a reexpansão por âncora e a política de aplicação.

### 7ª — `processar_scorm_task` **não se move: encolhe**

As 603 linhas caem sozinhas à medida que os blocos acima saem. Mover a tarefa
Celery de lugar não resolveria nada e quebraria o nome registrado na fila.

### Depois do `tasks.py`

- **`admin.py`** → um router por recurso (`admin/clientes.py`, `admin/usuarios.py`,
  `admin/regras.py`…), com `admin/__init__.py` agregando. `testar_admin` (212) e
  `testar_rotas` (47) são a rede.
- **`models.py`** → não fatiar por tabela: fatiar por **agregado**
  (`models/revisao.py`, `models/cadastro.py`, `models/regras.py`), preservando
  `from app.db.models import X` por re-export. Alembic lê o metadata, então o
  `env.py` precisa importar todos.
- **`app.js`** → por tela, e **só depois** de haver um build: hoje é `<script
  src>` único e quebrar em vários arquivos multiplica requisições e a ordem de
  carga passa a importar.

---

## 4. Critério de aceite, o mesmo em toda extração

1. **`python -m scripts.verificar` verde** antes e depois.
2. **Cobertura não cai** (`medir_cobertura --detalhe`), comparada contra a
   medição congelada antes do primeiro movimento.
3. **O diff só move.** Nenhuma linha de lógica reescrita "de passagem" —
   docstrings vêm byte a byte. Melhoria e mudança de lugar na mesma rodada
   tornam impossível saber a qual atribuir uma regressão.
4. **Re-export no lugar antigo**, para os chamadores e os testes não mudarem
   junto. Import quebrado é barulhento; comportamento alterado em silêncio, não.
5. **Trava de identidade**, não de igualdade — ver abaixo.

### A trava contra o defeito clássico da decomposição

Copiar e esquecer de apagar o original: as duas cópias vivem, alguém edita uma, e
elas **divergem em silêncio**. Nenhum teste acusa, porque cada uma passa sozinha.

Por isso a verificação exige **identidade de objeto**
(`tasks._extrair_de_srt is srt.extrair`) e que a implementação **não exista mais**
no fonte do worker. Igualdade de resultado não serviria: duas cópias iguais dão o
mesmo resultado no dia da cópia, que é exatamente quando ninguém procura.

---

## 5. O que esta rodada NÃO faz, de propósito

- **não muda prompt, schema, rotas, ordem do pipeline nem contrato de API** —
  era exigência do pedido, e é o que permite atribuir qualquer variação de
  medição ao movimento e não a outra coisa;
- **não apaga código morto de outros blocos.** O que saiu junto foi só o que
  pertencia ao bloco extraído: `_EXT_SRT` (`tasks.py:171`) estava definido e
  **nunca era lido** em lugar nenhum da árvore, e não foi recriado no módulo
  novo — recriar seria mover lixo de lugar. Código morto de outros formatos fica
  onde está até a rodada que os move;
- **não fatia o `app.js`**, pelo motivo da §3.
