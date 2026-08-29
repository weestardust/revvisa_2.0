# O piloto controlado de 31/08/2026

> **Escrito em 2026-08-28**, a pedido do responsável, que confirmou na mesma
> conversa: *"na segunda o piloto é controlado"*.
>
> Este documento existe porque **"controlado" não pode ser um adjetivo**. Se
> não disser quem entra, o que se olha, como se para e quando acaba, é só
> "lançamento com cautela" — que não é uma decisão, é uma esperança.
>
> O que o sistema faz e não faz está no
> [CAPACIDADES-RELEASE-31-08.md](CAPACIDADES-RELEASE-31-08.md). Aqui está
> **como operá-lo na primeira semana**.

## 1. A definição, em uma frase

O piloto é controlado quando **cada risco que ficou aberto tem uma contenção
que funciona — e todas essas contenções dependem de o grupo ser pequeno e
conhecido.**

Não é cautela genérica. É que as contenções abaixo **deixam de funcionar** com
acesso aberto, e é por isso que a escala é parte do desenho, não um detalhe.

## 2. Por que controlado: os quatro riscos e o que os contém

### 2.1 A sessão — o buraco é menor do que parece, e o que falta é detecção

O alerta do pedido de release está certo: o token vive no `localStorage` e não
há como invalidar **um token específico**. Mas a frase "não há revogação de
sessão" está incompleta, e a diferença muda a avaliação do risco:

**Desativar o usuário tem efeito imediato.** O objeto `Usuario` é relido do
banco a cada requisição e `is_active` é checado ali
([dependencies.py:98](../../app/api/dependencies.py)). Um JWT
criptograficamente válido para de servir na requisição seguinte — devolve 403,
não 200.

E o token dura **60 minutos** por padrão
([security.py:55](../../app/core/security.py)).

Então o pior caso de um token vazado é **60 minutos** — ou **zero**, se a conta
for desativada, o que é mais rápido que esperar o vencimento.

**A alavanca existe. O que falta é saber que precisa puxá-la.** Com um grupo
conhecido, alguém percebe e avisa. Com acesso público, ninguém percebe. **O que
a escala pequena compra não é uma defesa técnica melhor: é detecção.**

### 2.2 Nada deste ciclo rodou com IA real

Este é o motivo mais forte, e o mais desconfortável de escrever.

As 2.684 verificações da suíte são **todas de custo zero**. Não foram
exercitados com dinheiro de verdade:

| O quê | Por que importa |
|---|---|
| o **lease** do P0.5 | decide se duas execuções concorrem; só rodou com dublê e PostgreSQL efêmero |
| a **barreira de massa** do P0.1 | decide **o que é escrito no arquivo do cliente** |
| a **revisão dupla** | o custo dobrado é certo; o ganho é estimado |
| o **ORT-1** (anterior a este ciclo) | produz `objetivo=True`, ou seja **é gravado direto no pacote**, e nunca rodou numa revisão paga |

A contenção é **conferir à mão o pacote entregue nas primeiras revisões**. Isso
não escala — e é exatamente por isso que o piloto é pequeno.

### 2.3 O modo de falhar que já aconteceu não é do código

No caso do Santander, a revisão rodou no projeto do **"Cliente Demonstração"**
porque o cliente real estava cadastrado com zero projetos e zero regras. O
sistema funcionou perfeitamente — aplicando o conjunto de regras errado, e sem
nada indicando isso na tela.

Nenhum teste automatizado pega esse caso. **Só rotina de primeira semana pega.**

### 2.4 O custo

A revisão dupla dobrou o custo por revisão, e o ganho não foi medido. O teto
mensal existe e bloqueia em 100%, mas ele age **depois**. A contenção é volume
baixo mais alguém olhando o painel — as duas coisas que só existem num piloto.

## 3. Como: antes de abrir

Uma vez só, na ordem. Os quatro primeiros são do Kinder; os demais, de quem
opera.

| # | Passo | Por quê |
|---|---|---|
| 1 | **HTTPS ligado** | sem ele o token trafega em claro e o resto da conversa não importa |
| 2 | PostgreSQL e Redis persistente | o sistema é testado nos dois motores a cada push |
| 3 | `alembic upgrade head`, **uma vez**, antes de receber tráfego | duas instâncias migrando em paralelo é o cenário que corrompe banco |
| 4 | As variáveis da §4 do [PEDIDO-DE-INFRAESTRUTURA.md](../tecnico/PEDIDO-DE-INFRAESTRUTURA.md) | **use a versão corrigida em 28/08**: os números antigos do Celery deixam o `visibility` abaixo do `hard` |
| 5 | **Primeiro admin por `python -m scripts.criar_admin`** | senha por terminal. **Nunca** o `inicializar.py`, que semeia senha publicada e um catálogo fictício ao lado do cliente real |
| 6 | **Cadastrar o cliente real e o projeto ANTES da primeira revisão** | é a lição da §2.3, e é o passo que ninguém lembra |
| 7 | Conferir `GET /api/v1/capacidades` | a entrada por URL tem de vir **desligada**. Se vier ligada em produção, pare: a chave foi definida por engano |
| 8 | Conferir o **pior caso por revisão** no painel de custos do Admin | se estiver acima do teto mensal, a configuração precisa mudar **antes** do primeiro uso |

## 4. Como: quem entra

**Contas nomeadas, criadas uma a uma por quem opera.** Sem autocadastro, sem
link de convite, sem conta compartilhada — conta compartilhada destrói a
trilha de auditoria e destrói a alavanca da §2.1, porque desativá-la tira todo
mundo.

**Sugestão de sequência:**

1. **Só você**, nas primeiras revisões reais. É quando o risco da §2.2 é maior
   e a conferência à mão é obrigatória.
2. Depois, os revisores, **um por vez**, cada um com a primeira revisão
   acompanhada.

O limite de **3 revisões simultâneas por usuário**
([upload.py:84](../../app/api/routers/upload.py)) já segura o volume por conta,
e não precisa ser mexido.

**Ainda não existe "trocar a própria senha"** — a redefinição é só pelo Admin.
Com duas ou três pessoas isso é aceitável; é uma das razões de o grupo ser
pequeno, e está na lista do que falta.

## 5. Como: o que olhar, todo dia da primeira semana

Cinco coisas, em ordem de valor:

1. **O quadro de cobertura de cada revisão.** É ele que distingue *"não achou
   nada"* de *"não olhou"* — a família de defeito mais cara deste sistema
   (2026-08-02: *"ausência de achado não é aprovação"*). Desde o P0.2, se a
   análise de telas foi pedida e não executou, o quadro diz **qual** foi o
   motivo em vez de calar.
2. **Revisões que terminam `Concluído Parcial`.** Desde o M18 a causa vem
   junto. **Parcial sem causa é sinal de que algo escapou.**
3. **O painel de custos:** consumido no mês contra o teto, e o pior caso por
   revisão. Se o consumido crescer mais rápido que o número de revisões, a
   revisão dupla está custando mais que o estimado — e esse é o número que
   fecha a pendência da §2.4.
4. **O pacote entregue, aberto à mão**, nas primeiras revisões. É a única
   forma de pegar o ORT-1 escrevendo errado. Não é opcional na primeira semana.
5. **A trilha de auditoria**, uma vez por dia. Quem entrou, quem triou, quem
   baixou.

## 6. Como parar

Três botões, do mais fino ao mais grosso. Vale conhecê-los **antes** de
precisar.

| Alcance | Como | Efeito |
|---|---|---|
| **Uma pessoa** | desativar o usuário no Admin | **imediato**, na requisição seguinte (§2.1) |
| **Uma revisão em andamento** | cancelar na tela | o lote em curso é pago, os seguintes **não**. É interrupção de custo, não de rótulo |
| **Tudo** | derrubar o serviço (lado do Kinder) | nenhum dado se perde; o worker retoma pela reentrega da fila |

Um quarto, que age sozinho: o **teto mensal** recusa o upload em 100% do valor
configurado, com mensagem clara.

## 7. Quando o piloto acaba

Piloto sem critério de saída vira estado permanente. Estes são propostos, não
decididos — quem fecha é o responsável.

### Vira liberação geral quando

- **10 revisões reais** concluírem sem intervenção manual;
- o **custo real medido** bater com a estimativa do painel;
- a **revisão dupla for medida** — ganho real contra custo dobrado. Exige
  chamada paga e autorização expressa;
- a **decisão sobre sessão** estiver tomada (o M20: cookie `HttpOnly`, cujo
  gatilho é o próprio HTTPS que sobe agora);
- houver **ao menos uma revisão com as regras de um cliente real**, conferida à
  mão de ponta a ponta.

### Aborta imediatamente se

- um ajuste for escrito **errado** no pacote de um cliente;
- o custo real divergir muito da estimativa;
- houver **qualquer acesso que não se consiga explicar**.

## 8. O que este documento não resolve

- **Não existe guia do revisor.** Quem usar o sistema na segunda depende de
  quem opera explicar. Com grupo pequeno, dá; é mais uma razão para o grupo ser
  pequeno.
- **O navegador foi testado formalmente em um só** (P0.10). Combine qual o
  grupo vai usar.
- **A tela de Cadastro rola de lado em 320 px** (A11Y-1, defeito conhecido e
  declarado). Não afeta o uso em desktop.
