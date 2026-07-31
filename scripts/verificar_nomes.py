"""
scripts/verificar_nomes.py
==========================

Procura nome usado sem import/definicao em `app/` — custo zero, sem executar
nada.

    python -m scripts.verificar_nomes

Por que este script existe
--------------------------
Em 2026-07-31, ao subir o sistema para ver a tela, `GET /api/v1/revisoes`
devolveu **500**: `NameError: name 'e_admin' is not defined`. A causa foi uma
refatoracao (P1.6 fatia 2) que trocou a comparacao de papel por uma funcao e
acrescentou o import em tres dos quatro arquivos afetados.

O que mais importa nesse episodio: **as 508 verificacoes existentes passaram**,
porque nenhuma delas chamava aquele endpoint. Um `NameError` dentro de uma
funcao so aparece quando a linha executa — `import app.main` valida a sintaxe
do modulo, nao o corpo das funcoes.

Isto e a rede que faltava: percorre a arvore sintatica e acusa qualquer nome
carregado que nao tenha sido importado, definido nem atribuido no modulo. Nao
substitui teste de endpoint (ver `testar_rotas.py`), mas pega a classe inteira
de erro de uma vez, inclusive em codigo que nenhum teste alcanca.

Limite conhecido
----------------
E analise sintatica, nao execucao: nao resolve `globals()`, nem atributo de
modulo importado, nem nome criado por metaprogramacao. Por isso a lista de
excecoes abaixo existe e e explicita — cada entrada com o motivo.
"""

import ast
import builtins
import os
import pathlib
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Nomes que a analise sintatica nao consegue enxergar, com o motivo.
IGNORADOS: dict[str, str] = {
    "_": "convencao de valor descartado",
    # Dunders que o Python injeta em todo modulo — nao vem de import, e a
    # analise sintatica nao tem como saber disso.
    "__file__": "variavel de modulo, injetada pelo interpretador",
    "__name__": "variavel de modulo, injetada pelo interpretador",
    "__doc__": "variavel de modulo, injetada pelo interpretador",
    "__package__": "variavel de modulo, injetada pelo interpretador",
}


def _nomes_definidos(arvore: ast.AST) -> set[str]:
    """Tudo que o modulo importa, define, atribui ou recebe como parametro."""
    definidos: set[str] = set()

    def alvos(no: ast.AST) -> None:
        for filho in ast.walk(no):
            if isinstance(filho, ast.Name):
                definidos.add(filho.id)

    for no in ast.walk(arvore):
        if isinstance(no, (ast.Import, ast.ImportFrom)):
            for apelido in no.names:
                definidos.add((apelido.asname or apelido.name).split(".")[0])
        elif isinstance(no, ast.ClassDef):
            definidos.add(no.name)
        elif isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            if not isinstance(no, ast.Lambda):
                definidos.add(no.name)
            args = no.args
            for grupo in (args.args, args.posonlyargs, args.kwonlyargs):
                definidos.update(a.arg for a in grupo)
            for especial in (args.vararg, args.kwarg):
                if especial:
                    definidos.add(especial.arg)
        elif isinstance(no, ast.Name) and isinstance(no.ctx, ast.Store):
            definidos.add(no.id)
        elif isinstance(no, ast.ExceptHandler) and no.name:
            definidos.add(no.name)
        elif isinstance(no, ast.comprehension):
            alvos(no.target)
        elif isinstance(no, (ast.For, ast.AsyncFor)):
            alvos(no.target)
        elif isinstance(no, (ast.With, ast.AsyncWith)):
            for item in no.items:
                if item.optional_vars is not None:
                    alvos(item.optional_vars)
        elif isinstance(no, ast.Global):
            definidos.update(no.names)
        elif isinstance(no, ast.Nonlocal):
            definidos.update(no.names)
        elif isinstance(no, ast.MatchAs) and no.name:
            definidos.add(no.name)
    return definidos


def main() -> int:
    raiz = pathlib.Path(__file__).resolve().parent.parent
    conhecidos = set(dir(builtins)) | set(IGNORADOS)

    achados: list[tuple[str, int, str]] = []
    arquivos = 0

    for arquivo in sorted((raiz / "app").rglob("*.py")):
        if "__pycache__" in arquivo.parts:
            continue
        arquivos += 1
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
        definidos = _nomes_definidos(arvore) | conhecidos

        vistos: set[str] = set()
        for no in ast.walk(arvore):
            if isinstance(no, ast.Name) and isinstance(no.ctx, ast.Load):
                if no.id not in definidos and no.id not in vistos:
                    vistos.add(no.id)
                    achados.append((
                        str(arquivo.relative_to(raiz)).replace("\\", "/"),
                        no.lineno,
                        no.id,
                    ))

    print("=" * 70)
    print("NOMES SEM IMPORT OU DEFINICAO — CUSTO ZERO")
    print("=" * 70)
    print(f"\n{arquivos} arquivo(s) analisado(s) em app/\n")

    if achados:
        print(f"{len(achados)} PROBLEMA(S):")
        for arquivo, linha, nome in achados:
            print(f"  {arquivo}:{linha}  ->  '{nome}' usado sem import/definicao")
        print()
        print("Um destes derruba o endpoint com 500 na primeira vez que a linha")
        print("executar. Import faltando nao aparece em `import app.main`.")
        print("=" * 70)
        return 1

    print("Nenhum nome usado sem import ou definicao.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
