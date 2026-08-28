# Pedido de release candidate para 31/08/2026

> **Registrado em 2026-08-28**, a pedido do responsável ("Registre e depois
> analise esse prompt"). O texto da §2 é o pedido **verbatim**, sem edição.
> A análise crítica dele — o que já está feito, o que está errado no diagnóstico
> e o que conflita com decisão tomada — está na
> [ANALISE-DO-PEDIDO-RELEASE-31-08.md](ANALISE-DO-PEDIDO-RELEASE-31-08.md).
>
> Este documento é **registro**, não plano aprovado. Nenhuma linha dele foi
> executada no momento em que foi arquivado.

## 1. Contexto

- **Data-alvo do lançamento:** madrugada de segunda-feira, 31/08/2026.
- **Papel do Claude:** implementação e testes.
- **Papel do Codex:** auditoria independente, somente leitura, sobre um commit
  estável, depois da entrega.
- **Instrução de ceticismo, e ela vale para este próprio arquivo:** *"O projeto
  pode ter mudado desde a última auditoria. Não confie cegamente em relatórios,
  backlog, CLAUDE.md ou documentos históricos. Use-os como contexto, mas
  confronte toda afirmação relevante com o código atual."*

## 2. O pedido, verbatim

Estamos preparando o sistema para lançamento na madrugada de segunda-feira, 31/08/2026.

Você será o responsável pela implementação e pelos testes. Depois de concluir, o Codex fará uma auditoria independente, exclusivamente em modo de leitura, sobre um commit estável.

O projeto pode ter mudado desde a última auditoria. Não confie cegamente em relatórios, backlog, CLAUDE.md ou documentos históricos. Use-os como contexto, mas confronte toda afirmação relevante com o código atual.

### Objetivo

Produzir um release candidate seguro e testado para um piloto controlado, sem realizar deploy e sem trabalhar na infraestrutura de produção.

Não implemente novas funcionalidades de produto neste ciclo. O objetivo é estabilização, segurança, honestidade da interface e redução de risco.

### Fora do escopo

Não fazer agora:

- servidor, domínio, DNS, HTTPS, proxy ou firewall;
- provisionamento de PostgreSQL ou Redis;
- containers ou infraestrutura como código;
- deploy;
- backup no servidor real;
- criação de usuários reais;
- uso de dados de clientes;
- funcionalidade de resumo/conteúdo programático em Word;
- revisão gráfica de PPTX;
- correção gráfica automática;
- grandes refatorações;
- troca completa da arquitetura de frontend;
- experimentos pagos sem autorização expressa.

A infraestrutura será responsabilidade do diretor. Apenas documente as configurações e dependências que ele precisará receber.

### Regras de segurança

- Não leia, copie ou exponha valores de `.env`, chaves, tokens ou senhas.
- Não chame APIs reais de IA.
- Não consuma créditos.
- Não use banco real.
- Não execute limpeza, backup, restauração ou migração contra dados reais.
- Testes que escrevem devem usar diretórios temporários e bancos descartáveis.
- Não sobrescreva alterações preexistentes de outro agente ou do usuário.
- Não use reset destrutivo.
- Não faça push ou deploy.
- Faça commits pequenos e explicáveis.
- Antes de começar, registre branch, HEAD e `git status --short`.
- Antes de terminar, repita o registro e informe exatamente o que mudou.

### Escopo de lançamento

O lançamento poderá prometer:

- revisão textual de SCORM, PPTX, DOCX e SRT;
- triagem e edição humana;
- relatórios;
- aplicação segura de ajustes textuais aprovados;
- download autorizado.

O lançamento não poderá prometer:

- revisão gráfica de PPTX;
- teste funcional em LMS;
- verificação de vídeo, animações ou interações;
- correção gráfica automática;
- resumo ou conteúdo programático em Word.

Para PPTX, a interface e a cobertura devem deixar claro:

“PPTX: o texto dos slides é revisado. A aparência gráfica, o posicionamento e a legibilidade visual dos slides não são analisados nesta versão.”

### Prioridade P0 — bloqueadores obrigatórios

#### P0.1 — Corrigir a aprovação em massa

A política atual distingue:

- itens que podem ser aprovados em massa;
- itens que exigem aprovação individual;
- itens que são apenas sugestão.

O modelo possui `permite_aprovacao_em_massa`, mas o endpoint e o frontend não respeitam essa propriedade.

Implemente a barreira no servidor.

Regras:

- aceitar em massa só pode atingir itens com `permite_aprovacao_em_massa=True`;
- rejeitar ou ignorar em massa pode continuar permitido, salvo regra contrária explícita;
- itens que exigem decisão individual devem continuar aceitos pela rota individual;
- a proteção deve existir no servidor, não apenas no JavaScript;
- a API deve informar quantos itens foram atualizados, ignorados e bloqueados pela política;
- o frontend deve explicar por que alguns itens não podem ser aceitos em massa;
- não confiar apenas no campo `objetivo`.

Testes obrigatórios:

1. sugestão objetiva da IA não pode ser aceita em massa;
2. a mesma sugestão pode ser aceita individualmente;
3. ORT-1 determinístico pode ser aceito em massa;
4. regra de cliente com substituto explícito pode ser aceita em massa;
5. apontamento visual nunca se torna aplicável;
6. lote misto não altera silenciosamente os itens proibidos;
7. depois da triagem, o pacote contém apenas o que a política autoriza.

O teste precisa atravessar política → endpoint → status → geração do pacote. Testar apenas a propriedade do modelo não é suficiente.

#### P0.2 — Fazer a cobertura refletir o que realmente aconteceu

Hoje a cobertura visual pode declarar “telas renderizadas” apenas porque a análise foi solicitada.

Corrija isso.

O sistema precisa distinguir:

- solicitado;
- aplicável ao formato;
- telas encontradas;
- telas renderizadas;
- telas enviadas à IA;
- telas analisadas;
- telas descartadas;
- lotes que falharam;
- análise completa, parcial ou não executada.

Não use “nenhum apontamento visual” como prova de que a análise ocorreu.

Se for necessário persistir um pequeno JSON de execução visual na revisão, faça com migração linear e teste em SQLite e PostgreSQL descartáveis. Não sobrecarregue campos com significado diferente.

Critérios:

- zero telas renderizadas nunca aparece como “revisado”;
- ausência de navegador é declarada;
- falha total do provedor é declarada;
- teto de telas gera cobertura parcial;
- PPTX declara que revisão visual não se aplica nesta versão;
- o status final não pode esconder falha integral de uma etapa solicitada.

#### P0.3 — Tornar a limitação de PPTX explícita

Não tente implementar renderização de PPTX neste ciclo.

Na tela de upload, na cobertura e no resultado:

- informar que PPTX recebe revisão textual;
- informar que aparência gráfica não é analisada;
- não permitir que marcar “Telas” produza a impressão de revisão gráfica;
- se possível, desabilitar a opção visual ao selecionar PPTX, com explicação acessível;
- manter o backend conservador mesmo que alguém contorne o frontend.

Criar teste que prove que o usuário recebe esse aviso.

#### P0.4 — Entrada por URL

A entrada por URL possui riscos de DNS rebinding, download integral em memória, comparação frágil de prefixo e registro de query string.

Para o lançamento, prefira a solução de menor risco:

- criar uma configuração explícita para habilitar entrada por URL;
- manter desabilitada por padrão fora de desenvolvimento;
- esconder/desabilitar a opção na interface;
- o backend deve recusar diretamente quando desabilitada;
- não basta esconder o botão;
- registrar apenas host e caminho seguro, nunca query ou fragmento.

Não tente declarar a entrada segura sem testes de:

- redirect para endereço interno;
- DNS rebinding ou resolução divergente;
- resposta acima do limite;
- URL assinada com segredo na query;
- prefixos irmãos como `/v02` e `/v020`.

Se a correção completa não couber no prazo, a funcionalidade deve permanecer desabilitada.

#### P0.5 — Impedir processamento concorrente da mesma revisão

A guarda atual impede reprocessar uma revisão concluída, mas não impede duas execuções simultâneas em estados intermediários.

Implemente uma reivindicação atômica ou lease robusto.

Requisitos:

- somente uma execução pode chegar à primeira chamada de IA;
- worker perdido deve permitir recuperação depois do lease;
- não deixar revisão eternamente presa;
- funcionar em SQLite para testes e PostgreSQL para produção;
- não usar apenas um `if status`, pois duas sessões podem ler o mesmo valor;
- preservar o comportamento de redelivery do Celery;
- não duplicar custo;
- não disputar a mesma pasta de trabalho.

Criar teste concorrente em que duas invocações tentam assumir a mesma revisão e apenas uma prossegue.

Se uma solução robusta não couber no prazo, registre como bloqueador em vez de criar uma trava superficial que impeça a recuperação após queda do worker.

#### P0.6 — Revisão dupla

A revisão de texto atualmente faz duas passadas e usa a união dos achados. Isso ainda não possui medição suficiente de precisão, falsos positivos e custo.

Não faça chamadas pagas.

Ações:

- manter o número de passadas configurável;
- usar comportamento conservador para o release;
- preferir uma passada como padrão de lançamento, salvo decisão expressa e documentada do responsável;
- se duas passadas forem mantidas, achados divergentes devem ser declarados e não podem ganhar automaticamente confiança equivalente aos concordantes;
- registrar corretamente passadas, concordantes, divergentes e custo;
- criar testes gratuitos para união, duplicação semântica, lote perdido e parcialidade.

Não altere o prompt v1/v2 nesta rodada.

#### P0.7 — Teste do caminho completo

Criar ou ampliar um teste gratuito que atravesse:

upload descartável → fila com dublê → extração → filtros → deduplicação → prompt → provedor falso → apontamentos → triagem individual/em massa → edição humana → aplicação → validação → download.

Incluir pelo menos:

- SCORM/HTML;
- PPTX textual;
- DOCX textual;
- SRT;
- resultado parcial;
- falha total;
- cancelamento;
- original ausente;
- conflito de âncoras;
- conteúdo divergente;
- redelivery;
- aplicação recusada;
- autorização entre projetos;
- cobertura visual solicitada e não executada.

Não use API real, Redis real, banco real ou dados de clientes.

### Prioridade P1 — fazer se os P0 estiverem concluídos

#### P1.1 — Retenção de auditoria

A função que remove logs de auditoria após 180 dias existe, mas não é chamada pela limpeza operacional.

Integrar a função ao fluxo de limpeza, preservando:

- simulação por padrão;
- aplicação somente com flag explícita;
- contagem separada;
- testes com banco descartável;
- nenhuma exclusão real durante o desenvolvimento.

Não definir ainda uma nova política de exclusão de guias sem decisão de produto.

#### P1.2 — Limite de custo por revisão

Sem chamar provedores reais:

- calcular um pior caso configurado com lotes, passadas, visual e parecer;
- impedir configurações absurdas;
- expor estimativa/conservadorismo ao usuário ou operador;
- garantir que duas passadas entram na estimativa;
- não apresentar estimativa como cobrança real.

Se exigir uma mudança grande, documentar para depois do lançamento. Não improvisar uma reserva incorreta.

#### P1.3 — Limite de arquivos compactados

Adicionar limites de:

- quantidade de membros;
- profundidade de caminho;
- tamanho por membro;
- total descompactado;
- proporção de compressão quando confiável.

Manter anti-slip e contagem de bytes reais.

#### P1.4 — Documentação corrente

Criar ou atualizar um documento curto de “Capacidades do release 31/08”.

Classificar:

- implementado;
- beta;
- indisponível;
- dependente de infraestrutura;
- planejado.

Remover ou corrigir afirmações de que:

- PPTX recebe revisão gráfica;
- análise solicitada significa análise executada;
- todos os apontamentos objetivos podem ser aprovados em massa;
- auditoria já é automaticamente expirada se isso ainda não for verdade.

Não apagar o histórico; apenas separar história de estado atual.

### Autenticação e infraestrutura

O token em `localStorage` e a ausência de revogação de sessão continuam sendo riscos para exposição pública.

Não faça uma reescrita apressada de autenticação sem testes completos.

Entregue um alerta explícito no relatório final:

- a aplicação atual é adequada a piloto controlado;
- exposição pública depende de HTTPS e decisão sobre sessão;
- se o diretor exigir acesso público irrestrito na segunda-feira, autenticação segura passa a ser bloqueador e o lançamento pode precisar ser adiado.

Não implemente servidor, TLS ou deploy.

### Migrações

Se houver nova coluna:

- criar uma única migração linear sobre o head atual;
- testar upgrade em SQLite descartável;
- testar criação limpa;
- testar PostgreSQL descartável se o arnês existente permitir sem rede externa;
- verificar head único;
- não executar contra banco real;
- documentar rollback, mas não prometer reversão segura sem teste.

### Testes

Classifique antes de executar:

1. estáticos;
2. unitários gratuitos;
3. temporários/banco descartável;
4. infraestrutura/navegador;
5. pagos;
6. destrutivos.

Pode executar 1–3 com isolamento comprovado.

Categoria 4 apenas em ambiente descartável e sem serviço real.

Não executar 5–6.

Executar, quando aplicável:

- nomes/imports;
- JS;
- HTML seguro/XSS;
- acessibilidade estática;
- ambiente/documentação;
- CSS;
- política de aplicação;
- auth;
- custos;
- banco;
- limpeza;
- OOXML;
- visual com dublê;
- cobertura;
- E2E;
- PostgreSQL descartável;
- cobertura de linha/ramificação disponível.

Não considere “quantidade de testes” como prova. Confirme que os novos testes falham por mutação quando a proteção é removida.

### Processo de trabalho

1. Leia integralmente as instruções aplicáveis.
2. Registre o estado inicial.
3. Faça um plano curto.
4. Trabalhe somente nos P0.
5. Execute testes proporcionais.
6. Faça commits pequenos por assunto.
7. Só depois avalie P1.
8. Gere um commit final de release candidate.
9. Pare de editar.
10. Entregue o hash para a auditoria do Codex.

Depois que o commit for entregue ao Codex, não altere o checkout até a auditoria terminar.

Se a auditoria encontrar bloqueador:

- faça a correção em novo commit;
- informe exatamente o delta;
- aguarde nova verificação;
- não misture refatoração ou nova funcionalidade.

### Entrega obrigatória

Ao terminar, apresente:

1. veredito do Claude sobre prontidão;
2. commit inicial e commit final;
3. branch;
4. `git status --short` inicial e final;
5. arquivos alterados;
6. mudanças por P0/P1;
7. testes executados e resultados;
8. testes não executados e motivo;
9. migrações criadas;
10. chamadas externas realizadas;
11. custo gerado;
12. segredos acessados — resultado esperado: nenhum;
13. riscos ainda abertos;
14. funcionalidades desativadas;
15. configurações que o diretor precisará definir;
16. plano de rollback;
17. instruções de smoke test;
18. recomendação final: GO, GO apenas para piloto controlado ou NO-GO.

Critérios mínimos para entregar GO ao Codex:

- aprovação em massa protegida no servidor;
- cobertura visual baseada em execução real;
- limitação de PPTX explícita;
- URL desabilitada ou comprovadamente corrigida;
- processamento duplicado resolvido ou formalmente bloqueando o release;
- suíte gratuita verde;
- migrações descartáveis verdes;
- documentação alinhada;
- nenhuma chamada paga;
- nenhum segredo exposto;
- commit estável identificado;
- nenhuma edição após entregar o commit.
