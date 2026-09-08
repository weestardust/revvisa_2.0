"""
scripts/testar_dicionario.py
============================

Testa a camada de VOCABULARIO da revisao ortografica (ORT-2), sobre o
dicionario VERO/hunspell pt_BR — custo zero, sem IA e sem rede.

    python -m scripts.testar_dicionario

O que este teste protege
------------------------
1. **Que `suggest()` continua fora.** Duas medicoes de 2026-08-05 mantiveram-no
   fora: ele devolve `['Revivo', 'Revoo', 'Relvo']` para "Revvo" (trocaria o
   nome do cliente dentro do curso entregue) e custou **1.948 s -- 32 minutos
   -- para 20 palavras**, porque a busca por edicao explode em Python puro. Num
   curso com centenas de nomes proprios isso nao ficaria lento: nao terminaria.
   Ha verificacao explicita de que o modulo nao chama `suggest`.

2. **Que a suspeita NUNCA e auto-aplicavel.** `objetivo=False` em todo
   apontamento deste modulo. Palavra desconhecida nao e erro: e nome proprio,
   termo tecnico, estrangeirismo ou neologismo com a mesma frequencia com que e
   erro de grafia.

3. **Os quatro filtros contra alarme falso.** Lista base do dominio, termos das
   regras do cliente, frequencia no proprio material e nome proprio. Ferramenta
   que grita demais e ferramenta desligada — e o revisor que aprende a ignorar
   a coluna de vocabulario tambem ignora o erro verdadeiro que aparecer nela.

4. **Que a conferencia da IA funciona nos DOIS sentidos.** Se o dicionario
   aceita a palavra original, a correcao da IA perde a auto-aplicacao; se nao
   aceita, ela e mantida. Um teste so do primeiro caso ficaria verde com um
   modulo que rebaixasse tudo, o que destruiria a aplicacao automatica inteira.

5. **Que a indisponibilidade do dicionario NAO passa por 'texto sem erro'.**
   Verificacao que degrada em silencio produz "nenhum erro encontrado" onde a
   verdade e "nao verifiquei" — a familia de defeito que este projeto persegue
   desde julho.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import dicionario as dic  # noqa: E402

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


def _palavras(achados: list[dict]) -> list[str]:
    return [a["trecho_original"] for a in achados]


def _verificar(*textos: str, termos: set[str] | None = None) -> list[dict]:
    frags = [{"arquivo": "s1.xml", "texto": t} for t in textos]
    return dic.verificar_fragmentos(frags, termos_do_cliente=termos)


# ---------------------------------------------------------------------------
# 1. O dicionario esta la
# ---------------------------------------------------------------------------
def teste_dicionario() -> None:
    secao("1. O dicionario VERO, versionado no repositorio")

    checar(os.path.isfile(dic.CAMINHO_DICIONARIO + ".dic"),
           "o .dic esta no repositorio (nao e baixado em tempo de execucao)",
           f"esperado em {dic.CAMINHO_DICIONARIO}.dic")
    checar(os.path.isfile(dic.CAMINHO_DICIONARIO + ".aff"),
           "o .aff tambem (as regras de flexao; sem ele o .dic nao serve)")
    checar(dic.disponivel(),
           "e ele CARREGA",
           "sem isto, o ORT-2 nao roda e a tela precisa dizer que nao rodou")
    checar(dic.VERSAO_VERO,
           f"a versao e declarada ({dic.VERSAO_VERO}) e vai na justificativa — "
           "'o dicionario nao conhece' sem versao nao se confere depois")

    # Palavras que TEM de estar num dicionario pt_BR de 312 mil palavras. Se
    # estas falharem, o arquivo carregado nao e o que se pensa que e.
    for p in ("aluno", "curso", "atendimento", "ideia", "frequência",
              "documentação", "avaliação", "conhecimento"):
        checar(dic.conhece(p), f"conhece {p!r}")


# ---------------------------------------------------------------------------
# 2. Acha erro de verdade
# ---------------------------------------------------------------------------
def teste_deteccao() -> None:
    secao("2. Palavra fora do dicionario vira SUSPEITA")

    achados = _verificar(
        "Este modulo foi desenvolvidoo com apoio da equipe.",
        "O corrrentista deve apresentar a documentacao.",
    )
    palavras = _palavras(achados)
    for erro in ("desenvolvidoo", "corrrentista"):
        checar(erro in palavras, f"achou {erro!r}", f"veio {palavras!r}")

    checar(all(a["objetivo"] is False for a in achados),
           "NENHUMA e auto-aplicavel: o modulo nao sabe qual seria a palavra "
           "certa, e `suggest()` esta fora por custo e por risco",
           f"veio {[(a['trecho_original'], a['objetivo']) for a in achados]!r}")
    checar(all(a["sugestao"] == "" for a in achados),
           "e nenhuma traz sugestao — nao ha o que aplicar")
    checar(all(a["severidade"] == "Baixa" for a in achados),
           "severidade Baixa: severidade alta em achado incerto e como se "
           "ensina o revisor a ignorar a lista")
    checar(all(a["categoria"] == "Ortografia" for a in achados),
           "categoria Ortografia")
    checar(all(a["escopo"] == "Texto" for a in achados), "escopo Texto")
    if achados:
        j = achados[0]["justificativa"]
        checar("VERO" in j and dic.VERSAO_VERO in j,
               "a justificativa nomeia o dicionario e a versao", f"veio {j!r}")
        checar("VOLP" in j,
               "e diz que o VERO e DERIVADO do VOLP — a frase honesta para o "
               "cliente nao e 'usamos o VOLP'", f"veio {j!r}")
        checar("nome proprio" in j or "nome próprio" in j,
               "e avisa que pode ser nome proprio/termo tecnico legitimo")
        checar("cadastre" in j.lower(),
               "e diz o que fazer se a palavra for correta (cadastrar como "
               "regra do cliente)")

    # A mesma palavra desconhecida repetida NAO gera N linhas: e uma decisao
    # do revisor ("e nome proprio" ou "e erro"), nao quarenta. Oposto do ORT-1,
    # em que cada ocorrencia precisa de linha porque cada uma sera reescrita.
    # 3 ocorrencias ja seriam vocabulario, entao usamos 2 fragmentos.
    achados = _verificar(
        "O corrrentista chegou.", "Falamos com o corrrentista de novo.",
    )
    checar(len(_palavras(achados)) == len(set(_palavras(achados))),
           "uma linha por palavra DISTINTA, nao por ocorrencia",
           f"veio {_palavras(achados)!r}")


# ---------------------------------------------------------------------------
# 3. As recusas: os filtros contra alarme falso
# ---------------------------------------------------------------------------
def teste_filtros() -> None:
    secao("3. Os filtros: o que NAO pode ser acusado")

    # --- Lista base do dominio -------------------------------------------
    achados = _verificar(
        "Acesse o SCORM no LMS e conclua o onboarding do e-learning.",
        "O layout do dashboard usa templates da Revvo.",
    )
    for termo in ("SCORM", "LMS", "onboarding", "layout", "dashboard",
                  "templates", "Revvo"):
        checar(termo not in _palavras(achados),
               f"{termo!r} nao e acusado (lista base do dominio)",
               f"veio {_palavras(achados)!r}")

    # --- Termos das regras do cliente ------------------------------------
    # O que a Revvo cadastrou como vocabulario daquele cliente e, por
    # definicao, vocabulario valido dele.
    sem_regra = _palavras(_verificar("O programa Constroi Brasil avanca."))
    com_regra = _palavras(_verificar(
        "O programa Constroi Brasil avanca.", termos={"Constroi Brasil"},
    ))
    checar(len(com_regra) <= len(sem_regra),
           "termo cadastrado nas regras do cliente deixa de ser acusado",
           f"sem regra={sem_regra!r} com regra={com_regra!r}")

    # --- Frequencia no proprio material ----------------------------------
    # Palavra que aparece muitas vezes e vocabulario do curso; erro de
    # digitacao aparece uma ou duas.
    muitas = _palavras(_verificar(
        "O sistema Zyxwvu foi lancado.",
        "O Zyxwvu tem tres modulos.",
        "Use o Zyxwvu para consultar.",
        "O Zyxwvu registra tudo.",
    ))
    checar("Zyxwvu" not in muitas,
           "palavra repetida 4x e tratada como vocabulario do curso, nao erro",
           f"veio {muitas!r}")

    # --- Nome proprio -----------------------------------------------------
    achados = _palavras(_verificar(
        "A parceria com a Kinghost e com a Somosrevvo comecou em maio."
    ))
    for nome in ("Kinghost", "Somosrevvo"):
        checar(nome not in achados,
               f"{nome!r} (maiuscula fora do inicio de frase) nao e acusado",
               f"veio {achados!r}")

    # --- Palavra curta ----------------------------------------------------
    achados = _palavras(_verificar("O RH e o TI usam CRM e ERP no dia a dia."))
    checar(not any(len(p) < 4 for p in achados),
           "sigla curta nao e acusada (o dicionario nao conhece sigla, e essa "
           "faixa de tamanho e dominada por elas)",
           f"veio {achados!r}")

    # --- Numero e codigo --------------------------------------------------
    achados = _palavras(_verificar(
        "Versao 2.3.1, codigo ABC123, arquivo slide_07.xml, R$ 1.500,00."
    ))
    checar(not any(any(c.isdigit() for c in p) for p in achados),
           "identificador com numero nao e palavra portuguesa e fica fora",
           f"veio {achados!r}")

    # --- Texto correto ----------------------------------------------------
    achados = _palavras(_verificar(
        "O atendimento ao cliente exige empatia, escuta ativa e clareza na "
        "comunicacao das informacoes prestadas."
    ))
    # 'comunicacao' e 'informacoes' estao sem cedilha/til de proposito? Nao:
    # aqui o texto e para ser CORRETO, entao usamos as formas acentuadas.
    achados = _palavras(_verificar(
        "O atendimento ao cliente exige empatia, escuta ativa e clareza na "
        "comunicação das informações prestadas."
    ))
    checar(not achados,
           "frase inteiramente correta gera ZERO suspeita",
           f"veio {achados!r}")


# ---------------------------------------------------------------------------
# 4. A conferencia da IA — a parte mais valiosa do ORT-2
# ---------------------------------------------------------------------------
def teste_confere_ia() -> None:
    secao("4. O dicionario confere a IA (nos dois sentidos)")

    aps = [
        # A IA quer trocar uma palavra que EXISTE: perde a auto-aplicacao.
        {"categoria": "Ortografia", "objetivo": True,
         "trecho_original": "ideia", "sugestao": "idéia",
         "justificativa": "A IA achou."},
        # A IA quer trocar uma palavra que NAO existe: mantem.
        {"categoria": "Ortografia", "objetivo": True,
         "trecho_original": "corrrentista", "sugestao": "correntista",
         "justificativa": "A IA achou."},
        # Gramatica nao e pergunta de vocabulario: nao se toca.
        {"categoria": "Gramatica", "objetivo": True,
         "trecho_original": "os aluno", "sugestao": "os alunos",
         "justificativa": "A IA achou."},
        # Ja subjetivo: nada a rebaixar.
        {"categoria": "Ortografia", "objetivo": False,
         "trecho_original": "curso", "sugestao": "treinamento",
         "justificativa": "A IA achou."},
    ]
    rebaixados = dic.revisar_apontamentos_da_ia(aps)

    checar(rebaixados == 1,
           "exatamente 1 apontamento perdeu a auto-aplicacao",
           f"veio {rebaixados}")
    checar(aps[0]["objetivo"] is False,
           "a correcao sobre 'ideia' (palavra que EXISTE) deixou de ser "
           "auto-aplicavel e aguarda decisao humana",
           "antes disto, 131 correcoes ortograficas do historico foram "
           "escritas no pacote do cliente sem segunda fonte")
    checar("dicionario" in aps[0]["justificativa"].lower(),
           "e a justificativa explica ao revisor POR QUE ele foi chamado")
    checar("A IA achou." in aps[0]["justificativa"],
           "sem apagar o que a IA disse — a explicacao dela continua valendo")
    checar(aps[1]["objetivo"] is True,
           "a correcao sobre 'corrrentista' (palavra que NAO existe) foi "
           "MANTIDA auto-aplicavel — a IA tem razao ali",
           "rebaixar tudo destruiria a aplicacao automatica inteira, e um "
           "teste so do primeiro caso ficaria verde com esse defeito")
    checar(aps[2]["objetivo"] is True,
           "apontamento de Gramatica nao e tocado: o dicionario nao tem "
           "opiniao sobre concordancia")
    checar(aps[3]["objetivo"] is False,
           "apontamento ja subjetivo segue subjetivo (nada a fazer)")

    # Trecho de mais de uma palavra: 'o dicionario aceita' nao diz nada sobre
    # a correcao proposta, entao nao se mexe.
    aps = [{"categoria": "Ortografia", "objetivo": True,
            "trecho_original": "o aluno concluiu", "sugestao": "o aluno terminou",
            "justificativa": "x"}]
    dic.revisar_apontamentos_da_ia(aps)
    checar(aps[0]["objetivo"] is True,
           "trecho com varias palavras nao e julgado: o dicionario responde "
           "sobre PALAVRA, e uma frase inteira nunca 'consta'")


# ---------------------------------------------------------------------------
# 4b. Estrangeirismo escrito certo nao e erro (2026-08-06)
# ---------------------------------------------------------------------------
def teste_veto_ingles() -> None:
    """
    A regra do responsavel, medida na revisao #45: *"palavras estrangeiras nao
    devem ser mapeadas, a nao ser que estejam escritas erradamente mesmo na
    outra lingua"*.

    Aquela revisao produziu 7 suspeitas de vocabulario e as 7 eram ingles
    correto. Este bloco planta as 7 e exige que nenhuma sobreviva — e, no mesmo
    conjunto, planta erros que NAO existem em ingles e exige que sobrevivam.

    A metade negativa e a que importa: um veto implementado como "ignore tudo
    que o pt_BR nao conhece" tambem faria as 7 sumirem, e passaria neste teste
    se ele so olhasse para elas. Ele tem de derrubar `feddback` e `corrrentista`
    junto, e ai o unico desenho que passa e o que consulta o ingles de verdade.
    """
    secao("4b. Estrangeirismo escrito certo nao e erro de ortografia")

    checar(dic.conhece_em_ingles("storyboard"),
           "o dicionario de ingles carregou e reconhece 'storyboard'",
           "sem ele o veto nao existe e as 7 falsas da #45 voltam; "
           f"esperado em {dic.CAMINHO_DICIONARIO_EN}")

    # As 7 da revisao #45, uma a uma.
    for p in ("Storyboard", "Cross", "selling", "cross-selling", "Badges",
              "rating", "looping"):
        checar(dic.conhece_em_ingles(p),
               f"'{p}' (suspeita real da #45) e reconhecida como ingles")

    # E o outro lado: o que NAO e ingles continua sendo suspeita.
    for p in ("feddback", "corrrentista", "recomendacao", "MICAO"):
        checar(not dic.conhece_em_ingles(p),
               f"'{p}' NAO passa por ingles — erro continua sendo erro",
               "se passasse, o veto estaria engolindo o que existe para achar")

    # Errado em ingles TAMBEM e apontado: e a segunda metade literal da regra.
    for p in ("managment", "recieve", "buisness"):
        checar(not dic.conhece_em_ingles(p),
               f"'{p}' e ingles ESCRITO ERRADO e segue apontavel")

    # Ponta a ponta, sobre fragmentos: o veto tem de estar LIGADO na varredura,
    # e nao so disponivel como funcao. Sem esta verificacao, `conhece_em_ingles`
    # poderia existir sem nenhum chamador — a familia do `progresso.tocar()`.
    #
    # As palavras vao em MINUSCULA de proposito. A primeira versao usava
    # "um Storyboard completo" e passava verde com o veto desligado: maiuscula
    # depois de "um" e sinal de NOME PROPRIO, e o filtro anterior ja engolia a
    # palavra. O teste media outro filtro e dizia medir este — foi a mutacao
    # que revelou. Em minuscula, o veto de ingles e o unico que pode barrar.
    frags = [
        {"arquivo": "s1.xml", "texto": "A equipe montou o storyboard e o "
                                       "cross-selling do curso para o cliente."},
        {"arquivo": "s2.xml", "texto": "O aluno recebe um feddback ao final de "
                                       "cada uma das etapas propostas aqui."},
    ]
    achados = _palavras(dic.verificar_fragmentos(frags))
    checar("storyboard" not in achados,
           "na varredura, 'storyboard' em minuscula NAO vira apontamento",
           f"achados: {achados}")
    checar("cross-selling" not in achados,
           "nem 'cross-selling', que tem hifen e nao existe em portugues",
           f"achados: {achados}")
    checar("feddback" in achados,
           "e 'feddback', no mesmo material, VIRA — o veto nao desligou a camada",
           f"achados: {achados}")

    # A IA tambem nao pode reescrever estrangeirismo sozinha. Sem esta trava,
    # o sistema pararia de APONTAR "selling" e continuaria gravando
    # "selling" -> "vendas" direto no pacote do cliente.
    aps = [
        {"categoria": "Ortografia", "objetivo": True,
         "trecho_original": "selling", "sugestao": "vendas",
         "justificativa": "A IA achou."},
        {"categoria": "Ortografia", "objetivo": True,
         "trecho_original": "feddback", "sugestao": "feedback",
         "justificativa": "A IA achou."},
    ]
    dic.revisar_apontamentos_da_ia(aps)
    checar(aps[0]["objetivo"] is False,
           "a IA perde a auto-aplicacao ao querer reescrever 'selling', que e "
           "ingles valido",
           "parar de apontar sem parar de reescrever deixaria o pedido pela "
           "metade, e a metade que sobra e a que escreve no arquivo")
    checar("ingl" in aps[0]["justificativa"].lower(),
           "e a justificativa diz que o motivo foi ser estrangeirismo, nao "
           "outra coisa")
    checar(aps[1]["objetivo"] is True,
           "a correcao de 'feddback' -> 'feedback' continua auto-aplicavel",
           "rebaixar as duas passaria numa verificacao que so olhasse a "
           "primeira, e mataria a correcao de erro real em ingles")


# ---------------------------------------------------------------------------
# 4c. A metade SIMETRICA: sugestao que nao existe em lingua nenhuma
# ---------------------------------------------------------------------------
def teste_veto_simetrico() -> None:
    """
    O caso de 06/09, achado pela conferencia a mao do arquivo entregue.

    Na Fase 3 com material real, `tecnes` -> `tecniques` foi **GRAVADO no
    arquivo do cliente** com `objetivo=true`. E giria trocada por giria, e qual
    e a certa e julgamento, nao ortografia. O veto do ORT-2 nao pegava por
    construcao: ele rebaixa quando a palavra ORIGINAL esta no dicionario, e ali
    nenhuma das duas estava — o `else` da varredura concluia "a IA tem razao" e
    seguia.

    Esta secao trava a metade que faltava: quando a SUGESTAO nao existe em pt_BR
    nem em en_US, o sistema nao sabe se a correcao chega a uma palavra de
    verdade, e nao escreve no arquivo do cliente.

    A isencao foi MEDIDA, e a segunda foi RECUSADA por medicao
    ----------------------------------------------------------
    A primeira versao da regra nao tinha isencao nenhuma e teria rebaixado
    **7 de 7** correcoes reais do historico — todas de CAIXA (`DTAS` -> `DTAs`,
    `santander` -> `Santander`), que sao objetivas e legitimas, e cujo
    resultado o dicionario naturalmente nao lista. Caixa sai da regra: sobre
    ela o dicionario nao tem o que dizer.

    Uma segunda isencao, para diferenca de ACENTO, foi desenhada e **cortada**.
    Ela nao tem caso legitimo: todo acerto de acentuacao que chega a uma
    palavra de verdade ja e isento pela sugestao ser conhecida — inclusive nome
    proprio, porque o VERO lista `Fabiola` acentuada. O que a isencao
    protegeria e apenas a IA inventando um acentuado que nao existe, e ali
    rebaixar e a decisao certa. Ficou como caso POSITIVO abaixo.

    Com as isencoes, a regra rebaixa **0 de 152** correcoes objetivas de
    Ortografia do banco de desenvolvimento. Isso e declarado em vez de
    escondido: **nao ha material em disco que a exercite** — o caso que a
    justifica veio da revisao paga de 06/09, e e ele que esta reproduzido aqui.
    """
    secao("4c. Sugestao que nao existe em lingua nenhuma perde a aplicacao")

    def um(trecho: str, sugestao: str, categoria: str = "Ortografia") -> dict:
        return {"categoria": categoria, "objetivo": True,
                "trecho_original": trecho, "sugestao": sugestao,
                "justificativa": "A IA achou."}

    # --- O caso real de 06/09 ---------------------------------------------
    caso = um("tecnes", "tecniques")
    dic.revisar_apontamentos_da_ia([caso])
    checar(caso["objetivo"] is False,
           "'tecnes' -> 'tecniques' (caso REAL de 06/09) perde a auto-aplicacao",
           "sem esta regra o ajuste e gravado no arquivo do cliente, e foi")
    checar("tecniques" in caso["justificativa"],
           "e a justificativa nomeia a SUGESTAO, nao o trecho original",
           "a mensagem do veto antigo fala da palavra original; quem le precisa "
           "saber qual das duas o dicionario contestou")

    acento = um("tecnes", "tecnês")
    dic.revisar_apontamentos_da_ia([acento])
    checar(acento["objetivo"] is False,
           "acento inventado ('tecnes' -> 'tecnês') tambem perde a aplicacao",
           "a isencao de acento foi cortada de proposito: aqui a sugestao "
           "continua nao sendo palavra em lingua nenhuma")

    # --- A metade negativa, que e a que sustenta a regra -------------------
    # Rebaixar tudo passaria na verificacao acima e destruiria a aplicacao
    # automatica inteira. Estes quatro TEM de sobreviver.
    manter = [
        (um("feddback", "feedback"),
         "a sugestao existe em ingles (en_US)"),
        (um("corrrentista", "correntista"),
         "a sugestao existe em pt_BR (VERO)"),
        (um("santander", "Santander"),
         "so a CAIXA muda — caso real medido no historico (1x)"),
        (um("DTAS", "DTAs"),
         "so a CAIXA muda — caso real medido no historico (6x)"),
        (um("tecnes", "as tecnicas de venda"),
         "sugestao de varias palavras: o dicionario nao opina sobre frase"),
        (um("geram", "geraram", "Gramatica"),
         "categoria que nao e Ortografia fica fora da regra"),
    ]
    dic.revisar_apontamentos_da_ia([ap for ap, _ in manter])
    for ap, porque in manter:
        checar(ap["objetivo"] is True,
               f"CONTINUA auto-aplicavel: {porque}",
               "rebaixar este caso troca um defeito por outro — a correcao "
               "legitima passa a exigir decisao humana sem motivo")

    # --- O ELO: o veto roda sobre a lista INTEIRA, ORT-1 incluido ----------
    # `tasks.py` chama esta funcao depois de o ORT-1 ter acrescentado os
    # apontamentos DELE, e o comentario de la afirma que o ORT-1 "passa intacto
    # por construcao". Aquela afirmacao valia para o veto antigo, que olha a
    # palavra original (abolida, logo ausente do dicionario). A regra nova olha
    # a SUGESTAO, e a garantia passa a ser outra: a forma moderna que o ORT-1
    # escreve TEM de constar no dicionario — que e exatamente o que a validacao
    # cruzada da secao 6 exige. Sem esta verificacao, a regra nova poderia
    # rebaixar a camada deterministica em silencio.
    from app.services import ortografia as ort

    frags = [{"arquivo": "s1.xml",
              "texto": "A freqüência da idéia foi assembléia para o herói."}]
    do_ort1 = ort.verificar_fragmentos(frags)
    checar(len(do_ort1) > 0,
           f"o ORT-1 produziu {len(do_ort1)} apontamento(s) para o material "
           "plantado",
           "sem apontamento nenhum a verificacao seguinte nao prova nada")
    checar(all(a["objetivo"] for a in do_ort1),
           "e todos nascem objetivo=True (regra do Acordo, sem julgamento)")
    dic.revisar_apontamentos_da_ia(do_ort1)
    sobreviventes = [a for a in do_ort1 if a["objetivo"]]
    checar(len(sobreviventes) == len(do_ort1),
           "NENHUM apontamento do ORT-1 e rebaixado pela regra nova",
           f"{len(do_ort1) - len(sobreviventes)} de {len(do_ort1)} foram "
           "rebaixados: a camada deterministica seria desligada em silencio")


# ---------------------------------------------------------------------------
# 5. As duas decisoes de desenho, travadas no fonte
# ---------------------------------------------------------------------------
def teste_desenho() -> None:
    secao("5. `suggest()` fora, e a indisponibilidade que NAO silencia")

    fonte = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "services", "dicionario.py"),
        encoding="utf-8").read()
    codigo = "\n".join(
        l for l in fonte.splitlines() if not l.strip().startswith("#")
    )
    # Fora dos comentarios e da docstring, `suggest` nao pode aparecer.
    corpo = codigo.split('"""')[-1]
    checar(".suggest(" not in corpo,
           "o modulo NAO chama `suggest()`",
           "medido: devolve 'Revivo' para 'Revvo' (trocaria o nome do cliente "
           "no curso) e passa de 200 s em palavra longa — e revisao travada "
           "foi o defeito do dia anterior")

    checar("suggest" in fonte,
           "mas a decisao esta EXPLICADA no modulo, com a medicao",
           "decisao sem motivo escrito volta atras na proxima leitura")

    # Indisponibilidade: o modulo tem de LOGAR alto, nao devolver vazio calado.
    checar("DICIONARIO INDISPONIVEL" in fonte,
           "dicionario que nao carrega grita no log",
           "vazio silencioso viraria 'nenhum erro encontrado' na tela, que e "
           "'nao verifiquei' disfarcado")
    checar("logger.exception" in fonte,
           "e com o traceback, para a causa ser investigavel")

    # O caminho degradado devolve vazio SEM levantar — uma revisao ja paga nao
    # pode morrer porque o dicionario faltou.
    salvo_d, salvo_i = dic._dicionario, dic._indisponivel
    try:
        dic._dicionario, dic._indisponivel = None, True
        checar(dic.verificar_fragmentos(
            [{"arquivo": "a", "texto": "corrrentista aqui"}]) == [],
            "sem dicionario, devolve vazio sem levantar (a revisao paga "
            "continua)")
        checar(dic.revisar_apontamentos_da_ia(
            [{"categoria": "Ortografia", "objetivo": True,
              "trecho_original": "ideia", "sugestao": "x",
              "justificativa": "y"}]) == 0,
            "e nao rebaixa nada — sem dicionario nao ha como contestar a IA")
        checar(dic.disponivel() is False,
               "e `disponivel()` responde False, para a tela poder declarar "
               "que o vocabulario nao foi conferido")
    finally:
        dic._dicionario, dic._indisponivel = salvo_d, salvo_i

    checar(dic.verificar_fragmentos([]) == [], "lista vazia devolve vazio")
    checar(dic.verificar_fragmentos(
        [{"arquivo": "a", "texto": None}, {"arquivo": "b"}]) == [],
        "fragmento sem texto e ignorado, sem levantar")


def teste_ruido_medido() -> None:
    """
    Os filtros calibrados sobre material REAL (revisao #43, 778 fragmentos).

    A primeira versao produziu 9 suspeitas, das quais 7 eram falsas. Cada caso
    abaixo e um daqueles 7, e o ultimo bloco e o defeito que a correcao
    introduziu — e que so apareceu porque o teste existia.
    """
    secao("7. O ruido medido no material real, caso por caso")

    # `%Project.ScenesViewed%/14` — variavel que o Storyline escreve no slide.
    acusadas = _palavras(_verificar("Total de cenas: %Project.ScenesViewed%/14"))
    checar("ScenesViewed" not in acusadas,
           "identificador em CamelCase nao e acusado (nenhuma convencao do "
           "portugues poe maiuscula no meio da palavra)",
           f"veio {acusadas!r}")

    # `3780_financas_video02_v2_compact.mp4` — gerava DUAS suspeitas.
    acusadas = _palavras(_verificar("3780_financas_video02_v2_compact.mp4"))
    checar(not acusadas,
           "fragmento que e NOME DE ARQUIVO e descartado inteiro: ninguem "
           "corrige nome de arquivo por ortografia",
           f"veio {acusadas!r}")

    # "Here are some useful links and documents:" — gerava DUAS suspeitas.
    acusadas = _palavras(_verificar("Here are some useful links and documents:"))
    checar(not acusadas,
           "frase em ingles nao e revisada como portugues",
           f"veio {acusadas!r}")

    # --- O DEFEITO QUE A CORRECAO INTRODUZIU (e o teste pegou) -----------
    # A primeira tentativa decidia o idioma pela FRACAO de palavras
    # desconhecidas (acima de 40% = nao e portugues). A frase abaixo tem DOIS
    # erros em quatro palavras longas, bateu 50% e foi descartada INTEIRA:
    # quanto mais erros o material tivesse, menos ele seria verificado — o
    # inverso exato do que a verificacao existe para fazer, e um defeito que
    # so aparece no material ruim, que e justamente o que precisa de revisao.
    acusadas = _palavras(_verificar(
        "O corrrentista deve apresentar a documentacao."
    ))
    checar(len(acusadas) >= 2,
           "frase portuguesa com DOIS erros continua sendo verificada — "
           "material pior nao pode ser MENOS verificado",
           f"veio {acusadas!r}: o filtro de idioma esta agressivo demais e "
           "descarta a frase justamente por ela ter muitos erros")

    # E o oposto: fragmento curto sem palavra funcional segue sendo portugues.
    checar(_palavras(_verificar("Bem-vindo!")) == [],
           "fragmento curto nao e julgado pelo idioma (nao ha amostra), e "
           "'Bem-vindo!' nao tem palavra funcional nenhuma")


def teste_duas_camadas() -> None:
    """
    As duas camadas nao podem se contradizer na mesma tela.

    Nasceu de um achado real: o VERO **nao conhece `fôrma`** (2026-08-05 —
    sugere "forma", "formá", "firma"). Sem lista branca, o ORT-2 acusaria como
    "palavra desconhecida" exatamente a palavra que o ORT-1 se esforca para NAO
    corrigir. O revisor veria duas linhas sobre `fôrma`, cada uma com metade da
    razao, e nenhuma das duas util.
    """
    secao("6. ORT-1 e ORT-2 concordam (as duas camadas)")

    from app.services import ortografia as orto

    # 1. Nenhuma forma protegida pelo ORT-1 pode virar suspeita do ORT-2.
    protegidas = sorted(orto.EXCECOES_PROTEGIDAS)
    texto = "Frase de teste com " + " e com ".join(protegidas) + " no meio."
    acusadas = [
        a["trecho_original"] for a in _verificar(texto)
        if a["trecho_original"].lower() in {p.lower() for p in protegidas}
    ]
    checar(not acusadas,
           f"nenhuma das {len(protegidas)} formas protegidas pelo ORT-1 e "
           "acusada pelo ORT-2",
           f"acusadas: {acusadas!r} — as duas camadas se contradizendo sobre a "
           "mesma palavra, na mesma tela")

    # 2. E o inverso, que e a validacao cruzada de verdade: toda palavra que o
    #    ORT-1 PRODUZ como correcao tem de existir no dicionario. Se o ORT-1
    #    "corrige" para algo que o VERO nao conhece, uma das duas camadas esta
    #    errada — e o ORT-1 escreve no arquivo do cliente.
    amostra = (
        "idéia assembléia platéia geléia bóia jóia paranóia heróico paranóico "
        "asteróide pára pêlo pólo pêra freqüência conseqüência tranqüilo "
        "cinqüenta lingüiça crêem lêem vêem dêem vôo enjôo perdôo anti-social "
        "co-autor infra-estrutura auto-escola extra-oficial"
    )
    corrigidas = [
        a["sugestao"] for a in orto.verificar_fragmentos(
            [{"arquivo": "x", "texto": amostra}]
        )
    ]
    checar(len(corrigidas) >= 25,
           f"o ORT-1 produziu {len(corrigidas)} correcoes nesta amostra",
           "amostra pequena tornaria a conferencia abaixo fraca")
    desconhecidas = [p for p in corrigidas if not dic.conhece(p)]
    checar(not desconhecidas,
           "TODA correcao que o ORT-1 produz existe no dicionario VERO — "
           "validacao cruzada entre as duas camadas",
           f"o ORT-1 corrigiria para palavras que o dicionario nao conhece: "
           f"{desconhecidas!r}. Uma das duas camadas esta errada, e o ORT-1 "
           "escreve no arquivo do cliente")


def main() -> int:
    print("=" * 70)
    print("VOCABULARIO POR DICIONARIO (ORT-2) - CUSTO ZERO")
    print("=" * 70)

    teste_dicionario()
    if not dic.disponivel():
        print("\n  O dicionario nao carregou; as secoes seguintes nao podem")
        print("  ser executadas. Isto e FALHA, nao pulo: sem dicionario o")
        print("  ORT-2 nao existe, e um verde aqui seria mentira.")
        print("=" * 70)
        return 1

    teste_deteccao()
    teste_filtros()
    teste_confere_ia()
    teste_veto_ingles()
    teste_veto_simetrico()
    teste_desenho()
    teste_ruido_medido()
    teste_duas_camadas()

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
    print(f"Dicionario VERO {dic.VERSAO_VERO} (LibreOffice, LGPLv3+MPL),")
    print("DERIVADO do VOLP e nao o VOLP. A frase honesta para o cliente e")
    print('"dicionario oficial do LibreOffice, construido a partir do VOLP".')
    print()
    print(f"Veto de estrangeirismo: en_US {dic.VERSAO_EN} (SCOWL/Hunspell,")
    print("Copyright 2000-2018 Kevin Atkinson, licenca permissiva com")
    print("atribuicao). Usado SO como veto, nunca como fonte de correcao.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
