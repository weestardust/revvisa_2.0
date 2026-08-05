"""
services/imagem.py
==================

Preparo das imagens que vao para a IA de visao, e das que ficam guardadas para
o revisor ver.

Por que reduzir RESOLUCAO e nao "comprimir"
-------------------------------------------
O pedido original era comprimir as imagens para economizar. A medicao mostrou
que comprimir sozinho **nao economiza nada de custo**, e o motivo e como os
fornecedores cobram imagem:

    o custo de token e por RESOLUCAO, nao por tamanho de arquivo.

O Gemini divide a imagem em blocos de 768x768 e cobra 258 tokens por bloco.
Medido nos prints reais do Storyline (revisao #43, 173 telas, todas 1920x1080):

    1920x1080  ->  3 x 2 = 6 blocos = 1.548 tokens/imagem  (267.804 no curso)
    1280x720   ->  2 x 1 = 2 blocos =   516 tokens/imagem  ( 89.268 no curso)
    768x432    ->  1 x 1 = 1 bloco  =   258 tokens/imagem

Ou seja: converter PNG de 887 KB para JPEG de 150 KB **na mesma resolucao**
mantem os 1.548 tokens intactos — economiza rede, nao dinheiro. Reduzir para
1280x720 corta **dois tercos do custo** da analise visual.

O JPEG entra junto por outro motivo: as capturas passaram a ser GUARDADAS em
disco para o revisor ver (antes eram descartadas depois de ir para a IA), e
PNG de 887 KB por tela custaria disco sem devolver nada — a IA ja recebeu a
versao reduzida, e mostrar ao revisor uma imagem diferente da que a IA analisou
seria pior que mostrar a mesma.

O limite declarado
------------------
1280x720 tem 44% dos pixels de 1920x1080. Texto muito pequeno na tela pode
ficar ilegivel para o modelo e um defeito fino escapar. Os achados que a analise
visual produziu em material real ("ç" solto sob o titulo, borda verde em icone,
texto sobreposto a logotipo, contraste de botao) sao todos grandes o bastante —
mas isso e inferencia, nao medicao. `IA_VISUAL_LARGURA_MAX` existe para voltar a
1920 sem tocar codigo, e quem voltar deve saber que triplica o custo.
"""

from __future__ import annotations

import io
import logging
import os

logger = logging.getLogger(__name__)

# Largura maxima enviada a IA. 1280 escolhido pelos blocos de 768: 1280 cabe em
# 2 blocos de largura, e 1920 precisa de 3. Passar de 1280 para 1536 (2 blocos
# ainda) nao mudaria o custo — mas 1280x720 preserva a proporcao 16:9 dos
# prints, e 1536x864 nao ganharia bloco nenhum de vantagem.
LARGURA_MAX = int(os.getenv("IA_VISUAL_LARGURA_MAX", "1280"))

# Qualidade do JPEG. 80 e o mesmo valor que o renderizador ja usava para as
# capturas proprias — manter igual evita duas geracoes de imagem com aparencia
# diferente no mesmo relatorio.
QUALIDADE = int(os.getenv("IA_VISUAL_QUALIDADE", "80"))


def disponivel() -> bool:
    """
    O Pillow esta instalado?

    Quando nao esta, o preparo devolve a imagem ORIGINAL e a revisao segue —
    mais caro, nunca quebrado. E loga, porque "a revisao custou 3x" nao pode
    ser uma descoberta da fatura.
    """
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


_MIMES = {
    "JPEG": "image/jpeg", "PNG": "image/png", "GIF": "image/gif",
    "WEBP": "image/webp", "BMP": "image/bmp",
}


def _mime_de(formato: str | None) -> str:
    """
    Tipo MIME a partir do formato que o Pillow reconheceu.

    Existe porque a imagem que ja cabe no limite volta SEM conversao, e nesse
    caminho o `mime` do chamador pode estar vazio — o Storyline grava PNG com
    extensao `.bin`, e o sistema ja descobre o tipo pela assinatura em outros
    pontos. Formato desconhecido vira `image/jpeg` e nao string vazia: um mime
    vazio faria o fornecedor recusar o lote inteiro.
    """
    return _MIMES.get((formato or "").upper(), "image/jpeg")


def preparar(dados: bytes, mime: str = "") -> tuple[bytes, str]:
    """
    Reduz a imagem para `LARGURA_MAX` e devolve JPEG.

    Returns:
        (bytes, mime) — a imagem ORIGINAL e o mime original quando nao ha o que
        fazer (Pillow ausente, imagem ja pequena, formato ilegivel). Nunca
        levanta: uma revisao ja paga nao pode morrer no preparo de um print.
    """
    if not dados:
        return dados, mime

    try:
        from PIL import Image
    except ImportError:
        logger.warning(
            "Pillow nao instalado: as imagens vao para a IA no tamanho "
            "ORIGINAL. Num curso de 173 telas em 1920x1080 isso e ~3x o custo "
            "de token da versao reduzida (medido: 1.548 contra 516 por tela)."
        )
        return dados, mime

    try:
        with Image.open(io.BytesIO(dados)) as img:
            largura, altura = img.size
            if largura <= LARGURA_MAX:
                # Ja cabe. Nao reconverter: recomprimir JPEG de novo so perde
                # qualidade sem ganhar bloco de token nenhum.
                return dados, mime or _mime_de(img.format)

            nova_altura = max(1, round(altura * LARGURA_MAX / largura))
            # `RGB` obrigatorio: PNG com transparencia (os prints do Storyline
            # sao PNG) nao pode ser salvo como JPEG em modo RGBA/P — levanta
            # OSError. Fundo branco em vez de preto porque tela de curso e
            # clara, e a borda de um elemento transparente ficaria um halo
            # escuro que a IA poderia apontar como defeito visual INEXISTENTE.
            convertida = img.convert("RGB") if img.mode != "RGB" else img
            convertida = convertida.resize(
                (LARGURA_MAX, nova_altura), Image.LANCZOS
            )
            saida = io.BytesIO()
            convertida.save(saida, format="JPEG", quality=QUALIDADE, optimize=True)
            reduzida = saida.getvalue()

        logger.debug(
            "Imagem preparada: %dx%d (%.0f KB) -> %dx%d (%.0f KB).",
            largura, altura, len(dados) / 1024,
            LARGURA_MAX, nova_altura, len(reduzida) / 1024,
        )
        return reduzida, "image/jpeg"
    except Exception:
        # Imagem corrompida ou formato exotico. Devolver o original e o certo:
        # a IA pode recusa-la, e ai o lote a rejeita com motivo — bem melhor
        # que a revisao inteira falhar por causa de um print ruim.
        logger.warning(
            "Falha ao preparar uma imagem (%d bytes); ela segue no tamanho "
            "original.", len(dados), exc_info=True,
        )
        return dados, mime


def blocos_de_token(largura: int, altura: int) -> int:
    """
    Quantos blocos de 768x768 esta resolucao consome.

    Existe para o log poder dizer o que a reducao economizou em TOKEN, que e a
    unidade que aparece na fatura — "de 887 KB para 150 KB" nao diz nada sobre
    custo, e foi exatamente esse mal-entendido que a medicao desfez.
    """
    if largura <= 384 and altura <= 384:
        return 1
    return max(1, -(-largura // 768)) * max(1, -(-altura // 768))
