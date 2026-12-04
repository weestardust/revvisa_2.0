"""
services/qa.py
==============

Modulo de QA do curso (Revvisa 2.0, QA-2): o pedido, a chave do `.bat` e o
que o kit do analista faz na API.

Como o QA roda
--------------
Diferente de texto, telas e parecer, o QA NAO roda no worker. Quem revisa
baixa um `.bat` na tela da revisao; o `.bat` abre o Claude Code OFICIAL da
pessoa (assento corporativo dela) com `/qa-curso revisao <id>`, e o kit
(`qa-revvo/kit`) conversa com esta API:

    GET  pacote     -> os dados para revisar; a primeira busca inicia o QA
    GET  rq         -> o arquivo do RQ
    POST progresso  -> uma linha do andamento ao vivo
    POST arquivos   -> prints de evidencia
    POST resultado  -> o JSON de `qa-revvo/modelos/revisao.json`

Nenhuma credencial do Claude passa por aqui. O `.bat` leva so o endereco da
API, o numero do pedido e um token que vale 24 h e so para ele. O banco
guarda o HASH do token, nunca o token.

O caminho das rotas do kit e o MESMO da ferramenta de QA de antes
(`<api>/kit/revisoes/<id>/...`): o kit nao muda, so o endereco `QA_API`.

Arquivos
--------
O RQ e os prints sao material do cliente: moram em `SCORM_TEMP_DIR/qa/<id>/`
e seguem a regra de expiracao dos arquivos. O que fica guardado depois e o
resultado (`revisoes_qa.resultado_json`, sem imagem) — decisao do gerente em
03/12/2026.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.armazenamento import SCORM_TEMP_DIR
from app.db.models import (
    AchadoQA,
    ConferirQA,
    EventoQA,
    ExecucaoQA,
    ProjetoCurso,
    RevisaoQA,
    RevisaoSCORM,
    RqItemQA,
    Usuario,
)
from app.services import escopos as svc_escopos
from app.services import qa_relatorio

TOKEN_HORAS = int(os.getenv("QA_TOKEN_HORAS", "24"))
LIMITE_RQ = 20 * 1024 * 1024
EXTENSOES_RQ = {".pdf", ".docx", ".xlsx", ".doc", ".xls"}
LIMITE_PRINT = 10 * 1024 * 1024
LIMITE_PRINTS = 300
TIPOS_IMAGEM = {"image/png", "image/jpeg", "image/webp"}

# Situacoes em que o kit ainda pode trabalhar.
ATIVAS = ("aguardando", "em_andamento")

_MOTIVOS_TOKEN = {
    "substituida": "Este arquivo foi substituído por um mais novo. Use o último baixado.",
    "cancelada": "O QA desta revisão foi cancelado no Revvisa.",
    "concluida": "O resultado desta execução já foi enviado.",
}


def agora() -> datetime:
    return datetime.now(timezone.utc)


def _utc(momento: datetime) -> datetime:
    # SQLite devolve datetime sem fuso; Postgres devolve com. Comparar os dois
    # tipos levanta TypeError — normaliza aqui, num lugar so.
    return momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def pasta_do_pedido(qa_id: int) -> str:
    return os.path.join(SCORM_TEMP_DIR, "qa", str(int(qa_id)))


def _nome_seguro(nome: str) -> str:
    nome = (nome or "").replace("\\", "/").split("/")[-1]
    return re.sub(r"[^\w.\-]+", "-", nome).strip("-.")[:180] or "arquivo"


def registrar_evento(db: Session, qa: RevisaoQA, texto: str, *,
                     tipo: str = "sistema", etapa: str | None = None) -> None:
    db.add(EventoQA(revisao_qa_id=qa.id, tipo=tipo, etapa=etapa, texto=texto))


def _marcar_escopo(db: Session, qa: RevisaoQA, estado: str,
                   motivo: str | None = None) -> None:
    """Espelha o desfecho do QA no registro de escopos da revisao, se ela existir."""
    if qa.revisao_id is None:
        return
    revisao = db.get(RevisaoSCORM, qa.revisao_id)
    if revisao is None:
        return
    registro = svc_escopos.ler(revisao.escopos_json) or svc_escopos.novo()
    svc_escopos.marcar(registro, svc_escopos.QA, estado, motivo)
    revisao.escopos_json = json.dumps(registro, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Pedido
# ---------------------------------------------------------------------------

class DadosPedidoQA(BaseModel):
    """O que a tela manda para pedir o QA de um curso."""

    link_curso: str = Field(min_length=8, max_length=2000)
    pmf: Optional[str] = Field(default=None, max_length=40)
    link_videos: Optional[str] = Field(default=None, max_length=2000)
    ferramenta_autoria: Optional[str] = Field(default=None, max_length=40)
    idioma: str = Field(default="pt", max_length=5)
    etapa_projeto: Literal["alfa", "beta", "final"] = "alfa"
    rodada: int = Field(default=1, ge=1, le=50)
    fora_de_proposito: Optional[str] = Field(default=None, max_length=4000)
    observacoes: Optional[str] = Field(default=None, max_length=4000)

    @field_validator("link_curso", "link_videos")
    @classmethod
    def so_http(cls, valor: Optional[str]) -> Optional[str]:
        if valor in (None, ""):
            return None
        valor = valor.strip()
        if not re.match(r"^https?://", valor, re.IGNORECASE):
            raise ValueError("o link precisa começar com http:// ou https://")
        return valor


def criar_pedido(db: Session, usuario: Usuario, projeto: ProjetoCurso,
                 dados: DadosPedidoQA, *, revisao: RevisaoSCORM | None = None,
                 rq: tuple[str, bytes] | None = None) -> RevisaoQA:
    """
    Cria o pedido de QA. `revisao` e opcional: o QA pode vir junto de uma
    revisao de texto/telas (o normal) ou sozinho, so com o link do curso.
    Quem chama ja validou o acesso ao projeto.
    """
    if revisao is not None:
        if revisao.projeto_id != projeto.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "A revisão é de outro projeto.")
        existente = db.scalar(select(RevisaoQA).where(RevisaoQA.revisao_id == revisao.id))
        if existente is not None:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "Esta revisão já tem um pedido de QA.")
    if rq is not None:
        nome_rq, conteudo_rq = rq
        if os.path.splitext(nome_rq or "")[1].lower() not in EXTENSOES_RQ:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "O RQ precisa ser PDF, Word ou Excel.")
        if len(conteudo_rq) > LIMITE_RQ:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "O RQ passa de 20 MB.")

    qa = RevisaoQA(
        revisao_id=revisao.id if revisao else None,
        projeto_id=projeto.id,
        analista_id=usuario.id,
        cliente_nome=projeto.cliente.nome if projeto.cliente else "",
        projeto_nome=projeto.nome,
        nome_material=revisao.nome_arquivo_original if revisao else None,
        analista_email=usuario.email,
        situacao="aguardando",
        **dados.model_dump(),
    )
    db.add(qa)
    db.flush()

    if rq is not None:
        nome = _nome_seguro(rq[0])
        pasta = os.path.join(pasta_do_pedido(qa.id), "rq")
        os.makedirs(pasta, exist_ok=True)
        with open(os.path.join(pasta, nome), "wb") as f:
            f.write(rq[1])
        qa.rq_nome_arquivo = nome

    _marcar_escopo(db, qa, svc_escopos.AGUARDANDO)
    registrar_evento(db, qa, "Pedido de QA criado. Esperando quem revisa abrir o .bat.")
    db.commit()
    db.refresh(qa)
    return qa


# ---------------------------------------------------------------------------
# Chave do .bat
# ---------------------------------------------------------------------------

_PASTA_KIT = "%USERPROFILE%\\qa-revvo"
_VSCODE = "%USERPROFILE%\\.vscode\\extensions"


def texto_bat(api: str, qa_id: int, token: str) -> str:
    """O `revisao-qa-<id>.bat`: abre o Claude Code oficial de quem revisa."""
    linhas = [
        "@echo off",
        f"title Revvisa - QA do curso {qa_id}",
        "echo.",
        f"echo  Revvisa - QA do curso, pedido {qa_id}",
        "echo  O Claude Code vai abrir com o comando /qa-curso.",
        "echo  Deixe o computador ligado ate o fim, cerca de 25 minutos.",
        "echo.",
        "",
        f'set "QA_API={api}"',
        f'set "QA_REVISAO={qa_id}"',
        f'set "QA_TOKEN={token}"',
        "",
        f'if not exist "{_PASTA_KIT}" (',
        "  echo A pasta qa-revvo nao foi encontrada. Rode o instalar.bat uma vez neste computador.",
        "  pause",
        "  exit /b 1",
        ")",
        "rem Claude Code: o instalado no computador ou, se nao houver, o da extensao do VS Code.",
        'set "QA_CLAUDE="',
        'where claude >nul 2>nul && set "QA_CLAUDE=claude"',
        f'if not defined QA_CLAUDE for /f "delims=" %%d in (\'dir /b /ad /o-n "{_VSCODE}\\anthropic.claude-code-*" 2^>nul\') do if not defined QA_CLAUDE if exist "{_VSCODE}\\%%d\\resources\\native-binary\\claude.exe" set "QA_CLAUDE={_VSCODE}\\%%d\\resources\\native-binary\\claude.exe"',
        "if not defined QA_CLAUDE (",
        "  echo O Claude Code nao foi encontrado. Rode o instalar.bat uma vez neste computador.",
        "  pause",
        "  exit /b 1",
        ")",
        "",
        f'cd /d "{_PASTA_KIT}"',
        "git pull || echo Aviso: nao deu para atualizar o qa-revvo. Seguindo com a versao local.",
        '"%QA_CLAUDE%" "/qa-curso revisao %QA_REVISAO%"',
    ]
    return "\r\n".join(linhas) + "\r\n"


def comandos(api: str, qa_id: int, token: str) -> dict[str, str]:
    """Plano B quando o navegador ou o antivirus barra o `.bat`."""
    return {
        "cmd": (f'cd /d "{_PASTA_KIT}" & git pull & set "QA_API={api}" & '
                f'set "QA_REVISAO={qa_id}" & set "QA_TOKEN={token}" & '
                f'claude "/qa-curso revisao {qa_id}"'),
        "powershell": (f'cd "$env:USERPROFILE\\qa-revvo"; git pull; '
                       f"$env:QA_API='{api}'; $env:QA_REVISAO='{qa_id}'; "
                       f"$env:QA_TOKEN='{token}'; claude \"/qa-curso revisao {qa_id}\""),
        # So para testar: o kit faz o caminho todo sem o Claude e sem gastar credito.
        "simular": (f'cd "$env:USERPROFILE\\qa-revvo"; '
                    f"$env:QA_API='{api}'; $env:QA_REVISAO='{qa_id}'; "
                    f"$env:QA_TOKEN='{token}'; node kit/simular-revisao.js"),
    }


def gerar_execucao(db: Session, qa: RevisaoQA, usuario: Usuario, api: str) -> dict[str, Any]:
    """Gera o token do `.bat` (24 h, so deste pedido). Gerar de novo anula o anterior."""
    if qa.situacao not in ATIVAS:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Este QA já terminou: não dá para gerar outro arquivo.")
    quando = agora()
    havia = False
    for anterior in qa.execucoes:
        if anterior.encerrada_em is None:
            anterior.encerrada_em = quando
            anterior.motivo_encerramento = "substituida"
            havia = True
    token = secrets.token_urlsafe(32)
    execucao = ExecucaoQA(
        revisao_qa_id=qa.id, token_hash=hash_token(token), gerado_por_id=usuario.id,
        data_geracao=quando, expira_em=quando + timedelta(hours=TOKEN_HORAS),
    )
    db.add(execucao)
    registrar_evento(db, qa, "Arquivo .bat gerado de novo. O anterior deixou de valer."
                     if havia else "Arquivo .bat gerado.")
    db.commit()
    return {
        "nome_bat": f"revisao-qa-{qa.id}.bat",
        "bat": texto_bat(api, qa.id, token),
        "comandos": comandos(api, qa.id, token),
        "expira_em": execucao.expira_em.isoformat(),
    }


def cancelar(db: Session, qa: RevisaoQA, usuario: Usuario) -> None:
    if qa.situacao not in ATIVAS:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Só dá para cancelar um QA que ainda não terminou.")
    quando = agora()
    for e in qa.execucoes:
        if e.encerrada_em is None:
            e.encerrada_em, e.motivo_encerramento = quando, "cancelada"
    qa.situacao, qa.data_fim = "cancelado", quando
    _marcar_escopo(db, qa, svc_escopos.CANCELADO, "O QA foi cancelado no Revvisa.")
    registrar_evento(db, qa, f"QA cancelado por {usuario.email}.")
    db.commit()


# ---------------------------------------------------------------------------
# O que o kit faz (autenticado pelo token do .bat)
# ---------------------------------------------------------------------------

def execucao_do_token(db: Session, qa_id: int,
                      autorizacao: str | None) -> tuple[RevisaoQA, ExecucaoQA]:
    if not autorizacao or not autorizacao.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            "Falta o token da revisão (QA_TOKEN).")
    token = autorizacao.split(" ", 1)[1].strip()
    execucao = db.scalar(select(ExecucaoQA).where(
        ExecucaoQA.token_hash == hash_token(token),
        ExecucaoQA.revisao_qa_id == qa_id,
    ))
    if execucao is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            "Token inválido para este QA. Baixe um arquivo novo no Revvisa.")
    if execucao.encerrada_em is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            _MOTIVOS_TOKEN.get(execucao.motivo_encerramento or "",
                                               "Este arquivo não vale mais."))
    if _utc(execucao.expira_em) < agora():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                            f"O arquivo venceu (vale {TOKEN_HORAS} horas). Baixe um novo no Revvisa.")
    return execucao.revisao_qa, execucao


def _exigir_em_andamento(qa: RevisaoQA) -> None:
    if qa.situacao != "em_andamento":
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "O QA não está em andamento. Comece pelo baixar.js.")


def pacote(db: Session, qa: RevisaoQA, execucao: ExecucaoQA) -> dict[str, Any]:
    """Os dados para o Claude revisar. A primeira busca inicia o QA."""
    if execucao.iniciada_em is None:
        execucao.iniciada_em = agora()
        if qa.situacao == "aguardando":
            qa.situacao, qa.data_inicio = "em_andamento", agora()
        registrar_evento(db, qa, "O kit buscou os dados. O Claude Code começou o QA.")
        db.commit()

    anterior = None
    if qa.pmf:
        outras = db.scalars(
            select(RevisaoQA)
            .where(RevisaoQA.pmf == qa.pmf, RevisaoQA.cliente_nome == qa.cliente_nome,
                   RevisaoQA.rodada < qa.rodada, RevisaoQA.resultado_json.is_not(None))
            .order_by(RevisaoQA.rodada.desc())
        ).all()
        for outra in outras:
            try:
                anterior = json.loads(outra.resultado_json)
                break
            except (TypeError, ValueError):
                continue

    pendencias = [p.strip() for p in (qa.fora_de_proposito or "").splitlines() if p.strip()]
    return {
        "falsos_alarmes": falsos_alarmes(db, qa),
        "revisao": {
            "id": qa.id,
            "codigo": qa.pmf or "",
            "cliente_nome": qa.cliente_nome,
            "projeto": qa.projeto_nome,
            "titulo": qa.projeto_nome,
            "ferramenta": qa.ferramenta_autoria or "nao informada",
            "idioma": qa.idioma,
            "etapa": qa.etapa_projeto,
            "link": qa.link_curso,
            "link_videos": qa.link_videos,
            "tipo": "reconferencia" if qa.rodada > 1 else "completa",
            "rodada": qa.rodada,
            "pendencias": pendencias,
            "observacoes": qa.observacoes or "",
            "analista": qa.analista_email,
        },
        "rq": {"nome": qa.rq_nome_arquivo} if qa.rq_nome_arquivo else None,
        "rodada_anterior": anterior,
    }


def caminho_rq(qa: RevisaoQA) -> str:
    if not qa.rq_nome_arquivo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Este QA não tem RQ.")
    caminho = os.path.join(pasta_do_pedido(qa.id), "rq", _nome_seguro(qa.rq_nome_arquivo))
    if not os.path.isfile(caminho):
        raise HTTPException(status.HTTP_410_GONE,
                            "O arquivo do RQ já foi apagado pela regra de expiração.")
    return caminho


def progresso(db: Session, qa: RevisaoQA, etapa: str, mensagem: str) -> None:
    _exigir_em_andamento(qa)
    etapa = (etapa or "").strip()[:120] or "Andamento"
    qa.etapa_atual = etapa
    registrar_evento(db, qa, (mensagem or "").strip()[:2000] or etapa,
                     tipo="etapa", etapa=etapa)
    db.commit()


def salvar_prints(qa: RevisaoQA, arquivos: list[tuple[str, bytes, str | None]]) -> list[dict]:
    _exigir_em_andamento(qa)
    pasta = os.path.join(pasta_do_pedido(qa.id), "prints")
    os.makedirs(pasta, exist_ok=True)
    existentes = set(os.listdir(pasta))
    novos = {_nome_seguro(n) for n, _, _ in arquivos} - existentes
    if len(existentes) + len(novos) > LIMITE_PRINTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Limite de {LIMITE_PRINTS} prints por QA.")
    salvos = []
    for nome_original, conteudo, tipo in arquivos:
        nome = _nome_seguro(nome_original)
        content_type = tipo if tipo in TIPOS_IMAGEM else (mimetypes.guess_type(nome)[0] or "")
        if content_type not in TIPOS_IMAGEM:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{nome}: só PNG, JPG ou WebP.")
        if len(conteudo) > LIMITE_PRINT:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{nome}: passa de 10 MB.")
        with open(os.path.join(pasta, nome), "wb") as f:   # mesmo nome substitui
            f.write(conteudo)
        salvos.append({"nome": nome})
    return salvos


# --- Formato do resultado (qa-revvo/modelos/revisao.json) ------------------

def _vazio_vira_nulo(valor: Any) -> Any:
    return None if valor == "" else valor


class AchadoKit(BaseModel):
    model_config = ConfigDict(extra="allow")
    titulo: str
    descricao: Optional[str] = None
    gravidade: Literal["alta", "media", "baixa"]
    responsavel: Optional[str] = None
    local: Optional[str] = None
    evidencia: Optional[str] = None

    @field_validator("descricao", "responsavel", "local", "evidencia", mode="before")
    @classmethod
    def limpar(cls, v: Any) -> Any:
        return _vazio_vira_nulo(v)


class RqItemKit(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    grupo: Optional[str] = None
    local: Optional[str] = None
    pedido: str
    status_rq: Optional[str] = None
    status: Literal["aplicado", "em_parte", "nao_aplicado", "depende_de_fora"]
    evidencia: Optional[str] = None
    diverge: bool = False

    @field_validator("grupo", "local", "status_rq", "evidencia", mode="before")
    @classmethod
    def limpar(cls, v: Any) -> Any:
        return _vazio_vira_nulo(v)


class RqKit(BaseModel):
    model_config = ConfigDict(extra="allow")
    fonte: Optional[str] = None
    itens: list[RqItemKit] = Field(default_factory=list)


class NotaKit(BaseModel):
    model_config = ConfigDict(extra="allow")
    criterios: dict[str, Optional[float]]
    final: float = Field(ge=0, le=10)
    observacao: str = ""


class ResultadoKit(BaseModel):
    model_config = ConfigDict(extra="allow")
    curso: dict[str, Any] = Field(default_factory=dict)
    data: Optional[str] = None
    rq: RqKit = Field(default_factory=RqKit)
    achados: list[AchadoKit] = Field(default_factory=list)
    conferir_a_mao: list[str] = Field(default_factory=list)
    nota: NotaKit
    resumo: dict[str, Any] = Field(default_factory=dict)
    custo: Optional[dict[str, Any]] = None
    relatorio_publicado: Optional[str] = None


_STATUS_PARA_RESUMO = {"aplicado": "aplicados", "em_parte": "em_parte",
                       "nao_aplicado": "nao_aplicados", "depende_de_fora": "depende_de_fora"}


def _resumo(dados: ResultadoKit) -> dict[str, int]:
    resumo = {k: 0 for k in _STATUS_PARA_RESUMO.values()}
    for item in dados.rq.itens:
        resumo[_STATUS_PARA_RESUMO[item.status]] += 1
    resumo["divergencias"] = sum(i.diverge for i in dados.rq.itens)
    resumo["achados"] = len(dados.achados)
    resumo["impedem_publicacao"] = sum(a.gravidade == "alta" for a in dados.achados)
    resumo["conferir_a_mao"] = len(dados.conferir_a_mao)
    return resumo


def aplicar_resultado(db: Session, qa: RevisaoQA, execucao: ExecucaoQA,
                      bruto: dict[str, Any]) -> dict[str, Any]:
    """
    Grava o que o kit devolveu. Os achados ficam PENDENTES mesmo que o JSON
    traga `validacao` preenchida: a IA nao decide, quem revisa valida cada um
    na triagem, aqui no Revvisa.
    """
    _exigir_em_andamento(qa)
    try:
        dados = ResultadoKit.model_validate(bruto)
    except ValueError as erro:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"O JSON do resultado não está no formato de modelos/revisao.json: {erro}",
        ) from None

    quando = agora()
    resumo = _resumo(dados)
    qa.resultado_json = json.dumps(bruto, ensure_ascii=False)
    qa.nota_final = dados.nota.final
    qa.situacao, qa.data_fim, qa.etapa_atual = "concluido", quando, None
    execucao.encerrada_em, execucao.motivo_encerramento = quando, "concluida"
    _gravar_linhas(qa, dados)
    _marcar_escopo(db, qa, svc_escopos.CONCLUIDO)
    nota = f"{dados.nota.final:.1f}".replace(".", ",")
    registrar_evento(db, qa, f"Resultado recebido: nota {nota}, {resumo['achados']} "
                             f"achados para validar.")
    db.commit()
    return {"situacao": qa.situacao, "nota": dados.nota.final,
            "achados": resumo["achados"], "resumo": resumo}


# ---------------------------------------------------------------------------
# Triagem (QA-3): quem revisa valida o que a IA achou
# ---------------------------------------------------------------------------
#
# Regras (as mesmas da ferramenta de QA de antes):
# - cada achado e aceito ou recusado; recusar exige motivo (5+ letras), que
#   vira "falso alarme" do cliente nas proximas rodadas;
# - nos pedidos do RQ, "Discordo" (o QA leu errado) tambem exige motivo;
#   "Concordo" e opcional — o que nao foi marcado conta como concordo;
# - cada item de "conferir a mao" e marcado ok ou problema (problema pede nota);
# - concluir exige todos os achados decididos e toda a conferencia feita;
# - concluida, a triagem trava; "Reabrir" destrava e registra no historico.

MOTIVO_MIN = 5
_EXTENSOES_PRINT = (".png", ".jpg", ".jpeg", ".webp")


def _gravar_linhas(qa: RevisaoQA, dados: ResultadoKit) -> None:
    qa.achados.clear()
    qa.rq_itens.clear()
    qa.conferir.clear()
    for n, a in enumerate(dados.achados, start=1):
        qa.achados.append(AchadoQA(
            n=n, titulo=a.titulo, descricao=a.descricao, gravidade=a.gravidade,
            responsavel=(a.responsavel or None) and a.responsavel[:60],
            local=a.local, evidencia=a.evidencia, decisao="pendente",
        ))
    for ordem, i in enumerate(dados.rq.itens, start=1):
        qa.rq_itens.append(RqItemQA(
            ordem=ordem, item_id=i.id[:40], grupo=i.grupo, local=i.local, pedido=i.pedido,
            status_rq=(i.status_rq or None) and i.status_rq[:60], status=i.status,
            evidencia=i.evidencia, diverge=bool(i.diverge), decisao="pendente",
        ))
    for indice, texto in enumerate(t for t in dados.conferir_a_mao if t and t.strip()):
        qa.conferir.append(ConferirQA(indice=indice, texto=texto.strip(), situacao="pendente"))


def _exigir_em_triagem(qa: RevisaoQA) -> None:
    if qa.situacao != "concluido":
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "A triagem começa quando o resultado do QA chegar.")
    if qa.validado_em is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "A validação já foi concluída. Reabra para mudar.")


def _motivo(texto: str | None, obrigatorio: bool, mensagem: str) -> str | None:
    texto = (texto or "").strip()[:2000]
    if obrigatorio and len(texto) < MOTIVO_MIN:
        raise HTTPException(422, mensagem)
    return texto or None


def decidir_achado(db: Session, qa: RevisaoQA, n: int, decisao: str,
                   motivo: str | None, usuario: Usuario) -> AchadoQA:
    _exigir_em_triagem(qa)
    if decisao not in ("pendente", "aceito", "recusado"):
        raise HTTPException(422, "Decisão inválida: use aceito, recusado ou pendente.")
    achado = next((a for a in qa.achados if a.n == n), None)
    if achado is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Achado não encontrado.")
    texto = _motivo(motivo, decisao == "recusado",
                    "Escreva o motivo da recusa (pelo menos 5 letras). "
                    "Ele ensina o QA a não apontar isso de novo neste cliente.")
    achado.decisao = decisao
    achado.motivo = texto if decisao == "recusado" else None
    achado.decidido_por_email = None if decisao == "pendente" else usuario.email
    achado.decidido_em = None if decisao == "pendente" else agora()
    db.commit()
    return achado


def decidir_rq(db: Session, qa: RevisaoQA, ordem: int, decisao: str,
               motivo: str | None, usuario: Usuario) -> RqItemQA:
    _exigir_em_triagem(qa)
    if decisao not in ("pendente", "concordo", "discordo"):
        raise HTTPException(422, "Decisão inválida: use concordo, discordo ou pendente.")
    item = next((i for i in qa.rq_itens if i.ordem == ordem), None)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido do RQ não encontrado.")
    texto = _motivo(motivo, decisao == "discordo",
                    "Diga o que o QA leu errado neste pedido (pelo menos 5 letras).")
    item.decisao = decisao
    item.motivo = texto if decisao == "discordo" else None
    item.decidido_por_email = None if decisao == "pendente" else usuario.email
    item.decidido_em = None if decisao == "pendente" else agora()
    db.commit()
    return item


def conferir_item(db: Session, qa: RevisaoQA, indice: int, situacao: str,
                  nota: str | None, usuario: Usuario) -> ConferirQA:
    _exigir_em_triagem(qa)
    if situacao not in ("pendente", "ok", "problema"):
        raise HTTPException(422, "Situação inválida: use ok, problema ou pendente.")
    item = next((c for c in qa.conferir if c.indice == indice), None)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item de conferência não encontrado.")
    texto = _motivo(nota, situacao == "problema",
                    "Descreva o problema que você viu (pelo menos 5 letras).")
    item.situacao = situacao
    item.nota = None if situacao == "pendente" else texto
    item.por_email = None if situacao == "pendente" else usuario.email
    item.em = None if situacao == "pendente" else agora()
    db.commit()
    return item


def contagem_triagem(qa: RevisaoQA) -> dict[str, int]:
    achados = qa.achados
    return {
        "achados": len(achados),
        "aceitos": sum(a.decisao == "aceito" for a in achados),
        "recusados": sum(a.decisao == "recusado" for a in achados),
        "achados_pendentes": sum(a.decisao == "pendente" for a in achados),
        "aceitos_altos": sum(a.decisao == "aceito" and a.gravidade == "alta" for a in achados),
        "rq_itens": len(qa.rq_itens),
        "rq_discordo": sum(i.decisao == "discordo" for i in qa.rq_itens),
        "conferir": len(qa.conferir),
        "conferir_pendentes": sum(c.situacao == "pendente" for c in qa.conferir),
        "conferir_problemas": sum(c.situacao == "problema" for c in qa.conferir),
    }


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def concluir_validacao(db: Session, qa: RevisaoQA, usuario: Usuario) -> dict[str, int]:
    _exigir_em_triagem(qa)
    conta = contagem_triagem(qa)
    faltas = []
    if conta["achados_pendentes"]:
        faltas.append(_plural(conta["achados_pendentes"], "achado para decidir",
                              "achados para decidir"))
    if conta["conferir_pendentes"]:
        faltas.append(_plural(conta["conferir_pendentes"], "item para conferir à mão",
                              "itens para conferir à mão"))
    if faltas:
        raise HTTPException(status.HTTP_409_CONFLICT, "Falta: " + " e ".join(faltas) + ".")
    qa.validado_em, qa.validado_por_email = agora(), usuario.email
    partes = [_plural(conta["aceitos"], "aceito", "aceitos"),
              _plural(conta["recusados"], "recusado", "recusados")]
    if conta["conferir_problemas"]:
        partes.append(_plural(conta["conferir_problemas"], "problema na conferência à mão",
                              "problemas na conferência à mão"))
    if conta["rq_discordo"]:
        partes.append(_plural(conta["rq_discordo"], "pedido do RQ contestado",
                              "pedidos do RQ contestados"))
    registrar_evento(db, qa, f"Validação concluída por {usuario.email}: " + ", ".join(partes) + ".")
    db.commit()
    return conta


def relatorio(qa: RevisaoQA) -> tuple[str, str]:
    """(nome do arquivo, HTML). So com a validacao concluida."""
    if qa.validado_em is None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "O relatório sai depois que a validação for concluída.")
    try:
        resultado = json.loads(qa.resultado_json) if qa.resultado_json else None
    except (TypeError, ValueError):
        resultado = None
    return qa_relatorio.nome_do_arquivo(qa), qa_relatorio.relatorio_html(qa, resultado)


def reabrir_validacao(db: Session, qa: RevisaoQA, usuario: Usuario) -> None:
    if qa.validado_em is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A validação não está concluída.")
    qa.validado_em, qa.validado_por_email = None, None
    registrar_evento(db, qa, f"Validação reaberta por {usuario.email}.")
    db.commit()


def falsos_alarmes(db: Session, qa: RevisaoQA, limite: int = 50) -> list[dict[str, Any]]:
    """
    Achados que quem revisa ja RECUSOU neste cliente, em qualquer curso: o
    kit le antes de revisar, para nao apontar o mesmo engano de novo. Sai
    so titulo, local e motivo — nada de print.
    """
    linhas = db.execute(
        select(AchadoQA.titulo, AchadoQA.local, AchadoQA.motivo,
               RevisaoQA.pmf, RevisaoQA.rodada)
        .join(RevisaoQA, AchadoQA.revisao_qa_id == RevisaoQA.id)
        .where(RevisaoQA.cliente_nome == qa.cliente_nome, RevisaoQA.id != qa.id,
               AchadoQA.decisao == "recusado")
        .order_by(AchadoQA.decidido_em.desc().nulls_last(), AchadoQA.id.desc())
        .limit(limite)
    ).all()
    return [{"titulo": t, "local": l, "motivo": m, "pmf": p, "rodada": r}
            for t, l, m, p, r in linhas]


def nome_do_print(evidencia: str | None) -> str | None:
    """`entrada/123/prints/tela-04.png` -> `tela-04.png`; texto comum -> None."""
    if not evidencia:
        return None
    base = evidencia.strip().replace("\\", "/").split("/")[-1]
    if not base.lower().endswith(_EXTENSOES_PRINT) or " " in base:
        return None
    return _nome_seguro(base)


def caminho_print(qa: RevisaoQA, nome: str) -> str:
    seguro = _nome_seguro(nome)
    if seguro != nome or not seguro.lower().endswith(_EXTENSOES_PRINT):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Print não encontrado.")
    pasta = os.path.join(pasta_do_pedido(qa.id), "prints")
    caminho = os.path.join(pasta, seguro)
    if os.path.isfile(caminho):
        return caminho
    if qa.data_fim is not None and not os.path.isdir(pasta):
        raise HTTPException(status.HTTP_410_GONE,
                            "Os prints deste QA já foram apagados pela regra de expiração. "
                            "Os achados e as decisões continuam guardados.")
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Print não encontrado.")


# ---------------------------------------------------------------------------
# Leitura para as telas
# ---------------------------------------------------------------------------

def _iso(momento: datetime | None) -> str | None:
    return _utc(momento).isoformat() if momento else None


def _nota_do_resultado(qa: RevisaoQA) -> dict[str, Any] | None:
    """Criterios e observacao da nota, para a tela mostrar de onde ela vem."""
    if not qa.resultado_json:
        return None
    try:
        nota = json.loads(qa.resultado_json).get("nota") or {}
        criterios = {k: (float(v) if isinstance(v, (int, float)) else None)
                     for k, v in (nota.get("criterios") or {}).items()}
        return {"criterios": criterios, "observacao": str(nota.get("observacao") or "")}
    except (TypeError, ValueError, AttributeError):
        return None


def como_dict(qa: RevisaoQA, *, com_eventos: bool = True) -> dict[str, Any]:
    resumo = None
    if qa.resultado_json:
        try:
            resumo = _resumo(ResultadoKit.model_validate(json.loads(qa.resultado_json)))
        except (TypeError, ValueError):
            resumo = None
    aberta = next((e for e in reversed(qa.execucoes) if e.encerrada_em is None), None)
    dados = {
        "id": qa.id,
        "revisao_id": qa.revisao_id,
        "projeto_id": qa.projeto_id,
        "cliente_nome": qa.cliente_nome,
        "projeto_nome": qa.projeto_nome,
        "nome_material": qa.nome_material,
        "analista_email": qa.analista_email,
        "pmf": qa.pmf,
        "link_curso": qa.link_curso,
        "link_videos": qa.link_videos,
        "ferramenta_autoria": qa.ferramenta_autoria,
        "idioma": qa.idioma,
        "etapa_projeto": qa.etapa_projeto,
        "rodada": qa.rodada,
        "fora_de_proposito": qa.fora_de_proposito,
        "observacoes": qa.observacoes,
        "rq_nome_arquivo": qa.rq_nome_arquivo,
        "situacao": qa.situacao,
        "etapa_atual": qa.etapa_atual,
        "nota_final": float(qa.nota_final) if qa.nota_final is not None else None,
        "resumo": resumo,
        "arquivo_valido_ate": _iso(aberta.expira_em) if aberta else None,
        "data_criacao": _iso(qa.data_criacao),
        "data_inicio": _iso(qa.data_inicio),
        "data_fim": _iso(qa.data_fim),
        "validado_em": _iso(qa.validado_em),
        "validado_por_email": qa.validado_por_email,
    }
    if com_eventos:
        dados["triagem"] = contagem_triagem(qa)
        # Parecer so depois da validacao: antes dela, as decisoes ainda mudam.
        dados["parecer"] = qa_relatorio.parecer(qa) if qa.validado_em else None
        dados["nota"] = _nota_do_resultado(qa)
        dados["achados"] = [
            {"n": a.n, "titulo": a.titulo, "descricao": a.descricao, "gravidade": a.gravidade,
             "responsavel": a.responsavel, "local": a.local, "evidencia": a.evidencia,
             "print": nome_do_print(a.evidencia), "decisao": a.decisao, "motivo": a.motivo,
             "decidido_por_email": a.decidido_por_email, "decidido_em": _iso(a.decidido_em)}
            for a in qa.achados
        ]
        dados["rq_itens"] = [
            {"ordem": i.ordem, "id": i.item_id, "grupo": i.grupo, "local": i.local,
             "pedido": i.pedido, "status_rq": i.status_rq, "status": i.status,
             "evidencia": i.evidencia, "print": nome_do_print(i.evidencia), "diverge": i.diverge, "decisao": i.decisao,
             "motivo": i.motivo, "decidido_por_email": i.decidido_por_email,
             "decidido_em": _iso(i.decidido_em)}
            for i in qa.rq_itens
        ]
        dados["conferir"] = [
            {"indice": c.indice, "texto": c.texto, "situacao": c.situacao, "nota": c.nota,
             "por_email": c.por_email, "em": _iso(c.em)}
            for c in qa.conferir
        ]
        dados["eventos"] = [
            {"em": _iso(e.data_evento), "tipo": e.tipo, "etapa": e.etapa, "texto": e.texto}
            for e in qa.eventos
        ]
    return dados
