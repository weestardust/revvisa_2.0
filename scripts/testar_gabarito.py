"""
scripts/testar_gabarito.py
==========================

Verifica o arnes de medicao do gabarito (`scripts/gabarito.py`) a custo zero:
sem banco, sem IA, sem rede. Planilha de verdade escrita e lida de volta numa
pasta temporaria.

    python -m scripts.testar_gabarito

O que ele trava, e por que cada coisa
-------------------------------------
1. **Celula em branco nao vale "nao ha erro".** E o mesmo defeito do parecer
   andragogico (criterio nao respondido virando "Atende") e da revisao que
   terminava "Concluido Parcial" com zero apontamentos: ausencia de resposta lida
   como resposta favoravel. Aqui o efeito seria pior que cosmetico — branco
   contado como "sem erro" tira a linha do denominador do recall, e o recall SOBE
   exatamente por causa do que ninguem leu.

2. **A ida e a volta da planilha.** O comparador acha as colunas pelo NOME. Se o
   gerador renomear uma coluna, nada explode: o comparador simplesmente nao acha o
   julgamento e imprime "precisao nao medida", que se le como "ainda nao fizemos"
   em vez de "o arnes quebrou". Por isso o teste escreve o arquivo com o gerador
   real e o le com o leitor real.

3. **A chave que colapsou ocorrencias em 2026-08-02.** Num DOCX, `arquivo` e
   `elemento` sao constantes; a chave precisa ser a ancora, senao 30 ocorrencias
   distintas viram uma so — foi o defeito USO-3, e o E2E so o pegou depois de
   ganhar um fixture de DOCX. O mesmo risco existe aqui, e por isso o caso do
   DOCX e explicito.

4. **Recall indefinido nao e recall zero.** Sem trecho marcado com erro, a divisao
   nao existe. Devolver 0,0 diria "o sistema nao achou nada", que e uma afirmacao
   sobre o sistema, quando o fato e uma afirmacao sobre o gabarito.
"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.planilha import limpar_para_xlsx   # noqa: E402
from scripts.gabarito import (            # noqa: E402
    COL_E_REAL,
    COL_TEM_ERRO,
    calcular_metricas,
    chave_de_trecho,
    gerar_planilha_achados,
    gerar_planilha_trechos,
    interpretar_marca,
    _ler_marcado,
)

VERDE = "  [ok]"
VERMELHO = "  [FALHA]"

_total = 0
_falhas: list[str] = []


def checar(descricao: str, condicao: bool) -> None:
    global _total
    _total += 1
    if condicao:
        print(f"{VERDE} {descricao}")
    else:
        print(f"{VERMELHO} {descricao}")
        _falhas.append(descricao)


# --------------------------------------------------------------------------
# Dubles: o minimo que as duas planilhas leem dos objetos do banco.
# --------------------------------------------------------------------------
class RevisaoFalsa:
    id = 99
    nome_arquivo_original = "curso-de-teste.docx"
    data_criacao = "2026-08-03 10:00:00"
    caminho_arquivo_temp = "/nao/existe.docx"


class ApontamentoFalso:
    def __init__(self, arquivo, ancora, trecho, tela="1.1 Abertura"):
        self.arquivo = arquivo
        self.ancora = ancora
        self.trecho_original = trecho
        self.sugestao = "sugestao"
        self.justificativa = "justificativa"
        self.categoria = "Ortografia"
        self.severidade = "Media"
        self.escopo = "Texto"
        self.status = "Pendente"
        self.tela_estimada = tela
        self.tela_rotulo = tela


def bloco(titulo: str) -> None:
    print(f"\n--- {titulo} ---")


# --------------------------------------------------------------------------
# 1. Marcacao S/N
# --------------------------------------------------------------------------
bloco("1. Interpretacao da marca do especialista")

for entrada, esperado in (
    ("S", True), ("s", True), ("sim", True), ("SIM", True), ("1", True),
    ("N", False), ("n", False), ("nao", False), ("não", False), ("0", False),
):
    checar(f"{entrada!r} -> {esperado}", interpretar_marca(entrada) is esperado)

checar("celula vazia -> None (nao respondido, NUNCA 'sem erro')",
       interpretar_marca("") is None)
checar("celula None -> None", interpretar_marca(None) is None)
checar("so espacos -> None", interpretar_marca("   ") is None)
checar("texto fora do vocabulario ('talvez') -> None, nao False",
       interpretar_marca("talvez") is None)

# --------------------------------------------------------------------------
# 2. Chave de casamento
# --------------------------------------------------------------------------
bloco("2. Chave que liga trecho e apontamento")

checar("com ancora, a chave usa a ancora",
       chave_de_trecho("a.html", '{"ini":1}', "texto").startswith("a:"))
checar("sem ancora, cai para arquivo + texto normalizado",
       chave_de_trecho("a.html", None, "texto").startswith("t:"))

# O defeito USO-3: num DOCX arquivo e elemento sao constantes.
k1 = chave_de_trecho("word/document.xml", '{"ini":10,"fim":20}', "Titulo")
k2 = chave_de_trecho("word/document.xml", '{"ini":90,"fim":99}', "Titulo")
checar("DOCX: duas ocorrencias do MESMO texto no MESMO arquivo nao colidem "
       "(defeito USO-3 de 2026-08-02)", k1 != k2)

checar("mesma ancora e mesmo arquivo -> mesma chave",
       chave_de_trecho("a.html", '{"ini":1}', "x")
       == chave_de_trecho("a.html", '{"ini":1}', "y"))
checar("sem ancora: espaco a mais no texto nao muda a chave",
       chave_de_trecho("a.html", None, "Bom  dia")
       == chave_de_trecho("a.html", None, "bom dia"))
checar("sem ancora: arquivos diferentes -> chaves diferentes",
       chave_de_trecho("a.html", None, "x") != chave_de_trecho("b.html", None, "x"))

# --------------------------------------------------------------------------
# 3. Aritmetica de recall e precisao
# --------------------------------------------------------------------------
bloco("3. Recall e precisao")

trechos = [
    {"chave": "k1", "tem_erro": True,  "rotulo": "tela 1 | erro achado"},
    {"chave": "k2", "tem_erro": True,  "rotulo": "tela 2 | erro perdido"},
    {"chave": "k3", "tem_erro": False, "rotulo": "tela 3 | limpo"},
    {"chave": "k4", "tem_erro": None,  "rotulo": "tela 4 | nao lido"},
]
apont = [
    {"chave": "k1", "e_real": True},
    {"chave": "k3", "e_real": False},   # falso positivo sobre trecho limpo
]
m = calcular_metricas(trechos, apont)

checar("recall = 1 de 2 marcados com erro = 50%", abs(m["recall"] - 0.5) < 1e-9)
checar("o trecho nao lido NAO entra em 'respondidos'", m["trechos_respondidos"] == 3)
checar("o trecho nao lido NAO conta como 'sem erro'", m["trechos_com_erro"] == 2)
checar("o erro perdido aparece na lista de perdidos",
       m["perdidos"] == ["tela 2 | erro perdido"])
checar("precisao = 1 real de 2 julgados = 50%", abs(m["precisao"] - 0.5) < 1e-9)
checar("apontamento sobre trecho marcado SEM erro e contado",
       m["sobre_trecho_limpo"] == 1)

m_vazio = calcular_metricas(
    [{"chave": "k1", "tem_erro": False, "rotulo": "x"}], [{"chave": "k9", "e_real": None}]
)
checar("sem nenhum erro marcado, recall e None — nao 0,0", m_vazio["recall"] is None)
checar("sem julgamento, precisao e None — nao 0,0", m_vazio["precisao"] is None)

m_branco = calcular_metricas(
    [{"chave": "k1", "tem_erro": None, "rotulo": "x"},
     {"chave": "k2", "tem_erro": True, "rotulo": "y"}],
    [{"chave": "k2", "e_real": None}],
)
checar("planilha quase toda em branco: recall usa so o que foi respondido",
       m_branco["trechos_com_erro"] == 1 and m_branco["recall"] == 1.0)
checar("...e o total continua declarando as linhas em branco",
       m_branco["trechos_total"] == 2 and m_branco["trechos_respondidos"] == 1)

# --------------------------------------------------------------------------
# 4. Texto de cliente que o formato XLSX proibe
# --------------------------------------------------------------------------
bloco("4. Caractere de controle no texto do cliente")

checar("tab vertical (\\x0b) e removido", limpar_para_xlsx("a\x0bb") == "ab")
checar("form feed (\\x0c) e removido", limpar_para_xlsx("a\x0cb") == "ab")
checar("nulo (\\x00) e removido", limpar_para_xlsx("a\x00b") == "ab")
checar("DEL (\\x7f) e removido", limpar_para_xlsx("a\x7fb") == "ab")
checar("nova linha e PRESERVADA (trecho de duas linhas continua com duas)",
       limpar_para_xlsx("a\nb") == "a\nb")
checar("tab e retorno sao PRESERVADOS", limpar_para_xlsx("a\tb\rc") == "a\tb\rc")
checar("acento e emoji passam intactos", limpar_para_xlsx("ação 🙂") == "ação 🙂")
checar("nao-texto passa intacto (numero nao vira string)",
       limpar_para_xlsx(7) == 7 and limpar_para_xlsx(None) is None)

# A prova de que isso importa: sem a limpeza, o openpyxl RECUSA a celula.
from openpyxl import Workbook as _WB   # noqa: E402
_ws = _WB().active
try:
    _ws.append(["texto\x0bproibido"])
    checar("openpyxl recusa caractere de controle (por isso a limpeza existe)", False)
except Exception:
    checar("openpyxl recusa caractere de controle (por isso a limpeza existe)", True)
_ws.append([limpar_para_xlsx("texto\x0bproibido")])
checar("depois de limpo, a mesma celula entra sem erro", True)

# --------------------------------------------------------------------------
# 5. Ida e volta da planilha (o gerador e o leitor concordam?)
# --------------------------------------------------------------------------
bloco("5. Ida e volta pela planilha real")

pasta = tempfile.mkdtemp(prefix="testar_gabarito_")
try:
    frags = [
        # O primeiro traz um \x0b de proposito: e o caractere que faria a geracao
        # da planilha morrer no meio se a limpeza nao existisse.
        {"arquivo": "word/document.xml", "texto": "Primeiro\x0b texto",
         "elemento": "traducao", "tela": "1.1 Abertura", "ancora": '{"ini":1,"fim":9}'},
        {"arquivo": "word/document.xml", "texto": "Segundo texto",
         "elemento": "traducao", "tela": "1.2 Missao", "ancora": '{"ini":20,"fim":33}'},
        {"arquivo": "word/document.xml", "texto": "Terceiro sem ancora",
         "elemento": "traducao", "tela": "1.3 Fim", "ancora": None},
    ]
    p_trechos = os.path.join(pasta, "t.xlsx")
    n = gerar_planilha_trechos(frags, RevisaoFalsa(), "docx", p_trechos)
    checar("planilha de trechos escrita com uma linha por fragmento", n == 3)
    checar("arquivo existe em disco", os.path.exists(p_trechos))

    lidos = _ler_marcado(p_trechos, "Trechos", COL_TEM_ERRO)
    checar("o leitor encontra as 3 linhas pelo nome das colunas", len(lidos) == 3)
    checar("recem-gerada, toda marca vem None (ninguem preencheu ainda)",
           all(linha["marca"] is None for linha in lidos))
    checar("a chave sobrevive a ida e volta",
           lidos[0]["chave"] == chave_de_trecho(
               frags[0]["arquivo"], frags[0]["ancora"], frags[0]["texto"]))
    checar("o rotulo do perdido carrega tela e texto, para ser acionavel",
           "1.1 Abertura" in lidos[0]["rotulo"]
           and "Primeiro texto" in lidos[0]["rotulo"])

    # Preenche como o especialista faria e conferi o ciclo inteiro.
    from openpyxl import load_workbook
    wb = load_workbook(p_trechos)
    ws = wb["Trechos"]
    cab = [str(c.value) for c in ws[1]]
    col = cab.index(COL_TEM_ERRO) + 1
    ws.cell(row=2, column=col, value="S")
    ws.cell(row=3, column=col, value="N")
    # linha 4 fica em branco de proposito
    wb.save(p_trechos)

    lidos = _ler_marcado(p_trechos, "Trechos", COL_TEM_ERRO)
    marcas = [linha["marca"] for linha in lidos]
    checar("marcacao S/N/branco volta como True/False/None", marcas == [True, False, None])

    apontamentos = [
        ApontamentoFalso("word/document.xml", '{"ini":1,"fim":9}', "Primeiro texto"),
    ]
    p_achados = os.path.join(pasta, "a.xlsx")
    n = gerar_planilha_achados(apontamentos, RevisaoFalsa(), p_achados)
    checar("planilha de achados escrita com uma linha por apontamento", n == 1)

    lidos_a = _ler_marcado(p_achados, "Achados", COL_E_REAL)
    checar("o leitor de achados acha a coluna de julgamento", len(lidos_a) == 1)
    checar("a chave do achado bate com a chave do trecho correspondente",
           lidos_a[0]["chave"] == lidos[0]["chave"])

    # O ciclo completo: planilha preenchida -> metrica.
    trechos_finais = [
        {"chave": t["chave"], "tem_erro": t["marca"], "rotulo": t["rotulo"]}
        for t in lidos
    ]
    apont_finais = [{"chave": lidos_a[0]["chave"], "e_real": True}]
    m_ciclo = calcular_metricas(trechos_finais, apont_finais)
    checar("ciclo completo: recall 100% (o unico erro marcado foi apontado)",
           m_ciclo["recall"] == 1.0)
    checar("ciclo completo: precisao 100% (o unico apontamento e real)",
           m_ciclo["precisao"] == 1.0)

    # A aba de instrucoes precisa existir: sem ela a planilha chega sem contexto.
    wb = load_workbook(p_trechos)
    checar("a planilha traz a aba 'Como preencher'", "Como preencher" in wb.sheetnames)
    texto_instr = "\n".join(
        str(c.value) for row in wb["Como preencher"].iter_rows() for c in row if c.value
    )
    checar("as instrucoes dizem que branco sai da conta",
           "nao respondido" in texto_instr.lower() or "branco" in texto_instr.lower())
    checar("as instrucoes explicam por que a planilha esconde os achados",
           "concordancia" in texto_instr.lower())

    # Planilha adulterada: coluna renomeada deve FALAR, nao passar batido.
    wb = load_workbook(p_trechos)
    wb["Trechos"].cell(row=1, column=col, value="tem erro?")
    p_quebrado = os.path.join(pasta, "quebrado.xlsx")
    wb.save(p_quebrado)
    try:
        _ler_marcado(p_quebrado, "Trechos", COL_TEM_ERRO)
        checar("coluna renomeada falha alto em vez de devolver vazio", False)
    except SystemExit as e:
        checar("coluna renomeada falha alto em vez de devolver vazio",
               COL_TEM_ERRO in str(e))

    try:
        _ler_marcado(p_trechos, "AbaQueNaoExiste", COL_TEM_ERRO)
        checar("aba inexistente falha alto e lista as abas presentes", False)
    except SystemExit as e:
        checar("aba inexistente falha alto e lista as abas presentes",
               "Trechos" in str(e))
finally:
    shutil.rmtree(pasta, ignore_errors=True)

# --------------------------------------------------------------------------
print("\n" + "=" * 70)
if _falhas:
    print(f"  {len(_falhas)} de {_total} verificacoes FALHARAM:")
    for f in _falhas:
        print(f"    - {f}")
    print("=" * 70)
    raise SystemExit(1)
print(f"  {_total} verificacoes, todas OK.")
print("=" * 70)
