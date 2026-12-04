"""
api/routers/qa.py
=================

Rotas do modulo de QA do curso (Revvisa 2.0, QA-2). Duas portas, duas formas
de autenticar:

- `/api/v1/qa/pedidos/...`: as TELAS. JWT do Revvisa, e o acesso e pelo
  PROJETO, com a mesma politica do resto do sistema (`services/permissoes`).
- `/api/v1/qa/kit/revisoes/{id}/...`: o KIT no PC de quem revisa. So o token
  do `.bat` (`Authorization: Bearer <QA_TOKEN>`), que vale para um pedido so.
  O caminho repete o da ferramenta de QA anterior, para o kit nao mudar:
  basta `QA_API=<servidor>/api/v1/qa`.

A regra de negocio mora em `services/qa.py`; aqui so ha HTTP.
"""

from __future__ import annotations

import os
from typing import Annotated, Any, Optional

from fastapi import (APIRouter, Body, Depends, File, Form, Header, HTTPException,
                     Request, Response, UploadFile, status)
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.db.database import get_db
from app.db.models import RevisaoQA, Usuario
from app.services import qa as svc_qa
from app.services.permissoes import (
    restringir_aos_projetos_visiveis,
    validar_acesso_projeto,
    validar_acesso_revisao,
)

router = APIRouter(prefix="/api/v1/qa", tags=["QA do curso"])

_NAO_ENCONTRADO = HTTPException(status.HTTP_404_NOT_FOUND, "Pedido de QA não encontrado.")


def _api_publica(request: Request) -> str:
    """Endereco que o kit usa. `QA_API_PUBLICA` vence (atras de proxy)."""
    configurado = os.getenv("QA_API_PUBLICA", "").strip().rstrip("/")
    if configurado:
        return configurado
    return str(request.base_url).rstrip("/") + "/api/v1/qa"


def _pedido_visivel(db: Session, usuario: Usuario, qa_id: int) -> RevisaoQA:
    """O pedido, se a pessoa pode ve-lo. Mesma politica das revisoes: pelo projeto."""
    qa = db.get(RevisaoQA, qa_id)
    if qa is None or qa.projeto_id is None:
        raise _NAO_ENCONTRADO
    try:
        validar_acesso_projeto(db, usuario, qa.projeto_id)
    except HTTPException:
        raise _NAO_ENCONTRADO from None
    return qa


# ---------------------------------------------------------------------------
# Telas (JWT do Revvisa)
# ---------------------------------------------------------------------------

@router.post("/pedidos", status_code=status.HTTP_201_CREATED,
             summary="Pede o QA de um curso (com ou sem revisao de texto junto)")
async def criar_pedido(
    projeto_id: int = Form(...),
    link_curso: str = Form(...),
    revisao_id: Optional[int] = Form(None),
    pmf: Optional[str] = Form(None),
    link_videos: Optional[str] = Form(None),
    ferramenta_autoria: Optional[str] = Form(None),
    idioma: str = Form("pt"),
    etapa_projeto: str = Form("alfa"),
    rodada: int = Form(1),
    fora_de_proposito: Optional[str] = Form(None),
    observacoes: Optional[str] = Form(None),
    rq: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> dict[str, Any]:
    projeto = validar_acesso_projeto(db, usuario, projeto_id)
    revisao = validar_acesso_revisao(db, usuario, revisao_id) if revisao_id else None
    try:
        dados = svc_qa.DadosPedidoQA(
            link_curso=link_curso, pmf=(pmf or None), link_videos=(link_videos or None),
            ferramenta_autoria=(ferramenta_autoria or None), idioma=idioma,
            etapa_projeto=etapa_projeto, rodada=rodada,
            fora_de_proposito=(fora_de_proposito or None),
            observacoes=(observacoes or None),
        )
    except ValidationError as erro:
        primeiro = erro.errors()[0]
        campo = ".".join(str(p) for p in primeiro.get("loc", ()))
        # 422 numerico: o nome da constante mudou entre versoes do Starlette.
        raise HTTPException(422, f"{campo}: {primeiro.get('msg')}") from None
    arquivo_rq = None
    if rq is not None and rq.filename:
        arquivo_rq = (rq.filename, await rq.read())
    qa = svc_qa.criar_pedido(db, usuario, projeto, dados, revisao=revisao, rq=arquivo_rq)
    return svc_qa.como_dict(qa)


@router.get("/pedidos", summary="Lista os pedidos de QA que a pessoa pode ver")
def listar_pedidos(
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> list[dict[str, Any]]:
    stmt = select(RevisaoQA).order_by(RevisaoQA.id.desc()).limit(200)
    stmt = restringir_aos_projetos_visiveis(stmt, usuario, RevisaoQA.projeto_id)
    return [svc_qa.como_dict(q, com_eventos=False) for q in db.scalars(stmt).all()]


@router.get("/pedidos/{qa_id}", summary="Um pedido de QA, com o andamento ao vivo")
def obter_pedido(
    qa_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> dict[str, Any]:
    return svc_qa.como_dict(_pedido_visivel(db, usuario, qa_id))


@router.post("/pedidos/{qa_id}/execucao",
             summary="Gera o .bat que abre o Claude Code de quem revisa")
def gerar_execucao(
    qa_id: int,
    request: Request,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> dict[str, Any]:
    qa = _pedido_visivel(db, usuario, qa_id)
    return svc_qa.gerar_execucao(db, qa, usuario, _api_publica(request))


@router.post("/pedidos/{qa_id}/cancelar", summary="Cancela um QA que ainda nao terminou")
def cancelar(
    qa_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_active_user),
) -> dict[str, Any]:
    qa = _pedido_visivel(db, usuario, qa_id)
    svc_qa.cancelar(db, qa, usuario)
    return svc_qa.como_dict(qa)


# --- Triagem (QA-3) ----------------------------------------------------------

class Decisao(BaseModel):
    decisao: str
    motivo: Optional[str] = None


class Conferencia(BaseModel):
    situacao: str
    nota: Optional[str] = None


@router.put("/pedidos/{qa_id}/achados/{n}", summary="Aceita ou recusa um achado do QA")
def decidir_achado(qa_id: int, n: int, corpo: Decisao,
                   db: Session = Depends(get_db),
                   usuario: Usuario = Depends(get_current_active_user)) -> dict[str, Any]:
    qa = _pedido_visivel(db, usuario, qa_id)
    svc_qa.decidir_achado(db, qa, n, corpo.decisao, corpo.motivo, usuario)
    return svc_qa.como_dict(qa)


@router.put("/pedidos/{qa_id}/rq/{ordem}", summary="Concorda ou discorda da leitura de um pedido do RQ")
def decidir_rq(qa_id: int, ordem: int, corpo: Decisao,
               db: Session = Depends(get_db),
               usuario: Usuario = Depends(get_current_active_user)) -> dict[str, Any]:
    qa = _pedido_visivel(db, usuario, qa_id)
    svc_qa.decidir_rq(db, qa, ordem, corpo.decisao, corpo.motivo, usuario)
    return svc_qa.como_dict(qa)


@router.put("/pedidos/{qa_id}/conferir/{indice}", summary="Marca um item conferido a mao")
def conferir_item(qa_id: int, indice: int, corpo: Conferencia,
                  db: Session = Depends(get_db),
                  usuario: Usuario = Depends(get_current_active_user)) -> dict[str, Any]:
    qa = _pedido_visivel(db, usuario, qa_id)
    svc_qa.conferir_item(db, qa, indice, corpo.situacao, corpo.nota, usuario)
    return svc_qa.como_dict(qa)


@router.post("/pedidos/{qa_id}/validacao/concluir", summary="Conclui a triagem")
def concluir_validacao(qa_id: int, db: Session = Depends(get_db),
                       usuario: Usuario = Depends(get_current_active_user)) -> dict[str, Any]:
    qa = _pedido_visivel(db, usuario, qa_id)
    svc_qa.concluir_validacao(db, qa, usuario)
    return svc_qa.como_dict(qa)


@router.post("/pedidos/{qa_id}/validacao/reabrir", summary="Reabre a triagem concluida")
def reabrir_validacao(qa_id: int, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(get_current_active_user)) -> dict[str, Any]:
    qa = _pedido_visivel(db, usuario, qa_id)
    svc_qa.reabrir_validacao(db, qa, usuario)
    return svc_qa.como_dict(qa)


@router.get("/pedidos/{qa_id}/relatorio", summary="Relatorio do QA com o parecer de publicacao (HTML)",
            response_class=Response)
def baixar_relatorio(qa_id: int, db: Session = Depends(get_db),
                     usuario: Usuario = Depends(get_current_active_user)) -> Response:
    qa = _pedido_visivel(db, usuario, qa_id)
    nome, conteudo = svc_qa.relatorio(qa)
    # attachment: o arquivo e para baixar e repassar, nao para abrir dentro do sistema.
    return Response(conteudo, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/pedidos/{qa_id}/prints/{nome}", summary="Um print de evidencia (expira com os arquivos)")
def obter_print(qa_id: int, nome: str, db: Session = Depends(get_db),
                usuario: Usuario = Depends(get_current_active_user)) -> FileResponse:
    qa = _pedido_visivel(db, usuario, qa_id)
    # Material do cliente: o `Cache-Control: no-cache, private` vem do
    # middleware global (`core/cabecalhos.py`), como em toda resposta.
    return FileResponse(svc_qa.caminho_print(qa, nome))


# ---------------------------------------------------------------------------
# Kit (token do .bat)
# ---------------------------------------------------------------------------

Autorizacao = Annotated[Optional[str], Header()]


class Progresso(BaseModel):
    etapa: str
    mensagem: str = ""


@router.get("/kit/revisoes/{qa_id}/pacote", tags=["Kit do analista"])
def kit_pacote(qa_id: int, db: Session = Depends(get_db),
               authorization: Autorizacao = None) -> dict[str, Any]:
    qa, execucao = svc_qa.execucao_do_token(db, qa_id, authorization)
    return svc_qa.pacote(db, qa, execucao)


@router.get("/kit/revisoes/{qa_id}/rq", tags=["Kit do analista"])
def kit_rq(qa_id: int, db: Session = Depends(get_db),
           authorization: Autorizacao = None) -> FileResponse:
    qa, _ = svc_qa.execucao_do_token(db, qa_id, authorization)
    caminho = svc_qa.caminho_rq(qa)
    return FileResponse(caminho, filename=os.path.basename(caminho))


@router.post("/kit/revisoes/{qa_id}/progresso", status_code=status.HTTP_204_NO_CONTENT,
             tags=["Kit do analista"])
def kit_progresso(qa_id: int, corpo: Progresso, db: Session = Depends(get_db),
                  authorization: Autorizacao = None) -> Response:
    qa, _ = svc_qa.execucao_do_token(db, qa_id, authorization)
    svc_qa.progresso(db, qa, corpo.etapa, corpo.mensagem)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/kit/revisoes/{qa_id}/arquivos", tags=["Kit do analista"])
async def kit_arquivos(qa_id: int, arquivos: list[UploadFile] = File(...),
                       db: Session = Depends(get_db),
                       authorization: Autorizacao = None) -> dict[str, Any]:
    qa, _ = svc_qa.execucao_do_token(db, qa_id, authorization)
    lidos = [(a.filename or "print", await a.read(), a.content_type) for a in arquivos]
    return {"salvos": svc_qa.salvar_prints(qa, lidos)}


@router.post("/kit/revisoes/{qa_id}/resultado", tags=["Kit do analista"])
def kit_resultado(qa_id: int, corpo: Annotated[dict[str, Any], Body()],
                  db: Session = Depends(get_db),
                  authorization: Autorizacao = None) -> dict[str, Any]:
    qa, execucao = svc_qa.execucao_do_token(db, qa_id, authorization)
    return svc_qa.aplicar_resultado(db, qa, execucao, corpo)
