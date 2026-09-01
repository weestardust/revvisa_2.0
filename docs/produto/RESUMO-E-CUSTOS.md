# Sistema de Revisão de E-learning por IA — resumo, custos e cobrança

> Emitido em: 2026-07-30 · Uso interno Revvo
> Preços de IA conferidos na fonte em 2026-07-30 (links no fim). **Preço de API muda:
> confirme antes de usar este documento para fechar proposta.**

---

## 1. O que o sistema é, em um parágrafo

Um sistema interno da Revvo que recebe um pacote de e-learning (SCORM, PPTX ou DOCX),
extrai o texto revisável, **faz a revisão do texto com IA** — ortografia, gramática,
pontuação, clareza, coerência, terminologia —, apresenta os apontamentos para uma pessoa
aprovar, rejeitar ou **reescrever**, e **devolve o pacote corrigido pronto para subir no
LMS**.

**Sim, ele corrige ortografia e gramática — e vale saber de onde vem cada
correção**, porque são três fontes com graus de certeza diferentes:

1. **Regra do Acordo Ortográfico** (desde 2026-08-05): grafias que o Acordo de
   1990 aboliu — "freqüência", "vôo", "idéia", "anti-social". Lista fechada,
   sempre igual, sem julgamento nenhum envolvido — é a fonte de maior certeza
   das três, e o sistema a aplica no arquivo sem reservas.
2. **Dicionário oficial do LibreOffice para português do Brasil** (o VERO,
   312.368 palavras, construído a partir do VOLP): confere se a palavra existe.
   Ele **não corrige** — sinaliza suspeita, e ainda serve de segunda opinião
   sobre a IA: se ela quiser trocar uma palavra que o dicionário aceita, aquela
   correção **para de ser automática** e espera decisão de uma pessoa.
3. **A IA**, para tudo que depende de contexto: concordância, regência, crase,
   clareza, coerência, tom. É onde está a maior parte do valor e também a única
   fonte que envolve julgamento.

Uma precisão que vale fazer: o VERO é **derivado do VOLP, não é o VOLP** — a
Academia Brasileira de Letras não distribui a base do Vocabulário Ortográfico
para uso em sistemas. Dizer "usamos o VOLP" seria impreciso; "usamos o dicionário
oficial do LibreOffice, construído a partir do VOLP" é o que se pode afirmar.

O que vocês configuram como direcionamento (regras do cliente, tom, público-alvo,
termos proibidos) **calibra** a revisão, não a substitui. Sem nenhuma
configuração, o sistema já aplica as três fontes acima; com configuração, aplica
as três **e** o padrão editorial da Revvo e do cliente.

## 2. Como funciona, passo a passo

```
1. Upload      revisor envia o .zip/.pptx/.docx e escolhe o projeto
2. Extração    o sistema abre o pacote e separa o texto revisável do código
               (custo zero, sem IA)
3. Regras      carrega do banco as regras que valem para aquele projeto e
               CONGELA o conjunto usado nesta revisão
4. Revisão IA  manda o texto em lotes para a IA  ← ÚNICO passo que gasta dinheiro
5. Estático    confere paleta de marca e integridade do pacote (custo zero)
6. Relatório   apontamentos com categoria, severidade, tela e justificativa
7. Triagem     uma pessoa aceita, rejeita, ignora — ou REESCREVE o texto
               que vai entrar no lugar
8. Pacote      o sistema gera o .zip corrigido  ← custo zero, não chama IA
```

Quatro coisas que valem destacar para quem não acompanha o dia a dia:

**O original nunca é alterado.** A correção sai num arquivo novo, e o pacote só é
oferecido para download depois de passar por 7 barreiras de validação. Se o resultado não
abre, não é entregue.

**Nem tudo é aplicado automaticamente — mas o revisor destrava o que quiser.** Sozinho, o
sistema só escreve correções *objetivas* (ortografia, gramática, termo proibido com
substituto definido) e onde ele saiba exatamente onde escrever. Sugestão de estilo ou
clareza fica esperando decisão humana.

**Se o revisor não concordar com a redação proposta, ele reescreve o texto na própria tela
— e o texto dele entra no pacote.** A lógica: o motivo de não aplicar sugestão subjetiva é
não confiar no julgamento de redação da IA; quando quem escreveu foi uma pessoa, esse motivo
deixa de existir. O sistema guarda as duas versões (a da IA e a do revisor), e o Excel traz
as duas lado a lado.

Três coisas continuam bloqueadas mesmo depois de editadas, e não por teimosia: apontamento
**visual** (corrigir exigiria mexer no CSS), texto dentro de **código JavaScript**
(reescrever quebraria o curso) e trecho **sem âncora** (o mesmo texto aparece várias vezes
no arquivo e não há como saber qual ocorrência trocar). Nesses casos a tela diz o motivo,
em vez de falhar em silêncio.

**As regras são do cliente, não do sistema.** Existem quatro níveis, do geral ao
específico: padrão da casa (Revvo) → cliente → projeto → regra válida só naquela revisão.
O mais específico vence, exceto regras da casa marcadas como *não-negociáveis*
(inclusividade, acessibilidade), que não podem ser desligadas em silêncio.

**Toda revisão guarda o que valeu.** As regras usadas ficam congeladas no registro da
revisão. Seis meses depois, é possível responder "por que este apontamento saiu?" mesmo que
o catálogo tenha mudado.

## 3. O que existe hoje, funcionando

| Área | Estado |
|---|---|
| Revisão de texto (SCORM, PPTX, DOCX) | ✅ ponta a ponta, validado com 4 pacotes reais |
| Geração do pacote corrigido | ✅ com validação antes de entregar |
| Relatório e triagem (aceitar/rejeitar em massa) | ✅ 45% dos apontamentos caem na aba "objetiva" — e desde 28/08 **aceitar em lote alcança menos que a aba**: o servidor recusa o que exige decisão item a item, e diz quantos e por quê |
| Exportação em Excel, com o diff do que foi aplicado | ✅ |
| Cadastro completo pelo Admin (clientes, projetos, usuários, regras, critérios, guias) | ✅ concluído em 30/07 |
| Leitura de guia de estilo por IA, com aprovação humana | ✅ |
| Paleta de marca (cor proibida) por verificação estática | ✅ concluído em 30/07 |
| Integridade do pacote (link quebrado, mídia vazia) | ✅ concluído em 30/07 |
| Teto e alerta de custo de IA | ✅ **ligado em 02/08**: US$ 50/mês por fornecedor, aviso em 80% e recusa de upload em 100% |
| Troca de fornecedor de IA sem mexer no código | ✅ **em uso desde 01/08 no Google Gemini**, com dado real; Anthropic segue disponível na mesma configuração |

**Rede de segurança:** as verificações automáticas rodam a cada alteração do código, todas
de custo zero (em 03/08/2026 eram 1.020 — a contagem por suíte fica no `CLAUDE.md`, que é a
fonte única). Elas não provam que "está tudo certo" — provam que nada do que dá para
conferir de graça quebrou.

### Acrescentado depois desta emissão (03/08/2026)

| Área | Estado |
|---|---|
| **Roteiros: legenda `.srt`** | ✅ 01/08 — entra como texto, sai como `.srt`, com travas que protegem a sincronia com o vídeo |
| **Storyline pelo Word de tradução** | ✅ 01/08 — texto **e** um print de cada tela; é hoje o material melhor coberto |
| **Curso publicado na web (`.zip`)** | ✅ 01/08 — gera relatório; o ajuste não volta para o curso |
| **Curso publicado por endereço (link)** | ⛔ **desligado desde 28/08** fora de desenvolvimento. O código existe; o servidor recusa. Ligar é decisão consciente, por causa do risco de o servidor buscar endereço que o usuário forneceu |
| **Revisão de tela (análise visual por IA)** | ✅ medida em 02/08: **US$ 0,0077 por tela**. Achou defeito que a revisão de texto não vê (um "ç" solto sob o título, bordas verdes nos ícones). **Só onde existe tela:** SCORM e `.zip` de web (renderizados em navegador) e o Word de tradução do Storyline (que já traz os prints). **PPTX e legenda não têm análise visual nesta versão** — ver a linha própria abaixo |
| **Aparência gráfica de PPTX** | ⛔ **não existe nesta versão.** O texto dos slides é revisado; o posicionamento, o alinhamento e a legibilidade visual não são analisados. Renderizar uma apresentação exigiria LibreOffice no servidor, que não está provisionado |
| **Print da tela em cada apontamento** | ✅ 02/08 — 98% dos apontamentos com a imagem, aberta na própria tela junto dos comentários daquela tela |
| **Parecer andragógico do material** | ✅ 13 critérios de educação de adultos, com evidência obrigatória do próprio curso |
| **Quem envia escolhe o que revisar** | ✅ 02/08 — texto, telas e parecer marcáveis por revisão, com o custo de cada um ao lado da caixa. **Marcar não garante executar**, e desde 28/08 o relatório distingue as duas coisas: se as telas foram pedidas e nada foi analisado (formato sem tela, navegador ausente, lotes perdidos), ele diz qual foi o caso em vez de mostrar "nenhum problema encontrado" |
| **O relatório declara o que NÃO foi revisado** | ✅ 02/08 — e por quê. Nasceu de dois relatos reais em que "nenhum achado" foi lido como "aprovado" |

## 4. Custos de IA — o que foi medido de verdade

Estas são medições reais do projeto, não estimativas de catálogo. Modelo
`claude-sonnet-5`, esforço padrão.

> ### ⚠️ Leia isto antes da tabela (atualizado em 01/09/2026)
>
> Os números medidos abaixo foram tomados com **uma passada de revisão** e com
> o preço **promocional** do Sonnet 5. **As duas premissas mudaram, e as duas
> multiplicam:**
>
> | O que mudou | Quando | Efeito |
> |---|---|---|
> | A revisão de texto passou a ser **dupla** — cada lote vai à IA duas vezes | 28/08/2026 | **×2** |
> | O preço promocional do Sonnet 5 venceu (US$ 2/10 → **US$ 3/15**) | 31/08/2026 | **×1,5** |
>
> **Custo real hoje ≈ 3× o medido.** A coluna "hoje" das tabelas abaixo já traz
> a conta feita; a coluna "medido" fica ao lado porque é o dado bruto, e apagá‑lo
> tornaria o número impossível de conferir.
>
> A revisão dupla **não é opção de quem envia** — é o padrão do sistema
> (`IA_PASSADAS_TEXTO`, alavanca de quem opera). Ela existe porque está medido
> que **27% dos casos perdidos mudam entre execuções idênticas**: a segunda
> passada não é redundante, pega outra fatia. O que ainda **não** está medido é
> quanto ela melhora o resultado final — ver §7.

| Pacote | Tamanho | Textos revisados | Tempo | Medido (1 passada, US$ 2/10) | **Hoje (2 passadas, US$ 3/15)** |
|---|---|---|---|---|---|
| Curso corporativo grande (CAIXA) | 43 MB, 868 trechos | 821 distintos | 2 min 37 s | US$ 1,25 | **~US$ 3,75** |
| Curso médio (builder) | 21 MB, 420 trechos | 119 distintos | 1 min 01 s | US$ 0,115 | **~US$ 0,35** |
| Curso pequeno (Storyline) | 222 trechos | ~200 | — | ~US$ 0,12 | **~US$ 0,36** |

Convertendo para a régua que interessa na hora de orçar (dólar a R$ 5,50, ordem de
grandeza), **já com as duas correções**:

| Porte do curso | Custo de IA por revisão | Em reais |
|---|---|---|
| Pequeno (até ~250 trechos) | US$ 0,30 – 0,45 | **R$ 1,65 – 2,50** |
| Médio (~400 trechos) | US$ 0,36 – 0,90 | **R$ 2,00 – 5,00** |
| Grande (~850 trechos) | ~US$ 3,75 | **R$ 20,60** |
| Muito grande (2.700 trechos) | ~US$ 1,65 – 6,00 | **R$ 9,00 – 33,00** |

**Como conferir estes números sem acreditar em ninguém:** o próprio sistema
calcula o teto por revisão a partir da configuração vigente
(`custos.pior_caso_por_revisao()`), e desde 01/09 ele **deriva o valor do preço
e do modelo configurados** em vez de somar constantes — trocar a tabela de preço
muda o número.

> **O custo é por trecho de texto distinto, não por megabyte.** O curso de 43 MB custou 10×
> mais que o de 21 MB não pelo tamanho do arquivo, mas porque tinha 7× mais texto único. Um
> pacote pesado cheio de vídeo pode custar menos que um PowerPoint denso.

### 4.1 O que custa zero

Vale insistir nisto, porque é contraintuitivo:

- **gerar o SCORM/PPTX/DOCX corrigido não chama IA** — é reescrever o arquivo com as
  correções já aprovadas. Custo zero, quantas vezes quiser;
- **extração, relatório, exportação em Excel, triagem**: zero;
- **verificação de paleta de marca e de integridade do pacote**: zero;
- **reprocessar a triagem, mudar de ideia, regerar o pacote**: zero.

**Só o passo 4 (revisão por IA) gasta.** Reenviar o mesmo pacote é uma revisão
nova e cobra de novo.

**Desde 28/08/2026 ele gasta DUAS vezes por revisão, e não uma.** Cada lote de
texto vai à IA em duas passadas independentes, e os apontamentos das duas são
unidos por concordância exata. É o padrão do sistema — quem envia não escolhe,
e o relatório declara quantas passadas houve. Esta linha dizia "uma vez por
revisão" até 01/09/2026, e estava errada desde a virada da revisão dupla.

Uma exceção pequena: **ler um guia de estilo com IA** (para propor regras) é uma chamada
paga por guia — alguns centavos, uma vez por documento. Por isso é um botão separado, com
aviso, e não acontece sozinho ao enviar o arquivo.

### 4.2 Preços de tabela vigentes (atualizado em 2026-09-01)

**Anthropic (Claude) — o que usamos hoje**, por milhão de tokens:

| Modelo | Entrada | Saída | Leitura de cache |
|---|---|---|---|
| Claude Opus 5 | US$ 5 | US$ 25 | US$ 0,50 |
| **Claude Sonnet 5** (em uso) | **US$ 3** | **US$ 15** | US$ 0,30 |
| Claude Haiku 4.5 | US$ 1 | US$ 5 | US$ 0,10 |

> O Sonnet 5 esteve em **US$ 2/10 promocional até 31/08/2026**. Todo número
> deste documento anterior a 01/09 foi calculado naquela tabela.

**Google (Gemini) — implementado e já usado com material real** (revisões #33 e
#46 em 01/08/2026, e a comparação de três provedores de 17/08):

| Modelo | Entrada | Saída |
|---|---|---|
| Gemini 3.5 Flash | US$ 1,50 | US$ 9,00 |
| Gemini 3.5 Flash-Lite | US$ 0,30 | US$ 2,50 |
| Gemini 2.5 Pro | US$ 1,25 | US$ 10,00 |

### 4.3 O aviso com data marcada — e ele já venceu

O preço do Sonnet 5 era **promocional de lançamento e valia até 31 de agosto de
2026**. **Desde 1º de setembro ele é US$ 3 / US$ 15**, +50%.

Efeito prático isolado: a revisão do curso grande iria de US$ 1,25 para
~US$ 1,88. Somado à revisão dupla de 28/08, ela vai para **~US$ 3,75**
(R$ 6,90 → R$ 20,60).

**Se houver proposta comercial com preço fechado por curso feita antes de
01/09/2026, ela foi calculada sobre um terço do custo atual.**

Do lado da operação, há uma consequência que não é de proposta: o custo que o
sistema **registra** por revisão vem da tabela em `IA_PRECOS_USD`. Enquanto
essa variável não for atualizada para 3/15 no servidor, cada revisão fica
gravada com ⅔ do valor real, e o teto mensal de US$ 50 só bloqueia depois de
~US$ 75 de gasto efetivo. **É uma linha de configuração, e é da operação.**

### 4.4 Três alavancas para reduzir custo, com o ganho de cada uma

| Alavanca | Efeito | Situação |
|---|---|---|
| **Esforço de raciocínio menor** (`IA_EFFORT=medium`) | **−52% de custo, −56% de tempo**, medido | Disponível, é mudar uma configuração |
| **Batch API** (revisão em até 24 h) | **−50%** sobre qualquer modelo | Não implementado (item P4.1) |
| **Trocar Sonnet por Haiku** | **−50%** sobre o preço de tabela | Disponível, mas exige medir a qualidade antes |

As três se somam: esforço médio + Batch + Haiku levaria a revisão do curso grande de
US$ 1,25 para a casa de **US$ 0,15**. O que impede fazer isso hoje não é técnica — é que
**ninguém mediu se a qualidade se mantém**, e cortar custo às cegas num sistema que corrige
o curso do cliente é trocar dinheiro por risco. Ver seção 6.

## 5. Como funciona a cobrança

### 5.1 O sistema **não** cobra do cliente

É importante ser direto: **não existe faturamento, plano, assinatura ou cobrança por
cliente no sistema.** Ele não emite fatura, não conta consumo por cliente para efeito
comercial e não tem noção de contrato. Cobrar o cliente final é uma decisão de negócio que
ainda não foi tomada — e, quando for, vira desenvolvimento novo.

O que existe é o **controle do nosso custo**: cada revisão grava provedor, modelo, tokens
e custo estimado; o Admin vê o consumo do mês por fornecedor numa tela; e há um teto
mensal que **avisa em 80% e bloqueia novos envios em 100%**.

Duas ressalvas honestas sobre esse painel:

1. **É estimativa nossa, não o saldo do fornecedor.** Se divergir da fatura, a fatura está
   certa.
2. **Está desligado.** Só passa a valer quando alguém preencher o limite e a tabela de
   preços na configuração — deliberado, porque um teto mal calibrado trava a equipe inteira.

### 5.2 Como os fornecedores cobram a Revvo

**Anthropic (Claude):**
- pagamento por **crédito pré-pago** ou **fatura mensal** (contas padrão recebem fatura da
  Stripe no fim do mês; contratos enterprise são faturados por consumo do período);
- crédito comprado **expira em 1 ano** e não é reembolsável;
- há também a via AWS Marketplace, que é **exclusivamente pós-paga**, sem crédito.

**Google (Gemini):**
- hoje, **pré-pago** (mínimo de US$ 10);
- o pós-pago existe, mas exige **Tier 3** (US$ 1.000 já pagos + 30 dias) e a troca manual
  está temporariamente desabilitada;
- crédito expira em 12 meses; ao migrar para pós-pago, o saldo restante volta para o cartão.

**Situação atual da Revvo:** a conta da Anthropic é a de produção. A do Gemini foi criada em
29/07 **para experimento**, com US$ 10, e está numa conta Google **pessoal** do responsável
técnico — dívida registrada e consciente, a ser trocada por conta corporativa se o Gemini
deixar de ser experimento.

### 5.3 Se a Revvo for cobrar do cliente, três modelos possíveis

Nenhum está implementado. Ficam como opções para a decisão comercial:

| Modelo | Como funciona | Quando faz sentido |
|---|---|---|
| **Por curso revisado** | preço fixo por pacote, por faixa de tamanho | O mais simples de vender e o mais fácil de o cliente entender |
| **Por pacote de horas/cursos** | franquia mensal, excedente cobrado à parte | Cliente com volume recorrente |
| **Repasse de custo + margem** | custo de IA medido + percentual | Só funciona se o cliente aceitar variação mês a mês |

**O dado que falta para qualquer um dos três:** quanto uma revisão custa *de verdade* na
média dos cursos da Revvo. Temos duas medições reais e elas variam 10× entre si. Com 5
cursos representativos medidos, o preço por faixa deixa de ser chute.

## 6. O que vem pela frente

### 6.1 Pendências que não são código

Estas travam decisão, não desenvolvimento:

| Item | Por que importa |
|---|---|
| **Gabarito de 5 cursos reais** | É o maior item aberto do projeto. Sem ele não dá para afirmar taxa de acerto, comparar modelos, nem baratear com segurança (seção 4.4). Depende de agenda de pessoas |
| **Definir o teto de custo mensal** | O mecanismo está pronto e desligado |
| **Decidir se o sistema entra em QA funcional** | "O botão funciona?" é outra disciplina e muda a proposta de valor |
| **Contrato de dados com fornecedor de IA** | Falta o documento formal citando a cláusula de não-treinamento |

### 6.2 Roadmap técnico, em ordem

| Prioridade | Item | Esforço |
|---|---|---|
| 1 | **Endurecimento para cliente real**: HTTPS, criptografia do banco, cofre de segredos | dias |
| 2 | **Retomada por lote**: hoje um erro no meio reprocessa (e recobra) tudo | dias |
| 3 | **Notificação por e-mail** e recuperação de senha | dias |
| 4 | **Roteiro de referência**: comparar o roteiro aprovado com o curso entregue — pega parágrafo não implementado e texto trocado de tela | dias |
| 5 | **Revisão visual** (layout, imagem, identidade): renderizar o curso e analisar com modelo de visão | semanas |
| 6 | **Legenda de vídeo** (.vtt/.srt) — é texto, entra no pipeline atual | dias |

### 6.3 O que o sistema não faz **hoje** — e o que é possível

Nenhuma destas é impossível. A tabela separa o que é limite técnico real do que é só
"ainda não construído", porque as duas coisas costumam ser confundidas em reunião.

| Hoje o sistema… | É possível? | O que seria preciso |
|---|---|---|
| **avalia imagem, layout e identidade visual** só procurando cores proibidas escritas no código-fonte | **Sim, com parâmetros** | Renderizar as telas do curso num navegador e analisá-las com um modelo de visão. Vocês trazem os parâmetros (posição do logo, paleta, tipografia, margens, tolerâncias) e o sistema compara. É o item 5 do roadmap: semanas de trabalho, e passa a ter custo de IA por imagem, não só por texto |
| **não executa o curso**: não clica em botão, não testa navegação, não conversa com o LMS | **Sim, tecnicamente** | A mesma renderização acima, mais um LMS simulado. O que falta primeiro não é código: é a **decisão de produto** — aceitar isso muda a proposta de valor de "revisão de conteúdo" para "revisão + QA funcional", que é outra disciplina e outro contrato |
| **não transcreve áudio nem vídeo** | **Sim, é viável — mas é uma fase à frente** | Exige um fornecedor de transcrição (Whisper, AWS, Google), com custo **por minuto de áudio** somado ao custo por texto. Depois de transcrito, o texto entra no mesmo pipeline que já existe. Fase seguinte, não próxima |
| **avalia qualidade instrucional dentro do que for parametrizado** | **Sim, e já faz em parte** | Já existe: tom, público-alvo, instruções livres e exemplos de "bom" e "ruim" por cliente e por projeto, e a categoria *Qualidade Instrucional* nos apontamentos. Quanto mais específico o parâmetro, melhor o resultado. O que ele **não** faz é julgar desenho instrucional sem parâmetro — sequência didática, carga cognitiva, adequação da avaliação —, porque isso exige um modelo pedagógico declarado, não uma opinião da IA |
| **não substitui o revisor** | — | Correto, e é por desenho. Mas atenção: **depois que a pessoa decide, o sistema aplica os ajustes e gera o arquivo corrigido sozinho.** O trabalho manual é decidir, não corrigir. Sobre o "decidir menos": 45% dos apontamentos caem na aba objetiva, mas **desde 28/08 nem todos eles são aprováveis em lote** — o servidor só aceita em massa o que veio de regra determinística ou de termo cadastrado pelo cliente, e devolve o resto para decisão individual, dizendo quantos e por quê. Reescrita de redação nunca entra no arquivo do cliente a partir de um clique só |

## 7. Riscos que valem estar na mesa

| Risco | Situação |
|---|---|
| **Preço do fornecedor sobe em 01/09/2026** | +50% no custo por revisão. Data conhecida (seção 4.3) |
| **Crédito acabar no meio de uma revisão** | O lote em andamento é pago e a revisão falha. O teto de custo existe para cortar antes, mas está desligado |
| **Segredos sem cofre** | Chaves de API em arquivo de configuração, sem cofre. Único item "Alto" da auditoria ainda aberto; deve ser resolvido junto com o deploy |
| **Qualidade não medida** | Não há gabarito: "80% de detecção" é meta, não fato medido |
| **Dependência de um fornecedor** | Mitigada: trocar de fornecedor é configuração, não código. Mas o caminho alternativo (Gemini) nunca rodou com dado real |

---

## Fontes de preço (consultadas em 2026-07-30)

- [Anthropic — Pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- [Anthropic — Como sou cobrado pelo uso da API](https://support.anthropic.com/en/articles/8977456-how-do-i-pay-for-my-api-usage)
- [Google — Gemini API pricing](https://ai.google.dev/pricing)
- [Google — Gemini API billing](https://ai.google.dev/gemini-api/docs/billing)

Documentos técnicos relacionados, no repositório: `BACKLOG.md` (backlog completo),
`AUDITORIA-TECNICA.md` (achados de segurança e robustez),
`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` (política de dados dos fornecedores),
`docs/requisitos/REQUISITOS-v1.1.md` a `v1.9.md` (histórico de decisões).
