"""
main.py
=======

Ponto de entrada da API FastAPI: registra os routers construidos nos passos
anteriores e expoe a documentacao interativa.

Como executar (a partir da pasta do projeto, com o ambiente virtual ativo):

    uvicorn app.main:app --reload

Depois abra http://127.0.0.1:8000/docs — a documentacao interativa permite
testar todos os endpoints pelo navegador, inclusive o login e o upload.
"""

import logging
import os

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routers import admin, auth, capacidades, qa, relatorio, revisoes, upload
from app.core import ambiente as amb
from app.core.cabecalhos import CabecalhosDeSeguranca

# Log em nivel INFO: e assim que as mensagens do worker e da auditoria
# aparecem no terminal.
#
# Desde 2026-08-15 o formato e estruturado (`app/core/log.py`): cada linha
# carrega `revisao=`, `etapa=`, `req=` e `release=` quando existem, e um filtro
# redige chave, token e senha ANTES de imprimir. As 149 mensagens do projeto
# nao foram tocadas — o que mudou e o envelope, nao o texto.
from app.core import log as log_estruturado   # noqa: E402

log_estruturado.configurar(logging.INFO)

# M19: APP_ENV invalido derruba o import de proposito — `APP_ENV=prod`
# (digitado errado) caindo em `dev` por silencio abriria o /docs e desligaria
# a validacao exatamente na maquina que mais precisa dela.
_EM_DEV = amb.e_dev()

app = FastAPI(
    title="Revisao Linguistica de SCORM",
    description=(
        "API de revisao automatizada de pacotes SCORM por IA. "
        "Base: Caderno de Requisitos v1.0 + adendos v1.1 e v1.2."
    ),
    version="0.6.0",
    # M19 — decisao explicita sobre a documentacao interativa: fora de dev,
    # FECHADA (e nao atras de autenticacao). O /openapi.json descreve o
    # contorno inteiro da API — rotas, campos, formatos — e e material de
    # reconhecimento para quem ainda nem tem senha; e Swagger atras de login
    # exigiria rota propria com sessao, custo que nao se paga para uma tela
    # de desenvolvimento. Quem precisar dela em homologacao roda uma copia
    # local com APP_ENV=dev.
    docs_url="/docs" if _EM_DEV else None,
    redoc_url="/redoc" if _EM_DEV else None,
    openapi_url="/openapi.json" if _EM_DEV else None,
)


@app.on_event("startup")
def _validar_ambiente() -> None:
    """
    M19: fora de dev, o processo RECUSA subir com configuracao quebrada.

    No evento de startup, e nao no import: os scripts de verificacao importam
    `app.main` as dezenas (TestClient sem lifespan nao dispara isto), e o
    uvicorn aborta o boot quando o evento levanta — que e o comportamento
    pedido: melhor nao subir do que subir aceitando upload que nunca processa.
    O worker faz a mesma validacao pelo sinal `worker_process_init`.
    """
    amb.validar_startup()

# Cabecalhos de defesa do navegador (SEG-4) em TODA resposta — inclusive nos
# 401/403/404 e na pagina estatica, que sao servidos por caminhos diferentes e
# escapariam de qualquer solucao feita router a router. O porque de cada
# diretiva (e a divida do `unsafe-inline`) esta em `app/core/cabecalhos.py`.
app.add_middleware(CabecalhosDeSeguranca)

# M19: id de requisicao no contexto de log — o `req=` do envelope existia
# desde a Etapa 12 sem nenhum chamador na API. ASGI puro, como o de cima.
app.add_middleware(log_estruturado.ContextoDeRequisicao)

# Ordem dos routers e irrelevante para o roteamento; agrupa a documentacao.
app.include_router(auth.router)
app.include_router(upload.router)
app.include_router(relatorio.router)
app.include_router(revisoes.router)
app.include_router(admin.router)
app.include_router(capacidades.router)
# Revvisa 2.0: modulo de QA do curso (telas + kit do analista).
app.include_router(qa.router)


@app.get("/health", tags=["Infraestrutura"], summary="Verificacao de saude")
def health() -> dict:
    """
    Responde se a API esta no ar.

    Nao verifica banco nem Redis de proposito: e um teste de liveness, usado
    para saber se o processo web esta respondendo. A outra pergunta — "posso
    receber trafego?" — e o /ready abaixo (M9).
    """
    return {"status": "ok"}


# M9 (2026-08-16): readiness. `include_in_schema=False` por DUAS decisoes:
# (1) e endpoint de infraestrutura para balanceador, nao API de produto — a
# mesma razao da pagina inicial; (2) responder 503 e o CONTRATO dele quando
# banco/Redis/worker estao fora, e a varredura do `testar_rotas` (que enumera
# pelo OpenAPI) exige que nenhuma rota GET devolva 5xx — o comportamento do
# /ready tem teste DEDICADO no `testar_ambiente`, com dubles das tres
# dependencias.
@app.get("/ready", include_in_schema=False)
def ready() -> "JSONResponse":
    from fastapi.responses import JSONResponse

    from app.core import prontidao

    quadro = prontidao.avaliar()
    return JSONResponse(quadro, status_code=200 if quadro["pronto"] else 503)


# ---------------------------------------------------------------------------
# Interface web
# ---------------------------------------------------------------------------
# Montada em /static (e nao em "/") de proposito: um mount na raiz captura
# TODAS as URLs e passaria na frente das rotas da API. A pagina inicial e
# servida por uma rota explicita abaixo.
_DIR_ESTATICO = os.path.join(os.path.dirname(__file__), "static")

# `StaticFiles` levanta RuntimeError se a pasta nao existir, o que derruba a
# aplicacao inteira no import. Garantir a pasta aqui evita que uma instalacao
# limpa (ou um checkout sem os estaticos) impeca a API de subir.
os.makedirs(_DIR_ESTATICO, exist_ok=True)
app.mount("/static", StaticFiles(directory=_DIR_ESTATICO), name="static")


@app.get("/", tags=["Interface"], include_in_schema=False)
def pagina_inicial() -> FileResponse:
    """Entrega a interface web (SPA de arquivo unico)."""
    return FileResponse(os.path.join(_DIR_ESTATICO, "index.html"))
