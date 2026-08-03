"""
scripts/verificar_docs.py
=========================

Tres conferencias de documentacao, custo zero, pensadas para a CI:

1. todo link entre documentos aponta para arquivo que existe;
2. nenhum documento VIVO afirma uma contagem de verificacoes sem data (DOC-2);
3. nenhum documento VIVO afirma AUSENCIA ou EXCLUSIVIDADE de capacidade sem data
   (DOC-4).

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

A afirmacao de capacidade (DOC-4, acrescentado em 2026-08-03)
-------------------------------------------------------------
Mesma doenca do DOC-2, outro sintoma — e este custa mais caro. Em 2026-08-03,
QUATRO lugares afirmavam que o renderizador de telas "nao esta ligado ao
pipeline". Ele foi ligado em 2026-08-02. Um dos quatro era a secao 5.1 do
relatorio executivo, rotulada *"leia antes de prometer a capacidade em reuniao
comercial"*; outro era um comentario **em cima da propria chamada** que renderiza.
O erro era para MENOS: negava capacidade existente, e teria feito a Revvo deixar
de vender o que o produto faz.

A regra foi calibrada por medicao, nao por intuicao. Padroes amplos ("nao
existe", "nunca") dao 40 a 47 linhas sem data nos documentos vivos — obrigar data
em todas seria trabalho burro, e lint que pede trabalho burro e desligado. O
vocabulario estreito abaixo deu **7 linhas, das quais 2 eram afirmacao falsa de
verdade** (o "e a unica com revisao de tela" do CLAUDE.md e o "RF-002 nao
iniciado" do caderno, quatro dias depois de o P1.6 fechar). Sinal alto o
suficiente para ser portao.

Duas diferencas deliberadas em relacao a regra da contagem:

- **o CLAUDE.md NAO fica de fora.** Na contagem ele e a fonte unica, e por isso
  e isento; em afirmacao de capacidade ele e so mais um documento que envelhece —
  e foi nele que estava um dos dois defeitos reais.
- **reescrever tambem resolve.** Na contagem, a saida quase sempre e datar. Aqui,
  trocar "e a unica" por "e o melhor caso" costuma ser mais honesto que datar uma
  exclusividade que nunca foi essencial ao argumento.

**Limite conhecido das duas regras, descoberto ao tentar prova-las (2026-08-03):**
a isencao e por LINHA, e qualquer data na linha isenta o resto dela. Numa linha
longa — as tabelas destes documentos tem linhas de 300 caracteres — uma data no
fim protege uma afirmacao no presente escrita no comeco. Foi exatamente o que
aconteceu na primeira tentativa de provar este lint: reintroduzi a frase falsa
numa linha que ja tinha data, o lint passou verde e por um instante pareceu que
ele nao funcionava. **O teste estava errado, nao a regra** — mas o furo e real, e
fica registrado em vez de escondido. Fechar exigiria analisar sentenca em vez de
linha, o que trocaria um falso negativo raro por falsos positivos frequentes.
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

# DOC-4: afirmacao de AUSENCIA ou EXCLUSIVIDADE de capacidade. Vocabulario
# estreito de proposito — ver a docstring para a medicao que descartou os amplos.
#
# "nao esta ligado" e a forma exata que sobreviveu em quatro lugares; "e a unica"
# e a que afirma exclusividade, e exclusividade quebra sozinha quando o SEGUNDO
# caso nasce, sem ninguem tocar na frase; "hoje so" e o presente puro.
_RE_CAPACIDADE = re.compile(
    r"n[ãa]o (?:est[áa]|foi) ligad"            # "nao esta ligado ao pipeline"
    r"|n[ãa]o ligad"                            # "nao ligado ao pipeline"
    r"|continua n[ãa]o existindo"               # "isso e o P3, e continua nao existindo"
    r"|segue n[ãa]o existindo"
    r"|\b[ée] a (?:única|unica)\b"              # "e a unica com revisao de tela"
    r"|\b[ée] o (?:único|unico)\b"
    r"|\bhoje (?:s[óo]|apenas)\b",              # "hoje so via scripts/inicializar.py"
    re.IGNORECASE,
)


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


def _capacidade_sem_data(linha: str) -> bool:
    """
    Verdadeiro quando a linha nega ou monopoliza uma capacidade sem data (DOC-4).

    Sem `CLAUDE.md` como escape, ao contrario da contagem: aqui ele nao e fonte de
    nada, e foi nele que um dos dois defeitos reais de 2026-08-03 estava.
    """
    if not _RE_CAPACIDADE.search(linha):
        return False
    return not _RE_DATA.search(linha)


def _autoteste() -> list[str]:
    """
    Prova que as duas regras ainda enxergam o defeito que existem para pegar.

    Roda ANTES da varredura pelo mesmo motivo do `verificar_html_seguro`: um lint
    que parou de reconhecer o padrao imprime verde, o que e pior que nao existir.

    Os casos do DOC-4 nao sao inventados: os dois primeiros sao, palavra por
    palavra, as frases falsas encontradas em 2026-08-03 — uma no CLAUDE.md e uma
    no caderno de requisitos.
    """
    casos_contagem = [
        ("| `testar_rotas.py` (38) | toda rota GET responde |", True),
        ("`testar_auth.py`, **96 verificações** de custo zero", True),
        ("Ver as 49 asserções do fluxo", True),
        ("Em 2026-08-02 eram 1.018 verificações somadas", False),
        ("Contagem por script: ver a secao CI do CLAUDE.md", False),
        ("As verificações de custo zero rodam a cada push", False),
        ("o BACKLOG.md cita 13 arquivos de requisitos", False),
    ]
    casos_capacidade = [
        # As duas frases falsas reais de 2026-08-03.
        ("Storyline é a origem melhor coberta: é a única com revisão de tela", True),
        ("| RF-002 | CRUD administrativo | Não iniciado — hoje só via `inicializar.py` |",
         True),
        # A terceira forma, a que estava DENTRO do codigo.
        ("Nao ha renderizacao aqui: isso e o P3, e continua nao existindo", True),
        ("**Não está ligado ao pipeline**, de propósito", True),
        # Datada: afirma o passado e continua verdadeira para sempre.
        ("Em 2026-08-02 era a única origem com revisão de tela", False),
        ("Não estava ligado ao pipeline até 2026-08-02", False),
        # Nao e afirmacao de capacidade: nao deve acusar.
        ("O `.zip` original NÃO é apagado ao concluir, porque o RF-035(e) precisa dele",
         False),
        ("Nunca versionar conteúdo de cliente", False),
        ("Storyline é o melhor caso da revisão de tela", False),
    ]
    falhas = []
    for texto, esperado in casos_contagem:
        obtido = _contagem_sem_data(texto)
        if obtido != esperado:
            falhas.append(
                f"contagem: esperava acusar={esperado}, obtive={obtido} em {texto!r}"
            )
    for texto, esperado in casos_capacidade:
        obtido = _capacidade_sem_data(texto)
        if obtido != esperado:
            falhas.append(
                f"capacidade: esperava acusar={esperado}, obtive={obtido} em {texto!r}"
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


def _conferir_capacidades() -> list[str]:
    """Ausencia/exclusividade de capacidade sem data nos documentos vivos (DOC-4)."""
    achados: list[str] = []
    for rel in _DOCS_VIVOS:          # inclui o CLAUDE.md, ao contrario da contagem
        caminho = os.path.join(RAIZ, rel.replace("/", os.sep))
        if not os.path.exists(caminho):
            continue                 # a conferencia da contagem ja reclama disso
        with open(caminho, encoding="utf-8") as f:
            for linha, conteudo in enumerate(f.read().splitlines(), 1):
                if _capacidade_sem_data(conteudo):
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
        print("\n  AUTOTESTE DAS REGRAS DE DOCUMENTO FALHOU:")
        for f in falhas_autoteste:
            print(f"    - {f}")
        print("\n  Uma das regras parou de enxergar o padrao que existe para pegar.")
        print("=" * 70)
        return 1
    print("\n  autoteste das regras (contagem + capacidade): OK")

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

    capacidades = _conferir_capacidades()
    if capacidades:
        print(f"\n  {len(capacidades)} AFIRMACAO(OES) DE CAPACIDADE SEM DATA (DOC-4):")
        for c in capacidades:
            print(f"    - {c}")
        print(
            "\n  Negar capacidade ('nao esta ligado', 'continua nao existindo') ou"
            "\n  monopolizar capacidade ('e a unica', 'hoje so') afirma o PRESENTE, e"
            "\n  quebra sozinho no dia em que o segundo caso nasce. Saidas: datar a"
            "\n  frase (vira registro do passado, verdadeiro para sempre) ou reescreve-la"
            "\n  sem a exclusividade ('e o melhor caso' em vez de 'e a unica')."
            "\n  Em 2026-08-03 esta regra achou 7 linhas, 2 delas falsas de verdade."
        )
        print("=" * 70)
        return 1

    print(f"  Nenhuma afirmacao de capacidade sem data nos {len(_DOCS_VIVOS)} vivos.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
