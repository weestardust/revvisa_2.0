"""
scripts/testar_edicao.py
========================

Testa a edição manual do ajuste pelo revisor (RF-035b) — custo zero, sem IA.

    python -m scripts.testar_edicao

Por que este teste existe
-------------------------
Este caminho **escreve no curso do cliente**. Ele muda a regra mais delicada do
sistema: o que pode ser gravado automaticamente no pacote. Três formas de
errar aqui, todas silenciosas:

1. **Destravar demais.** Se editar liberasse tudo, um apontamento visual ou
   sem âncora passaria a ser aplicado — e aí o sistema reescreve o lugar
   errado do arquivo, ou quebra o CSS. As barreiras que sobrevivem à edição
   são o assunto do grupo 2.
2. **Destravar de menos.** Se a edição não liberasse nada, o revisor
   reescreveria o texto e ele simplesmente não entraria no pacote — sem erro,
   sem aviso, e ele só descobriria abrindo o arquivo gerado.
3. **Perder o texto da IA.** Sem `sugestao_original`, não há como medir onde a
   IA erra a REDAÇÃO (diferente de errar o diagnóstico) — que é exatamente a
   informação que faz o sistema melhorar.
"""

import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.api.dependencies import get_current_active_user  # noqa: E402
from app.db.database import Base, get_db  # noqa: E402
from app.db.models import (  # noqa: E402
    AcaoAuditoria,
    Apontamento,
    CategoriaApontamento,
    Cliente,
    EscopoApontamento,
    LogAuditoria,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusApontamento,
    StatusRevisao,
    Usuario,
)
from app.main import app  # noqa: E402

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


def montar():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    revisor = Usuario(email="revisor@revvo.com.br", senha_hash="x",
                      role=RoleUsuario.EQUIPE_REVISAO, is_active=True)
    db.add(revisor)
    cliente = Cliente(nome="Cliente")
    db.add(cliente)
    db.flush()
    projeto = ProjetoCurso(nome="Curso", cliente_id=cliente.id)
    db.add(projeto)
    db.flush()
    # Vinculo explicito: sem ele o revisor nao enxerga a revisao (RF-003).
    from app.db.models import UsuarioProjeto
    db.add(UsuarioProjeto(usuario_id=revisor.id, projeto_id=projeto.id))
    revisao = RevisaoSCORM(
        usuario_id=revisor.id, projeto_id=projeto.id,
        nome_arquivo_original="curso.zip", caminho_arquivo_temp="/tmp/c.zip",
        status=StatusRevisao.CONCLUIDO,
    )
    db.add(revisao)
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_active_user] = lambda: revisor
    return db, TestClient(app), revisor, revisao


def novo_apontamento(db, revisao, **ajustes) -> Apontamento:
    base = dict(
        revisao_id=revisao.id, arquivo="index.html",
        trecho_original="Bem vindo ao curso", sugestao="Bem-vindo ao curso",
        justificativa="Hifen obrigatorio.",
        categoria=CategoriaApontamento.CLAREZA,
        severidade=SeveridadeApontamento.MEDIA,
        escopo=EscopoApontamento.TEXTO,
        objetivo=False,               # subjetivo: NAO aplicavel sem edicao
        ancora="span:10:28",
        grupo_ocorrencia="g1",
        status=StatusApontamento.PENDENTE,
    )
    base.update(ajustes)
    ap = Apontamento(**base)
    db.add(ap)
    db.commit()
    db.refresh(ap)
    return ap


# ---------------------------------------------------------------------------
def teste_edicao_destrava(db, cli, revisao) -> None:
    secao("1. Editar o texto destrava a aplicacao do ajuste subjetivo")

    ap = novo_apontamento(db, revisao)
    checar(ap.auto_aplicavel is False,
           "antes de editar, o apontamento subjetivo NAO e aplicavel")
    checar("Edite a sugestao" in (ap.motivo_nao_aplicavel or ""),
           "o motivo diz ao revisor o que fazer para aplicar mesmo assim",
           ap.motivo_nao_aplicavel or "")

    r = cli.put(f"/api/v1/apontamentos/{ap.id}",
                json={"status": "Aceito", "sugestao": "Boas-vindas ao curso"})
    checar(r.status_code == 200, "a edicao e aceita", r.text[:200])
    corpo = r.json()
    checar(corpo["sugestao"] == "Boas-vindas ao curso",
           "a sugestao passa a ser o texto do REVISOR")
    checar(corpo["sugestao_original"] == "Bem-vindo ao curso",
           "o texto da IA fica guardado em sugestao_original",
           str(corpo.get("sugestao_original")))
    checar(corpo["data_edicao"] is not None, "a data da edicao e registrada")
    checar(corpo["auto_aplicavel"] is True,
           "APOS a edicao, o ajuste passa a ser aplicavel no pacote")
    checar(corpo["motivo_nao_aplicavel"] is None,
           "e nao ha mais motivo de recusa a exibir")
    checar(corpo["status"] == "Aceito",
           "editar tambem aceita: quem reescreveu quer o ajuste no pacote")

    db.refresh(ap)
    checar(ap.editado_por_id is not None, "fica gravado QUEM editou")


def teste_barreiras_que_sobrevivem(db, cli, revisao) -> None:
    secao("2. O que a edicao NAO destrava (e nao pode destravar)")

    visual = novo_apontamento(db, revisao, escopo=EscopoApontamento.VISUAL,
                              grupo_ocorrencia="g2")
    r = cli.put(f"/api/v1/apontamentos/{visual.id}",
                json={"status": "Aceito", "sugestao": "outro texto"})
    checar(r.status_code == 200 and r.json()["auto_aplicavel"] is False,
           "apontamento VISUAL editado continua fora da aplicacao automatica",
           r.text[:160])
    checar("CSS" in (r.json()["motivo_nao_aplicavel"] or ""),
           "e o motivo continua sendo o certo (mexer em CSS e codigo)")

    sem_ancora = novo_apontamento(db, revisao, ancora=None, grupo_ocorrencia="g3")
    r = cli.put(f"/api/v1/apontamentos/{sem_ancora.id}",
                json={"status": "Aceito", "sugestao": "texto novo"})
    checar(r.json()["auto_aplicavel"] is False,
           "apontamento SEM ANCORA editado continua bloqueado")
    checar("ancora" in (r.json()["motivo_nao_aplicavel"] or "").lower(),
           "o motivo aponta a falta de ancora, nao a redacao")

    js = novo_apontamento(db, revisao, tipo_elemento="js:codigo",
                          objetivo=True, grupo_ocorrencia="g4")
    r = cli.put(f"/api/v1/apontamentos/{js.id}",
                json={"status": "Aceito", "sugestao": "texto novo"})
    checar(r.json()["auto_aplicavel"] is False,
           "texto dentro de codigo JavaScript continua bloqueado apos edicao")


def teste_regras_da_edicao(db, cli, revisao) -> None:
    secao("3. Regras da propria edicao")

    ap = novo_apontamento(db, revisao, grupo_ocorrencia="g5")

    r = cli.put(f"/api/v1/apontamentos/{ap.id}",
                json={"status": "Aceito", "sugestao": "   "})
    checar(r.status_code == 422,
           "sugestao vazia e recusada (para nao aplicar nada, rejeite)",
           f"veio {r.status_code}")
    checar("rejeite" in r.json()["detail"].lower(),
           "a recusa diz o que fazer no lugar", r.text[:160])

    cli.put(f"/api/v1/apontamentos/{ap.id}",
            json={"status": "Aceito", "sugestao": "primeira versao do revisor"})
    cli.put(f"/api/v1/apontamentos/{ap.id}",
            json={"status": "Aceito", "sugestao": "segunda versao do revisor"})
    db.refresh(ap)
    checar(ap.sugestao == "segunda versao do revisor",
           "a segunda edicao substitui a primeira")
    checar(ap.sugestao_original == "Bem-vindo ao curso",
           "o 'original' continua sendo o da IA, nao a versao anterior do revisor",
           str(ap.sugestao_original))

    outro = novo_apontamento(db, revisao, grupo_ocorrencia="g6")
    r = cli.put(f"/api/v1/apontamentos/{outro.id}", json={"status": "Rejeitado"})
    checar(r.json()["data_edicao"] is None,
           "triar sem mandar sugestao NAO marca o apontamento como editado")
    checar(r.json()["sugestao"] == "Bem-vindo ao curso",
           "e nao altera o texto")


def teste_auditoria(db) -> None:
    secao("4. A trilha registra quem escreveu o texto")

    acoes = [a.acao for a in db.query(LogAuditoria).all()]
    checar(AcaoAuditoria.APONTAMENTO_EDITAR in acoes,
           "a edicao gera acao propria de auditoria (nao so 'triagem')")
    checar(AcaoAuditoria.APONTAMENTO_TRIAGEM in acoes,
           "a decisao de status continua auditada em separado")

    edicoes = [a for a in db.query(LogAuditoria).all()
               if a.acao == AcaoAuditoria.APONTAMENTO_EDITAR]
    detalhe = edicoes[0].detalhe or ""

    # --- P0.4 (2026-09-01): a trilha aponta, nao COPIA -------------------
    #
    # Ate esta data o detalhe carregava 120 caracteres da sugestao da IA e 120
    # do que o revisor escreveu — conteudo do curso do cliente numa tabela que
    # vive 180 dias (RNF-012), enquanto a revisao que o originou expira em
    # 24 h em producao. O material sobrevivia ao proprio material, e o
    # `registrar` ainda espelhava o detalhe no log da aplicacao, que nao tem
    # retencao nenhuma.
    #
    # Esta verificacao AFIRMAVA aquele comportamento. Ela nao foi apagada:
    # foi invertida, e continua no mesmo lugar, para quem procurar o assunto
    # achar a decisao junto com o motivo.
    for proibido in ("Bem-vindo ao curso", "Boas-vindas ao curso",
                     "IA:", "revisor:"):
        checar(proibido not in detalhe,
               f"a trilha NAO copia o texto ({proibido!r} fora do registro)",
               detalhe[:160])

    # E continua respondendo a pergunta da auditoria: quem alterou o que,
    # quando e em qual apontamento. O "o que" e a IDENTIDADE do apontamento —
    # o conteudo mora na linha dele, que expira junto com a revisao.
    checar(edicoes[0].recurso.startswith("apontamento:"),
           "mas o recurso identifica QUAL apontamento foi editado",
           edicoes[0].recurso)
    checar("revisao=" in detalhe,
           "e o detalhe carrega a revisao, para correlacionar sem join",
           detalhe[:160])
    checar("editado=sim" in detalhe,
           "com o indicador de edicao explicito", detalhe[:160])
    checar("chars_ia=" in detalhe and "chars_revisor=" in detalhe,
           "e TAMANHO em vez de hash: hash de frase curta e reversivel por "
           "forca bruta, entao seria conteudo disfarcado de metadado",
           detalhe[:160])
    checar(bool(edicoes[0].usuario_email) and edicoes[0].data_evento is not None,
           "quem e quando continuam registrados")


def main() -> int:
    print("=" * 70)
    print("TESTE DA EDICAO MANUAL DO AJUSTE (RF-035b) — CUSTO ZERO")
    print("=" * 70)

    db, cli, revisor, revisao = montar()
    try:
        teste_edicao_destrava(db, cli, revisao)
        teste_barreiras_que_sobrevivem(db, cli, revisao)
        teste_regras_da_edicao(db, cli, revisao)
        teste_auditoria(db)
    finally:
        app.dependency_overrides.clear()
        db.close()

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
