# Adendo v4.5 — Prontidão para o lançamento: quatro bloqueadores, e três eram verificação que afirmava mais do que sabia

> **Data: 2026-08-27.** Pedido do responsável: *"Lanço o sistema na segunda, dia
> 31/08. Desconsiderando o servidor, banco etc, pois isso estou aguardando o
> Kinder, o que falta fazermos por aqui para considerar pronto para o
> lançamento?"* — um relatório completo e um plano de lançamento para a data.
> Levantamento primeiro, execução depois, com autorização explícita entre os
> dois. **Zero migração, zero chamada de IA, `.env` intocado.**

## 1. O levantamento, e por que o resultado foi mais estreito do que parecia

A conclusão do relatório foi que **o código está em condição de lançar**. A
infraestrutura já estava especificada com precisão incomum no
[PEDIDO-DE-INFRAESTRUTURA.md](../tecnico/PEDIDO-DE-INFRAESTRUTURA.md) — as sete
armadilhas de deploy, as variáveis, os 12 critérios de aceite —, o Postgres é
testado contra motor real a cada push, a retenção já conta em horas e o boot
recusa configuração quebrada.

O que faltava do nosso lado era pequeno em esforço e desproporcional em
consequência. E **três dos quatro bloqueadores eram da mesma família** que este
projeto persegue desde 2026-08-02: *toda verificação precisa provar que
verificou, não só que passou*. A diferença desta vez é que os três foram achados
**pelo próprio levantamento**, antes de o lançamento acontecer, e não depois.

## 2. B1 — não existia caminho para criar o primeiro acesso

O achado que decidia se a segunda-feira seria lançamento ou tela de login vazia.

A **única** forma de criar usuário era `scripts/inicializar.py`, o semeador de
desenvolvimento: `ADMIN_SENHA = "Admin@123"` no fonte, publicada no repositório,
mais cliente, projeto e quatro regras fictícios. A única proteção era a frase
*"Nunca use este script em producao"* na docstring — ou seja, **a documentação
proibia exatamente o que a falta de alternativa obrigava**.

Falhava nos dois sentidos, e é por isso que não era só endurecimento:

- ninguém rodando nada = **ninguém faz login no dia do lançamento**;
- alguém rodando o que existia = uma máquina **exposta na internet** (decisão da
  §6 do plano) nasce com credencial publicada e com "Cliente Demonstração" no
  catálogo ao lado da GOL.

O custo desta família já estava medido aqui: o **N.5** (2026-08-04) encontrou as
senhas de semeadura de `admin@` e `di@` **ainda válidas dez dias depois**, numa
conta AdminGlobal ativa e anotadas num arquivo sincronizado na nuvem. Senha em
texto puro dispensa forjar token — entra-se pelo login, e a auditoria registra um
acesso indistinguível do legítimo. **Isto fecha o T.5**, que estava classificado
como *Baixo* desde 2026-07-27 e cuja subestimação a §14.5 da auditoria já havia
registrado.

**`scripts/criar_admin.py`**, com as decisões que importam:

- a senha vem do terminal (sem eco, com confirmação) ou de variável de ambiente.
  **Não há `--senha` por argumento**, de propósito: argumento fica no histórico
  do shell, no `ps` da máquina e no log do pipeline de deploy;
- a regra de senha é **importada** do módulo do Admin (`SENHA_MINIMA`), não
  reescrita — com duas regras, o elo fraco decide qual vale;
- a senha **não aparece em lugar nenhum**: saída de deploy vira anexo de chamado;
- **não semeia** cliente, projeto, vínculo nem regra. Ambiente de verdade começa
  vazio e é povoado pela tela, com auditoria;
- idempotente **sem surpresa**: e-mail existente não tem a senha trocada em
  silêncio. Redefinir é outra operação, com tela e trilha próprias;
- a trilha passa pelo **mesmo `auditoria.registrar`** do endpoint, e não por um
  `LogAuditoria` montado à mão — duas formas de escrever na trilha divergem no
  dia em que uma ganhar um campo.

E o `inicializar.py` ganhou a guarda que faltava, com a **assimetria do
MOD-1/M19**: ausência de `APP_ENV` vale como `dev` (a CI e a máquina de quem
programa), e qualquer outro valor recusa — inclusive `APP_ENV=prod` digitado
errado, porque cair em dev por silêncio desligaria a guarda justamente onde ela
mais importa. **A recusa aponta o caminho certo**: sem alternativa, quem
provisiona roda o semeador assim mesmo, que é como este defeito nasceu.

O passo também não existia no **documento que quem provisiona vai seguir** — a
§4 do pedido de infraestrutura cobria variáveis e a §5 cobria armadilhas de
deploy, e *"criar o primeiro admin"* não estava em lugar nenhum. Agora é a §4.1.

## 3. B2 — o diagnóstico afirmava o modo da limpeza sem ler a tarefa

A §11 do `verificar.py` imprimia a frase **fixa** *"limpeza em modo RELATORIO"*.
A tarefa real desta máquina passava `--aplicar`: o XML do Agendador trazia
`<Arguments>--aplicar</Arguments>`, o `limpeza-diaria.bat` repassa `%*`, e o
`limpeza.log` daquela manhã (03:30) registrava **19 revisões apagadas de
verdade**, com os apontamentos do banco caindo de **2.230** — o número citado na
v3.5 e na v3.8 — para **1.882**.

O tamanho do erro não é cosmético. Em produção a retenção é de **24 h**, a
limpeza roda todas as noites, e o único diagnóstico que o operador consulta
afirmava o oposto do que acontecia: *"nada é apagado"* contra *"material de
cliente é apagado todos os dias"*.

`agendar.modo_da_limpeza()` lê a ação da tarefa e devolve **três** estados, não
dois: `apaga`, `relatorio`, ou *"sem como consultar"*. O terceiro existe porque
**não poder ler é diferente de estar em relatório**, e dobrar um no outro
reconstruiria o defeito com outra frase.

Duas decisões de leitura, as duas sobre não errar na máquina de outra pessoa:

- lê por **`/XML`** e não por `/FO LIST /V`, porque o segundo traz a informação
  sob rótulo **traduzido** (*"Tarefa a ser executada"* aqui, *"Task To Run"* numa
  máquina em inglês) e as tags do XML são fixas em inglês em qualquer idioma;
- lê em **bytes** e decodifica à mão, porque o `/XML` sai em UTF-16: com
  `text=True` viria lixo, e lixo que não casa com `--aplicar` seria lido como
  *"modo relatório"* — justamente a conclusão errada e tranquilizadora.

**A trava não é grep de fonte.** Procurar a string `"RELATORIO"` no arquivo
ficaria verde com a frase de volta em outro lugar, e há três mutações neste
projeto que passaram verdes exatamente assim. A §4 do `testar_operacao` exige
**comportamento**: os dois modos têm de produzir **saídas diferentes**, capturadas
com dublê. Texto chumbado imprime o mesmo nos dois e cai. É a técnica da §4c do
`testar_falhas`, pelo mesmo motivo.

## 4. B3 — o medidor de cobertura morria ao relatar a falha

O giro da suíte que tinha uma falha para relatar morreu com `UnicodeEncodeError`
em `medir_cobertura.py:231`, **sem número de cobertura e sem mostrar a causa que
acabara de capturar**. A única ferramenta que existe para relatar a falha era a
que não sobrevivia a uma. O giro seguinte, com `PYTHONUTF8=1`, completou e
imprimiu **84,7%**.

A cadeia tem cada elo certo sozinho: `subprocess.run` captura com
`errors="replace"`, o que troca cada byte inválido por **U+FFFD de verdade**; o
`print` do pai escreve no console real, que no Windows é cp1252; e U+FFFD não
existe em cp1252. Não é hipotético — material de cliente tem acento e nome de
arquivo estrangeiro.

`errors="replace"` e não `encoding="utf-8"`: trocar a codificação de um console
cp1252 sairia com mojibake em **todo** acento. O que não couber vira `?` e o
resto continua legível — **o diagnóstico degrada o caractere, não o
diagnóstico**.

O autoteste roda **antes** de medir, como o `verificar_html_seguro` e o
`verificar_docs`, e tem **duas metades**. A primeira é o **controle**: afirma que
`CARACTER_ILEGIVEL` é de fato inaceitável num fluxo cp1252. Sem ele, trocar a
constante por uma letra comum deixaria o autoteste verde provando nada — que foi
o tropeço do medidor de CSP em 2026-08-04, onde controle e caso real deram os
mesmos zero.

## 5. B4 — o vermelho era intermitente, e a intermitência era o problema

O `testar_renderizador` falhou num giro (três perfis `render_edge_*` sobrando) e
passou no seguinte — mesmo código, mesma máquina, 20 minutos depois. Os perfis
restantes tinham todos a data dos giros que falharam, e o giro verde não deixou
nenhum: **a §8 estava medindo certo, pelo delta**. O que é racy é a remoção.

A causa não é o `taskkill` falhar: é ele **voltar antes de o Windows liberar os
arquivos** da família recém-morta. A espera única de 0,5 s acertava o caso comum
e perdia sob carga — o giro ruim rodava a suíte inteira instrumentada e levou
118 s contra 85 s. Ou seja, perdia exatamente quando a máquina está ocupada, que
é a condição do worker em produção.

Duas metades, porque uma só não fecha:

1. **remoção paciente** (recuo progressivo, até ~3,7 s). O caso comum continua
   saindo na primeira tentativa, sem custo nenhum;
2. **varredura de órfãos no `__enter__`**. Por mais paciente que seja, a remoção
   é uma corrida que se pode perder — e sem varredura **não há estado
   estacionário**: o que escapa fica para sempre. É o que protege a VM, onde
   `/tmp` só é limpo por política da máquina e a captura roda em toda revisão de
   SCORM. Na prática já recolheu os **6 perfis encalhados** desta máquina.

A varredura só toca pasta com mais de 1 h. Ela roda em processo qualquer — API,
worker, teste — e apagar o perfil de um renderizador **vivo** em paralelo trocaria
um vazamento por uma captura quebrada. Mesma convenção do
`LIMPEZA_IDADE_MINIMA_PASTA_MINUTOS`.

**A subseção 9e reproduz a corrida em vez de deduzi-la:** uma thread segura um
arquivo aberto dentro do perfil por 1,2 s — mais que a espera antiga, menos que a
nova —, e a verificação seguinte exige o **contraste**: com a espera antiga a
*mesma* corrida é perdida. Sem esse contraste o teste passaria igual com qualquer
espera. É a lição do arnês do M14: **alarme intermitente não se explica por
plausibilidade, se captura**.

## 6. O achado de prazo: as baselines expiram na mesma semana

Medido no banco durante o levantamento, e **não é sobre o lançamento**: as
revisões com prazo vencem entre **30/08 e 11/09** — a #33 no próprio dia do
lançamento, a #45 (239 apontamentos, material do ORT-3 e do PROD-1) em 04/09, a
baseline de três revisões do MARC-1 (#46/#49/#53) entre 05 e 10/09, a #54 em
11/09.

E **já começou**: a limpeza de 27/08 levou 19 revisões e 348 apontamentos.

O plano de produção dizia que o dev fica em 30 dias *"porque as baselines
dependem do material histórico"*. **Trinta dias não bastam**: as baselines são
mais velhas que isso, e o relógio de retenção não conhece o valor delas.

Três saídas, **decisão do responsável, ainda em aberto**: exportar o que as
sustenta (o gabarito e as planilhas já estão em `fixtures/`; o que morre é o
material e os apontamentos brutos), isentar essas revisões da retenção nesta
máquina, ou aceitar a perda **por escrito** — que é resposta legítima, desde que
escolhida e não descoberta em setembro.

## 7. Lições de método desta rodada

- **A mutação que não se aplica é pior que a mutação que passa verde**, porque
  parece prova. Duas mutações do B4 "passaram" sem terem sido aplicadas: os
  arquivos deste projeto estão com **CRLF** no working tree e os padrões escritos
  com `\n` não casavam. Desde então toda mutação **confere a contagem de
  ocorrência antes de rodar**, e é assim que ela deveria ter sido feita desde a
  v3.0.
- **O heredoc do Bash desta máquina come um nível de barra invertida.** Isso
  corrompeu duas emendas de código antes de ser notado — uma delas gerou
  `SyntaxError` visível, a outra teria passado. Emenda com barra invertida passou
  a ser feita por **arquivo**, sem shell no caminho.
- **A primeira tentativa de reproduzir o B3 não reproduzia nada:** escrever
  `"�"` no `print` do script filho falha, mas a mensagem da exceção **escapa
  o caractere** e chega ao pai como ASCII puro. O caminho real exige o filho
  escrevendo **bytes inválidos** em `sys.stdout.buffer`. Repro que não reproduz é
  a versão de laboratório do "verde que não prova".
- **O `verificar_nomes` varre só `app/`.** Um `NameError` de import faltando em
  `scripts/` (o `subprocess` da §5 nova) passou por ele e só apareceu ao rodar.
  Registrado, não corrigido nesta rodada — ampliar o escopo do lint é trabalho
  próprio, com o seu próprio risco de ruído.

## 8. Números

| | antes | depois |
|---|---|---|
| `testar_operacao` | 26 | **48** |
| `testar_renderizador` | 36 | **45** |
| suíte | 35 de 36 (1 intermitente) | **36 de 36** |
| cobertura | 84,7% | **84,7%** |
| mutações aplicadas / acusadas | — | **11 / 11** |

Zero migração, zero chamada de IA, `.env` intocado. O `scorm_review.db` não foi
tocado por nenhum teste novo — a §5 do `testar_operacao` roda inteira contra um
banco descartável.

## 8b. Depois do relatório, duas decisões viraram trabalho no mesmo dia

O responsável leu o relatório, pediu explicação em português claro (o registro
acima estava em jargão) e autorizou os dois itens.

**As baselines saíram da retenção.** 12 revisões, 1.523 apontamentos. O que
estava em risco não eram os números publicados — é a capacidade de fazer
comparação **nova** contra o mesmo material: o `experimento_lote.preparar()`
precisa do **arquivo em disco** (re-extrai os fragmentos a cada rodada) **e** da
**linha no banco** (que carrega `regras_snapshot`). Sem elas, toda pergunta
futura de *"essa mudança melhorou?"* recomeça do zero.

Script e não `UPDATE` avulso, com a razão de cada revisão ao lado — um UPDATE
deixa 12 linhas sem prazo e ninguém sabe por quê em três meses. E o preço está
declarado: o material desses cursos fica nesta máquina por tempo indeterminado.
Exceção deliberada para medição, e só vale em desenvolvimento.

**Dois achados no caminho, e os dois vieram de testar em vez de deduzir:**

- o `--desfazer` lia `rev.data_conclusao`, **coluna que não existe** nesta
  tabela (a v3.5 já registrara isso ao medir latência). Teria quebrado na
  primeira reversão. Foi o teste numa **cópia**, antes de tocar o banco real,
  que pegou. Agora deriva do último apontamento e devolve as datas **exatas**;
- o invariante em que a preservação se apoia **não estava travado**: o
  `testar_limpeza` cobria "dentro do prazo" e "expirada", nunca "sem prazo
  nenhum". A mutação era acusada só por **traceback** — o script morria
  formatando a data nula, 40 linhas antes da verificação criada para pegar isso.
  Aplicada a lição do M18, passou a acusar com a causa impressa.

**Cada pessoa passa a trocar a própria senha.** Até aqui só um administrador
definia senha: ele escolhia, conhecia, e ela ficava assim. Num sistema exposto
na internet é o elo mais fraco, e o N.5 mostrou onde essas senhas param.

**O achado que mudou o desenho no meio:** a rota devolvia `401` para senha atual
errada, e o helper `api()` da tela **desloga em qualquer 401** — errar a senha
expulsaria a pessoa do sistema, o que pareceria defeito e ensinaria a não usar a
função. Virou `422`, que também é mais preciso: a sessão *é* válida; o que está
errado é o campo. Só apareceu porque a tela foi ligada junto, e não depois.

Exige a senha atual mesmo com token válido (senão um token roubado viraria
tomada de conta permanente) e recusa trocar por senha igual à atual. Limite
declarado: o token atual continua valendo — trocar a senha fecha a porta para
quem **não** tem sessão, não derruba as já abertas.

**Não é recuperação de senha esquecida**, e a distinção está escrita na rota e
na tela: quem não consegue entrar precisa de outra prova de identidade (link por
e-mail), e este sistema não envia e-mail nenhum. Nesse caso o administrador
redefine no Cadastro.

`testar_auth` 97 → **111**; `testar_limpeza` 30 → **32**. Seis mutações, seis
acusadas. Cobertura **84,8%**.

## 9. O que fica em aberto, e é decisão do responsável

Do relatório de prontidão, os itens que **não** bloqueiam a subida e cujo gatilho
é a própria data:

- **M20** (token em `localStorage` × cookie `HttpOnly`) — a avaliação de 15/08
  decidiu migrar no marco do M6, e o M6 acontece agora;
- **trocar a própria senha** — hoje só o Admin redefine, e o sistema nasce
  exposto na internet;
- **P0.10** (testado num navegador só) — Chrome e Edge estão nesta máquina;
- **guia do revisor** — não existe documento para quem vai triar;
- **T.3** (a limpeza não checa se a revisão está em voo) — com 24 h de retenção a
  probabilidade muda, a gravidade não;
- **A11Y-1** (painel de Cadastro rola de lado em 320 px);
- **a primeira revisão real com as regras da GOL**, que depende de material que
  só o responsável tem.
- **TST-6** (novo, aparecido no fim do dia): as ações da CI `actions/checkout@v4`
  e `actions/setup-python@v5` declaram **Node 20**, que a GitHub está
  aposentando, e o runner já as força para o Node 24 — é aviso, não erro, e a
  execução segue verde. Os majores atuais são **v7.0.1** e **v7.0.0**, os dois
  em `node24`. **Adiado de propósito para depois de 31/08:** são três majores de
  salto em cada uma, e a CI é o instrumento em que se confia na semana da
  estreia. O risco de adiar está declarado — quando o Node 20 sair de vez, a CI
  fica vermelha **sozinha**, que é a mesma forma do Edge aparecendo no runner em
  2026-08-05 e caducando uma premissa nossa. Detalhe na §5 do
  [PLANO-EVOLUCAO](../tecnico/PLANO-EVOLUCAO.md).

O relatório completo, com o plano dia a dia e o critério de ida, está no artefato
publicado em 2026-08-27.
