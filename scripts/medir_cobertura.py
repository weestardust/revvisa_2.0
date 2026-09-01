"""
scripts/medir_cobertura.py
==========================

Mede a cobertura de linha de `app/` executando as verificacoes de custo zero, e
**falha se ela cair abaixo do piso**. TST-2 do plano de evolucao.

    python -m scripts.medir_cobertura                # mede, compara com o piso
    python -m scripts.medir_cobertura --detalhe      # + tabela por modulo
    python -m scripts.medir_cobertura --so testar_ia,testar_auth   # subconjunto

Por que existe
--------------
A auditoria de 2026-08-01 mediu **41%** de cobertura e o numero nunca voltou a ser
medido — apareceu num documento e ficou. Numero de cobertura que ninguem recalcula
tem o mesmo destino das outras afirmacoes deste projeto: envelhece para o lado
otimista, porque `app/` cresce mais rapido que as verificacoes. E o pior caso nao e
o numero errado; e a **regressao invisivel**: um modulo novo entra sem nenhum teste,
a suite continua verde, e nada acusa que a rede tem um buraco novo.

O piso, e por que ele e este numero
-----------------------------------
    PISO = 75%   (definido em 2026-08-03, com 81,1% medidos no mesmo dia)

**O plano previa piso de 40%, a partir dos 41% que a auditoria de 2026-08-01
mediu. A primeira execucao desta ferramenta deu 81,1%** — e um piso de 40% nunca
acusaria nada, o que e a mesma coisa que nao ter piso.

Os 41% da auditoria nao eram mentira: eram `settrace` sobre **15** scripts, e a
suite tem **26** hoje, entre eles justamente os que faltavam (`testar_auth`, que
tirou `auth.py` de 0% para 92%, e `testar_e2e`, que atravessa o pipeline). Parte da
diferenca tambem e de metodo — `settrace` nao ve thread nova, e era ali que os
routers viviam.

75% deixa ~6 pontos de folga: um modulo novo de 200 linhas sem nenhuma verificacao
derruba ~2,5 pontos, entao o alarme dispara antes de o buraco ficar grande, sem
soar a cada mexida. Piso serve para acusar **queda**, nao para premiar altura —
apertar demais ensinaria a escrever verificacao que passa por muita linha sem
afirmar nada, e este projeto tem a licao registrada quatro vezes: verificacao que
nao prova nada imprime verde, o que e pior que nao existir.

Duas armadilhas que a auditoria pisou, e que estao resolvidas aqui
------------------------------------------------------------------
1. **Rodar o script sem executar o `main()`** — deu 25%, numero sem sentido. Aqui
   cada script roda com `runpy` e `run_name="__main__"`, ou seja, como se chamado
   pela linha de comando.
2. **Nao instrumentar as threads do `TestClient`** — deixou os routers em 0%. Aqui
   a instrumentacao e `sys.monitoring`, que e do interpretador e nao da thread. Ver
   `_cobertura_wrapper.py`.

O que este numero NAO diz
-------------------------
Cobertura mede **linha executada**, nunca **comportamento verificado**. Uma linha
conta como coberta mesmo que nenhum `checar()` olhe o resultado dela. A auditoria
de 2026-08-01 mediu o outro lado disso — 98% das verificacoes testam comportamento,
nao presenca de texto no fonte — e e essa medida, nao esta, que diz se a suite vale
algo. As duas juntas dizem: "passa por muito codigo" (aqui) "e afirma coisas de
verdade" (la).
"""

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# O caractere que a captura dos subprocessos PRODUZ e o console do Windows nao
# aceita — ver `_saida_resiliente` logo abaixo. Fica no topo porque o autoteste
# precisa do mesmo caractere que o caminho real usa: autoteste com material
# diferente do real e autoteste que passa provando outra coisa.
CARACTER_ILEGIVEL = "�"


def _saida_resiliente(fluxo) -> bool:
    """
    Faz `fluxo` DEGRADAR o caractere que nao couber, em vez de levantar.

    Achado em 2026-08-27, e a forma da falha importa mais que a causa: o eco
    da saida de um script quebrado (o bloco de `rodar`, ~25 linhas por fluxo)
    derrubava o medidor INTEIRO com `UnicodeEncodeError`, sem numero de
    cobertura e sem mostrar a causa que ele acabara de capturar. Ou seja: a
    unica ferramenta que existe para relatar a falha era a que nao sobrevivia
    a uma. O giro do mesmo dia com `PYTHONUTF8=1` completou e imprimiu 84,7%.

    A cadeia e esta, e cada elo esta certo sozinho: `subprocess.run` captura
    com `errors="replace"`, o que TROCA byte invalido pelo caractere
    U+FFFD; o `print` daqui escreve no console real, que no Windows e cp1252;
    e U+FFFD nao existe em cp1252. Material de cliente tem acento e nome de
    arquivo estrangeiro, entao isto nao e hipotetico.

    `errors="replace"` e nao `encoding="utf-8"`: trocar a codificacao de um
    console cp1252 sairia com mojibake em TODO acento. Aqui o que nao couber
    vira '?', e o resto continua legivel — o diagnostico degrada o caractere,
    nao o diagnostico.

    Devolve se conseguiu (fluxo redirecionado para algo sem `reconfigure`
    ainda e um caso legitimo, e nao pode derrubar nada).
    """
    try:
        fluxo.reconfigure(errors="replace")
        return True
    except (AttributeError, ValueError, OSError):
        return False


def _autoteste_saida() -> None:
    """
    Prova, ANTES de medir, que o eco de saida estrangeira nao derruba nada.

    Duas metades, e a primeira e a que este projeto aprendeu a nao esquecer:
    o **controle** afirma que o caractere de teste e de fato inaceitavel no
    console alvo. Sem ele, alguem troca `CARACTER_ILEGIVEL` por uma letra
    comum e o autoteste passa verde provando nada — que foi exatamente o
    tropeco do medidor de CSP em 2026-08-04 (controle e caso real deram os
    mesmos zero, e o zero do caso real nao significava nada).
    """
    controle = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="")
    try:
        controle.write(CARACTER_ILEGIVEL)
        controle.flush()
    except UnicodeEncodeError:
        pass  # esperado: e o que torna o teste abaixo significativo
    else:
        raise SystemExit(
            "autoteste do medidor: CARACTER_ILEGIVEL passou por um fluxo "
            "cp1252 sem reclamar, logo o teste seguinte nao prova nada. "
            "Escolha um caractere que o console alvo REALMENTE recuse."
        )

    protegido = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="")
    if not _saida_resiliente(protegido):
        raise SystemExit(
            "autoteste do medidor: nao foi possivel tornar o fluxo resiliente."
        )
    try:
        protegido.write(CARACTER_ILEGIVEL)
        protegido.flush()
    except UnicodeEncodeError as e:
        raise SystemExit(
            f"autoteste do medidor: o fluxo protegido AINDA levanta ({e}). "
            "Sem isto, um script que falhe com saida estrangeira derruba a "
            "medicao inteira em vez de ser relatado."
        )
PASTA_APP = os.path.join(RAIZ, "app")

# --------------------------------------------------------------------------
# O PISO. Mexer aqui e decisao, e a data faz parte do valor.
# --------------------------------------------------------------------------
PISO_PERCENTUAL = 80.0
PISO_DEFINIDO_EM = "2026-09-01"
PISO_ORIGEM = ("86,9% medidos em 2026-09-01, ja com a lista derivada da CI (M2);"
               " ~7 pontos de folga. Antes: 75%, de 81,1% medidos em 03/08 —"
               " o numero subiu porque a lista de scripts parou de divergir,"
               " nao porque alguem escreveu teste novo para levanta-lo.")

# Pisos por modulo (TST-5). A lista e curta de proposito: entra aqui o modulo em
# que uma linha nao exercitada custa alguma coisa a alguem — o material do
# cliente, ou a informacao de que algo deu errado. Cada valor esta abaixo do
# medido, e subir e ato deliberado — a mesma regra do piso geral.
#
#   ancoragem.py  medido 96,6% em 2026-08-03  -> piso 90%
#       (era 47,7% e piso 45%; o ROB-2 subiu no mesmo dia e o piso subiu junto —
#        piso que fica atras da realidade para de acusar queda)
#   pacote.py     medido 80,6% em 2026-08-03  -> piso 75%
#   progresso.py  medido 97,9% em 2026-08-04  -> piso 85%
#       Este nao escreve em arquivo de cliente, e entrou por outro motivo: a
#       auditoria de 2026-08-04 o mediu em **52,1%** (achado N.4) e registrou
#       "aceito, exigiria Redis na CI". Nao exigia — o modulo fala com quatro
#       metodos e um dicionario os implementa (ver secao 9 do `testar_falhas`).
#       O que faz dele caso de piso e a combinacao: e a fonte do numero que
#       decide se a tela diz "possivelmente travada" a quem esta esperando, e o
#       teste do watchdog (ROB-4) roda com `segundos_de_silencio` SUBSTITUIDA.
#       Ou seja, a suite pode ficar verde com este modulo inteiro quebrado.
#
# M8 (2026-09-01): os tres viraram nove. O criterio nao mudou — piso onde uma
# linha nao exercitada custa algo a alguem —, mudou o que se sabe que existe.
# O total, sozinho, nao protege: ele pode subir enquanto a rede abre justo no
# modulo que escreve no arquivo do cliente, porque um modulo de 100 linhas
# some dentro de 11 mil.
#
# **Cada piso fica ~6 pontos abaixo do medido**, na mesma folga que o piso
# global usa desde 2026-08-03. Piso colado no medido fica vermelho no primeiro
# refactor legitimo, e alarme falso ensina a desligar verificacao.
PISOS_POR_MODULO = {
    # --- escrevem no arquivo do cliente -----------------------------------
    "app/services/ancoragem.py": 90.0,        # medido 96,6% (2026-09-01)
    "app/services/pacote.py": 75.0,           # medido 81,5%
    # `ooxml.py` e a UNICA operacao que reescreve o XML antes de qualquer
    # revisao. Ate 2026-09-01 ele nao era nem medido: o `testar_ooxml` estava
    # na CI e fora da lista desta ferramenta (M2).
    "app/services/ooxml.py": 90.0,            # medido 100,0%
    # Quem decide o que pode ser gravado no pacote. O APL-1 nasceu de 52
    # reescritas editoriais que passavam por barreira nenhuma.
    "app/services/politica_aplicacao.py": 90.0,   # medido 95,6%

    # --- decidem o que o sistema AFIRMA ter feito -------------------------
    # Ponto unico de escrita de status (M17). Ramo nao exercitado aqui e
    # revisao terminal regredindo, ou cancelamento perdido.
    "app/services/transicao.py": 90.0,        # medido 100,0%
    # Desfecho por escopo (P0.2): e ele que separa "Concluido" de "Concluido
    # Parcial". Linha morta aqui volta a dizer que deu tudo certo.
    "app/services/escopos.py": 80.0,          # medido 87,7%
    "app/services/cobertura.py": 85.0,        # medido 94,8%

    # --- freios -----------------------------------------------------------
    # O teto de gasto. Ramo nao exercitado aqui e o freio que nao freia.
    "app/services/custos.py": 90.0,           # medido 97,5%
    # O lease do P0.5: sem ele duas revisoes concorrentes apagam a pasta uma
    # da outra — e o desfecho BOM e so pagar dobrado.
    "app/services/execucao.py": 80.0,         # medido 88,5%

    # --- sinal de vida ----------------------------------------------------
    "app/core/progresso.py": 85.0,            # medido 93,4%
}

# Os mesmos scripts da CI, na mesma ordem. `testar_fluxo` NUNCA entra: cobra da
# conta real de IA a cada execucao.
#
# `verificar_acessibilidade_navegador` tambem NAO entra, e o motivo e o mesmo do
# `testar_parecer`: ele exige Edge, entao passaria por dezenas de linhas de
# `app/` na maquina de quem programa e por nenhuma na CI. A cobertura medida
# ficaria dependente da maquina, e o piso — que e um portao — deixaria de
# significar a mesma coisa nos dois lugares. Cobertura de graca so vale se for a
# mesma para todos.
#
# `testar_ortografia`, `testar_dicionario` e `testar_imagem` FALTAVAM aqui ate
# 2026-08-06 — entraram na CI em 2026-08-05 e ninguem os acrescentou nesta
# tupla, entao o comentario acima ("os mesmos scripts da CI") era falso havia
# um dia.
#
# **O efeito medido foi pequeno: 83,3% -> 83,7%.** E vale dizer por que, para
# nao registrar um susto que nao houve: `testar_e2e` roda o worker EM PROCESSO,
# e o worker chama ortografia e dicionario — os modulos ja estavam sendo
# exercitados de lado. Sozinhos, os tres scripts cobrem `ortografia.py` a 96,9%
# e `dicionario.py` a 90,1%.
#
# O defeito, entao, nao e o percentual: e a lista mantida a mao divergir da CI
# em silencio. Desta vez o modulo faltante ja tinha cobertura por outro
# caminho; na proxima pode nao ter, e o piso continuaria verde sobre um modulo
# que ninguem exercita. So apareceu porque um script novo foi somado.
#
# **M2 (2026-09-01): a lista deixou de ser mantida a mao.** Ate esta data ela
# era uma tupla escrita aqui, e o comentario acima ("os mesmos scripts da CI")
# era FALSO pela segunda vez: `testar_marcacao` e `testar_ooxml` estavam na CI
# e nao aqui. O segundo e o que mais pesa — `ooxml.py` REESCREVE o XML do
# arquivo do cliente, e o piso de cobertura estava sendo avaliado sem o unico
# script que o exercita de proposito. A primeira divergencia (2026-08-06) teve
# efeito pequeno porque o modulo faltante ja era coberto de lado; a previsao
# escrita ali era *"na proxima pode nao ter"*. Foi o que aconteceu.
#
# Agora a lista SAI do YAML da CI. Nao ha lista de scripts neste arquivo — ha
# lista de EXCLUSOES, cada uma com o motivo ao lado, que e a unica parte que
# exige julgamento. Acrescentar um passo na CI passa a incluir o script aqui
# sozinho; tira-lo de la, idem.

CAMINHO_CI = os.path.join(RAIZ, ".github", "workflows", "verificacao.yml")

# O que a CI roda e a cobertura NAO mede. Cada linha tem de trazer o motivo:
# excluir sem motivo escrito e reconstruir a lista a mao com outro nome.
EXCLUIDOS_DA_COBERTURA = {
    # Ele e o proprio medidor: rodar-se como subprocesso e recursao.
    "medir_cobertura": "e o proprio medidor",
    # Exige Edge. Passaria por dezenas de linhas de `app/` na maquina de quem
    # programa e por nenhuma na CI — o piso deixaria de significar a mesma
    # coisa nos dois lugares. Cobertura de graca so vale se for a mesma para
    # todos.
    "verificar_acessibilidade_navegador": "exige Edge; a cobertura ficaria "
                                          "dependente da maquina",
    # Na CI ele roda com `--conferir`, que so compara. O medidor chama sem
    # argumento, e sem argumento ele REESCREVE `app/static/app.css`.
    "gerar_css": "sem `--conferir` ele reescreve o app.css",
}

# `testar_fluxo` nao precisa de excecao: ele NUNCA esteve na CI, porque cobra
# da conta real de IA a cada execucao. Se um dia alguem o acrescentar la, a
# derivacao o traria para ca — e e por isso que a linha existe neste
# comentario, para quem for mexer no YAML saber o que esta ligando.


def scripts_da_ci(texto_yaml: str | None = None) -> tuple[str, ...]:
    """
    Os scripts que a CI roda, na ordem em que ela os roda, menos os excluidos.

    Le `python -m scripts.<nome>` do YAML. Repetido entra uma vez so, na
    posicao da primeira aparicao.

    **Falha alto quando nao acha nada.** Zero script casado significa que o
    formato do YAML mudou, e o desfecho tranquilizador — medir zero script e
    imprimir 0% ou, pior, cair numa lista velha — e exatamente o defeito que
    esta funcao existe para impedir. E a licao do `testar_rotas`, que na
    primeira versao varria zero rota e passava com zero verificacoes.
    """
    if texto_yaml is None:
        with open(CAMINHO_CI, encoding="utf-8") as f:
            texto_yaml = f.read()
    achados = re.findall(r"python -m scripts\.([a-zA-Z_][a-zA-Z_0-9]*)",
                         texto_yaml)
    if not achados:
        raise RuntimeError(
            f"nenhum `python -m scripts.<nome>` em {CAMINHO_CI} — o formato do "
            "YAML mudou, e medir cobertura sobre uma lista vazia diria 0% com "
            "cara de medicao valida"
        )
    ordenados: list[str] = []
    for nome in achados:
        if nome not in ordenados and nome not in EXCLUIDOS_DA_COBERTURA:
            ordenados.append(nome)
    return tuple(ordenados)


def _autoteste_derivacao() -> None:
    """
    Antes de derivar de verdade, provar que a derivacao ainda enxerga.

    Mesmo motivo do `_autoteste_saida` e do autoteste do
    `verificar_html_seguro`: leitor que parou de reconhecer o padrao devolve
    lista vazia ou lista curta, e os dois desfechos sao silenciosos.
    """
    def yml(*linhas: str) -> str:
        return "\n".join(f"      - run: {l}" for l in linhas)

    casos = [
        (yml("python -m scripts.testar_ia"), ("testar_ia",)),
        # ordem preservada, e repetido conta uma vez so
        (yml("python -m scripts.testar_b",
             "python -m scripts.testar_a",
             "python -m scripts.testar_b"), ("testar_b", "testar_a")),
        # digito no nome — o `testar_e2e` ja escapou de um regex `[a-z_]+`
        (yml("python -m scripts.testar_e2e"), ("testar_e2e",)),
        # argumento depois do nome nao vira nome, e excluido nao entra
        (yml("python -m scripts.gerar_css --conferir",
             "python -m scripts.testar_log"), ("testar_log",)),
        (yml("python -m scripts.medir_cobertura"), ()),
    ]
    for texto, esperado in casos:
        obtido = scripts_da_ci(texto)
        if obtido != esperado:
            raise SystemExit(
                f"[FALHA] autoteste da derivacao: {texto!r} devia dar "
                f"{esperado} e deu {obtido}"
            )
    # E o caso que nao pode passar em silencio.
    try:
        scripts_da_ci(yml("pytest", "ruff check ."))
    except RuntimeError:
        pass
    else:
        raise SystemExit(
            "[FALHA] autoteste da derivacao: YAML sem `python -m scripts.` "
            "tinha de levantar, e nao levantou"
        )

# Arquivos de `app/` que nao sao codigo de aplicacao a medir.
_IGNORAR_ARQUIVO = ("__init__.py",)


def linhas_executaveis(caminho: str) -> set[int]:
    """
    As linhas que PODEM ser executadas neste arquivo — o denominador.

    Sai da compilacao, nao de heuristica de texto: compila-se o fonte e caminha-se
    a arvore de objetos de codigo (funcao, classe, compreensao, lambda) colhendo os
    numeros de linha que o interpretador reconhece como executaveis. E o mesmo
    conjunto que o monitor pode notificar, e por isso e o unico denominador que nao
    mente nos dois sentidos: contar `def`/docstring/comentario como executavel
    afundaria o percentual; ignorar corpo de funcao aninhada o inflaria.

    Compilar NAO importa o modulo: nenhum efeito colateral, nenhuma conexao aberta.
    """
    with open(caminho, encoding="utf-8") as f:
        fonte = f.read()
    try:
        codigo = compile(fonte, caminho, "exec")
    except SyntaxError:
        return set()

    linhas: set[int] = set()
    pilha = [codigo]
    while pilha:
        atual = pilha.pop()
        for _inicio, _fim, numero in atual.co_lines():
            if numero:
                linhas.add(numero)
        for constante in atual.co_consts:
            if hasattr(constante, "co_lines"):
                pilha.append(constante)
    return linhas


def modulos_de_app() -> dict[str, set[int]]:
    """Todo `.py` de `app/` -> linhas executaveis. O denominador completo."""
    mapa: dict[str, set[int]] = {}
    for raiz, pastas, arquivos in os.walk(PASTA_APP):
        pastas[:] = [p for p in pastas if p != "__pycache__"]
        for nome in arquivos:
            if not nome.endswith(".py") or nome in _IGNORAR_ARQUIVO:
                continue
            caminho = os.path.join(raiz, nome)
            linhas = linhas_executaveis(caminho)
            if linhas:
                mapa[caminho] = linhas
    return mapa


def rodar(scripts: tuple[str, ...]) -> tuple[dict[str, set[int]], list[str]]:
    """Roda cada script num processo proprio e junta as linhas vistas."""
    vistas: dict[str, set[int]] = {}
    quebrados: list[str] = []
    pasta = tempfile.mkdtemp(prefix="cobertura_")

    for i, modulo in enumerate(scripts, 1):
        saida = os.path.join(pasta, f"{modulo}.json")
        inicio = time.monotonic()
        proc = subprocess.run(
            [sys.executable, "-m", "scripts._cobertura_wrapper", modulo, saida],
            cwd=RAIZ, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        decorrido = time.monotonic() - inicio
        marca = "ok " if proc.returncode == 0 else "RUIM"
        print(f"  [{i:2d}/{len(scripts)}] {marca} {modulo:24s} {decorrido:5.1f}s")
        if proc.returncode != 0:
            quebrados.append(modulo)
            # A saida do script quebrado tem de APARECER (2026-08-06).
            #
            # Ate aqui ela era capturada e jogada fora, e o relatorio final
            # dizia so "1 script(s) sairam com erro: testar_renderizador". Na
            # CI isso e um beco sem saida: o script passa sozinho no passo
            # dele e falha aqui, e nao ha nenhum outro lugar onde olhar — a
            # mesma forma de falha que a coluna `erro` da revisao resolveu, e
            # pelo mesmo motivo (quem esta olhando nao tem como abrir o
            # terminal daquele processo).
            #
            # So o FIM de cada fluxo: um script verboso despejaria milhares de
            # linhas no log e enterraria os outros 26 resultados.
            for rotulo, texto in (("stdout", proc.stdout), ("stderr", proc.stderr)):
                linhas = [l for l in (texto or "").splitlines() if l.strip()]
                if not linhas:
                    continue
                print(f"         --- {modulo} {rotulo} (ultimas 25 linhas) ---")
                for linha in linhas[-25:]:
                    print(f"         | {linha[:160]}")

        if os.path.exists(saida):
            with open(saida, encoding="utf-8") as f:
                for arquivo, linhas in json.load(f).items():
                    vistas.setdefault(arquivo, set()).update(linhas)

    import shutil
    shutil.rmtree(pasta, ignore_errors=True)
    return vistas, quebrados


def main(argv=None) -> int:
    # Antes de qualquer coisa: o medidor tem de sobreviver ao que ele mesmo
    # captura dos 36 subprocessos. Autoteste primeiro, pelo mesmo motivo que
    # o `verificar_html_seguro` e o `verificar_docs` se autotestam antes de
    # varrer — ferramenta que parou de enxergar o defeito imprime verde.
    _autoteste_saida()
    _autoteste_derivacao()
    _saida_resiliente(sys.stdout)
    _saida_resiliente(sys.stderr)

    p = argparse.ArgumentParser(
        prog="python -m scripts.medir_cobertura",
        description="Cobertura de linha de app/, com piso que falha na CI.",
    )
    p.add_argument("--detalhe", action="store_true",
                   help="tabela por modulo, do menos coberto para o mais")
    p.add_argument("--so", default=None,
                   help="lista de scripts separada por virgula (para depurar)")
    args = p.parse_args(argv)

    scripts = (tuple(s.strip() for s in args.so.split(","))
               if args.so else scripts_da_ci())

    print("=" * 74)
    print("COBERTURA DE LINHA DE app/ — CUSTO ZERO")
    print("=" * 74)
    print(f"\n  piso: {PISO_PERCENTUAL:.0f}% (definido em {PISO_DEFINIDO_EM};")
    print(f"        origem: {PISO_ORIGEM})")
    print(f"\n  rodando {len(scripts)} script(s), um processo por script:\n")

    denominador = modulos_de_app()
    vistas, quebrados = rodar(scripts)

    total_linhas = sum(len(v) for v in denominador.values())
    por_modulo: list[tuple[float, str, int, int]] = []
    total_cobertas = 0
    for caminho, executaveis in denominador.items():
        cobertas = executaveis & vistas.get(caminho, set())
        total_cobertas += len(cobertas)
        rel = os.path.relpath(caminho, RAIZ).replace(os.sep, "/")
        pct = 100.0 * len(cobertas) / len(executaveis)
        por_modulo.append((pct, rel, len(cobertas), len(executaveis)))

    percentual = 100.0 * total_cobertas / total_linhas if total_linhas else 0.0

    if args.detalhe:
        print("\n  por modulo (menos coberto primeiro):\n")
        for pct, rel, cob, exe in sorted(por_modulo):
            print(f"    {pct:5.1f}%  {cob:5d}/{exe:<5d}  {rel}")

    print("\n" + "-" * 74)
    print(f"  {len(denominador)} modulo(s) de app/")
    print(f"  {total_cobertas} de {total_linhas} linhas executaveis")
    print(f"  COBERTURA: {percentual:.1f}%   (piso {PISO_PERCENTUAL:.0f}%)")

    descobertos = [m for m in sorted(por_modulo) if m[0] == 0.0]
    if descobertos:
        print(f"\n  {len(descobertos)} modulo(s) com ZERO linha coberta:")
        for _pct, rel, _c, exe in descobertos:
            print(f"    - {rel} ({exe} linhas)")
        print("  Zero nao e sempre defeito (modulo so usado em producao), mas e")
        print("  sempre uma escolha — e vale ser deliberada.")

    if quebrados:
        print(f"\n  {len(quebrados)} script(s) sairam com erro: {', '.join(quebrados)}")
        print("  A cobertura acima foi medida com eles quebrados, entao esta")
        print("  SUBESTIMADA. Conserte-os antes de acreditar no numero.")
        print("=" * 74)
        return 1

    # Pisos por modulo (TST-5): o total pode estar folgado e um modulo critico
    # ter caido. Media esconde exatamente isso.
    abaixo: list[str] = []
    medidos = {rel: pct for pct, rel, _c, _e in por_modulo}
    for rel, piso in sorted(PISOS_POR_MODULO.items()):
        pct = medidos.get(rel)
        if pct is None:
            abaixo.append(f"{rel}: nao encontrado em app/ (renomeado? o piso ficou orfao)")
        elif pct < piso:
            abaixo.append(f"{rel}: {pct:.1f}% < piso de {piso:.0f}%")
        else:
            print(f"  piso de modulo ok: {rel} {pct:.1f}% (>= {piso:.0f}%)")
    if abaixo:
        print("\n  PISO DE MODULO ESTOURADO:")
        for linha in abaixo:
            print(f"    - {linha}")
        print("\n  Estes modulos escrevem no arquivo do cliente. O total pode")
        print("  continuar folgado e a rede ter aberto justo aqui.")
        print("=" * 74)
        return 1

    if percentual < PISO_PERCENTUAL:
        print(f"\n  ABAIXO DO PISO: {percentual:.1f}% < {PISO_PERCENTUAL:.0f}%")
        print("\n  Alguma coisa entrou em app/ sem verificacao, ou uma verificacao")
        print("  parou de passar por onde passava. Duas saidas honestas: cobrir o")
        print("  que entrou, ou baixar o piso com data e motivo escritos ao lado.")
        print("  Baixar sem motivo escrito e desligar o alarme.")
        print("=" * 74)
        return 1

    print("\n  Acima do piso.")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
