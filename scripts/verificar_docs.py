"""
scripts/verificar_docs.py
=========================

Confere que todo link entre documentos do projeto aponta para um arquivo que
existe — custo zero, pensado para a CI.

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
"""

import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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


def main() -> int:
    print("=" * 70)
    print("LINKS ENTRE DOCUMENTOS - CUSTO ZERO")
    print("=" * 70)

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
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
