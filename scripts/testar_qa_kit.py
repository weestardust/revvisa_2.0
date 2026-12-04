"""
scripts/testar_qa_kit.py
========================

Testa as rotas do modulo de QA (Revvisa 2.0, QA-2) de ponta a ponta, do jeito
que o kit do analista as usa — custo zero, banco e pastas descartaveis.

    python -m scripts.testar_qa_kit

O que este teste trava
----------------------
1. Pedido: quem tem acesso ao projeto cria; o RQ e guardado; a revisao do
   Revvisa passa a mostrar o QA como "aguardando". Quem NAO tem acesso ao
   projeto nao ve o pedido (404, como as revisoes).
2. O `.bat`: leva endereco, numero e token; o banco guarda so o HASH.
3. Token: sem token, token errado, token de outro pedido, token substituido
   e token ja usado sao recusados com 401 e mensagem que diz o que fazer.
4. O caminho do kit: pacote (inicia o QA), RQ, andamento, prints e resultado.
   Resultado fora do formato e recusado sem gravar nada.
5. Depois do resultado: QA concluido, nota gravada, escopo QA "concluido" na
   revisao, e a rodada seguinte do mesmo PMF recebe a rodada anterior.
6. Triagem: aceitar/recusar com motivo, RQ, conferir a mao, concluir e
   reabrir; prints com acesso pelo projeto e 410 quando expiram; os achados
   recusados voltam ao kit como falsos alarmes do cliente.
7. O kit continua igual: os caminhos sao os da ferramenta de QA anterior.
"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMP = tempfile.mkdtemp(prefix="testar_qa_kit_")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TMP, "app.db").replace("\\", "/")
os.environ["SCORM_TEMP_DIR"] = os.path.join(_TMP, "arquivos")
os.environ.pop("QA_API_PUBLICA", None)

import json  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.api.dependencies import get_current_active_user  # noqa: E402
from app.db.database import Base, get_db  # noqa: E402
from app.db.models import (  # noqa: E402
    Cliente, ExecucaoQA, ProjetoCurso, RevisaoQA, RevisaoSCORM, RoleUsuario,
    StatusRevisao, Usuario, UsuarioProjeto,
)
from app.main import app  # noqa: E402
from app.services import escopos  # noqa: E402
from app.services import qa as svc_qa  # noqa: E402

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


PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
       b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f"
       b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")

RESULTADO = {
    "curso": {"titulo": "Integracao de Seguranca"},
    "data": "2026-12-03",
    "rq": {"fonte": "RQ-beta.pdf", "itens": [
        {"id": "1", "pedido": "Trocar a cor do botao", "status": "aplicado"},
        {"id": "2", "pedido": "Corrigir o titulo", "status": "nao_aplicado", "diverge": True},
    ]},
    "achados": [
        {"titulo": "Botao Avancar nao responde na tela 4", "gravidade": "alta",
         "responsavel": "DG", "local": "Tela 4", "evidencia": "tela-04.png"},
        {"titulo": "Contraste baixo no rodape", "gravidade": "media", "descricao": ""},
    ],
    "conferir_a_mao": ["Link externo bloqueado para robo"],
    "nota": {"criterios": {"rq": 7.5, "funcionalidade": 7.0}, "final": 8.1},
    "resumo": {},
}


def montar():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    qa_user = Usuario(email="ana@exemplo.com", senha_hash="x",
                      role=RoleUsuario.EQUIPE_REVISAO, is_active=True)
    estranho = Usuario(email="outro@exemplo.com", senha_hash="x",
                       role=RoleUsuario.DI, is_active=True)
    cliente = Cliente(nome="Energia Ficticia")
    db.add_all([qa_user, estranho, cliente])
    db.flush()
    projeto = ProjetoCurso(nome="Integracao de Seguranca", cliente_id=cliente.id)
    db.add(projeto)
    db.flush()
    db.add(UsuarioProjeto(usuario_id=qa_user.id, projeto_id=projeto.id))
    revisao = RevisaoSCORM(
        usuario_id=qa_user.id, projeto_id=projeto.id,
        nome_arquivo_original="curso.zip", caminho_arquivo_temp="/tmp/c.zip",
        status=StatusRevisao.CONCLUIDO, escopo_json='{"texto": true, "qa": true}',
    )
    db.add(revisao)
    db.commit()
    return db, qa_user, estranho, projeto, revisao


def main() -> int:
    print("=" * 70)
    print("MODULO DE QA — ROTAS DAS TELAS, DO KIT E DA TRIAGEM (QA-2, QA-3)")
    print("=" * 70)

    db, qa_user, estranho, projeto, revisao = montar()
    quem = {"u": qa_user}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: quem["u"]
    c = TestClient(app)

    # --- 1. Pedido ----------------------------------------------------------
    print("\n1. Pedido de QA")
    r = c.post("/api/v1/qa/pedidos", data={
        "projeto_id": projeto.id, "revisao_id": revisao.id, "pmf": "4120",
        "link_curso": "https://exemplo.com/curso", "etapa_projeto": "beta",
        "fora_de_proposito": "Video da tela 9\nQuiz final",
    }, files={"rq": ("RQ-beta.pdf", b"%PDF-1.4 rq ficticio", "application/pdf")})
    checar(r.status_code == 201, "quem tem acesso ao projeto cria o pedido", r.text[:200])
    pedido = r.json()
    qa_id = pedido.get("id")
    checar(pedido.get("situacao") == "aguardando" and pedido.get("rq_nome_arquivo") == "RQ-beta.pdf",
           "nasce 'aguardando', com o RQ guardado")
    db.expire_all()
    reg = escopos.ler(db.get(RevisaoSCORM, revisao.id).escopos_json) or {}
    checar(reg.get("qa", {}).get("estado") == escopos.AGUARDANDO,
           "a revisao do Revvisa passa a mostrar o QA como 'aguardando'", f"{reg}")
    r = c.post("/api/v1/qa/pedidos", data={"projeto_id": projeto.id,
                                           "link_curso": "javascript:alert(1)"})
    checar(r.status_code == 422, "link que nao e http(s) e recusado", r.text[:200])
    r = c.post("/api/v1/qa/pedidos", data={"projeto_id": projeto.id, "revisao_id": revisao.id,
                                           "link_curso": "https://exemplo.com/x"})
    checar(r.status_code == 409, "segundo pedido para a mesma revisao e recusado")

    quem["u"] = estranho
    checar(c.get(f"/api/v1/qa/pedidos/{qa_id}").status_code == 404,
           "quem nao tem acesso ao projeto nao ve o pedido (404)")
    checar(c.get("/api/v1/qa/pedidos").json() == [],
           "e a lista dele vem vazia")
    quem["u"] = qa_user

    # --- 2. O .bat ----------------------------------------------------------
    print("\n2. O arquivo .bat")
    r = c.post(f"/api/v1/qa/pedidos/{qa_id}/execucao")
    checar(r.status_code == 200, "gera o .bat", r.text[:200])
    bat = r.json()["bat"]
    token = next(l.split("=", 1)[1].rstrip('"') for l in bat.splitlines()
                 if l.startswith('set "QA_TOKEN='))
    checar('set "QA_API=http://testserver/api/v1/qa"' in bat
           and f'set "QA_REVISAO={qa_id}"' in bat and "/qa-curso revisao" in bat,
           "o .bat leva endereco da API, numero e o comando /qa-curso")
    checar(db.scalar(select(ExecucaoQA).where(ExecucaoQA.token_hash == token)) is None,
           "o banco nao guarda o token em claro, so o hash")

    # --- 3. Token -----------------------------------------------------------
    print("\n3. O token do .bat")
    base = f"/api/v1/qa/kit/revisoes/{qa_id}"
    h = {"Authorization": f"Bearer {token}"}
    checar(c.get(f"{base}/pacote").status_code == 401, "sem token: 401")
    checar(c.get(f"{base}/pacote", headers={"Authorization": "Bearer errado"}).status_code == 401,
           "token errado: 401")
    checar(c.get(f"/api/v1/qa/kit/revisoes/{qa_id + 99}/pacote", headers=h).status_code == 401,
           "token deste pedido nao abre outro pedido: 401")

    # --- 4. Caminho do kit --------------------------------------------------
    print("\n4. O caminho do kit")
    r = c.get(f"{base}/pacote", headers=h)
    checar(r.status_code == 200, "pacote: 200", r.text[:200])
    p = r.json()
    checar(p["revisao"]["link"] == "https://exemplo.com/curso" and p["revisao"]["codigo"] == "4120"
           and p["revisao"]["pendencias"] == ["Video da tela 9", "Quiz final"]
           and p["rq"] == {"nome": "RQ-beta.pdf"},
           "pacote traz link, PMF, o que falta de proposito e o RQ", json.dumps(p)[:300])
    checar(c.get(f"/api/v1/qa/pedidos/{qa_id}").json()["situacao"] == "em_andamento",
           "a primeira busca poe o QA 'em andamento'")
    r = c.get(f"{base}/rq", headers=h)
    checar(r.status_code == 200 and r.content == b"%PDF-1.4 rq ficticio", "RQ baixa igual ao enviado")
    r = c.post(f"{base}/progresso", headers=h, json={"etapa": "Abrir o curso",
                                                     "mensagem": "57 telas liberadas"})
    checar(r.status_code == 204, "andamento: 204")
    ped = c.get(f"/api/v1/qa/pedidos/{qa_id}").json()
    checar(ped["etapa_atual"] == "Abrir o curso"
           and any(e["texto"] == "57 telas liberadas" for e in ped["eventos"]),
           "o andamento aparece no pedido, ao vivo")
    r = c.post(f"{base}/arquivos", headers=h, files=[("arquivos", ("tela-04.png", PNG, "image/png"))])
    checar(r.status_code == 200 and r.json()["salvos"] == [{"nome": "tela-04.png"}], "print salvo")
    r = c.post(f"{base}/arquivos", headers=h, files=[("arquivos", ("nota.txt", b"x", "text/plain"))])
    checar(r.status_code == 400, "arquivo que nao e imagem e recusado")

    # Substituir o .bat no meio: o antigo para de valer, o novo continua.
    token_velho = token
    bat2 = c.post(f"/api/v1/qa/pedidos/{qa_id}/execucao").json()["bat"]
    token = next(l.split("=", 1)[1].rstrip('"') for l in bat2.splitlines()
                 if l.startswith('set "QA_TOKEN='))
    h = {"Authorization": f"Bearer {token}"}
    r = c.get(f"{base}/pacote", headers={"Authorization": f"Bearer {token_velho}"})
    checar(r.status_code == 401 and "substituído" in r.json()["detail"],
           ".bat substituido: o antigo recebe 401 dizendo para usar o ultimo")
    checar(c.get(f"{base}/pacote", headers=h).status_code == 200, "o novo .bat continua o QA")

    r = c.post(f"{base}/resultado", headers=h, json={"achados": "isto nao e lista"})
    checar(r.status_code == 400, "resultado fora do formato: 400", r.text[:200])
    checar(c.get(f"/api/v1/qa/pedidos/{qa_id}").json()["situacao"] == "em_andamento",
           "e nada foi gravado")
    r = c.post(f"{base}/resultado", headers=h, json=RESULTADO)
    checar(r.status_code == 200 and r.json()["nota"] == 8.1 and r.json()["achados"] == 2,
           "resultado valido: nota 8,1 e 2 achados", r.text[:200])

    # --- 5. Depois do resultado --------------------------------------------
    print("\n5. Depois do resultado")
    ped = c.get(f"/api/v1/qa/pedidos/{qa_id}").json()
    checar(ped["situacao"] == "concluido" and ped["nota_final"] == 8.1,
           "QA concluido com a nota gravada")
    checar(ped["resumo"]["impedem_publicacao"] == 1 and ped["resumo"]["divergencias"] == 1
           and ped["resumo"]["aplicados"] == 1 and ped["resumo"]["conferir_a_mao"] == 1,
           "resumo conta o que impede publicacao, divergencias, RQ e itens a mao",
           f"{ped['resumo']}")
    db.expire_all()
    reg = escopos.ler(db.get(RevisaoSCORM, revisao.id).escopos_json) or {}
    checar(reg.get("qa", {}).get("estado") == escopos.CONCLUIDO,
           "a revisao do Revvisa mostra o QA 'concluido'")
    r = c.post(f"{base}/progresso", headers=h, json={"etapa": "x"})
    checar(r.status_code == 401 and "já foi enviado" in r.json()["detail"],
           "o token usado nao vale mais (401, 'resultado ja enviado')")
    checar(c.post(f"/api/v1/qa/pedidos/{qa_id}/execucao").status_code == 409,
           "QA concluido nao gera outro .bat (409)")
    checar(c.post(f"/api/v1/qa/pedidos/{qa_id}/cancelar").status_code == 409,
           "QA concluido nao pode ser cancelado (409)")

    # --- 6. Triagem (QA-3) --------------------------------------------------
    print("\n6. Triagem: quem revisa valida o que a IA achou")
    p = f"/api/v1/qa/pedidos/{qa_id}"
    checar([a["decisao"] for a in ped["achados"]] == ["pendente", "pendente"]
           and len(ped["rq_itens"]) == 2 and len(ped["conferir"]) == 1,
           "o resultado vira linhas: 2 achados pendentes, 2 pedidos do RQ, 1 item a mao")
    checar(ped["achados"][0]["print"] == "tela-04.png" and ped["achados"][1]["print"] is None,
           "o achado com print aponta o arquivo; o sem print, nada")
    checar(ped["triagem"]["achados_pendentes"] == 2 and ped["nota"]["criterios"]["rq"] == 7.5,
           "a contagem da triagem e os criterios da nota vem no pedido")
    r = c.get(f"{p}/prints/tela-04.png")
    checar(r.status_code == 200 and r.content == PNG and "private" in r.headers.get("cache-control", ""),
           "o print abre para quem tem acesso, sem cache compartilhado")
    checar(c.get(f"{p}/prints/..%2F..%2Fsegredo.png").status_code == 404,
           "nome de print com caminho e recusado (404)")
    quem["u"] = estranho
    checar(c.get(f"{p}/prints/tela-04.png").status_code == 404,
           "quem nao tem acesso ao projeto nao ve o print (404)")
    checar(c.put(f"{p}/achados/1", json={"decisao": "aceito"}).status_code == 404,
           "nem decide achado (404)")
    quem["u"] = qa_user

    r = c.post(f"{p}/validacao/concluir")
    checar(r.status_code == 409 and "2 achados para decidir" in r.json()["detail"]
           and "1 item para conferir" in r.json()["detail"],
           "concluir com pendencias: 409 dizendo o que falta", r.text[:200])
    r = c.put(f"{p}/achados/2", json={"decisao": "recusado", "motivo": "ok"})
    checar(r.status_code == 422, "recusar sem motivo (menos de 5 letras): 422")
    r = c.put(f"{p}/achados/1", json={"decisao": "aceito"})
    checar(r.status_code == 200 and r.json()["achados"][0]["decidido_por_email"] == "ana@exemplo.com",
           "aceitar grava quem decidiu")
    r = c.put(f"{p}/achados/2", json={"decisao": "recusado",
                                       "motivo": "O rodape segue o manual de marca do cliente"})
    checar(r.status_code == 200 and r.json()["achados"][1]["motivo"].startswith("O rodape"),
           "recusar com motivo grava o motivo")
    checar(c.put(f"{p}/achados/9", json={"decisao": "aceito"}).status_code == 404,
           "achado que nao existe: 404")
    checar(c.put(f"{p}/achados/1", json={"decisao": "talvez"}).status_code == 422,
           "decisao fora da lista: 422")
    checar(c.put(f"{p}/rq/2", json={"decisao": "discordo"}).status_code == 422,
           "discordar do RQ sem dizer o que o QA leu errado: 422")
    r = c.put(f"{p}/rq/2", json={"decisao": "discordo", "motivo": "O titulo ja foi trocado na tela 2"})
    checar(r.status_code == 200 and r.json()["triagem"]["rq_discordo"] == 1, "discordar com motivo grava")
    checar(c.put(f"{p}/conferir/0", json={"situacao": "problema"}).status_code == 422,
           "marcar problema sem descrever: 422")
    r = c.put(f"{p}/conferir/0", json={"situacao": "problema", "nota": "O link abre pagina 404"})
    checar(r.status_code == 200 and r.json()["conferir"][0]["situacao"] == "problema",
           "conferencia a mao marcada como problema, com a nota")

    r = c.post(f"{p}/validacao/concluir")
    checar(r.status_code == 200 and r.json()["validado_por_email"] == "ana@exemplo.com",
           "sem pendencias, a validacao conclui e grava quem concluiu", r.text[:200])
    checar(any("1 aceito, 1 recusado, 1 problema" in e["texto"] for e in r.json()["eventos"]),
           "o historico registra o placar da validacao")
    checar(c.put(f"{p}/achados/1", json={"decisao": "recusado", "motivo": "mudei de ideia"}).status_code == 409,
           "validacao concluida trava as decisoes (409)")
    r = c.post(f"{p}/validacao/reabrir")
    checar(r.status_code == 200 and r.json()["validado_em"] is None, "reabrir destrava")
    checar(c.get(f"{p}/relatorio").status_code == 409 and r.json()["parecer"] is None,
           "sem validacao concluida nao ha relatorio (409) nem parecer")
    checar(c.put(f"{p}/achados/1", json={"decisao": "pendente"}).status_code == 200
           and c.post(f"{p}/validacao/concluir").status_code == 409,
           "depois de reabrir, voltar um achado a pendente impede concluir de novo")
    c.put(f"{p}/achados/1", json={"decisao": "aceito"})
    checar(c.post(f"{p}/validacao/concluir").status_code == 200, "e decidir de novo deixa concluir")

    # --- 6b. Relatorio e parecer (QA-4) --------------------------------------
    parecer = c.get(p).json()["parecer"] or {}
    checar(parecer.get("codigo") == "nao_publicar"
           and any("gravidade alta" in m for m in parecer.get("motivos", []))
           and any("conferência à mão" in m for m in parecer.get("motivos", [])),
           "parecer: achado alto aceito -> 'Nao publicar', com os motivos", f"{parecer}")
    checar(not any("RQ" in m for m in parecer.get("motivos", [])),
           "pedido do RQ contestado ('Discordo') nao pesa no parecer")
    r = c.get(f"{p}/relatorio")
    corpo = r.text
    checar(r.status_code == 200 and 'attachment; filename="relatorio-qa-4120-r1.html"'
           == r.headers.get("content-disposition"),
           "relatorio baixa como arquivo, com nome seguro", r.headers.get("content-disposition", ""))
    checar("Não publicar" in corpo and "Botao Avancar nao responde na tela 4" in corpo
           and "Recusados na validação" in corpo and "O rodape segue o manual" in corpo,
           "relatorio traz o parecer, o que corrigir e os recusados com o motivo")
    checar("<script" not in corpo.lower() and "<img" not in corpo.lower(),
           "relatorio sem script e sem imagem do cliente")

    # Os arquivos expiram; as decisoes ficam.
    shutil.rmtree(svc_qa.pasta_do_pedido(qa_id), ignore_errors=True)
    r = c.get(f"{p}/prints/tela-04.png")
    checar(r.status_code == 410, "print apagado pela expiracao: 410 (e nao erro)", r.text[:200])
    checar(c.get(p).json()["achados"][1]["decisao"] == "recusado",
           "os achados e as decisoes continuam la depois da expiracao")

    r = c.post("/api/v1/qa/pedidos", data={"projeto_id": projeto.id, "pmf": "4120",
                                           "link_curso": "https://exemplo.com/curso",
                                           "rodada": 2})
    qa2 = r.json()["id"]
    bat3 = c.post(f"/api/v1/qa/pedidos/{qa2}/execucao").json()["bat"]
    t3 = next(l.split("=", 1)[1].rstrip('"') for l in bat3.splitlines()
              if l.startswith('set "QA_TOKEN='))
    p2 = c.get(f"/api/v1/qa/kit/revisoes/{qa2}/pacote",
               headers={"Authorization": f"Bearer {t3}"}).json()
    checar(p2["revisao"]["tipo"] == "reconferencia"
           and (p2.get("rodada_anterior") or {}).get("nota", {}).get("final") == 8.1,
           "rodada 2 do mesmo PMF recebe a rodada anterior e vira reconferencia")
    falsos = p2.get("falsos_alarmes") or []
    checar(len(falsos) == 1 and falsos[0]["titulo"] == "Contraste baixo no rodape"
           and falsos[0]["motivo"].startswith("O rodape") and falsos[0]["pmf"] == "4120",
           "o kit recebe os falsos alarmes do cliente: o achado recusado, com o motivo",
           json.dumps(falsos)[:300])
    r = c.post(f"/api/v1/qa/pedidos/{qa2}/cancelar")
    checar(r.status_code == 200 and r.json()["situacao"] == "cancelado", "QA em andamento pode ser cancelado")

    # --- 6c. Regra do parecer, caso a caso ---------------------------------
    print("\n6c. Regra do parecer de publicacao")
    from types import SimpleNamespace as N  # noqa: PLC0415
    from app.services import qa_relatorio  # noqa: PLC0415

    def caso(achados=(), rq=(), conferir=()):
        return qa_relatorio.parecer(N(achados=list(achados), rq_itens=list(rq), conferir=list(conferir)))

    def ach(g, d="aceito"):
        return N(gravidade=g, decisao=d)

    checar(caso()["codigo"] == "pode_publicar", "sem nada aceito: pode publicar")
    checar(caso([ach("baixa"), ach("alta", "recusado")])["codigo"] == "pode_publicar",
           "so acabamento aceito e alto recusado: pode publicar")
    checar(caso([ach("media")])["codigo"] == "com_ressalvas", "medio aceito: com ressalvas")
    checar(caso(rq=[N(status="em_parte", decisao="pendente")])["codigo"] == "com_ressalvas",
           "pedido do RQ em parte: com ressalvas")
    checar(caso(rq=[N(status="nao_aplicado", decisao="discordo")])["codigo"] == "pode_publicar",
           "pedido nao aplicado mas contestado: nao pesa")
    checar(caso(conferir=[N(situacao="problema")])["codigo"] == "com_ressalvas",
           "problema na conferencia a mao: com ressalvas")
    checar(caso([ach("alta"), ach("media")])["codigo"] == "nao_publicar", "alto aceito: nao publicar")

    malicioso = N(id=9, pmf='1"2', rodada=1, etapa_projeto="beta", cliente_nome="<b>Cli</b>",
                  projeto_nome="P", ferramenta_autoria=None, validado_por_email="a@b",
                  validado_em=None, link_curso='https://x.com/"><script>alert(1)</script>',
                  nota_final=7.0, rq_itens=[], conferir=[],
                  achados=[N(n=1, gravidade="alta", decisao="aceito", titulo="<img src=x onerror=alert(1)>",
                             descricao=None, local=None, responsavel=None, evidencia=None, motivo=None)])
    pagina = qa_relatorio.relatorio_html(malicioso, None)
    checar("<script>" not in pagina and "<img" not in pagina and "&lt;img src=x" in pagina
           and "&lt;b&gt;Cli" in pagina,
           "texto vindo do curso e escapado no relatorio (nada vira HTML)")
    checar(qa_relatorio.nome_do_arquivo(malicioso) == "relatorio-qa-1-2-r1.html",
           "nome do arquivo sem aspas nem caracteres de cabecalho")

    # --- 7. Caminhos do kit -------------------------------------------------
    print("\n7. O kit nao muda")
    caminhos = set(app.openapi()["paths"])
    esperados = {f"/api/v1/qa/kit/revisoes/{{qa_id}}/{s}"
                 for s in ("pacote", "rq", "progresso", "arquivos", "resultado")}
    checar(esperados <= caminhos, "as 5 rotas do kit existem no caminho que o kit chama",
           f"faltam {esperados - caminhos}")

    app.dependency_overrides.clear()
    db.close()
    shutil.rmtree(_TMP, ignore_errors=True)
    print()
    if _falhas:
        print(f"{_ok} de {_ok + len(_falhas)} OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
