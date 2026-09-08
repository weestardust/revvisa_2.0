"""
scripts/verificar_segredos.py
=============================

Procura credencial de verdade no que o Git RASTREIA — custo zero, sem rede.

    python -m scripts.verificar_segredos

O que ele protege, e por que isto e diferente do que ja existia
---------------------------------------------------------------
O `.gitignore` bloqueia `.env`, `backups/`, `dados-cliente/` e as extensoes de
material de cliente. Isso e uma rede, e ela ja falhou de um jeito registrado:
em 2026-08-15 duas pastas com trecho de curso (`outputs/`, `.tmp_alpha_review/`)
estavam FORA do `.gitignore`, e um `git add -A` as teria versionado. A lista de
exclusao responde "o que eu decidi ignorar"; ela nao responde "o que eu ja
commitei sem querer".

Este script responde a segunda pergunta, e so ela.

Tres decisoes de desenho
------------------------
**1. So arquivos RASTREADOS pelo Git.** A lista vem de `git ls-files`. Isso nao
e economia: e a garantia de que este script **nunca abre** `.env`, `backups/`
nem `dados-cliente/`, porque nenhum deles e rastreado. Uma ferramenta que varre
o disco para achar segredo precisa LER segredo; esta le apenas o que qualquer
pessoa com acesso ao repositorio ja pode ler.

**2. Nunca imprime valor.** A saida traz arquivo, linha e o NOME do padrao que
casou. Nem um trecho do casamento, nem os primeiros caracteres. A licao e de
2026-08-04: ao exibir um arquivo suspeito "com mascara", o limiar era de 20
caracteres e uma credencial de **16** passou inteira para a saida — senha de
aplicativo do Google tem 16. Mascarar por tamanho e chute; nao imprimir e
regra. Vale tambem para o log da CI, que e publico para quem tem o repositorio.

**3. Busca por PREFIXO PUBLICADO de fornecedor, nao pela palavra "key".** A
varredura de 2026-08-04 mediu os dois: `sk-ant-` e `AIza` sao formatos que os
proprios fornecedores documentam, enquanto "key"/"token"/"secret" aparecem em
centenas de linhas legitimas — e um resultado com centenas de linhas e
indistinguivel de nenhum resultado, porque ninguem o le.

O autoteste vem antes da varredura
----------------------------------
Cinco chaves FALSAS, plantadas em memoria, tem de ser acusadas; e cinco linhas
legitimas do proprio projeto nao podem ser. Lint que parou de reconhecer o
defeito imprime verde, que e pior que nao existir — e a familia que este
projeto persegue desde 2026-08-02 (o lint de XSS que varria 68% do JavaScript
e passava).
"""

import os
import re
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# Os padroes. Cada um e um formato que o fornecedor PUBLICA.
# ---------------------------------------------------------------------------
# `sk-ant-` e o prefixo da Anthropic; `AIza` o das chaves de API do Google;
# `sk-proj-`/`sk-` o da OpenAI. O bloco PEM cobre chave privada de qualquer
# origem. Cada padrao exige um comprimento minimo de material depois do
# prefixo: sem isso, a propria documentacao ("use uma chave `sk-ant-...`")
# viraria achado, e alarme falso ensina a desligar a verificacao.
PADROES: list[tuple[str, re.Pattern[str]]] = [
    ("chave da Anthropic", re.compile(r"sk-ant-[A-Za-z0-9_\-]{24,}")),
    ("chave de API do Google", re.compile(r"AIza[A-Za-z0-9_\-]{30,}")),
    ("chave da OpenAI", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_\-]{32,}")),
    ("chave privada em PEM", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("URL com senha embutida",
     re.compile(r"(?:postgresql|postgres|mysql|redis|amqp)://[^\s:/@]+:[^\s:/@]{6,}@")),
]

# ---------------------------------------------------------------------------
# Excecoes, cada uma com o motivo ao lado.
# ---------------------------------------------------------------------------
# A regra da lista de excecoes do lint de XSS vale aqui igual (2026-08-06):
# autorizar por CAMINHO, e nunca por um pedaco de nome que outra coisa possa
# herdar depois.
ARQUIVOS_ISENTOS: dict[str, str] = {
    "scripts/verificar_segredos.py":
        "e este arquivo: os padroes de busca moram aqui",
    # `app/core/log.py` foi isento na primeira versao deste arquivo, pelo
    # registro de 2026-08-26 ("as 117 ocorrencias de prefixo de chave sao os
    # padroes de redacao do log.py"). Medido: a isencao era MORTA. Aquela
    # contagem veio de uma busca por PREFIXO solto; os padroes daqui exigem
    # material de chave depois do prefixo, e a redacao do `log.py` nao tem.
    # Isencao morta e permissao esperando por um arquivo novo com o mesmo
    # nome — a mesma razao pela qual a lista do lint de XSS deixou de
    # autorizar por nome de variavel (2026-08-06). Ela saiu.
    "scripts/testar_log.py":
        "fixtures com chaves FALSAS, que provam que a redacao funciona",
}

# Extensao que nao se le como texto. Nao ha binario com credencial neste
# repositorio, e tentar decodificar `.pdf`/`.png` produziria ruido.
BINARIAS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".zip", ".pptx", ".docx",
    ".xlsx", ".dic", ".aff", ".woff", ".woff2", ".ttf", ".db",
}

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


def achados_em(texto: str) -> list[tuple[int, str]]:
    """Devolve `(linha, nome do padrao)`. Nunca devolve o casamento."""
    achados = []
    for numero, linha in enumerate(texto.splitlines(), start=1):
        for nome, padrao in PADROES:
            if padrao.search(linha):
                achados.append((numero, nome))
    return achados


# ---------------------------------------------------------------------------
# 1. Autoteste: os dois lados, antes de varrer
# ---------------------------------------------------------------------------
def autoteste() -> None:
    print("\n--- 1. Autoteste (chaves FALSAS, nenhuma real) " + "-" * 21)

    devem_casar = [
        ("Anthropic", "ANTHROPIC_API_KEY=sk-ant-" + "A" * 40),
        ("Google", "GEMINI_API_KEY=AIza" + "B" * 35),
        ("OpenAI", "OPENAI_API_KEY=sk-proj-" + "C" * 40),
        ("PEM", "-----BEGIN RSA PRIVATE KEY-----"),
        ("URL com senha", "DATABASE_URL=postgresql://revvo:senhaforte@10.0.0.5/db"),
    ]
    for nome, linha in devem_casar:
        checar(bool(achados_em(linha)),
               f"chave falsa de {nome} e ACUSADA",
               "padrao deixou de reconhecer o formato; a varredura abaixo "
               "passaria verde sobre uma chave de verdade")

    # A metade que sustenta o resultado: sem ela, um padrao largo demais
    # (`sk-`, `AIza` sozinhos) passaria no bloco de cima e acusaria o projeto
    # inteiro — e o proximo a rodar desligaria a verificacao.
    nao_devem_casar = [
        ("prosa citando o prefixo", "a chave comeca com sk-ant- (veja o .env)"),
        ("variavel sem valor", "ANTHROPIC_API_KEY="),
        ("placeholder do exemplo", "ANTHROPIC_API_KEY=cole-sua-chave-aqui"),
        ("URL sem senha", "DATABASE_URL=postgresql://revvo@localhost/db"),
        ("palavra 'key' em codigo", "for key in dados: token = key.strip()"),
    ]
    for nome, linha in nao_devem_casar:
        checar(not achados_em(linha),
               f"NAO acusa: {nome}",
               "padrao largo demais — alarme falso e o caminho mais curto "
               "para alguem desligar esta verificacao")


# ---------------------------------------------------------------------------
# 2. A varredura
# ---------------------------------------------------------------------------
def rastreados() -> list[str]:
    saida = subprocess.run(
        ["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if saida.returncode != 0:
        return []
    return [l.strip() for l in saida.stdout.splitlines() if l.strip()]


def varrer() -> None:
    print("\n--- 2. Varredura do que o Git rastreia " + "-" * 29)

    arquivos = rastreados()
    # Zero arquivo nao e "esta tudo limpo": e a varredura nao ter acontecido.
    # A primeira versao do `testar_rotas` (2026-07-31) encontrou zero rotas e
    # passou com zero verificacoes — e a mesma forma de falha.
    if not checar(len(arquivos) > 50,
                  f"o Git listou {len(arquivos)} arquivos rastreados",
                  "sem lista nao houve varredura, e um verde aqui nao "
                  "significaria nada"):
        return

    lidos = 0
    achados: list[str] = []
    for rel in arquivos:
        if rel in ARQUIVOS_ISENTOS:
            continue
        if os.path.splitext(rel)[1].lower() in BINARIAS:
            continue
        caminho = os.path.join(RAIZ, rel)
        try:
            with open(caminho, encoding="utf-8", errors="replace") as fh:
                texto = fh.read()
        except OSError:
            continue
        lidos += 1
        for numero, nome in achados_em(texto):
            achados.append(f"{rel}:{numero} — {nome}")

    checar(lidos > 50, f"{lidos} arquivos de texto foram efetivamente lidos",
           "a varredura nao alcancou o repositorio")

    if achados:
        print()
        for a in achados:
            print(f"          {a}")
        print()
    checar(not achados,
           "nenhuma credencial no que esta versionado",
           f"{len(achados)} achado(s) acima. NAO cole o conteudo em lugar "
           "nenhum: abra o arquivo, confirme, e trate como vazado — rotacao "
           "primeiro, remocao do historico depois.")

    # As isencoes sao declaradas na saida. Isencao silenciosa e o lugar onde
    # um achado real se esconde: quem le o verde precisa saber o que ficou
    # fora e por que.
    # As isencoes sao declaradas na saida E conferidas uma a uma. A
    # verificacao nao pergunta se o arquivo existe — pergunta se a isencao
    # ainda e NECESSARIA, ou seja, se aquele arquivo de fato casaria com algum
    # padrao. Isencao que nao e mais necessaria e permissao esperando por um
    # arquivo novo com o mesmo nome, e foi assim que a de `app/core/log.py`
    # foi descoberta e removida no dia em que este script nasceu.
    print("\n          Isentos por decisao:")
    for rel, motivo in sorted(ARQUIVOS_ISENTOS.items()):
        caminho = os.path.join(RAIZ, rel)
        print(f"           - {rel}: {motivo}")
        if not checar(os.path.exists(caminho),
                      f"a isencao de {rel} corresponde a um arquivo existente",
                      "arquivo sumiu; remova a isencao"):
            continue
        with open(caminho, encoding="utf-8", errors="replace") as fh:
            proprio = achados_em(fh.read())
        checar(bool(proprio),
               f"e a isencao de {rel} ainda e NECESSARIA "
               f"({len(proprio)} casamento(s) no arquivo)",
               "o arquivo nao casa com padrao nenhum: a isencao virou letra "
               "morta e deve ser REMOVIDA, senao ela passa a valer para o "
               "proximo conteudo que ocupe esse caminho")


def main() -> int:
    print("=" * 70)
    print("SEGREDO NO QUE ESTA VERSIONADO - CUSTO ZERO, SEM REDE")
    print("=" * 70)
    autoteste()
    varrer()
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
