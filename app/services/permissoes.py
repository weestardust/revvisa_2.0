"""
services/permissoes.py
======================

Autorizacao por cliente/projeto (RF-003 + RF-040).

Centraliza a checagem que antes vivia dentro de `routers/upload.py`: o
relatorio e a exportacao precisam da MESMA regra, e duplicar logica de
autorizacao e como se introduzem brechas — uma copia e corrigida, a outra nao.

Regra unica: qualquer papel diferente de AdminGlobal precisa de vinculo
explicito em `usuarios_projetos`. Assim os perfis criados na v1.1 (DG e
Equipe de Revisao) ja entram cobertos, sem alteracao de logica.
"""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    Usuario,
    UsuarioProjeto,
)

# 404 (e nao 403) de proposito, tanto para "nao existe" quanto para "sem
# permissao": confirmar a EXISTENCIA de um projeto/revisao que o usuario nao
# acessa ja e vazamento de informacao (mesmo principio anti-enumeracao do login).
_NAO_ENCONTRADO_PROJETO = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="Projeto nao encontrado."
)
_NAO_ENCONTRADO_REVISAO = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="Revisao nao encontrada."
)


def e_admin(usuario: Usuario) -> bool:
    """
    Unica pergunta que o sistema faz sobre papel: "e AdminGlobal?".

    Existe desde o P1.6 fatia 2 para dar UM nome a uma comparacao que estava
    repetida em sete lugares. Nao e enfeite: a medicao feita antes da fatia
    mostrou que **nenhum** ponto do codigo distingue DI de DG de Equipe de
    Revisao — essa diferenca vive no `escopo` do apontamento, nao no papel.

    Consequencia pratica, registrada na v1.9 §2.1: acrescentar um 5o perfil
    (ex.: "Gerente", "Cliente leitor") que se comporte como nao-admin ja
    funciona hoje, com uma migracao de enum e zero mudanca de logica. O que
    exigiria codigo e um papel com comportamento NOVO — e ai nao seria
    cadastro, seria regra de negocio.
    """
    return usuario.role == RoleUsuario.ADMIN_GLOBAL


def _tem_vinculo(db: Session, usuario_id: int, projeto_id: int) -> bool:
    """Verifica o vinculo explicito usuario<->projeto (RF-003)."""
    return (
        db.execute(
            select(UsuarioProjeto).where(
                UsuarioProjeto.usuario_id == usuario_id,
                UsuarioProjeto.projeto_id == projeto_id,
            )
        ).scalar_one_or_none()
        is not None
    )


def validar_acesso_projeto(
    db: Session, usuario: Usuario, projeto_id: int
) -> ProjetoCurso:
    """
    Garante que o projeto existe, esta ativo e que o usuario pode operá-lo.

    Raises:
        HTTPException 404: projeto inexistente, inativo ou sem permissao.
    """
    projeto = db.get(ProjetoCurso, projeto_id)
    if projeto is None or not projeto.is_active:
        raise _NAO_ENCONTRADO_PROJETO

    # O CLIENTE tambem precisa estar ativo (P1.6 fatia 1). Antes, so o projeto
    # era conferido: desativar um cliente no cadastro nao impedia nada, e os
    # projetos dele seguiam recebendo upload normalmente. Falha silenciosa
    # classica — o Admin acredita ter encerrado o cliente, e o sistema continua
    # aceitando conteudo e gastando IA em nome dele.
    if projeto.cliente is None or not projeto.cliente.is_active:
        raise _NAO_ENCONTRADO_PROJETO

    if usuario.role != RoleUsuario.ADMIN_GLOBAL and not _tem_vinculo(
        db, usuario.id, projeto_id
    ):
        raise _NAO_ENCONTRADO_PROJETO

    return projeto


def validar_acesso_revisao(
    db: Session, usuario: Usuario, revisao_id: int
) -> RevisaoSCORM:
    """
    Carrega uma revisao garantindo que o usuario pode ve-la.

    O acesso e concedido pelo PROJETO, nao pela autoria: se dois revisores
    atuam no mesmo projeto, ambos veem as revisoes dele — comportamento
    esperado para a Equipe de Revisao (RF-040). AdminGlobal ve tudo.

    Raises:
        HTTPException 404: revisao inexistente ou fora do escopo do usuario.
    """
    revisao = db.get(RevisaoSCORM, revisao_id)
    if revisao is None:
        raise _NAO_ENCONTRADO_REVISAO

    if usuario.role != RoleUsuario.ADMIN_GLOBAL and not _tem_vinculo(
        db, usuario.id, revisao.projeto_id
    ):
        raise _NAO_ENCONTRADO_REVISAO

    return revisao
