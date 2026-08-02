"""
scripts/testar_baixador.py
==========================

Testa a entrada por ENDERECO WEB (Fase 2) — custo zero e **sem rede**.

    python -m scripts.testar_baixador

Por que existe
--------------
`app/services/baixador.py` e o primeiro ponto do sistema em que o SERVIDOR faz
requisicao para um endereco que o USUARIO forneceu. Sem trava, isso e um SSRF:
bastaria pedir `http://169.254.169.254/...` para o servidor ler credenciais de
nuvem e devolve-las dentro do relatorio, ou `http://localhost:6379` para falar
com o Redis da propria maquina.

A parte mais importante daqui e a secao 1. As demais conferem que o pacote
montado sai coerente — caminho dentro do zip, escopo do que e baixado e nome
de exibicao.

Nao faz nenhuma requisicao de rede: os enderecos recusados sao rejeitados
ANTES de conectar (que e justamente o ponto), e o resto e funcao pura. Isso
mantem a verificacao valida numa CI sem saida para a internet.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.api.routers.upload import _nome_a_partir_da_url  # noqa: E402
from app.services.baixador import (  # noqa: E402
    ErroDownload,
    _conferir_endereco,
    _e_baixavel,
    _nome_interno,
    _normalizar,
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


def main() -> int:
    print("=" * 70)
    print("ENTRADA POR ENDERECO WEB (Fase 2) - CUSTO ZERO, SEM REDE")
    print("=" * 70)

    # ------------------------------------------------------------ 1. SSRF
    print("\n1. SSRF - ENDERECOS QUE O SERVIDOR NAO PODE BUSCAR")
    recusar = [
        ("loopback por nome", "http://localhost:6379/"),
        ("loopback por IP", "http://127.0.0.1/admin"),
        ("metadados de nuvem", "http://169.254.169.254/latest/meta-data/"),
        ("rede privada 192.168", "http://192.168.0.1/"),
        ("rede privada 10.x", "http://10.0.0.5/interno"),
        ("rede privada 172.16", "http://172.16.0.1/"),
        ("IPv6 loopback", "http://[::1]/"),
        ("esquema file", "file:///etc/passwd"),
        ("esquema ftp", "ftp://exemplo.com/curso"),
        ("esquema gopher", "gopher://exemplo.com/"),
    ]
    for descricao, url in recusar:
        try:
            _conferir_endereco(url)
            checar(False, f"recusa {descricao}", f"ACEITOU {url}")
        except ErroDownload as e:
            checar(True, f"recusa {descricao}", str(e)[:64])
        except Exception as e:  # resolucao pode falhar; recusar tambem serve
            checar(True, f"recusa {descricao}", f"{type(e).__name__}")

    # A mensagem precisa explicar, nao so negar: quem digitou um endereco
    # interno por engano tem de entender por que foi recusado.
    try:
        _conferir_endereco("http://127.0.0.1/x")
    except ErroDownload as e:
        checar(
            "interno" in str(e).lower(),
            "a recusa EXPLICA o motivo (nao so nega)",
            str(e)[:70],
        )

    # ------------------------------------------------------ 2. ESCOPO
    print("\n2. O QUE ENTRA E O QUE FICA DE FORA")
    base = "http://site.com/CAIXA/curso/v02/"
    dentro = [
        ("pagina irma", "http://site.com/CAIXA/curso/v02/tela2.html"),
        ("script em subpasta", "http://site.com/CAIXA/curso/v02/js/engine.js"),
        ("dados json", "http://site.com/CAIXA/curso/v02/dados/config.json"),
    ]
    fora = [
        ("outro host", "http://outro.com/CAIXA/curso/v02/x.js"),
        ("versao anterior do curso", "http://site.com/CAIXA/curso/v01/config.js"),
        ("raiz do site", "http://site.com/index.html"),
        ("imagem (nao e revisada)", "http://site.com/CAIXA/curso/v02/img/foto.png"),
        ("video (peso sem revisao)", "http://site.com/CAIXA/curso/v02/v/aula.mp4"),
        ("folha de estilo", "http://site.com/CAIXA/curso/v02/css/estilo.css"),
    ]
    for descricao, url in dentro:
        checar(_e_baixavel(url, base), f"baixa {descricao}")
    for descricao, url in fora:
        checar(not _e_baixavel(url, base), f"NAO baixa {descricao}", url)

    # ------------------------------------------------- 3. CAMINHO NO ZIP
    print("\n3. CAMINHO DENTRO DO PACOTE")
    casos = [
        ("http://site.com/CAIXA/curso/v02/", "index.html"),
        ("http://site.com/CAIXA/curso/v02/config.js", "config.js"),
        ("http://site.com/CAIXA/curso/v02/js/engine.js", "js/engine.js"),
    ]
    for url, esperado in casos:
        obtido = _nome_interno(url, base)
        checar(obtido == esperado, f"{url[30:]} -> {esperado}", f"obtido={obtido!r}")

    # O nome vem de URL informada pelo usuario e vira caminho de arquivo
    # dentro do zip: nao pode escapar da raiz.
    escapes = [
        "http://site.com/CAIXA/curso/v02/../../../etc/passwd",
        "http://site.com/CAIXA/curso/v02/a/../../b.js",
    ]
    for url in escapes:
        nome = _nome_interno(url, base)
        checar(
            ".." not in nome and not nome.startswith("/"),
            "caminho nao escapa da raiz do zip",
            f"{url} -> {nome!r}",
        )

    # ------------------------------------------------- 4. NORMALIZACAO
    print("\n4. NORMALIZACAO E NOME DE EXIBICAO")
    checar(
        _normalizar("http://s.com/a#topo") == _normalizar("http://s.com/a#fim"),
        "fragmento nao faz baixar a mesma pagina duas vezes",
    )
    checar(
        _normalizar("http://s.com") == "http://s.com/",
        "raiz sem caminho vira '/'",
        _normalizar("http://s.com"),
    )

    nomes = [
        ("http://somosrevvo.kinghost.net/CAIXA/proficiencia/gov/v02",
         "somosrevvo.kinghost.net-v02.zip"),
        ("https://builder.revvo.com.br/preview/project/425/public",
         "builder.revvo.com.br-public.zip"),
    ]
    for url, esperado in nomes:
        obtido = _nome_a_partir_da_url(url)
        checar(obtido == esperado, f"nome de exibicao: {esperado}", f"obtido={obtido!r}")

    checar(
        _nome_a_partir_da_url("http://s.com/a b/c;d").endswith(".zip")
        and " " not in _nome_a_partir_da_url("http://s.com/a b/c;d"),
        "nome de exibicao e sanitizado (vai para Content-Disposition)",
        _nome_a_partir_da_url("http://s.com/a b/c;d"),
    )

    # --------------------------------------------- 5. BUILDER DA REVVO
    print("\n5. RECONHECEDOR DO BUILDER (temporario)")
    from app.services.baixador import (
        _RE_BUILDER_PROJETO,
        _paginas_do_builder,
    )

    checar(
        bool(_RE_BUILDER_PROJETO.match(
            "https://builder.revvo.com.br/preview/project/426/public")),
        "reconhece a URL de projeto do Builder",
    )
    for url in [
        "https://builder.revvo.com.br/preview/get_page_content/pt-BR/1.html",
        "https://outro.com/preview/project/426/public",
    ]:
        checar(not _RE_BUILDER_PROJETO.match(url),
               f"NAO reconhece {url[:46]}…")

    # O snapshot vem embrulhado em lista pelo formato do Livewire, e as
    # entradas tem mais campos do que interessa aqui.
    import html as _h
    import json as _j

    snapshot = _j.dumps({"data": {"previewPages": [[
        [{"id": 2233, "title": "Mod02-00", "sequence": 1}],
        [{"id": 2234, "title": "Mod02-01", "sequence": 2}],
    ], {"s": "arr"}]}})
    html_falso = f'<div wire:snapshot="{_h.escape(snapshot, quote=True)}"></div>'
    checar(
        _paginas_do_builder(html_falso) == ["2233", "2234"],
        "extrai os ids das paginas do snapshot",
        f"obtido={_paginas_do_builder(html_falso)}",
    )

    # Se o Builder mudar o formato, o baixador nao pode derrubar a revisao:
    # devolve vazio e segue pelo caminho generico.
    for descricao, html in [
        ("sem snapshot", "<div>nada aqui</div>"),
        ("snapshot ilegivel", '<div wire:snapshot="{quebrado"></div>'),
        ("snapshot sem previewPages", '<div wire:snapshot="{&quot;data&quot;:{}}"></div>'),
    ]:
        checar(_paginas_do_builder(html) == [],
               f"devolve vazio (nao quebra) quando {descricao}")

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
