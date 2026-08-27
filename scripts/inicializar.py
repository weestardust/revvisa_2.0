"""
scripts/inicializar.py
======================

Prepara o ambiente de DESENVOLVIMENTO:

    1. cria as tabelas no banco (equivalente ao `init_db()`);
    2. cria um usuario AdminGlobal e um usuario DI, se ainda nao existirem;
    3. cria um Cliente e um Projeto de exemplo;
    4. vincula o DI ao projeto (RF-003) — sem esse vinculo, o DI recebe 404
       ao tentar enviar um SCORM, que e o comportamento correto do sistema;
    5. imprime as credenciais para você usar no /docs.

Como executar (a partir da pasta do projeto, com o ambiente virtual ativo):

    python -m scripts.inicializar

Rodar de novo e seguro: o script nao duplica registros existentes.

ATENCAO: as senhas de exemplo servem apenas para desenvolvimento local.
Nunca use este script em producao.
"""

from sqlalchemy import select

from app.core.security import gerar_hash_senha
from app.db.database import SessionLocal, init_db
from app.db.models import (
    Cliente,
    EscopoApontamento,
    ProjetoCurso,
    RegraEstilo,
    RoleUsuario,
    SeveridadeApontamento,
    TipoRegra,
    Usuario,
    UsuarioProjeto,
)

# Credenciais de desenvolvimento.
ADMIN_EMAIL = "admin@revvo.com.br"
ADMIN_SENHA = "Admin@123"
DI_EMAIL = "di@revvo.com.br"
DI_SENHA = "Designer@123"


def _obter_ou_criar_usuario(db, email: str, senha: str, role: RoleUsuario) -> Usuario:
    """Cria o usuario apenas se o e-mail ainda nao existir (idempotente)."""
    usuario = db.execute(
        select(Usuario).where(Usuario.email == email)
    ).scalar_one_or_none()

    if usuario is not None:
        print(f"  = usuario ja existia: {email} ({usuario.role.value})")
        return usuario

    usuario = Usuario(
        email=email,
        senha_hash=gerar_hash_senha(senha),  # nunca senha em texto plano
        role=role,
        is_active=True,
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    print(f"  + usuario criado:    {email} ({role.value})")
    return usuario



def _recusar_fora_de_dev() -> None:
    """
    Este script so roda em DESENVOLVIMENTO. Guarda, nao comentario.

    Ate 2026-08-27 a unica protecao era a frase "Nunca use este script em
    producao" na docstring — e este era, ao mesmo tempo, o UNICO caminho
    existente para criar o primeiro usuario de um ambiente novo. Ou seja: a
    documentacao proibia exatamente o que a falta de alternativa obrigava.
    Quem provisiona o servidor rodaria isto, e a maquina exposta na internet
    nasceria com `admin@revvo.com.br` / `Admin@123` (senha publicada neste
    repositorio) mais um "Cliente Demonstracao" no catalogo ao lado dos
    clientes reais.

    O achado N.5 (2026-08-04) ja tinha mostrado o custo desta familia: as
    senhas de semeadura seguiam VALIDAS dez dias depois, numa conta
    AdminGlobal ativa.

    A alternativa agora existe e e apontada aqui: `scripts/criar_admin.py`,
    que pede a senha e nao semeia nada ficticio.

    A assimetria e a mesma do MOD-1/M19, e ela e deliberada: ausencia de
    APP_ENV vale como `dev` (e o caso da maquina de quem programa e da CI),
    e QUALQUER valor diferente de `dev` recusa. Um `APP_ENV=prod` digitado
    errado nao pode cair em dev por silencio — seria justamente o ambiente em
    que a semeadura ficticia custa mais.
    """
    from app.core.ambiente import ambiente, e_dev

    if e_dev():
        return
    print("=" * 70)
    print(f"RECUSADO: APP_ENV={ambiente()!r} nao e ambiente de desenvolvimento.")
    print("=" * 70)
    print()
    print("Este script semeia dados de DEMONSTRACAO e usa senha fixa,")
    print("publicada no repositorio. Ele existe para a maquina de quem")
    print("programa, nao para um servidor.")
    print()
    print("Para criar o primeiro administrador de um ambiente de verdade:")
    print()
    print("    python -m scripts.criar_admin --email voce@revvo.com.br")
    print()
    print("Ele pede a senha no terminal (sem eco), nao a registra em lugar")
    print("nenhum e nao cria cliente, projeto nem regra ficticios.")
    raise SystemExit(2)


def main() -> None:
    _recusar_fora_de_dev()
    print("\n[1/4] Criando as tabelas do banco...")
    init_db()
    print("  ok")

    db = SessionLocal()
    try:
        print("\n[2/4] Criando usuarios...")
        _obter_ou_criar_usuario(db, ADMIN_EMAIL, ADMIN_SENHA, RoleUsuario.ADMIN_GLOBAL)
        di = _obter_ou_criar_usuario(db, DI_EMAIL, DI_SENHA, RoleUsuario.DI)

        print("\n[3/4] Criando cliente e projeto de exemplo...")
        cliente = db.execute(
            select(Cliente).where(Cliente.nome == "Cliente Demonstracao")
        ).scalar_one_or_none()
        if cliente is None:
            cliente = Cliente(nome="Cliente Demonstracao", is_active=True)
            db.add(cliente)
            db.commit()
            db.refresh(cliente)
            print(f"  + cliente criado:    id={cliente.id} {cliente.nome}")
        else:
            print(f"  = cliente ja existia: id={cliente.id} {cliente.nome}")

        projeto = db.execute(
            select(ProjetoCurso).where(
                ProjetoCurso.cliente_id == cliente.id,
                ProjetoCurso.nome == "Curso de Integracao",
            )
        ).scalar_one_or_none()
        if projeto is None:
            projeto = ProjetoCurso(
                cliente_id=cliente.id, nome="Curso de Integracao", is_active=True
            )
            db.add(projeto)
            db.commit()
            db.refresh(projeto)
            print(f"  + projeto criado:    id={projeto.id} {projeto.nome}")
        else:
            print(f"  = projeto ja existia: id={projeto.id} {projeto.nome}")

        print("\n[4/5] Vinculando o DI ao projeto (RF-003)...")
        vinculo = db.get(UsuarioProjeto, (di.id, projeto.id))
        if vinculo is None:
            db.add(UsuarioProjeto(usuario_id=di.id, projeto_id=projeto.id))
            db.commit()
            print(f"  + vinculo criado:    usuario={di.id} projeto={projeto.id}")
        else:
            print("  = vinculo ja existia")

        # ------------------------------------------------------------------
        # Regras de estilo de DEMONSTRACAO (P1.5 fatia 1)
        # ------------------------------------------------------------------
        # Estas quatro regras viviam fixas em `_obter_regras_ativas()` no
        # worker. Ao migrar para o banco, elas vieram para CA e nao para a
        # migracao Alembic, de proposito: sao dados ficticios de demo
        # ("Empregado" -> "Colaborador"), e uma migracao que insere dado
        # ficticio contamina qualquer banco de producao que rode o upgrade.
        # Aqui, um deploy real comeca limpo e a demo continua funcionando.
        #
        # Todas em nivel de CLIENTE (projeto_id=None) para exercitar o caminho
        # mais comum; a precedencia por projeto e testada em `testar_regras.py`.
        print("\n[5/5] Cadastrando regras de estilo de demonstracao (RF-012)...")
        regras_demo = [
            (TipoRegra.TERMO_PROIBIDO, "Empregado", "Colaborador",
             SeveridadeApontamento.ALTA, EscopoApontamento.TEXTO),
            (TipoRegra.TERMO_PROIBIDO, "Subordinado", "Liderado",
             SeveridadeApontamento.ALTA, EscopoApontamento.TEXTO),
            (TipoRegra.PADRAO_ESCRITA, "voce/tu misturados",
             "Usar sempre 'voce' (padrao do cliente)",
             SeveridadeApontamento.MEDIA, EscopoApontamento.TEXTO),
            (TipoRegra.PADRAO_INTERFACE, "Proximo",
             "O botao de avanco deve se chamar 'Avancar'",
             SeveridadeApontamento.MEDIA, EscopoApontamento.INTERFACE),
        ]
        criadas = 0
        for tipo, termo, recomendacao, severidade, escopo in regras_demo:
            ja_existe = db.execute(
                select(RegraEstilo).where(
                    RegraEstilo.cliente_id == cliente.id,
                    RegraEstilo.projeto_id.is_(None),
                    RegraEstilo.termo == termo,
                )
            ).scalar_one_or_none()
            if ja_existe is None:
                db.add(
                    RegraEstilo(
                        cliente_id=cliente.id,
                        projeto_id=None,
                        tipo=tipo,
                        termo=termo,
                        recomendacao=recomendacao,
                        severidade=severidade,
                        escopo=escopo,
                        is_active=True,
                    )
                )
                criadas += 1
        db.commit()
        print(f"  + regras criadas: {criadas} (as demais ja existiam)")

        # ------------------------------------------------------------------
        print("\n" + "=" * 66)
        print("AMBIENTE PRONTO — use estes dados no http://127.0.0.1:8000/docs")
        print("=" * 66)
        print(f"  Admin global : {ADMIN_EMAIL} / {ADMIN_SENHA}")
        print(f"  Designer (DI): {DI_EMAIL} / {DI_SENHA}")
        print(f"  projeto_id a usar no upload: {projeto.id}")
        print("=" * 66 + "\n")
    finally:
        db.close()


if __name__ == "__main__":
    main()
