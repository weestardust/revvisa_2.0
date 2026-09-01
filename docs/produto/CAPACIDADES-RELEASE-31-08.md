# Capacidades do release de 31/08/2026

> **Escrito em 2026-08-28**, no ciclo de release candidate (branch `rc-31-08`).
> Este documento responde a **uma** pergunta: *o que o sistema faz hoje, e o
> que ele não faz?* Nada aqui é história — a história está em
> [`docs/requisitos/`](../requisitos/LEIA-ME.md), um adendo datado por marco, e
> continua lá intacta.
>
> **Cada linha foi conferida contra o código nesta data**, não contra o
> backlog. Onde a leitura mais natural de um documento antigo divergia do
> código, quem venceu foi o código, e a divergência está registrada na §6.

## 1. Como ler as classificações

| Marca | O que significa |
|---|---|
| ✅ **Implementado** | funciona hoje, com teste automatizado cobrindo o caminho |
| 🟡 **Beta** | funciona, mas com limite declarado ou pouca medição em uso real |
| ⛔ **Indisponível** | **não existe nesta versão** — a interface diz isso, e o servidor recusa |
| 🔌 **Depende de infraestrutura** | o código existe e espera algo que o servidor precisa oferecer |
| ⬜ **Planejado** | decidido, não construído |

A distinção que mais importa neste documento é entre ⛔ e ⬜: **indisponível é
uma promessa que não pode ser feita na segunda-feira.** Planejado é uma que
pode ser feita para depois.

## 2. O que o lançamento pode prometer

| Capacidade | Situação | Observação |
|---|---|---|
| Revisão **textual** de SCORM | ✅ | é o produto original; caminho completo sob teste automatizado desde 28/08 |
| Revisão **textual** de PPTX | ✅ | texto dos slides; a aparência **não** é analisada (ver §3) |
| Revisão **textual** de DOCX | ✅ | inclui o export de tradução do Storyline, que traz os prints das telas |
| Revisão **textual** de SRT | ✅ | bloco inteiro, nunca meia legenda; número e tempo jamais alterados |
| Curso publicado para web (`.zip` com HTML) | ✅ | gera **relatório**; o ajuste não volta para o curso |
| Triagem item a item e **edição humana** da sugestão | ✅ | o texto que a pessoa escreve é o que entra no pacote |
| Relatório na tela + exportação XLSX | ✅ | |
| **Aplicação** dos ajustes aprovados no pacote original | ✅ | SCORM, PPTX, DOCX e SRT |
| Download do pacote ajustado, **autorizado por projeto** | ✅ | quem não tem vínculo com o projeto não alcança o arquivo |
| **Revisão dupla** do texto (duas passadas, união dos achados) | ✅ | padrão desde 28/08 — ver §4, porque **dobra o custo** |
| Ortografia por dicionário (VERO/hunspell pt-BR + veto en_US) | ✅ | |
| Regras e critérios por cliente/projeto | ✅ | cadastro pela tela, sem SQL |
| Paleta de marca (cor no fonte do pacote) | 🟡 | verificação estática: não pega cor em imagem, cor calculada em JS, nem a aparência final |
| Parecer andragógico | 🟡 | desligado de fábrica; escolhido por quem envia |
| Análise **visual de telas** | 🟡 | só onde há tela: ver a tabela da §3 |

## 3. Análise visual: onde ela roda, e onde não roda

Esta é a seção que o pedido do release nomeia, e a razão é simples: **uma caixa
marcada não é uma análise executada.**

| Formato | Análise de telas | Por quê |
|---|---|---|
| **PPTX** | ⛔ **nunca nesta versão** | renderizar uma apresentação exigiria LibreOffice headless (`soffice`), que não está provisionado |
| **SRT** | ⛔ **nunca** | legenda não tem tela |
| **DOCX** | 🟡 **só** no export de tradução do Storyline | ele já traz um print de cada tela; um Word comum não tem telas |
| **SCORM / `.zip` de web** | 🟡 sim, por renderização em navegador | depende de o navegador existir na máquina — ver §5 |

A frase que a interface mostra para PPTX é esta, palavra por palavra:

> PPTX: o texto dos slides é revisado. A aparência gráfica, o posicionamento e
> a legibilidade visual dos slides não são analisados nesta versão.

Ela mora em **um só lugar** no código (`app/services/visual.py`) e é lida pela
tela de upload, pelo quadro de cobertura e pelo worker — uma limitação com três
redações é uma limitação que vai ser corrigida em um lugar só.

**E a cobertura declara o que aconteceu, não o que foi pedido.** Desde 28/08 o
relatório diz quantas telas foram encontradas, renderizadas, enviadas e
analisadas, quantas caíram pelo teto e quantos lotes se perderam. Zero telas
renderizadas **nunca** aparece como "revisado". Se a análise foi pedida e não
executou — navegador ausente, renderização vazia, todos os lotes perdidos —, o
relatório diz **qual** dos casos foi.

## 4. O que muda no custo, e é preciso saber antes de segunda

**A revisão de texto é dupla desde 2026-08-28** (decisão do responsável, com o
gabarito do Santander em mãos). Cada lote vai à IA **duas vezes** e os achados
são unidos por concordância exata.

Consequências, todas medidas ou derivadas:

- **o custo por revisão dobrou** em relação a qualquer estimativa anterior a
  28/08 — inclusive as que circulam nos documentos de custo desta pasta;
- a revisão mais longa conhecida passa de ~56 min para **~110 min**, e os
  limites de tempo da fila subiram 1 h por causa disso;
- um achado que **só uma das passadas** viu não pode ser aceito em lote: ele
  chega à triagem marcado, e a política o rebaixa para decisão individual.

Quem opera pode voltar a uma passada com `IA_PASSADAS_TEXTO=1`. Não é escolha
de quem envia o arquivo, de propósito.

## 5. O que depende do servidor (🔌)

Nada disto é código a escrever — é o que a máquina precisa oferecer. O detalhe
operacional está no
[PEDIDO-DE-INFRAESTRUTURA.md](../tecnico/PEDIDO-DE-INFRAESTRUTURA.md).

| Item | Situação |
|---|---|
| **HTTPS** | 🔌 obrigatório desde o primeiro dia, porque o sistema nasce exposto |
| PostgreSQL + Redis persistente | 🔌 o código roda nos dois motores e é testado contra PostgreSQL real a cada push |
| **Navegador** para renderizar telas de SCORM | 🔌 sem ele a análise visual não roda — e a cobertura **declara** a ausência em vez de mostrar "nenhum problema encontrado" |
| **LibreOffice headless** | 🔌 é o que faltaria para PPTX ter análise visual algum dia (não está no escopo deste release) |
| Retenção de 24 h em produção | 🔌 configurada por variável; o material do cliente é apagado no prazo |
| Primeiro usuário administrador | 🔌 criado por `scripts/criar_admin.py`, com senha por terminal — **nunca** pelo semeador de desenvolvimento |

## 6. O que o lançamento **não** pode prometer (⛔)

| Não existe | Situação | Nota |
|---|---|---|
| **Revisão gráfica de PPTX** | ⛔ | ver §3 |
| **Correção gráfica automática** (mexer no layout) | ⛔ | achado visual nunca é aplicável: corrigir layout exige CSS ou mexer no slide |
| **Teste funcional em LMS** | ⛔ | o sistema não executa o curso nem fala com o LMS |
| **Verificação de vídeo, animação ou interação** | ⛔ | a captura **não clica**: tela que só existe depois de o aluno responder algo não é capturada, em nenhum formato |
| **Resumo ou conteúdo programático em Word** | ⛔ | funcionalidade nova, fora do escopo deste ciclo |
| **Entrada de curso por endereço web (link)** | ⛔ **desligada** fora de desenvolvimento | o código existe, o servidor **recusa** na primeira linha do endpoint, e a opção não aparece na tela. Ligar é uma decisão consciente (`ENTRADA_URL_ATIVA`), não um esquecimento |
| **Revogação de sessão / logout que invalida o token** | ⛔ | ver §7 |
| Revisão de vídeo + transcrição (Fase 4) | ⬜ | planejado |

## 7. O alerta que não é deste ciclo, e continua valendo

O token de autenticação vive no `localStorage` do navegador e **não há
revogação de sessão**: um token roubado vale até expirar, e não há como
invalidá-lo antes disso.

A leitura honesta:

- a aplicação é **adequada a um piloto controlado** — grupo conhecido, acesso
  combinado, HTTPS ligado;
- **exposição pública irrestrita depende de decisão sobre sessão**, e essa
  decisão está escrita e datada em
  [AVALIACAO-TOKEN-COOKIE.md](../tecnico/AVALIACAO-TOKEN-COOKIE.md): migrar
  para cookie `HttpOnly` no marco do HTTPS, nem antes nem depois;
- se o acesso público irrestrito for exigido, **autenticação segura vira
  bloqueador** e o lançamento pode precisar ser adiado.

Reescrever autenticação às pressas, sem teste completo, seria trocar um risco
conhecido e contido por um desconhecido.

## 8. Correções que este documento faz em documentos vivos

Registradas aqui em vez de apagadas, porque a regra da casa é separar história
de estado atual — não sumir com a história.

| Onde dizia | O que era afirmado | O que é verdade em 2026-08-28 |
|---|---|---|
| `RELATORIO-EXECUTIVO.md`, `CADERNO-DEFINITIVO.md` | "execução dupla não existe; é a pendência de negócio nº 1" | **existe e é o padrão** desde 28/08 |
| `RESUMO-E-CUSTOS.md`, `BACKLOG.md`, `CADERNO-DEFINITIVO.md` | "45% dos apontamentos caem na aba objetiva, onde *aceitar todos* é um clique" | os 45% são contagem **por aba**; desde 28/08 a política do servidor recorta dentro disso, e parte volta como **bloqueado**, com o motivo |
| `PLANO-EVOLUCAO.md` (APL-2) | "`permite_aprovacao_em_massa` ainda não tem consumidor" | tem: é o **servidor**, no endpoint de triagem |
| `CADERNO-DEFINITIVO.md`, `RELATORIO-EXECUTIVO.md` | retenção de auditoria (180 dias) "✅ implementado" | a função existia e **não era chamada por ninguém**; passou a ser chamada pela limpeza em 28/08 |
| `PEDIDO-DE-INFRAESTRUTURA.md` | `soft 2 h < hard 2 h 10 < visibility 3 h` | **3 h / 3 h 10 / 4 h** — os antigos, seguidos hoje, deixam o visibility **abaixo** do hard |
| `BACKLOG.md`, `RESUMO-E-CUSTOS.md`, `CADERNO-DEFINITIVO.md` | entrada por endereço web "✅ completa" | **desligada** fora de desenvolvimento |
| `RESUMO-E-CUSTOS.md` | recebe PPTX **e** faz análise visual, sem ressalva de formato | as duas frases são verdade **separadamente**; juntas induzem a leitura falsa de que PPTX recebe revisão gráfica |

Os documentos citados continuam servindo ao que foram escritos para fazer.
Quando eles e este divergirem sobre **o estado de hoje**, vale este — e a §1
diz por quê: as linhas daqui foram conferidas contra o código nesta data.

## 9. Correções de 2026-09-01 — rodada de estabilização

> Acrescentado na rodada de estabilização de **01/09/2026**, depois da
> auditoria do mesmo dia. Cada linha foi conferida contra o código na data, e
> substitui o que documentos vivos afirmavam antes.

| Afirmação | Situação em 01/09 |
|---|---|
| **Cada pessoa troca a própria senha** | ✅ desde 27/08 — `POST /api/v1/auth/senha`, exigindo a senha atual mesmo com token válido, com a mesma regra de senha da tela de Cadastro. Documentos anteriores ainda listavam isto como pendente; **não é**. Redefinir a senha de OUTRA pessoa continua sendo ação do Admin |
| **Retenção efetiva** | 🔌 configurável, e o valor **não é o mesmo nos dois lados**: produção deve rodar com **24 h** (`RETENCAO_RELATORIO_HORAS=24`, decisão de produto de 16/08) e a máquina de desenvolvimento roda com **30 dias**, porque as baselines de medição dependem do material histórico. **É a operação que define isso no `.env` do servidor.** As mensagens da API deixaram de citar prazo fixo em 01/09 — elas diziam "30 dias" para todo mundo |
| **A limpeza não apaga nada sozinha** | ✅ e é deliberado. `scripts/limpeza.py` roda em **modo relatório** por padrão; apagar exige `--aplicar`, e a tarefa agendada só o recebe se alguém recriar o agendamento com `--limpeza-aplicar`. Enquanto isso não for feito **no servidor**, a retenção de 24 h é uma intenção registrada, não um comportamento |
| **Migrações são aplicadas pela operação, nunca automaticamente** | ✅ a aplicação **não migra**, por decisão (M10). Desde 01/09 ela **confere**: fora de `dev`, `GET /ready` responde **503** quando o banco não está na migração que o código espera, dizendo qual é o estado. O procedimento em sete passos está na **§5b** do [PEDIDO-DE-INFRAESTRUTURA.md](../tecnico/PEDIDO-DE-INFRAESTRUTURA.md) |
| **PPTX: texto sim, gráfico não** | ⛔ inalterado — ver §3. O que mudou em 01/09 é que a **tela** voltou a mostrar o aviso: um defeito de JavaScript introduzido em 28/08 impedia o carregamento das capacidades e o aviso nunca aparecia |
| **Análise visual ≠ acessibilidade e ≠ QA funcional** | ⚠️ a análise de telas olha a **aparência** de uma captura estática. Ela **não** verifica contraste segundo WCAG, ordem de foco, leitor de tela ou navegação por teclado — isso é `verificar_acessibilidade_navegador`, que mede as telas **do sistema**, não as do curso. E não verifica se o curso **funciona**: botão, vídeo, modal e conclusão são interação, e a captura não clica |
| **Prompt v2 existe e NÃO é o padrão** | ✅ `IA_PROMPT_VERSAO=v1` é o que roda. O v2 foi medido em 15/08 e corrigido em 17/08, e **a promoção continua sem base**: recall 34,8% × 37,0%, dentro dos 8,7 pontos de ruído de rodada. Promover exige n≥4 na mesma rodada |
| **OpenAI para análise visual: existe no código, não foi validada** | ⚠️ `ProvedorOpenAI.analisar_telas` existe e é selecionável por tipo (`TIPO_VISUAL`), mas **nunca rodou contra a API real neste caminho**. Ligar é uma decisão consciente, e a primeira execução é uma medição — não uma entrega |
| **Branch e commit do release** | ⚠️ o código deste ciclo está em **`rc-31-08`**; o deploy sai de **`master`**. Enquanto os dois não forem reconciliados, *o que está descrito neste documento não é o que um deploy entregaria*. A branch e o commit precisam ser explícitos em qualquer anúncio de release |

### O que esta rodada corrigiu no comportamento

| Item | Antes | Depois |
|---|---|---|
| **Nenhuma categoria de qualidade ativa** | a lista vazia era lida como "todas": o projeto desligava a revisão e recebia tudo de volta | `[]` significa **nenhuma**: a IA não é chamada, nada é cobrado, e a cobertura declara o motivo |
| **Escopo pedido que falhou** | análise visual ou parecer podiam falhar por inteiro e a revisão terminava **"Concluído"** | cada escopo tem desfecho próprio; qualquer um pedido que não entregou faz a revisão terminar **"Concluído Parcial"**, com o motivo no quadro de cobertura |
| **Token vazado** | a única alavanca era **desativar a conta** — derruba o atacante e a pessoa junto, e ela fica sem trabalhar até alguém reativar. Trocar a senha não derrubava sessão nenhuma | trocar a própria senha derruba as **outras** sessões e mantém a sua; o Admin tem **"derrubar sessões"** na tela, que deixa a conta ativa. Revogar **um** token específico continua não existindo (EST-1) |
| **Login que falha** | não deixava rastro nenhum — 401 e pronto, sem auditoria e sem log | ação `login.falha` na trilha, com o e-mail tentado, o IP e o id da requisição. A **resposta HTTP não mudou**: as três recusas continuam indistinguíveis para quem chama (EST-2) |
| **Duas aplicações de pacote ao mesmo tempo** | a guarda do M14 fechava reentrega de tarefa já concluída; duas invocações **vivas** passavam e limpavam a mesma pasta `aplicar_<id>` | lease, como no processamento. O que se corrompia aqui não era custo de IA: era o pacote que o cliente baixa (M4) |
| **Revisão órfã (o processo web morreu antes de enfileirar)** | o reconciliador existia e só era acionado por quem estivesse com a **tela aberta**; quem fechava a aba esperava o watchdog de 45 min e recebia "envie o arquivo de novo" | tarefa agendada de 15 em 15 min. **Nasce em modo relatório**, e ligá-la é decisão de quem opera — mas aqui o modo relatório **custa**: cada órfã não recuperada é uma revisão paga de novo (M6) |
| **Teto de custo por revisão** | três constantes em **dólar**, medidas contra o Sonnet a US$ 2/10: trocar o preço da tabela não mudava o número, e trocar para o Opus também não | o perfil é em **token** e o preço vem da tabela: 2/10 → US$ 9,62 · 3/15 → US$ 14,43 · Opus → US$ 24,05. Modelo sem preço vira **NÃO ESTIMÁVEL**, nunca zero (A6) |
| **Sugestão começando com `=` no relatório XLSX** | o openpyxl a gravava como **fórmula**, e o Excel mostrava `#NAME?` no lugar do texto | célula forçada a texto. O conteúdo **não** é higienizado — o `=` chega inteiro; o que muda é o tipo (A3) |
| **Banco desatualizado** | nada conferia; a falha aparecia como `no such column` no meio de uma revisão paga | conferido a cada readiness, sem migrar nunca |
| **Trilha de auditoria** | a edição humana copiava 120 caracteres do texto da IA e do revisor para uma tabela de **180 dias** | guarda identidade, autor, instante e tamanho — o texto fica na revisão, que expira em 24 h |
