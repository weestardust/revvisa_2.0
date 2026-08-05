"""
scripts/verificar_env.py
========================

O `.env.example` documenta TODAS as variaveis que o codigo le, e nao documenta
nenhuma que ele ignora. OPS-6 do plano de evolucao.

    python -m scripts.verificar_env

Roda na CI: le a arvore sintatica de `app/` e `scripts/` e compara com o
`.env.example`, que esta no repositorio. **Nao olha o `.env` real** — ele nao e
versionado, e um portao de CI que dependesse dele seria verde ou vermelho conforme
a maquina. A comparacao com o `.env` da maquina fica no `verificar.bat`, que e
diagnostico local e o lugar certo para falar do ambiente de quem roda.

Por que existe
--------------
Medido em 2026-08-03: `app/` le **58** variaveis de ambiente e o `.env.example`
documentava **31**. As 27 ausentes nao eram detalhes — eram blocos inteiros:

    RENDER_*        (7)  toda a captura de tela: tamanho, espera, qualidade,
                         timeout e o corte de 25% que descarta tela com rolagem
    IA_VISUAL_*     (6)  ligar/desligar a analise visual, provedor, modelo, teto
                         de telas e o tamanho maximo de imagem
    BAIXADOR_*      (5)  os limites que contem o SSRF: hosts, arquivos, bytes,
                         profundidade, timeout
    MINIFICADO_*    (2)  o criterio que decide se um .js e conteudo ou biblioteca

O plano registrava o achado como "12 variaveis faltando no `.env`". A conta pelo
codigo mostrou que o buraco era maior e do outro lado: nao e o `.env` que esta
atrasado em relacao ao exemplo — e o **exemplo** que esta atrasado em relacao ao
codigo. Quem fizer um deploy a partir do repositorio nao tem como saber que essas
27 chaves existem, e vai rodar nos padroes embutidos sem saber quais sao.

O caso concreto que da o tamanho do problema: `IA_VISUAL_MAX_TELAS` tem padrao
**60** no codigo, a maquina onde a Fase 2 foi medida roda com **200**, e o curso
real medido tem **67 telas**. Um deploy feito do `.env.example` cortaria as sete
telas de mais conteudo (`report`, `panorama`, `end`) e ninguem saberia por que os
numeros nao batem com os do relatorio.

As duas direcoes, e por que as duas importam
--------------------------------------------
- **codigo -> exemplo**: variavel lida e nao documentada e um botao invisivel.
- **exemplo -> codigo**: variavel documentada e nao lida e pior, porque convida ao
  engano ativo — alguem a preenche, reinicia o worker e acredita ter mudado algo.

Nome montado em tempo de execucao
---------------------------------
`custos.py` le `os.getenv(f"IA_TETO_USD_{provedor.upper()}")`. O nome nao existe no
fonte, so o prefixo. Prefixos assim ficam declarados em `_PREFIXOS_DINAMICOS`: uma
variavel do exemplo que comece por um deles conta como lida. Sem isso o lint
acusaria `IA_TETO_USD_GEMINI` como morta, e a "correcao" seria apagar do exemplo a
chave que liga o teto de custo.
"""

import ast
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXEMPLO = os.path.join(RAIZ, ".env.example")

# Pastas cujo codigo tem direito de ler configuracao.
_PASTAS = ("app", "scripts")

# Scripts de verificacao ficam FORA: `BASE_URL`, `TESTE_EMAIL` e `TESTE_SENHA` sao
# botoes para RODAR a verificacao, nao para implantar o sistema. Documenta-los no
# `.env.example` diria a quem faz deploy que ele precisa de credencial de teste —
# e ainda poria uma senha de exemplo num arquivo que vira `.env` por copia.
_PREFIXOS_DE_ARQUIVO_IGNORADOS = ("testar_", "verificar_", "experimento_")

# Valor longo nao e repetido no exemplo de proposito: as listas de `JS_*` passam de
# 200 caracteres, e copia-las para um comentario faria o arquivo de configuracao
# ficar ilegivel justamente na parte que ninguem precisa ajustar.
_LIMITE_DE_VALOR_DECLARAVEL = 40

# Nome montado em tempo de execucao: o fonte tem o prefixo, nao o nome.
_PREFIXOS_DINAMICOS = ("IA_TETO_USD_",)

# Lidas por biblioteca de terceiro, nunca por `os.getenv` nosso. Ficam no exemplo
# porque sem elas o sistema nao funciona — e sao justamente as credenciais.
_LIDAS_POR_SDK = {
    "ANTHROPIC_API_KEY",     # o SDK da Anthropic le do ambiente; o codigo nunca toca
    "GEMINI_API_KEY",        # idem, SDK do Google
    "GOOGLE_API_KEY",        # nome alternativo aceito pelo mesmo SDK
}

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> None:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            for linha in detalhe.splitlines():
                print(f"          {linha}")


# Variaveis que o AMBIENTE define, e que nao sao configuracao deste sistema.
# Documenta-las no `.env.example` seria pior que omiti-las: o arquivo e um modelo
# para alguem PREENCHER, e uma linha `GITHUB_ACTIONS=` ali convida a definir na
# mao uma variavel cujo unico dono legitimo e o runner — e quem definisse faria o
# codigo acreditar que esta na CI.
#
# Entrou em 2026-08-05, com o conserto da CI: o renderizador passou a consultar
# `GITHUB_ACTIONS` para decidir se desliga o sandbox do Chromium (que nao inicia
# naquele ambiente), e este lint acusou -- corretamente pela regra que tinha, e
# errado para o caso. A regra e "toda variavel de CONFIGURACAO esta documentada",
# nao "toda chamada a getenv".
_DO_AMBIENTE = frozenset({
    "GITHUB_ACTIONS",   # definida pelo runner do GitHub Actions
    "PATH",
    "TEMP", "TMP", "TMPDIR",
    "USERPROFILE", "HOME",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA", "APPDATA",
})


def variaveis_lidas() -> dict[str, tuple[object, str]]:
    """
    Toda variavel de ambiente lida no codigo -> (padrao, arquivo onde aparece).

    Pela arvore sintatica, nao por expressao regular sobre o texto: `getenv` dentro
    de comentario, de docstring ou de string de log apareceria numa busca textual e
    inventaria variavel que ninguem le. Este modulo tem 30 mencoes de nome de
    variavel em prosa — seria o primeiro a se autoenganar.
    """
    achadas: dict[str, tuple[object, str]] = {}
    for pasta in _PASTAS:
        for raiz, subpastas, arquivos in os.walk(os.path.join(RAIZ, pasta)):
            subpastas[:] = [p for p in subpastas if p != "__pycache__"]
            for nome_arq in arquivos:
                if not nome_arq.endswith(".py"):
                    continue
                if nome_arq.startswith(_PREFIXOS_DE_ARQUIVO_IGNORADOS):
                    continue
                caminho = os.path.join(raiz, nome_arq)
                with open(caminho, encoding="utf-8") as f:
                    try:
                        arvore = ast.parse(f.read(), caminho)
                    except SyntaxError:
                        continue
                rel = os.path.relpath(caminho, RAIZ).replace(os.sep, "/")
                for no in ast.walk(arvore):
                    nome = _nome_da_leitura(no)
                    if nome and nome not in achadas and nome not in _DO_AMBIENTE:
                        achadas[nome] = (_padrao_da_leitura(no), rel)
    return achadas


def _nome_da_leitura(no: ast.AST) -> str | None:
    """`os.getenv("X", ...)` ou `os.environ["X"]`/`os.environ.get("X")` -> "X"."""
    if isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute):
        if no.func.attr in ("getenv", "get") and no.args:
            primeiro = no.args[0]
            if isinstance(primeiro, ast.Constant) and isinstance(primeiro.value, str):
                # `.get` de dicionario qualquer tambem cai aqui; so aceitamos
                # quando o alvo se chama `environ`, senao qualquer `d.get("x")`
                # do projeto viraria "variavel de ambiente".
                if no.func.attr == "getenv" or _e_environ(no.func.value):
                    return primeiro.value
    if isinstance(no, ast.Subscript) and _e_environ(no.value):
        indice = no.slice
        if isinstance(indice, ast.Constant) and isinstance(indice.value, str):
            return indice.value
    return None


def _e_environ(no: ast.AST) -> bool:
    return (
        (isinstance(no, ast.Attribute) and no.attr == "environ")
        or (isinstance(no, ast.Name) and no.id == "environ")
    )


def _padrao_da_leitura(no: ast.AST) -> object:
    if isinstance(no, ast.Call) and len(no.args) > 1:
        segundo = no.args[1]
        if isinstance(segundo, ast.Constant):
            return segundo.value
    return None


def variaveis_do_exemplo() -> set[str]:
    """
    Nomes declarados no `.env.example`, comentados ou nao.

    Linha comentada conta: `# SCORM_TEMP_DIR=C:\\scorms` documenta a existencia da
    chave, que e o que este lint cobra. Se ela precisa ou nao vir preenchida e
    outra pergunta, e nao e a deste script.
    """
    with open(EXEMPLO, encoding="utf-8") as f:
        return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]*)\s*=", f.read(), re.M))


def _e_dinamica(nome: str) -> bool:
    return any(nome.startswith(p) for p in _PREFIXOS_DINAMICOS)


def _autoteste() -> list[str]:
    """
    A leitura por AST ainda reconhece as tres formas, e ainda ignora as armadilhas?

    Roda ANTES da comparacao, pelo motivo que este projeto ja aprendeu quatro
    vezes: verificacao que parou de enxergar o padrao imprime verde, o que e pior
    que nao existir.
    """
    casos = [
        ('os.getenv("SIMPLES")', "SIMPLES"),
        ('os.getenv("COM_PADRAO", "7")', "COM_PADRAO"),
        ('os.environ["DIRETO"]', "DIRETO"),
        ('os.environ.get("VIA_GET")', "VIA_GET"),
        # Armadilhas: `.get` que nao e de ambiente, e nome que nao e constante.
        ('config.get("NAO_E_AMBIENTE")', None),
        ('os.getenv(nome_variavel)', None),
        ('"os.getenv(EM_COMENTARIO)"', None),
    ]
    falhas = []
    for fonte, esperado in casos:
        arvore = ast.parse(fonte)
        achados = [n for n in (_nome_da_leitura(x) for x in ast.walk(arvore)) if n]
        obtido = achados[0] if achados else None
        if obtido != esperado:
            falhas.append(f"autoteste: {fonte!r} -> esperava {esperado!r}, veio {obtido!r}")
    return falhas


def main() -> int:
    print("=" * 74)
    print("O .env.example DOCUMENTA O QUE O CODIGO LE? (OPS-6)")
    print("=" * 74)

    falhas_autoteste = _autoteste()
    if falhas_autoteste:
        print("\n  AUTOTESTE DA LEITURA POR AST FALHOU:")
        for f in falhas_autoteste:
            print(f"    - {f}")
        print("=" * 74)
        return 1
    print("\n  autoteste da leitura por AST: OK")

    lidas = variaveis_lidas()
    exemplo = variaveis_do_exemplo()

    print(f"\n  {len(lidas)} variavel(is) lida(s) por app/ e scripts/")
    print(f"  {len(exemplo)} declarada(s) no .env.example\n")

    nao_documentadas = sorted(
        n for n in lidas if n not in exemplo and not _e_dinamica(n)
    )
    checar(
        not nao_documentadas,
        "toda variavel lida pelo codigo esta no .env.example",
        "\n".join(
            f"{n} (padrao {lidas[n][0]!r}, em {lidas[n][1]})" for n in nao_documentadas
        ) + (
            "\n\nBotao invisivel: existe, muda o comportamento, e quem fizer deploy"
            "\na partir do repositorio nao tem como saber que existe."
            if nao_documentadas else ""
        ),
    )

    nao_lidas = sorted(
        n for n in exemplo
        if n not in lidas and not _e_dinamica(n) and n not in _LIDAS_POR_SDK
    )
    checar(
        not nao_lidas,
        "toda variavel do .env.example e lida em algum lugar",
        "\n".join(nao_lidas) + (
            "\n\nPior que botao invisivel: e botao que nao liga em nada. Alguem"
            "\npreenche, reinicia o worker e acredita ter mudado o comportamento."
            "\nSe a leitura sumiu, apague a linha; se o nome mudou, corrija."
            if nao_lidas else ""
        ),
    )

    # O valor efetivo ao lado da chave e o que torna o arquivo util: sem ele, quem
    # le sabe que a chave existe e nao sabe o que acontece se nao mexer nela.
    sem_valor = []
    with open(EXEMPLO, encoding="utf-8") as f:
        texto_exemplo = f.read()
    for nome, (padrao, _arq) in sorted(lidas.items()):
        if padrao in (None, ""):
            continue                     # sem padrao no codigo: nada a declarar
        if nome not in exemplo:
            continue                     # ja acusado acima
        if len(str(padrao)) > _LIMITE_DE_VALOR_DECLARAVEL:
            continue                     # lista longa: ver a constante
        # Basta o valor aparecer na mesma linha ou na linha de comentario logo
        # acima; nao se exige formato, para nao virar briga de estilo.
        linhas = [l for l in texto_exemplo.splitlines() if re.match(rf"^#?\s*{nome}\s*=", l)]
        if linhas and str(padrao) not in " ".join(linhas):
            contexto = texto_exemplo[: texto_exemplo.index(linhas[0])].splitlines()[-3:]
            if not any(str(padrao) in l for l in contexto):
                sem_valor.append(f"{nome}: padrao do codigo e {padrao!r}")
    checar(
        not sem_valor,
        "o valor efetivo do codigo aparece junto da chave no .env.example",
        "\n".join(sem_valor) + (
            "\n\nSaber que a chave existe nao basta: sem o valor efetivo, quem le"
            "\nnao sabe o que muda se ela ficar em branco."
            if sem_valor else ""
        ),
    )

    print("\n" + "=" * 74)
    if _falhas:
        print(f"  {_ok} verificacao(oes) OK, {len(_falhas)} FALHA(S).")
        print("=" * 74)
        return 1
    print(f"  {_ok} verificacoes, todas OK.")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
