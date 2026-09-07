# Requisitos — adendo v5.0 (2026-09-07)

> O primeiro uso real da tela de Cadastro em produção, dois dias antes do
> lançamento, e a decisão de produto que saiu dele: **quem revisa cria o
> projeto onde vai trabalhar**. Também as correções de tela pedidas na mesma
> conversa, o caminho do catálogo local para o servidor, e duas correções de
> fato sobre o que o sistema já fazia. **Zero IA paga; `.env` e banco de dev
> intocados.**

Adendo imutável, como os anteriores. O que envelhecer aqui é corrigido no
`CLAUDE.md`, não neste arquivo.

---

## 1. Duas correções de fato, antes de qualquer código

**DI, DG e EquipeRevisao são idênticos em permissão.** As seis verificações de
papel do sistema (`admin.py:650,742`, `permissoes.py:54,131,156`) perguntam só
`== ADMIN_GLOBAL`. Nenhuma linha pergunta por DI, DG ou EquipeRevisao. O que
decide o que a pessoa vê é o **vínculo com o projeto**. A v1.9 §2.1 já dizia
isso; o que faltava era dizê-lo ao responsável, que lia três nomes como três
níveis. Decisão dele: só ele é Admin; todo o resto entra como `EquipeRevisao`.

**"Trocar a própria senha" existe desde 2026-09-01** (`POST /auth/senha`,
botão "Minha senha"). Eu afirmei o contrário duas vezes na conversa e escrevi
isso no guia do revisor e em dois documentos técnicos. Corrigidos os três, com a
correção datada dentro de cada um. A lição é antiga neste projeto e vale contra
mim: afirmação sobre capacidade sem conferir o código envelhece — a minha
estava datada de 27/08, o recurso nasceu em 01/09.

## 2. A decisão: o revisor cria projeto

Palavras do responsável: *"O revisor precisa sim criar um projeto no sistema.
Não pode ficar só em cima de mim. Cada pessoa é responsável pelo que vai criar.
Cliente escolhido via dropdown ou criar um novo cliente."*

O contexto que a motivou: o servidor tinha **um cliente de teste e zero
projetos**; a planilha trazia seis revisoras de dois clientes, um deles
(Arcelor) sem existir em lugar nenhum; e criar cliente/projeto era
`get_current_admin`. Com um Admin só, toda revisão nova esperava por ele.

**O que mudou:**

| | Antes | Depois (2026-09-07) |
|---|---|---|
| criar projeto | só Admin, na tela de Cadastro | **qualquer usuário ativo**, na tela de envio |
| criar cliente | só Admin | qualquer usuário, ao criar um projeto ("+ Novo cliente…") |
| ver o projeto criado | Admin vinculava a pessoa | **vínculo automático** de quem criou |
| responsabilidade | — | auditoria `cliente.criar`/`projeto.criar` com o id de quem criou |

**O que NÃO mudou, de propósito:** renomear e desativar cliente ou projeto,
usuários, regras, critérios, guias e configuração de IA continuam só do Admin.
Um revisor desativar a GOL sumiria com o trabalho de todo mundo; criar não tem
esse efeito colateral.

**Duas escolhas de comportamento:**

- Cliente "novo" com nome já existente (ignorando caixa e espaços) é
  **reusado**, não recusado. Quem digita "gol" quer a GOL; um 409 ali só
  ensinaria a criar "GOL " com espaço.
- Projeto com nome repetido **no mesmo cliente** é 409 com a instrução
  *"escolha-o na lista"* — dois lugares diferentes com o mesmo nome é o
  ambíguo.

**Onde vive:** `GET /api/v1/clientes` e `POST /api/v1/projetos` em
`revisoes.py`, ao lado do `/meus-projetos` — não no router do Admin, para não
tocar na autorização dele. Na tela: *"Não está na lista? Criar projeto"*, abaixo
do seletor; criado, o seletor recarrega com o projeto novo já escolhido.

**Prova:** `testar_admin` §28, 21 verificações — 201, vínculo no banco e no
seletor, 409 com instrução, reuso por caixa, 404/422, e os **três 403** que
provam o que continua fechado (desativar cliente, renomear projeto, criar
usuário). E a tela: o `app.js` **chama** os dois endpoints e o formulário está
**ligado** ao `submit` — botão criado e nunca ligado é a forma do FEAT-13.

## 3. As correções de tela do primeiro uso real

Pedidas pelo responsável ao abrir o Cadastro em produção:

- **Abas** (4): clientes e projetos · usuários e acesso · regras, critérios e
  guias · qual IA revisa. Mesmo padrão de `abas-entrada` e as **mesmas
  classes** — o gerador de CSS é tabela fixa e classe nova o faz falhar.
- **E-mail esmagado** na lista de usuários: `flex-1 min-w-0` deixava o
  navegador encolhê-lo a ~40 px, letra a letra, em vez de quebrar a linha.
  Virou `w-full`.
- **Paleta de marca escondida** (zero cadastradas desde 30/07), não apagada.
- **Rótulo das categorias** passou a dizer a verdade: *deixe como está para
  reportar todas*.
- **Custo da própria revisão** para quem a enviou (`custo_usd` no `/status`).
  O painel agregado segue só do Admin: expõe nomes de arquivo de todos os
  clientes. **Moeda fica em dólar**: cotação fixa envelhece e passa a mentir.

**O teste de navegador passou verde medindo o vazio.** O §5b medía uma seção
que passou a viver em aba escondida; elemento escondido tem
`getBoundingClientRect()` zerado e é pulado. Agora clica cada aba. E a asserção
do e-mail nasceu errada (>= 200 px absolutos) e ficou vermelha com o botão
**certo** — virou relativa ao `<li>`, mais a medição em 1280 px, onde o print
foi tirado. `verificar_acessibilidade_navegador` 60 → 71.

## 4. O catálogo tinha de chegar ao servidor

`scripts/exportar_catalogo.py` (por **nome**, sem ids, usuários, revisões ou o
"Cliente Demonstração") e `scripts/importar_catalogo.py` (pelos **endpoints do
Admin**, com auditoria; relatório por padrão; senha nunca por argumento;
`--usuarios planilha.xlsx` cria contas como `EquipeRevisao` com senha inicial
aleatória num arquivo para entregar e apagar). Provado em servidor descartável:
2 clientes, 5 projetos, 46 regras, 6 contas; **idempotente** (segunda
`--aplicar` = zero criações). O modo relatório nasceu cascateando "pulado" e
dizendo menos do que faria — corrigido em duas iterações, cada uma medida.

## 5. O que fica

- Executar o importador em produção é do responsável (exige a senha do Admin).
- `tecnês → tecniquês` gravado no arquivo do cliente pela Fase 3 (ver v4.9 e o
  plano): candidato a estender o veto do ORT-2 ao caso simétrico. **Não
  implementado a dois dias do lançamento, de propósito** — está no guia para o
  revisor pegar à mão.
- Um nível intermediário de papel (cria projeto, não gerencia usuários) não
  existe e não foi pedido; se um dia for, é regra de negócio nova, não cadastro.
