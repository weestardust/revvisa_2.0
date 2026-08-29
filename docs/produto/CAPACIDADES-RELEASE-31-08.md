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
