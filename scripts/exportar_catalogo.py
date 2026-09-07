"""
scripts/exportar_catalogo.py
============================
Exporta o CATALOGO (clientes, projetos, regras de estilo, criterios) do banco
local para um JSON, por NOME — sem ids, sem usuarios, sem revisoes.

    python -m scripts.exportar_catalogo                 # dados-cliente/catalogo-<data>.json
    python -m scripts.exportar_catalogo --saida x.json

Por que existe
--------------
Em 2026-09-06 o servidor de producao tinha UM cliente ("ZZ TESTE - apagar"),
zero regras e zero criterios. Todo o catalogo real — GOL com 4 projetos e 33
regras (2026-08-18), Santander (2026-08-28) — vive so no banco de
desenvolvimento. Redigitar 33 regras pela tela e o caminho que erra, e copiar
o banco inteiro levaria junto usuarios, revisoes e o "Cliente Demonstracao".

Este script tira do banco local so o que e catalogo; o `importar_catalogo`
leva ao servidor PELOS ENDPOINTS DO ADMIN — com auditoria, validacao e a mesma
precedencia que a tela usa. Nunca por SQL no servidor.

O que fica de fora, e por que
-----------------------------
- **Usuarios e vinculos**: sao contas de pessoas, criadas uma a uma pelo Admin
  (§4 do piloto). Senha nunca sai de um banco.
- **Regras efemeras de revisao** (`revisao_id` preenchido): valem para UMA
  revisao que ja acabou.
- **Regras e criterios inativos**: exportar o que foi desativado reativaria no
  destino uma decisao que alguem tomou de desligar.
- **"Cliente Demonstracao"**: e o catalogo falso do semeador de dev (B1 da
  v4.5). Em 2026-08-28 uma revisao real rodou nele por engano; leva-lo a
  producao repetiria o erro com endereco fixo.
- **Ids**: os do servidor serao outros. Tudo e referenciado por NOME, e o
  importador resolve.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from app.db.database import SessionLocal  # noqa: E402
from app.db.models import (  # noqa: E402
    Cliente, CriterioQualidade, ProjetoCurso, RegraEstilo,
)

EXCLUIR_CLIENTES = {"Cliente Demonstração", "Cliente Demonstracao", "ZZ TESTE - apagar"}


def _json_ou_none(bruto):
    if not bruto:
        return None
    try:
        return json.loads(bruto)
    except json.JSONDecodeError:
        return None


def _regra(r: RegraEstilo, cliente_nome, projeto_nome) -> dict:
    return {
        "tipo": r.tipo.value,
        "termo": r.termo,
        "recomendacao": r.recomendacao,
        "severidade": r.severidade.value,
        "escopo": r.escopo.value,
        "nao_negociavel": bool(r.nao_negociavel),
        "cliente": cliente_nome,
        "projeto": projeto_nome,
    }


def _criterio(c: CriterioQualidade, cliente_nome, projeto_nome) -> dict:
    return {
        "cliente": cliente_nome,
        "projeto": projeto_nome,
        "instrucoes": c.instrucoes,
        "tom": c.tom,
        "publico_alvo": c.publico_alvo,
        "exemplos": _json_ou_none(c.exemplos),
        "categorias_ativas": _json_ou_none(c.categorias_ativas),
    }


def exportar(db) -> dict:
    clientes = {c.id: c for c in db.query(Cliente).filter(Cliente.is_active.is_(True)).all()
                if c.nome not in EXCLUIR_CLIENTES}
    projetos = {p.id: p for p in db.query(ProjetoCurso)
                .filter(ProjetoCurso.is_active.is_(True)).all()
                if p.cliente_id in clientes}

    def nomes(cliente_id, projeto_id):
        return (clientes[cliente_id].nome if cliente_id in clientes else None,
                projetos[projeto_id].nome if projeto_id in projetos else None)

    regras = []
    ignoradas = {"efemera": 0, "inativa": 0, "cliente_excluido": 0}
    for r in db.query(RegraEstilo).all():
        if r.revisao_id is not None:
            ignoradas["efemera"] += 1
            continue
        if not r.is_active:
            ignoradas["inativa"] += 1
            continue
        if r.cliente_id is not None and r.cliente_id not in clientes:
            ignoradas["cliente_excluido"] += 1
            continue
        regras.append(_regra(r, *nomes(r.cliente_id, r.projeto_id)))

    criterios = []
    for c in db.query(CriterioQualidade).filter(CriterioQualidade.is_active.is_(True)).all():
        if c.cliente_id is not None and c.cliente_id not in clientes:
            continue
        criterios.append(_criterio(c, *nomes(c.cliente_id, c.projeto_id)))

    return {
        "exportado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "origem": os.getenv("DATABASE_URL", "").split("://")[0] or "?",
        "clientes": [
            {"nome": c.nome,
             "projetos": sorted(p.nome for p in projetos.values() if p.cliente_id == c.id)}
            for c in sorted(clientes.values(), key=lambda c: c.nome)
        ],
        "regras": regras,
        "criterios": criterios,
        "ignorado": ignoradas,
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--saida", default=None)
    args = p.parse_args(argv)

    saida = args.saida or os.path.join(
        RAIZ, "dados-cliente",
        f"catalogo-{datetime.now().strftime('%Y%m%d-%H%M')}.json")
    if "dados-cliente" not in os.path.abspath(saida) and not args.saida:
        print("recusado: a saida padrao tem de ficar em dados-cliente/ (fora do Git)")
        return 2

    db = SessionLocal()
    try:
        dados = exportar(db)
    finally:
        db.close()

    os.makedirs(os.path.dirname(os.path.abspath(saida)), exist_ok=True)
    with open(saida, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=1)

    print(f"  clientes : {len(dados['clientes'])}  "
          f"({', '.join(c['nome'] for c in dados['clientes'])})")
    print(f"  projetos : {sum(len(c['projetos']) for c in dados['clientes'])}")
    print(f"  regras   : {len(dados['regras'])}  "
          f"(ignoradas: {dados['ignorado']})")
    print(f"  criterios: {len(dados['criterios'])}")
    print(f"  -> {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
