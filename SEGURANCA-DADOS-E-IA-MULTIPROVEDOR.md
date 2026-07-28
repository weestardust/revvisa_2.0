# Segurança de Dados de Cliente e Estratégia de Múltiplos Provedores de IA

> Documento de apoio à decisão — Sistema de Revisão de SCORM por IA (Revvo)
> Emitido em: 2026-07-28 · Classificação: Confidencial (uso interno Revvo)
> Cobre dois pontos levantados por Igor Magalhães em 2026-07-27/28: segurança dos dados de
> cliente frente a fornecedores de IA, e a possibilidade de usar mais de um fornecedor
> conforme o tipo de tarefa.

---

## Sumário executivo

- O sistema hoje manda **só o texto extraído** dos cursos para a Anthropic (Claude) — nunca
  o arquivo inteiro, nunca imagem. É a menor exposição possível dado que se está usando uma
  API de IA de terceiro.
- A Anthropic **não usa esse conteúdo para treinar modelos**, por contrato comercial padrão,
  e apaga automaticamente em até 30 dias. Existe uma opção mais forte — **Zero Data
  Retention** — para quem negocia isso como cliente enterprise.
- **"Não sair do sistema" no sentido absoluto não existe** enquanto se usa qualquer API de IA
  de terceiro — o texto precisa viajar até o servidor do fornecedor para ser processado. O
  que existe é minimizar o quê sai, garantir contratualmente que não é usado para treinar, e
  reduzir ao máximo o tempo que fica guardado lá.
- **Duas lacunas do nosso lado ainda estão abertas** e pesam mais do que a política do
  fornecedor: o banco de dados local guarda o texto do curso sem criptografia, e as
  credenciais reais (chave da API, segredo de sessão) vivem num arquivo dentro de uma pasta
  sincronizada pelo OneDrive.
- **Usar mais de um fornecedor de IA (ex.: Gemini para imagem, Claude para texto) é viável
  hoje**, porque a parte de imagem (revisão visual) ainda não foi construída — é decisão de
  arquitetura, não retrabalho. Mas cada fornecedor novo é **um contrato de dados novo, uma
  conta de billing nova e um risco de crédito esgotado novo** (igual ao que já aconteceu com
  a Anthropic). Recomenda-se manter Claude para texto (já calibrado) e, se for usar outro
  fornecedor para imagem, medir antes de comprometer — e nunca usar a camada gratuita de
  nenhum fornecedor com dado real de cliente.

---

## Parte 1 — Segurança dos dados de cliente

### 1.1 Como o dado flui hoje, passo a passo

```
Curso do cliente (SCORM/PPTX/DOCX)
        │
        ▼
 Fica no seu servidor (upload, banco, arquivo temporário)
        │
        ▼
 Sistema extrai SÓ o texto revisável (frases, botões, títulos — nunca a imagem, nunca o
 arquivo binário inteiro, nunca o pacote completo)
        │
        ▼
 Esse texto (só ele) é enviado à API da Anthropic para revisão linguística
        │
        ▼
 A resposta (sugestões de correção) volta e fica guardada no SEU banco de dados
        │
        ▼
 O curso original, o relatório final e o pacote corrigido nunca saem do seu servidor
```

**O que isso significa na prática:** o arquivo do cliente, o histórico de revisões, o
relatório em Excel, o pacote corrigido — tudo isso mora só na infraestrutura da Revvo. A
**única** coisa que atravessa a internet até um fornecedor externo é o texto puro das telas
do curso, no momento da revisão.

### 1.2 O que "a Anthropic não treina com meus dados" quer dizer, em termos simples

Toda empresa que constrói um serviço de IA (Anthropic, Google, OpenAI) treina seus modelos
gerais usando uma quantidade enorme de texto. A pergunta que importa é: **o texto que EU
mando pela API dela entra nessa mistura de treinamento futuro?**

Para a Anthropic, a resposta contratual é **não**, por padrão, para quem usa a API comercial
(que é o caso deste projeto). Isso está escrito no acordo comercial da Anthropic
(Commercial Services Agreement) e vale tanto para o texto que você envia (input) quanto para
a resposta que a IA devolve (output).

**Isso é diferente de "a Anthropic nunca vê o texto".** Ela vê — precisa ver, para processar
e responder. A garantia é sobre o que ela **faz** com o que viu depois: não usa para
melhorar o modelo, e apaga em um prazo definido (próxima seção).

### 1.3 Quanto tempo o texto fica guardado lá

| Modalidade | O que acontece com o texto enviado |
|---|---|
| **Padrão (o que usamos hoje)** | Apagado automaticamente em até **30 dias** após o processamento |
| **Zero Data Retention (ZDR)** — para clientes enterprise elegíveis | **Não é guardado praticamente nada** — só o mínimo para detectar uso abusivo do sistema (ex.: alguém tentando gerar conteúdo ilegal), nada além disso |

O ZDR é a configuração mais forte disponível hoje no mercado de IA por API. Não é algo que
se ativa sozinho — é um pedido comercial à Anthropic, normalmente associado a um plano
enterprise. **Recomendação:** se o volume de clientes/cursos justificar, vale abrir essa
conversa com o time comercial da Anthropic e pedir ZDR para a conta da Revvo.

### 1.4 O que já está protegido hoje (não precisa de ação)

Uma auditoria técnica completa do sistema (2026-07-27) já confirmou que estes pontos estão
sólidos:

- Cada usuário só acessa os clientes e projetos aos quais foi explicitamente atribuído —
  testado e confirmado, sem brechas.
- Não existe nenhuma forma de um usuário "adivinhar" ou acessar dados de outro cliente por
  manipulação de link ou URL.
- Senhas são armazenadas com hash criptográfico forte (bcrypt), nunca em texto puro.
- Não há vazamento de informação técnica (erro interno, stack trace) para quem usa o
  sistema.
- Proteção contra os ataques mais comuns de aplicação web (injeção de SQL, path traversal em
  upload de arquivo) já implementada e testada.

### 1.5 O que ainda precisa de ação — em ordem de prioridade

| # | Lacuna | Por que importa | Situação |
|---|---|---|---|
| 1 | **Banco de dados sem criptografia em repouso** | O texto do curso do cliente (frases, sugestões, justificativas) fica gravado em texto puro no arquivo do banco de dados. Se alguém tiver acesso físico ou cópia desse arquivo, lê tudo sem esforço. | Pendente — item já mapeado no backlog técnico (P0.3) |
| 2 | **Credenciais reais numa pasta sincronizada pelo OneDrive** | A chave da API da Anthropic e a senha-mestra de sessão do sistema vivem num arquivo `.env`, dentro da pasta do projeto, que o OneDrive replica para qualquer outro computador/conta ligado à mesma conta da nuvem. Não houve vazamento até hoje, mas o desenho é frágil — não existe um "cofre" de senhas de verdade. | Pendente — recomenda-se mover para uma solução de cofre de segredos (mesmo que simples) antes de operar com clientes reais em produção |
| 3 | **Comunicação sem HTTPS obrigatório ainda** | Hoje, em desenvolvimento, a comunicação entre o navegador e o servidor não é forçada a ser criptografada. Em produção isso é obrigatório. | Pendente — é configuração de infraestrutura de produção, não é bug de código |
| 4 | **Texto formal de "não uso para treinamento" com evidência contratual** | Já sabemos que a política da Anthropic garante isso (seção 1.2), mas ainda não existe um documento formal, assinado/anexado, citando a cláusula exata do contrato da Revvo com a Anthropic. | Pendente desde a primeira versão do caderno de requisitos (2026-07-25) |
| 5 | **Negociar Zero Data Retention** | Reduz a exposição de "30 dias guardado" para "praticamente nada guardado". | Ainda não solicitado — depende de decisão comercial |

### 1.6 Resumo em uma frase

**Hoje, o maior risco de segurança não é o fornecedor de IA — é a forma como guardamos e
protegemos os dados no nosso próprio lado** (criptografia em repouso e cofre de segredos).
A política da Anthropic já resolve a parte que ela controla; a parte que nós controlamos
ainda tem lacunas mapeadas e pendentes.

---

## Parte 2 — Diferenciar o fornecedor de IA por tipo de demanda

### 2.1 Por que essa pergunta faz sentido agora

O sistema hoje só revisa **texto**. A revisão de **aspectos visuais** (layout, imagens,
consistência de marca — pensada para o perfil de Designer Gráfico) é uma funcionalidade que
**ainda não foi construída**. Isso significa que decidir "que IA usar para imagem" não é uma
troca de algo que já funciona — é uma decisão de arquitetura de algo que começa do zero, o
que é o melhor momento possível para decidir bem.

### 2.2 Cada fornecedor consegue fazer os dois tipos de tarefa

Um ponto importante a desfazer: **não é que o Claude "não sabe" analisar imagem e o Gemini
"não sabe" analisar texto.** Os dois fazem as duas coisas. A pergunta não é de capacidade
técnica pura, é de **custo, qualidade medida, e complexidade de manter dois fornecedores ao
mesmo tempo**.

### 2.3 Comparação de política de dados entre fornecedores

Isso é o ponto mais importante antes de decidir usar um segundo fornecedor: cada empresa tem
sua própria política, e elas não são idênticas.

| | Anthropic (Claude — em uso hoje) | Google (Gemini) |
|---|---|---|
| API paga (uso comercial normal) | Não treina com seus dados | Não treina com seus dados |
| **Camada gratuita / teste rápido** | N/A (a API sempre é paga) | **ALERTA: usa seu conteúdo para melhorar o produto — pode ser visto por revisor humano da Google** |
| Retenção zero para grandes clientes | Disponível (ZDR) | Disponível via aditivo contratual no Vertex AI (a versão empresarial do Gemini) |

**O alerta que realmente importa:** se algum dia alguém do time testar o Gemini pela via
gratuita (o "Google AI Studio", muito comum para prototipar rápido) usando um curso real de
cliente, esse conteúdo pode entrar no treinamento do Google e ser visto por um humano. Isso
quebraria exatamente a garantia que estamos protegendo com a Anthropic hoje.

**Regra a adotar se qualquer fornecedor novo entrar no sistema:** nunca a camada gratuita
com dado real de cliente. Sempre a via paga/empresarial, com os termos de dados confirmados
antes do primeiro teste com conteúdo real.

### 2.4 O custo operacional de ter dois fornecedores

Vale nomear isso claramente, porque não é só uma questão de contrato de dados:

- **Duas contas de billing** para acompanhar — o que já aconteceu agora com a Anthropic
  (crédito esgotado, botão de compra bloqueado por permissão) pode acontecer de novo, só que
  em dobro, com dois fornecedores.
- **Dois contratos de proteção de dados** para negociar e manter atualizados com o jurídico.
- **Duas integrações de código** para manter funcionando (cada fornecedor muda sua API de
  tempos em tempos).
- **Calibração separada** — a qualidade de cada fornecedor para cada tipo de tarefa precisa
  ser medida com dados reais, não assumida.

Nenhum desses pontos é motivo para não fazer — só motivo para fazer com um plano, não por
impulso.

### 2.5 Recomendação

1. **Manter Claude para revisão de texto.** Já está calibrado (regras do cliente, prompt,
   nível de raciocínio ajustado com medição real). Trocar agora jogaria fora esse trabalho
   sem ganho técnico comprovado.
2. **Quando a revisão visual for construída, testar antes de comprometer.** Rodar a mesma
   captura de tela real por Claude e por Gemini, comparar os achados, só então decidir —
   igual ao método já usado para escolher entre os modelos da própria Anthropic (Haiku vs.
   Sonnet vs. Opus).
3. **Se Gemini (ou qualquer outro fornecedor) entrar, sempre via API paga/empresarial.**
   Nunca camada gratuita com dado de cliente real, mesmo em teste.
4. **Cada fornecedor novo entra na mesma checklist de segurança da Parte 1** — política de
   retenção confirmada, quem tem acesso ao billing, e se cabe pedir Zero Data Retention.

---

## Checklist de próximos passos

- [ ] Negociar Zero Data Retention com a Anthropic para a conta da Revvo
- [ ] Implementar criptografia em repouso no banco de dados (prioridade mais alta das
      lacunas do nosso lado)
- [ ] Mover as credenciais reais (chave de API, segredo de sessão) para fora do arquivo
      `.env` sincronizado pelo OneDrive, para um cofre de segredos
- [ ] Fechar o texto formal de política de não-treinamento com a cláusula contratual exata
- [ ] HTTPS obrigatório antes de operar em produção com cliente real
- [ ] Se/quando a revisão visual for construída: medir Claude vs. outro fornecedor com dados
      reais antes de comprometer a arquitetura
- [ ] Definir por escrito: nenhum fornecedor de IA é testado com dado real de cliente pela
      camada gratuita

---

## Fontes consultadas (pesquisa em 2026-07-28)

- [API and data retention — Claude Platform Docs (documentação oficial da Anthropic)](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)
- [Anthropic Claude Data Retention Policy 2026](https://anarlog.so/blog/anthropic-data-retention-policy/)
- [Data Logging and Sharing — Gemini API (documentação oficial da Google)](https://ai.google.dev/gemini-api/docs/logs-policy)
- [Zero data retention in the Gemini Developer API (documentação oficial da Google)](https://ai.google.dev/gemini-api/docs/zdr)
- [Gemini Enterprise Agent Platform and zero data retention — Google Cloud (documentação oficial)](https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/zero-data-retention)

---

Documentos relacionados (no repositorio do projeto): AUDITORIA-TECNICA.md, RELATORIO-EXECUTIVO.md e BACKLOG.md.
