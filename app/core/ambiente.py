"""
core/ambiente.py
================

Ambiente explicito e validacao de startup (M19, 2026-08-15).

O que existia antes, conferido no codigo: NENHUMA validacao no boot. O caso
mais caro era o `SECRET_KEY` ausente virar chave efemera por processo com um
`warnings.warn` — em producao, API e worker gerariam chaves DIFERENTES, e todo
token seria invalido entre processos: um sintoma incompreensivel de fora
("login funciona, upload da 401"), a quilometros da causa. Nao havia nocao de
ambiente, e `/docs`, `/redoc` e `/openapi.json` eram publicos
incondicionalmente.

A regra e a assimetria do MOD-1:

- **Ausencia e estado legitimo.** `APP_ENV` nao definido = `dev`, e em dev a
  validacao NAO impede a maquina de subir — ela degrada com os avisos que ja
  existem. Uma validacao que exigisse configuracao completa em dev quebraria
  as dezenas de scripts de custo zero que importam a app sem `.env` (a CI e o
  exemplo permanente).
- **Valor errado e engano que precisa aparecer.** `APP_ENV=prod` (digitado
  errado) recusa o boot em QUALQUER ambiente, em vez de cair em `dev` por
  silencio — cair em dev abriria `/docs` e desligaria a validacao exatamente
  na maquina que mais precisa dela.
- **Fora de dev, falha ALTO e com a lista INTEIRA.** Quem configura um
  servidor conserta os cinco problemas de uma vez; reportar so o primeiro
  transforma o boot num ciclo de tentativa-e-erro.

Em dev as checagens de conexao nem rodam: cada `connect_timeout` de 2 s,
multiplicado pelos 30+ scripts que importam a app na suite, viraria minutos de
espera para validar um ambiente que por definicao pode estar incompleto.
"""

import logging
import os

logger = logging.getLogger(__name__)

AMBIENTES_VALIDOS = ("dev", "homolog", "producao")

# Tamanho minimo do SECRET_KEY fora de dev. 32 chars e o piso de um
# `openssl rand -hex 16`; o roteiro do projeto sempre gerou com `-hex 32`
# (64 chars). Abaixo disso e senha de gente, nao chave de HMAC.
_MINIMO_SECRET = 32


def ambiente() -> str:
    """
    O ambiente declarado. Levanta RuntimeError para valor DESCONHECIDO.

    O raise acontece em qualquer ambiente, inclusive no import de quem chama:
    `APP_ENV=prod` caindo em `dev` por silencio abriria `/docs` e desligaria a
    validacao justamente onde ela mais importa.
    """
    bruto = os.getenv("APP_ENV", "").strip().lower()
    if not bruto:
        return "dev"
    if bruto not in AMBIENTES_VALIDOS:
        raise RuntimeError(
            f"APP_ENV={bruto!r} nao e um ambiente conhecido "
            f"(validos: {', '.join(AMBIENTES_VALIDOS)}). Corrija a variavel "
            "— cair em 'dev' por silencio desligaria a validacao de startup "
            "exatamente na maquina que mais precisa dela."
        )
    return bruto


def e_dev() -> bool:
    return ambiente() == "dev"


def e_dev_seguro() -> bool:
    """
    `e_dev()` para quem NAO pode levantar — diagnostico, readiness, portao.

    `ambiente()` recusa valor desconhecido de proposito (M19): um `APP_ENV=prod`
    digitado errado tem de aparecer, e nao virar `dev` em silencio. Mas quem
    consulta isto dentro de um endpoint nao pode receber excecao — a recusa
    viraria 500 sem causa, que foi o achado do proprio P0.4 no baixador.

    Valor ilegivel devolve `False`, ou seja, "trate como producao": e o lado
    seguro. O engano de digitacao continua aparecendo — no log daqui e na
    recusa de boot do M19 —, sem levar junto o endpoint que o explicaria.
    """
    try:
        return e_dev()
    except Exception as e:
        logger.warning(
            "APP_ENV ilegivel (%s); tratando como NAO-dev, que e o lado "
            "seguro.", e,
        )
        return False


def _problemas() -> list[str]:
    """
    As checagens de prontidao, cada uma devolvendo frase acionavel.

    Cada checagem e blindada: um erro INESPERADO dentro dela vira problema
    reportado com o texto original, nunca um traceback sem contexto — o boot
    recusado precisa dizer por que.
    """
    problemas: list[str] = []

    # --- 1. SECRET_KEY presente e forte ----------------------------------
    # Le o AMBIENTE, nao `security.SECRET_KEY`: quando a variavel falta, o
    # modulo de seguranca ja gerou uma chave efemera valida — olhar para ela
    # esconderia exatamente o problema.
    segredo = os.getenv("SECRET_KEY", "").strip()
    if not segredo:
        problemas.append(
            "SECRET_KEY ausente: cada processo geraria uma chave efemera "
            "propria e nenhum token valeria entre API e worker. Gere com "
            "`openssl rand -hex 32` e defina no ambiente."
        )
    elif len(segredo) < _MINIMO_SECRET:
        problemas.append(
            f"SECRET_KEY fraca ({len(segredo)} caracteres; minimo "
            f"{_MINIMO_SECRET}): chave curta de HMAC e forca bruta viavel, "
            "e quem a forja emite token de AdminGlobal sem senha e sem log."
        )

    # --- 2. Banco nao pode ser SQLite ------------------------------------
    url_banco = os.getenv("DATABASE_URL", "sqlite:///./scorm_review.db")
    if url_banco.startswith("sqlite"):
        problemas.append(
            "DATABASE_URL aponta para SQLite: o limite dele e escritor "
            "concorrente, e fora de dev ha worker e API escrevendo juntos. "
            "Use PostgreSQL (M3 do plano de producao)."
        )
    else:
        # --- 3. Banco alcancavel (so quando nao e o SQLite ja recusado) --
        try:
            from sqlalchemy import create_engine, text

            motor = create_engine(url_banco, connect_args={"connect_timeout": 3})
            try:
                with motor.connect() as conexao:
                    conexao.execute(text("SELECT 1"))
            finally:
                motor.dispose()
        except Exception as e:
            problemas.append(
                f"Banco inalcancavel em DATABASE_URL: {type(e).__name__}: "
                f"{str(e)[:200]}"
            )

    # --- 4. Redis alcancavel ----------------------------------------------
    try:
        import redis as mod_redis

        cliente = mod_redis.Redis.from_url(
            os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
            socket_connect_timeout=3, socket_timeout=3,
        )
        try:
            cliente.ping()
        finally:
            try:
                cliente.close()
            except Exception:
                pass
    except Exception as e:
        problemas.append(
            f"Redis (fila do Celery) inalcancavel em CELERY_BROKER_URL: "
            f"{type(e).__name__}: {str(e)[:200]}"
        )

    # --- 5. Diretorio de trabalho gravavel --------------------------------
    try:
        from app.core.armazenamento import SCORM_TEMP_DIR

        os.makedirs(SCORM_TEMP_DIR, exist_ok=True)
        sonda = os.path.join(SCORM_TEMP_DIR, ".sonda_startup")
        with open(sonda, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(sonda)
    except Exception as e:
        problemas.append(
            f"SCORM_TEMP_DIR nao e gravavel ({type(e).__name__}: "
            f"{str(e)[:200]}): todo upload falharia na gravacao do arquivo."
        )

    # --- 6. Modelo configurado sem preco -----------------------------------
    # Sem preco em IA_PRECOS_USD a revisao roda e fica FORA da soma do teto
    # mensal — o freio do OPS-1 para de contar exatamente o que se acabou de
    # ligar. A tela do CFG-1 avisa sem bloquear; no boot de producao, bloqueia.
    try:
        from app.services import config_ia as svc_config_ia
        from app.services.custos import tabela_precos

        tabela = tabela_precos()
        for tipo in (svc_config_ia.TIPO_TEXTO, svc_config_ia.TIPO_VISUAL,
                     svc_config_ia.TIPO_GUIA):
            try:
                _prov, modelo = svc_config_ia.resolver(tipo)
            except Exception as e:
                problemas.append(
                    f"Configuracao de IA de '{tipo}' nao pode ser resolvida: "
                    f"{type(e).__name__}: {str(e)[:200]}"
                )
                continue
            if modelo and modelo not in tabela:
                problemas.append(
                    f"Modelo de '{tipo}' ({modelo}) sem preco em "
                    "IA_PRECOS_USD: a revisao rodaria fora da soma do teto "
                    "mensal (OPS-1). Acrescente o preco ou troque o modelo."
                )
    except Exception as e:  # pragma: no cover - blindagem da propria checagem
        problemas.append(
            f"Checagem de precos de IA falhou: {type(e).__name__}: "
            f"{str(e)[:200]}"
        )

    # --- 7. Uma revisao que sozinha estoura o mes (P1.2) -------------------
    # O teto do OPS-1 e MENSAL e so age DEPOIS: ele bloqueia o proximo
    # upload quando o mes ja estourou. Se a configuracao permitir que UMA
    # revisao passe do teto do mes inteiro, o freio vira formalidade — ele
    # bloquearia a SEGUNDA revisao, depois de a primeira ja ter gasto tudo.
    #
    # A conta mudou em 2026-08-28: com a revisao dupla, o pior caso por
    # revisao DOBROU, e nada no sistema refletia isso.
    try:
        from app.services import custos as svc_custos
        from app.services.ia import provedores_conhecidos

        for provedor in provedores_conhecidos():
            absurdo = svc_custos.configuracao_absurda(provedor)
            if absurdo:
                problemas.append(absurdo)
    except Exception as e:  # pragma: no cover - blindagem da propria checagem
        problemas.append(
            f"Checagem de pior caso por revisao falhou: "
            f"{type(e).__name__}: {str(e)[:200]}"
        )

    # --- 8. O uvicorn precisa confiar nos cabecalhos do proxy (M3) -------
    #
    # Fora de dev o sistema fica atras de um proxy que termina TLS — e a
    # decisao da secao 6 do plano ("exposto na internet, HTTPS desde o
    # primeiro dia"). Sem `--proxy-headers`, o uvicorn ve o IP do PROXY em
    # `request.client`, e tres coisas quebram de uma vez:
    #
    #   1. o RATE LIMIT do login colapsa num balde unico para o mundo
    #      inteiro: dez tentativas erradas de QUALQUER pessoa travam o login
    #      de TODOS por cinco minutos — negacao de servico trivial;
    #   2. o `origem_ip` da trilha de auditoria (EST-2) passa a gravar o
    #      proxy: verdadeiro sobre a rede, inutil sobre o usuario, e com
    #      aparencia de precisao;
    #   3. o HSTS nao sai, porque ele e emitido lendo `scope["scheme"]`.
    #
    # O pedido de infraestrutura ja pedia o flag — e justificava SO pela
    # terceira. Um operador que resolvesse "o balanceador ja cuida do HSTS,
    # pulo esse flag" quebraria as duas primeiras sem nada avisar. Por isso a
    # checagem esta aqui, e nao so na documentacao.
    #
    # Como se detecta: o uvicorn instala o `ProxyHeadersMiddleware` quando
    # `--proxy-headers` esta ligado. Nao ha como perguntar isso de dentro do
    # processo de forma confiavel ANTES de a aplicacao servir a primeira
    # requisicao, entao o que se exige e a DECLARACAO explicita —
    # `CONFIA_EM_PROXY`. Declarar e barato; descobrir o defeito em producao
    # nao e.
    #
    # Assimetria do MOD-1, pela terceira vez: ausencia RECUSA (fora de dev
    # sempre ha proxy nesta arquitetura), valor ilegivel RECUSA, e `0` e uma
    # escolha legitima — ha topologia sem proxy, e quem a tiver diz isso.
    bruto = os.getenv("CONFIA_EM_PROXY", "").strip().lower()
    if bruto not in ("1", "true", "sim", "0", "false", "nao", "não"):
        problemas.append(
            "CONFIA_EM_PROXY nao esta definida (valor atual: "
            f"{bruto!r}). Fora de dev o sistema fica atras de um proxy que "
            "termina TLS, e sem `--proxy-headers` no uvicorn o IP de origem "
            "vira o do PROXY: o rate limit do login passa a valer para o "
            "mundo inteiro junto (dez erros de qualquer um travam todos) e a "
            "trilha de auditoria grava o proxy como origem. Defina "
            "CONFIA_EM_PROXY=1 e suba o uvicorn com `--proxy-headers "
            "--forwarded-allow-ips=<IP do proxy>`; se realmente nao houver "
            "proxy nesta topologia, defina CONFIA_EM_PROXY=0."
        )

    return problemas


def confia_em_proxy() -> bool:
    """
    A instalacao declarou que esta atras de um proxy confiavel?

    Lida por quem precisa saber se `request.client` vale alguma coisa. Em dev
    o padrao e `False` (nao ha proxy no `iniciar-api.bat`), e fora de dev a
    ausencia ja foi recusada no boot pelo `_problemas` acima — entao aqui nao
    ha caso silencioso a cobrir.
    """
    return os.getenv("CONFIA_EM_PROXY", "").strip().lower() in (
        "1", "true", "sim",
    )


def validar_startup() -> None:
    """
    Valida o processo no boot. Fora de dev, recusa subir com a lista inteira.

    Chamada pela API (evento de startup do FastAPI) e pelo worker (sinal
    `worker_process_init` do Celery) — os DOIS processos, porque o caso mais
    caro (SECRET_KEY efemera divergente) so aparece quando ambos sobem.
    """
    env = ambiente()  # valor invalido levanta aqui, em qualquer ambiente
    if env == "dev":
        # Dev degrada com aviso — e os avisos ja existem (security.py avisa
        # a SECRET_KEY efemera; o CFG-1 avisa modelo sem preco na tela).
        return
    problemas = _problemas()
    if problemas:
        raise RuntimeError(
            f"APP_ENV={env}: o processo NAO vai subir com "
            f"{len(problemas)} problema(s) de configuracao:\n- "
            + "\n- ".join(problemas)
        )
    logger.info("APP_ENV=%s: validacao de startup passou.", env)
