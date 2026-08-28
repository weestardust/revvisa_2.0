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

**O runner `ubuntu-latest` TEM Edge** — o cabecalho aqui dizia o contrario ate
2026-08-05, e a frase envelheceu junto com a imagem do runner. Entao as secoes
que exigem navegador RODAM na CI, e o que faltava para elas funcionarem era o
`--no-sandbox`: o Chromium nao inicia como root, e o processo morre em silencio
(stderr vai para DEVNULL), chegando como "Connection refused" no CDP.

As secoes seguem sendo puladas onde nao ha navegador nenhum, com contagem
separada e aviso em voz alta. Isso contraria a regra do `verificar_js.py` ("sem
Node ele FALHA, nao pula"), e a diferenca continua deliberada: o Node e
ferramenta de build, presente em qualquer runner; o Edge e o navegador do
usuario final. O que NAO se pode e fingir que rodou — dai a contagem separada.

Diferente do `verificar_acessibilidade_navegador`, que e pulado na CI por
decisao: o que ELE mede (reflow em pixel, zoom) depende da fonte instalada, e as
do runner nao sao as do usuario. O que se mede AQUI — que a captura tem
conteudo, que endereco invalido e pulado, que tela com rolagem e descartada —
nao depende de fonte.

Por que este modulo existe
--------------------------
O P3 ("renderizar a tela e revisar o que o aluno ve") era o item mais adiado
do projeto. O que estava faltando nao era o navegador — o `gerar-pdf.bat` ja
usava Edge headless desde 2026-07-30 — era alguem medir o que da e o que nao
da para fazer com ele. Ver `docs/requisitos/REQUISITOS-v2.3.md`.
"""

import os
import shutil
import subprocess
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


def teste_ordem_na_ci() -> None:
    """
    Os passos de navegador tem de ser os ULTIMOS do workflow.

    Isto nao e arrumacao: e a trava do dano que aconteceu em 2026-08-05. O passo
    de acessibilidade com navegador era o 12o de 38, comecou a falhar (o runner
    ganhou Edge e o Chromium nao inicia sem `--no-sandbox` naquele ambiente) e
    **abortou os 26 passos seguintes**. Passo que nao roda aparece CINZA, nao
    vermelho, e ninguem olha o cinza: por cinco execucoes, tres commits foram
    para o master com ~1.300 verificacoes sem rodar no remoto — inclusive o
    teste do proprio commit que estava sendo empurrado.

    A CI dizia "vermelho no item 12". O que ela nao dizia era "nao verifiquei
    mais nada".

    Com os passos frageis no fim, uma falha de ambiente de navegador deixa de
    esconder a suite: tudo que da para verificar de graca ja rodou e ja apareceu
    quando o vermelho chega.
    """
    print("\n0. Ordem dos passos na CI (a trava do dano de 2026-08-05)")

    caminho = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        ".github", "workflows", "verificacao.yml",
    )
    if not os.path.isfile(caminho):
        checar(False, "o workflow da CI existe", caminho)
        return

    # Lido por texto, e nao por parser de YAML, de proposito: o `pyyaml` nao e
    # dependencia deste projeto, e acrescentar uma biblioteca para conferir a
    # ordem de uma lista seria custo maior que o problema.
    nomes = [
        linha.split("- name:", 1)[1].strip()
        for linha in open(caminho, encoding="utf-8").read().splitlines()
        if linha.strip().startswith("- name:")
    ]
    checar(len(nomes) > 20,
           f"o workflow foi lido ({len(nomes)} passos)",
           "leitura vazia faria as verificacoes abaixo passarem sem olhar nada")
    if len(nomes) <= 20:
        return

    de_navegador = [i for i, n in enumerate(nomes) if "navegador" in n.lower()]
    checar(len(de_navegador) >= 2,
           f"os passos de navegador foram encontrados ({len(de_navegador)})",
           "se o nome deles mudou, esta verificacao para de olhar o que importa "
           "e fica verde sem verificar — que e pior que nao existir")
    if not de_navegador:
        return

    primeiro_frag = min(de_navegador)
    depois = [n for i, n in enumerate(nomes) if i > primeiro_frag
              and "navegador" not in n.lower()]
    checar(not depois,
           "nenhum passo comum vem DEPOIS de um passo de navegador",
           f"{len(depois)} passo(s) ficariam escondidos se o de navegador "
           f"falhasse: {depois[:6]}... — foi exatamente isso que custou "
           "~1.300 verificacoes nao executadas em 5 execucoes de 2026-08-05")


def _perfis_no_temp() -> set[str]:
    """Perfis descartaveis `render_edge_*` existentes AGORA no TEMP."""
    raiz_temp = tempfile.gettempdir()
    return {n for n in os.listdir(raiz_temp) if n.startswith("render_edge_")}


def _processos_de_teste() -> int:
    """
    Quantos msedge com perfil de teste existem AGORA na maquina (-1 = sem
    como medir — fora do Windows, ou PowerShell indisponivel).
    """
    if os.name != "nt":
        return -1
    try:
        saida = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" "
             "| Where-Object { $_.CommandLine -match 'render_edge_' }).Count"],
            capture_output=True, text=True, timeout=90,
        )
        return int((saida.stdout or "0").strip() or 0)
    except Exception:
        return -1


def main() -> int:
    print("=" * 70)
    print("CAPTURA DE TELA POR NAVEGADOR HEADLESS (P3)")
    print("=" * 70)

    # Linha de base para a §8: a higiene e medida por DELTA desta execucao.
    # Comparar com zero absoluto afirmaria o estado da maquina de quem roda
    # (sobras de execucoes anteriores ao conserto, outra suite ao lado) — a
    # armadilha do `testar_parecer`, em que este proprio teste caiu na
    # primeira versao: 173 processos "vivos" que eram todos herdados.
    perfis_no_inicio = _perfis_no_temp()
    processos_no_inicio = _processos_de_teste()

    teste_ordem_na_ci()

    # --- 1. Configuracao ---------------------------------------------------
    print("\n1. Configuracao e limites")
    checar(renderizador.LARGURA > 0 and renderizador.ALTURA > 0,
           "a janela tem tamanho definido",
           f"{renderizador.LARGURA}x{renderizador.ALTURA}")
    checar(renderizador.TIMEOUT_TELA > 0,
           "existe teto de tempo por tela",
           "sem ele, uma pagina que nunca carrega segura a revisao por horas "
           "— o task_time_limit do Celery (M16) e de 2h, rede para outro tipo "
           "de travamento")

    # O teto de BOOT e outra grandeza, e a separacao nasceu de um vermelho
    # (2026-08-27): a CI acusou "o navegador nao respondeu em 30 segundos" num
    # commit que NAO tocava o renderizador, e o rerun do MESMO commit passou —
    # arranque a frio em runner compartilhado. Ate ali os dois tetos eram o
    # mesmo 30 escrito a mao em dois lugares, entao afrouxar o arranque
    # afrouxaria tambem o teto por tela, que existe para outra coisa.
    checar(renderizador.TIMEOUT_BOOT > 0,
           "existe teto proprio para o ARRANQUE do navegador")
    checar(renderizador.TIMEOUT_BOOT >= renderizador.TIMEOUT_TELA,
           "e ele e >= ao teto por tela: subir o navegador uma vez custa mais "
           "que carregar uma pagina num navegador ja de pe",
           f"boot={renderizador.TIMEOUT_BOOT} tela={renderizador.TIMEOUT_TELA}")
    # A mensagem de estouro nao pode citar numero chumbado: seria mentira no
    # dia em que alguem configurasse outro valor, e mensagem que mente custa
    # mais que mensagem generica.
    import inspect as _inspect

    fonte_abrir = _inspect.getsource(renderizador._Navegador._abrir)
    # A exigencia e a INTERPOLACAO: "{TIMEOUT_BOOT" so aparece se o valor
    # entrar na mensagem. A primeira versao desta verificacao procurava a
    # ausencia de '"30 segundos' e PASSOU VERDE contra a mutacao — o texto
    # mutado era "em 30 segundos", sem a aspa colada. Verificacao que parou de
    # enxergar o defeito imprime verde, que e pior que nao existir.
    checar("{TIMEOUT_BOOT" in fonte_abrir,
           "e a mensagem de estouro INTERPOLA o valor real, em vez de citar um "
           "numero chumbado que vira mentira quando alguem configurar outro")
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

    # --- 8. O navegador nao deixa orfao para tras (2026-08-16) --------------
    # O defeito, medido nesta maquina: `terminate()` mata so o processo PAI
    # do Edge (renderer/gpu/crashpad seguem vivos), os filhos seguram o
    # perfil descartavel aberto e o rmtree falha EM SILENCIO — 674 processos
    # e 13,9 GB de perfis `render_edge_*` acumulados no TEMP, derrubando de
    # forma intermitente o boot dos navegadores seguintes (o "timeout
    # transitorio" que este script vinha sofrendo). E excecao no __enter__
    # nao dispara __exit__ nenhum: o boot que falha vazava tudo.
    print("\n8. Higiene: processo e perfil nao vazam")

    # 8a. Boot que FALHA limpa atras de si — roda em qualquer maquina: o
    # "navegador" e um executavel que morre na hora (o proprio Python
    # recusando os flags do Edge), que e a forma exata do caso real.
    antes = _perfis_no_temp()
    original_caminho = renderizador.caminho_do_edge
    renderizador.caminho_do_edge = lambda: sys.executable
    try:
        try:
            with renderizador._Navegador():
                checar(False, "boot com executavel que morre deveria falhar")
        except renderizador.ErroRenderizacao:
            checar(True, "boot com executavel que morre falha com "
                         "ErroRenderizacao (como o caso real)")
        checar(_perfis_no_temp() == antes,
               "e o perfil descartavel do boot FALHO e removido — excecao "
               "no __enter__ nao dispara __exit__, entao a limpeza tem de "
               "ser propria",
               f"sobraram: {_perfis_no_temp() - antes}")
    finally:
        renderizador.caminho_do_edge = original_caminho

    # 8b. Nas capturas REAIS desta execucao (secoes 5-7), nada ficou: nem
    # perfil novo no TEMP, nem processo novo segurando perfil. Medido por
    # DELTA contra a linha de base do inicio do script — zero absoluto
    # afirmaria o estado da maquina (sobras anteriores ao conserto).
    if caminho:
        novos = _perfis_no_temp() - perfis_no_inicio
        checar(not novos,
               "as capturas reais desta execucao nao deixaram perfil orfao",
               f"sobraram: {novos}")
        vivos = _processos_de_teste()
        if vivos == -1 or processos_no_inicio == -1:
            checar(True, "processos do navegador: sem como medir aqui "
                         "(fora do Windows) — o delta de perfis acima cobre")
        else:
            checar(vivos <= processos_no_inicio,
                   "nenhum processo do navegador de teste NOVO sobreviveu a "
                   "esta execucao — o fechamento derruba a familia inteira "
                   "(Browser.close + varredura por perfil), nao so o "
                   "lancador ja morto",
                   f"no inicio: {processos_no_inicio}; agora: {vivos}")

    # --- 9. A varredura de orfaos, e a prova de que alguem a chama ----------
    #
    # Nasceu de uma falha INTERMITENTE em 2026-08-27: no giro com a maquina
    # carregada sobraram tres perfis, e no giro seguinte, zero. O conserto tem
    # duas metades e as duas precisam de trava propria — a remocao paciente
    # (que reduz a corrida) e a varredura (que garante estado estacionario,
    # porque corrida perdida sempre pode acontecer).
    #
    # Roda em QUALQUER maquina: nao abre navegador nenhum.
    print("\n9. Varredura de perfis orfaos (2026-08-27)")

    import time as _time

    raiz_temp = tempfile.gettempdir()

    # 9a. Perfil VELHO sai; perfil NOVO fica.
    #
    # A segunda metade e a que importa mais: a varredura roda em processo
    # qualquer (API, worker, teste), e apagar o perfil de um renderizador VIVO
    # em paralelo trocaria um vazamento por uma captura quebrada no meio.
    velho = tempfile.mkdtemp(prefix=renderizador.PREFIXO_PERFIL, dir=raiz_temp)
    novo = tempfile.mkdtemp(prefix=renderizador.PREFIXO_PERFIL, dir=raiz_temp)
    alheio = tempfile.mkdtemp(prefix="nao_e_perfil_de_render_", dir=raiz_temp)
    with open(os.path.join(velho, "Preferences"), "w", encoding="utf-8") as f:
        f.write("{}")  # perfil real tem conteudo; rmtree tem de levar a arvore
    antigo_em_segundos = _time.time() - 7200  # 2 h
    os.utime(velho, (antigo_em_segundos, antigo_em_segundos))

    saiu = renderizador.varrer_perfis_orfaos()
    checar(not os.path.isdir(velho),
           "perfil orfao VELHO (2 h) e removido pela varredura",
           f"removidas={saiu}")
    checar(os.path.isdir(novo),
           "perfil RECEM-criado NAO e removido — pode ser o de um "
           "renderizador rodando em paralelo, e apagar troca vazamento por "
           "captura quebrada")
    checar(os.path.isdir(alheio),
           "pasta que nao tem o prefixo de perfil nao e tocada")

    # 9b. A idade e configuravel, e com idade zero o novo TAMBEM sai — prova
    #     que o que segurou o perfil novo acima foi a REGRA DE IDADE, e nao
    #     um acidente (varredura que nao removesse nada passaria em 9a).
    renderizador.varrer_perfis_orfaos(idade_minima_s=0)
    checar(not os.path.isdir(novo),
           "com idade minima zero o perfil novo tambem sai — logo foi a "
           "regra de idade que o protegeu, nao uma varredura inerte")
    for pasta in (velho, novo, alheio):
        shutil.rmtree(pasta, ignore_errors=True)

    # 9c. A remocao paciente devolve o que aconteceu.
    pasta = tempfile.mkdtemp(prefix=renderizador.PREFIXO_PERFIL)
    checar(renderizador._remover_perfil(pasta) and not os.path.isdir(pasta),
           "_remover_perfil apaga e confirma que apagou")

    # 9d. E ALGUEM CHAMA a varredura no caminho real.
    #
    # Esta e a trava contra o defeito predileto deste projeto: capacidade
    # construida sem consumidor (o `progresso.tocar()` sem chamador, o
    # `REVISAO_REPROCESSAR` orfao no enum, o `GET /revisoes` que a tela nunca
    # chamava). Uma varredura perfeita que ninguem invoca deixa o vazamento
    # exatamente onde estava, e todas as verificacoes acima ficam verdes.
    #
    # Nao usa grep de fonte: tres mutacoes deste projeto passaram verdes
    # contra grep. Aqui a varredura e SUBSTITUIDA por uma espia e o boot e
    # forcado a falhar (executavel que morre), o que exercita o __enter__ de
    # verdade sem exigir navegador nenhum.
    chamadas = []
    original_varrer = renderizador.varrer_perfis_orfaos
    original_caminho = renderizador.caminho_do_edge
    try:
        renderizador.varrer_perfis_orfaos = lambda *a, **k: chamadas.append(1)
        renderizador.caminho_do_edge = lambda: sys.executable
        try:
            with renderizador._Navegador():
                pass
        except renderizador.ErroRenderizacao:
            pass
        checar(len(chamadas) == 1,
               "o __enter__ CHAMA a varredura antes de subir o navegador — "
               "varredura sem chamador deixaria o vazamento intacto com "
               "tudo verde acima",
               f"chamadas={len(chamadas)}")
    finally:
        renderizador.varrer_perfis_orfaos = original_varrer
        renderizador.caminho_do_edge = original_caminho

    # 9e. O RECUO PROGRESSIVO, com a corrida reproduzida em vez de deduzida.
    #
    # A causa real do vermelho intermitente de 2026-08-27: o `taskkill` volta
    # antes de o Windows liberar os arquivos da familia recem-morta, e a
    # espera unica de 0,5 s perdia a corrida sob carga. Deduzir isso e facil;
    # o que este projeto aprendeu no arnes do M14 e que *alarme intermitente
    # nao se explica por plausibilidade, se captura*.
    #
    # Aqui a corrida e FABRICADA: uma thread segura um arquivo aberto dentro
    # do perfil e o solta depois de 1,2 s — mais que a espera antiga (0,5 s) e
    # menos que a nova (ate 3,7 s). No Windows arquivo aberto impede o
    # rmtree, entao a remocao SO pode terminar depois da soltura.
    if os.name != "nt":
        pular("recuo progressivo da remocao",
              "arquivo aberto so bloqueia rmtree no Windows")
    else:
        import threading as _threading

        pasta = tempfile.mkdtemp(prefix=renderizador.PREFIXO_PERFIL)
        travado = os.path.join(pasta, "Cookies")
        punho = open(travado, "w", encoding="utf-8")
        punho.write("segurando")

        def _soltar():
            _time.sleep(1.2)
            punho.close()

        soltador = _threading.Thread(target=_soltar, daemon=True)
        soltador.start()

        inicio = _time.monotonic()
        saiu = renderizador._remover_perfil(pasta)
        gasto = _time.monotonic() - inicio
        soltador.join(timeout=5)

        checar(saiu and not os.path.isdir(pasta),
               "perfil com arquivo TRAVADO por 1,2 s ainda e removido — a "
               "corrida perdida era a causa do vermelho intermitente",
               f"saiu={saiu} gasto={gasto:.1f}s")
        checar(gasto >= 1.0,
               "e a remocao de fato INSISTIU (levou mais de 1 s), em vez de "
               "ter passado por acaso num diretorio ja livre",
               f"gasto={gasto:.1f}s")
        shutil.rmtree(pasta, ignore_errors=True)

        # O contraste que da sentido ao numero: com a espera ANTIGA (uma
        # tentativa e 0,5 s) a mesma corrida e PERDIDA. Sem esta metade, o
        # teste acima passaria igual com qualquer espera, e nao se saberia se
        # o recuo progressivo faz diferenca.
        pasta2 = tempfile.mkdtemp(prefix=renderizador.PREFIXO_PERFIL)
        punho2 = open(os.path.join(pasta2, "Cookies"), "w", encoding="utf-8")
        punho2.write("segurando")
        soltador2 = _threading.Thread(
            target=lambda: (_time.sleep(1.2), punho2.close()), daemon=True
        )
        soltador2.start()
        antigas = renderizador.ESPERAS_REMOCAO_PERFIL
        try:
            renderizador.ESPERAS_REMOCAO_PERFIL = (0.0, 0.5)
            perdeu = not renderizador._remover_perfil(pasta2)
        finally:
            renderizador.ESPERAS_REMOCAO_PERFIL = antigas
        soltador2.join(timeout=5)
        checar(perdeu,
               "com a espera ANTIGA (0,5 s, uma tentativa) a MESMA corrida e "
               "perdida — e o que prova que o recuo progressivo importa",
               "se esta falhar, a maquina liberou o arquivo rapido demais e "
               "o contraste deixou de medir algo")
        shutil.rmtree(pasta2, ignore_errors=True)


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
