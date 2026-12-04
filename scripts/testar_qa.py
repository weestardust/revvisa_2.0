"""
scripts/testar_qa.py
====================

Testa a base do modulo de QA do curso (Revvisa 2.0, QA-1) — custo zero, sem
chamar nenhuma API paga e sem tocar no banco de desenvolvimento.

    python -m scripts.testar_qa

O que este teste trava
----------------------
1. O QA e o quarto escopo e vem DESLIGADO por omissao: revisao antiga e
   revisao nova sem a caixa marcada continuam sendo "so texto".
2. O estado AGUARDANDO (QA rodando no PC de quem revisa) aparece no quadro
   de cobertura, mas NAO conta como falha — o servidor terminou a parte dele.
3. O resultado do QA SOBREVIVE a limpeza: apagar a revisao do Revvisa (o que
   `scripts/limpeza.py` faz na expiracao) deixa a `revisoes_qa` de pe, com o
   vinculo nulo e as copias (cliente, projeto, material) legiveis. Foi a
   decisao do gerente em 03/12/2026: expira o arquivo, fica o resultado.
4. Apagar a `revisoes_qa` leva execucoes e eventos junto, pelo BANCO.
5. O banco recusa situacao e etapa fora da lista, token repetido e duas
   `revisoes_qa` para a mesma revisao.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Banco descartavel ANTES do import do app (mesma razao do testar_banco).
_TMP = tempfile.mkdtemp(prefix="testar_qa_")
_BANCO = os.path.join(_TMP, "app.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _BANCO.replace("\\", "/")
os.environ["SCORM_TEMP_DIR"] = os.path.join(_TMP, "arquivos")
os.environ["RETENCAO_RELATORIO_HORAS"] = "24"

from datetime import datetime, timedelta, timezone  # noqa: E402

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    AchadoQA,
    Cliente,
    ConferirQA,
    EventoQA,
    ExecucaoQA,
    ProjetoCurso,
    RevisaoQA,
    RevisaoSCORM,
    RoleUsuario,
    RqItemQA,
    StatusRevisao,
    Usuario,
)
from app.services import escopos  # noqa: E402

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


def montar():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    usuario = Usuario(email="qa@exemplo.com", senha_hash="x",
                      role=RoleUsuario.EQUIPE_REVISAO, is_active=True)
    cliente = Cliente(nome="Cliente Ficticio")
    db.add_all([usuario, cliente])
    db.flush()
    projeto = ProjetoCurso(nome="Projeto Ficticio", cliente_id=cliente.id)
    db.add(projeto)
    db.flush()
    db.commit()
    return db, usuario, projeto


def nova_revisao(db, usuario, projeto, escopo_json=None) -> RevisaoSCORM:
    r = RevisaoSCORM(
        usuario_id=usuario.id, projeto_id=projeto.id,
        nome_arquivo_original="curso.zip", caminho_arquivo_temp="/tmp/x.zip",
        status=StatusRevisao.CONCLUIDO, escopo_json=escopo_json,
    )
    db.add(r)
    db.commit()
    return r


def nova_revisao_qa(db, revisao, projeto, usuario, **extra) -> RevisaoQA:
    dados = dict(
        revisao_id=revisao.id if revisao else None, projeto_id=projeto.id,
        analista_id=usuario.id, cliente_nome="Cliente Ficticio",
        projeto_nome="Projeto Ficticio", nome_material="curso.zip",
        analista_email=usuario.email, pmf="4120",
        link_curso="https://exemplo.com/curso", etapa_projeto="beta",
        rodada=1, idioma="pt", situacao="aguardando",
    )
    dados.update(extra)
    qa = RevisaoQA(**dados)
    db.add(qa)
    db.commit()
    return qa


def main() -> int:
    print("=" * 70)
    print("MODULO DE QA DO CURSO — BASE (QA-1) E TRIAGEM (QA-3)")
    print("=" * 70)

    db, usuario, projeto = montar()

    # --- 1. Escopo ---------------------------------------------------------
    print("\n1. O QA e o quarto escopo, desligado por omissao")
    checar(escopos.QA in escopos.ESCOPOS and len(escopos.ESCOPOS) == 4,
           "ESCOPOS tem texto, visual, parecer e qa", f"veio {escopos.ESCOPOS}")
    checar(escopos.novo()[escopos.QA]["estado"] == escopos.NAO_PEDIDO,
           "registro novo nasce com o QA 'nao pedido'")
    antiga = nova_revisao(db, usuario, projeto, None)
    checar(antiga.escopo_pedido()["qa"] is False,
           "revisao antiga (sem escolha gravada) nao pediu QA")
    com_qa = nova_revisao(db, usuario, projeto, '{"texto": true, "qa": true}')
    checar(com_qa.escopo_pedido()["qa"] is True,
           "revisao que marcou QA le qa=True")

    # --- 2. AGUARDANDO -----------------------------------------------------
    print("\n2. QA em andamento aparece no quadro e nao e falha")
    reg = escopos.novo()
    escopos.marcar(reg, escopos.TEXTO, escopos.CONCLUIDO)
    escopos.marcar(reg, escopos.QA, escopos.AGUARDANDO)
    checar(escopos.algum_escopo_falhou(reg) is False,
           "QA aguardando NAO faz a revisao parecer falha")
    linhas = escopos.linhas_para_cobertura(reg)
    checar(any("QA do curso" in l and "andamento" in l for l in linhas),
           "o quadro de cobertura diz que o QA ainda esta em andamento",
           f"linhas: {linhas}")
    escopos.marcar(reg, escopos.QA, escopos.FALHOU, "O kit parou no meio.")
    checar(escopos.algum_escopo_falhou(reg) is True,
           "QA que falhou conta como falha, como os outros escopos")

    # --- 3. Sobrevive a limpeza -------------------------------------------
    print("\n3. O resultado do QA sobrevive a exclusao da revisao")
    qa = nova_revisao_qa(db, com_qa, projeto, usuario,
                         situacao="concluido", nota_final=8.1,
                         resultado_json='{"achados": []}')
    qa_id = qa.id
    db.add(AchadoQA(revisao_qa_id=qa_id, n=1, titulo="Botao nao responde",
                    gravidade="alta", decisao="recusado", motivo="Faz parte do layout"))
    db.commit()
    db.delete(com_qa)          # o que a limpeza faz na expiracao
    db.commit()
    db.expire_all()
    sobrou = db.get(RevisaoQA, qa_id)
    checar(sobrou is not None, "a revisoes_qa continua existindo")
    checar(sobrou is not None and sobrou.revisao_id is None,
           "o vinculo com a revisao apagada virou nulo (SET NULL)",
           f"revisao_id={getattr(sobrou, 'revisao_id', '?')}")
    checar(sobrou is not None and sobrou.cliente_nome == "Cliente Ficticio"
           and float(sobrou.nota_final) == 8.1,
           "cliente, nota e resultado continuam legiveis")
    checar(sobrou is not None and [a.motivo for a in sobrou.achados] == ["Faz parte do layout"],
           "os achados e as decisoes da triagem continuam la")

    # --- 4. Cascata das filhas ---------------------------------------------
    print("\n4. Apagar a revisoes_qa leva execucoes, eventos e triagem junto")
    agora = datetime.now(timezone.utc)
    db.add_all([
        ExecucaoQA(revisao_qa_id=qa_id, token_hash="a" * 64,
                   expira_em=agora + timedelta(hours=12)),
        EventoQA(revisao_qa_id=qa_id, tipo="etapa", etapa="Buscar dados",
                 texto="Dados recebidos."),
        RqItemQA(revisao_qa_id=qa_id, ordem=1, item_id="1", pedido="Trocar cor",
                 status="aplicado", diverge=False, decisao="pendente"),
        ConferirQA(revisao_qa_id=qa_id, indice=0, texto="Link bloqueado", situacao="pendente"),
    ])
    db.commit()
    db.delete(db.get(RevisaoQA, qa_id))
    db.commit()
    checar(db.scalar(select(ExecucaoQA).limit(1)) is None
           and db.scalar(select(EventoQA).limit(1)) is None,
           "execucoes e eventos foram apagados junto")
    checar(all(db.scalar(select(m).limit(1)) is None for m in (AchadoQA, RqItemQA, ConferirQA)),
           "achados, pedidos do RQ e conferencia a mao foram apagados junto")

    # --- 5. Recusas do banco ----------------------------------------------
    print("\n5. O banco recusa o que nao pode existir")
    rev = nova_revisao(db, usuario, projeto, '{"qa": true}')

    def recusa(descricao: str, **extra) -> None:
        try:
            nova_revisao_qa(db, rev, projeto, usuario, **extra)
            checar(False, descricao, "o banco aceitou")
        except IntegrityError:
            db.rollback()
            checar(True, descricao)

    recusa("situacao fora da lista e recusada", situacao="pronto")
    recusa("etapa fora da lista e recusada", etapa_projeto="gama")
    nova_revisao_qa(db, rev, projeto, usuario)
    recusa("duas revisoes_qa para a mesma revisao sao recusadas")

    qa2 = db.scalar(select(RevisaoQA).where(RevisaoQA.revisao_id == rev.id))
    db.add(ExecucaoQA(revisao_qa_id=qa2.id, token_hash="b" * 64,
                      expira_em=agora))
    db.commit()
    try:
        db.add(ExecucaoQA(revisao_qa_id=qa2.id, token_hash="b" * 64,
                          expira_em=agora))
        db.commit()
        checar(False, "token repetido e recusado", "o banco aceitou")
    except IntegrityError:
        db.rollback()
        checar(True, "token repetido e recusado")

    def recusa_linha(descricao: str, linha) -> None:
        try:
            db.add(linha)
            db.commit()
            checar(False, descricao, "o banco aceitou")
        except IntegrityError:
            db.rollback()
            checar(True, descricao)

    recusa_linha("decisao de achado fora da lista e recusada",
                 AchadoQA(revisao_qa_id=qa2.id, n=1, titulo="x", gravidade="alta",
                          decisao="talvez"))
    recusa_linha("gravidade fora da lista e recusada",
                 AchadoQA(revisao_qa_id=qa2.id, n=1, titulo="x", gravidade="urgente",
                          decisao="pendente"))
    db.add(AchadoQA(revisao_qa_id=qa2.id, n=1, titulo="x", gravidade="alta", decisao="pendente"))
    db.commit()
    recusa_linha("dois achados com o mesmo numero no mesmo QA sao recusados",
                 AchadoQA(revisao_qa_id=qa2.id, n=1, titulo="y", gravidade="baixa",
                          decisao="pendente"))
    recusa_linha("situacao da conferencia a mao fora da lista e recusada",
                 ConferirQA(revisao_qa_id=qa2.id, indice=0, texto="x", situacao="feito"))

    # --- 6. Limpeza: o arquivo sai, o resultado fica ----------------------
    print("\n6. Limpeza: arquivos do QA expiram, o resultado fica")
    from scripts import limpeza  # noqa: PLC0415
    from app.services.qa import pasta_do_pedido  # noqa: PLC0415

    def com_arquivos(qa: RevisaoQA) -> str:
        pasta = os.path.join(pasta_do_pedido(qa.id), "prints")
        os.makedirs(pasta, exist_ok=True)
        with open(os.path.join(pasta, "tela-01.png"), "wb") as f:
            f.write(b"x" * 100)
        return pasta_do_pedido(qa.id)

    velho = nova_revisao_qa(db, None, projeto, usuario, situacao="concluido",
                            data_fim=agora - timedelta(hours=48),
                            resultado_json='{"achados": [1]}', nota_final=7.0)
    recente = nova_revisao_qa(db, None, projeto, usuario, situacao="concluido",
                              data_fim=agora - timedelta(hours=2))
    rodando = nova_revisao_qa(db, None, projeto, usuario, situacao="em_andamento")
    p_velho, p_recente, p_rodando = (com_arquivos(q) for q in (velho, recente, rodando))

    qtd, _ = limpeza.limpar_qa_expirados(db, aplicar=False)
    checar(qtd == 1 and os.path.isdir(p_velho),
           "simulacao conta 1 arquivo vencido e nao apaga nada", f"qtd={qtd}")
    qtd, liberados = limpeza.limpar_qa_expirados(db, aplicar=True)
    checar(qtd == 1 and liberados == 100 and not os.path.exists(p_velho),
           "QA terminado ha mais de 24 h perde os arquivos", f"qtd={qtd} bytes={liberados}")
    db.expire_all()
    v = db.get(RevisaoQA, velho.id)
    checar(v is not None and v.resultado_json == '{"achados": [1]}' and float(v.nota_final) == 7.0,
           "e o resultado continua no banco")
    checar(os.path.isdir(p_recente), "QA terminado ha 2 h fica com os arquivos")
    checar(os.path.isdir(p_rodando), "QA em andamento nunca e tocado")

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
