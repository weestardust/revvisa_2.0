"""
scripts/verificar_js.py
=======================

Confere a SINTAXE do JavaScript das telas — os arquivos `app/static/*.js` e
qualquer bloco `<script>` inline que sobre nos `.html`. Custo zero, na CI.

    python -m scripts.verificar_js

Por que existe
--------------
Encontrado em 2026-08-01, do jeito mais caro: **ninguem conseguia logar**. A
causa era um comentario HTML dentro de um template literal:

    <!-- Sem cor de borda: `border-color` nasce em `currentColor` ... -->

A crase em volta do nome da propriedade **fecha o template literal**. A string
acabou ali, o resto do arquivo virou lixo sintatico, e o navegador descartou o
bloco `<script>` INTEIRO. Nenhum `addEventListener` chegou a ser registrado,
entao o `<form id="form-login">` voltou ao envio nativo do navegador: a pagina
recarregava com `?` na URL e nada acontecia.

O sintoma na tela nao tinha nenhuma relacao com a linha quebrada, que fica ~2000
linhas depois do login, num trecho que so roda no parecer andragogico.

As 763 verificacoes da CI passavam verdes. Nenhuma delas olha o JavaScript:
`verificar_nomes.py` varre a arvore sintatica de `app/`, mas so o Python. E a
mesma familia do `NameError` de 2026-07-31, com um agravante — la o defeito
derrubava UMA rota quando a linha executava; aqui o script nem chega a executar,
e a aplicacao inteira morre de uma vez.

O que ele NAO cobre (de proposito)
----------------------------------
- **So sintaxe.** `null.foo` continua passando; isso e trabalho de teste, nao de
  parser. O que se compra aqui e a garantia de que o arquivo CARREGA.
- **Um arquivo/bloco por vez.** Nome declarado duas vezes em unidades diferentes
  nao e visto. Hoje ha um `.js` so; se passarem a ser varios interdependentes,
  isto vira limitacao real.
- `node --check` avalia como script CommonJS. A diferenca pratica para um script
  de navegador e `return` no topo do arquivo, que o Node aceita e o navegador
  recusa. Nao vale um parser proprio para isso.

Depende do Node
---------------
E a unica dependencia externa da CI que nao vem do `requirements.txt`. O runner
`ubuntu-latest` ja traz o Node instalado; localmente, qualquer versao recente
serve (usamos so o `--check`).

**Sem Node, este script FALHA em vez de pular.** Verificacao que nao verificou
nao pode imprimir verde — foi exatamente essa leitura ("passou, entao esta bom")
que deixou o defeito do login chegar ao navegador.
"""

import os
import re
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA_ESTATICA = os.path.join(RAIZ, "app", "static")

# Bloco <script> SEM atributo `src` (os com src apontam para arquivo externo,
# que nao temos). Captura os atributos junto para reconhecer `type="module"`.
_RE_SCRIPT = re.compile(
    r"<script(?![^>]*\bsrc=)([^>]*)>(.*?)</script>",
    re.S | re.I,
)

_RE_TIPO_MODULO = re.compile(r'type\s*=\s*["\']module["\']', re.I)


def _telas() -> list[str]:
    if not os.path.isdir(PASTA_ESTATICA):
        return []
    return sorted(
        os.path.join(PASTA_ESTATICA, a)
        for a in os.listdir(PASTA_ESTATICA)
        if a.lower().endswith((".html", ".htm"))
    )


def _arquivos_js() -> list[str]:
    """
    Os `.js` de `app/static/`.

    Existe desde 2026-08-04 (SEG-7): o JavaScript da tela saiu do bloco inline
    para `app.js`, e este script FALHAVA quando nao achava bloco inline nenhum —
    a trava contra varredura vazia teria acusado a extracao como defeito. A trava
    continua, agora contando as duas formas juntas.
    """
    if not os.path.isdir(PASTA_ESTATICA):
        return []
    return sorted(
        os.path.join(PASTA_ESTATICA, a)
        for a in os.listdir(PASTA_ESTATICA)
        if a.lower().endswith(".js")
    )


def _node_disponivel() -> str | None:
    """Devolve a versao do Node, ou None se ele nao estiver no PATH."""
    try:
        r = subprocess.run(
            ["node", "--version"], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _conferir_bloco(codigo: str, linha_inicial: int, modulo: bool) -> str | None:
    """
    Roda `node --check` num bloco. Devolve None se OK, ou a mensagem de erro.

    O bloco vai para o arquivo temporario precedido de linhas em branco ate a
    posicao que ele ocupa no HTML. Assim a linha que o Node reporta e a linha
    do `.html` de verdade — sem isso, o numero se refere ao trecho extraido e
    quem le tem de fazer a conta na mao, que foi o que atrasou o diagnostico
    do defeito do login.

    O numero fica exato; o do Node nem sempre. Ele aponta onde DESISTE de
    parsear, que pode ser uma linha antes da crase perdida (medido: crase na
    2977, reportado 2976). Serve para chegar perto, nao para apontar o dedo.
    """
    sufixo = ".mjs" if modulo else ".js"
    conteudo = "\n" * (linha_inicial - 1) + codigo

    tmp = tempfile.NamedTemporaryFile(
        "w", suffix=sufixo, encoding="utf-8", delete=False, newline="\n"
    )
    try:
        tmp.write(conteudo)
        tmp.close()
        r = subprocess.run(
            ["node", "--check", tmp.name], capture_output=True, text=True, timeout=120
        )
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass

    if r.returncode == 0:
        return None

    # O Node repete o caminho do temporario em varias linhas do stack; trocar
    # pelo nome real evita mandar quem le para um arquivo que ja foi apagado.
    return (r.stderr or r.stdout).replace(tmp.name, "<tela>").strip()


def main() -> int:
    print("=" * 70)
    print("SINTAXE DO JAVASCRIPT DAS TELAS - CUSTO ZERO")
    print("=" * 70)

    versao = _node_disponivel()
    if versao is None:
        print("\n  ERRO: `node` nao encontrado no PATH.")
        print("  Esta verificacao usa apenas `node --check` (nao instala nada,")
        print("  nao acessa a rede). Instale o Node ou remova este passo da CI —")
        print("  o que nao vale e imprimir verde sem ter verificado.")
        print("=" * 70)
        return 1

    telas = _telas()
    if not telas:
        # Mesma trava do `testar_rotas.py`: varredura que nao acha nada passaria
        # com zero verificacoes, que e o pior resultado possivel.
        print(f"\n  ERRO: nenhuma tela encontrada em {PASTA_ESTATICA}")
        print("=" * 70)
        return 1

    print(f"\n  Node {versao}")

    falhas: list[str] = []
    blocos_total = 0

    # Arquivos .js primeiro: desde o SEG-7 e onde o JavaScript da tela mora.
    for caminho in _arquivos_js():
        with open(caminho, encoding="utf-8") as f:
            codigo = f.read()
        rel = os.path.relpath(caminho, RAIZ).replace(os.sep, "/")
        blocos_total += 1
        # `linha_inicial=1`: o arquivo e o proprio codigo, sem deslocamento.
        erro = _conferir_bloco(codigo, 1, modulo=caminho.endswith(".mjs"))
        if erro:
            falhas.append(f"{rel}:\n{erro}")
        print(f"    {rel}: arquivo ({codigo.count(chr(10)) + 1} linhas)")

    for caminho in telas:
        with open(caminho, encoding="utf-8") as f:
            html = f.read()

        rel = os.path.relpath(caminho, RAIZ).replace(os.sep, "/")
        blocos = 0

        for m in _RE_SCRIPT.finditer(html):
            atributos, codigo = m.group(1), m.group(2)
            if not codigo.strip():
                continue
            blocos += 1
            blocos_total += 1

            # Linha do HTML onde o codigo do bloco comeca.
            linha_inicial = html.count("\n", 0, m.start(2)) + 1
            modulo = bool(_RE_TIPO_MODULO.search(atributos))

            erro = _conferir_bloco(codigo, linha_inicial, modulo)
            if erro:
                falhas.append(f"{rel} (bloco iniciado na linha {linha_inicial}):\n{erro}")

        print(f"    {rel}: {blocos} bloco(s) inline")

    print(f"\n  {len(telas)} tela(s), {len(_arquivos_js())} arquivo(s) .js, "
          f"{blocos_total} unidade(s) de script\n")

    if blocos_total == 0:
        print("  ERRO: nenhum JavaScript encontrado — nem arquivo .js em")
        print("  app/static/, nem bloco <script> inline. A varredura")
        print("  provavelmente parou de funcionar: desde 2026-08-04 o JS da tela")
        print("  vive em app/static/app.js, e ele existe.")
        print("=" * 70)
        return 1

    if falhas:
        print(f"  {len(falhas)} BLOCO(S) COM ERRO DE SINTAXE:")
        for f_ in falhas:
            print(f"\n    - {f_}")
        print("\n  Um erro de sintaxe descarta o bloco <script> INTEIRO: nenhum")
        print("  listener e registrado e a tela para de responder por completo.")
        print("  Causa recorrente: crase dentro de template literal (inclusive")
        print("  dentro de comentario HTML gerado).")
        print("=" * 70)
        return 1

    print("  Todos os blocos carregam.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
