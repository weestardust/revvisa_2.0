# Caderno de Requisitos — v1.1 (Adendo Consolidado)

> Projeto: IA para Revisão Linguística e de Qualidade de Pacotes SCORM
> Emissão: 2026-07-25 · Base: `01-caderno-de-requisitos_IA.pdf` (v1.0, 2026-05-27)
> Regra de leitura: para requisitos não mencionados aqui, prevalece o Caderno v1.0.
> Versão PDF: `../02-caderno-de-requisitos_IA-v1.1.pdf`

## 1. Sumário de alterações v1.0 → v1.1

| # | Tema | v1.0 | v1.1 |
|---|------|------|------|
| 1 | Upload | .zip até **10 GB** | .zip até **1 GB** (RF-005, RNF-001, RST-002) |
| 2 | Alteração do SCORM | Proibida; correção automática era Won't (RF-035/036) | Sistema **aplica ajustes e gera nova versão do pacote**; original preservado (RF-035 = Must) |
| 3 | Perfis | DI + Admin global | **DI, DG (Designer Gráfico), Equipe de Revisão** + Admin. DI = pontos de texto; DG = pontos gráficos |
| 4 | Regras por projeto | Regras de estilo por cliente/projeto | Mantido + **critérios de qualidade por projeto** que "ensinam" a IA (RF-041) |
| 5 | Escopo da revisão | Quality checks eram Should (RF-031–034) | **Revisão de qualidade completa como Must** + novas categorias (RF-042) |
| 6 | Decisões técnicas | Perguntas abertas | Claude API, SMTP corporativo, storage local no MVP, guias por DI/DG |

## 2. Requisitos alterados

- **RF-005 [ALTERADO]** — Upload .zip até **1 GB** com progresso; bloqueio acima do limite com mensagem clara; sem retomada de upload no MVP.
- **RF-015 [ALTERADO]** — Original preservado como referência imutável; ajustes aplicados **somente em cópia** (nova versão do pacote).
- **RF-035 [Won't → MUST]** — Aplicação de ajustes + geração de versão revisada (funde RF-035/036 da v1.0):
  - (a) aplicar correções automaticamente nos arquivos-fonte de uma cópia;
  - (b) gerar novo .zip SCORM funcional para download;
  - (c) rastreabilidade: cada alteração vinculada ao apontamento de origem (antes/depois);
  - (d) validar integridade do pacote gerado (estrutura, `imsmanifest.xml`, referências);
  - (e) permitir **regenerar** o pacote após rejeições do revisor.
  - **Política padrão (conservadora):** auto-aplicar apenas correções objetivas (ortografia, gramática, pontuação, regras determinísticas); sugestões subjetivas só na regeneração após aceite. Configurável por projeto.
- **RF-031–034 [Should → MUST]** — coerência, sintaxe/paralelismo, repetições, fluidez.
- **Geral** — onde a v1.0 diz "DI", ler "usuário revisor" (DI, DG ou Equipe de Revisão).

## 3. Requisitos novos

- **RF-040** — Perfis **DG** e **Equipe de Revisão** com o mesmo modelo de permissão por cliente/projeto. DI é dono padrão de guias de texto; DG, de guias gráficos.
- **RF-041** — **Critérios de revisão de qualidade por projeto**: instruções em texto livre, exemplos bom/ruim, tom, público-alvo, checklist, categorias ativas. Versionados, auditáveis, injetados na revisão com precedência: projeto/curso → cliente → guia da revisão → PT-BR geral → sugestão IA.
- **RF-042** — **Categorias de qualidade**: clareza; coesão/coerência entre telas; fluidez; tom/adequação ao público; consistência terminológica e de interface; qualidade instrucional (instruções acionáveis, feedbacks construtivos, títulos informativos); inclusividade/vieses. Ativáveis por projeto.
- **RF-043** — **Diff dos ajustes aplicados** no relatório e no XLSX: arquivo, localização, texto anterior/novo, apontamento e regra/critério de origem.
- **RNF-020** — 100% dos pacotes revisados gerados devem funcionar como o original (validado na amostra de aceite).

## 4. Fora de escopo (atualizado)

Integração LMS; OCR/áudio/vídeo; outros idiomas; workflow avançado de aprovação; Safari obrigatório; revisão **visual renderizada** (layout/imagens — candidata a fase 2).
~~Correção automática e novo pacote~~ → agora **dentro** do MVP.

## 5. Decisões técnicas (2026-07-25)

| Tema | Decisão |
|------|---------|
| IA | **Claude (Anthropic) via API**. API não usa dados de clientes para treinamento por padrão → atende RNF-007. Modelo/parâmetros a definir (triagem leve + revisão profunda). |
| Storage | **MVP: disco local criptografado** com limpeza automática (1 GB torna isso suficiente). Evolução: object storage S3-compatível (R2/B2/S3). |
| E-mail | **SMTP corporativo** via variáveis de ambiente; sem conteúdo sensível. |
| Guias de estilo | DI envia guias de texto; DG envia guias gráficos; Admin valida regras persistentes; DI/DG validam candidatas só para a revisão atual. |
| Pendências 8.1–8.5 | Posição conservadora: fila FIFO no limite de 3 simultâneas; exclusão definitiva p/ usuário (backup na retenção); XLSX aba única; códigos de erro por etapa. |

## 6. Impacto na base construída

1. `RoleUsuario`: adicionar `DG` e `EQUIPE_REVISAO` (modelo `UsuarioProjeto` já atende).
2. Upload: validar **1 GB** no endpoint e na UI.
3. `StatusRevisao`: adicionar `APLICANDO_AJUSTES`, `GERANDO_PACOTE` e estado de relatório parcial.
4. Novas entidades: `Apontamento` (status pendente/aceito/rejeitado/ignorado, severidade, categoria, localização, observações, agrupamento), `AjusteAplicado` (diff), `Relatorio` (expira em 30 dias), `VersaoSCORMGerada`, `RegraEstilo` + `GuiaEstilo`, `CriterioQualidade` (RF-041), `LogAuditoria` (180 dias).
5. Ciclo de vida: apagar original após sucesso; temp 24h em falha; job de limpeza de relatórios expirados.
6. Celery: fila com máx. 3 revisões simultâneas por usuário.

## 7. Riscos novos

| Risco | Mitigação |
|-------|-----------|
| Ajuste automático incorreto | Política conservadora padrão; diff rastreável; regeneração; original preservado |
| Quebra funcional do SCORM | Alterar só nós de texto/atributos de conteúdo (nunca código); validação pós-geração (RNF-020) |
| "Qualidade" subjetiva → apontamentos genéricos | RF-041 com exemplos; medir taxa de rejeição por categoria e calibrar |
| Custo de API | 1 GB limita exposição; lotes; cache de trechos idênticos; triagem com modelo leve |

## 8. Pendências abertas

1. Escopo do DG: só regras gráfico-textuais no MVP (assumido) ou revisão visual renderizada (fase 2)?
2. Política de auto-aplicação por projeto (padrão conservador assumido).
3. Seleção dos 5 SCORMs reais + gabarito (fazer cedo — guia o desenvolvimento).
4. Revisar meta de 12h de processamento (herdada da era 10 GB).
5. Texto formal da política de não-treinamento com evidência dos termos da API Anthropic.
