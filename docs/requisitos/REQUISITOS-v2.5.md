# Requisitos — adendo v2.5

> Data: 2026-08-03 (tarde)
> Anterior: [v2.4](REQUISITOS-v2.4.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Registra a segunda rodada de 2026-08-03: a estratégia de ataque pedida pelo responsável e o
que a execução dela encontrou. O tema é **construir a medição antes de esperar por ela** —
e, no caminho, quatro defeitos que só apareceram porque alguém foi medir.

---

## 1. O que motivou a rodada

O pedido foi *"analise todos os documentos e sistema e traga a estratégia de ataque"*, e
depois *"o que depende de mim faremos amanhã; se você pode fazer, siga"*.

A leitura completa levou a um diagnóstico que muda a ordem das prioridades: **o projeto não
tem mais déficit de verificação de código.** Eram 26 scripts verdes e mais de mil
verificações. O que trava valor agora é outra coisa — um segredo vivo fora do perímetro,
uma medição de qualidade que não existe, e documentos que erram sobre o próprio produto.

## 2. A afirmação falsa, de novo — e desta vez para MENOS

A v2.4 registrou o relatório de diretoria dizendo que Storyline não era atendido. Esta
rodada achou a mesma família **três dias depois**, na direção oposta: quatro lugares
afirmavam que o renderizador de telas *"não está ligado ao pipeline"*.

Ele foi ligado em **2026-08-02** (`tasks._montar_telas`, para SCORM, `.zip` de web e link).

| Onde | O que dizia |
|---|---|
| `RELATORIO-EXECUTIVO.md` §5.1 | SCORM ❌ e link ❌ para revisão de tela |
| `RELATORIO-EXECUTIVO.md` §5.2b | Storyline é *"a única com revisão de tela"* |
| `PLANO-EVOLUCAO.md` USO-9 | *"construído e testado, não ligado ao pipeline"* |
| `app/worker/tasks.py`, bloco 5d | *"Nao ha renderizacao aqui… isso e o P3, e continua nao existindo"* |
| `CLAUDE.md` | afirmava **as duas coisas**, em seções diferentes |

O quarto é o que dói: **um comentário em cima da própria chamada que renderiza**. A
podridão de documentação chegou ao código.

E a §5.1 é exatamente a seção rotulada *"leia essa seção antes de prometer a capacidade em
reunião comercial"*. Um material montado sobre aquela tabela deixaria de vender o que o
produto faz.

### 2.1 Por que virou lint, e por que ele é estreito

Terceira reincidência em três dias. A regra (**DOC-4**, em `verificar_docs.py`) foi
calibrada por **medição, não por intuição**:

| Vocabulário testado | Linhas sem data nos documentos vivos |
|---|---|
| amplo (`não existe`, `nunca`) | 40 a 47 |
| **estreito** (`não está ligado`, `é a única`, `hoje só`, `continua não existindo`) | **7** |

Obrigar data em 47 linhas seria trabalho burro, e lint que pede trabalho burro é desligado.
Das 7 do vocabulário estreito, **2 eram falsas de verdade** e não estavam no meu
levantamento: o *"é a única com revisão de tela"* do `CLAUDE.md` e o **RF-002 "não iniciado
— hoje só via `scripts/inicializar.py`"** do caderno de requisitos, quatro dias depois de o
P1.6 fechar com CRUD de cliente, projeto e usuário na API e na tela.

Duas diferenças deliberadas em relação à regra de contagem da v2.4:

- **o `CLAUDE.md` não é isento.** Na contagem ele é a fonte única; em capacidade é só mais
  um documento que envelhece — e foi nele que estava um dos dois defeitos;
- **reescrever também resolve.** Trocar *"é a única"* por *"é o melhor caso"* costuma ser
  mais honesto que datar uma exclusividade que nunca foi essencial ao argumento.

### 2.2 O teste que passou verde, e por quê

A primeira tentativa de provar o lint no arquivo real **passou verde**, e por um instante
pareceu que ele não funcionava. Não era isso: eu havia reintroduzido a frase falsa numa
linha que já continha data em outro trecho, e a isenção é **por linha**.

O teste estava errado, não a regra. Mas o furo é real — numa tabela de 300 caracteres, uma
data no fim protege uma afirmação no começo — e **ficou declarado no módulo** em vez de
escondido. Fechá-lo exigiria analisar sentença em vez de linha, trocando um falso negativo
raro por falsos positivos frequentes.

## 3. MED-1 — o gabarito deixa de ser trabalho de dias

O gabarito (P2.7) é *"a ação mais importante do projeto"* desde 2026-07-26 e não começou em
oito dias. O motivo não é desleixo: é o **enunciado**. *"Cinco pacotes, a lista de todos os
erros verdadeiros, do zero"* é trabalho sem resultado parcial, e trabalho sem resultado
parcial não começa.

`scripts/gabarito.py` troca o enunciado — de *escrever uma lista* para *preencher uma
coluna*:

| Comando | O que entrega |
|---|---|
| `trechos --revisao N` | planilha com os fragmentos extraídos, para marcar S/N **sem ver os achados** → mede **recall** |
| `achados --revisao N` | planilha com os apontamentos, para julgamento explícito → mede **precisão** |
| `comparar --revisao N` | os dois números **e a lista dos erros que o sistema não achou** |

**Dois arquivos e dois comandos, não duas abas.** A §6.2 do relatório executivo pede
comparação às cegas; com as duas listas no mesmo arquivo, quem marca os trechos lê os
achados ao lado e o recall passa a medir *concordância com a IA*, não detecção
independente.

### 3.1 A tentação que teria produzido um número falso (MED-2)

A tela já tem Aceitar/Rejeitar por apontamento. Parecia que a precisão estava medida de
graça no banco. **Está lá, é computável, e seria uma mentira confortável:**

| Medição no banco, 2026-08-03 | |
|---|---|
| Aceito | 303 |
| **Rejeitado** | **1** |
| Pendente | 613 |
| "precisão" aparente | **99,7%** |

A revisão **#33 tem 210 apontamentos aceitos e 4 registros de auditoria de triagem**. As
aceitações saíram de cliques na ação em massa, não de 210 julgamentos. No banco inteiro são
**53 registros para 304 mudanças de status**.

Uma "precisão de 99,7%" num relatório de diretoria seria o retrato de um botão.

**Consequência para o FEAT-12** (taxa de aceite por regra, para achar "regra ruim"): ele
herda o mesmo furo. Construído hoje, produziria um painel onde toda regra tem ~100% de
aceite — e a leitura seria *"todas as regras são boas"*, que é o oposto de medir. Volta a
fazer sentido depois de uma rodada de triagem item a item, que o arnês agora sabe registrar
separadamente da triagem de trabalho.

## 4. Os dois defeitos que apareceram por tabela

### 4.1 ROB-5 — a exportação do relatório podia falhar por causa do texto do cliente

O `openpyxl` **levanta exceção** com caractere de controle numa célula: não substitui,
recusa. O exportador escrevia `trecho_original`, `sugestao` e `justificativa` **sem filtro**,
e esses textos vêm do material do cliente. Um curso com `\x0b` (tab vertical, que conversor
de PDF produz) derrubaria o XLSX — que é o arquivo que o revisor manda para fora.

Medido: **0 dos 917 apontamentos** têm o caractere hoje. É por isso que nunca estourou, e é
também por isso que não havia sinal nenhum de que estouraria.

Como apareceu: o teste de ida e volta da planilha do MED-1 falhou porque minha chave de
casamento usava `\x00`. A pergunta seguinte — *"e o texto do cliente, alguém filtra?"* —
encontrou o defeito no caminho de produção. `app/services/planilha.py` preserva `\t`, `\n` e
`\r` (trecho de duas linhas continua com duas) e remove o resto.

### 4.2 OPS-7 — o material original de TODAS as revisões já foi apagado

**41 de 41.** Os uploads moram em `SCORM_TEMP_DIR`, cujo padrão é a pasta temporária do
**sistema operacional**; o Windows a limpa quando quer, sem nenhuma relação com a retenção
de 30 dias que o produto promete.

Efeito: **"Gerar pacote revisado" (RF-035e) não tem de onde extrair em nenhuma revisão
existente.** O revisor tria 105 apontamentos, aceita 40 e descobre no fim. O relatório
continua válido; a entrega, não.

O conserto técnico é uma linha. A pergunta que **não** é técnica é onde o material deve
morar — encosta nos achados I.2 e I.4 —, e está registrada como decisão do responsável na
§9 do plano. Enquanto isso, duas coisas já valem: a mensagem deixou de ser *"Arquivo
temporario nao encontrado no servidor"* e passou a dizer o que fazer, e `verificar.bat`
conta quantas revisões no prazo perderam o material.

## 5. A cobertura era 81%, não 41%

`scripts/medir_cobertura.py` (**TST-2**) roda as verificações com a cobertura de linha
ligada e **falha abaixo do piso**.

O plano pedia piso de 40%, herdado da auditoria de 2026-08-01. **A primeira execução deu
81,1%.** Os 41% não eram mentira: eram `settrace` sobre 15 scripts, e a suíte tem 26 hoje —
entre eles justamente os que faltavam. O `testar_auth` (SEG-3) tirou `auth.py` de **0% para
92,3%**; o `testar_e2e` (ROB-1) atravessa o pipeline.

Piso de 40% sobre 81% real nunca acusaria nada, que é o mesmo que não ter piso. Ficou em
**75%**.

Duas decisões de método, ambas tiradas de defeito registrado:

- **`sys.monitoring` e não `sys.settrace`.** Além de mais rápido, ele é do *interpretador* e
  não da *thread* — `settrace` é por thread, e foi por isso que a auditoria precisou
  **descartar uma medição inteira** (as threads do `TestClient` não eram instrumentadas e os
  routers apareciam com 0%).
- **Um processo por script.** Metade da configuração deste sistema é lida no import;
  rodar os 23 juntos faria o primeiro import decidir o ambiente de todos.

### 5.1 O que a tabela por módulo mostrou

`ancoragem.py` — o único módulo que **escreve dentro do arquivo do cliente** — estava em
**47,7%** (a auditoria dizia 30%), o segundo menos coberto de `app/`. O **ROB-2** o levou a
**96,6%** no mesmo dia, com a seção 9 do `testar_aplicacao.py` (18 → 89 verificações).

Além dos casos que o plano pedia (CRLF, multibyte, primeiro/último byte, âncora duplicada,
texto novo maior/menor): intervalo vazio, **posição negativa** que não pode virar índice a
partir do fim, posição gravada como texto (`"0"`), a aspa simples de `d'agua` (achado V.1),
as duas recusas do `.srt`, JSON dentro de string JavaScript, e a fronteira em que dois
intervalos **se encostam** sem conflitar.

Um detalhe do próprio teste, porque a lição vale: a primeira versão fixou o intervalo
`18:22` à mão e falhou por dois caracteres. **Teste com posição chutada mede o chute.**

## 6. OPS-6 — o buraco era o dobro do registrado

O achado dizia *"12 variáveis do `.env.example` faltam no `.env`"*. A conta pelo **código**
mostrou o contrário, e maior: `app/` lê **58** variáveis e o exemplo documentava **31**.

| Bloco ausente do `.env.example` | Quantas |
|---|---|
| `RENDER_*` — toda a captura de tela, inclusive o corte de 25% | 7 |
| `IA_VISUAL_*` — ligar a análise visual, teto de telas, provedor | 6 |
| `BAIXADOR_*` — **todos os limites que contêm o SSRF** | 5 |
| `MINIFICADO_*` — o critério que separa conteúdo de biblioteca | 2 |

Não era o `.env` atrasado em relação ao exemplo: era o **exemplo** atrasado em relação ao
código. O caso concreto: `IA_VISUAL_MAX_TELAS` tem padrão **60** no código, a máquina onde a
Fase 2 foi medida roda com **200**, e o curso real tem **67 telas** — um deploy feito do
repositório cortaria `report`, `panorama` e `end`, as de mais conteúdo.

`scripts/verificar_env.py` confere nos **dois sentidos**, pela árvore sintática (busca
textual acharia `getenv` em comentário e docstring — o próprio módulo cita 30 nomes de
variável em prosa e seria o primeiro a se autoenganar).

## 7. Também nesta rodada

| Item | O que mudou |
|---|---|
| **BD-3** | `scripts/backup.py`: cópia pela API do SQLite (não `shutil.copy`, que pode gravar página pela metade com o worker escrevendo), `integrity_check` **e** `foreign_key_check` na cópia, contagens conferidas, cópia ruim **apagada**, e retenção que **nunca remove a última cópia** |
| **OPS-2** | Dois workers na mesma fila deixaram de contar como sucesso: `>1` vira aviso com o PID de cada um. Era a pegadinha das revisões #34/#36 |
| **SEG-5** | Roteiro pronto para execução — ver [ROTEIRO-SEG-5.md](../tecnico/ROTEIRO-SEG-5.md) |

## 8. O que fica para o responsável

| # | O que | Onde |
|---|---|---|
| 1 | **Executar o SEG-5** (rotação + apagar o OneDrive). Medido: `ANTHROPIC_API_KEY` e `SECRET_KEY` em uso hoje têm impressão digital **idêntica** à cópia na nuvem. O grave é o `SECRET_KEY` — com ele se forja token de AdminGlobal sem senha e sem log | [ROTEIRO-SEG-5.md](../tecnico/ROTEIRO-SEG-5.md) |
| 2 | **Rodar a primeira medição de gabarito**, num pacote só. Precisa de uma revisão **nova** — as 41 existentes perderam o material (OPS-7) | `scripts/gabarito.py` |
| 3 | **Decidir onde o material de cliente mora** (OPS-7) | [PLANO-EVOLUCAO.md](../tecnico/PLANO-EVOLUCAO.md) §9 |

---

## O que esta rodada NÃO fez

- **Nenhuma chamada paga de IA.** Tudo aqui é custo zero.
- **Não mexeu no `.env` da máquina.** A rotação é do responsável, amanhã.
- **Não decidiu o OPS-7.** Onde dado de cliente mora não é escolha de quem programa.
- **Não fechou o SEG-7** (extrair o JS inline e tirar o `unsafe-inline` da CSP). Continua
  sendo a maior alavanca isolada da nota de Segurança, e continua aberto.
