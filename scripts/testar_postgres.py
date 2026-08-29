"""
scripts/testar_postgres.py
==========================

M3 — as migrações e o esquema num PostgreSQL DE VERDADE, do zero.

    python -m scripts.testar_postgres

Por que este teste existe
-------------------------
A resposta da §6 do plano de produção ("mais de 2 usuários simultâneos")
tornou o Postgres obrigatório — e o plano já tinha medido, em 2026-08-15,
exatamente onde a migração quebraria: **cinco migrações alteram enums com
`recreate="always"`** (o contorno do ALTER TABLE do SQLite), e recriar tabela
não acrescenta rótulo a um tipo ENUM nativo. Num Postgres virgem, `upgrade
head` entregaria um esquema em que 15 valores de `AcaoAuditoria` não existem
no tipo, e a auditoria falharia na PRIMEIRA gravação — em produção, longe da
causa. A saída escolhida (M3, 2026-08-16) foi `native_enum=False` em tudo:
VARCHAR + CHECK nos dois motores, comportamento idêntico.

Este script é a prova de que a escolha funciona: sobe um Postgres VAZIO,
roda a cadeia INTEIRA de migrações e grava um representante de cada valor de
enum — mais as duas escritas condicionais que o projeto acabou de construir
(M17/M15), porque `rowcount` e `INSERT..WHERE NOT EXISTS` são exatamente o
tipo de coisa que muda de comportamento entre motores.

Onde ele roda de verdade
------------------------
- **Nesta máquina e na CI**: um PostgreSQL EMBUTIDO em modo usuário
  (`pgserver`, sem instalação e sem admin), criado num diretório temporário e
  destruído no fim. O mesmo caminho nos dois lugares — teste que roda só na
  CI fica verde onde ninguém olha (a família do `testar_experimento_lote`).
- **`TESTE_POSTGRES_URL`**: aponta para um servidor externo (ex.: Cloud SQL de
  homologação). Só aceita banco VAZIO — apontar para um banco com tabelas é
  recusado antes de qualquer escrita.
- **Sem pgserver e sem URL**: PULA, dizendo que pulou e como habilitar.
"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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


def _url_com_driver(url: str) -> str:
    """`postgresql://` cru cai no psycopg2; o driver do projeto e o psycopg3."""
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def main() -> int:  # noqa: PLR0915 - roteiro linear, uma secao por pergunta
    print("=" * 70)
    print("POSTGRES DE VERDADE: MIGRACOES E ESQUEMA DO ZERO (M3)")
    print("=" * 70)

    servidor = None
    pasta_dados = None
    url = os.getenv("TESTE_POSTGRES_URL", "").strip()

    if not url:
        try:
            import pgserver
        except ImportError:
            print("\n  PULADO: sem TESTE_POSTGRES_URL e sem `pgserver`.")
            print("  Para rodar de verdade: pip install pgserver")
            print("  (a CI instala e roda; pular aqui NAO e um verde completo)")
            print("=" * 70)
            return 0
        pasta_dados = os.path.join(
            tempfile.mkdtemp(prefix="pg-m3-"), "dados"
        )
        servidor = pgserver.get_server(pasta_dados)
        url = servidor.get_uri()
        print(f"\n  Postgres embutido em modo usuario ({pasta_dados})")

    url = _url_com_driver(url)

    try:
        # O app inteiro passa a apontar para o Postgres ANTES do primeiro
        # import — metade da configuracao e lida no import (a licao do ROB-1).
        os.environ["DATABASE_URL"] = url

        from sqlalchemy import create_engine, inspect, text

        motor = create_engine(url)

        # --- 0. Protecao: so banco VAZIO -------------------------------
        with motor.connect() as con:
            existentes = inspect(con).get_table_names()
        if existentes:
            print(f"\n  RECUSADO: o banco de destino ja tem "
                  f"{len(existentes)} tabela(s). Este script roda a cadeia "
                  "de migracoes DO ZERO e nao pode escrever num banco vivo.")
            print("=" * 70)
            return 1

        # --- 1. A cadeia INTEIRA de migracoes, do zero ------------------
        print("\n1. `alembic upgrade head` num Postgres virgem")
        from alembic import command
        from alembic.config import Config

        cfg = Config(os.path.join(RAIZ, "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(RAIZ, "alembic"))
        try:
            command.upgrade(cfg, "head")
            checar(True, "a cadeia inteira de migracoes roda do zero — "
                         "inclusive as CINCO que recriam tabela para mudar "
                         "enum (o ponto onde o tipo nativo quebraria)")
        except Exception as e:
            checar(False, "a cadeia inteira de migracoes roda do zero",
                   f"{type(e).__name__}: {str(e)[:300]}")
            return 1

        from app.db.database import Base  # importa DEPOIS do DATABASE_URL
        from app.db.models import (
            AcaoAuditoria,
            Apontamento,
            CategoriaApontamento,
            Cliente,
            LogAuditoria,
            ProjetoCurso,
            RevisaoSCORM,
            RoleUsuario,
            SeveridadeApontamento,
            EscopoApontamento,
            StatusApontamento,
            StatusRevisao,
            Usuario,
        )
        from sqlalchemy.orm import sessionmaker

        with motor.connect() as con:
            tabelas = set(inspect(con).get_table_names())
        esperadas = set(Base.metadata.tables)
        checar(esperadas <= tabelas,
               f"as {len(esperadas)} tabelas do modelo existem no esquema",
               f"faltando: {sorted(esperadas - tabelas)}")

        db = sessionmaker(bind=motor)()

        # --- 2. TODO valor de enum e gravavel ----------------------------
        # A falha prevista pelo plano: 15 valores de AcaoAuditoria fora do
        # tipo. Aqui cada valor de cada enum critico vira uma LINHA gravada.
        print("\n2. Todo valor de enum e GRAVAVEL (a falha prevista no plano)")
        from sqlalchemy.exc import IntegrityError as _ErroIntegridade

        # Um INSERT por vez, com o except explicando QUAL valor o CHECK
        # recusou — a versao em bloco morria em traceback antes de qualquer
        # [FALHA], que e a mutacao meio-acusada da licao da v4.1.
        recusadas = []
        for acao in AcaoAuditoria:
            try:
                db.add(LogAuditoria(usuario_id=None, usuario_email="teste@m3",
                                    acao=acao, recurso="m3:enum"))
                db.commit()
            except _ErroIntegridade:
                db.rollback()
                recusadas.append(acao.value)
        checar(not recusadas,
               f"as {len(AcaoAuditoria)} acoes de auditoria gravam — "
               "inclusive as 15 que nasceram DEPOIS da migracao inicial",
               f"o CHECK final recusou: {recusadas} (alguma troca de enum "
               "nao rodou neste motor)")

        usuario = Usuario(email="m3@revvo.com.br", senha_hash="x",
                          role=RoleUsuario.ADMIN_GLOBAL, is_active=True)
        cliente = Cliente(nome="Cliente M3")
        db.add_all([usuario, cliente])
        db.flush()
        projeto = ProjetoCurso(nome="Projeto M3", cliente_id=cliente.id)
        db.add(projeto)
        db.commit()

        revisoes = {}
        for st in StatusRevisao:
            r = RevisaoSCORM(usuario_id=usuario.id, projeto_id=projeto.id,
                             nome_arquivo_original="m3.zip",
                             caminho_arquivo_temp="/tmp/m3.zip", status=st)
            db.add(r)
            revisoes[st] = r
        db.commit()
        checar(len(revisoes) == len(StatusRevisao),
               f"os {len(StatusRevisao)} status de revisao gravam")

        ap = Apontamento(
            revisao_id=revisoes[StatusRevisao.CONCLUIDO].id,
            arquivo="a.html", trecho_original="x", sugestao="y",
            justificativa="m3", categoria=CategoriaApontamento.ORTOGRAFIA,
            severidade=SeveridadeApontamento.MEDIA,
            escopo=EscopoApontamento.TEXTO, objetivo=True,
            grupo_ocorrencia="g1", status=StatusApontamento.PENDENTE,
        )
        db.add(ap)
        db.commit()
        checar(True, "apontamento completo grava (categorias/severidade/escopo)")

        # --- 3. As garantias que o SQLite dava viram garantias AQUI ------
        print("\n3. FK e CHECK valem no Postgres")
        from sqlalchemy.exc import IntegrityError

        try:
            db.add(Apontamento(
                revisao_id=99999, arquivo="a", trecho_original="x",
                sugestao="y", justificativa="z",
                categoria=CategoriaApontamento.ORTOGRAFIA,
                severidade=SeveridadeApontamento.MEDIA,
                escopo=EscopoApontamento.TEXTO, objetivo=False,
                grupo_ocorrencia="g", status=StatusApontamento.PENDENTE,
            ))
            db.commit()
            checar(False, "apontamento orfao e RECUSADO (FK)")
        except IntegrityError:
            db.rollback()
            checar(True, "apontamento orfao e RECUSADO (FK) — no Postgres a "
                         "FK vale sem PRAGMA nenhum")

        try:
            with motor.begin() as con:
                con.execute(text(
                    "INSERT INTO logs_auditoria (usuario_email, acao, recurso)"
                    " VALUES ('x@x', 'acao-que-nao-existe', 'm3:check')"
                ))
            checar(False, "valor fora do enum e RECUSADO (CHECK)")
        except IntegrityError:
            checar(True, "valor fora do enum e RECUSADO (CHECK) — o "
                         "`native_enum=False` nao abriu mao da integridade, "
                         "so trocou o mecanismo")

        with motor.connect() as con:
            indices = {i[0] for i in con.execute(text(
                "SELECT indexname FROM pg_indexes WHERE tablename = "
                "'regras_estilo'"
            ))}
        parciais = {"uq_regra_cliente_termo", "uq_regra_projeto_termo",
                    "uq_regra_revisao_termo"}
        checar(parciais <= indices,
               "os indices parciais de unicidade existem (postgresql_where)",
               f"faltando: {sorted(parciais - indices)}")

        # --- 4. As escritas condicionais do M17/M15 no motor de producao --
        # `rowcount` e `INSERT..SELECT..WHERE NOT EXISTS` sao exatamente o
        # tipo de semantica que muda entre motores — e sao a espinha do M17
        # (terminal nao regride) e do M15 (re-enfileirar UMA vez).
        print("\n4. M17 e M15 rodam no motor de producao")
        from app.services import reconciliador as svc_rec
        from app.services import transicao as svc_transicao

        presa = revisoes[StatusRevisao.EXTRAINDO]
        checar(svc_transicao.transicionar(
                   db, presa, StatusRevisao.REVISANDO_IA) is True
               and presa.status is StatusRevisao.REVISANDO_IA,
               "transicao normal escreve (rowcount=1 no psycopg)")
        pronta = revisoes[StatusRevisao.CONCLUIDO]
        checar(svc_transicao.transicionar(
                   db, pronta, StatusRevisao.FALHA) is False
               and pronta.status is StatusRevisao.CONCLUIDO,
               "terminal NAO regride tambem aqui (M17)")

        pendente = revisoes[StatusRevisao.PENDENTE]
        checar(svc_rec._reivindicar(db, pendente.id, "m3") is True
               and svc_rec._reivindicar(db, pendente.id, "m3") is False,
               "a reivindicacao do reconciliador e atomica tambem aqui (M15)")

        # P0.5: o lease de execucao. Ele compara um `timestamptz` com um
        # datetime AWARE e decide por rowcount — as duas coisas que mudam
        # entre SQLite e Postgres, e a razao de o M3 ter capturado aqui o
        # `rowcount = -1` do psycopg3 que fazia o M15 reivindicar em dobro.
        from datetime import datetime, timedelta, timezone as _tz

        from app.services import execucao as svc_execucao

        alvo = revisoes[StatusRevisao.PENDENTE]
        primeiro = svc_execucao.reivindicar(db, alvo.id)
        checar(primeiro is not None,
               "o lease de execucao e tomado no motor de producao (P0.5)")
        checar(svc_execucao.reivindicar(db, alvo.id) is None,
               "e o segundo pedido, com o lease vivo, e RECUSADO tambem aqui")
        db.query(RevisaoSCORM).filter(RevisaoSCORM.id == alvo.id).update(
            {"processamento_expira_em":
             datetime.now(_tz.utc) - timedelta(seconds=1)},
            synchronize_session=False,
        )
        db.commit()
        checar(svc_execucao.reivindicar(db, alvo.id) is not None,
               "lease VENCIDO e reivindicavel no Postgres — a comparacao de timestamptz com datetime aware decide certo")

        db.close()
        motor.dispose()
    finally:
        if servidor is not None:
            try:
                servidor.cleanup()
            except Exception:
                pass
        if pasta_dados:
            shutil.rmtree(os.path.dirname(pasta_dados), ignore_errors=True)

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("Lembrete: isto prova que o ESQUEMA nasce certo no Postgres. A")
    print("suite inteira rodando contra ele (e2e, admin) e a fatia M3.2.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
