# Requisitos — adendo v3.2

> Data: 2026-08-06 (fim do dia)
> Anterior: [v3.1](REQUISITOS-v3.1.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Continuação direta da v3.1. Depois de descobrir que trocar de provedor eram duas
linhas do `.env` e que só uma havia sido trocada, o responsável perguntou:

> *"Eu posso configurar o modelo em um sistema admin na própria plataforma ou
> precisa ser aqui no env? Pois eu poderia ir na própria plataforma e alterar o
> provedor e modelo para texto ou tela. É possível?"*

Perguntei em que nível, com três opções. A escolha: **no Admin, valendo para o
sistema, com provedor e modelo independentes para texto, tela e guia.**

---

## 1. Por que era mais barato do que parecia

O motor já estava do lado certo, e isso decidiu o desenho:

| Lido | Quando | Exemplos |
|---|---|---|
| **A cada tarefa** | `os.getenv` em tempo de chamada | `IA_TEXTO_PROVEDOR`, `IA_TEXTO_MODELO`, e os pares visual/guia |
| No import do módulo | uma vez, ao subir o worker | `IA_VISUAL_ATIVA`, `IA_TAMANHO_LOTE`, `IA_PARALELISMO`, `IA_VISUAL_MAX_TELAS` |

Provedor e modelo estavam na primeira linha. Trocar a origem de `os.getenv` para
o banco não pediu rearquitetura — pediu um degrau **acima** das funções que já
existiam. Ganho de brinde: **a configuração passa a valer sem reiniciar o
worker**, o que as variáveis do segundo grupo continuam exigindo.

A separação texto × tela × guia também já existia no código (três pares de
variáveis desde o P7.1). A tela mudou a origem, não o motor.

---

## 2. O desenho, e as decisões que ele carrega

### 2.1 Uma linha por tipo, não seis colunas

`configuracoes_ia` tem uma linha por tipo de tarefa. A Fase 4 prevê transcrição
de vídeo: acrescentar um tipo passa a ser `INSERT`, não migração de coluna. O
preço é um `UNIQUE` em `tipo` — barato, e necessário: duas linhas para "texto"
fariam a resolução depender da ordem de leitura, com dois modelos possíveis
escolhidos por sorte.

### 2.2 Nulo é "não configurado", e a tabela nasce vazia

Linha ausente — ou com `provedor` nulo — cai inteiramente para o `.env`. É a
mesma regra do `escopo_json` (2026-08-02) e da coluna `erro` (2026-08-01), e é o
que garante que quem não abrir a tela continue exatamente onde estava.

A migração **não semeia nada**. Semear `anthropic` faria o banco afirmar uma
escolha que ninguém fez — e trocaria o provedor de quem tivesse o `.env`
apontando para outro lugar, no meio de uma migração.

### 2.3 A regra que impede de repetir a #47

Quando o banco define o provedor, o modelo vem **do banco ou do padrão daquele
provedor — jamais do `.env`**.

Herdar `IA_TEXTO_MODELO` sob um provedor escolhido na tela reconstruiria o
cruzamento exato que originou todo este trabalho: provedor de um lado, modelo do
outro. Por isso a linha vale por inteiro ou não vale.

### 2.4 A camada de provedor continua sem conhecer o banco

`ia.py` recebe dois valores prontos, como sempre recebeu. Quem resolve é o
chamador — o worker (texto, telas, parecer) e `guias.py`. A validação de
cruzamento do MOD-1 segue como última linha de defesa, e **a mesma função**
(`provedor_dono_do_modelo`) recusa no `PUT`: 400 no campo onde foi digitado, em
vez de revisão morta depois do upload.

### 2.5 Migração única para a tabela e o enum de auditoria

Separá-las custaria **duas** recriações de `logs_auditoria` (178 linhas — no
SQLite, mudar um CHECK exige reconstruir a tabela). E, na ordem errada, abriria
uma janela em que a tela salva a configuração e a auditoria correspondente é
recusada **em silêncio**: `auditoria.registrar` engole a falha de propósito para
não derrubar a operação do usuário, então a trilha ficaria vazia sem ninguém
perceber.

Reversibilidade provada **numa cópia**, não no banco real: `downgrade` e
`upgrade` sem perder linha, com os 4 índices recriados.

### 2.6 O que a tela avisa sem bloquear

Dois riscos que só apareceriam na próxima revisão real:

- **provedor sem credencial** — toda revisão daquele tipo falha;
- **modelo fora de `IA_PRECOS_USD`** — a revisão sai sem custo estimado e fica
  **fora da soma do teto mensal**: o freio anti-estouro do OPS-1 para de contar
  exatamente o que se acabou de ligar.

Avisam, não bloqueiam: o admin pode estar configurando antes de a chave chegar,
ou usando deliberadamente um modelo fora da tabela. **A chave não migra para o
banco** — segredo em tabela de aplicação sai em backup e em dump de suporte.

### 2.7 Por que não por cliente/projeto

Decisão do responsável, e não limitação. O gabarito (P2.7) mede qualidade
comparando revisões entre si; um modelo por projeto transformaria cada revisão
numa configuração diferente. `revisoes_scorm.ia_provedor` e `ia_modelo`
continuam congelando o que valeu em cada uma, então a troca segue rastreável
depois do fato.

---

## 3. Duas mutações passaram verdes, e as duas ensinam

Seis mutações. Quatro deram vermelho de primeira; as duas que passaram são as
mais importantes do desenho.

### 3.1 Código defensivo que nenhum caminho de produção alcança

Trocar o padrão-do-provedor por "herda o modelo do `.env`" — o defeito da #47,
plantado dentro do resolvedor — **não deixou nada vermelho**.

A causa: o endpoint **sempre grava modelo preenchido**, então o ramo "linha com
provedor e sem modelo" só é alcançável por banco editado à mão ou por uma versão
futura da API. É código defensivo legítimo, e por isso mesmo nunca exercitado.

> **Código defensivo não exercitado é código que ninguém sabe se funciona.**

Fechado com uma verificação que insere a linha direto no banco. Detalhe que
importou: ela usa o tipo `visual`, não `texto` — o tipo de texto carrega estado
que a §16.7 ainda vai limpar, e apagá-lo ali faria a §16.8 (que conta registros
de auditoria) quebrar por um motivo sem relação com o que ela mede.

### 3.2 Grep de fonte não é trava de comportamento

Apagar a consulta à configuração no bloco de **texto** do worker deixou o
`testar_ia` **verde**. A asserção era `"svc_config_ia.resolver(" in fonte`, e a
string continuava existindo nos blocos visual e de parecer: **a string
sobreviveu, a leitura deixou de acontecer.**

É o mesmo tropeço da v3.0 — *"a mutação não apagou a string, só fez a leitura
nunca acontecer"*. Terceira vez que esta forma aparece.

A trava certa é comportamental, e ficou na **§6 do `testar_e2e`**: grava a
configuração como a tela grava, instala uma fábrica-espiã e confere **o que o
worker pede**. Com as duas metades — sem essa segunda, uma implementação que
chumbasse `"gemini"` passaria:

| Estado | O worker tem de pedir |
|---|---|
| linha no banco (`gemini` / `gemini-3.5-flash`) | exatamente esse par |
| sem linha | `anthropic`, herdado do `.env` do teste |

A asserção de grep ficou, rebaixada a documental — **com o motivo escrito ao
lado**, para o próximo leitor não confiar nela como trava.

---

## 4. A lista de exceções do lint de XSS autoriza por NOME

Achado ao escrever a tela. Chamei de `selo` uma variável com HTML novo, e o lint
passou — porque `selo` **já estava** em `FRAGMENTOS_CONFIAVEIS`, autorizado em
2026-08-02 como *"abas: `<span>` com contagem numérica"*.

A autorização é por **nome de variável**, não por trecho de código. Reusar um
nome declarado faz o código novo herdar uma permissão concedida a outro código —
e o lint de XSS é justamente a rede do achado A.1.

Renomeado para `seloOrigem`, com exceção própria. A regra ficou escrita **dentro
do script**, onde quem for acrescentar nome vai ler:

> Nome novo para HTML novo, com o motivo próprio ao lado.

---

## 5. A11Y-1: o painel de Cadastro rola de lado em 320 px

**Achado pré-existente, declarado e não corrigido.**

Ao acrescentar UI, estendi o script de navegador para medir a tela de Cadastro —
que **nunca havia sido medida**: até hoje ele cobria login, upload e resultados.
A primeira execução: **página com 609 px num viewport de 320**, com transbordo
em 45 elementos dos formulários antigos (Clientes, Projetos, Usuários).

Viola WCAG 1.4.10, que é **Must** na RNF-014, e existe desde que o painel foi
escrito.

O que foi feito nesta rodada:

- a verificação que **falha** é escopada à seção nova (`Qual IA revisa o quê`),
  e ela passa em 320 px;
- o defeito do painel é impresso como `[ACHADO]` com o número medido, para não
  virar nem falha silenciosa nem verde enganoso.

Por que não corrigi agora: são oito formulários pedindo `flex-wrap` e `min-w-0`
— mesma família da correção de 2026-08-05 —, é outro trabalho, e commitar
vermelho é pior que declarar. Registrado no plano de evolução.

É o mesmo padrão do fixture de nome curto (v2.9): **a medição existia e não
alcançava o caso que importava.**

---

## 6. Medição

**1.687 verificações numeradas** (28 scripts), contra 1.638 na rodada anterior.

| Script | Antes | Depois | O quê |
|---|---|---|---|
| `testar_admin` | 172 | **211** | a seção 16 inteira: precedência, cruzamento recusado no campo, avisos, auditoria, permissão e a leitura do `app.js` |
| `testar_ia` | 111 | **113** | as asserções de fonte passaram a exigir a configuração da plataforma, com tipos separados |
| `testar_e2e` | 89 | **95** | a §6: a escolha da tela chega ao worker, nos dois sentidos |
| `testar_rotas` | 47 | **49** | a rota nova entra na varredura automática |
| `verificar_acessibilidade_navegador` | 57 | **60** | a tela de Cadastro passou a ser medida (fora da soma: é pulado na CI) |

Suíte de custo zero: **verde**, nenhum script pulado. Cabeça do Alembic:
`c660e12d3a5c`.

**Nada rodou com IA real.** A configuração foi exercitada com dublê em todos os
caminhos; a primeira revisão de verdade na Anthropic segue pendente.
