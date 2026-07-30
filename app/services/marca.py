"""
services/marca.py
=================

Verificacao ESTATICA de paleta de marca (RF-050 / P6.5).

O que isto faz
--------------
Procura, no fonte do pacote, cores que o cliente proibiu — sem renderizar
nada, sem navegador e sem chamar IA. Custo zero por execucao.

Por que existe, se o RF-046 ja previa cor
-----------------------------------------
O RF-046 (guia visual por cliente) depende do P3 inteiro: renderizar o curso
em navegador headless e analisar as capturas com modelo de visao. Isso e
esforco G e custo de IA por imagem. **Cor proibida e o caso mais facil de toda
a familia visual**, e o P3 e caro demais para ele: `#RRGGBB`, `rgb()` e
`<a:srgbClr val="...">` sao procuraveis no proprio arquivo (v1.7 §1.2).

O que este caminho NAO pega — e precisa estar escrito no relatorio
------------------------------------------------------------------
    - cor dentro de imagem raster (o banner PNG com o vermelho errado);
    - cor calculada em JavaScript em tempo de execucao;
    - cor vinda de biblioteca de terceiros que nao e da marca;
    - a APARENCIA final (contraste, sobreposicao, o que o olho ve).

Para esses continua valendo o RF-046/P3. Por isso todo apontamento gerado aqui
declara a cobertura como parcial: "nenhuma cor proibida encontrada" nao pode
ser lido como "a identidade visual esta correta".

Escopo e aplicacao automatica
-----------------------------
Os apontamentos saem com escopo **Visual**, que o `Apontamento.auto_aplicavel`
ja bloqueia (v1.2 §5: revisao visual nunca gera ajuste automatico). Trocar uma
cor no CSS e alterar codigo de layout, e nao ha como garantir que a cor
substituta caiba no desenho — a decisao e humana.
"""

from __future__ import annotations

import json
import logging
import os
import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import PaletaMarca

logger = logging.getLogger(__name__)

# Extensoes onde faz sentido procurar cor declarada em texto. Binario (imagem,
# fonte, video) fica de fora: a cor la dentro e justamente o que este caminho
# NAO alcanca.
EXTENSOES_VARRIDAS: tuple[str, ...] = (
    ".html", ".htm", ".css", ".js", ".json", ".xml", ".svg",
)

# Limite por arquivo. Bundle minificado de 5 MB tem milhares de cores de
# biblioteca; varrer inteiro custa tempo e produz ruido, nao achado.
_MAX_BYTES_ARQUIVO = 2 * 1024 * 1024

# `#RGB` ou `#RRGGBB`, com fronteira a esquerda para nao casar dentro de hash.
_RE_HEX = re.compile(r"(?<![\w#])#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b")
# `rgb(12, 34, 56)` e `rgba(12, 34, 56, .5)` — o alfa nao entra na comparacao.
_RE_RGB = re.compile(
    r"\brgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,[^)]*)?\)"
)
# OOXML (PPTX/DOCX): `<a:srgbClr val="RRGGBB"/>` e `w:color w:val="RRGGBB"`.
_RE_OOXML = re.compile(r'val="([0-9a-fA-F]{6})"')


def normalizar_cor(valor: str) -> str | None:
    """
    Reduz qualquer forma de escrever uma cor a `#rrggbb` minusculo.

    `#FFF`, `#ffffff`, `rgb(255,255,255)` e `FFFFFF` sao a MESMA cor. Comparar
    sem normalizar deixaria passar a cor proibida escrita de outro jeito — que
    e a forma mais provavel de ela aparecer, ja que cada ferramenta de autoria
    escreve de um jeito.
    """
    if not valor:
        return None
    v = valor.strip().lower()

    achado = _RE_RGB.fullmatch(v)
    if achado:
        canais = [int(g) for g in achado.groups()]
        if any(c > 255 for c in canais):
            return None
        return "#" + "".join(f"{c:02x}" for c in canais)

    v = v.lstrip("#")
    if len(v) == 3 and all(c in "0123456789abcdef" for c in v):
        return "#" + "".join(c * 2 for c in v)
    if len(v) == 6 and all(c in "0123456789abcdef" for c in v):
        return "#" + v
    return None


def cores_no_texto(conteudo: str) -> dict[str, list[str]]:
    """
    Cores encontradas, mapeadas de `#rrggbb` para as formas literais achadas.

    Guardar a forma literal importa para o relatorio: dizer "encontrado
    `#F00`" e util para achar no arquivo; dizer "#ff0000" mandaria o revisor
    procurar um texto que nao existe la.
    """
    achados: dict[str, list[str]] = {}

    def registrar(literal: str) -> None:
        cor = normalizar_cor(literal)
        if cor is None:
            return
        formas = achados.setdefault(cor, [])
        if literal not in formas:
            formas.append(literal)

    for m in _RE_HEX.finditer(conteudo):
        registrar(m.group(0))
    for m in _RE_RGB.finditer(conteudo):
        registrar(m.group(0))
    for m in _RE_OOXML.finditer(conteudo):
        registrar("#" + m.group(1))
    return achados


def paleta_vigente(
    db: Session, projeto_id: int | None, cliente_id: int | None
) -> dict:
    """
    Paleta que vale para o par cliente/projeto, resolvida CAMPO A CAMPO.

    Precedencia projeto -> cliente -> casa, igual ao RF-014, com a mesma
    semantica dos criterios de qualidade (P1.6 fatia 4): o nivel mais
    especifico sobrepoe apenas a lista que ele preencheu.

    Por que sobrepor em vez de UNIR as listas: unindo, uma cor proibida pelo
    cliente seria impossivel de liberar num projeto especifico — e "nao
    consigo desligar isso" e exatamente o problema que a marca de
    nao-negociavel (RF-051) existe para resolver de forma deliberada, nao um
    efeito colateral de acumulo silencioso.
    """
    registros = db.execute(
        select(PaletaMarca).where(
            PaletaMarca.is_active.is_(True),
            or_(
                PaletaMarca.cliente_id.is_(None),
                PaletaMarca.cliente_id == cliente_id,
            ),
            or_(
                PaletaMarca.projeto_id.is_(None),
                PaletaMarca.projeto_id == projeto_id,
            ),
        )
    ).scalars().all()
    if not registros:
        return {}

    def nivel(p: PaletaMarca) -> int:
        if p.projeto_id is not None:
            return 2
        return 1 if p.cliente_id is not None else 0

    resultado: dict = {}
    for reg in sorted(registros, key=nivel):
        for campo in ("cores_proibidas", "cores_permitidas"):
            bruto = getattr(reg, campo)
            if not bruto:
                continue
            try:
                lista = json.loads(bruto)
            except json.JSONDecodeError:
                logger.warning(
                    "Paleta %s tem '%s' com JSON invalido; campo ignorado.",
                    reg.id, campo,
                )
                continue
            if lista:
                # Normaliza E deduplica: `#FF0000` e `#f00` gravados na mesma
                # lista sao a mesma cor, e apontar duas vezes a mesma proibicao
                # so faria o relatorio parecer pior do que o pacote e.
                normalizadas: list[str] = []
                for bruto_cor in lista:
                    cor = normalizar_cor(bruto_cor)
                    if cor and cor not in normalizadas:
                        normalizadas.append(cor)
                if normalizadas:
                    resultado[campo] = normalizadas
    return resultado


def verificar_pacote(pasta_raiz: str, paleta: dict) -> list[dict]:
    """
    Varre o pacote extraido e devolve apontamentos de cor proibida.

    Devolve dicionarios no mesmo formato que a IA produz, para reaproveitar a
    persistencia existente sem um segundo caminho de gravacao.

    Sem paleta configurada, devolve lista vazia sem abrir arquivo nenhum — a
    verificacao so custa alguma coisa para quem a configurou.
    """
    proibidas = set(paleta.get("cores_proibidas") or [])
    permitidas = set(paleta.get("cores_permitidas") or [])
    if not proibidas and not permitidas:
        return []

    apontamentos: list[dict] = []
    vistos: set[tuple[str, str]] = set()

    for pasta, _dirs, arquivos in os.walk(pasta_raiz):
        for nome in arquivos:
            if not nome.lower().endswith(EXTENSOES_VARRIDAS):
                continue
            caminho = os.path.join(pasta, nome)
            try:
                if os.path.getsize(caminho) > _MAX_BYTES_ARQUIVO:
                    continue
                with open(caminho, "r", encoding="utf-8", errors="replace") as fh:
                    conteudo = fh.read()
            except OSError:
                # Arquivo ilegivel nao derruba a revisao: a verificacao de cor
                # e um extra, nao o pipeline principal.
                continue

            relativo = os.path.relpath(caminho, pasta_raiz).replace("\\", "/")
            for cor, formas in cores_no_texto(conteudo).items():
                if proibidas:
                    if cor not in proibidas:
                        continue
                    motivo = "esta na lista de cores PROIBIDAS do cliente"
                else:
                    if cor in permitidas:
                        continue
                    motivo = "nao esta na paleta PERMITIDA do cliente"

                chave = (relativo, cor)
                if chave in vistos:
                    continue
                vistos.add(chave)

                apontamentos.append({
                    "arquivo": relativo,
                    "trecho_original": formas[0],
                    "sugestao": "",
                    "justificativa": (
                        f"A cor {cor} {motivo}. Encontrada como "
                        f"{', '.join(formas[:3])}. Verificacao ESTATICA do "
                        "fonte: nao cobre cor dentro de imagem, cor calculada "
                        "em JavaScript nem a aparencia final da tela."
                    ),
                    "categoria": "Regra do Cliente",
                    "severidade": "Media",
                    "objetivo": False,
                    "regra_origem": f"paleta de marca: {cor}",
                    "escopo": "Visual",
                })

    logger.info(
        "Verificacao estatica de paleta: %d apontamento(s) "
        "(%d cor(es) proibida(s), %d permitida(s) configurada(s)).",
        len(apontamentos), len(proibidas), len(permitidas),
    )
    return apontamentos
