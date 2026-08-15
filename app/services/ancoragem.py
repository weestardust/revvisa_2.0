"""
services/ancoragem.py
=====================

Ancoragem de apontamentos e aplicacao de ajustes no pacote (RF-035).

O problema
----------
Encontrar um erro e apontar "arquivo X, trecho Y" basta para o RELATORIO. Nao
basta para CORRIGIR: o mesmo texto pode aparecer 30 vezes no arquivo, e um
buscar-e-substituir cego trocaria a ocorrencia errada — ou todas.

A ancora resolve isso: e a informacao, gravada na extracao, que diz
exatamente ONDE aquele texto vive no arquivo.

Medicao que definiu o desenho (pacote real de 43 MB, 868 fragmentos):

    strings de JavaScript    803   92,5%   ancora por posicao bruta
    atributos HTML            52    6,0%   ancora por posicao bruta
    texto HTML                13    1,5%   ancora por posicao bruta

Por isso a estrategia principal e **substituicao de trecho bruto**: guardamos
o intervalo (inicio, fim) no texto do arquivo e trocamos apenas aquele
intervalo. Duas consequencias importantes:

    1. o resto do arquivo fica byte a byte identico — nada de reformatar um
       arquivo inteiro e produzir um diff ilegivel ou quebrar uma ferramenta
       que dependa do formato;
    2. antes de escrever, conferimos que o conteudo naquele intervalo AINDA e
       exatamente o trecho apontado. Se nao for, nao escrevemos.

Arquivos .json e JSON embutido em JavaScript nao tem posicao bruta facil de
obter, e usam ancora por CAMINHO na estrutura (`slides[3].texto`), com
reserializacao. O custo e reformatar aquele arquivo; a validacao por reparse
garante que ele continua valido.

Principio geral
---------------
Na duvida, NAO escreve. Um pacote corrompido e pior do que um ajuste nao
aplicado: o revisor consegue corrigir a mao o que o sistema recusou, mas nao
consegue confiar num curso que quebrou silenciosamente.
"""

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tipos de ancora
# ---------------------------------------------------------------------------
ANCORA_SPAN = "span"        # intervalo bruto no texto do arquivo
ANCORA_JSON = "json"        # caminho dentro de um arquivo .json
ANCORA_JSON_JS = "json_js"  # caminho dentro de um JSON embutido numa string JS

# Como codificar o texto de substituicao ao gravar no intervalo bruto.
COD_JS_DUPLA = "js2"     # dentro de "..."
COD_JS_SIMPLES = "js1"   # dentro de '...'
COD_ATRIBUTO = "attr"    # dentro de um atributo HTML delimitado por aspas duplas
COD_ATRIBUTO_SIMPLES = "attr1"  # idem, delimitado por aspas simples (achado V.1)
COD_TEXTO_HTML = "texto"  # no de texto de HTML
COD_TEXTO_SRT = "srt"     # bloco de fala de uma legenda .srt


# Linha vazia (ou so com espacos) entre duas quebras — o separador de blocos
# do .srt. Aceita CRLF porque legenda costuma vir de ferramenta Windows.
_RE_LINHA_EM_BRANCO = re.compile(r"\r?\n[ \t]*\r?\n")


class ErroAplicacao(Exception):
    """A ancora nao resolve ou o conteudo divergiu — o ajuste nao e aplicado."""


# ---------------------------------------------------------------------------
# Criacao das ancoras (chamada pelo extrator)
# ---------------------------------------------------------------------------
def ancora_span(inicio: int, fim: int, codificacao: str) -> dict:
    """Ancora por intervalo bruto no texto do arquivo."""
    return {"t": ANCORA_SPAN, "ini": inicio, "fim": fim, "cod": codificacao}


def ancora_json(caminho: str) -> dict:
    """Ancora por caminho dentro de um arquivo .json."""
    return {"t": ANCORA_JSON, "cam": caminho}


def ancora_json_em_js(inicio: int, fim: int, codificacao: str, caminho: str) -> dict:
    """
    Ancora por caminho dentro de um JSON que vive numa string JavaScript.

    Precisa das duas coisas: o intervalo da string no .js (para saber QUAL
    string reescrever) e o caminho dentro do JSON (para saber qual valor).
    """
    return {"t": ANCORA_JSON_JS, "ini": inicio, "fim": fim,
            "cod": codificacao, "cam": caminho}


def estreitar(
    ancora: Optional[dict], texto_fragmento: str, trecho: str
) -> Optional[dict]:
    """
    Restringe a ancora ao TRECHO apontado, quando ele e parte do fragmento.

    Existe porque a IA raramente aponta o fragmento inteiro: ela devolve a
    palavra errada ("Certifcação"), nao o paragrafo em que ela aparece. A
    ancora bruta cobre o paragrafo — escrever ali substituiria o paragrafo
    inteiro pela palavra corrigida.

    Devolve:
        - a propria ancora, quando o trecho E o fragmento inteiro;
        - uma ancora estreitada, quando o trecho aparece UMA vez no fragmento;
        - None, quando aparece mais de uma vez ou nenhuma.

    O caso de duas ocorrencias e recusado de proposito: nao ha como saber qual
    das duas a IA quis apontar, e escolher uma seria adivinhar.
    """
    if not ancora or not trecho:
        return None
    if texto_fragmento == trecho:
        return ancora
    if texto_fragmento.count(trecho) != 1:
        return None

    deslocamento = texto_fragmento.index(trecho)

    if ancora.get("t") == ANCORA_SPAN:
        # Intervalo bruto: basta deslocar o inicio e encurtar o fim.
        ini = ancora.get("ini")
        if not isinstance(ini, int):
            return None
        novo_ini = ini + deslocamento
        return ancora_span(novo_ini, novo_ini + len(trecho), ancora.get("cod", ""))

    if ancora.get("t") in (ANCORA_JSON, ANCORA_JSON_JS):
        # Caminho na estrutura: o caminho continua o mesmo, e o deslocamento
        # dentro do VALOR vai num campo proprio (`off`).
        estreita = dict(ancora)
        estreita["off"] = deslocamento
        estreita["len"] = len(trecho)
        return estreita

    return None


def serializar(ancora: Optional[dict]) -> Optional[str]:
    """Converte a ancora para o texto gravado na coluna `Apontamento.ancora`."""
    if not ancora:
        return None
    # separators compacto: a coluna guarda uma linha por apontamento e um
    # relatorio pode ter milhares.
    return json.dumps(ancora, separators=(",", ":"), ensure_ascii=False)


def desserializar(texto: Optional[str]) -> Optional[dict]:
    """Le a ancora gravada. Ancora ilegivel e tratada como ausente."""
    if not texto:
        return None
    try:
        valor = json.loads(texto)
        return valor if isinstance(valor, dict) else None
    except json.JSONDecodeError:
        # Tamanho e nao CONTEUDO (Etapa 12, 2026-08-15): a ancora e derivada do
        # material do cliente, e log nao e lugar de conteudo. O que se perde e
        # pouco — quem investiga tem o `revisao=` na propria linha e o texto
        # completo no banco.
        logger.warning("Ancora ilegivel descartada (%d chars).", len(texto or ""))
        return None


# ---------------------------------------------------------------------------
# Codificacao do texto de substituicao
# ---------------------------------------------------------------------------
# Caracteres que, escritos crus, mudariam a ESTRUTURA do arquivo em vez do
# conteudo: fechariam uma string JavaScript, um atributo HTML ou abririam uma
# tag. Cada codificacao neutraliza os seus.
_ESCAPES_JS = {"\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def codificar(texto: str, codificacao: str) -> str:
    """
    Prepara o texto para ser gravado dentro do intervalo ancorado.

    Raises:
        ErroAplicacao: codificacao desconhecida — melhor recusar do que
                       gravar texto cru num contexto que exige escape.
    """
    if codificacao in (COD_JS_DUPLA, COD_JS_SIMPLES):
        saida = texto
        for bruto, escapado in _ESCAPES_JS.items():
            saida = saida.replace(bruto, escapado)
        aspa = '"' if codificacao == COD_JS_DUPLA else "'"
        return saida.replace(aspa, "\\" + aspa)

    if codificacao == COD_ATRIBUTO:
        # O intervalo fica DENTRO das aspas DUPLAS do atributo: escapar a
        # aspa dupla e o & (para nao criar entidade acidental) basta.
        return texto.replace("&", "&amp;").replace('"', "&quot;")

    if codificacao == COD_ATRIBUTO_SIMPLES:
        # Mesma logica do caso acima, mas o atributo original usa aspas
        # SIMPLES (ex.: alt='...'). Escapar a aspa dupla aqui nao protegeria
        # nada — e um apostrofo cru (comum em portugues: "d'agua") fecharia
        # o atributo prematuramente e corromperia a tag (auditoria tecnica,
        # achado V.1). A entidade `&#39;` e a forma HTML de aspa simples;
        # `&apos;` nao e valida em HTML4/text-html, so em XHTML.
        return texto.replace("&", "&amp;").replace("'", "&#39;")

    if codificacao == COD_TEXTO_HTML:
        # `<` e `&` sao os unicos que mudam a estrutura num no de texto.
        return texto.replace("&", "&amp;").replace("<", "&lt;")

    if codificacao == COD_TEXTO_SRT:
        # SRT nao tem escape nenhum: o texto e literal, e por isso nada a
        # codificar. O que existe sao duas sequencias que mudam a ESTRUTURA
        # do arquivo, e ambas sao recusadas em vez de "consertadas":
        #
        #   linha em branco -> encerra o bloco de legenda. Gravar uma aqui
        #       parte uma legenda em duas, e da segunda metade em diante todo
        #       o arquivo passa a ser lido com a numeracao trocada.
        #   `-->`           -> e a marca de uma linha de tempo. Uma fala que
        #       contenha isso pode ser lida como cabecalho por parte dos
        #       reprodutores.
        #
        # Escapar nao e opcao (nao ha escape no formato) e remover alteraria
        # o texto que a pessoa aprovou. Recusar deixa o ajuste para a mao,
        # que e o padrao da casa quando a alternativa e corromper silenciosamente.
        if _RE_LINHA_EM_BRANCO.search(texto):
            raise ErroAplicacao(
                "o texto novo contem linha em branco, que encerraria o bloco "
                "da legenda e desalinharia o restante do arquivo .srt"
            )
        if "-->" in texto:
            raise ErroAplicacao(
                "o texto novo contem '-->', que um reprodutor pode ler como "
                "linha de tempo da legenda"
            )
        return texto

    raise ErroAplicacao(f"Codificacao desconhecida: {codificacao!r}")


# ---------------------------------------------------------------------------
# Regras de recusa
# ---------------------------------------------------------------------------
# Um trecho que JA contem barra invertida veio escapado no arquivo de origem
# (ex.: "Você"). Reescrever exigiria interpretar e reproduzir o esquema de
# escape original, e um erro ai corrompe o texto de forma silenciosa. Recusar
# custa um ajuste manual; errar custa a confianca no pacote.
def _tem_escape_ambiguo(trecho: str) -> bool:
    return "\\" in trecho


def _substituir_no_valor(
    valor: str, ancora: dict, trecho_original: str, sugestao: str, onde: str
) -> str:
    """
    Troca o trecho dentro de um valor de texto vindo de estrutura JSON.

    Trata os dois casos com a mesma verificacao byte a byte:

        sem `off` -> o valor INTEIRO e o trecho apontado;
        com `off` -> o trecho e uma parte do valor, no deslocamento gravado
                     (ver `estreitar`), e o resto do valor e preservado.

    Raises:
        ErroAplicacao: o conteudo naquele ponto nao e mais o esperado.
    """
    deslocamento = ancora.get("off")

    if deslocamento is None:
        # `.strip()` porque o extrator guarda o texto sem espacos nas pontas.
        if valor.strip() != trecho_original:
            raise ErroAplicacao(
                f"Conteudo divergente em {onde}: esperado "
                f"{trecho_original[:40]!r}, encontrado {valor.strip()[:40]!r}"
            )
        # Preserva os espacos das pontas que o extrator descartou: em alguns
        # players eles alteram o espacamento renderizado.
        prefixo = valor[: len(valor) - len(valor.lstrip())]
        sufixo = valor[len(valor.rstrip()):]
        return prefixo + sugestao + sufixo

    if not isinstance(deslocamento, int):
        raise ErroAplicacao(f"Deslocamento invalido na ancora de {onde}.")

    # O deslocamento foi calculado sobre o texto JA sem espacos nas pontas.
    inicio_util = len(valor) - len(valor.lstrip())
    ini = inicio_util + deslocamento
    fim = ini + ancora.get("len", len(trecho_original))
    if fim > len(valor):
        raise ErroAplicacao(f"Deslocamento fora do valor em {onde}.")

    atual = valor[ini:fim]
    if atual != trecho_original:
        raise ErroAplicacao(
            f"Conteudo divergente em {onde} (deslocamento {deslocamento}): "
            f"esperado {trecho_original[:40]!r}, encontrado {atual[:40]!r}"
        )
    return valor[:ini] + sugestao + valor[fim:]


def _navegar(dado: Any, caminho: str) -> tuple[Any, Any]:
    """
    Percorre o caminho e devolve (recipiente, chave_final).

    Aceita a notacao produzida pelo extrator: `slides[3].children[0].texto`.

    Raises:
        ErroAplicacao: caminho que nao existe mais na estrutura.
    """
    partes: list[Any] = []
    for pedaco in caminho.split("."):
        m = re.match(r"^([^\[\]]*)((?:\[\d+\])*)$", pedaco)
        if not m:
            raise ErroAplicacao(f"Caminho JSON malformado: {caminho!r}")
        nome, indices = m.group(1), m.group(2)
        if nome:
            partes.append(nome)
        for i in re.findall(r"\[(\d+)\]", indices):
            partes.append(int(i))

    if not partes:
        raise ErroAplicacao(f"Caminho JSON vazio: {caminho!r}")

    atual = dado
    for parte in partes[:-1]:
        try:
            atual = atual[parte]
        except (KeyError, IndexError, TypeError) as e:
            raise ErroAplicacao(
                f"Caminho JSON nao resolve em '{parte}': {caminho!r}"
            ) from e
    return atual, partes[-1]


# ---------------------------------------------------------------------------
# Aplicacao
# ---------------------------------------------------------------------------
def aplicar_em_conteudo(
    conteudo: str, ancora: dict, trecho_original: str, sugestao: str
) -> str:
    """
    Devolve o conteudo do arquivo com UM ajuste aplicado.

    Nao grava em disco e nao muta a entrada: o chamador acumula os ajustes e
    decide se o resultado pode ser gravado.

    Raises:
        ErroAplicacao: qualquer divergencia entre o que a ancora aponta e o
                       que o arquivo contem. Nunca escreve "na duvida".
    """
    tipo = ancora.get("t")

    if tipo == ANCORA_SPAN:
        return _aplicar_span(conteudo, ancora, trecho_original, sugestao)
    if tipo == ANCORA_JSON:
        return _aplicar_json(conteudo, ancora, trecho_original, sugestao)
    if tipo == ANCORA_JSON_JS:
        return _aplicar_json_em_js(conteudo, ancora, trecho_original, sugestao)

    raise ErroAplicacao(f"Tipo de ancora desconhecido: {tipo!r}")


def _aplicar_span(
    conteudo: str, ancora: dict, trecho_original: str, sugestao: str
) -> str:
    """Troca o intervalo bruto, depois de conferir que ele nao mudou."""
    ini, fim = ancora.get("ini"), ancora.get("fim")
    if not isinstance(ini, int) or not isinstance(fim, int):
        raise ErroAplicacao("Ancora de intervalo sem posicoes validas.")
    if not (0 <= ini <= fim <= len(conteudo)):
        raise ErroAplicacao(
            f"Intervalo {ini}:{fim} fora do arquivo (tamanho {len(conteudo)})."
        )

    atual = conteudo[ini:fim]
    if atual != trecho_original:
        # A verificacao que impede o dano. Acontece quando o arquivo mudou
        # entre a revisao e a aplicacao, ou quando dois ajustes do mesmo
        # arquivo deslocaram as posicoes um do outro.
        raise ErroAplicacao(
            f"Conteudo divergente em {ini}:{fim}: "
            f"esperado {trecho_original[:40]!r}, encontrado {atual[:40]!r}"
        )

    if _tem_escape_ambiguo(trecho_original):
        raise ErroAplicacao(
            "Trecho contem barra invertida (escape) — reescrita recusada."
        )

    novo = codificar(sugestao, ancora.get("cod", ""))
    return conteudo[:ini] + novo + conteudo[fim:]


def _aplicar_json(
    conteudo: str, ancora: dict, trecho_original: str, sugestao: str
) -> str:
    """Troca um valor de um arquivo .json navegando pelo caminho gravado."""
    try:
        dado = json.loads(conteudo)
    except json.JSONDecodeError as e:
        raise ErroAplicacao(f"Arquivo .json invalido antes do ajuste: {e}") from e

    recipiente, chave = _navegar(dado, ancora.get("cam", ""))
    try:
        atual = recipiente[chave]
    except (KeyError, IndexError, TypeError) as e:
        raise ErroAplicacao(f"Caminho JSON nao resolve: {ancora.get('cam')!r}") from e

    if not isinstance(atual, str):
        raise ErroAplicacao(
            f"Valor no caminho {ancora.get('cam')!r} nao e texto ({type(atual).__name__})."
        )

    recipiente[chave] = _substituir_no_valor(
        atual, ancora, trecho_original, sugestao, repr(ancora.get("cam"))
    )

    # ensure_ascii=False mantem os acentos legiveis em vez de virarem \uXXXX,
    # o que importa num curso em portugues. A ORDEM das chaves e preservada
    # porque o json.loads devolve dict, que preserva ordem de insercao.
    return json.dumps(dado, ensure_ascii=False, indent=2)


def _aplicar_json_em_js(
    conteudo: str, ancora: dict, trecho_original: str, sugestao: str
) -> str:
    """
    Troca um valor num JSON que vive dentro de uma string JavaScript.

    Padrao do Articulate Storyline: o slide inteiro chega como
    `window.globalProvideData('slide', '{"title":...}')`. O intervalo aponta a
    string; o caminho aponta o valor dentro dela.
    """
    ini, fim = ancora.get("ini"), ancora.get("fim")
    if not isinstance(ini, int) or not isinstance(fim, int):
        raise ErroAplicacao("Ancora de JSON em JS sem posicoes validas.")
    if not (0 <= ini <= fim <= len(conteudo)):
        raise ErroAplicacao(f"Intervalo {ini}:{fim} fora do arquivo.")

    bruto = conteudo[ini:fim]
    from app.worker.tasks import _desescapar_js  # import local: evita ciclo

    try:
        dado = json.loads(_desescapar_js(bruto))
    except json.JSONDecodeError as e:
        raise ErroAplicacao(f"JSON embutido invalido antes do ajuste: {e}") from e

    recipiente, chave = _navegar(dado, ancora.get("cam", ""))
    try:
        atual = recipiente[chave]
    except (KeyError, IndexError, TypeError) as e:
        raise ErroAplicacao(f"Caminho nao resolve: {ancora.get('cam')!r}") from e

    if not isinstance(atual, str):
        raise ErroAplicacao(
            f"Valor no caminho {ancora.get('cam')!r} nao e texto "
            f"({type(atual).__name__})."
        )

    recipiente[chave] = _substituir_no_valor(
        atual, ancora, trecho_original, sugestao, repr(ancora.get("cam"))
    )

    # Reserializa o JSON compacto (era uma string de uma linha) e reescapa para
    # voltar a caber dentro da string JavaScript.
    novo_json = json.dumps(dado, ensure_ascii=False, separators=(",", ":"))
    novo_bruto = codificar(novo_json, ancora.get("cod", COD_JS_SIMPLES))
    return conteudo[:ini] + novo_bruto + conteudo[fim:]


# ---------------------------------------------------------------------------
# Ordenacao dos ajustes de um mesmo arquivo
# ---------------------------------------------------------------------------
def separar_sobrepostos(
    itens: list[tuple[dict, Any]],
) -> tuple[list[tuple[dict, Any]], list[tuple[Any, str]]]:
    """
    Separa ajustes que disputam o MESMO pedaco de texto.

    Acontece de verdade e por bom motivo: a IA aponta "troque 'Proximo' por
    'Avancar'" e tambem "reescreva esta frase inteira", e o revisor aprova os
    dois. Sao instrucoes incompativeis — aplicar ambos escreveria um sobre o
    outro e o resultado dependeria da ordem.

    Antes desta funcao o sintoma chegava ao revisor como "Conteudo divergente
    em 118:198", que e verdade mas nao ajuda: parece defeito do sistema, quando
    e conflito entre duas decisoes dele proprio.

    Mantem o PRIMEIRO de cada conflito na ordem recebida e devolve os demais
    com a explicacao. Manter o primeiro, e nao o maior ou o menor, e uma escolha
    arbitraria assumida: qualquer criterio automatico estaria adivinhando qual
    correcao o revisor preferia.
    """
    posicionados: list[tuple[int, int, dict, Any]] = []
    outros: list[tuple[dict, Any]] = []
    for ancora, item in itens:
        ini, fim = ancora.get("ini"), ancora.get("fim")
        if isinstance(ini, int) and isinstance(fim, int):
            posicionados.append((ini, fim, ancora, item))
        else:
            outros.append((ancora, item))

    aceitos: list[tuple[int, int, dict, Any]] = []
    conflitantes: list[tuple[Any, str]] = []
    for ini, fim, ancora, item in posicionados:
        colisao = next(
            (a for a in aceitos if ini < a[1] and a[0] < fim), None
        )
        if colisao is None:
            aceitos.append((ini, fim, ancora, item))
        else:
            conflitantes.append((
                item,
                "outro ajuste aprovado altera o mesmo trecho deste arquivo; "
                "aplicar os dois escreveria um sobre o outro — escolha um dos "
                "dois e rejeite o outro",
            ))

    return [(a, i) for _, _, a, i in aceitos] + outros, conflitantes


def ordenar_para_aplicacao(itens: list[tuple[dict, Any]]) -> list[tuple[dict, Any]]:
    """
    Ordena os ajustes de um arquivo de TRAS PARA FRENTE.

    Razao: substituir um intervalo muda o tamanho do arquivo e desloca todas as
    posicoes seguintes. Aplicando do fim para o comeco, cada intervalo ainda
    nao aplicado permanece valido. Aplicar na ordem natural invalidaria as
    ancoras seguintes — e a verificacao de divergencia recusaria todas elas.

    Ancoras sem posicao (caminho JSON) vao por ultimo: elas reserializam o
    arquivo inteiro e portanto precisam ser as ULTIMAS a tocar o conteudo.
    """
    def chave(par: tuple[dict, Any]) -> tuple[int, int]:
        ancora = par[0]
        ini = ancora.get("ini")
        if isinstance(ini, int):
            return (0, -ini)   # posicionadas primeiro, do fim para o comeco
        return (1, 0)          # estruturais depois

    return sorted(itens, key=chave)
