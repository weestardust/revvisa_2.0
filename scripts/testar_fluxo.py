"""
scripts/testar_fluxo.py
=======================

Teste de fluxo completo contra a API em execucao (teste de fumaca).

    python -m scripts.testar_fluxo
    python -m scripts.testar_fluxo --pacote fixtures/teste-scorm.zip

Exercita o caminho inteiro que o usuario percorre e verifica cada resposta:

    login -> listar projetos -> upload -> acompanhar status -> listar
    apontamentos -> triar -> exportar XLSX -> conferir auditoria
    -> limite de simultaneas -> cancelamento

Serve para responder "quebrei algo?" depois de mexer no codigo, sem depender
de clicar na interface. Usa um pacote PEQUENO de proposito: gasta centavos de
IA e roda em cerca de um minuto.

Pre-requisitos: API na porta 8000, worker ativo, Redis no ar.
Use `verificar.bat` antes se estiver em duvida.
"""

import argparse
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

BASE = os.getenv("BASE_URL", "http://127.0.0.1:8000")
EMAIL = os.getenv("TESTE_EMAIL", "di@revvo.com.br")
SENHA = os.getenv("TESTE_SENHA", "Designer@123")

_ok = 0
_falhas: list[str] = []


def checar(condicao: bool, descricao: str, detalhe: str = "") -> bool:
    """Registra o resultado de uma verificacao e segue em frente."""
    global _ok
    if condicao:
        _ok += 1
        print(f"  [OK]    {descricao}")
    else:
        _falhas.append(descricao)
        print(f"  [FALHA] {descricao}   {detalhe}")
    return condicao


def _cabecalhos(mensagem) -> dict[str, str]:
    """
    Normaliza os cabecalhos em minusculas.

    Nome de cabecalho HTTP e insensivel a caixa, e o Starlette os emite em
    minusculas. Um `dict(r.headers).get("Content-Disposition")` nao encontra
    nada — e o teste acusaria falha num endpoint correto.
    """
    return {chave.lower(): valor for chave, valor in mensagem.items()}


def _requisicao(metodo: str, caminho: str, token: str | None = None, corpo=None,
                tipo: str | None = None):
    """Executa a requisicao e devolve (status, cabecalhos, bytes)."""
    req = urllib.request.Request(BASE + caminho, method=metodo, data=corpo)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if tipo:
        req.add_header("Content-Type", tipo)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, _cabecalhos(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, _cabecalhos(e.headers), e.read()


def get_json(caminho: str, token: str):
    codigo, _, corpo = _requisicao("GET", caminho, token)
    return codigo, (json.loads(corpo) if corpo else None)


def multipart(campos: dict, arquivo_nome: str, arquivo_bytes: bytes) -> tuple[bytes, str]:
    """Monta um corpo multipart/form-data sem dependencia externa."""
    limite = "----------" + uuid.uuid4().hex
    buffer = io.BytesIO()
    for chave, valor in campos.items():
        buffer.write(f"--{limite}\r\n".encode())
        buffer.write(f'Content-Disposition: form-data; name="{chave}"\r\n\r\n'.encode())
        buffer.write(f"{valor}\r\n".encode())
    buffer.write(f"--{limite}\r\n".encode())
    buffer.write(
        f'Content-Disposition: form-data; name="arquivo"; filename="{arquivo_nome}"\r\n'
        "Content-Type: application/zip\r\n\r\n".encode()
    )
    buffer.write(arquivo_bytes)
    buffer.write(f"\r\n--{limite}--\r\n".encode())
    return buffer.getvalue(), f"multipart/form-data; boundary={limite}"


def main() -> int:
    p = argparse.ArgumentParser(description="Teste de fluxo completo da API.")
    p.add_argument("--pacote", default="fixtures/teste-scorm.zip",
                   help="Pacote a enviar (use um PEQUENO: gasta IA)")
    p.add_argument("--espera", type=int, default=300,
                   help="Segundos maximos aguardando a revisao concluir")
    args = p.parse_args()

    print("=" * 70)
    print("TESTE DE FLUXO COMPLETO")
    print("=" * 70)

    # --- 1. Saude e login ------------------------------------------------
    print("\n1. Infraestrutura e autenticacao")
    codigo, _, _ = _requisicao("GET", "/health")
    if not checar(codigo == 200, "API responde em /health", f"HTTP {codigo}"):
        print("\n   API fora do ar. Rode iniciar-api.bat.")
        return 1

    dados = urllib.parse.urlencode({"username": EMAIL, "password": SENHA}).encode()
    codigo, _, corpo = _requisicao(
        "POST", "/api/v1/auth/login", corpo=dados,
        tipo="application/x-www-form-urlencoded",
    )
    if not checar(codigo == 200, "login com credenciais validas", f"HTTP {codigo}"):
        return 1
    token = json.loads(corpo)["access_token"]

    codigo, _, _ = _requisicao(
        "POST", "/api/v1/auth/login",
        corpo=urllib.parse.urlencode({"username": EMAIL, "password": "errada"}).encode(),
        tipo="application/x-www-form-urlencoded",
    )
    checar(codigo == 401, "login com senha errada e recusado", f"HTTP {codigo}")

    codigo, _ = get_json("/api/v1/meus-projetos", "token-invalido")
    checar(codigo == 401, "token invalido e recusado", f"HTTP {codigo}")

    # --- 2. Projetos -----------------------------------------------------
    print("\n2. Projetos e permissao (RF-003/RF-004)")
    codigo, projetos = get_json("/api/v1/meus-projetos", token)
    checar(codigo == 200 and isinstance(projetos, list), "lista projetos do usuario")
    if not projetos:
        print("   Nenhum projeto. Rode: python -m scripts.inicializar")
        return 1
    projeto_id = projetos[0]["projeto_id"]
    print(f"          usando projeto {projeto_id}: {projetos[0]['projeto_nome']}")

    codigo, _ = get_json("/api/v1/revisoes/999999/status", token)
    checar(codigo == 404, "revisao inexistente devolve 404 (anti-enumeracao)", f"HTTP {codigo}")

    # --- 3. Upload -------------------------------------------------------
    print("\n3. Upload (RF-005)")
    if not os.path.isfile(args.pacote):
        print(f"   Pacote '{args.pacote}' nao encontrado.")
        return 1
    conteudo = open(args.pacote, "rb").read()

    corpo, tipo = multipart({"projeto_id": "999999"}, "x.zip", conteudo)
    codigo, _, _ = _requisicao("POST", "/api/v1/upload/scorm", token, corpo, tipo)
    checar(codigo == 404, "upload em projeto sem permissao e recusado", f"HTTP {codigo}")

    corpo, tipo = multipart({"projeto_id": str(projeto_id)}, "arquivo.txt", b"nao e zip")
    codigo, _, _ = _requisicao("POST", "/api/v1/upload/scorm", token, corpo, tipo)
    checar(codigo == 400, "upload de extensao invalida e recusado", f"HTTP {codigo}")

    corpo, tipo = multipart(
        {"projeto_id": str(projeto_id)}, os.path.basename(args.pacote), conteudo
    )
    codigo, _, resposta = _requisicao("POST", "/api/v1/upload/scorm", token, corpo, tipo)
    if not checar(codigo == 202, "upload valido aceito (202)", f"HTTP {codigo} {resposta[:120]}"):
        return 1
    revisao_id = json.loads(resposta)["revisao_id"]
    print(f"          revisao #{revisao_id} criada")

    # --- 4. Processamento ------------------------------------------------
    print("\n4. Processamento assincrono")
    inicio, etapas, estado = time.monotonic(), set(), None
    while time.monotonic() - inicio < args.espera:
        codigo, s = get_json(f"/api/v1/revisoes/{revisao_id}/status", token)
        if codigo != 200:
            break
        etapas.add(s["status"])
        estado = s
        if s["terminal"]:
            break
        time.sleep(3)

    duracao = time.monotonic() - inicio
    checar(estado is not None and estado["terminal"],
           f"revisao concluiu em {duracao:.0f}s",
           f"estado={estado['status'] if estado else '?'}")
    checar("Extraindo" in etapas or "Revisando IA" in etapas,
           "barra de progresso mostrou etapas intermediarias",
           f"vistas: {sorted(etapas)}")
    if estado and estado["status"] == "Falha":
        print("          Revisao falhou — veja o log do worker.")
        return 1

    # --- 5. Relatorio ----------------------------------------------------
    print("\n5. Relatorio e triagem (RF-016/RF-022)")
    codigo, rel = get_json(f"/api/v1/revisoes/{revisao_id}/apontamentos", token)
    checar(codigo == 200, "lista apontamentos")
    total = rel["resumo"]["total_apontamentos"]
    checar(total > 0, f"encontrou apontamentos ({total})")
    checar("por_severidade" in rel["resumo"], "resumo traz contagem por severidade")

    codigo, agr = get_json(
        f"/api/v1/revisoes/{revisao_id}/apontamentos?agrupar=true", token
    )
    checar(codigo == 200 and "grupos" in agr,
           f"agrupamento funciona ({len(agr.get('grupos', []))} grupos)")

    if rel["apontamentos"]:
        ap_id = rel["apontamentos"][0]["id"]
        corpo = json.dumps(
            {"status": "Aceito", "observacao_revisor": "teste automatico"}
        ).encode()
        codigo, _, r = _requisicao(
            "PUT", f"/api/v1/apontamentos/{ap_id}", token, corpo, "application/json"
        )
        checar(codigo == 200 and json.loads(r)["status"] == "Aceito",
               "triagem grava status e observacao", f"HTTP {codigo}")

        codigo, filtrado = get_json(
            f"/api/v1/revisoes/{revisao_id}/apontamentos?status_apontamento=Aceito", token
        )
        checar(codigo == 200 and len(filtrado["apontamentos"]) >= 1,
               "filtro por status funciona")

    # --- 6. Exportacao ---------------------------------------------------
    print("\n6. Exportacao XLSX")
    codigo, cab, xlsx = _requisicao("GET", f"/api/v1/revisoes/{revisao_id}/exportar", token)
    checar(codigo == 200, "exporta o relatorio", f"HTTP {codigo}")
    checar(xlsx[:2] == b"PK", "arquivo gerado e um XLSX valido")
    disposicao = cab.get("content-disposition", "")
    checar("attachment" in disposicao and ".xlsx" in disposicao,
           "cabecalho de download presente", disposicao or "(ausente)")
    checar(cab.get("content-type", "").startswith(
        "application/vnd.openxmlformats-officedocument"),
        "content-type do XLSX correto", cab.get("content-type", "(ausente)"))
    print(f"          {len(xlsx):,} bytes")

    # --- 7. Auditoria ----------------------------------------------------
    print("\n7. Auditoria (RNF-012)")
    try:
        import sqlite3
        con = sqlite3.connect("scorm_review.db")
        acoes = [
            r[0] for r in con.execute(
                "select acao from logs_auditoria where recurso in (?, ?) or detalhe like ?",
                (f"revisao:{revisao_id}", f"apontamento:{ap_id}" if rel["apontamentos"] else "",
                 f"%revisao:{revisao_id}%")
            )
        ]
        con.close()
        checar("upload" in acoes, "upload registrado na trilha", f"acoes: {set(acoes)}")
        checar("relatorio.exportar" in acoes, "exportacao registrada na trilha")
    except Exception as e:  # pragma: no cover
        checar(False, "consulta a trilha de auditoria", str(e))

    # --- 7a. Abas de aprovacao e triagem em massa (v1.3 secao 2) ---------
    print("\n7a. Abas de aprovacao e acao em massa")
    por_aba = rel["resumo"].get("por_aba") or {}
    checar(bool(por_aba), "resumo traz contagem por aba", str(por_aba))
    checar(
        all("pendentes" in v and "aplicaveis" in v for v in por_aba.values()),
        "cada aba informa pendentes e aplicaveis",
    )
    checar(
        all(a.get("aba") for a in rel["apontamentos"]),
        "todo apontamento vem classificado numa aba",
    )
    # A soma das abas tem de fechar com o total: um apontamento fora de
    # qualquer aba ficaria invisivel na tela e nunca seria triado.
    soma = sum(v["total"] for v in por_aba.values())
    checar(
        soma == rel["resumo"]["total_apontamentos"],
        "a soma das abas fecha com o total",
        f"abas={soma} total={rel['resumo']['total_apontamentos']}",
    )
    print(f"          abas: { {k: v['total'] for k, v in por_aba.items()} }")

    # --- 7b. Geracao do pacote revisado (RF-035) -------------------------
    print("\n7b. Pacote SCORM revisado (RF-035)")
    # Antes de aprovar nada, o pedido tem de ser recusado com explicacao.
    codigo, cab, _ = _requisicao("GET", f"/api/v1/revisoes/{revisao_id}/pacote", token)
    checar(codigo == 404, "download recusado antes de gerar", f"HTTP {codigo}")

    # Aprova em MASSA (uma requisicao), que e o caminho real da tela.
    aplicaveis = [a for a in rel["apontamentos"] if a.get("auto_aplicavel")]
    if aplicaveis:
        codigo, _, corpo_massa = _requisicao(
            "POST", f"/api/v1/revisoes/{revisao_id}/triagem", token,
            json.dumps({
                "ids": [a["id"] for a in aplicaveis],
                "status": "Aceito",
            }).encode(),
            "application/json",
        )
        resultado = json.loads(corpo_massa) if codigo == 200 else {}
        checar(codigo == 200, "triagem em massa aceita", f"HTTP {codigo}")
        checar(
            resultado.get("atualizados") == len(aplicaveis),
            f"triagem em massa atualizou os {len(aplicaveis)} itens",
            str(resultado),
        )
        # Id de outra revisao deve ser IGNORADO, nao causar erro no lote todo.
        codigo, _, corpo_massa = _requisicao(
            "POST", f"/api/v1/revisoes/{revisao_id}/triagem", token,
            json.dumps({
                "ids": [aplicaveis[0]["id"], 999_999_999],
                "status": "Aceito",
            }).encode(),
            "application/json",
        )
        resultado = json.loads(corpo_massa) if codigo == 200 else {}
        checar(
            codigo == 200 and resultado.get("ignorados") == 1,
            "id de outra revisao e ignorado, nao derruba o lote",
            f"HTTP {codigo} {resultado}",
        )
    print(f"          {len(aplicaveis)} de {len(rel['apontamentos'])} apontamentos "
          "sao auto-aplicaveis; todos aceitos em massa")

    if not aplicaveis:
        # Nao e falha do sistema: o pacote de teste pode nao render ajuste
        # objetivo. Dizer isso e melhor que reprovar algo que esta correto.
        print("          (nenhum ajuste auto-aplicavel neste pacote; etapa parcial)")
        codigo, _, _ = _requisicao("POST", f"/api/v1/revisoes/{revisao_id}/aplicar", token)
        checar(codigo == 422, "recusa com 422 quando nada e aplicavel", f"HTTP {codigo}")
    else:
        codigo, _, corpo = _requisicao(
            "POST", f"/api/v1/revisoes/{revisao_id}/aplicar", token
        )
        checar(codigo == 202, "aceita o pedido de geracao (202)", f"HTTP {codigo}")

        pronto = False
        resumo_final = {}
        for _ in range(60):
            time.sleep(2)
            _, st = get_json(f"/api/v1/revisoes/{revisao_id}/status", token)
            st = st or {}
            if st.get("status") not in ("Aplicando Ajustes", "Gerando Pacote"):
                pronto = bool(st.get("pacote_pronto"))
                resumo_final = st.get("resumo_aplicacao") or {}
                break
        checar(pronto, "pacote gerado", f"resumo: {resumo_final}")

        if pronto:
            print(f"          resumo: {json.dumps(resumo_final, ensure_ascii=False)}")
            codigo, cab, zipado = _requisicao(
                "GET", f"/api/v1/revisoes/{revisao_id}/pacote", token
            )
            checar(codigo == 200, "baixa o pacote", f"HTTP {codigo}")
            checar(zipado[:2] == b"PK", "o download e um .zip valido")
            checar(
                "revisado.zip" in cab.get("content-disposition", ""),
                "nome do download traz o sufixo -revisado",
                cab.get("content-disposition", "(ausente)"),
            )
            # A prova final: o pacote abre, tem manifesto e nao esta corrompido.
            import io as _io
            import zipfile as _zip
            try:
                with _zip.ZipFile(_io.BytesIO(zipado)) as zf:
                    corrompido = zf.testzip()
                    nomes = [n.lower() for n in zf.namelist()]
                checar(corrompido is None, "pacote baixado nao esta corrompido",
                       str(corrompido))
                checar(
                    any(n.endswith("imsmanifest.xml") for n in nomes),
                    "pacote baixado contem imsmanifest.xml",
                )
            except _zip.BadZipFile as e:
                checar(False, "pacote baixado abre como .zip", str(e))

            # Auditoria da geracao e do download (RNF-012).
            try:
                import sqlite3
                con = sqlite3.connect("scorm_review.db")
                acoes = {
                    r[0] for r in con.execute(
                        "select acao from logs_auditoria where recurso = ?",
                        (f"revisao:{revisao_id}",),
                    )
                }
                con.close()
                checar("pacote.gerar" in acoes, "geracao registrada na trilha",
                       f"acoes: {acoes}")
                checar("pacote.baixar" in acoes, "download registrado na trilha")
            except Exception as e:  # pragma: no cover
                checar(False, "auditoria do pacote", str(e))

            # --- Aba de diff no XLSX (RF-043) --------------------------
            # Reexporta DEPOIS de gerar o pacote: e nesse momento que a aba
            # passa a existir, e o teste tem de exercitar essa transicao.
            print("\n7c. Aba de diff no XLSX (RF-043)")
            codigo, _, xlsx2 = _requisicao(
                "GET", f"/api/v1/revisoes/{revisao_id}/exportar", token
            )
            checar(codigo == 200, "reexporta o relatorio apos gerar o pacote")
            try:
                from openpyxl import load_workbook
                wb = load_workbook(_io.BytesIO(xlsx2))
                checar("Ajustes no pacote" in wb.sheetnames,
                       "planilha ganhou a aba de ajustes", str(wb.sheetnames))
                if "Ajustes no pacote" in wb.sheetnames:
                    aba = wb["Ajustes no pacote"]
                    cabecalhos = [c.value for c in aba[1]]
                    checar(
                        "Texto Antes" in cabecalhos and "Texto Depois" in cabecalhos,
                        "aba traz o par antes/depois",
                        str(cabecalhos),
                    )
                    checar(
                        aba.max_row - 1 == resumo_final.get("aplicados", 0)
                        + resumo_final.get("recusados", 0),
                        "uma linha por ajuste, aplicado ou recusado",
                        f"linhas={aba.max_row - 1} esperado="
                        f"{resumo_final.get('aplicados', 0) + resumo_final.get('recusados', 0)}",
                    )
                    # Recusados primeiro: e a acao pendente do revisor.
                    coluna_aplicado = cabecalhos.index("Aplicado") + 1
                    primeiros = [
                        aba.cell(row=i, column=coluna_aplicado).value
                        for i in range(2, min(aba.max_row + 1, 12))
                    ]
                    if "Nao" in primeiros and "Sim" in primeiros:
                        checar(
                            primeiros.index("Nao") < primeiros.index("Sim"),
                            "recusados aparecem antes dos aplicados",
                            str(primeiros),
                        )
            except ImportError:  # pragma: no cover
                print("          (openpyxl indisponivel; leitura da aba ignorada)")

    # --- 8. Limite de simultaneas ----------------------------------------
    print("\n8. Limite de revisoes simultaneas (v1.1 secao 8)")
    criadas = []
    codigo = 202
    for _ in range(5):
        corpo, tipo = multipart({"projeto_id": str(projeto_id)}, "lote.zip", conteudo)
        codigo, _, r = _requisicao("POST", "/api/v1/upload/scorm", token, corpo, tipo)
        if codigo != 202:
            break
        criadas.append(json.loads(r)["revisao_id"])
    checar(codigo == 429, f"recusa com 429 apos {len(criadas)} envios", f"HTTP {codigo}")

    # --- 9. Cancelamento -------------------------------------------------
    print("\n9. Cancelamento de revisao")
    if criadas:
        # A ULTIMA da fila: e a que tem mais chance de ainda nao ter comecado,
        # e portanto a que exercita de verdade o cancelamento cooperativo.
        alvo = criadas[-1]
        codigo, _, r = _requisicao("POST", f"/api/v1/revisoes/{alvo}/cancelar", token)
        checar(codigo == 200 and json.loads(r)["status"] == "Falha",
               f"cancela a revisao #{alvo}", f"HTTP {codigo}")
        codigo, _, _ = _requisicao("POST", f"/api/v1/revisoes/{alvo}/cancelar", token)
        checar(codigo == 409, "cancelar duas vezes devolve 409", f"HTTP {codigo}")

        for rid in criadas[:-1]:
            _requisicao("POST", f"/api/v1/revisoes/{rid}/cancelar", token)
        print(f"          {len(criadas)} revisao(oes) de teste canceladas")

        # A verificacao que importa: o cancelamento GRUDOU?
        #
        # Conferir apenas o HTTP 200 acima nao prova nada. Antes do
        # cancelamento cooperativo, o endpoint respondia 200, marcava Falha, e
        # o worker terminava o processamento e reescrevia 'Concluido' por cima
        # — gastando na API justamente o que o usuario mandou parar. O teste
        # passava e o defeito seguia em pe.
        print("          aguardando para conferir se o cancelamento gruda...")
        finais: dict[int, str] = {}
        for _ in range(20):
            time.sleep(2)
            finais = {}
            for rid in criadas:
                _, st = get_json(f"/api/v1/revisoes/{rid}/status", token)
                finais[rid] = (st or {}).get("status", "?")
            if all(v == "Falha" for v in finais.values()):
                break
        reescritas = {r: s for r, s in finais.items() if s != "Falha"}
        checar(
            not reescritas,
            "worker respeita o cancelamento (nao reescreve o status)",
            f"reescritas para {reescritas}" if reescritas else "",
        )
    else:
        print("          (sem revisoes extras para cancelar)")

    # --- Resumo ----------------------------------------------------------
    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"   - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
