"""
api/routers/upload.py
=====================

Endpoint de upload de pacotes SCORM (RF-004/RF-005) com enfileiramento
assincrono (Celery). O request NAO espera o processamento: salva o .zip,
registra a revisao como 'Pendente', dispara a tarefa e responde na hora.

Fluxo:
    1. Usuario revisor autenticado (DI, DG ou Equipe de Revisao) envia o
       .zip + projeto_id (multipart/form-data).
    2. Validacoes: extensao .zip, projeto existente/ativo, permissao RF-003.
    3. Arquivo salvo em streaming (chunks) no diretorio temporario, com
       nome interno aleatorio (anti path-traversal / anti colisao).
    4. INSERT em `revisoes_scorm` (status 'Pendente').
    5. `processar_scorm_task.delay(revisao.id)` -> fila Redis.
    6. Resposta imediata com o id da revisao.

Variavel de ambiente:
    SCORM_TEMP_DIR -> diretorio dos uploads (default: <temp do SO>/scorms)
                      Ex. Linux: /tmp/scorms | Windows: %TEMP%\\scorms
"""

import errno
import json
import logging
import os
import re
import shutil
import tempfile
import uuid

from fastapi import (APIRouter, Depends, File, Form, HTTPException, Request,
                     UploadFile, status)
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.db.database import get_db
from app.db.models import AcaoAuditoria, RevisaoSCORM, StatusRevisao, Usuario
from app.services import baixador, custos, disco
from app.services.auditoria import registrar as registrar_auditoria
from app.services.permissoes import validar_acesso_projeto
from app.services.transicao import transicionar
from app.worker.tasks import processar_scorm_task

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/upload", tags=["Upload SCORM"])

# Diretorio temporario dos .zip — configuravel; default portavel entre SOs
# (o PRD cita /tmp/scorms, que e o resultado em Linux).
SCORM_TEMP_DIR: str = os.getenv(
    "SCORM_TEMP_DIR", os.path.join(tempfile.gettempdir(), "scorms")
)

# Copia em blocos de 1 MiB: um SCORM grande NUNCA pode ser carregado
# inteiro em memoria.
_CHUNK_SIZE: int = 1024 * 1024

# Extensoes aceitas no upload (validacao de nome; o CONTEUDO e revalidado
# pelo worker por assinatura de arquivo, nao por esta extensao). PPTX/DOCX
# (P5.1/P5.2, pedido do cliente 2026-07-27): sao Office Open XML, ou seja,
# ja sao um .zip com XML dentro — o mesmo pipeline de extracao/ancoragem que
# hoje le HTML/JSON, aplicado a `ppt/slides/slideN.xml`/`word/document.xml`.
# `.srt` (Fase 1 — roteiros) e o unico que NAO e um container: entra como
# texto puro e e reconhecido pela linha de tempo, nao por assinatura de bytes.
_EXTENSOES_ACEITAS: tuple[str, ...] = (".zip", ".pptx", ".docx", ".srt")

# Tamanho maximo do upload: 1GB, conforme RF-005 do Caderno v1.1 (2026-07-25).
# O limite e aplicado byte a byte durante o streaming (o Content-Length do
# cliente nao e confiavel) e o arquivo parcial e removido do disco.
MAX_UPLOAD_BYTES: int = int(os.getenv("MAX_UPLOAD_BYTES", str(1 * 1024**3)))


class _ArquivoMuitoGrande(Exception):
    """Sinaliza que o stream ultrapassou MAX_UPLOAD_BYTES durante a copia."""


# Maximo de revisoes que um usuario pode ter em andamento (v1.1, secao 8).
# Protege a fila: sem isso, um usuario pode enfileirar dezenas de pacotes e
# atrasar todos os colegas, ja que o processamento e sequencial.
MAX_REVISOES_SIMULTANEAS: int = int(os.getenv("MAX_REVISOES_SIMULTANEAS", "3"))

# Estados que significam "ainda em andamento".
_ESTADOS_EM_ANDAMENTO = (
    StatusRevisao.PENDENTE,
    StatusRevisao.EXTRAINDO,
    StatusRevisao.REVISANDO_IA,
    StatusRevisao.RENDERIZANDO,
    StatusRevisao.REVISANDO_VISUAL,
    StatusRevisao.APLICANDO_AJUSTES,
    StatusRevisao.GERANDO_PACOTE,
)


def _validar_limite_simultaneas(db: Session, usuario: Usuario) -> None:
    """
    Recusa o upload se o usuario ja tem revisoes suficientes em andamento.

    Preferimos recusar com mensagem clara a aceitar e enfileirar sem limite:
    o usuario saber que precisa esperar e melhor que ver quatro revisoes
    "Pendente" sem previsao. Recusa ANTES de gravar o arquivo, para nao gastar
    I/O de ate 1 GB inutilmente.

    `with_for_update()` trava a linha do PROPRIO usuario ate o fim da
    transacao desta requisicao (que so comita depois do INSERT da nova
    revisao, mais abaixo no endpoint) — fecha a corrida TOCTOU entre contar
    e inserir (auditoria tecnica, achado S.2): dois uploads simultaneos do
    MESMO usuario agora serializam nesta trava, em vez de os dois passarem
    pela contagem antes que qualquer um grave sua linha. Uploads de usuarios
    DIFERENTES nao competem pela mesma trava, entao nao ficam mais lentos.
    Em Postgres (producao) e uma trava de verdade; em SQLite (dev) o dialeto
    ignora `FOR UPDATE` silenciosamente — sem trava real, mas o proprio
    SQLite ja serializa escritores no nivel do arquivo.
    """
    db.execute(select(Usuario.id).where(Usuario.id == usuario.id).with_for_update())

    em_andamento = db.execute(
        select(func.count(RevisaoSCORM.id)).where(
            RevisaoSCORM.usuario_id == usuario.id,
            RevisaoSCORM.status.in_(_ESTADOS_EM_ANDAMENTO),
        )
    ).scalar_one()

    if em_andamento >= MAX_REVISOES_SIMULTANEAS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Voce ja tem {em_andamento} revisoes em andamento "
                f"(limite: {MAX_REVISOES_SIMULTANEAS}). Aguarde a conclusao de "
                "uma delas ou cancele a que nao for mais necessaria."
            ),
        )


# ---------------------------------------------------------------------------
# Schema de resposta
# ---------------------------------------------------------------------------
class UploadResponse(BaseModel):
    """Resposta imediata do upload — o processamento segue em background."""

    revisao_id: int
    status: str
    mensagem: str


class UploadUrlRequest(BaseModel):
    """Entrada por endereco web (Fase 2)."""

    projeto_id: int
    url: str
    # Escopo pedido (2026-08-02). Os padroes aqui repetem os do formulario:
    # texto ligado, o resto desligado. Analise de telas nao roda em entrada por
    # endereco (nao ha imagem no pacote baixado) — o campo existe para o
    # contrato ser o mesmo nos dois caminhos, e o worker simplesmente nao
    # encontra tela para analisar.
    revisar_texto: bool = True
    revisar_telas: bool = False
    revisar_parecer: bool = False


def _escopo_json(texto: bool, telas: bool, parecer: bool) -> str:
    """
    Serializa a escolha de quem enviou.

    Gravar SEMPRE, inclusive quando a escolha e a padrao: `escopo_json` nulo
    significa "revisao anterior a esta coluna, nao registrado", e confundir
    isso com "escolheu o padrao" apagaria a diferenca entre uma decisao tomada
    e uma decisao ausente — a mesma distincao que `parecer_json` e a coluna
    `erro` protegem em outros pontos.

    Texto desligado com nada mais ligado seria uma revisao que nao revisa
    nada. Recusar isso e trabalho do endpoint (400), nao daqui.
    """
    return json.dumps(
        {"texto": bool(texto), "telas": bool(telas), "parecer": bool(parecer)}
    )


def _validar_escopo(texto: bool, telas: bool, parecer: bool) -> None:
    """Recusa o pedido que nao revisaria nada — antes de gravar o arquivo."""
    if not (texto or telas or parecer):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Escolha ao menos um tipo de revisao: texto, telas ou parecer. "
                "Sem nenhum deles nao ha o que revisar."
            ),
        )


# ---------------------------------------------------------------------------
# Helpers privados
# ---------------------------------------------------------------------------
# NOTA: a checagem de permissao por projeto (RF-003/RF-040) vive em
# `app/services/permissoes.py` — o relatorio usa a mesma regra, e logica de
# autorizacao duplicada e onde brechas nascem.
def _tamanho_declarado(request: Request) -> int:
    """
    Quanto o cliente diz que vai enviar, para a checagem de disco.

    O `Content-Length` NAO serve para aplicar o limite de tamanho — pode ser
    forjado, e por isso o streaming conta byte a byte (ver
    `_salvar_zip_em_streaming`). Para CAPACIDADE ele serve: e a melhor
    estimativa disponivel antes de gravar, e usa-la evita recusar um envio de
    5 MB por falta de espaco para 1 GB.

    Se mentir para menos, quem cobre e a segunda camada (ENOSPC durante a
    gravacao). Ausente ou ilegivel, assume-se o PIOR caso — o teto de upload —,
    que e a leitura conservadora: sem informacao, o sistema pergunta se cabe o
    maior envio que ele aceita.
    """
    bruto = request.headers.get("content-length")
    try:
        declarado = int(bruto) if bruto is not None else MAX_UPLOAD_BYTES
    except (TypeError, ValueError):
        declarado = MAX_UPLOAD_BYTES
    if declarado <= 0:
        declarado = MAX_UPLOAD_BYTES
    return min(declarado, MAX_UPLOAD_BYTES)


def _salvar_zip_em_streaming(arquivo: UploadFile) -> str:
    """
    Persiste o upload em disco SEM carregar tudo em memoria.

    O nome fisico e um UUID gerado pelo servidor — o nome original do
    usuario e apenas metadado de exibicao (nunca vira caminho de arquivo,
    eliminando path traversal e colisoes).

    Returns:
        Caminho absoluto do .zip salvo.
    """
    os.makedirs(SCORM_TEMP_DIR, exist_ok=True)
    caminho = os.path.join(SCORM_TEMP_DIR, f"{uuid.uuid4().hex}.zip")

    try:
        # Copia manual (nao copyfileobj) para CONTAR os bytes recebidos:
        # o limite e aplicado sobre o stream real — header Content-Length
        # pode ser forjado pelo cliente.
        total = 0
        with open(caminho, "wb") as destino:
            while chunk := arquivo.file.read(_CHUNK_SIZE):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise _ArquivoMuitoGrande()
                destino.write(chunk)
    except Exception:
        # Upload interrompido/acima do limite/disco cheio: remove o arquivo
        # parcial (RF-005 exige novo envio — nao ha retomada no MVP).
        if os.path.exists(caminho):
            os.remove(caminho)
        raise

    return caminho


# ---------------------------------------------------------------------------
# POST /api/v1/upload/scorm
# ---------------------------------------------------------------------------
@router.post(
    "/scorm",
    response_model=UploadResponse,
    status_code=status.HTTP_202_ACCEPTED,  # 202: aceito para processamento futuro
    summary="Recebe um pacote SCORM (.zip) e enfileira a revisao",
)
def upload_scorm(
    request: Request,
    projeto_id: int = Form(..., description="Projeto/curso de destino da revisao"),
    arquivo: UploadFile = File(..., description="Pacote SCORM (.zip, ate 1GB)"),
    revisar_texto: bool = Form(True, description="Revisar o texto do material"),
    revisar_telas: bool = Form(False, description="Analisar as telas (custa mais)"),
    revisar_parecer: bool = Form(False, description="Gerar o parecer andragogico"),
    usuario: Usuario = Depends(get_current_active_user),  # rota protegida (JWT)
    db: Session = Depends(get_db),
) -> UploadResponse:
    """
    Recebe o .zip, cria a `RevisaoSCORM` ('Pendente') e dispara o Celery.

    A resposta e IMEDIATA (202) — o processamento pesado acontece no worker,
    cumprindo o requisito de nunca travar a interface.
    """
    # ------------------------------------------------------------------ 1.
    # Validacao de extensao: caso contrario 400, conforme especificado.
    # (Validacao de CONTEUDO — assinatura ZIP, imsmanifest.xml/presentation.xml/
    # document.xml — sera feita pelo worker na etapa 'Extraindo'.)
    nome_original = arquivo.filename or ""
    if not nome_original.lower().endswith(_EXTENSOES_ACEITAS):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Formato invalido: apenas arquivos "
                + ", ".join(_EXTENSOES_ACEITAS)
                + " sao aceitos."
            ),
        )

    _validar_escopo(revisar_texto, revisar_telas, revisar_parecer)

    # ------------------------------------------------------------------ 2.
    # Autorizacao de projeto (RF-003), limite de simultaneas e teto de custo de
    # IA (P0.12) — os tres ANTES de gastar I/O gravando um arquivo que pode ser
    # recusado. O teto vem por ultimo dos tres porque e o unico que consulta
    # agregado do mes: nao vale pagar essa consulta para quem ja seria recusado
    # por permissao ou por fila cheia.
    validar_acesso_projeto(db, usuario, projeto_id)
    _validar_limite_simultaneas(db, usuario)
    custos.garantir_dentro_do_teto(db, usuario)
    disco.garantir_espaco(SCORM_TEMP_DIR, _tamanho_declarado(request), usuario)

    # ------------------------------------------------------------------ 3.
    # Persistencia do arquivo em streaming (limite aplicado byte a byte).
    try:
        caminho_temp = _salvar_zip_em_streaming(arquivo)
    except _ArquivoMuitoGrande:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                "Arquivo excede o limite de "
                f"{MAX_UPLOAD_BYTES // 1024**3}GB. Reduza o pacote e reenvie."
            ),
        )
    except OSError as e:
        # Segunda camada da defesa de disco (2026-08-26). A checagem preventiva
        # roda ANTES de gravar e nao e garantia: outro upload, o worker
        # extraindo e o banco crescendo disputam a mesma particao durante o
        # streaming. Sem este ramo, encher o disco no meio da gravacao virava
        # 500 "Tente novamente" — que afirma defeito nosso e sugere justamente
        # a acao que enche mais.
        if e.errno == errno.ENOSPC:
            logger.error("Disco cheio durante o upload de %s.", usuario.email)
            raise HTTPException(
                status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
                detail=(
                    "O servidor ficou sem espaco em disco durante o envio. "
                    "Isto NAO e problema do seu arquivo e reenviar nao "
                    "resolve — avise quem administra o sistema."
                ),
            )
        logger.exception("Erro de I/O ao salvar upload de %s.", usuario.email)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Falha ao armazenar o arquivo. Tente novamente.",
        )
    except Exception:
        logger.exception("Erro de I/O ao salvar upload de %s.", usuario.email)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Falha ao armazenar o arquivo. Tente novamente.",
        )

    # ------------------------------------------------------------------ 4.
    # Registro da revisao com status inicial 'Pendente'.
    revisao = RevisaoSCORM(
        usuario_id=usuario.id,
        projeto_id=projeto_id,
        nome_arquivo_original=nome_original,
        caminho_arquivo_temp=caminho_temp,
        status=StatusRevisao.PENDENTE,
        escopo_json=_escopo_json(revisar_texto, revisar_telas, revisar_parecer),
    )
    db.add(revisao)
    db.commit()      # commit ANTES do .delay(): o worker precisa enxergar a linha
    db.refresh(revisao)  # carrega o id gerado

    # ------------------------------------------------------------------ 5.
    # Enfileiramento assincrono. Se o broker estiver fora, marcamos 'Falha'
    # e limpamos o arquivo — nada de revisao 'Pendente' orfa para sempre.
    try:
        processar_scorm_task.delay(revisao.id)
    except Exception:
        logger.exception("Broker indisponivel ao enfileirar revisao %s.", revisao.id)
        # M17: pelo ponto unico, condicionada a `Pendente` — se por alguma via
        # o worker ja pegou a revisao (o `.delay()` pode falhar DEPOIS de
        # publicar), o arquivo passa a pertencer ao processamento e nao e
        # removido daqui.
        if transicionar(
            db, revisao, StatusRevisao.FALHA,
            valores={"erro": "Nao foi possivel enfileirar o processamento "
                             "(fila indisponivel)."},
            apenas_de=(StatusRevisao.PENDENTE,),
        ):
            if os.path.exists(caminho_temp):
                os.remove(caminho_temp)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Servico de processamento indisponivel. Tente novamente em instantes.",
        )

    # ------------------------------------------------------------------ 6.
    registrar_auditoria(
        db,
        usuario,
        AcaoAuditoria.UPLOAD,
        recurso=f"revisao:{revisao.id}",
        detalhe=(
            f"projeto={projeto_id} arquivo={nome_original!r} "
            f"escopo=texto:{revisar_texto},telas:{revisar_telas},"
            f"parecer:{revisar_parecer}"
        ),
    )

    return UploadResponse(
        revisao_id=revisao.id,
        status=revisao.status.value,
        mensagem="Upload concluido, processamento iniciado",
    )


# ---------------------------------------------------------------------------
# POST /api/v1/upload/url  (Fase 2 — curso publicado na web)
# ---------------------------------------------------------------------------
@router.post(
    "/url",
    response_model=UploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Baixa um curso publicado na web e enfileira a revisao",
)
def upload_por_url(
    corpo: UploadUrlRequest,
    usuario: Usuario = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> UploadResponse:
    """
    Recebe o endereco de um curso publicado, baixa e enfileira a revisao.

    O download acontece AQUI, e nao no worker, por uma razao pratica: so sao
    baixados os arquivos que o extrator le (`.html`, `.js`, `.json`), o que
    torna a operacao leve — o curso real da CAIXA sao 210 KB em 5 arquivos.
    Trazer isso para o worker exigiria uma coluna nova so para guardar a URL,
    e o ganho seria pequeno. Se algum dia aparecer curso publicado que demore,
    a mudanca e mover esta chamada para a tarefa.

    O resultado e um `.zip` igual ao de um upload: dali para a frente nao ha
    caminho separado nenhum.

    **Desligada por padrao fora de desenvolvimento** (P0.4 do release de
    31/08). A recusa e a PRIMEIRA linha, antes de validar projeto, de olhar o
    banco e de conferir teto: um portao que so fecha depois de trabalhar ja
    gastou o que o desligamento existia para poupar, e a ordem e o que separa
    "desligado" de "desligado depois de tentar".
    """
    ativa, motivo = baixador.entrada_por_url_ativa()
    if not ativa:
        # 403 e nao 404: quem chegou aqui e um usuario autenticado da casa, e
        # esconder a existencia da rota dele nao protege de nada — so troca uma
        # recusa explicavel por um mistério. A mensagem diz o que fazer.
        logger.info(
            "Entrada por endereco recusada (desligada) para o usuario %s.",
            usuario.id,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=motivo)

    validar_acesso_projeto(db, usuario, corpo.projeto_id)
    _validar_limite_simultaneas(db, usuario)
    custos.garantir_dentro_do_teto(db, usuario)
    _validar_escopo(corpo.revisar_texto, corpo.revisar_telas, corpo.revisar_parecer)
    # Aqui o tamanho nao vem de header nenhum: quem limita e o teto do proprio
    # baixador, que e o maximo que este caminho pode gravar.
    disco.garantir_espaco(SCORM_TEMP_DIR, baixador.MAX_BYTES, usuario)

    os.makedirs(SCORM_TEMP_DIR, exist_ok=True)
    caminho_temp = os.path.join(SCORM_TEMP_DIR, f"{uuid.uuid4().hex}.zip")

    try:
        # Com analise de telas, o curso precisa vir com CSS e imagem — senao a
        # tela renderiza sem layout e a IA analisa uma aparencia que o aluno
        # nunca vera. Sem elas, o download continua enxuto como antes.
        resumo = baixador.baixar_curso(
            corpo.url.strip(), caminho_temp, com_midia=corpo.revisar_telas
        )
    except baixador.ErroDownload as e:
        # A mensagem do baixador e escrita para o usuario ler (endereco
        # interno recusado, pagina fora do ar, nada utilizavel encontrado).
        if os.path.exists(caminho_temp):
            os.remove(caminho_temp)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception:
        # NUNCA `corpo.url` cru: a query e onde mora token de link assinado,
        # e log de excecao e o lugar mais copiado do sistema.
        logger.exception(
            "Falha inesperada ao baixar %r.",
            baixador.endereco_para_registro(corpo.url),
        )
        if os.path.exists(caminho_temp):
            os.remove(caminho_temp)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Nao foi possivel baixar o curso desse endereco.",
        )

    # Nome de exibicao derivado da URL — e o que o revisor ve na lista.
    nome_original = _nome_a_partir_da_url(corpo.url)

    revisao = RevisaoSCORM(
        usuario_id=usuario.id,
        projeto_id=corpo.projeto_id,
        nome_arquivo_original=nome_original,
        caminho_arquivo_temp=caminho_temp,
        status=StatusRevisao.PENDENTE,
        escopo_json=_escopo_json(
            corpo.revisar_texto, corpo.revisar_telas, corpo.revisar_parecer
        ),
    )
    db.add(revisao)
    db.commit()
    db.refresh(revisao)

    try:
        processar_scorm_task.delay(revisao.id)
    except Exception:
        logger.exception("Broker indisponivel ao enfileirar revisao %s.", revisao.id)
        # M17: mesma regra do upload de arquivo — ver o comentario de la.
        if transicionar(
            db, revisao, StatusRevisao.FALHA,
            valores={"erro": "Nao foi possivel enfileirar o processamento "
                             "(fila indisponivel)."},
            apenas_de=(StatusRevisao.PENDENTE,),
        ):
            if os.path.exists(caminho_temp):
                os.remove(caminho_temp)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Servico de processamento indisponivel. Tente novamente em instantes.",
        )

    registrar_auditoria(
        db,
        usuario,
        AcaoAuditoria.UPLOAD,
        recurso=f"revisao:{revisao.id}",
        # A trilha guarda host+caminho, sem query: ela e permanente (180
        # dias) e vai em backup e em dump de suporte. Segredo em URL
        # assinada ficaria gravado nos tres.
        detalhe=f"projeto={corpo.projeto_id} "
                f"url={baixador.endereco_para_registro(resumo['url'])!r} "
                f"arquivos={resumo['arquivos']}",
    )

    aviso = (
        " Atencao: o teto de arquivos foi atingido e parte do curso pode ter "
        "ficado de fora." if resumo["truncado"] else ""
    )
    return UploadResponse(
        revisao_id=revisao.id,
        status=revisao.status.value,
        mensagem=(
            f"{resumo['arquivos']} arquivo(s) baixados, processamento iniciado."
            f"{aviso}"
        ),
    )


def _nome_a_partir_da_url(url: str) -> str:
    """
    Nome de exibicao para uma revisao vinda de URL.

    Usa host + ultimo trecho do caminho ("somosrevvo.kinghost.net/v02"), que e
    o que identifica o curso para quem olha a lista. `.zip` no fim porque o
    artefato guardado E um zip, e a tela deriva o formato da extensao.
    """
    from urllib.parse import urlparse

    partes = urlparse(url.strip())
    trechos = [t for t in (partes.path or "").split("/") if t]
    final = trechos[-1] if trechos else ""
    bruto = f"{partes.hostname or 'curso'}-{final}" if final else (partes.hostname or "curso")
    limpo = re.sub(r"[^A-Za-z0-9._-]+", "_", bruto).strip("._") or "curso"
    return f"{limpo}.zip"
