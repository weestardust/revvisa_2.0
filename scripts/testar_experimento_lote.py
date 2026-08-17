"""
scripts/testar_experimento_lote.py
==================================

Verifica o arnes do experimento de tamanho de lote (`scripts/experimento_lote.py`)
a custo zero: sem IA, sem banco, sem rede.

    python -m scripts.testar_experimento_lote

O que ele trava, e por que cada coisa
-------------------------------------
1. **O experimento nao pode deixar o sistema diferente de como o encontrou.** Ele
   troca `tasks._TAMANHO_LOTE_IA` e `tasks.criar_provedor` em memoria; se
   qualquer um dos dois nao voltar, a proxima revisao daquele worker roda com
   lote de experimento e ninguem descobre — o pedido do responsavel foi explicito
   ("nao promover nenhum valor a padrao"), e a unica forma de garantir isso e
   verificar a restauracao, inclusive **quando a execucao levanta excecao**.

2. **A variavel tem de ser UMA.** O prompt, a deduplicacao e o schema precisam
   sair identicos nos tres tamanhos, senao o experimento mede duas coisas ao
   mesmo tempo e nao serve para escolher nada. O teste compara o hash do prompt
   que o dublê REALMENTE recebeu, lote a lote — nao o que o script diz que
   mandou.

3. **Lote perdido nao pode virar zero em silencio.** A contagem vem de
   `record.args` do warning que o worker ja emite. Um parser de texto ficaria
   verde no dia em que alguem reescrevesse a frase, e "0 lotes perdidos" e
   exatamente a leitura mais perigosa: um experimento com metade dos lotes
   perdidos pareceria uma medicao valida de recall baixo.

4. **A porta da chamada paga.** Sem terminal interativo, `--executar` tem de
   RECUSAR, nunca cair para "sim". Este script existe para ser rodado tambem de
   dentro de outra sessao, e nenhuma delas pode autorizar gasto.

5. **Custo desconhecido e `None`, nao zero.** Mesma regra do P0.12: modelo fora
   da tabela de precos produz "sem preco", e nao "de graca".
"""

import io
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# A tabela de precos e FIXADA aqui, antes de qualquer import de `app`, como o
# `testar_e2e` faz desde o ROB-1. Sem isso o teste le o `IA_PRECOS_USD` do
# `.env` de quem roda: na maquina de quem programa ele existe e a estimativa
# sai um numero; na CI nao existe `.env` nenhum e a estimativa vira `None`,
# entao a comparacao `e20 > e100` estourava com
# `TypeError: '>' not supported between instances of 'NoneType' and 'NoneType'`.
#
# Segunda ocorrencia da MESMA familia no mesmo dia — a primeira foi o
# `configuracoes_ia` — e a terceira no projeto, contando o `testar_parecer`.
# A regra ja estava escrita: **teste nao pode afirmar o estado do ambiente de
# quem roda.** Fixar o ambiente e mais barato que descobrir isso na CI.
os.environ["IA_PRECOS_USD"] = (
    '{"claude-sonnet-5":{"entrada":2,"saida":10,"cache_leitura":0.2,'
    '"cache_escrita":2.5}}'
)

from app.services import config_ia as svc_config_ia       # noqa: E402
from app.services import ia as svc_ia                     # noqa: E402
from app.worker import tasks                              # noqa: E402
from scripts import experimento_lote as exp               # noqa: E402
from scripts.regressao_linguistica import carregar        # noqa: E402

# `_revisar_fragmentos` resolve provedor e modelo pelo BANCO (CFG-1). Este teste
# nao tem banco — e nao deve ter: a maquina de quem programa tem
# `configuracoes_ia` populada e a CI nao tem tabela nenhuma, entao depender dela
# faz o mesmo teste passar aqui e falhar la. Foi exatamente o que aconteceu: a
# CI ficou VERMELHA de 2026-08-12 a 2026-08-15, seis pushes, com
# `no such table: configuracoes_ia`, enquanto a suite local imprimia 35 de 35
# verdes. E a armadilha do `testar_parecer`, terceira vez neste projeto.
#
# O dublê responde o par fixo do `.env` de referencia. Nao enfraquece o teste:
# quem prova que a configuracao da TELA chega ao worker e a secao 6 do
# `testar_e2e`, que tem banco de verdade.
svc_config_ia.resolver = lambda tipo: ("anthropic", "claude-sonnet-5")

VERDE = "  [ok]"
VERMELHO = "  [FALHA]"
_total = 0
_falhas: list[str] = []


def checar(descricao: str, condicao: bool, detalhe: str = "") -> None:
    global _total
    _total += 1
    if condicao:
        print(f"{VERDE} {descricao}")
    else:
        print(f"{VERMELHO} {descricao}" + (f" — {detalhe}" if detalhe else ""))
        _falhas.append(descricao)


def bloco(titulo: str) -> None:
    print(f"\n--- {titulo} ---")


GAB = carregar()

# Material sintetico: 120 fragmentos, dos quais alguns carregam trechos do
# gabarito de verdade — o dublê responde a partir do lote, como no ROB-1.
CASOS = GAB["casos"]
FRAGS = []
for i in range(120):
    if i < len(CASOS):
        texto = f"Contexto {i}. {CASOS[i]['trecho_original']} fim."
        arquivo = CASOS[i]["arquivo"]
    else:
        texto = f"Frase de enchimento numero {i}, sem erro nenhum."
        arquivo = "config.js"
    FRAGS.append({"arquivo": arquivo, "texto": texto, "tipo": "js",
                  "elemento": "js:config",
                  "ancora": {"t": "span", "ini": i * 100, "fim": i * 100 + 50,
                             "cod": "js2"}})

MATERIAL = {
    "revisao_referencia": 0, "pacote": "sintetico", "formato": "zip",
    "fragmentos": len(FRAGS), "descartados_pelos_filtros": 0,
    "apos_filtros": len(FRAGS), "representantes": len(FRAGS),
    "chars_texto": sum(len(f["texto"]) for f in FRAGS),
    "prompt_sha256": "-", "prompt_chars": 5000,
    "regras": [], "criterios": {},
    "provedor": "duble", "modelo": "duble-1",
    "_vivos": FRAGS,
}


# --------------------------------------------------------------------------
# 1. O tamanho do lote e respeitado, e so ele muda
# --------------------------------------------------------------------------
bloco("1. O tamanho do lote e a unica variavel")

resultados = {}
for tamanho in (20, 50, 100):
    f = exp._fabrica_duble(GAB, semente=7)
    ex = exp.executar_uma(MATERIAL, tamanho, fabrica=f, revisao_id=0)
    ex["avaliacao"] = exp.avaliar_execucao(ex, GAB)
    resultados[tamanho] = ex

for tamanho, esperado in ((20, 6), (50, 3), (100, 2)):
    ex = resultados[tamanho]
    checar(f"lote {tamanho}: 120 representantes -> {esperado} lotes",
           ex["lotes_esperados"] == esperado and ex["lotes_vistos"] == esperado,
           f"esperado {esperado}, visto {ex['lotes_vistos']}")

hashes = set()
for ex in resultados.values():
    checar(f"lote {ex['tamanho_lote']}: o prompt e IDENTICO em todos os lotes "
           f"da execucao", len(ex["prompt_hashes_vistos"]) == 1,
           f"hashes: {ex['prompt_hashes_vistos']}")
    hashes.update(ex["prompt_hashes_vistos"])
checar("o prompt e identico ENTRE os tres tamanhos (a variavel e uma so)",
       len(hashes) == 1, f"{len(hashes)} hashes distintos")

checar("o schema nao foi tocado pelo experimento",
       "objetivo" in svc_ia.SCHEMA_APONTAMENTOS["properties"]["apontamentos"]
       ["items"]["properties"])


# --------------------------------------------------------------------------
# 2. O sistema volta como estava — a trava do "nao promover a padrao"
# --------------------------------------------------------------------------
bloco("2. Nenhum valor promovido a padrao")

original = tasks._TAMANHO_LOTE_IA
fabrica_original = tasks.criar_provedor
exp.executar_uma(MATERIAL, 33, fabrica=exp._fabrica_duble(GAB, semente=1),
                 revisao_id=0)
checar("depois de rodar, `_TAMANHO_LOTE_IA` volta ao valor do sistema",
       tasks._TAMANHO_LOTE_IA == original,
       f"virou {tasks._TAMANHO_LOTE_IA}, era {original}")
checar("...e `criar_provedor` volta a ser a de producao",
       tasks.criar_provedor is fabrica_original)


class ProvedorQueExplode:
    nome, modelo = "duble", "duble-1"

    def __init__(self):
        self.uso = svc_ia.Uso()
        self.prompts = []
        self.lotes_vistos = 0

    def revisar_lote(self, system_prompt, lote, numero_lote):
        raise RuntimeError("explosao proposital")

    def fechar(self):
        pass


try:
    exp.executar_uma(MATERIAL, 25, fabrica=lambda: ProvedorQueExplode(), revisao_id=0)
except Exception:
    pass
checar("mesmo quando a execucao FALHA, o lote volta ao padrao "
       "(a restauracao esta no finally)",
       tasks._TAMANHO_LOTE_IA == original,
       f"virou {tasks._TAMANHO_LOTE_IA}")
checar("...e a fabrica de provedor tambem",
       tasks.criar_provedor is fabrica_original)

checar("o experimento nao escreve no .env",
       os.getenv("IA_TAMANHO_LOTE") in (None, str(original), "100"))


# --------------------------------------------------------------------------
# 3. Lotes perdidos: dos args do log, nao do texto
# --------------------------------------------------------------------------
bloco("3. Lote perdido nao vira zero em silencio")

coletor = exp._ColetorDeLotesPerdidos()
log = logging.getLogger("app.worker.tasks")
log.addHandler(coletor)
log.warning("Revisao %s: %d de %d lote(s) nao pudera(m) ser revisado(s).", 9, 3, 7)
log.removeHandler(coletor)
checar("o coletor le os NUMEROS dos args do warning",
       (coletor.perdidos, coletor.total) == (3, 7),
       f"leu {(coletor.perdidos, coletor.total)}")

coletor2 = exp._ColetorDeLotesPerdidos()
log.addHandler(coletor2)
log.warning("outra mensagem qualquer com %d numeros", 5)
log.removeHandler(coletor2)
checar("warning de outro assunto nao e contado como lote perdido",
       coletor2.perdidos == 0)

checar("execucao sadia reporta zero lote perdido e parcial=False",
       resultados[50]["lotes_perdidos"] == 0 and not resultados[50]["parcial"])


# --------------------------------------------------------------------------
# 4. A porta da chamada paga
# --------------------------------------------------------------------------
bloco("4. Confirmacao obrigatoria antes de gastar")

class _SemTty(io.StringIO):
    def isatty(self):
        return False


stdin_original = sys.stdin
try:
    sys.stdin = _SemTty("PAGAR\n")
    try:
        exp._confirmar(1.23, "plano")
        checar("sem terminal interativo, a execucao paga e RECUSADA", False)
    except SystemExit as e:
        checar("sem terminal interativo, a execucao paga e RECUSADA",
               "RECUSADO" in str(e))
finally:
    sys.stdin = stdin_original

class _ComTty(io.StringIO):
    def isatty(self):
        return True

try:
    sys.stdin = _ComTty("nao quero\n")
    try:
        exp._confirmar(1.23, "plano")
        checar("palavra errada cancela sem chamar nada", False)
    except SystemExit as e:
        checar("palavra errada cancela sem chamar nada", "Cancelado" in str(e))
finally:
    sys.stdin = stdin_original

checar("a palavra de confirmacao nao e 's'/'y' (dificil de digitar por acidente)",
       len(exp.PALAVRA_DE_CONFIRMACAO) >= 5)

# Segundo caminho de autorizacao: quem autoriza nem sempre e quem digita. O que
# NAO pode e passar sem afirmacao humana nenhuma.
try:
    sys.stdin = _SemTty("")
    exp._confirmar(1.23, "plano", "Igor, 2026-08-12, 'pode seguir'")
    checar("sem tty, --autorizado-por deixa passar (autorizacao auditavel)", True)
except SystemExit as e:
    checar("sem tty, --autorizado-por deixa passar (autorizacao auditavel)",
           False, str(e))
finally:
    sys.stdin = stdin_original

try:
    sys.stdin = _SemTty("")
    try:
        exp._confirmar(1.23, "plano", "")
        checar("--autorizado-por VAZIO nao autoriza nada", False)
    except SystemExit as e:
        checar("--autorizado-por VAZIO nao autoriza nada", "RECUSADO" in str(e))
finally:
    sys.stdin = stdin_original


fonte = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "experimento_lote.py"), encoding="utf-8").read()
checar("o modo padrao do script e SIMULACAO (o pago exige --executar)",
       'action="store_true"' in fonte and "--executar" in fonte)
checar("a autorizacao vai para o registro do resultado",
       '"autorizado_por"' in fonte)
checar("o aviso de que o gasto NAO entra no teto mensal esta na tela de "
       "confirmacao (o painel do OPS-1 vai subestimar o mes)",
       "NAO entra na soma do teto mensal" in fonte)


# --------------------------------------------------------------------------
# 5. Custo, latencia e variabilidade
# --------------------------------------------------------------------------
bloco("5. Custo sem preco e None; variabilidade exige repeticao")

checar("modelo fora da tabela de precos -> custo None, nunca 0.0",
       resultados[100]["custo_usd"] is None)
checar("latencia e medida e positiva", resultados[100]["latencia_s"] >= 0)
checar("tokens de entrada sao contados", resultados[100]["tokens_entrada"] > 0)

# O efeito que o experimento existe para medir: lote menor reenvia o prompt mais
# vezes, entao a entrada cresce. Com o dublê isso e aritmetica, e serve de prova
# de que a medicao capta a direcao certa.
checar("lote menor consome MAIS tokens de entrada (o prompt repete por chamada)",
       resultados[20]["tokens_entrada"] > resultados[100]["tokens_entrada"],
       f"20: {resultados[20]['tokens_entrada']}, "
       f"100: {resultados[100]['tokens_entrada']}")

uma = exp.variabilidade([resultados[50]])
checar("com UMA execucao, a variabilidade nao e medida (e nao vira zero)",
       uma["execucoes"] == 1 and uma["jaccard_dos_perdidos"] is None)

duas = exp.variabilidade([resultados[50],
                          {**resultados[50],
                           "avaliacao": {**resultados[50]["avaliacao"],
                                         "recall": 0.1, "perdidos": ["X"]},
                           "n_apontamentos": 3}])
checar("com duas execucoes, sai desvio e Jaccard",
       duas["recall_desvio"] > 0 and duas["jaccard_dos_perdidos"] is not None)

iguais = exp.variabilidade([resultados[50], resultados[50]])
checar("duas execucoes IDENTICAS -> desvio zero e Jaccard 100%",
       iguais["recall_desvio"] == 0.0 and iguais["jaccard_dos_perdidos"] == 1.0)


# --------------------------------------------------------------------------
# 6. A avaliacao usa o gabarito, e nao promete precisao que nao tem
# --------------------------------------------------------------------------
bloco("6. Avaliacao contra o gabarito")

av = resultados[50]["avaliacao"]
for campo in ("recall", "perdidos", "regressoes", "objetivo_indevido",
              "falsos_positivos_novos", "precisao_piso",
              "apontamentos_sobre_caso_negativo"):
    checar(f"a avaliacao reporta '{campo}'", campo in av)

checar("recall e uma fracao entre 0 e 1", 0.0 <= (av["recall"] or 0) <= 1.0)
checar("o dublê exercita recall PARCIAL (nem 0 nem 100%)",
       0 < (av["recall"] or 0) < 1,
       f"recall {av['recall']}")
checar("o campo de precisao se chama 'piso', porque nao e a precisao",
       "precisao_piso" in av and "precisao" not in av)

vazio = exp.avaliar_execucao(
    {"apontamentos": [], "n_apontamentos": 0}, GAB)
checar("execucao sem apontamento: recall 0.0 e piso de precisao None "
       "(sem apontamento nao ha precisao a estimar)",
       vazio["recall"] == 0.0 and vazio["precisao_piso"] is None)
checar("...e todos os casos do escopo aparecem como perdidos",
       len(vazio["perdidos"]) == vazio["total_no_escopo"])


# --------------------------------------------------------------------------
# 7. Estimativa de custo da tela de confirmacao
# --------------------------------------------------------------------------
bloco("7. Estimativa que o responsavel le antes de autorizar")

mat = {**MATERIAL, "modelo": "claude-sonnet-5", "representantes": 436,
       "chars_texto": 33549, "prompt_chars": 5497}
e20 = exp.estimar_custo(mat, 20, 1)
e100 = exp.estimar_custo(mat, 100, 1)
checar("a estimativa existe para modelo com preco", e20 is not None)
checar("lote menor tem estimativa MAIOR (mais reenvios do prompt)", e20 > e100,
       f"20: {e20}, 100: {e100}")
checar("a estimativa cresce com as repeticoes",
       exp.estimar_custo(mat, 100, 2) > e100)
checar("modelo sem preco -> estimativa None, nao zero",
       exp.estimar_custo({**mat, "modelo": "inexistente-9"}, 100, 1) is None)


# --------------------------------------------------------------------------
# 7b. A dimensao de PROMPT (2026-08-14, etapa 5)
# --------------------------------------------------------------------------
bloco("7b. Comparar versoes de prompt na mesma rodada")

from app.services import prompts as svc_prompts   # noqa: E402

vistos = {}


def _fabrica_que_guarda_prompt(tamanho, indice):   # noqa: ARG001
    def criar():
        inst = exp._fabrica_duble(GAB, semente=3)()
        original = inst.revisar_lote

        def espiao(system_prompt, lote, numero_lote):
            vistos.setdefault(system_prompt[:0] or "todos", []).append(system_prompt)
            return original(system_prompt, lote, numero_lote)
        inst.revisar_lote = espiao
        return inst
    return criar


res_prompts = {"por_tamanho": {}}
exp.rodar_experimento(res_prompts, MATERIAL, GAB, [60], 1, pago=False,
                      fabrica_por_execucao=_fabrica_que_guarda_prompt,
                      prompts=(svc_prompts.V1, svc_prompts.V2))

checar("cada versao vira uma configuracao propria no resultado",
       set(res_prompts["por_tamanho"]) == {"v1|60", "v2|60"},
       str(set(res_prompts["por_tamanho"])))
checar("a chave de configuracao separa prompt e lote",
       exp.chave_config("v2", 100) == "v2|100")
checar("sem versao pedida, a chave declara 'padrao' em vez de mentir um valor",
       exp.chave_config(None, 100) == "padrao|100")

recebidos = vistos.get("todos", [])
checar("a IA recebeu prompts nas duas execucoes", len(recebidos) >= 2)
if len(recebidos) >= 2:
    marcados = [("silenciosamente" in p) for p in recebidos]
    checar("um dos prompts recebidos e o v2 e o outro nao "
           "(a versao pedida CHEGA ao provedor, nao so ao relatorio)",
           any(marcados) and not all(marcados), str(marcados))

checar("a execucao registra qual versao usou",
       all(e["versao_prompt"] in ("v1", "v2")
           for d in res_prompts["por_tamanho"].values() for e in d["execucoes"]))

# Versao inexistente tem de parar ANTES de qualquer preparo — nao no meio de
# uma rodada paga, com o pacote ja extraido.
try:
    svc_prompts.normalizar("v9")
    checar("versao inexistente e recusada na entrada do experimento", False)
except svc_prompts.VersaoDePromptInvalida:
    checar("versao inexistente e recusada na entrada do experimento", True)

fonte_exp2 = fonte
checar("o experimento normaliza as versoes ANTES de preparar o material",
       fonte_exp2.index("svc_prompts.normalizar") < fonte_exp2.index("material = preparar("),
       "normalizar depois do preparo faria o erro aparecer so apos extrair o pacote")


# --------------------------------------------------------------------------
# 7c. A dimensao de PROVEDOR (2026-08-17, Etapa 8)
# --------------------------------------------------------------------------
bloco("7c. Comparar provedores na mesma rodada")

checar("a chave sem provedor sai IGUAL a de antes da Etapa 8 "
       "(os JSONs de 2026-08-12/15 usam o formato de duas partes)",
       exp.chave_config("v1", 100) == "v1|100"
       and exp.chave_config(None, 100) == "padrao|100")
checar("a chave com provedor declara o par completo",
       exp.chave_config("v1", 100, "gemini:gemini-3.5-flash")
       == "v1|gemini:gemini-3.5-flash|100")
checar("a ordenacao aceita chaves de 2 e de 3 partes na MESMA tabela",
       sorted(["v1|100", "v1|gemini:g-1|100", "v2|100"], key=exp._ordem_chave)
       == ["v1|100", "v1|gemini:g-1|100", "v2|100"])

# O par pedido tem de chegar a fabrica DE PRODUCAO — nao basta aparecer no
# relatorio. O teste substitui `tasks.criar_provedor` por um gravador ANTES de
# chamar `executar_uma` com `fabrica=None` (o caminho pago): o embrulho da
# Etapa 8 captura essa fabrica como "original" e tem de repassar o par do
# experimento, nao o par resolvido pela configuracao.
pares_pedidos: list[tuple] = []


def _fabrica_gravadora(nome, modelo):
    pares_pedidos.append((nome, modelo))
    inst = exp._fabrica_duble(GAB, semente=42)()
    inst.nome, inst.modelo = nome, modelo
    return inst


_original_criar = tasks.criar_provedor
ex_prov = None
try:
    tasks.criar_provedor = _fabrica_gravadora
    # O except explica em vez de deixar o traceback subir (licao do M18:
    # mutacao acusada por traceback e mutacao meio-acusada). Se o embrulho
    # repassar o par RESOLVIDO em vez do pedido, a testemunha levanta aqui.
    try:
        ex_prov = exp.executar_uma(MATERIAL, 60, fabrica=None, revisao_id=0,
                                   provedor_par=("gemini", "gemini-3.5-flash"))
    except RuntimeError as e:
        checar("a execucao com provedor pedido conclui sem divergencia",
               False, f"a testemunha acusou: {e}")
finally:
    tasks.criar_provedor = _original_criar

checar("o par (provedor, modelo) do experimento CHEGA a fabrica real",
       pares_pedidos == [("gemini", "gemini-3.5-flash")],
       f"a fabrica recebeu {pares_pedidos}")
checar("a execucao registra o provedor pedido",
       ex_prov is not None and ex_prov["provedor_pedido"] == "gemini")
checar("...e o consumo reporta o provedor que respondeu",
       ex_prov is not None and ex_prov["provedor"] == "gemini",
       str(ex_prov and ex_prov["provedor"]))
checar("depois da execucao, `criar_provedor` volta ao que era",
       tasks.criar_provedor is _original_criar)

# A TESTEMUNHA: se quem responde nao e quem foi pedido, a execucao FALHA em vez
# de medir um provedor sob o rotulo de outro. Sem ela, uma regressao no
# embrulho deixaria os tres "provedores" rodando no da configuracao e as tres
# colunas sairiam iguais, com cara de medicao valida.
def _fabrica_traidora(nome, modelo):                    # noqa: ARG001
    inst = exp._fabrica_duble(GAB, semente=42)()
    inst.nome, inst.modelo = "anthropic", "claude-sonnet-5"
    return inst


try:
    tasks.criar_provedor = _fabrica_traidora
    try:
        exp.executar_uma(MATERIAL, 60, fabrica=None, revisao_id=0,
                         provedor_par=("gemini", "gemini-3.5-flash"))
        checar("provedor que respondeu != pedido -> a execucao FALHA", False,
               "a divergencia passou em silencio")
    except RuntimeError as e:
        checar("provedor que respondeu != pedido -> a execucao FALHA",
               "gemini" in str(e) and "anthropic" in str(e), str(e))
finally:
    tasks.criar_provedor = _original_criar

# Com dimensao de provedor no laco, cada par vira configuracao propria.
res_prov = {"por_tamanho": {}}
exp.rodar_experimento(
    res_prov, MATERIAL, GAB, [60], 1, pago=False,
    fabrica_por_execucao=lambda tamanho, i: exp._fabrica_duble(GAB, semente=9),
    prompts=("v1",),
    provedores=(("anthropic", "claude-sonnet-5"), ("gemini", "gemini-3.5-flash")),
)
checar("cada provedor vira uma configuracao propria no resultado",
       set(res_prov["por_tamanho"])
       == {"v1|anthropic:claude-sonnet-5|60", "v1|gemini:gemini-3.5-flash|60"},
       str(set(res_prov["por_tamanho"])))

checar("a estimativa de custo aceita modelo por configuracao "
       "(a soma da tela de confirmacao nao pode valer so para o .env)",
       exp.estimar_custo({**MATERIAL, "modelo": "sem-preco"}, 100, 1,
                         "claude-sonnet-5") is not None)

fonte_prov = fonte
checar("o experimento valida os provedores ANTES de preparar o material "
       "(par cruzado e a #47; tem de parar na linha de comando)",
       fonte_prov.index("provedor_dono_do_modelo")
       < fonte_prov.index("material = preparar("))


# --------------------------------------------------------------------------
# 7d. O teto de GASTO REAL (a rodada nao pode estourar o autorizado)
# --------------------------------------------------------------------------
bloco("7d. Teto de gasto real")

# O dublê padrao nao tem preco (custo None), o que e correto em si — mas para
# exercitar o freio e preciso de custo real acumulando. Este dublê responde
# como claude-sonnet-5, que esta na tabela fixada no topo DESTE script.
def _fabrica_com_preco(tamanho, i):                     # noqa: ARG001
    def criar():
        inst = exp._fabrica_duble(GAB, semente=77)()
        inst.nome, inst.modelo = "anthropic", "claude-sonnet-5"
        return inst
    return criar


res_teto = {"por_tamanho": {}}
exp.rodar_experimento(res_teto, MATERIAL, GAB, [60], 2, pago=False,
                      fabrica_por_execucao=_fabrica_com_preco,
                      prompts=("v1", "v2"), teto_usd=0.000001)
execs_por_chave = {k: len(d["execucoes"])
                   for k, d in res_teto["por_tamanho"].items()}
checar("a PRIMEIRA execucao roda (o teto e de gasto ja feito, nao de medo)",
       execs_por_chave.get("v1|60") == 1, str(execs_por_chave))
checar("atingido o teto, as demais execucoes NAO rodam",
       sum(execs_por_chave.values()) == 1, str(execs_por_chave))
checar("cada execucao pulada e DECLARADA, com o teto e o gasto no motivo",
       sum(1 for f in res_teto["falhas"] if "teto de gasto" in f) == 3,
       str(res_teto.get("falhas")))
checar("a configuracao cortada inteira aparece na tabela com zero execucoes, "
       "em vez de sumir", "v2|60" in res_teto["por_tamanho"]
       and res_teto["por_tamanho"]["v2|60"]["execucoes"] == [])
checar("o gasto real acumulado fica no registro",
       res_teto.get("gasto_real_usd", 0) > 0, str(res_teto.get("gasto_real_usd")))

res_sem_teto = {"por_tamanho": {}}
exp.rodar_experimento(res_sem_teto, MATERIAL, GAB, [60], 1, pago=False,
                      fabrica_por_execucao=_fabrica_com_preco,
                      prompts=("v1", "v2"), teto_usd=None)
checar("sem teto configurado, nada e pulado (o freio e opcional, nao surdo)",
       all(len(d["execucoes"]) == 1
           for d in res_sem_teto["por_tamanho"].values())
       and not any("teto" in f for f in res_sem_teto.get("falhas", [])))


# --------------------------------------------------------------------------
# 8. Execucao que falha nao pode levar o experimento (nem o que ja foi pago)
# --------------------------------------------------------------------------
bloco("8. Resiliencia: trabalho pago nao se descarta")

import tempfile   # noqa: E402

# Reproduz o que aconteceu na primeira execucao paga real: a conta sem credito
# faz `_revisar_fragmentos` levantar `ErroProcessamento` no PRIMEIRO tamanho.
_falhar_em = {"20"}


class _ProvedorSeletivo:
    """Falha para um tamanho de lote e funciona para os outros."""

    nome, modelo = "duble", "duble-1"

    def __init__(self, tamanho):
        self.uso = svc_ia.Uso()
        self.prompts = []
        self.lotes_vistos = 0
        self._tamanho = tamanho

    def revisar_lote(self, system_prompt, lote, numero_lote):
        if str(self._tamanho) in _falhar_em:
            from app.core.erros import ErroProcessamento
            raise ErroProcessamento("conta sem credito (simulado)")
        self.lotes_vistos += 1
        self.prompts.append(system_prompt)
        return []

    def fechar(self):
        pass


def _fabrica_que_falha_no_20(tamanho, indice):
    """Reproduz o que aconteceu de verdade: sem credito no primeiro tamanho."""
    def criar():
        if tamanho == 20:
            from app.core.erros import ErroProcessamento

            class Explode:
                nome, modelo = "duble", "duble-1"
                ERROS_TRANSIENTES: tuple = ()

                def __init__(self):
                    self.uso = svc_ia.Uso()
                    self.prompts, self.lotes_vistos = [], 0

                def revisar_lote(self, *a, **k):
                    raise ErroProcessamento("A conta de IA esta sem credito.")

                def fechar(self):
                    pass
            return Explode()
        return exp._fabrica_duble(GAB, semente=500 + indice)()
    return criar


gravacoes = {"n": 0}
res_parcial = {"por_tamanho": {}}
exp.rodar_experimento(
    res_parcial, MATERIAL, GAB, [20, 50], 1, pago=False,
    ao_gravar=lambda: gravacoes.__setitem__("n", gravacoes["n"] + 1),
    fabrica_por_execucao=_fabrica_que_falha_no_20,
)
checar("a falha do lote 20 NAO derruba o experimento: o 50 foi medido",
       bool(res_parcial["por_tamanho"]["padrao|50"]["execucoes"]),
       str(res_parcial["por_tamanho"].keys()))
checar("o lote que falhou fica com zero execucoes, nao com numero inventado",
       res_parcial["por_tamanho"]["padrao|20"]["execucoes"] == []
       and res_parcial["por_tamanho"]["padrao|20"]["variabilidade"] is None)
checar("o motivo da falha entra no registro, com o nome da excecao",
       any("sem credito" in f for f in res_parcial["falhas"]),
       str(res_parcial.get("falhas")))
checar("a gravacao acontece a CADA execucao (credito que acaba no meio nao "
       "apaga o que ja foi pago)", gravacoes["n"] == 2,
       f"gravou {gravacoes['n']} vez(es)")

# A tabela precisa imprimir um tamanho sem execucao em vez de explodir.
try:
    exp._tabela({**res_parcial, "quando": "x", "modo": "pago"})
    checar("a tabela imprime o tamanho SEM execucao em vez de explodir", True)
except Exception as e:                        # noqa: BLE001
    checar("a tabela imprime o tamanho SEM execucao em vez de explodir",
           False, f"{type(e).__name__}: {e}")

# E quando TODAS falham, nao pode sair tabela com cara de resultado.
def _sempre_falha(tamanho, indice):
    def criar():
        from app.core.erros import ErroProcessamento

        class Explode:
            nome, modelo = "duble", "duble-1"
            ERROS_TRANSIENTES: tuple = ()

            def __init__(self):
                self.uso = svc_ia.Uso()
                self.prompts, self.lotes_vistos = [], 0

            def revisar_lote(self, *a, **k):
                raise ErroProcessamento("sem credito")

            def fechar(self):
                pass
        return Explode()
    return criar


res_zero = {"por_tamanho": {}}
exp.rodar_experimento(res_zero, MATERIAL, GAB, [20, 50], 1, pago=False,
                      fabrica_por_execucao=_sempre_falha)
checar("todas falhando -> nenhum tamanho com execucao",
       all(not d["execucoes"] for d in res_zero["por_tamanho"].values()))
checar("...e as falhas ficam todas declaradas",
       len(res_zero["falhas"]) == 2)
checar("se NENHUM tamanho foi medido, o script sai com erro em vez de "
       "imprimir tabela vazia como se fosse resultado",
       "NENHUM tamanho foi medido" in fonte and "seria invencao" in fonte)
checar("comparar tamanhos com numero desigual de execucoes e avisado",
       "numero de execucoes diferente" in fonte)


# --------------------------------------------------------------------------
print("\n" + "=" * 70)
if _falhas:
    print(f"  {len(_falhas)} de {_total} verificacoes FALHARAM:")
    for f in _falhas:
        print(f"   - {f}")
    print("=" * 70)
    raise SystemExit(1)
print(f"  {_total} verificacoes, todas OK.")
print("=" * 70)
