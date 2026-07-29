"""
scripts/testar_guias.py
=======================

Testa o upload de guia de estilo e a extracao de regras candidatas (RF-011)
— custo zero, SEM chamar a API da Anthropic.

    python -m scripts.testar_guias

Como roda sem gastar credito
----------------------------
`extrair_candidatas()` recebe o cliente da Anthropic por parametro. Aqui
passamos um DUBLE que devolve uma resposta fabricada no mesmo formato que a
API devolveria. Assim o caminho inteiro — montagem do conteudo, leitura dos
quatro formatos, parsing da resposta, gravacao das candidatas, aprovacao,
rejeicao — e exercitado de verdade, e a unica coisa que nao acontece e a
cobranca. Mesma disciplina de `scripts/testar_aplicacao.py`.

O que este teste protege
------------------------
A parte mais perigosa do RF-011 nao e a extracao, e a APROVACAO: uma regra
errada que entra no catalogo passa a corrigir o curso do cliente para o lado
errado em toda revisao futura, sem falhar ruidosamente. As verificacoes 4 a 6
cobrem justamente que candidata nao vira regra sozinha, que so o Admin decide,
e que decidir duas vezes e recusado.
"""

import csv
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db.database import Base  # noqa: E402
from app.db.models import (  # noqa: E402
    Cliente,
    FormatoGuia,
    GuiaEstilo,
    ProjetoCurso,
    RegraEstilo,
    RoleUsuario,
    StatusCandidata,
    StatusGuia,
    Usuario,
)
from app.services import guias as svc  # noqa: E402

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


# --- Duble da API da Anthropic --------------------------------------------
class _Bloco:
    type = "text"

    def __init__(self, texto: str) -> None:
        self.text = texto


class _Resposta:
    def __init__(self, texto: str) -> None:
        self.content = [_Bloco(texto)]


class _Stream:
    def __init__(self, texto: str) -> None:
        self._texto = texto

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return _Resposta(self._texto)


class ClienteFalso:
    """Devolve sempre a mesma resposta, e guarda o que recebeu."""

    def __init__(self, json_resposta: str) -> None:
        self._json = json_resposta
        self.chamadas: list[dict] = []
        self.messages = self

    def stream(self, **kwargs):
        self.chamadas.append(kwargs)
        return _Stream(self._json)


RESPOSTA_OK = """{"regras": [
  {"tipo": "Termo Proibido", "termo": "Empregado",
   "recomendacao": "Colaborador", "severidade": "Alta", "escopo": "Texto",
   "trecho_origem": "Usamos sempre 'colaborador', nunca 'empregado'."},
  {"tipo": "Padrao de Interface", "termo": "OK",
   "recomendacao": "Usar 'Confirmar' nos botoes", "severidade": "Media",
   "escopo": "Interface", "trecho_origem": "Botoes de confirmacao dizem 'Confirmar'."},
  {"tipo": "Termo Proibido", "termo": "   ",
   "recomendacao": "descartavel", "severidade": "Baixa", "escopo": "Texto",
   "trecho_origem": ""}
]}"""


def montar_banco():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Cliente(id=1, nome="Cliente A"))
    db.flush()
    db.add(ProjetoCurso(id=10, cliente_id=1, nome="Curso 1"))
    db.add_all([
        Usuario(id=1, email="admin@x", senha_hash="x",
                role=RoleUsuario.ADMIN_GLOBAL, is_active=True),
        Usuario(id=2, email="di@x", senha_hash="x",
                role=RoleUsuario.DI, is_active=True),
    ])
    db.commit()
    return db


def criar_guia(db, pasta, nome, formato, conteudo=b"x"):
    caminho = os.path.join(pasta, nome)
    if isinstance(conteudo, bytes):
        with open(caminho, "wb") as f:
            f.write(conteudo)
    g = GuiaEstilo(cliente_id=1, projeto_id=None, nome_arquivo=nome,
                   caminho_arquivo=caminho, formato=formato,
                   status=StatusGuia.PENDENTE, enviado_por_id=1)
    db.add(g)
    db.commit()
    db.refresh(g)
    return g


def main() -> int:
    print("=" * 70)
    print("TESTE DE GUIA DE ESTILO E REGRAS CANDIDATAS (RF-011)")
    print("=" * 70)

    db = montar_banco()
    pasta = tempfile.mkdtemp(prefix="guias_teste_")
    admin = db.get(Usuario, 1)
    di = db.get(Usuario, 2)

    def esperar_http(codigo, descricao, fn):
        try:
            fn()
        except HTTPException as e:
            checar(e.status_code == codigo, descricao,
                   f"veio {e.status_code}: {e.detail}")
            return
        checar(False, descricao, "nenhuma excecao foi levantada")

    # --- 1. Deteccao de formato -------------------------------------------
    print("\n1. Deteccao de formato pelo nome do arquivo")
    for nome, esperado in [("guia.pdf", FormatoGuia.PDF),
                           ("guia.DOCX", FormatoGuia.DOCX),
                           ("planilha.xlsx", FormatoGuia.XLSX),
                           ("termos.csv", FormatoGuia.CSV)]:
        checar(svc.detectar_formato(nome) is esperado, f"reconhece {nome}")
    esperar_http(422, "recusa formato nao suportado (.txt)",
                 lambda: svc.detectar_formato("guia.txt"))

    # --- 2. Leitura dos formatos locais -----------------------------------
    print("\n2. Leitura dos formatos (sem IA, sem dependencia nova)")

    # DOCX minimo, fabricado como no P5.2.
    p_docx = os.path.join(pasta, "g.docx")
    with zipfile.ZipFile(p_docx, "w") as zf:
        zf.writestr("word/document.xml",
                    '<?xml version="1.0"?><w:document xmlns:w="x"><w:body>'
                    "<w:p><w:r><w:t>Nunca escreva Empregado.</w:t></w:r></w:p>"
                    "<w:p><w:r><w:t>Prefira Colaborador.</w:t></w:r></w:p>"
                    "</w:body></w:document>")
    t = svc.extrair_texto(p_docx, FormatoGuia.DOCX)
    checar("Empregado" in t and "Colaborador" in t,
           "DOCX: extrai os paragrafos", repr(t[:80]))

    p_xlsx = os.path.join(pasta, "g.xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = "Termos"
    ws.append(["Proibido", "Use"])
    ws.append(["Empregado", "Colaborador"])
    wb.save(p_xlsx)
    t = svc.extrair_texto(p_xlsx, FormatoGuia.XLSX)
    checar("Empregado | Colaborador" in t,
           "XLSX: preserva a relacao entre as colunas na mesma linha", repr(t))
    checar("# Planilha: Termos" in t, "XLSX: identifica a aba")

    p_csv = os.path.join(pasta, "g.csv")
    with open(p_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Proibido", "Use"])
        w.writerow(["Subordinado", "Liderado"])
    t = svc.extrair_texto(p_csv, FormatoGuia.CSV)
    checar("Subordinado | Liderado" in t,
           "CSV: detecta o separador ';' sozinho", repr(t))
    checar("﻿" not in t, "CSV: descarta o BOM que o Excel grava")

    # --- 3. Extracao de candidatas (IA dublada) ---------------------------
    print("\n3. Extracao de candidatas a partir do guia")
    guia = criar_guia(db, pasta, "guia-cliente.csv", FormatoGuia.CSV,
                      conteudo=open(p_csv, "rb").read())
    falso = ClienteFalso(RESPOSTA_OK)
    candidatas = svc.extrair_candidatas(db, guia, client=falso)

    checar(len(candidatas) == 2,
           "as 2 propostas validas viram candidatas (a de termo vazio e "
           "descartada)", f"{len(candidatas)}")
    checar(guia.status is StatusGuia.PROCESSADO, "o guia fica como Processado")
    checar(guia.total_candidatas == 2, "o total fica gravado no guia")
    checar(all(c.status is StatusCandidata.PENDENTE for c in candidatas),
           "toda candidata nasce PENDENTE — nenhuma vira regra sozinha")
    checar(all(c.trecho_origem for c in candidatas),
           "cada candidata guarda o trecho do guia que a originou")
    checar(db.query(RegraEstilo).count() == 0,
           "NENHUMA RegraEstilo foi criada pela extracao")
    enviado = falso.chamadas[0]["messages"][0]["content"][0]["text"]
    checar("Subordinado | Liderado" in enviado,
           "o texto do guia chegou de fato ao prompt")

    # --- 4. Aprovacao: candidata vira regra -------------------------------
    print("\n4. Aprovacao — o unico caminho de candidata para o catalogo")
    alvo = candidatas[0]
    regra = svc.aprovar_candidata(db, admin, alvo.id)
    checar(isinstance(regra, RegraEstilo) and regra.termo == "Empregado",
           "aprovar cria a RegraEstilo com o termo da candidata")
    checar(regra.cliente_id == 1 and regra.projeto_id is None,
           "a regra nasce no escopo do GUIA de origem")
    checar(alvo.status is StatusCandidata.APROVADA and alvo.regra_id == regra.id,
           "a candidata fica marcada e aponta para a regra criada")
    checar(alvo.decidido_por_id == 1, "registra quem decidiu")

    # --- 5. Rejeicao ------------------------------------------------------
    print("\n5. Rejeicao")
    outra = candidatas[1]
    svc.rejeitar_candidata(db, admin, outra.id)
    checar(outra.status is StatusCandidata.REJEITADA, "fica marcada como rejeitada")
    checar(db.get(type(outra), outra.id) is not None,
           "a candidata rejeitada PERMANECE no banco (mostra onde a IA erra)")
    checar(db.query(RegraEstilo).count() == 1,
           "rejeitar nao cria regra")

    # --- 6. Quem decide, e decidir duas vezes -----------------------------
    print("\n6. Autorizacao e dupla decisao")
    guia2 = criar_guia(db, pasta, "g2.csv", FormatoGuia.CSV,
                       conteudo=open(p_csv, "rb").read())
    novas = svc.extrair_candidatas(db, guia2, client=ClienteFalso(RESPOSTA_OK))
    esperar_http(403, "DI NAO aprova candidata (403)",
                 lambda: svc.aprovar_candidata(db, di, novas[0].id))
    esperar_http(403, "DI NAO rejeita candidata (403)",
                 lambda: svc.rejeitar_candidata(db, di, novas[0].id))
    esperar_http(409, "aprovar termo que ja existe no catalogo (409)",
                 lambda: svc.aprovar_candidata(db, admin, novas[0].id))
    svc.rejeitar_candidata(db, admin, novas[1].id)
    esperar_http(409, "decidir de novo a mesma candidata (409)",
                 lambda: svc.rejeitar_candidata(db, admin, novas[1].id))
    esperar_http(404, "candidata inexistente (404)",
                 lambda: svc.aprovar_candidata(db, admin, 99999))

    # --- 7. Falha da IA nao deixa o guia preso ----------------------------
    print("\n7. Falha da IA")

    class ClienteQuebrado(ClienteFalso):
        def stream(self, **kwargs):
            raise RuntimeError("API fora do ar")

    guia3 = criar_guia(db, pasta, "g3.csv", FormatoGuia.CSV,
                       conteudo=open(p_csv, "rb").read())
    try:
        svc.extrair_candidatas(db, guia3, client=ClienteQuebrado("{}"))
    except RuntimeError:
        pass
    checar(guia3.status is StatusGuia.FALHA,
           "guia vai para Falha, nao fica preso em Processando")
    checar(guia3.erro and "API fora do ar" in guia3.erro,
           "o motivo da falha fica gravado para o Admin", str(guia3.erro))

    guia4 = criar_guia(db, pasta, "vazio.csv", FormatoGuia.CSV, conteudo=b"")
    esperar_http(422, "arquivo sem texto legivel (422)",
                 lambda: svc.extrair_candidatas(db, guia4,
                                                client=ClienteFalso(RESPOSTA_OK)))

    db.close()
    import shutil
    shutil.rmtree(pasta, ignore_errors=True)

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
