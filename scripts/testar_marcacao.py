"""
scripts/testar_marcacao.py
==========================

MARC-1: marcacao de codigo que o extrator entrega como se fosse texto.

    python -m scripts.testar_marcacao

Por que este teste e desconfiado do proprio filtro
--------------------------------------------------
Este e o SEGUNDO filtro do sistema que DESCARTA material antes de qualquer
verificacao — o primeiro e o `producao.py` (PROD-1). Vale a mesma regra: padrao
largo demais aqui **nao levanta erro e nao aparece na tela**. Faz o curso ser
revisado pela metade com a revisao dizendo que terminou.

Por isso **mais da metade das verificacoes confere o que NAO pode ser
descartado** — e os casos vem do material real, nao da imaginacao:

- titulo curto de tela (`MISSAO 01`, `USINA DELTA`), que uma versao anterior
  deste filtro descartava por exigir "pelo menos 2 palavras e 12 caracteres";
- texto dentro de tag (`<strong>Nos vemos no Workshop!</strong>`), que a versao
  que so olhava o sinal de marcacao levava junto;
- `alt`/`title` de imagem, que e texto lido por leitor de tela;
- portugues com hifen (`Raio-X`, `bem-vindo`, `e-mail`), que nao pode ser
  confundido com classe CSS.

De onde vem o numero
--------------------
Comparacao de tres revisoes do mesmo curso ("Operacao Alpha") em 2026-08-06:
das 45 linhas do relatorio do Gemini, **23 (51%) eram identificador de codigo**
apontado como erro de ortografia; no Claude, 22 de 43.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import marcacao  # noqa: E402
from app.services import producao  # noqa: E402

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
# 1. O que DEVE ser descartado — todos vistos no material real
# ---------------------------------------------------------------------------
DESCARTAR = [
    ('<span class="titulo-bloco-id">', "tag aberta com classe, sem texto"),
    ('<span class="titulo-bloco-nome">', "idem, outro nome"),
    ('<p class="hud-player-name">', "o caso que virou 'erro de ortografia'"),
    ('<div class="hud-missions">', "div de estrutura"),
    ('<div class="hud-missions-dots">', "idem"),
    ('#stage-fg [data-scene="', "seletor CSS com atributo cortado no meio"),
    ('<span class="', "tag cortada no meio da abertura"),
    ("fotohotspot-popup fotohotspot-popup--", "lista de classes crua (BEM)"),
    ('<img class="hud-moldura" src="assets/img/x.png" alt="" aria-hidden="true">',
     "imagem decorativa: alt vazio de proposito"),
    ('<button type="button" class="hud-icon" data-action="home"></button>',
     "botao sem rotulo textual"),
    ('<p class="fotohotspot-popup-texto txt-a11y">', "duas classes, sem texto"),
    ("alternativa-texto", "identificador solto? nao — ver secao 2"),
]


def teste_descarta() -> None:
    secao("1. O que E marcacao de codigo")
    for texto, porque in DESCARTAR[:-1]:
        nome = marcacao.e_marcacao_de_codigo(texto)
        checar(nome == marcacao.NOME_PADRAO,
               f"descarta: {porque}", f"{texto[:60]!r} -> {nome!r}")

    # O motivo vem NOMEADO, e nao `True`: a cobertura declara por que cada
    # fragmento saiu, e "foi descartado" sem motivo ninguem audita depois.
    checar(marcacao.e_marcacao_de_codigo('<p class="x">') == marcacao.NOME_PADRAO,
           "o retorno e o NOME do padrao, para a cobertura poder declarar")


# ---------------------------------------------------------------------------
# 2. O que NAO pode ser descartado — a metade que importa
# ---------------------------------------------------------------------------
MANTER = [
    # Titulos e rotulos curtos: uma versao anterior deste filtro exigia
    # "2 palavras e 12 caracteres" e comia todos estes.
    ("MISSÃO 01", "titulo de tela, curto"),
    ("USINA DELTA", "nome de caso, duas palavras curtas"),
    ("Seu nome", "rotulo de campo"),
    ("de riscos", "fragmento curto de titulo"),
    ("PROGRESSO", "rotulo de uma palavra"),
    ("Fechar", "rotulo de botao"),
    # Texto com tag inline: a versao que so olhava o sinal levava junto.
    ("<strong>Nos vemos no Workshop!</strong>", "texto de curso dentro de tag"),
    ('<p class="hud-progress-label">PROGRESSO</p>',
     "tem classe E tem texto que o aluno le"),
    ('<img class="hud-logo" src="logo.svg" alt="Santander Academia">',
     "o alt e texto lido por leitor de tela"),
    ("<em>Os melhores Bankers não são aqueles que aprovam mais</em>",
     "citacao inteira dentro de tag"),
    # Portugues com hifen nao e classe CSS.
    ("O Raio-X da Empresa", "hifen em nome proprio"),
    ("bem-vindo ao curso", "hifen em palavra composta"),
    ("e-mail do participante", "hifen em estrangeirismo consagrado"),
    ("day-trade", "hifen em termo tecnico"),
    # Texto real do curso, com os erros que a comparacao mostrou que o
    # sistema PRECISA continuar vendo.
    ("O aumento nos dias de estoque e no prazo de recebimento geram consumo",
     "frase com erro de concordancia (nao pode sumir)"),
    ("O DRE mostra o resultado do exercício", "frase com erro de artigo"),
    ("Alavancagem super baixa", "frase com erro de prefixo"),
    ("3 Estudos de Casos reais", "frase com erro de plural"),
    # Numeros e simbolos que aparecem sozinhos.
    ("R$ 1,00", "valor monetario"),
    ("DFL / EBITDA", "indicador financeiro com barra"),
    ("EBITDA (185 MM)", "indicador com parenteses"),
    ("2021", "ano solto"),
    ("15%", "percentual"),
]


def teste_mantem() -> None:
    secao("2. O que NAO pode ser descartado (a metade que importa)")
    for texto, porque in MANTER:
        nome = marcacao.e_marcacao_de_codigo(texto)
        checar(nome is None, f"mantem: {porque}", f"{texto[:60]!r} -> {nome!r}")

    checar(marcacao.e_marcacao_de_codigo("") is None,
           "texto vazio nao e descartado (nao ha o que descartar)")
    checar(marcacao.e_marcacao_de_codigo(None) is None,  # type: ignore[arg-type]
           "None nao levanta — este filtro esta no caminho de TODA revisao")


# ---------------------------------------------------------------------------
# 3. A via de descarte e UMA so
# ---------------------------------------------------------------------------
def teste_via_unica() -> None:
    secao("3. Um so caminho de descarte, com os dois detectores")

    frags = [
        {"texto": "Texto de curso normal.", "arquivo": "a.js"},
        {"texto": '<p class="hud-player-name">', "arquivo": "a.js"},
        {"texto": "Nº Tela: 12 | Nível: 3", "arquivo": "a.js"},
        {"texto": "DG, usar uma foto do galpão", "arquivo": "a.js"},
        {"texto": "Tela 16, node 130:75 — o node ORIGINAL do template",
         "arquivo": "a.js"},
    ]
    rev, ign = producao.separar(
        frags,
        detectores=(producao.e_instrucao_de_producao,
                    marcacao.e_marcacao_de_codigo),
    )
    checar(len(rev) == 1 and rev[0]["texto"].startswith("Texto de curso"),
           "so o texto de curso sobrevive aos dois detectores",
           f"{[f['texto'][:30] for f in rev]}")
    motivos = sorted({f["motivo"] for f in ign})
    checar(motivos == ["Marcacao de codigo", "anotacao-de-node-do-figma",
                       "cabecalho-de-tela", "instrucao-para-o-design"],
           "e cada descarte carrega o motivo CERTO (nao um motivo generico)",
           str(motivos))

    # Sem detectores explicitos, o comportamento antigo continua valendo: quem
    # ja chamava `separar(frags)` (o teste do PROD-1) nao muda de resultado.
    rev2, ign2 = producao.separar(frags)
    checar(len(ign2) == 3 and all(f["motivo"] != "Marcacao de codigo" for f in ign2),
           "sem detectores, `separar` segue so com o PROD-1 (compatibilidade)",
           f"{len(ign2)} ignorados")

    resumo = producao.resumir(ign)
    checar(resumo and resumo["total"] == 4 and resumo["motivos"].get("Marcacao de codigo") == 1,
           "o resumo que vai para a TELA soma os dois tipos, separados por motivo",
           str(resumo))
    checar(resumo and resumo["exemplos"],
           "com exemplos — numero sem exemplo ninguem consegue conferir")


# ---------------------------------------------------------------------------
# 4. O worker usa os dois, e ANTES do que custa
# ---------------------------------------------------------------------------
def teste_ordem_no_worker() -> None:
    secao("4. O worker chama os dois detectores, antes da IA")

    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(raiz, "app", "worker", "tasks.py"), encoding="utf-8") as f:
        fonte = f.read()

    checar("svc_marcacao.e_marcacao_de_codigo" in fonte,
           "o worker passa o detector de marcacao para `separar`")
    checar("svc_producao.e_instrucao_de_producao" in fonte,
           "e continua passando o do PROD-1 (um nao substitui o outro)")

    # As buscas partem de `pos_sep`, e nao do inicio do arquivo: procurar
    # `_revisar_fragmentos(` desde o zero acha a DEFINICAO da funcao, que fica
    # muito acima da chamada, e a comparacao de posicao diria o contrario da
    # verdade. Mesmo metodo da §6 do `testar_producao`.
    pos_sep = fonte.find("svc_producao.separar(")
    checar(pos_sep != -1, "`separar` e chamado no worker")
    alvos = (
        ("a IA", fonte.find("_revisar_fragmentos(\n", pos_sep)),
        ("o ORT-1", fonte.find("svc_ortografia.verificar_fragmentos(", pos_sep)),
    )
    for rotulo, pos in alvos:
        checar(pos > pos_sep,
               f"e o descarte acontece ANTES d{rotulo} — filtrar depois "
               f"tiraria o ruido e nao o custo",
               f"separar em {pos_sep}, {rotulo} em {pos}")

    # --- O ORT-2 saiu desta lista, e o motivo e uma DECISAO ---------------
    # Ate 2026-09-07 o dicionario tambem GERAVA apontamento, e esta secao
    # exigia que o descarte viesse antes dele. Naquele dia o responsavel
    # decidiu o contrario, por um caso concreto: `Fabiola` — nome de pessoa no
    # comeco da frase — foi apontada como "palavra fora do dicionario", com
    # uma justificativa que mandava cadastra-la como regra do cliente. Palavras
    # dele: *"nao da pra ficar cadastrando nomes proprios em regras, e
    # inadmissivel"*. E os dados ja diziam isso: na baseline de 12/08 os 6
    # apontamentos proprios do ORT-2 eram TODOS falsos positivos.
    #
    # A assercao antiga ficou VERMELHA a partir dali (`o ORT-2 em -1`) e nao
    # foi atualizada — verificacao que falha sem defeito e o caminho mais curto
    # para alguem desligar a suite. Ela virou o par de asercoes que protege a
    # propria decisao: o gerador NAO pode voltar, e o veto TEM de continuar.
    checar("svc_dicionario.verificar_fragmentos(" not in fonte,
           "o dicionario NAO gera apontamento no worker (decisao de "
           "2026-09-07) — se voltar, o ruido de nome proprio volta com ele",
           "ha chamada a `svc_dicionario.verificar_fragmentos` em tasks.py")

    pos_ia = fonte.find("_revisar_fragmentos(\n", pos_sep)
    pos_veto = fonte.find("svc_dicionario.revisar_apontamentos_da_ia(", pos_sep)
    checar(pos_veto != -1,
           "e o VETO do dicionario continua sendo chamado — era ali que o "
           "valor do ORT-2 sempre esteve (rebaixar a correcao da IA quando a "
           "palavra original existe)")
    checar(pos_veto > pos_ia > 0,
           "e ele roda DEPOIS da IA, nao antes: aqui a ordem e a inversa da "
           "do descarte, porque nao ha o que conferir antes de existir "
           "apontamento",
           f"IA em {pos_ia}, veto em {pos_veto}")


# ---------------------------------------------------------------------------
# 5. Um representante de cada familia, para o filtro nao "parar de varrer"
# ---------------------------------------------------------------------------
def teste_familias() -> None:
    secao("5. Cada familia de sinal continua sendo reconhecida")

    familias = {
        "atributo HTML": '<div id="x">',
        "seletor CSS": "#stage-fg [data-scene=",
        "tag aberta sem fim": '<div class="a" data-x="1"',
        "classe BEM": "bloco--modificador",
        "underscore BEM": "bloco__elemento",
    }
    for familia, exemplo in familias.items():
        checar(marcacao.e_marcacao_de_codigo(exemplo) is not None,
               f"familia reconhecida: {familia}", f"{exemplo!r}")


def main() -> int:
    print("=" * 70)
    print("MARC-1: MARCACAO DE CODIGO ENTREGUE COMO TEXTO - CUSTO ZERO")
    print("=" * 70)
    print("  Filtro que DESCARTA antes da IA: padrao largo demais aqui nao")
    print("  levanta erro, so faz o curso ser revisado pela metade.")

    teste_descarta()
    teste_mantem()
    teste_via_unica()
    teste_ordem_no_worker()
    teste_familias()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{len(_falhas)} VERIFICACAO(OES) FALHARAM de {_ok + len(_falhas)}:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
