# Sistema de Revisão Linguística de SCORM/PPTX/DOCX por IA (Revvo)

Sistema interno da Revvo que revisa pacotes de e-learning (SCORM, PPTX, DOCX) usando a
API da Anthropic (Claude), sugere correções linguísticas e permite aplicar os ajustes
direto no pacote original para download.

Comunique-se sempre em português (pt-BR). O usuário é o responsável técnico do projeto,
já tem familiaridade com o código e prefere respostas diretas.

## Estado atual (última atualização: 2026-07-28)

- **Pasta do projeto foi movida** de `OneDrive\Desktop\...` para
  `C:\Users\igor_\Documents\Dev\sistema-revisao-ia` — de propósito, para sair da
  sincronização do OneDrive (achado I.2 da auditoria: segredos em `.env` replicados
  pela nuvem). A pasta antiga no OneDrive ainda existe (não foi apagada), mas não deve
  mais ser usada — pode haver dessincronia se alguém rodar os dois lugares ao mesmo tempo.
- **Git**: repositório local + remoto privado em `https://github.com/igormag/sistema-revisao-ia`
  (branch `master`). Só faça commit/push quando o usuário pedir explicitamente — nunca
  por conta própria.
- **Ambiente virtual**: `.venv/` foi recriado do zero nesta pasta (não foi copiado do
  local antigo — venvs do Windows não sobrevivem bem a mudança de caminho). Instalado a
  partir de `requirements.txt`, que inclui `alembic` (faltava antes, foi corrigido).
- **Banco de dados**: `scorm_review.db` (SQLite), migrações Alembic na cabeça
  (`642b7b3b40fb`). Dados históricos preservados (30 revisões, 348 apontamentos, 96 logs
  de auditoria, conferidos antes e depois de cada uma das 5 migrações do P1.5).
- **Auditoria técnica** (`AUDITORIA-TECNICA.md`): 12 corrigidos, 1 parcial, 15 abertos
  (todo o Crítico, a maior parte do Alto, 3 do Médio) — ver seção 8 do arquivo para a
  tabela completa. Situação atual:
  - **I.2** (Alto) — único "Alto" inteiramente aberto: segredos reais em `.env` sem
    cofre (decisão de infraestrutura, não só código). Recomendação registrada: atacar
    junto com o P0.3 (HTTPS + criptografia em repouso), no marco de deploy real — antes
    disso é chutar a plataforma.
  - **T.2** (Alto) — 🟡 **parcial desde 2026-07-28.** A CI existe
    (`.github/workflows/verificacao.yml`) e roda a cada push as verificações de custo
    zero. O achado estava superestimado: só o `testar_fluxo.py` exige infra e crédito
    real, e ele segue fora da CI de propósito. **Um verde na CI significa "não quebrei o
    que dá para verificar de graça", não "está tudo certo".**
  - Médios/Baixos ainda abertos: I.3, I.4, W.4, V.2, V.3, D.3, D.4, T.3, T.4, T.5.
- **PPTX/DOCX (P5.1/P5.2)**: suporte completo — extração, aplicação de ajustes,
  validação, download com extensão/MIME corretos. Testado ponta a ponta com upload real
  via API/worker.
- **Regras e critérios (P1.5 — ✅ completo, 5 fatias)**: saíram do código
  para o banco. `regras_estilo` + `criterios_qualidade`, com **quatro níveis de
  precedência resolvidos no banco** — padrão da casa → cliente → projeto → regra efêmera
  da revisão (RF-014/013/051). Também: enum `TipoRegra` (RF-012), categorias ativáveis
  por projeto (RF-042), critérios com sobreposição **campo a campo**, marca
  **não-negociável** que inverte a precedência e **registra o conflito**, e
  `regras_snapshot`/`criterios_snapshot` congelando o que valeu em cada revisão (RF-041).
  O mock de 4 regras virou **seed de demonstração** no `inicializar.py` — migração nunca
  semeia dado fictício. **O system prompt continua byte a byte idêntico** ao anterior ao
  P1.5, travado por teste na CI: mudá-lo invalidaria a comparabilidade de todo o histórico
  de medição. Também: upload de guia de estilo nos 4 formatos **sem dependência nova** (PDF vai
  inteiro para a Claude como documento), com extração de regras candidatas por IA e
  **aprovação humana obrigatória** — candidata nunca vira regra sozinha (RF-011).
  Decisões fatia a fatia em `REQUISITOS-v1.6.md`. **O que falta é a UI: é o P1.6** —
  hoje cadastrar regra ainda exige SQL.
- **Documento de segurança e multi-provedor de IA**
  (`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` / `.pdf`): cobre a política de retenção de
  dados da Anthropic vs. Google Gemini e uma recomendação sobre usar (ou não) mais de um
  fornecedor de IA para tarefas diferentes (texto vs. imagem). Ainda não implementado —
  é só o documento de decisão.

## CI (GitHub Actions)

`.github/workflows/verificacao.yml` roda a cada push/PR em `master`, tudo a custo zero e
sem API/worker/Redis: imports do app, cabeça única de migração (`alembic heads`),
`gerar_css.py --conferir`, `verificar_acessibilidade.py` (15 checagens),
`testar_aplicacao.py` (14 checagens do RF-035) e `testar_regras.py` (59 checagens de
regras, critérios e precedência) e `testar_guias.py` (32 checagens do RF-011, com dublê
da API da Anthropic).

**Nunca acrescente `testar_fluxo.py` a esse workflow** — ele cobra da conta real da
Anthropic a cada execução. Consequência: um verde na CI significa "não quebrei o que dá
para verificar de graça", **não** "está tudo certo".

## Como rodar localmente

1. Redis precisa estar rodando em `localhost:6379` (dependência do Celery).
2. `iniciar-api.bat` — sobe a API (uvicorn, com `--reload`) em `http://127.0.0.1:8000`.
3. `iniciar-worker.bat` — sobe o worker do Celery (`--pool=solo`, obrigatório no Windows).
4. `verificar.bat` (ou `python -m scripts.verificar`) — diagnóstico completo do ambiente
   (Redis, API, worker, chave da Anthropic, banco, migrações, CSS). Rode isso primeiro
   sempre que algo parecer quebrado.

## Documentos do projeto (não duplicar conteúdo deles aqui, só consultar)

- `AUDITORIA-TECNICA.md` — auditoria técnica completa, achados por severidade.
- `BACKLOG.md` — backlog de funcionalidades e status de cada item.
- `CADERNO-DEFINITIVO.md`, `RELATORIO-EXECUTIVO.md` — visão de produto/negócio.
- `REQUISITOS-v1.1.md` a `v1.7.md` — histórico de requisitos (o mais recente é o vigente).
  A v1.5 responde às perguntas de escopo sobre imagem, vídeo, UX e teste funcional;
  a v1.6 registra as decisões do P1.5 (regras e critérios reais), fatia por fatia;
  a v1.7 registra três pedidos ainda **não implementados** — cadastro de requisitos pelo
  Admin (RF-050, cor por verificação estática), padrão de revisão da própria Revvo
  (RF-051, nível que hoje não existe) e provedor de IA por tipo de revisão (RF-052).
- `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`/`.pdf` — política de dados e estratégia de IA.

## Regras de segurança sempre válidas

- Nunca versionar conteúdo de cliente: `.gitignore` já bloqueia `*.zip`, `*.pptx`,
  `*.docx`, `*.xlsx`, `*.db`, `.env` — não remover essas linhas sem entender o motivo
  (ver achados I.1/I.4 da auditoria).
- Nunca fazer commit ou push sem o usuário pedir explicitamente.
- Testes que gastam crédito real da API Anthropic (`testar_fluxo.py`) devem ser
  usados com moderação — cada execução cobra da conta de verdade.
