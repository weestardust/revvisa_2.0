"""
scripts/testar_aplicacao.py
===========================

Testa a geracao do pacote revisado (RF-035) SEM chamar a IA — custo zero.

    python -m scripts.testar_aplicacao                     # fabrica um SCORM minimo
    python -m scripts.testar_aplicacao --pacote curso.zip  # pacote real

Sem `--pacote`, o script FABRICA um SCORM minimo em diretorio temporario (ver
`fabricar_pacote`) em vez de exigir um `.zip` em disco. Isso e o que permite
rodar na CI: o `.gitignore` bloqueia `*.zip` de proposito, entao um pacote de
teste versionado nao existe — e nao deve existir.

Como funciona
-------------
Em vez de esperar a IA apontar erros, o script:

    1. extrai o pacote e roda o extrator de verdade;
    2. escolhe fragmentos reais e FABRICA apontamentos sobre eles, ja com a
       ancora que o extrator produziu;
    3. manda o servico gerar o pacote;
    4. abre o pacote gerado e CONFERE que o texto novo esta lá e o antigo
       nao — isto e, que o ajuste foi escrito no lugar certo.

Tambem exercita os casos que DEVEM ser recusados: ancora deslocada, trecho que
nao corresponde mais, e apontamento sem ancora. Recusar corretamente e tao
importante quanto aplicar: e o que garante que um pacote quebrado nunca chega
ao LMS do cliente.

Por que nao depende de banco nem de worker: o servico recebe a sessao e a
funcao de extracao de fora, entao aqui usamos dublês simples.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.models import Apontamento, StatusApontamento  # noqa: E402
from app.services import ancoragem, pacote  # noqa: E402
from app.worker.tasks import (  # noqa: E402
    _ler_texto_html,
    _validar_e_extrair_pacote,
    _varrer_e_extrair,
)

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


class _QueryFalsaVazia:
    """
    Dublê do encadeamento `db.query(...).filter(...).delete(...)`.

    `pacote.gerar()` chama isto para ser idempotente contra redelivery do
    Celery (auditoria tecnica, achado W.3) — apaga `AjusteAplicado` antigo da
    mesma revisao antes de gravar o novo. Aqui nunca ha nada gravado antes
    (SessaoFalsa comeca vazia a cada execucao), entao o dublê so precisa nao
    quebrar a chamada.
    """

    def filter(self, *args, **kwargs) -> "_QueryFalsaVazia":
        return self

    def delete(self, *args, **kwargs) -> int:
        return 0


class SessaoFalsa:
    """Coleta o que seria gravado, sem banco."""

    def __init__(self) -> None:
        self.gravados: list = []

    def add_all(self, itens) -> None:
        self.gravados.extend(itens)

    def query(self, *args, **kwargs) -> _QueryFalsaVazia:
        return _QueryFalsaVazia()


class RevisaoFalsa:
    """O minimo que o servico usa de uma RevisaoSCORM."""

    def __init__(self, caminho_zip: str, apontamentos: list[Apontamento]) -> None:
        self.id = 999
        self.caminho_arquivo_temp = caminho_zip
        self.apontamentos = apontamentos
        self.caminho_pacote_revisado = None


def fabricar(frag: dict, sugestao: str, ancora: dict | None = None) -> Apontamento:
    """Monta um Apontamento aceito e auto-aplicavel a partir de um fragmento real."""
    from app.db.models import (
        CategoriaApontamento,
        EscopoApontamento,
        SeveridadeApontamento,
    )

    ap = Apontamento(
        revisao_id=999,
        arquivo=frag["arquivo"],
        tipo_elemento=frag.get("elemento"),
        ancora=ancoragem.serializar(ancora if ancora is not None else frag["ancora"]),
        trecho_original=frag["texto"],
        sugestao=sugestao,
        justificativa="apontamento fabricado pelo teste",
        categoria=CategoriaApontamento.ORTOGRAFIA,
        severidade=SeveridadeApontamento.MEDIA,
        escopo=EscopoApontamento.TEXTO,
        objetivo=True,
        grupo_ocorrencia="teste",
        status=StatusApontamento.ACEITO,
    )
    # `id` normalmente vem do banco; aqui e so para o AjusteAplicado.
    ap.id = abs(hash(frag["texto"])) % 100000
    return ap


def ler_do_zip(caminho_zip: str, interno: str) -> str:
    with zipfile.ZipFile(caminho_zip) as zf:
        dados = zf.read(interno)
    return dados.decode("utf-8", errors="replace")


# Tela padrao do pacote fabricado. Dois detalhes NAO sao decorativos:
#   - o rodape e IDENTICO nas quatro telas, o que exercita os dois caminhos de
#     recusa que mais importam (conflito entre ajustes no mesmo trecho e
#     "mesmo texto em varios lugares, sem como saber qual corrigir");
#   - BOM (﻿) e quebra CRLF ficam de proposito: sao exatamente o tipo de
#     byte invisivel que desloca offset e quebraria a ancoragem se o codigo
#     tratasse posicao de caractere como posicao de byte.
_TELA_HTML = (
    '﻿<html><head><meta charset="utf-8"><title>Tela {n} do Curso</title>'
    "</head><body><h1>Modulo {n}</h1><p>Conteudo especifico da tela {n}.</p>"
    "<footer>Todo Empregado deve concluir este treinamento.</footer>"
    "<button>Proximo</button></body></html>\r\n"
)

_MANIFESTO = (
    '﻿<?xml version="1.0"?><manifest identifier="multi">'
    "<organizations/><resources/></manifest>\r\n"
)


def fabricar_pacote(destino: str, telas: int = 4) -> str:
    """
    Cria um SCORM minimo em disco e devolve o caminho do `.zip`.

    Por que fabricar em vez de versionar um `.zip` de teste: o `.gitignore`
    bloqueia `*.zip` de proposito (regra de nunca versionar conteudo de
    cliente — achados I.1/I.4 da auditoria), e abrir excecao nessa regra para
    um arquivo de teste enfraquece a protecao para todos os outros. Fabricar
    tambem torna o teste deterministico: roda igual na maquina de qualquer
    pessoa e na CI, sem depender de um arquivo que so existe localmente.

    Mesmo padrao ja usado na verificacao de PPTX/DOCX do P5.1/P5.2.
    """
    caminho = os.path.join(destino, "teste-fabricado.zip")
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", _MANIFESTO.encode("utf-8"))
        for n in range(1, telas + 1):
            zf.writestr(f"tela{n}.html", _TELA_HTML.format(n=n).encode("utf-8"))
    return caminho


def main() -> int:
    p = argparse.ArgumentParser(description="Testa a geracao do pacote revisado.")
    p.add_argument(
        "--pacote",
        default=None,
        help="pacote real a testar; sem isto, um SCORM minimo e fabricado",
    )
    args = p.parse_args()

    # O pacote fabricado precisa de um lugar para viver; o mesmo diretorio
    # temporario do resto do teste serve, e some junto no final.
    trabalho = tempfile.mkdtemp(prefix="aplic_teste_")

    if args.pacote is None:
        args.pacote = fabricar_pacote(trabalho)
        print("Pacote de teste fabricado (nenhum --pacote informado).")
    elif not os.path.exists(args.pacote):
        print(f"Pacote '{args.pacote}' nao encontrado.")
        shutil.rmtree(trabalho, ignore_errors=True)
        return 1

    print("=" * 70)
    print(f"TESTE DE GERACAO DO PACOTE REVISADO — {args.pacote}")
    print("=" * 70)

    inspecao = os.path.join(trabalho, "inspecao")
    saida = os.path.join(trabalho, "revisado.zip")

    try:
        # --- 1. Extrai e escolhe fragmentos reais -------------------------
        print("\n1. Extracao e escolha dos alvos")
        os.makedirs(inspecao)
        _validar_e_extrair_pacote(args.pacote, inspecao)
        frags = [f for f in _varrer_e_extrair(inspecao) if f.get("ancora")]
        checar(bool(frags), f"extrator produziu fragmentos com ancora ({len(frags)})")
        if not frags:
            return 1

        # Um alvo por tipo, para exercitar cada codificacao.
        por_tipo: dict[str, dict] = {}
        for f in frags:
            # Textos curtos e sem caractere especial: o teste e da MECANICA de
            # escrita, nao do escape.
            if 8 <= len(f["texto"]) <= 60 and f["texto"].isprintable():
                por_tipo.setdefault(f["tipo"], f)
        alvos = list(por_tipo.values())
        checar(bool(alvos), f"alvos escolhidos: {sorted(por_tipo)}")

        MARCA = "AJUSTADOPELOTESTE"
        apontamentos = [
            fabricar(f, f["texto"][: max(1, len(f["texto"]) // 2)] + MARCA)
            for f in alvos
        ]

        # --- 2. Casos que DEVEM ser recusados -----------------------------
        print("\n2. Casos que devem ser recusados")
        ruins = []
        base = alvos[0]

        # (a) ancora deslocada: aponta para o lugar errado do arquivo.
        deslocada = dict(base["ancora"])
        deslocada["ini"] = deslocada["ini"] + 3
        deslocada["fim"] = deslocada["fim"] + 3
        ruins.append(fabricar(base, "NAODEVEENTRAR_A", ancora=deslocada))

        # (b) trecho que nao corresponde mais ao que esta no arquivo.
        divergente = fabricar(base, "NAODEVEENTRAR_B")
        divergente.trecho_original = "texto que nao existe no arquivo"
        ruins.append(divergente)

        # (c) sem ancora nenhuma.
        sem = fabricar(base, "NAODEVEENTRAR_C")
        sem.ancora = None
        ruins.append(sem)
        checar(True, f"{len(ruins)} apontamentos invalidos preparados")

        # --- 3. Geracao ----------------------------------------------------
        print("\n3. Geracao do pacote")
        db = SessaoFalsa()
        revisao = RevisaoFalsa(args.pacote, apontamentos + ruins)
        pasta = os.path.join(trabalho, "aplicar")
        os.makedirs(pasta)

        try:
            resumo = pacote.gerar(
                db, revisao, pasta, saida, extrair=_validar_e_extrair_pacote
            )
        except pacote.ErroPacote as e:
            checar(False, "pacote gerado", str(e))
            return 1

        checar(os.path.isfile(saida), "arquivo .zip criado")
        checar(
            resumo["aplicados"] == len(apontamentos),
            f"aplicou os {len(apontamentos)} ajustes validos",
            f"aplicados={resumo['aplicados']}",
        )
        checar(
            resumo["recusados"] == len(ruins),
            f"recusou os {len(ruins)} ajustes invalidos",
            f"recusados={resumo['recusados']} motivos={resumo['motivos']}",
        )
        print(f"          resumo: {json.dumps(resumo, ensure_ascii=False)}")

        # --- 4. O pacote gerado e valido? ----------------------------------
        print("\n4. Validade do pacote gerado")
        try:
            pacote._validar_zip(saida)
            checar(True, "abre como .zip, sem corrupcao, com imsmanifest.xml valido")
        except pacote.ErroPacote as e:
            checar(False, "pacote valido", str(e))

        with zipfile.ZipFile(args.pacote) as za, zipfile.ZipFile(saida) as zb:
            checar(
                len(za.namelist()) == len(zb.namelist()),
                f"mesma quantidade de arquivos ({len(za.namelist())})",
                f"original={len(za.namelist())} gerado={len(zb.namelist())}",
            )

        # --- 5. O texto novo esta lá, no lugar certo? ----------------------
        print("\n5. Conteudo efetivamente alterado")
        for ap in apontamentos:
            interno = ap.arquivo
            try:
                conteudo = ler_do_zip(saida, interno)
            except KeyError:
                checar(False, f"le '{interno}' do pacote gerado")
                continue
            checar(
                ap.sugestao in conteudo,
                f"texto novo presente em '{interno}' ({ap.tipo_elemento})",
                f"procurado: {ap.sugestao[:50]!r}",
            )

        for ap in ruins:
            for interno in {a.arquivo for a in ruins}:
                try:
                    conteudo = ler_do_zip(saida, interno)
                except KeyError:
                    continue
                checar(
                    ap.sugestao not in conteudo,
                    f"ajuste recusado NAO foi escrito ({ap.sugestao})",
                )
                break

        # --- 6. Trilha de auditoria dos ajustes ---------------------------
        print("\n6. Trilha dos ajustes (RF-043)")
        aplicados = [a for a in db.gravados if a.aplicado]
        recusados = [a for a in db.gravados if not a.aplicado]
        checar(
            len(aplicados) == len(apontamentos),
            f"registrou {len(apontamentos)} ajustes aplicados",
            f"registrados={len(aplicados)}",
        )
        checar(
            len(recusados) == len(ruins) and all(a.motivo_recusa for a in recusados),
            f"registrou as {len(ruins)} recusas COM motivo",
            "; ".join((a.motivo_recusa or "SEM MOTIVO")[:60] for a in recusados),
        )

    finally:
        shutil.rmtree(trabalho, ignore_errors=True)

    # ------------------------------------------------------------------
    # A ancora do EXTRATOR aponta o mesmo texto que o APLICADOR le?
    # ------------------------------------------------------------------
    # Defeito real encontrado em 2026-08-01 num PPTX da CAIXA: o extrator lia
    # em modo TEXTO (que no Windows converte CRLF em LF) e o aplicador em modo
    # BINARIO. Cada `\r\n` antes do trecho deslocava a ancora em um caractere,
    # e o desvio CRESCIA ao longo do arquivo. Resultado: 210 apontamentos e
    # ZERO ajustes aplicados, com "Conteudo divergente" para cada um.
    #
    # Nenhum teste pegava isso porque os pacotes fabricados aqui usavam LF.
    # Este bloco monta os arquivos com CRLF de proposito.
    print("\n8. ANCORA DO EXTRATOR x LEITURA DO APLICADOR (CRLF)")
    import zipfile as _zip

    from app.services.pacote import _ler_arquivo as _ler_ap

    crlf = tempfile.mkdtemp(prefix="teste_crlf_")
    try:
        caminho_pptx = os.path.join(crlf, "curso.pptx")
        slide = (
            b'<?xml version="1.0"?>\r\n<p:sld xmlns:a="x">\r\n'
            b"<a:t>Cada um desses clientes possui necessidade</a:t>\r\n"
            b"<a:t>Segundo trecho, com acentuacao: coracao</a:t>\r\n</p:sld>"
        )
        documento = (
            b'<?xml version="1.0"?>\r\n<w:document>\r\n'
            b"<w:p><w:r><w:t>Primeiro paragrafo do roteiro</w:t></w:r></w:p>\r\n"
            b"<w:p><w:r><w:t>Segundo paragrafo do roteiro</w:t></w:r></w:p>\r\n"
            b"</w:document>"
        )
        with _zip.ZipFile(caminho_pptx, "w") as zf:
            zf.writestr("ppt/presentation.xml", "<x/>")
            zf.writestr("ppt/slides/slide1.xml", slide)

        caminho_docx = os.path.join(crlf, "roteiro.docx")
        with _zip.ZipFile(caminho_docx, "w") as zf:
            zf.writestr("word/document.xml", documento)

        for rotulo, caminho, interno in (
            ("PPTX", caminho_pptx, "ppt/slides/slide1.xml"),
            ("DOCX", caminho_docx, "word/document.xml"),
        ):
            pasta_crlf = os.path.join(crlf, f"ex_{rotulo}")
            formato = _validar_e_extrair_pacote(caminho, pasta_crlf)
            frags = _varrer_e_extrair(pasta_crlf, formato)
            checar(len(frags) >= 2, f"{rotulo} com CRLF: extraiu os textos",
                   f"extraiu={len(frags)}")

            lido, _enc = _ler_ap(os.path.join(pasta_crlf, *interno.split("/")), False)
            divergentes = [
                f for f in frags
                if lido[f["ancora"]["ini"]:f["ancora"]["fim"]] != f["texto"]
            ]
            checar(
                not divergentes,
                f"{rotulo} com CRLF: toda ancora aponta o texto certo",
                "; ".join(
                    f"esperado={f['texto'][:28]!r} "
                    f"achado={lido[f['ancora']['ini']:f['ancora']['fim']][:28]!r}"
                    for f in divergentes[:2]
                ),
            )
    finally:
        shutil.rmtree(crlf, ignore_errors=True)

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
    raise SystemExit(main())
