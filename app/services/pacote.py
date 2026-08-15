"""
services/pacote.py
==================

Geracao do pacote SCORM revisado (RF-035).

O fluxo
-------
    1. extrai o .zip ORIGINAL numa pasta de trabalho (o original nunca e tocado)
    2. agrupa os ajustes aprovados por arquivo
    3. aplica os ajustes de cada arquivo, de tras para frente
    4. VALIDA o arquivo resultante antes de gravar
    5. remonta o .zip
    6. VALIDA o .zip remontado
    7. so entao o pacote e considerado disponivel

Regra que atravessa tudo: na duvida, nao escreve. Um SCORM corrompido e pior
do que um ajuste nao aplicado — o revisor consegue corrigir a mao o que o
sistema recusou, mas nao consegue confiar num curso que quebrou em silencio no
LMS do cliente.

Cada recusa e registrada em `AjusteAplicado` com o motivo, e o resumo volta
para a tela. O revisor aprovou 40 e o sistema aplicou 37: ele precisa saber
quais 3 ficaram de fora, e por que, ANTES de publicar.
"""

import json
import logging
import os
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from typing import Optional

from bs4 import BeautifulSoup

from app.db.models import AjusteAplicado, Apontamento, RevisaoSCORM
from app.services import ancoragem
from app.services.ancoragem import ErroAplicacao
# Ate 2026-08-15 estes dois nomes eram importados DE DENTRO das funcoes que os
# usam, e o comentario de la dizia o motivo: `tasks.py` importa este modulo, e
# um import no topo fecharia o ciclo. A extracao do `.srt` (ARQ-1, Etapa 13)
# desfez o ciclo — `extracao/srt.py` nao importa `pacote.py` —, entao o import
# volta para o topo, que e onde se enxerga a dependencia.
from app.services.extracao.srt import NOME_INTERNO as _NOME_SRT_INTERNO
from app.services.extracao.srt import RE_TEMPO as _RE_SRT_TEMPO
from app.services.extracao.srt import ler_texto as _ler_texto_srt

logger = logging.getLogger(__name__)

# Nome do manifesto SCORM. Sua presenca e o que faz o LMS reconhecer o pacote:
# um .zip sem ele nao e um SCORM, e por isso a ausencia aborta a geracao.
MANIFESTO = "imsmanifest.xml"

# Arquivo-assinatura de PPTX/DOCX (P5.1/P5.2) — mesmo papel do MANIFESTO
# acima, so que para os outros dois formatos que `_validar_e_extrair_pacote`
# (worker) reconhece. Usados so na validacao final do .zip remontado.
_ASSINATURA_PPTX = "ppt/presentation.xml"
_ASSINATURA_DOCX = "word/document.xml"

# Extensoes tratadas como HTML na leitura (deteccao de encoding pelo <meta>).
_EXT_HTML = (".html", ".htm", ".xhtml")

# Mesmo padrao de `ppt/slides/slideN.xml` usado na extracao (worker); um run
# de texto OOXML corrompido pelos ajustes precisa ser pego pela validacao.
_RE_SLIDE_PPTX = re.compile(r"^ppt/slides/slide\d+\.xml$", re.I)


class ErroPacote(Exception):
    """A geracao do pacote falhou por inteiro — nada e entregue."""


# ---------------------------------------------------------------------------
# Leitura e escrita preservando os bytes
# ---------------------------------------------------------------------------
def _ler_arquivo(caminho_abs: str, e_html: bool) -> tuple[str, str]:
    """
    Le o arquivo como texto e devolve (conteudo, encoding).

    Levanta ErroPacote quando o texto lido NAO reproduz os bytes originais.
    Isso acontece com bytes invalidos para o encoding declarado: a leitura
    tolerante os transformaria em U+FFFD, e gravar de volta gravaria o caractere
    de substituicao no lugar do byte original — corrompendo o arquivo em pontos
    que ninguem pediu para mexer.
    """
    with open(caminho_abs, "rb") as f:
        bruto = f.read()

    if e_html:
        # Mesma deteccao usada na extracao, para que as posicoes das ancoras
        # correspondam ao texto lido aqui.
        from app.worker.tasks import _ler_texto_html

        conteudo, _ = _ler_texto_html(caminho_abs)
        soup = BeautifulSoup(bruto, "html.parser")
        encoding = soup.original_encoding or "utf-8"
    elif caminho_abs.lower().endswith(".srt"):
        # Mesma funcao que o extrator usou (Fase 1): uma legenda em latin-1
        # lida como utf-8 tolerante viraria U+FFFD e seria recusada logo
        # abaixo, quando na verdade o arquivo e perfeitamente valido.
        conteudo, encoding = _ler_texto_srt(caminho_abs)
    else:
        encoding = "utf-8"
        conteudo = bruto.decode(encoding, errors="replace")

    try:
        if conteudo.encode(encoding) != bruto:
            raise ErroPacote(
                "o texto lido nao reproduz os bytes originais "
                f"(encoding {encoding}); arquivo nao sera alterado"
            )
    except UnicodeEncodeError as e:
        raise ErroPacote(f"nao foi possivel reproduzir os bytes originais: {e}") from e

    return conteudo, encoding


# ---------------------------------------------------------------------------
# Validacao por tipo de arquivo
# ---------------------------------------------------------------------------
def _validar_json(conteudo: str) -> None:
    try:
        json.loads(conteudo)
    except json.JSONDecodeError as e:
        raise ErroPacote(f"JSON ficou invalido apos os ajustes: {e}") from e


def _validar_html(antes: str, depois: str) -> None:
    """
    Confere que a ESTRUTURA do HTML nao mudou — apenas o texto.

    O BeautifulSoup aceita praticamente qualquer entrada, entao "reparseia sem
    erro" nao prova nada. O que prova e a contagem de tags: os ajustes so
    mexem em texto e em valor de atributo, logo o numero e a sequencia de tags
    tem de ser identicos. Se mudaram, algo escapou do intervalo ancorado e
    reescreveu marcacao.
    """
    def assinatura(html: str) -> list[str]:
        return [t.name for t in BeautifulSoup(html, "html.parser").find_all(True)]

    ant, dep = assinatura(antes), assinatura(depois)
    if ant != dep:
        raise ErroPacote(
            f"a estrutura do HTML mudou apos os ajustes "
            f"({len(ant)} tags antes, {len(dep)} depois)"
        )


def _validar_ooxml(depois: str) -> None:
    """
    Confere que o run de texto OOXML (PPTX/DOCX) ainda e XML bem-formado.

    Mais estrito do que a contagem de tags do HTML (`_validar_html`): o
    `ElementTree` recusa QUALQUER XML malformado, entao um `&`/`<` cru que
    escapou do intervalo ancorado e escapou da codificacao ja quebra aqui —
    nao precisa comparar "antes" com "depois" tag a tag.
    """
    try:
        ET.fromstring(depois)
    except ET.ParseError as e:
        raise ErroPacote(f"XML do PPTX/DOCX ficou invalido apos os ajustes: {e}") from e


def _e_texto_ooxml(caminho_rel: str) -> bool:
    """`ppt/slides/slideN.xml` (PPTX) ou `word/document.xml` (DOCX)."""
    baixo = caminho_rel.lower()
    return baixo == _ASSINATURA_DOCX or bool(_RE_SLIDE_PPTX.match(baixo))


def _validar_srt(antes: str, depois: str) -> None:
    """
    Confere que a legenda continua sincronizada com o video.

    O que precisa ser identico apos os ajustes e a ESTRUTURA temporal: mesma
    quantidade de blocos e exatamente as mesmas linhas de tempo, na mesma
    ordem. Se qualquer uma mudou, um ajuste escapou do intervalo da fala e
    atingiu o tempo — e uma legenda dessincronizada e pior do que uma legenda
    com erro de portugues, porque estraga o video inteiro a partir dali.

    Note que o TEXTO das falas nao e comparado: mudar as falas e exatamente o
    que se pediu.
    """
    tempos_antes = _RE_SRT_TEMPO.findall(antes)
    tempos_depois = _RE_SRT_TEMPO.findall(depois)
    if tempos_antes != tempos_depois:
        raise ErroPacote(
            f"as linhas de tempo da legenda mudaram apos os ajustes "
            f"({len(tempos_antes)} antes, {len(tempos_depois)} depois); "
            "a legenda ficaria fora de sincronia com o video"
        )


def _validar_arquivo(caminho_rel: str, antes: str, depois: str) -> None:
    """Valida o resultado conforme o tipo. Levanta ErroPacote se algo quebrou."""
    baixo = caminho_rel.lower()
    if baixo.endswith(".json"):
        _validar_json(depois)
    elif baixo.endswith(_EXT_HTML):
        _validar_html(antes, depois)
    elif baixo.endswith(".srt"):
        _validar_srt(antes, depois)
    elif _e_texto_ooxml(baixo):
        _validar_ooxml(depois)
    # .js nao tem validador: nao ha parser de JavaScript aqui. A seguranca vem
    # de outro lugar — o intervalo ancorado e conferido byte a byte antes da
    # troca, o texto novo e escapado por `ancoragem.codificar`, e apenas
    # `js:config` (arquivo de CONTEUDO) e liberado. Strings de arquivo de
    # codigo e chaves de objeto seguem bloqueadas em `auto_aplicavel`.


# ---------------------------------------------------------------------------
# Aplicacao dos ajustes
# ---------------------------------------------------------------------------
def _aplicar_em_arquivo(
    pasta: str, caminho_rel: str, itens: list[tuple[dict, Apontamento]]
) -> tuple[list[Apontamento], list[tuple[Apontamento, str]]]:
    """
    Aplica todos os ajustes de UM arquivo.

    Returns:
        (aplicados, recusados) — `recusados` traz o motivo por apontamento.

    Ou o arquivo e gravado com TODOS os ajustes que passaram, ou nao e gravado.
    Nao existe estado intermediario em disco: a escrita e a ultima acao, depois
    da validacao.
    """
    absoluto = os.path.join(pasta, caminho_rel.replace("/", os.sep))
    if not os.path.isfile(absoluto):
        return [], [(ap, f"arquivo '{caminho_rel}' nao existe no pacote") for _, ap in itens]

    e_html = caminho_rel.lower().endswith(_EXT_HTML)
    try:
        original, encoding = _ler_arquivo(absoluto, e_html)
    except ErroPacote as e:
        return [], [(ap, str(e)) for _, ap in itens]

    conteudo = original
    aplicados: list[Apontamento] = []

    # Conflitos primeiro: dois ajustes aprovados sobre o mesmo trecho sao
    # incompativeis entre si, e detecta-los AQUI permite explicar a causa. Sem
    # isso o revisor receberia "Conteudo divergente em 118:198", que e
    # tecnicamente correto e praticamente inutil.
    itens, conflitantes = ancoragem.separar_sobrepostos(itens)
    recusados: list[tuple[Apontamento, str]] = list(conflitantes)

    # De tras para frente: cada troca muda o tamanho do arquivo e deslocaria as
    # posicoes seguintes. Ver `ancoragem.ordenar_para_aplicacao`.
    for ancora, ap in ancoragem.ordenar_para_aplicacao(itens):
        try:
            conteudo = ancoragem.aplicar_em_conteudo(
                conteudo, ancora, ap.trecho_original, ap.sugestao
            )
            aplicados.append(ap)
        except ErroAplicacao as e:
            recusados.append((ap, str(e)))

    if not aplicados:
        return [], recusados

    try:
        _validar_arquivo(caminho_rel, original, conteudo)
    except ErroPacote as e:
        # A validacao reprovou o arquivo INTEIRO: nenhum dos ajustes dele entra.
        # Descartar todos e o comportamento certo — nao sabemos qual deles
        # quebrou a estrutura, e gravar "os outros" seria apostar.
        logger.warning("Ajustes de '%s' descartados: %s", caminho_rel, e)
        return [], recusados + [
            (ap, f"validacao do arquivo reprovou: {e}") for ap in aplicados
        ]

    with open(absoluto, "w", encoding=encoding, newline="") as f:
        f.write(conteudo)

    return aplicados, recusados


# ---------------------------------------------------------------------------
# Remontagem e validacao do .zip
# ---------------------------------------------------------------------------
def _remontar_zip(pasta: str, destino: str) -> None:
    """
    Compacta a pasta de trabalho num .zip novo.

    Sempre ZIP, mesmo quando a entrada era TAR: um pacote com extensao .zip que
    na verdade e TAR ja causou recusa em pacote real, e o LMS espera ZIP.
    """
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zf:
        for raiz, _, arquivos in os.walk(pasta):
            for nome in arquivos:
                completo = os.path.join(raiz, nome)
                # Caminho DENTRO do zip, sempre com barra normal: o separador
                # do Windows quebraria a leitura do pacote em outros sistemas.
                interno = os.path.relpath(completo, pasta).replace(os.sep, "/")
                zf.write(completo, interno)


def _entregar_srt(pasta: str, destino: str) -> None:
    """
    Copia a legenda ajustada da pasta de trabalho para o destino final.

    Faz o papel que `_remontar_zip` + `_validar_zip` fazem para os formatos de
    container, e pela mesma razao: e a ULTIMA barreira antes de o arquivo ser
    oferecido para download. Aqui a conferencia e reler o resultado e exigir
    que ele ainda tenha linha de tempo — um arquivo vazio ou truncado por
    falha de escrita nao pode ser entregue como legenda revisada.
    """
    origem = os.path.join(pasta, _NOME_SRT_INTERNO)
    if not os.path.isfile(origem):
        raise ErroPacote("a legenda ajustada nao foi encontrada na pasta de trabalho")

    shutil.copyfile(origem, destino)

    if os.path.getsize(destino) == 0:
        raise ErroPacote("a legenda gerada esta vazia")
    with open(destino, "rb") as f:
        amostra = f.read(8192).decode("utf-8", errors="replace")
    if not _RE_SRT_TEMPO.search(amostra):
        raise ErroPacote(
            "a legenda gerada nao tem linha de tempo reconhecivel — "
            "o arquivo nao sera oferecido para download"
        )


def _validar_zip(caminho: str, formato: str = "zip") -> None:
    """
    Reabre o pacote gerado e confere que ele e utilizavel.

    Esta e a ultima barreira antes de o arquivo ser oferecido para download.
    `formato` vem do mesmo detector do worker ('zip'/'tar' = SCORM, 'pptx',
    'docx' — P5.1/P5.2): cada um tem seu proprio arquivo-assinatura, e exigir
    `imsmanifest.xml` num PPTX/DOCX reprovaria todo pacote desses formatos.
    """
    if not os.path.isfile(caminho) or os.path.getsize(caminho) == 0:
        raise ErroPacote("o pacote gerado esta vazio")

    assinatura = {
        "pptx": _ASSINATURA_PPTX,
        "docx": _ASSINATURA_DOCX,
    }.get(formato)

    # Curso publicado para web (Fase 2): nao ha arquivo-assinatura a exigir.
    # Ele nao e SCORM (nao tem manifesto) nem OOXML, e cobrar `imsmanifest.xml`
    # aqui reprovaria um pacote que o sistema acabou de aceitar na entrada.
    exigir_assinatura = formato != "html"

    try:
        with zipfile.ZipFile(caminho) as zf:
            ruim = zf.testzip()
            if ruim is not None:
                raise ErroPacote(f"o pacote gerado esta corrompido em '{ruim}'")

            nomes = zf.namelist()
            if not exigir_assinatura:
                # A garantia que resta e a que importa aqui: o .zip abre e
                # nao esta corrompido (`testzip` acima) e tem conteudo.
                if not nomes:
                    raise ErroPacote("o pacote gerado nao tem nenhum arquivo")
                return
            if assinatura is None:
                # SCORM (comportamento original): o manifesto e localizado
                # pelo NOME do arquivo, nao pelo caminho completo — algumas
                # ferramentas de autoria geram o manifesto num nivel diferente
                # da raiz, e isso ja foi validado em pacote real.
                achado = next(
                    (n for n in nomes if os.path.basename(n).lower() == MANIFESTO),
                    None,
                )
                assinatura = MANIFESTO
            else:
                # PPTX/DOCX: caminho FIXO dentro do container OOXML — sempre
                # nesse lugar especifico, entao o caminho completo e o teste
                # certo (nao so o nome do arquivo).
                achado = next(
                    (n for n in nomes if n.lower() == assinatura.lower()), None
                )
            if achado is None:
                raise ErroPacote(f"o pacote gerado nao contem {assinatura}")

            # O arquivo-assinatura e XML e e o primeiro que o LMS/Office le.
            # Ilegivel torna o pacote inutil.
            try:
                ET.fromstring(zf.read(achado))
            except ET.ParseError as e:
                raise ErroPacote(f"{assinatura} ficou invalido: {e}") from e
    except zipfile.BadZipFile as e:
        raise ErroPacote(f"o pacote gerado nao abre como .zip: {e}") from e


# ---------------------------------------------------------------------------
# Orquestracao
# ---------------------------------------------------------------------------
def separar_aprovados(
    apontamentos: list[Apontamento],
) -> tuple[list[Apontamento], list[tuple[Apontamento, str]]]:
    """
    Separa os APROVADOS em "da para aplicar" e "nao da, pelo motivo X".

    A politica de "aprovar antes de aplicar" da v1.3 vive aqui: nada e escrito
    sem decisao explicita de uma pessoa (status ACEITO).

    Devolver tambem os NAO aplicaveis, com o motivo, e deliberado. Descarta-los
    em silencio produziria o pior resultado possivel para o revisor: ele aprova
    40 ajustes, recebe um pacote com 37 e nao tem como saber quais 3 faltaram
    nem por que — descobriria no LMS, ou nunca.
    """
    from app.db.models import StatusApontamento

    aceitos = [ap for ap in apontamentos if ap.status == StatusApontamento.ACEITO]
    aplicaveis = [ap for ap in aceitos if ap.auto_aplicavel]
    bloqueados = [
        (ap, ap.motivo_nao_aplicavel or "nao aplicavel automaticamente")
        for ap in aceitos
        if not ap.auto_aplicavel
    ]
    return aplicaveis, bloqueados


def gerar(
    db,
    revisao: RevisaoSCORM,
    pasta_trabalho: str,
    destino_zip: str,
    extrair,
) -> dict:
    """
    Gera o pacote revisado e devolve o resumo do que aconteceu.

    Args:
        pasta_trabalho: pasta vazia onde o pacote sera extraido e alterado.
        destino_zip: caminho do .zip a ser criado.
        extrair: funcao (zip_origem, pasta_destino) -> formato. Recebida de
            fora para reaproveitar as validacoes de seguranca do worker
            (zip-slip, bomba de descompactacao) sem duplicar aquele codigo
            nem criar dependencia circular.

    Raises:
        ErroPacote: nada utilizavel foi produzido. O caminho do pacote NAO e
            gravado na revisao nesse caso.
    """
    aplicaveis, bloqueados = separar_aprovados(list(revisao.apontamentos))
    total_aprovados = len(aplicaveis) + len(bloqueados)
    if not aplicaveis:
        raise ErroPacote(
            "Nenhum apontamento aprovado pode ser aplicado automaticamente. "
            "Aceite ao menos um ajuste objetivo de texto antes de gerar o pacote."
        )

    # `formato`: 'zip'/'tar' para SCORM, ou 'pptx'/'docx' (P5.1/P5.2) — decide
    # qual arquivo-assinatura `_validar_zip` exige no pacote remontado.
    formato = extrair(revisao.caminho_arquivo_temp, pasta_trabalho)

    # Agrupa por arquivo: cada arquivo e aberto, alterado e validado uma vez.
    por_arquivo: dict[str, list[tuple[dict, Apontamento]]] = {}
    ancora_ilegivel: list[tuple[Apontamento, str]] = []
    for ap in aplicaveis:
        ancora = ancoragem.desserializar(ap.ancora)
        if ancora is None:
            # `auto_aplicavel` ja garante que a coluna nao esta vazia; chegar
            # aqui significa conteudo corrompido, nao ausencia.
            ancora_ilegivel.append((ap, "ancora gravada esta ilegivel"))
            continue
        por_arquivo.setdefault(ap.arquivo, []).append((ancora, ap))

    aplicados: list[Apontamento] = []
    recusados: list[tuple[Apontamento, str]] = bloqueados + ancora_ilegivel

    for caminho_rel, itens in por_arquivo.items():
        feitos, falhos = _aplicar_em_arquivo(pasta_trabalho, caminho_rel, itens)
        aplicados.extend(feitos)
        recusados.extend(falhos)

    if not aplicados:
        motivos = "; ".join(sorted({m for _, m in recusados})[:3])
        raise ErroPacote(
            f"Nenhum ajuste pudera ser aplicado com seguranca. Motivos: {motivos}"
        )

    if formato == "srt":
        # Legenda solta (Fase 1): a entrega e o proprio .srt, nao um container.
        # Compacta-lo obrigaria quem recebe a descompactar para usar, e o
        # arquivo ja e o artefato final.
        _entregar_srt(pasta_trabalho, destino_zip)
    else:
        _remontar_zip(pasta_trabalho, destino_zip)
        # levanta ErroPacote e o download nao e oferecido
        _validar_zip(destino_zip, formato)

    # Idempotencia contra redelivery do Celery (task_acks_late=True): se o
    # worker morrer entre o commit final de aplicar_ajustes_task (que inclui
    # estas linhas) e o ACK da mensagem, a tarefa e reentregue e este metodo
    # roda de novo para a mesma revisao — sem isto, o segundo `add_all`
    # ACRESCENTARIA um segundo conjunto completo de AjusteAplicado em vez de
    # substituir o primeiro (auditoria tecnica, achado W.3, mesma classe do
    # W.1 corrigido em _persistir_apontamentos). Apagar antes de gravar e
    # seguro: uma linha pre-existente aqui so pode vir de uma tentativa
    # anterior que nunca chegou a confirmar (ACK) a tarefa.
    db.query(AjusteAplicado).filter(AjusteAplicado.revisao_id == revisao.id).delete(
        synchronize_session=False
    )

    # Trilha do que foi escrito (RF-043) — inclui as recusas, que sao o que o
    # revisor precisa ver para completar o trabalho a mao.
    db.add_all(
        [
            AjusteAplicado(
                revisao_id=revisao.id,
                apontamento_id=ap.id,
                arquivo=ap.arquivo,
                texto_antes=ap.trecho_original,
                texto_depois=ap.sugestao,
                aplicado=True,
            )
            for ap in aplicados
        ]
        + [
            AjusteAplicado(
                revisao_id=revisao.id,
                apontamento_id=ap.id,
                arquivo=ap.arquivo,
                texto_antes=ap.trecho_original,
                texto_depois=ap.sugestao,
                aplicado=False,
                motivo_recusa=motivo[:2000],
            )
            for ap, motivo in recusados
        ]
    )

    return {
        "aprovados": total_aprovados,
        "aplicados": len(aplicados),
        "recusados": len(recusados),
        "arquivos_alterados": len({ap.arquivo for ap in aplicados}),
        "tamanho_bytes": os.path.getsize(destino_zip),
        # Ate 10 motivos distintos: o suficiente para a tela explicar o que
        # sobrou sem virar um despejo de log.
        "motivos": sorted({m for _, m in recusados})[:10],
    }


def limpar_pacote(caminho: Optional[str]) -> None:
    """Remove um pacote revisado anterior, para nao acumular .zip orfao."""
    if caminho and os.path.isfile(caminho):
        try:
            os.remove(caminho)
        except OSError:
            logger.warning("Nao foi possivel remover o pacote antigo %s", caminho)


def limpar_pasta(caminho: str) -> None:
    """Remove a pasta de trabalho — conteudo de cliente nao fica em disco (RNF-006)."""
    shutil.rmtree(caminho, ignore_errors=True)
