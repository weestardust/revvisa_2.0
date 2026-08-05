"""
core/armazenamento.py
=====================

Onde os arquivos deste sistema moram, e como uma captura guardada e nomeada.

Existe para a API e o worker concordarem sem se importarem. O worker grava as
capturas em disco; a rota `/revisoes/{id}/captura` as le. Se cada um lesse o
ambiente por conta propria, um padrao diferente no `os.getenv` faria a rota
procurar num lugar e o worker gravar em outro — sem erro em lugar nenhum, e com
a tela mostrando "captura removida pela limpeza" para uma imagem que esta em
disco. Um modulo, um padrao, dois leitores.

Nao importa Celery nem SQLAlchemy de proposito: e lido pela API, que nao deve
carregar o worker so para saber o nome de uma pasta.
"""

import os
import tempfile

# Pasta dos uploads, extracoes e capturas. O padrao cai na pasta temporaria do
# SISTEMA, e isso e o achado OPS-7: o Windows a limpa quando quer, sem relacao
# com a retencao de 30 dias que o produto promete — 41 de 41 revisoes perderam
# o material original assim. Em producao aponte para pasta propria (ver
# `.env.example`).
SCORM_TEMP_DIR: str = os.getenv(
    "SCORM_TEMP_DIR", os.path.join(tempfile.gettempdir(), "scorms")
)

# Prefixo de `captura_ref` para print GUARDADO POR NOS em disco, o que distingue
# das refs que apontam para um membro do container do cliente (o export de
# traducao do Storyline ja traz um print por tela; ali a imagem continua viva no
# arquivo enviado e nao ha o que copiar).
#
# A rota le o prefixo para saber onde procurar. A trava contra travessia de
# caminho NAO e esse prefixo: e a exigencia de que a referencia esteja gravada
# em `captura_ref` de um apontamento daquela revisao.
PREFIXO_CAPTURA_SALVA = "render:"
