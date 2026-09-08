"""
scripts/testar_producao.py
==========================

Testa o filtro de INSTRUCAO INTERNA DE PRODUCAO (`app/services/producao.py`) —
custo zero, sem IA, sem banco e sem rede.

    python -m scripts.testar_producao

O que este teste protege
------------------------
Este filtro e o unico do sistema que **descarta material antes de qualquer
verificacao**. Tudo o mais no projeto acrescenta apontamento; este tira texto do
caminho. A forma de falha dele, portanto, e a mais cara que existe aqui: um
padrao largo demais nao levanta erro, nao aparece na tela e nao deixa rastro —
ele simplesmente faz o curso ser revisado pela metade, com a revisao dizendo que
terminou.

Por isso o teste e desenhado ao contrario do intuitivo:

1. **Mais da metade das verificacoes confere o que NAO deve ser filtrado.**
   Mesma proporcao deliberada do `testar_ortografia`, e pelo mesmo motivo: o
   dano de um falso positivo aqui e silencioso, e o de um falso negativo e
   barulhento (uma linha de ruido a mais na triagem).

2. **A decisao sobre COLCHETE tem verificacao propria.** `[Percepcao Inicial]`
   e `[BOM]` sao 84 dos 239 apontamentos da revisao #45, e a tentacao de
   filtra-los e grande. O responsavel decidiu que nao (2026-08-06), porque
   `[Nome]` em "2. [Nome]," e personalizacao em tempo de execucao — texto que o
   aluno LE. A trava existe para que a tentacao nao volte sem uma decisao nova.

3. **O teste exige que o worker CHAME o filtro.** Nao basta o modulo funcionar:
   `progresso.tocar()` funcionava perfeitamente e ficou meses sem chamador, e
   `GET /api/v1/revisoes` existia desde o inicio sem a tela chamar. Capacidade
   sem consumidor escapa de toda assercao de unidade. Aqui a assercao decisiva
   le o fonte de `tasks.py` e de `cobertura.py`.

4. **A ultima secao imprime TUDO que cada padrao descarta**, sobre uma amostra
   fixa. Acrescentar padrao a `_PADROES` sem olhar essa lista e como se
   acrescenta o defeito que a secao 1 descreve.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import cobertura  # noqa: E402
from app.services import producao  # noqa: E402

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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


def secao(titulo: str) -> None:
    print(f"\n--- {titulo} " + "-" * max(0, 62 - len(titulo)))


# ---------------------------------------------------------------------------
# As variantes MEDIDAS no material real (revisao #45, storyboard da CAIXA).
# ---------------------------------------------------------------------------
# Nao sao exemplos inventados: sao os 30 textos distintos que o filtro
# descartou naquele arquivo, transcritos. Se um padrao for reescrito e parar de
# reconhecer qualquer um deles, este teste diz QUAL.
_CABECALHOS_REAIS = [
    "Nº Tela: 3.2 | Nível:",
    "Nº Tela: 3. 3| Nível:",       # espaco no meio do numero
    "Nº Tela: 10| Nível:",         # sem espaco antes da barra
    "Nº Tela: 09  | Nível:",       # espaco duplo
    "Nº Tela: Capa  | Nível:",     # numero que nao e numero
    "Nº Tela: xxxxx  | Nível:",    # o placeholder que ninguem preencheu
    "Nº Tela: 09.1| Nível:",
    "Nº Tela: 1  | Nível:",
]
_INSTRUCOES_REAIS = [
    "DG, usar uma foto...",
    "DG, ilustrar com imagens representativas do segmento",
    "DG, ilustrar com imagens representando uma mesa de trabalho típica da caixa.",
    "DG, aqui vamos recolher o nome do participante e incluí-lo em momentos "
    "específicos da jornada.",
    "DG, Aqui vamos listar um formulário que será parte do relatório do Scorm.",
    "DG, usar imagens dos diversos clientes em looping.",
    "DG, aqui vamos apresentar opções de avatares que aparecerão na barra de "
    "controle do curso.",
    "DG, aqui vamos recolher o cargo/função que o participante exerce.",
]

# Texto REAL de curso, tirado do mesmo arquivo. Nenhum destes pode ser
# descartado — e varios foram escolhidos por chegarem perto de um dos padroes.
_CONTEUDO_REAL = [
    "Boas vindas ao Assessment de Proficiência",
    "Selecione um personagem pra lhe representar",
    "Selecione aquela com o qual você mais se identifica atualmente",
    "Cada um desses clientes possui necessidades e desafios diferentes. Seu "
    "papel será analisar o contexto e tomar a melhores decisões para apoiá-los.",
    "Esta etapa representa como você percebe seu nível de confiança em relação "
    "à esses conhecimentos.",
    "Observe como cada Capacidade se manifestou",
    "Temas relacionados a esta dimensão",
    "Lembre-se que não existe benefício",
    "5. Orbita Tecnologia Corporativa S.A.",
    "1.Começando pelo seu nome:",
    "4.Quais certificações você possui?",
    "Diagnóstico Financeiro do Cliente",
    "Leitura e interpretação de DRE, Balanço Patrimonial e Fluxo de Caixa.",
    # Estes tres sao os que mais se aproximam dos padroes, de proposito.
    "Na tela seguinte você verá o resultado consolidado da sua avaliação.",
    "O nível de exigência aumenta a cada etapa da simulação proposta.",
    "Vamos usar uma foto do seu perfil para personalizar o certificado final.",
]


# ---------------------------------------------------------------------------
# 1. Os dois padroes reconhecem o que foram feitos para reconhecer
# ---------------------------------------------------------------------------
def teste_reconhece() -> None:
    secao("1. As variantes medidas na revisao #45")

    for t in _CABECALHOS_REAIS:
        checar(producao.e_instrucao_de_producao(t) == "cabecalho-de-tela",
               f"cabecalho de roteiro reconhecido: {t!r}",
               "sao 33 formas de escrever a mesma coisa no mesmo arquivo; a "
               "folga da regex e o que faz caber numa linha so")

    for t in _INSTRUCOES_REAIS:
        checar(producao.e_instrucao_de_producao(t) == "instrucao-para-o-design",
               f"recado para o design reconhecido: {t[:52]!r}...")

    # Variantes de escrita que o material ainda nao trouxe, mas que a mesma
    # pessoa escreveria amanha. Custam nada e evitam um retorno do problema
    # por causa de um caractere.
    for t in ("N° Tela: 12 | Nível:",      # sinal de grau no lugar do ordinal
              "No Tela: 12 | Nível:",      # sem ordinal nenhum
              "Nº. Tela: 12",              # ponto depois do ordinal
              "nº tela: 12 | nível:",      # tudo minusculo
              "Nº da Tela: 12",            # com o artigo
              "  Nº Tela: 12 | Nível:"):   # com espaco antes
        checar(producao.e_instrucao_de_producao(t) == "cabecalho-de-tela",
               f"variante previsivel de cabecalho: {t!r}")

    for t in ("DG: usar uma foto", "dg, usar uma foto", "DG - usar uma foto",
              "DG — usar uma foto"):
        checar(producao.e_instrucao_de_producao(t) == "instrucao-para-o-design",
               f"variante previsivel de recado ao design: {t!r}")


# ---------------------------------------------------------------------------
# 2. O que NAO pode ser descartado (a metade que importa)
# ---------------------------------------------------------------------------
def teste_nao_descarta() -> None:
    """
    Falso positivo aqui e invisivel: o texto some da revisao e a tela diz que
    terminou. Falso negativo e uma linha de ruido. As duas coisas nao tem o
    mesmo preco, e a proporcao de verificacoes reflete isso.
    """
    secao("2. Conteudo de curso NAO e descartado")

    for t in _CONTEUDO_REAL:
        checar(producao.e_instrucao_de_producao(t) is None,
               f"texto de curso preservado: {t[:52]!r}",
               "descarte errado aqui nao levanta erro nem aparece na tela — "
               "so faz o curso ser revisado pela metade")

    # A ancora em `^` e o que segura os dois casos abaixo, e o de cima e o
    # realista: no OOXML dois runs de texto vizinhos podem sair no mesmo
    # fragmento, e ai o cabecalho aparece DEPOIS de conteudo de verdade.
    # Sem a ancora, o fragmento inteiro — conteudo junto — seria descartado.
    #
    # A primeira versao deste teste usava "Confira na tela: ..." e passava
    # verde com a ancora removida: aquele texto nao casa o padrao nem sem ela.
    # Foi a mutacao que mostrou que a verificacao nao verificava.
    checar(producao.e_instrucao_de_producao(
        "Resumo do módulo introdutório. Nº Tela: 12 | Nível: Básico") is None,
        "cabecalho DEPOIS de conteudo real nao descarta o fragmento inteiro",
        "sem a ancora `^`, 'Resumo do módulo introdutório' iria junto")
    checar(producao.e_instrucao_de_producao(
        "Confira na tela: os dados aparecem no canto direito.") is None,
        "'na tela:' no meio da frase nao dispara o cabecalho")
    checar(producao.e_instrucao_de_producao(
        "O relatorio traz o DG, o RH e a diretoria na mesma pagina.") is None,
        "'DG,' no MEIO da frase nao dispara o recado ao design")

    # `DG` sem pontuacao seria qualquer palavra comecada por 'dg'.
    checar(producao.e_instrucao_de_producao("DGabarito do exercicio") is None,
           "palavra que apenas COMECA com 'dg' nao e recado ao design",
           "sem exigir a pontuacao, uma sigla de cliente chamada DG derrubaria "
           "texto real")
    checar(producao.e_instrucao_de_producao("DG,") is None,
           "'DG,' sozinho, sem ordem nenhuma depois, nao e instrucao")


# ---------------------------------------------------------------------------
# 3. Colchete FICA — decisao do responsavel, 2026-08-06
# ---------------------------------------------------------------------------
def teste_colchete_fica() -> None:
    """
    A decisao mais facil de reverter por engano, e a que mais custa reverter.

    `[Percepcao Inicial]` e `[BOM]` sao 84 dos 239 apontamentos da #45 — de
    longe a maior fonte de ruido do arquivo. Filtra-los e tentador e foi
    recusado, porque a mesma regra apagaria `[Nome]`, que e personalizacao em
    tempo de execucao: texto que o aluno le na tela.

    Se um dia isso mudar, muda com uma decisao e com esta secao reescrita, nao
    com um padrao a mais que ninguem discutiu.
    """
    secao("3. Colchete NAO entra no filtro (decisao, nao esquecimento)")

    for t in ("[Percepção Inicial]", "[BOM]", "[Bom]", "[DEFINIR]",
              "2. [Nome],", "[Nome], sua trilha comeca agora."):
        checar(producao.e_instrucao_de_producao(t) is None,
               f"colchete preservado: {t!r}",
               "'[Nome]' e personalizacao em tempo de execucao — o aluno le")

    fonte = open(os.path.join(_RAIZ, "app", "services", "producao.py"),
                 encoding="utf-8").read()
    checar("colchete" in fonte.lower(),
           "e o modulo EXPLICA por que o colchete ficou de fora",
           "decisao sem motivo escrito volta como 'melhoria obvia' na proxima "
           "rodada")


# ---------------------------------------------------------------------------
# 4. `separar` nao perde nem duplica fragmento
# ---------------------------------------------------------------------------
def teste_separar() -> None:
    secao("4. A separacao conserva o material")

    frags = (
        [{"arquivo": "s.xml", "texto": t} for t in _CABECALHOS_REAIS]
        + [{"arquivo": "s.xml", "texto": t} for t in _CONTEUDO_REAL]
        + [{"arquivo": "s.xml", "texto": t} for t in _INSTRUCOES_REAIS]
    )
    rev, ign = producao.separar(frags)

    checar(len(rev) + len(ign) == len(frags),
           "todo fragmento cai de um lado ou do outro — nenhum some",
           f"{len(rev)} + {len(ign)} != {len(frags)}")
    checar(len(ign) == len(_CABECALHOS_REAIS) + len(_INSTRUCOES_REAIS),
           "os ignorados sao exatamente as instrucoes plantadas",
           f"veio {len(ign)}")
    checar(len(rev) == len(_CONTEUDO_REAL),
           "e os revisaveis sao exatamente o conteudo de curso",
           f"veio {len(rev)}: {[f['texto'][:30] for f in rev]}")
    checar(all(f.get("motivo") for f in ign),
           "todo ignorado carrega o MOTIVO junto",
           "'foi descartado' sem o motivo e descarte que ninguem audita depois")
    checar(all("motivo" not in f for f in frags),
           "e o fragmento original nao foi modificado no lugar",
           "`separar` copia; mutar a entrada faria a segunda chamada mentir")

    # O filtro esta no caminho de TODA revisao: entrada esquisita nao pode
    # derrubar o pipeline por causa de uma limpeza de ruido.
    esquisitos = [{"arquivo": "a"}, {"texto": None}, {"texto": ""}, {}]
    rev2, ign2 = producao.separar(esquisitos)
    checar(len(rev2) == 4 and not ign2,
           "fragmento sem texto passa como revisavel, sem levantar")
    checar(producao.separar([]) == ([], []),
           "lista vazia devolve dois vazios")


# ---------------------------------------------------------------------------
# 5. O resumo que a tela vai mostrar
# ---------------------------------------------------------------------------
def teste_resumir() -> None:
    secao("5. O resumo declarado na tela")

    checar(producao.resumir([]) is None,
           "nada ignorado devolve None, e nao um zero gravado no banco",
           "zero encheria o historico de linhas dizendo 'nao aconteceu nada'")

    # 37 copias do mesmo texto, como no material real, mais dois outros.
    ign = (
        [{"texto": "DG, usar uma foto...", "motivo": "instrucao-para-o-design"}] * 37
        + [{"texto": "Nº Tela: 24  | Nível:", "motivo": "cabecalho-de-tela"}] * 21
        + [{"texto": "Nº Tela: 24 | Nível:", "motivo": "cabecalho-de-tela"}]
    )
    r = producao.resumir(ign)

    checar(r["total"] == 59,
           "`total` conta OCORRENCIAS — o tamanho do ruido que o revisor nao ve",
           f"veio {r['total']}")
    checar(r["distintos"] == 2,
           "`distintos` conta textos diferentes — o que deixou de ir a IA",
           "o lote e deduplicado, entao e este numero que vira dinheiro; "
           f"veio {r['distintos']}")
    checar(r["distintos"] == 2 and "Nº Tela: 24  | Nível:" in r["exemplos"],
           "espacamento diferente nao conta como texto distinto (mesma "
           "normalizacao da deduplicacao do worker)")
    checar(len(r["exemplos"]) <= 3,
           "no maximo 3 exemplos: a lista inteira seria despejo de conteudo "
           "de cliente num bloco feito para ser lido de relance")
    checar(len(set(r["exemplos"])) == len(r["exemplos"]),
           "e os exemplos saem dos DISTINTOS, nao das ocorrencias",
           "com 37 copias da mesma frase, sortear das ocorrencias daria a "
           "mesma frase tres vezes")
    checar(r["motivos"] == {"instrucao-para-o-design": 37, "cabecalho-de-tela": 22},
           "os motivos vem contados, para calibrar o padrao depois",
           f"veio {r['motivos']}")
    checar(all(len(e) <= 120 for e in r["exemplos"]),
           "exemplo longo e cortado: o bloco de cobertura nao e visor de texto")


# ---------------------------------------------------------------------------
# 6. O filtro esta LIGADO, e o descarte CHEGA a tela
# ---------------------------------------------------------------------------
def teste_ligado() -> None:
    """
    A verificacao decisiva desta rodada, e ela le FONTE, nao chama funcao.

    Este projeto ja construiu tres capacidades sem consumidor: `progresso.tocar()`
    (meses sem chamador), `AcaoAuditoria.REVISAO_REPROCESSAR` (no enum, sem uso) e
    `GET /api/v1/revisoes` (no backend desde o inicio, a tela nunca chamou). Todas
    passavam em qualquer teste de unidade — cada um testa a peca, e o que falta e
    a ligacao.

    Aqui o modo de falha seria pior que o normal: o filtro funcionaria perfeito
    em `testar_producao`, o teste ficaria verde, e a revisao continuaria trazendo
    as 63 linhas de ruido da #45 sem que nada acusasse.
    """
    secao("6. O worker chama o filtro e a tela declara o descarte")

    tasks = open(os.path.join(_RAIZ, "app", "worker", "tasks.py"),
                 encoding="utf-8").read()
    checar(re.search(r"svc_producao\.separar\(", tasks) is not None,
           "o worker CHAMA `producao.separar` — sem isto o filtro nao existe "
           "para nenhuma revisao",
           "modulo que funciona e ninguem chama fica verde em todo teste de "
           "unidade; e a terceira vez que este projeto tropeca nisso")
    checar(re.search(r"svc_producao\.resumir\(", tasks) is not None,
           "e chama `producao.resumir`, sem o qual o descarte nao seria gravado")
    checar(re.search(r"ignorados_json\s*=", tasks) is not None,
           "e grava o resumo em `ignorados_json`",
           "sem a gravacao, o descarte so existiria no log do worker — que e "
           "onde o motivo da falha morava antes da coluna `erro`")

    # A ORDEM importa: filtrar depois da IA resolveria o ruido e nao resolveria
    # o custo, e o pedido citava os dois ("Assim temos menos custo").
    pos_sep = tasks.find("svc_producao.separar(")
    pos_ia = tasks.find("_revisar_fragmentos(\n", pos_sep)
    pos_ort1 = tasks.find("svc_ortografia.verificar_fragmentos(", pos_sep)
    # 2026-09-07: o ORT-2 deixou de GERAR apontamento (decisao do responsavel,
    # depois de "Fabiola" apontada como palavra fora do dicionario). O que
    # sobra dele no worker e o VETO — `revisar_apontamentos_da_ia` —, e e ele
    # que tem de vir depois do filtro. A ausencia da chamada geradora e
    # asserida aqui de proposito: religar por descuido voltaria a apontar
    # nome proprio e a mandar "cadastre como regra do cliente".
    pos_veto = tasks.find("svc_dicionario.revisar_apontamentos_da_ia(", pos_sep)
    checar(pos_sep != -1 and pos_ia > pos_sep,
           "o filtro roda ANTES da chamada de IA — e o que torna o pedido "
           "'assim temos menos custo' verdadeiro",
           "filtrar depois limparia a tela e pagaria os tokens do mesmo jeito")
    checar(pos_ort1 > pos_sep and pos_veto > pos_sep,
           "e antes do ORT-1 e do veto do dicionario, que senao apontariam "
           "ortografia dentro de instrucao de producao",
           "o 'xxxxx' de 'Nº Tela: xxxxx' e exatamente o tipo de coisa que "
           "seria apontado")
    checar("svc_dicionario.verificar_fragmentos(" not in tasks,
           "o worker NAO chama mais o gerador de suspeitas do dicionario "
           "(decisao de 2026-09-07: os 6 apontamentos do ORT-2 na baseline eram "
           "todos falsos; o dicionario fica so como veto)")

    # E a cobertura, exercitada DE VERDADE. A primeira versao desta secao so
    # procurava "ignorados_json" no fonte de `cobertura.py`, e passou verde com
    # a leitura da coluna mutada para nunca acontecer — o texto continuava la,
    # so nao rodava mais. Grep de fonte prova que a palavra existe, nao que a
    # funcao funciona; aqui as duas coisas sao verificadas, cada uma no seu
    # lugar.
    class _RevisaoFalsa:
        """So o que `_linha_de_instrucao_de_producao` le. Sem banco."""
        def __init__(self, ignorados_json=None):
            self.ignorados_json = ignorados_json

    linha = cobertura._linha_de_instrucao_de_producao(_RevisaoFalsa(json.dumps({
        "total": 128, "distintos": 30,
        "exemplos": ["Nº Tela: 24  | Nível:", "DG, usar uma foto..."],
        "motivos": {"cabecalho-de-tela": 68, "instrucao-para-o-design": 60},
    })))
    checar(linha is not None and "128" in linha,
           "a COBERTURA declara quantos trechos sairam — o descarte chega a "
           "quem esta na tela",
           "descartar pode; sumir nao. Esse foi o acordo que tornou o filtro "
           "seguro em curso publicado")
    checar(linha is not None and "INSTRUÇÃO INTERNA" in linha,
           "dizendo em portugues o que saiu e por que")
    checar(linha is not None and "DG, usar uma foto..." in linha,
           "e com os exemplos dentro da frase",
           "'128 trechos ignorados' sem exemplo e um numero que ninguem "
           "consegue conferir")
    checar(cobertura._linha_de_instrucao_de_producao(_RevisaoFalsa(None)) is None,
           "revisao sem descarte (ou anterior a coluna) nao mostra a secao")
    checar(cobertura._linha_de_instrucao_de_producao(
               _RevisaoFalsa("{nao e json")) is None,
           "JSON ilegivel nao derruba o quadro de cobertura inteiro")
    checar(cobertura._linha_de_instrucao_de_producao(
               _RevisaoFalsa('{"total": 0}')) is None,
           "total zero tambem nao mostra secao nenhuma")


# ---------------------------------------------------------------------------
# 7. O que cada padrao descarta, impresso
# ---------------------------------------------------------------------------
def teste_inventario() -> None:
    """
    Imprime a lista completa. Nao e enfeite: e o procedimento de quem for
    acrescentar padrao a `_PADROES`.

    Um padrao largo demais nao produz erro nem teste vermelho — ele produz
    silencio. A unica defesa e alguem olhar o que saiu.
    """
    secao("7. Inventario: tudo que os padroes descartam desta amostra")

    # As anotacoes de node do Figma entraram em 2026-08-06, medidas no curso
    # "Operacao Alpha" ao comparar tres revisoes: 7 fragmentos, 6% da entrada,
    # e AS DUAS IAs as apontaram como `Qualidade Instrucional` Alta. Elas
    # apontaram certo pelo criterio delas — o erro era mandar comentario de
    # desenvolvedor para a IA.
    _NODES_REAIS = [
        "Tela 15, node 344:1196 (layout NOVO, 05/08/2026 — substituiu a moldura)",
        "Tela 16, node 130:75 — o node ORIGINAL do template de estudo de caso",
        "Tela 30, node 269:452. Layout proprio (.scene--regras): titulo + intro",
        "node 292:2666. O grafico e uma IMAGEM unica exportada do Figma",
    ]
    todos = _CABECALHOS_REAIS + _INSTRUCOES_REAIS + _NODES_REAIS + _CONTEUDO_REAL
    frags = [{"arquivo": "s.xml", "texto": t} for t in todos]
    _, ign = producao.separar(frags)

    por_motivo: dict[str, list[str]] = {}
    for f in ign:
        por_motivo.setdefault(f["motivo"], []).append(f["texto"])

    for motivo, textos in sorted(por_motivo.items()):
        print(f"\n  {motivo} ({len(textos)}):")
        for t in textos:
            print(f"      {t[:96]!r}")

    checar(set(por_motivo) == {"cabecalho-de-tela", "instrucao-para-o-design",
                               "anotacao-de-node-do-figma"},
           "os padroes ativos sao exatamente os tres declarados",
           f"veio {sorted(por_motivo)} — padrao novo exige olhar o inventario "
           "acima e atualizar esta verificacao de proposito")
    checar(len(producao._PADROES) == 3,
           "e sao tres, nao mais",
           "acrescentar padrao sem passar por aqui e como se acrescenta o "
           "defeito silencioso que este teste existe para impedir")
    checar(len(por_motivo.get("anotacao-de-node-do-figma", [])) == len(_NODES_REAIS),
           "as quatro variantes de anotacao de node sao reconhecidas",
           str(por_motivo.get("anotacao-de-node-do-figma")))
    # A palavra "node" sozinha NAO basta: no mesmo material ha um comando de
    # build (`node tooling/build.js`) que e ruido tambem, mas casar so por
    # "node" abriria a porta para qualquer frase que cite a palavra.
    checar(producao.e_instrucao_de_producao("node tooling/build.js <id>") is None,
           "'node' sem o par N:N do Figma NAO e descartado (conservador)")
    checar(producao.e_instrucao_de_producao(
               "O aluno deve identificar o node central da rede") is None,
           "e uma frase de curso que cite 'node' tambem nao")


def main() -> int:
    print("=" * 70)
    print("INSTRUCAO INTERNA DE PRODUCAO - CUSTO ZERO")
    print("=" * 70)

    teste_reconhece()
    teste_nao_descarta()
    teste_colchete_fica()
    teste_separar()
    teste_resumir()
    teste_ligado()
    teste_inventario()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    print()
    print("Medido na revisao #45 (storyboard PPTX, 1.602 fragmentos):")
    print("  128 fragmentos fora da revisao, 30 textos distintos")
    print("  635 -> 605 textos distintos indo a IA (-4,7% de token de entrada)")
    print("  63 dos 239 apontamentos (26%) deixam de existir")
    print("Nos outros tres materiais em disco (#42 SCORM, #43/#44 DOCX):")
    print("  zero fragmento descartado — nenhum deles e roteiro de producao")
    return 0


if __name__ == "__main__":
    sys.exit(main())
