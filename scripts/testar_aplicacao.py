"""
scripts/testar_aplicacao.py
===========================

Testa a geracao do pacote revisado (RF-035) SEM chamar a IA — custo zero.

    python -m scripts.testar_aplicacao                     # fabrica um SCORM minimo
    python -m scripts.testar_aplicacao --pacote curso.zip  # pacote real

Sem `--pacote`, o script FABRICA um SCORM minimo em diretorio temporario (ver
`fabricar_pacote`) em vez de exigir um `.zip` em disco. Isso e o que permite
rodar na CI: o `.gitignore` bloqueia `*.zip` de proposito, entao um pacote de
teste versionado nao existe — e nao deve existir.

Como funciona
-------------
Em vez de esperar a IA apontar erros, o script:

    1. extrai o pacote e roda o extrator de verdade;
    2. escolhe fragmentos reais e FABRICA apontamentos sobre eles, ja com a
       ancora que o extrator produziu;
    3. manda o servico gerar o pacote;
    4. abre o pacote gerado e CONFERE que o texto novo esta lá e o antigo
       nao — isto e, que o ajuste foi escrito no lugar certo.

Tambem exercita os casos que DEVEM ser recusados: ancora deslocada, trecho que
nao corresponde mais, e apontamento sem ancora. Recusar corretamente e tao
importante quanto aplicar: e o que garante que um pacote quebrado nunca chega
ao LMS do cliente.

Por que nao depende de banco nem de worker: o servico recebe a sessao e a
funcao de extracao de fora, entao aqui usamos dublês simples.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.models import Apontamento, StatusApontamento  # noqa: E402
from app.services import ancoragem, pacote  # noqa: E402
from app.worker.tasks import (  # noqa: E402
    _ler_texto_html,
    _validar_e_extrair_pacote,
    _varrer_e_extrair,
)

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            print(f"          {detalhe}")
    return condicao


class _QueryFalsaVazia:
    """
    Dublê do encadeamento `db.query(...).filter(...).delete(...)`.

    `pacote.gerar()` chama isto para ser idempotente contra redelivery do
    Celery (auditoria tecnica, achado W.3) — apaga `AjusteAplicado` antigo da
    mesma revisao antes de gravar o novo. Aqui nunca ha nada gravado antes
    (SessaoFalsa comeca vazia a cada execucao), entao o dublê so precisa nao
    quebrar a chamada.
    """

    def filter(self, *args, **kwargs) -> "_QueryFalsaVazia":
        return self

    def delete(self, *args, **kwargs) -> int:
        return 0


class SessaoFalsa:
    """Coleta o que seria gravado, sem banco."""

    def __init__(self) -> None:
        self.gravados: list = []

    def add_all(self, itens) -> None:
        self.gravados.extend(itens)

    def query(self, *args, **kwargs) -> _QueryFalsaVazia:
        return _QueryFalsaVazia()


class RevisaoFalsa:
    """O minimo que o servico usa de uma RevisaoSCORM."""

    def __init__(self, caminho_zip: str, apontamentos: list[Apontamento]) -> None:
        self.id = 999
        self.caminho_arquivo_temp = caminho_zip
        self.apontamentos = apontamentos
        self.caminho_pacote_revisado = None


def fabricar(frag: dict, sugestao: str, ancora: dict | None = None) -> Apontamento:
    """Monta um Apontamento aceito e auto-aplicavel a partir de um fragmento real."""
    from app.db.models import (
        CategoriaApontamento,
        EscopoApontamento,
        SeveridadeApontamento,
    )

    ap = Apontamento(
        revisao_id=999,
        arquivo=frag["arquivo"],
        tipo_elemento=frag.get("elemento"),
        ancora=ancoragem.serializar(ancora if ancora is not None else frag["ancora"]),
        trecho_original=frag["texto"],
        sugestao=sugestao,
        justificativa="apontamento fabricado pelo teste",
        categoria=CategoriaApontamento.ORTOGRAFIA,
        severidade=SeveridadeApontamento.MEDIA,
        escopo=EscopoApontamento.TEXTO,
        objetivo=True,
        grupo_ocorrencia="teste",
        status=StatusApontamento.ACEITO,
    )
    # `id` normalmente vem do banco; aqui e so para o AjusteAplicado.
    ap.id = abs(hash(frag["texto"])) % 100000
    return ap


def ler_do_zip(caminho_zip: str, interno: str) -> str:
    with zipfile.ZipFile(caminho_zip) as zf:
        dados = zf.read(interno)
    return dados.decode("utf-8", errors="replace")


# Tela padrao do pacote fabricado. Dois detalhes NAO sao decorativos:
#   - o rodape e IDENTICO nas quatro telas, o que exercita os dois caminhos de
#     recusa que mais importam (conflito entre ajustes no mesmo trecho e
#     "mesmo texto em varios lugares, sem como saber qual corrigir");
#   - BOM (﻿) e quebra CRLF ficam de proposito: sao exatamente o tipo de
#     byte invisivel que desloca offset e quebraria a ancoragem se o codigo
#     tratasse posicao de caractere como posicao de byte.
_TELA_HTML = (
    '﻿<html><head><meta charset="utf-8"><title>Tela {n} do Curso</title>'
    "</head><body><h1>Modulo {n}</h1><p>Conteudo especifico da tela {n}.</p>"
    "<footer>Todo Empregado deve concluir este treinamento.</footer>"
    "<button>Proximo</button></body></html>\r\n"
)

_MANIFESTO = (
    '﻿<?xml version="1.0"?><manifest identifier="multi">'
    "<organizations/><resources/></manifest>\r\n"
)


def fabricar_pacote(destino: str, telas: int = 4) -> str:
    """
    Cria um SCORM minimo em disco e devolve o caminho do `.zip`.

    Por que fabricar em vez de versionar um `.zip` de teste: o `.gitignore`
    bloqueia `*.zip` de proposito (regra de nunca versionar conteudo de
    cliente — achados I.1/I.4 da auditoria), e abrir excecao nessa regra para
    um arquivo de teste enfraquece a protecao para todos os outros. Fabricar
    tambem torna o teste deterministico: roda igual na maquina de qualquer
    pessoa e na CI, sem depender de um arquivo que so existe localmente.

    Mesmo padrao ja usado na verificacao de PPTX/DOCX do P5.1/P5.2.
    """
    caminho = os.path.join(destino, "teste-fabricado.zip")
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", _MANIFESTO.encode("utf-8"))
        for n in range(1, telas + 1):
            zf.writestr(f"tela{n}.html", _TELA_HTML.format(n=n).encode("utf-8"))
    return caminho


def _recusa(fn, *args, **kwargs) -> str | None:
    """Roda `fn` esperando `ErroAplicacao`; devolve a mensagem, ou None se passou."""
    try:
        fn(*args, **kwargs)
    except ancoragem.ErroAplicacao as e:
        return str(e)
    return None


def secao_ancoragem() -> None:
    """
    Casos de borda de `ancoragem.py` — ROB-2 do plano de evolucao.

    Por que este modulo, e nao outro: e o unico que **escreve dentro do arquivo do
    cliente**. Um defeito aqui nao aparece como erro; aparece como um curso que
    abre e esta sutilmente corrompido — atributo fechado antes da hora, legenda
    dessincronizada, JSON reserializado que o player nao le mais. A auditoria o
    marcou como achado A.4 justamente por isso, e a cobertura medida em
    2026-08-03 confirmou: 47,7%, o segundo menos exercitado de `app/`.

    O que ele cobre, na ordem em que dói se quebrar: as fronteiras do intervalo
    (primeiro e ultimo byte), o texto multibyte (offsets em codepoint, nao em
    byte), a codificacao por contexto (a aspa simples do achado V.1, as duas
    recusas do `.srt`), a divergencia que impede o dano, e a colisao entre dois
    ajustes aprovados para o mesmo pedaco de texto.
    """
    print("\n9. ANCORAGEM — CASOS DE BORDA (ROB-2)")

    # --- 9a. estreitar: da palavra apontada, nao do paragrafo -------------
    span = ancoragem.ancora_span(10, 30, ancoragem.COD_TEXTO_HTML)
    frag = "O prazo de certifcação vence"

    checar(ancoragem.estreitar(span, frag, frag) is span,
           "estreitar: trecho igual ao fragmento devolve a MESMA ancora")

    estreita = ancoragem.estreitar(span, frag, "certifcação")
    checar(estreita is not None and estreita["ini"] == 10 + frag.index("certifcação"),
           "estreitar: uma ocorrencia desloca o inicio pelo indice no fragmento")
    checar(estreita is not None
           and estreita["fim"] - estreita["ini"] == len("certifcação"),
           "estreitar: o intervalo encurta para o tamanho do trecho")

    checar(ancoragem.estreitar(span, "ir e vir e ir", "ir") is None,
           "estreitar: DUAS ocorrencias recusam — escolher uma seria adivinhar")
    checar(ancoragem.estreitar(span, frag, "ausente") is None,
           "estreitar: trecho que nao esta no fragmento recusa")
    checar(ancoragem.estreitar(span, frag, "") is None,
           "estreitar: trecho vazio recusa")
    checar(ancoragem.estreitar(None, frag, "certifcação") is None,
           "estreitar: sem ancora recusa")
    checar(ancoragem.estreitar({"t": "span", "cod": "texto"}, frag, "vence") is None,
           "estreitar: ancora de intervalo sem `ini` recusa")
    checar(ancoragem.estreitar({"t": "tipo-novo"}, frag, "vence") is None,
           "estreitar: tipo de ancora desconhecido recusa")

    j = ancoragem.estreitar(ancoragem.ancora_json("slides[3].texto"), frag, "vence")
    checar(j is not None and j["off"] == frag.index("vence") and j["len"] == 5,
           "estreitar: ancora JSON guarda deslocamento e tamanho, nao posicao")

    # --- 9b. serializar / desserializar ----------------------------------
    volta = ancoragem.desserializar(ancoragem.serializar(span))
    checar(volta == span, "serializar/desserializar: ida e volta preserva a ancora")
    checar(ancoragem.serializar(None) is None, "serializar: None continua None")
    checar(ancoragem.desserializar("{isso nao e json") is None,
           "desserializar: ancora ilegivel e tratada como AUSENTE, nao explode")
    checar(ancoragem.desserializar("[1,2]") is None,
           "desserializar: JSON que nao e objeto recusa")
    checar(ancoragem.desserializar("") is None, "desserializar: texto vazio recusa")
    checar('"ini":10' in (ancoragem.serializar(span) or ""),
           "serializar: formato compacto (milhares de linhas por relatorio)")

    # --- 9c. codificar: cada contexto neutraliza o que quebra ele ---------
    checar(ancoragem.codificar('a"b', ancoragem.COD_JS_DUPLA) == 'a\\"b',
           "codificar js2: aspa dupla escapada")
    checar(ancoragem.codificar("a'b", ancoragem.COD_JS_SIMPLES) == "a\\'b",
           "codificar js1: aspa simples escapada")
    checar(ancoragem.codificar("a\nb", ancoragem.COD_JS_DUPLA) == "a\\nb",
           "codificar js2: nova linha vira \\n (nao parte a string)")
    checar(ancoragem.codificar("a\\b", ancoragem.COD_JS_DUPLA) == "a\\\\b",
           "codificar js2: a propria barra e escapada ANTES das aspas")
    checar(ancoragem.codificar('a"b&c', ancoragem.COD_ATRIBUTO) == "a&quot;b&amp;c",
           "codificar attr: aspa dupla e & viram entidade")
    # O achado V.1 da auditoria, em uma linha:
    checar(ancoragem.codificar("d'agua", ancoragem.COD_ATRIBUTO_SIMPLES) == "d&#39;agua",
           "codificar attr1: apostrofo de \"d'agua\" nao fecha o atributo (achado V.1)")
    checar("'" not in ancoragem.codificar("d'agua", ancoragem.COD_ATRIBUTO_SIMPLES),
           "codificar attr1: nenhuma aspa simples crua sobra")
    checar(ancoragem.codificar("a<b&c", ancoragem.COD_TEXTO_HTML) == "a&lt;b&amp;c",
           "codificar texto: `<` e `&` viram entidade")
    checar(ancoragem.codificar("ok", ancoragem.COD_TEXTO_SRT) == "ok",
           "codificar srt: texto simples passa intacto (o formato nao tem escape)")
    checar(_recusa(ancoragem.codificar, "a\n\nb", ancoragem.COD_TEXTO_SRT) is not None,
           "codificar srt: linha em branco RECUSA (partiria o bloco da legenda)")
    checar(_recusa(ancoragem.codificar, "a\r\n\r\nb",
                   ancoragem.COD_TEXTO_SRT) is not None,
           "codificar srt: linha em branco com CRLF tambem recusa")
    checar(_recusa(ancoragem.codificar, "vai --> vem",
                   ancoragem.COD_TEXTO_SRT) is not None,
           "codificar srt: `-->` recusa (pode ser lido como linha de tempo)")
    checar(_recusa(ancoragem.codificar, "x", "codificacao-que-nao-existe") is not None,
           "codificar: codificacao desconhecida RECUSA em vez de gravar cru")

    # --- 9d. aplicar span: as fronteiras do arquivo ----------------------
    conteudo = "PRIMEIRO no comeco, meio, e ULTIMO"

    # ini = 0: a ancora no primeiro byte. Um `if ini:` em vez de `if ini is None:`
    # em qualquer ponto do caminho trataria isso como ausencia de ancora.
    a_inicio = ancoragem.ancora_span(0, 8, ancoragem.COD_TEXTO_HTML)
    novo = ancoragem.aplicar_em_conteudo(conteudo, a_inicio, "PRIMEIRO", "1o")
    checar(novo == "1o no comeco, meio, e ULTIMO",
           "aplicar span: ancora no PRIMEIRO byte (ini=0) aplica")

    fim = len(conteudo)
    a_fim = ancoragem.ancora_span(fim - 6, fim, ancoragem.COD_TEXTO_HTML)
    novo = ancoragem.aplicar_em_conteudo(conteudo, a_fim, "ULTIMO", "final")
    checar(novo.endswith("e final") and len(novo) == fim - 1,
           "aplicar span: ancora no ULTIMO byte (fim=len) aplica")

    vazia = ancoragem.ancora_span(5, 5, ancoragem.COD_TEXTO_HTML)
    checar(ancoragem.aplicar_em_conteudo(conteudo, vazia, "", "X")
           == conteudo[:5] + "X" + conteudo[5:],
           "aplicar span: intervalo vazio (ini==fim) insere, nao explode")

    # Texto novo maior e menor que o original — o caso que desloca tudo depois.
    # Indice calculado, nao escrito a mao: a primeira versao deste teste fixou
    # 18:22 e falhou por dois caracteres — teste com posicao chutada mede o chute.
    i_meio = conteudo.index("meio")
    a_meio = ancoragem.ancora_span(i_meio, i_meio + 4, ancoragem.COD_TEXTO_HTML)
    maior = ancoragem.aplicar_em_conteudo(conteudo, a_meio, "meio", "muito mais longo")
    checar(maior == conteudo[:i_meio] + "muito mais longo" + conteudo[i_meio + 4:],
           "aplicar span: sugestao MAIOR que o original preserva o resto")
    menor = ancoragem.aplicar_em_conteudo(conteudo, a_meio, "meio", "m")
    checar(menor == conteudo[:i_meio] + "m" + conteudo[i_meio + 4:],
           "aplicar span: sugestao MENOR que o original preserva o resto")

    # --- 9e. multibyte: offset em codepoint, nao em byte -----------------
    # Se em algum ponto o codigo misturasse byte com codepoint, o acento antes
    # do trecho deslocaria a ancora — o mesmo defeito que o CRLF causou na
    # secao 8, por outra via.
    mb = "coração à côté 😀 ERRADO fim"
    ini_mb = mb.index("ERRADO")
    a_mb = ancoragem.ancora_span(ini_mb, ini_mb + 6, ancoragem.COD_TEXTO_HTML)
    novo_mb = ancoragem.aplicar_em_conteudo(mb, a_mb, "ERRADO", "certo")
    checar(novo_mb == "coração à côté 😀 certo fim",
           "aplicar span: acento e emoji ANTES do trecho nao deslocam a ancora")
    checar(len("😀") == 1 and mb[ini_mb:ini_mb + 6] == "ERRADO",
           "aplicar span: emoji fora do BMP conta como UM codepoint")

    # --- 9f. a verificacao que impede o dano ----------------------------
    msg = _recusa(ancoragem.aplicar_em_conteudo, conteudo, a_meio, "OUTRO", "x")
    checar(msg is not None and "divergente" in msg.lower(),
           "aplicar span: conteudo divergente RECUSA (o arquivo mudou)")
    checar(msg is not None and "meio" in msg,
           "aplicar span: a recusa DIZ o que achou no lugar, nao so que falhou")

    fora = ancoragem.ancora_span(0, len(conteudo) + 1, ancoragem.COD_TEXTO_HTML)
    checar(_recusa(ancoragem.aplicar_em_conteudo, conteudo, fora, "x", "y") is not None,
           "aplicar span: intervalo alem do fim do arquivo recusa")
    invertida = ancoragem.ancora_span(20, 5, ancoragem.COD_TEXTO_HTML)
    checar(_recusa(ancoragem.aplicar_em_conteudo, conteudo, invertida, "x", "y")
           is not None,
           "aplicar span: intervalo invertido (fim < ini) recusa")
    negativa = ancoragem.ancora_span(-1, 5, ancoragem.COD_TEXTO_HTML)
    checar(_recusa(ancoragem.aplicar_em_conteudo, conteudo, negativa, "x", "y")
           is not None,
           "aplicar span: posicao negativa recusa (nao vira indice do fim)")
    checar(_recusa(ancoragem.aplicar_em_conteudo, conteudo,
                   {"t": "span", "cod": "texto"}, "x", "y") is not None,
           "aplicar span: ancora sem posicoes recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, conteudo,
                   {"t": "span", "ini": "0", "fim": "3", "cod": "texto"},
                   "x", "y") is not None,
           "aplicar span: posicao como TEXTO ('0') recusa, nao e convertida")
    checar(_recusa(ancoragem.aplicar_em_conteudo, conteudo,
                   {"t": "tipo-que-nao-existe"}, "x", "y") is not None,
           "aplicar: tipo de ancora desconhecido recusa")

    # Escape ambiguo: o trecho ja vinha escapado no arquivo de origem.
    com_escape = 'texto com \\u00e7 dentro'
    a_esc = ancoragem.ancora_span(0, len(com_escape), ancoragem.COD_JS_DUPLA)
    msg = _recusa(ancoragem.aplicar_em_conteudo, com_escape, a_esc, com_escape, "novo")
    checar(msg is not None and "barra" in msg.lower(),
           "aplicar span: trecho que JA tem barra invertida recusa (escape ambiguo)")

    # --- 9g. ancora por caminho em .json --------------------------------
    doc = '{"slides": [{"texto": "  Erro aqui  "}, {"texto": "outro"}]}'
    a_json = ancoragem.ancora_json("slides[0].texto")
    saida = ancoragem.aplicar_em_conteudo(doc, a_json, "Erro aqui", "Certo aqui")
    import json as _json
    lido = _json.loads(saida)
    checar(lido["slides"][0]["texto"] == "  Certo aqui  ",
           "aplicar json: os espacos das pontas sao PRESERVADOS (afetam o player)")
    checar(lido["slides"][1]["texto"] == "outro",
           "aplicar json: os outros valores ficam intactos")
    checar("ç" not in saida or "\\u" not in saida,
           "aplicar json: acento continua legivel (ensure_ascii=False)")

    checar(_recusa(ancoragem.aplicar_em_conteudo, "{isso nao e json",
                   a_json, "x", "y") is not None,
           "aplicar json: arquivo invalido ANTES do ajuste recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc,
                   ancoragem.ancora_json("slides[9].texto"), "x", "y") is not None,
           "aplicar json: indice que nao existe mais recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc,
                   ancoragem.ancora_json("nao.existe.nada"), "x", "y") is not None,
           "aplicar json: caminho que nao resolve recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc,
                   ancoragem.ancora_json("slides"), "x", "y") is not None,
           "aplicar json: valor que nao e texto (lista) recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc,
                   ancoragem.ancora_json(""), "x", "y") is not None,
           "aplicar json: caminho vazio recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc,
                   ancoragem.ancora_json("slides[[0]].texto"), "x", "y") is not None,
           "aplicar json: caminho malformado recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc, a_json,
                   "texto que nao esta la", "y") is not None,
           "aplicar json: valor divergente recusa")

    # Com deslocamento (`off`): corrigir UMA palavra dentro do valor.
    a_off = dict(a_json, off=len("Erro "), len=len("aqui"))
    saida = ancoragem.aplicar_em_conteudo(doc, a_off, "aqui", "ali")
    checar(_json.loads(saida)["slides"][0]["texto"] == "  Erro ali  ",
           "aplicar json: com deslocamento troca so a palavra, preserva o resto")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc,
                   dict(a_json, off=999, len=4), "aqui", "ali") is not None,
           "aplicar json: deslocamento fora do valor recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, doc,
                   dict(a_json, off="2", len=4), "aqui", "ali") is not None,
           "aplicar json: deslocamento como TEXTO recusa")

    # --- 9h. JSON dentro de string JavaScript (padrao Storyline) ---------
    interno = '{"title":"Bem vindo","n":1}'
    js = "window.globalProvideData('slide', '" + interno.replace('"', '\\"') + "');"
    ini_js = js.index("'{") + 1
    fim_js = js.index("}'") + 1
    a_jjs = ancoragem.ancora_json_em_js(
        ini_js, fim_js, ancoragem.COD_JS_SIMPLES, "title"
    )
    saida = ancoragem.aplicar_em_conteudo(js, a_jjs, "Bem vindo", "Bem-vindo")
    checar("Bem-vindo" in saida and saida.startswith("window.globalProvideData("),
           "aplicar json_js: troca o valor e mantem a chamada em volta")
    checar(saida.endswith("');"),
           "aplicar json_js: a string JavaScript continua fechada")
    checar(_recusa(ancoragem.aplicar_em_conteudo, js,
                   ancoragem.ancora_json_em_js(0, 5, ancoragem.COD_JS_SIMPLES, "title"),
                   "x", "y") is not None,
           "aplicar json_js: intervalo que nao contem JSON valido recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, js,
                   ancoragem.ancora_json_em_js(
                       ini_js, fim_js, ancoragem.COD_JS_SIMPLES, "n"),
                   "1", "2") is not None,
           "aplicar json_js: valor que nao e texto (numero) recusa")
    checar(_recusa(ancoragem.aplicar_em_conteudo, js,
                   {"t": "json_js", "cam": "title", "cod": "js1"},
                   "x", "y") is not None,
           "aplicar json_js: ancora sem posicoes recusa")

    # --- 9i. dois ajustes disputando o mesmo texto ----------------------
    a1 = ancoragem.ancora_span(10, 20, ancoragem.COD_TEXTO_HTML)
    a2 = ancoragem.ancora_span(15, 25, ancoragem.COD_TEXTO_HTML)   # sobrepoe a1
    a3 = ancoragem.ancora_span(20, 30, ancoragem.COD_TEXTO_HTML)   # encosta, nao sobrepoe
    aceitos, conflitos = ancoragem.separar_sobrepostos(
        [(a1, "um"), (a2, "dois"), (a3, "tres")]
    )
    checar([i for _, i in aceitos] == ["um", "tres"],
           "sobrepostos: mantem o PRIMEIRO do conflito e o que nao sobrepoe")
    checar([i for i, _ in conflitos] == ["dois"],
           "sobrepostos: o segundo do conflito e devolvido, nao descartado calado")
    checar(conflitos and "escolha um dos dois" in conflitos[0][1],
           "sobrepostos: a explicacao diz ao revisor o que fazer")

    # A fronteira exata: fim de um == inicio do outro NAO e sobreposicao.
    aceitos, conflitos = ancoragem.separar_sobrepostos([(a1, "um"), (a3, "tres")])
    checar(len(aceitos) == 2 and not conflitos,
           "sobrepostos: intervalos que se ENCOSTAM (fim==ini) nao conflitam")

    # Ancora duplicada: o mesmo intervalo aprovado duas vezes.
    aceitos, conflitos = ancoragem.separar_sobrepostos([(a1, "um"), (dict(a1), "copia")])
    checar(len(aceitos) == 1 and len(conflitos) == 1,
           "sobrepostos: ancora DUPLICADA (mesmo intervalo) vira conflito")

    estrutural = ancoragem.ancora_json("slides[0].texto")
    aceitos, conflitos = ancoragem.separar_sobrepostos(
        [(estrutural, "j1"), (dict(estrutural), "j2")]
    )
    checar(len(aceitos) == 2 and not conflitos,
           "sobrepostos: ancora sem posicao passa direto (V.4, limite declarado)")

    # --- 9j. ordem de aplicacao: de tras para frente --------------------
    ordenados = ancoragem.ordenar_para_aplicacao(
        [(ancoragem.ancora_span(5, 8, "texto"), "a"),
         (estrutural, "j"),
         (ancoragem.ancora_span(50, 60, "texto"), "b"),
         (ancoragem.ancora_span(20, 25, "texto"), "c")]
    )
    checar([i for _, i in ordenados] == ["b", "c", "a", "j"],
           "ordenar: do FIM para o comeco, e a estrutural por ultimo")
    checar([i for _, i in ancoragem.ordenar_para_aplicacao([])] == [],
           "ordenar: lista vazia nao explode")


def main() -> int:
    p = argparse.ArgumentParser(description="Testa a geracao do pacote revisado.")
    p.add_argument(
        "--pacote",
        default=None,
        help="pacote real a testar; sem isto, um SCORM minimo e fabricado",
    )
    args = p.parse_args()

    # O pacote fabricado precisa de um lugar para viver; o mesmo diretorio
    # temporario do resto do teste serve, e some junto no final.
    trabalho = tempfile.mkdtemp(prefix="aplic_teste_")

    if args.pacote is None:
        args.pacote = fabricar_pacote(trabalho)
        print("Pacote de teste fabricado (nenhum --pacote informado).")
    elif not os.path.exists(args.pacote):
        print(f"Pacote '{args.pacote}' nao encontrado.")
        shutil.rmtree(trabalho, ignore_errors=True)
        return 1

    print("=" * 70)
    print(f"TESTE DE GERACAO DO PACOTE REVISADO — {args.pacote}")
    print("=" * 70)

    inspecao = os.path.join(trabalho, "inspecao")
    saida = os.path.join(trabalho, "revisado.zip")

    try:
        # --- 1. Extrai e escolhe fragmentos reais -------------------------
        print("\n1. Extracao e escolha dos alvos")
        os.makedirs(inspecao)
        _validar_e_extrair_pacote(args.pacote, inspecao)
        frags = [f for f in _varrer_e_extrair(inspecao) if f.get("ancora")]
        checar(bool(frags), f"extrator produziu fragmentos com ancora ({len(frags)})")
        if not frags:
            return 1

        # Um alvo por tipo, para exercitar cada codificacao.
        por_tipo: dict[str, dict] = {}
        for f in frags:
            # Textos curtos e sem caractere especial: o teste e da MECANICA de
            # escrita, nao do escape.
            if 8 <= len(f["texto"]) <= 60 and f["texto"].isprintable():
                por_tipo.setdefault(f["tipo"], f)
        alvos = list(por_tipo.values())
        checar(bool(alvos), f"alvos escolhidos: {sorted(por_tipo)}")

        MARCA = "AJUSTADOPELOTESTE"
        apontamentos = [
            fabricar(f, f["texto"][: max(1, len(f["texto"]) // 2)] + MARCA)
            for f in alvos
        ]

        # --- 2. Casos que DEVEM ser recusados -----------------------------
        print("\n2. Casos que devem ser recusados")
        ruins = []
        base = alvos[0]

        # (a) ancora deslocada: aponta para o lugar errado do arquivo.
        deslocada = dict(base["ancora"])
        deslocada["ini"] = deslocada["ini"] + 3
        deslocada["fim"] = deslocada["fim"] + 3
        ruins.append(fabricar(base, "NAODEVEENTRAR_A", ancora=deslocada))

        # (b) trecho que nao corresponde mais ao que esta no arquivo.
        divergente = fabricar(base, "NAODEVEENTRAR_B")
        divergente.trecho_original = "texto que nao existe no arquivo"
        ruins.append(divergente)

        # (c) sem ancora nenhuma.
        sem = fabricar(base, "NAODEVEENTRAR_C")
        sem.ancora = None
        ruins.append(sem)
        checar(True, f"{len(ruins)} apontamentos invalidos preparados")

        # --- 3. Geracao ----------------------------------------------------
        print("\n3. Geracao do pacote")
        db = SessaoFalsa()
        revisao = RevisaoFalsa(args.pacote, apontamentos + ruins)
        pasta = os.path.join(trabalho, "aplicar")
        os.makedirs(pasta)

        try:
            resumo = pacote.gerar(
                db, revisao, pasta, saida, extrair=_validar_e_extrair_pacote
            )
        except pacote.ErroPacote as e:
            checar(False, "pacote gerado", str(e))
            return 1

        checar(os.path.isfile(saida), "arquivo .zip criado")
        checar(
            resumo["aplicados"] == len(apontamentos),
            f"aplicou os {len(apontamentos)} ajustes validos",
            f"aplicados={resumo['aplicados']}",
        )
        checar(
            resumo["recusados"] == len(ruins),
            f"recusou os {len(ruins)} ajustes invalidos",
            f"recusados={resumo['recusados']} motivos={resumo['motivos']}",
        )
        print(f"          resumo: {json.dumps(resumo, ensure_ascii=False)}")

        # --- 4. O pacote gerado e valido? ----------------------------------
        print("\n4. Validade do pacote gerado")
        try:
            pacote._validar_zip(saida)
            checar(True, "abre como .zip, sem corrupcao, com imsmanifest.xml valido")
        except pacote.ErroPacote as e:
            checar(False, "pacote valido", str(e))

        with zipfile.ZipFile(args.pacote) as za, zipfile.ZipFile(saida) as zb:
            checar(
                len(za.namelist()) == len(zb.namelist()),
                f"mesma quantidade de arquivos ({len(za.namelist())})",
                f"original={len(za.namelist())} gerado={len(zb.namelist())}",
            )

        # --- 5. O texto novo esta lá, no lugar certo? ----------------------
        print("\n5. Conteudo efetivamente alterado")
        for ap in apontamentos:
            interno = ap.arquivo
            try:
                conteudo = ler_do_zip(saida, interno)
            except KeyError:
                checar(False, f"le '{interno}' do pacote gerado")
                continue
            checar(
                ap.sugestao in conteudo,
                f"texto novo presente em '{interno}' ({ap.tipo_elemento})",
                f"procurado: {ap.sugestao[:50]!r}",
            )

        for ap in ruins:
            for interno in {a.arquivo for a in ruins}:
                try:
                    conteudo = ler_do_zip(saida, interno)
                except KeyError:
                    continue
                checar(
                    ap.sugestao not in conteudo,
                    f"ajuste recusado NAO foi escrito ({ap.sugestao})",
                )
                break

        # --- 6. Trilha de auditoria dos ajustes ---------------------------
        print("\n6. Trilha dos ajustes (RF-043)")
        aplicados = [a for a in db.gravados if a.aplicado]
        recusados = [a for a in db.gravados if not a.aplicado]
        checar(
            len(aplicados) == len(apontamentos),
            f"registrou {len(apontamentos)} ajustes aplicados",
            f"registrados={len(aplicados)}",
        )
        checar(
            len(recusados) == len(ruins) and all(a.motivo_recusa for a in recusados),
            f"registrou as {len(ruins)} recusas COM motivo",
            "; ".join((a.motivo_recusa or "SEM MOTIVO")[:60] for a in recusados),
        )

    finally:
        shutil.rmtree(trabalho, ignore_errors=True)

    # ------------------------------------------------------------------
    # A ancora do EXTRATOR aponta o mesmo texto que o APLICADOR le?
    # ------------------------------------------------------------------
    # Defeito real encontrado em 2026-08-01 num PPTX da CAIXA: o extrator lia
    # em modo TEXTO (que no Windows converte CRLF em LF) e o aplicador em modo
    # BINARIO. Cada `\r\n` antes do trecho deslocava a ancora em um caractere,
    # e o desvio CRESCIA ao longo do arquivo. Resultado: 210 apontamentos e
    # ZERO ajustes aplicados, com "Conteudo divergente" para cada um.
    #
    # Nenhum teste pegava isso porque os pacotes fabricados aqui usavam LF.
    # Este bloco monta os arquivos com CRLF de proposito.
    print("\n8. ANCORA DO EXTRATOR x LEITURA DO APLICADOR (CRLF)")
    import zipfile as _zip

    from app.services.pacote import _ler_arquivo as _ler_ap

    crlf = tempfile.mkdtemp(prefix="teste_crlf_")
    try:
        caminho_pptx = os.path.join(crlf, "curso.pptx")
        slide = (
            b'<?xml version="1.0"?>\r\n<p:sld xmlns:a="x">\r\n'
            b"<a:t>Cada um desses clientes possui necessidade</a:t>\r\n"
            b"<a:t>Segundo trecho, com acentuacao: coracao</a:t>\r\n</p:sld>"
        )
        documento = (
            b'<?xml version="1.0"?>\r\n<w:document>\r\n'
            b"<w:p><w:r><w:t>Primeiro paragrafo do roteiro</w:t></w:r></w:p>\r\n"
            b"<w:p><w:r><w:t>Segundo paragrafo do roteiro</w:t></w:r></w:p>\r\n"
            b"</w:document>"
        )
        with _zip.ZipFile(caminho_pptx, "w") as zf:
            zf.writestr("ppt/presentation.xml", "<x/>")
            zf.writestr("ppt/slides/slide1.xml", slide)

        caminho_docx = os.path.join(crlf, "roteiro.docx")
        with _zip.ZipFile(caminho_docx, "w") as zf:
            zf.writestr("word/document.xml", documento)

        for rotulo, caminho, interno in (
            ("PPTX", caminho_pptx, "ppt/slides/slide1.xml"),
            ("DOCX", caminho_docx, "word/document.xml"),
        ):
            pasta_crlf = os.path.join(crlf, f"ex_{rotulo}")
            formato = _validar_e_extrair_pacote(caminho, pasta_crlf)
            frags = _varrer_e_extrair(pasta_crlf, formato)
            checar(len(frags) >= 2, f"{rotulo} com CRLF: extraiu os textos",
                   f"extraiu={len(frags)}")

            lido, _enc = _ler_ap(os.path.join(pasta_crlf, *interno.split("/")), False)
            divergentes = [
                f for f in frags
                if lido[f["ancora"]["ini"]:f["ancora"]["fim"]] != f["texto"]
            ]
            checar(
                not divergentes,
                f"{rotulo} com CRLF: toda ancora aponta o texto certo",
                "; ".join(
                    f"esperado={f['texto'][:28]!r} "
                    f"achado={lido[f['ancora']['ini']:f['ancora']['fim']][:28]!r}"
                    for f in divergentes[:2]
                ),
            )
    finally:
        shutil.rmtree(crlf, ignore_errors=True)

    secao_ancoragem()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
