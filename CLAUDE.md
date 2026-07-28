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
  (`c0a844379d17`). Dados históricos preservados na cópia (usuários, projetos, revisões).
- **Auditoria técnica** (`AUDITORIA-TECNICA.md`): 12 de 28 achados corrigidos e
  verificados (todo o Crítico, a maior parte do Alto, 3 do Médio) — ver seção 8 do
  arquivo para a tabela completa. Ainda em aberto, por prioridade:
  - **I.2** (Alto) — segredos reais em `.env` sem cofre de segredos (decisão de
    infraestrutura, não só código).
  - **T.2** (Alto) — sem CI real possível hoje (os scripts de teste exigem API/worker/
    Redis rodando e gastam créditos reais da Anthropic).
  - Médios/Baixos ainda abertos: I.3, I.4, W.4, V.2, V.3, D.3, D.4, T.3, T.4, T.5.
- **PPTX/DOCX (P5.1/P5.2)**: suporte completo — extração, aplicação de ajustes,
  validação, download com extensão/MIME corretos. Testado ponta a ponta com upload real
  via API/worker.
- **Documento de segurança e multi-provedor de IA**
  (`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` / `.pdf`): cobre a política de retenção de
  dados da Anthropic vs. Google Gemini e uma recomendação sobre usar (ou não) mais de um
  fornecedor de IA para tarefas diferentes (texto vs. imagem). Ainda não implementado —
  é só o documento de decisão.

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
- `REQUISITOS-v1.1.md` a `v1.5.md` — histórico de requisitos (o mais recente é o vigente).
  A v1.5 responde às perguntas de escopo sobre imagem, vídeo, UX e teste funcional.
- `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`/`.pdf` — política de dados e estratégia de IA.

## Regras de segurança sempre válidas

- Nunca versionar conteúdo de cliente: `.gitignore` já bloqueia `*.zip`, `*.pptx`,
  `*.docx`, `*.xlsx`, `*.db`, `.env` — não remover essas linhas sem entender o motivo
  (ver achados I.1/I.4 da auditoria).
- Nunca fazer commit ou push sem o usuário pedir explicitamente.
- Testes que gastam crédito real da API Anthropic (`testar_fluxo.py`) devem ser
  usados com moderação — cada execução cobra da conta de verdade.
