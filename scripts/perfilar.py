"""
scripts/perfilar.py
===================

Radiografia de um pacote SCORM — SEM chamar a IA, portanto sem custo.

    python -m scripts.perfilar caminho\\do\\pacote.zip
    python -m scripts.perfilar validacao\\scorms\\*.zip
    python -m scripts.perfilar pacote.zip --amostras 20
    python -m scripts.perfilar publicado-web.zip --sem-manifesto
    python -m scripts.perfilar C:\\pasta\\do\\curso\\publicado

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

Duas entradas fora do caminho normal, para diagnosticar pacote que o SISTEMA
ainda nao aceita (e assim saber se valeria a pena aceitar):

    --sem-manifesto  perfila um .zip sem `imsmanifest.xml` — e o caso da
                     publicacao "Web" das ferramentas de autoria (Storyline,
                     Rise), que nao e SCORM e por isso seria recusada no
                     upload. As travas de seguranca (anti zip-slip e
                     anti-bomba) continuam valendo; so a exigencia de
                     manifesto e suspensa.
    <pasta>          perfila uma pasta ja solta em disco, sem compactar.
"""

import argparse
import collections
import glob
import os
import shutil
import sys
import tempfile
import zipfile

from app.worker.tasks import (
    _MAX_LOTES_IA,
    _TAMANHO_LOTE_IA,
    MAX_EXTRACTED_BYTES,
    ErroProcessamento,
    _deduplicar,
    _detectar_formato,
    _e_arquivo_de_biblioteca,
    _e_arquivo_de_conteudo,
    _parece_minificado,
    _validar_caminhos,
    _validar_e_extrair_pacote,
    _varrer_e_extrair,
)

# Extensoes que o extrator LE hoje. `.json` entrou junto com `_extrair_de_json`
# (tasks.py) e faltava aqui — o perfil declarava "NAO LIDO" justamente o
# formato onde as ferramentas modernas guardam o texto, o que inverte a
# conclusao do diagnostico em pacote de Storyline/Rise.
LIDAS = {".html", ".htm", ".js", ".json"}

# Extensoes que costumam guardar texto de curso e que ainda NAO lemos.
# Se aparecerem com tamanho relevante, e sinal de conteudo perdido.
SUSPEITAS = {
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


def _seguro(texto: str) -> str:
    """
    Torna um trecho do pacote imprimivel no console em uso.

    O console do Windows costuma estar em cp1252, que nao tem emoji: um
    unico 🔒 num curso derrubava o perfil inteiro com UnicodeEncodeError,
    depois de ja ter feito todo o trabalho de extracao. O diagnostico nao
    pode morrer por causa de um caractere do CONTEUDO analisado.
    """
    enc = sys.stdout.encoding or "utf-8"
    return texto.encode(enc, errors="replace").decode(enc, errors="replace")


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
            elif ext == ".json" and _e_arquivo_de_biblioteca(rel):
                # Mesmo filtro que `_varrer_e_extrair` aplica ao .json:
                # package.json e afins sao configuracao de build.
                info["motivo"] = "ignorado: configuracao de build"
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


def _extrair_sem_manifesto(caminho_zip: str, pasta_destino: str) -> None:
    """
    Extrai um .zip SEM exigir manifesto, mantendo as travas de seguranca.

    Existe para diagnosticar pacote que o sistema hoje RECUSA no upload: a
    publicacao "Web" das ferramentas de autoria nao tem `imsmanifest.xml` e
    portanto nao e SCORM. Quanto texto sairia dela e o que decide se vale
    construir esse caminho de entrada — e nao se descobre isso sem extrair.

    As duas travas que importam continuam de pe, iguais as de
    `_validar_e_extrair_pacote`: nenhum membro escapa da pasta destino
    (zip-slip) e a soma dos bytes REAIS que saem do stream tem teto
    (anti-bomba, contado na descompactacao e nao pelo `file_size` declarado).
    O que cai e apenas a exigencia de manifesto.
    """
    if not zipfile.is_zipfile(caminho_zip):
        raise ErroProcessamento(
            "--sem-manifesto vale so para .zip (um TAR sem manifesto nao "
            "aparece na pratica)."
        )

    os.makedirs(pasta_destino, exist_ok=True)
    with zipfile.ZipFile(caminho_zip) as zf:
        _validar_caminhos(zf.namelist(), pasta_destino)
        total = 0
        for info in zf.infolist():
            destino = os.path.realpath(os.path.join(pasta_destino, info.filename))
            if info.is_dir():
                os.makedirs(destino, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            with zf.open(info) as origem, open(destino, "wb") as saida:
                while bloco := origem.read(1024 * 1024):
                    total += len(bloco)
                    if total > MAX_EXTRACTED_BYTES:
                        raise ErroProcessamento(
                            "Pacote excede o tamanho maximo descompactado permitido."
                        )
                    saida.write(bloco)


def _preparar(caminho: str, sem_manifesto: bool) -> tuple[str | None, bool, str]:
    """
    Deixa o conteudo pronto para analise em uma pasta.

    Returns:
        (pasta, e_temporaria, formato). `None` na pasta significa que nao ha
        o que analisar e o motivo ja foi impresso.

        `e_temporaria` decide se a pasta pode ser APAGADA no fim. Pasta
        informada pelo usuario nunca e removida: apagar o curso publicado
        dele por causa de um diagnostico seria um estrago silencioso.

        `formato` e o que `_validar_e_extrair_pacote` detectou ('zip', 'tar',
        'pptx' ou 'docx') e PRECISA chegar a `_varrer_e_extrair`: PPTX e DOCX
        usam varredura dedicada, e sem esse valor a varredura cai no dispatch
        por extensao (HTML/JS/JSON), que nao encontra `<a:t>`/`<w:t>` nenhum
        e devolve ZERO fragmentos para um arquivo cheio de texto.
    """
    # --- Entrada por pasta -------------------------------------------------
    if os.path.isdir(caminho):
        print("  entrada          : PASTA (nada a descompactar)")
        # Pasta solta nao passou por deteccao; o unico caso pratico e uma
        # arvore de curso HTML/JS ja extraida.
        return caminho, False, "zip"

    if not os.path.isfile(caminho):
        print("  ERRO: arquivo ou pasta nao encontrado.")
        return None, False, "zip"

    print(f"  tamanho no disco : {_mb(os.path.getsize(caminho))}")
    formato = _detectar_formato(caminho)
    print(f"  formato real     : {(formato or 'NAO RECONHECIDO').upper()}", end="")
    if formato == "tar" and caminho.lower().endswith(".zip"):
        print("   <- TAR nomeado .zip (aceito, mas convem corrigir na origem)")
    else:
        print()
    if formato is None:
        print("  Nao e ZIP nem TAR — o sistema recusaria este arquivo.")
        return None, False, "zip"

    pasta = os.path.join(tempfile.gettempdir(), "perfil_scorm")
    shutil.rmtree(pasta, ignore_errors=True)

    try:
        if sem_manifesto:
            _extrair_sem_manifesto(caminho, pasta)
            print("  validacao        : IGNORADA (--sem-manifesto)")
            print("                     ATENCAO: sem `imsmanifest.xml` o sistema")
            print("                     RECUSARIA este pacote no upload de hoje.")
        else:
            # O subformato so e conhecido AQUI (pptx/docx sao .zip por dentro).
            formato = _validar_e_extrair_pacote(caminho, pasta)
            print(f"  subformato       : {formato.upper()}")
    except ErroProcessamento as e:
        print(f"  REPROVADO na validacao: {e}")
        if "Manifesto ausente" in str(e):
            print("    Dica: se este for um pacote publicado como 'Web' (e nao")
            print("    como SCORM), repita com --sem-manifesto para medir")
            print("    quanto texto sairia dele.")
        shutil.rmtree(pasta, ignore_errors=True)
        return None, False, "zip"

    return pasta, True, formato


def perfilar(caminho: str, amostras: int, sem_manifesto: bool = False) -> None:
    print("\n" + "=" * 72)
    print(f"PACOTE: {os.path.basename(os.path.normpath(caminho))}")
    print("=" * 72)

    pasta, temporaria, formato = _preparar(caminho, sem_manifesto)
    if pasta is None:
        return
    try:
        _perfilar_pasta(pasta, amostras, formato)
    finally:
        if temporaria:
            shutil.rmtree(pasta, ignore_errors=True)


def _perfilar_pasta(pasta: str, amostras: int, formato: str = "zip") -> None:
    """Analisa a arvore ja extraida. Nao remove nada — quem chamou decide."""
    # PPTX/DOCX guardam o texto em XML especifico, nao na arvore de HTML/JS —
    # entao o que conta como "arquivo de texto" muda com o formato. Sem isto,
    # o inventario de um DOCX marca `.xml` como "NAO LIDO" bem no arquivo de
    # onde o texto sai.
    ooxml = formato in ("pptx", "docx")
    lidas = {".xml"} if ooxml else LIDAS

    # --- Inventario -------------------------------------------------------
    print("\n  INVENTARIO (por extensao, maiores primeiro)")
    inv = _inventario(pasta)
    for ext, (qtd, tam) in list(inv.items())[:12]:
        marca = " <- LIDO" if ext in lidas else ""
        if not ooxml and ext in SUSPEITAS and tam > 10_000:
            marca = f" <- NAO LIDO: {SUSPEITAS[ext]}"
        print(f"    {qtd:>4} arq  {_mb(tam):>10}  {ext}{marca}")

    # --- Arquivos de texto ------------------------------------------------
    # `_analisar_texto` fala de HTML/JS/JSON; num OOXML nao ha o que dizer
    # (o texto sai sempre do mesmo XML), e a lista sairia vazia e confusa.
    if not ooxml:
        print("\n  ARQUIVOS DE TEXTO")
        for info in _analisar_texto(pasta)[:12]:
            print(f"    {info['tamanho']:>9,} B  {info['arquivo']:<38} {info['motivo']}")

    # --- Fragmentos -------------------------------------------------------
    frag = _varrer_e_extrair(pasta, formato)
    print(f"\n  FRAGMENTOS EXTRAIDOS: {len(frag)}")
    if not frag:
        print("    NENHUM texto extraido — este pacote guarda o conteudo em")
        print("    lugar que o extrator ainda nao le. Precisa de calibracao.")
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
            print(f"      {len(itens):>4}x  {_seguro(repr(itens[0]['texto'][:52]))}")

    _estimar_custo(frag, len(reps))

    # --- Amostras ---------------------------------------------------------
    print(f"\n  AMOSTRA DE TEXTOS EXTRAIDOS ({amostras} primeiros)")
    for f in frag[:amostras]:
        print(f"    [{_seguro(f['elemento'][:16]):<16}] {_seguro(repr(f['texto'][:64]))}")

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


def main() -> None:
    p = argparse.ArgumentParser(description="Radiografia de pacotes SCORM (sem custo de IA).")
    p.add_argument("pacotes", nargs="+", help="Caminhos .zip ou pastas (aceita curinga *)")
    p.add_argument("--amostras", type=int, default=12, help="Quantos textos exibir")
    p.add_argument(
        "--sem-manifesto",
        action="store_true",
        help=(
            "Perfila .zip sem imsmanifest.xml (publicacao 'Web' de ferramenta "
            "de autoria). O sistema RECUSARIA esse pacote no upload — serve "
            "para medir quanto texto sairia dele."
        ),
    )
    args = p.parse_args()

    caminhos: list[str] = []
    for padrao in args.pacotes:
        achados = glob.glob(padrao)
        caminhos.extend(achados or [padrao])

    for c in caminhos:
        perfilar(c, args.amostras, args.sem_manifesto)
    print()


if __name__ == "__main__":
    sys.exit(main())
