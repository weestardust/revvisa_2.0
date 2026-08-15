# Adendo v4.0 — A auditoria externa conferida no código, e a primeira fatia (M14)

> Data: **2026-08-15** (noite)
> Origem: pedido do responsável — avaliar a estratégia proposta por uma ferramenta
> externa (6 fases para homologação/produção, baseada em auditoria própria dela),
> fundi-la nos planos existentes e executar. Aprovação explícita na conversa:
> *"Sendo assim, pode seguir."*
> Custo de IA: **zero**. Nenhuma chamada paga.

---

## 1. O método antes do mérito: cada alegação foi conferida no código

A regra da casa — não presumir que auditoria descreve o código atual — valeu
também para a auditoria dos outros. Resultado das alegações centrais, com
evidência de arquivo e linha colhida antes de qualquer decisão:

| Alegação da auditoria externa | Veredito |
|---|---|
| `POST /aplicar` sem transição atômica | **CONFIRMADA** — virou o M14, executado nesta rodada |
| Redelivery duplica `AjusteAplicado` e auditoria | **FALSA** — delete-before-insert deliberado (W.1/W.3) e o worker não grava auditoria |
| Commit→`.delay()` deixa revisão Pendente para sempre | **PARCIAL** — os dois uploads já tratam `.delay()` falho; o resíduo virou o M15 (reconciliador) |
| Cancelamento persistido só no Redis | **PARCIAL** — o status vai ao banco; o furo real é o worker sobrescrever estado terminal (M17) |
| Sem retry classificado | **PARCIAL** — retentativa por lote existe; é assimétrica entre provedores (M18) |
| Sem validação de startup/ambiente | **CONFIRMADA** — M19 |

**A decisão estrutural: fundir, não duplicar.** Os itens reais viraram
**M14–M20** do [PLANO-DE-PRODUCAO.md](../tecnico/PLANO-DE-PRODUCAO.md), com as
correções de diagnóstico registradas dentro de cada item — para o plano nunca
mandar consertar o que já existe. Outbox transacional foi **recusado por
desproporção** (o M15 é um reconciliador); a Fase 5 da proposta (documento
programático em DOCX) ficou **fora** — funcionalidade nova não entra em rodada
de infraestrutura; e a ordem pôs **M17 antes de M15/M16**, porque quem escreve
estado precisa da escrita condicional primeiro.

## 2. M14 executado — a aplicação passou a ser única (✅)

O defeito confirmado: o endpoint lia, checava e enfileirava **sem escrever
estado**; quem gravava `APLICANDO_AJUSTES` era o worker, depois do `.delay()`.
Duas requisições na janela geravam duas tarefas sobre a **mesma pasta fixa**
(`aplicar_<id>`), com o `limpar_pasta` de uma apagando o trabalho da outra.

Três proteções, em `revisoes.py` e `tasks.py`:

- **reivindicação atômica no endpoint** — `UPDATE ... WHERE status IN
  (Concluido, Concluido Parcial)` conferindo linhas afetadas. Dez pedidos
  concorrentes: um 202, nove 409, **uma** tarefa (medido na §8 do `testar_e2e`,
  com threads de verdade);
- **guarda de redelivery na tarefa de aplicação** (espelho da guarda do
  `processar`): reentrega com revisão já terminal não regenera o pacote que o
  usuário pode estar baixando; `GERANDO_PACOTE` segue reprocessável;
- **fila indisponível depois da reivindicação devolve o estado anterior** —
  senão a revisão ficaria presa em `APLICANDO_AJUSTES` sem tarefa nenhuma até o
  watchdog dos 45 minutos.

**A prova por mutação foi a mais limpa possível:** com o M14 **inteiro
revertido** (o código original), as seções 1–7 do `testar_e2e` ficam **verdes**
e só a seção 8 nova acusa, com 6 falhas — demonstração de que o defeito passava
por toda a suíte existente. A mutação da reversão é acusada pela 8e.

**Números:** `testar_e2e` 107 → **120**; suíte completa **32/32 verde**;
cobertura **84,2% → 84,4%**.

## 3. O tropeço da rodada foi do arnês — e passou por TRÊS diagnósticos errados

1–2 dos 10 fios concorrentes da seção nova morriam de forma **intermitente**.
O diagnóstico errou duas vezes com a mesma forma — deduzir em vez de capturar:

1. *"É lock do SQLite (promoção de trava)"* → separei a transação de escrita no
   endpoint (mudança que **fica**, por ser higiene correta de transação, mas o
   comentário original atribuía a ela uma medição que não era dela — corrigido);
2. *"É o journal mode"* → levar o arnês para WAL **quebrou tudo**: PRAGMA por
   conexão SQLAlchemy entra em transação (autobegin — **a armadilha exata do
   BD-1**, agora cometida por mim);
3. Só quando a exceção foi **capturada e impressa** em vez de deduzida apareceu
   a verdade: `InvalidRequestError: concurrent operations are not permitted` —
   o commit do próprio teste expirava o `usuario` da **sessão compartilhada do
   arnês** (`expire_on_commit`), e os dez fios disparavam dez lazy-loads
   concorrentes na mesma sessão. `db.refresh(usuario)` antes dos fios; **cinco
   execuções seguidas verdes**.

A lição, já conhecida da casa e reaparecida em forma nova: **alarme
intermitente não se explica por plausibilidade — se captura**. O detalhe da
checagem passou a imprimir a exceção de cada fio morto, para o próximo flake
chegar com nome.

## 4. O que fica pendente, com ordem

| Fatia | O quê | Situação |
|---|---|---|
| **M17** | estados terminais não regridem + cancelamento relido do banco | próxima |
| **M15** | reconciliador da publicação (depende do M17) | planejada |
| **M16** | `visibility_timeout` + time limits | planejada |
| **M18** | retentativa simétrica + causa na perda parcial | planejada |
| **M19** | validação de startup + `APP_ENV` + `release_id` | planejada |
| **PRO-3 / Etapa 8** | trilha de qualidade (autorizada, ~US$ 2,30 + 3–5) | paralela, antes da homologação |

**Achado de lado, não mexido:** uma revisão `Concluido Parcial` que gera pacote
termina como `Concluido` — o marcador de parcialidade some da tela depois da
aplicação (`tasks.py`, ramo de sucesso e de `ErroPacote`). Pré-existente, fora
do escopo do M14; fica registrado para decisão.
