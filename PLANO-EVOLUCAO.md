# Plano de Evolução — da nota 7,1 para um produto de produção

> Criado: 2026-08-02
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

| Dimensão | Hoje | Meta da semana | Alavanca principal |
|---|---|---|---|
| Segurança | 6,5 | 7,5+ | SEG-1 a SEG-4 (todos P) |
| Arquitetura | 8,0 | 8,0 (manter) | ARQ-1 se sobrar tempo |
| Robustez | 7,0 | 7,5+ | ROB-1 (E2E com dublê) |
| Banco | 7,0 | 7,5+ | BD-1 e BD-2 (ambos P) |
| Testes/CI | 6,5 | 7,5+ | TST-1 a TST-3 |
| Operacional | 6,0 | 7,0 | OPS-1 (teto de custo!) |
| Documentação | 8,5 | 8,5 (manter) | DOC-1 |

A nota só vale se **outra rodada de auditoria** (fim da semana, método da §13) a
confirmar — quem implementa não se auto-avalia.

---

## 1. Segurança (6,5 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| **SEG-1** | **Corrigir o XSS armazenado**: `esc()` nas 3 interpolações de `innerHTML` sem escape (`cliente_nome`/`projeto_nome` no seletor, `erro.message`) | A.1, A.5 | **P (1 linha cada)** | Cliente chamado `<img src=x onerror=alert(1)>` aparece como TEXTO no seletor de projeto; nenhum alert dispara |
| **SEG-2** | **Lint de `innerHTML` na CI**: script custo-zero que varre `index.html` e acusa interpolação `${...}` em `innerHTML`/`insertAdjacentHTML` sem `esc(`, com lista explícita de exceções seguras (ids numéricos, ternários de literal) | A.1 (a causa raiz: `esc()` existia e não foi usada) | P | CI fica vermelha se alguém escrever `${x.nome}` cru em `innerHTML`; as exceções atuais passam; o padrão do A.1 reintroduzido de propósito falha |
| **SEG-3** | **`testar_auth.py` na CI**: login certo/errado, usuário inativo, token expirado, token de assinatura errada, rate limit de login excedido (S.3), senha nunca em resposta | A.3 (`auth.py` 0%, `security.py` 5%) | P–M | ≥25 verificações, custo zero (TestClient + banco em memória); `auth.py` sai de 0% de cobertura |
| **SEG-4** | **Cabeçalhos de defesa**: `Content-Security-Policy` (sem `unsafe-inline` de script de terceiros — o JS é inline hoje, então começar com `default-src 'self'` + inline permitido e documentar o porquê), `X-Content-Type-Options`, `X-Frame-Options` | contenção do A.1 | P | Cabeçalhos presentes em toda resposta; `testar_rotas` confere |
| SEG-5 | **Rotação das chaves expostas no OneDrive** + mover segredos para cofre no deploy | I.2 (único "Alto" aberto desde julho) | M (decisão de infra) | Chave antiga da Anthropic revogada; `.env` de produção fora de pasta sincronizada; registrado onde o segredo mora |
| SEG-6 | HTTPS em deploy real | P0.3 | M–G (junto com OPS-4) | Tela servida só por TLS; cookie/token nunca em claro |

**Ordem:** SEG-1 é a primeira coisa da semana (é 1 linha por ponto e é o achado que
segura a nota). SEG-2 no mesmo dia, para o defeito não voltar. SEG-5/6 dependem de
decisão de infraestrutura — levantar com a diretoria **esta semana**, implementar
quando houver onde.

## 2. Arquitetura (8,0 → manter)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| ARQ-1 | **Fatiar `tasks.py` (2.836 linhas)**: extração por formato sai para `app/services/extracao/` (um módulo por formato: html, pptx, docx, srt, traducao), worker fica só com orquestração | §13.3 | M–G | As 763+ verificações passam sem alterar NENHUMA; nenhum teste travado por byte muda; `tasks.py` < 1.500 linhas |
| ARQ-2 | Unificar a regra de autorização duplicada | V.3 (aberto desde julho) | P | Uma função única; teste exige que tela e API respondam igual |
| ARQ-3 | `mypy` (ou pyright) em modo gradual na CI — começar por `app/services/ia.py` e `app/core/` | dívida nova | M | CI roda type-check nos módulos anotados; lista de módulos cresce por PR |

**Não fazer esta semana:** ARQ-1 inteiro. É o item mais arriscado do plano (mexe no
módulo que faz tudo) e a nota de arquitetura já é 8,0 — o retorno está nas outras
dimensões. Se sobrar tempo, extrair **um** formato (SRT, o mais isolado) como prova.

## 3. Robustez do pipeline (7,0 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| **ROB-1** | **E2E com dublê de IA na CI**: upload → worker (chamado em processo, sem Celery) → apontamentos → triagem → aplicação → pacote, com `ProvedorFalso`. É o `testar_fluxo.py` sem custo e sem infra | §13.3 ("o caminho ponta a ponta continua sem teste automatizado") | M | O fluxo inteiro roda na CI para PPTX **e** SRT; quebra se qualquer elo do pipeline quebrar; zero chamadas pagas |
| ROB-2 | **Cobertura de `ancoragem.py`** (30% → 70%+): CRLF, multibyte, âncora no primeiro/último byte, âncora duplicada, texto novo maior/menor que o original | A.4 (é o módulo que escreve no pacote do cliente) | P–M | `testar_aplicacao.py` ganha seção própria de âncora; casos de borda listados viram verificação |
| ROB-3 | Checkpoint/retomada por lote: revisão que caiu no lote 7 de 12 retoma do 7, não do 1 | seção 9 item 1 da auditoria (resíduo do W.1: janela de cobrança dupla) | M–G | Derrubar o worker no meio (teste com dublê) e religar não repete lote pago nem duplica apontamento |
| ROB-4 | Watchdog de detalhe: revisão sem atualização de `etapa_detalhe` por N minutos aparece na tela como "possivelmente travada" antes dos 45 min do abandono | O.2 (família) | P | Tela mostra o aviso; nenhum falso positivo em revisão de lote longo |

## 4. Banco de dados (7,0 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| **BD-1** | **Ligar `PRAGMA foreign_keys` em toda conexão SQLite** (event listener no engine) | A.2 (FKs decorativas em dev) | **P** | `PRAGMA foreign_keys` devolve 1 em conexão do app; teste insere FK órfã e o SQLite recusa; suíte inteira continua verde (se algo quebrar, era violação latente — corrigir o dado, não desligar o pragma) |
| BD-2 | Índices: composto `(usuario_id, status)` em revisões, `(revisao_id, status)` em apontamentos, e índice por `projeto_id` em `usuarios_projetos` | D.3, D.4 | P | Migração única; `EXPLAIN QUERY PLAN` das consultas do dashboard deixa de varrer tabela |
| BD-3 | Backup automatizado do banco: cópia diária com `PRAGMA integrity_check` + retenção de 7 dias (hoje o backup é manual, antes de migração) | I.6 | P | Script agendável + verificação; backup corrompido falha alto |
| BD-4 | Guia grava consumo de IA no banco (hoje só loga) | O.8 | P | Colunas de consumo no guia; painel de custos soma guias |

**Atenção no BD-1:** ligar FK num banco que viveu sem enforcement pode revelar órfãos
históricos. Rodar `PRAGMA foreign_key_check` ANTES, na cópia, e tratar o que aparecer.

## 5. Testes e CI (6,5 → 7,5+)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| **TST-1** | `testar_auth.py` (= SEG-3, contado uma vez) | A.3 | P–M | ver SEG-3 |
| **TST-2** | **Cobertura medida na CI**: o script de `settrace` da auditoria vira `scripts/medir_cobertura.py`, roda na CI e **falha se a cobertura de `app/` cair abaixo do piso** (começar em 40%, subir o piso conforme sobe a real) | §13.1 | P–M | Número impresso a cada push; regressão abaixo do piso fica vermelha; piso registrado no próprio script com data |
| TST-3 | E2E com dublê (= ROB-1, contado uma vez) | §13.3 | M | ver ROB-1 |
| TST-4 | Lint de `innerHTML` (= SEG-2) | A.1 | P | ver SEG-2 |
| TST-5 | Metas de módulo: `ancoragem.py` ≥70% (ROB-2), `auth.py` >0% (SEG-3), `upload.py` ≥40% (hoje 6% — o E2E do ROB-1 puxa isso de graça) | §13.1 | — | tabela de cobertura da CI confirma |

## 6. Operacional (6,0 → 7,0)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| **OPS-1** | **Religar o teto de custo**: preencher `IA_PRECOS_USD` com preço de tabela do `gemini-3.5-flash` (conferido na página oficial do Google na data, como foi feito para a Anthropic em 30/07) e definir `IA_TETO_USD_*` | O.6 — **hoje NÃO há teto nem estimativa: o sistema aceita upload ilimitado sem somar um centavo** | **P** | Painel de custos volta a mostrar US$; teto bloqueia em 100% com a mensagem do P0.12; preço registrado com data e fonte |
| OPS-2 | `verificar.bat` ganha checagem de worker DUPLICADO (dois workers na fila = a pegadinha das revisões #34/#36) | v2.1 §4.1 | P | Diagnóstico acusa >1 worker com PID e comando de cada um |
| OPS-3 | Rotação de log do worker + API (hoje o log cresce sem limite no terminal) | higiene | P | Log em arquivo com rotação; instrução no CLAUDE.md |
| OPS-4 | **Deploy de homologação**: uma máquina (ou container) fora do notebook, com HTTPS (SEG-6) e segredos fora de pasta sincronizada (SEG-5) | P0.3 + I.2 — os dois "Altos" de infra abertos desde julho | G (e decisão de negócio) | Sistema acessível por URL interna da Revvo; `.env` do notebook deixa de ser o de produção |
| OPS-5 | Migrar a chave do Gemini da conta pessoal para conta da empresa | dívida registrada no P7 do BACKLOG | P (quando a conta existir) | Chave nova em projeto da empresa, Tier 1 confirmado; pessoal revogada |

**OPS-1 é o item mais urgente do plano inteiro** depois do SEG-1: o sistema está
rodando com IA paga e **nenhum freio de custo ativo**.

## 7. Documentação (8,5 → manter)

| ID | Item | Origem | Esforço | Critério de aceite |
|---|---|---|---|---|
| DOC-1 | **Caça a afirmações que envelhecem**: varrer os `.md` por afirmações fixas sobre estado ("nunca rodou", "não existe", "X verificações") e trocar por consulta ou por afirmação datada ("em 2026-08-01 ainda não havia...") | §13.3 (duas afirmações viraram falsas em silêncio) | P | Toda afirmação de estado nos docs correntes tem data ou fonte consultável |
| DOC-2 | Contagem de verificações em UM lugar só (CLAUDE.md), demais documentos apontam para lá | as contagens divergiram 3 vezes nesta semana | P | `grep` por "verificações" fora do CLAUDE.md/CI só encontra referências, não números |
| DOC-3 | Guia de operação de 1 página para quem não é o responsável técnico: como subir, como ler a tela de falha, o que fazer em cada mensagem de erro nova | O.1–O.3 (as mensagens agora existem; falta o manual de resposta) | P | Uma pessoa de conteúdo resolve "sem crédito" e "worker parado" sem chamar o responsável |

## 8. Melhorias e novas features

Dimensão nova, a pedido. Separada em **destravar valor já construído** (barato,
o código existe) e **construir valor novo**.

### 8a. Destravar o que já existe

| ID | Item | O que destrava | Esforço | Observação |
|---|---|---|---|---|
| **FEAT-1** 💰 | **Ligar a análise visual num curso real** (`IA_VISUAL_ATIVA=1`, teto de 60 telas) e medir custo/qualidade no DOCX de 173 telas | A Fase 2 inteira — o código está pronto e **nunca rodou com IA real** | P (rodar) | Decisão de custo do responsável; medir US$/tela antes de liberar geral |
| **FEAT-2** 💰 | **Parecer andragógico em material real** e calibrar: as evidências citam ESTE curso ou saíram genéricas? | O prompt apertado de ontem nunca foi exercitado pago | P (rodar) | Se sair genérico, apertar critério a critério — o schema já obriga `evidencia` |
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

---

## Proposta de semana (2026-08-03 → 08-07)

O critério da ordem: **primeiro o que sangra** (XSS, teto de custo), depois o que
**impede regressão** (redes de teste), depois o que **destrava valor** (features).

| Dia | Bloco | Itens |
|---|---|---|
| **Seg** | Sangramentos + redes rápidas | SEG-1, SEG-2, OPS-1, BD-1, OPS-2 (todos P; dá para fechar o dia com a CI já protegendo tudo) |
| **Ter** | Portão de entrada + banco | SEG-3/TST-1, SEG-4, BD-2, BD-3 |
| **Qua** | O caminho inteiro sob teste | ROB-1/TST-3 (E2E com dublê — o item M mais valioso da semana), TST-2 (piso de cobertura) |
| **Qui** | Robustez fina + destravar Fase 2 | ROB-2, BD-4, FEAT-3; **com sua autorização de custo**: FEAT-1 e FEAT-2 💰 |
| **Sex** | Fechamento | DOC-1, DOC-2, DOC-3, ROB-4; **nova rodada de auditoria** (método da §13) para medir a semana; levar SEG-5/OPS-4 (infra) e FEAT-4 (Builder) para decisão da diretoria |

O que **não** cabe na semana e fica agendado: ARQ-1 (fatiar `tasks.py`), ROB-3
(checkpoint), OPS-4 (deploy), FEAT-9/10/11 (features G). Entram na régua da semana
seguinte conforme a decisão de infra.

## Regras que continuam valendo durante o plano

1. **Nenhuma chamada paga sem pedido explícito** — os itens 💰 são executados por você
   ou com seu "pode rodar" na conversa.
2. **Nada de commit/push sem pedido.**
3. Todo item fecha **com verificação na CI**, não com "testei na mão e funcionou" —
   a lição da semana foi exatamente essa, três vezes.
4. A nota nova só existe depois de **auditoria que não seja de quem implementou** ou,
   no mínimo, com o método medido e declarado da §13.
