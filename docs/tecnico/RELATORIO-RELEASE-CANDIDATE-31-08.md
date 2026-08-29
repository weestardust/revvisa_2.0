# Relatório do release candidate de 31/08/2026

> **Data: 2026-08-28.** Entrega dos 18 itens exigidos pela §"Entrega
> obrigatória" do
> [PEDIDO-RELEASE-CANDIDATE-31-08.md](PEDIDO-RELEASE-CANDIDATE-31-08.md).
> Destinatário: o responsável pelo projeto e, em seguida, a auditoria
> independente do Codex sobre o commit estável nomeado na §2.

## 1. Veredito

**GO apenas para piloto controlado.** Não GO pleno.

Os sete P0 estão fechados e os quatro P1 também. O que impede o GO pleno não é
deste ciclo e o próprio pedido o nomeia: o token de autenticação vive no
`localStorage` e o sistema nasce exposto. Reescrever autenticação às pressas,
sem teste completo, trocaria um risco conhecido e contido por um desconhecido —
e o pedido proíbe isso pelo nome.

**Correção a uma frase da primeira versão deste relatório** (2026-08-28, depois
da entrega, a pedido do responsável): eu escrevi *"não há revogação de sessão"*
e isso está **incompleto** — o efeito é fazer o risco parecer maior do que é.

**Desativar o usuário tem efeito imediato.** O `Usuario` é relido do banco a
cada requisição e `is_active` é checado ali
([dependencies.py:98](../../app/api/dependencies.py)): um JWT
criptograficamente válido para de servir na requisição seguinte, devolvendo
403. O token dura **60 minutos** ([security.py:55](../../app/core/security.py)).

Então o pior caso de um token vazado é 60 minutos — ou **zero**, se a conta for
desativada, o que é mais rápido que esperar o vencimento. O que **não** existe é
invalidar um token específico sem mexer na conta.

**A alavanca existe; o que falta é saber que precisa puxá-la.** É por isso que
o veredito continua sendo piloto controlado e não muda para GO pleno: o grupo
pequeno e conhecido não compra uma defesa técnica melhor, compra **detecção**.
O desenho operacional disso está no
[PILOTO-CONTROLADO-31-08.md](../produto/PILOTO-CONTROLADO-31-08.md).

**Se o diretor exigir acesso público irrestrito na segunda-feira, autenticação
segura passa a ser bloqueador e o lançamento precisa ser adiado.** Para um
grupo conhecido, com HTTPS ligado e acesso combinado, o sistema está pronto.

## 2. Commits, branch e estado da árvore

| | |
|---|---|
| **Branch** | `rc-31-08` |
| **Commit inicial do ciclo** | `e265bd1` (em `master`; só os dois documentos de pedido e análise) |
| **HEAD no início desta sessão** | `1846038` (P0.6) |
| **Commit final — entregar este ao Codex** | o **último** commit de `rc-31-08`, que é o que acrescenta este relatório. `git rev-parse rc-31-08` devolve o hash |
| **`master`** | permanece em `e265bd1`. **Nenhuma linha de código deste ciclo está em `master`** |

`git status --short` **no início**:

```
 M docs/produto/COMPARATIVO-PROVEDORES-IA.pdf
 M docs/produto/RESUMO-E-CUSTOS.pdf
```

`git status --short` **no fim**: os **mesmos dois arquivos**, e nada mais.

Os dois `.pdf` estavam modificados **antes** deste ciclo, não são desta sessão
e **não foram commitados**. Eles foram ao índice uma vez, por um `git add
docs/` largo demais, e retirados antes do commit.

## 3. Commits deste ciclo

| Commit | Assunto |
|---|---|
| `ade3663` | **P0.4** — entrada por URL desligada fora de dev |
| `b5ab64f` | **P0.3** — PPTX sem revisão gráfica, declarado em três lugares |
| `fa96ea5` | **P0.1** — aprovação em massa barrada no servidor |
| `2c801de` | **P0.2** — cobertura visual sai do registro, nunca da caixa marcada |
| `1846038` | **P0.6** — achado de uma passada não ganha confiança de confirmado |
| `423c8e9` | **P0.5** — execução única da mesma revisão (lease com prazo) |
| `775f1b1` | **P0.7** — quatro cenários E2E, e um defeito que eles acharam |
| `38a6d07` | **P1.1** — retenção de auditoria integrada à limpeza |
| `4237064` | **P1.3** — quatro limites de arquivo compactado |
| `40cfbb1` | **P1.4** — documento de capacidades e correção dos documentos vivos |
| `9129d5d` | **P1.2** — pior caso de custo por revisão |

## 4. O que mudou, por item

### P0.5 — processamento concorrente (o mais delicado)

A única guarda era `if revisao.status in (Concluido, Concluido Parcial)` — uma
**leitura**. Duas entregas concorrentes liam o mesmo valor não-terminal, as
duas seguiam, e as duas chamavam IA sobre a mesma revisão.

**O custo dobrado era a parte visível.** A parte cara é que ambas trabalham na
mesma pasta `extract_<id>`, e o `finally` de qualquer uma faz `rmtree` no
material da outra no meio da extração — deixar a segunda "só gastar dinheiro"
seria o desfecho **bom**.

`app/services/execucao.py`: um **lease**, não um cadeado. `processamento_token`
diz quem detém, `processamento_expira_em` diz até quando. Cadeado sem prazo
trocaria "custo dobrado" por "revisão presa para sempre", o desfecho pior — e o
pedido o proíbe pelo nome.

**O prazo não é renovado, e isso é desenho.** O limite hard do M16 (3 h 10)
mata a tarefa **antes** de o lease vencer (4 h): lease expirado significa, sem
depender de heartbeat nem de Redis, que quem o tomou morreu. A invariante
`hard < TTL ≤ visibility` está travada em teste, junto dos números do M16 de
onde ela sai. Isso dispensou thread de renovação, sessão por batida e
contabilidade nova.

**O lease não mexe no status**, de propósito: revisão cancelada na fila chega
ao worker já em `Falha`, e mover `Falha → Extraindo` seria a regressão de
terminal que o M17 proíbe. As duas proteções ficam ortogonais.

**Limite declarado:** no pool `solo` do Windows os time limits são inertes, então
uma tarefa pendurada pode passar das 4 h e ver o lease vencer enquanto ainda
respira. Na configuração de piloto (um processo, tarefas em série) o risco é
nulo; ele existe no papel e está escrito no módulo.

### P0.7 — cenários E2E, e o defeito que eles acharam

Quatro seções novas: **SCORM/HTML** (o formato original, que o E2E não
atravessava), **cancelamento no meio**, **original ausente** e **autorização
entre projetos**.

**A P0.7c achou um defeito real, corrigido no mesmo commit.** A aplicação
levantava `ErroProcessamento` com uma frase pronta e acionável — *"o material
não está mais no servidor… envie o material novamente"* — e ela caía no
`except Exception`, que grava *"Falha inesperada ao gerar o pacote"*. A causa
existia e era **engolida por um `except` largo**: a família de 2026-08-01, a
mesma forma do OBS-1. É um caminho que acontece de verdade: em produção a
retenção é de 24 h e o revisor pode triar no dia seguinte.

**Cenários não cobertos, e por quê** (o pedido lista treze; sete já existiam
antes deste ciclo):

| Cenário | Situação |
|---|---|
| SCORM/HTML, PPTX, DOCX, SRT, parcial, falha total, redelivery, aplicação recusada, cobertura visual pedida e não executada, cancelamento, original ausente, autorização entre projetos | ✅ cobertos |
| **Conflito de âncoras** | ⬜ **não coberto.** `testar_aplicacao` §9 (ROB-2) cobre âncora duplicada e casos de borda no nível da função; falta o caminho ponta a ponta |
| **Conteúdo divergente** (o pacote mudou entre a revisão e a aplicação) | ⬜ **não coberto.** Exigiria reescrever o `.zip` original entre as duas etapas; a proteção existente é a âncora não casar, e ela não foi exercitada pelo E2E |

Os dois ficam registrados como **não feitos**, não como cobertos.

### P1.1 — retenção de auditoria

`auditoria.limpar_expirados` removia log com mais de 180 dias e tinha **zero
chamadores**. O agravante é o que tornava o achado difícil: havia uma
**homônima** em `scripts/limpeza.py`, essa sim chamada — procurar pelo nome
encontrava a chamada e levava a concluir que a retenção rodava. A do script
virou `limpar_revisoes_expiradas`.

O teste prova o **elo**, não a função: chama o `main` do script com o argv de
verdade. E carrega uma **testemunha que é condição de segurança** — `main()`
abre a própria sessão com o `SessionLocal` do banco **real**, e chamá-lo sem
substituir isso apagaria auditoria de verdade. Conferido: `scorm_review.db`
byte a byte idêntico antes e depois (sha256 `33b7f5ed…`, 2.039.808 bytes).

### P1.2 — pior caso de custo por revisão

O teto do OPS-1 é **mensal** e só age **depois**. Ele não impede que uma única
revisão consuma o mês de uma vez — e nesse caso o freio vira formalidade:
bloquearia a **segunda** revisão, depois de a primeira ter gasto tudo. Com a
revisão dupla, o pior caso por revisão **dobrou** e nada refletia isso.

`pior_caso_por_revisao()` deriva o teto de uma revisão dos limites
configurados, com custos unitários medidos. `configuracao_absurda()` compara
com o teto mensal e, fora de dev, o M19 recusa o boot. O painel do Admin mostra
o valor **com os fatores**, e o texto diz o que ele não é: *"um TETO, não uma
previsão e não uma cobrança"*.

### P1.3 — limites de arquivo compactado

O sistema já tinha anti-slip e contagem de bytes reais. Faltavam quantidade de
membros, profundidade de caminho, tamanho por membro e razão de compressão.

**O número da razão veio de medição, e a primeira versão estava errada do lado
caro.** Escrevi 200:1 "com folga"; o teste mostrou (DEFLATE real):

| | razão |
|---|---|
| bomba (40 MB de zeros) | 1.028:1 |
| **XML repetitivo (miolo de PPTX/DOCX)** | **396:1** — material legítimo |
| CSS repetido | 74:1 |

200:1 recusaria o miolo de todo PPTX e DOCX — pacote do cliente barrado com uma
frase sobre bomba de descompactação, o defeito oposto e mais caro. Ficou 800:1,
e **a margem estreita está declarada**: a razão não é a defesa principal, é uma
recusa barata do caso grosseiro.

**Segundo defeito meu, também achado por teste:** o piso que evita avaliar a
razão de arquivos pequenos estava na coluna **comprimida** — e bomba tem
exatamente isso pequeno. A checagem era pulada justo no caso que existe para
pegar.

### P1.4 — documentação

Nasce `docs/produto/CAPACIDADES-RELEASE-31-08.md`. **O achado mais grave do
ciclo não estava no código:** o `PEDIDO-DE-INFRAESTRUTURA.md` manda, em segunda
pessoa, para quem vai provisionar a VM, manter `CELERY_VISIBILITY_TIMEOUT` em
3 h e afirma a invariante como `soft (2 h) < hard (2 h 10) < visibility (3 h)`.
Os três subiram 1 h em 28/08. **Seguido ao pé da letra hoje, aquele parágrafo
fixa o visibility abaixo do limite hard** — a incoerência que o próprio sistema
avisa em log ao subir, e o único achado desta rodada capaz de quebrar produção.

Corrigidas também: três documentos apresentavam "execução dupla" como pendência
de negócio nº 1 (entregue há uma semana); "45% dos apontamentos… aceitar todos
é um clique" em quatro lugares; retenção de auditoria como "✅ implementado" em
três; entrada por URL como "✅ completa"; e o `RESUMO-E-CUSTOS` — o material que
sai da casa — afirmando receber PPTX e fazer análise visual sem nenhuma
ressalva de formato.

## 5. Testes executados

Classificação do pedido: **categorias 1–3** (estáticos, unitários gratuitos,
banco descartável), mais a **categoria 3** de PostgreSQL efêmero embutido.
Nenhum teste pago, nenhum destrutivo.

**Suíte completa: 41 de 41 scripts verdes**, somando **2.684 verificações
numeradas** (a contagem que cada script imprime no fim).

**Atenção ao comparar com números anteriores deste projeto.** O total de
2.027 registrado no início desta sessão foi somado sobre um conjunto de
scripts diferente do meu, e o delta entre os dois (657) é muito maior que o
que esta sessão acrescentou. **Os dois totais não são comparáveis**, e nenhum
foi recontado retroativamente — é a mesma ressalva que o `CLAUDE.md` já faz
sobre esta série de números. O que é comparável, porque foi medido do mesmo
jeito antes e depois, é o delta por script:

| Script | Antes → depois |
|---|---|
| `testar_e2e` | 173 → **233** |
| `testar_falhas` | 223 → **234** |
| `testar_custos` | 58 → **72** |
| `testar_limpeza` | 32 → **42** |
| `testar_postgres` | 11 → **14** |

**Migrações contra PostgreSQL 16 real** (embutido via `pgserver`, sem rede
externa): a cadeia inteira sobe, as 14 tabelas nascem, e as três verificações
novas do lease passaram de primeira — lease tomado, segundo pedido recusado,
lease vencido reivindicável. Isso importa porque o lease compara `timestamptz`
com datetime *aware* e decide por `rowcount`, as duas semânticas que mudam
entre motores.

**Prova por mutação — 17 mutações nesta sessão, 17 acusadas:**

| Item | Mutações |
|---|---|
| P0.5 | reivindicação que sempre concede · `finally` sem a guarda do lease · UPDATE sem a condição de posse · liberação sem conferir o token |
| P0.7 | extrator de HTML vazio · checkpoint sem leitura do banco · causa de negócio engolida pelo `except` largo · autorização por projeto removida |
| P1.1 | limpeza sem a chamada da retenção · retenção apagando tudo em vez do vencido |
| P1.2 | passadas somindo da conta · configuração absurda nunca acusando · visual desligada entrando na conta |
| P1.3 | ramo ZIP sem a chamada · razão de volta a 200 · piso de volta na coluna comprimida · profundidade recusando **no** limite |

## 6. Testes não executados, com motivo

| Categoria | Motivo |
|---|---|
| `testar_fluxo.py` | **categoria 5 (pago)** — cobra da conta real da Anthropic. O pedido proíbe |
| `experimento_lote.py`, `experimento_variabilidade.py` | **categoria 5 (pago)** |
| `verificar_acessibilidade_navegador.py` | categoria 4 (navegador). Fora da CI **por decisão anterior** (reflow e zoom são medidos em pixel, e pixel depende da fonte). Não foi executado nesta sessão |
| `testar_postgres_suite.py` (M3.2) | categoria 3–4: roda `testar_e2e` e `testar_admin` inteiros contra PostgreSQL. Não executado nesta sessão por tempo; `testar_postgres` (esquema + M15/M17 + lease) **foi** executado |
| Limpeza/backup contra dados reais | proibido pelo pedido, e nada foi executado contra o banco de desenvolvimento |

## 7. Migrações

Uma migração nova nesta sessão: **`a71f4d2c9e83`** (P0.5, lease de execução),
linear sobre `164e3457d19f`. Duas colunas nuláveis em `revisoes_scorm`, sem
preenchimento retroativo — nulo = ninguém executando, que é a verdade para toda
revisão anterior, na fila ou terminada.

**Head único conferido:** `alembic heads` devolve `a71f4d2c9e83 (head)`.

Testada em **SQLite descartável** (arquivo em `tempfile`, apagado no fim):
`upgrade head` → `downgrade -1` → `upgrade head`, com o esquema conferido nos
três pontos. E em **PostgreSQL 16 real efêmero**, pela cadeia inteira.

**O `scorm_review.db` de desenvolvimento não foi tocado** e continua sem as
colunas das três migrações deste ciclo, como estava.

## 8. Chamadas externas, custo e segredos

| | |
|---|---|
| **Chamadas a API de IA** | **nenhuma** |
| **Custo gerado** | **US$ 0,00** |
| **Rede externa** | nenhuma (o PostgreSQL é embutido, em modo usuário) |
| **Segredos acessados** | **nenhum.** Nenhum valor de `.env`, chave, token ou senha foi lido, impresso ou copiado. O `.env.example` foi editado — é o template versionado, sem valores |

## 9. Riscos ainda abertos

1. **Autenticação** (§1) — token em `localStorage`; não há como invalidar um
   token específico, embora **desativar a conta funcione e seja imediato**. É o
   que separa GO pleno de GO para piloto, e o que o contém é detecção, não
   mecanismo.
2. **Conflito de âncoras e conteúdo divergente** não cobertos pelo E2E (§4).
3. **Pool `solo` e os time limits inertes** (§4, P0.5) — declarado, risco nulo
   na configuração de piloto.
4. **Baselines de medição expiram entre 30/08 e 11/09** — achado anterior a
   este ciclo, ainda em aberto e ainda decisão do responsável: exportar,
   isentar ou aceitar a perda por escrito.
5. **A revisão dupla nunca foi medida com IA real.** O ganho está estimado a
   partir da v3.6; o custo dobrado é certo, o ganho não. Medir exige chamada
   paga e autorização.
6. **M20** (cookie `HttpOnly`), **trocar a própria senha**, **P0.10**
   (navegador único), **guia do revisor**, **A11Y-1**, **TST-6** — todos
   anteriores a este ciclo e todos ainda abertos.

## 10. Funcionalidades desativadas neste ciclo

| O quê | Como |
|---|---|
| **Entrada de curso por endereço web** | desligada fora de desenvolvimento (`ENTRADA_URL_ATIVA` ausente = desligada). O endpoint recusa com 403 na primeira linha; a opção não aparece na tela |
| **Aprovação em massa de apontamento editorial** | não é desativação de funcionalidade: é a política passando a valer no servidor. Aceitar em lote alcança só o que a política marcou; o resto volta como `bloqueados`, com o motivo |

## 11. Configurações que o diretor precisará definir

Detalhe operacional em
[PEDIDO-DE-INFRAESTRUTURA.md](PEDIDO-DE-INFRAESTRUTURA.md) §4, **corrigido
nesta rodada**.

| Variável | Valor | Nota |
|---|---|---|
| `APP_ENV` | `homolog` ou `producao` | fora de dev o boot **recusa** configuração quebrada |
| `SECRET_KEY` | 64 caracteres aleatórios, um por ambiente | **segredo** |
| `DATABASE_URL` | `postgresql+psycopg://…` | **segredo**; o prefixo é psycopg v3 |
| `CELERY_BROKER_URL` / `_RESULT_BACKEND` | Redis persistente | |
| `SCORM_TEMP_DIR` | disco de dados | |
| `RETENCAO_RELATORIO_HORAS` | **24** (máximo 48) | já decidido |
| `ANTHROPIC_API_KEY`, `IA_PRECOS_USD`, `IA_TETO_USD_ANTHROPIC` | do Igor | **chave é segredo** |
| `CELERY_SOFT_TIME_LIMIT` / `_TIME_LIMIT` / `_VISIBILITY_TIMEOUT` | **10800 / 11400 / 14400** | a ordem é invariante; os números **antigos** deixariam o visibility abaixo do hard |
| `EXECUCAO_LEASE_SEGUNDOS` | 14400 (padrão) | precisa ser **maior que o hard** |
| `IA_PASSADAS_TEXTO` | 2 (padrão) | **dobra o custo por revisão** |
| `ENTRADA_URL_ATIVA` | **não definir** | ausente = desligada |

E um passo que não é variável: **o primeiro usuário administrador** se cria com
`python -m scripts.criar_admin`, com senha por terminal — nunca pelo semeador
de desenvolvimento.

## 12. Plano de rollback

**Do release inteiro:** `master` está em `e265bd1` e **não recebeu nenhuma
linha de código deste ciclo**. Não subir o branch é o rollback completo, e ele
custa zero.

**De uma fatia, depois de subir:** cada P0/P1 é um commit por assunto, então
`git revert <sha>` é viável item a item. As três migrações têm `downgrade`
escrito e testado em cópia descartável — mas **reverter migração exige a fila
parada**: o `downgrade` do P0.5 remove o lease, e uma revisão em andamento
naquele momento perde a reivindicação, com uma reentrega passando a concorrer.

**O que o rollback NÃO desfaz:** dado já apagado. Se a limpeza rodar com
`--aplicar` depois do P1.1, os logs de auditoria com mais de 180 dias vão
embora e nenhum revert os traz de volta. Em produção, a limpeza agendada nasce
em **modo relatório** — ligar o modo destrutivo é decisão explícita.

## 13. Smoke test depois do deploy

Ordem pensada para falhar cedo e barato, sem gastar IA nos três primeiros:

1. **`GET /health`** → 200 (liveness puro, responde mesmo com Redis fora).
2. **`GET /ready`** → 200. Se der 503, o corpo diz **qual** dependência caiu —
   banco, Redis ou worker sem batida.
3. **`GET /api/v1/capacidades`** → confere que `entrada_url` está **desligada**.
   Se vier ligada em produção, pare: a chave foi definida por engano.
4. **Login** com o admin criado por `criar_admin.py`. Sem mouse, se quiser
   conferir o teclado de uma vez.
5. **Upload de um `.srt` de duas linhas** com um erro plantado. É o caminho mais
   barato que atravessa fila, worker e IA: custa centavos e prova o encaixe
   inteiro. Confira na tela que a revisão sai de `Pendente` e conclui.
6. **Abra o relatório** e confirme que o quadro de cobertura aparece e declara
   o que **não** foi revisado.
7. **Aceite um apontamento e gere o pacote.** Baixe e abra o `.srt`: o texto
   corrigido está lá e **os tempos não mudaram**.
8. **Envie um PPTX** e confirme, na tela de upload, o aviso de que a aparência
   gráfica não é analisada — e que marcar "Telas" não promete revisão gráfica.
9. **No Admin**, abra o painel de custos e confira o **pior caso por revisão**:
   se ele estiver acima do teto mensal, a configuração precisa mudar antes do
   primeiro uso de verdade.

## 14. Recomendação final

**GO apenas para piloto controlado**, com as três condições da §1: grupo
conhecido, HTTPS ligado desde o primeiro dia, e a decisão sobre sessão tratada
como bloqueador **se** o acesso público irrestrito for exigido.

Depois deste commit, **nenhuma edição** até a auditoria do Codex terminar.
