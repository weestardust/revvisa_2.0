"""
scripts/criar_admin.py
======================

Cria (ou reativa) UM usuario AdminGlobal, com senha escolhida por quem roda.
E o passo que faz um ambiente novo — homologacao ou producao — ter alguem que
consegue entrar.

    python -m scripts.criar_admin --email igor@revvo.com.br
    python -m scripts.criar_admin --email x@y.com --senha-env SENHA_ADMIN
    python -m scripts.criar_admin --email x@y.com --papel DI

Sem `--senha-env`, a senha e pedida no terminal, sem eco e com confirmacao.

Por que este script existe
--------------------------
Ate 2026-08-27 a UNICA forma de criar o primeiro usuario era o
`scripts/inicializar.py`, que e o semeador de DESENVOLVIMENTO: senha fixa
`Admin@123` no fonte, mais um cliente, um projeto e quatro regras ficticios.
Isso falha nos dois sentidos num servidor de verdade — se ninguem rodar nada,
NAO HA como fazer login; se alguem rodar aquilo, uma maquina exposta na
internet nasce com credencial publicada no repositorio e com "Cliente
Demonstracao" no catalogo ao lado dos clientes reais.

E o risco nao e teorico aqui: o achado N.5 (2026-08-04) encontrou as senhas
de semeadura `admin@`/`di@` AINDA VALIDAS dez dias depois, numa conta
AdminGlobal ativa, anotadas num arquivo sincronizado na nuvem. Senha em texto
puro dispensa forjar token — entra-se pelo login, e a auditoria registra um
acesso indistinguivel do legitimo.

O que este script NAO faz, de proposito
---------------------------------------
- **nao cria cliente, projeto, vinculo nem regra.** Um ambiente de verdade
  comeca vazio e e povoado pela tela de Cadastro, com auditoria. Semear
  ficticio e o defeito que ele existe para nao repetir;
- **nao imprime a senha** em lugar nenhum — nem no sucesso, nem no erro, nem
  no log. Quem a escolheu ja a conhece, e a saida de um deploy costuma virar
  anexo de chamado;
- **nao aceita senha por argumento de linha de comando.** `--senha` ficaria
  no historico do shell, no `ps` de quem estiver na maquina e no log do
  pipeline de deploy. Por variavel de ambiente (`--senha-env`) ou digitada.

Idempotente: com o e-mail ja existente, NAO troca a senha silenciosamente —
diz que existe e sai. Trocar senha de quem ja entra e outra operacao, e ela
tem tela e trilha de auditoria proprias (`PATCH /admin/usuarios/{id}`).
"""

import argparse
import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select  # noqa: E402

from app.api.routers.admin import SENHA_MINIMA  # noqa: E402
from app.core.security import gerar_hash_senha  # noqa: E402
from app.db.database import SessionLocal, init_db  # noqa: E402
from app.db.models import AcaoAuditoria, RoleUsuario, Usuario  # noqa: E402
from app.services import auditoria  # noqa: E402

PAPEIS = {p.name: p for p in RoleUsuario}


def _obter_senha(nome_da_variavel: str | None) -> str:
    """
    A senha, por variavel de ambiente ou digitada — nunca por argumento.

    `SENHA_MINIMA` vem do proprio modulo do Admin: a regra de senha existe em
    UM lugar, senao a porta da linha de comando aceitaria o que a porta da
    tela recusa, e o elo fraco decide.
    """
    if nome_da_variavel:
        senha = os.getenv(nome_da_variavel, "")
        if not senha:
            raise SystemExit(
                f"A variavel {nome_da_variavel} esta vazia ou nao existe."
            )
    else:
        senha = getpass.getpass("Senha do novo administrador: ")
        confirmacao = getpass.getpass("Repita a senha: ")
        if senha != confirmacao:
            raise SystemExit("As senhas nao conferem.")

    if len(senha) < SENHA_MINIMA:
        raise SystemExit(
            f"A senha precisa de pelo menos {SENHA_MINIMA} caracteres "
            f"(a mesma regra da tela de Cadastro)."
        )
    return senha


def criar(email: str, senha: str, papel: RoleUsuario) -> int:
    """Cria o usuario e registra na auditoria. Devolve o codigo de saida."""
    init_db()
    db = SessionLocal()
    try:
        email = email.strip().lower()
        existente = db.execute(
            select(Usuario).where(Usuario.email == email)
        ).scalar_one_or_none()
        if existente is not None:
            # Nao troca a senha por baixo dos panos: quem ja entra continua
            # entrando, e "redefinir senha" e outra operacao, com tela e
            # trilha proprias.
            print(f"  = ja existe: {email} ({existente.role.value}, "
                  f"{'ativo' if existente.is_active else 'INATIVO'})")
            print("    Este script nao troca a senha de quem ja existe.")
            print("    Para redefinir, use a tela de Cadastro (ha auditoria).")
            return 0

        usuario = Usuario(
            email=email,
            senha_hash=gerar_hash_senha(senha),
            role=papel,
            is_active=True,
        )
        db.add(usuario)
        db.commit()
        db.refresh(usuario)

        # A trilha registra QUE foi criado e com que papel — nunca o valor da
        # credencial. Passa pelo MESMO servico que o endpoint do Admin usa, e
        # nao por um LogAuditoria montado a mao: duas formas de escrever na
        # trilha divergem no dia em que uma delas ganhar um campo.
        #
        # O ator e ele mesmo, porque nao ha administrador anterior para
        # responder pelo ato — e a criacao do primeiro acesso de um ambiente
        # e justamente o evento que nao pode faltar na trilha.
        auditoria.registrar(
            db, usuario, AcaoAuditoria.USUARIO_CRIAR, f"usuario:{usuario.id}",
            detalhe=(f"email='{usuario.email}'; papel='{usuario.role.value}'; "
                     f"origem='scripts.criar_admin'"),
        )

        print(f"  + criado: {email} ({papel.value})")
        print("    A senha nao e exibida nem registrada em lugar nenhum.")
        return 0
    finally:
        db.close()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m scripts.criar_admin",
        description="Cria um usuario administrador com senha escolhida.",
    )
    p.add_argument("--email", required=True,
                   help="e-mail do administrador")
    p.add_argument("--senha-env", default=None, metavar="VARIAVEL",
                   help="nome da variavel de ambiente que contem a senha "
                        "(sem isto, a senha e pedida no terminal)")
    p.add_argument("--papel", default="ADMIN_GLOBAL", choices=sorted(PAPEIS),
                   help="papel do usuario (padrao: ADMIN_GLOBAL)")
    args = p.parse_args(argv)

    print("=" * 70)
    print("CRIAR ADMINISTRADOR")
    print("=" * 70)
    senha = _obter_senha(args.senha_env)
    return criar(args.email, senha, PAPEIS[args.papel])


if __name__ == "__main__":
    raise SystemExit(main())
