"""
services/andragogia.py
======================

Parecer andragogico e de engajamento sobre o material inteiro.

Por que NAO e apontamento
-------------------------
As Partes 2 e 3 do prompt do responsavel (2026-08-01) fazem perguntas sobre o
material COMO UM TODO — "o gancho inicial ativa a experiencia previa do
adulto?", "o ritmo previne sobrecarga cognitiva?". Isso nao tem trecho, nao tem
ancora e nao tem correcao a aplicar: transformar cada uma em `Apontamento`
encheria a tela de triagem de 13 linhas sem botao de aceitar, e o revisor
aprenderia a ignorar a secao.

Entao o parecer e um artefato PROPRIO: uma avaliacao por criterio, gravada na
revisao e exibida em bloco separado. Consequencias deliberadas:

    - o system prompt da revisao de TEXTO fica intocado (ele esta travado byte
      a byte por teste desde o P1.5 — muda-lo invalidaria a comparabilidade de
      todo o historico de medicao);
    - nenhuma categoria nova no enum, logo nenhuma migracao do vocabulario de
      apontamentos;
    - a triagem continua sendo so o que da para corrigir.

Custa uma chamada de IA a mais, com o texto do material — por isso vem
DESLIGADO de fabrica (`IA_PARECER_ATIVO`).
"""

import logging
import os

logger = logging.getLogger(__name__)

# Ligado por decisao explicita: e uma chamada de IA a mais, com o material
# inteiro no prompt. Mesma regra da analise visual.
PARECER_ATIVO: bool = os.getenv("IA_PARECER_ATIVO", "").strip().lower() in (
    "1", "true", "sim",
)

# Teto de texto enviado. Um roteiro grande nao cabe inteiro e nao precisa
# caber: o parecer avalia estrutura, ritmo e abertura — que aparecem na ordem
# em que o material se apresenta. Cortar o fim perde menos do que cortar o
# comeco, e o corte e declarado no parecer para ninguem ler como avaliacao
# do material completo.
MAX_CARACTERES: int = int(os.getenv("IA_PARECER_MAX_CARACTERES", "120000"))

# Situacao possivel por criterio. "Nao se aplica" existe de proposito: um
# roteiro de video nao tem quiz, e forcar uma nota ali produziria uma critica
# inventada sobre algo que o material nunca se propos a ter.
SITUACOES: tuple[str, ...] = (
    "Atende",
    "Atende parcialmente",
    "Nao atende",
    "Nao se aplica",
)

# Os 13 criterios das Partes 2 e 3 do prompt do responsavel, com a pergunta
# original preservada — e a pergunta que o revisor vai ler ao lado da resposta,
# entao reescreve-la mudaria o criterio sem que ninguem percebesse.
CRITERIOS: tuple[dict[str, str], ...] = (
    # --- Parte 2: alinhamento andragogico e estrutura --------------------
    {
        "id": "objetivo_claro",
        "bloco": "Alinhamento andragogico",
        "titulo": "Clareza do objetivo de aprendizagem",
        "pergunta": "O objetivo esta explicito e vinculado a um desafio ou "
                    "necessidade real do adulto?",
    },
    {
        "id": "relevancia_imediata",
        "bloco": "Alinhamento andragogico",
        "titulo": "Percepcao imediata de relevancia",
        "pergunta": "A pergunta 'o que eu ganho com isso?' esta respondida "
                    "logo no inicio?",
    },
    {
        "id": "aplicabilidade",
        "bloco": "Alinhamento andragogico",
        "titulo": "Realismo e aplicabilidade",
        "pergunta": "O adulto consegue usar amanha, no contexto dele, o que "
                    "aprendeu aqui?",
    },
    {
        "id": "inchaco",
        "bloco": "Alinhamento andragogico",
        "titulo": "Ausencia de inchaco de conteudo",
        "pergunta": "Ha teoria ou informacao sem aplicacao pratica clara?",
    },
    {
        "id": "gancho_inicial",
        "bloco": "Alinhamento andragogico",
        "titulo": "Gancho inicial que ativa a experiencia previa",
        "pergunta": "A abertura parte de um problema real, cenario vivido ou "
                    "conhecimento que o adulto ja traz?",
    },
    {
        "id": "ritmo",
        "bloco": "Alinhamento andragogico",
        "titulo": "Ritmo que previne sobrecarga cognitiva",
        "pergunta": "O conteudo avanca em blocos significativos, respeitando "
                    "que o adulto tem multiplas demandas?",
    },
    {
        "id": "autonomia",
        "bloco": "Alinhamento andragogico",
        "titulo": "Transicoes suaves e respeito a autonomia",
        "pergunta": "O texto trata o adulto como capaz de se autogerir e fazer "
                    "escolhas informadas?",
    },
    # --- Parte 3: engajamento e interatividade ---------------------------
    {
        "id": "provocacoes",
        "bloco": "Engajamento",
        "titulo": "Provocacoes que acionam a experiencia do adulto",
        "pergunta": "Ha perguntas ou provocacoes que chamam a vivencia dele, "
                    "em vez de exposicao passiva?",
    },
    {
        "id": "variacao",
        "bloco": "Engajamento",
        "titulo": "Variacao de estimulos",
        "pergunta": "Ha storytelling, dados, humor, desafios ou casos reais — "
                    "ou o material tem uma nota so?",
    },
    {
        "id": "reflexao",
        "bloco": "Engajamento",
        "titulo": "Chamadas para acao reflexiva",
        "pergunta": "Ha pausas para o adulto conectar o conteudo com a "
                    "realidade dele?",
    },
    {
        "id": "interacoes",
        "bloco": "Engajamento",
        "titulo": "Qualidade das interacoes planejadas",
        "pergunta": "Quizzes e atividades exigem raciocinio aplicado, ou sao "
                    "apenas 'clique para continuar'?",
    },
    {
        "id": "aplicacao_pratica",
        "bloco": "Engajamento",
        "titulo": "Oportunidades de aplicacao pratica imediata",
        "pergunta": "Ha exercicios, estudos de caso ou sugestoes de acao para "
                    "depois do curso?",
    },
    {
        "id": "motivacao",
        "bloco": "Engajamento",
        "titulo": "Motivacao intrinseca",
        "pergunta": "O material conecta o aprendizado a crescimento pessoal e "
                    "profissional, e nao so a obrigacao?",
    },
)

_IDS = tuple(c["id"] for c in CRITERIOS)

SCHEMA_PARECER: dict = {
    "type": "object",
    "properties": {
        "sintese": {
            "type": "string",
            "description": (
                "Avaliacao geral do material em ate tres frases: o que ele faz "
                "bem e o que mais compromete a experiencia do adulto."
            ),
        },
        "avaliacoes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "criterio": {"type": "string", "enum": list(_IDS)},
                    "situacao": {"type": "string", "enum": list(SITUACOES)},
                    # O campo que separa parecer util de ensaio sobre
                    # andragogia. Sem ele, o modelo produz avaliacao que serve
                    # para qualquer curso — plausivel, impossivel de contestar
                    # e inutil. Mesmo mecanismo do `trecho_origem` das regras
                    # candidatas (RF-011), que resolveu o mesmo problema ali.
                    #
                    # Aceita DUAS formas porque nem todo criterio tem frase a
                    # citar: "o ritmo previne sobrecarga?" e sobre a
                    # distribuicao do material, nao sobre um trecho. Exigir
                    # citacao literal em todos produziria citacao irrelevante
                    # so para preencher o campo.
                    "evidencia": {
                        "type": "string",
                        "description": (
                            "O que NESTE material sustenta a avaliacao. Ou uma "
                            "citacao LITERAL (entre aspas), ou uma constatacao "
                            "verificavel sobre a estrutura ('as tres primeiras "
                            "telas so definem conceitos'; 'o unico exercicio "
                            "aparece na tela 12 de 14'). NUNCA uma afirmacao "
                            "generica que serviria para outro curso qualquer."
                        ),
                    },
                    "observacao": {
                        "type": "string",
                        "description": (
                            "O que a evidencia mostra, e por que isso importa "
                            "para o adulto que faz o curso."
                        ),
                    },
                    "recomendacao": {
                        "type": "string",
                        "description": (
                            "O que fazer, apontando ONDE no material. String "
                            "vazia quando a situacao for 'Atende' ou 'Nao se "
                            "aplica'."
                        ),
                    },
                },
                "required": [
                    "criterio", "situacao", "evidencia", "observacao", "recomendacao",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["sintese", "avaliacoes"],
    "additionalProperties": False,
}


def montar_system_prompt(criterios: dict | None = None) -> str:
    """
    System prompt do parecer.

    Separado do prompt da revisao de texto de proposito — aquele esta travado
    byte a byte por teste, e mistura-los faria uma mudanca aqui invalidar a
    comparabilidade do historico de medicao do projeto.
    """
    linhas = [
        "Voce e um revisor senior de qualidade instrucional, especializado em "
        "educacao de ADULTOS (andragogia) e materiais corporativos em portugues "
        "do Brasil.",
        "",
        "Avalie o material como um TODO em cada criterio abaixo. Isto nao e "
        "revisao de texto: nao aponte ortografia, gramatica nem pontuacao — "
        "outra etapa ja faz isso.",
        "",
    ]

    if criterios:
        contexto = []
        if criterios.get("publico_alvo"):
            contexto.append(f"Publico-alvo: {criterios['publico_alvo']}")
        if criterios.get("tom"):
            contexto.append(f"Tom desejado: {criterios['tom']}")
        if criterios.get("instrucoes_livres"):
            contexto.append(f"Instrucoes do projeto: {criterios['instrucoes_livres']}")
        if contexto:
            linhas.extend(["CONTEXTO DO PROJETO:", *contexto, ""])

    linhas.append("CRITERIOS:")
    for c in CRITERIOS:
        linhas.append(f"- {c['id']} ({c['titulo']}): {c['pergunta']}")

    linhas.extend([
        "",
        "REGRAS:",
        "- Trata-se de educacao de ADULTOS, nunca pedagogia infantil. A "
        "linguagem deve tratar o aluno como parceiro, com respeito a "
        "experiencia e autonomia dele.",
        "- Use 'Nao se aplica' quando o criterio nao fizer sentido para este "
        "formato (por exemplo, interacoes num roteiro de video linear). "
        "Inventar uma critica sobre algo que o material nunca se propos a ter "
        "e pior do que nao avaliar.",
        "- Baseie cada observacao no que esta NO MATERIAL. Nao suponha "
        "intencao, publico ou contexto que o texto nao mostre.",
        "- Nao descaracterize o genero, o tom adulto nem a identidade do "
        "material nas recomendacoes.",
    ])

    # A regra que decide se este parecer vale alguma coisa. Sem ela, o modelo
    # escreve sobre andragogia em vez de avaliar ESTE material: o texto sai
    # plausivel, ninguem consegue dizer que esta errado, e ninguem sabe o que
    # fazer com ele. Vai por ultimo e com exemplo dos dois lados porque e a
    # instrucao que mais precisa pegar.
    linhas.extend([
        "",
        "SEJA ESPECIFICO — esta e a regra mais importante:",
        "Cada avaliacao precisa citar o que ESTE material faz. Se a sua frase "
        "serviria, palavra por palavra, para outro curso qualquer, ela nao "
        "ajuda ninguem e nao deve ser escrita.",
        "",
        "  RUIM (serve para qualquer curso):",
        '    evidencia: "O material tem pouca conexao com a realidade do aluno."',
        '    recomendacao: "Incluir mais exemplos praticos e situacoes reais."',
        "",
        "  BOM (so existe porque alguem leu ESTE material):",
        '    evidencia: "As telas 1 a 3 definem o conceito; a primeira situacao '
        'de trabalho aparece na tela 4 (\'Analise a operacao\')."',
        '    recomendacao: "Levar a situacao da tela 4 para a abertura, e usar '
        'a definicao conceitual depois dela."',
        "",
        "Prefira dizer 'Nao se aplica' a produzir uma avaliacao generica.",
    ])
    return "\n".join(linhas)


def montar_pergunta(textos: list[str]) -> tuple[str, bool]:
    """
    Monta o turno de usuario com o material.

    Returns:
        (pergunta, truncado). `truncado` vira aviso no parecer — um parecer
        sobre metade do material nao pode parecer um parecer sobre o todo.
    """
    corpo: list[str] = []
    total = 0
    truncado = False
    for texto in textos:
        limpo = (texto or "").strip()
        if not limpo:
            continue
        if total + len(limpo) > MAX_CARACTERES:
            truncado = True
            break
        corpo.append(limpo)
        total += len(limpo)

    material = "\n".join(corpo)
    aviso = (
        "\n\n[ATENCAO: o material foi cortado por tamanho; voce esta vendo o "
        "inicio dele. Avalie o que recebeu e nao especule sobre o resto.]"
        if truncado else ""
    )
    return (
        "Material a avaliar, na ordem em que aparece para o aluno:\n\n"
        f"{material}{aviso}"
    ), truncado


def _normalizar(bruto: dict, truncado: bool) -> dict:
    """
    Poe o parecer no formato que a tela le, com titulo e bloco de cada criterio.

    Descarta avaliacao de criterio desconhecido e completa a que faltou com
    "Nao avaliado": a tela mostra os 13 sempre, e um criterio que somem em
    silencio seria lido como "sem problema aqui".
    """
    por_id = {
        a.get("criterio"): a
        for a in (bruto.get("avaliacoes") or [])
        if isinstance(a, dict)
    }

    avaliacoes = []
    for criterio in CRITERIOS:
        item = por_id.get(criterio["id"]) or {}
        situacao = item.get("situacao")
        avaliacoes.append({
            "id": criterio["id"],
            "bloco": criterio["bloco"],
            "titulo": criterio["titulo"],
            "pergunta": criterio["pergunta"],
            "situacao": situacao if situacao in SITUACOES else "Nao avaliado",
            "evidencia": (item.get("evidencia") or "").strip(),
            "observacao": (item.get("observacao") or "").strip(),
            "recomendacao": (item.get("recomendacao") or "").strip(),
        })

    return {
        "sintese": (bruto.get("sintese") or "").strip(),
        "avaliacoes": avaliacoes,
        "material_truncado": truncado,
    }


def avaliar(provedor, textos: list[str], criterios: dict | None = None) -> dict:
    """
    Roda o parecer e devolve a estrutura pronta para gravar e exibir.

    `provedor` e um `ProvedorIA` ja criado — quem paga a chamada e quem chamou,
    e o consumo entra na contabilidade dele (P0.12) como qualquer outra.
    """
    pergunta, truncado = montar_pergunta(textos)
    bruto = provedor.responder_json(
        montar_system_prompt(criterios), pergunta, SCHEMA_PARECER, "Parecer andragogico"
    )
    parecer = _normalizar(bruto, truncado)
    logger.info(
        "Parecer andragogico: %d criterio(s) avaliado(s)%s.",
        sum(1 for a in parecer["avaliacoes"] if a["situacao"] != "Nao avaliado"),
        " (material truncado)" if truncado else "",
    )
    return parecer
