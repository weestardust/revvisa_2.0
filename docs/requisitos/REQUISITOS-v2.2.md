# Requisitos — adendo v2.2

> Data: 2026-08-02
> Anterior: [v2.1](REQUISITOS-v2.1.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Este adendo registra a rodada de 2026-08-02: dois relatos de uso real que **não eram o
que pareciam**, dois defeitos silenciosos encontrados ao investigá-los, três pedidos de
interface do responsável e os primeiros itens do
[PLANO-EVOLUCAO.md](../tecnico/PLANO-EVOLUCAO.md).

---

## 1. O tema da rodada: ausência de achado não é aprovação

Os dois relatos do responsável, no mesmo dia:

1. *"Subi um DOCX e revisei. Ele pegou os ajustes ortográficos. Aceitei os ajustes e gerei
   o pacote ajustado. Mas ao abrir o arquivo não veio nenhum ajuste aplicado."*
2. *"Na revisão do link não veio nenhum ajuste visual. Acabo achando suspeito: não foi
   revisado ou está bom mesmo?"*

Parecem dois problemas distintos — um de aplicação, outro de qualidade. **São o mesmo**, e
é o mesmo da v2.1 §1 (*"Concluído Parcial com zero apontamentos"*): o sistema não
distingue, para quem lê a tela, **"conferimos e não achamos nada"** de **"isso não foi
conferido"**. Das duas leituras possíveis, a errada é a que aprova material que ninguém
olhou.

### 1.1 O relato do DOCX: o sistema estava certo

Medição no arquivo realmente entregue (revisão #39, `Textos.docx`, 154 MB):

| Medida | Valor |
|---|---|
| Linhas de tabela no documento | 1.442 |
| Linhas com a coluna `Translation` alterada | **35** |
| Linhas com a coluna `Source Text` alterada | **0** |
| O que a tela informou | "35 de 40 ajuste(s) aplicado(s)" |

O arquivo era um **export de tradução do Storyline** — tabela `ID | Type | Source Text |
Translation` por slide. Num export monolíngue, `Source Text` e `Translation` **nascem
idênticas**. O sistema corrige apenas a segunda, decisão da v2.0: a primeira é a base de
comparação de quem revisa, e é por ela que o Storyline casa o texto na reimportação.

Quem abre o Word lê a coluna da esquerda, encontra o texto errado ainda lá, e conclui que
nada aconteceu. **A decisão de projeto estava certa; o que faltava era dizê-la a quem abre
o arquivo.**

**Decisão: NÃO destacar as células alteradas no DOCX.** Foi a primeira ideia, e é a errada.
O arquivo existe para ser **reimportado no Storyline**, e destaque (`w:highlight`) é
formatação de caractere — há risco real de o realce voltar para dentro do curso do cliente
na reimportação. Trocar um problema de leitura por um curso amarelo não é melhoria.
O caminho certo é a tela explicar **onde** o ajuste entra e **como** enxergá-lo:
comparar as duas colunas, porque onde elas diferem houve correção.

### 1.2 O relato do link: não foi revisado, e não havia como ser

Três travas independentes, **cada uma suficiente sozinha**:

| Trava | Onde |
|---|---|
| A análise visual é desligada de fábrica (`IA_VISUAL_ATIVA`) | `tasks.py`, lido no import |
| O bloco visual só roda quando `formato == "docx"` | `tasks.py`, bloco 5d |
| O pacote baixado por URL **não contém nenhuma imagem** | `baixador.EXTENSOES_BAIXADAS` |

A terceira é a que importa: a entrada por endereço baixa só `.html`, `.js` e `.json` — nem
imagem, nem CSS. **Mesmo com a flag ligada não haveria tela para olhar**, porque não existe
renderização de curso neste sistema (isso é o P3). Dizer "está desligada" aqui seria pior
que dizer nada: induziria a ligar algo que não ajudaria.

Confirmado no banco: revisão #38, 8 apontamentos, **todos de escopo `Texto`**. E a
conferência de cor da marca (`marca.py`) também não rodou — não há **nenhuma** paleta
cadastrada, e sem cadastro ela retorna vazio sem abrir um arquivo.

### 1.3 A correção: um quadro de cobertura, derivado

`app/services/cobertura.py` + bloco na tela **acima** da tabela de apontamentos (é o
enquadramento de tudo que vem abaixo; no rodapé ninguém leria). Declara, por formato: o que
foi revisado, o que **não** foi *com o motivo em cada linha*, e **onde o ajuste entra**.

**Decisão: derivar, não gravar.** Nada aqui é coluna nova nem flag nova:

| O que se quer saber | De onde sai |
|---|---|
| Formato do material | extensão de `nome_arquivo_original` |
| É export de tradução do Storyline? | existe apontamento com `tipo_elemento='traducao'` |
| Entrou por link? | a trilha de auditoria do upload grava `url=` |
| A conferência de cor rodou? | existe paleta que alcance o projeto |

Três motivos: **(a)** flag nova é mais um campo que alguém esquece de preencher; **(b)** o
que se quer declarar é o que *aconteceu*, e o que aconteceu já está gravado; **(c)** derivar
faz o quadro valer **retroativamente** — inclusive para as duas revisões que geraram os
relatos, que é onde o responsável vai olhar primeiro.

Ressalva registrada no próprio módulo: `IA_VISUAL_ATIVA` é lida pelo worker **no import**.
Se alguém editar o `.env` sem reiniciar o worker, o que a API responde é a intenção, não o
que rodou. Por isso o texto **nunca afirma que a análise visual rodou** — quando ela roda,
quem prova são os apontamentos de escopo `Visual`.

---

## 2. Dois defeitos silenciosos, achados ao investigar

### 2.1 `tela_estimada` estava nula em 100% dos apontamentos

Conferido no banco: **812 apontamentos, 39 revisões, zero com a coluna preenchida.** A
coluna existia desde o início e **nenhum extrator a gravava**. Efeito: a coluna "Tela" do
relatório mostrava um traço em toda linha, e num material de centenas de telas o revisor
recebia a correção sem saber onde ela fica.

Duas correções, deliberadamente diferentes:

- **Export de tradução:** `intervalos_da_coluna_traducao` passou a devolver também o nome
  da tela. A informação **já estava no documento** — é o título da tabela de cabeçalho que
  abre cada trecho, o mesmo que `ler_telas` usa para casar os prints — e simplesmente não
  chegava ao apontamento. Medido no arquivo real: **987 de 987 fragmentos** com nome, do
  tipo "1.1 Capa", "1.5 Missão", "Slide Layer: barra superior".
- **Demais formatos:** `Apontamento.tela_rotulo` **deriva** do caminho do arquivo —
  `ppt/slides/slide10.xml` → "Slide 10", `.../2235.html` → "Pagina 2235". Vale
  **retroativamente**, que é o ponto: o problema foi relatado sobre revisões que já
  existem.

**Decisão: UUID do Storyline não vira rótulo.** Quando a tela não tem título legível, o
recuo do formato é o ID interno. `dcb998fa-2c28-4ab3-bed2-15abbd5f6787` na coluna "Tela" não
ajuda ninguém a achar nada no editor — vazio (traço) é mais honesto. Pela mesma razão,
`tela_rotulo` devolve `None` quando não há como saber: inventar um número seria pior que
admitir que não se sabe.

### 2.2 A reexpansão de ocorrências colapsava tudo num DOCX

A chave de deduplicação era `(arquivo, elemento)`. Num DOCX **os dois são constantes** —
`word/document.xml` e `paragrafo`/`traducao` — então a chave tinha **um único valor
possível** e o dicionário descartava todas as ocorrências menos a última.

Consequência: um termo repetido em 30 telas virava **1 apontamento**; o pacote corrigia **1
lugar**, os outros 29 saíam intactos, **sem log, sem aviso**, e com a tela informando "1 de
1 aplicado". No PPTX o dano era menor (o `arquivo` varia por slide) mas existia dentro de um
mesmo slide.

**Decisão: a chave passa a ser a âncora.** Duas ocorrências distintas do mesmo texto têm,
por construção, posições distintas no arquivo; duas leituras do mesmo lugar têm âncora
idêntica. A âncora **é** a identidade que se queria ali. Não altera custo de IA: a
deduplicação que economiza tokens acontece antes, ao montar os lotes — isto é reexpansão
posterior.

---

## 3. Pedidos de interface do responsável

### 3.1 Seletor explícito de cliente (a barra "Cadastrando para")

Pergunta literal: *"Nas regras de estilo, como eu escolho o cliente que quero adicionar uma
regra?"*

Não havia como. "Cliente" nos formulários significava *"o cliente que estiver selecionado
na lista lá em cima"* — vínculo real, funcionando, e **invisível**: o formulário só
reclamava depois do envio.

**Decisão: um seletor, não quatro.** Regra, critério, guia e paleta leem da mesma barra.
Um seletor por formulário seria quatro respostas para a mesma pergunta e quatro chances de
cadastrar no alvo errado. O seletor de projeto acumula de propósito os dois papéis — alvo
do cadastro **e** "veja o catálogo como ele chega neste projeto": são a mesma pergunta
("em que contexto estou trabalhando?"), e separá-los criaria o caso absurdo de cadastrar no
projeto A enquanto se lê a precedência do projeto B.

Os projetos listados são **só os do cliente escolhido**: listar todos permitiria um alvo
contraditório (projeto de outro cliente) que o servidor aceitaria sem reclamar.

A API passou a devolver `alvo_nome` em regra e guia. O selo "cliente" sozinho não responde
a pergunta que quem cadastra faz **depois** de cadastrar — *"ficou no cliente certo?"* — e
numa casa com vários clientes a lista fica visualmente idêntica linha a linha. No cabeçalho
das candidatas, a frase diz o que a aprovação vai fazer: *"aprovar cria regra para
&lt;alvo&gt;"*.

### 3.2 Botão de gerar pacote também no rodapé

O revisor termina a triagem na **última** linha da tabela, e a tabela de um curso real tem
centenas de linhas. Rolar de volta ao topo era o único caminho, e no meio da rolagem se
perde o lugar.

**Decisão: botões novos que acionam os do topo**, não os mesmos movidos (quem tem poucos
apontamentos decide no topo sem rolar nada) e não uma segunda chamada da API (dois caminhos
para gerar o mesmo pacote divergiriam no dia em que um mudasse). O estado é **espelhado**
do bloco de cima: um botão habilitado embaixo e desabilitado em cima seria pior que não ter
o de baixo.

### 3.3 "As mensagens ficam aparecendo ou saem da lista?"

Sobre as candidatas aprovadas. **Ficam, de propósito**: são o histórico do guia — quem
decidiu, quando, e de qual trecho do PDF a regra veio. Deixam de ser acionáveis (o botão
some) mas o registro permanece. Rejeitar também não apaga: saber que a IA propôs algo e que
uma pessoa disse não evita reprocessar o mesmo guia esperando resultado diferente.

---

## 4. Itens do plano de evolução fechados nesta rodada

| ID | Item | Registro |
|---|---|---|
| **SEG-1** | XSS armazenado (A.1) corrigido | §4.1 |
| **SEG-2** | Lint de HTML na CI | §4.1 |
| **SEG-3** | `testar_auth.py` (96 verificações) | A.3 fechado |
| **SEG-4** | Cabeçalhos de defesa (CSP e afins) | — |
| **BD-1** | `PRAGMA foreign_keys` em toda conexão (A.2) | §4.2 |
| **BD-2** | Índices do dashboard (D.3, D.4) | §4.2 |
| **OPS-1** | Teto e tabela de preços de IA | §4.3 |

### 4.1 SEG-1 / SEG-2 — e por que o lint importa mais que a correção

O achado A.1 era o seletor de projeto montando `<option>` com `cliente_nome` e
`projeto_nome` crus. Um cliente cadastrado como `<img src=x onerror=...>` executaria script
no navegador de todos que abrissem a tela de upload.

**A causa não foi desconhecimento.** `esc()` já existia e era usada em dezenas de pontos —
inclusive **três linhas acima**. Foi esquecimento em um lugar, e esquecimento não se corrige
com atenção. Daí `scripts/verificar_html_seguro.py`.

**Decisão: o lint se autotesta antes de varrer.** São 12 casos, incluindo o padrão exato do
A.1. Um lint que parou de reconhecer o defeito que existe para pegar **imprime verde** — e
"passou, então está bom" é exatamente a leitura que deixou o defeito do JavaScript chegar ao
navegador em 2026-08-01. Mesma disciplina da trava "varredura que não achou nada falha
alto", já presente no `testar_rotas` e no `verificar_js`.

Os pontos acusados viraram `esc()`/`Number()` de verdade. Só três nomes entraram na lista de
exceções declarada, cada um com o motivo ao lado — a lista existe para não empurrar o autor
a desligar o script quando ele acerta o alarme por composição legítima.

### 4.2 BD-1 / BD-2

`foreign_key_check` numa cópia **antes** de ligar o pragma: nenhum órfão nas 14 tabelas, e
as contagens do banco ficaram idênticas depois da migração. A violação latente que se temia
não existia.

Defeito encontrado no caminho, e vale o registro: desligar a FK **depois** do `connect()`
abre a transação por autobegin, o Alembic deixa de ser quem comita, e o resultado é uma
**meia-migração** — o DDL entra (no SQLite não é transacional) e o `UPDATE alembic_version`
volta atrás. O banco fica com os índices e dizendo que a migração não rodou; o próximo
`upgrade` falharia com "index already exists", longe da causa.

### 4.3 OPS-1 — o teto que não existia

Até aqui o sistema rodava com IA paga e **nenhum freio**: `IA_PRECOS_USD` e
`IA_TETO_USD_*` vazios. Preços conferidos em 2026-08-02 nas páginas oficiais dos dois
fornecedores.

**Atenção datada:** `claude-sonnet-5` está em **preço promocional de lançamento** (US$ 2/10
por milhão) **até 31/08/2026**; a partir de 01/09/2026 passa a US$ 3/15 — **+50% por
revisão**. O número no `.env` precisa ser trocado na virada do mês, senão a estimativa fica
33% abaixo da conta real justo quando ela passa a doer mais.

Teto de **US$ 50/mês por provedor**. As 4 revisões já medidas no Gemini custaram US$ 0,51
no total (~US$ 0,13 cada), então US$ 50 comporta ~380 revisões de texto. **É rede de
segurança contra engano** — análise visual ligada sem querer, laço de reprocessamento —,
não cota de trabalho: se o uso crescer, o certo é subir o número, não apagar a linha.

As revisões anteriores aparecem no painel como "sem preço", e isso está correto:
`ia_custo_usd` é congelado no momento da revisão e não é recalculado. Nulo ali significa
"não havia preço configurado então", que é a verdade.

---

## 5. O que esta rodada NÃO fez

- **Não destacou as células alteradas no DOCX** — §1.1 explica: risco de o realce voltar
  para dentro do curso na reimportação.
- **Não fez a análise visual rodar em revisão por link.** Não é configuração: não há imagem
  no pacote baixado. Fazer valer exigiria baixar mídia (dezenas de MB por curso, nenhum byte
  revisado como texto) ou renderizar o curso — que é o P3 e continua não existindo.
- **Não preencheu `tela_estimada` retroativamente no banco** para o export de tradução.
  O nome da tela só existe reprocessando o arquivo; as revisões antigas ficam com o rótulo
  derivado do caminho quando ele é possível, e com traço quando não é. Nulo continua
  significando "não registrado", que é a verdade.
- **Não rodou nada pago.** Todas as medições desta rodada saíram do banco, dos arquivos já
  em disco e das páginas públicas de preço.
