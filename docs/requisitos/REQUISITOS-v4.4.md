# Adendo v4.4 — O primeiro cliente real entra pelo catálogo: GOL, 33 regras e 488 ajustes mapeados

> **Data: 2026-08-18.** Pedido do responsável: analisar os 4 documentos de
> ajuste do cliente GOL (em `dados-cliente/gol/`, fora do Git), **registrar as
> regras do cliente no sistema** e mapear tudo para o sistema. Zero chamada de
> IA, zero migração, zero mudança em `app/` — a rodada inteira usou o que o
> P1.5/P1.6 construíram. A análise detalhada, com conteúdo de cliente, vive em
> `dados-cliente/gol/ANALISE-GOL.md`; aqui fica o que é decisão e método.

## 1. O que os documentos são

Quatro PPTX de "ajustes internos" (26 a 243 slides), no padrão da casa para a
GOL: os slides iniciais trazem as **regras do cliente** (um bloco operacional
e um bloco de "Padronizações DI" — o linguístico), e o miolo é um **cartão por
ajuste** (solicitação, print, localização, status, observações), somando
**488 cartões**. Dois templates coexistem (04/03/2026 e um mais antigo); a
fonte canônica adotada foi o mais recente, que contém o superconjunto das
padronizações.

## 2. O que foi cadastrado (e o que de propósito não foi)

**Cliente `GOL` (id 3), 4 projetos (ids 2–5), 33 regras (ids 17–49)** — tudo
pelos **endpoints reais do Admin** com trilha de auditoria (`regra.criar`,
usuário 1), não por SQL: o caminho que o P1.6 existe para dar. 32 regras no
nível do cliente e 1 no nível do projeto (Orange Cap, item que o próprio
template declara ser dos cursos 3294221/22).

- **Precedência conferida depois do cadastro:** a regra GOL `horas` sobrepõe
  a homônima do padrão da casa **só para a GOL**; a regra do Orange Cap não
  vaza para os outros projetos GOL; o cliente Demonstração segue intocado.
  É o RF-014 fazendo na produção o que o teste sempre prometeu.
- **Nada nasceu auto-aplicável em massa.** Nenhuma regra entrou como Termo
  Proibido com substituto: as maiúsculas do Tom de Voz dependem de contexto
  ("time" nem sempre é o Time GOL). Severidade Média por padrão; Alta em três
  (caixa alta, Safety/Security não traduzir, citação direta intocável) — em
  que "corrigir" introduziria erro. Ajuste fino é do responsável, na tela.
- **Ficaram fora do catálogo, por decisão:** as regras de processo/entrega
  (Drive, WeTransfer, RO/RQ, planilha de temporizador, menu lateral, logos,
  editáveis) — não há material onde verificá-las; estão documentadas na
  análise. E o "Tom de Voz GOL 2022.pdf" citado pelo template virou
  recomendação: subir como **guia de estilo (RF-011)** quando o PDF chegar.

## 3. Os 488 cartões, mapeados para o sistema

Classificação multi-rótulo por palavra-chave (heurística declarada; 23 de 488
sem rótulo, lidos um a um): **linguístico 221 · padronização GOL 195 ·
áudio/vídeo 170 · reescrita/conteúdo 139 · visual 49 · funcional 12 · idioma
6.** No nível do cartão: **83% tocam texto alcançável pela revisão de texto**;
12% são exclusivamente áudio/vídeo, visual ou funcional.

Três leituras:

1. **A família que o cadastro destrava é a segunda maior (195).** E protege
   nos DOIS sentidos: num cartão real, a revisora de QA sugeriu caixa baixa em
   "companhias" e levou "Padrão da GOL." como resposta — sem as regras, a IA
   cometeria o mesmo falso positivo; com elas, aponta a violação E cala o
   engano.
2. **Pontuação em legenda é revisável hoje** — os cartões `LEG>>` (dezenas,
   no curso de vídeos) são vírgula e ponto em legenda, e o `.srt` é formato
   aceito desde a Fase 1. O próprio template GOL manda entregar legendas em
   srt: basta incluí-las nos envios.
3. **Lettering/locução (170 ocorrências) é o maior bloco fora de alcance** —
   revisão de vídeo, Fase 4 do roadmap, agora com número que dimensiona o
   que ela valeria para este cliente.

## 4. Os links não são entrada, e agora com sonda

Os 4 links da Articulate (share e Review 360) devolvem **casca vazia sem
JavaScript** — sondados em 2026-08-18, confirmando a investigação da v2.0
§4.3 e a decisão de 2026-08-01 (link descartado como entrada). O caminho para
revisar/medir os cursos corrigidos é o **export** (ZIP web ou SCORM), que o
pipeline já aceita. Nenhuma linha de código de link foi escrita.

## 5. A lição da rodada (família do medidor, morta dentro da sessão)

O primeiro despejo dos PPTX devolveu **zero texto** para dois decks — 26 e
105 slides "vazios". O extrator de sessão procurava `txBody` no namespace
errado (`a:` em vez de `p:`), e a conclusão "os ajustes estão em imagem"
estava a um passo de virar análise. O que a matou foi a regra de sempre:
**olhar o dado cru antes de concluir** — o XML do slide tinha 62 runs de
texto, começando pelas regras do cliente. Mesma família dos tropeços de
medição das v2.6/v3.0; desta vez o custo foi minutos, porque a verificação
veio antes da conclusão, não depois.

## 6. O que fica aberto (decisões do responsável)

1. **Exportar os 4 cursos** (ZIP/SCORM) para `dados-cliente/gol/` — habilita
   o replantio (gabarito GOL) e a primeira revisão real com as regras.
2. **Primeira revisão real GOL** (~US$ 0,60/curso na configuração padrão):
   autorização e teto antes, como sempre.
3. **Produtizar o minerador de ajustes?** O parser dos dois templates ficou
   como ferramenta de sessão; virar `scripts/` versionado com teste por
   mutação é trabalho a decidir quando houver segundo cliente com documento
   no mesmo padrão.
4. **Tom de Voz GOL 2022.pdf** como guia RF-011, quando disponível.
