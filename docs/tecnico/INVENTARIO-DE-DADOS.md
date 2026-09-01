# Inventário do ciclo de vida dos dados

> Levantado em **2026-08-14** (Etapa 9). **Nada foi apagado, movido, rotacionado ou
> alterado** — o pedido era explícito, e esta rodada é só leitura.
> Verificações gratuitas rodadas antes: `verificar_env` (3), `testar_auth` (97),
> `testar_baixador` (37), `testar_banco` (30) — todas verdes.

## 1. Quadro geral

| Dado | Onde vive | Sensível | Quem acessa | Criptografia | Retenção | Exclusão | Backup |
|---|---|---|---|---|---|---|---|
| **Arquivo original** (`.zip`, `.docx`, `.pptx`, `.srt`) | `C:\revvo-dados\uploads` — **927 MB, 13 arquivos** | **sim** — curso do cliente | usuário do Windows; API e worker | **nenhuma** (disco não criptografado) | 30 dias por `data_expiracao` | `scripts/limpeza.py`, **manual** | ❌ nenhum |
| **Pasta extraída** | `tempfile.mkdtemp()` durante a revisão | sim | worker | nenhuma | vida da tarefa | `shutil.rmtree` no `finally` | ❌ |
| **Captura de tela** | `C:\revvo-dados\uploads\capturas_<id>` — 3 pastas | sim (imagem do curso) | rota autenticada | nenhuma | mesma do relatório | `limpeza.py`, manual | ❌ |
| **Relatório** (apontamentos) | SQLite, tabela `apontamentos` | **sim** — 1.677 trechos e 1.517 sugestões com texto do cliente | usuário autenticado do projeto | nenhuma | 30 dias | `limpeza.py`, manual | ✅ `backups/` (mesmo disco) |
| **Pacote revisado** | `caminho_pacote_revisado` | sim | quem baixa | nenhuma | mesma do relatório | `limpeza.py` | ❌ |
| **SQLite** | `scorm_review.db` — 2,0 MB | **sim** | processo local | nenhuma | permanente | — | ✅ 8 cópias em `backups/` |
| **PostgreSQL (futuro)** | não existe | — | — | — | — | — | — |
| **Backups do banco** | `backups/*.db.bak-*` — **8 cópias**, de 30/07 a 06/08 | **sim** | quem tem acesso ao disco | nenhuma | **indefinida** | manual | ❌ **mesmo disco do original** |
| **`.env`** | raiz do projeto | **crítico** | processo local | nenhuma | permanente | — | ⚠️ 6 cópias (ver §2) |
| **Cópias de `.env`** | `backups/.env.bak-*` — **6** | **crítico** | idem | nenhuma | indefinida | manual | — |
| **Logs** | **só no terminal** (OPS-3 aberto) | podem conter nome de arquivo do cliente | quem olha a janela | — | some ao fechar | — | ❌ |
| **Redis** | `localhost:6379` | baixa — detalhe de progresso e batida do worker | worker e API | nenhuma | TTL curto | expira sozinho | ❌ |
| **Mensagens Celery** | Redis | id da revisão | worker | nenhuma | vida da fila | consumida | ❌ |
| **Prompts** | montados em memória a cada chamada | contêm regras do cliente | worker | TLS até o provedor | não persistem | — | — |
| **Respostas dos provedores** | persistidas como `apontamentos` e `parecer_json` | **sim** | usuário do projeto | nenhuma | 30 dias | `limpeza.py` | ✅ via banco |
| **Guias de estilo (PDF)** | `AppData\Local\Temp\guias_estilo` — **os 2 registros apontam para arquivos que não existem mais** | **sim** — documento do cliente | admin | nenhuma | nenhuma declarada | o Windows apagou sozinho | ❌ |

**Envio a terceiros:** o texto extraído do curso é enviado à **Anthropic** (hoje), e o
sistema sabe falar com **Gemini** e **OpenAI**. Cada revisão congela `ia_provedor` e
`ia_modelo`, e desde 12/08 também `prompt_versao` — então *"para quem foi este material"* é
uma pergunta respondível por revisão, o que é raro e vale registrar. A política de dados de
cada fornecedor está em `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`.

**Auditoria:** `logs_auditoria` registra upload, triagem, edição, aplicação, login e
cadastro — 201 eventos. Não registra leitura de relatório nem download.

**Correção de 2026-09-01 (P0.4): a trilha deixou de COPIAR conteúdo do curso.** Até essa
data o registro de edição humana gravava, no campo `detalhe`, até 120 caracteres da
sugestão da IA **e** 120 do texto que o revisor escreveu. Isso é conteúdo do curso do
cliente numa tabela com retenção de **180 dias** (RNF-012), enquanto a revisão que o
originou expira em **24 h** em produção — o material sobrevivia ao próprio material. E,
como `auditoria.registrar` espelha o `detalhe` no log da aplicação, o mesmo trecho saía por
um segundo caminho, esse sem retenção nenhuma.

O registro novo guarda **identidade e metadado**, e nada de texto: revisão, apontamento,
usuário, ação, status anterior e posterior, indicador de edição, **tamanho** dos dois
textos, data e correlação. A pergunta da auditoria continua respondível — *quem alterou o
quê, quando e em qual apontamento* —, com o "o quê" identificado pelo apontamento; o
conteúdo (`sugestao_original` e `sugestao`) mora na linha dele e expira junto com a
revisão.

Guardar **tamanho e não hash** é decisão: hash de frase curta é reversível por força bruta,
e seria conteúdo disfarçado de metadado.

**Registros históricos não foram alterados nem apagados** — a correção vale para os
registros novos. Os antigos continuam com o texto e seguem a retenção de 180 dias; apagá-los
é decisão do responsável, com o efeito colateral de mexer numa trilha de auditoria.

**Fica declarado o que a trilha ainda copia, e por quê:** o **nome do arquivo enviado**
(`upload`), o **nome do cliente e do projeto** e o **termo de uma regra** (cadastro). São o
*objeto* da ação auditada, não conteúdo do curso — remover isso destruiria a finalidade da
trilha. O nome do arquivo é o caso mais próximo da fronteira, e está registrado aqui em vez
de omitido.

## 2. Prioridade 1 — segredos válidos em cópia

Comparação por hash (valores nunca impressos), `backups/` contra o `.env` vigente:

| Cópia | Contém segredo **ainda válido** |
|---|---|
| `.env.bak-antes-openai-20260814` | **ANTHROPIC_API_KEY, GEMINI_API_KEY e SECRET_KEY — os três atuais** |
| `.env.bak-antes-anthropic-20260804-175924` | **SECRET_KEY atual** |
| `.env.bak-20260802-085030` | só versões antigas |
| `.env.bak-antes-gemini` | só versões antigas |
| `.env.bak-antes-rotacao-20260804-175011` | só versões antigas (as revogadas no SEG-5) |
| `.env.bak-antes-tempdir-20260804-172033` | só versões antigas |

**O `SECRET_KEY` é o mais grave dos três**, e por um motivo já documentado no
[ROTEIRO-SEG-5](ROTEIRO-SEG-5.md): com ele se **forja token de AdminGlobal sem senha e sem
log** — o acesso fica indistinguível de um login legítimo. Chave de IA vazada custa dinheiro;
`SECRET_KEY` vazado custa o controle de acesso.

**A cópia mais perigosa foi criada hoje, por mim**, ao fazer backup do `.env` antes de
acrescentar a linha da OpenAI. O procedimento é correto — não se edita arquivo de
configuração sem cópia — e o efeito colateral também é real: **toda vez que se protege o
`.env` de um erro de edição, cria-se uma segunda cópia do segredo em texto puro.**

As duas coisas são verdadeiras ao mesmo tempo, e a saída não é parar de fazer backup: é o
backup não conter o segredo (§5, item 1).

## 3. Prioridade 2 — o resto, por gravidade

**a) Banco e backups no mesmo disco.** 8 cópias do `.db` convivem com o original em
`C:\Users\igor_\Documents\Dev\...`. Qualquer evento que atinja o disco — falha física,
ransomware, formatação — leva os dois. É o retrato mais fiel do risco atual: **não existe
nenhuma cópia dos dados fora desta máquina.**

**b) Retenção prometida ≠ retenção executada.** A promessa é 30 dias; o executor é
`scripts/limpeza.py`, **manual**. Hoje: 40 revisões com prazo (25/08 a 11/09) e **14 sem
prazo — todas com status `Falha`**. Duas delas (#47 e #48) mantêm **45 MB cada** em disco e,
sem `data_expiracao`, **nunca vencem pela regra de 30 dias**. O `limpeza.py` tem regra
própria de 24 h para falhas, e ela também só roda se alguém chamar.

**c) Guias de estilo em pasta temporária do sistema — OPS-7 tem uma segunda metade.** O
`SCORM_TEMP_DIR` foi movido para `C:\revvo-dados` em 04/08, mas `GUIAS_DIR` continuou em
`tempfile.gettempdir()` ([admin.py:1433](../../app/api/routers/admin.py#L1433)). Os **dois
guias registrados apontam para arquivos que o Windows já apagou** — o banco afirma um
caminho que não existe. Efeito: reprocessar a extração de regras daquele guia falha, e o PDF
do cliente sumiu sem evento de exclusão.

**d) Logs sem arquivo.** Não há `.log` em lugar nenhum: o log vive no terminal e some quando
a janela fecha. Isso protege por acidente (nada de cliente fica gravado) e custa
diagnóstico — fechou a janela, perdeu o histórico da falha. É o OPS-3, aberto desde 03/08. A
Etapa 12 (observabilidade) depende de resolver isto **sem** passar a gravar conteúdo de
cliente.

**e) Pasta antiga sincronizada.** Removida em 04/08 (312,9 MB) e **conferida agora: não
existe mais**. O resíduo declarado na época era a lixeira do OneDrive, com expiração até
~03/09 — e o que resta lá é dado de cliente, não credencial: as chaves daquela época foram
revogadas.

**f) Disco sem criptografia em repouso.** Curso de cliente, banco, backups e `.env` estão
em texto claro num SSD sem BitLocker. É a RNF-006, e hoje o controle é físico: quem tem a
máquina tem os dados.

## 4. Divergências entre política e comportamento

| Política declarada | Comportamento real |
|---|---|
| "retenção de 30 dias" | executa só quando alguém roda `limpeza.py` à mão |
| "material do cliente fora da pasta temporária do SO" (OPS-7) | vale para uploads; **guias de estilo continuam na temp** |
| revisões têm prazo | 14 não têm — todas `Falha`, duas com 45 MB em disco |
| backup do banco existe | existe **no mesmo disco**, sem cópia externa e sem teste de restauração |
| segredo só no `.env` | há 6 cópias, 2 com segredo válido |
| guia de estilo é documento do cliente | some sozinho, sem registro de exclusão |

## 5. Plano proposto — nada executado

Ordem por risco, e cada item precisa da sua aprovação explícita:

| # | Ação | Por quê | Risco de fazer | Esforço |
|---|---|---|---|---|
| 1 | **Backup de `.env` deixa de conter segredo**: passar a gravar só as chaves não sensíveis, ou cifrar a cópia com DPAPI | corta o problema na origem em vez de ficar apagando cópia | baixo | P |
| 2 | **Apagar as 4 cópias de `.env` com segredos só antigos** e decidir o destino das 2 com segredo válido | reduz de 6 para o mínimo | **destrutivo — exige seu OK** | P |
| 3 | **Mover `GUIAS_DIR` para fora da temp do SO** (fecha a outra metade do OPS-7) | hoje o PDF do cliente some sozinho e o banco aponta para o vazio | baixo | P |
| 4 | **Agendar `limpeza.py` e `backup.py`** (Agendador de Tarefas do Windows) | transforma retenção prometida em retenção executada | médio: limpeza é destrutiva — rodar primeiro em modo relatório | P–M |
| 5 | **Cópia do banco fora desta máquina** | hoje não existe nenhuma | baixo | P (decidir onde) |
| 6 | **Testar restauração** de um backup numa cópia | backup nunca restaurado é backup não verificado | baixo | P |
| 7 | **Dar `data_expiracao` às revisões `Falha`**, ou apagar o material delas pela regra de 24 h | 90 MB presos sem prazo | baixo | P |
| 8 | **BitLocker no disco** | criptografia em repouso (RNF-006) | médio — exige guardar a chave de recuperação | M |

**Nada disso foi feito.** Os itens 2, 4 e 7 apagam dados e não serão executados sem
autorização item a item.

## 6. Separação por criticidade

| Nível | O que é | Regra |
|---|---|---|
| **Crítico** | `SECRET_KEY`, chaves de IA | nunca em cópia, nunca em pasta sincronizada, rotação testada |
| **Confidencial** | curso do cliente, guias, capturas, trechos e sugestões no banco | retenção executada, disco criptografado, sem envio além dos provedores declarados |
| **Interno** | contagem de tokens, custo, status, auditoria | pode ficar em log e painel |
| **Público** | código, documentação, fixtures de teste | versionado no Git |

A regra que falta ser escrita em código é a da primeira linha: **hoje nada impede que um
segredo entre numa cópia**, e foi assim que 6 delas nasceram.
