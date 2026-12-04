"""
scripts/limpeza.py
==================

Ciclo de vida dos arquivos e dos relatorios (v1.1, secoes 8 e 10).

    python -m scripts.limpeza            # mostra o que faria, sem apagar
    python -m scripts.limpeza --aplicar  # apaga de verdade

Tres politicas:

    1. Temporarios de FALHA: .zip de revisoes falhadas ha mais de 24h.
       (decisao registrada: "temporarios de falha retidos 24h")

    2. Relatorios EXPIRADOS: revisoes com `data_expiracao` no passado
       (RNF-009, retencao de 30 dias). Remove o .zip e os apontamentos.

    3. Pastas de extracao orfas: `extract_*` que sobraram de um worker
       morto no meio do processamento.

DIVERGENCIA DELIBERADA DO DOCUMENTO — leia antes de mudar:
    A v1.1 (secao 8) diz "SCORM original apagado apos sucesso". Aqui o
    original e mantido ate a EXPIRACAO do relatorio, nao apagado
    imediatamente. Motivo: o RF-035 (aplicacao de ajustes) precisa do
    original para gerar a copia revisada, e o proprio RF-035(e) exige
    permitir REGENERAR o pacote depois que o revisor rejeita ajustes —
    o que e impossivel se o original ja foi destruido.
    Quando o RF-035 estiver implementado, a regra correta passa a ser:
    apagar o original quando o pacote revisado for gerado E baixado, ou na
    expiracao, o que vier primeiro. Reavaliar nesse momento.

Agendamento sugerido em producao: uma vez por dia (cron/Agendador de Tarefas).
"""

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.database import SessionLocal
from app.services import auditoria as svc_auditoria
from app.db.models import RevisaoSCORM, StatusRevisao

# Os estados em que a revisao ja terminou. Importado do ponto UNICO que
# define isso (M17): uma segunda lista aqui divergiria no dia em que um
# estado novo nascesse, e a limpeza voltaria a apagar trabalho em curso.
from app.services.transicao import ESTADOS_TERMINAIS as _TERMINAIS

HORAS_RETENCAO_FALHA = int(os.getenv("RETENCAO_FALHA_HORAS", "24"))
SCORM_TEMP_DIR = os.getenv(
    "SCORM_TEMP_DIR", os.path.join(__import__("tempfile").gettempdir(), "scorms")
)
# Auditoria tecnica, achado T.1: sem isto, rodar a limpeza (ex.: cron diario)
# enquanto um worker esta extraindo ou aplicando ajustes de verdade apaga a
# pasta debaixo da tarefa em andamento. 60 min e maior que o pior tempo de
# processamento ja medido (~11 min) e maior que o teto do detector de
# abandono (REVISAO_MINUTOS_ABANDONO, default 45) — uma pasta so chega a
# ficar tao velha se o worker que a criou ja morreu de verdade.
IDADE_MINIMA_PASTA_ORFA_MINUTOS = int(os.getenv("LIMPEZA_IDADE_MINIMA_PASTA_MINUTOS", "60"))


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _como_utc(valor: datetime | None) -> datetime | None:
    """
    Normaliza datas lidas do banco para UTC.

    O SQLite nao guarda fuso: `DateTime(timezone=True)` volta "naive" e
    comparar naive com aware levanta TypeError. Os valores foram gravados
    em UTC pelo worker.
    """
    if valor is None:
        return None
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


# P1.4 (2026-09-01): quantas remocoes falharam nesta execucao.
#
# Ate aqui um `os.remove` que dava errado imprimia uma linha e a execucao
# terminava com codigo 0 — do lado de fora, "limpeza rodou" e "limpeza rodou e
# nao conseguiu apagar nada" eram indistinguiveis. Numa maquina onde a
# retencao de PRODUCAO e de 24 h, isso significa material de cliente ficando
# em disco indefinidamente sem ninguem saber.
_falhas_de_remocao: list[str] = []

# Quantas revisoes expiradas foram ADIADAS por ainda estarem em
# andamento (M5). Entra no estado da execucao porque, se este numero
# nunca zerar entre ciclos, alguma revisao ficou presa e a retencao
# dela nao esta acontecendo — o que e alerta de operacao, nao detalhe.
_adiadas_por_estado: int = 0
_guias_adiados_por_decisao: int = 0


def _remover_arquivo(caminho: str, aplicar: bool) -> int:
    """Remove um arquivo. Retorna os bytes liberados (0 se nao existia)."""
    if not caminho or not os.path.isfile(caminho):
        return 0
    tamanho = os.path.getsize(caminho)
    if aplicar:
        try:
            os.remove(caminho)
        except OSError as e:
            print(f"    ! nao foi possivel remover {caminho}: {e}")
            _falhas_de_remocao.append(f"{caminho}: {e}")
            return 0
    return tamanho


def _remover_pasta_capturas(revisao_id: int, aplicar: bool) -> int:
    """
    Apaga os prints guardados de uma revisao e devolve os bytes liberados.

    Existem desde 2026-08-05: o renderizador antes capturava a tela, mandava
    para a IA e descartava a imagem, entao nao havia nada para limpar. Agora ha
    ~150 KB por tela (2,5 a 10 MB por revisao), e sao imagem do curso do
    cliente — mesma retencao do relatorio, mesmo tratamento.
    """
    pasta = os.path.join(SCORM_TEMP_DIR, f"capturas_{revisao_id}")
    if not os.path.isdir(pasta):
        return 0
    total = 0
    for raiz, _, arquivos in os.walk(pasta):
        for arq in arquivos:
            try:
                total += os.path.getsize(os.path.join(raiz, arq))
            except OSError:
                pass
    if aplicar:
        shutil.rmtree(pasta, ignore_errors=True)
    return total


def limpar_falhas(db, aplicar: bool) -> tuple[int, int]:
    """Politica 1: .zip de revisoes falhadas ha mais de N horas."""
    limite = _agora() - timedelta(hours=HORAS_RETENCAO_FALHA)
    revisoes = db.execute(
        select(RevisaoSCORM).where(RevisaoSCORM.status == StatusRevisao.FALHA)
    ).scalars().all()

    qtd = bytes_liberados = 0
    for rev in revisoes:
        criada = _como_utc(rev.data_criacao)
        if criada and criada > limite:
            continue  # ainda dentro da janela de 24h
        liberado = _remover_arquivo(rev.caminho_arquivo_temp, aplicar)
        # O pacote REVISADO tambem sai: uma revisao falhada nao tem relatorio
        # valido, logo um pacote gerado a partir dela nao deve ser publicavel.
        liberado += _remover_arquivo(rev.caminho_pacote_revisado or "", aplicar)
        liberado += _remover_pasta_capturas(rev.id, aplicar)
        if liberado:
            print(f"    revisao #{rev.id} (falha) -> {rev.caminho_arquivo_temp}")
            qtd += 1
            bytes_liberados += liberado
    return qtd, bytes_liberados


def _registrar_adiada() -> None:
    """Conta uma revisao expirada que ficou para o proximo ciclo (M5)."""
    global _adiadas_por_estado
    _adiadas_por_estado += 1


def limpar_revisoes_expiradas(db, aplicar: bool) -> tuple[int, int]:
    """Politica 2: revisoes cujo relatorio expirou (RNF-009)."""
    revisoes = db.execute(
        select(RevisaoSCORM).where(RevisaoSCORM.data_expiracao.is_not(None))
    ).scalars().all()

    qtd = bytes_liberados = 0
    adiadas = 0
    for rev in revisoes:
        expira = _como_utc(rev.data_expiracao)
        if expira is None or expira > _agora():
            continue
        # T.3 / M5 (2026-09-01): revisao em estado NAO-TERMINAL e adiada.
        #
        # Esta politica olhava so `data_expiracao` e apagava o .zip, o pacote,
        # as capturas e a LINHA da revisao. Uma revisao em `Aplicando ajustes`
        # cuja expiracao acabou de passar era apagada debaixo da tarefa em
        # andamento — o worker perdia o material no meio da escrita e a
        # revisao sumia da tela de quem estava esperando.
        #
        # Com 30 dias de retencao isso era teorico. Com **24 h em producao** e
        # triagem no dia seguinte, a janela "o revisor clicou em gerar as
        # 09:00 e a expiracao era 08:59" deixa de ser exotica.
        #
        # A politica 3 (pastas orfas) ja sabia consultar revisao viva desde o
        # T.1; esta nao usava nada disso. Adiar e a resposta certa: no ciclo
        # seguinte a revisao ja terminou (o watchdog encerra em 45 min) e ela
        # e apagada normalmente. Apagar hoje seria trocar "o material fica um
        # dia a mais" por "o trabalho em curso e destruido".
        if rev.status not in _TERMINAIS:
            print(f"    revisao #{rev.id} expirada mas em '{rev.status.value}': "
                  f"ADIADA para o proximo ciclo")
            adiadas += 1
            _registrar_adiada()
            continue
        bytes_liberados += _remover_arquivo(rev.caminho_arquivo_temp, aplicar)
        # Retencao de 30 dias vale para o relatorio E para o pacote gerado a
        # partir dele (RNF-009): sao os dois conteudo do cliente.
        bytes_liberados += _remover_arquivo(rev.caminho_pacote_revisado or "", aplicar)
        # Capturas guardadas em disco (2026-08-05): sao imagem das telas do
        # curso do cliente, entao seguem a MESMA retencao do relatorio. Sem esta
        # linha elas ficariam residentes para sempre — e a revisao expirada seria
        # apagada do banco, deixando a pasta sem nada que a referencie: orfa que
        # nenhuma das tres politicas conhece.
        bytes_liberados += _remover_pasta_capturas(rev.id, aplicar)
        print(
            f"    revisao #{rev.id} expirou em {expira:%Y-%m-%d} "
            f"({len(rev.apontamentos)} apontamentos)"
        )
        if aplicar:
            # cascade="all, delete-orphan" remove os apontamentos junto.
            db.delete(rev)
        qtd += 1

    if aplicar and qtd:
        db.commit()
    return qtd, bytes_liberados


def limpar_guias_expirados(db, aplicar: bool) -> tuple[int, int]:
    """
    Politica 4: o ARQUIVO do guia de estilo expira; o REGISTRO fica.

    Por que isto nasceu em 2026-09-08
    ---------------------------------
    O ciclo do `GuiaEstilo` nao tinha retencao NENHUMA. O nome aparece em
    `models.py`, `guias.py`, `admin.py` e em dois testes, e em nenhum caminho
    de expiracao — ou seja, o guia de marca do cliente (PDF de ate 23 MB)
    sobrevivia indefinidamente enquanto o relatorio da revisao morre em 24 h em
    producao. Nao era descuido de codigo: era politica que ninguem escreveu.

    A politica, peca por peca
    -------------------------
    **A janela e a MESMA do relatorio**, contada do `data_envio`. Uma janela
    propria seria uma segunda promessa ao cliente sobre o mesmo material. Se um
    dia o Admin quiser guia vivendo mais que relatorio, o lugar e uma variavel
    nova e declarada — nao um default escondido aqui.

    **O arquivo sai, a linha fica.** `leitura_json` e `total_candidatas` sao a
    proveniencia das regras que alguem aprovou (no banco de desenvolvimento, 12
    regras aprovadas vieram de um guia). Apagar a linha orfanaria essa historia
    e nao liberaria um byte — o peso esta no PDF.

    **Candidata PENDENTE adia.** Enquanto ha proposta esperando decisao, quem
    aprova pode precisar abrir o documento para conferir. E a mesma forma do M5
    (2026-09-01): expirado em estado nao decidido e ADIADO e contado, nunca
    apagado. O ciclo seguinte o pega, depois de a decisao existir.

    **Arquivo ausente nao e falha.** Aqui e o caso COMUM e nao a borda:
    `GUIAS_DIR` cai no temporario do sistema (segunda metade do OPS-7,
    2026-08-14), entao o Windows leva os arquivos antes de qualquer limpeza. Um
    guia sem arquivo em disco sai da contagem em silencio, porque a retencao
    dele ja esta cumprida por acidente.

    O que esta politica NAO faz, declarado em vez de omitido
    --------------------------------------------------------
    Nao grava trilha de auditoria da exclusao. Um valor novo em
    `AcaoAuditoria` recria a tabela `logs_auditoria` numa migracao, e isto
    nasceu na vespera de um lancamento. O `limpeza-estado.json` registra
    quantos sairam em cada execucao, que e o que a operacao precisa hoje.

    Nao marca a linha como "arquivo removido", pelo mesmo motivo (seria coluna
    nova). A consequencia e visivel e pequena: o relatorio nao distingue
    "expirou e foi limpo" de "expirou e o arquivo nunca esteve la" — as duas
    aparecem como guia sem arquivo.

    Devolve `(quantidade de arquivos, bytes liberados)`.
    """
    from app.db.models import GuiaEstilo, RegraCandidata, StatusCandidata

    # A janela vem do PONTO UNICO que a define (`RETENCAO_RELATORIO_HORAS`
    # vence `RETENCAO_RELATORIO_DIAS`). Copiar a precedencia para ca daria
    # duas versoes da mesma regra, e a segunda divergiria no dia em que
    # alguem mexesse numa — o defeito que o M2 achou duas vezes na lista de
    # cobertura. Import local para a limpeza nao arrastar o Celery no import.
    from app.worker.tasks import _retencao_relatorio_horas

    global _guias_adiados_por_decisao

    limite = _agora() - timedelta(hours=_retencao_relatorio_horas())
    qtd = 0
    bytes_liberados = 0

    for guia in db.execute(select(GuiaEstilo)).scalars().all():
        enviado = _como_utc(guia.data_envio)
        if enviado is None or enviado > limite:
            continue

        pendentes = (
            db.query(RegraCandidata)
            .filter(
                RegraCandidata.guia_id == guia.id,
                RegraCandidata.status == StatusCandidata.PENDENTE,
            )
            .count()
        )
        if pendentes:
            _guias_adiados_por_decisao += 1
            continue

        caminho = guia.caminho_arquivo or ""
        if not os.path.isfile(caminho):
            continue

        liberado = _remover_arquivo(caminho, aplicar)
        if liberado:
            qtd += 1
            bytes_liberados += liberado

    return qtd, bytes_liberados


def limpar_qa_expirados(db, aplicar: bool) -> tuple[int, int]:
    """
    Politica 6 (Revvisa 2.0, 2026-12-03): arquivos do QA do curso expirados.

    O RQ e os prints que o kit envia sao material do cliente e moram em
    `SCORM_TEMP_DIR/qa/<id>/`. Seguem a MESMA janela dos relatorios
    (`_retencao_relatorio_horas`, ponto unico), contada do fim do QA.

    O que fica, de proposito: a linha de `revisoes_qa` com o resultado (nota,
    achados, pedidos do RQ, linha do tempo). Decisao do gerente em 03/12/2026:
    "manter a regra de expirar os arquivos, mas guardar os apontamentos" — e o
    que alimenta o historico. E o mesmo desenho da politica 4: o arquivo sai,
    o registro fica.

    QA ainda aguardando ou em andamento nao e tocado: o kit pode estar lendo
    o RQ agora.

    Devolve `(quantidade de arquivos, bytes liberados)`.
    """
    from app.db.models import RevisaoQA
    from app.services.qa import pasta_do_pedido
    from app.worker.tasks import _retencao_relatorio_horas

    limite = _agora() - timedelta(hours=_retencao_relatorio_horas())
    qtd = 0
    bytes_liberados = 0
    terminados = ("concluido", "parcial", "falhou", "cancelado")
    for qa in db.execute(
        select(RevisaoQA).where(RevisaoQA.situacao.in_(terminados))
    ).scalars().all():
        fim = _como_utc(qa.data_fim)
        if fim is None or fim > limite:
            continue
        pasta = pasta_do_pedido(qa.id)
        if not os.path.isdir(pasta):
            continue
        for raiz, _, arquivos in os.walk(pasta):
            for arq in arquivos:
                liberado = _remover_arquivo(os.path.join(raiz, arq), aplicar)
                if liberado or not aplicar:
                    qtd += 1
                bytes_liberados += liberado
        if aplicar:
            shutil.rmtree(pasta, ignore_errors=True)
    return qtd, bytes_liberados


def _revisoes_vivas(db) -> set[int]:
    """
    Ids de revisao que ainda existem no banco. Nada delas pode ser apagado.

    Consulta simples e proposital: a alternativa seria filtrar por expiracao
    aqui, e ai duas politicas decidiriam a mesma coisa em lugares diferentes.
    Quem apaga revisao expirada e `limpar_revisoes_expiradas`, que remove as
    capturas junto. Enquanto a linha existir no banco, a pasta dela nao e
    orfa.
    """
    from app.db.models import RevisaoSCORM     # noqa: PLC0415

    return set(db.scalars(select(RevisaoSCORM.id)))


def limpar_pastas_orfas(aplicar: bool, db=None) -> tuple[int, int]:
    """
    Politica 3: pastas de trabalho deixadas por um worker interrompido.

    `extract_*` vem do processamento; `aplicar_*` vem da geracao do pacote
    revisado; `capturas_*` guarda os prints das telas (2026-08-05). As tres
    guardam conteudo do cliente e nao podem ficar residentes em disco
    (RNF-006).

    A DIFERENCA ENTRE AS DUAS PRIMEIRAS E A TERCEIRA, e ela custou um defeito
    real (achado em 2026-08-15, antes de aplicar):

    `extract_*` e `aplicar_*` sao pastas de TRABALHO — existem durante uma
    tarefa e nao deveriam sobreviver a ela. Velha demais = worker morto no meio,
    e apagar e certo.

    `capturas_<id>` NAO e pasta de trabalho: e o print que o revisor abre ao
    clicar em "ver a tela", referenciado por `Apontamento.captura_ref`. Ela e
    velha por natureza — a revisao terminou dias atras e a pasta ficou parada.
    Ate esta correcao, a funcao removia qualquer `capturas_*` mais velha que
    `IDADE_MINIMA_PASTA_ORFA_MINUTOS` **sem consultar o banco**, enquanto a
    docstring afirmava que so removia "quando esta ORFA e velha". A verificacao
    de orfandade nao existia.

    Efeito medido no momento em que apareceu: a simulacao propunha apagar
    `capturas_46`, `capturas_49` e `capturas_52` — tres revisoes DENTRO do
    prazo, uma delas a #49, que e peca da baseline de comparacao de provedores.
    O revisor abriria "ver a tela" e nao haveria print, sem nada explicando.

    Agora `capturas_<id>` so e removida quando a revisao `<id>` **nao existe
    mais** no banco. Enquanto ela existir, quem apaga e
    `limpar_revisoes_expiradas`, junto do relatorio a que a captura
    pertence.
    """
    if not os.path.isdir(SCORM_TEMP_DIR):
        return 0, 0

    vivas: set[int] = set()
    if db is not None:
        vivas = _revisoes_vivas(db)

    qtd = bytes_liberados = 0
    limite = _agora() - timedelta(minutes=IDADE_MINIMA_PASTA_ORFA_MINUTOS)
    for nome in os.listdir(SCORM_TEMP_DIR):
        if not nome.startswith(("extract_", "aplicar_", "capturas_")):
            continue
        caminho = os.path.join(SCORM_TEMP_DIR, nome)
        if not os.path.isdir(caminho):
            continue

        # A trava que faltava. Sem `db` (chamada isolada), o conservador e NAO
        # apagar captura nenhuma: melhor deixar bytes em disco do que remover o
        # print de uma revisao viva.
        if nome.startswith("capturas_"):
            sufixo = nome[len("capturas_"):]
            if not sufixo.isdigit() or db is None or int(sufixo) in vivas:
                continue
        # Idade pela ultima modificacao da propria pasta: um worker ativo
        # continua criando/removendo arquivos dentro dela, o que atualiza o
        # mtime do diretorio. Pasta recente demais pode ser tarefa em
        # andamento, nao orfa — pula, sem apagar (achado T.1 da auditoria).
        modificada_em = datetime.fromtimestamp(
            os.path.getmtime(caminho), tz=timezone.utc
        )
        if modificada_em > limite:
            continue
        tamanho = sum(
            os.path.getsize(os.path.join(raiz, f))
            for raiz, _, arquivos in os.walk(caminho)
            for f in arquivos
        )
        print(f"    pasta orfa -> {caminho}")
        if aplicar:
            shutil.rmtree(caminho, ignore_errors=True)
        qtd += 1
        bytes_liberados += tamanho
    return qtd, bytes_liberados


def _mb(bytes_: int) -> str:
    return f"{bytes_ / (1024 * 1024):.1f} MB"


def main() -> int:
    parser = argparse.ArgumentParser(description="Limpeza de arquivos e relatorios.")
    parser.add_argument(
        "--aplicar", action="store_true",
        help="Executa as remocoes. Sem esta opcao, apenas mostra o que faria.",
    )
    args = parser.parse_args()

    modo = "APLICANDO" if args.aplicar else "SIMULACAO (nada sera apagado)"
    print("=" * 68)
    print(f"LIMPEZA — {modo}")
    print("=" * 68)

    db = SessionLocal()
    try:
        print(f"\n1. Temporarios de revisoes falhadas (> {HORAS_RETENCAO_FALHA}h)")
        q1, b1 = limpar_falhas(db, args.aplicar)
        print(f"   {q1} arquivo(s), {_mb(b1)}")

        print("\n2. Relatorios expirados (RNF-009)")
        q2, b2 = limpar_revisoes_expiradas(db, args.aplicar)
        print(f"   {q2} revisao(oes), {_mb(b2)}")
        if _adiadas_por_estado:
            print(f"   {_adiadas_por_estado} expirada(s) ADIADA(S) por ainda "
                  "estarem em andamento (M5)")

        print("\n3. Pastas de extracao orfas")
        q3, b3 = limpar_pastas_orfas(args.aplicar, db)
        print(f"   {q3} pasta(s), {_mb(b3)}")

        print("\n4. Arquivos de guia de estilo expirados (o registro fica)")
        q5, b5 = limpar_guias_expirados(db, args.aplicar)
        print(f"   {q5} arquivo(s), {_mb(b5)}")
        if _guias_adiados_por_decisao:
            print(f"   {_guias_adiados_por_decisao} guia(s) ADIADO(S) por ter "
                  "candidata aguardando decisao")

        print("\n6. Arquivos do QA do curso expirados (o resultado fica)")
        q6, b6 = limpar_qa_expirados(db, args.aplicar)
        print(f"   {q6} arquivo(s), {_mb(b6)}")

        # P1.1 (2026-08-28): a retencao de auditoria (RNF-012, 180 dias)
        # existia em `app/services/auditoria.py` e nao era chamada por
        # NINGUEM. E o defeito que este projeto ja catalogou tres vezes
        # — capacidade construida sem consumidor —, agravado por a
        # funcao ter uma HOMONIMA aqui, que e chamada normalmente: quem
        # procurasse pelo nome acharia a chamada e concluiria que a
        # retencao rodava. Por isso a daqui virou
        # `limpar_revisoes_expiradas`.
        #
        # Contagem SEPARADA, e nao somada ao total de itens: log de
        # auditoria nao e material de cliente e nao libera disco
        # mensuravel — junta-los faria o relatorio da limpeza dizer
        # '1.482 itens, 0,0 MB' e esconder as duas naturezas.
        print(f"\n5. Logs de auditoria (RNF-012, > {svc_auditoria.RETENCAO_DIAS} dias)")
        q4 = svc_auditoria.limpar_expirados(db, aplicar=args.aplicar)
        print(f"   {q4} registro(s) de auditoria")

        print("\n" + "=" * 68)
        print(f"Total: {q1 + q2 + q3 + q5 + q6} item(ns), "
              f"{_mb(b1 + b2 + b3 + b5 + b6)} liberados"
              f" + {q4} registro(s) de auditoria")
        if not args.aplicar and (q1 + q2 + q3 + q4 + q5 + q6):
            print("Rode com --aplicar para executar de verdade.")
        print("=" * 68 + "\n")

        # --- P1.4: a prova de que rodou, e o alarme quando nao deu ------
        _gravar_estado({
            "instante": _agora().isoformat(timespec="seconds"),
            "modo": "aplicar" if args.aplicar else "relatorio",
            "temporarios_de_falha": q1,
            "revisoes_expiradas": q2,
            "pastas_orfas": q3,
            "guias_expirados": q5,
            "guias_adiados_por_decisao": _guias_adiados_por_decisao,
            "registros_de_auditoria": q4,
            "arquivos_de_qa_expirados": q6,
            "bytes_liberados": b1 + b2 + b3 + b5 + b6,
            "falhas_de_remocao": len(_falhas_de_remocao),
            "expiradas_adiadas_por_estado": _adiadas_por_estado,
            "detalhe_das_falhas": _falhas_de_remocao[:20],
        })
        if _falhas_de_remocao:
            print(f"ALERTA: {len(_falhas_de_remocao)} remocao(oes) FALHARAM. "
                  "Material que deveria ter sido apagado continua em disco.")
            return 1
        return 0
    finally:
        db.close()


def _gravar_estado(resumo: dict) -> None:
    """
    Escreve o resultado da execucao num arquivo, para quem monitora ler.

    Por que existe (P1.4, 2026-09-01): a unica prova de que a limpeza diaria
    rodou era um `.log` de texto corrido, que so responde a pergunta para
    quem abre e le. Um arquivo com o INSTANTE e as contagens responde as duas
    perguntas de operacao — "rodou hoje?" e "apagou o que devia?" — sem
    ninguem precisar interpretar prosa.

    Nunca levanta: a limpeza nao pode falhar por causa do relatorio dela.
    O caminho e configuravel porque em producao ele vive junto dos logs, e
    aqui nao ha `C:\\revvo-dados`.
    """
    caminho = os.getenv(
        "LIMPEZA_ARQUIVO_ESTADO",
        os.path.join(SCORM_TEMP_DIR, "limpeza-estado.json"),
    )
    try:
        os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as fh:
            json.dump(resumo, fh, ensure_ascii=False, indent=2)
        print(f"Estado da execucao gravado em {caminho}")
    except OSError as e:
        # Nao e falha da limpeza: e falha do relatorio dela. Avisa e segue.
        print(f"    ! nao foi possivel gravar o estado da limpeza: {e}")


if __name__ == "__main__":
    sys.exit(main())
