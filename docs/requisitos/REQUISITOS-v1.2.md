# Caderno de Requisitos — v1.2 (Adendo)

> Projeto: IA para Revisão Linguística e de Qualidade de Pacotes SCORM
> Emissão: 2026-07-25 · Base: `REQUISITOS-v1.1.md` (v1.1, 2026-07-25) → `01-caderno-de-requisitos_IA.pdf` (v1.0, 2026-05-27)
> Solicitante da alteração: Igor Magalhães (Revvo)
> Regra de leitura: para requisitos não mencionados aqui, prevalece a v1.1 e, na ausência, a v1.0.

## 1. Motivo desta versão

A v1.1 classificou a **revisão automática de aspectos visuais renderizados** (layout, imagens,
diagramação) como *fase 2, fora do MVP* — decisão registrada em três pontos: seção 3
("Ponto a definir"), seção 5.3 (Won't have) e pendência aberta #1.

Na validação do escopo do perfil **DG (Designer Gráfico)**, ficou definido que essa revisão é
**necessária no MVP**: o DG revisa aspectos visuais de fato, não apenas padrões gráficos
descritos em texto. Esta v1.2 registra formalmente a mudança, seu impacto e as novas
pendências que ela cria.

## 2. Sumário de alterações v1.1 → v1.2

| # | Tema | v1.1 | v1.2 |
|---|------|------|------|
| 1 | Escopo do DG | Apenas regras **gráfico-textuais** (padrões descritos em texto). Revisão visual = fase 2 | DG revisa **aspectos visuais renderizados**. Passa a integrar o MVP (RF-044 a RF-047) |
| 2 | Fora de escopo | "Revisão automática de aspectos visuais renderizados — candidata a fase 2" | **REMOVIDO** da lista Won't have |
| 3 | Pendência #1 | "Escopo definitivo do DG: gráfico-textual (assumido) ou visual (fase 2)?" | **RESOLVIDA**: visual renderizado, dentro do MVP |
| 4 | Pipeline | upload → extração → leitura → revisão IA → ajustes → pacote → relatório | Acrescenta **renderização das telas** e **revisão visual** |
| 5 | Apontamentos | Ancorados em arquivo/localização textual | Apontamento visual ancorado em **captura de tela + região** |

## 3. Requisitos alterados

- **RF-040 [ALTERADO]** — Perfis DG e Equipe de Revisão. O **DG atua em dois domínios**:
  (a) padrões gráfico-textuais (nomenclatura de elementos, textos de interface, consistência
  visual-textual) — verificáveis no pipeline de texto; e (b) **aspectos visuais renderizados**
  (RF-045). O modelo de permissão por cliente/projeto permanece inalterado.
- **RNF-001 [IMPACTADO]** — A meta de tempo de processamento passa a englobar renderização e
  análise de imagens. A revisão da meta (pendência #4 da v1.1) deve considerar as duas etapas.
- **Seção 5.3 (Fora de escopo) [ALTERADA]** — remover "Revisão automática de aspectos visuais
  renderizados". **Permanecem fora**: integração com LMS, OCR em imagens¹, transcrição/revisão
  de áudio e vídeo, idiomas além de PT-BR, workflow avançado de aprovação, Safari obrigatório.

> ¹ Ver pendência #3 desta versão: a fronteira entre "revisão visual" e "OCR em imagens"
> precisa de definição explícita.

## 4. Requisitos novos

- **RF-044 [NOVO] — Renderização das telas do pacote.** O sistema deve renderizar as telas
  navegáveis do SCORM em ambiente headless e capturar imagem de cada tela identificada.
  Requisitos derivados:
  - (a) **simulação de runtime SCORM** (stub da API do LMS: `LMSInitialize`, `LMSGetValue`,
    `LMSSetValue`, `LMSFinish`), sem a qual muitos pacotes não iniciam;
  - (b) **navegação automática** entre telas, tolerante a navegação bloqueada, quizzes,
    ramificações e mídia com duração mínima;
  - (c) **estabilização antes da captura** (fontes, imagens e animações concluídas);
  - (d) registro de **cobertura de captura** por revisão (telas capturadas / telas estimadas),
    exposto ao usuário quando a cobertura for parcial.
- **RF-045 [NOVO] — Revisão visual automatizada.** Análise das capturas por modelo de visão,
  cobrindo no mínimo: posicionamento e alinhamento de elementos de marca; sobreposição de
  texto e imagem; densidade de conteúdo na tela; deformação ou baixa qualidade de imagens;
  consistência tipográfica e cromática; contraste (apoio ao WCAG 2.1 AA).
  Cada categoria deve poder ser ativada/desativada por projeto, como no RF-041.
- **RF-046 [NOVO] — Guia visual de referência por cliente/projeto.** Extensão do RF-041 para o
  domínio gráfico: o DG cadastra padrões visuais (posição de logo, paleta, tipografia, margens,
  tolerâncias) e exemplos de tela conforme/não conforme. Versionado e auditável, com a mesma
  precedência (projeto/curso → cliente → guia da revisão → padrão geral → sugestão da IA).
- **RF-047 [NOVO] — Ancoragem visual do apontamento.** Todo apontamento visual deve referenciar
  a **captura da tela** e a **região** onde o problema ocorre (coordenadas), exibidas no
  relatório e no XLSX (referência da imagem).
- **RNF-021 [NOVO] — Cobertura de captura.** Meta mínima de telas navegáveis capturadas com
  sucesso na amostra de aceite. **Valor a definir** (proposta inicial: ≥ 90%); revisões com
  cobertura abaixo do mínimo devem ser sinalizadas como parciais, não como concluídas.

## 5. Fronteira explícita: revisão visual **não** gera ajuste automático

O RF-035 (aplicação automática de ajustes) **não se aplica** a apontamentos visuais.
Corrigir layout, posicionamento ou tipografia exige alterar CSS e estrutura — isto é
**código**, e a mitigação do risco "Quebra funcional do SCORM" (v1.1, seção 9) determina
alterar apenas nós de texto e atributos de conteúdo.

Portanto, e coerente com a decisão de 2026-07-25 sobre apontamentos em JavaScript:

| Origem do apontamento | Auto-aplicação | Comportamento |
|---|---|---|
| Texto em HTML (nó de texto / atributo de conteúdo), objetivo | Sim | Aplicado na cópia; aparece no diff (RF-043) |
| Texto em HTML, subjetivo | Não | Aguarda aceite do revisor |
| String em arquivo JavaScript | **Nunca** | Sempre report-only, mesmo se objetivo |
| **Apontamento visual (RF-045)** | **Nunca** | Sempre report-only |

## 6. Impacto na base de código

Referência: `app/db/models.py`, `app/api`, `app/worker`.

1. **`StatusRevisao`**: acrescentar `RENDERIZANDO` e `REVISANDO_VISUAL` ao pipeline
   (após `REVISANDO_IA`, antes de `APLICANDO_AJUSTES`).
2. **`Apontamento`**: campos de ancoragem visual (`escopo`, referência da captura,
   coordenadas). **Já implementados como nulos** na criação da entidade, para que a revisão
   visual entre sem migração de esquema.
3. **Nova entidade `CapturaTela`**: revisão, ordem, título/identificação da tela, caminho da
   imagem, resultado da estabilização, e vínculo 1:N com apontamentos visuais.
4. **Nova entidade `GuiaVisual`** (RF-046), irmã de `GuiaEstilo`/`CriterioQualidade`.
5. **Infraestrutura nova no worker**: navegador headless (Playwright ou equivalente) + stub de
   runtime SCORM. É a maior adição de infraestrutura do projeto — aumenta o tamanho da imagem
   de deploy e cria dependência de binários de navegador.
6. **Custo de IA**: cada captura consome tokens de imagem (ordem de milhares por tela). Um
   curso de 60 telas eleva o custo por revisão em cerca de uma ordem de grandeza frente ao
   pipeline de texto. Mitigações a avaliar: amostragem de telas, resolução reduzida, triagem
   por modelo mais leve antes da análise profunda.

## 7. Sequenciamento acordado

A revisão visual **está no escopo do MVP**, e será construída como **etapa dedicada, após o
fechamento do pipeline de texto** (persistência → aplicação de ajustes → relatório). Motivos:

- reaproveita integralmente apontamentos, relatório, permissões, regras e critérios;
- não bloqueia a entrega de valor do pipeline de texto, já funcional;
- o modelo de dados nasce preparado (item 6.2), evitando migração posterior.

## 8. Riscos novos

| Risco | Descrição | Mitigação |
|-------|-----------|-----------|
| Pacote não renderiza | Sem stub de LMS adequado, o curso trava no carregamento e nenhuma tela é capturada | Stub de runtime SCORM testado nas ferramentas de autoria dos 5 SCORMs de validação; cobertura reportada (RF-044d) |
| Navegação automática frágil | Ramificações, mídia obrigatória e quizzes impedem percorrer todas as telas | Timeout por tela, captura do que foi alcançado, marcação de revisão parcial (RNF-021) |
| Dependência de ferramenta de autoria | Storyline, Rise, Captivate e iSpring geram estruturas distintas | Amostra de validação com **ferramentas diferentes** (reforça a pendência #3 da v1.1) |
| Custo por revisão | Tokens de imagem elevam o custo por ordem de grandeza | Amostragem, resolução, triagem em duas etapas; medir antes de liberar |
| Falso positivo visual | "Tela poluída" e "desalinhado" são julgamentos sem resposta única | RF-046 com tolerâncias e exemplos; medir taxa de rejeição por categoria e calibrar |
| Divergência documental | Escopo maior que o registrado nos artefatos anteriores | Este adendo; atualizar matriz de rastreabilidade e critérios de aceite |

## 9. Pendências abertas após a v1.2

1. **Meta de cobertura de captura** (RNF-021): confirmar o mínimo (proposta ≥ 90%) e o que
   fazer quando não for atingido.
2. **Teto de custo por revisão** com análise visual habilitada, e se a análise visual é
   opt-in por projeto.
3. **Fronteira com OCR**: a análise de uma captura inevitavelmente lê o texto contido em
   imagens. Se um erro de português dentro de uma imagem for apontado, isso é revisão visual
   (dentro) ou OCR (fora)? Definir explicitamente.
4. **Tolerâncias visuais**: em que unidade e com que rigor os padrões do RF-046 são expressos
   (pixels, percentual da tela, comparação com tela de referência).
5. **Critérios de aceite do MVP**: acrescentar métrica para a revisão visual (as metas atuais
   de 80% de detecção e 95% de extração são textuais) — depende do gabarito visual.
6. Herdadas da v1.1: seleção dos 5 SCORMs e gabarito; revisão da meta de 12h; política de
   auto-aplicação por projeto; texto formal de não-treinamento.

---
Fim do documento — Caderno de Requisitos v1.2 · 2026-07-25 · Confidencial
