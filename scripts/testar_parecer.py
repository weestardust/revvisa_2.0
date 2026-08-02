"""
scripts/testar_parecer.py
=========================

Testa o PARECER ANDRAGOGICO (Partes 2 e 3 do prompt do responsavel) SEM chamar
a IA — custo zero, com dublê dos dois provedores.

    python -m scripts.testar_parecer

Por que o parecer nao e apontamento
-----------------------------------
"O gancho inicial ativa a experiencia previa do adulto?" nao tem trecho, nao
tem ancora e nao tem correcao a aplicar. Como `Apontamento`, seriam 13 linhas
sem botao de aceitar no meio da triagem — e o revisor aprenderia a ignorar a
secao. Entao o parecer e artefato proprio, com prompt proprio e coluna propria.

O que se verifica aqui, em ordem de importancia:

    1. os 13 criterios do prompt original estao todos presentes, com a pergunta
       preservada — reescrever a pergunta mudaria o criterio em silencio;
    2. criterio que a IA NAO respondeu vira "Nao avaliado", nunca some — um
       criterio ausente da tela seria lido como "sem problema aqui";
    3. o material truncado e DECLARADO — um parecer sobre metade do curso nao
       pode parecer um parecer sobre o todo;
    4. o prompt do parecer nao contamina o da revisao de texto, que esta
       travado byte a byte desde o P1.5.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import andragogia  # noqa: E402
from app.services.andragogia import (  # noqa: E402
    CRITERIOS,
    SCHEMA_PARECER,
    SITUACOES,
    avaliar,
    montar_pergunta,
    montar_system_prompt,
)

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


class ProvedorFalso:
    """Captura o que seria enviado e devolve um parecer combinado."""

    nome = "falso"
    modelo = "dublê"

    def __init__(self, resposta: dict):
        self._resposta = resposta
        self.system_prompt = ""
        self.pergunta = ""
        self.schema: dict = {}
        self.rotulo = ""

    def responder_json(self, system_prompt, pergunta, schema, rotulo):
        self.system_prompt = system_prompt
        self.pergunta = pergunta
        self.schema = schema
        self.rotulo = rotulo
        return self._resposta


def resposta_completa() -> dict:
    return {
        "sintese": "Material solido no conteudo, fraco na abertura.",
        "avaliacoes": [
            {
                "criterio": c["id"],
                "situacao": "Atende",
                "evidencia": f"evidencia de {c['id']}",
                "observacao": f"observacao de {c['id']}",
                "recomendacao": "",
            }
            for c in CRITERIOS
        ],
    }


def main() -> int:
    print("=" * 70)
    print("PARECER ANDRAGOGICO - CUSTO ZERO")
    print("=" * 70)

    # ------------------------------------------------- 1. OS CRITERIOS
    print("\n1. OS 13 CRITERIOS DO PROMPT ORIGINAL")
    checar(len(CRITERIOS) == 13, "sao 13 criterios", f"sao {len(CRITERIOS)}")

    blocos = {c["bloco"] for c in CRITERIOS}
    checar(
        blocos == {"Alinhamento andragogico", "Engajamento"},
        "divididos nos dois blocos do prompt (Partes 2 e 3)",
        f"blocos={blocos}",
    )
    andrag = [c for c in CRITERIOS if c["bloco"] == "Alinhamento andragogico"]
    engaj = [c for c in CRITERIOS if c["bloco"] == "Engajamento"]
    checar(len(andrag) == 7, "7 criterios andragogicos (Parte 2)", f"={len(andrag)}")
    checar(len(engaj) == 6, "6 criterios de engajamento (Parte 3)", f"={len(engaj)}")

    checar(
        len({c["id"] for c in CRITERIOS}) == 13, "os identificadores sao unicos"
    )
    checar(
        all(c["pergunta"].strip().endswith("?") for c in CRITERIOS),
        "todo criterio guarda a PERGUNTA original (nao so o titulo)",
    )

    # Amostra do prompt do responsavel, para pegar criterio que suma numa
    # refatoracao futura.
    for termo in ("gancho", "sobrecarga", "autonomia", "quizzes", "intrinseca"):
        checar(
            any(termo in json.dumps(c, ensure_ascii=False).lower() for c in CRITERIOS),
            f"o criterio sobre '{termo}' continua presente",
        )

    # ------------------------------------------------- 2. O PROMPT
    print("\n2. O PROMPT DO PARECER")
    prompt = montar_system_prompt()
    checar("andragogia" in prompt.lower(), "declara que e educacao de adultos")
    checar(
        "nao aponte ortografia" in prompt.lower(),
        "manda NAO revisar texto (isso e outra etapa)",
    )
    checar(
        all(c["id"] in prompt for c in CRITERIOS),
        "todos os 13 criterios entram no prompt",
    )
    checar(
        "nao se aplica" in prompt.lower(),
        "ensina a usar 'Nao se aplica' em vez de inventar critica",
    )

    # A instrucao que decide se o parecer vale alguma coisa. Sem ela o modelo
    # escreve sobre andragogia em vez de avaliar ESTE material: sai plausivel,
    # ninguem consegue dizer que esta errado, e ninguem sabe o que fazer.
    checar(
        "SEJA ESPECIFICO" in prompt,
        "exige que a avaliacao seja especifica DESTE material",
    )
    checar(
        "serviria, palavra por palavra, para outro curso" in prompt,
        "da o teste de substituicao como criterio explicito",
    )
    checar(
        "RUIM" in prompt and "BOM" in prompt,
        "mostra exemplo dos DOIS lados (o generico e o especifico)",
    )
    checar(
        prompt.rstrip().endswith("generica."),
        "a regra de especificidade fecha o prompt (posicao de maior peso)",
    )

    com_contexto = montar_system_prompt({
        "publico_alvo": "gerentes de agencia",
        "tom": "consultivo",
        "instrucoes_livres": "evitar jargao bancario",
    })
    for esperado in ("gerentes de agencia", "consultivo", "jargao bancario"):
        checar(esperado in com_contexto, f"usa o criterio do projeto: {esperado!r}")

    # O prompt da revisao de TEXTO esta travado byte a byte por teste desde o
    # P1.5. Se o parecer reaproveitasse aquele prompt, mudar um criterio aqui
    # invalidaria a comparabilidade de todo o historico de medicao.
    from app.worker.tasks import _montar_system_prompt as prompt_texto

    checar(
        prompt != prompt_texto([], None),
        "o prompt do parecer NAO e o da revisao de texto (que e travado)",
    )

    # ------------------------------------------------- 3. O SCHEMA
    print("\n3. O CONTRATO DE RESPOSTA")
    props = SCHEMA_PARECER["properties"]
    checar("sintese" in props, "pede uma sintese do material")
    item = props["avaliacoes"]["items"]["properties"]
    checar(
        set(item["criterio"]["enum"]) == {c["id"] for c in CRITERIOS},
        "so aceita os criterios conhecidos",
    )
    checar(
        set(item["situacao"]["enum"]) == set(SITUACOES),
        "so aceita as situacoes previstas",
        f"={item['situacao']['enum']}",
    )
    checar("Nao se aplica" in SITUACOES, "'Nao se aplica' e uma situacao valida")
    checar(
        "evidencia" in item,
        "cada avaliacao carrega a EVIDENCIA que a sustenta",
    )
    checar(
        "evidencia" in props["avaliacoes"]["items"]["required"],
        "a evidencia e OBRIGATORIA (e o que separa parecer de ensaio)",
    )
    checar(
        "generica" in item["evidencia"]["description"].lower()
        or "outro curso" in item["evidencia"]["description"].lower(),
        "o campo proibe explicitamente evidencia generica",
    )

    # ------------------------------------------------- 4. NORMALIZACAO
    print("\n4. O QUE CHEGA NA TELA")
    prov = ProvedorFalso(resposta_completa())
    parecer = avaliar(prov, ["Bem-vindo ao curso.", "Analise a operacao."])

    checar(len(parecer["avaliacoes"]) == 13, "devolve os 13 criterios")
    checar(
        all(a.get("titulo") and a.get("pergunta") for a in parecer["avaliacoes"]),
        "cada item leva titulo e pergunta (a tela nao precisa saber os criterios)",
    )
    checar(parecer["material_truncado"] is False, "material curto nao e truncado")
    checar(prov.rotulo == "Parecer andragogico", "rotulo identifica a chamada")
    checar(
        "Bem-vindo ao curso." in prov.pergunta,
        "o material vai no turno de usuario",
    )

    # O caso que mais importa: a IA respondeu 2 de 13.
    parcial = ProvedorFalso({
        "sintese": "s",
        "avaliacoes": [
            {"criterio": "gancho_inicial", "situacao": "Nao atende",
             "evidencia": "abre com a tela 1 definindo o conceito",
             "observacao": "abre com definicao teorica", "recomendacao": "abrir com caso real"},
            {"criterio": "ritmo", "situacao": "Atende parcialmente",
             "evidencia": "telas 5 a 9 sem pausa",
             "observacao": "blocos longos no meio", "recomendacao": "quebrar a tela 7"},
        ],
    })
    p2 = avaliar(parcial, ["texto"])
    checar(len(p2["avaliacoes"]) == 13, "os 13 aparecem mesmo com resposta parcial")
    nao_avaliados = [a for a in p2["avaliacoes"] if a["situacao"] == "Nao avaliado"]
    checar(
        len(nao_avaliados) == 11,
        "os 11 nao respondidos viram 'Nao avaliado' (nao somem, nao viram 'Atende')",
        f"nao avaliados={len(nao_avaliados)}",
    )
    gancho = next(a for a in p2["avaliacoes"] if a["id"] == "gancho_inicial")
    checar(
        gancho["situacao"] == "Nao atende" and "caso real" in gancho["recomendacao"],
        "a avaliacao respondida chega inteira",
    )
    checar(
        all("evidencia" in a for a in p2["avaliacoes"]),
        "todo item leva o campo evidencia (a tela nao precisa checar se existe)",
    )
    checar(
        gancho["evidencia"] == "abre com a tela 1 definindo o conceito",
        "a evidencia chega ate a tela",
        f"evidencia={gancho['evidencia']!r}",
    )

    # Criterio que nao existe e descartado, nao renomeado nem exibido.
    lixo = ProvedorFalso({
        "sintese": "s",
        "avaliacoes": [
            {"criterio": "inventado_pela_ia", "situacao": "Atende",
             "observacao": "o", "recomendacao": ""},
        ],
    })
    p3 = avaliar(lixo, ["texto"])
    checar(
        all(a["id"] != "inventado_pela_ia" for a in p3["avaliacoes"]),
        "criterio desconhecido e descartado",
    )
    checar(
        all(a["situacao"] == "Nao avaliado" for a in p3["avaliacoes"]),
        "e nao contamina os criterios reais",
    )

    # Situacao fora do vocabulario nao pode passar para a tela.
    torto = ProvedorFalso({
        "sintese": "s",
        "avaliacoes": [
            {"criterio": "ritmo", "situacao": "Excelente!!", "observacao": "o",
             "recomendacao": ""},
        ],
    })
    ritmo = next(a for a in avaliar(torto, ["t"])["avaliacoes"] if a["id"] == "ritmo")
    checar(
        ritmo["situacao"] == "Nao avaliado",
        "situacao invalida vira 'Nao avaliado', nao chega crua a tela",
        f"situacao={ritmo['situacao']!r}",
    )

    # ------------------------------------------------- 5. TRUNCAGEM
    print("\n5. MATERIAL GRANDE DEMAIS")
    original = andragogia.MAX_CARACTERES
    andragogia.MAX_CARACTERES = 50
    try:
        pergunta, truncado = montar_pergunta(["a" * 40, "b" * 40, "c" * 40])
        checar(truncado is True, "detecta que o material nao coube")
        checar("ATENCAO" in pergunta, "avisa a IA de que esta vendo so o inicio")
        checar("c" * 40 not in pergunta, "o excedente nao e enviado")

        prov_t = ProvedorFalso(resposta_completa())
        pt = avaliar(prov_t, ["a" * 40, "b" * 40, "c" * 40])
        checar(
            pt["material_truncado"] is True,
            "o parecer declara o corte (a tela avisa quem le)",
        )
    finally:
        andragogia.MAX_CARACTERES = original

    # ------------------------------------------------- 6. DESLIGADO
    print("\n6. CUSTO")
    # Testa a REGRA, nao o estado do ambiente de quem roda. A primeira versao
    # afirmava `PARECER_ATIVO is False` e quebrava assim que alguem ligava o
    # parecer para testar — falso negativo que treinaria o time a ignorar a CI.
    import importlib

    original = os.environ.pop("IA_PARECER_ATIVO", None)
    try:
        padrao = importlib.reload(andragogia).PARECER_ATIVO
        checar(
            padrao is False,
            "SEM a variavel, o parecer fica desligado (e uma chamada de IA a mais)",
        )
        for valor, esperado in (("1", True), ("sim", True), ("true", True),
                                ("0", False), ("nao", False), ("", False)):
            os.environ["IA_PARECER_ATIVO"] = valor
            ativo = importlib.reload(andragogia).PARECER_ATIVO
            checar(
                ativo is esperado,
                f"IA_PARECER_ATIVO={valor!r} -> {'ligado' if esperado else 'desligado'}",
                f"deu {ativo}",
            )
    finally:
        # Restaura o ambiente e o modulo, senao o resto do processo passa a ver
        # um `andragogia` recarregado com a variavel de teste.
        os.environ.pop("IA_PARECER_ATIVO", None)
        if original is not None:
            os.environ["IA_PARECER_ATIVO"] = original
        importlib.reload(andragogia)

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
