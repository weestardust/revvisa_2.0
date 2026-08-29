# Caderno Definitivo — IA para Revisão de Pacotes SCORM

> Versão deste documento: **2.0 (consolidada)** · Emitido em: **2026-07-27**
> Autor: sessão de desenvolvimento assistido, a pedido de Igor Magalhães (Revvo)
> Substitui, para fins de leitura corrente, a leitura fragmentada de:
> `01-caderno-de-requisitos_IA.pdf` (v1.0, 2026-05-27, 443 páginas) + `02-caderno-de-requisitos_IA-v1.1.pdf` (v1.1, 2026-07-25) + [REQUISITOS-v1.1.md](../requisitos/REQUISITOS-v1.1.md) + [REQUISITOS-v1.2.md](../requisitos/REQUISITOS-v1.2.md) + [REQUISITOS-v1.3.md](../requisitos/REQUISITOS-v1.3.md) + [REQUISITOS-v1.4.md](../requisitos/REQUISITOS-v1.4.md) + [v1.5](../requisitos/REQUISITOS-v1.5.md) + [v1.6](../requisitos/REQUISITOS-v1.6.md) + [v1.7](../requisitos/REQUISITOS-v1.7.md) + [RELATORIO-EXECUTIVO.md](RELATORIO-EXECUTIVO.md) + [AUDITORIA-TECNICA.md](../tecnico/AUDITORIA-TECNICA.md) + [BACKLOG.md](BACKLOG.md)
> Classificação: Confidencial

---

## 0. Como ler este documento

### 0.1 Por que este documento não tem 443 páginas

O caderno original (`01-caderno-de-requisitos_IA.pdf`) foi gerado automaticamente por um
"Agente de Requisitos" e empacota **19 documentos**: o mesmo conjunto de ~773 requisitos
(RF-, RNF-, US-) é reescrito **seis vezes**, uma para cada público — executivo, PO, usuário,
dev, SME, QA — em formatos PRD, BRD, Discovery, Resumo Executivo, User Stories e SRS. É por
isso que o pacote chega a 443 páginas: não é conteúdo seis vezes maior, é o **mesmo**
conteúdo reformulado seis vezes. O documento realmente canônico — a fonte de todo RF-, RNF-
e US- citado neste caderno — é um único sub-documento de 37 páginas (`PRD — Produto`,
audiência `po`, versão `v2`; páginas 9–45 do PDF).

Este caderno consolida esse conteúdo canônico, as atualizações que vieram depois
(v1.1 a v1.7) e **tudo que já foi medido e construído**, numa única fonte de verdade, sem
repetir o mesmo requisito para seis leitores diferentes. Onde o texto literal de um dos
outros 18 sub-documentos importa (ex.: a redação exata usada com o Sponsor), o PDF original
continua sendo a referência — este documento não o substitui como registro, só como leitura
de trabalho do dia a dia.

### 0.2 O que este documento NÃO substitui

- **[BACKLOG.md](BACKLOG.md)** continua sendo a fonte viva de prioridade e progresso técnico
  — é atualizado a cada item concluído, o que aconteceria com frequência maior do que faz
  sentido republicar aqui. A seção 14 deste caderno é um **retrato** do backlog em
  2026-07-27, não a via de atualização contínua.
- **Os PDFs originais** (`01-...pdf`, `02-...pdf`) continuam sendo o registro formal
  assinado/emitido, para fins de auditoria de proveniência. Este caderno é a leitura
  consolidada, não a substituição legal do artefato original.

### 0.3 Convenção de status usada em todas as tabelas

| Marca | Significado |
|---|---|
| ✅ | Implementado e verificado (teste manual, script de verificação ou medição real) |
| 🟡 | Parcialmente implementado — o que falta está descrito na coluna de notas |
| *(sem marca)* | Não iniciado |
| Won't | Fora de escopo por decisão registrada (não é lacuna, é decisão) |

---

## 1. Visão geral e problema

O produto é uma aplicação web para Designers Instrucionais (DI), Designers Gráficos (DG) e
Equipe de Revisão enviarem pacotes SCORM para **revisão linguística e de qualidade
automatizada por IA**. O sistema extrai os textos revisáveis do pacote, aplica regras de
estilo por cliente/projeto, gera um relatório de apontamentos (categoria, severidade,
sugestão, justificativa, localização) e — desde a v1.1 — **aplica as correções aprovadas e
entrega uma cópia corrigida do pacote SCORM**, sem nunca tocar no original.

**Problema que resolve:** a revisão linguística de cursos e-learning em SCORM hoje é manual,
lenta e inconsistente, porque o texto revisável está espalhado por HTML, JavaScript,
atributos de acessibilidade, JSON de ferramentas de autoria e feedbacks de quiz — sem um
lugar único para olhar.

**Objetivo de negócio (inalterado desde a v1.0):** reduzir em pelo menos 50% o tempo médio
de revisão e detectar pelo menos 80% dos erros conhecidos das categorias obrigatórias, medido
contra um gabarito de 5 SCORMs reais (pendência ainda aberta — seção 18).

---

## 2. Stakeholders e personas

| Stakeholder | Necessidade principal |
|---|---|
| **Designer Instrucional (DI)** | Enviar SCORM, acompanhar processamento, revisar apontamentos de **texto**, decidir status, exportar XLSX |
| **Designer Gráfico (DG)** *(desde v1.1)* | Mesmo fluxo, mas para apontamentos de **escopo Interface** — e, desde a v1.2, revisão **visual renderizada** (ainda não construída, seção 14) |
| **Equipe de Revisão** *(desde v1.1)* | Mesmo modelo de permissão de DI/DG, papel adicional de revisão |
| **Admin global** | Gerencia usuários, clientes, projetos, permissões, regras de estilo; consulta auditoria |
| **Cliente / Compliance** | Confidencialidade, retenção limitada, não uso de conteúdo para treinamento de modelo, auditoria |
| **Revisor linguístico especialista** | Constrói e valida o gabarito de erros conhecidos (pendência aberta, seção 18) |
| **Sponsor / Negócio** | Aprova o MVP pelos KPIs de tempo e detecção (seção 17) |
| **Operações / Suporte** | Investiga falhas por código de erro rastreável |

Jornada do DI (resumo — texto completo das personas está no PDF v1.0, páginas 10–14):
login → seleciona cliente/projeto → envia `.zip` → acompanha etapas → recebe apontamentos →
filtra, decide status, observa → exporta XLSX → **(desde v1.4)** aprova/rejeita apontamentos
em massa por aba → gera e baixa o pacote corrigido.

---

## 3. Linha do tempo de decisões

| Versão | Data | Motivo | Mudança central |
|---|---|---|---|
| **v1.0** | 2026-05-27 | Caderno original (443 p., 19 documentos, gerado por Agente de Requisitos) | Baseline: upload até 10 GB, só relata (nunca corrige), apenas perfis DI/Admin |
| **v1.1** | 2026-07-25 | Decisões de produto antes de construir | Upload cai para 1 GB; **RF-035 vira Must** (sistema corrige e gera novo pacote); perfis DG e Equipe de Revisão; critérios de qualidade por projeto (RF-041); Claude API + SMTP corporativo decididos |
| **v1.2** | 2026-07-25 | Validação de escopo do perfil DG | Revisão **visual renderizada** entra no MVP (RF-044 a RF-047) — antes era fase 2 |
| **v1.3** | 2026-07-26 | Decisões tomadas **durante** a construção, validadas em 4 SCORMs reais | Fluxo inverte para aprovar-antes-de-aplicar (RF-048); classificação de JS em 3 níveis; TAR aceito além de ZIP; leitura de JSON solto e embutido; filtro de bibliotecas de terceiros |
| **v1.4** | 2026-07-27 | RF-035 implementado e medido | Âncora exata por trecho (3 formatos); 7 barreiras de validação antes de entregar o pacote; abas de triagem com ação em massa (45% da triagem virou 1 clique); diff no XLSX |
| **Auditoria técnica** | 2026-07-27 | Leitura integral do código-fonte por auditoria externa | 1 achado crítico (W.1, duplicação/cobrança dupla de IA em redelivery), corrigido no mesmo dia; nota geral 6,4/10 |
| **v1.5** | 2026-07-28 | Nove perguntas de capacidade da área de negócio (imagem, vídeo, UX, funcionamento) | Registra a **fronteira do que o sistema enxerga**: só texto extraído de arquivo. Achado central da época: cinco das nove perguntas dependeriam do **mesmo** pré-requisito (renderizar em navegador headless, o P3.1). **⚠️ Corrigido em 2026-08-03 — ver a nota abaixo desta tabela: renderizar destrava UMA das cinco, não as cinco.** Confirma que a API dá conta do volume (limite é a trava de custo, não a API) |
| **v1.6** | 2026-07-28 | P1.5 construído — regras e critérios saem do código para o banco | Cinco fatias: `regras_estilo` + `criterios_qualidade`, **quatro níveis de precedência no banco** (casa → cliente → projeto → revisão), categorias ativáveis, snapshot por revisão e upload de guia com aprovação humana obrigatória. Corrige as referências de requisito do P1.5, que apontavam para RF-028–030 (que são outra coisa). **System prompt mantido byte a byte idêntico**, travado por teste |
| **v1.7** | 2026-07-28 | Três pedidos de registro: cadastro de requisitos pelo Admin, parâmetros de revisão da própria Revvo e APIs por tipo de revisão | Regra de marca verificável **sem** o P3 (RF-050); **padrão da casa** como nível de precedência que não existia (RF-051); provedor/modelo por tipo de revisão (RF-052). Achado central: `cliente_id` NOT NULL torna impossível cadastrar regra da Revvo — o padrão da casa está no system prompt |
| **Este caderno** | 2026-07-27, atualizado em 2026-07-28 | Consolidação pedida por Igor Magalhães | Junta as **sete** versões de requisitos + relatório executivo + auditoria + backlog num documento único. A tabela de RFs da seção 4 é mantida em dia a cada entrega; a seção 14 é retrato datado, não fonte viva |

> **⚠️ Correção de 2026-08-03 — o que "renderizar a tela" destrava de verdade**
>
> A v1.5 registrou que cinco perguntas de negócio dependiam do mesmo pré-requisito
> (renderizar o curso em navegador headless): **texto × imagem**, **validação de UX**,
> **"o botão funciona"**, **"o vídeo dá play"** e **"o modal abre"**. Isso foi repetido
> aqui e no [BACKLOG.md](BACKLOG.md), e está errado — a capacidade foi construída em
> 2026-08-02 e a diferença apareceu na prática:
>
> | Pergunta | Captura de tela resolve? |
> |---|---|
> | O texto combina com a imagem da tela? | ✅ **Sim** — é exatamente o que a análise visual faz hoje |
> | A UX está adequada? | 🟡 **Em parte** — dá para julgar hierarquia, contraste e poluição da tela parada; não dá para julgar fluxo, resposta ao clique ou tempo de carregamento |
> | O botão funciona? | ❌ **Não** — é interação |
> | O vídeo dá play? | ❌ **Não** — é interação |
> | O modal abre? | ❌ **Não** — é interação |
>
> **Fotografar uma tela não é usar o curso.** As três últimas são QA funcional
> automatizado — a decisão de produto registrada como **P6.4**, que muda a proposta de
> valor do sistema e ainda não foi tomada. Aceitá-las por engano numa apresentação cria
> uma promessa que nem o P3 completo cumpre.
>
> Vale a mesma ressalva do outro lado, para a correção não virar pessimismo: a captura
> **não clica**, então tela que só existe depois de o aluno responder algo não é analisada
> em nenhum formato. O que existe hoje está medido no
> [RELATORIO-EXECUTIVO.md](RELATORIO-EXECUTIVO.md) §3.0 e §5.1.

---

## 4. Requisitos funcionais — catálogo único e status atual

Cada linha traz o texto resumido do requisito, a versão que o originou ou alterou, e o
estado real de implementação — **status revisado em 2026-08-03**; a redação dos requisitos
segue como em 2026-07-28, após o P1.5 completo (cinco fatias: RF-011, RF-012, RF-013,
RF-041/042 e RF-051). IDs preservados exatamente como no v1.0/adendos para rastreabilidade.

> **O que mudou no status em 2026-08-03:** as linhas **RF-044 a RF-047** diziam "não
> iniciado", e as quatro estão pelo menos parcialmente construídas — **RF-045 rodou contra
> IA real** em 2026-08-02, com custo medido e achados que a revisão de texto não encontra.
> O bloco visual foi o que mais andou desde 27/07 e era o mais desatualizado aqui.

| ID | Requisito (resumo) | Origem/alteração | Status |
|---|---|---|---|
| RF-001 | Aplicação web autenticada (e-mail/senha) | v1.0 | ✅ |
| RF-002 | CRUD administrativo de usuários, clientes, projetos | v1.0 | ✅ **desde 2026-07-30** (P1.6, 5 fatias): `/api/v1/admin/clientes`, `/projetos`, `/usuarios` + vínculos, e a seção **Cadastro** na tela, só para AdminGlobal. **Não há DELETE** — desativar preserva histórico. *Esta linha dizia "Não iniciado — hoje só via `scripts/inicializar.py`" até 2026-08-03, quatro dias depois de deixar de ser verdade* |
| RF-003 | Permissões por cliente/projeto | v1.0 | ✅ — centralizado e consistente (auditoria confirma) |
| RF-004 | Seleção obrigatória de cliente/projeto antes do upload | v1.0 | ✅ |
| RF-005 | Upload `.zip` **[ALTERADO v1.1: 10 GB → 1 GB]** | v1.0 → v1.1 | ✅ |
| RF-006 | Validação inicial (ZIP legível, manifesto, versão SCORM) **[DETALHADO v1.3: aceita também TAR detectado por conteúdo]** | v1.0 → v1.3 | ✅ |
| RF-007 | Processamento em background por etapas visíveis | v1.0 | ✅ |
| RF-008 | Extração de textos HTML/interface/quiz **[AMPLIADO v1.3: exclui bibliotecas de terceiros e bundles minificados; lê JSON solto]** | v1.0 → v1.3 | ✅ |
| RF-009 | Extração de atributos e JavaScript, exclusão de código técnico **[DETALHADO v1.3: 3 classes de string JS — `js:config`/`js:chave`/`js:codigo`]** | v1.0 → v1.3 | ✅ |
| RF-010 | Revisão linguística PT-BR (must have) | v1.0 | ✅ |
| RF-011 | Upload de guia de estilo (PDF/DOCX/XLSX/CSV) + extração de regras candidatas | v1.0 | ✅ — `guias_estilo` + `regras_candidatas` + `app/services/guias.py` (2026-07-28). Os 4 formatos **sem dependência nova** (PDF vai inteiro para a Claude como documento; DOCX reusa o extrator do P5.2; XLSX usa openpyxl; CSV é stdlib). Candidata **nunca** vira regra sozinha: aprovação humana obrigatória, com o trecho literal do guia gravado para conferência. Falta só o endpoint/UI (P1.6) |
| RF-012 | Tipos de regra estruturada (termo proibido/preferencial/obrigatório etc.) | v1.0 | ✅ — enum `TipoRegra` com 5 tipos (proibido, preferencial, obrigatório, padrão de escrita, padrão de interface), persistido com CHECK constraint |
| RF-013 | Validação de regra por perfil (Admin = persistente, DI = só na revisão atual) | v1.0 | ✅ — `regras_estilo.revisao_id` + `app/services/regras.py::criar_regra()` (2026-07-28). Admin cria catálogo; DI/DG/Equipe criam regra válida só na revisão. Falta só o endpoint/UI (P1.6) |
| RF-014 | Precedência de regras (projeto → cliente → guia → PT-BR → IA) | v1.0 | 🟡 — **revisão → projeto → cliente → padrão da casa resolvido no banco e coberto por teste** (`scripts/testar_regras.py`); o nível *guia* depende do RF-011, e os dois últimos vivem no system prompt. Sem UI de gestão (P1.6) |
| RF-015 | Original preservado; ajustes só em cópia **[ALTERADO v1.1]** | v1.0 → v1.1 | ✅ |
| RF-016 | Relatório em tela | v1.0 | ✅ |
| RF-017 | Estrutura obrigatória do apontamento | v1.0 | ✅ |
| RF-018 | Classificação de severidade (baixa/média/alta) | v1.0 | ✅ |
| RF-019 | Status do apontamento + observações | v1.0 | 🟡 — observação em massa aceita na API, sem campo na tela (v1.4 §10) |
| RF-020 | Filtros do relatório | v1.0 | ✅ |
| RF-021 | Agrupamento de ocorrências idênticas | v1.0 | ✅ |
| RF-022 | Exportação XLSX | v1.0 | ✅ |
| RF-023 | Notificações in-app e e-mail | v1.0 | Não iniciado (backlog P1.8, depende de SMTP) |
| RF-024 | Relatório parcial com motivo provável | v1.0 | ✅ |
| RF-025 | Reprocessamento em 24h + código de erro | v1.0 | 🟡 — reprocessar hoje recobra a IA do zero (backlog P0.6, retomada por lote) |
| RF-026 | Histórico, retenção 30 dias, exclusão | v1.0 | ✅ |
| RF-027 | Remoção do SCORM original após sucesso | v1.0 | 🟡 — **divergência deliberada**: o `.zip` original é mantido porque o RF-035(e) precisa dele para regenerar (v1.1 §8/backlog P1.9) |
| RF-028 | Logs técnicos e de auditoria | v1.0 | 🟡 — tabela e mecanismo existem; **login nunca é registrado** (achado W.5 da auditoria) |
| RF-029 | Aprovação do MVP por ≥80% de detecção | v1.0 | Não mensurável ainda — depende do gabarito (seção 18, item 1) |
| RF-030 | Medição de falso positivo (sem meta bloqueante) | v1.0 | Não mensurável ainda — idem |
| RF-031 | Coerência textual **[Should → Must v1.1]** | v1.0 → v1.1 | ✅ |
| RF-032 | Sintaxe/paralelismo **[Should → Must v1.1]** | v1.0 → v1.1 | ✅ |
| RF-033 | Repetição vocabular excessiva **[Should → Must v1.1]** | v1.0 → v1.1 | ✅ |
| RF-034 | Fluidez de leitura **[Should → Must v1.1]** | v1.0 → v1.1 | ✅ |
| RF-035 | Correção automática + geração de novo pacote **[Won't → Must v1.1; fluxo de aprovação invertido v1.3; implementado e medido v1.4]** | v1.0 → v1.4 | ✅ — 7 barreiras de validação antes de entregar; original nunca tocado; testado em pacote real de 43 MB |
| RF-036 | Geração de novo pacote SCORM revisado | v1.0 (fundido em RF-035 pela v1.1) | ✅ — ver RF-035 |
| RF-037 | Integração com LMS | v1.0 | **Won't have** (mantido) |
| RF-038 | OCR, áudio, vídeo, idiomas adicionais | v1.0 | **Won't have** (mantido) — mas ver seção 15.2 (estratégia de vídeo por legenda) |
| RF-039 | Workflow avançado de aprovação | v1.0 | **Won't have** (mantido) |
| RF-040 | Perfis DG e Equipe de Revisão **[NOVO v1.1; ALTERADO v1.2: DG passa a cobrir também revisão visual]** | v1.1 → v1.2 | ✅ (parte gráfico-textual); visual pendente — ver RF-044 a RF-047 |
| RF-041 | Critérios de qualidade configuráveis por projeto **[NOVO v1.1]** | v1.1 | ✅ — tabela `criterios_qualidade` (2026-07-28): instruções livres, tom, público-alvo e exemplos bom/ruim, com precedência **campo a campo** projeto → cliente. Auditável por `regras_snapshot` + `criterios_snapshot`. Falta só a UI de cadastro (P1.6) |
| RF-042 | Categorias de qualidade + conteúdo não finalizado **[NOVO v1.1; AMPLIADO v1.3: Lorem Ipsum, `TODO`, `[DEFINIR]` etc., sempre severidade Alta]** | v1.1 → v1.3 | ✅ — validado com 52 apontamentos Alta reais num único pacote |
| RF-043 | Diff dos ajustes aplicados no relatório/XLSX **[NOVO v1.1]** | v1.1 | ✅ — aba "Ajustes no pacote", implementada v1.4 |
| RF-044 | Renderização das telas em navegador headless **[NOVO v1.2]** | v1.2 | 🟡 **Construído em 2026-08-02** (Edge por CDP, sem dependência nova) e ligado ao pipeline para SCORM, `.zip` de web e link. **Limite estrutural, não de esforço: a captura não clica** — tela que só existe depois de o aluno responder algo não é capturada. Para Storyline não se usa: o export de tradução já traz prints melhores |
| RF-045 | Revisão visual automatizada por modelo de visão **[NOVO v1.2]** | v1.2 | ✅ **Rodou com IA real em 2026-08-02**: **US$ 0,0077 por tela**, curso de 173 telas por US$ 1,33. Encontrou o que texto não encontra (um "ç" solto flutuando sob o título em 3 telas, bordas verdes nos ícones). Desligada de fábrica e escolhida por quem envia. Achado visual **nunca** é auto-aplicável |
| RF-046 | Guia visual de referência por cliente/projeto **[NOVO v1.2]** | v1.2 | 🟡 **Parcial**: a paleta de marca por cliente/projeto existe e é conferida no fonte (RF-050, 2026-07-30). O guia visual com **tolerâncias e exemplos** para o modelo de visão continua não construído — é o que falta para reduzir falso positivo visual |
| RF-047 | Ancoragem visual do apontamento (captura + coordenadas) **[NOVO v1.2]** | v1.2 | 🟡 **`captura_ref` passou a ser preenchida em 2026-08-02** — estava nula em 812 de 812 linhas desde julho. Medido: **98% dos apontamentos** com print disponível, aberto na própria tela junto dos comentários daquela tela. **`coordenadas` continua nula**: o achado visual descreve *onde* em texto, e coordenada exigiria o modelo devolver caixa delimitadora |
| RF-048 | Tela de aprovação por abas com ação em massa **[NOVO v1.3, fluxo invertido]** | v1.3 | ✅ — implementado v1.4; medido: 45,3% dos apontamentos reais caem em aba de ação em massa |
| RF-049 | Lista de arquivos de conteúdo configurável por projeto **[NOVO v1.3]** | v1.3 | 🟡 — hoje é variável de ambiente global, não por projeto (backlog P2.5) |
| RF-050 | Regra de marca verificável estaticamente — paleta proibida/permitida por cliente/projeto **[NOVO v1.7]** | v1.7 | ✅ **Feito em 2026-07-30** (P6.5): tabela `paletas_marca`, cadastro no Admin e varredura do fonte com **normalização** de cor (`#RGB`, `#RRGGBB`, `rgb()`, `val="RRGGBB"`). Cobertura parcial declarada em três lugares: **não** pega cor em imagem, cor calculada em JS nem a aparência final. Apontamento **Visual**, nunca auto-aplicável |
| RF-051 | Padrão de revisão da casa (nível global, acima do cliente na herança) **[NOVO v1.7]** | v1.7 | ✅ — `cliente_id` anulável nas duas tabelas (2026-07-28): nulo = padrão da casa, válido para todos os clientes. Precedência resultante **casa → cliente → projeto → revisão** (a casa é a menos específica, por decisão). Marca **não-negociável** implementada com registro do conflito no `regras_snapshot`, não decisão silenciosa. Cadastro restrito ao Admin. Falta só a UI (P1.6). **Não incluído de propósito:** mover o texto do system prompt para a tabela — ver [v1.6](../requisitos/REQUISITOS-v1.6.md) §27 |
| RF-052 | Configuração de provedor e modelo **por tipo de revisão** (texto/visual/transcrição) **[NOVO v1.7]** | v1.7 | Não iniciado — backlog P7.1–P7.3. Hoje é um provedor global no `.env`. Por **ambiente**, não por cliente. O *qual fornecedor* já está decidido em `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`; falta o mecanismo |
| **P5.1** | Upload de PPTX como pacote de entrada **[NOVO 2026-07-27]** | pedido do cliente | Não iniciado — estratégia definida na seção 15.1 |
| **P5.2** | Upload de DOCX como pacote de entrada **[NOVO 2026-07-27]** | pedido do cliente | Não iniciado — estratégia definida na seção 15.1 |

---

## 5. Requisitos não funcionais — catálogo único e status atual

| ID | Requisito | Origem/alteração | Status |
|---|---|---|---|
| RNF-001 | Processar pacotes válidos em até 12h **[REVISÃO PROPOSTA v1.3: 95% em até 10 min]** | v1.0 → v1.3 | ✅ medido (2 min 37 s no curso médio); **meta formal de 12h ainda não foi atualizada no papel** — pendência, seção 18 |
| RNF-002 | Cobertura de extração ≥95% | v1.0 | Não mensurável formalmente ainda (depende do gabarito); elegibilidade informal medida entre 77% e 92% conforme a ferramenta de autoria |
| RNF-003 | Relatório carrega em ≤5 s até 5.000 apontamentos | v1.0 | Não medido formalmente |
| RNF-004 | Disponibilidade mensal ≥99% | v1.0 | N/A — sistema ainda não está em produção com cliente real |
| RNF-005 | HTTPS obrigatório | v1.0 | Pendente — infraestrutura, backlog P0.3 |
| RNF-006 | Criptografia em repouso | v1.0 | Pendente — infraestrutura, backlog P0.3; **achado da auditoria (D.5)**: conteúdo de apontamento hoje em texto puro no banco |
| RNF-007 | Conteúdo não usado para treinamento de modelo | v1.0 | ✅ — Claude API não usa dados de API para treinamento por padrão; falta só o texto formal com evidência contratual (pendência desde v1.1) |
| RNF-008 | Retenção de relatórios por 30 dias | v1.0 | ✅ |
| RNF-009 | Backup diário de relatórios em retenção | v1.0 | Não confirmado |
| RNF-010 | Restauração em até 24h | v1.0 | Não confirmado |
| RNF-011 | Retenção de logs de auditoria por 180 dias | v1.0 | ✅ **2026-08-28** — a tabela existia desde v1.0; o expurgo aos 180 dias era função sem nenhum chamador e passou a ser executado pela limpeza diária (simulação por padrão, remoção só com `--aplicar`) |
| RNF-012 | Chrome, Edge, Firefox (duas últimas versões) | v1.0 | 🟡 — testado formalmente só em um navegador (backlog P0.10) |
| RNF-013 | Safari não obrigatório | v1.0 | **Won't** (mantido) |
| RNF-014 | WCAG 2.1 AA nos fluxos principais | v1.0 | 🟡 — auditoria estática feita em 2026-07-26 (contraste calculado de 27 pares, 8 defeitos reais corrigidos) e **com navegador em 2026-08-04** (teclado ponta a ponta, reflow 320px e zoom 200% no Edge headless, nas 3 telas; 6 defeitos reais corrigidos). Falta só **leitor de tela real (NVDA)**, que é de humano (backlog P0.8) |
| RNF-015 | Máx. 3 revisões simultâneas por usuário | v1.0 | ✅ — **achado da auditoria (S.2)**: corrida TOCTOU pode furar o limite sob upload paralelo |
| RNF-016 | Controle de acesso por cliente/projeto | v1.0 | ✅ — auditoria confirma sólido, sem IDOR |
| RNF-017 | E-mails sem conteúdo sensível | v1.0 | Não aplicável ainda — SMTP não implementado (backlog P1.8) |
| RNF-018 | LGPD (minimização, acesso, retenção, rastreabilidade) | v1.0 | 🟡 — retenção/auditoria ok; **achados da auditoria**: segredos reais em `.env` de texto puro numa pasta de nuvem (I.2), conteúdo de curso sem criptografia em repouso (D.5) |
| RNF-019 | Logs técnicos com código de erro, etapa, sem conteúdo sensível | v1.0 | ✅ |
| RNF-020 | 100% dos pacotes revisados funcionam como o original **[NOVO v1.1]** | v1.1 | ✅ — validado: 9 barreiras de checagem, 100% de sucesso no pacote real de 43 MB (v1.4 §11) |
| RNF-021 | Meta de cobertura de captura para revisão visual **[NOVO v1.2, valor a definir]** | v1.2 | 🟡 **Passou a ser mensurável em 2026-08-02, e o valor continua a definir.** Primeira medição num pacote SCORM real: **17 de 20 telas pedidas** capturadas em 45 s; as 3 descartadas tinham 76%, 100% e 100% do texto fora da imagem (rolagem interna) e o texto delas foi revisado pelo caminho normal. Definir a meta exige decidir o que conta como "tela coberta" quando parte dela não cabe na captura |

---

## 6. User stories

As 28 user stories do v1.0 (US-001 a US-028) mapeiam 1:1 para os RF- da seção 4 — cada uma é
a mesma capacidade narrada do ponto de vista do usuário. Lista completa com critérios de
aceite Gherkin está no PDF original, páginas 35–45. Resumo por dono:

| Dono | User stories | Cobertura |
|---|---|---|
| Designer Instrucional | US-001, US-002, US-006 a US-011, US-015 a US-024 | Praticamente todas ✅ ou 🟡 — ver RF- correspondente na seção 4 |
| Admin global | US-003, US-004, US-005, US-012, US-025 | CRUD administrativo (US-003/004/005) não iniciado — mesma lacuna do RF-002 |
| Cliente/Compliance | US-027 | ✅ (não uso para treinamento) |
| Sponsor | US-028 | Não mensurável ainda — depende do gabarito |
| Suporte | US-026 | 🟡 — códigos de erro existem, cobertura completa não confirmada |
| Usuário autorizado (guia de estilo) | US-013, US-014 | Não iniciado — mesma lacuna do RF-011 |

---

## 7. Escopo do MVP — visão consolidada em 2026-07-27

**Dentro do escopo** (une v1.0 + todos os adendos): tudo da seção 4 marcado ✅, 🟡 ou "não
iniciado" (ou seja, tudo que não é Won't have explícito). Destaques que mudaram de lado desde
o v1.0: correção automática + novo pacote (RF-035, era Won't, hoje ✅), revisão visual
renderizada (RF-044–047, era fase 2, **hoje construída e rodando com custo medido** — com o
limite da nota da seção 3), quality checks Should (RF-031–034, hoje Must e ✅). Entraram
depois desta consolidação: **legenda `.srt`** (Fase 1) e **entrada por endereço web**
(Fase 2), ambas ✅ em 2026-08-01.

**Fora do escopo (mantido em todas as versões):** integração com LMS; OCR de texto em
imagem; revisão de idiomas além de PT-BR; workflow avançado de aprovação; Safari obrigatório;
edição direta do conteúdo SCORM dentro da aplicação; API pública de integração externa;
publicação automática em ambiente de cliente.

**Fora do escopo, com estratégia de entrada definida (seção 15):** revisão de áudio/vídeo —
a via de entrada de menor custo é legenda (`.vtt`/`.srt`), que é texto e não análise de
mídia.

---

## 8. Arquitetura como construída

Não estava no caderno original — é o que existe hoje, para leitura de quem chega depois.

**Pipeline:** upload (FastAPI, streaming, 1 MB por chunk) → fila (Celery + Redis,
`task_acks_late=True`) → extração (varre o ZIP/TAR, lê HTML/JS/JSON com ancoragem exata por
intervalo bruto ou caminho JSON) → revisão por IA (Claude, lotes paralelos, cache de prompt no
primeiro lote) → persistência dos apontamentos → triagem por abas com ação em massa →
aplicação dos ajustes aprovados (substituição de trecho bruto, nunca reescrita do arquivo
inteiro) → validação em 7 camadas → pacote `.zip` revisado para download.

**Decisões técnicas fixadas (v1.1):** Claude via API Anthropic (modelo em uso: Sonnet 5);
SMTP corporativo para e-mail (ainda não implementado); disco local criptografado no MVP
(criptografia ainda pendente — RNF-006); banco SQLite em desenvolvimento, com caminho para
Postgres já documentado no `.env.example` e migrações Alembic funcionando em ambos.

**Camadas do código:** `app/api` (routers FastAPI) → `app/services` (regras de negócio:
ancoragem, permissões, auditoria, geração de pacote) → `app/worker` (tarefas Celery) →
`app/db` (modelos SQLAlchemy + migrações Alembic). Auditoria técnica classificou a separação
de camadas como sólida (nota 8,0/10 em arquitetura — seção 10).

**Sem suíte de testes automatizados.** Verificação depende de scripts manuais
(`scripts/testar_fluxo.py`, `scripts/testar_aplicacao.py`, `scripts/verificar.py`,
`scripts/verificar_acessibilidade.py`, `scripts/perfilar.py`) — ver auditoria, achado T.2.

---

## 9. Segurança e robustez — síntese da auditoria técnica (2026-07-27)

Auditoria completa em [AUDITORIA-TECNICA.md](../tecnico/AUDITORIA-TECNICA.md). Nenhum achado clássico
de segurança (SQLi, XSS, IDOR, zip-slip) foi confirmado — essas defesas existem e funcionam.
Os problemas reais são de disponibilidade/custo e integridade sob falha/concorrência.

| Achado | Severidade | Situação em 2026-07-27 |
|---|---|---|
| **W.1** — redelivery do Celery duplica apontamentos e cobra IA em dobro | Crítico | ✅ **Corrigido no mesmo dia** — `_persistir_apontamentos` idempotente (apaga antes de gravar) + saída antecipada se a revisão já está concluída. Residual conhecido: a IA ainda pode ser cobrada duas vezes numa janela estreita entre a resposta da IA e o commit — fechar 100% exigiria checkpoint de esquema, fora do escopo do ajuste barato feito agora |
| I.1 — projeto sem controle de versão (Git) | Alto | Aberto — decisão de time, não de código |
| I.2 — segredos reais em `.env` de texto puro numa pasta de nuvem sincronizada | Alto | Aberto |
| S.1 — proteção de zip bomb pode ser contornada (`file_size` declarado, não o descomprimido real) | Alto | Aberto — backlog, próximo da fila de ataque recomendada |
| W.2 — lote 1 sem isolamento de falha (única exceção que derruba a revisão inteira) | Alto | Aberto |
| W.3 — mesma classe de bug do W.1, em `AjusteAplicado` (`app/services/pacote.py`) | Alto | Aberto — mesmo padrão de correção do W.1, não aplicado ainda |
| W.5 — log de auditoria de LOGIN nunca é chamado, apesar de listado como coberto | Alto (discrepância de documentação) | Aberto — é uma linha de código |
| V.1 — apóstrofo não escapado em atributo HTML pode corromper pacote gerado | Alto | Aberto |
| D.1 — cascade de `Cliente` pode gerar `IntegrityError` em runtime | Alto | Aberto |
| T.1 — limpeza de pastas órfãs sem checar idade, pode derrubar tarefa em andamento | Alto | Aberto |
| T.2 — sem CI real possível hoje (scripts exigem infraestrutura manual + chave paga) | Alto | Aberto |

**Verificação cruzada BACKLOG × código:** 6 dos 7 itens marcados "✅ concluído" no backlog
conferem exatamente com o código; o único desvio (auditoria de login, achado W.5) é pequeno.
Conclusão da auditoria: a documentação do projeto é confiável.

**Nota final da auditoria: 6,4/10** — "MVP tecnicamente bem construído, mas não pronto para
produção com cliente real". O que pesa não é qualidade de engenharia, é ausência de rede de
segurança: sem Git, sem CI, sem idempotência garantida sob falha (W.1 já corrigido reduz esse
último ponto).

---

## 10. Desempenho e custo

Medições completas em [RELATORIO-EXECUTIVO.md](RELATORIO-EXECUTIVO.md) §2–3. Resumo:

| Indicador | Valor medido |
|---|---|
| Tempo de revisão de um curso médio (868 textos) | **2 min 37 s** (era 11 min antes da paralelização) |
| Custo por revisão desse curso | **US$ 0,74** (preço promocional do Sonnet 5, vigente até 31/08/2026 — sobe ~50% depois) |
| Projeção mensal a 200 cursos/mês | ~US$ 96 (promocional) a US$ 145 (preço cheio); ~US$ 72 com Batch API | 

**Conclusão de custo (já registrada e reafirmada aqui): não é o fator limitante do projeto**
mesmo em volume — o gasto relevante é desenvolvimento e tempo de revisor, não tokens de IA.

**Sobre "plano" da Anthropic — esclarecimento que vale repetir aqui, é fonte comum de
confusão:** não existe "plano" a escolher para este sistema. Os planos Pro/Team/Enterprise da
Claude.ai são assentos de chat humano (SSO, retenção, billing corporativo) e não se aplicam a
um sistema que chama a API programaticamente. O sistema usa **billing por token consumido**,
sem assinatura fixa. "IA revisora interna" já é o que existe — um serviço próprio que chama a
API da Anthropic; custo zero de inferência só existiria trocando o Claude por um modelo
open-weight auto-hospedado, o que troca custo por token por custo de GPU/infraestrutura
própria e qualidade de detecção desconhecida — não recomendado, já que custo de IA não é o
problema a resolver. Alavancas de redução já mapeadas: cache de prompt (ativo), Batch API
(−50%, útil para lote noturno, não para uso interativo), e modelo mais barato por tipo de
checagem (Haiku para objetiva, Sonnet/Opus para julgamento — pendente medir recall por
modelo, depende do gabarito).

---

## 11. Qualidade da revisão — achados e limitações conhecidas

Detalhe completo em [RELATORIO-EXECUTIVO.md](RELATORIO-EXECUTIVO.md) §4.

- **O sistema encontra bem:** conhecimento de domínio (nomenclatura oficial de certificações),
  precisão semântica, inconsistência entre telas do mesmo curso, conteúdo não finalizado
  publicado (Lorem Ipsum, placeholder de ferramenta), regras de cliente generalizadas
  corretamente entre variações de texto.
- **🔴 Achado crítico: as revisões não são reproduzíveis.** Três execuções do mesmo pacote,
  mesma configuração, encontraram 36/24/29 problemas distintos — variação de 50%. Existe um
  **núcleo estável** (11 problemas presentes nas três execuções, exatamente os de maior valor:
  conteúdo não finalizado, violações de regra do cliente). Uma execução isolada encontra ~55%
  do que três execuções juntas encontram. **Mitigação recomendada: execução dupla** (custo
  dobra, cobertura sobe ~47%) — **implementada em 2026-08-28**, e é hoje o padrão do
  sistema (ver [CAPACIDADES-RELEASE-31-08.md](CAPACIDADES-RELEASE-31-08.md) §4).
- **Sem falso positivo confirmado** nas revisões analisadas até agora.
- Modelos Claude atuais não expõem parâmetro de temperatura — não há como forçar
  determinismo por configuração.

---

## 12. Cobertura por ferramenta de autoria

| Pacote | Origem | Elegíveis a correção automática | Situação |
|---|---|---|---|
| CAIXA (43 MB) | Gerado por IA | 77% | ✅ Coberto |
| builder | Ferramenta própria | 72–85% | ✅ Coberto |
| storyline | Articulate Storyline | 92% (era inviável antes do P2.1) | ✅ Coberto |
| gomo | Gomo | 17–39% | ⚠️ Conteúdo em inglês — provável export de template, não curso finalizado (P2.3b) |

**Risco de escopo mais relevante do projeto:** o caderno assume implicitamente que ler HTML e
JavaScript basta. Não basta — Articulate Storyline (a ferramenta mais usada do mercado) guarda
o curso como JSON embutido em string JavaScript, e Gomo guarda em arquivos `.json` soltos.
Ambos já foram resolvidos (P2.1/P2.2, ✅). Enquanto ferramentas novas não forem perfiladas, o
sistema pode não cobrir clientes que usam autoria diferente das já testadas.

---

## 13. Fronteira: o que nunca é auto-aplicado

| Origem do apontamento | Auto-aplicação |
|---|---|
| Texto em HTML, objetivo | Sim |
| Texto em HTML, subjetivo | Não — aguarda aceite explícito |
| String classificada `js:config` (conteúdo, uso como valor) | Sim |
| String classificada `js:chave` ou `js:codigo` | **Nunca** |
| Apontamento visual (RF-045, quando existir) | **Nunca** — corrigir layout é código, não texto |

---

## 14. Backlog vivo — retrato em 2026-07-27

> **Este retrato está defasado de propósito** — ele registra o estado em 2026-07-27, e a
> [BACKLOG.md](BACKLOG.md) é a fonte viva. Mudou desde então: CI de custo zero criada
> (T.2 parcial), **P1.5 completo nas cinco fatias** (RF-011, RF-012, RF-013, RF-041/042,
> RF-051) e três seções novas de backlog (P6, P7 e P1.5.5). A tabela de RFs da **seção 4
> acima** está atualizada; esta seção não.

Fonte completa e atualizada: **[BACKLOG.md](BACKLOG.md)**. Este é um retrato de estado, para
quem quer a visão de conjunto sem abrir o arquivo de trabalho.

| Fase | O que é | Estado |
|---|---|---|
| **P0** — Bloqueiam produção | HTTPS, criptografia, teto de custo mensal, teste multi-navegador, WCAG manual, refresh token real | 8 de 12 concluídos; os 4 restantes são de infraestrutura/endurecimento, não de lógica de produto |
| **P1** — Escopo de MVP ainda não construído | Regras/critérios reais (hoje mock), CRUD administrativo, recuperação de senha, notificações SMTP | 4 de 9 concluídos — os concluídos são justamente o núcleo do RF-035 (aplicar ajustes) |
| **P2** — Cobertura de extração e calibração | Suporte a mais ferramentas de autoria, filtro de idioma, **gabarito de 5 SCORMs reais** | 3 de 7 concluídos; o gabarito (P2.7) é o maior item em aberto do projeto inteiro — sem ele, nenhuma meta de qualidade é mensurável |
| **P3** — Revisão visual (RF-044 a 047) | Renderização headless, navegação automática, análise por modelo de visão | Não iniciado — fase dedicada, pós-fechamento do pipeline de texto |
| **P4** — Otimização de custo | Batch API, triagem com modelo leve, exclusão de `js:codigo` do envio | Não iniciado — não é urgente (seção 10 já mostra que custo não é o gargalo) |
| **P5** — Novos tipos de entrada *(novo em 2026-07-27)* | PPTX, DOCX, revisão de vídeo por legenda, perfis adicionais | Analisado e estrategizado nesta sessão — ver seção 15 |

---

## 15. Novas demandas (pedido do cliente, 2026-07-27) — análise e estratégia

### 15.1 Upload de PPTX e DOCX como pacote de entrada

PPTX e DOCX são, por baixo, ZIP com XML dentro (`ppt/slides/slideN.xml`,
`word/document.xml`) — a mesma arquitetura de extração/ancoragem/escrita que hoje funciona
para HTML e JSON, aplicada a uma tag diferente (`<a:t>`/`<w:t>` em vez de `<p>`/`<span>`).
**Não é capacidade nova, é a mesma capacidade com um extrator novo.**

O que precisa ser construído: (1) `_detectar_formato` reconhecer PPTX/DOCX sem exigir
`imsmanifest.xml`; (2) extratores `_extrair_de_pptx`/`_extrair_de_docx`, sem adicionar
`python-pptx`/`python-docx` como dependência (essas bibliotecas reescrevem o arquivo inteiro
ao salvar — contradiria a decisão já tomada no RF-035 de nunca reformatar); (3) validação
pós-edição equivalente às 7 barreiras já existentes; (4) aceitar as extensões no upload.
Esforço médio; risco a favor, não contra — a estrutura interna de slide/parágrafo do Office é
mais regular que o HTML de authoring tools variadas, o problema que já foi resolvido para
Storyline/Gomo não deve se repetir aqui. **Decisão de produto pendente, não técnica:** vale
decidir se o produto ainda se chama "revisão de SCORM" ao aceitar entrada que não é SCORM.

### 15.2 Revisão de vídeo

O Won't have original cobre "revisão de áudio e vídeo" — a resposta certa é entrar por
**legenda**, não por conteúdo audiovisual:

1. **Fase 1 (recomendada agora, esforço pequeno):** se o SCORM já inclui `.vtt`/`.srt`, isso
   é texto puro — roda no mesmo pipeline de HTML/JSON sem nenhuma capacidade de IA nova.
   Legenda não é "revisão de áudio e vídeo" no sentido do Won't have original (que é sobre
   analisar o conteúdo sonoro/visual em si). Mesmo item já registrado como P2.4 no backlog.
2. **Fase 2 (capacidade nova, fornecedor novo):** vídeo sem legenda embutida exigiria
   transcrição automática (a API Claude não transcreve áudio) — custo por minuto somado ao
   custo por token, decisão de fornecedor (Whisper, AWS Transcribe, etc.) ainda não tomada.
3. **Fase 3 (maior que o P3 inteiro):** revisão do vídeo em si (tela fora de sincronia,
   pronúncia) é a mesma classe de trabalho da revisão visual (P3), aplicada a vídeo — não
   recomendado priorizar antes do P3 existir e provar valor.

### 15.3 Perfis adicionais

A pergunta cobre duas coisas reais e distintas:

- **Perfis de acesso** (5º/6º papel além de DI/DG/Equipe de Revisão/Admin): possível, mas é
  migração de esquema, não configuração — o papel é um Enum reforçado de verdade em Postgres
  mas não em SQLite (achado D.2 da auditoria). Cabe dentro do já planejado P1.6 (CRUD
  administrativo), desenhado desde já para tratar papel como dado, não como `if` espalhado no
  código.
- **Perfis de critério de revisão** (um "modelo" de regras reaproveitável entre projetos, ex.
  "educacional financeiro" vs. "onboarding corporativo"): extensão natural do já planejado
  P1.5 — adicionar uma tabela `PerfilDeRevisao` que agrupa regras e se atribui a N projetos.
  Esforço marginal sobre o que já estava no backlog.

Análise completa das três demandas, com mais detalhe técnico, está em
[BACKLOG.md](BACKLOG.md) §"P5".

---

## 16. Riscos consolidados

| Risco | Desde | Mitigação registrada |
|---|---|---|
| Ajuste automático incorreto | v1.1 | Política conservadora + aprovação humana antes de aplicar (v1.3) + diff rastreável + original preservado |
| Quebra funcional do SCORM | v1.1 | Só altera nós de texto/atributo; nunca código; 7–9 barreiras de validação antes de entregar |
| Custo de API foge do controle | v1.1 | ✅ Medido e mostrado não ser o fator limitante (seção 10); **teto por período ligado em 2026-08-02** — US$ 50/mês por fornecedor, aviso em 80% e recusa de upload em 100% |
| Pacote não renderiza (revisão visual) | v1.2 | 🟡 **Mudou de natureza em 2026-08-02.** O renderizador existe e funciona; o que não se renderiza é **curso de autoria que exige interação para avançar** — e nesse caso a saída não é o stub de LMS, é usar as capturas que o próprio material traz (export de tradução do Storyline). O stub de runtime SCORM (P3.2) segue não construído e deixou de ser o caminho principal |
| Dependência de ferramenta de autoria | v1.2/v1.3 | Perfilamento de múltiplas ferramentas antes de assumir cobertura (seção 12) |
| Falso positivo visual | v1.2 | ⏳ **Aberto e agora concreto** — a análise visual roda desde 2026-08-02, e o guia visual com tolerâncias e exemplos (RF-046) é justamente o que ainda não existe para calibrá-la |
| **Redelivery de worker duplica trabalho e cobrança** | Descoberto em uso (revisão #4) | ✅ Corrigido 2026-07-27 (seção 9, W.1) |
| Sem controle de versão / sem CI | Auditoria 2026-07-27 | ✅ **Resolvido**: Git com remoto privado (2026-07-27) e CI a cada push desde 2026-07-28 — hoje **1.020 verificações de custo zero**. Um verde ali significa "não quebrei o que dá para verificar de graça", não "está tudo certo" |
| **Ausência de achado lida como aprovação** | Uso real, 2026-08-01/02 | ✅ Contido em 2026-08-02: falha total deixou de terminar como "Concluído Parcial", a causa da falha chega à tela, e o relatório declara o que **não** foi revisado com o motivo |
| **Documento afirma estado que envelheceu** | Encontrado 3× entre 07-29 e 08-03 | 🟡 Em tratamento (DOC-1/DOC-2): o caso mais caro foi o relatório executivo declarar como "principal risco de escopo" uma capacidade já construída havia sete dias |

---

## 17. Métricas de sucesso / KPIs

| KPI | Meta original (v1.0) | Situação em 2026-07-27 |
|---|---|---|
| Redução de tempo de revisão | ≥50% | Não formalmente comparado contra revisão manual — tempo com IA já medido (seção 10) |
| Detecção de erros conhecidos must have | ≥80% | Não mensurável — depende do gabarito (seção 18, item 1) |
| Cobertura de extração de textos visíveis | ≥95% | Não mensurável formalmente; elegibilidade informal 77–92% por ferramenta |
| Tempo máximo de processamento | ≤12h (v1.0) → proposta ≤10 min para 95% (v1.3) | Medido: 2 min 37 s no curso médio — bate a proposta nova; meta formal ainda não atualizada |
| Disponibilidade do relatório após conclusão | ≤1 min | Não medido formalmente, mas a ordem de grandeza observada é compatível |
| Retenção de relatórios / logs | 30 dias / 180 dias | ✅ implementado — os 180 dias da auditoria eram função **sem chamador** até 2026-08-28, quando entraram na limpeza operacional |
| E-mails com conteúdo sensível | 0 ocorrências | N/A — SMTP não implementado ainda |

---

## 18. Pendências abertas — consolidação final

Reunindo pendências abertas desde a v1.1 que **ainda não foram resolvidas** em nenhum adendo
posterior, mais as que a auditoria e este caderno acrescentam:

1. **Gabarito com 5 SCORMs reais** (pendência desde v1.1) — é o item que desbloqueia toda
   decisão de qualidade: metas de detecção/extração, comparação entre modelos, quantificação
   da variabilidade (seção 11). **Ação de agenda, não de código.**
2. **Atualizar formalmente RNF-001** de 12h para a proposta de 10 min (v1.3) — hoje é só
   proposta registrada, não meta oficial.
3. ~~**Política de execução dupla**~~ — **decidida em 2026-08-28**: a revisão de texto faz
   **duas passadas por padrão**, unidas por concordância exata. O custo dobrou, como esta
   linha previa, e a decisão foi tomada com esse preço declarado. Não é opção de quem
   envia; quem opera pode voltar a uma passada por variável de ambiente.
4. **Teto de custo por período e alerta** (v1.1 §9) — existe por revisão, falta por mês.
5. **Texto formal de não-treinamento** com evidência contratual dos termos da API Anthropic
   (pendência desde v1.1).
6. **Fronteira entre revisão visual e OCR** (pendência desde v1.2) — quando a revisão visual
   for construída, um erro de português dentro de uma imagem é dentro ou fora de escopo?
7. **Corrigir W.3, S.1, W.5, V.1** e os demais achados abertos da auditoria técnica (seção 9)
   antes de produção com cliente real.
8. **Decidir nome/proposta de valor do produto** se PPTX/DOCX entrarem como formatos de
   entrada (seção 15.1) — hoje toda a modelagem assume SCORM.
9. **Confirmar leitura pretendida de "perfis"** (seção 15.3) antes de estimar prazo — acesso
   e critério de revisão têm esforços muito diferentes.

---

## 19. Glossário

| Termo | Definição |
|---|---|
| Apontamento | Registro gerado pela IA: problema, sugestão, justificativa, severidade, localização, status |
| DI / DG | Designer Instrucional / Designer Gráfico |
| Âncora | Referência exata (intervalo bruto ou caminho JSON) de onde um apontamento vive no arquivo-fonte, usada para aplicar correção sem reescrever o arquivo inteiro |
| `objetivo` | Campo booleano: `true` = correção inequívoca (auto-aplicável), `false` = depende de julgamento editorial |
| Auto-aplicável | Apontamento que o sistema pode corrigir sem intervenção humana, sujeito às regras da seção 13 |
| SCORM | Sharable Content Object Reference Model — padrão de pacote de conteúdo e-learning |
| `imsmanifest.xml` | Manifesto obrigatório de um pacote SCORM |
| Redelivery | Reentrega de uma tarefa Celery ao worker, quando o processo original morre antes de confirmar (ACK) o processamento |

---

## 20. Mapa de rastreabilidade — este caderno ↔ documentos-fonte

| Se precisar de... | Consulte |
|---|---|
| Texto literal/Gherkin completo de qualquer RF-/RNF-/US- do v1.0 | `01-caderno-de-requisitos_IA.pdf`, páginas 9–45 (documento canônico `PRD — Produto`, audiência `po`) |
| Versão formal emitida do v1.1 | `02-caderno-de-requisitos_IA-v1.1.pdf` |
| Justificativa detalhada de cada decisão v1.1 a v1.4 | [REQUISITOS-v1.1.md](../requisitos/REQUISITOS-v1.1.md) · [v1.2](../requisitos/REQUISITOS-v1.2.md) · [v1.3](../requisitos/REQUISITOS-v1.3.md) · [v1.4](../requisitos/REQUISITOS-v1.4.md) |
| Medições de tempo/custo/qualidade com evidência bruta | [RELATORIO-EXECUTIVO.md](RELATORIO-EXECUTIVO.md) |
| Achados de segurança/robustez com `arquivo:linha` | [AUDITORIA-TECNICA.md](../tecnico/AUDITORIA-TECNICA.md) |
| Prioridade e progresso técnico atualizado dia a dia | [BACKLOG.md](BACKLOG.md) |

---
Fim do documento — Caderno Definitivo v2.0 · 2026-07-27 · Confidencial
