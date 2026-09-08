"""
scripts/excluir_catalogo.py
===========================
Apaga cliente ou projeto VAZIO de um servidor, PELOS ENDPOINTS DO ADMIN —
nunca por SQL. Modo relatorio por padrao.

    # lista tudo e diz o que pode ou nao ser apagado (nao toca em nada):
    python -m scripts.excluir_catalogo --url https://HOST --email admin@x

    # apaga um cliente pelo NOME (com os projetos vazios dele):
    python -m scripts.excluir_catalogo --url https://HOST --email admin@x \
        --cliente "ZZ TESTE - apagar" --aplicar

    # apaga um projeto de um cliente:
    python -m scripts.excluir_catalogo --url https://HOST --email admin@x \
        --cliente "GOL" --projeto "teste" --aplicar

A senha do Admin vem de `CATALOGO_SENHA` no ambiente ou e digitada — NUNCA por
argumento (historico do shell, `ps`, log). Mesma regra do `importar_catalogo` e
do `criar_admin`.

Por que existe
--------------
Em 2026-09-07 o revisor passou a criar cliente e projeto digitando o nome na
tela de envio. Isso esta certo — "nao pode ficar so em cima de mim" —, mas
abriu uma entrada de lixo sem criar a saida: erro de digitacao vira cliente
permanente. Em 08/09 o responsavel encontrou no servidor um
"ZZ TESTE - apagar" que ele nao criou, que ninguem usa, e que so podia ser
DESATIVADO.

Os endpoints `DELETE /admin/clientes/{id}` e `DELETE /admin/projetos/{id}`
nasceram no mesmo dia, com a guarda que importa: **apagam somente catalogo
vazio** e recusam com 409 dizendo o que pende. Este script e a linha de comando
deles, no molde do `importar_catalogo`, porque o botao na tela pertence a outra
frente de trabalho.

O que ele NAO faz
-----------------
- **Nao apaga nada com revisao, regra, criterio, guia ou paleta.** Quem recusa
  e o servidor; aqui a recusa e so mostrada com o motivo. Para tirar de
  circulacao sem perder historico, o caminho continua sendo DESATIVAR na tela.
- **Nao apaga em lote.** Cada execucao com `--aplicar` mira UM alvo, escrito
  por nome. Apagar catalogo e a operacao menos reversivel do Admin, e um
  `--todos` seria a forma mais curta de perder a GOL por engano.
"""
import argparse
import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402


def entrar(url: str, email: str, senha: str) -> str:
    r = httpx.post(url.rstrip("/") + "/api/v1/auth/login",
                   data={"username": email, "password": senha}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"login recusado ({r.status_code}). Confira e-mail/senha.")
    return r.json()["access_token"]


def _cliente(cli: httpx.Client, base: str, nome: str) -> dict:
    alvo = nome.strip().lower()
    for c in cli.get(base + "/admin/clientes").raise_for_status().json():
        if c["nome"].strip().lower() == alvo:
            return c
    raise SystemExit(f"cliente '{nome}' nao encontrado no servidor.")


def _projeto(cli: httpx.Client, base: str, cliente_id: int, nome: str) -> dict:
    alvo = nome.strip().lower()
    rota = f"/admin/projetos?cliente_id={cliente_id}"
    for p in cli.get(base + rota).raise_for_status().json():
        if p["nome"].strip().lower() == alvo:
            return p
    raise SystemExit(f"projeto '{nome}' nao encontrado nesse cliente.")


def relatorio(cli: httpx.Client, base: str) -> None:
    """
    Lista o catalogo e diz, para cada item, se da para apagar.

    A pergunta "da para apagar?" e respondida pelo SERVIDOR, com um DELETE que
    nao e enviado: as contagens vem das listagens que a tela ja usa. Simular a
    guarda aqui seria uma segunda implementacao da regra, e a segunda
    divergiria — o defeito que o M2 achou duas vezes na lista de cobertura.
    """
    clientes = cli.get(base + "/admin/clientes").raise_for_status().json()
    print(f"\n{len(clientes)} cliente(s) no servidor:\n")
    for c in clientes:
        ativo = "" if c.get("is_active", True) else "  (INATIVO)"
        print(f"  [{c['id']:>3}] {c['nome']}{ativo}")
        rota = f"/admin/projetos?cliente_id={c['id']}"
        projetos = cli.get(base + rota).raise_for_status().json()
        if not projetos:
            print("        (sem projetos)")
        for p in projetos:
            marca = "" if p.get("is_active", True) else " (inativo)"
            revs = p.get("revisoes")
            extra = "" if revs is None else f", {revs} revisao(oes)"
            print(f"        - [{p['id']:>3}] {p['nome']}{marca}{extra}")
    print(
        "\nPara apagar, repita com --cliente \"NOME\" (e --projeto \"NOME\" se "
        "for so o projeto) mais --aplicar.\nO servidor recusa com 409 se houver "
        "revisao, regra, criterio, guia ou paleta — e a recusa aparece aqui com "
        "o motivo."
    )


def apagar(cli: httpx.Client, base: str, rota: str, descricao: str,
           aplicar: bool) -> int:
    if not aplicar:
        print(f"  [faria] apagar {descricao}")
        print("  (nada foi enviado; repita com --aplicar)")
        return 0
    r = cli.delete(base + rota)
    if r.status_code == 204:
        print(f"  [ok]    {descricao} APAGADO")
        return 0
    if r.status_code == 409:
        print(f"  [RECUSADO] {descricao}: {r.json().get('detail', r.text)}")
        return 1
    print(f"  [ERRO {r.status_code}] {descricao}: {r.text[:300]}")
    return 1


def main() -> int:
    p = argparse.ArgumentParser(
        description="Apaga cliente ou projeto VAZIO pelos endpoints do Admin.")
    p.add_argument("--url", required=True, help="endereco do servidor")
    p.add_argument("--email", required=True, help="e-mail do AdminGlobal")
    p.add_argument("--cliente", help="nome do cliente alvo")
    p.add_argument("--projeto", help="nome do projeto alvo (dentro do cliente)")
    p.add_argument("--aplicar", action="store_true",
                   help="executa. Sem isto, so mostra.")
    args = p.parse_args()

    if args.projeto and not args.cliente:
        raise SystemExit("--projeto exige --cliente (o nome do projeto nao e "
                         "unico entre clientes).")

    senha = os.getenv("CATALOGO_SENHA") or getpass.getpass("Senha do Admin: ")
    if not senha:
        raise SystemExit("senha vazia.")

    base = args.url.rstrip("/") + "/api/v1"
    token = entrar(args.url, args.email, senha)
    cli = httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=60)

    print("=" * 70)
    print("EXCLUIR CATALOGO VAZIO — " +
          ("APLICANDO" if args.aplicar else "RELATORIO (nada sera apagado)"))
    print("=" * 70)

    try:
        if not args.cliente:
            relatorio(cli, base)
            return 0

        cliente = _cliente(cli, base, args.cliente)
        if args.projeto:
            projeto = _projeto(cli, base, cliente["id"], args.projeto)
            return apagar(
                cli, base, f"/admin/projetos/{projeto['id']}",
                f"projeto '{projeto['nome']}' do cliente "
                f"'{cliente['nome']}'",
                args.aplicar,
            )
        return apagar(
            cli, base, f"/admin/clientes/{cliente['id']}",
            f"cliente '{cliente['nome']}' (e os projetos VAZIOS dele)",
            args.aplicar,
        )
    finally:
        cli.close()
        print("=" * 70)


if __name__ == "__main__":
    sys.exit(main())
