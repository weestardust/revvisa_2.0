"""
scripts/testar_integridade.py
=============================

Testa a verificacao estatica de integridade do pacote (P6.2) — custo zero.

    python -m scripts.testar_integridade

O que este teste protege
------------------------
Aqui o risco NAO e deixar de achar: e achar demais. Um SCORM real tem caminho
montado em JavaScript, biblioteca de terceiros e link externo aos montes. Uma
verificacao barulhenta ensina o revisor a ignorar a secao inteira — e uma
secao ignorada e pior do que ausente, porque da a impressao de que alguem
conferiu.

Por isso metade das verificacoes abaixo confere o que NAO deve ser apontado.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import integridade  # noqa: E402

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


def secao(titulo: str) -> None:
    print(f"\n--- {titulo} " + "-" * max(0, 62 - len(titulo)))


def montar_pacote(pasta: str) -> None:
    os.makedirs(os.path.join(pasta, "midia"), exist_ok=True)
    os.makedirs(os.path.join(pasta, "js"), exist_ok=True)

    with open(os.path.join(pasta, "index.html"), "w", encoding="utf-8") as fh:
        fh.write("""
        <html><body>
          <img src="midia/logo.png">
          <img src="midia/ausente.png">
          <video src="midia/vazio.mp4"></video>
          <a href="pagina2.html">ir</a>
          <a href="pagina-que-nao-existe.html">quebrado</a>
          <a href="#secao-boa">ancora ok</a>
          <a href="#secao-fantasma">ancora quebrada</a>
          <a href="#">nao navega</a>
          <a href="https://revvo.com.br">externo</a>
          <a href="mailto:x@y.com">email</a>
          <img src="${caminho}/x.png">
          <div id="secao-boa">conteudo</div>
          <button onclick="iniciar()">ok</button>
          <button onclick="naoExiste()">quebrado</button>
          <button onclick="window.print()">imprimir</button>
          <button onclick="player.play()">metodo</button>
        </body></html>
        """)
    with open(os.path.join(pasta, "pagina2.html"), "w", encoding="utf-8") as fh:
        fh.write("<html><body>ok</body></html>")
    with open(os.path.join(pasta, "js", "app.js"), "w", encoding="utf-8") as fh:
        fh.write("function iniciar(){ return 1; }\n")
    with open(os.path.join(pasta, "midia", "logo.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + b"x" * 50)
    open(os.path.join(pasta, "midia", "vazio.mp4"), "wb").close()


def teste_acha_o_que_deve() -> list[dict]:
    secao("1. Acha o que esta de fato quebrado")

    with tempfile.TemporaryDirectory() as pasta:
        montar_pacote(pasta)
        achados = integridade.verificar_pacote(pasta)

    trechos = {a["trecho_original"] for a in achados}
    checar("midia/ausente.png" in trechos, "imagem inexistente e apontada", str(trechos))
    checar("pagina-que-nao-existe.html" in trechos, "pagina inexistente e apontada")
    checar("#secao-fantasma" in trechos, "ancora orfa e apontada")
    checar("naoExiste()" in trechos, "handler chamando funcao inexistente e apontado")
    checar("vazio.mp4" in trechos, "midia com 0 byte e apontada")
    return achados


def teste_nao_acha_o_que_nao_deve(achados: list[dict]) -> None:
    secao("2. NAO aponta o que nao pode ser julgado estaticamente")

    trechos = {a["trecho_original"] for a in achados}
    for alvo, motivo in (
        ("midia/logo.png", "arquivo que existe"),
        ("pagina2.html", "pagina que existe"),
        ("#secao-boa", "ancora com id correspondente"),
        ("#", "link '#' (idioma de nao-navega)"),
        ("https://revvo.com.br", "link externo (nao da para conferir sem rede)"),
        ("mailto:x@y.com", "mailto"),
        ("${caminho}/x.png", "caminho montado por template"),
        ("iniciar()", "funcao que existe em js/app.js"),
        ("window.print()", "global do navegador"),
        ("player.play()", "metodo de objeto"),
    ):
        checar(alvo not in trechos, f"nao aponta {motivo}", str(trechos))


def teste_formato(achados: list[dict]) -> None:
    secao("3. Formato do apontamento")

    checar(all(a["escopo"] == "Interface" for a in achados),
           "todo apontamento nasce com escopo Interface (dono e o tecnico/DG)")
    checar(all(a["objetivo"] is False for a in achados),
           "nenhum e objetivo — nao ha texto substituto a aplicar")
    checar(all(a["justificativa"].startswith("[Integridade]") for a in achados),
           "a justificativa se identifica como verificacao de integridade")
    checar(all(a["severidade"] == "Alta" for a in achados),
           "severidade Alta: recurso quebrado impede o uso do curso")
    checar(all(a["sugestao"] == "" for a in achados),
           "sem sugestao de texto — a correcao e repor arquivo/definir funcao")


def teste_pacote_saudavel() -> None:
    secao("4. Pacote integro nao gera ruido")

    with tempfile.TemporaryDirectory() as pasta:
        with open(os.path.join(pasta, "index.html"), "w", encoding="utf-8") as fh:
            fh.write('<html><body><a href="#x">ok</a><div id="x">y</div></body></html>')
        achados = integridade.verificar_pacote(pasta)
    checar(achados == [], "pacote sem problema devolve lista vazia", str(achados))

    with tempfile.TemporaryDirectory() as pasta:
        checar(integridade.verificar_pacote(pasta) == [],
               "pasta vazia nao quebra e nao aponta nada")


def teste_duplicidade() -> None:
    secao("5. A mesma quebra nao e apontada duas vezes")

    with tempfile.TemporaryDirectory() as pasta:
        with open(os.path.join(pasta, "index.html"), "w", encoding="utf-8") as fh:
            fh.write('<img src="x.png"><img src="x.png"><img src="x.png">')
        achados = integridade.verificar_pacote(pasta)
    checar(len(achados) == 1,
           "tres referencias ao mesmo arquivo ausente viram UM apontamento",
           str(len(achados)))


def main() -> int:
    print("=" * 70)
    print("TESTE DA VERIFICACAO DE INTEGRIDADE (P6.2) — CUSTO ZERO")
    print("=" * 70)

    achados = teste_acha_o_que_deve()
    teste_nao_acha_o_que_nao_deve(achados)
    teste_formato(achados)
    teste_pacote_saudavel()
    teste_duplicidade()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{len(_falhas)} VERIFICACAO(OES) FALHARAM de {_ok + len(_falhas)}:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    print()
    print("Lembrete: isto NAO e QA funcional. Nao executa o curso, nao clica em")
    print("botao e nao fala com o LMS — ver P6.4 (decisao de produto pendente).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
