"""
scripts/gabarito.py
===================

O arnes de medicao do P2.7 — recall e precisao da revisao, com custo zero de IA.

    python -m scripts.gabarito trechos  --revisao 40 [--amostra 150] [--semente 1]
    python -m scripts.gabarito achados  --revisao 40
    python -m scripts.gabarito comparar --revisao 40 --trechos arq.xlsx [--achados arq.xlsx]

Por que existe
--------------
O gabarito e "a acao mais importante do projeto e a que nao depende de codigo"
(relatorio executivo, secao 6.2) e a mais antiga em aberto: pedida em 2026-07-26,
ainda nao feita em 2026-08-03. O motivo nao e desleixo — e o tamanho do enunciado.
"Construir o gabarito de 5 pacotes" pede que um especialista leia cinco cursos e
escreva, do zero, a lista de todos os erros verdadeiros. E trabalho de dias, sem
resultado parcial, e por isso nunca comeca.

Este modulo troca o enunciado: em vez de *escrever uma lista*, o especialista
*preenche uma coluna*. O sistema entrega a planilha com os trechos que ele mesmo
extraiu, o especialista marca S/N em cada um, e o comparador calcula recall e
precisao. Um pacote medido nesta semana vale mais que cinco pacotes perfeitos no
mes que vem.

As duas metricas, e por que sao dois arquivos
---------------------------------------------
- **recall** — dos erros que existem, quantos o sistema achou? Sai do arquivo de
  TRECHOS: todos os fragmentos extraidos, **sem mostrar nenhum apontamento**.
- **precisao** — do que o sistema apontou, quanto e erro de verdade? Sai do
  arquivo de ACHADOS: um por apontamento, com sugestao e justificativa.

Sao dois comandos e dois arquivos de proposito, e a razao esta na secao 6.2 do
relatorio: *"entregar os pacotes ao sistema sem o gabarito, gerar a analise
automatica, e so entao comparar"*. Se as duas abas viessem no mesmo arquivo, quem
marca os trechos leria os achados na aba vizinha e o recall sairia contaminado —
mediria concordancia com a IA, nao deteccao independente.

Por que a triagem que JA existe nao serve de gabarito (medido em 2026-08-03)
---------------------------------------------------------------------------
A tentacao obvia: a tela ja tem Aceitar/Rejeitar por apontamento, entao a
precisao estaria medida de graca no banco. **Nao esta, e o numero seria uma
mentira confortavel.** Medicao no banco real:

    303 Aceito · 1 Rejeitado · 613 Pendente   ->  "precisao" aparente de 99,7%

E a revisao #33 tem **210 apontamentos aceitos e 4 registros de auditoria de
triagem**. Ou seja: as 210 aceitacoes sairam de ~4 cliques no botao de acao em
massa, nao de 210 julgamentos. No total do banco sao 53 registros de auditoria
para 304 mudancas de status.

Uma "precisao de 99,7%" num relatorio de diretoria seria o artefato de um botao.
Dai a coluna propria no arquivo de achados: julgamento explicito, um por linha,
separado da decisao de triagem — que responde outra pergunta ("vou corrigir
isto?"), nao a mesma.

**Consequencia para o FEAT-12 do backlog** (taxa de aceite por regra, para achar
"regra ruim"): ele esta montado sobre a mesma premissa e herda o mesmo furo.
Enquanto existir acao em massa e a rejeicao for 1 em 917, taxa de aceite nao mede
qualidade de regra. Fica registrado aqui porque e o mesmo dado.

O que este arnes NAO mede
-------------------------
- **Diagnostico.** A unidade de casamento e o *trecho*: apontamento no trecho
  certo pelo motivo errado conta como acerto. Medir concordancia de diagnostico
  exigiria o especialista descrever o erro e alguem julgar equivalencia — e a
  coluna "qual erro" existe para isso ser possivel DEPOIS, a mao.
- **O que nao foi extraido.** Erro em imagem, em audio, ou em texto que o
  extrator nao ve, nao aparece na planilha e por isso nao entra no denominador do
  recall. O numero e "recall sobre o texto extraido", nunca "recall sobre o
  curso", e o comparador imprime essa frase junto do numero para ninguem
  arredondar a leitura.
"""

import argparse
import os
import random
import shutil
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import Workbook, load_workbook          # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter          # noqa: E402
from sqlalchemy import select                          # noqa: E402

from app.db.database import SessionLocal               # noqa: E402
from app.db.models import Apontamento, RevisaoSCORM    # noqa: E402
from app.services.planilha import limpar_para_xlsx     # noqa: E402

# Cabecalho das colunas que o especialista preenche. Sao os NOMES que o
# comparador procura de volta: mudar aqui exige mudar a leitura, e por isso
# ficam numa constante so.
COL_TEM_ERRO = "ha erro? (S/N)"
COL_QUAL_ERRO = "qual erro (livre)"
COL_GRAVIDADE = "gravidade (alta/media/baixa)"
COL_E_REAL = "e erro real? (S/N)"
COL_COMENTARIO = "comentario (livre)"

_SIM = {"s", "sim", "y", "yes", "1", "true", "v", "verdadeiro"}
_NAO = {"n", "nao", "não", "no", "0", "false", "f", "falso"}

# Leitura humana medida por amostragem informal: ~4 s por trecho curto de curso.
# Serve so para o aviso de esforco — numero grosseiro, e declarado como tal.
_SEGUNDOS_POR_TRECHO = 4


# ---------------------------------------------------------------------------
# Marcacao S/N do especialista
# ---------------------------------------------------------------------------
def interpretar_marca(valor) -> bool | None:
    """
    "S"/"N" do especialista -> True/False; qualquer outra coisa -> None.

    None significa **nao respondido**, e nunca "nao". A distincao e a mesma do
    parecer andragogico (criterio nao avaliado nunca vira "Atende"): tratar
    celula vazia como "nao ha erro" inflaria o recall em silencio, porque o
    denominador cairia junto com a linha que ninguem leu.
    """
    if valor is None:
        return None
    texto = str(valor).strip().lower()
    if not texto:
        return None
    if texto in _SIM:
        return True
    if texto in _NAO:
        return False
    return None


# ---------------------------------------------------------------------------
# Casamento entre trecho marcado e apontamento do sistema
# ---------------------------------------------------------------------------
def _normalizar(texto: str) -> str:
    """Mesma normalizacao do worker: espaco colapsado, minusculas."""
    return " ".join((texto or "").split()).lower()


def chave_de_trecho(arquivo: str, ancora: str | None, texto: str) -> str:
    """
    Identidade de "um lugar no material", para cruzar trecho com apontamento.

    A ancora e a chave preferida porque e, por construcao, o endereco exato do
    texto dentro do arquivo — foi a licao do USO-3 de 2026-08-02, quando a chave
    `(arquivo, elemento)` colapsou 30 ocorrencias de um DOCX em uma, porque num
    DOCX os dois campos sao constantes.

    Quando a ancora falta (a IA aponta trecho que nao foi possivel localizar, e
    `ancora` fica nula), cai para `(arquivo, texto normalizado)`. E mais fraca —
    duas ocorrencias identicas no mesmo arquivo colidem —, mas o alternativo
    seria descartar do denominador exatamente os apontamentos mais problematicos.

    O separador e `::` e nao `\\x00` por um motivo achado no teste de ida e volta:
    caractere de controle **nao entra em celula de XLSX** — o openpyxl levanta
    excecao. A chave viaja na planilha, entao tem de ser texto imprimivel. Foi essa
    falha que levou a perguntar se o texto do CLIENTE tambem estava sem filtro no
    exportador de relatorio; estava, e virou `app/services/planilha.py`.
    """
    if ancora:
        return f"a:{arquivo}::{ancora}"
    return f"t:{arquivo}::{_normalizar(texto)}"


def calcular_metricas(
    trechos_marcados: list[dict], apontamentos: list[dict]
) -> dict:
    """
    Recall e precisao a partir das listas ja lidas. Sem banco, sem arquivo.

    Separada da leitura de planilha de proposito: e a parte com aritmetica, e e
    a que o `testar_gabarito.py` exercita sem tocar em disco.

    `trechos_marcados`: dicts com `chave`, `tem_erro` (True/False/None).
    `apontamentos`:     dicts com `chave`, `e_real` (True/False/None).
    """
    respondidos = [t for t in trechos_marcados if t["tem_erro"] is not None]
    com_erro = [t for t in respondidos if t["tem_erro"] is True]

    chaves_apontadas = {a["chave"] for a in apontamentos}
    achados_de_verdade = [t for t in com_erro if t["chave"] in chaves_apontadas]
    perdidos = [t for t in com_erro if t["chave"] not in chaves_apontadas]

    # Precisao so existe se alguem julgou os achados: sem julgamento, `None` —
    # nunca 0, que seria lido como "o sistema errou tudo".
    julgados = [a for a in apontamentos if a["e_real"] is not None]
    reais = [a for a in julgados if a["e_real"] is True]

    # Falso alarme sobre trecho que o especialista marcou como SEM erro. So conta
    # onde ele respondeu: trecho nao lido nao acusa ninguem.
    sem_erro = {t["chave"] for t in respondidos if t["tem_erro"] is False}
    sobre_trecho_limpo = [a for a in apontamentos if a["chave"] in sem_erro]

    return {
        "trechos_total": len(trechos_marcados),
        "trechos_respondidos": len(respondidos),
        "trechos_com_erro": len(com_erro),
        "recall": (len(achados_de_verdade) / len(com_erro)) if com_erro else None,
        "achados_de_verdade": len(achados_de_verdade),
        "perdidos": [t.get("rotulo", t["chave"]) for t in perdidos],
        "apontamentos_total": len(apontamentos),
        "apontamentos_julgados": len(julgados),
        "precisao": (len(reais) / len(julgados)) if julgados else None,
        "sobre_trecho_limpo": len(sobre_trecho_limpo),
    }


# ---------------------------------------------------------------------------
# Extracao dos trechos do pacote original (sem IA)
# ---------------------------------------------------------------------------
def extrair_trechos(revisao: RevisaoSCORM) -> tuple[list[dict], str]:
    """
    Reextrai os fragmentos do pacote guardado, com o mesmo codigo do worker.

    Reextracao e nao leitura do banco porque **os fragmentos nao sao
    persistidos** — o worker os extrai, manda a IA e descarta; o que fica no
    banco e apenas o que virou apontamento. Para medir recall precisa-se
    justamente do resto: os trechos onde o sistema NAO viu nada.

    Ressalva declarada: se o extrator mudou depois da revisao, os trechos de hoje
    podem nao ser os que a IA viu. O comando imprime a data da revisao e a
    contagem para quem le poder desconfiar.
    """
    from app.worker import tasks    # local: importar tasks sobe o Celery

    caminho = revisao.caminho_arquivo_temp
    if not caminho or not os.path.exists(caminho):
        raise SystemExit(
            f"O pacote da revisao {revisao.id} nao esta mais em disco "
            f"({caminho!r}). Sem ele nao ha o que extrair — o gabarito precisa "
            f"de uma revisao cujo arquivo ainda exista."
        )

    pasta = tempfile.mkdtemp(prefix="gabarito_")
    try:
        formato = tasks._validar_e_extrair_pacote(caminho, pasta)
        fragmentos = tasks._varrer_e_extrair(pasta, formato)
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
    return fragmentos, formato


# ---------------------------------------------------------------------------
# Planilhas
# ---------------------------------------------------------------------------
def _estilizar(ws, larguras: dict[str, int], colunas_do_humano: tuple[str, ...]) -> None:
    """Cabecalho em negrito, largura util e destaque no que o humano preenche."""
    destaque = PatternFill("solid", fgColor="FFF2CC")
    for celula in ws[1]:
        celula.font = Font(bold=True)
        celula.alignment = Alignment(vertical="center", wrap_text=True)
        if celula.value in colunas_do_humano:
            celula.fill = destaque
    for letra, largura in larguras.items():
        ws.column_dimensions[letra].width = largura
    ws.freeze_panes = "A2"


def gerar_planilha_trechos(
    fragmentos: list[dict], revisao: RevisaoSCORM, formato: str, saida: str
) -> int:
    """Planilha de RECALL: todos os trechos, **sem nenhum apontamento**."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Trechos"

    ws.append([
        "#", "tela", "arquivo", "elemento", "texto extraido",
        COL_TEM_ERRO, COL_QUAL_ERRO, COL_GRAVIDADE,
        "chave (nao editar)",
    ])
    for i, frag in enumerate(fragmentos, 1):
        # `limpar_para_xlsx` em tudo que vem do material: e texto de cliente, e
        # caractere de controle faz o openpyxl levantar excecao no meio da
        # geracao — a planilha sairia pela metade ou nao sairia.
        ws.append([limpar_para_xlsx(v) for v in (
            i,
            frag.get("tela") or "",
            frag.get("arquivo") or "",
            frag.get("elemento") or frag.get("tipo") or "",
            frag.get("texto") or "",
            "", "", "",
            chave_de_trecho(
                frag.get("arquivo") or "", frag.get("ancora"), frag.get("texto") or ""
            ),
        )])

    _estilizar(
        ws,
        {"A": 6, "B": 22, "C": 34, "D": 16, "E": 70,
         "F": 14, "G": 40, "H": 18, "I": 30},
        (COL_TEM_ERRO, COL_QUAL_ERRO, COL_GRAVIDADE),
    )
    # A chave e maquinaria: fica visivel mas fora do caminho do olho.
    ws.column_dimensions[get_column_letter(9)].hidden = True

    ws2 = wb.create_sheet("Como preencher")
    for linha in (
        ["GABARITO — parte 1 de 2: TRECHOS (mede o RECALL)"],
        [],
        [f"Revisao #{revisao.id} · {revisao.nome_arquivo_original} · formato {formato}"],
        [f"Revisao criada em: {revisao.data_criacao}"],
        [f"Planilha gerada em: {datetime.now(timezone.utc).isoformat(timespec='seconds')}"],
        [],
        ["O QUE FAZER"],
        ["1. Leia o texto de cada linha e marque S ou N na coluna destacada:"],
        [f"   {COL_TEM_ERRO} — S se AQUELE texto tem erro de lingua, estilo ou"],
        ["   conteudo que voce apontaria para o cliente. N se esta correto."],
        ["2. Se marcou S, escreva em uma linha qual e o erro. Isso permite, depois,"],
        ["   julgar a mao se o sistema achou o MESMO erro ou outro no mesmo lugar."],
        ["3. Deixe em branco o que voce nao leu. Branco = 'nao respondido', e sai"],
        ["   da conta — nunca e contado como 'sem erro'."],
        [],
        ["POR QUE ESTA PLANILHA NAO MOSTRA O QUE O SISTEMA ACHOU"],
        ["De proposito. Se voce visse os apontamentos, sua marcacao mediria"],
        ["concordancia com a IA, e nao deteccao independente — e o numero de recall"],
        ["perderia o sentido. A parte 2 (achados), essa sim, mostra o que o sistema"],
        ["apontou, e deve ser preenchida DEPOIS desta."],
        [],
        ["O QUE ESTE NUMERO NAO VAI DIZER"],
        ["Recall aqui e 'sobre o texto extraido', nao 'sobre o curso'. Erro que vive"],
        ["em imagem, audio ou em texto que o extrator nao le nao esta nesta lista e"],
        ["nao entra na conta."],
    ):
        ws2.append(linha)
    ws2.column_dimensions["A"].width = 88

    wb.save(saida)
    return len(fragmentos)


def gerar_planilha_achados(
    apontamentos: list[Apontamento], revisao: RevisaoSCORM, saida: str
) -> int:
    """Planilha de PRECISAO: um apontamento por linha, para julgamento explicito."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Achados"

    ws.append([
        "#", "tela", "arquivo", "categoria", "severidade", "escopo",
        "trecho apontado", "sugestao", "justificativa",
        COL_E_REAL, COL_COMENTARIO,
        "status na triagem (informativo)",
        "chave (nao editar)",
    ])
    for i, ap in enumerate(apontamentos, 1):
        ws.append([limpar_para_xlsx(v) for v in (
            i,
            ap.tela_rotulo if hasattr(ap, "tela_rotulo") else (ap.tela_estimada or ""),
            ap.arquivo or "",
            getattr(ap.categoria, "value", ap.categoria),
            getattr(ap.severidade, "value", ap.severidade),
            getattr(ap.escopo, "value", ap.escopo),
            ap.trecho_original or "",
            ap.sugestao or "",
            ap.justificativa or "",
            "", "",
            getattr(ap.status, "value", ap.status),
            chave_de_trecho(ap.arquivo or "", ap.ancora, ap.trecho_original or ""),
        )])

    _estilizar(
        ws,
        {"A": 6, "B": 22, "C": 30, "D": 18, "E": 12, "F": 12,
         "G": 46, "H": 46, "I": 46, "J": 14, "K": 34, "L": 20, "M": 30},
        (COL_E_REAL, COL_COMENTARIO),
    )
    ws.column_dimensions[get_column_letter(13)].hidden = True

    ws2 = wb.create_sheet("Como preencher")
    for linha in (
        ["GABARITO — parte 2 de 2: ACHADOS (mede a PRECISAO)"],
        [],
        [f"Revisao #{revisao.id} · {revisao.nome_arquivo_original}"],
        [f"Planilha gerada em: {datetime.now(timezone.utc).isoformat(timespec='seconds')}"],
        [],
        ["O QUE FAZER"],
        [f"Para cada apontamento, marque {COL_E_REAL}:"],
        ["   S — e um erro de verdade, que voce apontaria para o cliente."],
        ["   N — nao e erro: a IA se enganou, ou o 'erro' e preferencia sem base."],
        ["Branco = nao julgado, e sai da conta."],
        [],
        ["PREENCHA ESTA DEPOIS DA PARTE 1 (trechos)."],
        ["Ler os achados antes contamina a marcacao de recall."],
        [],
        ["POR QUE A COLUNA 'STATUS NA TRIAGEM' E APENAS INFORMATIVA"],
        ["Porque ela nao e julgamento por item. Medido no banco em 2026-08-03: a"],
        ["revisao #33 tem 210 apontamentos aceitos e 4 registros de auditoria de"],
        ["triagem — as aceitacoes sairam de cliques no botao de acao em massa. No"],
        ["banco inteiro: 303 aceitos, 1 rejeitado, 613 pendentes. Usar isso como"],
        ["precisao daria '99,7%', que e o retrato de um botao, nao da qualidade."],
        ["Alem disso 'aceito' responde outra pergunta: 'vou corrigir isto agora?' —"],
        ["um erro real pode ser ignorado nesta entrega, e uma sugestao inocua pode"],
        ["ser aceita por ser barata."],
    ):
        ws2.append(linha)
    ws2.column_dimensions["A"].width = 88

    wb.save(saida)
    return len(apontamentos)


# ---------------------------------------------------------------------------
# Leitura das planilhas preenchidas
# ---------------------------------------------------------------------------
def _ler_marcado(caminho: str, aba: str, coluna_marca: str) -> list[dict]:
    """Le uma planilha preenchida pelo especialista, pelo NOME das colunas."""
    wb = load_workbook(caminho, data_only=True)
    if aba not in wb.sheetnames:
        raise SystemExit(
            f"{caminho}: nao encontrei a aba {aba!r}. Abas presentes: "
            f"{', '.join(wb.sheetnames)}. Esta planilha foi gerada por este script?"
        )
    ws = wb[aba]
    cabecalho = [str(c.value).strip() if c.value else "" for c in ws[1]]

    for obrigatoria in (coluna_marca, "chave (nao editar)"):
        if obrigatoria not in cabecalho:
            raise SystemExit(
                f"{caminho}: falta a coluna {obrigatoria!r}. Nao renomeie nem apague "
                f"colunas da planilha gerada — o comparador as procura pelo nome."
            )
    i_marca = cabecalho.index(coluna_marca)
    i_chave = cabecalho.index("chave (nao editar)")
    i_texto = cabecalho.index("texto extraido") if "texto extraido" in cabecalho else None
    i_tela = cabecalho.index("tela") if "tela" in cabecalho else None

    linhas = []
    for valores in ws.iter_rows(min_row=2, values_only=True):
        if not valores or valores[i_chave] in (None, ""):
            continue
        rotulo = ""
        if i_tela is not None and valores[i_tela]:
            rotulo = f"{valores[i_tela]} | "
        if i_texto is not None and valores[i_texto]:
            rotulo += str(valores[i_texto])[:90]
        linhas.append({
            "chave": str(valores[i_chave]),
            "marca": interpretar_marca(valores[i_marca]),
            "rotulo": rotulo or str(valores[i_chave])[:90],
        })
    return linhas


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------
def _carregar_revisao(db, revisao_id: int) -> RevisaoSCORM:
    revisao = db.get(RevisaoSCORM, revisao_id)
    if revisao is None:
        raise SystemExit(f"Revisao {revisao_id} nao existe neste banco.")
    return revisao


def cmd_trechos(args) -> int:
    with SessionLocal() as db:
        revisao = _carregar_revisao(db, args.revisao)
        fragmentos, formato = extrair_trechos(revisao)

        if not fragmentos:
            raise SystemExit(
                f"Revisao {revisao.id}: a extracao nao devolveu nenhum trecho. "
                f"Sem trechos nao ha o que marcar."
            )

        total_bruto = len(fragmentos)
        if args.amostra and args.amostra < total_bruto:
            sorteador = random.Random(args.semente)
            fragmentos = sorteador.sample(fragmentos, args.amostra)
            fragmentos.sort(key=lambda f: (f.get("arquivo") or "", f.get("texto") or ""))

        saida = args.saida or f"gabarito-{revisao.id}-trechos.xlsx"
        n = gerar_planilha_trechos(fragmentos, revisao, formato, saida)

    print("=" * 70)
    print("GABARITO — PARTE 1: TRECHOS (recall)")
    print("=" * 70)
    print(f"\n  revisao ......... #{revisao.id} · {revisao.nome_arquivo_original}")
    print(f"  formato ......... {formato}")
    print(f"  trechos extraidos {total_bruto}")
    if n != total_bruto:
        print(f"  AMOSTRA ......... {n} sorteados com semente {args.semente}")
        print("\n  ATENCAO: amostra encolhe o DENOMINADOR do recall. Se ~5% dos")
        print("  trechos tiverem erro, uma amostra de 150 traz ~7 erros, e um")
        print("  recall calculado sobre 7 casos oscila muito. Prefira o pacote")
        print("  inteiro quando der; a amostra serve para comecar, nao para")
        print("  fechar numero de relatorio.")
    horas = n * _SEGUNDOS_POR_TRECHO / 3600
    print(f"\n  esforco estimado  ~{horas:.1f} h de leitura (~{_SEGUNDOS_POR_TRECHO}s por")
    print("                    trecho; estimativa grosseira, nao medida)")
    print(f"\n  arquivo ......... {saida}")
    print("\n  Esta planilha NAO mostra o que o sistema achou — de proposito.")
    print("  Preencha esta primeiro, depois rode o comando `achados`.")
    print("=" * 70)
    return 0


def cmd_achados(args) -> int:
    with SessionLocal() as db:
        revisao = _carregar_revisao(db, args.revisao)
        apontamentos = list(db.scalars(
            select(Apontamento)
            .where(Apontamento.revisao_id == revisao.id)
            .order_by(Apontamento.arquivo, Apontamento.id)
        ))
        if not apontamentos:
            raise SystemExit(
                f"Revisao {revisao.id} nao tem apontamento nenhum. Sem eles nao ha "
                f"precisao a medir (e vale perguntar por que a revisao nao achou nada)."
            )
        saida = args.saida or f"gabarito-{revisao.id}-achados.xlsx"
        n = gerar_planilha_achados(apontamentos, revisao, saida)

    print("=" * 70)
    print("GABARITO — PARTE 2: ACHADOS (precisao)")
    print("=" * 70)
    print(f"\n  revisao ..... #{revisao.id} · {revisao.nome_arquivo_original}")
    print(f"  apontamentos  {n}")
    print(f"  arquivo ..... {saida}")
    print("\n  A coluna de status da triagem vem como INFORMATIVA, nao como")
    print("  julgamento: no banco ha acao em massa (a #33 tem 210 aceitos e 4")
    print("  registros de auditoria de triagem). O julgamento e a coluna nova.")
    print("=" * 70)
    return 0


def cmd_comparar(args) -> int:
    trechos = [
        {"chave": t["chave"], "tem_erro": t["marca"], "rotulo": t["rotulo"]}
        for t in _ler_marcado(args.trechos, "Trechos", COL_TEM_ERRO)
    ]

    julgados_por_chave: dict[str, bool | None] = {}
    if args.achados:
        for a in _ler_marcado(args.achados, "Achados", COL_E_REAL):
            # Duas linhas na mesma chave: um "S" em qualquer delas basta para o
            # lugar contar como erro real.
            anterior = julgados_por_chave.get(a["chave"])
            julgados_por_chave[a["chave"]] = (
                True if (anterior is True or a["marca"] is True)
                else (a["marca"] if anterior is None else anterior)
            )

    with SessionLocal() as db:
        revisao = _carregar_revisao(db, args.revisao)
        apontamentos = [
            {
                "chave": chave_de_trecho(
                    ap.arquivo or "", ap.ancora, ap.trecho_original or ""
                ),
                "e_real": None,
            }
            for ap in db.scalars(
                select(Apontamento).where(Apontamento.revisao_id == revisao.id)
            )
        ]
    for ap in apontamentos:
        ap["e_real"] = julgados_por_chave.get(ap["chave"])

    m = calcular_metricas(trechos, apontamentos)

    print("=" * 70)
    print(f"MEDICAO DA REVISAO #{revisao.id} — {revisao.nome_arquivo_original}")
    print("=" * 70)
    print(f"\n  trechos na planilha ....... {m['trechos_total']}")
    print(f"  respondidos (S ou N) ...... {m['trechos_respondidos']}")
    print(f"  marcados COM erro ......... {m['trechos_com_erro']}")
    if m["trechos_respondidos"] < m["trechos_total"]:
        faltam = m["trechos_total"] - m["trechos_respondidos"]
        print(f"  em branco (fora da conta) . {faltam}")

    print("\n  --- RECALL (dos erros marcados, quantos o sistema achou) ---")
    if m["recall"] is None:
        print("  indefinido: nenhum trecho foi marcado com erro.")
        print("  Nao e '0% de recall' — e ausencia de gabarito para comparar.")
    else:
        print(f"  {m['achados_de_verdade']} de {m['trechos_com_erro']} "
              f"= {100 * m['recall']:.1f}%")
        print("  Leitura obrigatoria junto do numero: e recall sobre o TEXTO")
        print("  EXTRAIDO, nao sobre o curso. Erro em imagem ou em texto que o")
        print("  extrator nao le nao esta no denominador.")

    print("\n  --- PRECISAO (do que o sistema apontou, quanto e erro real) ---")
    print(f"  apontamentos no banco ..... {m['apontamentos_total']}")
    if m["precisao"] is None:
        print("  nao medida: rode `achados` e preencha a coluna de julgamento.")
        print("  (a triagem Aceito/Rejeitado NAO serve — ver a docstring)")
    else:
        print(f"  julgados .................. {m['apontamentos_julgados']}")
        print(f"  reais ..................... {100 * m['precisao']:.1f}%")
        if m["sobre_trecho_limpo"]:
            print(f"  sobre trecho marcado SEM erro: {m['sobre_trecho_limpo']} "
                  f"(candidatos a falso positivo)")

    if m["perdidos"]:
        print(f"\n  --- {len(m['perdidos'])} ERRO(S) QUE O SISTEMA NAO ACHOU ---")
        for rotulo in m["perdidos"][:25]:
            print(f"    - {rotulo}")
        if len(m["perdidos"]) > 25:
            print(f"    ... e outros {len(m['perdidos']) - 25}")
        print("\n  Esta lista e o produto mais util da medicao: e o que ajustar")
        print("  no prompt, nas regras ou no extrator.")

    print("=" * 70)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.gabarito",
        description="Recall e precisao da revisao, sem gastar IA.",
    )
    sub = p.add_subparsers(dest="comando", required=True)

    t = sub.add_parser("trechos", help="planilha para marcar erro (mede recall)")
    t.add_argument("--revisao", type=int, required=True)
    t.add_argument("--amostra", type=int, default=None,
                   help="sorteia N trechos em vez de exportar todos")
    t.add_argument("--semente", type=int, default=1,
                   help="semente do sorteio, para a amostra ser reproduzivel")
    t.add_argument("--saida", default=None)
    t.set_defaults(func=cmd_trechos)

    a = sub.add_parser("achados", help="planilha para julgar apontamentos (precisao)")
    a.add_argument("--revisao", type=int, required=True)
    a.add_argument("--saida", default=None)
    a.set_defaults(func=cmd_achados)

    c = sub.add_parser("comparar", help="calcula recall e precisao")
    c.add_argument("--revisao", type=int, required=True)
    c.add_argument("--trechos", required=True)
    c.add_argument("--achados", default=None)
    c.set_defaults(func=cmd_comparar)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
