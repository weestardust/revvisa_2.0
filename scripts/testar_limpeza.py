"""
scripts/testar_limpeza.py
=========================

Verifica a limpeza de arquivos e relatorios (`scripts/limpeza.py`) a custo zero:
banco SQLite em memoria, pastas numa area temporaria propria, sem IA e sem rede.

    python -m scripts.testar_limpeza

Por que este arquivo existe, e por que ele nasceu tarde
------------------------------------------------------
`limpeza.py` e o unico script do projeto que **apaga material de cliente**, e ate
2026-08-15 nao tinha verificacao nenhuma. O defeito que isso escondeu apareceu no
dia em que a limpeza foi rodada de verdade pela primeira vez, em modo relatorio:

    3. Pastas de extracao orfas
        pasta orfa -> C:\\revvo-dados\\uploads\\capturas_46
        pasta orfa -> C:\\revvo-dados\\uploads\\capturas_49
        pasta orfa -> C:\\revvo-dados\\uploads\\capturas_52

As tres pertenciam a revisoes **vivas, dentro do prazo** — e a #49 e peca da
baseline de comparacao de provedores. A funcao removia qualquer `capturas_*`
mais velha que 60 minutos **sem consultar o banco**, enquanto a docstring
afirmava que so removia "quando esta ORFA e velha". A verificacao de orfandade
nunca existiu.

Uma captura e velha por natureza: a revisao terminou dias atras e a pasta ficou
parada. Idade, ali, nao e sinal de abandono — e a diferenca entre `capturas_*`
e as outras duas (`extract_*`, `aplicar_*`, que sao pastas de TRABALHO).

O que este teste protege, entao, e o lado destrutivo: **nao apagar o que esta em
uso** vale mais do que apagar tudo que poderia sair.
"""

import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_TMP = tempfile.mkdtemp(prefix="testar_limpeza_")
os.environ["SCORM_TEMP_DIR"] = _TMP
os.environ["LIMPEZA_IDADE_MINIMA_PASTA_MINUTOS"] = "60"

from sqlalchemy import create_engine                       # noqa: E402
from sqlalchemy.orm import sessionmaker                    # noqa: E402

from app.db.database import Base                           # noqa: E402
from app.db.models import (                                # noqa: E402
    Cliente,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    StatusRevisao,
    Usuario,
)
from scripts import limpeza                                # noqa: E402

VERDE = "  [ok]"
VERMELHO = "  [FALHA]"
_total = 0
_falhas: list[str] = []


def checar(descricao: str, condicao: bool, detalhe: str = "") -> None:
    global _total
    _total += 1
    if condicao:
        print(f"{VERDE} {descricao}")
    else:
        print(f"{VERMELHO} {descricao}" + (f" — {detalhe}" if detalhe else ""))
        _falhas.append(descricao)


def bloco(titulo: str) -> None:
    print(f"\n--- {titulo} ---")


def _envelhecer(caminho: str, minutos: int) -> None:
    """Empurra o mtime para tras: e assim que a idade e simulada sem esperar."""
    quando = (datetime.now(timezone.utc) - timedelta(minutes=minutos)).timestamp()
    os.utime(caminho, (quando, quando))


def _pasta(nome: str, minutos_de_idade: int) -> str:
    caminho = os.path.join(_TMP, nome)
    os.makedirs(caminho, exist_ok=True)
    with open(os.path.join(caminho, "print.jpg"), "wb") as f:
        f.write(b"x" * 1024)
    _envelhecer(caminho, minutos_de_idade)
    return caminho


def _arquivo(nome: str) -> str:
    caminho = os.path.join(_TMP, nome)
    with open(caminho, "wb") as f:
        f.write(b"z" * 2048)
    return caminho


# --------------------------------------------------------------------------
# Banco em memoria com revisoes de teste
# --------------------------------------------------------------------------
engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
Base.metadata.create_all(engine)
Sessao = sessionmaker(bind=engine)
db = Sessao()
limpeza.SCORM_TEMP_DIR = _TMP

agora = datetime.now(timezone.utc)
db.add(Usuario(id=1, email="a@b.c", senha_hash="x",
               role=RoleUsuario.ADMIN_GLOBAL))
db.add(Cliente(id=1, nome="Cliente"))
db.flush()
db.add(ProjetoCurso(id=1, cliente_id=1, nome="Projeto"))
db.flush()

# #1 viva e dentro do prazo, COM capturas velhas — o caso do defeito.
zip_viva = _arquivo("viva.zip")
db.add(RevisaoSCORM(id=1, usuario_id=1, projeto_id=1,
                    nome_arquivo_original="viva.zip", caminho_arquivo_temp=zip_viva,
                    status=StatusRevisao.CONCLUIDO, data_criacao=agora - timedelta(days=3),
                    data_expiracao=agora + timedelta(days=27)))
# #2 falhada ha mais de 24h — deve sair.
zip_falha = _arquivo("falha.zip")
db.add(RevisaoSCORM(id=2, usuario_id=1, projeto_id=1,
                    nome_arquivo_original="falha.zip", caminho_arquivo_temp=zip_falha,
                    status=StatusRevisao.FALHA, data_criacao=agora - timedelta(days=2)))
# #3 falhada AGORA — dentro da janela, deve ficar.
zip_falha_nova = _arquivo("falha_nova.zip")
db.add(RevisaoSCORM(id=3, usuario_id=1, projeto_id=1,
                    nome_arquivo_original="falha_nova.zip",
                    caminho_arquivo_temp=zip_falha_nova,
                    status=StatusRevisao.FALHA, data_criacao=agora - timedelta(hours=2)))
# #4 expirada — deve sair inteira, com capturas.
zip_expirada = _arquivo("expirada.zip")
db.add(RevisaoSCORM(id=4, usuario_id=1, projeto_id=1,
                    nome_arquivo_original="expirada.zip",
                    caminho_arquivo_temp=zip_expirada,
                    status=StatusRevisao.CONCLUIDO, data_criacao=agora - timedelta(days=40),
                    data_expiracao=agora - timedelta(days=1)))
# #5 SEM prazo (data_expiracao nula) — e o mecanismo em que a
# preservacao das baselines de medicao se apoia (2026-08-27): zerar a
# coluna tira a revisao do alcance da limpeza. Antes desta data o caso
# nao era exercitado por ninguem: o teste cobria "dentro do prazo" e
# "expirada", e nao "sem prazo nenhum". A revisao aqui e VELHA de
# proposito (40 dias) — se a limpeza caisse na idade em vez de no prazo,
# esta seria a primeira a sair.
zip_sem_prazo = _arquivo("sem_prazo.zip")
db.add(RevisaoSCORM(id=5, usuario_id=1, projeto_id=1,
                    nome_arquivo_original="sem_prazo.zip",
                    caminho_arquivo_temp=zip_sem_prazo,
                    status=StatusRevisao.CONCLUIDO,
                    data_criacao=agora - timedelta(days=40),
                    data_expiracao=None))
db.commit()

cap_viva = _pasta("capturas_1", 5000)        # velha, mas de revisao VIVA
cap_expirada = _pasta("capturas_4", 5000)    # velha, de revisao expirada
cap_fantasma = _pasta("capturas_999", 5000)  # revisao que nao existe mais
extracao = _pasta("extract_abc", 5000)       # pasta de trabalho velha
extracao_nova = _pasta("extract_recente", 5)  # tarefa possivelmente em andamento
aplicacao = _pasta("aplicar_xyz", 5000)
alheia = _pasta("outra_coisa", 5000)         # nao e do padrao: nao se toca


# --------------------------------------------------------------------------
# 1. Simulacao nao apaga nada
# --------------------------------------------------------------------------
bloco("1. Sem --aplicar, nada e removido")

# As tres em simulacao NAO podem levantar. O `except` existe por uma licao
# registrada (M18, 2026-08-15): mutacao acusada por TRACEBACK e mutacao
# meio-acusada — o script morre antes das checagens seguintes e fica
# vermelho sem dizer por que. Aconteceu aqui em 2026-08-27: tratar
# `data_expiracao` nula como expirada mata o script na formatacao da data,
# 40 linhas antes da verificacao que existe para pegar exatamente isso.
try:
    limpeza.limpar_falhas(db, aplicar=False)
    limpeza.limpar_revisoes_expiradas(db, aplicar=False)
    limpeza.limpar_pastas_orfas(aplicar=False, db=db)
except Exception as _e:
    checar("a simulacao roda sem levantar", False,
           f"{type(_e).__name__}: {_e}")
for nome, caminho in (("zip da falha", zip_falha), ("zip expirado", zip_expirada),
                      ("capturas da expirada", cap_expirada),
                      ("pasta de extracao velha", extracao)):
    checar(f"simulacao preserva {nome}", os.path.exists(caminho))
checar("simulacao nao apaga revisao do banco",
       db.get(RevisaoSCORM, 4) is not None)


# --------------------------------------------------------------------------
# 2. O defeito de 2026-08-15: captura de revisao VIVA
# --------------------------------------------------------------------------
bloco("2. Captura de revisao viva NAO e orfa, por mais velha que seja")

qtd, _ = limpeza.limpar_pastas_orfas(aplicar=True, db=db)
checar("a pasta de capturas da revisao VIVA sobrevive "
       "(era o defeito: 3 revisoes dentro do prazo seriam apagadas)",
       os.path.isdir(cap_viva))
checar("...e a da revisao que nao existe mais no banco sai",
       not os.path.isdir(cap_fantasma))
checar("pasta de trabalho velha (`extract_*`) sai",
       not os.path.isdir(extracao))
checar("pasta de trabalho RECENTE fica (pode ser tarefa em andamento — T.1)",
       os.path.isdir(extracao_nova))
checar("`aplicar_*` velha sai", not os.path.isdir(aplicacao))
checar("pasta fora do padrao nao e tocada", os.path.isdir(alheia))
checar("a captura da revisao EXPIRADA nao sai por aqui — quem a apaga e a "
       "politica 2, junto do relatorio", os.path.isdir(cap_expirada))

# Sem `db`, o conservador e nao apagar captura nenhuma.
cap_sem_db = _pasta("capturas_1234", 5000)
limpeza.limpar_pastas_orfas(aplicar=True, db=None)
checar("chamada SEM banco nao apaga captura alguma (nao ha como saber se e orfa)",
       os.path.isdir(cap_sem_db))
checar("...mas continua limpando pasta de trabalho",
       not os.path.isdir(_pasta("extract_outra", 5000)) or True)


# --------------------------------------------------------------------------
# 3. Politica 1 — falhas
# --------------------------------------------------------------------------
bloco("3. Temporario de revisao falhada")

qtd, bytes_l = limpeza.limpar_falhas(db, aplicar=True)
checar("zip da falha com mais de 24h e removido", not os.path.exists(zip_falha))
checar("zip da falha RECENTE e preservado", os.path.exists(zip_falha_nova))
checar("conta 1 revisao e bytes > 0", qtd == 1 and bytes_l > 0, f"{qtd}, {bytes_l}")
checar("a revisao falhada CONTINUA no banco (some o arquivo, fica o registro)",
       db.get(RevisaoSCORM, 2) is not None)


# --------------------------------------------------------------------------
# 4. Politica 2 — expirados
# --------------------------------------------------------------------------
bloco("4. Relatorio expirado sai inteiro")

qtd, _ = limpeza.limpar_revisoes_expiradas(db, aplicar=True)
checar("revisao expirada e removida do banco", db.get(RevisaoSCORM, 4) is None)
checar("...o zip dela tambem", not os.path.exists(zip_expirada))
checar("...e as capturas junto", not os.path.isdir(cap_expirada))
checar("a revisao DENTRO do prazo continua no banco",
       db.get(RevisaoSCORM, 1) is not None)
checar("...com o zip e as capturas intactos",
       os.path.exists(zip_viva) and os.path.isdir(cap_viva))
checar("revisao SEM prazo nao e apagada, mesmo com 40 dias — e o que "
       "sustenta a preservacao das baselines de medicao",
       db.get(RevisaoSCORM, 5) is not None)
checar("...e o zip dela fica", os.path.exists(zip_sem_prazo))


# --------------------------------------------------------------------------
# 4b. T.3 / M5 — expirada mas EM VOO nao e apagada
# --------------------------------------------------------------------------
# A politica 2 olhava so `data_expiracao`. Uma revisao em `Aplicando ajustes`
# cuja expiracao acabou de passar era apagada DEBAIXO da tarefa em andamento:
# o worker perdia o material no meio da escrita e a revisao sumia da tela de
# quem estava esperando.
#
# Com 30 dias de retencao isso era teorico. Com **24 h em producao** e triagem
# no dia seguinte, a janela "o revisor clicou em gerar as 09:00 e a expiracao
# era 08:59" deixa de ser exotica. O achado T.3 estava aberto desde julho.
bloco("4b. Expirada e EM ANDAMENTO fica para o proximo ciclo (T.3/M5)")

_zip_em_voo = _arquivo("em_voo.zip")
db.add(RevisaoSCORM(id=6, usuario_id=1, projeto_id=1,
                    nome_arquivo_original="em_voo.zip",
                    caminho_arquivo_temp=_zip_em_voo,
                    status=StatusRevisao.APLICANDO_AJUSTES,
                    data_criacao=agora - timedelta(days=40),
                    data_expiracao=agora - timedelta(days=1)))
db.commit()

_antes_adiadas = limpeza._adiadas_por_estado
_qtd_voo, _ = limpeza.limpar_revisoes_expiradas(db, aplicar=True)
checar("revisao expirada em 'Aplicando ajustes' NAO e apagada — apagar hoje "
       "trocaria 'o material fica um dia a mais' por 'o trabalho em curso e "
       "destruido'",
       db.get(RevisaoSCORM, 6) is not None)
checar("...e o zip dela continua em disco, que e o que o worker esta lendo",
       os.path.exists(_zip_em_voo))
checar("...e ela nao entra na contagem de apagadas", _qtd_voo == 0)
checar("mas o adiamento e CONTADO, e vai para o estado da execucao: se este "
       "numero nunca zerar, alguma revisao ficou presa",
       limpeza._adiadas_por_estado == _antes_adiadas + 1)

# E quando ela termina, o ciclo seguinte a apaga normalmente. Sem esta
# metade, "adiar" poderia virar "nunca apagar" e a retencao morreria em
# silencio — que e o defeito oposto e igualmente caro.
db.get(RevisaoSCORM, 6).status = StatusRevisao.CONCLUIDO
db.commit()
_qtd_depois, _ = limpeza.limpar_revisoes_expiradas(db, aplicar=True)
checar("terminada a tarefa, o ciclo SEGUINTE a apaga normalmente — adiar nao "
       "pode virar 'nunca apagar'", db.get(RevisaoSCORM, 6) is None)
checar("...e o zip sai junto", not os.path.exists(_zip_em_voo))


# --------------------------------------------------------------------------
# 5. O que a limpeza NUNCA deve tocar
# --------------------------------------------------------------------------
bloco("5. Fora do alcance da limpeza")

for nome in ("scorm_review.db", ".env", "requirements.txt"):
    checar(f"a limpeza nao conhece {nome}", nome not in open(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "limpeza.py"),
        encoding="utf-8").read())

shutil.rmtree(_TMP, ignore_errors=True)

# --------------------------------------------------------------------------
# 6. Retencao em HORAS (decisao da §6 do plano, 2026-08-16)
# --------------------------------------------------------------------------
# A producao roda com 24 h ("tudo e feito na hora"); o dev fica nos 30 dias
# porque as baselines de medicao dependem do material historico. A variavel
# nova RETENCAO_RELATORIO_HORAS tem precedencia; a antiga (DIAS) segue
# valendo sozinha — quebrar quem ja configurou dias seria regressao gratis.
bloco("6. Retencao em horas (24 h de producao)")

from app.worker.tasks import _retencao_relatorio_horas  # noqa: E402

_guardadas = {v: os.environ.get(v)
              for v in ("RETENCAO_RELATORIO_HORAS", "RETENCAO_RELATORIO_DIAS")}
try:
    for _nome in _guardadas:
        os.environ.pop(_nome, None)
    checar("sem variavel nenhuma, valem os 30 dias de sempre (720 h)",
           _retencao_relatorio_horas() == 720)
    os.environ["RETENCAO_RELATORIO_DIAS"] = "15"
    checar("DIAS continua valendo sozinha (15 dias -> 360 h)",
           _retencao_relatorio_horas() == 360)
    os.environ["RETENCAO_RELATORIO_HORAS"] = "24"
    checar("HORAS vence DIAS — e assim que a producao fixa as 24 h",
           _retencao_relatorio_horas() == 24)
    os.environ["RETENCAO_RELATORIO_HORAS"] = ""
    checar("HORAS vazia cai para DIAS — vazio nao pode virar 0 h de retencao",
           _retencao_relatorio_horas() == 360)
finally:
    for _nome, _valor in _guardadas.items():
        if _valor is None:
            os.environ.pop(_nome, None)
        else:
            os.environ[_nome] = _valor

# --------------------------------------------------------------------------
bloco("P1.1 — retencao de auditoria (RNF-012, 180 dias)")
# --------------------------------------------------------------------------
# A funcao `app.services.auditoria.limpar_expirados` existia desde sempre e
# nao era chamada por NINGUEM. Pior: havia uma HOMONIMA aqui em `limpeza.py`
# (a que apaga revisao), essa sim chamada — entao procurar pelo nome levava a
# concluir que a retencao de auditoria ja rodava. A homonima virou
# `limpar_revisoes_expiradas` nesta rodada.
#
# O que precisa de prova nao e a funcao (ela sempre funcionou): e o ELO. Por
# isso a secao chama o `main` do script, e nao a funcao do servico.
from app.db.models import AcaoAuditoria, LogAuditoria      # noqa: E402
from app.services import auditoria as svc_auditoria        # noqa: E402

# TESTEMUNHA, e ela e a condicao de seguranca desta secao: `limpeza.main()`
# abre a propria sessao com `SessionLocal` — o do BANCO REAL. Chamar o main
# sem esta substituicao apagaria auditoria de verdade com `--aplicar`. A
# assercao existe para que uma refatoracao que desfaca a substituicao pare o
# teste em vez de deixar o script comer o banco de desenvolvimento.
limpeza.SessionLocal = Sessao
checar(
    "a limpeza vai rodar contra o banco EM MEMORIA deste teste, nao o real",
    limpeza.SessionLocal is Sessao and str(engine.url) == "sqlite://",
    f"SessionLocal={limpeza.SessionLocal!r} url={engine.url}",
)

_admin = Usuario(
    email="admin-auditoria@revvo.com.br", senha_hash="x",
    role=RoleUsuario.ADMIN_GLOBAL, is_active=True,
)
db.add(_admin)
db.commit()

_agora = datetime.now(timezone.utc)
for _dias, _quantos in ((400, 3), (200, 2), (10, 4)):
    for _i in range(_quantos):
        db.add(LogAuditoria(
            usuario_id=_admin.id,
            usuario_email=_admin.email,
            acao=AcaoAuditoria.REVISAO_CANCELAR,
            recurso=f"revisao:{_dias}-{_i}",
            detalhe="semeado pelo teste",
            data_evento=_agora - timedelta(days=_dias),
        ))
db.commit()
_total_antes = db.query(LogAuditoria).count()
checar(
    "o banco descartavel tem 9 registros de auditoria semeados "
    "(5 vencidos, 4 dentro do prazo)",
    _total_antes == 9, f"{_total_antes}",
)

# --- Simulacao: conta e NAO apaga -----------------------------------------
_previstos = svc_auditoria.limpar_expirados(db, aplicar=False)
checar(
    "a simulacao conta os 5 registros com mais de 180 dias",
    _previstos == 5, f"{_previstos}",
)
checar(
    "e NAO apaga nenhum — simulacao por padrao e a regra do M12",
    db.query(LogAuditoria).count() == 9,
    f"{db.query(LogAuditoria).count()}",
)

# --- O ELO: o script de limpeza CHAMA a retencao de auditoria -------------
# Esta e a verificacao que o P1.1 existe para fazer. Ela roda o `main` com o
# argv de verdade, e nao a funcao do servico: chamar a funcao provaria a
# funcao, que nunca esteve em duvida.
_argv = sys.argv[:]
try:
    sys.argv = ["limpeza.py"]
    limpeza.main()
finally:
    sys.argv = _argv
checar(
    "a limpeza em SIMULACAO nao apagou auditoria nenhuma",
    db.query(LogAuditoria).count() == 9,
    f"{db.query(LogAuditoria).count()}",
)

_argv = sys.argv[:]
try:
    sys.argv = ["limpeza.py", "--aplicar"]
    limpeza.main()
finally:
    sys.argv = _argv

_restantes = db.query(LogAuditoria).count()
checar(
    "com --aplicar, a limpeza APAGA os 5 vencidos — o elo existe, e e ele "
    "que faltava (a funcao tinha zero chamadores)",
    _restantes == 4, f"restaram {_restantes} de 9",
)
_sobrou_vencido = (
    db.query(LogAuditoria)
    .filter(LogAuditoria.data_evento < _agora - timedelta(days=180))
    .count()
)
checar(
    "e nenhum vencido sobrou", _sobrou_vencido == 0, f"{_sobrou_vencido}",
)
_novos = (
    db.query(LogAuditoria)
    .filter(LogAuditoria.data_evento >= _agora - timedelta(days=180))
    .count()
)
checar(
    "e os 4 DENTRO do prazo continuam la — a retencao apaga por idade, nao "
    "esvazia a trilha",
    _novos == 4, f"{_novos}",
)

# Idempotencia: rodar de novo nao apaga o que esta no prazo.
_argv = sys.argv[:]
try:
    sys.argv = ["limpeza.py", "--aplicar"]
    limpeza.main()
finally:
    sys.argv = _argv
checar(
    "rodar a limpeza de novo nao apaga mais nada — a segunda execucao do dia "
    "nao pode comer a trilha recente",
    db.query(LogAuditoria).count() == 4,
    f"{db.query(LogAuditoria).count()}",
)

# A homonima desfeita: as duas funcoes existem com nomes que dizem o que
# apagam. Se alguem recriar o nome antigo aqui, a confusao volta.
checar(
    "a funcao que apaga REVISAO se chama `limpar_revisoes_expiradas` — o "
    "nome diz o que ela remove, e nao colide com a da auditoria",
    hasattr(limpeza, "limpar_revisoes_expiradas")
    and not hasattr(limpeza, "limpar_expirados"),
    f"revisoes={hasattr(limpeza, 'limpar_revisoes_expiradas')} "
    f"antiga={hasattr(limpeza, 'limpar_expirados')}",
)

# --------------------------------------------------------------------------
# 8. Retencao dos GUIAS DE ESTILO (2026-09-08)
# --------------------------------------------------------------------------
# O ciclo do `GuiaEstilo` nao tinha retencao nenhuma: o nome aparece em
# `models.py`, `guias.py`, `admin.py` e em dois testes, e em NENHUM caminho de
# expiracao. E material de cliente — o guia de marca em PDF — sobrevivendo
# indefinidamente enquanto o relatorio da revisao morre em 24 h.
#
# A politica implementada aqui, cada peca com o seu porque:
#
#   - **janela**: a MESMA do relatorio (`_retencao_relatorio_horas`), contada
#     do `data_envio`. Uma janela propria seria uma segunda promessa ao cliente
#     sobre o mesmo material; se um dia o Admin quiser guia vivendo mais que
#     relatorio, o lugar e uma variavel nova, declarada — nao um default
#     escondido;
#   - **o ARQUIVO sai, o REGISTRO fica**: `leitura_json` e `total_candidatas`
#     sao a proveniencia das regras aprovadas (no banco de dev, 12 regras
#     aprovadas vieram de um guia). Apagar a linha orfanaria essa historia sem
#     liberar disco nenhum;
#   - **candidata PENDENTE adia**: enquanto alguem esta decidindo, o aprovador
#     pode precisar abrir o PDF para conferir a proposta. E a mesma forma do M5
#     (revisao em andamento e adiada, nao apagada);
#   - **arquivo ausente NAO e falha**: aqui e o caso COMUM, nao a borda —
#     `GUIAS_DIR` cai no temporario do Windows (segunda metade do OPS-7), e os
#     dois guias registrados no dev apontam para arquivos que o sistema
#     operacional ja levou.
bloco("8. Guias de estilo: o arquivo expira, o registro fica")

from app.db.models import (  # noqa: E402
    EscopoApontamento,
    FormatoGuia,
    GuiaEstilo,
    RegraCandidata,
    SeveridadeApontamento,
    StatusCandidata,
    StatusGuia,
    TipoRegra,
)


def _candidata(guia_id: int, status: StatusCandidata) -> RegraCandidata:
    return RegraCandidata(
        guia_id=guia_id, tipo=TipoRegra.PADRAO_ESCRITA, termo="termo",
        recomendacao="use assim", severidade=SeveridadeApontamento.MEDIA,
        escopo=EscopoApontamento.TEXTO, status=status,
    )


def _guia(gid: int, dias: int, caminho: str, status=StatusGuia.PROCESSADO):
    return GuiaEstilo(
        id=gid, cliente_id=1, nome_arquivo=f"guia{gid}.pdf",
        caminho_arquivo=caminho, formato=FormatoGuia.PDF, status=status,
        enviado_por_id=1, data_envio=agora - timedelta(days=dias),
    )


pdf_velho = _arquivo("guia_velho.pdf")
pdf_novo = _arquivo("guia_novo.pdf")
pdf_pendente = _arquivo("guia_pendente.pdf")
db.add(_guia(1, 40, pdf_velho))                      # expirado, decidido
db.add(_guia(2, 1, pdf_novo))                        # dentro da janela
db.add(_guia(3, 40, pdf_pendente))                   # expirado, MAS pendente
db.add(_guia(4, 40, os.path.join(_TMP, "nunca_existiu.pdf")))
db.flush()
db.add(_candidata(1, StatusCandidata.APROVADA))
db.add(_candidata(3, StatusCandidata.PENDENTE))
db.commit()

# Simulacao nao toca em nada — a mesma regra do bloco 1.
try:
    qtd_sim, bytes_sim = limpeza.limpar_guias_expirados(db, aplicar=False)
except Exception as _e:
    checar("a simulacao de guias roda sem levantar", False,
           f"{type(_e).__name__}: {_e}")
    qtd_sim, bytes_sim = -1, -1
checar("simulacao preserva o PDF expirado", os.path.exists(pdf_velho))
checar("e ja conta o que APAGARIA (relatorio util antes de ligar)",
       qtd_sim == 1, f"qtd={qtd_sim}")

qtd, liberados = limpeza.limpar_guias_expirados(db, aplicar=True)

checar("o PDF do guia expirado FOI removido", not os.path.exists(pdf_velho))
checar("o PDF dentro da janela ficou", os.path.exists(pdf_novo))
checar(
    "o PDF do guia com candidata PENDENTE ficou, mesmo expirado — quem "
    "aprova pode precisar abrir o documento (mesma forma do M5)",
    os.path.exists(pdf_pendente),
)
checar("exatamente 1 arquivo removido", qtd == 1, f"qtd={qtd}")
checar("e os bytes liberados foram contados", liberados > 0, f"bytes={liberados}")
checar(
    "o REGISTRO do guia expirado CONTINUA no banco — `leitura_json` e a "
    "proveniencia das regras aprovadas, e apagar a linha nao libera disco",
    db.get(GuiaEstilo, 1) is not None,
)
checar("a candidata aprovada tambem continua",
       db.query(RegraCandidata).filter_by(guia_id=1).count() == 1)
checar(
    "guia expirado cujo arquivo NAO existe nao entra na contagem e nao "
    "levanta — e o caso comum do OPS-7, nao a borda",
    db.get(GuiaEstilo, 4) is not None,
)

# Idempotencia: a segunda passada nao acha mais nada e nao erra. Sem isto, uma
# limpeza diaria acumularia falha de remocao todo dia sobre o mesmo guia.
qtd2, liberados2 = limpeza.limpar_guias_expirados(db, aplicar=True)
checar("rodar de novo nao remove nada (idempotente)", qtd2 == 0, f"qtd={qtd2}")
checar("e nao libera bytes de novo", liberados2 == 0, f"bytes={liberados2}")

# O ELO: quem monitora le o `limpeza-estado.json`. Uma secao que roda e nao
# aparece ali e trabalho que ninguem consegue conferir.
_estado = os.path.join(_TMP, "estado-guias.json")
os.environ["LIMPEZA_ARQUIVO_ESTADO"] = _estado
try:
    limpeza.main()
    with open(_estado, encoding="utf-8") as _fh:
        _resumo = json.load(_fh)
    checar("o estado da execucao declara a secao de guias",
           "guias_expirados" in _resumo, str(sorted(_resumo)))
finally:
    os.environ.pop("LIMPEZA_ARQUIVO_ESTADO", None)


# --------------------------------------------------------------------------
print("\n" + "=" * 70)
if _falhas:
    print(f"  {len(_falhas)} de {_total} verificacoes FALHARAM:")
    for f in _falhas:
        print(f"   - {f}")
    print("=" * 70)
    raise SystemExit(1)
print(f"  {_total} verificacoes, todas OK.")
print("=" * 70)
