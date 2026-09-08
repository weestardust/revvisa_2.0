# Documentação — índice

Toda a documentação do projeto vive aqui desde **2026-08-02**. Antes eram 10 arquivos
soltos na raiz, misturados a `.bat`, banco, backups e material de cliente.

**A única exceção é o [`CLAUDE.md`](../CLAUDE.md), que fica na raiz** — é onde a
ferramenta o procura por convenção, e ele é o retrato do **estado atual** do sistema.
Comece por ele se a pergunta for *"como está isso hoje?"*.

## Para quem é cada pasta

| Pasta | Para quem | O que tem |
|---|---|---|
| [`produto/`](produto/) | diretoria, negócio, comercial | o que o sistema faz, quanto custa, o que falta |
| [`tecnico/`](tecnico/) | quem programa e quem decide infraestrutura | achados de auditoria, plano de ataque, política de dados |
| [`requisitos/`](requisitos/) | quem pergunta *"por que isso é assim?"* | histórico datado, um adendo por marco |

## produto/

| Documento | Para quê |
|---|---|
| [PROMPT-REDESIGN-TELAS.md](produto/PROMPT-REDESIGN-TELAS.md) | **Para quem for redesenhar as telas, depois de 09/09.** O prompt completo: quem usa, as seis telas, os seis problemas de hierarquia observados no primeiro uso real, as restrições duras (sem CDN, CSS por tabela fixa, acessibilidade medida em 320 px) e os entregáveis — cada mudança precisa nomear o problema que resolve |
| [GUIA-DO-REVISOR.md](produto/GUIA-DO-REVISOR.md) | **Para quem vai usar o sistema.** Escrito em 2026-09-06 com o que revisões reais ensinaram: por que "Aceitar selecionados" pode aceitar zero (é o APL-1, não defeito), o que fazer quando dois apontamentos disputam o mesmo trecho, por que "auto-aplicável" não quer dizer "conferido", e a regra de ouro — abrir o arquivo entregue antes de mandar ao cliente |
| [PILOTO-CONTROLADO-31-08.md](produto/PILOTO-CONTROLADO-31-08.md) | **Como operar a primeira semana.** Por que o piloto e controlado (cada risco aberto tem uma contencao que so funciona com pouca gente e gente conhecida), quem entra, o que olhar todo dia, **como parar** e quando o piloto acaba — com criterios de saida e de aborto |
| [CAPACIDADES-RELEASE-31-08.md](produto/CAPACIDADES-RELEASE-31-08.md) | **O que o sistema faz e o que NAO faz, em 2026-08-28.** Uma pergunta so, conferida contra o codigo e nao contra o backlog: implementado, beta, indisponivel, dependente de infraestrutura ou planejado. E a lista das afirmacoes que ele corrige nos outros documentos. **Quando divergir de outro documento sobre o estado de HOJE, vale este** |
| [RELATORIO-EXECUTIVO.md](produto/RELATORIO-EXECUTIVO.md) | **Documento de apresentação à diretoria.** Medições de tempo, custo, qualidade da revisão e cobertura por ferramenta de autoria. É onde moram os **custos medidos por tipo de revisão** |
| [RESUMO-E-CUSTOS.md](produto/RESUMO-E-CUSTOS.md) · [.html](produto/RESUMO-E-CUSTOS.html) · [.pdf](produto/RESUMO-E-CUSTOS.pdf) | Visão de negócio: como o sistema funciona, preços de tabela conferidos na fonte e modelo de cobrança dos fornecedores. O `.html` é a fonte do PDF — regere com `gerar-pdf.bat` |
| [COMPARACAO-TRES-REVISOES.md](produto/COMPARACAO-TRES-REVISOES.md) | **O mesmo curso revisado por Gemini, Anthropic e ChatGPT** (2026-08-06). O que cada um acha e o que só um deles acha; onde o nosso relatório tinha 51% de ruído; o recall medido contra erros reais; e por que as três não respondem a mesma pergunta |
| [COMPARATIVO-PROVEDORES-IA.md](produto/COMPARATIVO-PROVEDORES-IA.md) · [.html](produto/COMPARATIVO-PROVEDORES-IA.html) · [.pdf](produto/COMPARATIVO-PROVEDORES-IA.pdf) | **Para a diretoria: qualidade × custo dos três provedores DENTRO do sistema** (medição de 2026-08-17, 12 execuções pagas contra o gabarito). Abre com resumo executivo; traz o perfil de cada IA (cada uma acha uma família que as outras não), os cenários de combinação com preço (repetir o mesmo provedor × rodada tripla com documento único deduplicado), a projeção mensal em R$ e as decisões em aberto. O `.html` é a fonte do PDF — regere com `gerar-pdf.bat` |
| [BACKLOG.md](produto/BACKLOG.md) | O que falta, com esforço e origem de cada item (P0–P7) |
| [CADERNO-DEFINITIVO.md](produto/CADERNO-DEFINITIVO.md) | Caderno de requisitos original consolidado |

`RELATORIO-EXECUTIVO` e `RESUMO-E-CUSTOS` se sobrepõem em custo e riscos, mas **não são
redundantes**: a medição de *qualidade da revisão* e de *cobertura por ferramenta* mora no
primeiro; os preços conferidos na fonte e o modelo de cobrança, no segundo.

## tecnico/

| Documento | Para quê |
|---|---|
| [PLANO-EVOLUCAO.md](tecnico/PLANO-EVOLUCAO.md) | **Plano de ataque vigente.** Itens por dimensão da auditoria, com critério de aceite. Item sem critério de aceite não entra |
| [ESTADO-DO-SERVIDOR-04-09.md](tecnico/ESTADO-DO-SERVIDOR-04-09.md) | **O servidor, medido de dentro em 2026-09-04.** Como entrar (a chave certa é a `gcp_ed25519`), o que está publicado (**`master`, 28 commits atrás do `rc-31-08`**), a **ordem** de subir o `rc-31-08` sem derrubar o serviço — `CONFIA_EM_PROXY` primeiro, senão o M3 recusa o boot — e a **matriz de acesso medida**: soberano dentro da VM, somente leitura no GCP. Traz os quatro riscos abertos, com a falta de backup do banco em primeiro lugar |
| [AUDITORIA-01-09.md](tecnico/AUDITORIA-01-09.md) | **A auditoria de 01/09 e o que aconteceu com cada achado** depois das três rodadas de correção: 34 achados, 26 fechados, 8 abertos — e **5 dos 8 dependem do responsável**. Traz também as nove mutações que passaram verdes, que é a parte que se aproveita na próxima rodada. |
| [AUDITORIA-TECNICA.md](tecnico/AUDITORIA-TECNICA.md) | Achados de segurança e qualidade, por severidade, com o método de medição e a declaração de conflito de interesse |
| [PLANO-DE-PRODUCAO.md](tecnico/PLANO-DE-PRODUCAO.md) | **O que falta para sair da máquina do responsável.** Homologação e produção em etapas, com o que é bloqueador e o que é desejável |
| [RELATORIO-RELEASE-CANDIDATE-31-08.md](tecnico/RELATORIO-RELEASE-CANDIDATE-31-08.md) | **A entrega do ciclo de release candidate (2026-08-28).** Veredito, o que mudou por P0/P1, testes executados e os NAO executados com motivo, migracoes, riscos abertos, rollback e o roteiro de smoke test. E o documento que vai para a auditoria independente |
| [PEDIDO-DE-INFRAESTRUTURA.md](tecnico/PEDIDO-DE-INFRAESTRUTURA.md) | **Para entregar a quem vai provisionar.** O que pedir, item a item, para o sistema sair do notebook: VM, Cloud SQL, Redis, TLS, segredos, servicos e agendamentos — com os 7 detalhes que quebram o deploy e os 12 criterios de aceite verificaveis |
| [PLANO-DE-DECOMPOSICAO.md](tecnico/PLANO-DE-DECOMPOSICAO.md) | **ARQ-1**: a ordem de quebrar os 4 módulos grandes (10.421 linhas), uma responsabilidade por rodada. Ordenada por **contrato existente**, não por tamanho |
| [PROPOSTA-QA-FUNCIONAL.md](tecnico/PROPOSTA-QA-FUNCIONAL.md) | **P6.4**: o sistema entra em QA funcional? Recomenda **não** como produto — e uma fatia barata que pega 3 dos 4 bloqueadores achados em curso real, com custo zero de IA. **Decisão do responsável, não técnica** |
| [NOTA-REVISAO-VISUAL-PPTX.md](tecnico/NOTA-REVISAO-VISUAL-PPTX.md) | Nota de arquitetura de 2026-09-01, **sem código**: o que seria preciso para PPTX ter revisão gráfica. O gargalo é renderização (LibreOffice headless na VM), não modelo — e a OpenAI já é selecionável para análise visual hoje, sem código novo. Traz o custo medido, o benchmark possível e a fronteira entre aparência e interação |
| [BASELINE-PROMPT-V1.md](tecnico/BASELINE-PROMPT-V1.md) | Os números do prompt v1 **congelados antes de qualquer alteração** — é contra isto que toda mudança de prompt se compara |
| [INVENTARIO-DE-DADOS.md](tecnico/INVENTARIO-DE-DADOS.md) | Que dado este sistema guarda, onde, por quanto tempo e quem alcança. Base para LGPD e para a retenção |
| [REPRODUTIBILIDADE-DO-AMBIENTE.md](tecnico/REPRODUTIBILIDADE-DO-AMBIENTE.md) | Como reconstruir o ambiente do zero, e o que hoje **não** é reproduzível a partir do repositório |
| [ROTEIRO-SEG-5.md](tecnico/ROTEIRO-SEG-5.md) | **Passo a passo para executar**: rotacionar os segredos e apagar a pasta antiga do OneDrive. Escrito em 2026-08-03 para ser seguido na máquina, com os comandos prontos e o que conferir no fim |
| [SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md](tecnico/SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md) · [.pdf](tecnico/SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.pdf) | Retenção de dados por fornecedor de IA e estratégia de usar (ou não) mais de um |

## requisitos/

Um **adendo datado por marco**, não uma reescrita do anterior — ver
[requisitos/LEIA-ME.md](requisitos/LEIA-ME.md) para o índice completo.

**Não foram consolidados num arquivo só de propósito.** O valor deles é serem imutáveis e
datados, como um registro de commits: juntar tudo daria 3.000 linhas e apagaria a
cronologia, que é justamente a parte útil quando alguém pergunta *"por que isso é assim?"*.

## Uma regra que vale para todos

`scripts/verificar_docs.py` roda na CI e confere que **todo link entre documentos aponta
para arquivo existente**. Ele existe porque link quebrado em markdown **não falha em lugar
nenhum**: o arquivo continua abrindo e só quem clica descobre. A arrumação de 2026-08-02
quebrou 59 links de uma vez — todos consertados e conferidos por ele.

Ao mover ou renomear qualquer documento, rode:

    python -m scripts.verificar_docs
