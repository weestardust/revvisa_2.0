"""
models.py
=========

Modelos ORM (SQLAlchemy 2.0) do MVP de Revisao Linguistica de SCORM.

Base: Caderno de Requisitos v1.0 + Adendo Consolidado v1.1 (2026-07-25).

Cobertura de requisitos:
    RF-002 : Cadastro de usuarios com papeis.
    RF-040 : Perfis DI, DG e Equipe de Revisao (v1.1) + AdminGlobal.
    RF-003 : Permissao granular — o usuario revisor so acessa Projetos aos
             quais foi explicitamente vinculado (tabela UsuarioProjeto).
    RF-004 : Hierarquia Cliente -> ProjetoCurso.
    RF-005 : Upload de .zip de ate 1 GB (limite validado no endpoint).
    RF-026 : Rastreabilidade das revisoes SCORM (quem enviou, para qual
             projeto, status do pipeline e data de criacao).

ENTIDADES PENDENTES (v1.1, secao 10 — proximos passos):
    Apontamento, AjusteAplicado, Relatorio, VersaoSCORMGerada,
    RegraEstilo + GuiaEstilo, CriterioQualidade, LogAuditoria.

Diagrama simplificado:

    Usuario  ──< UsuarioProjeto >── ProjetoCurso >── Cliente
       │                                  │
       └────────────< RevisaoSCORM >──────┘
"""

import enum
import json
import re
from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


# ---------------------------------------------------------------------------
# Enums de dominio
# ---------------------------------------------------------------------------
class RoleUsuario(str, enum.Enum):
    """
    Papeis de acesso do sistema (RF-002, RF-040 da v1.1).

    Os tres perfis operacionais (DI, DG, EquipeRevisao) compartilham o MESMO
    modelo de permissao: so operam clientes/projetos vinculados via
    `UsuarioProjeto` (RF-003). A diferenca entre eles e de FOCO da revisao,
    nao de mecanismo de acesso.
    """

    DI = "DI"                        # Designer Instrucional: foco em pontos de
                                     # TEXTO (conteudo, linguagem, terminologia).
                                     # Dono padrao dos guias de estilo textuais.
    DG = "DG"                        # Designer Grafico (v1.1): foco em pontos
                                     # GRAFICOS descritos em guias (nomenclatura
                                     # de elementos, textos de interface).
                                     # Dono padrao dos guias graficos.
    EQUIPE_REVISAO = "EquipeRevisao" # Revisor (v1.1): mesmo fluxo operacional
                                     # do DI (enviar, analisar, decidir status,
                                     # exportar, gerar versao revisada).
    ADMIN_GLOBAL = "AdminGlobal"     # Administrador: acesso irrestrito; valida
                                     # regras/criterios persistentes e auditoria.


# Perfis que executam revisao (uteis em checagens de autorizacao futuras).
PERFIS_REVISORES: frozenset[RoleUsuario] = frozenset(
    {RoleUsuario.DI, RoleUsuario.DG, RoleUsuario.EQUIPE_REVISAO}
)


class StatusRevisao(str, enum.Enum):
    """
    Estados do pipeline assincrono de revisao (Celery) — RF-026.

    Fluxo do PRD v1.1 (secao 4, etapa 5):
        upload -> extracao -> leitura -> revisao IA
              -> aplicacao de ajustes -> geracao do pacote revisado -> relatorio
    """

    PENDENTE = "Pendente"                    # Upload recebido; aguardando worker.
    EXTRAINDO = "Extraindo"                  # Descompactando/parseando o SCORM.
    REVISANDO_IA = "Revisando IA"            # Conteudo textual em analise pela IA.
    RENDERIZANDO = "Renderizando"            # (v1.2/RF-044) Capturando as telas
                                             # em navegador headless + stub SCORM.
    REVISANDO_VISUAL = "Revisando Visual"    # (v1.2/RF-045) Capturas em analise
                                             # por modelo de visao.
    APLICANDO_AJUSTES = "Aplicando Ajustes"  # (v1.1/RF-035) Correcoes objetivas
                                             # gravadas numa COPIA do pacote.
    GERANDO_PACOTE = "Gerando Pacote"        # (v1.1/RF-035) Novo .zip SCORM +
                                             # validacao de integridade (RNF-020).
    CONCLUIDO = "Concluido"                  # Relatorio completo disponivel.
    CONCLUIDO_PARCIAL = "Concluido Parcial"  # (v1.1/RNF-001, v1.2/RNF-021)
                                             # Relatorio parcial: parte do pacote
                                             # falhou ou a cobertura de captura
                                             # ficou abaixo do minimo.
    FALHA = "Falha"                          # Erro em qualquer etapa.


class AcaoAuditoria(str, enum.Enum):
    """
    Eventos auditaveis (RNF-012, retencao de 180 dias).

    Enum, e nao texto livre, para que o relatorio de auditoria possa filtrar
    por tipo sem depender de convencao de escrita.
    """

    LOGIN = "login"
    # EST-2 (2026-09-01). O login que FALHA nao deixava rastro nenhum:
    # `auth.py` levantava 401 e saia, sem auditoria e sem log. A assimetria
    # denunciava que a decisao nunca fora tomada — troca de senha com senha
    # errada JA era auditada desde 27/08.
    #
    # Isto e a premissa do piloto, nao um detalhe: o argumento que sustenta o
    # GO e que "a alavanca existe; falta saber que precisa puxa-la — e isso
    # que o grupo pequeno compra: deteccao, nao mecanismo". Sem registro de
    # tentativa, nao ha deteccao. O contador do rate limit vive no Redis com
    # TTL de 5 minutos e nao e evidencia.
    LOGIN_FALHA = "login.falha"
    # Reservado para o EST-1 (revogacao de sessao), ainda NAO implementado.
    # Entra agora de proposito: alterar este enum vira um CHECK constraint e
    # RECRIA `logs_auditoria`, e recriar a tabela da trilha duas vezes e
    # dobrar o risco por nada. Mesma decisao do lote unico do P1.6 — valor de
    # enum sem uso nao produz comportamento nenhum.
    SESSAO_REVOGAR = "sessao.revogar"
    UPLOAD = "upload"
    APONTAMENTO_TRIAGEM = "apontamento.triagem"
    # RF-035b: o revisor reescreveu a sugestao da IA. Separado da
    # triagem porque e outra coisa — triar e concordar ou nao;
    # editar e assumir a autoria do texto que vai para o curso.
    APONTAMENTO_EDITAR = "apontamento.editar"
    RELATORIO_EXPORTAR = "relatorio.exportar"
    REVISAO_CANCELAR = "revisao.cancelar"
    REVISAO_REPROCESSAR = "revisao.reprocessar"
    # RF-035: geracao do pacote revisado e o download dele. Auditados
    # separadamente porque quem gera e quem baixa podem ser pessoas
    # diferentes, e o pacote e o artefato que vai para o LMS do cliente.
    PACOTE_GERAR = "pacote.gerar"
    PACOTE_BAIXAR = "pacote.baixar"

    # --- Cadastro administrativo (P1.6 / RF-002) -------------------------
    # Todo o vocabulario do P1.6 entra de uma vez, embora as fatias 2 a 5
    # ainda nao existam. Motivo pratico: este enum vira um CHECK constraint
    # no banco, e alterar o CHECK RECRIA a tabela `logs_auditoria` (96 linhas
    # de trilha que nao podem se perder). Fazer isso uma vez e mais seguro do
    # que cinco. Valor de enum nao usado nao produz comportamento nenhum —
    # diferente de campo de configuracao vazio, que alguem preenche achando
    # que fez.
    CLIENTE_CRIAR = "cliente.criar"
    CLIENTE_EDITAR = "cliente.editar"
    PROJETO_CRIAR = "projeto.criar"
    PROJETO_EDITAR = "projeto.editar"
    USUARIO_CRIAR = "usuario.criar"
    USUARIO_EDITAR = "usuario.editar"
    USUARIO_VINCULAR = "usuario.vincular"
    REGRA_CRIAR = "regra.criar"
    REGRA_EDITAR = "regra.editar"
    REGRA_EXCLUIR = "regra.excluir"
    CRITERIO_CRIAR = "criterio.criar"
    CRITERIO_EDITAR = "criterio.editar"
    CANDIDATA_DECIDIR = "candidata.decidir"
    # Acrescentado na fatia 5: passou batido no lote da fatia 1, e a
    # migracao 8f2c1a4b7d90 existe so por causa disso. Registrado aqui
    # para a proxima pessoa entender por que ha duas migracoes de enum.
    GUIA_ENVIAR = "guia.enviar"
    # CFG-1 (2026-08-06): trocar o provedor/modelo de IA muda o custo e a
    # qualidade de TODA revisao seguinte. E a acao mais barata de executar e
    # mais cainha de auditar deste cadastro — uma linha na tela, e o proximo
    # relatorio sai de outro modelo.
    CONFIG_IA_EDITAR = "config_ia.editar"


class StatusApontamento(str, enum.Enum):
    """Decisao do usuario revisor sobre cada apontamento (RF-016/RF-022)."""

    PENDENTE = "Pendente"      # Ainda nao triado pelo revisor (default).
    ACEITO = "Aceito"          # Revisor concorda; entra na regeracao do pacote.
    REJEITADO = "Rejeitado"     # Revisor discorda (metrica de falso positivo).
    IGNORADO = "Ignorado"      # Valido, mas nao sera corrigido nesta revisao.


class CategoriaApontamento(str, enum.Enum):
    """
    Categorias de revisao (RF-010 a RF-018, RF-031 a RF-034, RF-042).

    Enum de proposito: mantem o banco em sincronia com o schema JSON imposto
    a IA em `app/worker/tasks.py`. Se as duas listas divergirem, a gravacao
    falha de imediato em vez de poluir o relatorio com categorias invalidas.
    """

    # --- Linguisticas (v1.0) ---
    ORTOGRAFIA = "Ortografia"
    GRAMATICA = "Gramatica"
    PONTUACAO = "Pontuacao"
    TERMINOLOGIA = "Terminologia"
    # --- Qualidade (RF-031 a RF-034 e RF-042, MUST na v1.1) ---
    CLAREZA = "Clareza"
    COERENCIA = "Coerencia"
    SINTAXE = "Sintaxe"
    REPETICAO = "Repeticao"
    FLUIDEZ = "Fluidez"
    TOM = "Tom"
    QUALIDADE_INSTRUCIONAL = "Qualidade Instrucional"
    INCLUSIVIDADE = "Inclusividade"
    # --- Regras/criterios do cliente (RF-028 a RF-030) ---
    REGRA_CLIENTE = "Regra do Cliente"


class AbaRevisao(str, enum.Enum):
    """
    Agrupamento dos apontamentos na tela de aprovacao (v1.3, secao 2).

    As abas separam por TIPO DE DECISAO que o revisor precisa tomar, nao por
    categoria tecnica. E o que torna a acao em massa segura: "aceitar todos" faz
    sentido numa aba de correcoes inequivocas e nao faz sentido numa aba de
    julgamento de redacao.

        OBJETIVA  : ortografia, gramatica, pontuacao, terminologia e regra do
                    cliente. Ha uma resposta certa; revisar e conferir.
        QUALIDADE : clareza, tom, fluidez, coerencia. Exige ler o contexto e
                    concordar ou nao com a redacao proposta.
        INTERFACE : padroes grafico-textuais. Dominio do DG (RF-040a), nao do DI.
        VISUAL    : aspectos renderizados. Fase 2 (v1.2); nunca auto-aplicavel.
    """

    OBJETIVA = "Objetiva"
    QUALIDADE = "Qualidade"
    INTERFACE = "Interface"
    VISUAL = "Visual"


# Categorias cuja correcao e inequivoca. Ficam na aba OBJETIVA, a unica onde
# "aceitar todos" e uma acao defensavel.
#
# `REGRA_CLIENTE` entra aqui de proposito: uma regra do cliente e uma
# substituicao de termo com resposta definida ("o botao se chama Avancar"), nao
# uma questao de estilo — e na pratica sao os apontamentos de maior valor.
CATEGORIAS_OBJETIVAS: frozenset[CategoriaApontamento] = frozenset(
    {
        CategoriaApontamento.ORTOGRAFIA,
        CategoriaApontamento.GRAMATICA,
        CategoriaApontamento.PONTUACAO,
        CategoriaApontamento.TERMINOLOGIA,
        CategoriaApontamento.REGRA_CLIENTE,
    }
)


class SeveridadeApontamento(str, enum.Enum):
    """Severidade atribuida pela IA ou pela regra de origem."""

    ALTA = "Alta"
    MEDIA = "Media"
    BAIXA = "Baixa"


class EscopoApontamento(str, enum.Enum):
    """
    Dominio do apontamento — define de quem e a responsabilidade e o que pode
    ser auto-aplicado.

        TEXTO    : conteudo lido pelo aluno. Dominio do DI. Auto-aplicavel
                   quando objetivo e a origem for HTML (nunca JS).
        INTERFACE: padroes grafico-textuais (rotulos, nomenclatura). Dominio
                   do DG (RF-040a). Verificavel no pipeline de texto.
        VISUAL   : aspectos renderizados (layout, imagens). Dominio do DG
                   (RF-045, v1.2). NUNCA auto-aplicavel — exige alterar CSS.
    """

    TEXTO = "Texto"
    INTERFACE = "Interface"
    VISUAL = "Visual"


class TipoRegra(str, enum.Enum):
    """
    Tipos de regra estruturada do RF-012.

    Os VALORES sao exatamente as strings que o mock de `_obter_regras_ativas()`
    usava, e que o system prompt ja imprime entre colchetes. Mantidos iguais de
    proposito: trocar o mock pelo banco nao deve mudar um byte do prompt.

        TERMO_PROIBIDO     : nao usar; ha substituto definido (auto-aplicavel)
        TERMO_PREFERENCIAL : ha forma melhor, mas a atual nao esta errada
        TERMO_OBRIGATORIO  : precisa aparecer (ex.: nome oficial do programa)
        PADRAO_ESCRITA     : convencao de redacao (ex.: tratamento por 'voce')
        PADRAO_INTERFACE   : nomenclatura de elemento de tela (RF-040a, DG)
    """

    TERMO_PROIBIDO = "Termo Proibido"
    TERMO_PREFERENCIAL = "Termo Preferencial"
    TERMO_OBRIGATORIO = "Termo Obrigatorio"
    PADRAO_ESCRITA = "Padrao de Escrita"
    PADRAO_INTERFACE = "Padrao de Interface"


class FormatoGuia(str, enum.Enum):
    """Formatos de guia de estilo aceitos no upload (RF-011)."""

    PDF = "PDF"
    DOCX = "DOCX"
    XLSX = "XLSX"
    CSV = "CSV"


class StatusGuia(str, enum.Enum):
    """Estado do processamento de um guia de estilo enviado (RF-011)."""

    PENDENTE = "Pendente"
    PROCESSANDO = "Processando"
    PROCESSADO = "Processado"
    FALHA = "Falha"


class StatusCandidata(str, enum.Enum):
    """
    Ciclo de vida de uma regra CANDIDATA extraida de um guia (RF-011).

    Candidata nao e regra: e proposta da IA aguardando decisao humana. So ao
    ser aprovada vira uma `RegraEstilo` de verdade. Manter as duas coisas
    separadas evita o pior resultado possivel aqui — saida nao revisada de IA
    entrando direto no catalogo e passando a corrigir o curso do cliente.
    """

    PENDENTE = "Pendente"
    APROVADA = "Aprovada"
    REJEITADA = "Rejeitada"


# `values_callable` garante que o BANCO armazene o VALOR do enum
# ("AdminGlobal", "Revisando IA"...) e nao o NOME do membro Python
# ("ADMIN_GLOBAL", "REVISANDO_IA"...). Mantem o dado legivel em consultas SQL.
def _enum_col(enum_cls, nome: str) -> Enum:
    """
    Fabrica de colunas Enum que persistem o VALOR legivel do membro.

    `create_constraint=True` (auditoria tecnica, achado D.2): sem isto, um
    banco sem checagem gravaria o campo como VARCHAR livre — um bug que
    grava status invalido passaria silencioso.

    `native_enum=False` (M3, 2026-08-16): o mesmo desenho nos DOIS motores —
    VARCHAR + CHECK, em vez de tipo ENUM nativo no Postgres. A troca e
    deliberada e resolve um problema medido: cinco migracoes deste projeto
    alteram enums com `recreate="always"` (o contorno do ALTER TABLE do
    SQLite), e recriar a tabela NAO acrescenta rotulo a um tipo nativo — num
    Postgres virgem, `upgrade head` entregaria um esquema em que 15 valores
    de `AcaoAuditoria` nao existem no tipo, e a auditoria falharia na
    primeira gravacao. Com VARCHAR + CHECK os dois bancos se comportam
    identicos, o CHECK da a mesma garantia de integridade do tipo nativo, e
    as migracoes historicas rodam do zero em qualquer um. O preco (abrir mao
    do tipo nativo, que a versao anterior desta docstring citava como
    garantia de producao) foi aceito no plano de producao, item M3 — a
    garantia real continua existindo, so muda de mecanismo.
    """
    return Enum(
        enum_cls, name=nome, values_callable=lambda e: [m.value for m in e],
        create_constraint=True, native_enum=False,
    )


_acao_auditoria_enum = _enum_col(AcaoAuditoria, "acao_auditoria")
_role_enum = _enum_col(RoleUsuario, "role_usuario")
_status_enum = _enum_col(StatusRevisao, "status_revisao")
_status_apontamento_enum = _enum_col(StatusApontamento, "status_apontamento")
_categoria_enum = _enum_col(CategoriaApontamento, "categoria_apontamento")
_severidade_enum = _enum_col(SeveridadeApontamento, "severidade_apontamento")
_escopo_enum = _enum_col(EscopoApontamento, "escopo_apontamento")
_tipo_regra_enum = _enum_col(TipoRegra, "tipo_regra")
_formato_guia_enum = _enum_col(FormatoGuia, "formato_guia")
_status_guia_enum = _enum_col(StatusGuia, "status_guia")
_status_candidata_enum = _enum_col(StatusCandidata, "status_candidata")


# ---------------------------------------------------------------------------
# Usuario (RF-002)
# ---------------------------------------------------------------------------
class Usuario(Base):
    """Usuario autenticavel do sistema (login via JWT nos proximos passos)."""

    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # E-mail e a credencial de login: unico e indexado.
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)

    # NUNCA armazenamos senha em texto plano — apenas o hash (bcrypt/argon2).
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # Desativacao logica (soft delete): preserva historico de revisoes.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    role: Mapped[RoleUsuario] = mapped_column(_role_enum, nullable=False, default=RoleUsuario.DI)

    # EST-1 (2026-09-01): todo token cuja SESSAO comecou antes deste instante
    # e recusado. Nulo = nunca revogado (a esmagadora maioria), e nulo nao e
    # "revogado em 1970": e ausencia de revogacao, que e o estado normal.
    #
    # Por que a coluna existe. Ate esta data a unica alavanca contra um token
    # vazado era DESATIVAR a conta — que funciona (o usuario e relido do banco
    # a cada requisicao) e derruba a pessoa junto com o atacante. Trocar a
    # senha nao derrubava nada, e o proprio endpoint dizia isso na docstring.
    # Numa conta comprometida, "troque a senha" e o primeiro conselho que
    # qualquer um da, e ate aqui ele nao fazia efeito nenhum sobre quem ja
    # estava dentro.
    #
    # O corte e pelo `sli` do token (inicio da SESSAO), nao pelo `iat`
    # (emissao). Um token renovado tem `iat` novo e `sli` original: cortar
    # por `iat` deixaria a sessao revogada sobreviver a uma renovacao feita
    # um segundo depois — que e exatamente o que um atacante com token vivo
    # faria.
    sessoes_revogadas_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Relacionamentos -------------------------------------------------
    # Vinculos explicitos usuario<->projeto (objeto de associacao, RF-003).
    vinculos_projetos: Mapped[List["UsuarioProjeto"]] = relationship(
        back_populates="usuario",
        cascade="all, delete-orphan",
    )

    # Atalho de leitura M:N: projetos que este usuario pode acessar.
    # `viewonly=True` porque a ESCRITA do vinculo e feita via UsuarioProjeto.
    projetos: Mapped[List["ProjetoCurso"]] = relationship(
        secondary="usuarios_projetos",
        back_populates="usuarios",
        viewonly=True,
    )

    # Historico de revisoes enviadas por este usuario (RF-026).
    revisoes: Mapped[List["RevisaoSCORM"]] = relationship(back_populates="usuario")

    def __repr__(self) -> str:  # pragma: no cover — apenas para debug/logs
        return f"<Usuario id={self.id} email={self.email!r} role={self.role.value}>"


# ---------------------------------------------------------------------------
# Cliente (RF-004)
# ---------------------------------------------------------------------------
class Cliente(Base):
    """Cliente final (empresa) dono dos projetos/cursos."""

    __tablename__ = "clientes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    nome: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # `server_default=func.now()`: o timestamp e gerado pelo BANCO, garantindo
    # consistencia mesmo com multiplos servidores de aplicacao/workers.
    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Um cliente possui N projetos.
    #
    # SEM `cascade="all, delete-orphan"` de proposito (auditoria tecnica,
    # achado D.1): o RF-002 nunca pede para EXCLUIR cliente/projeto, so
    # ativar/inativar — exclusao definitiva nao e uma operacao do produto.
    # Com o cascade, `db.delete(cliente)` faria o SQLAlchemy tentar apagar
    # cada `ProjetoCurso` em Python, e um projeto com revisoes bateria no
    # `ondelete="RESTRICT"` de `revisoes_scorm.projeto_id` no meio da
    # cascata — IntegrityError confuso, em vez de uma falha previsivel logo
    # na FK `clientes.id` (que so cascade= no nivel do banco, nao aqui).
    projetos: Mapped[List["ProjetoCurso"]] = relationship(
        back_populates="cliente",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Cliente id={self.id} nome={self.nome!r}>"


# ---------------------------------------------------------------------------
# ProjetoCurso (RF-004)
# ---------------------------------------------------------------------------
class ProjetoCurso(Base):
    """Projeto/curso de um Cliente; unidade de permissao do usuario revisor."""

    __tablename__ = "projetos_cursos"

    # Evita projetos homonimos dentro do MESMO cliente (permitido entre
    # clientes diferentes).
    __table_args__ = (
        UniqueConstraint("cliente_id", "nome", name="uq_projeto_cliente_nome"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    cliente_id: Mapped[int] = mapped_column(
        ForeignKey("clientes.id", ondelete="CASCADE"), index=True, nullable=False
    )

    nome: Mapped[str] = mapped_column(String(255), nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # --- Relacionamentos -------------------------------------------------
    cliente: Mapped["Cliente"] = relationship(back_populates="projetos")

    # Vinculos explicitos com usuarios (RF-003).
    vinculos_usuarios: Mapped[List["UsuarioProjeto"]] = relationship(
        back_populates="projeto",
        cascade="all, delete-orphan",
    )

    # Atalho de leitura M:N: usuarios (DIs) com acesso a este projeto.
    usuarios: Mapped[List["Usuario"]] = relationship(
        secondary="usuarios_projetos",
        back_populates="projetos",
        viewonly=True,
    )

    # Revisoes SCORM submetidas a este projeto (RF-026).
    revisoes: Mapped[List["RevisaoSCORM"]] = relationship(back_populates="projeto")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ProjetoCurso id={self.id} nome={self.nome!r} cliente_id={self.cliente_id}>"


# ---------------------------------------------------------------------------
# UsuarioProjeto — tabela associativa M:N (RF-003)
# ---------------------------------------------------------------------------
class UsuarioProjeto(Base):
    """
    Vinculo explicito Usuario revisor <-> Projeto.

    Regra de negocio (RF-003 + RF-040): um usuario revisor (DI, DG ou Equipe
    de Revisao) SO pode visualizar/enviar revisoes para projetos presentes
    nesta tabela. Os tres perfis usam o MESMO modelo de permissao, por isso a
    v1.1 nao exigiu mudanca estrutural aqui.

    Modelada como "association object" (e nao Table anonima) para permitir,
    no futuro, campos de auditoria (ex.: quem concedeu o acesso e quando).
    """

    __tablename__ = "usuarios_projetos"

    # Indice por `projeto_id` (BD-2 / achado D.4). A chave primaria composta ja
    # gera um indice, mas com `usuario_id` na FRENTE: ele serve "quais projetos
    # este usuario acessa" e nao serve "quem acessa este projeto", que e a
    # pergunta feita ao revogar acesso e ao desativar um projeto.
    #
    # Vale duplamente desde o BD-1: com `PRAGMA foreign_keys=ON`, apagar um
    # `projetos_cursos` obriga o SQLite a procurar as linhas filhas para
    # executar o `ondelete="CASCADE"` — sem indice na coluna filha, isso e uma
    # varredura completa desta tabela a cada exclusao. E recomendacao explicita
    # da documentacao do SQLite indexar a coluna filha de toda FK.
    __table_args__ = (
        Index("ix_usuarios_projetos_projeto_id", "projeto_id"),
    )

    # Chave primaria composta: impede vinculos duplicados por construcao.
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True
    )
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos_cursos.id", ondelete="CASCADE"), primary_key=True
    )

    # Auditoria minima do vinculo.
    data_vinculo: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # --- Relacionamentos -------------------------------------------------
    usuario: Mapped["Usuario"] = relationship(back_populates="vinculos_projetos")
    projeto: Mapped["ProjetoCurso"] = relationship(back_populates="vinculos_usuarios")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<UsuarioProjeto usuario_id={self.usuario_id} projeto_id={self.projeto_id}>"


# ---------------------------------------------------------------------------
# RegraEstilo (RF-012, RF-014) — P1.5 fatia 1
# ---------------------------------------------------------------------------
class RegraEstilo(Base):
    """
    Uma regra de estilo do cliente ou de um projeto especifico.

    Substitui as 4 regras que viviam fixas em `_obter_regras_ativas()` no
    worker. Enquanto elas estavam no codigo, cadastrar um cliente novo exigia
    editar Python e reiniciar o worker — o diferencial do produto ("revisa
    segundo as regras DO SEU cliente") era, na pratica, um mock.

    Precedencia (RF-014), resolvida pela combinacao dos dois FKs:

        projeto_id PREENCHIDO -> regra deste projeto/curso
        projeto_id NULO       -> regra de todo o cliente

    Uma tabela so, em vez de duas: a consulta e um unico SELECT com
    `projeto_id IN (:projeto, NULL)`, e a regra mais especifica vence quando
    o mesmo termo aparece nos dois niveis. Duas tabelas dobrariam a consulta
    sem ganhar expressividade.

    Os niveis "guia da revisao", "PT-BR geral" e "sugestao da IA" do RF-014
    NAO sao linhas desta tabela: o guia entra na fatia do RF-011 (upload), e
    os dois ultimos ja vivem no texto do system prompt.
    """

    __tablename__ = "regras_estilo"

    # Por que dois indices unicos PARCIAIS em vez de um UniqueConstraint
    # simples em (cliente_id, projeto_id, termo): em SQL, NULL nunca e igual a
    # NULL, entao um UNIQUE que inclui `projeto_id` NAO impede duas regras de
    # CLIENTE com o mesmo termo (as duas teriam projeto_id NULL e o banco as
    # trataria como distintas). O resultado seria o termo repetido no prompt,
    # com duas recomendacoes possivelmente conflitantes. Os dois indices
    # abaixo cobrem os dois casos de verdade.
    # A condicao `revisao_id IS NULL` nos dois primeiros indices e o que separa
    # o CATALOGO das regras efemeras (RF-013). Sem ela, um DI nao conseguiria
    # criar uma regra efemera para um termo que o cliente ja tem no catalogo —
    # que e exatamente o caso de uso: "nesta revisao, 'Empregado' vira outra
    # coisa". O terceiro indice impede o DI de duplicar o mesmo termo dentro
    # da propria revisao.
    __table_args__ = (
        Index(
            "uq_regra_projeto_termo",
            "projeto_id",
            "termo",
            unique=True,
            sqlite_where=text("projeto_id IS NOT NULL AND revisao_id IS NULL"),
            postgresql_where=text("projeto_id IS NOT NULL AND revisao_id IS NULL"),
        ),
        Index(
            "uq_regra_cliente_termo",
            "cliente_id",
            "termo",
            unique=True,
            sqlite_where=text(
                "cliente_id IS NOT NULL AND projeto_id IS NULL AND revisao_id IS NULL"
            ),
            postgresql_where=text(
                "cliente_id IS NOT NULL AND projeto_id IS NULL AND revisao_id IS NULL"
            ),
        ),
        Index(
            "uq_regra_revisao_termo",
            "revisao_id",
            "termo",
            unique=True,
            sqlite_where=text("revisao_id IS NOT NULL"),
            postgresql_where=text("revisao_id IS NOT NULL"),
        ),
        # Nivel da CASA (RF-051): so o `termo` identifica a regra, porque nao
        # ha cliente nem projeto para compor a chave. Precisa de indice
        # proprio pela razao de sempre — com `cliente_id` nulo, o indice de
        # cliente acima nao dedupe nada (NULL != NULL).
        Index(
            "uq_regra_casa_termo",
            "termo",
            unique=True,
            sqlite_where=text(
                "cliente_id IS NULL AND projeto_id IS NULL AND revisao_id IS NULL"
            ),
            postgresql_where=text(
                "cliente_id IS NULL AND projeto_id IS NULL AND revisao_id IS NULL"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Dono da regra. CASCADE acompanha `projetos_cursos.cliente_id`: se um dia
    # um cliente for de fato removido do banco, as regras dele vao junto — nao
    # ha sentido em regra orfa. (O produto nao expoe exclusao de cliente; ver
    # achado D.1 da auditoria.)
    #
    # NULO = PADRAO DA CASA (RF-051): regra da Revvo, valida para todas as
    # revisoes de todos os clientes. Ate a fatia 5 este campo era obrigatorio,
    # e por isso o que a Revvo considera boa revisao vivia dentro do system
    # prompt, em Python — a fatia 1 tirou as regras do codigo para o cliente e
    # deixou a casa para tras.
    cliente_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("clientes.id", ondelete="CASCADE"), index=True, nullable=True
    )

    # NULO = a regra vale para todos os projetos do cliente.
    projeto_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projetos_cursos.id", ondelete="CASCADE"), index=True, nullable=True
    )

    # --- Regra efemera de uma revisao (RF-013) ---------------------------
    # NULO  = regra de CATALOGO (persistente). So AdminGlobal cria.
    # PREENCHIDO = regra que vale APENAS naquela revisao. E o que o DI cria:
    #              ele ajusta a revisao que esta na mao dele sem alterar o
    #              padrao do cliente para todo mundo.
    #
    # CASCADE porque uma regra efemera nao sobrevive a revisao que a criou —
    # apagada a revisao, a regra perde o unico contexto em que existia.
    revisao_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("revisoes_scorm.id", ondelete="CASCADE"), index=True, nullable=True
    )

    # Quem cadastrou. RESTRICT (e nao CASCADE) pelo mesmo motivo de
    # `revisoes_scorm.usuario_id`: a trilha de "quem mandou apontar isso" nao
    # deve sumir junto com o usuario — desative o usuario, nao o apague.
    criado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT"), index=True, nullable=True
    )

    tipo: Mapped[TipoRegra] = mapped_column(_tipo_regra_enum, nullable=False)

    # O termo ou padrao que dispara a regra ("Empregado", "voce/tu misturados").
    termo: Mapped[str] = mapped_column(String(255), nullable=False)

    # O que fazer no lugar ("Colaborador", "Usar sempre 'voce'").
    recomendacao: Mapped[str] = mapped_column(String(500), nullable=False)

    severidade: Mapped[SeveridadeApontamento] = mapped_column(
        _severidade_enum, nullable=False, default=SeveridadeApontamento.MEDIA
    )

    # Texto (dominio do DI) x Interface (dominio do DG, RF-040a). O relatorio
    # filtra por isto, entao a regra ja nasce sabendo de quem e a decisao.
    escopo: Mapped[EscopoApontamento] = mapped_column(
        _escopo_enum, nullable=False, default=EscopoApontamento.TEXTO
    )

    # Desativar em vez de excluir: uma regra que ja gerou apontamento em
    # revisoes passadas nao deve sumir do historico.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # --- Regra da casa que nao se negocia (RF-051) -----------------------
    # So faz sentido em regra de CASA (cliente_id nulo). Marca o caso em que a
    # precedencia normal se inverte: inclusividade, acessibilidade e
    # conformidade nao devem ser desligadas por uma regra de projeto.
    #
    # Quando isto e True e uma regra mais especifica disputa o mesmo termo, a
    # regra da casa VENCE e o conflito e registrado (log + snapshot). Escolher
    # em silencio seria repetir o defeito que a v1.6 §2 descreve: nada quebra,
    # so sai apontamento errado no curso do cliente.
    nao_negociavel: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    data_atualizacao: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), onupdate=func.now(), nullable=True
    )

    # --- Relacionamentos -------------------------------------------------
    cliente: Mapped["Cliente"] = relationship()
    projeto: Mapped[Optional["ProjetoCurso"]] = relationship()

    def como_dict(self) -> dict:
        """
        Formato consumido pelo prompt da IA.

        Mantido IDENTICO ao dicionario que o mock devolvia, de proposito: a
        troca do mock pelo banco nao deve alterar um byte do system prompt,
        senao a comparacao "antes x depois" da revisao fica impossivel.
        """
        return {
            "tipo": self.tipo.value,
            "termo": self.termo,
            "recomendacao": self.recomendacao,
            "severidade": self.severidade.value,
            "escopo": self.escopo.value,
        }

    def __repr__(self) -> str:  # pragma: no cover
        alvo = f"projeto={self.projeto_id}" if self.projeto_id else f"cliente={self.cliente_id}"
        return f"<RegraEstilo id={self.id} {alvo} termo={self.termo!r}>"


# ---------------------------------------------------------------------------
# PaletaMarca (RF-050) — P6.5
# ---------------------------------------------------------------------------
class PaletaMarca(Base):
    """
    Cores proibidas e/ou permitidas por cliente/projeto (RF-050).

    Por que NAO cabe em `regras_estilo`: aquela tabela alimenta exclusivamente
    o prompt de revisao de TEXTO, e nenhum valor de `TipoRegra` e cromatico.
    Uma regra de cor cadastrada la seria aceita pelo banco e simplesmente nao
    produziria apontamento nenhum — o pior tipo de falha, silenciosa e
    plausivel (v1.7 §1.2).

    Tres niveis, como o resto do cadastro: sem cliente = padrao da casa;
    com cliente = do cliente; com projeto = do projeto. A resolucao e CAMPO A
    CAMPO em `services/marca.py`.

    `cores_proibidas` e `cores_permitidas` sao listas JSON de `#rrggbb`. Ter as
    duas e proposital: proibir e o caso comum ("nunca use o vermelho do
    concorrente"), mas ha clientes com paleta fechada, onde o certo e listar o
    que PODE e apontar todo o resto.
    """

    __tablename__ = "paletas_marca"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    cliente_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("clientes.id", ondelete="CASCADE"), index=True, nullable=True
    )
    projeto_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projetos_cursos.id", ondelete="CASCADE"),
        index=True, nullable=True,
    )
    cores_proibidas: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cores_permitidas: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover
        alvo = (
            f"projeto={self.projeto_id}" if self.projeto_id
            else (f"cliente={self.cliente_id}" if self.cliente_id else "casa")
        )
        return f"<PaletaMarca id={self.id} {alvo}>"


# ---------------------------------------------------------------------------
# ConfiguracaoIA (CFG-1) — qual IA atende cada tipo de tarefa
# ---------------------------------------------------------------------------
class ConfiguracaoIA(Base):
    """
    Provedor e modelo de IA por tipo de tarefa, escolhidos na tela.

    Por que existe (2026-08-06): ate aqui isso era decisao de ARQUIVO —
    `IA_TEXTO_PROVEDOR`/`IA_TEXTO_MODELO` e seus pares no `.env`. Trocar exigia
    editar o arquivo no servidor e reiniciar o worker, e sao duas linhas que
    precisam andar juntas: trocar so o provedor mandou nome de modelo do Google
    para a API da Anthropic e custou a revisao #47 inteira (v3.1).

    UMA LINHA POR TIPO, e nao seis colunas numa linha so: a Fase 4 preve
    transcricao de video, e acrescentar um tipo passa a ser INSERT em vez de
    migracao de coluna. O preco e um `UNIQUE` em `tipo`, que e barato.

    NULO SIGNIFICA "NAO CONFIGURADO", e cai para o `.env` — nunca "vazio
    deliberado". E o que garante que quem nao abrir a tela continue exatamente
    onde estava, e e a mesma regra do `escopo_json` (2026-08-02).

    NAO ha nivel por cliente ou projeto, por decisao: o gabarito (P2.7) mede
    qualidade comparando revisoes, e um modelo por projeto transformaria cada
    revisao numa configuracao diferente. `revisoes_scorm.ia_provedor/ia_modelo`
    ja congelam o que valeu em cada uma, entao a troca continua rastreavel.
    """

    __tablename__ = "configuracoes_ia"

    # Tipos aceitos. Espelham as tres familias de variavel que ja existiam no
    # `.env` — e a mesma separacao que `services/ia.py` ja implementava.
    TIPOS: tuple[str, ...] = ("texto", "visual", "guia")

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tipo: Mapped[str] = mapped_column(
        String(32), nullable=False, unique=True, index=True
    )
    provedor: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    modelo: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    # Quem trocou e quando. RESTRICT como o resto da trilha: apagar o usuario
    # nao pode deixar orfa a resposta de "quem mandou usar este modelo?".
    atualizado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT"), nullable=True
    )
    data_atualizacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<ConfiguracaoIA {self.tipo}: "
            f"{self.provedor or '(herda)'}/{self.modelo or '(herda)'}>"
        )


# ---------------------------------------------------------------------------
# GuiaEstilo e RegraCandidata (RF-011) — P1.5 fatia 4
# ---------------------------------------------------------------------------
class GuiaEstilo(Base):
    """
    Um guia de estilo enviado pelo cliente (PDF/DOCX/XLSX/CSV) — RF-011.

    O guia e o DOCUMENTO, nao a regra. Dele a IA extrai `RegraCandidata`s, que
    so viram `RegraEstilo` depois de aprovadas por uma pessoa.

    Escopo segue a mesma convencao das outras tabelas do P1.5:
        cliente_id nulo             -> guia da casa (padrao Revvo)
        cliente_id + projeto_id nulo -> guia do cliente
        cliente_id + projeto_id      -> guia daquele curso
    """

    __tablename__ = "guias_estilo"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    cliente_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("clientes.id", ondelete="CASCADE"), index=True, nullable=True
    )
    projeto_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projetos_cursos.id", ondelete="CASCADE"), index=True, nullable=True
    )

    nome_arquivo: Mapped[str] = mapped_column(String(255), nullable=False)

    # Caminho em disco, como em `revisoes_scorm`: o arquivo nao entra no banco.
    caminho_arquivo: Mapped[str] = mapped_column(String(1024), nullable=False)

    formato: Mapped[FormatoGuia] = mapped_column(_formato_guia_enum, nullable=False)

    status: Mapped[StatusGuia] = mapped_column(
        _status_guia_enum, nullable=False, default=StatusGuia.PENDENTE, index=True
    )

    # Mensagem de erro quando `status = Falha`. Guardada para o Admin entender
    # por que nao saiu candidata nenhuma, em vez de ver uma tela vazia.
    erro: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    total_candidatas: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    # O que a IA entendeu do documento (2026-08-01), em JSON: se reconheceu um
    # guia de estilo, resumo, temas cobertos e o que NAO virou regra.
    #
    # Existe porque a contagem de candidatas nao responde a pergunta que quem
    # aprova precisa fazer primeiro: "ela leu o guia certo?". Quarenta regras
    # extraidas de um contrato tambem sao quarenta regras.
    #
    # Nulo = guia processado antes deste campo existir. A tela omite a secao
    # nesse caso, em vez de exibir um resumo vazio que pareceria "a IA nao
    # entendeu nada".
    leitura_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    enviado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT"), index=True, nullable=True
    )

    data_envio: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    data_processamento: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    candidatas: Mapped[List["RegraCandidata"]] = relationship(
        back_populates="guia", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<GuiaEstilo id={self.id} {self.nome_arquivo!r} {self.status.value}>"


class RegraCandidata(Base):
    """
    Regra proposta pela IA a partir de um guia, aguardando decisao (RF-011).

    Por que uma tabela separada, e nao `RegraEstilo` com `is_active=False`:
    "inativa" ja significa "regra desligada pelo Admin". Reaproveitar o campo
    misturaria duas coisas diferentes — uma regra que alguem revisou e
    desligou, e uma saida de IA que ninguem olhou ainda. Na duvida sobre qual
    e qual, o risco e aprovar em massa o que nunca foi lido.
    """

    __tablename__ = "regras_candidatas"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    guia_id: Mapped[int] = mapped_column(
        ForeignKey("guias_estilo.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # Mesmos campos de uma RegraEstilo — a aprovacao copia daqui para la.
    tipo: Mapped[TipoRegra] = mapped_column(_tipo_regra_enum, nullable=False)
    termo: Mapped[str] = mapped_column(String(255), nullable=False)
    recomendacao: Mapped[str] = mapped_column(String(500), nullable=False)
    severidade: Mapped[SeveridadeApontamento] = mapped_column(
        _severidade_enum, nullable=False, default=SeveridadeApontamento.MEDIA
    )
    escopo: Mapped[EscopoApontamento] = mapped_column(
        _escopo_enum, nullable=False, default=EscopoApontamento.TEXTO
    )

    # O TRECHO DO GUIA que originou a proposta. E o campo que torna a revisao
    # humana possivel de verdade: sem ele, o Admin aprovaria a palavra da IA
    # sem poder conferir se o guia realmente diz aquilo.
    trecho_origem: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    status: Mapped[StatusCandidata] = mapped_column(
        _status_candidata_enum, nullable=False,
        default=StatusCandidata.PENDENTE, index=True,
    )

    # Preenchido na aprovacao: aponta para a regra que nasceu daqui.
    regra_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("regras_estilo.id", ondelete="SET NULL"), nullable=True
    )

    decidido_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT"), nullable=True
    )
    data_decisao: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    guia: Mapped["GuiaEstilo"] = relationship(back_populates="candidatas")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<RegraCandidata id={self.id} termo={self.termo!r} {self.status.value}>"


# ---------------------------------------------------------------------------
# CriterioQualidade (RF-041, RF-042) — P1.5 fatia 2
# ---------------------------------------------------------------------------
class CriterioQualidade(Base):
    """
    Criterios de revisao de qualidade de um cliente ou projeto (RF-041).

    Diferenca em relacao a `RegraEstilo`: regra e uma LISTA de itens objetivos
    ("nao escreva X, escreva Y"); criterio e um REGISTRO UNICO por escopo que
    descreve como revisar ("o tom e institucional, o publico e tecnico, veja
    estes exemplos de bom e ruim"). Por isso a precedencia funciona diferente:
    regras se combinam por termo, criterios se sobrepoem CAMPO A CAMPO.

    Campo a campo importa na pratica: um cliente define o publico-alvo uma vez,
    e um curso especifico sobrepoe so o tom, herdando o resto. Se a
    sobreposicao fosse do registro inteiro, esse curso perderia o publico-alvo
    do cliente por nao te-lo repetido — e ninguem notaria, porque o efeito e
    apenas um prompt um pouco pior.

    `categorias_ativas` cobre o RF-042: quais das categorias de qualidade
    valem para este projeto. NULO ou vazio = todas ativas (o padrao), o que
    mantem o comportamento anterior a esta fatia para quem nunca configurou.
    """

    __tablename__ = "criterios_qualidade"

    # Um registro por escopo. Mesma tecnica de indice parcial da RegraEstilo,
    # e pelo mesmo motivo: NULL nao e igual a NULL, entao um UNIQUE comum em
    # (cliente_id, projeto_id) deixaria passar dois criterios de cliente.
    __table_args__ = (
        Index(
            "uq_criterio_projeto",
            "projeto_id",
            unique=True,
            sqlite_where=text("projeto_id IS NOT NULL"),
            postgresql_where=text("projeto_id IS NOT NULL"),
        ),
        Index(
            "uq_criterio_cliente",
            "cliente_id",
            unique=True,
            sqlite_where=text("cliente_id IS NOT NULL AND projeto_id IS NULL"),
            postgresql_where=text("cliente_id IS NOT NULL AND projeto_id IS NULL"),
        ),
        # Criterio da CASA (RF-051): no maximo UMA linha global. Sem cliente
        # nem projeto, nao ha coluna para compor a chave — dai o indice sobre
        # a EXPRESSAO `(cliente_id IS NULL)`, que e constante para as linhas
        # cobertas pelo filtro e portanto so admite uma delas.
        Index(
            "uq_criterio_casa",
            text("(cliente_id IS NULL)"),
            unique=True,
            sqlite_where=text("cliente_id IS NULL AND projeto_id IS NULL"),
            postgresql_where=text("cliente_id IS NULL AND projeto_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # NULO = criterio da CASA (RF-051), valido para todos os clientes.
    cliente_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("clientes.id", ondelete="CASCADE"), index=True, nullable=True
    )

    # NULO = criterio de todo o cliente.
    projeto_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projetos_cursos.id", ondelete="CASCADE"), index=True, nullable=True
    )

    # Instrucoes em texto livre — o campo que mais "ensina" a IA (RF-041).
    instrucoes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Registro desejado ("institucional e cordial", "direto e tecnico").
    tom: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    publico_alvo: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # JSON: [{"ruim": "...", "bom": "...", "nota": "..."}]. Guardado como texto
    # porque e material de prompt, nao dado consultavel — mesma decisao ja
    # tomada em `resumo_aplicacao`. Uma tabela de exemplos so faria sentido se
    # alguem fosse filtrar ou ordenar por exemplo, o que o produto nao pede.
    exemplos: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # JSON com os valores de CategoriaApontamento ativos (RF-042).
    # NULO/vazio = todas. Guardar a lista de ATIVAS (em vez das desativadas)
    # tem uma consequencia boa: categoria nova criada no futuro ja nasce
    # DESATIVADA para quem tem lista explicita, em vez de aparecer sozinha no
    # relatorio de um cliente que nunca pediu por ela.
    categorias_ativas: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    data_atualizacao: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), onupdate=func.now(), nullable=True
    )

    # --- Relacionamentos -------------------------------------------------
    cliente: Mapped["Cliente"] = relationship()
    projeto: Mapped[Optional["ProjetoCurso"]] = relationship()

    def __repr__(self) -> str:  # pragma: no cover
        alvo = f"projeto={self.projeto_id}" if self.projeto_id else f"cliente={self.cliente_id}"
        return f"<CriterioQualidade id={self.id} {alvo}>"


# ---------------------------------------------------------------------------
# RevisaoSCORM (RF-026)
# ---------------------------------------------------------------------------
class RevisaoSCORM(Base):
    """
    Registro de uma submissao de pacote SCORM para revisao linguistica.

    O arquivo .zip (ate 1GB — RF-005) NAO e armazenado no banco: apenas o
    caminho em disco. O processamento pesado (extracao + IA) ocorre em
    background via Celery, que atualiza o campo `status` a cada etapa.

    Serve tambem como o "relatorio" do RF-022: a expiracao de 30 dias
    (RNF-009) e um campo desta tabela, em vez de uma entidade separada —
    o conjunto (revisao + apontamentos) E o relatorio.
    """

    __tablename__ = "revisoes_scorm"

    # Indice composto (usuario_id, status) — BD-2 / achado D.3.
    #
    # A consulta que ele serve e a do teto de revisoes simultaneas
    # (`app/api/routers/upload.py`): conta as revisoes do usuario cujo status
    # esta "em andamento", e roda ANTES de gravar o arquivo em TODO upload. Com
    # so `ix_revisoes_scorm_usuario_id`, o SQLite acha as linhas do usuario pelo
    # indice e depois abre CADA UMA na tabela para ler o status. Com as duas
    # colunas juntas, a contagem sai do proprio indice.
    #
    # A ordem das colunas nao e arbitraria: `usuario_id` primeiro porque a
    # consulta e sempre por igualdade nele; `status` depois, porque entra como
    # `IN (...)`. O inverso serviria menos consulta.
    __table_args__ = (
        Index("ix_revisoes_usuario_status", "usuario_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Quem enviou. `RESTRICT` preserva a trilha de auditoria: um usuario com
    # revisoes nao pode ser excluido fisicamente (usar is_active=False).
    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="RESTRICT"), index=True, nullable=False
    )

    # Para qual projeto a revisao foi submetida.
    projeto_id: Mapped[int] = mapped_column(
        ForeignKey("projetos_cursos.id", ondelete="RESTRICT"), index=True, nullable=False
    )

    # Nome original do upload (exibicao ao usuario). O arquivo fisico usa um
    # nome interno seguro/aleatorio para evitar path traversal e colisoes.
    nome_arquivo_original: Mapped[str] = mapped_column(String(255), nullable=False)

    # Caminho do .zip na area temporaria do servidor (limpo apos conclusao).
    # 1024 chars comporta caminhos longos de diretorios temporarios.
    caminho_arquivo_temp: Mapped[str] = mapped_column(String(1024), nullable=False)

    # Estado do pipeline assincrono — indexado, pois o dashboard filtra por
    # status ("minhas revisoes em andamento") com frequencia.
    status: Mapped[StatusRevisao] = mapped_column(
        _status_enum, nullable=False, default=StatusRevisao.PENDENTE, index=True
    )

    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Retencao de 30 dias do relatorio (RNF-009). Preenchido pelo worker ao
    # concluir; o job de limpeza remove revisoes com data_expiracao no passado.
    # Indexado porque o job varre exatamente por este campo.
    data_expiracao: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    # --- Pacote revisado (RF-035) ----------------------------------------
    # Caminho do .zip GERADO com os ajustes aprovados. Nulo enquanto ninguem
    # pediu a aplicacao. O .zip ORIGINAL nunca e sobrescrito: sao dois
    # arquivos distintos, para que uma aplicacao ruim jamais destrua a entrada.
    caminho_pacote_revisado: Mapped[Optional[str]] = mapped_column(
        String(1024), nullable=True
    )

    # Resumo da ultima aplicacao, para a tela explicar o que aconteceu:
    # quantos ajustes entraram, quantos foram recusados e por que.
    # JSON em texto: e um resumo de exibicao, nao dado consultavel.
    resumo_aplicacao: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    data_aplicacao: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Regras vigentes no momento da revisao (RF-041) ------------------
    # JSON com a lista de regras que de fato entraram no prompt desta revisao.
    #
    # Por que gravar o snapshot em vez de versionar o catalogo inteiro: a
    # pergunta que o RF-041 quer responder e "por que ESTE apontamento saiu?".
    # Uma vez que as regras vivem no banco e podem ser editadas, consultar
    # `regras_estilo` meses depois responde "o que vale hoje", nao "o que valia
    # naquele dia" — e a diferenca e exatamente o que uma auditoria procura.
    #
    # Esta e a parte IRRECUPERAVEL da decisao: versionamento do catalogo pode
    # ser acrescentado quando houver UI de edicao (P1.6), mas revisao rodada
    # sem registrar as regras vigentes perde essa historia para sempre.
    #
    # Efeito colateral util: torna o system prompt reproduzivel a partir do
    # banco, o que ajuda a depurar "a IA apontou isso por que?".
    regras_snapshot: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Mesma logica do `regras_snapshot`, para os criterios de qualidade
    # (RF-041): tom, publico-alvo, instrucoes livres, exemplos e categorias
    # ativas vigentes nesta revisao. Sao editaveis como as regras, entao valem
    # o mesmo congelamento — sem ele, "por que a IA usou este tom?" fica sem
    # resposta assim que alguem editar o criterio.
    criterios_snapshot: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- Consumo de IA desta revisao (P0.12) -----------------------------
    # Ate 2026-07-29 estes numeros existiam SO no log do worker, o que tornava
    # impossivel somar o consumo do mes: a unica resposta para "quanto gastamos"
    # era abrir o painel do fornecedor. Sem isso, o teto e o alerta de custo
    # (v1.1 secao 9) nao tinham base para existir.
    #
    # TODOS nulaveis de proposito. Nulo aqui significa "nao medido" — que e a
    # verdade para as revisoes anteriores a esta migracao. Gravar 0 nas linhas
    # historicas seria mentira aritmetica: elas consumiram IA, so nao foi
    # registrado. E `0` e `nao sei` precisam continuar distinguiveis para o
    # painel poder declarar cobertura parcial em vez de subestimar a conta.
    ia_provedor: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    ia_modelo: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ia_tokens_entrada: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ia_tokens_saida: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ia_tokens_cache_leitura: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    # Escrita de cache e cobrada MAIS CARO que entrada normal na Anthropic (e o
    # que o lote 1 faz ao gravar o prefixo). Ignora-la subestimaria justamente
    # a chamada mais cara da revisao.
    ia_tokens_cache_escrita: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )

    # Custo estimado em US$, CONGELADO no momento da revisao — mesma logica do
    # `regras_snapshot`: preco de tabela muda, e recalcular depois faria o
    # historico de custo mudar sozinho. Nulo quando o modelo nao tinha preco
    # configurado: o painel declara "N revisoes sem preco" em vez de somar zero
    # e informar uma conta menor do que a real.
    ia_custo_usd: Mapped[Optional[float]] = mapped_column(
        Numeric(12, 6, asdecimal=False), nullable=True
    )

    # Parecer andragogico e de engajamento (2026-08-01), em JSON.
    #
    # Coluna, e nao tabela: o parecer e um documento fechado sobre UMA revisao,
    # sempre lido inteiro e nunca consultado por criterio ("quais revisoes
    # falharam em `gancho_inicial`?" nao e pergunta que alguem faca hoje).
    # Uma tabela filha custaria migracao e join para servir uma leitura que o
    # JSON ja resolve — e a estrutura do parecer ainda vai mudar enquanto os
    # criterios amadurecem, o que uma coluna JSON absorve sem migrar de novo.
    #
    # Nulo = parecer nao gerado (revisao anterior a este marco, ou
    # `IA_PARECER_ATIVO` desligado). Distinguir de "gerado e vazio" importa: a
    # tela nao pode mostrar "nada a apontar" para um parecer que nunca rodou.
    parecer_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- O que o revisor pediu que fosse revisado (2026-08-02) -----------
    # `{"texto": true, "telas": false, "parecer": true}`.
    #
    # Ate aqui isso era decisao de AMBIENTE (`IA_VISUAL_ATIVA`,
    # `IA_PARECER_ATIVO` no `.env`, lidas no import do worker): valia para
    # todos, e mudar exigia editar arquivo e reiniciar o worker. Quem enviava
    # o material nao conseguia pedir "so o texto desta vez" nem ligar a
    # analise de telas num caso especifico.
    #
    # NULO = revisao anterior a esta coluna. Nao ha preenchimento retroativo:
    # nulo diz "nao registrado", que e a verdade para as 40 revisoes que ja
    # existiam — elas rodaram com o que o ambiente mandava, e inventar um
    # valor faria o historico afirmar uma escolha que ninguem fez.
    escopo_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Padrao de leitura. Existe aqui, e nao espalhado por worker e API, para
    # que "o que esta revisao pediu" tenha UMA resposta — a divergencia entre
    # dois lugares que respondem a mesma pergunta e o defeito que o P1.6
    # fatia 3 corrigiu na precedencia de regras.
    def escopo_pedido(self, padrao: dict | None = None) -> dict:
        """
        O que revisar nesta revisao. `padrao` cobre revisao sem escolha gravada.

        Texto vem ligado por omissao: e o produto original, e uma revisao que
        nao revisa texto nenhum nao e uma revisao — e um pedido enganado.
        """
        # `qa` (Revvisa 2.0, 2026-12-03): desligado por omissao. Revisao
        # antiga nao pediu QA — nulo continua significando "nao registrado".
        base = {"texto": True, "telas": False, "parecer": False, "qa": False}
        if padrao:
            base.update({k: bool(v) for k, v in padrao.items() if k in base})
        if not self.escopo_json:
            return base
        try:
            gravado = json.loads(self.escopo_json)
        except (ValueError, TypeError):
            return base
        if not isinstance(gravado, dict):
            return base
        base.update({k: bool(v) for k, v in gravado.items() if k in base})
        return base

    def escopos(self) -> dict | None:
        """
        Como terminou cada escopo pedido (P0.2), ou `None` se nao houver
        registro.

        Delega a leitura para `services/escopos.py` — a coluna e o dado bruto,
        e o vocabulario mora num lugar so. Import local pelo mesmo motivo de
        `decisao_de_aplicacao`: o servico importa deste modulo.
        """
        from app.services import escopos as svc_escopos  # noqa: PLC0415

        return svc_escopos.ler(self.escopos_json)

    def visual(self) -> dict | None:
        """
        O que a analise visual DE FATO fez, ou `None` se nao ha registro.

        `None` (e nao um dicionario vazio) de proposito, pela mesma razao de
        `passadas()`: "revisao anterior a este registro" e diferente de
        "analise visual nao fez nada". Quem monta a cobertura precisa calar
        num caso e falar no outro.

        Nunca levanta: registro ilegivel vale como registro ausente. Um JSON
        corrompido nao pode derrubar a tela de uma revisao que rodou e custou
        dinheiro.
        """
        if not self.visual_json:
            return None
        try:
            gravado = json.loads(self.visual_json)
        except (ValueError, TypeError):
            return None
        return gravado if isinstance(gravado, dict) else None

    def passadas(self) -> dict | None:
        """
        A contabilidade da revisao dupla, ou `None` se nao houver registro.

        `None` (e nao um dicionario com zeros) de proposito: "esta revisao e
        anterior a revisao dupla" e diferente de "fez zero passadas", e quem
        monta o relatorio precisa calar num caso e falar no outro. Devolver
        zeros faria a cobertura declarar "o texto foi revisado 0 vezes" sobre
        as 55 revisoes que rodaram antes desta coluna existir.

        Nunca levanta: registro ilegivel vale como registro ausente — um JSON
        corrompido nao pode derrubar a tela de resultados de uma revisao que
        rodou e custou dinheiro.
        """
        if not self.passadas_json:
            return None
        try:
            gravado = json.loads(self.passadas_json)
        except (ValueError, TypeError):
            return None
        return gravado if isinstance(gravado, dict) else None

    # --- Por que a revisao falhou (2026-08-01) ---------------------------
    # Ate esta data o motivo da falha existia SO no terminal do worker — e a
    # tela dizia isso com todas as letras: "Verifique o terminal do worker
    # para o motivo". Quem usa o sistema nao tem o terminal aberto, e muitas
    # vezes nem acesso a maquina; na pratica "Falha" era um beco sem saida.
    #
    # As causas mais comuns nao sao defeito de software e cada uma pede uma
    # acao diferente de quem esta na tela: conta sem credito (recarregar),
    # chave recusada (corrigir o .env), limite de taxa (esperar), arquivo
    # invalido (trocar o arquivo). Sem esta coluna, as quatro eram a mesma
    # tela cinza.
    #
    # Guarda MENSAGEM DE EXIBICAO, ja traduzida por
    # `app.core.erros.classificar_erro_de_ia` — nunca traceback e nunca
    # conteudo do pacote do cliente (RNF-006). Nulo = sem motivo registrado,
    # que e a verdade para as revisoes anteriores a esta migracao e para toda
    # revisao que nao falhou.
    erro: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # --- O que saiu da revisao por ser instrucao de producao (2026-08-06) --
    # `{"total": 213, "distintos": 41, "exemplos": [...], "motivos": {...}}`,
    # montado por `app.services.producao.resumir`.
    #
    # E a UNICA coisa do quadro de cobertura que nao da para derivar depois: ela
    # depende dos FRAGMENTOS, e o material do cliente e apagado na retencao de
    # 30 dias. Sem esta coluna, o descarte so existiria no log do worker — que e
    # exatamente onde o motivo da falha morava antes da coluna `erro`, e pelo
    # mesmo motivo nao servia: quem clicou nao le o terminal.
    #
    # Coluna JSON e nao tabela, pela mesma razao do `parecer_json`: e documento
    # fechado sobre uma revisao, lido sempre inteiro e nunca consultado por
    # pedaco.
    #
    # NULO = nada foi ignorado, OU a revisao e anterior a esta coluna. Os dois
    # casos levam a tela a nao mostrar a secao, que e o comportamento certo para
    # ambos — e por isso, aqui, nao valeu a pena distingui-los com uma terceira
    # forma de vazio.
    ignorados_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Qual versao do system prompt linguistico revisou este material
    # (`app/services/prompts.py`, 2026-08-12). Congela a versao como
    # `ia_provedor`/`ia_modelo` congelam o fornecedor: sem isso, comparar duas
    # revisoes depois do fato exigiria adivinhar qual prompt estava configurado
    # no dia — e a v3.6 mediu que o MESMO prompt varia 8,7 pontos de recall entre
    # rodadas, o que torna a adivinhacao inutil.
    #
    # NULO = revisao anterior ao versionamento, e isso e a verdade sobre as 54
    # primeiras. Sem preenchimento retroativo: escrever "v1" nelas afirmaria um
    # registro que nao existia, a mesma decisao do `escopo_json` e da coluna
    # `erro`. Quem le sabe que nulo significa "o unico prompt que havia".
    prompt_versao: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # Contabilidade da revisao DUPLA (2026-08-28, decisao do responsavel):
    # quantas passadas independentes a revisao de texto fez, quantos lotes,
    # quantos apontamentos as passadas CONFIRMARAM entre si e quantos vieram de
    # uma so. Documento fechado, lido inteiro — coluna JSON pelo mesmo motivo
    # do `parecer_json` e do `escopo_json`.
    #
    # Existe para o relatorio poder DECLARAR quantas vezes o material foi
    # olhado. Sem registro, a cobertura teria de afirmar a constante "sempre
    # duas", e isso viraria mentira no dia em que alguem operasse com
    # `IA_PASSADAS_TEXTO=1` — o defeito que este projeto persegue desde
    # 2026-08-02 ("ausencia de achado nao e aprovacao") e o mesmo motivo pelo
    # qual `escopo_json` existe em vez de a tela supor o padrao.
    #
    # NULO = revisao anterior a revisao dupla (as 55 primeiras), OU revisao que
    # nao pediu texto. Sem preenchimento retroativo: escrever "1 passada" nas
    # antigas seria verdade sobre o comportamento e mentira sobre o registro —
    # a mesma decisao do `prompt_versao`.
    passadas_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # O que a analise VISUAL de fato fez (P0.2, 2026-08-28).
    #
    # Ate esta data a cobertura declarava "As telas do curso, renderizadas em
    # navegador" a partir do `escopo_json` — ou seja, da CAIXA MARCADA no
    # envio. Navegador ausente, renderizacao vazia, todos os lotes visuais
    # perdidos: em todos esses casos a coluna "o que foi revisado" afirmava
    # que as telas haviam sido renderizadas e analisadas. E a familia de
    # 2026-08-02 ("ausencia de achado nao e aprovacao") dentro do modulo que
    # foi escrito para preveni-la.
    #
    # Guarda o que so o worker sabe em tempo de execucao e ninguem consegue
    # derivar depois: se o formato era aplicavel, de onde as telas viriam,
    # quantas foram encontradas, renderizadas, enviadas e analisadas, quantas
    # cairam pelo teto, quantos lotes se perderam — e, quando nao houve
    # nenhuma, POR QUE. Esse "por que" so existia no log do worker, que quem
    # clicou nao le.
    #
    # NULO = revisao anterior a esta coluna, OU revisao que nao pediu telas.
    # Sem preenchimento retroativo, pela mesma razao do `prompt_versao`.
    visual_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- Como terminou CADA escopo pedido (P0.2, 2026-09-01) -------------
    # `{"texto": {"estado": ..., "motivo": ...}, "visual": {...},
    #   "parecer": {...}}` — o vocabulario esta em `services/escopos.py`.
    #
    # Por que uma coluna nova, e nao os campos que ja existem: `visual_json`
    # cobre so as telas, `passadas_json` so o texto, e o PARECER nao tinha
    # onde deixar registro nenhum — falhar deixava `parecer_json` nulo, que e
    # o MESMO valor de "nao foi pedido". A etapa sumia da tela sem explicacao,
    # e a revisao ainda terminava `Concluido`.
    #
    # O `visual_json` continua existindo e nao foi absorvido: ele guarda o
    # DETALHE da execucao visual (quantas telas, quantos lotes, o teto), que a
    # cobertura ja consome. Este aqui guarda o DESFECHO de cada escopo, que e
    # o que o status global precisa consultar.
    #
    # NULO = revisao anterior a esta coluna. Sem preenchimento retroativo,
    # pela mesma razao do `prompt_versao` e do `visual_json`: inventar
    # desfecho para etapa que ninguem observou seria o defeito em outra
    # direcao.
    escopos_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- Quem esta EXECUTANDO esta revisao agora (P0.5, 2026-08-28) -------
    # A guarda anterior do worker era `if revisao.status in (Concluido,
    # Concluido Parcial): return` — uma LEITURA de status. Duas entregas
    # concorrentes da mesma tarefa (redelivery do Celery durante
    # `Revisando IA`, dois workers no prefork do M1/M2) liam o mesmo valor
    # nao-terminal, as duas seguiam, e as duas pagavam IA sobre a mesma
    # revisao. Pior que o custo dobrado: as duas usam a MESMA pasta
    # `extract_<id>`, e o `finally` de qualquer uma apaga o material da
    # outra no meio da extracao.
    #
    # O par abaixo e um LEASE, nao um cadeado: `token` diz quem detem, e
    # `expira_em` diz ate quando. Cadeado sem prazo troca "custo dobrado"
    # por "revisao presa para sempre" — o desfecho pior, e o que o pedido
    # do release manda evitar explicitamente.
    #
    # O prazo NAO e renovado durante a execucao, e isso e desenho, nao
    # esquecimento: o `task_time_limit` do M16 (hard, 3 h 10) mata a tarefa
    # ANTES de o lease vencer (4 h), entao um lease so pode expirar se a
    # execucao que o tomou ja estiver morta. A invariante que sustenta isso
    # — `hard < TTL <= visibility` — e verificada em teste, junto dos
    # numeros do M16 de onde ela sai.
    #
    # NULO nas duas colunas = ninguem executando. E o estado de toda revisao
    # anterior a esta coluna, de toda revisao ainda na fila e de toda
    # revisao ja terminada (o `finally` libera).
    processamento_token: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True
    )
    processamento_expira_em: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Relacionamentos -------------------------------------------------
    usuario: Mapped["Usuario"] = relationship(back_populates="revisoes")
    projeto: Mapped["ProjetoCurso"] = relationship(back_populates="revisoes")

    # Apontamentos do relatorio. `cascade` porque um apontamento nao existe
    # fora da sua revisao; `lazy="selectin"` evita N+1 ao montar o relatorio.
    apontamentos: Mapped[List["Apontamento"]] = relationship(
        back_populates="revisao",
        cascade="all, delete-orphan",
        order_by="Apontamento.id",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<RevisaoSCORM id={self.id} arquivo={self.nome_arquivo_original!r} "
            f"status={self.status.value}>"
        )


# ---------------------------------------------------------------------------
# Apontamento (RF-016, RF-022, RF-026, RF-042, RF-043)
# ---------------------------------------------------------------------------
class Apontamento(Base):
    """
    Um problema identificado pela revisao — a linha do relatorio.

    Ciclo de vida:
        1. Criado pelo worker (status 'Pendente') a partir da resposta da IA.
        2. Triado pelo usuario revisor via PUT (Aceito/Rejeitado/Ignorado)
           com observacao opcional.
        3. Os 'Aceito' + objetivos alimentam a aplicacao de ajustes (RF-035);
           `AjusteAplicado` referenciara este registro para o diff (RF-043).

    Os campos `escopo`, `captura_ref` e `coordenadas` existem desde ja, nulos
    no pipeline de texto, para que a revisao visual (v1.2/RF-045 e RF-047)
    entre sem migracao de esquema.
    """

    __tablename__ = "apontamentos"

    # Indice composto (revisao_id, status) — BD-2 / achado D.3.
    #
    # E a tabela que mais cresce (5.000 apontamentos por revisao no pior caso do
    # RNF de desempenho) e a consulta mais repetida da triagem e "os
    # apontamentos DESTA revisao com ESTE status" — a tela filtra por status a
    # cada clique de aba, e a aplicacao de ajustes (RF-035) busca exatamente os
    # `Aceito` de uma revisao.
    #
    # `ix_apontamentos_revisao_id` e `ix_apontamentos_status` ja existiam
    # separados; o SQLite usa UM indice por tabela na maioria dos planos, entao
    # ter os dois nao equivale a ter o composto.
    __table_args__ = (
        Index("ix_apontamentos_revisao_status", "revisao_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    revisao_id: Mapped[int] = mapped_column(
        ForeignKey("revisoes_scorm.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # --- Localizacao -----------------------------------------------------
    # Caminho relativo dentro do pacote (ex.: "conteudo/aula1.html").
    arquivo: Mapped[str] = mapped_column(String(1024), nullable=False)

    # Nome da tela conforme percebido pelo aluno — derivado do <title> do HTML.
    # Nulo quando a origem nao tem titulo (ex.: arquivos .js).
    tela_estimada: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Tipo do elemento de origem: "html", "js" ou o atributo especifico
    # (ex.: "img[alt]", "input[placeholder]"). Alimenta o filtro do relatorio.
    tipo_elemento: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Ancora para escrever de volta no pacote (RF-035), em JSON.
    #
    # `tipo_elemento` diz QUE COISA e ("js:config", "img[alt]") e serve ao
    # relatorio. A ancora diz ONDE EXATAMENTE aquele texto vive no arquivo, e
    # serve a aplicacao do ajuste. Sao propositos diferentes, e por isso duas
    # colunas: o `tipo_elemento` tem 64 caracteres e truncava caminhos JSON
    # profundos do Storyline — perda inofensiva no relatorio, fatal para
    # escrever no lugar certo.
    #
    # Nulo quando a IA aponta um trecho que nao foi possivel localizar no
    # conteudo extraido. Nesse caso `objetivo` tambem cai para False.
    # Ver `app/services/ancoragem.py` para o formato.
    ancora: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- Conteudo do apontamento -----------------------------------------
    # Text (nao String) porque um trecho pode ser um paragrafo inteiro.
    trecho_original: Mapped[str] = mapped_column(Text, nullable=False)
    sugestao: Mapped[str] = mapped_column(Text, nullable=False)
    justificativa: Mapped[str] = mapped_column(Text, nullable=False)

    categoria: Mapped[CategoriaApontamento] = mapped_column(
        _categoria_enum, nullable=False, index=True
    )
    severidade: Mapped[SeveridadeApontamento] = mapped_column(
        _severidade_enum, nullable=False, index=True
    )
    escopo: Mapped[EscopoApontamento] = mapped_column(
        _escopo_enum, nullable=False, default=EscopoApontamento.TEXTO, index=True
    )

    # --- Politica de aplicacao automatica (RF-035) -----------------------
    # True apenas para correcoes inequivocas (ortografia, gramatica, pontuacao,
    # termo proibido com substituto). Ver `auto_aplicavel` abaixo: ser objetivo
    # e necessario, mas nao suficiente.
    objetivo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Regra/criterio que motivou o apontamento (RF-043). Texto por enquanto;
    # vira FK para `regras_estilo`/`criterios_qualidade` quando existirem.
    regra_origem: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # --- Agrupamento de ocorrencias (v1.1, secao 10) ---------------------
    # Hash de (categoria + trecho + sugestao): o mesmo erro repetido em 30
    # telas compartilha a chave, permitindo colapsar 30 linhas em 1 no
    # relatorio (RNF: ate 5.000 apontamentos em <=5s).
    # Quantas passadas INDEPENDENTES da revisao dupla acharam este
    # apontamento (P0.6, 2026-08-28).
    #
    # NULO significa "a pergunta nao se aplica": revisao de UMA passada (onde
    # todo achado vem de uma so, e chamar isso de divergencia nao diria nada)
    # ou revisao anterior a revisao dupla. 1 = so uma das N passadas o viu.
    # 2+ = passadas independentes concordaram.
    #
    # Existe porque a uniao das passadas devolvia uma lista PLANA: um achado
    # que so uma passada viu chegava a triagem indistinguivel de um que as
    # duas confirmaram, e podia ser aceito em lote do mesmo jeito. "Ganhar
    # confianca equivalente" nao e uma metafora neste sistema — e a diferenca
    # entre ir e nao ir para o arquivo do cliente a partir de um clique so.
    passadas_que_acharam: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )

    grupo_ocorrencia: Mapped[str] = mapped_column(String(40), nullable=False, index=True)

    # --- Triagem pelo revisor (RF-016/RF-022) ----------------------------
    status: Mapped[StatusApontamento] = mapped_column(
        _status_apontamento_enum,
        nullable=False,
        default=StatusApontamento.PENDENTE,
        index=True,
    )
    # Observacao livre do revisor (DI, DG ou Equipe de Revisao).
    observacao_revisor: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # --- Edicao manual do ajuste pelo revisor (RF-035b) -------------------
    # Quando o revisor NAO concorda com a redacao proposta pela IA, ele
    # reescreve a sugestao aqui mesmo, e o ajuste editado e aplicado no pacote.
    #
    # Guardamos o texto ORIGINAL da IA em vez de sobrescrever e esquecer: sem
    # ele nao ha como medir onde a IA erra a redacao (que e diferente de errar
    # o diagnostico), e essa e justamente a informacao que faz o sistema
    # melhorar. O relatorio mostra os dois.
    sugestao_original: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    editado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    data_edicao: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Ancoragem visual (v1.2/RF-047) — nulo no pipeline de texto -------
    # Referencia da captura de tela que originou o apontamento visual.
    captura_ref: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    # Regiao com o problema, como "x,y,largura,altura" em pixels da captura.
    coordenadas: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    revisao: Mapped["RevisaoSCORM"] = relationship(back_populates="apontamentos")

    # Origens em JavaScript que NUNCA podem ser reescritas automaticamente.
    # `js` (sem sufixo) e a marcacao antiga, mantida para nao reabilitar
    # registros gravados antes da classificacao por contexto.
    _JS_BLOQUEADOS = ("js", "js:codigo", "js:chave")

    # Caminhos que carregam o numero da tela no proprio nome. Medido nos
    # pacotes reais do projeto:
    #   ppt/slides/slide10.xml                      -> Slide 10
    #   preview/get_page_content/pt-BR/2235.html    -> Pagina 2235
    _RE_SLIDE = re.compile(r"slide(\d+)\.xml$", re.I)
    _RE_PAGINA_NUM = re.compile(r"/(\d+)\.html?$", re.I)

    @property
    def tela_rotulo(self) -> Optional[str]:
        """
        Onde procurar este apontamento, em linguagem de quem abre o material.

        Existe porque `tela_estimada` estava NULO em 100% dos apontamentos do
        banco (812 linhas, 39 revisoes, conferido em 2026-08-02): a coluna
        existia desde o inicio e nenhum extrator a preenchia. O efeito na tela
        era uma coluna "Tela" com um traco em toda linha — e, num material de
        centenas de telas, o revisor recebia a correcao sem saber onde ela fica.

        Agora o extrator de traducao do Storyline grava o nome da tela; para os
        demais formatos o numero JA ESTAVA no caminho do arquivo e so nao era
        lido. Derivar aqui faz o rotulo aparecer tambem nas revisoes ANTIGAS,
        que e onde o problema foi relatado.

        Devolve None quando nao ha como saber — melhor um traco honesto que um
        numero inventado.
        """
        if self.tela_estimada:
            return self.tela_estimada
        caminho = self.arquivo or ""
        achado = self._RE_SLIDE.search(caminho)
        if achado:
            return f"Slide {int(achado.group(1))}"
        achado = self._RE_PAGINA_NUM.search(caminho)
        if achado:
            return f"Pagina {achado.group(1)}"
        return None

    @property
    def auto_aplicavel(self) -> bool:
        """
        Indica se este apontamento pode ser gravado automaticamente na copia
        do pacote (RF-035).

        Condicoes cumulativas, refletindo as decisoes registradas:

            1. ser objetivo (nao subjetivo);
            2. NAO ser visual: layout exige alterar CSS, que e codigo
               (v1.2, secao 5);
            3. se vier de JavaScript, ser texto de CONTEUDO (`js:config`);
            4. ter ANCORA: sem ela nao se sabe ONDE escrever, e um
               buscar-e-substituir pelo texto trocaria a ocorrencia errada
               num arquivo onde o mesmo trecho aparece varias vezes.

        Sobre a condicao 3: a regra original bloqueava todo JavaScript. Ao
        testar um SCORM real de pagina unica, ficou claro que o conteudo do
        curso pode viver inteiro num arquivo de dados (`config.js`) — bloquear
        tudo tornaria a geracao do pacote revisado inutil nesses cursos.
        A extracao agora distingue:

            js:config -> texto em arquivo de conteudo, usado como VALOR
            js:chave  -> chave de objeto, indice ou valor de comparacao
            js:codigo -> string dentro de arquivo de logica

        Apenas `js:config` e liberado: nos outros dois casos, corrigir a grafia
        quebraria a logica do curso (risco "Quebra funcional do SCORM",
        v1.1 secao 9).

        Desde 2026-08-14 a decisao vem de `services/politica_aplicacao.py`, que
        acrescentou a barreira que faltava: **categoria editorial nunca e
        aplicada automaticamente, mesmo com `objetivo=true`**. Medido no banco,
        52 reescritas editoriais passavam por aqui porque a IA marcara o campo
        sozinha — entre elas uma frase inteira traduzida do ingles.
        """
        return self.decisao_de_aplicacao.pode_ser_aplicado

    @property
    def decisao_de_aplicacao(self):
        """
        A politica completa: nivel, motivo, origem e validacoes posteriores.

        Import local para nao criar ciclo — `politica_aplicacao` importa os
        enums deste modulo.
        """
        from app.services.politica_aplicacao import avaliar  # noqa: PLC0415

        return avaliar(self)

    @property
    def permite_aprovacao_em_massa(self) -> bool:
        """
        Pode ser aprovado em lote, ou exige olhar item a item?

        A distincao nasceu do MED-2: a revisao #33 tem 210 apontamentos aceitos
        e 4 registros de auditoria de triagem — 210 decisoes que sairam de ~4
        cliques. Enquanto a acao em massa alcancar tudo, "aceito" nao significa
        "julgado".
        """
        return self.decisao_de_aplicacao.permite_massa

    @property
    def aba(self) -> AbaRevisao:
        """
        Em qual aba da tela de aprovacao este apontamento entra (v1.3 §2).

        Derivado, e nao coluna, porque e uma decisao de APRESENTACAO sobre dados
        que ja existem (`escopo` + `categoria`). Mudar o agrupamento amanha nao
        deve exigir migracao nem reprocessar revisao antiga.

        A ordem das condicoes importa: o escopo tem precedencia sobre a
        categoria, porque define de QUEM e a decisao. Um erro de ortografia num
        rotulo de botao e assunto do DG, nao do DI.
        """
        if self.escopo == EscopoApontamento.VISUAL:
            return AbaRevisao.VISUAL
        if self.escopo == EscopoApontamento.INTERFACE:
            return AbaRevisao.INTERFACE
        if self.categoria in CATEGORIAS_OBJETIVAS:
            return AbaRevisao.OBJETIVA
        return AbaRevisao.QUALIDADE

    @property
    def motivo_nao_aplicavel(self) -> Optional[str]:
        """
        Por que este apontamento NAO pode ser aplicado — None se pode.

        Existe para que a recusa seja EXPLICAVEL. `auto_aplicavel` responde
        sim/nao, o que basta para decidir; nao basta para o revisor, que
        aprovou 40 ajustes, recebeu 37 e precisa saber o que fazer com os 3
        restantes. A mensagem e escrita para ele ler, nao para log.

        As duas propriedades continuam compartilhando UMA implementacao — agora
        em `services/politica_aplicacao.py`, que devolve nivel e motivo juntos.
        Separa-las faria uma condicao nova entrar em so uma delas e o motivo
        exibido passaria a mentir, que era o risco ja declarado aqui na v1.3.
        """
        return self.decisao_de_aplicacao.motivo

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<Apontamento id={self.id} revisao={self.revisao_id} "
            f"{self.categoria.value}/{self.severidade.value} status={self.status.value}>"
        )


# ---------------------------------------------------------------------------
# AjusteAplicado (RF-035 e RF-043 — o diff do que foi escrito no pacote)
# ---------------------------------------------------------------------------
class AjusteAplicado(Base):
    """
    Registro de UMA tentativa de escrever um ajuste no pacote revisado.

    Grava tanto o que deu certo quanto o que foi RECUSADO, e por que. Esse
    segundo caso e o mais importante na pratica: o revisor aprovou 40 ajustes,
    o sistema aplicou 37, e ele precisa saber exatamente quais 3 ficaram de
    fora para corrigir a mao — em vez de descobrir depois, no LMS.

    Guarda `texto_antes` e `texto_depois` em copia, e nao apenas a FK para o
    apontamento, porque o diff do RF-043 precisa continuar exato mesmo que o
    apontamento seja triado de novo depois.
    """

    __tablename__ = "ajustes_aplicados"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    revisao_id: Mapped[int] = mapped_column(
        ForeignKey("revisoes_scorm.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # SET NULL: o historico do que foi escrito no pacote sobrevive a exclusao
    # do apontamento que o originou.
    apontamento_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("apontamentos.id", ondelete="SET NULL"), index=True, nullable=True
    )

    arquivo: Mapped[str] = mapped_column(String(1024), nullable=False)
    texto_antes: Mapped[str] = mapped_column(Text, nullable=False)
    texto_depois: Mapped[str] = mapped_column(Text, nullable=False)

    aplicado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Preenchido somente quando `aplicado` e False: a mensagem da
    # `ErroAplicacao` que explica a recusa, em linguagem util ao revisor.
    motivo_recusa: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover
        estado = "aplicado" if self.aplicado else f"recusado ({self.motivo_recusa})"
        return f"<AjusteAplicado id={self.id} {self.arquivo} {estado}>"


# ---------------------------------------------------------------------------
# LogAuditoria (RNF-012 — retencao de 180 dias)
# ---------------------------------------------------------------------------
class LogAuditoria(Base):
    """
    Trilha de auditoria dos eventos relevantes.

    Guarda QUEM fez, O QUE fez, EM QUE recurso e QUANDO — o minimo exigido
    pelo RNF-012. O e-mail do usuario e copiado (nao apenas a FK) porque a
    trilha precisa continuar legivel mesmo se o usuario for renomeado; e o
    `usuario_id` usa `SET NULL` para que a exclusao de um usuario nunca
    apague o historico do que ele fez.
    """

    __tablename__ = "logs_auditoria"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    usuario_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"), index=True, nullable=True
    )
    # Copia do e-mail no momento do evento — a trilha nao pode depender de join.
    usuario_email: Mapped[str] = mapped_column(String(255), nullable=False)

    acao: Mapped[AcaoAuditoria] = mapped_column(
        _acao_auditoria_enum, nullable=False, index=True
    )
    # Recurso no formato "tipo:id" (ex.: "revisao:42", "apontamento:317").
    recurso: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    detalhe: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    data_evento: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    # --- De onde veio (EST-2, 2026-09-01) --------------------------------
    # A trilha respondia quem, o que, onde e quando — e nao respondia DE ONDE.
    # Num sistema exposto na internet cujo controle compensatorio declarado e
    # "deteccao", isso torna incidente irreconstruivel: sem IP nao ha como
    # responder "de onde veio", e um token forjado com SECRET_KEY vazado
    # produz um acesso indistinguivel do legitimo.
    #
    # NULAVEIS e sem preenchimento retroativo: nulo = "nao registrado", que e
    # a verdade para os 201 eventos anteriores. Inventar valor faria a trilha
    # afirmar origem que ninguem observou.
    #
    # ATENCAO OPERACIONAL: atras de proxy sem `--proxy-headers` o valor
    # gravado e o IP do PROXY, e este campo passa a mentir com aparencia de
    # precisao. O mesmo defeito ja esta ativo no rate limit do login. Ver o
    # item 1 da secao 5 do PEDIDO-DE-INFRAESTRUTURA.
    origem_ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    # O mesmo `req=` do log estruturado, para cruzar a trilha com as linhas de
    # log daquela requisicao sem depender de timestamp.
    requisicao_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<LogAuditoria {self.data_evento} {self.usuario_email} "
            f"{self.acao.value} {self.recurso}>"
        )


# ===========================================================================
# Revvisa 2.0 — modulo de QA do curso (2026-12-03)
# ===========================================================================
#
# O QA do curso e o quarto escopo (`services/escopos.QA`). Diferente de texto,
# telas e parecer, ele NAO roda no worker: roda no PC de quem revisa, pelo kit
# do analista (`/qa-curso` no Claude Code, com o assento corporativo da
# pessoa), que busca os dados, avisa cada etapa e devolve o resultado pela API.
#
# Por que tabelas proprias, e nao colunas em `revisoes_scorm`
# -----------------------------------------------------------
# 1. A limpeza (`scripts/limpeza.py`) APAGA a linha de `revisoes_scorm` quando
#    o relatorio vence (24 h em producao). Decisao do gerente em 03/12: a
#    regra de expirar arquivos fica, mas o RESULTADO do QA fica guardado — e
#    o que alimenta o historico e os indicadores. Por isso o vinculo com a
#    revisao e `SET NULL`, e o que precisa ser lido depois (cliente, projeto,
#    material) e copiado no momento da criacao.
# 2. O QA tem dados que o resto nao tem (link do curso, PMF, etapa, rodada,
#    o que falta de proposito) e um ciclo de vida proprio (execucao no PC,
#    eventos ao vivo), que nao cabem no pipeline do worker.
#
# Estados (`situacao`) reutilizam o vocabulario de `services/escopos`, mais
# EM_ANDAMENTO: aguardando -> em_andamento -> concluido | parcial | falhou |
# cancelado. Coluna texto + CHECK, pelo mesmo motivo do `native_enum=False`.

SITUACOES_QA = ("aguardando", "em_andamento", "concluido", "parcial",
                "falhou", "cancelado")
ETAPAS_PROJETO_QA = ("alfa", "beta", "final")


def _check_em(coluna: str, valores: tuple, nome: str) -> CheckConstraint:
    lista = ", ".join(f"'{v}'" for v in valores)
    return CheckConstraint(f"{coluna} IN ({lista})", name=nome)


class RevisaoQA(Base):
    """
    O pedido de QA de um curso e o que voltou dele.

    Uma por revisao do Revvisa (quando o escopo QA foi marcado). Sobrevive a
    expiracao da revisao: o vinculo vira nulo e as copias seguram a leitura.
    """

    __tablename__ = "revisoes_qa"
    __table_args__ = (
        _check_em("situacao", SITUACOES_QA, "ck_revisoes_qa_situacao"),
        _check_em("etapa_projeto", ETAPAS_PROJETO_QA, "ck_revisoes_qa_etapa"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # --- Vinculos (SET NULL: o resultado sobrevive a limpeza) -------------
    revisao_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("revisoes_scorm.id", ondelete="SET NULL"),
        nullable=True, unique=True, index=True,
    )
    projeto_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projetos_cursos.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    analista_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True, index=True,
    )

    # --- Copias no momento da criacao (leitura sem join) ------------------
    cliente_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    projeto_nome: Mapped[str] = mapped_column(String(255), nullable=False)
    nome_material: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    analista_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # --- O que o QA precisa para rodar ------------------------------------
    # PMF: o codigo do curso na Revvo (decisao de 01/12).
    pmf: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    link_curso: Mapped[str] = mapped_column(Text, nullable=False)
    link_videos: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ferramenta_autoria: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    idioma: Mapped[str] = mapped_column(String(5), nullable=False, default="pt")
    etapa_projeto: Mapped[str] = mapped_column(String(10), nullable=False, default="alfa")
    rodada: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # O que falta DE PROPOSITO nesta etapa — o QA nao aponta isso como erro.
    fora_de_proposito: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    observacoes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # So o NOME: o arquivo do RQ segue a regra de expiracao dos arquivos.
    rq_nome_arquivo: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # --- Andamento e resultado --------------------------------------------
    situacao: Mapped[str] = mapped_column(
        String(20), nullable=False, default="aguardando", index=True
    )
    etapa_atual: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    # O JSON que o kit devolve (achados, RQ, conferir a mao, nota por
    # criterio) — SEM prints. E o que fica guardado depois da expiracao.
    resultado_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    nota_final: Mapped[Optional[float]] = mapped_column(Numeric(3, 1), nullable=True)

    data_criacao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    data_inicio: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    data_fim: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # QA-3 (2026-12-03): a validacao humana. A IA nao decide — quem revisa
    # aceita ou rejeita cada achado e conclui. Nulo = ainda nao validado.
    validado_em: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    validado_por_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    achados: Mapped[List["AchadoQA"]] = relationship(
        back_populates="revisao_qa", cascade="all, delete-orphan",
        order_by="AchadoQA.n",
    )
    rq_itens: Mapped[List["RqItemQA"]] = relationship(
        back_populates="revisao_qa", cascade="all, delete-orphan",
        order_by="RqItemQA.ordem",
    )
    conferir: Mapped[List["ConferirQA"]] = relationship(
        back_populates="revisao_qa", cascade="all, delete-orphan",
        order_by="ConferirQA.indice",
    )
    execucoes: Mapped[List["ExecucaoQA"]] = relationship(
        back_populates="revisao_qa", cascade="all, delete-orphan",
        order_by="ExecucaoQA.id",
    )
    eventos: Mapped[List["EventoQA"]] = relationship(
        back_populates="revisao_qa", cascade="all, delete-orphan",
        order_by="EventoQA.id",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<RevisaoQA id={self.id} revisao_id={self.revisao_id} {self.situacao}>"


class ExecucaoQA(Base):
    """
    Uma chave de execucao do kit (um `.bat` gerado).

    Guarda so o HASH do token: o token em si vai no `.bat` e nunca volta ao
    banco. Gerar um `.bat` novo encerra a execucao anterior — duas maquinas
    escrevendo na mesma revisao e o defeito que isso impede.
    """

    __tablename__ = "execucoes_qa"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    revisao_qa_id: Mapped[int] = mapped_column(
        ForeignKey("revisoes_qa.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    gerado_por_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True
    )
    data_geracao: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    iniciada_em: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    encerrada_em: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # substituida | concluida | expirada | cancelada
    motivo_encerramento: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    revisao_qa: Mapped["RevisaoQA"] = relationship(back_populates="execucoes")


class EventoQA(Base):
    """Uma linha do andamento ao vivo (o que o kit avisou, ou o sistema)."""

    __tablename__ = "eventos_qa"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    revisao_qa_id: Mapped[int] = mapped_column(
        ForeignKey("revisoes_qa.id", ondelete="CASCADE"), nullable=False, index=True
    )
    data_evento: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # sistema | etapa | achado | aviso
    tipo: Mapped[str] = mapped_column(String(20), nullable=False, default="sistema")
    etapa: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    texto: Mapped[str] = mapped_column(Text, nullable=False)

    revisao_qa: Mapped["RevisaoQA"] = relationship(back_populates="eventos")


# --- QA-3: a triagem (2026-12-03) ------------------------------------------
#
# Por que tabelas proprias, e nao `apontamentos`: o `Apontamento` e do texto —
# exige trecho, sugestao e categoria linguistica, alimenta a aplicacao de
# ajustes no arquivo e e APAGADO na expiracao. Um achado de QA ("o botao
# Avancar nao responde na tela 4") nao tem nada disso e precisa ficar.
# Misturar os dois arriscaria quebrar o que funciona — e a regra do 2.0 e
# entrar como modulo, sem quebrar nada.

DECISOES_ACHADO_QA = ("pendente", "aceito", "recusado")
DECISOES_RQ_QA = ("pendente", "concordo", "discordo")
SITUACOES_CONFERIR_QA = ("pendente", "ok", "problema")
GRAVIDADES_QA = ("alta", "media", "baixa")
STATUS_RQ_QA = ("aplicado", "em_parte", "nao_aplicado", "depende_de_fora")


class AchadoQA(Base):
    """Um achado do QA, esperando quem revisa aceitar ou recusar (mesmo vocabulario do kit)."""

    __tablename__ = "achados_qa"
    __table_args__ = (
        _check_em("gravidade", GRAVIDADES_QA, "ck_achados_qa_gravidade"),
        _check_em("decisao", DECISOES_ACHADO_QA, "ck_achados_qa_decisao"),
        UniqueConstraint("revisao_qa_id", "n", name="uq_achados_qa_n"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    revisao_qa_id: Mapped[int] = mapped_column(
        ForeignKey("revisoes_qa.id", ondelete="CASCADE"), nullable=False, index=True
    )
    n: Mapped[int] = mapped_column(Integer, nullable=False)
    titulo: Mapped[str] = mapped_column(Text, nullable=False)
    descricao: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    gravidade: Mapped[str] = mapped_column(String(10), nullable=False)
    # DG, DI, AV... quem corrige.
    responsavel: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    local: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Nome do print (entrada/<id>/prints/x.png) ou trecho do texto. O arquivo
    # expira; o texto fica.
    evidencia: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decisao: Mapped[str] = mapped_column(String(10), nullable=False, default="pendente")
    # Por que foi recusado — vira "falso alarme" do cliente nas proximas rodadas.
    motivo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decidido_por_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    decidido_em: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    revisao_qa: Mapped["RevisaoQA"] = relationship(back_populates="achados")


class RqItemQA(Base):
    """Um pedido do RQ do cliente, com o que o QA viu e o que quem revisa acha."""

    __tablename__ = "rq_itens_qa"
    __table_args__ = (
        _check_em("status", STATUS_RQ_QA, "ck_rq_itens_qa_status"),
        _check_em("decisao", DECISOES_RQ_QA, "ck_rq_itens_qa_decisao"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    revisao_qa_id: Mapped[int] = mapped_column(
        ForeignKey("revisoes_qa.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordem: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[str] = mapped_column(String(40), nullable=False)
    grupo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    local: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pedido: Mapped[str] = mapped_column(Text, nullable=False)
    # O que o RQ do cliente diz sobre o pedido (ex.: "corrigido").
    status_rq: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    # O que o QA viu no curso.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    evidencia: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # O RQ diz uma coisa e o curso mostra outra.
    diverge: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    decisao: Mapped[str] = mapped_column(String(10), nullable=False, default="pendente")
    motivo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decidido_por_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    decidido_em: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    revisao_qa: Mapped["RevisaoQA"] = relationship(back_populates="rq_itens")


class ConferirQA(Base):
    """
    O que o QA NAO conseguiu checar sozinho (site com bloqueio de robo, login
    externo...). Quem revisa confere a mao e diz como estava.
    """

    __tablename__ = "conferir_qa"
    __table_args__ = (
        _check_em("situacao", SITUACOES_CONFERIR_QA, "ck_conferir_qa_situacao"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    revisao_qa_id: Mapped[int] = mapped_column(
        ForeignKey("revisoes_qa.id", ondelete="CASCADE"), nullable=False, index=True
    )
    indice: Mapped[int] = mapped_column(Integer, nullable=False)
    texto: Mapped[str] = mapped_column(Text, nullable=False)
    situacao: Mapped[str] = mapped_column(String(10), nullable=False, default="pendente")
    nota: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    por_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    em: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    revisao_qa: Mapped["RevisaoQA"] = relationship(back_populates="conferir")
