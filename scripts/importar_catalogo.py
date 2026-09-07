"""
scripts/importar_catalogo.py
============================
Leva o catalogo exportado (`exportar_catalogo`) a um servidor, PELOS ENDPOINTS
DO ADMIN — nunca por SQL. Opcionalmente cria as contas de uma planilha.

    # ve o que faria, sem tocar em nada (padrao):
    python -m scripts.importar_catalogo --url https://HOST --email admin@x \
        --arquivo dados-cliente/catalogo-*.json

    # executa:
    python -m scripts.importar_catalogo ... --aplicar

    # e cria as contas da planilha (Nome | E-mail | Cliente | Perfil):
    python -m scripts.importar_catalogo ... --aplicar --usuarios dados-cliente/cadastro_revisao.xlsx

A senha do Admin vem de `CATALOGO_SENHA` no ambiente ou e digitada — NUNCA por
argumento (historico do shell, `ps`, log). Mesma regra do `criar_admin.py`.

Por que pelos endpoints
-----------------------
E o que a tela faz. Cada cliente, projeto e regra entra com validacao, com a
trilha de auditoria gravando quem e quando, e com a precedencia resolvida do
mesmo jeito que o worker manda para a IA. O catalogo da GOL (2026-08-18) foi
cadastrado assim, e e assim que ele chega ao servidor.

Idempotente por NOME: cliente que ja existe nao e recriado, projeto idem, regra
com o mesmo (termo, cliente, projeto) idem. Rodar duas vezes nao duplica.

Contas (opcional, `--usuarios`)
-------------------------------
Todo mundo da planilha entra como `EquipeRevisao` (decisao do responsavel em
2026-09-06: "so eu serei admin; os outros serao revisores, independente da
funcao") e e vinculado a TODOS os projetos ativos do cliente da planilha. A
senha inicial e aleatoria e gravada num arquivo em dados-cliente/ — que deve ser
APAGADO depois de entregue a cada pessoa. Cada uma troca a sua pelo botao
"Minha senha" no primeiro acesso; o Admin nunca precisa conhece-la.
"""
import argparse
import getpass
import json
import os
import secrets
import string
import sys
from datetime import datetime

import httpx

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAPEL_REVISOR = "EquipeRevisao"


class Api:
    def __init__(self, url: str, token: str, aplicar: bool):
        self.base = url.rstrip("/") + "/api/v1"
        self.cli = httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=60)
        self.aplicar = aplicar
        self.acoes: list[str] = []

    def get(self, rota: str):
        r = self.cli.get(self.base + rota)
        r.raise_for_status()
        return r.json()

    def escrever(self, metodo: str, rota: str, corpo: dict, descricao: str):
        self.acoes.append(descricao)
        if not self.aplicar:
            print(f"  [faria] {descricao}")
            return None
        r = self.cli.request(metodo, self.base + rota, json=corpo)
        if r.status_code >= 400:
            print(f"  [ERRO {r.status_code}] {descricao}: {r.text[:200]}")
            return None
        print(f"  [ok]    {descricao}")
        return r.json()


def entrar(url: str, email: str, senha: str) -> str:
    r = httpx.post(url.rstrip("/") + "/api/v1/auth/login",
                   data={"username": email, "password": senha}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"login recusado ({r.status_code}). Confira e-mail/senha.")
    return r.json()["access_token"]


def importar_catalogo(api: Api, dados: dict) -> dict[str, int]:
    """Devolve {nome_cliente: id} e {(cliente, projeto): id} via atributos."""
    existentes = {c["nome"].strip().lower(): c["id"] for c in api.get("/admin/clientes")}
    ids_cliente: dict[str, int] = {}

    print("\n--- clientes ---")
    for c in dados["clientes"]:
        chave = c["nome"].strip().lower()
        if chave in existentes:
            ids_cliente[c["nome"]] = existentes[chave]
            print(f"  [ja existe] cliente '{c['nome']}' (id {existentes[chave]})")
            continue
        novo = api.escrever("POST", "/admin/clientes", {"nome": c["nome"]},
                            f"criar cliente '{c['nome']}'")
        if novo:
            ids_cliente[c["nome"]] = novo["id"]
        elif not api.aplicar:
            # Em modo relatorio nada e criado, entao o id nao existe. Sem um
            # marcador, tudo que depende do cliente sairia como "pulado" — a
            # primeira execucao real listou 5 projetos e 46 regras como
            # pulados por isso, e o relatorio dizia menos do que faria.
            ids_cliente[c["nome"]] = "NOVO"

    print("\n--- projetos ---")
    proj_existentes = {(p["cliente_id"], p["nome"].strip().lower()): p["id"]
                       for p in api.get("/admin/projetos")}
    ids_projeto: dict[tuple[str, str], int] = {}
    for c in dados["clientes"]:
        cid = ids_cliente.get(c["nome"])
        for nome in c["projetos"]:
            if cid is None:
                print(f"  [pulado] projeto '{nome}': cliente '{c['nome']}' nao criado")
                continue
            k = (cid, nome.strip().lower())
            if k in proj_existentes:
                ids_projeto[(c["nome"], nome)] = proj_existentes[k]
                print(f"  [ja existe] projeto '{c['nome']}/{nome}'")
                continue
            novo = api.escrever("POST", "/admin/projetos", {"cliente_id": cid, "nome": nome},
                                f"criar projeto '{c['nome']}/{nome}'")
            if novo:
                ids_projeto[(c["nome"], nome)] = novo["id"]
            elif not api.aplicar:
                ids_projeto[(c["nome"], nome)] = "NOVO"

    print("\n--- regras ---")
    regras_existentes = set()
    for r in api.get("/admin/regras"):
        regras_existentes.add((r["termo"].strip().lower(), r.get("cliente_id"), r.get("projeto_id")))
    criadas = puladas = 0
    for r in dados["regras"]:
        cid = ids_cliente.get(r["cliente"]) if r["cliente"] else None
        pid = ids_projeto.get((r["cliente"], r["projeto"])) if r["projeto"] else None
        if r["cliente"] and cid is None:
            print(f"  [pulado] regra '{r['termo']}': cliente '{r['cliente']}' nao existe")
            puladas += 1
            continue
        if r["projeto"] and pid is None:
            print(f"  [pulado] regra '{r['termo']}': projeto '{r['projeto']}' nao existe")
            puladas += 1
            continue
        if (r["termo"].strip().lower(), cid, pid) in regras_existentes:
            puladas += 1
            continue
        corpo = {k: r[k] for k in ("tipo", "termo", "recomendacao", "severidade",
                                   "escopo", "nao_negociavel")}
        corpo.update({"cliente_id": cid, "projeto_id": pid})
        alvo = r["cliente"] or "padrao da casa"
        if api.escrever("POST", "/admin/regras", corpo,
                        f"criar regra [{r['tipo']}] '{r['termo'][:40]}' ({alvo})") or not api.aplicar:
            criadas += 1
    print(f"  regras: {criadas} a criar/criadas, {puladas} ja existiam ou sem alvo")

    if dados.get("criterios"):
        print("\n--- criterios ---")
        for c in dados["criterios"]:
            cid = ids_cliente.get(c["cliente"]) if c["cliente"] else None
            pid = ids_projeto.get((c["cliente"], c["projeto"])) if c["projeto"] else None
            corpo = {k: c[k] for k in ("instrucoes", "tom", "publico_alvo",
                                       "exemplos", "categorias_ativas")}
            corpo.update({"cliente_id": cid, "projeto_id": pid})
            api.escrever("PUT", "/admin/criterios", corpo,
                         f"criterio de '{c['cliente'] or 'padrao da casa'}'"
                         f"{'/' + c['projeto'] if c['projeto'] else ''}")

    api.ids_cliente = ids_cliente          # type: ignore[attr-defined]
    api.ids_projeto = ids_projeto          # type: ignore[attr-defined]
    return ids_cliente


def _senha_inicial() -> str:
    alfabeto = string.ascii_letters + string.digits
    # 16 caracteres, sem simbolo: e para ser TROCADA no primeiro acesso, e
    # simbolo em senha inicial vira erro de digitacao no repasse por mensagem.
    return "".join(secrets.choice(alfabeto) for _ in range(16))


def importar_usuarios(api: Api, planilha: str, saida_senhas: str, dados: dict) -> None:
    import openpyxl

    # Em modo relatorio o servidor ainda nao tem os projetos que o catalogo
    # criaria; sem isto o relatorio dizia "sem projeto ativo" para a GOL e
    # listava zero vinculos — menos do que o --aplicar faz de fato.
    planejados = {c["nome"].strip().lower(): c["projetos"] for c in dados.get("clientes", [])}

    ws = openpyxl.load_workbook(planilha, read_only=True).worksheets[0]
    linhas = list(ws.iter_rows(values_only=True))
    cab = [str(x or "").strip().lower() for x in linhas[0]]
    col = {n: cab.index(n) for n in ("nome", "e-mail", "cliente") if n in cab}
    if len(col) < 3:
        raise SystemExit(f"planilha sem as colunas Nome/E-mail/Cliente: {cab}")

    existentes = {u["email"].strip().lower(): u["id"] for u in api.get("/admin/usuarios")}
    projetos = api.get("/admin/projetos")
    clientes = {c["nome"].strip().lower(): c["id"] for c in api.get("/admin/clientes")}
    senhas: list[tuple[str, str, str]] = []

    print("\n--- usuarios (todos como EquipeRevisao) ---")
    for linha in linhas[1:]:
        nome = str(linha[col["nome"]] or "").strip()
        email = str(linha[col["e-mail"]] or "").strip().lower()
        cliente = str(linha[col["cliente"]] or "").strip()
        if not email:
            continue
        cid = clientes.get(cliente.lower())
        if cid is None:
            # Tolera "Gol" para "GOL" etc.; se nem assim, avisa e nao inventa.
            cand = [v for k, v in clientes.items() if k.startswith(cliente.lower()[:3])]
            cid = cand[0] if len(cand) == 1 else None
        alvo = [p for p in projetos if cid is not None and p["cliente_id"] == cid and p["is_active"]]

        ja_vinculados: set[int] = set()
        if email in existentes:
            uid = existentes[email]
            print(f"  [ja existe] {email}")
            # Vincular de novo nao duplica no servidor (conferido: 4 vinculos
            # depois de duas rodadas), mas listaria "[ok] vincular" toda vez e
            # esconderia o que de fato mudou.
            ja_vinculados = {v["projeto_id"] for v in api.get(f"/admin/usuarios/{uid}/projetos")}
        else:
            senha = _senha_inicial()
            novo = api.escrever("POST", "/admin/usuarios",
                                {"email": email, "senha": senha, "role": PAPEL_REVISOR},
                                f"criar {email} ({nome}) como {PAPEL_REVISOR}")
            uid = novo["id"] if novo else None
            if api.aplicar and novo:
                senhas.append((nome, email, senha))

        if cid is None:
            if not api.aplicar:
                # Relatorio: o cliente pode estar no CATALOGO a importar, e ai
                # ele e os projetos vao existir quando o --aplicar rodar.
                chave = cliente.lower()
                nomes = planejados.get(chave)
                if nomes is None:
                    nomes = next((v for k, v in planejados.items()
                                  if k.startswith(chave[:3])), None)
                if nomes is not None:
                    for nome_proj in nomes:
                        api.escrever("POST", "/admin/usuarios/?/projetos", {"projeto_id": "?"},
                                     f"vincular {email} -> {cliente}/{nome_proj} "
                                     f"(cliente e projeto novos)")
                    continue
            print(f"  [ATENCAO] {email}: cliente '{cliente}' nao existe no servidor — "
                  f"crie o cliente e os projetos dele, depois vincule")
            continue
        if not alvo and not api.aplicar:
            chave = cliente.lower()
            nomes = planejados.get(chave) or next(
                (v for k, v in planejados.items() if k.startswith(chave[:3])), [])
            for nome_proj in nomes:
                api.escrever("POST", "/admin/usuarios/?/projetos", {"projeto_id": "?"},
                             f"vincular {email} -> {cliente}/{nome_proj} (projeto novo)")
            if nomes:
                continue
        if not alvo:
            print(f"  [ATENCAO] {email}: cliente '{cliente}' sem projeto ativo — "
                  f"sem vinculo nao enxerga nada")
            continue
        for p in alvo:
            if uid is None and api.aplicar:
                continue
            if p["id"] in ja_vinculados:
                continue
            api.escrever("POST", f"/admin/usuarios/{uid if uid is not None else '?'}/projetos",
                         {"projeto_id": p["id"]},
                         f"vincular {email} -> {p['cliente_nome']}/{p['nome']}")

    if senhas:
        with open(saida_senhas, "w", encoding="utf-8") as fh:
            fh.write("# SENHAS INICIAIS — entregue a cada pessoa e APAGUE ESTE ARQUIVO.\n")
            fh.write("# Cada uma troca a sua em 'Minha senha' no primeiro acesso.\n")
            for nome, email, senha in senhas:
                fh.write(f"{nome}\t{email}\t{senha}\n")
        print(f"\n  senhas iniciais de {len(senhas)} conta(s) em: {saida_senhas}")
        print("  >>> entregue e APAGUE o arquivo. E uma copia de credencial em texto puro.")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Importa o catalogo para um servidor pelos endpoints do Admin.")
    p.add_argument("--url", required=True, help="ex.: https://34-123-115-137.sslip.io")
    p.add_argument("--email", required=True, help="e-mail do AdminGlobal")
    p.add_argument("--arquivo", required=True, help="JSON do exportar_catalogo")
    p.add_argument("--usuarios", default=None, help="planilha .xlsx (Nome|E-mail|Cliente|Perfil)")
    p.add_argument("--aplicar", action="store_true", help="sem isto, so lista o que faria")
    args = p.parse_args(argv)

    senha = os.getenv("CATALOGO_SENHA") or getpass.getpass(f"senha de {args.email}: ")
    token = entrar(args.url, args.email, senha)
    del senha

    with open(args.arquivo, encoding="utf-8") as fh:
        dados = json.load(fh)

    api = Api(args.url, token, args.aplicar)
    print(("MODO APLICAR" if args.aplicar else "MODO RELATORIO (nada sera gravado)")
          + f" — {args.url}")
    importar_catalogo(api, dados)
    if args.usuarios:
        saida = os.path.join(RAIZ, "dados-cliente",
                             f"senhas-iniciais-{datetime.now().strftime('%Y%m%d-%H%M')}.txt")
        importar_usuarios(api, args.usuarios, saida, dados)

    if not args.aplicar:
        print(f"\n{len(api.acoes)} acao(oes) listadas. Rode com --aplicar para executar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
