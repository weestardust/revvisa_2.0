"""
services/guias.py
=================

Upload de guia de estilo e extracao de regras candidatas (RF-011).

O fluxo, e por que ele tem tres passos e nao um
-----------------------------------------------
    1. o Admin envia o guia (PDF/DOCX/XLSX/CSV) -> `GuiaEstilo`
    2. a IA le o guia e PROPOE regras            -> `RegraCandidata` (Pendente)
    3. uma pessoa aprova ou rejeita cada uma     -> vira `RegraEstilo`

O passo 3 nao e burocracia. Guia de estilo de cliente e um documento em prosa,
escrito para humanos, cheio de exemplo, ressalva e "salvo quando". Extrair
regra dali e interpretacao, e interpretacao de IA erra. Uma regra errada no
catalogo nao falha ruidosamente: ela passa a mandar a revisao corrigir o curso
do cliente para o lado errado, em toda revisao futura, ate alguem notar.

Por isso `RegraCandidata` e tabela separada, e por isso cada candidata guarda o
`trecho_origem` — o pedaco do guia que a originou. Sem esse trecho, aprovar e
confiar na palavra da IA sem poder conferir; com ele, a revisao humana e real.

Sem dependencia nova
--------------------
    PDF  -> vai INTEIRO para a Claude como bloco `document` (a API le PDF
            nativamente; nao instalamos leitor de PDF)
    DOCX -> reusa o extrator OOXML que o P5.2 ja construiu
    XLSX -> openpyxl, ja no requirements por causa da exportacao do relatorio
    CSV  -> biblioteca padrao
"""

import base64
import csv
import io
import json
import logging
import os
import zipfile
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.db.models import (
    CategoriaApontamento,  # noqa: F401  (mantido para simetria de enums)
    EscopoApontamento,
    FormatoGuia,
    GuiaEstilo,
    RegraCandidata,
    RoleUsuario,
    SeveridadeApontamento,
    StatusCandidata,
    StatusGuia,
    TipoRegra,
    Usuario,
)
from app.services.permissoes import e_admin
from app.services.regras import criar_regra

logger = logging.getLogger(__name__)

# Teto de texto enviado a IA por guia. Guia de estilo real tem dezenas de
# paginas, nao milhares — um arquivo muito maior que isto quase sempre e outro
# documento enviado por engano, e mandar tudo seria pagar caro para descobrir.
_MAX_CARACTERES_GUIA = 200_000

# Teto de tamanho do PDF enviado a API (limite de request da propria API e
# protecao de custo: PDF grande vira muitos tokens de imagem).
_MAX_BYTES_PDF = 25 * 1024 * 1024

_EXTENSAO_PARA_FORMATO = {
    ".pdf": FormatoGuia.PDF,
    ".docx": FormatoGuia.DOCX,
    ".xlsx": FormatoGuia.XLSX,
    ".csv": FormatoGuia.CSV,
}

_SCHEMA_CANDIDATAS: dict = {
    "type": "object",
    "properties": {
        "regras": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tipo": {
                        "type": "string",
                        "enum": [t.value for t in TipoRegra],
                    },
                    "termo": {
                        "type": "string",
                        "description": (
                            "O termo, expressao ou padrao que dispara a regra."
                        ),
                    },
                    "recomendacao": {
                        "type": "string",
                        "description": "O que usar no lugar, ou o que fazer.",
                    },
                    "severidade": {
                        "type": "string",
                        "enum": [s.value for s in SeveridadeApontamento],
                    },
                    "escopo": {
                        "type": "string",
                        # `Visual` fica de fora: guia de texto nao define regra
                        # de layout, e o escopo Visual nunca e auto-aplicavel.
                        "enum": [
                            EscopoApontamento.TEXTO.value,
                            EscopoApontamento.INTERFACE.value,
                        ],
                    },
                    "trecho_origem": {
                        "type": "string",
                        "description": (
                            "Citacao LITERAL do guia que sustenta esta regra, "
                            "copiada sem parafrasear. E o que permite a "
                            "conferencia humana."
                        ),
                    },
                },
                "required": [
                    "tipo", "termo", "recomendacao",
                    "severidade", "escopo", "trecho_origem",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["regras"],
    "additionalProperties": False,
}

_SYSTEM_PROMPT_GUIA = """Voce le guias de estilo editorial de empresas e extrai \
deles as regras objetivas que um revisor automatico consegue aplicar a textos \
de cursos e-learning em portugues do Brasil.

Extraia SOMENTE regras que estejam de fato escritas no guia. Para cada uma, \
copie em "trecho_origem" a passagem LITERAL que a sustenta — sem parafrasear. \
Esse trecho sera lido por uma pessoa que vai aprovar ou rejeitar a regra.

NAO extraia:
- recomendacoes vagas sem termo verificavel ("escreva bem", "seja claro");
- regras de identidade visual, cor, logotipo ou diagramacao;
- explicacoes, justificativas ou exemplos que nao sejam a regra em si.

Se o documento nao for um guia de estilo, ou nao contiver regra objetiva \
nenhuma, devolva a lista vazia. Lista vazia e uma resposta correta e util — \
melhor que inventar regra que o guia nao tem."""


# ---------------------------------------------------------------------------
# Leitura dos formatos
# ---------------------------------------------------------------------------
def detectar_formato(nome_arquivo: str) -> FormatoGuia:
    """Descobre o formato pela extensao. Levanta 422 se nao for suportado."""
    ext = os.path.splitext(nome_arquivo)[1].lower()
    formato = _EXTENSAO_PARA_FORMATO.get(ext)
    if formato is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Formato '{ext or nome_arquivo}' nao suportado. "
                "Envie PDF, DOCX, XLSX ou CSV."
            ),
        )
    return formato


def _texto_de_docx(caminho: str) -> str:
    """Texto corrido de um .docx, sem dependencia nova (mesma via do P5.2)."""
    from app.worker.tasks import _RE_DOCX_TEXTO

    with zipfile.ZipFile(caminho) as zf:
        bruto = zf.read("word/document.xml").decode("utf-8", errors="replace")
    return "\n".join(m.group(1) for m in _RE_DOCX_TEXTO.finditer(bruto))


def _texto_de_xlsx(caminho: str) -> str:
    """
    Texto de um .xlsx, uma linha por linha da planilha.

    Guia em planilha costuma ser exatamente a forma mais facil de extrair:
    uma coluna com o termo proibido e outra com o substituto. Preservar a
    linha inteira (celulas separadas por ' | ') mantem essa relacao visivel
    para a IA.
    """
    from openpyxl import load_workbook

    wb = load_workbook(caminho, read_only=True, data_only=True)
    linhas: list[str] = []
    try:
        for aba in wb.worksheets:
            linhas.append(f"# Planilha: {aba.title}")
            for valores in aba.iter_rows(values_only=True):
                celulas = [str(v).strip() for v in valores if v is not None]
                if celulas:
                    linhas.append(" | ".join(celulas))
    finally:
        wb.close()
    return "\n".join(linhas)


def _texto_de_csv(caminho: str) -> str:
    """Texto de um .csv. `utf-8-sig` descarta o BOM que o Excel costuma gravar."""
    with open(caminho, encoding="utf-8-sig", errors="replace", newline="") as f:
        amostra = f.read(4096)
        f.seek(0)
        try:
            dialeto = csv.Sniffer().sniff(amostra, delimiters=",;\t")
        except csv.Error:
            # Arquivo de uma coluna so, ou separador exotico: ler como texto
            # simples ainda serve para a IA, entao nao vale falhar aqui.
            f.seek(0)
            return f.read()
        return "\n".join(
            " | ".join(c.strip() for c in linha if c and c.strip())
            for linha in csv.reader(f, dialeto)
        )


def extrair_texto(caminho: str, formato: FormatoGuia) -> str:
    """
    Le o guia e devolve texto corrido, truncando no teto de seguranca.

    PDF nao passa por aqui: vai inteiro para a API como bloco `document`.
    """
    if formato is FormatoGuia.DOCX:
        texto = _texto_de_docx(caminho)
    elif formato is FormatoGuia.XLSX:
        texto = _texto_de_xlsx(caminho)
    elif formato is FormatoGuia.CSV:
        texto = _texto_de_csv(caminho)
    else:
        raise ValueError(f"extrair_texto nao trata {formato}")

    if len(texto) > _MAX_CARACTERES_GUIA:
        logger.warning(
            "Guia %s truncado de %d para %d caracteres.",
            caminho, len(texto), _MAX_CARACTERES_GUIA,
        )
        texto = texto[:_MAX_CARACTERES_GUIA]
    return texto


def _montar_conteudo(caminho: str, formato: FormatoGuia) -> list[dict]:
    """Monta o `content` da mensagem: documento para PDF, texto para o resto."""
    if formato is FormatoGuia.PDF:
        tamanho = os.path.getsize(caminho)
        if tamanho > _MAX_BYTES_PDF:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"PDF de {tamanho // 1024 // 1024} MB excede o limite de "
                    f"{_MAX_BYTES_PDF // 1024 // 1024} MB para guia de estilo."
                ),
            )
        with open(caminho, "rb") as f:
            dados = base64.standard_b64encode(f.read()).decode("utf-8")
        return [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": dados,
                },
            },
            {"type": "text", "text": "Extraia as regras objetivas deste guia."},
        ]

    texto = extrair_texto(caminho, formato)
    if not texto.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="O arquivo enviado nao tem texto legivel.",
        )
    return [{
        "type": "text",
        "text": f"Extraia as regras objetivas deste guia:\n\n{texto}",
    }]


# ---------------------------------------------------------------------------
# Extracao por IA
# ---------------------------------------------------------------------------
def extrair_candidatas(db: Session, guia: GuiaEstilo, client=None) -> list[RegraCandidata]:
    """
    Le o guia com a IA e grava as regras propostas como candidatas PENDENTES.

    Args:
        client: cliente da Anthropic. Injetavel de proposito — e o que permite
            testar todo este caminho a custo zero, com um dublê, sem chamar a
            API de verdade (mesma disciplina de `scripts/testar_aplicacao.py`).

    A funcao NAO cria regras: cria candidatas. Aprovacao e passo separado.
    """
    import anthropic

    # Desde o P7.1 o modelo vem da camada de IA, nao de `worker.tasks` — um
    # servico importar do worker era inversao de camada, e a variavel mudou de
    # casa. `modelo_anthropic_direto()` le ANTHROPIC_MODEL de proposito: este
    # caminho continua na Claude mesmo que a revisao de texto troque de
    # provedor (ver a docstring da funcao).
    from app.services.ia import modelo_anthropic_direto

    ANTHROPIC_MODEL = modelo_anthropic_direto()

    if client is None:  # pragma: no cover — caminho de producao
        client = anthropic.Anthropic()

    guia.status = StatusGuia.PROCESSANDO
    guia.erro = None
    db.commit()

    try:
        conteudo = _montar_conteudo(guia.caminho_arquivo, guia.formato)
        with client.messages.stream(
            model=ANTHROPIC_MODEL,
            max_tokens=16000,
            system=_SYSTEM_PROMPT_GUIA,
            output_config={"format": {"type": "json_schema",
                                      "schema": _SCHEMA_CANDIDATAS}},
            messages=[{"role": "user", "content": conteudo}],
        ) as stream:
            resposta = stream.get_final_message()

        bruto = next(b.text for b in resposta.content if b.type == "text")
        propostas = json.loads(bruto)["regras"]
    except HTTPException:
        # 413/422 de validacao: sobem para o chamador com a mensagem util que
        # ja tem, mas o guia fica marcado como falho para nao parecer pendente.
        guia.status = StatusGuia.FALHA
        guia.erro = "Arquivo recusado na validacao."
        db.commit()
        raise
    except Exception as e:
        # Falha de IA nao pode deixar o guia preso em "Processando" para
        # sempre — foi exatamente o defeito do achado P0.5 nas revisoes.
        logger.exception("Falha ao extrair regras do guia %s.", guia.id)
        guia.status = StatusGuia.FALHA
        guia.erro = f"{type(e).__name__}: {e}"[:1000]
        db.commit()
        raise

    candidatas = [
        RegraCandidata(
            guia_id=guia.id,
            tipo=TipoRegra(p["tipo"]),
            termo=p["termo"].strip()[:255],
            recomendacao=p["recomendacao"].strip()[:500],
            severidade=SeveridadeApontamento(p["severidade"]),
            escopo=EscopoApontamento(p["escopo"]),
            trecho_origem=(p.get("trecho_origem") or "").strip() or None,
            status=StatusCandidata.PENDENTE,
        )
        for p in propostas
        if p.get("termo", "").strip() and p.get("recomendacao", "").strip()
    ]
    db.add_all(candidatas)

    guia.status = StatusGuia.PROCESSADO
    guia.total_candidatas = len(candidatas)
    guia.data_processamento = datetime.now(timezone.utc)
    db.commit()

    logger.info(
        "Guia %s (%s): %d regra(s) candidata(s) extraida(s) de %d proposta(s).",
        guia.id, guia.formato.value, len(candidatas), len(propostas),
    )
    return candidatas


# ---------------------------------------------------------------------------
# Decisao humana
# ---------------------------------------------------------------------------
def _exigir_admin(usuario: Usuario) -> None:
    if not e_admin(usuario):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o administrador decide sobre regras de um guia.",
        )


def _carregar_pendente(db: Session, candidata_id: int) -> RegraCandidata:
    candidata = db.get(RegraCandidata, candidata_id)
    if candidata is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Regra candidata nao encontrada.",
        )
    if candidata.status is not StatusCandidata.PENDENTE:
        # Decidir duas vezes criaria uma segunda regra igual, ou desfaria em
        # silencio a decisao de outra pessoa.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Esta candidata ja foi {candidata.status.value.lower()}.",
        )
    return candidata


def aprovar_candidata(db: Session, usuario: Usuario, candidata_id: int):
    """
    Aprova uma candidata: ela vira uma `RegraEstilo` de verdade.

    A regra nasce no escopo do GUIA (cliente/projeto de onde ele veio) e passa
    pela mesma `criar_regra()` do RF-013 — inclusive pela checagem de termo
    duplicado. Se o catalogo ja tem aquele termo, a aprovacao falha com 409 em
    vez de criar uma segunda regra concorrente para o mesmo termo.
    """
    _exigir_admin(usuario)
    candidata = _carregar_pendente(db, candidata_id)
    guia = candidata.guia

    regra = criar_regra(
        db, usuario,
        cliente_id=guia.cliente_id,
        projeto_id=guia.projeto_id,
        tipo=candidata.tipo,
        termo=candidata.termo,
        recomendacao=candidata.recomendacao,
        severidade=candidata.severidade,
        escopo=candidata.escopo,
    )

    candidata.status = StatusCandidata.APROVADA
    candidata.regra_id = regra.id
    candidata.decidido_por_id = usuario.id
    candidata.data_decisao = datetime.now(timezone.utc)
    db.commit()
    return regra


def rejeitar_candidata(db: Session, usuario: Usuario, candidata_id: int) -> RegraCandidata:
    """
    Rejeita uma candidata. Ela permanece no banco, marcada como rejeitada.

    Nao apagamos: saber que a IA propos algo e que uma pessoa disse nao e
    informacao util — evita reprocessar o mesmo guia esperando resultado
    diferente, e mostra onde a extracao erra.
    """
    _exigir_admin(usuario)
    candidata = _carregar_pendente(db, candidata_id)
    candidata.status = StatusCandidata.REJEITADA
    candidata.decidido_por_id = usuario.id
    candidata.data_decisao = datetime.now(timezone.utc)
    db.commit()
    return candidata
