"""
scripts/testar_escopo.py
========================

Testa a escolha do que revisar, feita por quem envia o material — custo zero,
sem chamar nenhuma API paga.

    python -m scripts.testar_escopo

Por que existe
--------------
Ate 2026-08-02, O QUE seria revisado era decisao de AMBIENTE:
`IA_VISUAL_ATIVA` e `IA_PARECER_ATIVO` no `.env`, lidas pelo worker no import.
Isso valia para todo mundo, e mudar exigia editar arquivo e reiniciar o worker.
Quem enviava o material nao conseguia pedir "so o texto desta vez", nem ligar a
analise de telas num caso especifico sem liga-la para todos.

Pedido do responsavel: *"podemos colocar opcoes do que o revisor quer que o
sistema revise? Exemplo: quero que revise so texto, quero que revise texto +
imagem do word..."*.

O que este teste trava
----------------------
- A escolha de quem envia VENCE a variavel de ambiente.
- Revisao antiga (sem escolha gravada) continua se comportando como antes —
  `escopo_json` nulo significa "nao registrado", nao "escolheu o padrao".
- Pedir NADA e recusado com 400, antes de gravar o arquivo.
- Texto vem ligado por omissao: uma revisao que nao revisa texto nenhum nao e
  uma revisao, e um pedido enganado.
- O quadro de cobertura conta a verdade sobre a escolha — dizer "desligado por
  custo" para quem simplesmente nao pediu mandaria a pessoa mexer no `.env`
  atras de um problema que nao existe.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    Apontamento,
    CategoriaApontamento,
    Cliente,
    EscopoApontamento,
    ProjetoCurso,
    RevisaoSCORM,
    RoleUsuario,
    SeveridadeApontamento,
    StatusApontamento,
    StatusRevisao,
    Usuario,
)
from app.services import cobertura  # noqa: E402

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}")
        if detalhe:
            print(f"          {detalhe}")
    return condicao


def montar_banco():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    u = Usuario(email="a@b.c", senha_hash="x", role=RoleUsuario.ADMIN_GLOBAL,
                is_active=True)
    db.add(u)
    c = Cliente(nome="C")
    db.add(c)
    db.flush()
    p = ProjetoCurso(nome="P", cliente_id=c.id)
    db.add(p)
    db.commit()
    return db, u, p


def nova(db, u, p, escopo_json=None, nome="curso.docx"):
    r = RevisaoSCORM(usuario_id=u.id, projeto_id=p.id,
                     nome_arquivo_original=nome, caminho_arquivo_temp="/tmp/x",
                     status=StatusRevisao.CONCLUIDO, escopo_json=escopo_json)
    db.add(r)
    db.commit()
    return r


def marcar_traducao(db, revisao):
    """
    Faz a revisao parecer um export de traducao do Storyline.

    A cobertura reconhece o formato por existir apontamento com
    `tipo_elemento='traducao'` — marcador que so o caminho de traducao produz.
    """
    db.add(Apontamento(
        revisao_id=revisao.id, arquivo="word/document.xml",
        tipo_elemento="traducao", trecho_original="a", sugestao="b",
        justificativa="c", categoria=CategoriaApontamento.ORTOGRAFIA,
        severidade=SeveridadeApontamento.MEDIA,
        escopo=EscopoApontamento.TEXTO, objetivo=True,
        grupo_ocorrencia="g", status=StatusApontamento.PENDENTE,
    ))
    db.commit()


def main() -> int:
    print("=" * 70)
    print("ESCOLHA DO QUE REVISAR (quem envia decide)")
    print("=" * 70)

    db, u, p = montar_banco()

    # --- 1. Leitura da escolha --------------------------------------------
    print("\n1. `escopo_pedido`: a escolha de quem enviou vence o ambiente")

    r = nova(db, u, p, json.dumps({"texto": True, "telas": True, "parecer": False}))
    e = r.escopo_pedido({"telas": False, "parecer": True})
    checar(e["telas"] is True,
           "pediu telas: vence o ambiente que dizia desligado")
    checar(e["parecer"] is False,
           "nao pediu parecer: vence o ambiente que dizia ligado")
    checar(e["texto"] is True, "texto pedido continua pedido")

    # --- 2. Revisao antiga, sem escolha gravada ---------------------------
    print("\n2. Revisao anterior a esta coluna (escopo_json nulo)")
    antiga = nova(db, u, p, None)
    e = antiga.escopo_pedido({"telas": True, "parecer": True})
    checar(e["telas"] is True and e["parecer"] is True,
           "sem escolha gravada, o ambiente decide (comportamento de antes)")
    e2 = antiga.escopo_pedido()
    # `qa` entrou no Revvisa 2.0 (2026-12-03), desligado por omissao: o
    # padrao continua sendo SO texto.
    checar(e2 == {"texto": True, "telas": False, "parecer": False, "qa": False},
           "sem escolha e sem ambiente, o padrao e so texto",
           f"veio {e2}")

    # --- 3. Texto por omissao ---------------------------------------------
    print("\n3. Texto vem ligado por omissao")
    so_telas = nova(db, u, p, json.dumps({"telas": True}))
    checar(so_telas.escopo_pedido()["texto"] is True,
           "escolha que nao fala de texto mantem o texto ligado",
           "uma revisao que nao revisa texto nenhum nao e uma revisao — "
           "desligar precisa ser explicito")

    desligado = nova(db, u, p, json.dumps({"texto": False, "telas": True}))
    checar(desligado.escopo_pedido()["texto"] is False,
           "desligar o texto EXPLICITAMENTE funciona")

    # --- 4. Lixo gravado nao derruba nada ---------------------------------
    print("\n4. Escopo ilegivel e tratado como ausente")
    for lixo in ("{nao e json", "[]", '"texto"', "null"):
        r = nova(db, u, p, lixo)
        e = r.escopo_pedido({"telas": True})
        checar(e["texto"] is True and e["telas"] is True,
               f"escopo {lixo!r} cai no padrao, sem levantar excecao")

    # Chave desconhecida e ignorada, nao explode nem entra no dicionario.
    r = nova(db, u, p, json.dumps({"texto": True, "video": True}))
    e = r.escopo_pedido()
    checar("video" not in e,
           "chave desconhecida no JSON e ignorada",
           "um campo escrito a mao no banco nao pode virar comportamento novo")

    # --- 5. A cobertura conta a verdade sobre a escolha -------------------
    print("\n5. O quadro de cobertura reflete a escolha, nao a configuracao")

    # Precisa ser um export de TRADUCAO: e o unico formato que tem telas para
    # analisar, e portanto o unico em que "nao pedi telas" e uma informacao
    # util. Num Word comum nao ha tela nenhuma, e falar disso seria ruido.
    sem_telas = nova(db, u, p, json.dumps({"texto": True, "telas": False}))
    marcar_traducao(db, sem_telas)
    q = cobertura.descrever(db, sem_telas)
    texto_nao = " ".join(q["nao_revisado"]).lower()
    checar("não foi pedida" in texto_nao or "nao foi pedida" in texto_nao,
           "quem NAO pediu telas le 'não foi pedida', nao 'desligada por custo'",
           "mandar a pessoa mexer no .env por uma escolha dela seria enviá-la "
           "atras de um problema que nao existe")

    sem_texto = nova(db, u, p, json.dumps({"texto": False, "telas": True}))
    q2 = cobertura.descrever(db, sem_texto)
    junto = " ".join(q2["nao_revisado"]).lower()
    checar("texto" in junto,
           "quem pediu revisao SEM texto ve isso declarado no quadro")
    checar("ajuste" in junto,
           "e ve que, sem texto, nao havera ajuste para aplicar no arquivo")

    # --- 6. Serializacao do endpoint --------------------------------------
    print("\n6. Serializacao e validacao do endpoint")
    from app.api.routers import upload as rota_upload

    gravado = json.loads(rota_upload._escopo_json(True, False, True))
    checar(gravado == {"texto": True, "telas": False, "parecer": True},
           "o endpoint grava as tres chaves, sempre",
           "gravar so o que foi marcado apagaria a diferenca entre "
           "'escolheu nao' e 'nao registrado'")

    from fastapi import HTTPException
    try:
        rota_upload._validar_escopo(False, False, False)
        recusou = False
        codigo = None
    except HTTPException as e:
        recusou, codigo = True, e.status_code
    checar(recusou and codigo == 400,
           "pedir NADA e recusado com 400",
           f"recusou={recusou} codigo={codigo}")

    ok = True
    try:
        rota_upload._validar_escopo(False, True, False)
    except HTTPException:
        ok = False
    checar(ok, "pedir SO telas e aceito (é um pedido legítimo)")

    db.close()

    print("\n" + "=" * 70)
    total = _ok + len(_falhas)
    if _falhas:
        print(f"{_ok} de {total} OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"{_ok} verificacoes OK.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
