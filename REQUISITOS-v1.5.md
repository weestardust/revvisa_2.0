# Adendo v1.5 — Limites de escopo: imagem, vídeo, UX e funcionamento

> Data: 2026-07-28
> Base: Caderno v1.0 + adendos [v1.1](REQUISITOS-v1.1.md), [v1.2](REQUISITOS-v1.2.md), [v1.3](REQUISITOS-v1.3.md), [v1.4](REQUISITOS-v1.4.md)
> Status: **análise e decisão de escopo** — nada aqui está implementado

Este adendo responde a nove perguntas de capacidade trazidas pela área de negócio
em 2026-07-28. Todas são da forma "o sistema consegue fazer X?", e a resposta
honesta para a maioria é **"não hoje, e o motivo importa"** — porque o motivo
determina se é trabalho pequeno, trabalho grande, ou capacidade que nenhum
fornecedor de IA entrega.

O critério que organiza tudo abaixo é **o que o sistema enxerga**. Hoje o
pipeline enxerga **texto extraído de arquivo** — e só. Ele nunca abre a tela,
nunca vê a imagem, nunca executa o curso. Toda pergunta que exige olhar a tela
renderizada, clicar em algo, ou ouvir/ver mídia cai fora do que existe.

---

## 1. Resumo executivo — as nove perguntas

| # | Pergunta | Hoje | O que falta | Esforço |
|---|---|---|---|---|
| 1 | Texto faz sentido com a imagem exibida? | ❌ | Renderizar a tela + modelo de visão | **G** (P3.1+P3.4) |
| 2 | UX: dá para validar e ajustar? | ⚠️ parcial | **Validar** sim (com P3); **ajustar** não — é decisão já tomada | **G** validar / não-fazer ajustar |
| 3 | Ler o vídeo (validar o vídeo em si)? | ❌ | Fora da API da Claude; exige fornecedor novo | **G+** (maior que P3) |
| 4 | Comparar roteiro com o que está na tela? | ⚠️ parcial | Ingerir o roteiro (**P**); comparar com a *tela* exige P3 | **P** a **G** |
| 5 | Muita informação — a API dá conta? | ✅ **sim** | Nada. O limite hoje é **de custo**, não da API | — |
| 6 | Botão está funcionando? | ❌ | Camada estática **P/M**; clique real exige P3.1–P3.3 | **P** a **G** |
| 7 | Vídeo está rodando? | ❌ | Idem — arquivo existe é **P**; dar play é **G** | **P** a **G** |
| 8 | Link/pop-up/modal abre? | ❌ | Idem | **P** a **G** |
| 9 | Vídeo está sem som? | ❌ | **Não precisa de IA** — `ffprobe` resolve | **P** |

**A leitura de negócio:** cinco das nove (1, 2, 6, 7, 8) dependem do mesmo
pré-requisito — **renderizar o curso num navegador headless**, que é o P3.1 do
backlog e já estava marcado como esforço **G**. Isso muda a conversa: não são
cinco pedidos separados, são cinco usos de uma capacidade só. Se o P3 for
construído, cinco destas perguntas passam de "não" para "sim ou quase".

Duas (5 e 9) são baratas ou já resolvidas. Duas (3 e 4) precisam de decisão de
produto antes de decisão técnica.

---

## 2. O que o sistema enxerga hoje (a fronteira real)

Vale deixar explícito, porque quase toda resposta acima decorre disto.

O worker abre o `.zip`, varre os arquivos e extrai **fragmentos de texto** de
HTML, JavaScript, JSON, PPTX (`<a:t>`) e DOCX (`<w:t>`). Cada fragmento vira um
registro `{arquivo, texto, tipo, âncora}`. Esses fragmentos — e nada além deles
— são enviados à IA em lotes.

O que **nunca** entra no envio à IA:

- imagens (`.png`, `.jpg`, `.svg`) — sequer são lidas;
- vídeo e áudio (`.mp4`, `.mp3`) — sequer são lidos;
- CSS, layout, posicionamento, cor, contraste;
- o resultado de executar o JavaScript (a tela como o aluno vê);
- qualquer noção de "esta tela vem depois daquela".

O modelo recebe uma lista de frases fora de contexto visual. Ele é excelente
nisso — é exatamente para isso que o pipeline foi desenhado — mas é uma
limitação de **arquitetura**, não de qualidade do modelo. A Claude tem visão
nativa e boa; nós é que nunca damos uma imagem a ela.

---

## 3. Pergunta 5 — "quando é muita informação, a API vai dar conta?"

Respondo primeiro porque é a única com resposta medida, e a resposta é **sim**.

**A API não é o gargalo.** O modelo em uso (`claude-opus-5`) tem janela de
contexto de **1 milhão de tokens**. O sistema nem chega perto disso, porque não
manda tudo de uma vez: quebra em lotes de 100 fragmentos e manda em paralelo.

Três mecanismos já implementados evitam o problema antes que ele exista:

| Mecanismo | O que faz | Ganho medido |
|---|---|---|
| **Deduplicação** (RF-021) | "Avançar", "Voltar", rodapé repetem em toda tela; manda **um** representante e reexpande o apontamento para todas as ocorrências | Em pacote real, corta uma fatia grande do volume |
| **Lotes de 100** | Cada chamada é pequena, independente e **retentável** — um lote instável não derruba a revisão | Resiliência, não custo |
| **Cache de prompt** | O prompt de sistema + regras (~2.300 tokens) é idêntico em todos os lotes; do 2º em diante é servido do cache | **~10%** do preço nesse trecho |

**Medição real** (curso da CAIXA, pacote de 43 MB): 868 fragmentos → 821 textos
distintos → 9 lotes → **~US$ 1,25 e 11 minutos**.

**O limite que existe é deliberado e é de custo, não técnico.** A variável
`IA_MAX_LOTES` está em **40** — ou seja, teto de **4.000 textos distintos** por
revisão (cerca de 5× o maior pacote real que já processamos). Ao ultrapassar, o
sistema **não falha**: analisa os 40 primeiros lotes e conclui a revisão como
**"Concluído Parcial"**, deixando explícito no relatório que parte do pacote não
foi analisada.

> **Decisão registrada:** o teto de 40 lotes é uma trava de orçamento, ajustável
> por variável de ambiente sem tocar em código. Se aparecer um pacote
> legitimamente maior, a pergunta certa não é "a API aguenta?" (aguenta) e sim
> "quem aprova gastar ~5× US$ 1,25 nessa revisão?".

---

## 4. Perguntas 1, 2 e 4 — imagem, UX e roteiro

As três dependem de o sistema **ver a tela**. Vale separar o que cada uma pede.

### 4.1 Texto × imagem faz sentido? (pergunta 1)

**Tecnicamente possível, e a IA dá conta.** A Claude processa imagens
nativamente, em alta resolução (até 2576 px no lado maior), e comparar
"o texto diz X, a imagem mostra Y" é exatamente o tipo de tarefa em que ela vai
bem.

O que falta **não é o modelo, é o insumo**: alguém precisa produzir a imagem.
Isso é o P3.1/P3.2/P3.3 do backlog — subir um navegador headless, simular o
runtime do LMS (SCORM não roda solto: espera uma API de LMS presente) e navegar
automaticamente entre as telas capturando cada uma. Só depois disso a imagem
existe para ser enviada junto do texto.

**Custo estimado, para dimensionar a decisão:** uma imagem em resolução cheia
consome até ~4.784 tokens de entrada, ≈ **US$ 0,024 por tela** só de entrada. Um
curso de 100 telas ≈ **US$ 2,40** adicionais — ou seja, a revisão visual custaria
na ordem de **2 a 3× o que a revisão de texto custa hoje**. É estimativa de
ordem de grandeza, não medição.

### 4.2 UX: validar e ajustar? (pergunta 2)

Precisa quebrar em duas.

**Validar: sim, com o P3.** Apontar problemas de UX visíveis numa captura —
texto cortado, sobreposição, contraste ruim, botão sem afordância, hierarquia
visual confusa, inconsistência entre telas — é analisável por modelo de visão.
É o RF-045 (`escopo = Visual`), e o campo já existe no banco esperando.

**Ajustar: não, e isso é decisão tomada, não limitação.** Ajuste visual
significa alterar CSS — que é **código**, não texto de conteúdo. O v1.2 §5 e o
v1.4 §3 já registram: `escopo = Visual` é **nunca auto-aplicável**. O motivo é o
mesmo que fez o RF-035 ser conservador: reescrever CSS às cegas quebra o curso
de formas que a validação pós-edição não pega, e um SCORM corrompido é pior que
nenhum SCORM. A entrega para UX é **apontamento com captura anexada**, para o
designer gráfico decidir.

> **Decisão registrada:** revisão de UX entra como **diagnóstico**, nunca como
> correção automática. Mantida a regra do v1.2.

### 4.3 Comparar roteiro com o que está na tela? (pergunta 4)

Esta é a mais barata das três, e vale separar em duas ambições muito diferentes:

| Variante | O que compara | Precisa de P3? | Esforço |
|---|---|---|---|
| **A — roteiro × texto do pacote** | O DOCX/PPTX do roteiro contra os fragmentos extraídos do SCORM | **Não** | **P/M** |
| **B — roteiro × tela renderizada** | O roteiro contra a captura da tela como o aluno vê | **Sim** | **G** |

A variante **A** é quase gratuita hoje: o sistema **já** lê DOCX e PPTX (P5.1/P5.2,
entregues em 2026-07-27) e já extrai texto de SCORM. Falta apenas (i) permitir
anexar um segundo arquivo como "roteiro de referência" na mesma revisão e
(ii) uma etapa de comparação que pergunte à IA "o que está no roteiro e não
chegou à tela, e o que está na tela e não estava no roteiro".

Isso pega os erros que mais doem na prática — parágrafo do roteiro que não foi
implementado, texto trocado entre telas, versão desatualizada publicada — sem
navegador, sem visão, sem fornecedor novo.

A variante **B** só acrescenta valor sobre a A quando o problema é de
*apresentação* (o texto está lá, mas cortado/escondido/fora de ordem). Depende
inteiramente do P3.

> **Recomendação:** a variante A é o melhor retorno por esforço de todo este
> adendo. Registrada como **P6.1** no backlog.

---

## 5. Perguntas 3 e 9 — vídeo

### 5.1 "Ler o vídeo" (pergunta 3)

**A API da Claude não processa vídeo nem áudio.** Ela aceita texto, imagens e
PDF — não há entrada de vídeo, e não há transcrição de áudio. Isso não é
limitação de plano ou de configuração; a capacidade não existe no produto.

Isso não fecha a porta, mas define o caminho em três fases de custo crescente,
já registradas no BACKLOG §P5.3 e reafirmadas aqui:

| Fase | O que é | Dependência | Esforço |
|---|---|---|---|
| **1 — legenda** | Se o pacote traz `.vtt`/`.srt`, isso é **texto puro**: entra no pipeline atual sem nenhuma capacidade nova | Nenhuma | **P** |
| **2 — transcrição** | Vídeo sem legenda exige speech-to-text de terceiro (Whisper, AWS Transcribe, Google STT), com custo por minuto de áudio | **Fornecedor novo** + decisão de dados | **G** |
| **3 — o vídeo em si** | Lorem ipsum num frame, slide fora de sincronia com a narração, pronúncia errada | P3 pronto e validado | **maior que P3** |

A Fase 1 merece nome próprio: **legenda não é "revisão de vídeo"**. O caderno
v1.0 marcou "áudio e vídeo" como *Won't have*, mas essa decisão é sobre analisar
o conteúdo sonoro/visual — não sobre revisar um texto que o próprio cliente
escreveu e embutiu no pacote. Tratar legenda como texto é coerente com o escopo
atual, não uma exceção a ele.

A Fase 2 tem uma implicação que **não é técnica**: mandar áudio de curso de
cliente para um terceiro é uma decisão de privacidade de dados, e o documento
`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` precisa ser estendido antes de qualquer
piloto.

### 5.2 "Vídeo está sem som?" (pergunta 9)

**Esta é a boa notícia do lote: não precisa de IA nenhuma.**

Ausência de trilha de áudio é um fato objetivo do arquivo, legível por
ferramenta padrão (`ffprobe`) em milissegundos e a custo zero. Dois níveis:

1. **Sem trilha de áudio** — o `.mp4` não tem stream de áudio. Detecção trivial,
   resultado binário, zero falso positivo.
2. **Trilha presente, mas silenciosa** — arquivo tem áudio, mas o volume é
   praticamente nulo (erro de exportação clássico). Detectável por análise de
   nível de volume, ainda sem IA, com um limiar a calibrar.

> **Decisão registrada:** verificação de mídia é **checagem técnica
> determinística**, não revisão por IA. Deve viver numa etapa separada do
> pipeline, ao lado da validação de pacote — não no envio à Anthropic.
> Registrada como **P6.3**.

---

## 6. Perguntas 6, 7 e 8 — "está funcionando?"

Botão funciona, vídeo roda, link/pop-up/modal abre. **Isto não é revisão
linguística — é teste funcional (QA), outra disciplina.** Vale dizer com todas
as letras, porque é uma expansão real de proposta de valor do produto, não um
ajuste no que existe.

Mesmo assim, boa parte do valor é alcançável barato, porque **a maioria dos
"não funciona" tem causa estática e detectável sem executar nada**:

| Camada | Como detecta | Pega | Não pega | Esforço |
|---|---|---|---|---|
| **Estática** (sem navegador, sem IA) | Lê o pacote e confere referências | `href`/`src` apontando para arquivo que não existe no `.zip`; mídia com 0 byte; âncora órfã; link externo com domínio malformado; `onclick` chamando função que não está definida em nenhum `.js` | Coisas que só quebram em execução | **P/M** |
| **Runtime** (navegador headless) | Executa o curso e interage | Clicar no botão e confirmar que algo aconteceu; modal abre; vídeo dá play; navegação avança | — | **G** (P3.1–P3.3) |

A camada estática é uma verificação **determinística** — sem IA, sem custo por
execução, sem falso positivo de julgamento. Na experiência de e-learning, link
quebrado e mídia ausente respondem por uma fatia grande dos defeitos reportados
em homologação. Vale construir mesmo que o P3 nunca saia.

A camada runtime é o mesmo P3.1–P3.3 das perguntas 1 e 2 — reforçando o ponto do
resumo: **um investimento, cinco perguntas respondidas**.

> **Decisão pendente (produto, não técnica):** aceitar teste funcional muda o
> que o sistema é. Hoje ele se apresenta como revisor linguístico; passar a
> responder "o botão funciona?" o aproxima de uma ferramenta de QA de e-learning.
> É a mesma pergunta de posicionamento que o P5.1/P5.2 já levantou ao aceitar
> PPTX/DOCX ("isto ainda se chama revisão de SCORM?"), agora numa dimensão
> maior. Vale decidir antes de construir.

---

## 7. Itens novos propostos para o backlog

Consolidando o que este adendo levanta e ainda não estava registrado:

| # | Item | Origem | Esforço | Por que priorizar (ou não) |
|---|---|---|---|---|
| **P6.1** | Roteiro de referência como segundo insumo da revisão (variante A da §4.3) | Pergunta 4 | **P/M** | Melhor retorno por esforço do adendo: reaproveita 100% do que já existe (leitura de DOCX/PPTX + extração de SCORM) |
| **P6.2** | Verificação estática de integridade: links, mídia e referências quebradas | Perguntas 6, 7, 8 | **P/M** | Determinística, sem IA, sem custo por execução; pega defeito real de homologação |
| **P6.3** | Verificação de mídia: vídeo sem trilha de áudio / trilha silenciosa | Pergunta 9 | **P** | `ffprobe`, custo zero, resultado binário |
| **P6.4** | Decisão de produto: o sistema entra em QA funcional? | Perguntas 6, 7, 8 | — | Não é código. Bloqueia o dimensionamento do P3 runtime |

Itens 1, 2, 6, 7 e 8 **não** geram entradas novas: já estão cobertos por
**P3.1–P3.4** (renderização headless + análise visual) e **P5.3** (vídeo), que
seguem no backlog com os esforços lá registrados.

---

## 8. O que este adendo NÃO decide

Registrado para a próxima revisão não precisar redescobrir:

- **Não aprova o P3.** O adendo mostra que cinco perguntas dependem dele e
  estima o custo adicional (~2–3× por curso), mas priorizar é decisão de time.
- **Não escolhe fornecedor de transcrição** (Fase 2 do vídeo) — depende de
  estender o `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`.
- **Não define limiar de "trilha silenciosa"** (P6.3) — precisa de amostra real
  de curso com o defeito para calibrar.
- **Não mede** nada do que está aqui. Todos os custos de visão são estimativa
  por tabela de preço, não execução. A única medição real citada (US$ 1,25 /
  11 min / 821 textos) é do pipeline de texto atual.
