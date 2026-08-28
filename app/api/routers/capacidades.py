"""
api/routers/capacidades.py
==========================

O que esta instalação SABE fazer — dito pelo servidor, para a tela não supor.

Por que existe
--------------
Nasceu de dois bloqueadores do release de 31/08 que são, no fundo, o mesmo
defeito: **a tela oferecia coisas que o servidor não ia fazer**.

- **P0.4** — a entrada por endereço web passou a nascer desligada fora de
  desenvolvimento. Sem uma resposta do servidor, a tela continuaria mostrando
  o campo e o usuário só descobriria no 403, depois de colar a URL.
- **P0.3** — PPTX não tem análise visual nesta versão. A caixa "Telas" existe,
  pode ser marcada, e não produz nada. Hoje o usuário só descobre isso no
  quadro de cobertura, **depois** da revisão.

A alternativa seria a tela carregar essas duas listas em JavaScript. Este
projeto já pagou por isso: o `testar_visual` existe em parte para comparar as
abas da tela com `_EXTENSOES_ACEITAS`, porque duas listas divergem em silêncio.
Aqui a fonte é uma só, e é o servidor.

O que este endpoint NÃO é
-------------------------
Não é o quadro de cobertura. A cobertura responde *"o que foi olhado NESTA
revisão"*, depois do fato, a partir do que ficou gravado. Este endpoint
responde *"o que esta instalação faz"*, antes de a pessoa enviar o arquivo. As
duas perguntas se parecem e as respostas erram por motivos diferentes: a
cobertura erra por afirmar execução que não houve; esta erra por prometer
capacidade que não existe.
"""

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies import get_current_active_user
from app.db.models import Usuario
from app.services import baixador, visual

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Capacidades"])


class AnaliseVisualOut(BaseModel):
    """O que esta versão faz — e não faz — com a aparência do material."""

    # Extensões em que a análise de telas NUNCA roda nesta versão.
    extensoes_sem_suporte: list[str]
    # Extensões em que ela roda apenas sob condição, com a condição escrita.
    condicionais: dict[str, str]
    # O aviso que a tela deve mostrar, por extensão. Vem do servidor para não
    # haver duas redações da mesma limitação.
    avisos: dict[str, str]


class CapacidadesOut(BaseModel):
    """As capacidades desta instalação, para a tela ser honesta."""

    entrada_por_url: bool
    entrada_por_url_motivo: str
    analise_visual: AnaliseVisualOut


@router.get(
    "/capacidades",
    response_model=CapacidadesOut,
    summary="O que esta instalação faz — para a tela não prometer o que não há",
)
def capacidades(
    usuario: Usuario = Depends(get_current_active_user),
) -> CapacidadesOut:
    """
    Devolve as capacidades desta instalação.

    Autenticado, e não público: as respostas dizem como o servidor está
    configurado (entrada por endereço ligada ou não), e isso é informação de
    dentro de casa. Não há segredo aqui — só não há razão para publicá-la.
    """
    ativa, motivo = baixador.entrada_por_url_ativa()
    return CapacidadesOut(
        entrada_por_url=ativa,
        entrada_por_url_motivo=motivo,
        analise_visual=AnaliseVisualOut(
            extensoes_sem_suporte=list(visual.EXTENSOES_SEM_ANALISE_VISUAL),
            condicionais=dict(visual.EXTENSOES_VISUAL_CONDICIONAL),
            avisos=dict(visual.AVISOS_SEM_ANALISE_VISUAL),
        ),
    )
