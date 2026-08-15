# Adendo v3.9 — Trilha 2: o que o sistema faz com os dados, com o que ele é feito, e onde ele vai morar

> Data: **2026-08-14 a 2026-08-15**
> Origem: pedido do responsável — as etapas 9 a 14, autorizadas de uma vez
> (*"Pode seguir tudo um de cada vez mas sem pedir minha permissão, pois já estou
> liberando agora. Mas faça com muito cuidado."*)
> Custo de IA: **zero**. Nenhuma chamada paga em nenhuma das etapas.

As sete rodadas anteriores foram sobre **a qualidade da revisão** — prompt,
lote, filtros, gabarito. Esta é sobre o **sistema em volta dela**: que dado
guarda, com que dependências, onde vai rodar, o que registra quando falha e
como está partido por dentro.

---

## 1. Etapa 9 — Inventário de dados (✅, nada foi tocado)

15 categorias mapeadas em [INVENTARIO-DE-DADOS.md](../tecnico/INVENTARIO-DE-DADOS.md),
**sem apagar, mover ou rotacionar nada** — era a condição do pedido.

Três achados, e o primeiro é sobre um procedimento **correto**:

- **dois backups de `.env` com segredo ainda válido**, um deles com os três
  (Anthropic, Gemini e `SECRET_KEY` atuais) — e **criado por mim**, ao fazer
  cópia antes de editar o arquivo. O procedimento está certo; o efeito colateral
  também é real. Toda vez que se protege o `.env` de um erro de edição, nasce uma
  segunda cópia do segredo em texto puro. A saída não é parar de fazer cópia — é
  **a cópia não conter o segredo**;
- **o OPS-7 tem uma segunda metade**: `GUIAS_DIR` continuou em
  `tempfile.gettempdir()` quando o `SCORM_TEMP_DIR` saiu de lá em 04/08. Os dois
  guias registrados apontam para arquivos que o Windows já apagou;
- **retenção prometida ≠ executada**: 14 revisões sem prazo (todas `Falha`, duas
  com 45 MB cada), e `limpeza.py` só roda à mão.

### O defeito que a Etapa 9 encontrou no `limpeza.py`

Ao conferir o que a limpeza faria, apareceu que ela **apagaria as capturas de
três revisões vivas**: a pasta `capturas_<id>` era removida por idade do
arquivo, sem perguntar se a revisão ainda existia. Corrigido antes de qualquer
execução — a pasta só sai quando a revisão não está mais no banco
(`_revisoes_vivas`), com `testar_limpeza` (26 verificações) travando a regra.

**Isso é o argumento mais forte a favor de inventariar antes de executar.** A
limpeza estava pronta para rodar e teria destruído o print de revisões que o
cliente ainda pode abrir.

---

## 2. Etapa 10 — Reprodutibilidade do ambiente (✅)

[REPRODUTIBILIDADE-DO-AMBIENTE.md](../tecnico/REPRODUTIBILIDADE-DO-AMBIENTE.md).

**Quatro dependências diretas chegavam de carona:** `httpx`, `beautifulsoup4`,
`websockets` e `openpyxl` eram usadas por `app/` e **não estavam no
`requirements.txt`** — funcionavam porque outra biblioteca as instalava. O dia em
que essa outra trocar de dependência, o sistema quebra num lugar sem relação
nenhuma com a mudança.

O `requirements.txt` não era congelável: sem versões fixadas, `pip install` em
máquina nova traz o que houver naquele dia.

---

## 3. Etapa 11 — Plano de produção (✅ planeja, não migra)

[PLANO-DE-PRODUCAO.md](../tecnico/PLANO-DE-PRODUCAO.md), com o que é
**bloqueador** separado do que é desejável. Nada foi migrado — era o pedido.

O responsável avisou que **subirá o sistema para um banco na nuvem** e pedirá um
plano estruturado para isso; este documento é a base, e a parte de migração de
dados terá rodada própria.

---

## 4. Etapa 12, fatia 1 — Log estruturado (✅)

`app/core/log.py`. Até aqui o log era `basicConfig` em 149 pontos de chamada e
vivia **só no terminal**: fechou a janela, acabou o histórico da falha.

- **`revisao=`, `etapa=` e `req=` em cada linha**, vindos de `contextvars` — e
  não de variável global, porque o worker roda paralelismo 6 na análise visual e
  uma global misturaria as revisões;
- **as 149 mensagens não foram tocadas.** O que mudou é o envelope;
- **`FiltroDeSegredo` redige por formato do valor, não por nome da variável.**
  Nome erra nos dois sentidos: `senha_hash` não é segredo (é hash) e `valor`
  pode ser. Ele formata a mensagem **com os argumentos dentro** antes de redigir
   — olhar só `record.msg` deixaria passar `logger.info("chave: %s", chave)`;
- **a regra de ouro é a do `progresso.py`:** nenhuma função daqui levanta. O pior
  resultado aceitável é uma linha de log feia, nunca uma revisão interrompida.

**O que ele não cobre, dito em voz alta:** texto de cliente escrito de propósito
na mensagem. Não há como distinguir isso de uma mensagem legítima sem ler o
sentido. Para esse caso existe verificação própria em `testar_log.py` (40), que
varre os pontos de log por AST — e foi assim que apareceu o `ancoragem.py:164`,
que imprimia 80 caracteres do material do cliente.

**Defeito meu na primeira tentativa:** a varredura era por regex e deu 5 falsos
positivos. Refeita com árvore sintática.

---

## 5. Etapa 13 — Decomposição, primeira extração (✅)

[PLANO-DE-DECOMPOSICAO.md](../tecnico/PLANO-DE-DECOMPOSICAO.md) traz a ordem das
extrações dos 4 módulos grandes (10.421 linhas). **A ordem não é por tamanho: é
por contrato existente** — extrair código sem teste que o cubra fica verde
porque nada olhava aquilo, e o defeito aparece na primeira revisão paga.

A primeira foi o `.srt` (o mais isolado, com 26 verificações já existentes).
Números e as três mutações estão no plano. O que vale repetir aqui:

- **o ganho não foi mover 137 linhas — foi desfazer um ciclo de import.**
  `pacote.py` importava três nomes do worker **de dentro das funções**, para não
  fechar o ciclo. Com o `.srt` em módulo próprio, os três subiram para o topo;
- **a trava é identidade de objeto, não igualdade de resultado.** Duas cópias
  iguais dão o mesmo resultado no dia da cópia, que é exatamente quando ninguém
  procura;
- **uma das minhas mutações passou verde**, e o motivo importa: a sonda de
  isolamento só **importava** o módulo, e import adiado dentro de função não
  aparece em `sys.modules` enquanto a função não roda. Era o padrão que o
  `pacote.py` usava. A sonda passou a **executar** as quatro funções.

---

## 6. Dois achados fora do escopo pedido, no mesmo dia

### 6.1 Duas pastas de material de cliente fora do `.gitignore`

`outputs/` e `.tmp_alpha_review/` guardavam trechos do curso da Operação Alpha —
a planilha de marcação, o `.ndjson` de inspeção e o `values.json` da conferência
visual. **Nenhuma das duas era ignorada.**

O `*.png` cobria os prints e o `*.xlsx` cobria a planilha; `values.json` e
`*.inspect.ndjson`, que carregam **o mesmo texto**, não eram cobertos por nada.
É exatamente o defeito que o comentário do próprio `.gitignore` descreve desde
2026-08-02 — e desta vez já tinha acontecido. As duas entraram como **pasta**.

### 6.2 A CI estava vermelha desde a Etapa 12, e a variável nova era minha

`LOG_MAX_CHARS` nasceu em `app/core/log.py` e não foi declarada no
`.env.example`. O `verificar_env` (OPS-6) acusou no primeiro push — que eu não
fui olhar.

**O dano foi pequeno, e o motivo vale registrar:** o passo falhou em 46º de 50, e
só **um** passo real ficou cinza. Nas duas vezes anteriores desta família (CI-1
em 05/08, e a de seis pushes em 12/08) o passo que quebrou era o 12º de 39 e o 5º
de 51, e dezenas de verificações ficaram sem rodar. A diferença é a ordem
estabelecida naquela lição: os passos caros e os de navegador foram para o fim.
**A ordem não impede o vermelho; ela limita o que o vermelho esconde.**

O que ainda falta é o mesmo de sempre: **olhar o resultado**. A seção 10 do
`verificar.py` mostra o status da última execução em `master`, e ela não foi
rodada antes do push da Etapa 12.

---

## 7. O que fica pendente, com dono

| | O quê | Situação |
|---|---|---|
| **Etapa 14** | proposta de QA funcional (P6.4) | próxima rodada |
| **2ª extração** | demais formatos → `app/services/extracao/` | precisa de contrato próprio para HTML/JS antes |
| **PRO-3** | corrigir o v2 do prompt (recuperar `CV-02` e `TERM-01`) e remedir | ~US$ 2,30, autorizado |
| **Etapa 8** | comparar os três provedores no gabarito | ~US$ 3–5, autorizado |
| **D1** | backup de `.env` que não contenha o segredo | desenho pendente |
| **OPS-7 (2ª metade)** | `GUIAS_DIR` fora da pasta temporária | pendente |
| **D4** | cópia do banco fora da máquina + plano de banco na nuvem | rodada própria, a pedido |

**Ações que dependem do responsável:** confirmar o preço do `gpt-5.6-terra`;
trocar `claude-sonnet-5` de US$ 2/10 para **3/15 em 01/09/2026** (o número no
`.env` fica 33% abaixo da conta real se ficar como está); e julgar ~20
apontamentos do v2 para fechar o PRO-3.
