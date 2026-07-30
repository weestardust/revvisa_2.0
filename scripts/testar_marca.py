"""
scripts/testar_marca.py
=======================

Testa a verificacao estatica de paleta de marca (RF-050 / P6.5) — custo zero,
sem IA e sem navegador.

    python -m scripts.testar_marca

O que este teste protege
------------------------
1. **Que a mesma cor escrita de outro jeito nao escapa.** `#F00`,
   `#ff0000`, `rgb(255,0,0)` e `val="FF0000"` sao a MESMA cor, e cada
   ferramenta de autoria escreve de um jeito. Comparar sem normalizar deixaria
   passar exatamente a ocorrencia mais provavel.
2. **Que o apontamento nasce Visual.** Escopo Visual e o que impede a
   auto-aplicacao (v1.2 §5): trocar cor no CSS e alterar layout, e nada
   garante que a substituta caiba no desenho.
3. **Que a cobertura parcial esta escrita.** A verificacao nao ve cor dentro
   de imagem nem cor calculada em JS. Sem esse aviso, "nenhuma cor proibida
   encontrada" seria lido como "identidade visual aprovada" — que e a leitura
   errada mais cara possivel.
4. **Que sem paleta cadastrada nada acontece.** A verificacao nao pode custar
   tempo nem gerar ruido para quem nunca configurou.
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    Cliente,
    EscopoApontamento,
    PaletaMarca,
    ProjetoCurso,
)
from app.services import marca  # noqa: E402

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


def secao(titulo: str) -> None:
    print(f"\n--- {titulo} " + "-" * max(0, 62 - len(titulo)))


def teste_normalizacao() -> None:
    secao("1. A mesma cor escrita de varios jeitos")

    for entrada, esperado in (
        ("#F00", "#ff0000"),
        ("#ff0000", "#ff0000"),
        ("FF0000", "#ff0000"),
        ("rgb(255, 0, 0)", "#ff0000"),
        ("rgba(255,0,0,0.5)", "#ff0000"),
        ("  #0F2557  ", "#0f2557"),
    ):
        checar(marca.normalizar_cor(entrada) == esperado,
               f"{entrada!r} normaliza para {esperado}",
               str(marca.normalizar_cor(entrada)))

    for invalida in ("", "vermelho", "#12", "#1234567", "rgb(300,0,0)", "#GGG"):
        checar(marca.normalizar_cor(invalida) is None,
               f"{invalida!r} nao e cor valida")


def teste_deteccao() -> None:
    secao("2. Deteccao no fonte: CSS, HTML e OOXML")

    conteudo = """
    body { color: #F00; background: rgb(0, 128, 255); }
    .marca { border: 1px solid #0F2557; }
    <a:srgbClr val="00FF00"/>
    <w:color w:val="0f2557"/>
    dados: sha256=abcdef1234567890
    """
    achados = marca.cores_no_texto(conteudo)

    checar("#ff0000" in achados, "acha hex curto (#F00)")
    checar("#0080ff" in achados, "acha rgb() e converte")
    checar("#0f2557" in achados, "acha hex longo")
    checar("#00ff00" in achados, "acha cor de OOXML (val=\"00FF00\")")
    checar(achados["#ff0000"] == ["#F00"],
           "guarda a forma LITERAL encontrada (para achar no arquivo)",
           str(achados["#ff0000"]))
    checar(len(achados["#0f2557"]) == 2,
           "a mesma cor em formas diferentes e agrupada",
           str(achados["#0f2557"]))
    checar(not any(c for c in achados if "abcdef" in c),
           "hash de 64 caracteres nao vira cor")


def montar_banco():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    cliente = Cliente(nome="Cliente Teste")
    db.add(cliente)
    db.flush()
    projeto = ProjetoCurso(nome="Curso", cliente_id=cliente.id)
    db.add(projeto)
    db.commit()
    return db, cliente, projeto


def teste_precedencia() -> None:
    secao("3. Precedencia campo a campo (casa -> cliente -> projeto)")

    db, cliente, projeto = montar_banco()

    db.add(PaletaMarca(cliente_id=None, projeto_id=None,
                       cores_proibidas=json.dumps(["#000000"]),
                       cores_permitidas=json.dumps(["#ffffff"])))
    db.commit()
    p = marca.paleta_vigente(db, projeto_id=projeto.id, cliente_id=cliente.id)
    checar(p["cores_proibidas"] == ["#000000"], "a paleta da casa alcanca o projeto")

    db.add(PaletaMarca(cliente_id=cliente.id, projeto_id=None,
                       cores_proibidas=json.dumps(["#FF0000", "#f00"])))
    db.commit()
    p = marca.paleta_vigente(db, projeto_id=projeto.id, cliente_id=cliente.id)
    checar(p["cores_proibidas"] == ["#ff0000"],
           "a lista do cliente SOBREPOE a da casa, e normaliza/deduplica",
           str(p["cores_proibidas"]))
    checar(p["cores_permitidas"] == ["#ffffff"],
           "a lista que o cliente NAO preencheu e herdada da casa",
           str(p.get("cores_permitidas")))

    db.add(PaletaMarca(cliente_id=cliente.id, projeto_id=projeto.id,
                       cores_proibidas=json.dumps(["#123456"])))
    db.commit()
    p = marca.paleta_vigente(db, projeto_id=projeto.id, cliente_id=cliente.id)
    checar(p["cores_proibidas"] == ["#123456"],
           "o projeto sobrepoe o cliente (RF-014)")

    # Cliente desconhecido ainda recebe a paleta da CASA — é o comportamento
    # correto (padrão da casa vale para todos), e não "vazio". Verificar isso
    # explicitamente evita alguém "consertar" a herança achando que é bug.
    outro = marca.paleta_vigente(db, projeto_id=9999, cliente_id=9999)
    checar(outro.get("cores_proibidas") == ["#000000"],
           "cliente sem paleta propria herda a da casa",
           str(outro))

    db.query(PaletaMarca).delete()
    db.commit()
    checar(marca.paleta_vigente(db, projeto_id=projeto.id, cliente_id=cliente.id) == {},
           "sem NENHUMA paleta cadastrada, o resultado e vazio")
    db.close()


def escrever_pacote(pasta: str) -> None:
    os.makedirs(os.path.join(pasta, "css"), exist_ok=True)
    with open(os.path.join(pasta, "index.html"), "w", encoding="utf-8") as fh:
        fh.write('<p style="color:#F00">oi</p>')
    with open(os.path.join(pasta, "css", "estilo.css"), "w", encoding="utf-8") as fh:
        fh.write("body{background:rgb(255,0,0);color:#0F2557}")
    with open(os.path.join(pasta, "logo.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + b"\xff\x00\x00" * 100)


def teste_varredura() -> None:
    secao("4. Varredura do pacote e formato do apontamento")

    with tempfile.TemporaryDirectory() as pasta:
        escrever_pacote(pasta)

        checar(marca.verificar_pacote(pasta, {}) == [],
               "sem paleta cadastrada, nao ha apontamento (nem custo)")

        achados = marca.verificar_pacote(pasta, {"cores_proibidas": ["#ff0000"]})
        arquivos = sorted(a["arquivo"] for a in achados)
        checar(len(achados) == 2,
               "a cor proibida e encontrada nos dois arquivos de texto",
               str(arquivos))
        checar(arquivos == ["css/estilo.css", "index.html"],
               "o caminho e relativo e com barra normal", str(arquivos))
        checar(all(a["escopo"] == "Visual" for a in achados),
               "todo apontamento de cor nasce com escopo VISUAL")
        checar(all(a["objetivo"] is False for a in achados),
               "nenhum e objetivo — cor nunca e auto-aplicavel")
        checar(all(a["categoria"] == "Regra do Cliente" for a in achados),
               "usa categoria existente (nao mexe no prompt da IA)")
        checar(all("nao cobre cor dentro de imagem" in a["justificativa"]
                   for a in achados),
               "a justificativa DECLARA que a cobertura e parcial")
        checar(all("#ff0000" in a["regra_origem"] for a in achados),
               "a origem diz qual cor motivou o apontamento")
        checar(not any(a["arquivo"].endswith(".png") for a in achados),
               "arquivo binario nao e varrido (a cor la dentro e o que NAO pega)")

        # Paleta PERMITIDA: aponta tudo que estiver fora dela.
        so_permitidas = marca.verificar_pacote(
            pasta, {"cores_permitidas": ["#0f2557"]}
        )
        cores = {a["regra_origem"] for a in so_permitidas}
        checar(any("#ff0000" in c for c in cores),
               "com paleta permitida, a cor de fora e apontada")
        checar(not any("#0f2557" in c for c in cores),
               "a cor permitida NAO e apontada", str(cores))


def teste_escopo_bloqueia_aplicacao() -> None:
    secao("5. Escopo Visual bloqueia a aplicacao automatica")

    from app.db.models import Apontamento, CategoriaApontamento, SeveridadeApontamento

    ap = Apontamento(
        revisao_id=1, arquivo="css/estilo.css", trecho_original="#F00",
        sugestao="", justificativa="cor proibida",
        categoria=CategoriaApontamento.REGRA_CLIENTE,
        severidade=SeveridadeApontamento.MEDIA,
        escopo=EscopoApontamento.VISUAL, objetivo=True,
        grupo_ocorrencia="x", ancora="span:0:4",
    )
    checar(ap.auto_aplicavel is False,
           "mesmo marcado como objetivo E com ancora, o Visual nao e aplicado")


def main() -> int:
    print("=" * 70)
    print("TESTE DA PALETA DE MARCA (RF-050 / P6.5) — CUSTO ZERO")
    print("=" * 70)

    teste_normalizacao()
    teste_deteccao()
    teste_precedencia()
    teste_varredura()
    teste_escopo_bloqueia_aplicacao()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{len(_falhas)} VERIFICACAO(OES) FALHARAM de {_ok + len(_falhas)}:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
