# Requisitos — índice

**Vigente: [v3.5](REQUISITOS-v3.5.md)** (2026-08-12) — o MARC-1 medido com IA real: recall de 13,0% para 47,8% no mesmo material, com o system prompt byte a byte idêntico. A hipótese de atenção diluída ganhou força como causa parcial e perdeu como explicação completa — artigo, construção sintática e prefixação seguem em ZERO nas três revisões. Traz a baseline pós-MARC-1 e a lista dos 12 erros ainda perdidos.

Anterior: [v3.4](REQUISITOS-v3.4.md) (2026-08-06, fim da noite) — OpenAI entra como terceiro provedor da camada (Responses API, sem dependência nova), no papel de segunda opinião mensurável; a promoção a principal depende do gabarito. A navegação funcional fica como módulo separado, por decisão.

Cada arquivo aqui é um **adendo datado**, não uma reescrita do anterior. Eles registram
*por que* cada decisão foi tomada e o que foi medido na época — por isso não são
consolidados num arquivo só: o valor deles está justamente em serem imutáveis e datados,
como um registro de commits. Juntar tudo daria 3.000 linhas e apagaria a cronologia, que
é a parte útil quando alguém pergunta "por que isso é assim?".

**Para saber o estado ATUAL do sistema, leia o [CLAUDE.md](../../CLAUDE.md).** Estes
documentos dizem o que foi decidido em cada marco, não o que existe hoje.

| Versão | Data | Assunto |
|---|---|---|
| [v1.1](REQUISITOS-v1.1.md) | 2026-07-25 | Adendo consolidado sobre o caderno original (v1.0) |
| [v1.2](REQUISITOS-v1.2.md) | 2026-07-25 | Revisão visual: entidades e escopo |
| [v1.3](REQUISITOS-v1.3.md) | 2026-07-26 | Triagem por abas e política de aprovar antes de aplicar |
| [v1.4](REQUISITOS-v1.4.md) | 2026-07-27 | Aplicação de ajustes e pacote revisado (RF-035, RF-043) |
| [v1.5](REQUISITOS-v1.5.md) | 2026-07-28 | Limites de escopo: imagem, vídeo, UX e teste funcional |
| [v1.6](REQUISITOS-v1.6.md) | 2026-07-28 | Regras e critérios reais, fatia a fatia (P1.5) |
| [v1.7](REQUISITOS-v1.7.md) | 2026-07-28 | Cadastro de requisitos, padrão da casa, IA por tipo de revisão |
| [v1.8](REQUISITOS-v1.8.md) | 2026-07-29 | Camada de provedor de IA (RF-052) e teto de custo (P0.12) |
| [v1.9](REQUISITOS-v1.9.md) | 2026-07-30 | Cadastro administrativo (RF-002, P1.6) |
| [v2.0](REQUISITOS-v2.0.md) | 2026-08-01 | Entrega por fases; SRT; calibração de ruído; DOCX de tradução e link do Review 360 |
| [v2.1](REQUISITOS-v2.1.md) | 2026-08-01 | Recusa de fornecedor nunca vira 500; motivo da falha na tela; leitura de guia sai do SDK da Anthropic |
| [v2.2](REQUISITOS-v2.2.md) | 2026-08-02 | Cobertura declarada na tela; `tela_estimada` nula em 100% dos apontamentos; ocorrências colapsadas no DOCX; SEG-1/2/3/4, BD-1/2, OPS-1 |
| [v2.3](REQUISITOS-v2.3.md) | 2026-08-02 | Print da tela no relatório; análise visual medida (US$ 0,0077/tela); renderizador headless com escopo declarado; consumo de IA somava errado |
| [v2.4](REQUISITOS-v2.4.md) | 2026-08-03 | ROB-1 (o caminho inteiro sob teste, validado por mutação); o relatório de diretoria afirmava que Storyline não era atendido; lint de contagem sem data; `.env` não reproduzível; reprocessar não existe |
| [v2.5](REQUISITOS-v2.5.md) | 2026-08-03 (tarde) | MED-1 (o arnês que torna o gabarito barato) e por que a triagem não serve de gabarito; TST-2 (cobertura era 81%, não 41%); ROB-2 (ancoragem a 96,6%); OPS-6; três defeitos achados ao medir: XLSX que quebra com texto do cliente, material de 41/41 revisões apagado, capacidade negada em 4 lugares |
| [v2.6](REQUISITOS-v2.6.md) | 2026-08-04 (tarde) | P0.8 com navegador: teclado ponta a ponta, reflow em 320px e zoom 200% no Edge headless — 6 defeitos reais de WCAG AA corrigidos (o cabeçalho rolava de lado em todas as telas pós-login; o modal do print não levava, prendia nem devolvia o foco). N.3 (`/status` contradizendo a si mesmo) e N.4 (`progresso.py` de 52% para 98%) fechados. E três defeitos do próprio medidor, um deles um falso negativo |
| [v2.7](REQUISITOS-v2.7.md) | 2026-08-04 (fim do dia) | **SEG-5 executado (achado I.2, aberto desde 27/07): as duas chaves e o `SECRET_KEY` rotacionados — e, na pasta AO LADO da que o roteiro mandava apagar, um `API Key.txt` com a senha do AdminGlobal que AINDA autenticava. O T.5 estava subestimado. Varredura de 1.467 + 11.267 arquivos do OneDrive: nada deste sistema restou** |
| **[v2.8](REQUISITOS-v2.8.md)** | **2026-08-05** | **A ortografia ganha base verificável: ORT-1 (as grafias que o Acordo aboliu, determinística e auto-aplicável) e ORT-2 (dicionário VERO/hunspell como VETO — `suggest()` fora, porque devolve "Revivo" para "Revvo" e custou 32 min para 20 palavras). O VOLP não tem consulta automatizada legítima (403, sem API, sem base). VIS-1: o print do SCORM passa a existir (era descartado) e a análise visual cai 67% — o custo é por RESOLUÇÃO, não por tamanho de arquivo. ROB-6: o watchdog media duração e matava a revisão trabalhando. E a CI verificava 11 de 39 passos há 5 execuções** |
| **[v2.9](REQUISITOS-v2.9.md)** | **2026-08-05 (noite)** | **"Saí e voltei e perdi uma revisão" — e nada havia se perdido: #44 estava íntegra no banco (176 apontamentos, US$ 1,60, retenção até 04/09). O que não existia era o CAMINHO DE VOLTA — `GET /api/v1/revisoes` (RF-022) estava no backend desde o início e a tela nunca o chamava (família do FEAT-13). Mais dois defeitos no mesmo caminho: a inicialização por token salvo montava metade da tela, e a de resultados rolava de lado em 320 px por causa do nome de arquivo do cliente — escondido por uma semeadura com nome curto demais** |
| [v3.0](REQUISITOS-v3.0.md) | 2026-08-06 | A revisão supunha que todo material é o produto final, em português — e a #45 (storyboard PPTX) não é nenhum dos dois: 70 dos 239 apontamentos (29%) eram ruído. ORT-3: estrangeirismo escrito CERTO deixa de ser erro de ortografia, por dicionário en_US vendorizado (medido nos 4 materiais em disco: 48 falsas vetadas, ZERO erro real perdido; espanhol recusado por medição — `profesor` e `necesario` são espanhol perfeito e erro em pt-BR). E instrução interna de produção (`Nº Tela: … \| Nível:`, `DG, …`) sai ANTES da IA, com o descarte DECLARADO na cobertura. Nove mutações, três verdes — e as três eram falhas do meu próprio teste |
| [v3.1](REQUISITOS-v3.1.md) | 2026-08-06 (tarde) | "Alterei o provedor para anthropic e recebi esse erro" — `IA_TEXTO_PROVEDOR` trocado, `IA_TEXTO_MODELO` não: nome de modelo do Google mandado para a API da Anthropic, HTTP 404 nos 5 lotes da #47, zero token. MOD-1 recusa o cruzamento ANTES da chamada (assimétrico de propósito: modelo de nome desconhecido PASSA — lista de modelos válidos envelheceria e bloquearia modelo novo legítimo). OBS-1: a causa de cada lote perdido deixa de morrer no `logger.exception` — a mesma mensagem servia para "sem crédito", "modelo errado" e "lote grande demais". A mutação que passou verde revelou que o teste do consumidor não podia cobrir o produtor; e exigir a CAUSA no texto expôs um dublê que levantava `TypeError` havia três dias |
| [v3.2](REQUISITOS-v3.2.md) | 2026-08-06 (fim do dia) | "Posso configurar o modelo num admin na própria plataforma?" — CFG-1: provedor e modelo saem do `.env` para a tela de Cadastro, com pares INDEPENDENTES para texto, tela e guia, valendo para o sistema (não por cliente/projeto: modelo por projeto faria de cada revisão uma configuração diferente, e o gabarito P2.7 compara revisões). Passa a valer SEM reiniciar o worker, porque provedor e modelo já eram lidos a cada tarefa. Duas mutações passaram verdes e as duas ensinam: código defensivo que nenhum caminho de produção alcança (o endpoint sempre grava modelo preenchido) e grep de fonte confundido com trava de comportamento (a string sobrevivia nos outros blocos). Mais dois achados: a lista de exceções do lint de XSS autoriza por NOME DE VARIÁVEL, e o painel de Cadastro rola de lado em 320 px desde sempre (A11Y-1, declarado com número, não corrigido) |
| [v3.3](REQUISITOS-v3.3.md) | 2026-08-06 (noite) | Três revisões do MESMO curso, três ferramentas — e três perguntas diferentes. MARC-1: metade do nosso relatório (23 de 45 no Gemini, 22 de 43 no Claude) era identificador de código (`hud-player-name`, `stage-fg`) apontado como erro de ortografia; a origem é a EXTRAÇÃO, não a IA. Filtro com duas condições necessárias, e as duas tentativas mais simples ficaram registradas por terem sido medidas e falhado. 522 → 460 fragmentos, −14% de entrada, zero texto real perdido. Achado aberto: sete erros de concordância FORAM enviados à IA e não viraram apontamento (recall 2/11 e 1/11) — o system prompt NÃO foi tocado, para não misturar duas variáveis na mesma rodada. E o ChatGPT, que navegou o curso, achou quatro bloqueadores que nenhum leitor de arquivo acha |
| **[v3.5](REQUISITOS-v3.5.md)** | **2026-08-12** | **O MARC-1 medido com IA real, e a nova baseline. Comparação de UMA variável: o system prompt tem o mesmo sha256 nas quatro revisões e o único commit em `app/` posterior à #49 não toca o caminho de texto. Recall 13,0% -> 47,8% (gabarito) e 25,9% -> 55,6% (marcação humana); ruído de 53% para 20% dos apontamentos; entrada -15,7% de tokens e custo -6,6%. O que NÃO era esperado: o mesmo modelo, mesmo material e mesmo prompt concorda consigo mesmo em apenas 20% (Jaccard) quando o ruído sai — 19 lugares exclusivos contra 4, logo o MARC-1 não reduziu apenas ruído, mudou o que a IA acha. Precisão 79,4% total e 100% só da IA: os 7 falsos positivos são TODOS das camadas determinísticas (6 do ORT-2, 1 da integridade). Três famílias em ZERO nas três revisões (artigo 0/3, construção sintática 0/3, prefixação 0/1) isolam o limite de prompt. Corrige a ficha anterior: a latência É derivável, por `apontamentos.data_criacao`** |
| **[v3.4](REQUISITOS-v3.4.md)** | **2026-08-06 (fim da noite)** | **PROV-1: OpenAI como TERCEIRO provedor, via Responses API e sem dependência nova (`input` e não `messages`, `text.format` e não `response_format`, `output[]` percorrido e não `output[0]` — a API intercala raciocínio). Papel INICIAL: segunda opinião mensurável, não revisora principal; a promoção é POR TIPO DE ANÁLISE e depende do gabarito, porque sem número seria trocar de fornecedor por impressão. Modelo padrão é o INTERMEDIÁRIO de propósito: comparar contra Sonnet 5 e Gemini Flash exige faixa de preço parecida, senão a medição diz qual orçamento é maior. Recusa PDF em vez de fingir (formato não confirmado na doc). Diretriz registrada: a navegação funcional fica em módulo SEPARADO — custo de outra ordem, aprovação diferente e autoridade diferente (release × redação). E dois testes afirmavam o mundo com dois provedores, um deles usando `openai` como exemplo de inválido** |

## Onde está o resto

| Documento | Para quê |
|---|---|
| [CLAUDE.md](../../CLAUDE.md) | Estado atual do sistema — **comece por aqui** |
| [BACKLOG.md](../produto/BACKLOG.md) | O que falta, com esforço e origem de cada item |
| [AUDITORIA-TECNICA.md](../tecnico/AUDITORIA-TECNICA.md) | Achados de segurança e qualidade, por severidade |
| [CADERNO-DEFINITIVO.md](../produto/CADERNO-DEFINITIVO.md) | Caderno de requisitos original consolidado |
| [RELATORIO-EXECUTIVO.md](../produto/RELATORIO-EXECUTIVO.md) | Medições de 2026-07-26: tempo, custo, **qualidade** e cobertura por ferramenta |
| [RESUMO-E-CUSTOS.md](../produto/RESUMO-E-CUSTOS.md) | Visão de negócio e preços conferidos em 2026-07-30 (fonte do PDF) |
| [SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md](../tecnico/SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md) | Retenção de dados por fornecedor e estratégia multi-provedor |

`RELATORIO-EXECUTIVO` e `RESUMO-E-CUSTOS` se sobrepõem em custo e riscos, mas **não são
redundantes**: a medição de *qualidade da revisão* e de *cobertura por ferramenta de
autoria* mora no primeiro; os preços conferidos na fonte e o modelo de cobrança, no
segundo. Nenhum dos dois substitui o outro.
