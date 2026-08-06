"""
Qual IA atende cada tipo de tarefa (CFG-1).

Por que este modulo existe
--------------------------
Ate 2026-08-06, provedor e modelo eram decisao de ARQUIVO: seis variaveis no
`.env` (`IA_TEXTO_*`, `IA_VISUAL_*`, `IA_GUIA_*`). Trocar exigia editar o
arquivo na maquina do servidor e reiniciar o worker — e, como sao duas linhas
que precisam andar juntas, trocar so uma mandou nome de modelo do Google para a
API da Anthropic e custou a revisao #47 inteira (v3.1).

Agora a escolha mora no banco, editavel na tela de Cadastro pelo AdminGlobal.

Precedencia: BANCO -> `.env` -> padrao do provedor
-------------------------------------------------
Linha ausente, ou linha com `provedor` nulo, significa **"nao configurado"** e
cai inteiramente para o `.env` — nunca "vazio deliberado". E o que garante que
quem nao abrir a tela continue exatamente onde estava, e e a mesma regra do
`escopo_json` (2026-08-02) e da coluna `erro` (2026-08-01).

A REGRA QUE IMPEDE DE REPETIR A #47: quando o banco define o provedor, o modelo
vem do banco ou do PADRAO DAQUELE PROVEDOR — **jamais do `.env`**. Herdar
`IA_TEXTO_MODELO` sob um provedor escolhido na tela reconstruiria o cruzamento
exato que originou o defeito: provedor de um lado, modelo do outro. Por isso a
linha vale por inteiro ou nao vale.

Por que nao ha nivel por cliente/projeto
----------------------------------------
Decisao do responsavel (2026-08-06), e nao limitacao: o gabarito (P2.7) mede
qualidade comparando revisoes entre si, e um modelo por projeto transformaria
cada revisao numa configuracao diferente. `revisoes_scorm.ia_provedor` e
`ia_modelo` continuam congelando o que valeu em cada uma, entao a troca segue
rastreavel depois do fato.

Este modulo NAO valida o cruzamento provedor x modelo — quem faz isso e
`ia.criar_provedor` (MOD-1), no unico ponto por onde os tres caminhos passam.
Validar aqui tambem duplicaria a regra e as duas divergiriam com o tempo.
"""

from __future__ import annotations

import logging
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ConfiguracaoIA
from app.services import ia as svc_ia

logger = logging.getLogger(__name__)

TIPO_TEXTO = "texto"
TIPO_VISUAL = "visual"
TIPO_GUIA = "guia"

# Como cair para o `.env` em cada tipo. As funcoes vivem em `services/ia.py`
# desde o P7.1 e continuam sendo a fonte do fallback — este modulo acrescenta
# um degrau ACIMA delas, sem substituir nenhum.
_FALLBACK = {
    TIPO_TEXTO: (svc_ia.provedor_configurado, svc_ia.modelo_configurado),
    TIPO_VISUAL: (svc_ia.provedor_visual_configurado,
                  svc_ia.modelo_visual_configurado),
    TIPO_GUIA: (svc_ia.provedor_guia_configurado, svc_ia.modelo_guia_configurado),
}


# Variavel de ambiente que guarda a credencial de cada provedor. A chave NAO
# migra para o banco junto com a escolha do modelo, e isso e deliberado:
# segredo em tabela de aplicacao e pior que segredo em `.env` — passa a sair em
# backup de banco, em dump de suporte e em qualquer consulta de leitura. O que
# a tela faz e AVISAR que o provedor escolhido nao tem credencial, porque
# oferecer uma opcao que falha na hora da revisao seria pior que nao oferecer.
_VAR_CHAVE = {
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
}


def variavel_de_chave(provedor: str) -> str:
    """Nome da variavel de ambiente que guarda a credencial do provedor."""
    return _VAR_CHAVE.get(provedor.strip().lower(), "a chave de API")


def tem_credencial(provedor: str) -> bool:
    """Se ha chave de API configurada para o provedor."""
    var = _VAR_CHAVE.get(provedor.strip().lower())
    return bool(var and os.getenv(var, "").strip())


def _linha(db: Session, tipo: str) -> ConfiguracaoIA | None:
    return db.execute(
        select(ConfiguracaoIA).where(ConfiguracaoIA.tipo == tipo)
    ).scalar_one_or_none()


def resolver(tipo: str, db: Session | None = None) -> tuple[str, str]:
    """
    Devolve `(provedor, modelo)` para o tipo de tarefa.

    Args:
        tipo: um de `ConfiguracaoIA.TIPOS`.
        db: sessao a usar. Quando `None`, uma sessao curta e aberta e fechada
            aqui — o worker chama isto de dentro de funcoes que
            deliberadamente nao conhecem o banco (`_revisar_fragmentos` foi
            desenhada sem ele), e segurar a conexao da tarefa inteira por tres
            leituras seria pior que abrir uma por leitura.

    Nunca levanta por causa do banco: se a leitura falhar, cai para o `.env` e
    registra. Uma revisao nao pode morrer porque a tabela de configuracao
    estava indisponivel — o comportamento anterior continua valendo como piso.
    """
    if tipo not in _FALLBACK:
        raise ValueError(
            f"tipo de configuracao de IA desconhecido: {tipo!r} "
            f"(validos: {', '.join(sorted(_FALLBACK))})"
        )

    fn_provedor, fn_modelo = _FALLBACK[tipo]

    salvo = None
    try:
        if db is not None:
            salvo = _linha(db, tipo)
        else:
            # Import local: `app.db.database` monta o engine, e importa-lo no
            # topo faria este modulo (lido por `services/ia.py` via worker)
            # arrastar o banco para dentro da camada de provedor.
            from app.db.database import SessionLocal

            with SessionLocal() as propria:
                salvo = _linha(propria, tipo)
    except Exception:  # pragma: no cover — degradacao deliberada
        logger.exception(
            "Falha ao ler a configuracao de IA de '%s'; usando o .env.", tipo
        )
        salvo = None

    if salvo is not None and (salvo.provedor or "").strip():
        provedor = salvo.provedor.strip().lower()
        # Modelo do banco, ou o PADRAO DO PROVEDOR — nunca o do `.env`. Ver o
        # cabecalho: e a regra que impede de reconstruir o cruzamento da #47.
        modelo = (salvo.modelo or "").strip() or svc_ia.MODELOS_PADRAO.get(
            provedor, ""
        )
        return provedor, modelo

    provedor = fn_provedor()
    return provedor, fn_modelo(provedor)


def situacao(db: Session) -> list[dict]:
    """
    O que a tela mostra: por tipo, o que esta valendo e de ONDE vem.

    A origem e o campo que faz a tela ser util. Sem ela, o AdminGlobal ve
    "anthropic / claude-sonnet-5" e nao sabe se alguem escolheu isso ou se e
    heranca do arquivo — e essa e a distincao que o quadro de cobertura
    (2026-08-02) mostrou ser a mais caro de errar: mandar alguem mexer no
    `.env` por causa de um valor que a propria tela definiu.
    """
    salvos = {
        c.tipo: c
        for c in db.execute(select(ConfiguracaoIA)).scalars().all()
    }

    linhas = []
    for tipo in ConfiguracaoIA.TIPOS:
        salvo = salvos.get(tipo)
        configurado = salvo is not None and bool((salvo.provedor or "").strip())
        provedor, modelo = resolver(tipo, db=db)
        linhas.append({
            "tipo": tipo,
            "provedor": provedor,
            "modelo": modelo,
            "origem": "plataforma" if configurado else "arquivo (.env)",
            "atualizado_em": (
                salvo.data_atualizacao.isoformat()
                if configurado and salvo.data_atualizacao else None
            ),
        })
    return linhas
