"""
Captura de tela de um curso, por navegador headless (P3, fatia 1).

O que este modulo faz
---------------------
Abre o Microsoft Edge em modo headless, navega por uma lista de enderecos e
devolve uma captura de cada um, no formato que `app/services/ia.py` consome.
Serve ao caso em que **cada tela do curso e uma pagina propria**.

O que ele NAO faz — leia antes de prometer qualquer coisa
---------------------------------------------------------
Estas fronteiras foram medidas em 2026-08-02, nos materiais reais do projeto,
e nao sao pessimismo: sao o que os arquivos mostram.

1. **Nao clica em nada.** Curso de autoria (Storyline, Rise) e uma aplicacao
   de pagina unica que avanca por interacao. Medido no curso real da CAIXA
   (`js/engine.js`): sao **68 telas dentro de um unico HTML**, e a funcao
   `next()` so avanca depois que `screenComplete()` aprova — que exige nome
   digitado, avatar escolhido, cargo, certificacoes e autoavaliacao completa.
   Um robo que so clica em "proximo" **para na 7a tela e nao sai de la**.
   Chegar as demais e simular o aluno, ou seja, QA funcional automatizado
   (o P6.4), que e outro produto.

2. **Nao renderiza o pacote montado a partir de um endereco web.** O
   `baixador.py` baixa so `.html`, `.js` e `.json` — **sem CSS e sem imagem**,
   por decisao registrada. Renderizar aquilo daria texto preto sobre fundo
   branco, e a IA de visao apontaria "sem contraste" e "imagem quebrada" em
   toda tela: ruido puro, exatamente o que envenena o relatorio.

3. **Nao substitui os prints que o material ja traz.** Quando o curso vem do
   export de traducao do Storyline, os prints sao do PROPRIO Storyline, em
   1920x1080, com o estado real de cada tela. Isso e melhor do que qualquer
   coisa que se renderize aqui, e continua sendo o caminho preferencial.

4. **Tela que depende de estado sai vazia.** Uma tela de relatorio final
   renderizada sem o aluno ter respondido nada mostra campos em branco. A IA
   apontaria "conteudo incompleto" — falso positivo garantido. Por isso o
   chamador decide QUAIS enderecos valem a pena; este modulo nao adivinha.

Por que Edge headless, e nao uma biblioteca
-------------------------------------------
Mesma doutrina do `gerar-pdf.bat`: um renderizador que nao seja navegador de
verdade mostra uma tela que o aluno nunca vera. E o Edge ja esta em toda
maquina Windows da empresa — nenhuma dependencia nova de codigo, nenhum
download de binario de navegador (que e o que `playwright install` faz).

A conversa com o navegador usa o Chrome DevTools Protocol por WebSocket.
`httpx` e `websockets` ja estao instalados (o segundo vem com o
`uvicorn[standard]`), entao nao ha pacote novo — mas `websockets` passou a ser
dependencia DIRETA e foi declarado no `requirements.txt` por causa disto.
"""

from __future__ import annotations

import base64
import contextlib
import functools
import hashlib
import json
import logging
import os
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler

import httpx

logger = logging.getLogger(__name__)

# Onde o Edge costuma estar no Windows. A ordem e a mesma do `gerar-pdf.bat`,
# que ja resolvia isto em `.bat` desde 2026-07-30.
_CAMINHOS_EDGE = (
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe",
)

# Tamanho da janela. 1366x768 e a resolucao mais comum em maquina corporativa,
# e e nela que o curso vai ser visto — renderizar em 4K mostraria um layout
# que o aluno nao encontra.
LARGURA = int(os.getenv("RENDER_LARGURA", "1366"))
ALTURA = int(os.getenv("RENDER_ALTURA", "768"))

# Prefixo do perfil descartavel. Uma constante, e nao a string repetida, porque
# tres lugares dependem de ela ser a MESMA: quem cria (`mkdtemp`), quem mata a
# familia por linha de comando e quem varre orfaos.
PREFIXO_PERFIL = "render_edge_"

# Esperas entre as tentativas de remover o perfil (segundos, cumulativas).
#
# Nasceu de uma falha INTERMITENTE do testar_renderizador em 2026-08-27: no
# giro em que a maquina estava carregada (a suite inteira instrumentada, o
# script levando 118 s em vez de 85 s) sobraram tres perfis; no giro seguinte,
# zero. A causa nao e o `taskkill` falhar — e ele VOLTAR antes de o Windows
# liberar os arquivos da familia recem-morta. Espera unica de 0,5 s acerta o
# caso comum e perde justamente quando a maquina esta ocupada, que e quando o
# worker de producao tambem vai estar.
#
# Recuo progressivo em vez de uma espera longa: o caso comum sai na primeira
# tentativa, sem custo, e o caso ruim tem ~3,7 s de folga em vez de 0,5.
ESPERAS_REMOCAO_PERFIL = (0.0, 0.2, 0.5, 1.0, 2.0)

# Idade minima para um perfil ser considerado orfao pela varredura.
#
# 1 h e MUITO maior que qualquer sessao de captura legitima (o teto por tela e
# TIMEOUT_TELA, 30 s), e o numero e conservador de proposito: a varredura roda
# em processo qualquer — API, worker, teste — e nao pode apagar o perfil VIVO
# de um renderizador rodando em paralelo. Mesma convencao do
# LIMPEZA_IDADE_MINIMA_PASTA_MINUTOS do limpeza.py, e pelo mesmo motivo.
IDADE_MINIMA_PERFIL_ORFAO_S = float(
    os.getenv("RENDER_IDADE_ORFAO_S", "3600")
)


def _remover_perfil(caminho: str) -> bool:
    """
    Apaga o perfil descartavel, insistindo com recuo progressivo.

    Devolve se a pasta saiu. O chamador registra o que nao saiu — perfil
    orfao SILENCIOSO foi o defeito de 2026-08-16 (674 processos e 13,9 GB
    acumulados), e voltar a esconder isso seria desfazer aquele conserto.
    """
    for espera in ESPERAS_REMOCAO_PERFIL:
        if espera:
            time.sleep(espera)
        shutil.rmtree(caminho, ignore_errors=True)
        if not os.path.isdir(caminho):
            return True
    return False


def varrer_perfis_orfaos(idade_minima_s: float | None = None) -> int:
    """
    Remove perfis `render_edge_*` velhos deixados por execucoes anteriores.

    Existe porque a remocao no fechamento, por mais paciente que seja, e uma
    corrida que se pode perder — e sem varredura NAO HA estado estacionario:
    o que escapa fica para sempre. No Windows o `%TEMP%` e limpo de vez em
    quando pelo proprio sistema; num Linux o `/tmp` depende de politica da
    maquina, e a VM de producao roda captura em toda revisao de SCORM.

    So toca pasta mais velha que `idade_minima_s` (1 h por padrao): a
    varredura roda em qualquer processo, e apagar o perfil de um renderizador
    VIVO em paralelo trocaria um vazamento por uma captura quebrada.

    Nunca levanta: limpeza que derruba a revisao do cliente e pior que a
    sujeira que ela remove. Devolve quantas pastas sairam.
    """
    if idade_minima_s is None:
        idade_minima_s = IDADE_MINIMA_PERFIL_ORFAO_S
    temporaria = tempfile.gettempdir()
    limite = time.time() - idade_minima_s
    removidas = 0
    try:
        nomes = os.listdir(temporaria)
    except OSError:  # pragma: no cover - TEMP ilegivel nao e problema daqui
        return 0
    for nome in nomes:
        if not nome.startswith(PREFIXO_PERFIL):
            continue
        caminho = os.path.join(temporaria, nome)
        try:
            if not os.path.isdir(caminho):
                continue
            if os.path.getmtime(caminho) > limite:
                continue  # pode estar em uso agora
        except OSError:
            continue
        shutil.rmtree(caminho, ignore_errors=True)
        if not os.path.isdir(caminho):
            removidas += 1
    if removidas:
        logger.info(
            "Varredura removeu %d perfil(is) orfao(s) de captura.", removidas
        )
    return removidas

# Espera depois do `load` antes de capturar. Animacao de entrada e fonte web
# chegam DEPOIS do evento de carga; capturar na hora pega a tela a meio
# caminho, e meia tela vira achado falso.
ESPERA_APOS_CARGA = float(os.getenv("RENDER_ESPERA_S", "1.5"))

# Teto por tela. Sem isto, uma pagina que nunca termina de carregar trava a
# revisao inteira — e o Celery deste projeto nao tem `task_time_limit`.
TIMEOUT_TELA = float(os.getenv("RENDER_TIMEOUT_S", "30"))

# Teto para o CDP responder depois de iniciar o navegador. SEPARADO do
# TIMEOUT_TELA, e a separacao e o ponto: sao grandezas diferentes — uma e
# "quanto tempo o navegador demora para existir", a outra e "quanto tempo uma
# tela pode demorar para carregar". Ate 2026-08-27 os dois eram o mesmo 30
# escrito a mao em dois lugares, e mexer num mexia no outro por acidente.
#
# 60 s e nao 30: a CI ficou vermelha com "o navegador nao respondeu em 30
# segundos" num commit que NAO tocava o renderizador, e o rerun do MESMO
# commit passou — intermitencia de arranque a frio num runner compartilhado.
# Alarme intermitente ensina a ignorar alarme, e o preco de esperar mais so e
# pago quando algo esta de fato lento: morte de verdade (codigo != 0) continua
# sendo reportada na hora pelo `poll()` abaixo, sem esperar o teto.
TIMEOUT_BOOT = float(os.getenv("RENDER_BOOT_TIMEOUT_S", "60"))

# JPEG, nao PNG: a captura de 1366x768 sai com ~150 KB em JPEG e passa de
# 1 MB em PNG. O teto por imagem da camada de IA e 4 MiB, e nao ha Pillow no
# projeto para reencodar depois — entao pedimos ao navegador ja no formato
# certo. Qualidade 80 preserva texto legivel; abaixo disso o serrilhado da
# fonte comeca a parecer defeito de renderizacao do proprio curso.
QUALIDADE_JPEG = int(os.getenv("RENDER_QUALIDADE", "80"))


class ErroRenderizacao(RuntimeError):
    """Falha ao renderizar. O chamador degrada para 'sem analise visual'."""


def caminho_do_edge() -> str | None:
    """Onde esta o Edge, ou None se nao houver."""
    for bruto in _CAMINHOS_EDGE:
        caminho = os.path.expandvars(bruto)
        if os.path.isfile(caminho):
            return caminho
    # No PATH (Linux/macOS com Edge ou Chrome instalado).
    for nome in ("msedge", "microsoft-edge", "google-chrome", "chromium"):
        achado = shutil.which(nome)
        if achado:
            return achado
    return None


def disponivel() -> bool:
    """Da para renderizar nesta maquina?"""
    return caminho_do_edge() is not None


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Navegador:
    """
    Um Edge headless, falado por CDP.

    Context manager: o processo SEMPRE morre no `__exit__`, inclusive quando a
    renderizacao falha no meio. Navegador headless orfao nao aparece na tela de
    ninguem e fica consumindo memoria ate a maquina reiniciar.
    """

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._perfil: str | None = None
        self._http: httpx.Client | None = None
        self._base = ""
        # Fracao do texto que ficou fora da ultima captura. Ver `_medir_corte`.
        self._ultimo_corte: float = 0.0
        # Hash do TEXTO da ultima tela. Serve para reconhecer tela repetida na
        # sondagem por `#N` — comparar bytes de imagem nao serve: medido, 27 de
        # 67 capturas diferiam byte a byte na condicao identica, por animacao e
        # timing de renderizacao.
        self._ultima_impressao: str = ""

    def __enter__(self) -> "_Navegador":
        executavel = caminho_do_edge()
        if not executavel:
            raise ErroRenderizacao(
                "Microsoft Edge nao encontrado nesta maquina; a captura de "
                "tela nao pode ser feita."
            )

        # Varre o que execucoes anteriores deixaram para tras ANTES de criar o
        # proprio perfil (2026-08-27). Sem isto nao ha estado estacionario: a
        # remocao no fechamento e uma corrida, e o que escapa fica para
        # sempre. Roda aqui, e nao no fechamento, porque no fechamento o
        # perfil desta instancia ainda e novo demais para a regra de idade.
        varrer_perfis_orfaos()

        porta = _porta_livre()
        # Perfil descartavel: sem ele o Edge reaproveita o perfil do usuario,
        # herda sessao, extensao e cookie — e um curso poderia aparecer logado
        # como a pessoa que instalou o navegador.
        self._perfil = tempfile.mkdtemp(prefix=PREFIXO_PERFIL)

        # Falha daqui em diante NAO pode vazar: excecao dentro do __enter__
        # nao dispara __exit__ nenhum (protocolo de context manager), e foi
        # exatamente assim que esta maquina acumulou 674 processos Edge
        # orfaos e 102 perfis de ~210 MB (13,9 GB) — medido em 2026-08-16.
        try:
            return self._abrir(executavel, porta)
        except BaseException:
            self._fechar()
            raise

    def _abrir(self, executavel: str, porta: int) -> "_Navegador":
        self._proc = subprocess.Popen(
            [
                executavel,
                "--headless=new",
                "--disable-gpu",
                f"--remote-debugging-port={porta}",
                f"--user-data-dir={self._perfil}",
                f"--window-size={LARGURA},{ALTURA}",
                "--hide-scrollbars",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                # Sandbox desligado SO onde ele nao inicia, e a condicao importa:
                # `--no-sandbox` remove uma camada de isolamento real, e este
                # navegador abre CONTEUDO DE CLIENTE — inclusive material baixado
                # da internet pela entrada por endereco. Desligar sempre seria
                # trocar seguranca por conveniencia num lugar em que o conteudo
                # nao e nosso, e no Windows (onde o sistema roda hoje) o sandbox
                # funciona.
                #
                # Onde ele NAO inicia: como root, e em runner/container Linux sem
                # namespace de usuario disponivel. Nos dois casos o processo morre
                # em SILENCIO (stderr vai para DEVNULL) e o sintoma que chega e
                # "Connection refused" no CDP — que parece problema de porta.
                # Foi o que derrubou a CI em 5 execucoes seguidas (2026-08-05), e
                # o que derrubaria o renderizador no primeiro deploy em container
                # Linux, que e o plano da secao 6c do plano de evolucao.
                #
                # `GITHUB_ACTIONS` entra na condicao junto do root porque no
                # `ubuntu-latest` os passos NAO rodam como root (o usuario e
                # `runner`), e so a checagem de uid deixaria a CI quebrada pelo
                # mesmo motivo com um conserto que parecia feito.
                *(["--no-sandbox", "--disable-dev-shm-usage"]
                  if (hasattr(os, "geteuid")
                      and (os.geteuid() == 0
                           or os.getenv("GITHUB_ACTIONS") == "true")) else []),
                # O curso pode estar em `file://` e buscar arquivos ao lado.
                "--allow-file-access-from-files",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        self._http = httpx.Client(timeout=10.0)
        self._base = f"http://127.0.0.1:{porta}"

        # Espera o CDP responder. O `gerar-pdf.bat` dorme 3 segundos fixos;
        # aqui perguntamos, que e mais rapido quando sobe logo e mais seguro
        # quando a maquina esta lenta.
        limite = time.monotonic() + TIMEOUT_BOOT
        while time.monotonic() < limite:
            try:
                self._http.get(f"{self._base}/json/version")
                return self
            except httpx.HTTPError:
                codigo = self._proc.poll()
                # Sair com codigo 0 NAO e morte (2026-08-16, capturado em
                # repro): o msedge.exe iniciado pelo Popen e um LANCADOR —
                # entrega ao processo-navegador real e sai com 0 em
                # segundos. Tratar essa saida como "encerrou sozinho" era o
                # falso "timeout transitorio" deste modulo: o navegador
                # estava subindo, e quem tinha saido era o lancador. Morte
                # de verdade e codigo != 0 (flags recusados, crash) ou o
                # CDP nunca responder ate o teto.
                if codigo is not None and codigo != 0:
                    raise ErroRenderizacao(
                        "O navegador encerrou sozinho ao iniciar."
                    )
                time.sleep(0.2)
        raise ErroRenderizacao(
            f"O navegador nao respondeu em {TIMEOUT_BOOT:.0f} segundos "
            "(o processo inicial pode ter saido — e o comportamento de "
            "lancador — mas o CDP nunca subiu)."
        )

    def __exit__(self, *_exc) -> None:
        self._fechar()

    def _fechar(self) -> None:
        """
        Derruba o navegador INTEIRO e apaga o perfil descartavel.

        O defeito original (2026-08-16, capturado em repro, nao deduzido): o
        `terminate()` antigo nao matava NADA no Windows — o msedge.exe que o
        Popen inicia e um LANCADOR que sai com codigo 0 em segundos, entao o
        `if poll() is None` pulava o terminate, e a familia real (browser,
        renderer, gpu, utility, crashpad) ficava viva para sempre. Medido
        nesta maquina: 674 processos e 13,9 GB de perfis `render_edge_*`
        acumulados, degradando o boot dos navegadores SEGUINTES (o "timeout
        transitorio" que o testar_renderizador vinha sofrendo). E `taskkill
        /PID <pid do Popen> /T` tambem nao serve: com o lancador morto, a
        raiz da arvore nao existe mais.

        Dois golpes, nesta ordem:

        1. **`Browser.close` via CDP** — o navegador derruba a PROPRIA
           familia, limpo e rapido, sem depender de arvore de processos;
        2. **martelo por PERFIL (Windows)** — mata todo msedge cuja linha de
           comando carrega o nome unico do perfil descartavel desta
           instancia. E a unica identidade que sobrevive ao lancador morto.

        No POSIX o terminate no Popen segue como aproximacao: la o consumidor
        e o runner efemero da CI, e o processo morre com a maquina.
        """
        # 1. Gracioso, enquanto o canal CDP ainda existe.
        self._pedir_browser_close()
        if self._http is not None:
            try:
                self._http.close()
            except Exception:  # pragma: no cover - fechar nunca derruba
                pass
            self._http = None

        # 2. O martelo, para o que o gracioso nao alcancou (navegador
        # pendurado, CDP que nunca subiu, boot que falhou no meio).
        if os.name == "nt":
            self._matar_familia_no_windows()
            self._proc = None
        elif self._proc is not None:  # pragma: no cover - POSIX/CI
            try:
                if self._proc.poll() is None:
                    self._proc.terminate()
                self._proc.wait(timeout=10)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None

        if self._perfil:
            # O `taskkill` acima VOLTA antes de o Windows liberar os arquivos
            # da familia recem-morta, entao a remocao e uma corrida. A espera
            # unica de 0,5 s que existia aqui acertava o caso comum e perdia
            # sob carga — exatamente o giro em que o testar_renderizador
            # ficou vermelho em 2026-08-27, com a maquina ocupada. O recuo
            # progressivo cobre o caso ruim sem cobrar nada do comum.
            if not _remover_perfil(self._perfil):
                logger.warning(
                    "Perfil descartavel do navegador nao pode ser removido: "
                    "%s (a varredura do proximo boot cuida dele)",
                    self._perfil,
                )
            self._perfil = None

    def _pedir_browser_close(self) -> None:
        """`Browser.close` pelo websocket do NAVEGADOR (nao o da pagina)."""
        if self._http is None:
            return
        try:
            import websockets.sync.client as ws_cliente  # import local

            dados = self._http.get(
                f"{self._base}/json/version", timeout=3.0
            ).json()
            ws_url = dados.get("webSocketDebuggerUrl")
            if not ws_url:
                return
            with ws_cliente.connect(ws_url, max_size=None) as ws:
                ws.send('{"id": 1, "method": "Browser.close"}')
            # Da um instante para a familia sair sozinha antes do martelo.
            time.sleep(0.5)
        except Exception:  # pragma: no cover - o martelo cobre o resto
            pass

    def _matar_familia_no_windows(self) -> None:
        """
        Mata todo msedge cuja linha de comando cita o perfil DESTA instancia.

        Pelo PERFIL, e nao pelo PID: o pid do Popen e o do lancador, que ja
        morreu; o nome unico do `mkdtemp` e a unica identidade que a familia
        inteira carrega (--user-data-dir e herdado por renderer/gpu/utility).
        """
        base = os.path.basename(self._perfil or "")
        if not base:
            return
        comando = (
            "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
            f"Where-Object {{ $_.CommandLine -match '{base}' }} | "
            "ForEach-Object { taskkill /PID $_.ProcessId /T /F 2>$null "
            "| Out-Null }"
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", comando],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=60,
            )
        except Exception:  # pragma: no cover - ultimo recurso ja e o log
            logger.warning(
                "Nao foi possivel varrer a familia do navegador (perfil %s).",
                base,
            )

    @staticmethod
    def _esperar_dom_estabilizar(chamar) -> None:
        """
        Espera o DOM parar de crescer, com teto.

        `load` diz que os RECURSOS chegaram, nao que a tela esta pronta: num
        curso feito em framework de componente o conteudo entra por JavaScript
        depois. Medir o tamanho do DOM duas vezes seguidas e o sinal mais
        barato de "parou de mudar" — nao exige conhecer o framework, que e
        justamente o que nao se pode assumir num pacote de terceiro.
        """
        anterior = -1
        limite = time.monotonic() + min(TIMEOUT_TELA, 10)
        while time.monotonic() < limite:
            r = chamar(
                "Runtime.evaluate",
                {
                    "expression": "document.body ? document.body.innerHTML.length : 0",
                    "returnByValue": True,
                },
                ident=50,
            )
            atual = r.get("result", {}).get("value", 0)
            if atual == anterior:
                return
            anterior = atual
            time.sleep(0.4)

    @staticmethod
    def _medir_corte(chamar) -> float:
        """
        Fracao (0..1) do texto da pagina que NAO aparece na captura.

        Soma o texto de todo elemento com rolagem interna cuja altura de
        conteudo passa da altura visivel, e compara com o texto total. E
        aproximacao — um elemento parcialmente visivel conta inteiro —, e a
        aproximacao erra para MAIS, que e o lado seguro: avisar a toa custa uma
        conferencia; nao avisar esconde 83% de uma tela.

        Falha vira 0.0: a medida e informacao adicional e nao pode derrubar uma
        captura que deu certo.
        """
        # `offsetParent !== null` filtra o que nao esta na tela AGORA. Sem esse
        # filtro a conta sai errada e para MENOS, que e o pior lado: medido no
        # curso da CAIXA, a pagina tem as 67 telas no DOM ao mesmo tempo
        # (57.161 caracteres), mas so 4.855 sao da tela visivel. Dividir o
        # texto oculto pelo total do curso dava **8%**; dividir pelo texto da
        # tela visivel da **96%** — que e a verdade. A primeira versao deste
        # metodo tinha esse defeito e teria deixado passar exatamente as telas
        # que ele existe para barrar.
        expressao = """
        (function () {
          var total = 0, oculto = 0;
          var todos = document.querySelectorAll('*');
          for (var i = 0; i < todos.length; i++) {
            var e = todos[i];
            if (e.offsetParent === null) continue;
            if (e.children.length === 0 && e.innerText) total += e.innerText.length;
            if (e.scrollHeight > e.clientHeight + 8 && e.clientHeight > 0) {
              var t = (e.innerText || '').length;
              var visivel = t * (e.clientHeight / e.scrollHeight);
              oculto += Math.max(0, t - visivel);
            }
          }
          return JSON.stringify({total: total, oculto: oculto});
        })()
        """
        try:
            bruto = chamar(
                "Runtime.evaluate",
                {"expression": expressao, "returnByValue": True},
                ident=92,
            ).get("result", {}).get("value")
            medida = json.loads(bruto or "{}")
            total = float(medida.get("total") or 0)
            if total <= 0:
                return 0.0
            return min(1.0, float(medida.get("oculto") or 0) / total)
        except Exception:  # pragma: no cover - medida e extra, nunca fatal
            return 0.0

    @staticmethod
    def _impressao_do_texto(chamar) -> str:
        """
        Hash do texto visivel — identidade da tela para detectar repeticao.

        Comparar BYTES DE IMAGEM nao funciona: medido no curso real, 27 de 67
        capturas diferiam byte a byte entre duas rodadas na condicao IDENTICA,
        por animacao e timing de renderizacao. O texto e estavel.
        """
        try:
            valor = chamar(
                "Runtime.evaluate",
                {
                    "expression": "document.body ? document.body.innerText : ''",
                    "returnByValue": True,
                },
                ident=93,
            ).get("result", {}).get("value") or ""
            return hashlib.sha256(valor.strip().encode("utf-8")).hexdigest()
        except Exception:  # pragma: no cover - identidade e extra
            return ""

    def capturar(self, endereco: str) -> bytes:
        """Navega e devolve o JPEG da tela. Levanta `ErroRenderizacao`."""
        import websockets.sync.client as ws_cliente  # import local: so aqui

        alvo = self._http.put(f"{self._base}/json/new?about:blank")
        if alvo.status_code >= 400:
            # Versoes recentes do Edge exigem PUT; algumas antigas, GET.
            alvo = self._http.get(f"{self._base}/json/new?about:blank")
        dados = alvo.json()
        ws_url = dados["webSocketDebuggerUrl"]
        alvo_id = dados["id"]

        try:
            with ws_cliente.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
                def chamar(metodo: str, params: dict | None = None, ident: int = 1):
                    ws.send(json.dumps(
                        {"id": ident, "method": metodo, "params": params or {}}
                    ))
                    limite = time.monotonic() + TIMEOUT_TELA
                    while time.monotonic() < limite:
                        msg = json.loads(ws.recv(timeout=TIMEOUT_TELA))
                        if msg.get("id") == ident:
                            if "error" in msg:
                                raise ErroRenderizacao(
                                    f"{metodo}: {msg['error'].get('message')}"
                                )
                            return msg.get("result", {})
                    raise ErroRenderizacao(f"{metodo}: sem resposta a tempo.")

                chamar("Page.enable", ident=1)
                chamar("Runtime.enable", ident=2)
                nav = chamar("Page.navigate", {"url": endereco}, ident=3)

                # O CDP devolve `errorText` quando a navegacao falha (DNS,
                # conexao recusada, 404 servido como erro do navegador).
                # Sem esta checagem, o Edge desenha a PROPRIA pagina de erro
                # ("Nao foi possivel acessar este site") e nos capturariamos
                # ela como se fosse uma tela do curso — a IA analisaria o erro
                # do navegador e apontaria problemas nele. Medido: um endereco
                # invalido virava captura normal, sem nenhum aviso.
                if nav.get("errorText"):
                    raise ErroRenderizacao(
                        f"navegacao falhou ({nav['errorText']})"
                    )

                # Espera o evento de carga, com teto. Nao usar `loadEventFired`
                # como unica condicao: pagina que nunca dispara `load` (recurso
                # externo pendurado) travaria aqui para sempre.
                limite = time.monotonic() + TIMEOUT_TELA
                while time.monotonic() < limite:
                    try:
                        msg = json.loads(ws.recv(timeout=2))
                    except TimeoutError:
                        break
                    if msg.get("method") == "Page.loadEventFired":
                        break

                time.sleep(ESPERA_APOS_CARGA)
                self._esperar_dom_estabilizar(chamar)

                r = chamar(
                    "Page.captureScreenshot",
                    {"format": "jpeg", "quality": QUALIDADE_JPEG},
                    ident=90,
                )
                jpeg = base64.b64decode(r["data"])

                # A pagina chegou a mostrar alguma coisa? Um curso feito em
                # framework de componente (Livewire, React) carrega o conteudo
                # DEPOIS do `load`: capturar cedo demais devolve a casca vazia.
                # Medido no Builder da Revvo em 2026-08-02 — a barra de titulo
                # aparecia e a area do curso saia em branco. Tela vazia mandada
                # para a IA vira achado falso ("conteudo ausente"), que e o
                # ruido que o INSTRUCAO_VISUAL manda evitar.
                conteudo = chamar(
                    "Runtime.evaluate",
                    {
                        "expression": (
                            "JSON.stringify({"
                            "t:(document.body?document.body.innerText.trim().length:0),"
                            "i:document.images.length})"
                        ),
                        "returnByValue": True,
                    },
                    ident=91,
                ).get("result", {}).get("value") or "{}"
                medida = json.loads(conteudo)
                # VAZIA de verdade: zero texto E zero imagem. O limiar era
                # "menos de 10 caracteres", e isso descartava tela legitima —
                # uma tela de encerramento com so "Parabens!" (9 caracteres)
                # sumia sem aviso. O guarda existe para pegar a casca que
                # renderizou sem o conteudo, nao a tela enxuta.
                if medida.get("t", 0) == 0 and medida.get("i", 0) == 0:
                    raise ErroRenderizacao(
                        "a pagina carregou vazia (sem texto e sem imagem) — "
                        "provavelmente o conteudo entra por JavaScript depois "
                        "do carregamento, e esta captura seria enganosa"
                    )

                # Quanto do texto ficou FORA da captura?
                #
                # Medido no curso real da CAIXA em 2026-08-02: o curso e um
                # palco 1920x1080 escalado, com containers de altura fixa e
                # ROLAGEM INTERNA. A tela de relatorio final esconde **83% do
                # proprio texto** abaixo da area visivel — a captura mostra 1,5
                # das 12 linhas da tabela. No curso inteiro, 20,5% do texto nao
                # cabe em captura nenhuma.
                #
                # Isso importa porque uma analise visual dessa tela olharia
                # menos de um quinto dela E NAO TERIA COMO SABER. O certo,
                # decidido pelo responsavel, e nao insistir no visual dessas
                # telas: revisar o TEXTO (que ja e extraido por outro caminho e
                # nao tem esse limite) e dizer ao revisor QUAL tela conferir a
                # mao. Por isso a medida sai daqui como dado, e nao como
                # tentativa de "descolar" a rolagem — descolar genericamente
                # foi testado e DESTROI a tela (a tabela do relatorio some).
                self._ultimo_corte = self._medir_corte(chamar)
                self._ultima_impressao = self._impressao_do_texto(chamar)
                return jpeg
        finally:
            try:
                self._http.get(f"{self._base}/json/close/{alvo_id}")
            except httpx.HTTPError:  # pragma: no cover
                pass


# Acima desta fracao de texto oculto, a captura nao representa a tela. Medido:
# a tela de relatorio do curso da CAIXA esconde 83%; a autoavaliacao, 64%.
# 0.25 deixa passar o recorte normal (rodape, sombra) e barra o caso real.
CORTE_QUE_INVALIDA: float = float(os.getenv("RENDER_CORTE_MAXIMO", "0.25"))


def renderizar(enderecos: list[tuple[str, str]]) -> list[tuple[str, bytes]]:
    """
    Captura cada endereco. Recebe `[(rotulo, url)]`, devolve `[(rotulo, jpeg)]`.

    Uma tela que falha e PULADA com aviso no log, nao derruba as outras: numa
    lista de 60, perder a captura de uma vale muito mais que perder as 59.

    Compatibilidade: continua devolvendo pares. Quem quiser saber quanto ficou
    de fora usa `renderizar_detalhado`.
    """
    return [(r, j) for r, j, _ in renderizar_detalhado(enderecos)]


def renderizar_detalhado(
    enderecos: list[tuple[str, str]],
    ao_capturar=None,
) -> list[tuple[str, bytes, float]]:
    """
    Como `renderizar`, mais a fracao de texto que ficou FORA de cada captura.

    Telas com rolagem interna sao **descartadas** quando passam de
    `CORTE_QUE_INVALIDA`: uma captura que mostra 17% da tela levaria a IA a
    analisar o que nao esta la e a nao ver o que esta. Decisao do responsavel
    em 2026-08-02: nessas telas nao se insiste no visual — revisa-se o TEXTO
    (que vem por outro caminho e nao tem esse limite) e diz-se ao revisor qual
    tela conferir a mao.

    O descarte sai no log com o numero, para nao virar sumico silencioso.

    `ao_capturar(indice, total, rotulo)`, se vier, e chamado ANTES de cada
    captura. Serve ao sinal de vida do ROB-4: capturar 60 telas leva minutos, e
    sem isso a revisao ficaria silenciosa durante todo o periodo — o watchdog
    acusaria de travada justamente quem esta trabalhando. Este modulo NAO conhece
    Redis nem revisao: recebe uma funcao e a chama.
    """
    if not enderecos:
        return []

    saida: list[tuple[str, bytes, float]] = []
    with _Navegador() as nav:
        for indice, (rotulo, url) in enumerate(enderecos, start=1):
            if ao_capturar is not None:
                try:
                    ao_capturar(indice, len(enderecos), rotulo)
                except Exception:  # pragma: no cover - aviso nunca derruba
                    logger.debug("Falha no aviso de progresso.", exc_info=True)
            try:
                jpeg = nav.capturar(url)
            except (ErroRenderizacao, OSError, ValueError, KeyError) as e:
                logger.warning("Tela '%s' (%s) nao pode ser capturada: %s",
                               rotulo, url, e)
                continue

            corte = nav._ultimo_corte
            if corte > CORTE_QUE_INVALIDA:
                logger.warning(
                    "Tela '%s': %.0f%% do texto fica FORA da captura (rolagem "
                    "interna). A imagem foi descartada para nao induzir a IA a "
                    "analisar uma tela que ela nao esta vendo inteira — o texto "
                    "desta tela e revisado pelo caminho de texto, e o revisor "
                    "deve conferir o visual dela a mao.",
                    rotulo, corte * 100,
                )
                continue
            saida.append((rotulo, jpeg, corte))
    return saida


# ---------------------------------------------------------------------------
# Renderizacao de um pacote ja extraido
# ---------------------------------------------------------------------------
# Quantas posicoes `#N` sondar num curso de pagina unica antes de desistir.
# Curso de autoria costuma ignorar o `#`; quando ignora, a sondagem para nas
# primeiras repeticoes e nao custa quase nada.
SONDAR_ATE = int(os.getenv("RENDER_SONDAR_ATE", "120"))

# Repeticoes seguidas que encerram a sondagem. Duas, e nao uma: a primeira
# pode ser coincidencia de duas telas parecidas.
_REPETICOES_PARA_PARAR = 2


def _paginas_do_pacote(pasta: str) -> list[str]:
    """Caminhos relativos dos `.html` do pacote, em ordem estavel."""
    achados: list[str] = []
    for raiz, _dirs, arquivos in os.walk(pasta):
        for nome in arquivos:
            if nome.lower().endswith((".html", ".htm")):
                completo = os.path.join(raiz, nome)
                achados.append(
                    os.path.relpath(completo, pasta).replace(os.sep, "/")
                )
    # `index.html` primeiro: e a porta de entrada do curso.
    achados.sort(key=lambda c: (0 if c.lower().endswith("index.html") else 1, c))
    return achados


def renderizar_pacote(
    pasta: str, maximo: int, ao_capturar=None
) -> list[tuple[str, bytes]]:
    """
    Captura as telas de um pacote de curso JA EXTRAIDO.

    Serve a pasta por HTTP local — nao `file://`. Curso publicado costuma
    buscar arquivos por `fetch`, que o navegador BLOQUEIA em `file://`; a tela
    renderizaria pela metade e ninguem saberia por que.

    Duas estrategias, nesta ordem:

    1. **Uma pagina por tela.** Se o pacote tem varios `.html`, cada um e uma
       tela. E o caso mais limpo e o mais comum em curso publicado para web.
    2. **Sondagem por `#N`.** Se ha um `.html` so, o curso pode ser de pagina
       unica que navega por indice no endereco — medido no motor da Revvo, que
       tem 67 telas num arquivo. Sonda `#1`, `#2`, ... e para depois de duas
       capturas repetidas seguidas.

    A estrategia 2 **falha de graca** quando o curso ignora o `#`: as capturas
    saem iguais, a sondagem para na terceira e sobra uma tela — que e o
    resultado correto para um curso que so tem uma tela renderizavel sem
    interacao.

    Telas com rolagem interna sao descartadas por `renderizar_detalhado`.

    `ao_capturar(indice, total, rotulo)` e repassado adiante — sinal de vida do
    ROB-4, ver `renderizar_detalhado`.
    """
    paginas = _paginas_do_pacote(pasta)
    if not paginas:
        logger.info("Nenhum .html no pacote; nao ha tela para renderizar.")
        return []

    with _servidor_local(pasta) as base:
        if len(paginas) > 1:
            alvos = [(p, f"{base}/{p}") for p in paginas[:maximo]]
            if len(paginas) > maximo:
                logger.warning(
                    "Pacote tem %d paginas; renderizando as primeiras %d "
                    "(teto de telas).", len(paginas), maximo,
                )
            return [(r, j) for r, j, _ in renderizar_detalhado(alvos, ao_capturar)]

        # Pagina unica: sonda `#N`.
        unica = paginas[0]
        return _sondar_indices(f"{base}/{unica}", maximo, ao_capturar)


@contextlib.contextmanager
def _servidor_local(pasta: str):
    """HTTP local, so em 127.0.0.1, enquanto durar a renderizacao."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]

    handler = functools.partial(SimpleHTTPRequestHandler, directory=pasta)

    class _Quieto(socketserver.TCPServer):
        allow_reuse_address = True

        def handle_error(self, *_a):  # pragma: no cover - ruido de log
            pass

    servidor = _Quieto(("127.0.0.1", porta), handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{porta}"
    finally:
        servidor.shutdown()
        servidor.server_close()


def _sondar_indices(
    url_base: str, maximo: int, ao_capturar=None
) -> list[tuple[str, bytes]]:
    """Captura `#1..#N`, parando quando as telas passam a se repetir."""
    saida: list[tuple[str, bytes]] = []
    vistos: set[str] = set()
    repetidas = 0

    with _Navegador() as nav:
        for n in range(1, min(SONDAR_ATE, maximo) + 1):
            try:
                jpeg = nav.capturar(f"{url_base}#{n}")
            except (ErroRenderizacao, OSError, ValueError, KeyError) as e:
                logger.warning("Tela #%d nao pode ser capturada: %s", n, e)
                break

            if nav._ultimo_corte > CORTE_QUE_INVALIDA:
                logger.warning(
                    "Tela #%d: %.0f%% do texto fica fora da captura (rolagem "
                    "interna); imagem descartada, o texto dela e revisado pelo "
                    "caminho de texto.", n, nav._ultimo_corte * 100,
                )
                continue

            # Identidade pelo TEXTO da tela, nao pelos bytes: duas capturas da
            # mesma tela diferem byte a byte por animacao e timing de render —
            # medido, 27 de 67 imagens diferiam na condicao identica.
            impressao = nav._ultima_impressao
            if impressao and impressao in vistos:
                repetidas += 1
                if repetidas >= _REPETICOES_PARA_PARAR:
                    logger.info(
                        "Sondagem parou em #%d: as telas passaram a se repetir "
                        "(este curso provavelmente nao navega por #numero).", n,
                    )
                    break
                continue
            repetidas = 0
            if impressao:
                vistos.add(impressao)
            saida.append((f"Tela {n}", jpeg))

    return saida
