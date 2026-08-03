# Requisitos — adendo v2.4

> Data: 2026-08-03
> Anterior: [v2.3](REQUISITOS-v2.3.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Registra a rodada de 2026-08-03: a leitura completa dos documentos que virou estratégia de
semana, **a afirmação falsa encontrada no documento de apresentação à diretoria**, o lint
que impede a próxima, o **teste do caminho inteiro** (ROB-1) e a lição de que E2E verde não
é evidência de nada — mais três achados novos e as respostas registradas para duas
perguntas de infraestrutura que estavam vivas só na conversa.

---

## 1. O tema da rodada: o documento envelheceu para o lado otimista

A v2.2 e a v2.3 tratam da mesma família de defeito vista de dentro do sistema: *ausência de
achado não é aprovação*. Esta rodada encontrou a versão externa dela, e mais perigosa
porque não tem log nenhum: **o documento afirma o passado sem consultá-lo.**

### 1.1 O achado

`docs/produto/RELATORIO-EXECUTIVO.md` §5.2 — seção intitulada *"principal risco de escopo
do projeto"*, num documento cujo propósito declarado é apresentar à diretoria — dizia:

> "Enquanto isso não for feito, o sistema atende cursos feitos sob medida e ferramentas
> próprias, mas **não atende clientes que usam Storyline**."

| O que a frase afirmava | O que era verdade em 2026-08-03 |
|---|---|
| Storyline não é atendido | É a origem **melhor coberta**: dois caminhos de entrada |
| P2.1/P2.2 pendentes, esforço médio | Concluídos em **2026-07-26**, no mesmo dia da medição que gerou a frase |
| Storyline extrai 25 fragmentos, 28% elegíveis | **222 fragmentos, 92% elegíveis** pelo pacote publicado; **864 fragmentos + 173 prints** pelo export de tradução |
| É o principal risco de escopo | É o **único formato com revisão de tela**, a capacidade nova da Fase 2 |

A frase sobreviveu **sete dias**. Se a apresentação tivesse acontecido nesta semana, ela
teria declarado como maior risco justamente a capacidade que virou o produto da Fase 2 — e
ninguém na sala teria como saber.

### 1.2 As outras seis, da mesma família

| Onde | O que dizia | O que é |
|---|---|---|
| RELATORIO §6.1 | Alembic, WCAG e teto de custo ⏳ pendentes | os três fechados (27/07, 26/07 parcial, 02/08) |
| RELATORIO §6.3 | "implementar leitura de JSON" a fazer | feito em 26/07 |
| RELATORIO §7 | Storyline, legendas e teto de custo como decisões pendentes de negócio | as três decididas — agora saem da lista **com o registro de como foram resolvidas** |
| CADERNO §4 | **RF-044 a RF-047 "não iniciado"** | os quatro andaram; **RF-045 rodou com IA real** |
| CADERNO §4 | RF-050 "não iniciado" | feito em 30/07 |
| RESUMO-E-CUSTOS | "teto desligado", "Gemini não testado com dado real" | teto ligado em 02/08; Gemini em uso desde 01/08 |

`.html` e `.pdf` do RESUMO foram regerados (`gerar-pdf.bat`), senão a correção existiria só
na versão que ninguém abre.

### 1.3 Decisão: corrigir com data, não apagar

Nenhuma medição foi removida. A §5.2 continua no documento, com a data da medição no
cabeçalho da tabela e a coluna "Situação **naquela data**", e a conclusão nova vive numa
**§5.2b** própria. Apagar a medição de 26/07 destruiria a base de comparação de tudo que
veio depois; deixá-la sem data mantinha a mentira. O que muda é que **afirmação de estado
sem data passou a ser tratada como defeito**, não como estilo.

---

## 2. A contagem virou verificação, não acordo (DOC-2)

As contagens de verificações divergiram quatro vezes numa semana. Em 2026-08-03 os rótulos
dos passos da CI estavam errados em **quatro passos ao mesmo tempo**:

| Passo | Rótulo dizia | Era |
|---|---|---|
| `testar_rotas` | 38 | **40** |
| `testar_custos` | 54 | **58** |
| `testar_cobertura` | 38 | **40** |
| `testar_renderizador` | 17 | **29** |

### 2.1 A regra

`scripts/verificar_docs.py` passou a recusar **contagem de verificação sem data** nos
documentos vivos. Um número só pode aparecer se estiver ao lado de uma **data ISO** ou
apontando para o `CLAUDE.md`, que é a fonte única.

**Os adendos datados de `docs/requisitos/` ficam de fora de propósito:** o número deles já
é datado pelo cabeçalho do arquivo, e reescrever histórico para satisfazer um lint seria o
inverso do que o lint quer.

### 2.2 O autoteste achou a segunda forma de afirmar contagem

A regra se autotesta com 7 casos antes de varrer — mesma disciplina do
`verificar_html_seguro`. E o autoteste **reprovou a primeira versão da regra**: as tabelas
não escrevem só "38 verificações", escrevem `` `testar_rotas.py` (38) `` — número **sem a
palavra ao lado**.

Um lint que procurasse apenas a primeira forma passaria verde **exatamente sobre a tabela
que mais divergiu**. É a mesma lição do lint de XSS que varria 68% do JavaScript: a parte
não coberta é sempre a que importa.

### 2.3 Os rótulos da CI perderam o número

Não foram corrigidos: foram **removidos**. Cada script imprime a própria contagem no fim da
execução, que é sempre a verdadeira — mesma decisão do quadro de cobertura da tela
(*derivar, não gravar*). Rótulo escrito à mão é um segundo lugar para envelhecer.

**O lint pegou a primeira infração no mesmo dia, numa linha escrita por quem o escreveu:**
"68 verificações" datado como "03/08" em vez de `2026-08-03`.

---

## 3. USO-13 — o que "renderizar a tela" destrava de verdade

A v1.5 registrou que cinco perguntas de negócio dependiam do mesmo pré-requisito
(renderizar em navegador headless). Isso foi repetido no `CADERNO-DEFINITIVO.md` e no
`BACKLOG.md`. Com o P3.1 construído em 2026-08-02, a diferença apareceu:

| Pergunta | Captura de tela resolve? |
|---|---|
| O texto combina com a imagem da tela? | ✅ **Sim** — é o que a análise visual faz hoje |
| A UX está adequada? | 🟡 **Em parte** — hierarquia, contraste e poluição da tela parada; não fluxo, resposta ao clique ou tempo de carregamento |
| O botão funciona? | ❌ **Não** — interação |
| O vídeo dá play? | ❌ **Não** — interação |
| O modal abre? | ❌ **Não** — interação |

**Fotografar uma tela não é usar o curso.** As três últimas são o **P6.4** — a decisão de
produto sobre entrar em QA funcional automatizado, que muda a proposta de valor e **não foi
tomada**. Corrigido nos dois documentos antes de virarem material de apresentação.

---

## 4. ROB-1 — o caminho inteiro passou a ter rede

`scripts/testar_e2e.py`, **68 verificações**, na CI, custo zero:

    upload (HTTP) -> worker em processo -> apontamentos -> triagem (HTTP)
                  -> aplicacao -> download -> conferencia byte a byte

Em **PPTX, DOCX e SRT**. Sem Celery, sem Redis, sem rede.

### 4.1 Por que faltava, e o que isso custava

Havia **1.020 verificações e nenhuma que atravessasse o pipeline**. Cada elo era provado
sozinho — `testar_aplicacao` grava no pacote com sessão falsa, `testar_ia` monta a
requisição sem worker, `testar_admin` cadastra sem revisar, `testar_rotas` chama rota sem
pipeline. **O encaixe não era provado por ninguém**, e é exatamente onde viviam os dois
defeitos silenciosos da v2.2: ocorrências colapsadas no DOCX e `tela_estimada` nula em 812
de 812 linhas.

O único teste que ligava tudo (`testar_fluxo`) **cobra da conta de IA** e por isso nunca
entrou na CI. Consequência: o caminho que o usuário percorre de verdade era o **menos
verificado** do sistema.

### 4.2 Decisões de desenho, e o motivo de cada uma

**A dublê responde a partir do lote que RECEBEU.** Ela procura o defeito plantado entre os
fragmentos que o worker extraiu de verdade e copia o `trecho_original` exato. Uma dublê que
inventasse o trecho **testaria a si mesma**: a ancoragem passaria a receber texto que não
existe no arquivo, e o teste ficaria verde com um pipeline que não localiza nada.

**Banco em arquivo temporário, não em memória.** O worker abre a própria sessão por
`SessionLocal()`; com SQLite em memória as duas sessões teriam de compartilhar uma conexão e
as transações se atropelariam. Com arquivo, API e worker se enxergam **por commit**, como em
produção — e o `PRAGMA foreign_keys` do BD-1 vale, então FK violada quebra o teste.

**O ambiente é fixado antes de importar `app`.** Metade da configuração é lida no import
(`SCORM_TEMP_DIR`, `IA_TAMANHO_LOTE`, `IA_VISUAL_ATIVA`, `IA_PRECOS_USD`). E fixar é
obrigatório, não conveniência: o `.env` da máquina de quem programa tem provedor Gemini,
tabela de preços e teto de custo; a CI não tem nada disso. **Teste que afirma o ambiente de
quem roda fica vermelho num dos dois lugares** — a armadilha do `testar_parecer`.

**Celery fora do caminho.** O `.delay()` das duas tarefas é trocado por um dublê que chama
`.apply()`: execução síncrona, em processo, sem broker. O `EagerResult` é guardado para
imprimir o traceback real quando um elo quebra — sem isso o sintoma seria "status = Falha"
sem causa, que é o diagnóstico que a v2.1 passou dois dias perseguindo.

**Lote de 2 textos.** Força vários lotes, exercitando o lote 1 isolado (que grava o cache do
prompt) e os demais em paralelo. Lote único esconderia metade da orquestração.

**Tabela de preços conhecida** (US$ 10/20 por milhão, modelo fictício): a aritmética do
P0.12 é conferida **dentro do pipeline real**, incluindo a soma dos tokens de todos os lotes
— o defeito USO-10, em que só a última etapa ficava gravada.

### 4.3 A lição: E2E verde não é evidência de nada

O critério de aceite do ROB-1 era *"quebra se qualquer elo do pipeline quebrar"*. Isso não
se verifica lendo o teste — se verifica **quebrando o código**:

| Mutação | O que o teste acusou |
|---|---|
| chave da reexpansão volta a `(arquivo, elemento)` — o defeito de 2026-08-02 | **4 falhas** |
| a fala do `.srt` passa a começar NA linha de tempo | **1 falha** |
| `lotes_perdidos == total` deixa de virar Falha | **3 falhas** |
| `tela_rotulo` volta a devolver `None` | **1 falha** |

**A primeira mutação passou verde na primeira tentativa.** Com só PPTX e SRT — o escopo que
o plano pedia —, o E2E percorria o caminho inteiro e **não enxergava** a regressão mais
silenciosa que este projeto já encontrou. A causa: no PPTX o `arquivo` varia por slide
(`slide1.xml`, `slide2.xml`), então a chave antiga ainda distinguia as ocorrências. O defeito
só existe onde `arquivo` **e** `elemento` são constantes — que é o **DOCX**
(`word/document.xml` + `paragrafo`).

Daí o terceiro fixture, com o mesmo texto em três parágrafos: 1 apontamento da IA → 3 linhas
→ 3 correções no arquivo entregue.

> **A regra que fica:** E2E que só exercita o formato mais fácil dá o mesmo verde de um que
> exercita o pior, e custa a mesma confiança. **Cobertura de caminho não é cobertura de
> condição.**

É a quinta vez que este projeto encontra a mesma família — `NameError` sem teste, rota 500
sem chamada, JavaScript sem parser, verificador sem autoverificação, e agora **teste de
caminho sem a condição que o defeito exige**.

### 4.4 Um defeito nosso apareceu na primeira execução, do lado certo

O fixture escrevia `<p:presentation/>` sem declarar o namespace `p:`, e a validação
pós-edição do `pacote.py` **recusou a entrega inteira** com *"unbound prefix"* — sobre um
arquivo que ela nem havia alterado. Barreira de validação funcionando exatamente como
projetada, encontrada por acidente.

### 4.5 O que o ROB-1 NÃO fecha

O achado **T.2** ganhou nota datada na auditoria. O resíduo agora é preciso: **a fila do
Celery, o Redis e a qualidade da revisão**. O `testar_e2e` prova a mecânica do caminho;
`testar_fluxo` continua sendo o único que exercita infraestrutura real e IA real, e continua
fora da CI por custo.

O parágrafo original do T.2 dizia que fechar isso exigiria *"um dublê da API da Anthropic
(gravar/reproduzir respostas)"*. **Superestimava:** responder a partir do lote recebido é
suficiente e mais robusto, porque não envelhece junto com o formato da API.

---

## 5. Três achados novos

### 5.1 O `.env` não é reproduzível a partir do repositório (OPS-6)

| Direção | Quantidade | Efeito |
|---|---|---|
| No `.env.example` e **não** no `.env` | 12 variáveis | o sistema roda nos defaults do código, e um default novo divergiria em silêncio do que o time acha que está configurado |
| No `.env` e **não** no `.env.example` | **3 variáveis** | `IA_VISUAL_ATIVA`, `IA_PARECER_ATIVO`, `IA_VISUAL_MAX_TELAS=200` |

A segunda direção é o achado novo, e é a que morde no deploy: **um `.env` feito a partir do
exemplo nasce com teto de 60 telas** (padrão do código, `tasks.py`), abaixo das 67 do curso
medido — e sem que a pessoa saiba que essas chaves existem. Ou seja: **a máquina onde a Fase
2 foi medida não é reproduzível a partir do repositório.**

### 5.2 Reprocessar não existe (FEAT-13)

`AcaoAuditoria.REVISAO_REPROCESSAR` está no enum desde 2026-07-27 **sem um único chamador**
(resíduo do achado W.5). Hoje "revisar de novo" é subir o arquivo outra vez, o que produz
**duas revisões separadas, sem união**.

Importa porque é o mecanismo que falta para a mitigação que o próprio relatório executivo
recomenda desde 26/07: uma execução encontra ~55% do que três encontram, e a união já é
automática por conteúdo. **A decisão de "execução dupla" não tem como ser executada nem
depois de tomada.**

### 5.3 A janela barata do SEG-5 é agora

A parte do I.2 que depende de infraestrutura é o **cofre**. A **rotação** não depende de
nada — e neste momento é gratuita em risco operacional, por uma coincidência que não vai
durar: o sistema roda no Gemini desde 01/08 e a conta da Anthropic está sem crédito, então
**a chave da Anthropic não está no caminho crítico de nada**.

E o outro lado do achado é mais concreto que "sem cofre": **a pasta antiga no OneDrive
continua existindo**, com uma cópia do `.env` de quando o projeto morava lá. Enquanto ela
existir, a chave de IA e o `SECRET_KEY` seguem replicados por um serviço de nuvem, em texto
puro, com rotação nunca testada.

---

## 6. Duas perguntas de infraestrutura, respondidas por escrito

Estavam vivas só na conversa. Viraram §6c e §6d do
[PLANO-EVOLUCAO.md](../tecnico/PLANO-EVOLUCAO.md).

### 6.1 Onde o sistema vai morar

**Decisão registrada do responsável: por ora a máquina dele; servidor e banco depois, se
necessário.** Isso muda o plano de um jeito útil — a **Etapa 0 não depende de servidor
nenhum** e fecha metade dos dois achados de infraestrutura abertos desde julho: apagar a
pasta do OneDrive, rotacionar as chaves e o `SECRET_KEY` (que **desloga todo mundo**, então
é hora escolhida), sair do `.env` em texto puro para o cofre do Windows, OPS-6, backup
automatizado e rotação de log.

**HTTPS fica fora da Etapa 0 de propósito:** em `127.0.0.1` o tráfego não sai da máquina, e
certificado autoassinado em `localhost` treina as pessoas a clicar em "avançar mesmo assim"
— o hábito exato que o TLS existe para não criar. **Regra registrada:** no minuto em que a
URL deixar de ser `127.0.0.1`, TLS passa a ser obrigatório, sem exceção de "é só interno".

A Etapa 1 tem quatro perguntas de negócio, cada uma mudando o tamanho do trabalho — e uma
delas com resposta técnica exata: **o limite do SQLite é escritor concorrente, não volume de
dados**; mais de ~2 pessoas revisando ao mesmo tempo é Postgres, cujo caminho já está no
`.env.example` e cujas migrações já rodam nos dois.

### 6.2 Execução dupla — o que exatamente falta definir

São quatro definições, e as duas primeiras dependem do gabarito:

1. **A segunda passada acha erro ou ruído?** Está medido que os achados *graves* aparecem
   nas três execuções — a variação está na margem. Sem gabarito não se sabe se os 45%
   restantes são erro verdadeiro que escapou ou apontamento que o revisor rejeitaria.
2. **Duas ou três passadas** (+47% na segunda, +80% acumulado na terceira).
3. **Quem decide e quando** — política da casa, por projeto, ou uma quarta caixa no upload.
   Cabe sem migração: `escopo_json` foi feito para isso.
4. **O que a tela mostra** quando o mesmo trecho vem das duas passadas. "Apareceu nas duas"
   é informação de confiança, e o relatório não tem esse campo.

**Recomendação registrada:** não decidir agora. #3 e #4 saem de graça junto do FEAT-13; #1 e
#2 esperam o gabarito.

---

## 7. Responsabilidade registrada: o gabarito é do Igor

O **P2.7** — lista de erros verdadeiros de 5 pacotes reais, para medir recall e precisão — é
o item de maior tempo de espera do projeto e o único que responde *"a revisão é boa?"*. Em
2026-08-03 o responsável o assumiu explicitamente. O roteiro do que precisa ser entregue
(quais pacotes, formato da lista, método às cegas) será tratado em sessão própria.

Enquanto ele não existir, continuam **incalculáveis**: a meta de 80% de detecção, a de 95%
de extração, a comparação entre modelos e fornecedores, e a decisão da §6.2.

---

## 8. O que esta rodada NÃO fez

- **Não rodou nada pago.** Todas as medições saíram do banco, dos arquivos em disco e da
  execução da suíte de custo zero.
- **Não varreu `docs/tecnico/` com o critério do DOC-1.** Os documentos de negócio foram
  corrigidos; a auditoria e o documento de segurança ficaram para depois (têm afirmações
  datadas por natureza, mas não foram conferidas uma a uma).
- **Não mediu cobertura de linha** (TST-2). O E2E provavelmente puxou `upload.py` bem acima
  dos 6% medidos em 01/08, mas **isso é suposição até o número existir** — que é exatamente
  o tipo de afirmação que esta rodada passou o dia corrigindo.
- **Não tocou no `.env`, nem rotacionou chave, nem apagou a pasta do OneDrive.** A Etapa 0
  do §6.1 é ação do responsável na máquina dele, e apagar pasta com segredo é irreversível.
- **Não fechou ARQ-2.** `tasks.py` cresceu para 3.024 linhas (eram 2.836 na auditoria) e o
  filtro de projetos visíveis continua duplicado inline em dois endpoints.
