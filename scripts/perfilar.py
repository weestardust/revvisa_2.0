"""
scripts/perfilar.py
===================

Radiografia de um pacote SCORM — SEM chamar a IA, portanto sem custo.

    python -m scripts.perfilar caminho\\do\\pacote.zip
    python -m scripts.perfilar validacao\\scorms\\*.zip
    python -m scripts.perfilar pacote.zip --amostras 20

Para que serve: os pacotes vem de origens muito diferentes (ferramentas de
autoria, ferramentas proprias, codigo sob medida) e cada uma guarda o texto
num lugar diferente. Antes de rodar a revisao de verdade, este script diz:

    - o formato real do arquivo (ZIP ou TAR, pelos bytes);
    - o inventario de arquivos por extensao;
    - quais arquivos foram lidos, quais foram ignorados e por que;
    - quantos fragmentos sairiam, de onde, e como seriam classificados;
    - quantos textos distintos (economia da deduplicacao);
    - estimativa de lotes, tempo e CUSTO da revisao;
    - avisos: conteudo em extensoes que ainda nao lemos, cobertura suspeita.

Assim se decide onde a calibracao e necessaria — em minutos, e de graca.
"""

import argparse
import collections
import glob
import os
import shutil
import sys
import tempfile

from app.worker.tasks import (
    _MAX_LOTES_IA,
    _TAMANHO_LOTE_IA,
    ErroProcessamento,
    _deduplicar,
    _detectar_formato,
    _e_arquivo_de_biblioteca,
    _e_arquivo_de_conteudo,
    _parece_minificado,
    _validar_e_extrair_pacote,
    _varrer_e_extrair,
)

# Extensoes que o extrator LE hoje.
LIDAS = {".html", ".htm", ".js"}

# Extensoes que costumam guardar texto de curso e que ainda NAO lemos.
# Se aparecerem com tamanho relevante, e sinal de conteudo perdido.
SUSPEITAS = {
    ".json": "dados de curso (comum em Rise/ferramentas modernas)",
    ".xml": "conteudo estruturado (comum em Captivate)",
    ".vtt": "legendas de video",
    ".srt": "legendas de video",
    ".txt": "texto solto",
    ".csv": "tabelas de conteudo",
}

# Precos por milhao de tokens (Claude API, julho/2026).
PRECOS = {
    "claude-sonnet-5": (3.00, 15.00),
    "claude-opus-5": (5.00, 25.00),
}


def _mb(b: int) -> str:
    return f"{b / 1024 / 1024:.2f} MB"


def _inventario(pasta: str) -> dict[str, tuple[int, int]]:
    """Conta arquivos e bytes por extensao."""
    dados: dict[str, list[int]] = {}
    for raiz, _, nomes in os.walk(pasta):
        for n in nomes:
            ext = os.path.splitext(n)[1].lower() or "(sem extensao)"
            tam = os.path.getsize(os.path.join(raiz, n))
            item = dados.setdefault(ext, [0, 0])
            item[0] += 1
            item[1] += tam
    return {k: (v[0], v[1]) for k, v in sorted(dados.items(), key=lambda x: -x[1][1])}


def _analisar_texto(pasta: str) -> list[dict]:
    """Para cada arquivo legivel, diz se seria lido ou ignorado."""
    resultado = []
    for raiz, _, nomes in os.walk(pasta):
        for n in nomes:
            ext = os.path.splitext(n)[1].lower()
            if ext not in LIDAS:
                continue
            caminho = os.path.join(raiz, n)
            rel = os.path.relpath(caminho, pasta).replace(os.sep, "/")
            info = {"arquivo": rel, "tamanho": os.path.getsize(caminho), "motivo": "lido"}

            if ext == ".js":
                if _e_arquivo_de_biblioteca(rel):
                    info["motivo"] = "ignorado: biblioteca de terceiros"
                elif n.lower().endswith(".min.js"):
                    info["motivo"] = "ignorado: nome .min.js"
                elif _e_arquivo_de_conteudo(rel):
                    info["motivo"] = "lido (arquivo de conteudo)"
                else:
                    with open(caminho, "r", encoding="utf-8", errors="replace") as f:
                        if _parece_minificado(f.read()):
                            info["motivo"] = "ignorado: parece minificado"
            resultado.append(info)
    return sorted(resultado, key=lambda x: -x["tamanho"])


def _estimar_custo(fragmentos: list[dict], distintos: int) -> None:
    """Estimativa grosseira de tokens e custo, a partir do volume de texto."""
    caracteres = sum(len(f["texto"]) for f in fragmentos[:distintos] or fragmentos)
    # ~3.5 caracteres por token em portugues; +900 tokens de system prompt por
    # lote (as instrucoes + regras sao reenviadas, com cache a partir do 2o).
    lotes = max(1, -(-distintos // _TAMANHO_LOTE_IA))
    lotes_reais = min(lotes, _MAX_LOTES_IA)
    entrada = int(caracteres / 3.5) + 900 * lotes_reais
    # Saida observada: ~170 tokens por apontamento; supondo 1 apontamento a
    # cada 4 textos analisados (proporcao vista no pacote real).
    saida = int(distintos / 4 * 170)

    print(f"\n  Estimativa (aproximada):")
    print(f"    lotes            : {lotes}" + (f"  -> LIMITADO a {lotes_reais}" if lotes > lotes_reais else ""))
    print(f"    tokens entrada   : ~{entrada:,}")
    print(f"    tokens saida     : ~{saida:,}")
    for modelo, (pin, pout) in PRECOS.items():
        custo = entrada / 1e6 * pin + saida / 1e6 * pout
        print(f"    custo {modelo:<18}: ~US$ {custo:.2f}")
    print(f"    tempo estimado   : ~{lotes_reais * 25}s a {lotes_reais * 60}s")


def perfilar(caminho: str, amostras: int) -> None:
    print("\n" + "=" * 72)
    print(f"PACOTE: {os.path.basename(caminho)}")
    print("=" * 72)

    if not os.path.isfile(caminho):
        print("  ERRO: arquivo nao encontrado.")
        return

    print(f"  tamanho no disco : {_mb(os.path.getsize(caminho))}")
    formato = _detectar_formato(caminho)
    print(f"  formato real     : {(formato or 'NAO RECONHECIDO').upper()}", end="")
    if formato == "tar" and caminho.lower().endswith(".zip"):
        print("   <- TAR nomeado .zip (aceito, mas convem corrigir na origem)")
    else:
        print()
    if formato is None:
        print("  Nao e ZIP nem TAR — o sistema recusaria este arquivo.")
        return

    pasta = os.path.join(tempfile.gettempdir(), "perfil_scorm")
    shutil.rmtree(pasta, ignore_errors=True)
    try:
        _validar_e_extrair_pacote(caminho, pasta)
    except ErroProcessamento as e:
        print(f"  REPROVADO na validacao: {e}")
        shutil.rmtree(pasta, ignore_errors=True)
        return

    # --- Inventario -------------------------------------------------------
    print("\n  INVENTARIO (por extensao, maiores primeiro)")
    inv = _inventario(pasta)
    for ext, (qtd, tam) in list(inv.items())[:12]:
        marca = " <- LIDO" if ext in LIDAS else ""
        if ext in SUSPEITAS and tam > 10_000:
            marca = f" <- NAO LIDO: {SUSPEITAS[ext]}"
        print(f"    {qtd:>4} arq  {_mb(tam):>10}  {ext}{marca}")

    # --- Arquivos de texto ------------------------------------------------
    print("\n  ARQUIVOS DE TEXTO")
    for info in _analisar_texto(pasta)[:12]:
        print(f"    {info['tamanho']:>9,} B  {info['arquivo']:<38} {info['motivo']}")

    # --- Fragmentos -------------------------------------------------------
    frag = _varrer_e_extrair(pasta)
    print(f"\n  FRAGMENTOS EXTRAIDOS: {len(frag)}")
    if not frag:
        print("    NENHUM texto extraido — este pacote guarda o conteudo em")
        print("    lugar que o extrator ainda nao le. Precisa de calibracao.")
        shutil.rmtree(pasta, ignore_errors=True)
        return

    por_elemento = collections.Counter(f["elemento"] for f in frag)
    aplicaveis = sum(
        q for e, q in por_elemento.items()
        if not e.lower().startswith("js:codigo") and not e.lower().startswith("js:chave")
    )
    print("    por origem:")
    for elem, q in por_elemento.most_common(10):
        bloqueado = elem.lower().startswith(("js:codigo", "js:chave"))
        print(f"      {q:>5}  {elem:<18} {'(nao auto-aplicavel)' if bloqueado else ''}")
    print(f"    elegiveis a correcao automatica: {aplicaveis} de {len(frag)}"
          f"  ({100*aplicaveis/len(frag):.0f}%)")

    print("    por arquivo:")
    for arq, q in collections.Counter(f["arquivo"] for f in frag).most_common(8):
        print(f"      {q:>5}  {arq}")

    # --- Deduplicacao -----------------------------------------------------
    reps, grupos = _deduplicar(frag)
    economia = len(frag) - len(reps)
    print(f"\n  DEDUPLICACAO: {len(frag)} -> {len(reps)} textos distintos"
          f"  ({100*economia/len(frag):.0f}% economizado)")
    repetidos = sorted(grupos.items(), key=lambda x: -len(x[1]))[:3]
    for _, itens in repetidos:
        if len(itens) > 1:
            print(f"      {len(itens):>4}x  {itens[0]['texto'][:52]!r}")

    _estimar_custo(frag, len(reps))

    # --- Amostras ---------------------------------------------------------
    print(f"\n  AMOSTRA DE TEXTOS EXTRAIDOS ({amostras} primeiros)")
    for f in frag[:amostras]:
        print(f"    [{f['elemento']:<16}] {f['texto'][:64]!r}")

    # --- Avisos -----------------------------------------------------------
    avisos = []
    for ext, desc in SUSPEITAS.items():
        if ext in inv and inv[ext][1] > 10_000:
            avisos.append(f"{inv[ext][0]} arquivo(s) {ext} ({_mb(inv[ext][1])}) nao lidos — {desc}")
    # `startswith("lido")` cobre tambem "lido (arquivo de conteudo)".
    ignorados = [i for i in _analisar_texto(pasta) if not i["motivo"].startswith("lido")]
    if ignorados:
        avisos.append(
            f"{len(ignorados)} arquivo(s) .js ignorados: "
            + ", ".join(i["arquivo"] for i in ignorados[:3])
        )
    if len(frag) < 30:
        avisos.append("pouquissimos fragmentos — provavel conteudo em local nao lido")
    if avisos:
        print("\n  AVISOS")
        for a in avisos:
            print(f"    ! {a}")

    shutil.rmtree(pasta, ignore_errors=True)


def main() -> None:
    p = argparse.ArgumentParser(description="Radiografia de pacotes SCORM (sem custo de IA).")
    p.add_argument("pacotes", nargs="+", help="Caminhos .zip (aceita curinga *)")
    p.add_argument("--amostras", type=int, default=12, help="Quantos textos exibir")
    args = p.parse_args()

    caminhos: list[str] = []
    for padrao in args.pacotes:
        achados = glob.glob(padrao)
        caminhos.extend(achados or [padrao])

    for c in caminhos:
        perfilar(c, args.amostras)
    print()


if __name__ == "__main__":
    sys.exit(main())
