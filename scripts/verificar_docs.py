"""
scripts/verificar_docs.py
=========================

Duas conferencias de documentacao, custo zero, pensadas para a CI:

1. todo link entre documentos aponta para arquivo que existe;
2. nenhum documento VIVO afirma uma contagem de verificacoes sem data (DOC-2).

    python -m scripts.verificar_docs

Por que existe
--------------
Os documentos se referenciam muito: o `BACKLOG.md` cita 13 arquivos de
requisitos, o `CLAUDE.md` cita 6, e os proprios requisitos se citam entre si.
Link quebrado em markdown **nao falha em lugar nenhum** — o arquivo continua
abrindo, o texto continua legivel, e so quem clica descobre. Foi exatamente o
risco de mover os requisitos para `docs/requisitos/` (2026-08-01): 43
referencias em 15 arquivos, todas silenciosas se erradas.

Verifica apenas links RELATIVOS a arquivos do repositorio. URLs externas ficam
de fora de proposito: conferi-las exigiria rede, tornaria a verificacao lenta e
faria a CI falhar por causa de um site de terceiro fora do ar.

A contagem de verificacoes (DOC-2, acrescentado em 2026-08-03)
--------------------------------------------------------------
As contagens divergiram QUATRO vezes em uma semana, e em 2026-08-03 os rotulos
dos passos da CI estavam errados em quatro passos ao mesmo tempo (rotas 38 quando
eram 40, custos 54 quando eram 58, cobertura 38 quando eram 40, renderizador 17
quando eram 29). Numero de verificacao e a afirmacao que envelhece mais rapido
neste projeto: ele muda a cada script novo, e nada falha quando o texto fica
para tras.

A regra: nos documentos VIVOS (os que descrevem o estado de hoje), um numero de
verificacao so pode aparecer **ao lado de uma data** ou **apontando para o
CLAUDE.md**, que e a fonte unica. Sem data, o numero afirma o presente e apodrece
em silencio; com data, ele afirma o passado e continua verdadeiro para sempre.

Os adendos datados de `docs/requisitos/` ficam **fora** desta regra de proposito:
eles sao registro imutavel, o numero deles JA e datado pelo cabecalho do arquivo,
e reescrever historico para satisfazer um lint seria o inverso do que o lint quer.
"""

import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Documentos VIVOS: descrevem o estado de hoje e sao reescritos a cada entrega.
# Historico datado (docs/requisitos/REQUISITOS-*.md) nao entra — ver docstring.
_DOCS_VIVOS = (
    "CLAUDE.md",
    "docs/LEIA-ME.md",
    "docs/produto/BACKLOG.md",
    "docs/produto/CADERNO-DEFINITIVO.md",
    "docs/produto/RELATORIO-EXECUTIVO.md",
    "docs/produto/RESUMO-E-CUSTOS.md",
    "docs/requisitos/LEIA-ME.md",
    "docs/tecnico/PLANO-EVOLUCAO.md",
)

# O CLAUDE.md e a FONTE da contagem: e o unico documento vivo onde o numero pode
# aparecer cru, porque e para ele que os outros apontam.
_FONTE_DA_CONTAGEM = "CLAUDE.md"

# Duas formas de afirmar contagem, e a segunda foi encontrada porque o autoteste
# a exigiu: as tabelas escrevem `testar_rotas.py` (38) — numero SEM a palavra
# "verificacao" ao lado. Um lint que so procurasse a primeira forma passaria
# verde exatamente sobre a tabela que mais divergiu.
_RE_CONTAGEM = re.compile(
    r"\d[\d. ]*\s*(?:verifica|asser)"                     # "38 verificacoes"
    r"|(?:testar|verificar)_\w+(?:\.py)?`?\s*\(\s*\d",     # "testar_rotas.py (38)"
    re.IGNORECASE,
)

# Data ISO na mesma linha transforma "afirmacao de estado" em "registro datado".
_RE_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")


def _imprimivel(texto: str) -> str:
    """
    Reduz o texto ao que o terminal de quem roda consegue escrever.

    O console do Windows abre em cp1252, e este lint ecoa o CONTEUDO do documento
    — que tem acento e emoji. Sem isto, o script morre com `UnicodeEncodeError` ao
    tentar mostrar o achado: falharia por nao conseguir falar do defeito, o que
    seria lido como defeito dele proprio.
    """
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    return texto.encode(enc, errors="replace").decode(enc, errors="replace")


def _contagem_sem_data(linha: str) -> bool:
    """Verdadeiro quando a linha afirma uma contagem sem ancora que a proteja."""
    if not _RE_CONTAGEM.search(linha):
        return False
    if _RE_DATA.search(linha):
        return False              # datado: afirma o passado, nao apodrece
    if "CLAUDE.md" in linha:
        return False              # aponta para a fonte unica
    return True


def _autoteste() -> list[str]:
    """
    Prova que a regra da contagem ainda enxerga o defeito que existe para pegar.

    Roda ANTES da varredura pelo mesmo motivo do `verificar_html_seguro`: um lint
    que parou de reconhecer o padrao imprime verde, o que e pior que nao existir.
    """
    casos = [
        ("| `testar_rotas.py` (38) | toda rota GET responde |", True),
        ("`testar_auth.py`, **96 verificações** de custo zero", True),
        ("Ver as 49 asserções do fluxo", True),
        ("Em 2026-08-02 eram 1.018 verificações somadas", False),
        ("Contagem por script: ver a secao CI do CLAUDE.md", False),
        ("As verificações de custo zero rodam a cada push", False),
        ("o BACKLOG.md cita 13 arquivos de requisitos", False),
    ]
    falhas = []
    for texto, esperado in casos:
        obtido = _contagem_sem_data(texto)
        if obtido != esperado:
            falhas.append(
                f"autoteste: esperava acusar={esperado}, obtive={obtido} em {texto!r}"
            )
    return falhas

# Link markdown `[texto](destino)`. O destino para na primeira parentese, o que
# basta: nenhum caminho do projeto tem parentese no nome.
_RE_LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

# Pastas que nao sao documentacao nossa.
_IGNORAR = {".git", ".venv", "node_modules", "__pycache__", ".github"}

# Destinos que nao sao arquivo: link externo, ancora na mesma pagina, e-mail.
_EXTERNOS = ("http://", "https://", "mailto:", "#")


def _documentos() -> list[str]:
    achados = []
    for raiz, pastas, arquivos in os.walk(RAIZ):
        pastas[:] = [p for p in pastas if p not in _IGNORAR]
        achados.extend(
            os.path.join(raiz, a) for a in arquivos if a.lower().endswith(".md")
        )
    return sorted(achados)


def _conferir_contagens() -> list[str]:
    """Contagem de verificacoes sem data nos documentos vivos (DOC-2)."""
    achados: list[str] = []
    for rel in _DOCS_VIVOS:
        if rel == _FONTE_DA_CONTAGEM:
            continue
        caminho = os.path.join(RAIZ, rel.replace("/", os.sep))
        if not os.path.exists(caminho):
            achados.append(f"{rel} -> documento vivo listado no lint nao existe mais")
            continue
        with open(caminho, encoding="utf-8") as f:
            for linha, conteudo in enumerate(f.read().splitlines(), 1):
                if _contagem_sem_data(conteudo):
                    achados.append(
                        f"{rel}:{linha} -> {_imprimivel(conteudo.strip()[:110])}"
                    )
    return achados


def main() -> int:
    print("=" * 70)
    print("LINKS ENTRE DOCUMENTOS - CUSTO ZERO")
    print("=" * 70)

    falhas_autoteste = _autoteste()
    if falhas_autoteste:
        print("\n  AUTOTESTE DA REGRA DE CONTAGEM FALHOU:")
        for f in falhas_autoteste:
            print(f"    - {f}")
        print("\n  A regra parou de enxergar o padrao que existe para pegar.")
        print("=" * 70)
        return 1
    print("\n  autoteste da regra de contagem: OK")

    documentos = _documentos()
    quebrados: list[str] = []
    total = 0

    for caminho in documentos:
        with open(caminho, encoding="utf-8") as f:
            texto = f.read()

        pasta = os.path.dirname(caminho)
        rel_doc = os.path.relpath(caminho, RAIZ).replace(os.sep, "/")

        for linha, conteudo in enumerate(texto.splitlines(), 1):
            for destino in _RE_LINK.findall(conteudo):
                alvo = destino.split("#")[0].strip()
                if not alvo or alvo.startswith(_EXTERNOS):
                    continue
                total += 1
                if not os.path.exists(os.path.join(pasta, alvo)):
                    quebrados.append(f"{rel_doc}:{linha} -> {alvo}")

    print(f"\n  {len(documentos)} documento(s), {total} link(s) relativo(s)\n")

    if quebrados:
        print(f"  {len(quebrados)} LINK(S) QUEBRADO(S):")
        for q in quebrados:
            print(f"    - {q}")
        print("=" * 70)
        return 1

    print("  Nenhum link quebrado.")

    contagens = _conferir_contagens()
    if contagens:
        print(f"\n  {len(contagens)} CONTAGEM(NS) DE VERIFICACAO SEM DATA (DOC-2):")
        for c in contagens:
            print(f"    - {c}")
        print(
            "\n  Numero de verificacao em documento vivo precisa de uma DATA na"
            "\n  mesma linha, ou de apontar para o CLAUDE.md, que e a fonte unica."
            "\n  Sem isso o numero afirma o presente e apodrece em silencio."
        )
        print("=" * 70)
        return 1

    print(f"  Nenhuma contagem sem data nos {len(_DOCS_VIVOS) - 1} documentos vivos.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
