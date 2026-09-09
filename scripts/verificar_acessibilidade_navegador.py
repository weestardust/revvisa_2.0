"""
scripts/verificar_acessibilidade_navegador.py
=============================================

Acessibilidade **com navegador de verdade** (P0.8, a parte automatizavel).

    python -m scripts.verificar_acessibilidade_navegador
    python -m scripts.verificar_acessibilidade_navegador --porta 8195

O que este script cobre, e por que ele precisou existir
-------------------------------------------------------
`verificar_acessibilidade.py` le HTML e CSS e nao abre navegador. Ele elimina a
classe de defeito que se ve no fonte — contraste calculado, `<th scope>`, campo
sem rotulo, `aria-live` ausente — e o proprio cabecalho dele diz, desde
2026-07-26, que **teclado ponta a ponta, reflow em 320 px e zoom 200% ficavam
sem verificacao**. A auditoria de 2026-08-04 (§14.4) repetiu a frase: "a
acessibilidade medida e estatica".

O problema de deixar assim e que essas tres coisas nao aparecem no fonte:

  * **Teclado (WCAG 2.1.1, 2.1.2, 2.4.3, 2.4.7).** Um `<div>` com `onclick` e um
    `<button>` sao indistinguiveis no HTML para quem le por regex, e sao mundos
    diferentes para quem navega por Tab. Ordem de tabulacao, armadilha de foco e
    anel de foco visivel sao propriedades do NAVEGADOR resolvendo cascata,
    `tabindex` e ordem de DOM — nao do texto do arquivo.
  * **Reflow em 320 px (WCAG 1.4.10).** Depende de layout calculado. Uma classe
    responsiva escrita certo pode transbordar por causa de um `min-width` de
    outro elemento tres niveis acima.
  * **Zoom 200% (WCAG 1.4.4).** Idem: e o resultado de fonte, container e
    quebra de linha juntos.

O que ele NAO cobre, e continua pendente de humano
--------------------------------------------------
**Leitor de tela (NVDA).** O que um leitor de tela ANUNCIA, e em que ordem, nao
se deduz do DOM: depende do mapeamento da arvore de acessibilidade para a API da
plataforma, do modo de navegacao (foco x virtual) e do proprio leitor. Isso fica
declarado como pendente na saida deste script, e continua no P0.8 do backlog —
ver a lista impressa no fim.

A regra da casa, aplicada aqui: TODA medicao se autotesta primeiro
------------------------------------------------------------------
Este projeto tropecou cinco vezes na mesma familia de defeito, e a quinta foi
justamente numa medicao de navegador: em 2026-08-04 o teste de CSP imprimiu
"0 violacoes" e **o controle tambem imprimiu 0** — o coletor descartava as
mensagens. A CSP estava certa; a medicao e que nao media.

Entao a secao 2 deste script monta uma **pagina de controle** com os defeitos
plantados de proposito — foco invisivel, transbordo horizontal, armadilha de Tab
e controle fora da ordem de tabulacao — e exige que cada detector os acuse.
Detector que nao acusa o defeito plantado **falha o script**, antes de qualquer
medicao da tela real. Um verde daqui sem a secao 2 nao valeria nada.

E a regra pagou na primeira execucao: TRES dos nove "defeitos" achados
------------------------------------------------------------------------
A primeira execucao acusou nove falhas. **Seis eram defeitos reais do produto**
e foram corrigidos (o cabecalho que rolava de lado em 320 px, e as tres falhas de
foco do modal do print). **Tres eram defeitos deste medidor**, e vale registrar
qual, porque cada um e uma armadilha de quem mede navegador:

1. **Marcas de identidade colidindo.** O medidor e reinjetado a cada troca de
   tela e o contador local recomecava em `m1`, enquanto os elementos da tela
   anterior ainda carregavam `m1`. A ordem de tabulacao saiu com marcas
   repetidas e a verificacao acusou um defeito inexistente. O contador passou a
   viver em `window`.
2. **Ordem de tabulacao comparada como lista, nao como ciclo.** O Tab depois do
   ultimo controle volta ao primeiro; se a medicao comeca no meio, a sequencia e
   uma ROTACAO da ordem do DOM, nao um erro. A comparacao passou a aceitar
   rotacao (e a medicao passou a recomecar do topo, para nao depender disso).
3. **A tecla que nao chega, e o falso NEGATIVO que ela produz.** Este e o pior.
   Quando o caminhamento por Tab passa do ultimo controle, o foco sai da pagina
   para a interface do navegador. Dali em diante `elemento.focus()` continua
   mudando `document.activeElement` — o script le isso e acredita estar medindo
   —, `Tab`/`Enter`/`Escape` continuam chegando, e **as SETAS nao chegam mais**.
   O medidor acusou "as abas nao andam com as setas" sobre um `keydown` que a
   tela trata corretamente. `Emulation.setFocusEmulationEnabled` NAO resolve
   (ele cuida da renderizacao, nao do alvo do teclado); `Page.bringToFront`
   resolve.

Consequencia de desenho, e ela e a parte reaproveitavel: **toda medicao de
teclado deste script afirma primeiro que as teclas CHEGARAM ao documento**
(`window.__a11yEspiao`). Zero tecla vista deixa de ser "a tela nao reagiu" e
passa a ser, com todas as letras, "a medicao nao mediu".

Como ele nao toca em nada de quem roda
--------------------------------------
* Banco SQLite em **arquivo temporario**, fixado antes de importar `app` —
  `scorm_review.db` nunca e aberto.
* `SCORM_TEMP_DIR` proprio, apagado no fim.
* Portas **8190-8199** (a primeira livre), nunca a 8000 da API de desenvolvimento.
* Nao le nem escreve `.env`: as variaveis que importam sao fixadas no topo, pelo
  mesmo motivo do `testar_e2e` — metade da configuracao deste sistema e lida no
  import, e o `.env` da maquina de quem programa tem provedor, precos e teto que
  a CI nao tem.
* Nenhuma chamada de IA, de nenhum provedor. Custo zero.

Na CI as medicoes sao PULADAS, e o motivo mudou em 2026-08-05
------------------------------------------------------------
Ate essa data o motivo era **"nao ha Edge no runner"**, e o mecanismo era achar
o executavel. O runner `ubuntu-latest` PASSOU A TER Edge: `caminho_do_edge()`
comecou a encontrar `/usr/bin/microsoft-edge`, o script decidia medir, o Edge
morria por rodar como root sem `--no-sandbox` — e este passo virou FALHA DURA em
cinco execucoes seguidas, abortando os 26 passos que vinham depois dele.

O motivo NOVO nao caduca: reflow em 320 px e zoom 200% sao medidos em PIXEL, e
pixel depende da fonte que renderiza o texto. As fontes do runner Linux nao sao
as do usuario final (Windows + Edge), entao o numero medido la descreveria uma
tela que ninguem ve. Medicao que nao descreve o usuario e pior que medicao
nenhuma, porque tem cara de evidencia.

A licao, e ela e generalizavel: **premissa sobre ambiente de terceiros nao
serve de condicao de pulo.** "Nao ha a ferramenta" e uma afirmacao sobre a
maquina de outra pessoa, e ela muda sem avisar ninguem. `GITHUB_ACTIONS=true`
e uma afirmacao sobre ONDE estamos, que e o que a decisao realmente depende.

Ligar de verdade na CI ficou possivel (o `--no-sandbox` condicional a root, que
este commit acrescentou, era o que faltava) e e decisao ABERTA: exige calibrar
os limiares para as fontes do runner, o que e uma rodada de trabalho.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---------------------------------------------------------------------------
# AMBIENTE FIXADO — antes de qualquer `import app.*`
# ---------------------------------------------------------------------------
_TMP = tempfile.mkdtemp(prefix="a11y_revvo_")

_AMBIENTE = {
    # Banco proprio. Nunca toca o `scorm_review.db` de quem roda: outra sessao
    # pode estar mexendo nele.
    "DATABASE_URL": "sqlite:///" + os.path.join(_TMP, "a11y.db").replace("\\", "/"),
    "SCORM_TEMP_DIR": os.path.join(_TMP, "scorms"),
    # Sem teto de custo e sem preco: aqui nao se envia arquivo nem se chama IA,
    # e a faixa de custo na tela nao pode depender do `.env` da maquina.
    "IA_PRECOS_USD": "",
    "IA_TETO_USD_ANTHROPIC": "",
    "IA_TETO_USD_GEMINI": "",
    "IA_VISUAL_ATIVA": "",
    "IA_PARECER_ATIVO": "",
    # Login por teclado acontece UMA vez por execucao; folga para nao bater no
    # rate limit se alguem rodar o script varias vezes seguidas.
    "LOGIN_RATE_LIMIT_TENTATIVAS": "500",
}
os.environ.update(_AMBIENTE)

from app.core.security import gerar_hash_senha  # noqa: E402
from app.db.database import Base, SessionLocal, engine  # noqa: E402
from app.db.models import (  # noqa: E402
    Apontamento,
    CategoriaApontamento,
    Cliente,
    EscopoApontamento,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusApontamento,
    StatusRevisao,
    Usuario,
    UsuarioProjeto,
)
from app.services import renderizador  # noqa: E402  (so para achar o Edge)

# ---------------------------------------------------------------------------
# Faixa de portas. Fora da 8000 de propósito: a API de desenvolvimento pode
# estar no ar, e subir uma segunda instancia sobre ela daria "endereco em uso"
# ou, pior, mediria a tela da outra.
# ---------------------------------------------------------------------------
PORTA_INICIAL = 8190
PORTA_FINAL = 8199

# E-mail longo (49 caracteres, a ordem de grandeza de um endereco corporativo de
# verdade) para que o cabecalho seja medido no caso ruim, e nao no facil.
#
# O que a mutacao mostrou, e vale escrito porque contraria o que eu supunha: o
# tamanho do e-mail NAO decide o reflow em 320 px. Removendo o `truncate` do
# cabecalho, a medicao continua verde com 18 e com 49 caracteres — o navegador
# quebra a linha nos hifens e nos pontos, e o texto cabe em duas linhas em vez de
# uma. Quem sustenta o reflow e o `flex-wrap` do grupo da direita (mutacao C, que
# fica vermelha). O `truncate` e cosmetico: evita o e-mail em duas linhas dentro
# da barra, e esta declarado como tal no `index.html`.
EMAIL = "revisor.acessibilidade@cliente-corporativo.com.br"
SENHA = "Acessibilidade-2026"

# Largura de referencia do reflow (WCAG 1.4.10): 320 px CSS, que equivale a
# 400% de zoom numa tela de 1280.
LARGURA_REFLOW = 320
ALTURA_REFLOW = 512

# Zoom de 200% (WCAG 1.4.4) emulado pela metade do viewport CSS de 1280x1024.
# Reduzir o viewport CSS e exatamente o que o zoom de pagina do navegador faz —
# nao e aproximacao.
LARGURA_ZOOM200 = 640
ALTURA_ZOOM200 = 512

# Viewport "normal", para as medicoes de teclado.
LARGURA_NORMAL = 1366
ALTURA_NORMAL = 768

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
            for linha in str(detalhe).split("\n"):
                print(f"          {linha}")
    return bool(condicao)


def pular(descricao: str, motivo: str) -> None:
    _pulados.append(descricao)
    print(f"  [PULA]  {descricao}")
    print(f"          {motivo}")


def secao(titulo: str) -> None:
    print(f"\n{titulo}")


class ErroNavegador(RuntimeError):
    """O navegador nao respondeu como esperado. Nunca e resultado de WCAG."""


# ===========================================================================
# Sessao CDP: uma aba viva, com teclado
# ===========================================================================
# `renderizador.py` fala CDP tambem, mas para outra coisa: ele abre uma aba por
# captura, tira o JPEG e fecha. Aqui a aba tem de SOBREVIVER entre passos —
# logar, tabular, abrir modal — e receber eventos de teclado. Por isso a sessao
# vive aqui, e o que se reaproveita de la e o que vale reaproveitar: onde o Edge
# esta instalado (`caminho_do_edge`, que resolve tres caminhos do Windows mais o
# PATH).
class _Navegador:
    """Edge headless com uma aba persistente, falada por CDP."""

    def __init__(self, largura: int, altura: int) -> None:
        self._largura, self._altura = largura, altura
        self._proc = None
        self._perfil = None
        self._http = None
        self._ws = None
        self._ident = 0
        # Erros de JavaScript e mensagens de console da pagina. Sem coletar
        # isso, uma excecao no `app.js` deixaria o Tab sem tratador e as
        # medicoes de teclado mediriam uma tela morta — imprimindo verde.
        self.problemas_js: list[str] = []

    def __enter__(self) -> "_Navegador":
        import httpx

        executavel = renderizador.caminho_do_edge()
        if not executavel:
            raise ErroNavegador("Edge/Chrome nao encontrado nesta maquina.")

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            porta_cdp = s.getsockname()[1]

        # Perfil descartavel, mesmo motivo do renderizador: sem ele o Edge
        # herda sessao, cookie e extensao do usuario da maquina.
        self._perfil = tempfile.mkdtemp(prefix="a11y_edge_")
        import subprocess

        self._proc = subprocess.Popen(
            [
                executavel,
                "--headless=new",
                "--disable-gpu",
                f"--remote-debugging-port={porta_cdp}",
                f"--user-data-dir={self._perfil}",
                f"--window-size={self._largura},{self._altura}",
                # Sem isto, a barra de rolagem come ~15 px e o viewport CSS de
                # um "320" vira 305 — medindo o reflow numa largura que a norma
                # nao pede. Em 320 px o dispositivo real e um telefone, onde a
                # barra de rolagem e sobreposta e nao ocupa largura nenhuma.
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
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        self._http = httpx.Client(timeout=10.0)
        base = f"http://127.0.0.1:{porta_cdp}"
        limite = time.monotonic() + 30
        alvo = None
        while time.monotonic() < limite:
            try:
                self._http.get(f"{base}/json/version")
                resposta = self._http.put(f"{base}/json/new?about:blank")
                if resposta.status_code >= 400:
                    resposta = self._http.get(f"{base}/json/new?about:blank")
                alvo = resposta.json()
                break
            except Exception:
                if self._proc.poll() is not None:
                    raise ErroNavegador("O navegador encerrou sozinho ao iniciar.")
                time.sleep(0.2)
        if alvo is None:
            raise ErroNavegador("O navegador nao respondeu em 30 segundos.")

        import websockets.sync.client as ws_cliente

        self._ws = ws_cliente.connect(
            alvo["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024
        ).__enter__()

        self.chamar("Page.enable")
        self.chamar("Runtime.enable")
        self.chamar("Log.enable")
        # A pagina se comporta como se estivesse sempre em foco.
        #
        # Isto NAO e conveniencia — sem isto as medicoes de teclado ficam
        # falsas, e ficaram: na primeira versao deste script, a verificacao das
        # setas nas abas acusou um defeito que nao existia. A causa levou tres
        # bissecoes: durante o caminhamento por Tab, um dos Tabs passa do ultimo
        # controle e o foco sai da PAGINA para a interface do navegador. A partir
        # dali, `elemento.focus()` continua mudando `document.activeElement`
        # (e o script lia isso e acreditava estar tudo bem), mas as teclas
        # despachadas por CDP vao para o navegador e **nao chegam ao documento** —
        # nenhum `keydown`, nenhum tratador, silencio.
        #
        # Ou seja: o medidor teria reportado "as setas nao funcionam" sobre um
        # `keydown` que a tela trata corretamente. Mesma familia dos outros cinco
        # tropecos deste projeto, e a segunda vez seguida em que o tropeco e de
        # quem esta medindo.
        self.chamar("Emulation.setFocusEmulationEnabled", {"enabled": True})
        self.chamar("Page.bringToFront")
        self.viewport(self._largura, self._altura)
        return self

    def __exit__(self, *_exc) -> None:
        try:
            if self._ws is not None:
                self._ws.close()
        except Exception:
            pass
        if self._http is not None:
            self._http.close()
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except Exception:
                self._proc.kill()
        if self._perfil:
            shutil.rmtree(self._perfil, ignore_errors=True)

    # -- protocolo ---------------------------------------------------------
    def chamar(self, metodo: str, params: dict | None = None, espera: float = 20.0):
        self._ident += 1
        ident = self._ident
        self._ws.send(json.dumps({"id": ident, "method": metodo, "params": params or {}}))
        limite = time.monotonic() + espera
        while time.monotonic() < limite:
            msg = json.loads(self._ws.recv(timeout=espera))
            if msg.get("id") == ident:
                if "error" in msg:
                    raise ErroNavegador(f"{metodo}: {msg['error'].get('message')}")
                return msg.get("result", {})
            self._registrar_evento(msg)
        raise ErroNavegador(f"{metodo}: sem resposta em {espera}s.")

    def _registrar_evento(self, msg: dict) -> None:
        metodo = msg.get("method")
        if metodo == "Runtime.exceptionThrown":
            det = msg["params"].get("exceptionDetails", {})
            self.problemas_js.append(
                "excecao: " + (det.get("text") or "")
                + " " + str((det.get("exception") or {}).get("description") or "")
            )
        elif metodo == "Log.entryAdded":
            entrada = msg["params"].get("entry", {})
            if entrada.get("level") == "error":
                self.problemas_js.append(
                    f"console[{entrada.get('source')}]: {entrada.get('text')}"
                )
        elif metodo == "Runtime.consoleAPICalled":
            if msg["params"].get("type") == "error":
                textos = [
                    str(a.get("value", a.get("description", "")))
                    for a in msg["params"].get("args", [])
                ]
                self.problemas_js.append("console.error: " + " ".join(textos))

    def drenar(self) -> None:
        """Le os eventos pendentes. Chamada leve que forca o pump a girar."""
        self.avaliar("1")

    def avaliar(self, expressao: str, aguardar: bool = False):
        r = self.chamar(
            "Runtime.evaluate",
            {
                "expression": expressao,
                "returnByValue": True,
                "awaitPromise": aguardar,
                "userGesture": True,
            },
        )
        if "exceptionDetails" in r:
            det = r["exceptionDetails"]
            raise ErroNavegador(
                "JavaScript: "
                + str((det.get("exception") or {}).get("description") or det.get("text"))
            )
        return r.get("result", {}).get("value")

    def avaliar_json(self, expressao: str, aguardar: bool = False):
        return json.loads(self.avaliar(f"JSON.stringify({expressao})", aguardar))

    # -- navegacao ---------------------------------------------------------
    def ir(self, url: str) -> None:
        nav = self.chamar("Page.navigate", {"url": url})
        if nav.get("errorText"):
            raise ErroNavegador(f"navegacao falhou: {nav['errorText']}")
        limite = time.monotonic() + 25
        while time.monotonic() < limite:
            try:
                msg = json.loads(self._ws.recv(timeout=3))
            except TimeoutError:
                break
            self._registrar_evento(msg)
            if msg.get("method") == "Page.loadEventFired":
                break
        # O `app.js` registra tratadores no fim do body; um instante de folga
        # evita medir a tela antes de ela ter comportamento.
        time.sleep(0.6)
        self.drenar()

    def viewport(self, largura: int, altura: int) -> None:
        """
        Troca o viewport CSS.

        E assim que se emula zoom de pagina: 200% de zoom numa tela de 1280 e um
        viewport CSS de 640. Nao ha aproximacao envolvida — e a mesma conta que
        o navegador faz.
        """
        self.chamar(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": largura,
                "height": altura,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )
        time.sleep(0.35)   # reflow do layout

    # -- teclado -----------------------------------------------------------
    # `rawKeyDown` (e nao `keyDown`) e o que move o foco: `keyDown` e para
    # caractere. Tab, Enter e Escape passam pelos MESMOS eventos que o teclado
    # fisico gera, entao `:focus-visible` acende de verdade — que e a diferenca
    # entre medir foco por teclado e medir foco por `.focus()` de script.
    _TECLAS = {
        "Tab": (9, "Tab", None),
        "Enter": (13, "Enter", "\r"),
        "Escape": (27, "Escape", None),
        "ArrowRight": (39, "ArrowRight", None),
        "ArrowLeft": (37, "ArrowLeft", None),
        " ": (32, "Space", " "),
    }

    def tecla(self, nome: str, shift: bool = False) -> None:
        codigo, code, texto = self._TECLAS[nome]
        base = {
            "windowsVirtualKeyCode": codigo,
            "nativeVirtualKeyCode": codigo,
            "key": nome,
            "code": code,
            "modifiers": 8 if shift else 0,
        }
        if texto:
            self.chamar("Input.dispatchKeyEvent", {"type": "keyDown", "text": texto, **base})
        else:
            self.chamar("Input.dispatchKeyEvent", {"type": "rawKeyDown", **base})
        self.chamar("Input.dispatchKeyEvent", {"type": "keyUp", **base})

    def digitar(self, texto: str) -> None:
        self.chamar("Input.insertText", {"text": texto})

    def devolver_teclado_a_pagina(self) -> None:
        """
        Traz o alvo para a frente, para que as teclas voltem a chegar ao documento.

        Necessario, e a razao esta medida (2026-08-04). Quando o caminhamento por
        Tab passa do ULTIMO controle, o foco sai da pagina para a interface do
        navegador. A partir dali:

          * `elemento.focus()` continua mudando `document.activeElement` — o
            script le isso e acredita que esta tudo no lugar;
          * `Tab`, `Enter` e `Escape` continuam chegando (o navegador os devolve
            ao ciclar de volta para a pagina);
          * **as SETAS nao chegam** — vao para a interface do navegador.

        O resultado, na primeira versao deste script, foi acusar de defeituosa a
        navegacao por setas das abas de tipo de material, que funciona. Um falso
        NEGATIVO, que e o pior tipo: alarme falso ensina a desligar a
        verificacao.

        `Emulation.setFocusEmulationEnabled` nao resolve isso: ele faz a pagina
        se comportar como se estivesse em foco para efeito de RENDERIZACAO
        (`:focus-visible`, `document.hasFocus()`), e nao traz o alvo do teclado
        de volta. `Page.bringToFront` traz — medido, com controle, na secao 2.
        """
        self.chamar("Page.bringToFront")


# ===========================================================================
# JavaScript de medicao, injetado em cada pagina
# ===========================================================================
# Fica num lugar so, e as duas paginas (controle e tela real) usam EXATAMENTE o
# mesmo codigo. Se o controle usasse um medidor e a tela real usasse outro, o
# autoteste da secao 2 provaria a existencia do medidor errado.
MEDIDOR = r"""
window.__a11y = (function () {
  var SELETOR = 'a[href],button,input,select,textarea,[tabindex],summary,[contenteditable]';

  function visivel(e) {
    if (!e || !e.getClientRects || e.getClientRects().length === 0) {
      /* `.apenas-leitor` tem 1x1 px e clip, mas TEM retangulo: continua
         contando, porque continua alcancavel por teclado. Quem nao tem
         retangulo esta em secao com `hidden` ou `display:none` — nao existe
         para ninguem, teclado incluido. */
      return false;
    }
    var cs = getComputedStyle(e);
    if (cs.visibility === 'hidden' || cs.display === 'none') return false;
    if (e.closest('[hidden]')) return false;
    if (e.closest('[aria-hidden="true"]')) return false;
    return true;
  }

  function operavel(e) {
    if (e.disabled) return false;
    if (e.getAttribute('tabindex') === '-1') return false;
    return true;
  }

  function descrever(e) {
    if (!e) return '(nenhum)';
    var id = e.id ? '#' + e.id : '';
    var texto = (e.textContent || e.value || e.getAttribute('aria-label') || '').trim();
    return e.tagName.toLowerCase() + id + (texto ? ' "' + texto.slice(0, 32) + '"' : '');
  }

  /* Identidade estavel de um elemento entre chamadas. Marcar o objeto e mais
     confiavel que casar por descricao: a tela tem varios botoes com o mesmo
     texto ("Aceitar", "Rejeitar"), e casar por texto os tornaria o mesmo
     elemento.

     O contador vive em `window`, e NAO como variavel deste closure. Motivo
     medido: este medidor e reinjetado a cada troca de tela (login -> upload ->
     resultados), e um contador local recomecaria em `m1` enquanto os elementos
     da tela anterior ainda carregam `m1`, `m2`, `m3`. Foi exatamente o que
     aconteceu na primeira execucao: a ordem de DOM da tela de resultados saiu
     com `m1, m2, m3` repetidos no meio e a verificacao de ordem de tabulacao
     acusou um defeito que era do medidor, nao da tela. */
  function marca(e) {
    if (!e) return null;
    if (!e.__a11yMarca) {
      window.__a11yContador = (window.__a11yContador || 0) + 1;
      e.__a11yMarca = 'm' + window.__a11yContador;
    }
    return e.__a11yMarca;
  }

  /* Espiao de teclas: prova que o `keydown` CHEGOU ao documento.

     Existe por causa de um falso NEGATIVO real (2026-08-04): quando o foco sai
     da pagina para a interface do navegador, `elemento.focus()` continua
     mudando `document.activeElement` — e o medidor acreditava estar medindo —
     mas as teclas despachadas por CDP nao chegam a documento nenhum. O
     resultado foi acusar de defeituosa uma navegacao por setas que funciona.

     Com este espiao, toda medicao de teclado passa a AFIRMAR que houve tecla.
     Zero tecla vista deixa de ser "a tela nao reagiu" e passa a ser, com todas
     as letras, "a medicao nao mediu". */
  if (!window.__a11yEspiao) {
    window.__a11yEspiao = true;
    document.addEventListener('keydown', function (ev) {
      (window.__a11yTeclas = window.__a11yTeclas || []).push(ev.key);
    }, true);
  }

  return {
    zerarTeclas: function () { window.__a11yTeclas = []; return true; },
    teclasVistas: function () { return window.__a11yTeclas || []; },

    /* Todo controle que DEVE estar na ordem de tabulacao. */
    esperados: function () {
      var todos = [].slice.call(document.querySelectorAll(SELETOR));
      return todos.filter(visivel).filter(operavel).map(function (e) {
        return { marca: marca(e), descricao: descrever(e) };
      });
    },

    focado: function () {
      var e = document.activeElement;
      if (!e || e === document.body || e === document.documentElement) {
        return { marca: null, descricao: descrever(e), foco_visivel: null };
      }
      var cs = getComputedStyle(e);
      /* Anel de foco: contorno OU sombra. O CSS desta tela usa
         `:focus-visible { outline: 2px solid ... }`, e um `.outline-none`
         vencendo por cascata e exatamente o defeito que a versao estatica
         verifica por ordem de texto — aqui se ve o resultado.

         `foco_util` acrescenta a pergunta que a norma faz de verdade: o anel
         precisa estar em algum lugar que se VEJA. Um elemento de 1x1 px com
         `clip` recebe o anel e ninguem enxerga. */
      var largura = parseFloat(cs.outlineWidth) || 0;
      var temAnel = (cs.outlineStyle !== 'none' && largura > 0)
                 || (cs.boxShadow && cs.boxShadow !== 'none');
      var r = e.getBoundingClientRect();
      var grande = r.width >= 4 && r.height >= 4;
      /* Anel no ANCESTRAL tambem serve (padrao `:focus-within`): e como um
         campo visualmente escondido mostra foco de forma legitima. */
      var ancestralComAnel = false;
      for (var p = e.parentElement; p; p = p.parentElement) {
        var pcs = getComputedStyle(p);
        var pl = parseFloat(pcs.outlineWidth) || 0;
        if ((pcs.outlineStyle !== 'none' && pl > 0)
            || (pcs.boxShadow && pcs.boxShadow !== 'none')) {
          var pr = p.getBoundingClientRect();
          if (pr.width >= 4 && pr.height >= 4) { ancestralComAnel = true; break; }
        }
      }
      return {
        marca: marca(e),
        descricao: descrever(e),
        foco_visivel: !!temAnel,
        foco_util: !!((temAnel && grande) || ancestralComAnel),
        largura: r.width,
        altura: r.height
      };
    },

    /* Transbordo horizontal da PAGINA (WCAG 1.4.10).

       A norma isenta o que precisa de layout bidimensional — tabela de dados e
       o exemplo canonico —, entao um elemento dentro de container com
       `overflow-x: auto` nao conta: ele rola dentro de si, nao empurra a
       pagina. O que nao pode e a pagina inteira rolar de lado. */
    reflow: function () {
      var de = document.documentElement;
      var limite = de.clientWidth;
      var fora = [];
      var todos = [].slice.call(document.querySelectorAll('*'));
      for (var i = 0; i < todos.length; i++) {
        var e = todos[i];
        if (!visivel(e)) continue;
        var r = e.getBoundingClientRect();
        if (r.right <= limite + 1) continue;
        var isento = false;
        for (var p = e.parentElement; p; p = p.parentElement) {
          var ox = getComputedStyle(p).overflowX;
          if (ox === 'auto' || ox === 'scroll' || ox === 'hidden') { isento = true; break; }
        }
        if (isento) continue;
        fora.push(descrever(e) + ' ate ' + Math.round(r.right) + 'px');
      }
      return {
        largura_pagina: de.scrollWidth,
        largura_viewport: limite,
        rola_de_lado: de.scrollWidth > limite + 1,
        transbordos: fora.slice(0, 8),
        total_transbordos: fora.length
      };
    }
  };
})();
1
"""


def reiniciar_foco(nav: _Navegador) -> None:
    """
    Recomeca a ordem de tabulacao no topo do documento.

    `document.body.focus()` sozinho nao funciona: o body nao e focavel. Com
    `tabindex="-1"` temporario ele aceita foco, o que reposiciona o *ponto de
    partida sequencial* do navegador — e nao apenas o `activeElement`. A
    diferenca importa: um `blur()` limpa o `activeElement` mas DEIXA o ponto de
    partida onde estava, e o Tab seguinte continua de la. Foi o que fez o
    autoteste do detector de foco medir a metade errada da pagina de controle.
    """
    # Antes de mais nada: garantir que o teclado ainda chega a pagina. Uma volta
    # de Tab anterior pode ter saido do documento. Ver
    # `devolver_teclado_a_pagina`.
    nav.devolver_teclado_a_pagina()
    nav.avaliar(
        "if (document.activeElement && document.activeElement.blur)"
        " document.activeElement.blur();"
        "document.body.tabIndex = -1; document.body.focus();"
        "document.body.removeAttribute('tabindex');"
        "window.scrollTo(0, 0);"
    )


def caminhar_por_tab(nav: _Navegador, passos: int) -> list[dict]:
    """
    Tabula ate `passos` vezes e devolve o que ficou focado em cada um.

    Sempre com tecla de verdade (`Input.dispatchKeyEvent`), nunca com
    `elemento.focus()`: `:focus-visible` distingue os dois de proposito, e medir
    com `.focus()` daria anel de foco onde o usuario de teclado nao ve nenhum.

    **Para quando o foco sai do documento** (o `activeElement` volta a ser o
    `body`, sem marca). Esse e o fim natural do ciclo no navegador headless: o
    Tab seguinte entrega o foco a interface do navegador, e insistir dali em
    diante nao mede mais nada — pior, deixa a sessao num estado em que as setas
    param de chegar a pagina. A volta ja esta completa nesse ponto, entao nada
    se perde.
    """
    visitados: list[dict] = []
    for _ in range(passos):
        nav.tecla("Tab")
        atual = nav.avaliar_json("window.__a11y.focado()")
        visitados.append(atual)
        if atual["marca"] is None:
            break
    return visitados


# ===========================================================================
# 1. Servidor de teste
# ===========================================================================
def porta_livre() -> int:
    for porta in range(PORTA_INICIAL, PORTA_FINAL + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", porta))
                return porta
            except OSError:
                continue
    raise RuntimeError(
        f"Nenhuma porta livre entre {PORTA_INICIAL} e {PORTA_FINAL}. "
        "Feche a execucao anterior deste script."
    )


def semear_banco() -> None:
    """
    Um usuario, um projeto e uma revisao concluida com apontamentos.

    A revisao existe para que a **tela de resultados** seja medida com conteudo
    de verdade: e a tela mais densa do sistema (tabela, abas, filtros, acao em
    massa, modal do print) e a que mais tem a perder em 320 px. Medir o reflow
    de uma tabela vazia seria medir o `<thead>`.

    Um dos apontamentos leva `captura_ref` preenchida, o que faz aparecer o
    botao "ver a tela" e permite abrir o modal. A imagem nao existe em disco, e
    isso e bom: o modal cai no aviso de retencao, que e o caminho que uma
    revisao antiga percorre de verdade.
    """
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        usuario = Usuario(
            email=EMAIL,
            senha_hash=gerar_hash_senha(SENHA),
            role=RoleUsuario.ADMIN_GLOBAL,
            is_active=True,
        )
        cliente = Cliente(nome="Cliente de Acessibilidade")
        db.add_all([usuario, cliente])
        db.flush()
        projeto = ProjetoCurso(nome="Curso de Acessibilidade", cliente_id=cliente.id)
        db.add(projeto)
        db.flush()
        db.add(UsuarioProjeto(usuario_id=usuario.id, projeto_id=projeto.id))

        # Nome LONGO e sem espaco, de proposito (2026-08-05). E o formato real
        # dos arquivos que chegam — este veio do material da CAIXA — e ele so
        # passou a importar quando a lista "Revisoes recentes" nasceu: uma
        # palavra unica de 58 caracteres nao tem onde quebrar e empurra a
        # largura da pagina, derrubando o reflow de 320 px (WCAG 1.4.10, Must
        # da RNF-014). Semear um nome curto mediria a lista com o unico dado
        # que nao a estressa, e o verde nao diria nada sobre o caso real.
        revisao = RevisaoSCORM(
            usuario_id=usuario.id,
            projeto_id=projeto.id,
            nome_arquivo_original=(
                "396801_CAIXA_SB_Assessment_RelacionamentoPJATACADO_V02.pptx"
            ),
            caminho_arquivo_temp=os.path.join(_TMP, "curso.zip"),
            status=StatusRevisao.CONCLUIDO,
        )
        db.add(revisao)
        db.flush()

        # Doze apontamentos: o suficiente para a tabela ter rolagem, abas com
        # contagem diferente e mais de um por tela (que e o caso real medido na
        # revisao #40 — 27 telas com mais de um apontamento).
        for i in range(12):
            db.add(
                Apontamento(
                    revisao_id=revisao.id,
                    arquivo=f"slides/slide{i + 1}.xml",
                    tela_estimada=f"1.{i + 1} Tela de exemplo",
                    tipo_elemento="paragrafo",
                    trecho_original=f"Texto original numero {i + 1} com um erro",
                    sugestao=f"Texto corrigido numero {i + 1} sem o erro",
                    justificativa="Ajuste de clareza para leitura em voz alta.",
                    categoria=list(CategoriaApontamento)[i % len(CategoriaApontamento)],
                    severidade=list(SeveridadeApontamento)[i % 3],
                    escopo=EscopoApontamento.TEXTO,
                    objetivo=(i % 2 == 0),
                    ancora=f"p:{i}:0",
                    grupo_ocorrencia=f"g{i}",
                    status=StatusApontamento.PENDENTE,
                    captura_ref=("capturas/tela1.png" if i < 3 else None),
                )
            )
        db.commit()
    finally:
        db.close()


class ServidorDeTeste:
    """Uvicorn numa thread, com a API de verdade. Context manager."""

    def __init__(self, porta: int) -> None:
        self.porta = porta
        self.base = f"http://127.0.0.1:{porta}"
        self._servidor = None
        self._thread = None

    def __enter__(self) -> "ServidorDeTeste":
        import uvicorn

        from app.main import app

        config = uvicorn.Config(
            app, host="127.0.0.1", port=self.porta, log_level="warning",
            access_log=False,
        )
        self._servidor = uvicorn.Server(config)
        # `capture_signals` do uvicorn ja nao instala handler fora da thread
        # principal, entao rodar aqui e seguro.
        self._thread = threading.Thread(target=self._servidor.run, daemon=True)
        self._thread.start()

        import httpx

        limite = time.monotonic() + 30
        while time.monotonic() < limite:
            try:
                if httpx.get(f"{self.base}/health", timeout=2).status_code == 200:
                    return self
            except Exception:
                time.sleep(0.2)
        raise RuntimeError("A API de teste nao subiu em 30 segundos.")

    def __exit__(self, *_exc) -> None:
        if self._servidor is not None:
            self._servidor.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=15)


# ===========================================================================
# 2. Autoteste dos detectores (a regra da casa)
# ===========================================================================
# Quatro defeitos plantados, um por detector. Cada um TEM de ser acusado.
CONTROLE = r"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Controle</title>
<style>
  body { margin:0; font:16px sans-serif; }
  /* DEFEITO 1: foco sem anel nenhum. */
  #sem-anel:focus, #sem-anel:focus-visible { outline:none !important; box-shadow:none !important; }
  #sem-anel { outline:none; box-shadow:none; }
  /* Os outros ganham anel, para o detector nao acusar a pagina toda. */
  #antes:focus-visible, #trap:focus-visible, #depois:focus-visible { outline:2px solid #2E5AAC; }
  /* DEFEITO 2: transbordo horizontal da pagina. */
  #largo { width:2000px; height:20px; background:#eee; }
  /* DEFEITO 4: um controle fora da ordem de tabulacao, mas visivel e clicavel. */
</style></head>
<body>
  <button id="antes">antes</button>
  <button id="sem-anel">sem anel de foco</button>
  <button id="trap">armadilha</button>
  <button id="depois">depois</button>
  <div id="largo">transbordo de proposito</div>
<script>
  /* DEFEITO 3: armadilha de teclado — Tab nao sai daqui. */
  document.getElementById('trap').addEventListener('keydown', function (ev) {
    if (ev.key === 'Tab') { ev.preventDefault(); }
  });
</script>
</body></html>
"""


def autoteste_dos_detectores(nav: _Navegador, pasta: str) -> None:
    secao("2. AUTOTESTE: cada detector acusa o defeito plantado?")
    print("     Sem esta secao, um verde na secao 3 nao valeria nada — foi")
    print("     exatamente o que aconteceu com a medicao de CSP em 2026-08-04,")
    print("     em que o controle tambem imprimiu zero violacao.")

    caminho = os.path.join(pasta, "controle.html")
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(CONTROLE)
    nav.viewport(LARGURA_REFLOW, ALTURA_REFLOW)
    nav.ir("file:///" + caminho.replace("\\", "/"))
    nav.avaliar(MEDIDOR)

    # --- Detector de reflow ------------------------------------------------
    medida = nav.avaliar_json("window.__a11y.reflow()")
    checar(medida["rola_de_lado"] is True,
           "o detector de reflow ACUSA a pagina de controle (div de 2000px)",
           f"largura_pagina={medida['largura_pagina']} "
           f"viewport={medida['largura_viewport']} — se nao acusa aqui, nao "
           "acusaria na tela real e imprimiria verde")
    checar(medida["total_transbordos"] >= 1,
           "o detector NOMEIA o elemento que transborda",
           f"veio {medida['transbordos']!r} — um detector que diz 'algo passou' "
           "sem dizer o que manda alguem procurar a olho")

    # --- A tecla chega ao documento? --------------------------------------
    # Primeira coisa a provar antes de qualquer conclusao sobre teclado. Nao e
    # paranoia: o falso negativo descrito no cabecalho da sessao veio daqui, e
    # ele mentia para o lado ruim — acusava de defeituoso um comportamento
    # correto, que e o tipo de alarme que faz alguem desligar a verificacao.
    nav.viewport(LARGURA_NORMAL, ALTURA_NORMAL)
    nav.avaliar("window.__a11y.zerarTeclas();document.getElementById('antes').focus()")
    for tecla in ("Tab", "ArrowRight", "Escape", "Enter"):
        nav.tecla(tecla)
    vistas = nav.avaliar_json("window.__a11y.teclasVistas()")
    checar(vistas == ["Tab", "ArrowRight", "Escape", "Enter"],
           "as quatro teclas despachadas por CDP CHEGAM ao documento",
           f"o documento viu {vistas!r} — sem esta prova, uma medicao de "
           "teclado que der 'a tela nao reagiu' e indistinguivel de 'as teclas "
           "nao saíram do navegador'")

    # --- Detector de foco invisivel ---------------------------------------
    # Dois Tab, e nao quatro: o terceiro cai no `#trap`, que bloqueia Tab de
    # proposito, e dali em diante o caminhamento nao sai mais do lugar. Os dois
    # botoes que interessam (`#antes` com anel, `#sem-anel` sem) vem antes dele,
    # nesta ordem.
    reiniciar_foco(nav)
    visitados = caminhar_por_tab(nav, 2)
    por_descricao = {v["descricao"]: v for v in visitados if v["marca"]}
    sem_anel = next((v for d, v in por_descricao.items() if "sem anel" in d), None)
    com_anel = next((v for d, v in por_descricao.items() if '"antes"' in d), None)
    checar(sem_anel is not None and sem_anel["foco_visivel"] is False,
           "o detector de foco ACUSA o botao sem anel do controle",
           f"veio {sem_anel!r}")
    checar(com_anel is not None and com_anel["foco_visivel"] is True,
           "e APROVA o botao com anel — detector que reprova tudo nao mede nada",
           f"veio {com_anel!r}")

    # --- Detector de armadilha de teclado ---------------------------------
    # Depois do `#trap`, Tab nao muda mais o foco. Tabular varias vezes e ver o
    # foco parado no mesmo elemento e a definicao operacional de armadilha.
    nav.avaliar("document.getElementById('trap').focus()")
    parado = [nav.avaliar_json("window.__a11y.focado()")["marca"]]
    for _ in range(3):
        nav.tecla("Tab")
        parado.append(nav.avaliar_json("window.__a11y.focado()")["marca"])
    checar(len(set(parado)) == 1,
           "o detector de armadilha ACUSA o Tab bloqueado do controle",
           f"marcas visitadas: {parado!r} — deveriam ser todas iguais")

    # --- O teclado sobrevive a uma volta completa de Tab ------------------
    # A verificacao mais importante desta secao, e a que faltava: depois de o
    # Tab passar do ultimo controle, o foco sai da pagina e as SETAS param de
    # chegar (Tab, Enter e Escape continuam). Sem esta prova, qualquer medicao
    # de seta feita apos um caminhamento reporta "a tela nao reagiu" para uma
    # tela que reage — foi o falso negativo de 2026-08-04.
    def seta_chega() -> bool:
        nav.avaliar("window.__a11y.zerarTeclas();"
                    "document.getElementById('antes').focus()")
        nav.tecla("ArrowRight")
        return "ArrowRight" in nav.avaliar_json("window.__a11y.teclasVistas()")

    nav.avaliar("document.getElementById('depois').focus()")
    nav.tecla("Tab")          # sai do documento: `#depois` e o ultimo controle
    antes = seta_chega()
    nav.devolver_teclado_a_pagina()
    checar(seta_chega(),
           "apos uma volta completa de Tab, `Page.bringToFront` devolve o "
           "teclado a pagina",
           "sem isto, toda medicao de seta feita depois de um caminhamento "
           "reporta 'a tela nao reagiu' para uma tela que reage")
    print(f"          (antes da devolucao a seta {'chegava' if antes else 'NAO chegava'}"
          f" — 'NAO chegava' e o comportamento medido do Edge; se um dia passar a"
          f" chegar, este passo so fica redundante, nao errado)")

    # --- Detector de controle inalcancavel --------------------------------
    # Planta o defeito em tempo de execucao: um botao visivel, clicavel e fora
    # da ordem de tabulacao. E a forma exata do `<div onclick>` que a analise
    # estatica nao distingue de um `<button>`.
    nav.ir("file:///" + caminho.replace("\\", "/"))
    nav.avaliar(MEDIDOR)
    nav.avaliar(
        "var b=document.createElement('button');"
        "b.id='invisivel-ao-tab';b.textContent='so mouse';"
        "b.setAttribute('tabindex','-1');document.body.appendChild(b);"
    )
    esperados = nav.avaliar_json("window.__a11y.esperados()")
    checar(not any("invisivel-ao-tab" in e["descricao"] for e in esperados),
           "controle com `tabindex=-1` e reconhecido como fora da ordem de "
           "tabulacao (nao entra na lista de esperados)",
           f"veio {[e['descricao'] for e in esperados]!r}")
    nav.avaliar("document.getElementById('invisivel-ao-tab').removeAttribute('tabindex')")
    esperados = nav.avaliar_json("window.__a11y.esperados()")
    checar(any("invisivel-ao-tab" in e["descricao"] for e in esperados),
           "sem o `tabindex=-1`, o mesmo botao PASSA a ser exigido — o detector "
           "reage ao atributo, nao ao nome do elemento",
           f"veio {[e['descricao'] for e in esperados]!r}")


# ===========================================================================
# 3. Teclado ponta a ponta na tela real
# ===========================================================================
def medir_teclado(nav: _Navegador, rotulo: str, teto_extra: int = 6) -> None:
    """
    Todo controle visivel e alcancavel por Tab, o foco e visivel, e nao ha
    armadilha.

    `teto_extra` da folga para o ciclo fechar: depois do ultimo elemento o Tab
    volta ao primeiro (ou passa pelo documento), e sem a folga o ultimo controle
    apareceria como inalcancavel por uma questao de contagem.
    """
    esperados = nav.avaliar_json("window.__a11y.esperados()")
    reiniciar_foco(nav)
    nav.avaliar("window.__a11y.zerarTeclas()")
    visitados = caminhar_por_tab(nav, len(esperados) + teto_extra)

    # ANTES de qualquer conclusao: as teclas chegaram? Ver `__a11yEspiao`.
    teclas = nav.avaliar_json("window.__a11y.teclasVistas()")
    if not checar(len(teclas) >= len(visitados),
                  f"[{rotulo}] os {len(visitados)} Tab despachados chegaram ao "
                  f"documento",
                  f"o documento viu {len(teclas)} tecla(s). Nada abaixo desta "
                  "linha mede a tela — mede o medidor. Ver "
                  "`Emulation.setFocusEmulationEnabled` no cabecalho da sessao"):
        return

    marcas_vistas = {v["marca"] for v in visitados if v["marca"]}
    faltando = [e["descricao"] for e in esperados if e["marca"] not in marcas_vistas]
    checar(not faltando,
           f"[{rotulo}] os {len(esperados)} controles visiveis sao alcancaveis "
           f"por Tab (WCAG 2.1.1)",
           "fora da ordem de tabulacao:\n  " + "\n  ".join(faltando))

    # Armadilha: tres Tabs seguidos no mesmo elemento, havendo mais de um.
    presos = []
    for i in range(2, len(visitados)):
        trio = {visitados[i - 2]["marca"], visitados[i - 1]["marca"], visitados[i]["marca"]}
        if len(trio) == 1 and visitados[i]["marca"] is not None:
            presos.append(visitados[i]["descricao"])
    checar(not presos or len(esperados) <= 1,
           f"[{rotulo}] nenhuma armadilha de teclado (WCAG 2.1.2)",
           "foco preso em:\n  " + "\n  ".join(sorted(set(presos))))

    # Foco visivel, e visivel em lugar que se ve.
    sem_anel = sorted({v["descricao"] for v in visitados
                       if v["marca"] and v["foco_visivel"] is False})
    checar(not sem_anel,
           f"[{rotulo}] todo controle focado por teclado mostra anel de foco "
           f"(WCAG 2.4.7)",
           "sem anel:\n  " + "\n  ".join(sem_anel))

    invisivel = sorted({v["descricao"] for v in visitados
                        if v["marca"] and v["foco_visivel"] and not v["foco_util"]})
    checar(not invisivel,
           f"[{rotulo}] o anel de foco cai em lugar que se VE (nao num "
           f"elemento de 1x1 px)",
           "anel existe mas e imperceptivel:\n  " + "\n  ".join(invisivel)
           + "\n  o padrao para campo visualmente escondido e o container "
             "mostrar o anel por `:focus-within`")

    # Ordem de tabulacao = ordem do DOM (WCAG 2.4.3). Ordem que salta de um
    # lado da tela para o outro desorienta quem nao ve o layout.
    #
    # A comparacao aceita ROTACAO, porque a ordem de tabulacao e um CICLO: o Tab
    # depois do ultimo controle volta ao primeiro, e a volta pode comecar em
    # qualquer ponto conforme onde o foco estava. Exigir que comece no primeiro
    # elemento do DOM confundiria "ordem trocada" (defeito real) com "medicao
    # comecou no meio" (irrelevante) — e foi o que aconteceu na primeira
    # execucao deste script.
    ordem_dom = [e["marca"] for e in esperados]
    ordem_tab = [v["marca"] for v in visitados if v["marca"] in set(ordem_dom)]
    primeira_volta: list[str] = []
    for m in ordem_tab:
        if m in primeira_volta:
            break
        primeira_volta.append(m)

    esperada = [m for m in ordem_dom if m in set(primeira_volta)]
    if primeira_volta and primeira_volta[0] in esperada:
        corte = esperada.index(primeira_volta[0])
        esperada = esperada[corte:] + esperada[:corte]
    checar(primeira_volta == esperada,
           f"[{rotulo}] a ordem de tabulacao segue a ordem do DOM (WCAG 2.4.3)",
           f"tab:  {primeira_volta!r}\n  dom (rotacionado para o mesmo "
           f"inicio):  {esperada!r}")


def medir_reflow(nav: _Navegador, rotulo: str) -> None:
    """WCAG 1.4.10: nada de rolagem horizontal a 320 px CSS."""
    nav.viewport(LARGURA_REFLOW, ALTURA_REFLOW)
    m = nav.avaliar_json("window.__a11y.reflow()")
    checar(not m["rola_de_lado"],
           f"[{rotulo}] a {LARGURA_REFLOW} px nao ha rolagem horizontal de "
           f"pagina (WCAG 1.4.10)",
           f"pagina tem {m['largura_pagina']}px num viewport de "
           f"{m['largura_viewport']}px\n  "
           + "\n  ".join(m["transbordos"]))
    checar(m["total_transbordos"] == 0,
           f"[{rotulo}] a {LARGURA_REFLOW} px nenhum elemento sai da area "
           f"visivel",
           f"{m['total_transbordos']} elemento(s):\n  "
           + "\n  ".join(m["transbordos"])
           + "\n  (tabela de dados dentro de container com overflow-x e isenta "
             "pela propria norma e nao entra nesta conta)")
    nav.viewport(LARGURA_NORMAL, ALTURA_NORMAL)


def medir_zoom200(nav: _Navegador, rotulo: str) -> None:
    """WCAG 1.4.4: 200% de zoom sem perder conteudo nem funcionalidade."""
    nav.viewport(LARGURA_ZOOM200, ALTURA_ZOOM200)
    m = nav.avaliar_json("window.__a11y.reflow()")
    checar(not m["rola_de_lado"],
           f"[{rotulo}] a 200% de zoom ({LARGURA_ZOOM200} px CSS) nao ha "
           f"rolagem horizontal (WCAG 1.4.4)",
           f"pagina tem {m['largura_pagina']}px num viewport de "
           f"{m['largura_viewport']}px\n  " + "\n  ".join(m["transbordos"]))

    # "Sem perder funcionalidade": os controles continuam existindo e
    # alcancaveis. Conta-los antes e depois e o jeito mais barato de pegar o
    # caso em que o layout apertado esconde um botao.
    quantos = len(nav.avaliar_json("window.__a11y.esperados()"))
    nav.viewport(LARGURA_NORMAL, ALTURA_NORMAL)
    normal = len(nav.avaliar_json("window.__a11y.esperados()"))
    checar(quantos == normal,
           f"[{rotulo}] a 200% de zoom nenhum controle desaparece "
           f"({quantos} de {normal})",
           "perder controle no zoom e perda de FUNCIONALIDADE, nao de estetica")


# ===========================================================================
def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.verificar_acessibilidade_navegador",
        description="Teclado, reflow em 320px e zoom 200% com navegador real.",
    )
    p.add_argument("--porta", type=int, default=None,
                   help=f"porta da API de teste ({PORTA_INICIAL}-{PORTA_FINAL})")
    args = p.parse_args(argv)

    print("=" * 74)
    print("ACESSIBILIDADE COM NAVEGADOR (P0.8) — teclado, reflow 320px, zoom 200%")
    print("=" * 74)

    secao("1. Ambiente")
    edge = renderizador.caminho_do_edge()
    checar(True, f"pasta temporaria: {_TMP}")

    # --- Por que pular na CI, e por que o motivo ANTERIOR ficou falso ------
    # Este bloco dizia "Na CI isto e esperado: nao ha Edge no runner", e o
    # `if not edge` acima era o mecanismo. O runner `ubuntu-latest` do GitHub
    # PASSOU A TER Edge, e a partir dai `caminho_do_edge()` achava
    # `/usr/bin/microsoft-edge`, o script decidia medir, o Edge morria por rodar
    # como root sem `--no-sandbox` e o passo virava FALHA DURA — em 5 execucoes
    # seguidas (2026-08-05).
    #
    # E a setima repeticao da familia que este projeto persegue, com uma volta
    # nova: aqui o pular nao parou de provar que pulou — o MOTIVO dele caducou.
    # "Nao ha a ferramenta" e uma afirmacao sobre o ambiente de terceiros, e
    # ambiente de terceiros muda sem avisar.
    #
    # O motivo novo NAO e a ausencia do navegador, e nao caduca: reflow em
    # 320 px e zoom 200% sao medidos em PIXEL, e pixel depende da fonte que
    # renderiza o texto. As fontes do runner Linux nao sao as do usuario final
    # (Windows + Edge), entao o numero medido ali descreveria uma tela que
    # ninguem ve. Medicao que nao descreve o usuario e pior que medicao
    # nenhuma, porque tem cara de evidencia — e vermelho intermitente por
    # diferenca de fonte ensina o time a ignorar a CI.
    #
    # Ligar de verdade na CI continua possivel (o `--no-sandbox` condicional
    # que este commit acrescentou e o que faltava) e fica como decisao ABERTA:
    # exige calibrar os limiares para as fontes do runner, o que e uma rodada
    # de trabalho, nao um ajuste de tres linhas.
    if os.getenv("GITHUB_ACTIONS") == "true":
        pular("tudo que exige navegador",
              "rodando na CI (GITHUB_ACTIONS=true). O runner TEM Edge, mas "
              "reflow e zoom sao medidos em pixel e pixel depende da fonte — "
              "as do runner Linux nao sao as do usuario final. Rode na maquina "
              "de quem programa, que e onde a medicao descreve alguem.")
        return relatorio()

    if not edge:
        pular("tudo que exige navegador",
              "Edge/Chrome nao encontrado nesta maquina. Instale o Edge para "
              "exercitar este caminho — ele mede o que o fonte nao mostra.")
        return relatorio()

    print(f"  [OK]    navegador em {edge}")
    porta = args.porta or porta_livre()
    if not (PORTA_INICIAL <= porta <= PORTA_FINAL):
        print(f"ERRO: porta {porta} fora da faixa reservada "
              f"{PORTA_INICIAL}-{PORTA_FINAL}.", file=sys.stderr)
        return 1
    _ok_porta = porta
    print(f"  [OK]    API de teste na porta {_ok_porta} "
          f"(faixa reservada {PORTA_INICIAL}-{PORTA_FINAL})")

    semear_banco()

    with ServidorDeTeste(porta) as servidor, \
            _Navegador(LARGURA_NORMAL, ALTURA_NORMAL) as nav:
        checar(True, f"tela servida em {servidor.base}/")

        autoteste_dos_detectores(nav, _TMP)

        # --- Tela de login ------------------------------------------------
        secao("3. Tela de login — teclado, reflow e zoom")
        nav.ir(servidor.base + "/")
        nav.avaliar(MEDIDOR)
        checar(nav.avaliar("typeof esc === 'function'") is True,
               "o `app.js` carregou sob `script-src 'self'` (SEG-7)",
               "sem isto a tela nao tem comportamento e o resto desta secao "
               "mediria uma pagina morta, imprimindo verde")
        medir_teclado(nav, "login")
        medir_reflow(nav, "login")
        medir_zoom200(nav, "login")

        # --- Login SO por teclado -----------------------------------------
        secao("4. Entrar usando apenas o teclado (WCAG 2.1.1)")
        # Do zero: Tab ate o campo de e-mail, digitar, Tab, digitar, Enter.
        # Nenhum clique, nenhum `.focus()` de script, nenhum `form.submit()`.
        nav.avaliar("if (document.activeElement && document.activeElement.blur)"
                    " document.activeElement.blur();")
        alcancou = False
        for _ in range(8):
            nav.tecla("Tab")
            if nav.avaliar("document.activeElement.id") == "email":
                alcancou = True
                break
        checar(alcancou, "o campo de e-mail e alcancado por Tab a partir do topo")
        nav.digitar(EMAIL)
        nav.tecla("Tab")
        checar(nav.avaliar("document.activeElement.id") == "senha",
               "o Tab seguinte cai no campo de senha, na ordem esperada")
        nav.digitar(SENHA)
        nav.tecla("Enter")

        entrou = False
        limite = time.monotonic() + 20
        while time.monotonic() < limite:
            nav.drenar()
            if nav.avaliar("!document.getElementById('app').hidden") is True:
                entrou = True
                break
            time.sleep(0.4)
        checar(entrou,
               "Enter no campo de senha faz o login — sem mouse em nenhum passo",
               "o `<form>` precisa submeter pelo Enter; um `<div>` com "
               "tratador de clique nao faz isso, e a diferenca nao aparece "
               "na analise estatica do HTML")
        if not entrou:
            return relatorio(nav)

        # --- Tela de upload -----------------------------------------------
        # NAVEGAR ATE ELA e o passo que faltava, e a falta custou uma medicao
        # inteira em silencio (2026-09-08).
        #
        # Ate o redesenho do frontend, o login caia direto na tela de envio, e
        # medir "logo apos entrar" era medir o upload. O redesenho poe uma
        # **Visao geral** no lugar, e esta secao continuou medindo o que estava
        # na frente: 11 controles, reflow e zoom da Visao geral, tudo rotulado
        # `[upload]` e tudo VERDE. A tela de envio — a que tem as abas de tipo
        # de material, o campo de arquivo, as caixas de escopo e o seletor de
        # projeto — nao foi medida em nenhum dos quatro criterios.
        #
        # E a mesma familia do §5b em 2026-09-07 (medir uma aba escondida da
        # `getBoundingClientRect()` zerada e passar) e do fixture de nome curto
        # em 2026-08-05: a medicao existia e nao alcancava o caso que importava.
        #
        # A trava contra a repeticao NAO e navegar: e EXIGIR a prova de que
        # chegou. As duas asercoes abaixo falham alto se o roteiro da tela
        # mudar de novo, em vez de deixar a secao medir a tela da vez.
        secao("5. Tela de upload (pos-login) — teclado, reflow e zoom")
        nav.devolver_teclado_a_pagina()
        nav.avaliar("document.getElementById('nav-nova').click()")
        na_tela = False
        limite = time.monotonic() + 10
        while time.monotonic() < limite:
            nav.drenar()
            if nav.avaliar("!document.getElementById('tela-upload').hidden") is True:
                na_tela = True
                break
            time.sleep(0.3)
        if not checar(na_tela,
                      "[upload] a tela de envio abre pelo menu (o login cai na "
                      "Visao geral desde o redesenho)",
                      "sem isto a secao mede a tela que estiver na frente e "
                      "chama de upload — foi o que aconteceu em 2026-09-08"):
            return relatorio(nav)
        abas = nav.avaliar(
            "document.querySelectorAll('#abas-entrada button[role=tab]').length"
        )
        checar(isinstance(abas, int) and abas >= 2,
               f"[upload] as abas de tipo de material estao desenhadas ({abas}) "
               "— medir uma tela vazia nao mede nada",
               f"abas encontradas: {abas!r}")

        nav.avaliar(MEDIDOR)
        medir_teclado(nav, "upload")
        medir_reflow(nav, "upload")
        medir_zoom200(nav, "upload")

        # As abas de tipo de material sao um `role=tablist`: setas navegam.
        # E o unico lugar da tela com teclado proprio, e por isso o unico em
        # que um defeito de teclado nao apareceria como "controle inalcancavel".
        nav.devolver_teclado_a_pagina()
        nav.avaliar("window.__a11y.zerarTeclas();"
                    "document.querySelector('#abas-entrada button').focus()")
        primeira = nav.avaliar("document.activeElement.id")
        nav.tecla("ArrowRight")
        segunda = nav.avaliar("document.activeElement.id")
        # A prova de que a medicao mediu vem ANTES da conclusao: sem ela, "a aba
        # nao andou" e indistinguivel de "a seta nao chegou ao documento" — que
        # foi o falso negativo desta mesma verificacao em 2026-08-04.
        vistas = nav.avaliar_json("window.__a11y.teclasVistas()")
        if checar("ArrowRight" in vistas,
                  "a seta despachada chegou ao documento",
                  f"o documento viu {vistas!r}; o foco estava em {primeira!r}"):
            checar(primeira != segunda and segunda.startswith("aba-"),
                   "as abas de tipo de material andam com as setas (WCAG 2.1.1)",
                   f"de {primeira!r} para {segunda!r}")
            nav.tecla("ArrowLeft")
            checar(nav.avaliar("document.activeElement.id") == primeira,
                   "e voltam com a seta contraria")

        # --- Tela de Cadastro ---------------------------------------------
        # Acrescentada em 2026-08-06, com o CFG-1. Ate aqui o script media tres
        # telas — login, upload e resultados — e o painel de Cadastro NUNCA foi
        # medido, apesar de ser a tela mais densa em formulario do sistema.
        # A lacuna so apareceu quando ela recebeu codigo novo: e o mesmo padrao
        # do fixture de nome curto (2026-08-05), em que a medicao existia e nao
        # alcancava o caso que importava.
        secao("5b. Tela de Cadastro (formularios do Admin) — reflow e zoom")
        nav.devolver_teclado_a_pagina()
        nav.avaliar("document.getElementById('nav-cadastro').click()")
        visivel = False
        limite = time.monotonic() + 10
        while time.monotonic() < limite:
            nav.drenar()
            if nav.avaliar("!document.getElementById('painel-admin').hidden") is True:
                visivel = True
                break
            time.sleep(0.3)
        if checar(visivel, "[cadastro] o painel de Cadastro abre pelo menu"):
            # Abas do Cadastro (2026-09-06): a secao do CFG-1 passou a viver na
            # aba "Qual IA revisa", ESCONDIDA por padrao. Elemento escondido tem
            # getBoundingClientRect() zerado e e pulado pelo medidor — sem este
            # clique, a medicao abaixo passaria VERDE medindo o vazio. Foi
            # exatamente o que aconteceu na primeira execucao depois das abas.
            aba_ia_ok = False
            nav.avaliar("var b = document.getElementById('aba-cad-ia'); b && b.click()")
            limite = time.monotonic() + 10
            while time.monotonic() < limite:
                nav.drenar()
                if nav.avaliar(
                    "!!document.getElementById('painel-cad-ia')"
                    " && !document.getElementById('painel-cad-ia').hidden"
                ) is True:
                    aba_ia_ok = True
                    break
                time.sleep(0.2)
            checar(aba_ia_ok, "[cadastro] as abas existem e a aba 'Qual IA revisa' "
                              "abre (senao a medicao abaixo mede uma secao escondida)")
            # A secao do CFG-1 e a mais larga do painel: rotulo + dois selects
            # + campo de texto + dois botoes na mesma linha. Se algo aqui
            # estoura 320 px, e ela.
            checar(
                nav.avaliar(
                    "!!document.getElementById('lista-config-ia')"
                    " && document.getElementById('lista-config-ia')"
                    ".children.length > 0"
                ) is True,
                "[cadastro] a secao 'Qual IA revisa o que' foi desenhada "
                "(medir uma secao vazia nao mede nada)",
            )
            nav.avaliar(MEDIDOR)
            nav.viewport(LARGURA_REFLOW, ALTURA_REFLOW)
            medida = nav.avaliar_json(
                """(function () {
                  var limite = document.documentElement.clientWidth;
                  var raiz = document.getElementById('lista-config-ia');
                  var fora = [];
                  var todos = [].slice.call(raiz.querySelectorAll('*'));
                  todos.push(raiz);
                  for (var i = 0; i < todos.length; i++) {
                    var r = todos[i].getBoundingClientRect();
                    if (r.width === 0 && r.height === 0) continue;
                    if (r.right > limite + 1) {
                      fora.push(todos[i].tagName.toLowerCase() + '#' +
                                (todos[i].id || '?') + ' ate ' +
                                Math.round(r.right) + 'px');
                    }
                  }
                  // A11Y-1: o achado NOMEIA a causa, e a medida importa.
                  //
                  // A primeira versao listava todo elemento cuja borda direita
                  // passava do viewport — e isso lista o painel inteiro, porque
                  // filho dentro de pai largo demais tambem passa. O que serve
                  // para corrigir e quem transborda A SI MESMO: `scrollWidth`
                  // maior que `clientWidth` significa que aquele elemento tem
                  // conteudo que ele proprio nao consegue acomodar. Os demais
                  // sao consequencia.
                  var painel = document.getElementById('painel-admin') ||
                               document.body;
                  var largos = [];
                  var tudo = painel.querySelectorAll('*');
                  for (var j = 0; j < tudo.length; j++) {
                    var el = tudo[j];
                    var rj = el.getBoundingClientRect();
                    if (rj.width === 0 || rj.height === 0) continue;
                    var excesso = el.scrollWidth - el.clientWidth;
                    if (excesso <= 1) continue;
                    // Elemento que CLIPA o proprio excesso nao empurra
                    // ninguem: `.apenas-leitor` (o rotulo de leitor de
                    // tela) tem 1px de largura e texto inteiro dentro,
                    // com `overflow:hidden` — ele transborda a si mesmo
                    // POR CONSTRUCAO. Sem este filtro ele aparece no
                    // topo da lista e esconde a causa de verdade.
                    var cs = getComputedStyle(el);
                    if (cs.overflowX !== 'visible') continue;
                    if (cs.position === 'absolute' ||
                        cs.position === 'fixed') continue;
                    var cls = (el.className || '').toString();
                    largos.push({
                      alvo: el.tagName.toLowerCase() +
                            (el.id ? '#' + el.id : '') +
                            (cls ? '.' + cls.split(/\s+/).slice(0, 3).join('.') : ''),
                      ate: excesso
                    });
                  }
                  largos.sort(function (a, b) { return b.ate - a.ate; });
                  return {fora: fora.slice(0, 6), total: fora.length,
                          pagina: document.documentElement.scrollWidth,
                          limite: limite,
                          largos: largos.slice(0, 8),
                          n_largos: largos.length};
                })()"""
            )
            checar(
                medida["total"] == 0,
                f"[cadastro] a {LARGURA_REFLOW} px nenhum elemento da secao "
                f"'Qual IA revisa o que' sai da area visivel",
                f"{medida['total']} elemento(s): " + "; ".join(medida["fora"]),
            )
            # A11Y-1, CORRIGIDO em 2026-09-01 e travado aqui.
            #
            # De 2026-08-06 ate esta data isto era um `[ACHADO]` impresso: o
            # painel de Cadastro INTEIRO rolava de lado em 320 px (448 px
            # medidos), por defeito dos formularios antigos, e nao virava falha
            # porque corrigi-lo era outro trabalho. Virou asercao agora que o
            # trabalho foi feito — achado que nao vira trava volta em silencio
            # no primeiro campo novo.
            #
            # A correcao foi toda da mesma familia, e ela e a licao de
            # 2026-08-05: item de flex e de grid nasce com `min-width:auto` e
            # RECUSA encolher abaixo do conteudo, entao o navegador nem chega a
            # tentar quebrar. `min-w-0` nos campos, nos agrupadores e nos
            # cartoes; `max-w-full` no `<input type="file">` (que tem largura
            # intrinseca grande); `flex-wrap` nas listas desenhadas pelo JS; e
            # a barra de acoes perdeu o `shrink-0`, que proibia o navegador de
            # tentar. 448 px -> cabe.
            #
            # A mensagem de falha NOMEIA quem transborda, e a medida e
            # `scrollWidth > clientWidth` (o elemento que nao acomoda o proprio
            # conteudo) e nao "borda direita passou do viewport" — esta segunda
            # lista o painel inteiro, porque filho dentro de pai largo demais
            # tambem passa, e esconde a causa no meio da consequencia.
            detalhe = "\n  ".join(
                f"{item['alvo']}: {item['ate']}px alem do que cabe nele"
                for item in medida.get("largos", [])
            )
            if medida.get("n_largos", 0) > len(medida.get("largos", [])):
                detalhe += (f"\n  ... e mais "
                            f"{medida['n_largos'] - len(medida['largos'])} "
                            f"elemento(s)")
            checar(
                medida["pagina"] <= medida["limite"] + 1,
                f"[cadastro] a {LARGURA_REFLOW} px o PAINEL INTEIRO nao rola "
                f"de lado (WCAG 1.4.10, Must) — era o A11Y-1, aberto desde que "
                f"o painel foi escrito",
                f"pagina com {medida['pagina']}px num limite de "
                f"{medida['limite']}px\n  " + detalhe,
            )

            # As OUTRAS tres abas, uma a uma (2026-09-06). Cada aba e um DOM
            # diferente na tela; medir so a visivel afirmaria mais do que sabe.
            # O viewport ja esta em LARGURA_REFLOW desde a medicao acima.
            MEDIR_PAINEL = """(function () {
              var limite = document.documentElement.clientWidth;
              var painel = document.getElementById('painel-admin') || document.body;
              var largos = [];
              var tudo = painel.querySelectorAll('*');
              for (var j = 0; j < tudo.length; j++) {
                var el = tudo[j];
                var rj = el.getBoundingClientRect();
                if (rj.width === 0 || rj.height === 0) continue;
                var excesso = el.scrollWidth - el.clientWidth;
                if (excesso <= 1) continue;
                var cs = getComputedStyle(el);
                if (cs.overflowX !== 'visible') continue;
                if (cs.position === 'absolute' || cs.position === 'fixed') continue;
                var cls = (el.className || '').toString();
                largos.push({alvo: el.tagName.toLowerCase() + (el.id ? '#' + el.id : '')
                             + (cls ? '.' + cls.split(/\\s+/).slice(0, 3).join('.') : ''),
                             ate: excesso});
              }
              largos.sort(function (a, b) { return b.ate - a.ate; });
              return {pagina: document.documentElement.scrollWidth, limite: limite,
                      largos: largos.slice(0, 6)};
            })()"""
            for aba in ("clientes", "usuarios", "regras"):
                aberta = False
                nav.avaliar(f"var b = document.getElementById('aba-cad-{aba}'); b && b.click()")
                limite = time.monotonic() + 10
                while time.monotonic() < limite:
                    nav.drenar()
                    if nav.avaliar(
                        f"!!document.getElementById('painel-cad-{aba}')"
                        f" && !document.getElementById('painel-cad-{aba}').hidden"
                    ) is True:
                        aberta = True
                        break
                    time.sleep(0.2)
                if not checar(aberta, f"[cadastro] a aba '{aba}' abre pelo botao"):
                    continue
                m = nav.avaliar_json(MEDIR_PAINEL)
                det = "; ".join(f"{i['alvo']}: +{i['ate']}px" for i in m.get("largos", []))
                checar(
                    m["pagina"] <= m["limite"] + 1,
                    f"[cadastro/{aba}] a {LARGURA_REFLOW} px o painel nao rola de lado "
                    f"(WCAG 1.4.10)",
                    f"pagina com {m['pagina']}px num limite de {m['limite']}px\n  {det}",
                )
                if aba == "usuarios":
                    # O e-mail esmagado (2026-09-06): com `flex-1 min-w-0` a
                    # coluna do e-mail encolhia a ~40 px e o texto quebrava
                    # LETRA A LETRA — legivel para o medidor de reflow (nada
                    # transborda) e ilegivel para uma pessoa. A prova e a
                    # forma do botao: largo e baixo, nao estreito e alto.
                    lista_ok = False
                    limite = time.monotonic() + 10
                    while time.monotonic() < limite:
                        nav.drenar()
                        if nav.avaliar(
                            "!!document.querySelector('#lista-usuarios button')"
                        ) is True:
                            lista_ok = True
                            break
                        time.sleep(0.2)
                    if checar(lista_ok, "[cadastro/usuarios] a lista de usuarios foi desenhada"):
                        # O detalhe da falha NOMEIA o vizinho: quem divide a
                        # linha com o e-mail e com que largura. Sem isso a
                        # falha diz "156px" e a causa fica para adivinhar.
                        forma = nav.avaliar_json(
                            """(function () {
                              var b = document.querySelector('#lista-usuarios button');
                              var r = b.getBoundingClientRect();
                              var li = b.closest('li') || b.parentElement;
                              var lr = li.getBoundingClientRect();
                              var filhos = [].slice.call(li.children).map(function (f) {
                                var fr = f.getBoundingClientRect();
                                return f.tagName.toLowerCase() + '[' + Math.round(fr.left) + '..'
                                       + Math.round(fr.right) + ' y' + Math.round(fr.top) + ']';
                              });
                              return {w: Math.round(r.width), h: Math.round(r.height),
                                      texto: (b.textContent || '').slice(0, 40),
                                      classes: (b.className || '').toString(),
                                      li_w: Math.round(lr.width), filhos: filhos};
                            })()"""
                        )
                        # A medida e RELATIVA ao <li>, nao absoluta: a 320 px o
                        # grid de duas colunas deixa o <li> com ~170 px, e o
                        # botao so pode ter isso. A primeira versao exigia
                        # ">= 200 px" e ficou vermelha com o botao CERTO (156 de
                        # 156 uteis) — asercao que quebra sem defeito ensina a
                        # desligar verificacao. O que o defeito fazia era o botao
                        # NAO ocupar o <li>: ~40 px de largura, letra a letra.
                        checar(
                            forma["w"] >= 0.85 * forma["li_w"] and forma["h"] <= 72,
                            "[cadastro/usuarios] a 320 px o e-mail ocupa a linha do "
                            "<li> (>= 85%) e nao colapsa letra a letra",
                            f"largura={forma['w']}px de li={forma['li_w']}px "
                            f"altura={forma['h']}px texto={forma['texto']!r}"
                            f"\n  filhos={forma['filhos']}",
                        )
                        # E em largura de DESKTOP, que e onde o defeito foi
                        # visto (print do responsavel, 2026-09-06, ~1360 px):
                        # com `flex-1 min-w-0` o e-mail media ~40 px ao lado do
                        # <select> e das tres acoes. Com `w-full` ele toma a
                        # linha e as acoes caem para a de baixo.
                        nav.viewport(1280, 800)
                        forma_desk = nav.avaliar_json(
                            """(function () {
                              var b = document.querySelector('#lista-usuarios button');
                              var r = b.getBoundingClientRect();
                              var li = (b.closest('li') || b.parentElement).getBoundingClientRect();
                              return {w: Math.round(r.width), h: Math.round(r.height),
                                      li_w: Math.round(li.width)};
                            })()"""
                        )
                        checar(
                            forma_desk["w"] >= 300 and forma_desk["w"] >= 0.85 * forma_desk["li_w"]
                            and forma_desk["h"] <= 48,
                            "[cadastro/usuarios] em 1280 px o e-mail e legivel numa linha "
                            "(>= 300px, >= 85% do <li>, uma linha) — o defeito do print",
                            f"largura={forma_desk['w']}px de li={forma_desk['li_w']}px "
                            f"altura={forma_desk['h']}px",
                        )
                        nav.viewport(LARGURA_REFLOW, ALTURA_REFLOW)
            nav.viewport(LARGURA_NORMAL, ALTURA_NORMAL)
            nav.avaliar("document.getElementById('nav-revisao').click()")
            nav.drenar()

        # --- Tela de resultados -------------------------------------------
        secao("6. Tela de resultados (tabela, abas, filtros) — a mais densa")
        nav.avaliar(
            "window.__pronto = false;"
            "(async function(){ const s = await apiJson('/api/v1/revisoes/1/status');"
            " await carregarResultados(1, s); window.__pronto = true; })()"
        )
        pronto = False
        limite = time.monotonic() + 25
        while time.monotonic() < limite:
            nav.drenar()
            if nav.avaliar("window.__pronto === true") is True:
                pronto = True
                break
            time.sleep(0.4)
        checar(pronto and nav.avaliar(
            "!document.getElementById('tela-resultados').hidden") is True,
            "a tela de resultados abriu com os 12 apontamentos semeados",
            "sem ela, o reflow da tabela — a parte mais dificil desta tela — "
            "nao seria medido")
        if pronto:
            nav.avaliar(MEDIDOR)
            linhas = nav.avaliar("document.querySelectorAll('#corpo-tabela tr').length")
            checar(linhas > 0, f"a tabela tem {linhas} linha(s) para medir")
            medir_teclado(nav, "resultados")
            medir_reflow(nav, "resultados")
            medir_zoom200(nav, "resultados")

            # --- Modal do print -------------------------------------------
            secao("7. Modal da tela do apontamento — teclado (WCAG 2.1.2/2.4.3)")
            nav.devolver_teclado_a_pagina()
            # A identidade guardada e o `data-apontamento`, e NAO a referencia ao
            # no: `fecharTela` chama `desenharTabela`, que reconstroi as linhas.
            # Comparar o objeto antigo reprovaria uma volta de foco correta —
            # foi o que a primeira execucao fez, acusando defeito com o foco
            # visivelmente no botao certo.
            botao = nav.avaliar(
                "(function(){var b=document.querySelector("
                "'#corpo-tabela button[data-ref]');"
                "if(!b) return null; b.focus();"
                "window.__abridor = b.dataset.apontamento || null;"
                "return b.dataset.ref})()"
            )
            checar(botao is not None,
                   "existe o botao 'ver a tela' (apontamento com captura_ref)")
            if botao is not None:
                nav.tecla("Enter")
                aberto = False
                limite = time.monotonic() + 15
                while time.monotonic() < limite:
                    nav.drenar()
                    if nav.avaliar(
                        "!document.getElementById('modal-tela').hidden") is True:
                        aberto = True
                        break
                    time.sleep(0.3)
                checar(aberto,
                       "Enter no botao abre o modal (nao so o clique de mouse)")

                if aberto:
                    dentro = nav.avaliar_json(
                        "(function(){var a=document.activeElement;"
                        "return {dentro: !!(a && "
                        "document.getElementById('modal-tela').contains(a)),"
                        " descricao: window.__a11y.focado().descricao}})()"
                    )
                    checar(dentro["dentro"] is True,
                           "ao abrir, o foco vai PARA DENTRO do modal "
                           "(WCAG 2.4.3)",
                           f"foco ficou em {dentro['descricao']!r}, atras do "
                           "fundo escuro — quem navega por teclado continuaria "
                           "tabulando pela tabela invisivel embaixo do modal")

                    # Foco preso no modal: tabular mais que o numero de
                    # controles dele e ver se algum Tab escapa para tras.
                    escapou = nav.avaliar_json(
                        "(function(){var m=document.getElementById('modal-tela');"
                        "return {controles: m.querySelectorAll("
                        "'a[href],button,input,select,textarea,[tabindex]')"
                        ".length}})()"
                    )
                    fora = []
                    for _ in range(escapou["controles"] + 3):
                        nav.tecla("Tab")
                        atual = nav.avaliar_json(
                            "(function(){var a=document.activeElement;"
                            "return {dentro: !!(a && document.getElementById("
                            "'modal-tela').contains(a)),"
                            " descricao: window.__a11y.focado().descricao}})()"
                        )
                        if not atual["dentro"]:
                            fora.append(atual["descricao"])
                    checar(not fora,
                           "o foco fica PRESO no modal enquanto ele esta aberto "
                           "(WCAG 2.4.3)",
                           "escapou para:\n  " + "\n  ".join(sorted(set(fora)))
                           + "\n  um modal que nao prende o foco leva quem "
                             "navega por teclado para controles que estao "
                             "atras do fundo escuro, sem nenhum sinal")

                    nav.tecla("Escape")
                    fechou = False
                    limite = time.monotonic() + 10
                    while time.monotonic() < limite:
                        nav.drenar()
                        if nav.avaliar(
                            "document.getElementById('modal-tela').hidden") is True:
                            fechou = True
                            break
                        time.sleep(0.3)
                    checar(fechou, "Escape fecha o modal (WCAG 2.1.2)")

                    if fechou:
                        voltou = nav.avaliar_json(
                            "(function(){var a=document.activeElement;"
                            "return {mesma: !!(a && a.dataset "
                            "&& a.dataset.apontamento === window.__abridor"
                            " && a.classList.contains('ver-tela')),"
                            " descricao: window.__a11y.focado().descricao}})()"
                        )
                        checar(voltou["mesma"] is True,
                               "ao fechar, o foco VOLTA para o botao que abriu "
                               "o modal (WCAG 2.4.3)",
                               f"foco ficou em {voltou['descricao']!r} — sem "
                               "isso, quem fecha o modal volta ao topo da "
                               "pagina e reencontra a linha tabulando de novo")

        # --- Nada de erro de JavaScript pelo caminho -----------------------
        secao("8. A tela nao quebrou durante a medicao")
        nav.drenar()
        # Ruido esperado: a imagem da captura nao existe em disco (semeamos a
        # referencia de proposito, para exercitar o aviso de retencao), e alguns
        # endpoints de admin respondem sem dado. Erro de SCRIPT, nao.
        de_script = [p for p in nav.problemas_js
                     if "excecao" in p or "console.error" in p]
        checar(not de_script,
               "nenhuma excecao de JavaScript durante os 7 passos anteriores",
               "\n  ".join(de_script)
               + "\n  isto importa mais que parece: com o `app.js` quebrado, "
                 "Tab nao encontra tratador nenhum e as medicoes acima "
                 "descreveriam uma tela morta")

    return relatorio()


def relatorio(nav: _Navegador | None = None) -> int:
    print("\n" + "=" * 74)
    total = _ok + len(_falhas)
    if _falhas:
        print(f"{_ok} de {total} OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 74)
        return 1
    print(f"{_ok} verificacoes OK.")
    if _pulados:
        # NAO afirma a causa aqui. Ate 2026-08-05 esta linha dizia "por falta de
        # navegador nesta maquina", e na CI isso passou a ser FALSO: o runner tem
        # Edge, e o pulo e por decisao (fonte diferente da do usuario final). O
        # motivo de cada pulo vem impresso junto dele, onde e verdade; repetir um
        # motivo generico no resumo e como se afirma o que nao se sabe.
        print(f"\n{len(_pulados)} PULADA(S) — motivo em cada linha acima:")
        for p in _pulados:
            print(f"   - {p}")
        print("Isto NAO e um verde completo: nada que exige navegador foi")
        print("exercitado aqui.")
    print()
    print("O QUE CONTINUA PENDENTE DE HUMANO (P0.8):")
    print("  - Leitor de tela real (NVDA no Windows, VoiceOver no macOS). O que")
    print("    um leitor ANUNCIA, e em que ordem, nao se deduz do DOM: depende")
    print("    do mapeamento para a API de acessibilidade da plataforma e do")
    print("    modo de navegacao. Nada neste script substitui isso.")
    print("  - Julgamento de conteudo: se o texto do rotulo DIZ o que o")
    print("    controle faz, se a mensagem de erro orienta, se a ordem de")
    print("    leitura faz sentido para quem nao ve a tela.")
    print()
    print("Passar aqui significa 'teclado, reflow em 320px e zoom 200% medidos")
    print("num navegador de verdade' — nao 'conforme WCAG 2.1 AA'.")
    print("=" * 74)
    return 0


def limpar() -> None:
    shutil.rmtree(_TMP, ignore_errors=True)


if __name__ == "__main__":
    try:
        codigo = main()
    finally:
        limpar()
    raise SystemExit(codigo)
