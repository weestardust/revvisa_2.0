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

from app.api.routers import admin, auth, relatorio, revisoes, upload
from app.core.cabecalhos import CabecalhosDeSeguranca

# Log em nivel INFO: e assim que as mensagens do worker e da auditoria
# aparecem no terminal.
#
# Desde 2026-08-15 o formato e estruturado (`app/core/log.py`): cada linha
# carrega `revisao=`, `etapa=` e `req=` quando o contexto existe, e um filtro
# redige chave, token e senha ANTES de imprimir. As 149 mensagens do projeto
# nao foram tocadas — o que mudou e o envelope, nao o texto.
from app.core import log as log_estruturado   # noqa: E402

log_estruturado.configurar(logging.INFO)

app = FastAPI(
    title="Revisao Linguistica de SCORM",
    description=(
        "API de revisao automatizada de pacotes SCORM por IA. "
        "Base: Caderno de Requisitos v1.0 + adendos v1.1 e v1.2."
    ),
    version="0.6.0",
)

# Cabecalhos de defesa do navegador (SEG-4) em TODA resposta — inclusive nos
# 401/403/404 e na pagina estatica, que sao servidos por caminhos diferentes e
# escapariam de qualquer solucao feita router a router. O porque de cada
# diretiva (e a divida do `unsafe-inline`) esta em `app/core/cabecalhos.py`.
app.add_middleware(CabecalhosDeSeguranca)

# Ordem dos routers e irrelevante para o roteamento; agrupa a documentacao.
app.include_router(auth.router)
app.include_router(upload.router)
app.include_router(relatorio.router)
app.include_router(revisoes.router)
app.include_router(admin.router)


@app.get("/health", tags=["Infraestrutura"], summary="Verificacao de saude")
def health() -> dict:
    """
    Responde se a API esta no ar.

    Nao verifica banco nem Redis de proposito: e um teste de liveness, usado
    para saber se o processo web esta respondendo.
    """
    return {"status": "ok"}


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
