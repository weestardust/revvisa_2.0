"""
app/services/disco.py
=====================

"Cabe?" — a pergunta que o upload nunca fez.

Medido em 2026-08-26: `shutil.disk_usage` nao aparecia em lugar nenhum de
`app/`. Com o disco cheio, o upload falhava DENTRO do streaming, o `except`
largo do `_salvar_zip_em_streaming` apagava o arquivo parcial e a rota
respondia **500 "Falha ao armazenar o arquivo. Tente novamente."** — o pior
conselho possivel, porque tentar de novo grava de novo e enche mais. E o 500
diz "defeito nosso" quando a verdade e "a maquina esta sem espaco", que e
outra conversa e outra acao.

Este modulo e o irmao do `custos.garantir_dentro_do_teto`: mesma posicao no
fluxo (ANTES de gravar o arquivo), mesma forma (recusa limpa, com mensagem que
diz o que aconteceu e o que fazer), motivo diferente. O teto de custo protege a
fatura; este protege a maquina.

**O que ele NAO e: uma garantia.** Entre a checagem e o ultimo byte do
streaming existe uma janela — outro upload concorrente, o worker extraindo um
pacote, o Postgres crescendo. Por isso a defesa tem DUAS camadas, e a segunda
vive no `upload.py`: `ENOSPC` durante a gravacao deixou de virar 500 generico.
Verificacao preventiva reduz a chance; traducao do erro real cobre o resto.
Prometer garantia com uma checagem so seria a mesma familia de "ausencia de
achado = aprovacao" que este projeto ja pagou caro para aprender.

O FATOR de expansao saiu de MEDICAO, nao de estimativa (2026-08-26): os seis
maiores materiais em disco expandem **1,03x** ao serem extraidos — curso e
imagem e video, que ja chegam comprimidos, entao o zip nao tem o que comprimir.
Como o pacote vive em disco junto com a pasta extraida, o pico e ~2,03x o
tamanho do envio; o padrao de 2,5 cobre isso mais a pasta `aplicar_*` e as
capturas. O teto anti-zip-bomb (`MAX_EXTRACTED_BYTES`, 5 GB) continua sendo
outra coisa: ele protege contra arquivo malicioso, nao dimensiona o disco.
"""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass

logger = logging.getLogger(__name__)


# Quanto o material ocupa, no pico, em relacao ao tamanho enviado. Medido em
# 1,03x de expansao (zip -> extraido); 2,5 = envio + extraido + folga.
FATOR_EXTRACAO: float = float(os.getenv("DISCO_FATOR_EXTRACAO", "2.5"))

# Espaco que NUNCA deve ser consumido por upload: e o que o banco, os logs e o
# proprio sistema operacional precisam para continuar funcionando. Disco cheio
# nao degrada só o upload — degrada o Postgres, e ai o estrago e outro.
RESERVA_BYTES: int = int(os.getenv("DISCO_RESERVA_BYTES", str(2 * 1024**3)))


@dataclass(frozen=True)
class Espaco:
    """O que se sabe sobre o disco no momento da pergunta."""

    livre_bytes: int | None       # None = nao foi possivel medir
    necessario_bytes: int
    suficiente: bool

    @property
    def livre_gb(self) -> float:
        return (self.livre_bytes or 0) / 1024 ** 3

    @property
    def necessario_gb(self) -> float:
        return self.necessario_bytes / 1024 ** 3


def _diretorio_existente(caminho: str) -> str | None:
    """
    Sobe na arvore ate achar um diretorio que exista.

    `shutil.disk_usage` falha em caminho inexistente, e o diretorio de uploads
    e criado so na hora de gravar. Perguntar sobre o PAI responde a mesma
    pergunta — é a mesma particao.
    """
    atual = os.path.abspath(caminho)
    while atual and not os.path.isdir(atual):
        pai = os.path.dirname(atual)
        if pai == atual:          # chegou na raiz e nem ela existe
            return None
        atual = pai
    return atual or None


def espaco_livre_bytes(caminho: str) -> int | None:
    """
    Bytes livres na particao de `caminho`, ou None quando nao da para saber.

    None NAO significa zero, e essa distincao decide o comportamento: sistema
    de arquivos que nao responde (montagem exotica, permissao) nao pode
    derrubar o upload de quem esta trabalhando. Sem resposta, o sistema segue
    e a segunda camada (ENOSPC na gravacao) continua valendo.
    """
    alvo = _diretorio_existente(caminho)
    if alvo is None:
        return None
    try:
        return shutil.disk_usage(alvo).free
    except OSError as e:          # pragma: no cover - depende do SO
        logger.warning("Nao foi possivel medir o disco de %s: %s", alvo, e)
        return None


def avaliar(diretorio: str, tamanho_estimado_bytes: int) -> Espaco:
    """Diz se cabe um envio de `tamanho_estimado_bytes` em `diretorio`."""
    necessario = int(tamanho_estimado_bytes * FATOR_EXTRACAO) + RESERVA_BYTES
    livre = espaco_livre_bytes(diretorio)
    # Sem medicao, nao se recusa nada: ver a docstring de `espaco_livre_bytes`.
    suficiente = True if livre is None else livre >= necessario
    return Espaco(livre_bytes=livre, necessario_bytes=necessario,
                  suficiente=suficiente)


def garantir_espaco(
    diretorio: str,
    tamanho_estimado_bytes: int,
    usuario=None,
) -> Espaco:
    """
    Recusa o upload quando o disco nao comporta o material.

    Chamada no mesmo ponto e com o mesmo padrao do teto de custo (P0.12):
    **antes de gravar**, com status proprio e mensagem que diz o que fazer.

    O status e **507 Insufficient Storage**, nao 500: o 500 afirma defeito
    nosso e manda tentar de novo; o 507 diz a verdade — o servidor nao tem
    espaco agora — e nao convida a repetir a operacao que encheu o disco.

    Raises:
        HTTPException 507: nao ha espaco para receber este envio com seguranca.
    """
    from fastapi import HTTPException, status

    espaco = avaliar(diretorio, tamanho_estimado_bytes)
    if espaco.suficiente:
        return espaco

    logger.error(
        "Upload recusado por falta de espaco: %.2f GB livres, %.2f GB "
        "necessarios (%s).",
        espaco.livre_gb, espaco.necessario_gb,
        getattr(usuario, "email", "sem usuario"),
    )
    raise HTTPException(
        status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
        detail=(
            "O servidor esta sem espaco em disco para receber este arquivo "
            f"({espaco.livre_gb:.1f} GB livres; sao necessarios "
            f"{espaco.necessario_gb:.1f} GB). Isto NAO e problema do seu "
            "arquivo e reenviar nao resolve — avise quem administra o "
            "sistema."
        ),
    )
