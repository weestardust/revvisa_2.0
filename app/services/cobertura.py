"""
O que foi — e o que NAO foi — revisado nesta revisao.

Por que este modulo existe
--------------------------
Dois relatos de uso real, no mesmo dia (2026-08-02), com a mesma causa:

1. **"Revisei um DOCX, aceitei os ajustes, gerei o pacote e ao abrir o arquivo
   nao veio nenhum ajuste aplicado."**
   O sistema tinha aplicado tudo. Medicao no arquivo entregue: 35 linhas com a
   coluna `Translation` alterada, 0 na `Source Text` — exatamente os "35 de 40"
   que a tela informou. Acontece que aquele `.docx` era um **export de traducao
   do Storyline**: uma tabela de 1.442 linhas em que `Source Text` e
   `Translation` comecam IDENTICAS. Corrigimos a segunda e deixamos a primeira
   intacta de proposito (e a base de comparacao, e e por ela que o Storyline
   casa o texto na reimportacao). Quem abre o Word le a coluna da esquerda,
   encontra o texto errado ainda la, e conclui que nada foi feito.

2. **"Na revisao do link nao veio nenhum ajuste visual. Nao foi revisado ou
   esta bom mesmo?"**
   Nao foi revisado. A entrada por endereco baixa so `.html`, `.js` e `.json`
   (`baixador.EXTENSOES_BAIXADAS`) — nenhuma imagem, nem o CSS. Nao havia o que
   olhar. Mas a aba "Visual" aparecia vazia e **muda**, e aba vazia se le como
   "conferimos e esta tudo certo".

O defeito e o mesmo nos dois casos, e e o mesmo da familia registrada na v2.1
("Concluido Parcial com zero apontamentos"): **a ausencia de achado nao se
distingue da ausencia de verificacao**. Essa e a leitura mais cara que este
sistema pode induzir, porque aprova material que ninguem olhou.

Como e apurado
--------------
Quase tudo aqui e DERIVADO do que ja esta gravado — sem flag nova para alguem
esquecer de preencher:

- o formato vem da extensao do arquivo enviado;
- "e export de traducao do Storyline?" vem de existir apontamento com
  `tipo_elemento == 'traducao'`, que so o caminho de traducao produz;
- "entrou por link?" vem da trilha de auditoria do upload, que grava `url=`;
- "a paleta de marca chegou a rodar?" vem de existir paleta cadastrada.

Consequencia boa de derivar: vale RETROATIVAMENTE, para as revisoes que ja
estao no banco — inclusive as duas que geraram os relatos acima.

**A unica excecao e `revisoes_scorm.ignorados_json`** (2026-08-06), e a excecao
tem motivo: o filtro de instrucao de producao roda sobre os FRAGMENTOS, e o
material do cliente e apagado na retencao de 30 dias. Nao ha de onde derivar
depois. Ou o worker grava o resumo na hora, ou o descarte so existe no log —
que e onde o motivo da falha morava antes da coluna `erro`, e nao servia pelo
mesmo motivo: quem clicou nao le o terminal do worker.

O que este modulo NAO faz
-------------------------
Nao afirma que o que foi revisado esta correto. Ele responde "isto foi olhado,
aquilo nao foi", que e outra pergunta — e a que estava sem resposta.
"""

from __future__ import annotations

import json
import logging
import os

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services import escopos as svc_escopos
from app.services import visual as svc_visual
from app.db.models import (
    Apontamento,
    EscopoApontamento,
    LogAuditoria,
    PaletaMarca,
    ProjetoCurso,
    RevisaoSCORM,
    StatusRevisao,
)

logger = logging.getLogger(__name__)

# Extensoes que o `baixador` traz numa entrada por endereco. Importado de la
# para nao virar duas listas que divergem em silencio.
try:
    from app.services.baixador import EXTENSOES_BAIXADAS
except Exception:  # pragma: no cover - o modulo existe; a guarda e barata
    EXTENSOES_BAIXADAS = (".html", ".htm", ".js", ".json")


def _entrou_por_link(db: Session, revisao: RevisaoSCORM) -> bool:
    """A revisao nasceu de um endereco web? A trilha de upload grava `url=`."""
    detalhe = db.execute(
        select(LogAuditoria.detalhe).where(
            LogAuditoria.recurso == f"revisao:{revisao.id}"
        )
    ).scalars().all()
    return any(d and "url=" in d for d in detalhe)


def _e_traducao_storyline(db: Session, revisao: RevisaoSCORM) -> bool:
    """
    O `.docx` era um export de traducao do Storyline?

    `tipo_elemento == 'traducao'` so e gravado pelo caminho de traducao
    (`tasks._extrair_de_traducao_storyline`). Um `.docx` comum grava
    'paragrafo'. E o marcador mais confiavel que existe sem reabrir o arquivo.
    """
    n = db.execute(
        select(func.count(Apontamento.id)).where(
            Apontamento.revisao_id == revisao.id,
            Apontamento.tipo_elemento == "traducao",
        )
    ).scalar_one()
    return bool(n)


def _tem_apontamento(db: Session, revisao: RevisaoSCORM) -> bool:
    """Esta revisao gerou algum apontamento? (base da deducao de subtipo)"""
    return bool(db.execute(
        select(func.count(Apontamento.id)).where(
            Apontamento.revisao_id == revisao.id
        )
    ).scalar_one())


def _tem_paleta(db: Session, revisao: RevisaoSCORM) -> bool:
    """Existe paleta de marca que alcance este projeto (casa, cliente ou ele)?"""
    projeto = db.get(ProjetoCurso, revisao.projeto_id) if revisao.projeto_id else None
    if projeto is None:
        return False
    n = db.execute(
        select(func.count(PaletaMarca.id)).where(
            (PaletaMarca.projeto_id == projeto.id)
            | (PaletaMarca.cliente_id == projeto.cliente_id)
            | (
                (PaletaMarca.cliente_id.is_(None))
                & (PaletaMarca.projeto_id.is_(None))
            )
        )
    ).scalar_one()
    return bool(n)


def _visual_ligado() -> bool:
    """
    Leitura da MESMA variavel que o worker le (`tasks._IA_VISUAL_ATIVA`).

    Ressalva honesta: o worker le o ambiente ao SUBIR. Se alguem editou o `.env`
    sem reiniciar o worker, o que a API responde aqui e a intencao, nao o que
    rodou. Por isso o texto que sai daqui nunca afirma "a analise visual rodou"
    — quando ela roda, quem prova sao os apontamentos de escopo Visual.
    """
    return os.getenv("IA_VISUAL_ATIVA", "").strip().lower() in ("1", "true", "sim")


def _telas_pedidas(revisao: RevisaoSCORM) -> bool:
    """
    Esta revisao pediu analise de telas?

    Desde 2026-08-02 quem envia escolhe (`escopo_json`). Revisao anterior a
    isso nao tem escolha gravada, e ai vale o que o ambiente dizia — que e o
    unico dado disponivel e ja vem com a ressalva de `_visual_ligado`.
    """
    return bool(revisao.escopo_pedido({"telas": _visual_ligado()})["telas"])


def _linhas_da_analise_visual(revisao: RevisaoSCORM) -> tuple[list[str], list[str]]:
    """
    O que a analise de telas fez — a partir do REGISTRO, nunca do pedido.

    Devolve `(revisado, nao_revisado)`: linhas prontas para as duas colunas do
    quadro.

    Por que esta funcao existe (P0.2, 2026-08-28)
    ---------------------------------------------
    Ate esta data a cobertura fazia, para SCORM e curso publicado:

        if _telas_pedidas(revisao):
            revisado.append("As telas do curso, renderizadas em navegador...")

    E `_telas_pedidas` le o `escopo_json` — a CAIXA MARCADA no envio. Ou seja:
    navegador ausente, renderizacao devolvendo zero telas, todos os lotes
    visuais perdidos — em qualquer desses casos a coluna "o que foi revisado"
    afirmava que as telas haviam sido renderizadas e analisadas.

    E a familia de 2026-08-02 ("ausencia de achado nao e aprovacao") dentro do
    modulo que foi escrito para preveni-la, e por isso a regra aqui e literal:
    **zero tela analisada nunca aparece em `revisado`**. Nao importa o que foi
    pedido nem o que o formato permitiria.

    Revisao anterior a coluna `visual_json` devolve `([], [])` e cai no
    comportamento antigo de quem chama — nao ha registro para afirmar nada, e
    inventar um seria repetir o defeito em outra direcao.
    """
    registro = revisao.visual()
    if not registro or not registro.get("pedido"):
        return [], []

    revisado: list[str] = []
    nao_revisado: list[str] = []

    analisadas = int(registro.get("analisadas") or 0)
    enviadas = int(registro.get("enviadas") or 0)
    encontradas = int(registro.get("encontradas") or 0)
    renderizadas = registro.get("renderizadas")
    descartadas = int(registro.get("descartadas_por_teto") or 0)
    perdidos = int(registro.get("lotes_perdidos") or 0)
    motivo = registro.get("motivo")

    if analisadas:
        origem = registro.get("origem")
        de_onde = ("renderizadas em navegador a partir do pacote"
                   if origem == "renderizacao"
                   else "a partir dos prints que o proprio material traz")
        revisado.append(
            f"{analisadas} tela(s), {de_onde} — analisadas pela IA."
        )
    else:
        # A frase mais importante deste modulo. Antes ela nao existia.
        nao_revisado.append(
            "A analise das telas foi PEDIDA e NAO produziu resultado: nenhuma "
            "tela chegou a ser analisada."
            + (f" Motivo: {motivo}" if motivo else "")
        )

    # As perdas sao declaradas mesmo quando houve analise — sao justamente o
    # pedaco que ficou de fora de um resultado que existe e parece completo.
    if descartadas:
        nao_revisado.append(
            f"{descartadas} tela(s) ficaram de fora pelo teto de "
            f"{registro.get('teto')} telas por revisao: a analise visual e "
            f"parcial."
        )
    if perdidos:
        nao_revisado.append(
            f"{perdidos} lote(s) de telas falharam e nao foram analisados — "
            f"as telas deles ficaram sem revisao visual."
        )
    if analisadas and enviadas > analisadas:
        nao_revisado.append(
            f"{enviadas - analisadas} tela(s) foram enviadas e nao voltaram "
            f"com resultado."
        )
    if motivo and analisadas:
        nao_revisado.append(motivo)
    if encontradas and renderizadas == 0:
        nao_revisado.append(
            "Nenhuma tela pode ser renderizada a partir do pacote."
        )
    return revisado, nao_revisado


def _linha_de_instrucao_de_producao(revisao: RevisaoSCORM) -> str | None:
    """
    A frase que declara o que o filtro de instrucao de producao descartou.

    Existe porque o filtro **vale sempre**, inclusive em curso publicado, onde
    instrucao vazada seria defeito de verdade (decisao do responsavel,
    2026-08-06). O acordo que tornou isso seguro foi este: descartar pode, sumir
    nao. A frase traz o numero E os exemplos, para que quem le decida se aquilo
    devia mesmo estar fora — sem os exemplos, "213 trechos ignorados" e um numero
    que ninguem consegue conferir.

    Devolve `None` quando nada foi ignorado ou quando a revisao e anterior a
    coluna: nos dois casos nao ha o que declarar.
    """
    if not revisao.ignorados_json:
        return None
    try:
        dados = json.loads(revisao.ignorados_json)
    except (ValueError, TypeError):
        return None
    if not isinstance(dados, dict) or not dados.get("total"):
        return None

    exemplos = [str(e) for e in (dados.get("exemplos") or [])][:3]
    amostra = "; ".join(f"“{e}”" for e in exemplos)
    return (
        f"{dados['total']} trecho(s) reconhecidos como INSTRUÇÃO INTERNA DE "
        f"PRODUÇÃO — cabeçalho de roteiro (\"Nº Tela: … | Nível:\") e recado "
        f"para o design (\"DG, …\"). Eles não foram enviados para revisão, "
        f"porque no roteiro esse texto é para a equipe, não para o aluno. "
        + (f"Exemplos: {amostra}. " if amostra else "")
        + "Se algum deles for texto de tela de verdade, avise — o filtro é "
        "padrão da casa e pode ser ajustado."
    )


def _sem_categoria_de_ia(revisao: RevisaoSCORM) -> bool:
    """
    Esta revisão rodou com `categorias_ativas == []`? (P0.1)

    Lê o `criterios_snapshot` — o que de fato valeu NAQUELA revisão — e não a
    configuração de hoje: o cadastro é editável, e derivar do estado atual
    faria o quadro de uma revisão antiga mudar sozinho quando alguém mexesse
    nas categorias. É a mesma razão de o snapshot existir (RF-041).

    Ausente, ilegível ou sem a chave devolve `False`: o quadro só afirma o que
    consegue provar, e revisão anterior a esta fatia não tem o que provar.
    """
    if not revisao.criterios_snapshot:
        return False
    try:
        dados = json.loads(revisao.criterios_snapshot)
    except (json.JSONDecodeError, TypeError):
        return False
    if not isinstance(dados, dict):
        return False
    ativas = dados.get("categorias_ativas")
    return isinstance(ativas, list) and not ativas


def descrever(db: Session, revisao: RevisaoSCORM) -> dict:
    """
    Monta o quadro de cobertura desta revisao, pronto para a tela.

    Formato:
        {
          "formato": "texto curto do que foi reconhecido",
          "revisado": ["..."],       # o que foi de fato olhado
          "nao_revisado": ["..."],   # o que NAO foi, com o motivo em cada linha
          "onde_o_ajuste_entra": "..." | None,
        }

    `nao_revisado` nunca vem vazio por preguica: se nao houver nada a declarar,
    a lista fica vazia de verdade e a tela nao mostra a secao.
    """
    nome = (revisao.nome_arquivo_original or "").lower()
    revisado: list[str] = []
    # As linhas que AFIRMAM ter revisado TEXTO ficam separadas ate o fim
    # (P0.1, 2026-09-01). Cada ramo de formato as escrevia direto em
    # `revisado`, incondicionalmente: uma revisao que pediu so as telas,
    # ou um projeto sem nenhuma categoria ativa, recebia um quadro
    # dizendo "O texto dos slides." ao lado de ZERO apontamento — que e
    # exatamente a leitura que este modulo existe para impedir.
    #
    # A condicao nao pode morar dentro do ramo: ela depende de algo que
    # so se sabe fora dele — se a revisao de texto de fato aconteceu.
    afirmacoes_de_texto: list[str] = []
    nao_revisado: list[str] = []
    onde: str | None = None

    # "Revisar so as telas" e uma escolha valida desde 2026-08-02, e nesse caso
    # a ausencia de apontamento de texto NAO e um resultado — e o que foi
    # pedido. Sem esta linha o quadro diria "revisamos o texto" sobre uma
    # revisao que nao mandou um unico fragmento de texto para a IA.
    escopo = revisao.escopo_pedido({"telas": _visual_ligado()})
    if not escopo["texto"]:
        nao_revisado.append(
            "O TEXTO do material: você pediu esta revisão sem ele. Nenhum "
            "fragmento foi enviado para revisão linguística, e por isso não há "
            "ajuste para aplicar no arquivo."
        )
    elif _sem_categoria_de_ia(revisao):
        # P0.1 (2026-09-01): texto FOI pedido e mesmo assim nenhum fragmento
        # foi à IA, porque o projeto está cadastrado sem nenhuma categoria
        # ativa. Sem esta linha, o relatório sai com zero apontamento de texto
        # e nada distingue "revisamos e está bom" de "não revisamos nada" — a
        # família de 2026-08-02, num caminho que o cadastro cria em um clique.
        nao_revisado.append(
            "O TEXTO do material: a revisão foi pedida, mas este projeto está "
            "cadastrado com NENHUMA categoria de qualidade ativa, então nenhum "
            "fragmento foi enviado à IA e nenhum apontamento de texto pode "
            "existir. Isto não significa que o material está correto. Para "
            "voltar a revisar, marque as categorias em Cadastro → Critérios."
        )

    por_link = _entrou_por_link(db, revisao)
    visual_encontrado = db.execute(
        select(func.count(Apontamento.id)).where(
            Apontamento.revisao_id == revisao.id,
            Apontamento.escopo == EscopoApontamento.VISUAL,
        )
    ).scalar_one()

    # ---------------------------------------------------------------- DOCX
    if nome.endswith(".docx") and _e_traducao_storyline(db, revisao):
        formato = "Word de exportação para tradução do Storyline"
        afirmacoes_de_texto.append(
            "O texto da coluna Translation — é a única coluna revisável e a "
            "única que o Storyline lê ao reimportar."
        )
        nao_revisado.append(
            "A coluna Source Text: ela é a base de comparação de quem revisa, e "
            "é por ela que o Storyline reconhece qual texto substituir. "
            "Alterá-la quebraria a reimportação."
        )
        nao_revisado.append(
            "As colunas ID e Type: o ID é o que casa o texto com a tela na "
            "reimportação; mudá-lo perderia o vínculo."
        )
        onde = (
            "Somente na coluna Translation. A coluna Source Text continua "
            "mostrando o texto ORIGINAL de propósito — as duas nascem iguais "
            "neste arquivo, então, ao abrir no Word, compare-as: onde as duas "
            "colunas diferem, houve correção. Depois é só reimportar o arquivo "
            "no Storyline pela função de tradução."
        )
        if not _telas_pedidas(revisao):
            # A frase muda conforme QUEM decidiu. Dizer "está desligada por
            # custo" para quem desmarcou a caixa seria culpar a configuracao
            # por uma escolha da pessoa — e ela reabriria o `.env` atras de um
            # problema que nao existe.
            if revisao.escopo_json:
                nao_revisado.append(
                    "A análise das telas: não foi pedida neste envio. Para "
                    "incluí-la, marque \"Telas\" ao enviar o material."
                )
            else:
                nao_revisado.append(
                    "A análise visual das telas (os prints que este arquivo "
                    "traz): não estava ligada quando esta revisão rodou."
                )

    elif nome.endswith(".docx"):
        # O subtipo (export de tradução x Word comum) é deduzido dos
        # apontamentos. Sem NENHUM apontamento não há do que deduzir — e
        # afirmar "Word comum" seria inventar. Acontece de verdade quando a
        # revisão de texto não foi pedida e a análise de telas não achou nada.
        if not _tem_apontamento(db, revisao):
            formato = "Documento Word (subtipo não identificado)"
            nao_revisado.append(
                "Não é possível dizer aqui se este arquivo é um Word comum ou "
                "uma exportação de tradução do Storyline: essa distinção é "
                "deduzida dos apontamentos, e esta revisão não gerou nenhum."
            )
        else:
            formato = "Documento Word"
        afirmacoes_de_texto.append("O texto do corpo do documento.")
        nao_revisado.append(
            "Cabeçalho, rodapé, notas de rodapé e comentários: só o corpo "
            "(word/document.xml) é lido."
        )
        onde = "No próprio texto do documento."

    # ---------------------------------------------------------------- PPTX
    elif nome.endswith(".pptx"):
        formato = "Apresentação PowerPoint"
        afirmacoes_de_texto.append("O texto dos slides.")
        nao_revisado.append(
            "O que está dentro de imagem (texto em print, gráfico ou "
            "diagrama): não é lido, porque não é texto para o arquivo."
        )
        # A frase vem de `services/visual.py`, a MESMA que a tela de upload
        # recebe pelo endpoint de capacidades (P0.3). Ter duas redações da
        # mesma limitação garante que um dia elas discordam — e a discordância
        # apareceria justamente entre o que se prometeu antes de enviar e o que
        # se declara depois de revisar, que é o pior lugar possível.
        nao_revisado.append(
            svc_visual.AVISOS_SEM_ANALISE_VISUAL[".pptx"]
            + " (Alinhamento, sobreposição e corte de texto exigiriam "
              "renderizar a apresentação no servidor, o que ainda não é feito.)"
        )
        onde = "No texto dos slides."

    # ----------------------------------------------------------------- SRT
    elif nome.endswith(".srt"):
        formato = "Legenda .srt"
        afirmacoes_de_texto.append("O texto de cada bloco de legenda.")
        nao_revisado.append(
            "Os tempos e a numeração: nunca são tocados — mexer neles "
            "dessincronizaria o vídeo dali em diante."
        )
        nao_revisado.append(
            "Se a frase corrigida ainda cabe na tela e dá tempo de ler: são "
            "restrições de legenda que a revisão de texto não conhece. Se "
            "importarem, cadastre-as como critério de qualidade do projeto."
        )
        # Mesma fonte única do PPTX: legenda não tem tela, e o vídeo em si não
        # é verificado. Dizer isso importa porque `.srt` chega junto com o
        # vídeo no fluxo real do cliente, e é fácil supor que revisar a legenda
        # significa ter olhado o vídeo.
        nao_revisado.append(svc_visual.AVISOS_SEM_ANALISE_VISUAL[".srt"])
        onde = "No texto das legendas, com os tempos preservados."

    # -------------------------------------------------- curso vindo de link
    elif por_link:
        formato = "Curso publicado, baixado por endereço"
        afirmacoes_de_texto.append(
            "O texto encontrado nos arquivos "
            + ", ".join(EXTENSOES_BAIXADAS)
            + " do endereço informado."
        )
        if not _telas_pedidas(revisao):
            nao_revisado.append(
                "Imagens, vídeos e CSS: não foram baixados — para revisão de "
                "texto nenhum byte deles seria lido, e são a quase totalidade "
                "do peso de um curso. Ao pedir a análise de telas, eles vêm."
            )
        if _telas_pedidas(revisao):
            # As linhas vem do REGISTRO (P0.2); esta ramificacao so trata o
            # caso de revisao antiga, sem registro nenhum.
            vis_ok, vis_nao = _linhas_da_analise_visual(revisao)
            if vis_ok or vis_nao:
                revisado.extend(vis_ok)
                nao_revisado.extend(vis_nao)
            else:
                nao_revisado.append(
                    "As telas do curso: esta revisao e anterior ao registro de "
                    "execucao da analise visual, entao nao ha como afirmar se "
                    "ela chegou a rodar."
                )
        else:
            nao_revisado.append(
                "As telas do curso: a análise visual não foi pedida neste "
                "envio. Ao marcar \"Telas\", o curso é baixado com CSS e "
                "imagens e cada tela é renderizada e analisada."
            )
        if not _tem_paleta(db, revisao):
            nao_revisado.append(
                "A conferência de cor da marca não rodou: não há paleta "
                "cadastrada para este cliente/projeto. Cadastre em "
                "Cadastro → Paleta de marca."
            )

    # ------------------------------------------------------- SCORM e afins
    else:
        formato = "Pacote do curso"
        afirmacoes_de_texto.append("O texto encontrado nos arquivos do pacote.")
        nao_revisado.append(
            "O que está dentro de imagem ou vídeo: não é lido."
        )
        if _telas_pedidas(revisao):
            vis_ok, vis_nao = _linhas_da_analise_visual(revisao)
            if vis_ok or vis_nao:
                revisado.extend(vis_ok)
                nao_revisado.extend(vis_nao)
            else:
                nao_revisado.append(
                    "As telas do curso: esta revisao e anterior ao registro de "
                    "execucao da analise visual, entao nao ha como afirmar se "
                    "ela chegou a rodar."
                )
            nao_revisado.append(
                "Telas que só aparecem depois de o aluno interagir (responder, "
                "clicar, preencher): a captura não clica em nada. E tela com "
                "rolagem interna é descartada da análise visual — o texto dela "
                "é revisado, mas o visual precisa de conferência manual."
            )
        else:
            nao_revisado.append(
                "A aparência do curso no navegador: a análise de telas não foi "
                "pedida neste envio. Ao marcar \"Telas\", o curso é aberto num "
                "navegador e cada tela é capturada e analisada."
            )
        if not _tem_paleta(db, revisao):
            nao_revisado.append(
                "A conferência de cor da marca não rodou: não há paleta "
                "cadastrada para este cliente/projeto."
            )
        onde = "Nos arquivos de texto do pacote."

    # Vale para todo formato, entao fica fora da cadeia de if/elif — e no fim,
    # porque e um recorte do que foi revisado e nao um formato a parte.
    #
    # So aparece quando o texto FOI pedido: sem isso, uma revisao "so telas"
    # diria "213 trechos de instrucao ficaram de fora", o que sugere que os
    # outros entraram. Nenhum entrou, e a linha logo acima ja diz isso.
    if escopo["texto"]:
        linha = _linha_de_instrucao_de_producao(revisao)
        if linha:
            nao_revisado.append(linha)

    # M18 (2026-08-15): num `Concluido Parcial`, a CAUSA dos lotes perdidos.
    # O worker passou a grava-la em `revisao.erro` na mesma escrita do status
    # — ate entao ela morria no log, e este quadro dizia que parte nao foi
    # revisada sem conseguir dizer POR QUE. A causa muda a decisao de quem
    # le: pico transiente que ja passou pede re-envio; conta sem credito vai
    # repetir. Derivado do que esta gravado, como todo o resto daqui.
    if revisao.status is StatusRevisao.CONCLUIDO_PARCIAL and revisao.erro:
        nao_revisado.append(
            f"Parte do material, e o motivo ficou registrado: {revisao.erro}"
        )

    # --- Revisao DUPLA (2026-08-28) --------------------------------------
    # Quantas vezes o texto foi olhado e informacao de COBERTURA: uma passada e
    # duas passadas nao dao o mesmo resultado, e a v3.6 mediu o porque (27% dos
    # casos perdidos mudam entre execucoes identicas). Sem esta linha, o
    # relatorio de uma revisao dupla e indistinguivel do de uma simples.
    #
    # --- P0.2: escopo PEDIDO que nao entregou -------------------------
    # As linhas vem do registro por escopo (`escopos_json`), nao do pedido
    # nem do resultado. Ate 2026-09-01 a analise visual podia falhar por
    # inteiro e o parecer podia estourar sem deixar rastro nenhum, e o
    # quadro ficava igual ao de uma revisao que rodou tudo.
    #
    # Ficam em `nao_revisado` de proposito: sao ausencias, e ausencia nao
    # pode aparecer do lado do que foi olhado.
    nao_revisado.extend(svc_escopos.linhas_para_cobertura(revisao.escopos()))

    # Lido do REGISTRO (`passadas_json`), nunca afirmado como constante: se
    # alguem operar com `IA_PASSADAS_TEXTO=1`, esta secao tem de ficar calada
    # em vez de prometer duas. Nulo = revisao anterior a revisao dupla.
    passadas = revisao.passadas()
    if passadas:
        pedidas = passadas.get("pedidas") or 0
        if pedidas > 1:
            concordantes = passadas.get("concordantes")
            detalhe = ""
            if isinstance(concordantes, int):
                detalhe = (
                    f" {concordantes} apontamento(s) foram levantados por mais "
                    f"de uma passada."
                )
            revisado.append(
                f"O texto foi revisado {pedidas} vezes, de forma independente, "
                f"e os apontamentos das passadas foram unidos — a IA não perde "
                f"sempre o mesmo erro.{detalhe}"
            )
        meia = passadas.get("lotes_com_uma_passada") or 0
        if meia:
            # NAO e "parcial": estes lotes FORAM revisados, uma vez. Mas quem
            # le precisa saber que ali a revisao e menos funda que no resto —
            # calar seria a mesma familia de "ausencia de achado = aprovacao".
            nao_revisado.append(
                f"A segunda passada falhou em {meia} de "
                f"{passadas.get('lotes') or '?'} lote(s) de texto: esses "
                f"trechos foram revisados uma vez só, não duas."
            )

    # A juncao, no unico ponto em que a resposta e conhecida. As
    # afirmacoes de texto vao para o COMECO da lista porque e assim que
    # cada ramo as escrevia: o texto primeiro, o visual depois.
    if escopo["texto"] and not _sem_categoria_de_ia(revisao):
        revisado[:0] = afirmacoes_de_texto

    return {
        "formato": formato,
        "revisado": revisado,
        "nao_revisado": nao_revisado,
        "onde_o_ajuste_entra": onde,
        # A frase que fecha o buraco: aba "Visual" vazia deixa de poder ser
        # lida como "conferimos e esta tudo certo". So aparece quando NAO ha
        # achado visual — havendo achado, a lista fala por si.
        # O aviso continua, e continua NAO sendo prova de nada: ele fala do
        # resultado (aba vazia), e quem fala da EXECUCAO agora e
        # `_linhas_da_analise_visual`. Manter os dois e deliberado — "nao
        # achamos nada" e "nao olhamos" sao respostas diferentes, e o revisor
        # precisa distinguir uma da outra.
        "aviso_visual": (
            None
            if visual_encontrado
            else "Esta revisão não gerou nenhum apontamento visual. Isso NÃO "
                 "significa que o visual está aprovado — veja ao lado o que "
                 "ficou de fora."
        ),
    }
