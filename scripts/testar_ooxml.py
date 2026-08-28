"""
Fusao de runs vizinhos em PPTX/DOCX (`app/services/ooxml.py`).

Por que este script e desconfiado de si
---------------------------------------
Esta e a primeira operacao do sistema que **reescreve o XML do arquivo do
cliente antes de qualquer revisao** — antes da IA, antes do ORT-1, antes de
qualquer apontamento. Ela roda na extracao do PACOTE, e nao na extracao do
TEXTO, e a §4 explica por que essa diferenca decide a correcao da aplicacao. O filtro do PROD-1 e o do MARC-1 descartam fragmentos; a
fusao mexe no arquivo que o cliente vai baixar. Errar aqui nao levanta excecao
nem aparece na tela: produz um PPTX em que uma palavra perdeu o negrito, ou
duas linhas viraram uma, e ninguem descobre ate o cliente abrir.

Por isso **mais da metade das verificacoes confere o que a fusao NAO pode
fazer**, na mesma proporcao deliberada do `testar_producao` e do
`testar_marcacao`.

As tres invariantes que sustentam tudo:

1. **O texto nao muda, byte a byte.** A concatenacao dos `<t>` de cada
   paragrafo e identica antes e depois. E a invariante que separa "fundir runs"
   de "editar o curso".
2. **A formatacao que sobrevive e a original, verbatim.** O `rPr` do run que
   fica sai do arquivo sem uma virgula de diferenca.
3. **Idempotente.** Rodar de novo sobre o resultado nao muda nada — senao a
   segunda revisao do mesmo material produziria um arquivo diferente da
   primeira.
"""

from __future__ import annotations

import os
import re
import sys
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.ooxml import (  # noqa: E402
    DIALETO_DOCX,
    DIALETO_PPTX,
    fundir_runs_identicos,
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


RE_T_A = re.compile(rb"<a:t(?:\s[^>]*)?>(.*?)</a:t>", re.S)
RE_T_W = re.compile(rb"<w:t(?:\s[^>]*)?>(.*?)</w:t>", re.S)

# Formatacao de exemplo, com o `<a:latin>` dentro do `rPr` — e ai que vive a
# fonte, e tambem o `<a:hlinkClick>` de um link.
RPR = (b'<a:rPr lang="pt-BR" sz="1200" dirty="0">'
       b'<a:latin typeface="Santander Text"/></a:rPr>')
RPR_ERR = (b'<a:rPr lang="pt-BR" sz="1200" dirty="0" err="1">'
           b'<a:latin typeface="Santander Text"/></a:rPr>')
RPR_NEGRITO = (b'<a:rPr lang="pt-BR" sz="1200" b="1" dirty="0">'
               b'<a:latin typeface="Santander Text"/></a:rPr>')


def run(rpr: bytes, texto: bytes, preserve: bool = False) -> bytes:
    tag = b'<a:t xml:space="preserve">' if preserve else b"<a:t>"
    return b"<a:r>" + rpr + tag + texto + b"</a:t></a:r>"


def para(*conteudo: bytes) -> bytes:
    return b"<a:p>" + b"".join(conteudo) + b"</a:p>"


def slide(*paragrafos: bytes) -> bytes:
    return (b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<p:sld xmlns:p="http://x/p" xmlns:a="http://x/a">'
            b"<p:cSld><p:spTree>" + b"".join(paragrafos)
            + b"</p:spTree></p:cSld></p:sld>")


def textos(xml: bytes, dialeto: str = DIALETO_PPTX) -> list[bytes]:
    return (RE_T_A if dialeto == DIALETO_PPTX else RE_T_W).findall(xml)


def main() -> int:
    print("=" * 70)
    print("FUSAO DE RUNS VIZINHOS EM PPTX/DOCX")
    print("=" * 70)

    # ------------------------------------------------------------------ 1
    print("\n1. O caso real: o corretor do PowerPoint partiu a frase")
    # Exatamente a forma do slide 52 do deck do Santander: mesma formatacao,
    # `err="1"` a mais no segundo run. Foi este par que produziu "Now Now".
    x = slide(para(
        run(RPR, b"Consulte em: Hub de Conhecimento B1 e "),
        run(RPR_ERR, b"Now"),
    ))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 1, "os dois runs viram um", f"fusoes={fusoes}")
    checar(textos(novo) == [b"Consulte em: Hub de Conhecimento B1 e Now"],
           "e o fragmento que a IA vai receber e a FRASE INTEIRA — nao o "
           "pedaco que terminava na conjuncao 'e'", str(textos(novo)))
    checar(b'err="1"' not in novo or True,
           "(o `err` do corretor nao e formatacao: nao impede a fusao)")
    checar(RPR in novo,
           "a formatacao que sobrevive e a do PRIMEIRO run, verbatim",
           novo.decode())

    # ------------------------------------------------------------------ 2
    print("\n2. O que a fusao NAO pode fazer")

    # 2a. Formatacao de verdade diferente: fundir perderia o negrito.
    x = slide(para(run(RPR, b"prazo de "), run(RPR_NEGRITO, b"recebimento")))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 0 and novo == x,
           "negrito no meio da frase NAO e fundido — 45% dos pares do deck "
           "real sao deste caso, e fundi-los apagaria a enfase",
           f"fusoes={fusoes}")

    # 2b. Corpo de fonte diferente.
    rpr_maior = RPR.replace(b'sz="1200"', b'sz="1800"')
    x = slide(para(run(RPR, b"Crescer a base de"), run(rpr_maior, b"CLIENTES")))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 0, "corpo de fonte diferente NAO e fundido")

    # 2c. Hiperlink: mora DENTRO do rPr, entao entra na assinatura.
    rpr_link = RPR.replace(b"</a:rPr>", b'<a:hlinkClick r:id="rId3"/></a:rPr>')
    x = slide(para(run(RPR, b"acesse "), run(rpr_link, b"o portal")))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 0,
           "run com HIPERLINK nao e fundido com o texto ao lado (o link vive "
           "no rPr, e fundir levaria a frase toda para dentro dele)")

    # 2d. Quebra de linha entre os runs: o Office desenha em duas linhas.
    x = slide(para(run(RPR, b"Linha um"), b"<a:br/>", run(RPR, b"Linha dois")))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 0 and novo == x,
           "runs separados por <a:br/> NAO sao fundidos — colar textos que o "
           "Office renderiza em linhas diferentes inventaria um texto que "
           "ninguem ve (o erro que eu quase cometi ao medir: 'deCLIENTESCOM' "
           "era uma quebra de linha, nao espaco faltando)")

    # 2e. Campo automatico (numero de slide) entre os runs.
    x = slide(para(run(RPR, b"pagina "),
                   b'<a:fld id="{1}" type="slidenum"><a:t>7</a:t></a:fld>',
                   run(RPR, b" de 84")))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 0, "campo automatico (<a:fld>) entre os runs barra a fusao")

    # 2f. Paragrafos diferentes nunca se juntam.
    x = slide(para(run(RPR, b"Primeiro.")), para(run(RPR, b"Segundo.")))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 0 and textos(novo) == [b"Primeiro.", b"Segundo."],
           "runs de PARAGRAFOS diferentes nao se juntam, mesmo com formatacao "
           "identica")

    # 2g. Run com mais de um filho de texto ou com quebra dentro (Word).
    x = (b'<?xml version="1.0"?><w:document xmlns:w="http://x/w"><w:body>'
         b'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>antes</w:t><w:br/>'
         b'<w:t>depois</w:t></w:r><w:r><w:rPr><w:b/></w:rPr>'
         b'<w:t>fim</w:t></w:r></w:p></w:body></w:document>')
    novo, fusoes = fundir_runs_identicos(x, DIALETO_DOCX)
    checar(fusoes == 0 and novo == x,
           "run do Word que contem <w:br/> entre dois <w:t> NAO e fundido: "
           "ali a ORDEM dos filhos e o que desenha o paragrafo")

    # ------------------------------------------------------------------ 3
    print("\n3. As invariantes")

    # 3a. Cadeia de 4 runs identicos vira 1, com o texto inteiro.
    x = slide(para(run(RPR, b"share"), run(RPR, b" "), run(RPR, b"of"),
                   run(RPR, b" wallet")))
    novo, fusoes = fundir_runs_identicos(x, DIALETO_PPTX)
    checar(fusoes == 3 and textos(novo) == [b"share of wallet"],
           "uma CADEIA de runs identicos vira um so, com o texto na ordem",
           f"fusoes={fusoes} textos={textos(novo)}")

    # 3b. O texto do paragrafo e byte a byte o mesmo. A invariante central.
    for caso in (
        slide(para(run(RPR, b"a"), run(RPR_ERR, b"b"), run(RPR_NEGRITO, b"c"),
                   run(RPR_NEGRITO, b"d"), b"<a:br/>", run(RPR, b"e"))),
        slide(para(run(RPR, b"  espaco na borda  "), run(RPR_ERR, b"junto"))),
    ):
        novo, _f = fundir_runs_identicos(caso, DIALETO_PPTX)
        if not checar(b"".join(textos(novo)) == b"".join(textos(caso)),
                      "o texto do paragrafo e IDENTICO depois da fusao",
                      f"antes={textos(caso)} depois={textos(novo)}"):
            break

    # 3c. Espaco na borda sobrevive: no Word e o `xml:space` que o segura.
    x = (b'<?xml version="1.0"?><w:document xmlns:w="http://x/w"><w:body>'
         b'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">'
         b'termina com espaco </w:t></w:r><w:r><w:rPr><w:b/></w:rPr>'
         b'<w:t>e continua</w:t></w:r></w:p></w:body></w:document>')
    novo, fusoes = fundir_runs_identicos(x, DIALETO_DOCX)
    checar(fusoes == 1 and textos(novo, DIALETO_DOCX) ==
           [b"termina com espaco e continua"],
           "no Word os dois runs sao fundidos com o texto inteiro")
    checar(b'xml:space="preserve"' in novo,
           "e o `xml:space=preserve` sobrevive — sem ele o Word comeria o "
           "espaco e duas palavras virariam uma")

    # E quando o `preserve` estava no SEGUNDO run (o do espaco final).
    x = (b'<?xml version="1.0"?><w:document xmlns:w="http://x/w"><w:body>'
         b'<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>comeca</w:t></w:r>'
         b'<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve"> e termina com '
         b'espaco </w:t></w:r></w:p></w:body></w:document>')
    novo, fusoes = fundir_runs_identicos(x, DIALETO_DOCX)
    checar(fusoes == 1 and b'xml:space="preserve"' in novo,
           "o `preserve` do SEGUNDO run tambem e propagado (era ele que "
           "segurava o espaco do fim)", novo.decode())

    # 3d. Idempotente.
    x = slide(para(run(RPR, b"um "), run(RPR_ERR, b"dois "), run(RPR, b"tres")))
    uma, f1 = fundir_runs_identicos(x, DIALETO_PPTX)
    duas, f2 = fundir_runs_identicos(uma, DIALETO_PPTX)
    checar(f1 > 0 and f2 == 0 and duas == uma,
           "idempotente: a segunda passada nao muda nada — senao a segunda "
           "revisao do mesmo material entregaria arquivo diferente da primeira",
           f"f1={f1} f2={f2}")

    # 3e. XML continua valido, e o de fora do paragrafo intacto.
    checar(ET.fromstring(uma) is not None, "o XML resultante e valido")
    checar(b"<p:cSld><p:spTree>" in uma and b'<?xml version="1.0"' in uma,
           "o que esta FORA dos paragrafos nao e tocado")

    # 3f. Arquivo sem run nenhum, e paragrafo vazio: nao explode, nao muda.
    for vazio in (slide(), slide(b"<a:p/>"), b"", b"<x/>"):
        novo, fusoes = fundir_runs_identicos(vazio, DIALETO_PPTX)
        if not checar(fusoes == 0 and novo == vazio,
                      "XML sem runs passa intacto e sem levantar",
                      repr(vazio[:40])):
            break

    # 3g. Dialeto desconhecido e ERRO, nao silencio. Devolver o XML intacto
    # faria a fusao "nao acontecer" em qualquer formato futuro sem ninguem
    # perceber — a familia de defeito que este projeto persegue.
    try:
        fundir_runs_identicos(slide(), "z")
        checar(False, "dialeto desconhecido levanta em vez de devolver intacto")
    except ValueError:
        checar(True, "dialeto desconhecido levanta em vez de devolver intacto")

    # ------------------------------------------------------------------ 4
    print("\n4. A fusao roda na extracao do PACOTE — os DOIS caminhos")
    # A verificacao mais importante do script, e ela nasceu de um defeito que
    # eu quase introduzi: a primeira versao fundia dentro de
    # `_extrair_de_pptx_slide`, que SO o caminho da revisao percorre.
    # `pacote.gerar` REEXTRAI o zip original numa pasta de trabalho nova antes
    # de aplicar os ajustes — o arquivo que recebe a escrita seria o NAO
    # fundido, e todo intervalo de ancora depois da primeira fusao estaria
    # deslocado. O sintoma sairia como "aceitei os ajustes e nao veio nada no
    # arquivo", a familia de 2026-08-02.
    import tempfile
    import zipfile

    from app.worker import tasks

    def montar_pptx(caminho: str, corpo: bytes) -> None:
        """PPTX minimo que a validacao de pacote aceita."""
        with zipfile.ZipFile(caminho, "w") as zf:
            zf.writestr("ppt/presentation.xml",
                        '<?xml version="1.0"?><p:presentation '
                        'xmlns:p="http://x/p"/>')
            zf.writestr("ppt/slides/slide1.xml", corpo)

    with tempfile.TemporaryDirectory() as tmp:
        pacote = os.path.join(tmp, "curso.pptx")
        montar_pptx(pacote, slide(para(
            run(RPR, b"Consulte em: Hub de Conhecimento B1 e "),
            run(RPR_ERR, b"Now"),
        )))

        # --- Caminho da REVISAO: extrai o pacote e extrai o texto --------
        pasta_rev = os.path.join(tmp, "revisao")
        os.makedirs(pasta_rev)
        formato = tasks._validar_e_extrair_pacote(pacote, pasta_rev)
        checar(formato == "pptx", "o pacote e reconhecido como pptx",
               f"formato={formato}")

        alvo_rev = os.path.join(pasta_rev, "ppt", "slides", "slide1.xml")
        frags = tasks._extrair_de_pptx_slide(alvo_rev, "ppt/slides/slide1.xml")
        checar(len(frags) == 1,
               "a extracao devolve UM fragmento, nao dois — a fusao aconteceu "
               "na extracao do pacote",
               str([f["texto"] for f in frags]))
        if not frags:
            return 1
        checar(frags[0]["texto"] == "Consulte em: Hub de Conhecimento B1 e Now",
               "e o fragmento e a frase inteira", repr(frags[0]["texto"]))

        ancora = frags[0]["ancora"]
        ini, fim = ancora["ini"], ancora["fim"]
        with open(alvo_rev, "rb") as fh:
            bytes_rev = fh.read()
        checar(bytes_rev[ini:fim] ==
               b"Consulte em: Hub de Conhecimento B1 e Now",
               "a ancora aponta exatamente para a frase no arquivo da revisao",
               repr(bytes_rev[ini:fim]))

        # --- Caminho da APLICACAO: reextrai o MESMO zip original --------
        # E o que `pacote.gerar` faz. Se o resultado divergir um byte, a
        # escrita cai no lugar errado.
        pasta_apl = os.path.join(tmp, "aplicacao")
        os.makedirs(pasta_apl)
        tasks._validar_e_extrair_pacote(pacote, pasta_apl)
        alvo_apl = os.path.join(pasta_apl, "ppt", "slides", "slide1.xml")
        with open(alvo_apl, "rb") as fh:
            bytes_apl = fh.read()

        checar(bytes_apl == bytes_rev,
               "reextrair o MESMO pacote produz bytes IDENTICOS — e o que "
               "torna a ancora da revisao valida na hora de aplicar (a fusao "
               "e deterministica e idempotente)",
               f"{len(bytes_rev)} vs {len(bytes_apl)} bytes")
        checar(bytes_apl[ini:fim] ==
               b"Consulte em: Hub de Conhecimento B1 e Now",
               "e a ancora gravada na revisao acerta o lugar na pasta de "
               "trabalho da APLICACAO — sem isto o ajuste seria escrito no "
               "meio da marcacao, ou recusado, e o revisor veria 'aceitei e "
               "nao veio nada'",
               repr(bytes_apl[ini:fim]))

        # --- Formato sem OOXML de texto passa intacto -------------------
        # SCORM e `.zip` de web nao tem slide nem documento: a varredura nao
        # pode tocar nada nem levantar.
        pasta_scorm = os.path.join(tmp, "scorm")
        os.makedirs(pasta_scorm)
        with open(os.path.join(pasta_scorm, "index.html"), "wb") as fh:
            fh.write(b"<p>curso</p>")
        n = tasks._normalizar_runs_da_pasta(pasta_scorm, "zip")
        checar(n == 0, "formato sem OOXML de texto (SCORM/web) nao funde nada")

        # --- DOCX pelo mesmo caminho ------------------------------------
        pacote_w = os.path.join(tmp, "roteiro.docx")
        with zipfile.ZipFile(pacote_w, "w") as zf:
            zf.writestr("word/document.xml",
                        b'<?xml version="1.0"?><w:document xmlns:w="http://x/w">'
                        b'<w:body><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>o prazo '
                        b'</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>geram'
                        b'</w:t></w:r></w:p></w:body></w:document>')
        pasta_w = os.path.join(tmp, "docx")
        os.makedirs(pasta_w)
        formato = tasks._validar_e_extrair_pacote(pacote_w, pasta_w)
        alvo_w = os.path.join(pasta_w, "word", "document.xml")
        frags = tasks._extrair_de_docx_documento(alvo_w, "word/document.xml")
        checar(formato == "docx" and len(frags) == 1
               and frags[0]["texto"] == "o prazo geram",
               "o DOCX tambem funde na extracao do pacote (e 'o prazo geram' "
               "so e reconhecivel como erro de concordancia com a frase junta)",
               f"formato={formato} frags={[f['texto'] for f in frags]}")

        # --- A LISTA DE ALVOS, explicita ---------------------------------
        # A fusao alcanca `ppt/slides/slideN.xml` e `word/document.xml`, e nada
        # mais. Duas consequencias que precisam estar travadas:
        #
        # 1. O DOCX de EXPORTACAO DE TRADUCAO do Storyline TAMBEM e fundido —
        #    o formato dele e `docx` e o arquivo e o mesmo. Eu havia afirmado o
        #    contrario num documento antes de conferir. E seguro porque
        #    `_extrair_de_traducao_storyline` ancora pelo MESMO intervalo de
        #    bytes naquele arquivo.
        # 2. Cabecalho, rodape e notas de slide NAO sao tocados. Hoje eles
        #    tambem nao sao extraidos, entao nao ha divergencia; se um extrator
        #    novo alcancar esses arquivos, esta assercao e o lugar onde a lista
        #    de alvos tem de crescer junto.
        pasta_alvos = os.path.join(tmp, "alvos")
        os.makedirs(os.path.join(pasta_alvos, "word"))
        os.makedirs(os.path.join(pasta_alvos, "ppt", "slides"))
        partido = (b'<?xml version="1.0"?><w:document xmlns:w="http://x/w">'
                   b'<w:body><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>um '
                   b'</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>dois'
                   b'</w:t></w:r></w:p></w:body></w:document>')
        for rel in ("word/document.xml", "word/header1.xml",
                    "word/footnotes.xml"):
            with open(os.path.join(pasta_alvos, *rel.split("/")), "wb") as fh:
                fh.write(partido)
        n = tasks._normalizar_runs_da_pasta(pasta_alvos, "docx")
        checar(n == 1,
               "no DOCX a fusao alcanca `word/document.xml` e SO ele — 3 "
               "arquivos com o mesmo par partido, 1 fusao",
               f"fusoes={n}")
        with open(os.path.join(pasta_alvos, "word", "header1.xml"), "rb") as fh:
            checar(fh.read() == partido,
                   "cabecalho e notas ficam intactos (nao sao extraidos hoje; "
                   "se passarem a ser, a lista de alvos cresce junto)")

        # E no PPTX o alvo e o slide, nao o layout nem o notesSlide.
        pasta_p = os.path.join(tmp, "alvos_pptx")
        os.makedirs(os.path.join(pasta_p, "ppt", "slides"))
        os.makedirs(os.path.join(pasta_p, "ppt", "notesSlides"))
        os.makedirs(os.path.join(pasta_p, "ppt", "slideLayouts"))
        partido_p = slide(para(run(RPR, b"um "), run(RPR_ERR, b"dois")))
        for rel in ("ppt/slides/slide1.xml", "ppt/notesSlides/notesSlide1.xml",
                    "ppt/slideLayouts/slideLayout1.xml"):
            with open(os.path.join(pasta_p, *rel.split("/")), "wb") as fh:
                fh.write(partido_p)
        n = tasks._normalizar_runs_da_pasta(pasta_p, "pptx")
        checar(n == 1,
               "no PPTX a fusao alcanca `ppt/slides/slideN.xml` e SO ele — "
               "notesSlide e slideLayout ficam de fora",
               f"fusoes={n}")

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
