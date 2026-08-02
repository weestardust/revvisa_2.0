# Adendo v1.7 — Cadastro de requisitos, padrão da casa e configuração de IA por tipo de revisão

> Data: 2026-07-28
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md) a [v1.6](REQUISITOS-v1.6.md)
> Status: **registro de escopo.** Três pedidos trazidos pelo responsável do projeto em
> 2026-07-28, registrados com o que já existe, o que falta e onde cada um encaixa no
> backlog.
>
> **Atualização 2026-07-28, mesmo dia:** o **RF-051 (§2) foi implementado** como fatia 5
> do P1.5 — decisões de implementação em [v1.6](REQUISITOS-v1.6.md) §22–27. Os outros
> dois (RF-050 e RF-052) seguem não iniciados. O texto original das seções foi mantido
> como estava, com as notas de status marcadas em cada uma: ele registra o diagnóstico
> no momento do pedido, que é o que dá sentido à decisão tomada depois.

Os três pedidos foram feitos como "só para registro, caso ainda não tenha sido feito".
A resposta honesta é: **um está quase todo feito e falta a tela, um não existe de forma
alguma, e um existe como documento de decisão mas não como mecanismo.** Este adendo
separa os três casos para que nenhum deles seja tratado como se fosse o outro.

---

## 1. Pedido 1 — o Admin cadastrar os requisitos do cliente e do projeto

> *"quero que o sistema permita que o usuário admin cadastre os requisitos do cliente e
> do projeto (exemplo: qual cor não pode utilizar, nome da empresa sempre em maiúscula,
> primeira letra da palavra Cliente em maiúscula, etc)."*

O exemplo dado mistura **duas naturezas diferentes** de requisito, e elas estão em
estágios muito distintos. Vale separar antes de estimar qualquer coisa.

### 1.1 Requisitos de texto — o dado já existe, falta a tela

"Nome da empresa sempre em maiúscula" e "primeira letra de *Cliente* em maiúscula" são
regras de escrita. Desde o **P1.5 fatia 1** (2026-07-28) elas já cabem no modelo real:
tabela `regras_estilo`, tipo `TipoRegra.PADRAO_ESCRITA`, com precedência projeto →
cliente resolvida no banco (RF-014) e congelada por revisão em `regras_snapshot`
(RF-041). A fatia 2 acrescentou `criterios_qualidade` para o que é instrução em texto
livre (tom, público-alvo, exemplos bom/ruim).

**O que impede o Admin de usar isso hoje não é modelagem, é ausência de UI.** Cadastrar
regra exige rodar `scripts/inicializar.py` ou SQL na mão — ou seja, exige um técnico com
acesso ao servidor. Isso já está registrado: é o **P1.6 (CRUD administrativo, RF-002)**.

O efeito prático de deixar o P1.6 para depois é maior do que a tabela de backlog sugere:
o P1.5 tirou as regras do código para o banco, mas para o Admin **a experiência não mudou
nada** — antes precisava de um técnico para editar Python, agora precisa de um técnico
para rodar SQL. O valor do P1.5 só é colhido pelo usuário quando o P1.6 existir.
Registrado aqui como dependência explícita, não como item novo.

### 1.2 Requisitos visuais — não cobertos, e o caminho barato não é o previsto

"Qual cor não pode utilizar" **não** cabe em `regras_estilo`. Nenhum dos cinco valores de
`TipoRegra` é cromático, e — mais importante — essa tabela alimenta exclusivamente o
prompt de revisão de **texto**. Uma regra de cor cadastrada ali seria aceita pelo banco e
simplesmente não produziria apontamento nenhum: o pior tipo de falha, silenciosa e
plausível.

O caderno já prevê isso como **RF-046** (guia visual de referência por cliente/projeto:
posição de logo, paleta, tipografia, margens, tolerâncias), que depende do **P3** inteiro
— renderizar o curso em navegador headless e analisar as capturas com modelo de visão.
Isso é esforço **G** e custo de IA por imagem.

**Só que cor proibida é o caso mais fácil de toda a família visual, e o RF-046 é caro
demais para ele.** Uma paleta proibida é procurável **estaticamente no fonte do pacote**,
sem navegador, sem modelo de visão e sem custo por execução:

| Onde a cor aparece | Como se procura |
|---|---|
| HTML/CSS do SCORM | `#RRGGBB`, `rgb()`, `hsl()` no texto do arquivo |
| PPTX | `<a:srgbClr val="RRGGBB"/>` no XML do slide |
| DOCX | mesma família de atributos no `word/document.xml` |

Isso é a mesma classe de verificação determinística do **P6.2** (integridade estática) já
registrado na v1.5: custo zero, resultado objetivo, sem IA.

**O que esse caminho não pega, e precisa ser dito com clareza:** cor dentro de imagem
raster (PNG/JPG do banner), cor calculada em JavaScript em tempo de execução, e cor que
vem de biblioteca de terceiros e não é da marca. Para esses casos continua valendo o
RF-046/P3. Ou seja, o caminho barato **não substitui** o caro; ele entrega cedo a fatia
que dá para entregar cedo.

> **RF-050 [NOVO] — Regra de marca verificável estaticamente.** O Admin cadastra, por
> cliente/projeto, uma paleta **proibida** e/ou uma paleta **permitida** (lista de cores),
> e o sistema aponta ocorrências localizáveis no fonte do pacote, sem renderizar e sem
> chamar IA. Segue a mesma precedência projeto → cliente do RF-014, entra no
> `regras_snapshot` como qualquer outra regra, e gera apontamento de escopo **Visual** —
> portanto **nunca auto-aplicável** (fronteira já fixada na v1.2 §5: revisão visual não
> gera ajuste automático). Cobertura declarada como parcial de propósito: o relatório
> deve dizer que a verificação é estática, para ninguém ler "nenhuma cor proibida
> encontrada" como "a identidade visual está correta".

Backlog: **P6.5**, esforço **P**, **não** depende do P3.

---

## 2. Pedido 2 — ensinar os parâmetros de revisão da Revvo

> *"quero ensinar quais os parâmetros de revisão da minha empresa o sistema deve seguir."*

> ✅ **IMPLEMENTADO em 2026-07-28** (P1.5 fatia 5, migração `92194d4c9291`). O diagnóstico
> abaixo descreve a situação **no momento do pedido**; ver [v1.6](REQUISITOS-v1.6.md)
> §22–27 para o que foi construído e por quê.

**Este nível não existe hoje, em nenhuma forma.** É o achado mais relevante deste adendo.

Nas duas tabelas criadas pelo P1.5, `cliente_id` é **NOT NULL**: toda regra e todo
critério pertencem obrigatoriamente a um cliente. Não há como cadastrar algo que valha
para todos os clientes. A precedência do RF-014/RF-041 é
`projeto → cliente → guia da revisão → PT-BR geral → sugestão da IA`, e o "padrão da
Revvo" não é nenhum desses cinco: "PT-BR geral" é norma da língua portuguesa, não critério
editorial da casa.

Consequência prática: **o que a Revvo considera uma boa revisão está hoje escrito dentro
do system prompt**, em `app/worker/tasks.py`. Mudar isso significa editar Python e
reiniciar o worker — exatamente o problema que a v1.6 §1 descreveu como "o diferencial era
um mock". A fatia 1 resolveu isso para o cliente e **deixou a casa para trás**. Não por
descuido: ninguém tinha pedido o nível da casa até agora.

### 2.1 A decisão que precisa vir junto: a casa perde ou ganha do cliente?

O caso comum é claro — o cliente é mais específico, então **regra de cliente/projeto vence
regra da casa** quando tratam do mesmo termo, pela mesma lógica de desempate já
implementada e testada na fatia 1.

Mas há uma classe em que o padrão inverso é o certo: uma regra de casa sobre
**inclusividade, acessibilidade ou conformidade** não deveria ser desligada em silêncio
por uma regra de projeto. Por isso o requisito prevê a marca de **não-negociável**, com
uma exigência de comportamento: quando uma regra de projeto colidir com uma regra de casa
não-negociável, o sistema não pode simplesmente escolher — tem de registrar o conflito de
forma visível. A alternativa (escolher em silêncio) é o mesmo defeito que a v1.6 §2 já
identificou na precedência: quando quebra, não há erro nem log, só um apontamento errado
no curso do cliente.

> **RF-051 [NOVO] — Padrão de revisão da casa (nível global).** Regras de estilo e
> critérios de qualidade podem existir **sem cliente**, valendo para todas as revisões de
> todos os clientes. Precedência resultante:
> `projeto → cliente → **padrão da casa** → guia da revisão → PT-BR geral → sugestão da IA`.
> Uma regra da casa pode ser marcada como **não-negociável**; nesse caso ela não é
> sobreposta silenciosamente por regra de cliente/projeto — o conflito é registrado e
> exposto. Cadastro restrito ao Admin (não é configuração de cliente).

### 2.2 Por que isto é barato, e por que vale fazer antes do P1.6

A implementação é um degrau a mais na estrutura que a fatia 1 já construiu e testou:
`cliente_id` passa a anulável nas duas tabelas (nulo = padrão da casa), mais um índice
único parcial para o nível global — pela mesma razão de sempre, `NULL` não é igual a
`NULL` (v1.6 §2.1) — e mais um degrau na resolução em memória. O snapshot do RF-041 já
congela o resultado final, então a auditoria continua respondendo "que regras produziram
este apontamento" sem alteração alguma.

Fazer **antes** do P1.6 tem uma vantagem concreta: a tela de cadastro nasce sabendo que
existem três níveis. Fazer depois significa refazer a tela.

Backlog: **P1.5 fatia 5**, esforço **P**. ✅ Entregue em 2026-07-28 — a previsão de
esforço se confirmou, mas o caminho teve três armadilhas de migração não previstas aqui
(índice por expressão, coluna NOT NULL em tabela com linhas, resíduo de batch abortado);
todas registradas em [v1.6](REQUISITOS-v1.6.md) §25.

### 2.3 O que fica registrado e não deve ser feito no mesmo movimento

É tentador aproveitar e mover o texto do system prompt (tom, instruções gerais, critérios
de qualidade da casa) do código para essa nova tabela de uma vez. **Não faça no mesmo
passo.** A v1.6 §6 já fixou o motivo: qualquer alteração de byte no prompt invalida a
comparabilidade de todo o histórico de medição (US$ 1,25 / 11 min / 821 textos deixa de
ser base válida). A ordem segura é a mesma da fatia 1: primeiro mover **sem alterar
conteúdo**, travar por teste de prompt byte a byte idêntico, e só então começar a editar
o conteúdo — aí sim com medição antes e depois.

---

## 3. Pedido 3 — configurar as diversas APIs por tipo de revisão

> *"quero uma ajuda para configurar as diversas APIs para cada tipo de revisão
> (texto/imagem/etc)."*

### 3.1 O que existe hoje

**Um** provedor, **um** modelo, configuração **global** por variável de ambiente:

| Variável | Papel |
|---|---|
| `ANTHROPIC_API_KEY` | credencial — lida diretamente pelo SDK, o código nunca a manuseia |
| `IA_EFFORT`, `IA_THINKING` | esforço de raciocínio (medido: `medium` cortou 52% do custo) |
| `IA_TAMANHO_LOTE`, `IA_MAX_LOTES` | tamanho do lote e teto de custo por revisão |
| `IA_PARALELISMO` | lotes simultâneos (ganho medido de 4,2×) |

Não existe a noção de "tipo de revisão" na configuração — **porque só existe um tipo**.
Revisão de texto é a única implementada; visual é o P3 (não iniciado) e transcrição é a
fase 2 do P5.3 (nem aprovada).

O documento `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` já responde **qual** fornecedor usar
para cada tarefa e qual a política de retenção de cada um. O que não existe é o
**mecanismo**: um lugar onde se declare "texto → Claude; imagem → tal modelo;
transcrição → tal serviço" e o sistema obedeça.

> **RF-052 [NOVO] — Configuração de provedor e modelo por tipo de revisão.** O sistema
> deve permitir declarar, **por tipo de revisão** (texto, visual, transcrição), qual
> provedor e qual modelo usar, com credencial própria por provedor. A configuração é
> **por ambiente**, não por cliente (ver 3.3). Trocar de provedor não pode exigir alterar
> o código do worker.

### 3.2 Ordem de construção — e por que ela importa

O pedido é fácil de construir *cedo demais*. Campo de configuração para um tipo de revisão
que ainda não existe é campo que não faz nada, e que alguém vai preencher achando que fez.

1. **Agora (esforço P, sem mudança de comportamento).** Extrair a chamada de IA do
   `tasks.py` para uma camada fina (`app/services/ia.py`) com a interface que o worker já
   usa de fato, e nomear a configuração de texto: `IA_TEXTO_PROVEDOR`, `IA_TEXTO_MODELO`.
   Um único provedor implementado (Anthropic), zero mudança de comportamento, travado pelo
   mesmo teste de prompt byte a byte idêntico da fatia 1. É o que torna os passos 2 e 3
   possíveis sem reescrever o worker.
2. **Quando o P3 existir.** `IA_VISUAL_PROVEDOR`/`IA_VISUAL_MODELO` apontam para o modelo
   de visão. Antes do P3, não há o que configurar.
3. **Se a fase 2 do P5.3 for aprovada.** `IA_TRANSCRICAO_*` — e aí sim há decisão real de
   fornecedor (Whisper, AWS Transcribe, Google), porque a API da Claude não transcreve
   áudio.

### 3.3 Duas restrições que precisam ficar registradas agora

**Por ambiente, não por cliente.** É tentador permitir que cada cliente escolha seu
provedor. Isso multiplica a matriz de teste (cada combinação provedor × tipo de revisão
vira um caminho a validar) e amplia a superfície de vazamento — conteúdo de cliente
passando por fornecedores diferentes conforme um campo de cadastro. Se algum dia um
cliente exigir provedor próprio por contrato, trate como exceção deliberada, com decisão
registrada, não como campo de tela.

**Cada provedor novo é um contrato novo, não uma configuração.** Política de retenção,
uso para treinamento e jurisdição dos dados mudam por fornecedor — é o assunto inteiro do
`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`. Acrescentar um provedor é decisão de negócio e
de segurança; o RF-052 só garante que, **depois** de decidida, ela não custe uma
refatoração.

**Efeito colateral sobre o P0.12.** O teto e o alerta de custo de IA hoje pressupõem um
provedor só. Com mais de um, o teto precisa ser por provedor — senão o alerta de custo
mede metade da conta. Registrado como dependência do P0.12, não como item separado.

Backlog: nova seção **P7**, itens P7.1 a P7.3.

---

## 4. Resumo — o que este adendo gerou

| Pedido | Situação real | Registro |
|---|---|---|
| Cadastrar requisito **de texto** do cliente/projeto | Modelo pronto (P1.5 fatias 1 e 2); **falta a tela** | Nenhum item novo — é o **P1.6**, cuja prioridade sobe: sem ele o P1.5 não chega ao usuário |
| Cadastrar requisito **de cor/marca** | Não coberto; o previsto (RF-046) depende do P3 inteiro | **RF-050** + backlog **P6.5** (verificação estática, esforço P, sem P3) |
| Parâmetros de revisão **da Revvo** | ✅ **Feito em 2026-07-28** — era o único que não existia de forma alguma (`cliente_id` era NOT NULL) | **RF-051** + backlog **P1.5.5** ✅ · implementação em [v1.6](REQUISITOS-v1.6.md) §22–27 |
| APIs por tipo de revisão | Documento de decisão existe; **mecanismo não** — um provedor global no `.env` | **RF-052** + backlog **P7.1–P7.3** |

## 5. O que este adendo deliberadamente **não** decide

- **Não define a paleta** de nenhum cliente — isso é cadastro, não requisito.
- **Não escolhe fornecedor** de visão ou de transcrição: depende do P3 existir e da fase 2
  do P5.3 ser aprovada.
- **Não altera o system prompt**, nem propõe alterar. Ver §2.3.
- **Não estima prazo.** Os esforços marcados (P) são de implementação, e três dos quatro
  itens dependem de decisões que ainda não foram tomadas.
