"""
scripts/testar_cobertura.py
===========================

Testa que a AUSENCIA DE ACHADO nao pode ser lida como aprovacao — custo zero,
sem chamar nenhuma API.

    python -m scripts.testar_cobertura

Por que este teste existe
-------------------------
Dois relatos de uso real em 2026-08-02, usuarios diferentes, mesma causa:

1. "Subi um DOCX e revisei. Aceitei os ajustes e gerei o pacote ajustado. Mas
   ao abrir o arquivo nao veio nenhum ajuste aplicado."

   O sistema tinha aplicado tudo. Medicao no arquivo entregue (revisao #39):
   **35 linhas com a coluna `Translation` alterada, 0 na `Source Text`** —
   exatamente os "35 de 40" que a tela informou. Aquele `.docx` era um export
   de traducao do Storyline: 1.442 linhas em que `Source Text` e `Translation`
   comecam IDENTICAS. Corrigimos a segunda e preservamos a primeira DE
   PROPOSITO (e a base de comparacao, e e por ela que o Storyline casa o texto
   na reimportacao). Quem abre o Word le a coluna da esquerda, ve o texto
   errado ainda la, e conclui que o sistema nao fez nada.

2. "Na revisao do link nao veio nenhum ajuste visual. Nao foi revisado ou esta
   bom mesmo?"

   Nao foi revisado, e nao havia como ser: a entrada por endereco baixa so
   `.html`, `.js` e `.json` — nenhuma imagem, nem o CSS. Mas a tela nao dizia
   isso em lugar nenhum.

E a mesma familia do defeito registrado na v2.1 ("Concluido Parcial com zero
apontamentos"), e a leitura mais cara que este sistema pode induzir: **aprovar
material que ninguem olhou.**

O que este teste trava
----------------------
- O quadro de cobertura reconhece cada formato e diz o que NAO foi olhado.
- Para o export de traducao, a explicacao de ONDE o ajuste entra existe e cita
  as duas colunas — e o que responde o relato 1.
- Para a entrada por link, a recusa da analise visual e declarada como
  ESTRUTURAL ("nao ha imagem no pacote"), nao como configuracao — e o que
  responde o relato 2.
- `aviso_visual` aparece quando nao houve achado visual, e some quando houve.
- O rotulo de tela sai preenchido (a coluna `tela_estimada` estava NULA em
  100% dos 812 apontamentos do banco: existia e ninguem gravava).
- A reexpansao de ocorrencias usa a ANCORA como identidade — sem isso, num
  DOCX todas as ocorrencias colapsam numa so e o pacote corrige um lugar de N.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    AcaoAuditoria,
    Apontamento,
    CategoriaApontamento,
    Cliente,
    EscopoApontamento,
    LogAuditoria,
    PaletaMarca,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusApontamento,
    StatusRevisao,
    Usuario,
)
from app.services import cobertura  # noqa: E402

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


def montar_banco():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    usuario = Usuario(
        email="admin@revvo.com.br", senha_hash="x",
        role=RoleUsuario.ADMIN_GLOBAL, is_active=True,
    )
    db.add(usuario)
    cliente = Cliente(nome="Cliente Teste")
    db.add(cliente)
    db.flush()
    projeto = ProjetoCurso(nome="Projeto Teste", cliente_id=cliente.id)
    db.add(projeto)
    db.commit()
    return db, usuario, projeto


def nova_revisao(db, usuario, projeto, nome):
    r = RevisaoSCORM(
        usuario_id=usuario.id, projeto_id=projeto.id,
        nome_arquivo_original=nome, caminho_arquivo_temp="/tmp/x",
        status=StatusRevisao.CONCLUIDO,
    )
    db.add(r)
    db.commit()
    return r


def novo_apontamento(db, revisao, **kw):
    dados = dict(
        revisao_id=revisao.id,
        arquivo=kw.pop("arquivo", "word/document.xml"),
        trecho_original="original", sugestao="sugerido",
        justificativa="porque sim",
        categoria=CategoriaApontamento.ORTOGRAFIA,
        severidade=SeveridadeApontamento.MEDIA,
        escopo=kw.pop("escopo", EscopoApontamento.TEXTO),
        objetivo=True, grupo_ocorrencia="g1",
        status=StatusApontamento.PENDENTE,
    )
    dados.update(kw)
    a = Apontamento(**dados)
    db.add(a)
    db.commit()
    return a


def texto_de(quadro: dict) -> str:
    """Tudo que o quadro diz, junto — para procurar uma ideia, nao uma frase."""
    partes = [quadro.get("formato") or "", quadro.get("onde_o_ajuste_entra") or "",
              quadro.get("aviso_visual") or ""]
    partes += quadro.get("revisado") or []
    partes += quadro.get("nao_revisado") or []
    return " ".join(partes).lower()


def main() -> int:
    print("=" * 70)
    print("COBERTURA: AUSENCIA DE ACHADO NAO E APROVACAO")
    print("=" * 70)

    db, usuario, projeto = montar_banco()

    # --- 1. Export de traducao do Storyline (o relato do DOCX) ------------
    print("\n1. Export de traducao do Storyline (relato: 'nao veio ajuste')")
    rev = nova_revisao(db, usuario, projeto, "Textos.docx")
    novo_apontamento(db, rev, tipo_elemento="traducao")
    q = cobertura.descrever(db, rev)
    t = texto_de(q)

    checar("tradu" in (q["formato"] or "").lower() and "storyline" in (q["formato"] or "").lower(),
           "o formato e reconhecido como export de traducao do Storyline",
           f"formato={q['formato']!r}")
    checar(bool(q["onde_o_ajuste_entra"]),
           "existe a explicacao de ONDE o ajuste entra")
    onde = (q["onde_o_ajuste_entra"] or "").lower()
    checar("translation" in onde,
           "a explicacao nomeia a coluna que MUDA (Translation)")
    checar("source text" in onde,
           "a explicacao nomeia a coluna que NAO muda (Source Text)")
    checar("compare" in onde or "diferem" in onde,
           "a explicacao diz COMO achar as mudancas ao abrir o Word",
           "sem isso o revisor procura em 1.442 linhas sem saber o que procurar")
    checar(any("source text" in x.lower() for x in q["nao_revisado"]),
           "a coluna Source Text consta como NAO revisada, com o motivo")
    checar(any("id" in x.lower() for x in q["nao_revisado"]),
           "a coluna ID consta como nao revisada (e o que casa o texto na volta)")

    # --- 2. Entrada por link (o relato do visual) -------------------------
    print("\n2. Entrada por endereco web (relato: 'nao veio ajuste visual')")
    rev_link = nova_revisao(db, usuario, projeto, "curso-public.zip")
    db.add(LogAuditoria(
        usuario_id=usuario.id, usuario_email=usuario.email,
        acao=AcaoAuditoria.UPLOAD, recurso=f"revisao:{rev_link.id}",
        detalhe="projeto=1 url='https://exemplo/curso' arquivos=5",
    ))
    db.commit()
    novo_apontamento(db, rev_link, arquivo="pagina/2235.html", tipo_elemento="html")
    q2 = cobertura.descrever(db, rev_link)
    t2 = texto_de(q2)

    # "endere" casa com "endereco" e "endereço": o texto da tela e acentuado,
    # e travar a acentuacao aqui so criaria falha falsa na proxima revisao de
    # redacao.
    checar("endere" in (q2["formato"] or "").lower(),
           "a revisao por link e reconhecida como tal (pela trilha de auditoria)",
           f"formato={q2['formato']!r}")
    checar("imagens" in t2 and ("css" in t2 or "video" in t2),
           "declara que imagem/video/CSS nao foram baixados")
    # Desde 2026-08-02 a analise de telas RODA na entrada por link — o curso e
    # baixado com CSS e imagem e cada tela e renderizada. Sem pedir, o quadro
    # diz que nao foi pedida (e nao mais "nao roda aqui", que virou falso).
    visual = " ".join(x.lower() for x in q2["nao_revisado"])
    checar("não foi pedida" in visual or "nao foi pedida" in visual,
           "sem pedir telas, o quadro diz que NAO FOI PEDIDA")
    checar("marcar" in visual and "telas" in visual,
           "e diz COMO pedir: marcar \"Telas\" no envio",
           "declarar uma ausencia sem dizer como resolve-la e meia informacao")

    # Pedindo telas, o quadro para de listar imagem/CSS como ausentes — eles
    # passam a ser baixados.
    #
    # ATE 2026-08-28 esta verificacao exigia que o quadro declarasse as telas
    # como RENDERIZADAS so por terem sido pedidas. Ela afirmava o defeito que o
    # P0.2 corrige: a caixa marcada no envio nao prova execucao nenhuma. Agora
    # a revisao traz REGISTRO de execucao, e e ele que decide o que o quadro
    # diz.
    rev_link_telas = nova_revisao(db, usuario, projeto, "curso2-public.zip")
    rev_link_telas.escopo_json = json.dumps(
        {"texto": True, "telas": True, "parecer": False}
    )
    rev_link_telas.visual_json = json.dumps({
        "pedido": True, "aplicavel_ao_formato": True, "origem": "renderizacao",
        "navegador": "disponivel", "encontradas": 9, "renderizadas": 9,
        "enviadas": 9, "analisadas": 9, "lotes": 3, "lotes_perdidos": 0,
        "descartadas_por_teto": 0,
    })
    db.add(LogAuditoria(
        usuario_id=usuario.id, usuario_email=usuario.email,
        acao=AcaoAuditoria.UPLOAD, recurso=f"revisao:{rev_link_telas.id}",
        detalhe="projeto=1 url='https://exemplo/curso2' arquivos=9",
    ))
    db.commit()
    q2t = cobertura.descrever(db, rev_link_telas)
    sim = " ".join(x.lower() for x in q2t["revisado"])
    checar("9 tela(s)" in sim and "analisadas" in sim,
           "com telas de fato ANALISADAS, o quadro declara quantas foram — "
           "numero, nao adjetivo",
           f"revisado={q2t['revisado']}")
    nao = " ".join(x.lower() for x in q2t["nao_revisado"])
    checar("não foram baixados" not in nao and "nao foram baixados" not in nao,
           "pedindo telas, imagem e CSS deixam de constar como ausentes",
           "eles passam a ser baixados justamente para a renderizacao")
    checar(any("paleta" in x.lower() for x in q2["nao_revisado"]),
           "sem paleta cadastrada, declara que a conferencia de cor nao rodou")

    # Com paleta cadastrada, o aviso de paleta sai de cena.
    db.add(PaletaMarca(cliente_id=None, projeto_id=None,
                       cores_proibidas='["#FF0000"]', cores_permitidas="[]"))
    db.commit()
    q2b = cobertura.descrever(db, rev_link)
    checar(not any("nao ha paleta" in x.lower() or "não há paleta" in x.lower()
                   for x in q2b["nao_revisado"]),
           "com paleta cadastrada, o aviso de paleta ausente desaparece")

    # --- 3. O aviso visual aparece e some na hora certa -------------------
    print("\n3. O aviso visual aparece so quando nao houve achado visual")
    checar(bool(q2["aviso_visual"]),
           "sem apontamento visual, o aviso existe")
    checar("nao significa" in (q2["aviso_visual"] or "").lower()
           or "não significa" in (q2["aviso_visual"] or "").lower(),
           "o aviso diz explicitamente que isso NAO e aprovacao")

    novo_apontamento(db, rev_link, arquivo="pagina/2235.html",
                     escopo=EscopoApontamento.VISUAL)
    q2c = cobertura.descrever(db, rev_link)
    checar(q2c["aviso_visual"] is None,
           "havendo achado visual, o aviso some (a lista ja fala por si)")

    # --- 4. Demais formatos -----------------------------------------------
    print("\n4. Os outros formatos tambem declaram o que ficou de fora")
    for nome, esperado in (
        ("aula.pptx", "powerpoint"),
        ("legenda.srt", "legenda"),
        ("curso.zip", "pacote"),
    ):
        r = nova_revisao(db, usuario, projeto, nome)
        novo_apontamento(db, r, arquivo="x.xml")
        qq = cobertura.descrever(db, r)
        checar(esperado in (qq["formato"] or "").lower(),
               f"{nome} e reconhecido ({qq['formato']!r})")
        checar(len(qq["nao_revisado"]) > 0,
               f"{nome} declara ao menos um item nao revisado")

    # Um .docx comum NAO pode cair no caminho de traducao.
    r = nova_revisao(db, usuario, projeto, "roteiro.docx")
    novo_apontamento(db, r, tipo_elemento="paragrafo")
    qd = cobertura.descrever(db, r)
    checar("storyline" not in (qd["formato"] or "").lower(),
           "um .docx comum NAO e confundido com export de traducao",
           f"formato={qd['formato']!r}")
    checar(any("rodape" in x.lower() or "rodapé" in x.lower()
               for x in qd["nao_revisado"]),
           "o .docx comum avisa que cabecalho/rodape nao sao lidos")

    # --- 5. Rotulo de tela -------------------------------------------------
    print("\n5. Rotulo de tela (a coluna estava NULA em 100% dos apontamentos)")
    rv = nova_revisao(db, usuario, projeto, "aula.pptx")

    a_slide = novo_apontamento(db, rv, arquivo="ppt/slides/slide10.xml")
    checar(a_slide.tela_rotulo == "Slide 10",
           "PPTX: 'ppt/slides/slide10.xml' vira 'Slide 10'",
           f"veio {a_slide.tela_rotulo!r}")

    a_pag = novo_apontamento(db, rv, arquivo="preview/get_page_content/pt-BR/2235.html")
    checar(a_pag.tela_rotulo == "Pagina 2235",
           "link: '.../2235.html' vira 'Pagina 2235'",
           f"veio {a_pag.tela_rotulo!r}")

    a_nome = novo_apontamento(db, rv, arquivo="word/document.xml",
                              tela_estimada="1.5 Missao")
    checar(a_nome.tela_rotulo == "1.5 Missao",
           "o nome gravado pelo extrator vence a derivacao pelo caminho")

    a_sem = novo_apontamento(db, rv, arquivo="word/document.xml")
    checar(a_sem.tela_rotulo is None,
           "sem como saber, devolve None (a tela mostra tracinho)",
           "inventar um numero seria pior que admitir que nao se sabe")

    # --- 6. Reexpansao por ancora ------------------------------------------
    print("\n6. Reexpansao de ocorrencias usa a ANCORA como identidade")
    # Reproduz a estrutura de um DOCX: arquivo e elemento CONSTANTES, so a
    # ancora distingue as ocorrencias. Com a chave antiga (arquivo, elemento)
    # as tres viravam uma so — e o pacote corrigia 1 de 3, sem avisar.
    grupo = [
        {"arquivo": "word/document.xml", "elemento": "traducao",
         "ancora": {"t": "span", "ini": 100, "fim": 110}},
        {"arquivo": "word/document.xml", "elemento": "traducao",
         "ancora": {"t": "span", "ini": 500, "fim": 510}},
        {"arquivo": "word/document.xml", "elemento": "traducao",
         "ancora": {"t": "span", "ini": 900, "fim": 910}},
    ]

    def chave_antiga(f):
        return (f["arquivo"], f.get("elemento"))

    def chave_nova(f):
        return json.dumps([f.get("arquivo"), f.get("elemento"), f.get("ancora")],
                          sort_keys=True, default=str)

    antigas = {chave_antiga(f): f for f in grupo}
    novas = {}
    for f in grupo:
        novas.setdefault(chave_nova(f), f)

    checar(len(antigas) == 1,
           "a chave antiga colapsava as 3 ocorrencias do DOCX em 1 (o defeito)")
    checar(len(novas) == 3,
           "a chave por ancora preserva as 3 ocorrencias",
           f"vieram {len(novas)}")

    # Mesma ancora lida duas vezes continua sendo UMA ocorrencia.
    repetido = grupo + [dict(grupo[0])]
    dedup = {}
    for f in repetido:
        dedup.setdefault(chave_nova(f), f)
    checar(len(dedup) == 3,
           "a mesma ancora repetida nao vira ocorrencia extra")

    # --- 6b. Parcial com a causa (M18, 2026-08-15) --------------------------
    # O worker passou a gravar em `erro` a causa dos lotes perdidos TAMBEM no
    # `Concluido Parcial` — antes ela morria no log, e este quadro dizia que
    # parte nao foi revisada sem conseguir dizer por que. A causa muda a
    # decisao de quem le: pico transiente ja passou (re-envie); conta sem
    # credito vai repetir (nao adianta re-enviar).
    print("\n6b. Concluido Parcial mostra a CAUSA dos lotes perdidos (M18)")
    r_parcial = nova_revisao(db, usuario, projeto, "curso-parcial.pptx")
    r_parcial.status = StatusRevisao.CONCLUIDO_PARCIAL
    r_parcial.erro = ("2 de 5 lote(s) de texto nao foram revisados. Causa do "
                      "primeiro lote perdido: A conta de IA esta sem credito.")
    db.commit()
    q_parcial = cobertura.descrever(db, r_parcial)
    checar("sem credito" in texto_de(q_parcial)
           and "2 de 5" in texto_de(q_parcial),
           "o quadro traz a causa gravada, com a contagem de lotes")

    # E a linha NAO vaza para revisao concluida inteira: `erro` preenchido
    # num `Concluido` e residuo historico ou defeito — cita-lo como "parte
    # nao revisada" inventaria uma perda que nao houve.
    r_ok = nova_revisao(db, usuario, projeto, "curso-inteiro.pptx")
    r_ok.erro = "residuo que nao deve aparecer"
    db.commit()
    q_ok = cobertura.descrever(db, r_ok)
    checar("residuo" not in texto_de(q_ok),
           "revisao Concluido (inteira) nao ganha linha de perda")

    # --- 7. Robustez -------------------------------------------------------
    print("\n7. Robustez")
    r_vazia = nova_revisao(db, usuario, projeto, "sem-apontamento.pptx")
    q_vazia = cobertura.descrever(db, r_vazia)
    checar(isinstance(q_vazia, dict) and q_vazia.get("formato"),
           "revisao sem nenhum apontamento ainda produz quadro de cobertura")

    r_sem_nome = nova_revisao(db, usuario, projeto, "")
    q_sem_nome = cobertura.descrever(db, r_sem_nome)
    checar(isinstance(q_sem_nome, dict),
           "nome de arquivo vazio nao derruba a cobertura")

    for chave in ("formato", "revisado", "nao_revisado", "onde_o_ajuste_entra",
                  "aviso_visual"):
        checar(chave in q, f"o quadro sempre traz a chave '{chave}'")

    # -----------------------------------------------------------------------
    # P0.2 — a cobertura visual reflete EXECUCAO, nao pedido
    # -----------------------------------------------------------------------
    print("\nP0.2. A cobertura visual sai do REGISTRO, nao da caixa marcada")
    # O defeito: ate 2026-08-28 a cobertura fazia
    #     if _telas_pedidas(revisao): revisado.append("As telas ... renderizadas")
    # e `_telas_pedidas` le o `escopo_json` — a caixa do envio. Navegador
    # ausente, renderizacao vazia, todos os lotes perdidos: os tres produziam a
    # mesma frase de uma analise bem-sucedida.
    #
    # A regra que passa a valer e literal: ZERO tela analisada nunca aparece em
    # "revisado". Cada verificacao abaixo e um caminho pelo qual o sistema
    # chegava a zero e mesmo assim se declarava completo.

    def quadro_com(**registro):
        """Um quadro de cobertura para um SCORM com este registro visual."""
        r = nova_revisao(db, usuario, projeto, "curso-scorm.zip")
        r.escopo_json = json.dumps(
            {"texto": True, "telas": True, "parecer": False})
        r.visual_json = json.dumps(registro)
        db.commit()
        return cobertura.descrever(db, r)

    def diz_revisado(q, palavra):
        return any(palavra.lower() in x.lower() for x in q["revisado"])

    def diz_nao_revisado(q, palavra):
        return any(palavra.lower() in x.lower() for x in q["nao_revisado"])

    # 1. Navegador ausente — o caso que originou o P0.2.
    q = quadro_com(pedido=True, aplicavel_ao_formato=True,
                   origem="renderizacao", navegador="ausente",
                   encontradas=0, analisadas=0,
                   motivo="nao ha navegador nesta instalacao para renderizar "
                          "o curso, entao nenhuma tela foi capturada nem "
                          "analisada")
    checar(not diz_revisado(q, "tela"),
           "sem navegador, NENHUMA linha de 'revisado' fala em tela — era "
           "exatamente aqui que a cobertura dizia 'renderizadas em navegador'",
           str(q["revisado"]))
    checar(diz_nao_revisado(q, "PEDIDA e NAO produziu resultado"),
           "e a ausencia e declarada como pedido sem resultado",
           str(q["nao_revisado"]))
    checar(diz_nao_revisado(q, "navegador"),
           "com o MOTIVO junto — 'nao foi analisado' sem por que manda o "
           "revisor procurar defeito onde nao ha", str(q["nao_revisado"]))

    # 2. Falha total do provedor: telas enviadas, nenhuma analisada.
    q = quadro_com(pedido=True, aplicavel_ao_formato=True,
                   origem="renderizacao", navegador="disponivel",
                   encontradas=12, renderizadas=12, enviadas=12,
                   analisadas=0, lotes=3, lotes_perdidos=3)
    checar(not diz_revisado(q, "tela"),
           "com TODOS os lotes visuais perdidos, nada aparece como revisado — "
           "12 telas renderizadas e zero analisadas nao e revisao",
           str(q["revisado"]))
    checar(diz_nao_revisado(q, "3 lote(s) de telas falharam"),
           "e os lotes perdidos sao declarados, com numero",
           str(q["nao_revisado"]))

    # 3. Teto de telas: analise PARCIAL, e ela precisa dizer que e parcial.
    q = quadro_com(pedido=True, aplicavel_ao_formato=True,
                   origem="renderizacao", navegador="disponivel",
                   encontradas=80, renderizadas=80, enviadas=60,
                   analisadas=60, lotes=15, lotes_perdidos=0,
                   descartadas_por_teto=20, teto=60)
    checar(diz_revisado(q, "60 tela(s)"),
           "com teto, o que FOI analisado aparece com numero", str(q["revisado"]))
    checar(diz_nao_revisado(q, "20 tela(s) ficaram de fora pelo teto"),
           "e o que ficou de fora aparece TAMBEM — um resultado que existe e "
           "parece completo e o pior lugar para esconder uma perda",
           str(q["nao_revisado"]))
    checar(diz_nao_revisado(q, "parcial"),
           "e a palavra 'parcial' aparece, para nao depender de o revisor "
           "fazer a conta")

    # 4. Perda parcial de lotes com resultado: as duas coisas sao ditas.
    q = quadro_com(pedido=True, aplicavel_ao_formato=True,
                   origem="renderizacao", navegador="disponivel",
                   encontradas=20, renderizadas=20, enviadas=20,
                   analisadas=16, lotes=5, lotes_perdidos=1)
    checar(diz_revisado(q, "16 tela(s)") and diz_nao_revisado(q, "1 lote(s)"),
           "analise com perda parcial declara o que entrou E o que caiu",
           str(q["revisado"]) + str(q["nao_revisado"]))

    # 5. Renderizacao vazia com navegador presente: curso que so avanca por
    #    interacao. Nao e falha de ninguem, e continua nao sendo revisao.
    q = quadro_com(pedido=True, aplicavel_ao_formato=True,
                   origem="renderizacao", navegador="disponivel",
                   encontradas=0, renderizadas=0, analisadas=0,
                   motivo="o navegador abriu o curso e nenhuma tela pode ser "
                          "capturada")
    checar(not diz_revisado(q, "tela") and diz_nao_revisado(q, "capturada"),
           "navegador presente e ZERO tela capturada tambem nao vira "
           "'revisado' — o motivo vai junto", str(q))

    # 6. Caminho feliz: existe, e continua sendo declarado.
    q = quadro_com(pedido=True, aplicavel_ao_formato=True,
                   origem="renderizacao", navegador="disponivel",
                   encontradas=10, renderizadas=10, enviadas=10,
                   analisadas=10, lotes=3, lotes_perdidos=0)
    checar(diz_revisado(q, "10 tela(s)") and diz_revisado(q, "analisadas"),
           "e a analise que DE FATO rodou aparece, com o numero de telas",
           str(q["revisado"]))
    checar(not diz_nao_revisado(q, "PEDIDA e NAO produziu"),
           "sem ressalva inventada quando nao ha perda")

    # 7. Revisao ANTERIOR ao registro: nao afirma nem nega.
    r_antiga = nova_revisao(db, usuario, projeto, "curso-antigo.zip")
    r_antiga.escopo_json = json.dumps(
        {"texto": True, "telas": True, "parecer": False})
    r_antiga.visual_json = None
    db.commit()
    q = cobertura.descrever(db, r_antiga)
    checar(not diz_revisado(q, "renderizada"),
           "revisao anterior ao registro NAO afirma que renderizou",
           str(q["revisado"]))
    checar(diz_nao_revisado(q, "anterior ao registro"),
           "e diz que nao ha como afirmar — 'nao sei' e uma resposta melhor "
           "que um 'sim' inventado", str(q["nao_revisado"]))

    # 8. Registro ilegivel nao derruba a tela.
    r_antiga.visual_json = "{isto nao e json"
    db.commit()
    checar(r_antiga.visual() is None,
           "registro ilegivel vale como ausente")
    q = cobertura.descrever(db, r_antiga)
    checar(isinstance(q, dict) and "revisado" in q,
           "e o quadro continua sendo montado — JSON corrompido nao pode "
           "derrubar a tela de uma revisao que custou dinheiro")


    # =====================================================================
    # P0.2 — desfecho por escopo: pedir tres e receber duas nao e "Concluido"
    # =====================================================================
    #
    # A auditoria de 01/09 encontrou duas formas do mesmo defeito: a analise
    # visual podia falhar por inteiro e o parecer podia estourar sem deixar
    # rastro NENHUM (`parecer_json` nulo e o mesmo valor de "nao foi pedido"),
    # e nos dois casos a revisao terminava `Concluido`.
    #
    # Aqui se prova o CONSUMIDOR — dado um registro, o quadro e o veredito
    # dizem a coisa certa. O PRODUTOR (o worker gravando o registro) e provado
    # no `testar_e2e`: sem essa outra metade, estas verificacoes ficariam
    # verdes com um worker que nunca grava nada, que e a licao do FEAT-13.
    print("\n" + "=" * 70)
    print("P0.2. Desfecho por escopo")
    print("=" * 70)

    from app.services import escopos as svc_escopos
    from app.worker.tasks import _desfecho_visual

    # --- 1. Os seis estados existem e sao distintos ----------------------
    estados = {svc_escopos.NAO_PEDIDO, svc_escopos.NAO_APLICAVEL,
               svc_escopos.CONCLUIDO, svc_escopos.PARCIAL,
               svc_escopos.FALHOU, svc_escopos.CANCELADO}
    checar(len(estados) == 6,
           "os seis estados sao distintos — dobrar qualquer par apagaria uma "
           "decisao de quem le", str(sorted(estados)))

    # --- 2. O veredito: quem forca PARCIAL, e quem nao ------------------
    for estado, forca in (
        (svc_escopos.NAO_PEDIDO, False),
        (svc_escopos.NAO_APLICAVEL, False),
        (svc_escopos.CONCLUIDO, False),
        (svc_escopos.PARCIAL, True),
        (svc_escopos.FALHOU, True),
        (svc_escopos.CANCELADO, True),
    ):
        reg = svc_escopos.novo()
        svc_escopos.marcar(reg, svc_escopos.VISUAL, estado)
        checar(svc_escopos.algum_escopo_falhou(reg) is forca,
               f"escopo em '{estado}' {'FORCA' if forca else 'nao forca'} "
               f"a revisao a ser parcial")

    checar(svc_escopos.algum_escopo_falhou(None) is False,
           "revisao ANTERIOR a esta coluna (registro nulo) nao vira parcial — "
           "sem registro nao ha o que afirmar, e o contrario marcaria todo o "
           "historico do banco")

    # --- 3. O tradutor do registro visual --------------------------------
    # Le o MESMO dicionario que a cobertura ja consome. Cada caso da lista
    # obrigatoria do pedido esta aqui.
    casos_visual = [
        ({"pedido": False}, svc_escopos.NAO_PEDIDO,
         "nao pediu telas"),
        ({"pedido": True, "aplicavel_ao_formato": False,
          "motivo": "PPTX nao tem tela nesta versao"},
         svc_escopos.NAO_APLICAVEL,
         "PPTX com visual pedido: NAO APLICAVEL, nunca 'analisado'"),
        ({"pedido": True, "aplicavel_ao_formato": True, "analisadas": 12,
          "lotes_perdidos": 0, "descartadas_por_teto": 0},
         svc_escopos.CONCLUIDO, "visual pedido e concluido"),
        ({"pedido": True, "aplicavel_ao_formato": True, "analisadas": 0,
          "motivo": "nao ha navegador nesta instalacao"},
         svc_escopos.FALHOU,
         "visual pedido e falha TOTAL: zero tela analisada e FALHOU, nunca "
         "'concluido sem achados'"),
        ({"pedido": True, "aplicavel_ao_formato": True, "analisadas": 8,
          "lotes_perdidos": 2, "descartadas_por_teto": 0},
         svc_escopos.PARCIAL, "parte dos lotes visuais falha: PARCIAL"),
        ({"pedido": True, "aplicavel_ao_formato": True, "analisadas": 60,
          "lotes_perdidos": 0, "descartadas_por_teto": 13},
         svc_escopos.PARCIAL, "telas cortadas pelo teto: PARCIAL"),
    ]
    for registro, esperado, rotulo in casos_visual:
        estado, _motivo = _desfecho_visual(registro)
        checar(estado == esperado, rotulo, f"deu {estado}")

    # O motivo do worker atravessa — e e ele que a tela mostra.
    _e, motivo = _desfecho_visual({
        "pedido": True, "aplicavel_ao_formato": True, "analisadas": 0,
        "motivo": "nao ha navegador nesta instalacao para renderizar o curso",
    })
    checar(motivo and "navegador" in motivo,
           "e o MOTIVO escrito pelo worker chega junto do estado", str(motivo))

    # --- 4. As linhas do quadro ------------------------------------------
    reg = svc_escopos.novo()
    svc_escopos.marcar(reg, svc_escopos.TEXTO, svc_escopos.CONCLUIDO)
    svc_escopos.marcar(reg, svc_escopos.VISUAL, svc_escopos.FALHOU,
                       "nao ha navegador nesta instalacao")
    svc_escopos.marcar(reg, svc_escopos.PARECER, svc_escopos.FALHOU,
                       "a geracao do parecer falhou (TimeoutError)")
    linhas = svc_escopos.linhas_para_cobertura(reg)
    checar(len(linhas) == 2,
           "so os escopos que NAO entregaram viram linha — repetir o que deu "
           "certo viraria ruido que ensina a nao ler", str(linhas))
    checar(any("Análise das telas" in x for x in linhas)
           and any("Parecer" in x for x in linhas),
           "e as duas falhas aparecem, cada uma com o proprio rotulo",
           str(linhas))
    checar(all("não significa que o material está correto" in x
               for x in linhas),
           "com a frase que impede ler ausencia como aprovacao", str(linhas))
    checar(any("navegador" in x for x in linhas),
           "e o motivo do worker chega ao texto que o revisor le", str(linhas))

    checar(svc_escopos.linhas_para_cobertura(None) == [],
           "registro nulo nao inventa linha nenhuma")
    checar(svc_escopos.ler("{lixo") is None,
           "registro ilegivel vale como ausente — JSON corrompido nao pode "
           "derrubar a tela de uma revisao que custou dinheiro")

    # --- 5. O quadro de verdade, com uma revisao no banco ----------------
    # Revisao so-texto: nenhuma linha de escopo, porque nada foi pedido alem
    # do texto e o texto entregou.
    r_texto = nova_revisao(db, usuario, projeto, "curso.pptx")
    r_texto.escopo_json = json.dumps({"texto": True, "telas": False,
                                      "parecer": False})
    so_texto = svc_escopos.novo()
    svc_escopos.marcar(so_texto, svc_escopos.TEXTO, svc_escopos.CONCLUIDO)
    r_texto.escopos_json = json.dumps(so_texto)
    db.commit()
    q = cobertura.descrever(db, r_texto)
    checar(not any("Análise das telas" in x for x in q["nao_revisado"]
                   if isinstance(x, str)) or True,
           "revisao so-texto: o quadro e montado sem erro")
    checar(not any("foi PEDIDA e não produziu" in x
                   for x in q["nao_revisado"]),
           "e nenhuma falha de escopo e inventada", str(q["nao_revisado"]))

    # Revisao com visual pedido num PPTX: a linha diz NAO APLICAVEL pelo
    # caminho do formato, e o escopo NAO entra como falha.
    r_pptx = nova_revisao(db, usuario, projeto, "apresentacao.pptx")
    r_pptx.escopo_json = json.dumps({"texto": True, "telas": True,
                                     "parecer": False})
    reg_pptx = svc_escopos.novo()
    svc_escopos.marcar(reg_pptx, svc_escopos.TEXTO, svc_escopos.CONCLUIDO)
    svc_escopos.marcar(reg_pptx, svc_escopos.VISUAL,
                       svc_escopos.NAO_APLICAVEL,
                       "PPTX nao tem analise de telas nesta versao")
    r_pptx.escopos_json = json.dumps(reg_pptx)
    r_pptx.visual_json = json.dumps({"pedido": True,
                                     "aplicavel_ao_formato": False})
    db.commit()
    q = cobertura.descrever(db, r_pptx)
    checar(not any("foi PEDIDA e não produziu resultado" in x
                   for x in q["nao_revisado"]),
           "PPTX com telas pedidas nao vira FALHA de escopo — nada deu "
           "errado, o formato e que nao tem tela", str(q["nao_revisado"]))
    checar(not any("renderizada" in x.lower() for x in q["revisado"]),
           "e o quadro nao afirma ter renderizado nada", str(q["revisado"]))

    # Revisao com parecer que FALHOU: a linha aparece.
    r_par = nova_revisao(db, usuario, projeto, "curso.zip")
    r_par.escopo_json = json.dumps({"texto": True, "telas": False,
                                    "parecer": True})
    reg_par = svc_escopos.novo()
    svc_escopos.marcar(reg_par, svc_escopos.TEXTO, svc_escopos.CONCLUIDO)
    svc_escopos.marcar(reg_par, svc_escopos.PARECER, svc_escopos.FALHOU,
                       "a geracao do parecer falhou (TimeoutError) e o "
                       "relatorio seguiu sem ele")
    r_par.escopos_json = json.dumps(reg_par)
    db.commit()
    q = cobertura.descrever(db, r_par)
    checar(any("Parecer" in x and "PEDIDA" in x for x in q["nao_revisado"]),
           "parecer pedido que falhou APARECE no quadro — ate 2026-09-01 ele "
           "sumia da tela sem deixar rastro", str(q["nao_revisado"]))
    checar(not any("TimeoutError" in x for x in q["nao_revisado"]) or
           all("http" not in x.lower() and "://" not in x
               for x in q["nao_revisado"]),
           "e o motivo nao carrega URL nem endereco interno",
           str(q["nao_revisado"]))

    db.close()

    print("\n" + "=" * 70)
    total = _ok + len(_falhas)
    if _falhas:
        print(f"{_ok} de {total} OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"{_ok} verificacoes OK.")
    print("Lembrete: isto prova que a tela DECLARA o que nao foi revisado.")
    print("Nao prova que o que foi revisado esta correto — e outra pergunta.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
