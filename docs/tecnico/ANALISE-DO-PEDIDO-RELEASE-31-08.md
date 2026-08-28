# Análise do pedido de release candidate para 31/08

> **Data: 2026-08-28.** Análise do
> [PEDIDO-RELEASE-CANDIDATE-31-08.md](PEDIDO-RELEASE-CANDIDATE-31-08.md), feita
> **antes de escrever qualquer linha de implementação**, como o próprio pedido
> manda: *"confronte toda afirmação relevante com o código atual"*.
>
> Estado no momento da análise — branch `master`, HEAD `827966f`,
> `git status --short`: dois `.pdf` de `docs/produto/` modificados **antes**
> desta sessão (não são meus; ficam intocados) e este par de documentos novo.

## 1. Veredito sobre o diagnóstico do pedido

**Os sete P0 estão certos no diagnóstico.** Confrontei cada afirmação factual
com o código e nenhuma se mostrou falsa. Dois deles estão até **subestimados** —
o P0.1 e o P0.2 —, e isso está detalhado abaixo com arquivo e linha.

Isso é incomum e vale dizer: auditorias externas anteriores a este projeto
tiveram alegações falsas nas consequências (a de 2026-08-15 teve *duas*, ver
[v4.0](../requisitos/REQUISITOS-v4.0.md)). Esta não teve.

| Item | Diagnóstico do pedido | Confronto com o código |
|---|---|---|
| P0.1 aprovação em massa | correto | **subestimado** — ver §2.1 |
| P0.2 cobertura visual | correto | **subestimado** — ver §2.2 |
| P0.3 limitação de PPTX | correto | ver §2.3 |
| P0.4 entrada por URL | correto | ver §2.4 |
| P0.5 processamento concorrente | correto | ver §2.5 |
| P0.6 revisão dupla | correto no fato, **conflita com decisão de ontem** | ver §2.6 |
| P0.7 caminho completo | correto | ~60% já existe — ver §2.7 |
| P1.1 retenção de auditoria | correto | ver §3.1 |
| P1.2 custo por revisão | correto | ver §3.2 |
| P1.3 limites de compactado | **parcialmente** já feito | ver §3.3 |

## 2. Os P0, um a um, contra o código

### 2.1 P0.1 — a barreira de massa não existe, e o dano é maior que o descrito

**Confirmado, e o pedido descreve menos do que acontece.**

- `Apontamento.permite_aprovacao_em_massa` existe
  ([models.py:1640](../../app/db/models.py)) e tem **zero consumidores** fora do
  próprio teste. `grep` na árvore inteira devolve o modelo e
  `testar_politica_aplicacao.py`. Mais nada.
- `POST /revisoes/{id}/triagem` ([relatorio.py:467](../../app/api/routers/relatorio.py))
  faz `apontamento.status = dados.status` para **todos** os alvos, sem consultar
  a política uma única vez.

O que o pedido **não** diz, e que é a parte cara:

```python
# app/services/politica_aplicacao.py
@property
def pode_ser_aplicado(self) -> bool:
    return self.nivel in (INDIVIDUAL, EM_MASSA)
```

`pode_ser_aplicado` é `True` para **INDIVIDUAL também**. Na geração do pacote o
sistema vê apenas `status == Aceito` e `auto_aplicavel == True` — ele **não tem
como saber se aquele "Aceito" saiu de um clique individual ou de um lote**.
Consequência: um apontamento de nível `individual`, aceito em massa, **é escrito
no arquivo do cliente**. Medido no APL-1 (2026-08-14), dos 2.230 apontamentos do
banco: **514 são `individual`** contra 120 `em_massa`.

Ou seja: o nível `individual` **não tem mecanismo nenhum hoje** — é um rótulo. E
o teste que existe para ele é:

```python
checar("permite_aprovacao_em_massa existe no modelo",
       hasattr(Apontamento, "permite_aprovacao_em_massa"))
```

`hasattr`. É **exatamente** a armadilha que este projeto nomeou no FEAT-13
(*"`progresso.tocar()` criado sem chamador — e o teste de `hasattr` foi o que
deixou passar"*), repetida no módulo que foi escrito para ser a barreira final.

**Consequência de projeto:** consertar isso não é só ler a política no endpoint.
Para o nível `individual` valer, a aceitação precisa registrar **como** foi
tomada — senão a barreira do endpoint é contornável pela ordem das chamadas
(aceitar em massa itens `em_massa`, depois aceitar em massa os `individual` num
segundo lote é impedido; mas aceitar item a item via rota individual sem olhar,
não). Há duas saídas, e a escolha é de produto:

- **(a)** o endpoint de massa recusa `individual` e a rota individual continua
  aceitando — simples, é o que o pedido descreve, e resolve o caso real (o
  MED-2: 210 decisões saídas de ~4 cliques);
- **(b)** além disso, gravar a procedência da decisão no apontamento, para o
  relatório poder distinguir "julgado" de "aprovado em lote". Custa uma coluna.

O pedido pede (a). **(a) é suficiente para o lançamento** e é o que eu faria.

### 2.2 P0.2 — a cobertura declara "renderizadas" a partir da CAIXA MARCADA

**Confirmado, verbatim, e é o defeito mais grave em aberto.**

```python
# app/services/cobertura.py, ~linha 344 e ~369
if _telas_pedidas(revisao):
    revisado.append("As telas do curso, renderizadas em navegador a partir do pacote.")
```

E `_telas_pedidas` lê **só** o `escopo_json`:

```python
return bool(revisao.escopo_pedido({"telas": _visual_ligado()})["telas"])
```

Então: navegador ausente, renderização falhando, zero telas capturadas, todos os
lotes visuais perdidos — em qualquer desses casos a coluna **"o que foi
revisado"** afirma que as telas foram renderizadas e analisadas.

Isto é a família de 2026-08-02 (*"ausência de achado não é aprovação"*) **dentro
do módulo que foi criado para preveni-la**. O `aviso_visual` que o módulo tem
cobre o caso vizinho (aba vazia) e não cobre este.

O pedido está certo inclusive na lista de estados a distinguir. Observação
minha: o worker **já sabe** quase tudo isso em tempo de execução (`telas_ia`,
`visual_parcial`, o teto `IA_VISUAL_MAX_TELAS`, o descarte por rolagem do
`RENDER_CORTE_MAXIMO`) — o que falta é **persistir**. É o mesmo desenho do
`passadas_json` que fizemos ontem, e pela mesma razão: sem registro, a cobertura
teria de afirmar uma constante.

### 2.3 P0.3 — a caixa "Telas" não é desabilitada, e a frase exigida não existe

**Confirmado.** Não há nenhum `disabled` ligado a formato em `app/static/app.js`.
Existe um aviso genérico (`atualizarAvisoEscopo`) que diz que *"Telas não faz
nada num material que não traz capturas"* — genérico, não nomeia PPTX, e aparece
antes do envio; a cobertura específica só chega **depois** da revisão.

O backend já é conservador (`_montar_telas` devolve lista vazia para PPTX e não
custa nada), então o risco não é gasto: é **promessa**. A frase que o pedido
exige não existe em lugar nenhum da árvore.

### 2.4 P0.4 — não existe chave para desligar a entrada por URL

**Confirmado.** Há limites (`BAIXADOR_MAX_ARQUIVOS`, `BAIXADOR_MAX_BYTES`,
`BAIXADOR_PROFUNDIDADE`, `BAIXADOR_TIMEOUT`, `BAIXADOR_HOSTS`) e **nenhuma chave
de habilitação**. `POST /api/v1/upload/url` responde sempre.

**Reforço que o pedido não usa, e ele é decisivo:** a entrada por link **já foi
descartada como produto** — decisão do responsável em 2026-08-01, registrada na
[v2.0 §4.3](../requisitos/REQUISITOS-v2.0.md) e no `CLAUDE.md`. É código vivo de
uma funcionalidade que o produto não quer. Desligar por padrão não perde nada
que alguém tenha pedido, e tira do perímetro o único ponto do sistema em que **o
servidor busca um endereço fornecido pelo usuário**. É o P0 de melhor relação
risco/esforço da lista.

### 2.5 P0.5 — a tarefa de processamento tem `if status`, não reivindicação

**Confirmado.** A única guarda em `processar_scorm_task` é:

```python
if revisao.status in (StatusRevisao.CONCLUIDO, StatusRevisao.CONCLUIDO_PARCIAL):
```

Uma leitura de status. O M14 (2026-08-15) implementou reivindicação atômica por
`rowcount` — mas **na aplicação de ajustes** (`POST /aplicar`), não no
processamento. `_reivindicar` existe só em `services/reconciliador.py` (M15).

Então duas entregas concorrentes da mesma tarefa, ou um redelivery do Celery
durante `REVISANDO_IA`, produzem **duas execuções pagando IA sobre a mesma
revisão**. O M17 protege o *estado* (terminal não regride); não protege a
*execução*.

A ressalva final do pedido é a parte mais madura dele e eu subscrevo: **se não
couber uma solução com lease e recuperação, registrar como bloqueador é melhor
que uma trava superficial** — uma trava sem expiração troca "custo dobrado" por
"revisão presa para sempre", que é pior e mais difícil de diagnosticar.

### 2.6 P0.6 — o fato está certo; a ação pedida conflita com a decisão de ontem

O pedido diz: *"preferir uma passada como padrão de lançamento, **salvo decisão
expressa e documentada do responsável**"*.

**Essa exceção já está satisfeita.** A revisão dupla nasceu **ontem**
(2026-08-28, commit `884ca71`), por decisão expressa do responsável nesta mesma
conversa, entre três alternativas apresentadas com custo declarado, e está
documentada na [v4.6](../requisitos/REQUISITOS-v4.6.md) e no `CLAUDE.md`.

Mas o pedido acerta em duas coisas que **não** estão feitas:

1. **"Achados divergentes não podem ganhar automaticamente confiança equivalente
   aos concordantes."** Hoje ganham. `_unir_passadas` devolve **uma lista
   plana**; `concordantes` e `divergentes` são apenas **contados** em
   `passadas_json`. O apontamento em si não carrega se foi confirmado por uma
   passada ou por duas, e a triagem não os distingue. Isso é um buraco real, e
   é meu — de ontem.
2. **O custo dobrou e não entra em nenhuma estimativa** (ver §3.2).

**Decisão que preciso do responsável:** manter duas passadas (a decisão de
ontem) e fechar o buraco (1), ou recuar para uma passada no lançamento e medir
depois? As duas são defensáveis. Minha recomendação está na §5.

### 2.7 P0.7 — cerca de 60% já existe

`testar_e2e` (139 verificações) já atravessa o caminho inteiro com dublê, sem
Celery, Redis, banco real ou IA. Cobre hoje: **PPTX**, **DOCX** (com reexpansão
de ocorrências), **SRT**, **resultado parcial**, **falha total**, **redelivery**
(§8, M14), **aplicação única concorrente**, **caminho de volta**, configuração
que chega ao worker, versão do prompt, revisão dupla e a decisão B.

**Falta**, da lista do pedido: SCORM/HTML, cancelamento, original ausente,
conflito de âncoras, conteúdo divergente, **aplicação recusada pela política**
(que é o teste 7 do P0.1), autorização entre projetos e **cobertura visual
solicitada e não executada** (que é o teste do P0.2).

Note que os dois testes que mais importam nesta lista são exatamente os dos dois
maiores P0 — o que é coerente, e significa que P0.7 não é um item separado: é o
fecho de P0.1 e P0.2.

## 3. Os P1

### 3.1 P1.1 — correto, e há uma armadilha de nome

`auditoria.limpar_expirados(db, aplicar=False)`
([auditoria.py:71](../../app/services/auditoria.py), 180 dias) tem **zero
chamadores**.

**A armadilha:** existe uma função **homônima** em `scripts/limpeza.py:138` que
apaga **revisões expiradas** e é chamada normalmente. Quem procurar por nome
encontra chamadores e conclui, errado, que a retenção de auditoria está ligada.
Duas funções com o mesmo nome e propósitos diferentes é um defeito por si só —
ao integrar, vale renomear uma das duas.

### 3.2 P1.2 — correto: o teto é MENSAL por provedor, não por revisão

`services/custos.py` soma **o mês corrente por provedor** e bloqueia o upload em
100%. Não existe teto por revisão nem estimativa de pior caso antes de gastar. O
único freio por revisão é `IA_MAX_LOTES` (que corta e marca parcial).

Com a revisão dupla, o pior caso por revisão **dobrou** e nada no sistema
reflete isso. O pedido está certo, e este item ficou mais relevante ontem.

### 3.3 P1.3 — parcialmente feito

Já existem: **total descompactado** (`MAX_EXTRACTED_BYTES`, contado em **bytes
reais** que saem do stream DEFLATE, não pelo `file_size` declarado — achado S.1)
e **anti-slip** (`_validar_caminhos`). Faltam: **quantidade de membros**,
**profundidade de caminho**, **tamanho por membro** e **razão de compressão**.

O pedido pede para "manter anti-slip e contagem de bytes reais" — eles já estão
lá, então este item é menor do que parece.

## 4. O que eu acrescento ao pedido

Três observações que o pedido não faz e que mudam o plano.

### 4.1 Cinco dos sete P0 são a MESMA família

P0.1, P0.2, P0.5 e, em parte, P0.6 e P0.3 são todos **"o sistema afirma mais do
que sabe"**:

- P0.1 — "aceito" afirma julgamento que não houve;
- P0.2 — "renderizadas" afirma execução que não houve;
- P0.5 — `if status` afirma exclusividade que não há;
- P0.6 — a união afirma confiança igual para achados desiguais;
- P0.3 — a tela deixa supor revisão gráfica que não existe.

Isso é a família que este projeto persegue desde 2026-08-02 e que a v4.5 já
tinha encontrado três vezes num levantamento só. **Não é coincidência: é o modo
de falha característico deste sistema**, e vale tratar como um bloco, com o
mesmo critério de aceite — *nenhuma afirmação da tela pode vir de intenção;
tem de vir de registro de execução*.

### 4.2 Duas regras do pedido conflitam com regras vigentes do projeto

- **"Não faça push"** contraria a regra permanente do `CLAUDE.md` (*"Commit e
  push fazem parte do processo"*, vigente desde 2026-08-02). Para este ciclo o
  pedido vence — mas o preço precisa estar claro: o trabalho fica **só nesta
  máquina**, sem os dois espelhos, até a auditoria terminar. Se o Codex precisar
  do commit por outro caminho que não este disco, isso trava.
- **"Não use banco real"** muda o procedimento de migração. Ontem eu apliquei a
  migração `2f9513b8ad2c` no `scorm_review.db` de desenvolvimento (com backup e
  prova de reversibilidade numa cópia). Sob esta regra, **nenhuma migração nova
  toca esse arquivo** — só cópias descartáveis. Isso é uma restrição a mais,
  não um problema, mas muda o passo a passo e precisa ser dito.

### 4.3 O prazo é o maior risco, e ele não está no pedido

Hoje é **sexta, 28/08**. O lançamento é na **madrugada de segunda, 31/08**, e
ainda há a auditoria do Codex **depois** da entrega, com correção de bloqueadores
**depois** disso.

Os sete P0 não têm o mesmo tamanho:

| P0 | Esforço | Risco de não caber |
|---|---|---|
| P0.4 URL desligada | pequeno | baixo |
| P0.3 PPTX explícito | pequeno | baixo |
| P0.6 divergentes declarados | pequeno-médio | baixo |
| P0.1 barreira de massa | **médio** | médio |
| P0.2 cobertura por execução | **médio-grande** (migração + telemetria) | **alto** |
| P0.5 reivindicação com lease | **grande** | **alto** |
| P0.7 oito cenários E2E novos | **grande** | **alto** |

**P0.2, P0.5 e P0.7 somados não cabem com folga**, e os três são justamente os
que não admitem solução superficial — o próprio pedido diz isso do P0.5.

## 5. Recomendação

**Ordem que eu seguiria**, se autorizado a executar:

1. **P0.4** e **P0.3** primeiro — são baratos, fecham risco e promessa, e
   entregam valor mesmo se o resto atrasar.
2. **P0.1** — a barreira no servidor, com os 7 testes exigidos (o teste 7 fecha
   parte do P0.7).
3. **P0.2** — com persistência de execução visual, migração linear e o teste da
   "cobertura solicitada e não executada" (fecha outra parte do P0.7).
4. **P0.6** — marcar divergentes; pequeno depois do P0.2 porque reusa o mesmo
   desenho de registro.
5. **P0.5** — por último entre os P0, com decisão consciente: **se não couber
   uma reivindicação com lease e recuperação, registrar como bloqueador** e
   lançar o piloto com a mitigação operacional (um worker só, que é a
   configuração atual em `--pool=solo`).
6. **P1** só se sobrar tempo; **P1.4** (documentação) é o único P1 que eu
   trataria como quase-P0, porque o pedido proíbe prometer o que não existe.

**Sobre a revisão dupla (P0.6):** minha recomendação é **manter duas passadas** —
a decisão é de ontem, é expressa e está documentada, que é exatamente a exceção
que o pedido prevê — **e fechar o buraco dos divergentes**. Recuar para uma
passada agora jogaria fora uma decisão tomada com custo declarado, e a
insegurança que o pedido aponta (falta de medição) não se resolve recuando: se
resolve medindo, o que exige chamada paga e autorização.

**Sobre o veredito final:** com P0.1, P0.2, P0.3 e P0.4 fechados, e P0.5 fechado
**ou formalmente registrado como bloqueador aceito**, o veredito que eu daria é
**GO apenas para piloto controlado** — nunca GO pleno, porque o alerta de
autenticação do próprio pedido (token em `localStorage`, sem revogação de
sessão, sem HTTPS) continua valendo e não é deste ciclo.

## 6. O que preciso decidido antes de executar

1. **Revisão dupla:** manter 2 passadas (recomendado) ou recuar para 1?
2. **P0.5:** autorizo gastar o tempo numa reivindicação com lease, ou registro
   como bloqueador aceito e mitigo com worker único?
3. **Escopo realista:** posso cortar P0.7 para os cenários que fecham P0.1 e
   P0.2, deixando os outros seis para depois do lançamento?
4. **Push:** confirmo que fica tudo local até a auditoria — contrariando a regra
   permanente do projeto?
