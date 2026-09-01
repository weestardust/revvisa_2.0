"""
scripts/testar_regras.py
========================

Testa as regras de estilo do banco e a precedencia do RF-014 — custo zero.

    python -m scripts.testar_regras

Nao chama IA, nao toca no banco real, nao precisa de API/worker/Redis: monta
um SQLite EM MEMORIA, cria o esquema a partir dos proprios modelos e exercita
`_obter_regras_ativas()` contra cenarios montados a mao.

Por que este teste existe
-------------------------
A precedencia projeto -> cliente (RF-014) e uma regra de negocio silenciosa:
quando ela quebra, ninguem ve um erro — a IA apenas recebe a recomendacao
errada, ou o mesmo termo duas vezes com recomendacoes conflitantes, e passa a
apontar coisa errada no curso do cliente. Nao ha exception, nao ha log
vermelho, e o defeito so aparece quando alguem conferir o relatorio a mao.

A verificacao 6 e a mais importante do arquivo: trava o texto do system prompt
contra o conjunto de regras que vivia fixo no codigo antes da fatia 1 do P1.5.
Se alguem mexer em `como_dict()`, na ordenacao ou no `_montar_system_prompt`,
o prompt muda — e todo o historico de medicao de custo e qualidade da revisao
deixa de ser comparavel com o que veio antes.
"""

import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    Cliente,
    CriterioQualidade,
    EscopoApontamento,
    ProjetoCurso,
    RegraEstilo,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusRevisao,
    TipoRegra,
    Usuario,
)
from app.services import prompts as svc_prompts  # noqa: E402
from app.services.regras import criar_regra  # noqa: E402
from app.worker.tasks import (  # noqa: E402
    _montar_system_prompt,
    _obter_criterios_ativos,
    _obter_regras_ativas,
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


# As 4 regras que viviam fixas em `_obter_regras_ativas()` ate a fatia 1.
# Copia literal, de proposito: e o gabarito da verificacao 6.
MOCK_HISTORICO = [
    {
        "tipo": "Termo Proibido",
        "termo": "Empregado",
        "recomendacao": "Colaborador",
        "severidade": "Alta",
        "escopo": "Texto",
    },
    {
        "tipo": "Termo Proibido",
        "termo": "Subordinado",
        "recomendacao": "Liderado",
        "severidade": "Alta",
        "escopo": "Texto",
    },
    {
        "tipo": "Padrao de Escrita",
        "termo": "voce/tu misturados",
        "recomendacao": "Usar sempre 'voce' (padrao do cliente)",
        "severidade": "Media",
        "escopo": "Texto",
    },
    {
        "tipo": "Padrao de Interface",
        "termo": "Proximo",
        "recomendacao": "O botao de avanco deve se chamar 'Avancar'",
        "severidade": "Media",
        "escopo": "Interface",
    },
]


def regra(cliente_id, termo, recomendacao, projeto_id=None, ativa=True,
          tipo=TipoRegra.TERMO_PROIBIDO, escopo=EscopoApontamento.TEXTO,
          severidade=SeveridadeApontamento.ALTA) -> RegraEstilo:
    return RegraEstilo(
        cliente_id=cliente_id, projeto_id=projeto_id, tipo=tipo, termo=termo,
        recomendacao=recomendacao, severidade=severidade, escopo=escopo,
        is_active=ativa,
    )


def montar_banco():
    """SQLite em memoria com dois clientes e dois projetos."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    db.add_all([
        Cliente(id=1, nome="Cliente A"),
        Cliente(id=2, nome="Cliente B"),
    ])
    db.flush()
    db.add_all([
        ProjetoCurso(id=10, cliente_id=1, nome="Curso 1"),
        ProjetoCurso(id=11, cliente_id=1, nome="Curso 2"),
        ProjetoCurso(id=20, cliente_id=2, nome="Curso do outro cliente"),
    ])
    db.commit()
    return db


def main() -> int:
    print("=" * 70)
    print("TESTE DE REGRAS, CRITERIOS E PRECEDENCIA (RF-012, RF-014, RF-041/042)")
    print("=" * 70)

    db = montar_banco()

    # --- 1. Regra de cliente vale para qualquer projeto dele --------------
    print("\n1. Regra de nivel CLIENTE alcanca os projetos")
    db.add(regra(1, "Empregado", "Colaborador"))
    db.commit()
    r10 = _obter_regras_ativas(db, projeto_id=10, cliente_id=1)
    r11 = _obter_regras_ativas(db, projeto_id=11, cliente_id=1)
    checar(len(r10) == 1 and r10[0]["recomendacao"] == "Colaborador",
           "projeto 10 herda a regra do cliente", str(r10))
    checar(len(r11) == 1, "projeto 11 herda a mesma regra do cliente", str(r11))

    # --- 2. Precedencia: projeto sobrepoe cliente (RF-014) ----------------
    print("\n2. Precedencia projeto -> cliente (o coracao do RF-014)")
    db.add(regra(1, "Empregado", "Pessoa colaboradora", projeto_id=10))
    db.commit()
    r10 = _obter_regras_ativas(db, projeto_id=10, cliente_id=1)
    r11 = _obter_regras_ativas(db, projeto_id=11, cliente_id=1)
    checar(len(r10) == 1,
           "termo repetido nos dois niveis NAO duplica no prompt", str(r10))
    checar(r10 and r10[0]["recomendacao"] == "Pessoa colaboradora",
           "a regra do PROJETO vence a do cliente", str(r10))
    checar(r11 and r11[0]["recomendacao"] == "Colaborador",
           "o outro projeto do cliente segue com a regra generica", str(r11))

    # --- 3. Isolamento entre clientes -------------------------------------
    print("\n3. Isolamento entre clientes")
    db.add(regra(2, "Empregado", "REGRA DO CLIENTE B"))
    db.commit()
    r10 = _obter_regras_ativas(db, projeto_id=10, cliente_id=1)
    checar(all("CLIENTE B" not in x["recomendacao"] for x in r10),
           "regra de outro cliente nao vaza para este", str(r10))
    r20 = _obter_regras_ativas(db, projeto_id=20, cliente_id=2)
    checar(len(r20) == 1 and r20[0]["recomendacao"] == "REGRA DO CLIENTE B",
           "o cliente B ve apenas a propria regra", str(r20))

    # --- 4. Regra desativada nao entra ------------------------------------
    print("\n4. Regra desativada (is_active=False)")
    db.add(regra(1, "Subordinado", "Liderado", ativa=False))
    db.commit()
    r10 = _obter_regras_ativas(db, projeto_id=10, cliente_id=1)
    checar(all(x["termo"] != "Subordinado" for x in r10),
           "regra inativa fica fora do prompt", str(r10))

    # --- 5. Cliente sem regra nenhuma nao quebra --------------------------
    print("\n5. Cliente sem regras cadastradas")
    db.add(Cliente(id=3, nome="Cliente sem regras"))
    db.flush()
    db.add(ProjetoCurso(id=30, cliente_id=3, nome="Curso sem regras"))
    db.commit()
    vazio = _obter_regras_ativas(db, projeto_id=30, cliente_id=3)
    checar(vazio == [], "devolve lista vazia, sem excecao", str(vazio))
    prompt_vazio = _montar_system_prompt(vazio)
    checar("nenhuma regra especifica cadastrada" in prompt_vazio,
           "o prompt explica que nao ha regra, em vez de listar vazio")

    # --- 6. Regressao: o prompt nao pode mudar ----------------------------
    # A verificacao que mais importa. Antes da fatia 1 do P1.5 as 4 regras
    # abaixo viviam fixas no worker; o prompt gerado a partir do BANCO com as
    # mesmas 4 regras tem de sair byte a byte igual. Se divergir, todo o
    # historico de medicao de custo/qualidade da revisao perde comparabilidade.
    print("\n6. Regressao do system prompt (banco x mock historico)")
    db.add(Cliente(id=4, nome="Cliente igual ao mock"))
    db.flush()
    db.add(ProjetoCurso(id=40, cliente_id=4, nome="Curso igual ao mock"))
    for m in MOCK_HISTORICO:
        db.add(RegraEstilo(
            cliente_id=4, projeto_id=None, tipo=TipoRegra(m["tipo"]),
            termo=m["termo"], recomendacao=m["recomendacao"],
            severidade=SeveridadeApontamento(m["severidade"]),
            escopo=EscopoApontamento(m["escopo"]), is_active=True,
        ))
    db.commit()

    do_banco = _obter_regras_ativas(db, projeto_id=40, cliente_id=4)
    checar(len(do_banco) == 4, f"as 4 regras voltam do banco ({len(do_banco)})")
    checar(do_banco == MOCK_HISTORICO,
           "os dicionarios sao identicos aos do mock historico",
           f"banco={do_banco}")
    prompt_banco = _montar_system_prompt(do_banco)
    prompt_mock = _montar_system_prompt(MOCK_HISTORICO)
    checar(prompt_banco == prompt_mock,
           "o system prompt sai byte a byte igual ao de antes do P1.5")

    # --- 6b. Versionamento do prompt (2026-08-12) -------------------------
    # A verificacao acima e RELATIVA: prova que banco e mock produzem o mesmo
    # texto, e nao que o texto e o de sempre. Editar o corpo do prompt mudava os
    # dois lados juntos e ela continuava verde — foi o que a leitura de
    # 2026-08-11 mostrou, e por isso o hash abaixo e ABSOLUTO.
    #
    # Os dois valores estao congelados em docs/tecnico/BASELINE-PROMPT-V1.md.
    # Se um deles divergir, a pergunta nao e "atualizo o teste?": e "esta
    # mudanca devia ser uma versao NOVA?". Todo o historico de medicao
    # (recall 47,8%, precisao 79,4%, US$ 0,5417 na #53) foi produzido pelo v1.
    print("\n6b. Versionamento do prompt: v1 e v2 travados SEPARADAMENTE")
    SHA_V1 = "8b45986c7737b7d90bad57c42ed7af514bd59dd253c54c54bcfb004f95e8fa24"
    # O v2 foi editado UMA vez desde que nasceu: PRO-3, 2026-08-17, para
    # recuperar CV-02 e TERM-01 sem perder PREF-01/HIF-01 (adendo v4.3). A
    # edicao no lugar foi possivel porque NENHUMA revisao real gravou
    # `prompt_versao='v2'` — medido no banco antes de editar. O sha da Etapa 5
    # era 023d1c9800297eccbb069134b744d041dc9805305d7143ec2f9c7126f6d1bdfc e
    # esta preservado na baseline. A partir da primeira revisao real com v2,
    # editar de novo passa a exigir versao NOVA.
    SHA_V2 = "8d5b853683f5f28b7014a5c57332bb96bd232e5fda7dd68f031fe8220f8144e1"

    def _sha(texto: str) -> str:
        return hashlib.sha256(texto.encode()).hexdigest()

    v1 = _montar_system_prompt(MOCK_HISTORICO, None, svc_prompts.V1)
    v2 = _montar_system_prompt(MOCK_HISTORICO, None, svc_prompts.V2)
    checar(_sha(v1) == SHA_V1,
           "o prompt v1 esta byte a byte preservado (sha256 congelado)",
           f"esperado {SHA_V1[:16]}, obtido {_sha(v1)[:16]}")
    checar(_sha(v2) == SHA_V2,
           "o prompt v2 tem o sha256 congelado (mudar exige versao nova)",
           f"esperado {SHA_V2[:16]}, obtido {_sha(v2)[:16]}")
    checar(v1 != v2, "v1 e v2 sao textos diferentes")
    checar(len(v2) > len(v1), "v2 acrescenta instrucao, nao substitui o prompt")

    # O padrao continua sendo o v1: promover o v2 e decisao de configuracao, e
    # ela nao pode acontecer por efeito colateral de deploy.
    checar(svc_prompts.VERSAO_PADRAO == svc_prompts.V1,
           "o PADRAO do sistema continua sendo o v1")
    checar(_sha(_montar_system_prompt(MOCK_HISTORICO)) == SHA_V1,
           "sem configuracao explicita, quem sai e o v1")

    # Selecao explicita, e a recusa de versao inexistente.
    checar(svc_prompts.normalizar("v2") == "v2", "'v2' seleciona o v2")
    checar(svc_prompts.normalizar("V2 ") == "v2",
           "a selecao tolera caixa e espaco (vem de configuracao escrita a mao)")
    checar(svc_prompts.normalizar(None) == "v1", "ausencia de valor cai no v1")
    checar(svc_prompts.normalizar("") == "v1", "valor vazio cai no v1")
    try:
        svc_prompts.normalizar("v3")
        checar(False, "versao inexistente e RECUSADA, nao cai no padrao")
    except svc_prompts.VersaoDePromptInvalida as e:
        checar("v3" in str(e) and "v1" in str(e),
               "versao inexistente e RECUSADA dizendo quais existem")

    # O v2 tem de conter o que ele foi criado para conter — as tres familias que
    # deram ZERO nas tres revisoes medidas, e a instrucao de nao devolver
    # raciocinio (senao a resposta deixaria de caber no schema).
    for exigido, motivo in (
        ("artigos", "artigo deu 0/3 nas tres revisoes"),
        ("prefixacao", "prefixacao deu 0/1 nas tres"),
        ("regencia nominal", "regencia estava so como 'regencia' no v1"),
        ("silenciosamente", "a verificacao nao pode virar texto na resposta"),
        ("menor trecho", "trecho minimo e o que o gabarito casa"),
        ("nome proprio", "a lista do que NAO e erro"),
        ("classe CSS", "idem — foi 51% do relatorio em 2026-08-06"),
        ("objetivo=true somente", "escrita no pacote do cliente"),
        # Os quatro acrescimos do PRO-3 (2026-08-17), um marcador por familia
        # que a correcao existe para recuperar ou destravar:
        ("NUCLEO do sujeito", "CV-02 perdido nas 2 execucoes do v2 da Etapa 5"),
        ("aponte a inconsistencia como Terminologia",
         "TERM-01 vetado pela exclusao de estrangeirismo"),
        ("evidencia suficiente por si so",
         "a barra de evidencia nao pode engolir erro gramatical"),
        ("construcao sintatica", "0/3 nas duas versoes; nao tinha item proprio"),
    ):
        checar(exigido in v2, f"v2 traz '{exigido}' ({motivo})")
    checar("nao devolva nada alem dos apontamentos" in v2,
           "v2 proibe explicitamente resposta fora do schema")
    checar("silenciosamente" not in v1 and "artigos" not in v1,
           "e nada disso vazou para o v1")

    # --- 7. Snapshot serializa e volta ------------------------------------
    print("\n7. Snapshot das regras (RF-041)")
    import json
    texto = json.dumps(do_banco, ensure_ascii=False)
    checar(json.loads(texto) == do_banco,
           "o snapshot faz round-trip em JSON sem perder nada")
    checar("Empregado" in texto,
           "o snapshot guarda o termo, legivel sem consultar o catalogo")

    # --- 8. Criterios de qualidade: sobreposicao campo a campo ------------
    print("\n8. Criterios de qualidade — precedencia campo a campo (RF-041)")
    vazio_c = _obter_criterios_ativos(db, projeto_id=10, cliente_id=1)
    checar(vazio_c == {},
           "sem criterio cadastrado, devolve dicionario vazio", str(vazio_c))

    db.add(CriterioQualidade(
        cliente_id=1, projeto_id=None,
        tom="institucional e cordial",
        publico_alvo="colaboradores administrativos",
        instrucoes="Evite jargao juridico.",
    ))
    # O projeto sobrepoe SO o tom; deve herdar publico-alvo e instrucoes.
    db.add(CriterioQualidade(cliente_id=1, projeto_id=10, tom="direto e tecnico"))
    db.commit()

    c10 = _obter_criterios_ativos(db, projeto_id=10, cliente_id=1)
    c11 = _obter_criterios_ativos(db, projeto_id=11, cliente_id=1)
    checar(c10.get("tom") == "direto e tecnico",
           "o tom do PROJETO sobrepoe o do cliente", str(c10))
    checar(c10.get("publico_alvo") == "colaboradores administrativos",
           "campo NAO preenchido no projeto e HERDADO do cliente", str(c10))
    checar(c10.get("instrucoes") == "Evite jargao juridico.",
           "instrucoes tambem sao herdadas", str(c10))
    checar(c11.get("tom") == "institucional e cordial",
           "o outro projeto segue com o tom do cliente", str(c11))

    # --- 9. Categorias ativaveis por projeto (RF-042) ---------------------
    print("\n9. Categorias de qualidade ativaveis (RF-042)")
    prompt_todas = _montar_system_prompt([], {})
    checar("Fluidez:" in prompt_todas and "Inclusividade:" in prompt_todas,
           "sem configuracao, todas as categorias entram no prompt")

    so_duas = {"categorias_ativas": ["Clareza", "Tom"]}
    prompt_filtrado = _montar_system_prompt([], so_duas)
    checar("Clareza:" in prompt_filtrado,
           "categoria ativa permanece no prompt")
    checar("Fluidez:" not in prompt_filtrado,
           "categoria desativada SAI do prompt")
    checar(prompt_filtrado.count("   - ") < prompt_todas.count("   - "),
           "o bloco de categorias encolheu de fato")
    bloco = prompt_filtrado[prompt_filtrado.index("2. CATEGORIAS DE QUALIDADE"):
                            prompt_filtrado.index("3. REGRAS E CRITERIOS")]
    checar(bloco.rstrip().endswith("."),
           "o bloco filtrado ainda fecha com ponto final", repr(bloco[-40:]))

    # Lista NAO VAZIA sem nenhum nome reconhecido e erro de CADASTRO (nome
    # digitado errado, ou valor gravado antes de o validador da API existir):
    # continua caindo no padrao. E um caso diferente da lista vazia logo
    # abaixo, que e uma ESCOLHA.
    prompt_nenhuma = _montar_system_prompt([], {"categorias_ativas": ["Inexistente"]})
    checar("Clareza:" in prompt_nenhuma,
           "lista sem nenhuma categoria valida cai no padrao (todas)")

    # --- 9b. Os TRES estados de `categorias_ativas` (P0.1, 2026-09-01) ----
    #
    # O contrato: None/ausente = herda; lista = exatamente essas; [] = NENHUMA.
    # Ate esta data o terceiro estado nao existia na pratica — a leitura em
    # `criterios.py` descartava a lista vazia, o worker a lia como "todas" e a
    # revisao voltava a reportar tudo. O cadastro dizia uma coisa e o sistema
    # fazia o contrario, sem erro em lugar nenhum.
    #
    # Aqui o caminho e percorrido de ponta a ponta: linha no BANCO ->
    # `_obter_criterios_ativos` -> prompt. O elo do WORKER (nao chamar a IA e
    # filtrar tudo) esta em `testar_e2e`, porque so la existe pipeline.
    print("\n9b. Categorias: os tres estados de `categorias_ativas` (P0.1)")

    # Cliente proprio, para nao interferir nos criterios da secao 8. As FKs
    # sao reais (BD-1), entao cliente e projetos precisam existir.
    db.add(Cliente(id=7, nome="Cliente das categorias"))
    db.flush()
    db.add(ProjetoCurso(id=70, cliente_id=7, nome="Curso sem categoria"))
    db.add(ProjetoCurso(id=71, cliente_id=7, nome="Curso que herda"))
    db.flush()

    # O cliente define duas; o projeto 70 desliga TODAS.
    db.add(CriterioQualidade(
        cliente_id=7, projeto_id=None,
        categorias_ativas=json.dumps(["Clareza", "Tom"]),
    ))
    db.add(CriterioQualidade(
        cliente_id=7, projeto_id=70, categorias_ativas=json.dumps([]),
    ))
    # Projeto 71 nao fala de categoria nenhuma: tem de HERDAR as duas.
    db.add(CriterioQualidade(cliente_id=7, projeto_id=71, tom="direto"))
    db.commit()

    c70 = _obter_criterios_ativos(db, projeto_id=70, cliente_id=7)
    c71 = _obter_criterios_ativos(db, projeto_id=71, cliente_id=7)

    checar(c70.get("categorias_ativas") == [],
           "lista VAZIA sobrepoe o nivel de cima e chega como [] ao worker",
           repr(c70.get("categorias_ativas")))
    checar("categorias_ativas" in c70,
           "e a chave EXISTE — some-la seria indistinguivel de nao configurado")
    checar(c71.get("categorias_ativas") == ["Clareza", "Tom"],
           "campo ausente no projeto continua HERDANDO do cliente",
           repr(c71.get("categorias_ativas")))

    # O prompt: montar com [] e erro de programacao, e falha ALTO. Se um
    # caminho futuro chegar aqui com lista vazia, tem de quebrar — e nao
    # reintroduzir em silencio o "vazio = todas" que este item fechou.
    try:
        _montar_system_prompt([], {"categorias_ativas": []})
        levantou = False
    except ValueError:
        levantou = True
    checar(levantou,
           "montar prompt com [] levanta ValueError em vez de listar todas")

    # E a lista com nomes validos continua filtrando, nao desligando.
    prompt_uma = _montar_system_prompt([], {"categorias_ativas": ["Clareza"]})
    checar("Clareza:" in prompt_uma and "Fluidez:" not in prompt_uma,
           "lista com um nome valido continua filtrando o bloco 2")

    # --- 10. Criterios entram no prompt sem quebrar quem nao usa ----------
    print("\n10. Bloco de criterios no prompt")
    p_sem = _montar_system_prompt([])
    p_vazio = _montar_system_prompt([], {})
    checar(p_sem == p_vazio,
           "criterio vazio produz prompt identico a nao passar criterio")
    checar("4. CRITERIOS DE QUALIDADE" not in p_sem,
           "sem criterio, o bloco 4 nem aparece")

    p_com = _montar_system_prompt([], {
        "tom": "direto e tecnico",
        "publico_alvo": "engenheiros",
        "instrucoes": "Prefira voz ativa.",
        "exemplos": [{"ruim": "foi realizado", "bom": "fizemos", "nota": "voz ativa"}],
    })
    checar("4. CRITERIOS DE QUALIDADE" in p_com, "com criterio, o bloco 4 aparece")
    for esperado in ("direto e tecnico", "engenheiros", "Prefira voz ativa.",
                     "EVITE: foi realizado", "PREFIRA: fizemos"):
        checar(esperado in p_com, f"o prompt carrega '{esperado}'")

    # --- 11. Regra efemera da revisao (RF-013) ----------------------------
    print("\n11. Regra efemera: precedencia e isolamento (RF-013)")
    admin = Usuario(id=1, email="admin@x", senha_hash="x",
                    role=RoleUsuario.ADMIN_GLOBAL, is_active=True)
    di = Usuario(id=2, email="di@x", senha_hash="x",
                 role=RoleUsuario.DI, is_active=True)
    db.add_all([admin, di])
    db.flush()
    rev_a = RevisaoSCORM(id=100, usuario_id=2, projeto_id=10,
                         nome_arquivo_original="a.zip", caminho_arquivo_temp="/tmp/a",
                         status=StatusRevisao.REVISANDO_IA)
    rev_b = RevisaoSCORM(id=101, usuario_id=2, projeto_id=10,
                         nome_arquivo_original="b.zip", caminho_arquivo_temp="/tmp/b",
                         status=StatusRevisao.REVISANDO_IA)
    db.add_all([rev_a, rev_b])
    db.commit()

    # O termo "Empregado" ja existe no catalogo (cliente e projeto 10).
    efemera = criar_regra(
        db, di, cliente_id=1, tipo=TipoRegra.TERMO_PROIBIDO, termo="Empregado",
        recomendacao="SO NESTA REVISAO", revisao_id=100,
    )
    checar(efemera.revisao_id == 100 and efemera.projeto_id is None,
           "regra efemera nasce presa a revisao, sem projeto_id")
    checar(efemera.criado_por_id == 2, "registra quem criou a regra")

    r_com = _obter_regras_ativas(db, projeto_id=10, cliente_id=1, revisao_id=100)
    alvo = [x for x in r_com if x["termo"] == "Empregado"]
    checar(len(alvo) == 1 and alvo[0]["recomendacao"] == "SO NESTA REVISAO",
           "a regra da REVISAO vence catalogo de projeto e de cliente", str(alvo))

    r_outra = _obter_regras_ativas(db, projeto_id=10, cliente_id=1, revisao_id=101)
    alvo_outra = [x for x in r_outra if x["termo"] == "Empregado"]
    checar(alvo_outra and alvo_outra[0]["recomendacao"] != "SO NESTA REVISAO",
           "a regra efemera NAO vaza para outra revisao", str(alvo_outra))

    r_sem = _obter_regras_ativas(db, projeto_id=10, cliente_id=1)
    checar(all(x["recomendacao"] != "SO NESTA REVISAO" for x in r_sem),
           "sem revisao no contexto, so o catalogo responde", str(r_sem))

    # --- 12. Validacao por perfil (RF-013) --------------------------------
    print("\n12. Validacao por perfil no cadastro (RF-013)")

    def esperar_http(codigo, descricao, fn):
        try:
            fn()
        except HTTPException as e:
            checar(e.status_code == codigo, descricao, f"veio {e.status_code}: {e.detail}")
            return
        checar(False, descricao, "nenhuma excecao foi levantada")

    esperar_http(403, "DI NAO cria regra permanente (403)", lambda: criar_regra(
        db, di, cliente_id=1, tipo=TipoRegra.TERMO_PROIBIDO,
        termo="Permanente", recomendacao="x"))

    permanente = criar_regra(
        db, admin, cliente_id=1, tipo=TipoRegra.TERMO_PROIBIDO,
        termo="AdminPermanente", recomendacao="ok")
    checar(permanente.revisao_id is None,
           "Admin cria regra de catalogo (persistente)")

    esperar_http(409, "termo repetido na MESMA revisao (409)", lambda: criar_regra(
        db, di, cliente_id=1, tipo=TipoRegra.TERMO_PROIBIDO,
        termo="Empregado", recomendacao="outra", revisao_id=100))

    esperar_http(422, "termo vazio (422)", lambda: criar_regra(
        db, admin, cliente_id=1, tipo=TipoRegra.TERMO_PROIBIDO,
        termo="   ", recomendacao="x"))

    esperar_http(404, "revisao inexistente (404)", lambda: criar_regra(
        db, di, cliente_id=1, tipo=TipoRegra.TERMO_PROIBIDO,
        termo="Z", recomendacao="x", revisao_id=9999))

    rev_a.status = StatusRevisao.CONCLUIDO
    db.commit()
    esperar_http(409, "revisao ja processada (409, em vez de aceitar sem efeito)",
                 lambda: criar_regra(
                     db, di, cliente_id=1, tipo=TipoRegra.TERMO_PROIBIDO,
                     termo="TardeDemais", recomendacao="x", revisao_id=100))

    # --- 13. Padrao da casa (RF-051) --------------------------------------
    # Feito por ultimo de proposito: regra da casa alcanca TODOS os clientes,
    # entao criar uma antes mudaria as contagens das secoes anteriores.
    print("\n13. Padrao da casa — alcance e precedencia (RF-051)")
    db.add(Cliente(id=9, nome="Cliente novo, sem regra propria"))
    db.flush()
    db.add(ProjetoCurso(id=90, cliente_id=9, nome="Curso do cliente 9"))
    db.commit()

    casa = criar_regra(
        db, admin, cliente_id=None, tipo=TipoRegra.PADRAO_ESCRITA,
        termo="CasaGeral", recomendacao="padrao Revvo")
    checar(casa.cliente_id is None, "regra da casa nasce sem cliente")

    r9 = _obter_regras_ativas(db, projeto_id=90, cliente_id=9)
    checar(any(x["termo"] == "CasaGeral" for x in r9),
           "regra da casa alcanca um cliente que nao tem regra propria", str(r9))

    # Precedencia normal: o cliente conhece o proprio vocabulario melhor.
    criar_regra(db, admin, cliente_id=9, tipo=TipoRegra.PADRAO_ESCRITA,
                termo="CasaGeral", recomendacao="o cliente 9 prefere assim")
    r9 = _obter_regras_ativas(db, projeto_id=90, cliente_id=9)
    alvo = [x for x in r9 if x["termo"] == "CasaGeral"]
    checar(len(alvo) == 1 and alvo[0]["recomendacao"] == "o cliente 9 prefere assim",
           "regra de CLIENTE vence a da casa (caso comum)", str(alvo))

    # --- 14. Regra da casa nao-negociavel (RF-051) ------------------------
    print("\n14. Regra nao-negociavel: inverte a precedencia e REGISTRA")
    criar_regra(db, admin, cliente_id=None, tipo=TipoRegra.PADRAO_ESCRITA,
                termo="Inclusividade", recomendacao="linguagem inclusiva",
                nao_negociavel=True)
    criar_regra(db, admin, cliente_id=9, tipo=TipoRegra.PADRAO_ESCRITA,
                termo="Inclusividade", recomendacao="TENTATIVA DE DESLIGAR")
    r9 = _obter_regras_ativas(db, projeto_id=90, cliente_id=9)
    alvo = [x for x in r9 if x["termo"] == "Inclusividade"]
    checar(len(alvo) == 1 and alvo[0]["recomendacao"] == "linguagem inclusiva",
           "a regra NAO-NEGOCIAVEL da casa vence a do cliente", str(alvo))
    checar(alvo and "conflito" in alvo[0],
           "o conflito e REGISTRADO junto da regra, nao decidido em silencio",
           str(alvo))
    if alvo and "conflito" in alvo[0]:
        conf = alvo[0]["conflito"]
        checar(conf["ignorada"] == "TENTATIVA DE DESLIGAR",
               "o conflito diz o que foi ignorado", str(conf))
        checar("cliente" in conf["nivel_ignorado"],
               "o conflito diz de que nivel veio o que foi ignorado", str(conf))
    # O snapshot leva o conflito junto, sem campo novo em lugar nenhum.
    checar("TENTATIVA DE DESLIGAR" in json.dumps(r9, ensure_ascii=False),
           "o conflito viaja para o snapshot (RF-041), auditavel depois")

    # --- 15. Cadastro do padrao da casa: so o Admin (RF-051) --------------
    print("\n15. Quem pode cadastrar o padrao da casa")
    esperar_http(403, "DI NAO cadastra regra da casa (403)", lambda: criar_regra(
        db, di, cliente_id=None, tipo=TipoRegra.PADRAO_ESCRITA,
        termo="TentativaDI", recomendacao="x"))
    esperar_http(422, "'nao_negociavel' fora da casa e recusado (422)",
                 lambda: criar_regra(
                     db, admin, cliente_id=9, tipo=TipoRegra.PADRAO_ESCRITA,
                     termo="NaoNegDeCliente", recomendacao="x",
                     nao_negociavel=True))
    esperar_http(409, "termo repetido no padrao da casa (409)", lambda: criar_regra(
        db, admin, cliente_id=None, tipo=TipoRegra.PADRAO_ESCRITA,
        termo="CasaGeral", recomendacao="duplicada"))

    # --- 16. Criterio de qualidade da casa (RF-051) -----------------------
    print("\n16. Criterio de qualidade no nivel da casa")
    db.add(CriterioQualidade(cliente_id=None, projeto_id=None,
                             tom="tom padrao da Revvo",
                             publico_alvo="publico corporativo"))
    db.commit()
    c9 = _obter_criterios_ativos(db, projeto_id=90, cliente_id=9)
    checar(c9.get("tom") == "tom padrao da Revvo",
           "criterio da casa alcanca cliente sem criterio proprio", str(c9))

    db.add(CriterioQualidade(cliente_id=9, projeto_id=None, tom="tom do cliente 9"))
    db.commit()
    c9 = _obter_criterios_ativos(db, projeto_id=90, cliente_id=9)
    checar(c9.get("tom") == "tom do cliente 9",
           "criterio de CLIENTE sobrepoe o da casa", str(c9))
    checar(c9.get("publico_alvo") == "publico corporativo",
           "campo nao preenchido pelo cliente e HERDADO da casa", str(c9))

    db.close()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
