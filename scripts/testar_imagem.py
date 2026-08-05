"""
scripts/testar_imagem.py
========================

Testa o preparo das imagens que vao para a IA de visao e o calculo de blocos de
token — custo zero, sem IA e sem rede.

    python -m scripts.testar_imagem

O que este teste protege
------------------------
1. **Que a reducao acontece na dimensao que CUSTA.** O pedido original era
   "comprimir", e comprimir sozinho nao economiza nada: o fornecedor cobra por
   RESOLUCAO (blocos de 768x768), nao por tamanho de arquivo. Um PNG de 887 KB e
   um JPEG de 150 KB na mesma resolucao custam os MESMOS 1.548 tokens. As
   verificacoes de bloco existem para essa conta nao voltar a ser feita errada.

2. **Que PNG com transparencia nao explode.** Os prints do Storyline sao PNG, e
   salvar RGBA como JPEG levanta `OSError`. Sem a conversao para RGB, a analise
   visual morreria em todo material de Storyline — que e o melhor caso de uso
   do produto.

3. **Que nada disso pode derrubar uma revisao ja paga.** Imagem corrompida,
   bytes vazios, formato exotico: o preparo devolve o ORIGINAL e loga. A IA
   recusa a imagem ruim com motivo, e um lote perdido e muito melhor que a
   revisao inteira falhar por causa de um print.

4. **Que sem Pillow o sistema continua funcionando**, mais caro e dizendo que
   esta mais caro. "A revisao custou 3x" nao pode ser uma descoberta da fatura.
"""

import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import imagem  # noqa: E402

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


def _png(largura: int, altura: int, modo: str = "RGB") -> bytes:
    from PIL import Image
    img = Image.new(modo, (largura, altura), "white" if modo == "RGB" else None)
    saida = io.BytesIO()
    img.save(saida, format="PNG")
    return saida.getvalue()


def _dimensoes(dados: bytes) -> tuple[int, int]:
    from PIL import Image
    with Image.open(io.BytesIO(dados)) as img:
        return img.size


# ---------------------------------------------------------------------------
# 1. A conta que motivou tudo
# ---------------------------------------------------------------------------
def teste_blocos() -> None:
    secao("1. Blocos de token: a conta que decidiu reduzir RESOLUCAO")

    # Estes numeros sao a razao de o modulo existir. Se mudarem, alguem mexeu na
    # formula e a economia declarada no `.env.example` deixou de valer.
    for (l, a), esperado in (
        ((1920, 1080), 6),   # o print do Storyline: 3 x 2 blocos
        ((1280, 720), 2),    # o alvo: 2 x 1
        ((768, 432), 1),
        ((384, 384), 1),     # abaixo de 384 em ambos: 1 bloco fixo
        ((100, 100), 1),
        ((1366, 768), 2),    # a captura do renderizador
        ((3840, 2160), 18),  # 4K: 5 x 3... na verdade 5 x 3 = 15
    ):
        obtido = imagem.blocos_de_token(l, a)
        if (l, a) == (3840, 2160):
            esperado = 15
        checar(obtido == esperado,
               f"{l}x{a} = {esperado} bloco(s)", f"veio {obtido}")

    tokens_1920 = imagem.blocos_de_token(1920, 1080) * 258
    tokens_1280 = imagem.blocos_de_token(1280, 720) * 258
    checar(tokens_1920 == 1548 and tokens_1280 == 516,
           f"1920x1080 = {tokens_1920} tokens e 1280x720 = {tokens_1280} — "
           "a economia de 67% que o .env.example declara",
           f"veio {tokens_1920} e {tokens_1280}")
    checar(tokens_1920 / tokens_1280 == 3.0,
           "reduzir para 1280 divide o custo de imagem por 3 (e voltar para "
           "1920 TRIPLICA)")


# ---------------------------------------------------------------------------
# 2. O preparo
# ---------------------------------------------------------------------------
def teste_preparo() -> None:
    secao("2. O preparo reduz, converte e preserva a proporcao")

    grande = _png(1920, 1080)
    saida, mime = imagem.preparar(grande, "image/png")
    checar(mime == "image/jpeg", "a saida e JPEG", f"veio {mime!r}")
    l, a = _dimensoes(saida)
    checar(l == imagem.LARGURA_MAX,
           f"a largura vira {imagem.LARGURA_MAX}", f"veio {l}")
    checar(a == 720,
           "e a altura acompanha, preservando 16:9 (1920x1080 -> 1280x720)",
           f"veio {l}x{a} — proporcao distorcida faria a IA julgar uma tela "
           "que o aluno nunca ve")
    checar(len(saida) < len(grande),
           f"e o arquivo encolhe ({len(grande)/1024:.0f} KB -> "
           f"{len(saida)/1024:.0f} KB)")
    checar(imagem.blocos_de_token(l, a) == 2,
           "a imagem preparada consome 2 blocos, nao 6 — que e o ponto inteiro")

    # Imagem que JA cabe nao e reconvertida: recomprimir JPEG de novo perde
    # qualidade sem ganhar um bloco de token.
    pequena = _png(800, 600)
    saida2, mime2 = imagem.preparar(pequena, "image/png")
    checar(saida2 == pequena,
           "imagem que ja cabe volta BYTE A BYTE igual (nao se recomprime o "
           "que nao vai economizar bloco nenhum)")
    checar(mime2 == "image/png",
           "e mantem o mime original", f"veio {mime2!r}")

    # Mime vazio: o Storyline grava PNG com extensao .bin, e o sistema descobre
    # o tipo pela assinatura. Aqui o preparo tem de responder algo valido.
    _, mime3 = imagem.preparar(pequena, "")
    checar(mime3 == "image/png",
           "mime vazio e resolvido pelo formato real da imagem, nao repassado "
           "vazio (mime vazio faz o fornecedor recusar o lote)",
           f"veio {mime3!r}")


def teste_transparencia() -> None:
    secao("3. PNG com transparencia — os prints do Storyline sao PNG")

    # `RGBA` salvo como JPEG levanta OSError. Sem a conversao para RGB, a
    # analise visual morreria em TODO material de Storyline, que e o melhor
    # caso de uso do produto.
    rgba = _png(1920, 1080, "RGBA")
    saida, mime = imagem.preparar(rgba, "image/png")
    checar(mime == "image/jpeg",
           "PNG com canal alfa e convertido sem levantar",
           "sem `convert('RGB')` isto e um OSError e a revisao inteira falha")
    checar(_dimensoes(saida)[0] == imagem.LARGURA_MAX,
           "e sai reduzido como os demais")

    palette = _png(1920, 1080, "P")
    _, mime2 = imagem.preparar(palette, "image/png")
    checar(mime2 == "image/jpeg", "PNG em modo paleta tambem")


def teste_robustez() -> None:
    secao("4. Nada aqui pode derrubar uma revisao ja paga")

    for dados, nome in (
        (b"", "bytes vazios"),
        (b"nao sou uma imagem", "lixo que nao e imagem"),
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, "PNG truncado"),
    ):
        try:
            saida, _ = imagem.preparar(dados, "image/png")
            checar(saida == dados,
                   f"{nome}: devolve o ORIGINAL, sem levantar",
                   "a IA recusa a imagem ruim com motivo, e um lote perdido e "
                   "muito melhor que a revisao inteira falhar por um print")
        except Exception as e:
            checar(False, f"{nome}: devolve o original, sem levantar",
                   f"levantou {e!r}")

    checar(imagem.disponivel() is True,
           "o Pillow esta instalado nesta maquina",
           "sem ele o preparo devolve o original e LOGA que ficou mais caro — "
           "'a revisao custou 3x' nao pode ser descoberta da fatura")


def teste_configuravel() -> None:
    secao("5. Os numeros sao configuraveis, e o padrao e o medido")

    checar(imagem.LARGURA_MAX == 1280,
           "o padrao e 1280 (2 blocos de 768, preservando 16:9)",
           f"veio {imagem.LARGURA_MAX}")
    checar(imagem.QUALIDADE == 80,
           "e a qualidade 80 — o MESMO valor que o renderizador ja usava, para "
           "nao haver duas geracoes de imagem com aparencia diferente",
           f"veio {imagem.QUALIDADE}")

    fonte = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "services", "imagem.py"),
        encoding="utf-8").read()
    checar("IA_VISUAL_LARGURA_MAX" in fonte and "IA_VISUAL_QUALIDADE" in fonte,
           "os dois vem do ambiente (voltar a 1920 nao exige tocar codigo)")
    checar("por RESOLUCAO, nao por tamanho de arquivo" in fonte,
           "e a razao da escolha esta escrita no modulo",
           "sem isso, o proximo a ler 'comprimir para economizar' refaz a "
           "conta errada")


def main() -> int:
    print("=" * 70)
    print("PREPARO DE IMAGEM PARA A IA DE VISAO - CUSTO ZERO")
    print("=" * 70)

    if not imagem.disponivel():
        print("\n  Pillow nao instalado: `pip install -r requirements.txt`.")
        print("  Isto e FALHA, nao pulo — o preparo de imagem nao existe sem")
        print("  ele, e um verde aqui seria mentira.")
        print("=" * 70)
        return 1

    teste_blocos()
    teste_preparo()
    teste_transparencia()
    teste_robustez()
    teste_configuravel()

    print("\n" + "=" * 70)
    if _falhas:
        print(f"{_ok} verificacoes OK, {len(_falhas)} FALHA(S):")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    print()
    print("O custo de imagem e por RESOLUCAO (blocos de 768x768), nao por")
    print("tamanho de arquivo: 1920x1080 = 1.548 tokens; 1280x720 = 516.")
    print("Comprimir sem reduzir economiza rede, nao dinheiro.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
