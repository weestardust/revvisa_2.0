"""
scripts/capturar.py
===================

Tira print de telas e grava em `capturas/`, para você VER o que o renderizador
enxerga — sem gastar um centavo de IA.

    python -m scripts.capturar https://exemplo.com/curso
    python -m scripts.capturar C:\\caminho\\do\\curso\\index.html
    python -m scripts.capturar https://exemplo.com/curso --telas 1-20
    python -m scripts.capturar C:\\pasta\\do\\curso --pasta

Para que serve
--------------
Duas perguntas que só a imagem responde:

1. **"O renderizador consegue ver esta tela?"** Curso feito em framework de
   componente (Livewire, React) costuma carregar o conteúdo DEPOIS do
   carregamento da página; a captura sai com a casca e o miolo em branco.
   Não dá para saber isso lendo código — tem de olhar.
2. **"É isto que a IA vai analisar?"** O que a IA recebe é exatamente este
   arquivo. Se a captura estiver ruim, o apontamento vai ser ruim.

Modos
-----
`--telas 1-20`  captura `<endereço>#1` até `#20`. Serve para curso de tela
                única que navega por `#numero` (o motor da Revvo faz isso).
                **Não é padrão** porque a maioria dos cursos ignora o `#`, e aí
                você teria 20 cópias da mesma tela.

`--pasta`       sobe um servidor local na pasta indicada e captura o
                `index.html`. Necessário porque muitos cursos quebram em
                `file://` (o navegador bloqueia `fetch` de arquivo local).

O que ele NÃO faz
-----------------
Não clica em nada, não preenche formulário, não avança de tela sozinho. Curso
de autoria (Storyline, Rise) avança por interação e vai render sempre a
primeira tela — isso é limitação de captura, não deste script; ver
`docs/requisitos/REQUISITOS-v2.3.md` §4.
"""

import argparse
import contextlib
import functools
import http.server
import os
import socket
import socketserver
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import renderizador  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA_SAIDA = os.path.join(RAIZ, "capturas")


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def _servidor(pasta: str):
    """
    Sobe um HTTP local na pasta, só em 127.0.0.1.

    Curso publicado costuma buscar arquivos por `fetch`, que o navegador
    bloqueia em `file://`. Servir por HTTP elimina a classe inteira de
    problema e não custa dependência nenhuma (é a stdlib).
    """
    porta = _porta_livre()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=pasta)

    class Silencioso(socketserver.TCPServer):
        allow_reuse_address = True

    servidor = Silencioso(("127.0.0.1", porta), handler)
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{porta}"
    finally:
        servidor.shutdown()
        servidor.server_close()


def _nome_seguro(rotulo: str) -> str:
    limpo = "".join(c if c.isalnum() or c in "-_ " else "_" for c in rotulo)
    return limpo.strip().replace(" ", "-")[:60] or "tela"


def main() -> int:
    p = argparse.ArgumentParser(
        description="Tira print de telas de um curso e grava em capturas/."
    )
    p.add_argument("alvo", help="endereço http(s), arquivo .html ou pasta")
    p.add_argument("--telas", metavar="N-M",
                   help="captura <alvo>#N ate #M (curso que navega por #numero)")
    p.add_argument("--pasta", action="store_true",
                   help="o alvo e uma pasta: sobe servidor local e abre index.html")
    args = p.parse_args()

    if not renderizador.disponivel():
        print("ERRO: nao encontrei o Microsoft Edge (nem Chrome) nesta maquina.")
        print("A captura de tela precisa de um navegador de verdade — um")
        print("renderizador que nao seja navegador mostraria uma tela que o")
        print("aluno nunca vera.")
        return 1

    os.makedirs(PASTA_SAIDA, exist_ok=True)

    with contextlib.ExitStack() as pilha:
        if args.pasta or os.path.isdir(args.alvo):
            pasta = os.path.abspath(args.alvo)
            if not os.path.isdir(pasta):
                print(f"ERRO: nao e uma pasta: {pasta}")
                return 1
            base = pilha.enter_context(_servidor(pasta))
            alvo = f"{base}/index.html"
            print(f"servindo {pasta} em {base}")
        elif os.path.isfile(args.alvo):
            alvo = "file:///" + os.path.abspath(args.alvo).replace("\\", "/")
        else:
            alvo = args.alvo

        if args.telas:
            try:
                ini, fim = (int(x) for x in args.telas.split("-", 1))
            except ValueError:
                print("ERRO: --telas espera algo como 1-20.")
                return 1
            enderecos = [(f"tela-{n:03d}", f"{alvo}#{n}") for n in range(ini, fim + 1)]
        else:
            enderecos = [("tela", alvo)]

        print(f"capturando {len(enderecos)} tela(s)...")
        detalhado = renderizador.renderizar_detalhado(enderecos)
        capturas = [(r, j) for r, j, _ in detalhado]
        cortes = {r: c for r, _, c in detalhado}

    if not capturas:
        print("\nNenhuma captura foi feita. Os motivos aparecem no log acima —")
        print("os mais comuns sao endereco fora do ar e pagina que carrega vazia")
        print("(conteudo que entra por JavaScript depois do carregamento).")
        return 1

    # Capturas identicas indicam que o `#numero` nao navega neste curso: em vez
    # de 20 telas, voce teria 20 copias da primeira. Dizer isso vale mais que
    # entregar 20 arquivos iguais sem comentario.
    vistos: dict[bytes, str] = {}
    repetidas = 0
    for rotulo, dados in capturas:
        destino = os.path.join(PASTA_SAIDA, f"{_nome_seguro(rotulo)}.jpg")
        with open(destino, "wb") as f:
            f.write(dados)
        marca = ""
        if dados in vistos:
            repetidas += 1
            marca = f"  (IDENTICA a {vistos[dados]})"
        else:
            vistos[dados] = rotulo
        corte = cortes.get(rotulo, 0.0)
        aviso = f"  [{corte*100:.0f}% do texto fora da imagem]" if corte > 0.05 else ""
        print(f"  {destino}  {len(dados)/1024:.0f} KB{marca}{aviso}")

    print(f"\n{len(capturas)} captura(s) em {PASTA_SAIDA}")
    print(f"{len(vistos)} distinta(s), {repetidas} repetida(s)")
    if repetidas:
        print("\nCapturas repetidas quase sempre significam que este curso NAO")
        print("navega por `#numero` — o navegador abriu a mesma tela toda vez.")
        print("Curso de autoria avanca por clique, e captura nao clica.")
    print("\nA pasta capturas/ e ignorada pelo Git: sao pedacos do curso do")
    print("cliente em forma de imagem.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
