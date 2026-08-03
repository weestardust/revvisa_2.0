"""
scripts/testar_renderizador.py
==============================

Testa a captura de tela por navegador headless (P3, fatia 1) — custo zero de
IA, sem chamar nenhuma API paga.

    python -m scripts.testar_renderizador

O que ESTE teste cobre, e o que ele NAO cobre
---------------------------------------------
Cobre o que se verifica sem navegador: deteccao do executavel, contrato com a
camada de IA, limites de configuracao, e — quando o Edge existe na maquina —
uma captura de verdade de uma pagina local controlada.

**Na CI (ubuntu-latest) nao ha Edge.** Entao as secoes que exigem navegador
sao PULADAS la, e isso e dito em voz alta na saida, com contagem separada.
Isso contraria a regra do `verificar_js.py` ("sem Node ele FALHA, nao pula"), e
a diferenca e deliberada: o Node e ferramenta de build, presente em qualquer
runner; o Edge e o navegador do usuario final, e exigi-lo na CI significaria
instalar um navegador a cada push para verificar um caminho que hoje e
opcional no produto. O que NAO se pode e fingir que rodou — daí a contagem
separada e o aviso.

Por que este modulo existe
--------------------------
O P3 ("renderizar a tela e revisar o que o aluno ve") era o item mais adiado
do projeto. O que estava faltando nao era o navegador — o `gerar-pdf.bat` ja
usava Edge headless desde 2026-07-30 — era alguem medir o que da e o que nao
da para fazer com ele. Ver `docs/requisitos/REQUISITOS-v2.3.md`.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import ia as svc_ia  # noqa: E402
from app.services import renderizador  # noqa: E402

_ok = 0
_falhas: list[str] = []
_pulados: list[str] = []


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


def pular(descricao: str, motivo: str) -> None:
    _pulados.append(descricao)
    print(f"  [PULA]  {descricao}")
    print(f"          {motivo}")


PAGINA = """<!doctype html><html><head><meta charset="utf-8">
<title>Tela de teste</title>
<style>body{margin:0;background:#0F2557;color:#fff;
font:700 64px sans-serif;display:grid;place-items:center;height:100vh}</style>
</head><body>TELA DE TESTE</body></html>"""


def main() -> int:
    print("=" * 70)
    print("CAPTURA DE TELA POR NAVEGADOR HEADLESS (P3)")
    print("=" * 70)

    # --- 1. Configuracao ---------------------------------------------------
    print("\n1. Configuracao e limites")
    checar(renderizador.LARGURA > 0 and renderizador.ALTURA > 0,
           "a janela tem tamanho definido",
           f"{renderizador.LARGURA}x{renderizador.ALTURA}")
    checar(renderizador.TIMEOUT_TELA > 0,
           "existe teto de tempo por tela",
           "sem ele, uma pagina que nunca carrega trava a revisao inteira — "
           "e o Celery deste projeto nao tem task_time_limit")
    checar(1 <= renderizador.QUALIDADE_JPEG <= 100,
           "a qualidade do JPEG e valida")
    checar(renderizador.ESPERA_APOS_CARGA >= 0,
           "existe espera apos o carregamento",
           "animacao de entrada e fonte web chegam DEPOIS do evento de carga")

    # JPEG, e nao PNG, e uma decisao de custo: precisa caber no teto por
    # imagem da camada de IA, e nao ha Pillow no projeto para reencodar.
    checar(renderizador.QUALIDADE_JPEG <= 90,
           "o JPEG nao e gravado em qualidade maxima",
           "PNG/JPEG-100 de 1366x768 passa de 1 MB e se aproxima do teto de "
           f"{svc_ia.MAX_BYTES_IMAGEM // 1024**2} MiB por imagem da camada de IA")

    # --- 2. Contrato com a camada de IA ------------------------------------
    print("\n2. Contrato com a camada de IA (o que o renderizador tem de produzir)")
    checar("image/jpeg" in svc_ia.MIMES_IMAGEM_ACEITOS,
           "o formato produzido (JPEG) e aceito pela camada de IA",
           "se um dia sair PNG, `MIMES_IMAGEM_ACEITOS` tem de continuar batendo")

    tela = svc_ia.Tela(identificador="1.1 Capa", imagem=b"\xff\xd8\xff\xdb" * 40,
                       mime="image/jpeg", textos=("um", "dois"))
    checar(tela.identificador == "1.1 Capa" and tela.mime == "image/jpeg",
           "uma Tela montada a partir de captura satisfaz a dataclass")

    # A validacao da camada de IA tem de aceitar o que sai daqui.
    try:
        svc_ia.validar_telas([tela])
        aceita = True
        erro = ""
    except Exception as e:  # pragma: no cover - so falha se o contrato mudar
        aceita, erro = False, str(e)
    checar(aceita, "a camada de IA aceita a Tela produzida pelo renderizador", erro)

    # --- 3. Deteccao do navegador ------------------------------------------
    print("\n3. Deteccao do navegador")
    caminho = renderizador.caminho_do_edge()
    checar(renderizador.disponivel() == (caminho is not None),
           "`disponivel()` concorda com `caminho_do_edge()`")
    if caminho:
        checar(os.path.isfile(caminho) or bool(caminho),
               f"navegador encontrado em {caminho}")

    # --- 4. Lista vazia nao sobe navegador ---------------------------------
    print("\n4. Lista vazia")
    checar(renderizador.renderizar([]) == [],
           "lista vazia devolve vazio SEM subir navegador",
           "subir Edge para nao capturar nada custa 1-3 segundos por revisao")

    # --- 5. Captura de verdade (exige navegador) ---------------------------
    print("\n5. Captura real (exige navegador nesta maquina)")
    if not caminho:
        pular("captura de uma pagina local",
              "Edge/Chrome nao encontrado. Na CI isto e esperado; na maquina "
              "de quem programa, instale o Edge para exercitar este caminho.")
        pular("endereco invalido e pulado, nao derruba o lote",
              "mesmo motivo.")
    else:
        pasta = tempfile.mkdtemp(prefix="teste_render_")
        arquivo = os.path.join(pasta, "tela.html")
        with open(arquivo, "w", encoding="utf-8") as f:
            f.write(PAGINA)
        url = "file:///" + arquivo.replace("\\", "/")

        capturas = renderizador.renderizar([("teste", url)])
        if checar(len(capturas) == 1, "a pagina local produziu uma captura"):
            rotulo, dados = capturas[0]
            checar(rotulo == "teste", "o rotulo volta junto com a imagem")
            checar(dados[:2] == b"\xff\xd8",
                   "a imagem e um JPEG de verdade (assinatura FF D8)")
            checar(len(dados) > 1000,
                   "a imagem tem conteudo",
                   f"{len(dados)} bytes")
            checar(len(dados) < svc_ia.MAX_BYTES_IMAGEM,
                   "a imagem cabe no teto por imagem da camada de IA",
                   f"{len(dados)/1024:.0f} KB de "
                   f"{svc_ia.MAX_BYTES_IMAGEM/1024**2:.0f} MiB")

        # Endereco invalido: PULA aquela tela, nao derruba as outras, e nunca
        # devolve a pagina de erro do navegador como se fosse tela do curso.
        mistura = renderizador.renderizar([
            ("quebrado", "http://127.0.0.1:9/nao-existe"),
            ("bom", url),
        ])
        checar([r for r, _ in mistura] == ["bom"],
               "endereco invalido e pulado; o bom continua sendo capturado",
               f"veio {[r for r, _ in mistura]} — a pagina de erro do "
               "navegador NAO pode virar 'tela do curso', ou a IA analisaria "
               "o erro do Edge como se fosse conteudo")

    # --- 6. Tela cortada por rolagem interna -------------------------------
    print("\n6. Tela com rolagem interna e DESCARTADA, nao analisada pela metade")
    checar(0 < renderizador.CORTE_QUE_INVALIDA < 1,
           "existe um limite de texto cortado que invalida a captura",
           f"{renderizador.CORTE_QUE_INVALIDA:.0%}")

    if not caminho:
        pular("captura de tela com rolagem interna",
              "sem navegador nesta maquina.")
    else:
        pasta = tempfile.mkdtemp(prefix="teste_corte_")
        # Tela cujo texto NAO cabe: container de 100px com 3000px de conteudo.
        # E o caso real medido no curso da CAIXA, onde a tela de relatorio
        # esconde 97% do proprio texto abaixo da area visivel.
        rola = os.path.join(pasta, "rola.html")
        with open(rola, "w", encoding="utf-8") as f:
            f.write(
                "<!doctype html><meta charset='utf-8'><body style='margin:0'>"
                "<div style='height:100px;overflow:auto'>"
                + ("<p>linha de texto que nao cabe na area visivel</p>" * 120)
                + "</div></body>"
            )
        url_rola = "file:///" + rola.replace("\\", "/")

        cortadas = renderizador.renderizar_detalhado([("cortada", url_rola)])
        checar(cortadas == [],
               "tela que esconde a maior parte do texto NAO vira captura",
               "analisar 3% de uma tela e pior que nao analisar: a IA apontaria "
               "o que nao esta la e deixaria passar o que esta")

        # A tela normal continua passando — o limite nao pode barrar todo mundo.
        normal = os.path.join(pasta, "normal.html")
        with open(normal, "w", encoding="utf-8") as f:
            f.write(PAGINA)
        url_normal = "file:///" + normal.replace("\\", "/")
        oks = renderizador.renderizar_detalhado([("normal", url_normal)])
        checar(len(oks) == 1 and oks[0][2] <= renderizador.CORTE_QUE_INVALIDA,
               "tela sem rolagem interna passa normalmente",
               f"veio {[(r, round(c, 3)) for r, _, c in oks]}")

        # `renderizar` continua devolvendo pares, para nao quebrar quem usa.
        pares = renderizador.renderizar([("normal", url_normal)])
        checar(len(pares) == 1 and len(pares[0]) == 2,
               "`renderizar` mantem o formato (rotulo, imagem)")

    # --- 7. Renderizacao de um pacote ja extraido --------------------------
    print("\n7. Pacote extraido: uma pagina por tela, ou sondagem por #N")
    pasta = tempfile.mkdtemp(prefix="teste_pacote_")

    checar(renderizador._paginas_do_pacote(pasta) == [],
           "pasta sem .html nao tem tela para renderizar")

    # Pacote de VARIAS paginas: cada .html e uma tela.
    for i in range(1, 4):
        with open(os.path.join(pasta, f"tela{i}.html"), "w", encoding="utf-8") as f:
            f.write(f"<!doctype html><meta charset='utf-8'><h1>Tela {i}</h1>")
    with open(os.path.join(pasta, "index.html"), "w", encoding="utf-8") as f:
        f.write("<!doctype html><meta charset='utf-8'><h1>Entrada</h1>")

    paginas = renderizador._paginas_do_pacote(pasta)
    checar(len(paginas) == 4, "as 4 paginas foram encontradas", str(paginas))
    checar(paginas[0].endswith("index.html"),
           "`index.html` vem primeiro — e a porta de entrada do curso")

    if not caminho:
        pular("renderizar um pacote de varias paginas", "sem navegador aqui.")
        pular("teto de telas respeitado", "sem navegador aqui.")
    else:
        telas = renderizador.renderizar_pacote(pasta, maximo=10)
        checar(len(telas) == 4,
               "pacote de 4 paginas produz 4 telas",
               f"veio {len(telas)}: {[r for r, _ in telas]}")
        checar(all(j[:2] == b"\xff\xd8" for _, j in telas),
               "todas as telas sao JPEG")

        # O teto corta, e o corte precisa ser respeitado: 173 telas a US$0,0077
        # e uma conta bem diferente de 60.
        poucas = renderizador.renderizar_pacote(pasta, maximo=2)
        checar(len(poucas) == 2,
               "o teto de telas e respeitado",
               f"veio {len(poucas)}")

        # Tela enxuta NAO pode ser confundida com pagina que nao carregou.
        # O guarda de "vazia" ja descartou uma tela legitima com 9 caracteres.
        magra = tempfile.mkdtemp(prefix="teste_magra_")
        with open(os.path.join(magra, "fim.html"), "w", encoding="utf-8") as f:
            f.write("<!doctype html><meta charset='utf-8'><h1>Parabéns!</h1>")
        checar(len(renderizador.renderizar_pacote(magra, maximo=5)) == 1,
               "tela com pouco texto e capturada, nao descartada como vazia",
               "'vazia' e zero texto E zero imagem — nao 'pouco texto'")

        # Pagina realmente vazia continua sendo recusada.
        oca = tempfile.mkdtemp(prefix="teste_oca_")
        with open(os.path.join(oca, "oca.html"), "w", encoding="utf-8") as f:
            f.write("<!doctype html><meta charset='utf-8'><body></body>")
        checar(renderizador.renderizar_pacote(oca, maximo=5) == [],
               "pagina sem texto e sem imagem continua recusada")

    print("\n" + "=" * 70)
    total = _ok + len(_falhas)
    if _falhas:
        print(f"{_ok} de {total} OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"{_ok} verificacoes OK.")
    if _pulados:
        print(f"{len(_pulados)} PULADA(S) por falta de navegador nesta maquina:")
        for p in _pulados:
            print(f"   - {p}")
        print("Isto NAO e um verde completo: o caminho que fala com o")
        print("navegador nao foi exercitado aqui.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
