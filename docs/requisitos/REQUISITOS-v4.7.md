# Adendo v4.7 — O release candidate de 31/08: sete bloqueadores, quatro P1, e o achado mais grave num documento

> **Data: 2026-08-28.** Ciclo de release candidate pedido pelo responsável e
> registrado verbatim no
> [PEDIDO-RELEASE-CANDIDATE-31-08.md](../tecnico/PEDIDO-RELEASE-CANDIDATE-31-08.md),
> com a análise prévia contra o código na
> [ANALISE-DO-PEDIDO-RELEASE-31-08.md](../tecnico/ANALISE-DO-PEDIDO-RELEASE-31-08.md).
>
> Branch `rc-31-08`, sobre `master` em `e265bd1`. **Zero chamada de IA paga,
> zero segredo acessado, banco de desenvolvimento byte a byte intocado.** Uma
> migração nova nesta sessão (`a71f4d2c9e83`), três no ciclo inteiro.
> **17 mutações aplicadas nesta sessão, 17 acusadas** — mais 60 nas fatias
> anteriores do mesmo ciclo.
>
> A entrega dos 18 itens exigidos está no
> [RELATORIO-RELEASE-CANDIDATE-31-08.md](../tecnico/RELATORIO-RELEASE-CANDIDATE-31-08.md).
> Este adendo registra as **decisões** e o que se aprendeu, não a entrega.

## 1. O veredito, e por que ele não é "GO"

**GO apenas para piloto controlado.** Os sete P0 e os quatro P1 fecharam; o que
segura o GO pleno não é deste ciclo e o próprio pedido o nomeia — token em
`localStorage`, sem revogação de sessão, sistema nascendo exposto.

**Correção a uma frase que eu mesmo escrevi mal**, e ela importa porque muda a
avaliação do risco: *"não há revogação de sessão"* está incompleto.
Desativar o usuário **tem efeito imediato**
([dependencies.py:98](../../app/api/dependencies.py)) — o objeto é relido do
banco a cada requisição e `is_active` é checado ali, então um JWT
criptograficamente válido para de servir na requisição seguinte. O que não
existe é invalidar **um token específico** sem mexer na conta.

Com o token durando 60 minutos, o pior caso de um vazamento é 60 min — ou zero,
se a conta for desativada. **A metade que falta não é a contenção, é a
detecção**, e é isso que o grupo pequeno e conhecido compra. Ver o
[PILOTO-CONTROLADO-31-08.md](../produto/PILOTO-CONTROLADO-31-08.md).

## 2. P0.5 — a única guarda contra execução concorrente era uma leitura

`processar_scorm_task` tinha `if revisao.status in (Concluido, Concluido
Parcial)`. Duas entregas concorrentes leem o mesmo valor não-terminal, as duas
passam, as duas chamam IA. O M14 já havia provado a técnica certa (UPDATE
condicional por `rowcount`) — mas na **aplicação** de ajustes, não no
processamento; o M17 protege o *estado*, não a *execução*.

**O custo dobrado era a parte visível, e não é a parte cara.** As duas execuções
trabalham na MESMA pasta `extract_<id>`, e o `finally` de qualquer uma faz
`rmtree` no material da outra no meio da extração. Deixar a segunda "só gastar
dinheiro" seria o desfecho **bom**.

### As três decisões de desenho

**LEASE, não cadeado.** `processamento_token` diz quem detém,
`processamento_expira_em` diz até quando. Cadeado sem prazo troca "custo
dobrado" por "revisão presa para sempre" — pior e mais difícil de
diagnosticar. O pedido proíbe isso pelo nome, e eu subscrevo.

**O prazo NÃO é renovado, e isso dispensou uma máquina inteira.** A tentação era
uma thread de renovação com sessão própria (havia precedente: a batida global do
M9). O limite hard do M16 (3 h 10) mata a tarefa **antes** de o lease vencer
(4 h) — então lease expirado significa, sem depender de heartbeat, de Redis nem
de relógio de outra máquina, que quem o tomou morreu. A invariante
`hard < TTL ≤ visibility` ficou travada em teste, junto dos números do M16 de
onde ela sai: **subir as passadas de texto e os limites sem revisitar o lease
fica vermelho**, do mesmo jeito que o M16 já fica.

**O lease não toca em `status`.** Fazer a reivindicação ser o próprio
`-> Extraindo` quebraria o cancelamento: revisão cancelada na fila chega ao
worker já em `Falha`, e mover `Falha -> Extraindo` é a regressão de terminal que
o M17 proíbe. As duas proteções ficam ortogonais — este módulo responde "quem
executa", o `transicao.py` responde "que estado é legítimo". É a mesma separação
que a docstring do `transicao.py` já defendia para o M14.

**Limite declarado, não omitido:** no pool `solo` do Windows os time limits são
inertes, então uma tarefa pendurada pode passar das 4 h e ver o lease vencer
enquanto ainda respira. Na configuração de piloto (um processo, tarefas em
série) o risco é nulo; ele existe no papel e está escrito no módulo.

**A prova exigiu abrir a janela.** A vencedora fica presa dentro do provedor até
a perdedora terminar — sem isso, a asserção sobre a pasta não distinguiria "não
apagou" de "apagou depois de a vencedora já ter limpado". 4 mutações, 4
acusadas; a do `finally` só é acusada por causa dessa janela.

## 3. P0.7 — os cenários acharam um defeito, e três dos defeitos eram meus

Quatro seções novas no `testar_e2e`: **SCORM/HTML** (o formato original do
produto, que o E2E não atravessava), **cancelamento**, **original ausente** e
**autorização entre projetos**.

**O defeito real, achado pela seção do original ausente:** a aplicação levantava
`ErroProcessamento` com uma frase pronta e acionável — *"o material não está
mais no servidor… envie o material novamente"* — e ela caía no `except
Exception`, que grava *"Falha inesperada ao gerar o pacote"*. A causa existia e
era **engolida por um `except` largo**: a família de 2026-08-01, a mesma forma do
OBS-1. E é um caminho que acontece de verdade — em produção a retenção é de 24 h
e o revisor pode triar no dia seguinte.

### Os três defeitos do meu próprio teste, todos "verde por motivo errado"

1. **A seção de cancelamento dizia testar o banco e estava sendo salva pelo
   Redis.** A docstring afirmava *"roda sem Redis de propósito (o M17 fez o
   banco ser quem decide)"* — e a máquina de quem roda **tem** Redis. Desligar
   `_terminal_no_banco` deixava a seção inteira **verde**. Só apareceu por
   mutação. Agora `cancelamento_pedido` é dublado para `False`, que é o mundo
   depois de um restart do Redis, e aí só a leitura do banco pode segurar.
2. **A seção de autorização usava rotas que não existem** (`/download`,
   `/relatorio`; as reais são `/pacote` e `/apontamentos`). A asserção era
   "recusa com 403/404", e rota inexistente devolve 404: **a seção passaria
   verde sem nunca ter exercitado a autorização**. Ganhou testemunha — a mesma
   rota, na revisão própria, tem de responder 200.
3. **Ainda na mesma seção, `/pacote` e `/captura` continuavam verdes** com a
   checagem de vínculo removida, porque recusavam por *recurso* inexistente. A
   revisão alheia passou a ter um `.zip` de verdade no disco, e agora `/pacote`
   — a rota que entrega o curso do cliente — acusa. A `/captura` **saiu da
   lista**, declarada como não coberta em vez de contada como se fosse.

**Cenários que ficaram de fora, registrados como NÃO feitos:** conflito de
âncoras e conteúdo divergente. O `testar_aplicacao` §9 cobre âncora duplicada no
nível da função; falta o caminho ponta a ponta.

## 4. P1.3 — o limite que eu escrevi errado, do lado caro

Os quatro limites que faltavam (quantidade de membros, profundidade, tamanho por
membro, razão de compressão) atacam três pacotes hostis que **não estouram byte
nenhum**, e por isso passavam pelas duas defesas que já existiam.

**O número da razão veio de medição, e a intuição estava errada.** Escrevi 200:1
"com folga"; medindo com DEFLATE real:

| | razão |
|---|---|
| bomba (40 MB de zeros) | 1.028:1 |
| **XML repetitivo — o miolo de PPTX e DOCX** | **396:1** (legítimo) |
| CSS repetido | 74:1 |
| HTML normal | 1:1 |

**200:1 recusaria o miolo de todo PPTX e DOCX** — pacote do cliente barrado com
uma frase sobre bomba de descompactação, que é o defeito oposto e mais caro que
o evitado. Ficou 800:1, e **a margem estreita (396 contra 1.028) está declarada
no módulo**: a razão não é a defesa principal, é uma recusa barata do caso
grosseiro. Quem defende de verdade é a contagem de bytes reais durante a
extração.

**Segundo defeito meu, também achado por teste:** o piso que evita avaliar a
razão de arquivos pequenos estava na coluna **comprimida** — e bomba tem
exatamente isso pequeno (40 MB de zeros comprimem para 40 KB, abaixo do piso de
64 KB). **A checagem era pulada justo no caso que ela existe para pegar.** O
piso pertence ao tamanho descompactado.

## 5. P1.1 — a homônima que escondia a função sem chamador

`auditoria.limpar_expirados` removia log com mais de 180 dias e tinha **zero
chamadores**. O agravante é o que tornava o achado difícil: havia uma
**homônima** em `scripts/limpeza.py` — a que apaga revisão —, essa sim chamada
pelo `main`. **Procurar pelo nome encontrava a chamada e levava a concluir que a
retenção de auditoria rodava.** A do script virou `limpar_revisoes_expiradas`.

O teste prova o **elo**, não a função (a função nunca esteve em dúvida): chama o
`main` do script com o argv de verdade. E carrega uma **testemunha que é
condição de segurança** — `main()` abre a própria sessão com o `SessionLocal` do
banco **real**, e chamá-lo sem substituir isso apagaria auditoria de verdade com
`--aplicar`. Conferido antes e depois: `scorm_review.db` byte a byte idêntico.

## 6. P1.2 — o teto era mensal, e mensal só age depois

O freio do OPS-1 responde *"quanto já gastamos"* e não responde *"quanto UMA
revisão pode custar"*. As duas perguntas se separaram em 28/08: com a revisão
dupla o pior caso por revisão **dobrou** sem ninguém tocar em configuração.

E o teto mensal não impede que uma única revisão consuma o mês — nesse caso ele
vira formalidade, bloqueando a **segunda** revisão depois de a primeira ter
gasto tudo. `configuracao_absurda()` compara os dois e, fora de dev, o M19
recusa o boot. **Sem teto mensal configurado a checagem fica calada** em vez de
inventar um orçamento: escolher número absoluto ali seria decidir o orçamento no
lugar de quem opera.

O painel mostra o valor **com os fatores**, e o texto diz o que ele não é: *"um
TETO, não uma previsão e não uma cobrança"*.

## 7. P1.4 — o achado mais grave do ciclo não estava no código

O [PEDIDO-DE-INFRAESTRUTURA.md](../tecnico/PEDIDO-DE-INFRAESTRUTURA.md) manda,
**em segunda pessoa, para quem vai provisionar a VM**: *"não reduza o
`CELERY_VISIBILITY_TIMEOUT` (3 h)… `soft (2 h) < hard (2 h 10) < visibility
(3 h)`"*. Os três subiram 1 h em 28/08 por causa da revisão dupla.

**Seguido ao pé da letra hoje, aquele parágrafo fixa o visibility ABAIXO do
limite hard** — a incoerência que o próprio sistema avisa em log ao subir, e o
único achado desta rodada capaz de quebrar produção. Aquele documento não é
retrato datado: é uma instrução a executar.

Outras quatro famílias corrigidas nos documentos vivos, todas conferidas contra
o código antes de editar: "execução dupla" apresentada como pendência de negócio
nº 1 em três documentos (entregue há uma semana); *"45% dos apontamentos… aceitar
todos é um clique"* em quatro lugares; retenção de auditoria como "✅
implementado" em três; entrada por URL como "✅ completa". E o
`RESUMO-E-CUSTOS` — **o material que sai da casa** — afirmando receber PPTX e
fazer análise visual sem nenhuma ressalva de formato: as duas frases são verdade
separadamente e juntas induzem a leitura falsa.

Nasce o [CAPACIDADES-RELEASE-31-08.md](../produto/CAPACIDADES-RELEASE-31-08.md),
que responde **uma** pergunta — o que existe e o que não existe — e cuja §8
lista as correções uma a uma. Nada foi apagado: história continua em
`docs/requisitos/`.

## 8. As lições de método desta rodada

1. **Mutação é o que separa teste de teatro, e três dos meus eram teatro.** Os
   três casos da §3 tinham em comum a mesma forma: a asserção passava por um
   motivo diferente do que a descrição afirmava. Nenhum apareceria numa
   releitura — só aplicando a mutação e vendo o verde.
2. **Número escrito "com folga" é chute.** O 200:1 do P1.3 tinha justificativa
   plausível escrita ao lado e recusaria todo PPTX. Medir custou dez linhas.
3. **A armadilha do CRLF é real e mordeu duas vezes.** A árvore tem arquivos
   CRLF e arquivos LF; alvo escrito na convenção errada dá zero ocorrências, e
   **mutação que não se aplica parece prova**. O arnês passou a detectar a
   quebra de linha do arquivo. E o heredoc do Bash desta máquina come um nível
   de barra invertida — emenda com `\n` literal vai por arquivo.
4. **Substring de linha indentada casa a linha mais funda.** Uma âncora de 8
   espaços casou dentro da de 12; a contagem de ocorrência pegou.
5. **`git add <pasta>` é largo demais.** Ele levou ao índice os dois `.pdf`
   sujos que não eram meus. Retirados antes do commit; a regra é conferir o
   `git status` **depois** do `add`, não antes.

## 9. O que fica aberto, e é decisão do responsável

- **A revisão dupla nunca foi medida com IA real.** O custo dobrado é certo, o
  ganho é estimado a partir da v3.6. Medir exige chamada paga e autorização.
- **Nada deste ciclo rodou com IA real** — inclusive a barreira de massa e o
  lease, que decidem o que é escrito no arquivo do cliente.
- **As baselines de medição expiram entre 30/08 e 11/09**, a primeira no dia do
  lançamento. Aberto desde a v4.5; continua sem decisão (exportar, isentar ou
  aceitar a perda por escrito).
- **Conflito de âncoras e conteúdo divergente** sem cobertura ponta a ponta.
- **O código está em `rc-31-08` e o deploy sai de `master`.** Alguém precisa
  levar um ao outro antes de segunda.
