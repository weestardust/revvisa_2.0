"""
scripts/experimento_lote.py
===========================

Experimento controlado: **o tamanho do lote muda a qualidade da revisao?**

    python -m scripts.experimento_lote                      # SIMULACAO, custo zero
    python -m scripts.experimento_lote --executar           # PAGO, pede confirmacao
    python -m scripts.experimento_lote --tamanhos 20,50,100 --repeticoes 2

Hoje `IA_TAMANHO_LOTE` vale **100** e nunca foi medido. O numero veio de uma
escolha de 2026-07 e sobreviveu por inercia — e ele mexe em duas coisas de uma
vez: quantos fragmentos a IA analisa por chamada (atencao) e quantas vezes o
system prompt e reenviado (custo).

A variavel isolada, e o que fica preso
-------------------------------------
So o tamanho do lote varia. Preso, e VERIFICADO em execucao (ver `travas`):

    mesmo pacote          o material e extraido UMA vez e reutilizado
    mesmo prompt v1       montado UMA vez do `regras_snapshot` da revisao de
                          referencia; o sha256 e impresso e comparado entre
                          execucoes
    mesmo provedor/modelo resolvidos UMA vez por `config_ia.resolver`
    mesmos parametros     `IA_EFFORT`/`IA_THINKING` lidos no import de `ia.py` e
                          nao tocados aqui
    mesmos filtros        PROD-1 + MARC-1, aplicados UMA vez, antes de dividir
    mesmo schema          `SCHEMA_APONTAMENTOS`, inalterado
    mesma deduplicacao    feita DENTRO de `_revisar_fragmentos`, identica nos
                          tres tamanhos (o numero de representantes e conferido)
    mesmo gabarito        `fixtures/gabarito-linguistico.json`

**O padrao do sistema nao e alterado.** O experimento troca
`tasks._TAMANHO_LOTE_IA` em memoria e o restaura no `finally`; `.env` e banco
nao sao tocados. Promover um valor a padrao e decisao separada, depois de ler o
resultado — e a razao de o script imprimir a linha "PADRAO NAO ALTERADO" no fim.

Por que nao subir revisao pela API
----------------------------------
Uma revisao real passaria por Celery, Redis e worker, e o tamanho do lote e lido
**no import** do worker: mudar o valor exigiria reiniciar o processo entre as
execucoes, e cada reinicio traz outras diferencas (versao de codigo carregada,
cache do provedor, fila). Chamando `_revisar_fragmentos` no mesmo processo, a
unica coisa que muda entre as execucoes e o inteiro que se quer medir.

Consequencia declarada: o experimento **nao grava revisao no banco** e portanto
nao mede a persistencia, a ancoragem nem a triagem. Ele mede o que a IA devolve.

O que ele NAO mede
------------------
**Precisao item a item nao sai daqui.** Ela exige julgamento humano de cada
apontamento (foi assim que a #53 chegou a 79,4%). O experimento entrega os dois
limites que dao para calcular sozinho — quantos apontamentos o gabarito
reconhece como erro real, e quantos caem sobre caso negativo — e grava os
apontamentos brutos de cada execucao em JSON, para julgamento posterior.
"""

import argparse
import json
import logging
import os
import statistics
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAIDA_PADRAO = os.path.join(RAIZ, "dados-cliente", "experimentos")

TAMANHOS_PADRAO = (20, 50, 100)
REVISAO_REFERENCIA = 53          # a baseline pos-MARC-1 (v3.5)
PALAVRA_DE_CONFIRMACAO = "PAGAR"


# ---------------------------------------------------------------------------
# Coleta de lotes perdidos, sem parsear texto de log
# ---------------------------------------------------------------------------
class _ColetorDeLotesPerdidos(logging.Handler):
    """
    Le `record.args` do warning que `_revisar_fragmentos` ja emite.

    Pelos ARGS e nao pela mensagem formatada: a frase pode ser reescrita sem
    aviso, e um parser de texto viraria "zero lotes perdidos" em silencio — que
    e a familia de defeito que este projeto persegue desde julho.
    """

    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.perdidos = 0
        self.total = 0

    def emit(self, record):
        args = record.args if isinstance(record.args, tuple) else ()
        if "lote(s) nao pudera" in str(record.msg) and len(args) >= 3:
            self.perdidos = int(args[1])
            self.total = int(args[2])


# ---------------------------------------------------------------------------
# Preparo do material — UMA vez para todos os tamanhos
# ---------------------------------------------------------------------------
def preparar(revisao_id: int) -> dict:
    import hashlib

    from sqlalchemy import select                       # noqa: F401

    from app.db.database import SessionLocal
    from app.db.models import RevisaoSCORM
    from app.services import config_ia as svc_config_ia
    from app.services import marcacao as svc_marcacao
    from app.services import producao as svc_producao
    from app.worker import tasks
    from scripts.gabarito import extrair_trechos

    with SessionLocal() as db:
        rev = db.get(RevisaoSCORM, revisao_id)
        if rev is None:
            raise SystemExit(f"Revisao {revisao_id} nao existe neste banco.")
        regras = json.loads(rev.regras_snapshot) if rev.regras_snapshot else []
        criterios = json.loads(rev.criterios_snapshot) if rev.criterios_snapshot else {}
        nome = rev.nome_arquivo_original

    fragmentos, formato = extrair_trechos(rev)
    vivos, ignorados = svc_producao.separar(
        fragmentos,
        detectores=(svc_producao.e_instrucao_de_producao,
                    svc_marcacao.e_marcacao_de_codigo),
    )
    representantes, _ = tasks._deduplicar(vivos)
    prompt = tasks._montar_system_prompt(regras, criterios)
    provedor_nome, modelo = svc_config_ia.resolver(svc_config_ia.TIPO_TEXTO)

    return {
        "revisao_referencia": revisao_id,
        "pacote": nome,
        "formato": formato,
        "fragmentos": len(fragmentos),
        "descartados_pelos_filtros": len(ignorados),
        "apos_filtros": len(vivos),
        "representantes": len(representantes),
        "chars_texto": sum(len(f.get("texto") or "") for f in representantes),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "prompt_chars": len(prompt),
        "regras": regras,
        "criterios": criterios,
        "provedor": provedor_nome,
        "modelo": modelo,
        "_vivos": vivos,
    }


def estimar_custo(material: dict, tamanho: int, repeticoes: int) -> float | None:
    """
    Estimativa GROSSEIRA, e declarada como tal, para a tela de confirmacao.

    Base: a revisao #53 (v3.5) consumiu 50.441 tokens de entrada e 42.963 de
    saida com lote 100 e 436 representantes. Lote menor nao muda o texto
    enviado; muda quantas vezes o system prompt viaja. A saida e projetada
    constante — e o item mais incerto da conta, porque e justamente o que o
    experimento quer descobrir.
    """
    from app.services.custos import Uso, calcular_custo

    reps = material["representantes"]
    lotes = max(1, -(-reps // tamanho))
    tokens_prompt = material["prompt_chars"] // 3     # ~3 chars por token em pt-BR
    entrada = material["chars_texto"] // 3 + tokens_prompt * lotes
    saida = 42_963 * reps // 436
    custo = calcular_custo(material["modelo"], Uso(entrada=entrada, saida=saida))
    return None if custo is None else custo * repeticoes


# ---------------------------------------------------------------------------
# Dublê da simulação
# ---------------------------------------------------------------------------
def _fabrica_duble(gabarito: dict, semente: int):
    """
    Provedor falso: responde a partir do lote que recebeu, como o do ROB-1.

    Encontra no lote os trechos que o gabarito conhece e devolve o apontamento
    certo para uma fracao deles, variando com a semente — assim a simulacao
    exercita recall parcial, variabilidade entre execucoes e a agregacao inteira
    sem inventar trecho que nao existe no material. Dublê que inventasse o
    trecho testaria a si mesmo.
    """
    import random

    from app.services.custos import Uso

    class ProvedorDuble:
        nome = "duble"
        modelo = "duble-1"

        def __init__(self):
            self.uso = Uso()
            self.lotes_vistos = 0
            self.prompts = []
            self._rnd = random.Random(semente)

        def revisar_lote(self, system_prompt, lote, numero_lote):
            self.lotes_vistos += 1
            self.prompts.append(system_prompt)
            self.uso = self.uso.somado(Uso(
                entrada=len(system_prompt) // 3
                + sum(len(json.dumps(f, default=str)) for f in lote) // 3,
                saida=120,
            ))
            achados = []
            for caso in gabarito["casos"]:
                alvo = " ".join(caso["trecho_original"].split()).lower()
                for frag in lote:
                    texto = " ".join((frag.get("texto") or "").split())
                    if alvo in texto.lower() and self._rnd.random() < 0.6:
                        achados.append({
                            "arquivo": frag.get("arquivo") or "",
                            "trecho_original": texto,
                            "sugestao": texto.replace(
                                caso["trecho_original"], caso["correcao_esperada"]),
                            "justificativa": "duble",
                            "categoria": caso["categoria"],
                            "severidade": "Media",
                            "objetivo": bool(caso["deve_ser_objetivo"]),
                            "regra_origem": "",
                        })
                        break
            return achados

        def fechar(self):
            pass

    return ProvedorDuble


# ---------------------------------------------------------------------------
# Uma execução
# ---------------------------------------------------------------------------
def executar_uma(material: dict, tamanho: int, *, fabrica=None,
                 revisao_id: int = 0, versao_prompt: str | None = None) -> dict:
    """
    Roda a orquestracao real com UMA configuracao, medindo tudo.

    `fabrica` substitui `criar_provedor` (simulacao). Quando None, o caminho e o
    de producao e a chamada e PAGA.

    `versao_prompt` chega ate `_revisar_fragmentos`, que ja sabia receber a
    versao desde o PRO-1 — o experimento nao precisou de porta nova, so passou a
    usar a que ja existia. `None` deixa valer a configuracao do ambiente.
    """
    import hashlib

    from app.services.custos import Uso, calcular_custo
    from app.worker import tasks

    consumo: dict = {}

    def ao_consumir(nome, modelo, uso):
        consumo["provedor"] = nome
        consumo["modelo"] = modelo
        consumo["uso"] = uso

    coletor = _ColetorDeLotesPerdidos()
    logging.getLogger("app.worker.tasks").addHandler(coletor)

    original_tamanho = tasks._TAMANHO_LOTE_IA
    original_fabrica = tasks.criar_provedor
    prompt_visto = {}
    try:
        tasks._TAMANHO_LOTE_IA = tamanho
        if fabrica is not None:
            instancia = fabrica()

            def criar(nome, modelo):                    # noqa: ARG001
                return instancia
            tasks.criar_provedor = criar

        inicio = time.monotonic()
        apontamentos, parcial, _perda = tasks._revisar_fragmentos(
            material["_vivos"], material["regras"], revisao_id,
            criterios=material["criterios"], ao_consumir=ao_consumir,
            versao_prompt=versao_prompt,
        )
        duracao = time.monotonic() - inicio
        if fabrica is not None:
            prompt_visto["prompts"] = getattr(instancia, "prompts", [])
            prompt_visto["lotes_vistos"] = getattr(instancia, "lotes_vistos", 0)
    finally:
        tasks._TAMANHO_LOTE_IA = original_tamanho
        tasks.criar_provedor = original_fabrica
        logging.getLogger("app.worker.tasks").removeHandler(coletor)

    uso = consumo.get("uso") or Uso()
    modelo = consumo.get("modelo") or material["modelo"]
    custo = calcular_custo(modelo, uso)
    lotes_esperados = max(1, -(-material["representantes"] // tamanho))

    prompts = prompt_visto.get("prompts") or []
    hashes = {hashlib.sha256(p.encode()).hexdigest() for p in prompts}

    return {
        "tamanho_lote": tamanho,
        "versao_prompt": versao_prompt or "(configurado)",
        "lotes_esperados": lotes_esperados,
        "lotes_vistos": prompt_visto.get("lotes_vistos"),
        "lotes_perdidos": coletor.perdidos,
        "parcial": bool(parcial),
        "apontamentos": apontamentos,
        "n_apontamentos": len(apontamentos),
        "tokens_entrada": uso.entrada,
        "tokens_saida": uso.saida,
        "tokens_cache_leitura": uso.cache_leitura,
        "custo_usd": custo,
        "latencia_s": round(duracao, 2),
        "provedor": consumo.get("provedor") or material["provedor"],
        "modelo": modelo,
        # Trava do "mesmo prompt": o dublê guarda o que recebeu, e um hash
        # diferente entre lotes ou entre tamanhos invalida o experimento.
        "prompt_hashes_vistos": sorted(hashes),
    }


# ---------------------------------------------------------------------------
# Avaliação contra o gabarito
# ---------------------------------------------------------------------------
def avaliar_execucao(execucao: dict, gabarito: dict) -> dict:
    from scripts.regressao_linguistica import avaliar

    aps = [
        {**a, "id": f"e{i}"} for i, a in enumerate(execucao["apontamentos"])
    ]
    res = avaliar(gabarito, aps)

    reconhecidos = {
        i["apontamentos"][0] for i in res["casos"]
        if i["veredito"] == "achado" and i["apontamentos"]
    }
    return {
        "recall": res["recall"],
        "achados": res["achados"],
        "total_no_escopo": res["total_no_escopo"],
        "perdidos": [i["id"] for i in res["perdidos"]],
        "regressoes": [i["id"] for i in res["regressoes"]],
        "objetivo_indevido": [i["id"] for i in res["objetivo_indevido"]],
        "achado_sem_correcao": [i["id"] for i in res["achado_sem_correcao"]],
        "falsos_positivos_novos": [n["id"] for n in res["falsos_positivos_novos"]],
        # Limites da precisao, e nao a precisao: o piso e "quantos o gabarito
        # reconhece"; o teto e "1 menos os que caem sobre caso negativo".
        "precisao_piso": (len(reconhecidos) / execucao["n_apontamentos"]
                          if execucao["n_apontamentos"] else None),
        "apontamentos_sobre_caso_negativo": len(res["falsos_positivos_novos"])
        + len(res["falsos_positivos_conhecidos"]),
    }


def chave_config(versao: str | None, tamanho: int) -> str:
    """Identidade de uma configuracao medida: `<prompt>|<lote>`."""
    return f"{versao or 'padrao'}|{tamanho}"


def rodar_experimento(resultados: dict, material: dict, gabarito: dict,
                      tamanhos, repeticoes: int, *, pago: bool,
                      ao_gravar=lambda: None, fabrica_por_execucao=None,
                      prompts=(None,)) -> dict:
    """
    O laco do experimento, separado de `main` para poder ser exercitado.

    Ficava dentro de `main`, e as verificacoes sobre ele eram **grep de fonte** —
    que e o que deixou duas mutacoes passarem verdes em 2026-08-12: apagar o
    tratamento de falha ou o portao do "nenhum tamanho medido" nao apaga a
    string do arquivo. Quarta vez desta forma no projeto (v3.0, v3.2). Extraida,
    a resiliencia passa a ser testavel com uma fabrica que falha de proposito.

    `fabrica_por_execucao(tamanho, indice)` permite ao teste decidir qual
    execucao falha. Em producao, `None`: modo pago usa o provedor de verdade e
    modo simulacao usa o dublê.
    """
    falhas: list[str] = []
    # O prompt fica no laco de FORA e o tamanho no de dentro. Assim as
    # configuracoes de uma mesma rodada ficam intercaladas no tempo em vez de
    # agrupadas: se o modelo derivar durante a rodada — medido na v3.6, 8,7
    # pontos de recall entre rodadas separadas por 35 minutos —, a deriva se
    # distribui entre as versoes, em vez de cair inteira sobre a ultima.
    for versao in prompts:
        for tamanho in tamanhos:
            execucoes: list[dict] = []
            chave = chave_config(versao, tamanho)
            for i in range(repeticoes):
                if fabrica_por_execucao is not None:
                    f = fabrica_por_execucao(tamanho, i)
                else:
                    f = None if pago else _fabrica_duble(gabarito, semente=1000 + i)
                print(f"  ... prompt {versao or 'padrao'}, lote {tamanho}, "
                      f"execucao {i + 1}/{repeticoes}")
                try:
                    ex = executar_uma(material, tamanho, fabrica=f, revisao_id=0,
                                      versao_prompt=versao)
                    ex["avaliacao"] = avaliar_execucao(ex, gabarito)
                    execucoes.append(ex)
                except Exception as e:            # noqa: BLE001
                    # Uma execucao que morre nao pode levar o experimento
                    # inteiro. O motivo entra no registro: "faltou" e diferente
                    # de "deu zero".
                    motivo = (f"prompt {versao or 'padrao'}, lote {tamanho}, "
                              f"execucao {i + 1}: {type(e).__name__}: {e}")
                    print(f"      FALHOU — {motivo}")
                    falhas.append(motivo)
                resultados["por_tamanho"][chave] = {
                    "execucoes": execucoes,
                    "variabilidade": variabilidade(execucoes) if execucoes else None,
                }
                resultados["falhas"] = falhas
                ao_gravar()
    return resultados


def variabilidade(execucoes: list[dict]) -> dict:
    """Quanto o mesmo tamanho varia entre execucoes iguais."""
    recalls = [e["avaliacao"]["recall"] for e in execucoes
               if e["avaliacao"]["recall"] is not None]
    ns = [e["n_apontamentos"] for e in execucoes]
    conjuntos = [set(e["avaliacao"]["perdidos"]) for e in execucoes]
    jaccard = None
    if len(conjuntos) >= 2:
        pares = []
        for i in range(len(conjuntos)):
            for j in range(i + 1, len(conjuntos)):
                u = conjuntos[i] | conjuntos[j]
                pares.append(len(conjuntos[i] & conjuntos[j]) / len(u) if u else 1.0)
        jaccard = sum(pares) / len(pares)
    return {
        "execucoes": len(execucoes),
        "recall_medio": (sum(recalls) / len(recalls)) if recalls else None,
        "recall_min": min(recalls) if recalls else None,
        "recall_max": max(recalls) if recalls else None,
        "recall_desvio": (statistics.stdev(recalls) if len(recalls) > 1 else 0.0),
        "apontamentos_medio": (sum(ns) / len(ns)) if ns else 0,
        "jaccard_dos_perdidos": jaccard,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _confirmar(total_estimado: float | None, plano: str,
               autorizado_por: str | None = None) -> None:
    """
    Porta da chamada paga. Duas formas de passar, e nenhuma delas e silenciosa.

    1. **Terminal interativo:** digitar a palavra de confirmacao.
    2. **`--autorizado-por "<quem, quando, com que frase>"`:** para quando quem
       autoriza nao e quem digita — sessao assistida, execucao remota. O texto
       vai para o JSON de resultado, entao a autorizacao fica no registro junto
       do numero que ela produziu.

    Sem tty **e** sem `--autorizado-por`, RECUSA — nao cai para "sim". A recusa e
    o comportamento importante: este script tem de ser seguro de rodar de dentro
    de outro script ou de um agendador, e nenhum desses lugares pode autorizar
    gasto por conta propria.

    Por que a segunda forma existe, escrito aqui para nao virar folclore: a
    primeira versao tinha so o terminal, e na primeira autorizacao real (Igor,
    2026-08-12, *"pode seguir"*) o gasto estava aprovado e a execucao impossivel
    — quem tinha a aprovacao nao tinha o tty. Afrouxar a trava em silencio seria
    a familia de defeito que este projeto persegue; dar a ela um caminho
    **auditavel** mantem a propriedade que interessa: nada roda sem uma
    afirmacao humana explicita, e agora ela fica gravada.
    """
    print(plano)
    valor = "desconhecido (modelo sem preco na tabela)" if total_estimado is None \
        else f"US$ {total_estimado:.2f}"
    print(f"\n  CUSTO ESTIMADO TOTAL: {valor}  (estimativa grosseira)")
    print("  Isto vai chamar a API PAGA do provedor configurado.")
    print("  ATENCAO: o experimento NAO cria revisao no banco, entao este gasto")
    print("  NAO entra na soma do teto mensal (OPS-1). O painel de custos vai")
    print("  subestimar o mes neste valor.\n")

    if autorizado_por:
        print(f"  AUTORIZADO POR: {autorizado_por}")
        print("  (registrado no JSON de resultado)")
        return

    if not sys.stdin.isatty():
        raise SystemExit(
            "RECUSADO: nao ha terminal interativo para confirmar o gasto, e "
            "--autorizado-por nao foi informado.\n"
            "Rode este comando num terminal e digite a confirmacao, ou passe "
            "--autorizado-por com quem autorizou e quando. Sem --executar, o "
            "script roda em simulacao e nao gasta nada."
        )
    resposta = input(f"  Digite {PALAVRA_DE_CONFIRMACAO} para executar: ").strip()
    if resposta != PALAVRA_DE_CONFIRMACAO:
        raise SystemExit("Cancelado — nada foi chamado.")


def _ordem_chave(chave: str):
    """Ordena `v1|100` por (prompt, lote), tolerando chave sem prompt."""
    if "|" in chave:
        versao, tamanho = chave.split("|", 1)
        return (versao, int(tamanho))
    return ("", int(chave))


def _tabela(resultados: dict) -> None:
    print("\n" + "=" * 78)
    print("RESULTADO POR TAMANHO DE LOTE")
    print("=" * 78)
    cab = (f"\n  {'lote':>5} {'lotes':>6} {'apont':>6} {'recall':>8} {'perdidos':>9} "
           f"{'entrada':>9} {'saida':>8} {'custo':>9} {'latencia':>9} {'perdidos':>9}")
    print(cab)
    print(f"  {'':>5} {'':>6} {'':>6} {'medio':>8} {'medio':>9} "
          f"{'tokens':>9} {'tokens':>8} {'US$':>9} {'s':>9} {'lotes':>9}")
    for tamanho in sorted(resultados["por_tamanho"], key=_ordem_chave):
        d = resultados["por_tamanho"][tamanho]
        if not d["execucoes"]:
            print(f"  {tamanho:>5}   — nenhuma execucao concluida (ver falhas)")
            continue
        v, e0 = d["variabilidade"], d["execucoes"][0]
        r = v["recall_medio"]
        custo = statistics.fmean(
            [x["custo_usd"] for x in d["execucoes"] if x["custo_usd"] is not None]
        ) if any(x["custo_usd"] is not None for x in d["execucoes"]) else None
        lat = statistics.fmean([x["latencia_s"] for x in d["execucoes"]])
        print(f"  {tamanho:>5} {e0['lotes_esperados']:>6} "
              f"{v['apontamentos_medio']:>6.1f} "
              f"{(f'{100*r:.1f}%' if r is not None else '-'):>8} "
              f"{statistics.fmean([len(x['avaliacao']['perdidos']) for x in d['execucoes']]):>9.1f} "
              f"{statistics.fmean([x['tokens_entrada'] for x in d['execucoes']]):>9.0f} "
              f"{statistics.fmean([x['tokens_saida'] for x in d['execucoes']]):>8.0f} "
              f"{(f'{custo:.4f}' if custo is not None else '-'):>9} "
              f"{lat:>9.1f} "
              f"{sum(x['lotes_perdidos'] for x in d['execucoes']):>9}")

    print("\n  variabilidade entre execucoes do MESMO tamanho:")
    for tamanho in sorted(resultados["por_tamanho"], key=_ordem_chave):
        v = resultados["por_tamanho"][tamanho]["variabilidade"]
        if not v:
            print(f"    lote {tamanho:>3}: sem execucao concluida")
            continue
        if v["execucoes"] < 2:
            print(f"    lote {tamanho:>3}: 1 execucao — variabilidade nao medida")
            continue
        j = v["jaccard_dos_perdidos"]
        print(f"    lote {tamanho:>3}: recall {100*v['recall_min']:.1f}%–"
              f"{100*v['recall_max']:.1f}% (desvio {100*v['recall_desvio']:.1f} pp), "
              f"Jaccard dos perdidos {100*j:.0f}%" if j is not None else "")

    print("\n  Precisao item a item NAO sai daqui: exige julgamento humano de cada")
    print("  apontamento. O piso ('quantos o gabarito reconhece') esta no JSON, e")
    print("  os apontamentos brutos foram gravados para julgamento.")
    print("\n  PADRAO NAO ALTERADO: IA_TAMANHO_LOTE do sistema segue como estava.")
    print("=" * 78)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.experimento_lote",
        description="Mede o impacto do tamanho do lote na qualidade da revisao.",
    )
    p.add_argument("--revisao", type=int, default=REVISAO_REFERENCIA,
                   help="revisao de referencia (pacote, regras e modelo)")
    p.add_argument("--tamanhos", default=",".join(str(t) for t in TAMANHOS_PADRAO))
    p.add_argument("--repeticoes", type=int, default=2,
                   help="execucoes por configuracao (>=2 mede variabilidade)")
    p.add_argument("--prompts", default=None,
                   help="versoes do system prompt a comparar, ex.: v1,v2. "
                        "Omitido, usa a configuracao vigente (IA_PROMPT_VERSAO)")
    p.add_argument("--executar", action="store_true",
                   help="CHAMA A API PAGA (pede confirmacao no terminal)")
    p.add_argument("--autorizado-por", dest="autorizado_por", default=None,
                   help="quem autorizou o gasto, quando e com que frase — vai "
                        "para o JSON de resultado. Substitui a confirmacao "
                        "digitada quando nao ha terminal interativo.")
    p.add_argument("--saida", default=SAIDA_PADRAO)
    args = p.parse_args(argv)

    tamanhos = [int(t) for t in args.tamanhos.split(",") if t.strip()]

    # As versoes sao normalizadas AQUI, antes de qualquer preparo: `v3` tem de
    # parar na linha de comando, e nao depois de extrair o pacote — muito menos
    # no meio de uma rodada paga.
    if args.prompts:
        from app.services import prompts as svc_prompts
        prompts = tuple(svc_prompts.normalizar(v)
                        for v in args.prompts.split(",") if v.strip())
    else:
        prompts = (None,)

    from scripts.regressao_linguistica import carregar, validar

    gabarito = carregar()
    problemas = validar(gabarito)
    if problemas:
        raise SystemExit("Gabarito invalido; nada foi medido: " + "; ".join(problemas[:3]))

    material = preparar(args.revisao)

    plano = [
        "=" * 78,
        "EXPERIMENTO — TAMANHO DO LOTE",
        "=" * 78,
        f"\n  pacote .............. #{material['revisao_referencia']} {material['pacote']}",
        f"  fragmentos .......... {material['fragmentos']} -> "
        f"{material['apos_filtros']} apos filtros -> "
        f"{material['representantes']} representantes",
        f"  prompt v1 ........... sha256 {material['prompt_sha256'][:24]} "
        f"({material['prompt_chars']} chars)",
        f"  provedor/modelo ..... {material['provedor']}/{material['modelo']}",
        f"  tamanhos ............ {tamanhos}",
        f"  prompts ............. {[v or '(configurado)' for v in prompts]}",
        f"  repeticoes .......... {args.repeticoes} por configuracao",
        f"  gabarito ............ {len(gabarito['casos'])} casos, "
        f"{len(gabarito['negativos'])} negativos",
    ]
    for t in tamanhos:
        lotes = max(1, -(-material["representantes"] // t))
        est = estimar_custo(material, t, args.repeticoes)
        plano.append(f"    lote {t:>3}: {lotes:>3} chamada(s) x {args.repeticoes} = "
                     f"{lotes * args.repeticoes:>3} chamadas, "
                     f"~US$ {est:.2f}" if est is not None else "")
    texto_plano = "\n".join(plano)

    total = sum((estimar_custo(material, t, args.repeticoes) or 0) for t in tamanhos)
    if args.executar:
        _confirmar(total, texto_plano, args.autorizado_por)
        fabrica = None
    else:
        print(texto_plano)
        print("\n  MODO SIMULACAO (dublê de IA, custo ZERO). Para valer, "
              "use --executar.")
        fabrica = None   # definido por execucao, com semente

    resultados = {
        "quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "modo": "pago" if args.executar else "simulacao",
        "autorizado_por": args.autorizado_por if args.executar else None,
        "material": {k: v for k, v in material.items() if not k.startswith("_")},
        "tamanhos": tamanhos,
        "repeticoes": args.repeticoes,
        "por_tamanho": {},
    }

    os.makedirs(args.saida, exist_ok=True)
    marca = resultados["quando"].replace(":", "").replace("-", "")
    caminho = os.path.join(args.saida, f"lote-{resultados['modo']}-{marca}.json")

    def gravar():
        # Gravacao INCREMENTAL, depois de cada execucao. A primeira versao
        # gravava so no fim, e a primeira execucao paga real mostrou o preco
        # disso: a conta estava sem credito, o script morreu no lote 20 e nada
        # ficou. Se o credito tivesse acabado no MEIO, os tamanhos ja medidos —
        # ja pagos — teriam ido embora junto. E a familia do USO-11, em que um
        # 503 transitorio descartava seis lotes visuais que ja haviam sido
        # cobrados.
        with open(caminho, "w", encoding="utf-8") as fh:
            json.dump(resultados, fh, ensure_ascii=False, indent=1, default=str)

    rodar_experimento(resultados, material, gabarito, tamanhos, args.repeticoes,
                      pago=args.executar, ao_gravar=gravar, prompts=prompts)

    medidos = [t for t, d in resultados["por_tamanho"].items() if d["execucoes"]]
    _tabela(resultados)
    falhas = resultados.get("falhas") or []
    if not medidos:
        print(f"\n  resultado bruto: {caminho}")
        raise SystemExit(
            "NENHUM tamanho foi medido — nao ha o que comparar.\n"
            + "\n".join(f"  - {m}" for m in falhas[:3])
            + "\nNada foi concluido: o numero que sairia daqui seria invencao."
        )

    if falhas:
        print(f"\n  {len(falhas)} execucao(oes) FALHARAM e estao declaradas no JSON:")
        for m in falhas[:6]:
            print(f"    - {m}")
        print("  Comparar tamanhos com numero de execucoes diferente e desigual —")
        print("  reponha as que faltam antes de escolher um valor.")
    print(f"\n  resultado bruto (com os apontamentos): {caminho}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
