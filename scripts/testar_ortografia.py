"""
scripts/testar_ortografia.py
============================

Testa a camada DETERMINISTICA da revisao ortografica (ORT-1) — custo zero, sem
IA, sem rede, sem banco.

    python -m scripts.testar_ortografia

O que este teste protege
------------------------
1. **As RECUSAS, antes dos acertos.** Mais da metade das verificacoes confere o
   que NAO deve ser apontado, e essa proporcao e deliberada. Este e o unico
   verificador estatico do projeto cuja saida e `objetivo=True`, ou seja: ela
   e **escrita no arquivo entregue ao cliente**. Um falso positivo aqui nao
   produz ruido — produz erro num curso publicado, introduzido por nos ao
   "corrigir" texto que estava certo.

2. **As tres excecoes do acento diferencial.** `pôde`, `pôr` e `fôrma`
   MANTIVERAM o acento. Era o risco central da proposta original ("abolir o
   acento diferencial" como regra geral): aplicada por padrao, ela escreveria
   `pôr`->`por`. As tres tem verificacao propria.

3. **Oxitona x paroxitona no ditongo aberto.** `ideia` perdeu o acento;
   `herói`, `papéis`, `dói` **nao**. A diferenca e a silaba tonica, e um padrao
   que ignore isso quebra as palavras certas.

4. **Que `por tanto` nao e tocado.** "Trabalhou por tanto tempo" e legitimo, e
   a troca cega produziria "portanto tempo". Idem `mal` + participio ("foi mal
   entendido") contra o substantivo (`mal-entendido`).

5. **Que o verificador AINDA VE o defeito.** A ultima secao planta cada familia
   de erro e exige que ela seja pega. Verificador que parou de reconhecer o
   defeito imprime verde, que e pior que nao existir — e a licao que este
   projeto ja aprendeu seis vezes.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import ortografia  # noqa: E402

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


def _apontar(texto: str) -> list[dict]:
    """Roda a verificacao sobre um texto solto, como o worker faria."""
    return ortografia.verificar_fragmentos(
        [{"arquivo": "slide1.xml", "texto": texto}]
    )


def _sugestoes(texto: str) -> list[tuple[str, str]]:
    return [(a["trecho_original"], a["sugestao"]) for a in _apontar(texto)]


# ---------------------------------------------------------------------------
# 1. O que DEVE ser corrigido
# ---------------------------------------------------------------------------
def teste_grafias_abolidas() -> None:
    secao("1. Grafias que o Acordo aboliu")

    casos = [
        # Trema
        ("A freqüência do curso", "freqüência", "frequência"),
        ("em conseqüência disso", "conseqüência", "consequência"),
        ("ficou tranqüilo", "tranqüilo", "tranquilo"),
        ("cinqüenta por cento", "cinqüenta", "cinquenta"),
        ("a lingüiça", "lingüiça", "linguiça"),
        # Hiato 'ee'
        ("os alunos crêem que", "crêem", "creem"),
        ("eles lêem o material", "lêem", "leem"),
        ("os gestores vêem o painel", "vêem", "veem"),
        ("que dêem atencao", "dêem", "deem"),
        # Hiato 'oo'
        ("o vôo atrasou", "vôo", "voo"),
        ("causa enjôo", "enjôo", "enjoo"),
        ("eu perdôo", "perdôo", "perdoo"),
        # Ditongo aberto + vogal (paroxitona)
        ("uma boa idéia", "idéia", "ideia"),
        ("a assembléia decidiu", "assembléia", "assembleia"),
        ("a platéia aplaudiu", "platéia", "plateia"),
        ("geléia de morango", "geléia", "geleia"),
        ("a bóia salva-vidas", "bóia", "boia"),
        ("uma jóia rara", "jóia", "joia"),
        ("pura paranóia", "paranóia", "paranoia"),
        # Ditongo aberto + consoante (lista fechada)
        ("um feito heróico", "heróico", "heroico"),
        ("comportamento paranóico", "paranóico", "paranoico"),
        ("um asteróide", "asteróide", "asteroide"),
        # Acento diferencial abolido
        ("ele pára o processo", "pára", "para"),
        ("o pêlo do animal", "pêlo", "pelo"),
        ("o pólo industrial", "pólo", "polo"),
        ("uma pêra madura", "pêra", "pera"),
        # Hifen que caiu
        ("comportamento anti-social", "anti-social", "antissocial"),
        ("o co-autor do estudo", "co-autor", "coautor"),
        ("a infra-estrutura", "infra-estrutura", "infraestrutura"),
        ("na auto-escola", "auto-escola", "autoescola"),
        ("de forma extra-oficial", "extra-oficial", "extraoficial"),
    ]
    for texto, errada, certa in casos:
        pares = _sugestoes(texto)
        checar((errada, certa) in pares,
               f"{errada!r} -> {certa!r}",
               f"veio {pares!r}")


def teste_compostos() -> None:
    secao("2. Compostos e juncoes (por lista, nunca por padrao)")

    casos = [
        ("sentiu um mal estar", "mal estar", "mal-estar"),
        ("o bem estar do aluno", "bem estar", "bem-estar"),
        ("seja bem vindo ao curso", "bem vindo", "bem-vindo"),
        ("cliente mal humorado", "mal humorado", "mal-humorado"),
        ("tal vez seja melhor", "tal vez", "talvez"),
        ("em bora ele tente", "em bora", "embora"),
    ]
    for texto, errada, certa in casos:
        pares = _sugestoes(texto)
        checar((errada, certa) in pares,
               f"{errada!r} -> {certa!r}",
               f"veio {pares!r}")


# ---------------------------------------------------------------------------
# 2. O que NAO pode ser tocado — o coracao deste teste
# ---------------------------------------------------------------------------
def teste_recusas() -> None:
    secao("3. As RECUSAS: texto certo que nao pode ser 'corrigido'")

    # --- As tres excecoes do acento diferencial -------------------------
    # Aplicar "abolir o acento diferencial" como padrao escreveria estas tres
    # erradas. Era o risco central da proposta original.
    for texto, palavra in (
        ("ele nao pôde comparecer", "pôde"),
        ("basta pôr o nome no campo", "pôr"),
        ("a fôrma do bolo", "fôrma"),
    ):
        pares = _sugestoes(texto)
        checar(all(p[0] != palavra for p in pares),
               f"{palavra!r} MANTEVE o acento e nao e tocada "
               "(excecao que ficou no Acordo)",
               f"veio {pares!r} — corrigir isto INTRODUZ erro em texto certo, "
               "e o apontamento e auto-aplicavel")

    # --- Oxitonas: o ditongo aberto na ultima silaba MANTEM acento ------
    for texto, palavra in (
        ("ele e um herói", "herói"),
        ("assine os papéis", "papéis"),
        ("os anéis de Saturno", "anéis"),
        ("isso dói", "dói"),
        ("ele constrói o grafico", "constrói"),
        ("dez réis", "réis"),
        ("os lençóis", "lençóis"),
    ):
        pares = _sugestoes(texto)
        checar(all(p[0] != palavra for p in pares),
               f"{palavra!r} e OXITONA e mantem o acento",
               f"veio {pares!r} — o padrao de ditongo aberto exige VOGAL "
               "depois; sem isso, quebra toda palavra oxitona")

    # --- Hifens que o Acordo MANTEVE ------------------------------------
    for texto, palavra in (
        ("o micro-ondas da copa", "micro-ondas"),      # vogal repetida
        ("sofreu um contra-ataque", "contra-ataque"),   # vogal repetida
        ("anti-inflamatorio", "anti-inflamatorio"),     # vogal repetida
        ("da pré-escola", "pré-escola"),                # prefixo tonico
        ("a pós-graduação", "pós-graduação"),           # prefixo tonico
        ("o sub-bloco", "sub-bloco"),                   # consoante repetida
    ):
        pares = _sugestoes(texto)
        checar(all(p[0] != palavra for p in pares),
               f"{palavra!r} MANTEM o hifen",
               f"veio {pares!r}")

    # --- As tres armadilhas declaradas no modulo -------------------------
    pares = _sugestoes("ele trabalhou por tanto tempo naquele projeto")
    checar(all("por tanto" != p[0] for p in pares),
           "'por tanto tempo' NAO vira 'portanto' — falso positivo garantido",
           f"veio {pares!r}: a troca cega produz 'portanto tempo'")

    pares = _sugestoes("o comunicado foi mal entendido pela equipe")
    checar(all("mal entendido" != p[0] for p in pares),
           "'foi mal entendido' (participio) nao vira 'mal-entendido' "
           "(substantivo) — sentidos diferentes, so a sintaxe distingue",
           f"veio {pares!r}")

    pares = _sugestoes("vamos pra frente, né? tá tudo certo")
    checar(not pares,
           "'pra', 'né' e 'tá' NAO sao ortografia (sao registro) e ficam fora: "
           "curso com tom informal deliberado nao pode ter a voz reescrita",
           f"veio {pares!r} — isto e o ORT-3, com objetivo=False")

    # --- Trema estrangeiro nao e nosso para corrigir ---------------------
    pares = _sugestoes("segundo Müller e Bündchen")
    checar(not pares,
           "trema de nome proprio estrangeiro (Müller) fica intacto: a regra "
           "esta restrita a 'qü'/'gü', que e onde o trema portugues ocorria",
           f"veio {pares!r}")

    # --- Texto todo correto nao gera nada -------------------------------
    limpo = (
        "Uma boa ideia sobre o voo: a frequencia dos alunos que leem o "
        "material e maior. Ele nao pôde pôr a fôrma no forno, e o herói "
        "assinou os papéis do micro-ondas."
    )
    pares = _sugestoes(limpo)
    checar(not pares,
           "texto inteiro na grafia atual gera ZERO apontamento",
           f"veio {pares!r}")


# ---------------------------------------------------------------------------
# 3. Forma do apontamento
# ---------------------------------------------------------------------------
def teste_formato() -> None:
    secao("4. O apontamento, e por que ele pode ser aplicado")

    ap = _apontar("uma boa idéia")[0]
    checar(ap["categoria"] == "Ortografia", "categoria Ortografia")
    checar(ap["escopo"] == "Texto", "escopo Texto (nao Visual nem Interface)")
    checar(ap["objetivo"] is True,
           "objetivo=True — e o unico verificador estatico do projeto que "
           "escreve no pacote, porque aqui existe UMA resposta certa")
    checar(ap["sugestao"] == "ideia",
           "a sugestao vem preenchida (marca.py e integridade.py deixam vazia)")
    checar(ap["trecho_original"] == "idéia",
           "o trecho reproduz a palavra como ela aparece no material")
    checar("[Ortografia]" in ap["justificativa"],
           "a justificativa se identifica na leitura")
    checar("Acordo" in ap["justificativa"],
           "e CITA a regra, em vez de pedir confianca",
           f"veio {ap['justificativa']!r}")
    checar("nao veio da IA" in ap["justificativa"],
           "e diz que nao veio da IA: 'a IA achou' e 'o Acordo determina' "
           "pedem leituras diferentes de quem revisa")
    checar(ap["arquivo"] == "slide1.xml",
           "copia o arquivo do fragmento, para a ancoragem localizar")
    checar(ap["regra_origem"] == "",
           "regra_origem vazia: nao veio de regra de cliente")

    # --- Caixa preservada ------------------------------------------------
    # Sem isto, o apontamento AUTO-APLICAVEL corrigiria o acento e introduziria
    # um erro de caixa no lugar.
    for texto, esperado in (
        ("Idéia central do modulo", "Ideia"),
        ("IDÉIA PRINCIPAL", "IDEIA"),
        ("FREQÜÊNCIA", "FREQUÊNCIA"),
        ("Vôo noturno", "Voo"),
    ):
        pares = _sugestoes(texto)
        checar(any(p[1] == esperado for p in pares),
               f"{texto.split()[0]!r} corrige preservando a caixa -> {esperado!r}",
               f"veio {pares!r}")

    # --- Repeticao gera uma ocorrencia por lugar -------------------------
    pares = _sugestoes("idéia aqui, idéia ali, e outra idéia")
    checar(len(pares) == 3,
           "a mesma palavra errada 3 vezes gera 3 apontamentos (a aplicacao "
           "corrige cada lugar, e a ancoragem e por posicao)",
           f"veio {len(pares)}")

    # --- Robustez --------------------------------------------------------
    checar(ortografia.verificar_fragmentos([]) == [],
           "lista vazia devolve vazio, sem levantar")
    checar(ortografia.verificar_fragmentos(
        [{"arquivo": "a", "texto": None}, {"arquivo": "b"}]) == [],
        "fragmento sem texto e ignorado, sem levantar")


# ---------------------------------------------------------------------------
# 4. O verificador ainda ve o defeito?
# ---------------------------------------------------------------------------
def teste_autoteste() -> None:
    secao("5. AUTOTESTE: o verificador ainda reconhece cada familia")

    # Uma familia que para de ser detectada nao faz barulho: a revisao segue,
    # o relatorio sai, e a ausencia de achado e lida como ausencia de erro.
    # Este bloco planta um representante de CADA familia e exige a deteccao.
    familias = {
        "trema (padrao qü/gü)": "freqüência",
        "hiato ee (padrao êem)": "crêem",
        "hiato oo (padrao ôo)": "vôo",
        "ditongo aberto + vogal (padrao)": "idéia",
        "ditongo aberto + consoante (lista)": "heróico",
        "acento diferencial (lista)": "pára",
        "hifen que caiu (lista)": "anti-social",
        "composto separado (lista de expressao)": "mal estar",
        "juncao (lista de expressao)": "tal vez",
    }
    for nome, amostra in familias.items():
        checar(bool(_apontar(f"texto com {amostra} no meio")),
               f"a familia '{nome}' continua sendo detectada",
               f"{amostra!r} passou sem apontamento — a familia inteira pode "
               "ter deixado de ser varrida, e isso imprime verde")

    # E a varredura nao pode estar vazia por acidente de carga.
    checar(len(ortografia._SIMPLES) >= 30,
           f"a lista fechada de palavras tem conteudo "
           f"({len(ortografia._SIMPLES)} formas)",
           "lista vazia faria toda palavra passar, com resultado verde")
    checar(len(ortografia._COMPOSTAS) >= 5,
           f"a lista de expressoes tem conteudo "
           f"({len(ortografia._COMPOSTAS)} expressoes)")
    checar(len(ortografia._PADROES) >= 5,
           f"os padroes estao carregados ({len(ortografia._PADROES)})")

    # Nenhuma entrada pode "corrigir" para si mesma: seria apontamento vazio
    # na cara do revisor, com sugestao identica ao original.
    iguais = [k for k, (v, _) in ortografia._FORMAS.items() if k == v.lower()]
    checar(not iguais,
           "nenhuma entrada corrige para si mesma (apontamento vazio)",
           f"iguais: {iguais!r}")


def main() -> int:
    print("=" * 70)
    print("ORTOGRAFIA DETERMINISTICA (ORT-1) - CUSTO ZERO")
    print("=" * 70)

    teste_grafias_abolidas()
    teste_compostos()
    teste_recusas()
    teste_formato()
    teste_autoteste()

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
    print("Esta e a camada DETERMINISTICA (ORT-1): so as grafias que o Acordo")
    print("aboliu. NAO e o VOLP (que nao tem base distribuivel) e nao cobre")
    print("vocabulario — isso e o ORT-2, com o dicionario VERO/hunspell.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
