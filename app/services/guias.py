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
from app.core.erros import classificar_erro_de_ia
from app.services.permissoes import e_admin
from app.services.regras import criar_regra

logger = logging.getLogger(__name__)

# Teto de texto enviado a IA por guia. Guia de estilo real tem dezenas de
# paginas, nao milhares — um arquivo muito maior que isto quase sempre e outro
# documento enviado por engano, e mandar tudo seria pagar caro para descobrir.
_MAX_CARACTERES_GUIA = 200_000

# Teto de tamanho do PDF enviado a API. NAO e escolha nossa: e aritmetica do
# limite da propria API.
#
#   - o request inteiro nao pode passar de 32 MB;
#   - o PDF vai embutido em BASE64, que infla o arquivo em ~33%;
#   - 24 MB de PDF viram ~32 MB de base64 e ja estouram o request.
#
# 23 MB deixa margem para o resto do corpo (system prompt, schema, instrucao).
# O valor anterior (25 MB) era otimista: passava daqui e falhava na API.
#
# Para aceitar arquivo MAIOR o caminho nao e aumentar este numero — e trocar o
# envio embutido pela Files API (upload separado, referencia por `file_id`,
# teto de 500 MB). Isso e mudanca de codigo, nao de configuracao, e esbarra
# depois no limite de PAGINAS (600 por documento) e no custo: cada pagina de
# PDF vira tokens de imagem, entao um guia gigante custa caro para ler uma vez.
_MAX_BYTES_PDF = 23 * 1024 * 1024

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
        },
        # --- O que a IA entendeu do documento (2026-08-01) -----------------
        # Pedido do responsavel: antes de aprovar regra por regra, ele precisa
        # saber se a IA leu o guia CERTO e o compreendeu. A contagem de
        # candidatas nao responde isso — 40 regras extraidas de um documento
        # que nao era um guia de estilo tambem sao 40 regras.
        #
        # Custa quase nada: sao poucas centenas de tokens na mesma chamada que
        # ja acontece, sem requisicao extra.
        "leitura": {
            "type": "object",
            "properties": {
                "e_guia_de_estilo": {
                    "type": "boolean",
                    "description": (
                        "false quando o documento nao parece um guia de estilo "
                        "editorial (contrato, apresentacao, roteiro enviado por "
                        "engano). Responda com honestidade: dizer que e um guia "
                        "para agradar produz regras inventadas."
                    ),
                },
                "resumo": {
                    "type": "string",
                    "description": (
                        "Em ate quatro frases: de que trata o documento, para "
                        "quem parece ter sido escrito e que tipo de orientacao "
                        "ele traz. Escreva para quem NAO leu o arquivo."
                    ),
                },
                "temas": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Assuntos que o guia cobre (ex.: 'tratamento ao "
                        "leitor', 'uso de estrangeirismos', 'pontuacao em "
                        "titulos'). Ate 8."
                    ),
                },
                "nao_extraido": {
                    "type": "string",
                    "description": (
                        "O que o guia orienta mas NAO virou regra, e por que "
                        "(subjetivo demais, depende de contexto, e sobre "
                        "layout). String vazia se nada ficou de fora. Este "
                        "campo e o que revela a cobertura real da extracao."
                    ),
                },
            },
            "required": ["e_guia_de_estilo", "resumo", "temas", "nao_extraido"],
            "additionalProperties": False,
        },
    },
    "required": ["regras", "leitura"],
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
melhor que inventar regra que o guia nao tem.

Preencha tambem "leitura": o que voce entendeu do documento. Quem vai aprovar \
as regras nao leu o arquivo e precisa saber se voce leu o guia certo antes de \
confiar no que voce extraiu. Em "nao_extraido", diga o que o guia orienta mas \
nao virou regra, e por que — e o campo que mostra o tamanho do que ficou de \
fora, e esconde-lo faria a extracao parecer mais completa do que foi."""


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


def _montar_conteudo(caminho: str, formato: FormatoGuia):
    """
    Devolve `(pergunta, documento)` para a camada de provedor.

    O PDF vai INTEIRO como documento, e nao como texto extraido: um guia de
    estilo guarda regra em tabela, hierarquia de titulo e caixa de exemplo, e
    extrair texto de PDF achata as tres coisas. Nos demais formatos ja lemos o
    texto, entao nao ha documento — `documento` sai None e a requisicao fica
    identica a de qualquer outra pergunta de texto.

    Ate 2026-08-01 esta funcao devolvia blocos no formato da Anthropic
    (`{"type": "document", ...}`), o que amarrava a leitura de guia a um
    fornecedor so. Agora ela devolve o par neutro e cada provedor monta o
    proprio dialeto.
    """
    from app.services.ia import Documento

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
            dados = f.read()
        return (
            "Extraia as regras objetivas deste guia.",
            Documento(dados=dados, mime="application/pdf"),
        )

    texto = extrair_texto(caminho, formato)
    if not texto.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="O arquivo enviado nao tem texto legivel.",
        )
    return (f"Extraia as regras objetivas deste guia:\n\n{texto}", None)


# ---------------------------------------------------------------------------
# Extracao por IA
# ---------------------------------------------------------------------------
def _normalizar_leitura(bruto: dict) -> dict:
    """
    Poe a leitura no formato que a tela consome, com os limites aplicados.

    `e_guia_de_estilo` so vira `False` quando a IA disse `False` de forma
    explicita. Um campo ausente ou de tipo inesperado nao pode virar "nao e
    guia de estilo": isso poria um alerta vermelho na tela por causa de uma
    resposta malformada, e o revisor aprenderia a ignorar o alerta.
    """
    temas = bruto.get("temas")
    return {
        "e_guia_de_estilo": bruto.get("e_guia_de_estilo") is not False,
        "resumo": (bruto.get("resumo") or "").strip()[:2000],
        "temas": [
            str(t).strip()[:120]
            for t in (temas if isinstance(temas, list) else [])
            if str(t).strip()
        ][:8],
        "nao_extraido": (bruto.get("nao_extraido") or "").strip()[:2000],
    }


def extrair_candidatas(
    db: Session, guia: GuiaEstilo, provedor=None
) -> list[RegraCandidata]:
    """
    Le o guia com a IA e grava as regras propostas como candidatas PENDENTES.

    Args:
        provedor: instancia de `services.ia.ProvedorIA`. Injetavel de
            proposito — e o que permite testar todo este caminho a custo zero,
            com um dublê, sem chamar a API de verdade (mesma disciplina de
            `scripts/testar_aplicacao.py`).

    Ate 2026-08-01 o parametro era `client` e recebia o SDK da Anthropic
    diretamente: este era o unico caminho de IA fora da camada de provedor, o
    que tornava a leitura de guia INALCANCAVEL para quem so tem credito no
    Gemini — nem trocando `IA_TEXTO_PROVEDOR`.

    A funcao NAO cria regras: cria candidatas. Aprovacao e passo separado.
    """
    from app.services import config_ia as svc_config_ia
    from app.services.ia import criar_provedor

    proprio = provedor is None

    guia.status = StatusGuia.PROCESSANDO
    guia.erro = None
    db.commit()

    try:
        # A criacao do provedor fica DENTRO do try: `criar_provedor` levanta
        # `ErroProcessamento` quando o nome configurado nao existe, e um erro
        # de digitacao em IA_GUIA_PROVEDOR subindo daqui viraria de novo um 500
        # mudo — o mesmo defeito corrigido hoje neste arquivo. Aqui ele vira
        # Falha registrada, com a mensagem chegando a quem clicou.
        if proprio:  # pragma: no cover — caminho de producao
            # CFG-1: a leitura de guia tem configuracao propria, escolhida na
            # tela, com `IA_GUIA_*` como piso. `db` e passado porque aqui ele
            # existe — a sessao da requisicao ja esta aberta, e abrir uma
            # segunda para ler uma linha seria desperdicio.
            nome, modelo = svc_config_ia.resolver(svc_config_ia.TIPO_GUIA, db=db)
            provedor = criar_provedor(nome, modelo)

        pergunta, documento = _montar_conteudo(guia.caminho_arquivo, guia.formato)
        payload = provedor.responder_json(
            _SYSTEM_PROMPT_GUIA,
            pergunta,
            _SCHEMA_CANDIDATAS,
            f"guia {guia.id}",
            documento=documento,
        )
        propostas = payload["regras"]
        leitura = payload.get("leitura") or {}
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
        traduzido = classificar_erro_de_ia(e)
        guia.status = StatusGuia.FALHA
        # A coluna guarda o texto CRU do fornecedor (para diagnostico) e a
        # mensagem traduzida vai na excecao, para o endpoint devolve-la. Antes
        # so o cru era gravado, e ele nunca chegava a lugar nenhum: a excecao
        # subia sem tratamento e virava 500 mudo.
        guia.erro = f"{traduzido.mensagem} [{traduzido.original}]"[:1000]
        db.commit()
        raise traduzido from e
    finally:
        # So fecha o que esta funcao abriu. Fechar um provedor injetado tiraria
        # do teste (ou de um chamador futuro) o objeto que ele ainda usa.
        # `provedor` pode continuar None se a propria criacao falhou.
        if proprio and provedor is not None:
            uso = provedor.uso
            logger.info(
                "Guia %s lido com %s/%s (tokens: in=%s out=%s).",
                guia.id, provedor.nome, provedor.modelo, uso.entrada, uso.saida,
            )
            provedor.fechar()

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
    guia.leitura_json = json.dumps(_normalizar_leitura(leitura), ensure_ascii=False)
    db.commit()

    if leitura.get("e_guia_de_estilo") is False:
        # Nao e erro — o arquivo subiu e foi lido. Mas e o aviso mais util que
        # esta extracao produz: regra extraida de documento que nao e guia de
        # estilo tende a ser invencao, e quem aprova precisa saber disso ANTES
        # de percorrer a lista.
        logger.warning(
            "Guia %s: a IA NAO reconheceu o documento como guia de estilo. "
            "Confira o arquivo antes de aprovar as %d candidata(s).",
            guia.id, len(candidatas),
        )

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
