"""
scripts/testar_auth.py
======================

Testa o PORTAO DE ENTRADA do sistema — login, token e cabecalhos de defesa.
Custo zero: sem IA, sem Redis, sem servidor, sem rede.

    python -m scripts.testar_auth

Por que este teste existe
-------------------------
Achado A.3 da auditoria tecnica: `app/core/security.py` tinha ~5% de cobertura
e `app/api/routers/auth.py` tinha ZERO. E o unico modulo do sistema que decide
quem entra, e era o menos exercitado de todos — a suite inteira roda com a
autenticacao SUBSTITUIDA por `app.dependency_overrides`, justamente para nao
precisar dela. Ou seja: quanto mais testes o projeto ganhava, menos alguem
passava pelo login de verdade.

Modo de falha que isto cobre e que NAO faz barulho
--------------------------------------------------
Nenhum dos defeitos abaixo aparece como excecao, log vermelho ou tela quebrada.
Todos deixam o sistema funcionando — apenas com a porta destrancada:

1. **Vazamento por diferenca de resposta.** Se "e-mail inexistente" e "senha
   errada" responderem diferente (status, corpo ou ate a presenca de um campo),
   da para enumerar quem tem conta na Revvo sem acertar uma senha. A secao 3
   compara as duas respostas byte a byte, inclusive com a do usuario INATIVO.
2. **Token que continua valendo.** Assinatura de outra chave, `alg: none`,
   expirado, `sub` de usuario que nao existe mais. Tudo isso tem de virar 401;
   qualquer um que passe e sessao forjada.
3. **Usuario desativado que ainda entra.** Desativar preserva historico (nao ha
   DELETE no sistema) — se o `is_active` nao for consultado, desativar nao
   desativa nada, que e exatamente o buraco que a fatia 1 do P1.6 corrigiu no
   cadastro de clientes.
4. **Senha aparecendo onde nao devia.** Nao no corpo da resposta, nao no log da
   aplicacao, nao na trilha de auditoria. Nem a senha nem o hash.
5. **Forca bruta sem limite** (achado S.3). A comparacao em tempo constante
   mitiga timing attack, mas nao limita QUANTIDADE de tentativas.
6. **500 em vez de 401.** Requisicao sem token nao pode estourar: `500` diz
   "defeito nosso" e, em producao, costuma vir com rastro de pilha.

Uma armadilha resolvida de proposito
------------------------------------
O rate limit real fala com o Redis, e o Redis ESTA no ar na maquina de
desenvolvimento e NAO esta na CI (onde o limitador degrada para fail-open).
Um teste que chamasse o login 15 vezes passaria na CI e comecaria a devolver
429 na maquina de quem programa — falso negativo que ensina o time a ignorar a
suite (mesma licao do `testar_parecer`, que nasceu afirmando o estado da
variavel de ambiente de quem rodava).

Aqui o limitador e SUBSTITUIDO por um dublê durante os testes de login, e a
funcao `permitir()` de verdade e testada a parte contra um Redis falso. O
resultado nao depende de haver Redis, nem de qual.
"""

import base64
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import jwt  # noqa: E402  (PyJWT)
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.api.routers import auth as auth_router  # noqa: E402
from app.core import cabecalhos as mod_cabecalhos  # noqa: E402
from app.core import rate_limit as mod_rate_limit  # noqa: E402
from app.core import security  # noqa: E402
from app.db.database import Base, get_db  # noqa: E402
from app.db.models import (  # noqa: E402
    AcaoAuditoria,
    LogAuditoria,
    RoleUsuario,
    Usuario,
)
from app.main import app  # noqa: E402

_ok = 0
_falhas: list[str] = []

# Credenciais do banco de teste. A senha e uma cadeia improvavel de propósito:
# ela e procurada literalmente em respostas, logs e auditoria, e uma senha
# comum ("123456") daria falso positivo ao cruzar com qualquer outro texto.
SENHA = "SenhaDeTeste!42-nao-pode-vazar"
EMAIL_ATIVO = "ativo@revvo.com.br"
EMAIL_INATIVO = "inativo@revvo.com.br"
EMAIL_INEXISTENTE = "ninguem@revvo.com.br"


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


# ---------------------------------------------------------------------------
# Dublês
# ---------------------------------------------------------------------------
class RedisFalso:
    """
    Substituto do Redis para exercitar `rate_limit.permitir` sem servidor.

    So implementa `incr` e `expire`, que e tudo que o modulo usa. `erro`, quando
    preenchido, faz o dublê levantar — e assim da para testar a degradacao
    (fail-open) sem derrubar o Redis de ninguem.
    """

    def __init__(self) -> None:
        self.valores: dict[str, int] = {}
        self.ttls: dict[str, int] = {}
        self.erro: Exception | None = None

    def incr(self, chave: str) -> int:
        if self.erro:
            raise self.erro
        self.valores[chave] = self.valores.get(chave, 0) + 1
        return self.valores[chave]

    def expire(self, chave: str, segundos: int) -> None:
        if self.erro:
            raise self.erro
        self.ttls[chave] = segundos


class ColetorDeLog(logging.Handler):
    """Guarda tudo que a aplicacao logar durante um trecho do teste."""

    def __init__(self) -> None:
        super().__init__()
        self.linhas: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.linhas.append(self.format(record))
        except Exception:  # pragma: no cover - o coletor nao pode quebrar o teste
            self.linhas.append(str(record.msg))

    @property
    def texto(self) -> str:
        return "\n".join(self.linhas)


def _token_sem_assinatura_valida(payload: dict) -> str:
    """
    Monta um JWT com `alg: none` na mao.

    O PyJWT se recusa a EMITIR um token assim (e faz bem), entao a unica forma
    de exercitar o ataque de downgrade e montar os tres pedacos manualmente.
    """
    def b64(dado: dict) -> str:
        cru = json.dumps(dado, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(cru).rstrip(b"=").decode()

    return f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(payload)}."


# ---------------------------------------------------------------------------
# Ambiente de teste
# ---------------------------------------------------------------------------
def montar():
    """Banco em memoria com um usuario ativo e um inativo, ambos com senha real."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    # Hash de verdade (bcrypt), nao um placeholder: o objetivo deste script e
    # justamente exercitar `verificar_senha`, que os outros testes pulam.
    ativo = Usuario(email=EMAIL_ATIVO, senha_hash=security.gerar_hash_senha(SENHA),
                    role=RoleUsuario.DI, is_active=True)
    inativo = Usuario(email=EMAIL_INATIVO, senha_hash=security.gerar_hash_senha(SENHA),
                      role=RoleUsuario.DI, is_active=False)
    db.add_all([ativo, inativo])
    db.commit()

    app.dependency_overrides[get_db] = lambda: db

    # `raise_server_exceptions=False`: um 500 tem de CHEGAR como resposta para
    # poder ser reprovado. Com o padrao (True) a excecao subiria pelo cliente e
    # o teste morreria com rastro de pilha em vez de dizer "devolveu 500".
    return db, TestClient(app, raise_server_exceptions=False), ativo, inativo


# ---------------------------------------------------------------------------
# 1. Hash de senha
# ---------------------------------------------------------------------------
def teste_hash() -> None:
    secao("1. Hash de senha (bcrypt)")

    h = security.gerar_hash_senha(SENHA)
    checar(SENHA not in h, "o hash nao contem a senha em texto plano")
    checar(h.startswith("$2"), "o hash e bcrypt (prefixo $2...)", h[:6])
    checar(security.verificar_senha(SENHA, h) is True,
           "verificar_senha aceita a senha correta")
    checar(security.verificar_senha(SENHA + "x", h) is False,
           "verificar_senha recusa a senha errada")

    outro = security.gerar_hash_senha(SENHA)
    checar(outro != h,
           "a MESMA senha gera hashes diferentes (salt aleatorio por senha)")
    checar(security.verificar_senha(SENHA, outro) is True,
           "os dois hashes verificam: o salt viaja dentro do proprio hash")


# ---------------------------------------------------------------------------
# 2. Emissao e validacao de token
# ---------------------------------------------------------------------------
def teste_token() -> None:
    secao("2. Token JWT: o que vale e o que tem de ser recusado")

    token = security.criar_access_token(subject=7)
    payload = security.decodificar_token(token)
    checar(payload["sub"] == "7",
           "o token carrega o id do usuario em `sub`, como string (RFC 7519)")
    checar({"sub", "iat", "exp", "sli"} == set(payload),
           "o payload tem exatamente sub/iat/exp/sli — nada a mais",
           str(sorted(payload)))

    # JWT e ASSINADO, nao criptografado: qualquer um le o corpo. Por isso o
    # conteudo importa tanto quanto a assinatura.
    corpo = json.dumps(payload)
    checar(SENHA not in corpo and "senha" not in corpo.lower(),
           "o payload nao carrega senha nem hash (o corpo do JWT e publico)")
    checar("@" not in corpo,
           "o payload nao carrega e-mail: o id basta e vaza menos", corpo)

    expirado = security.criar_access_token(1, expires_delta=timedelta(minutes=-5))
    try:
        security.decodificar_token(expirado)
        checar(False, "token expirado e recusado")
    except jwt.ExpiredSignatureError:
        checar(True, "token expirado e recusado (ExpiredSignatureError)")

    # Assinado com OUTRA chave: e o cenario de quem conhece o formato do token
    # mas nao o segredo do servidor.
    forjado = jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                         "chave-do-atacante", algorithm="HS256")
    try:
        security.decodificar_token(forjado)
        checar(False, "token assinado com outra chave e recusado")
    except jwt.InvalidTokenError:
        checar(True, "token assinado com outra chave e recusado")

    # Downgrade classico: se o servidor aceitasse a lista de algoritmos do
    # PROPRIO token, `alg: none` dispensaria assinatura e qualquer um emitiria
    # sessao de qualquer usuario. `algorithms=[ALGORITHM]` e o que fecha isso.
    sem_alg = _token_sem_assinatura_valida(
        {"sub": "1", "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())}
    )
    try:
        security.decodificar_token(sem_alg)
        checar(False, "token com `alg: none` e recusado (ataque de downgrade)")
    except jwt.InvalidTokenError:
        checar(True, "token com `alg: none` e recusado (ataque de downgrade)")

    for lixo, rotulo in (
        ("nao-e-um-jwt", "texto qualquer"),
        ("", "string vazia"),
        ("a.b.c", "tres pedacos que nao sao base64 valido"),
    ):
        try:
            security.decodificar_token(lixo)
            checar(False, f"token malformado e recusado ({rotulo})")
        except jwt.InvalidTokenError:
            checar(True, f"token malformado e recusado ({rotulo})")


# ---------------------------------------------------------------------------
# 3. Teto absoluto da sessao
# ---------------------------------------------------------------------------
def teste_renovacao() -> None:
    secao("3. Renovacao e teto absoluto da sessao")

    # Token quase vencendo (1 minuto), como o que a tela renova sozinha. Nao da
    # para emitir com a validade padrao e comparar: os dois `exp` cairiam no
    # MESMO segundo e a comparacao passaria (ou nao) por acaso — `exp` e inteiro.
    inicio = datetime.now(timezone.utc) - timedelta(hours=1)
    token = security.criar_access_token(
        5, expires_delta=timedelta(minutes=1), inicio_sessao=inicio
    )
    novo = security.renovar_access_token(token)
    p_antigo = security.decodificar_token(token)
    p_novo = security.decodificar_token(novo)
    checar(p_novo["sli"] == p_antigo["sli"],
           "renovar preserva o inicio da sessao (`sli`) — senao seria eterno")
    checar(p_novo["exp"] > p_antigo["exp"],
           "renovar devolve a validade cheia a um token que ja estava vencendo",
           f"{p_antigo['exp']} -> {p_novo['exp']}")

    # Le o teto do modulo em vez de fixar 12: `SESSAO_MAXIMA_HORAS` vem do
    # ambiente, e um teste nao pode afirmar o ambiente de quem o roda.
    alem_do_teto = datetime.now(timezone.utc) - timedelta(
        hours=security.SESSAO_MAXIMA_HORAS + 1
    )
    velho = security.criar_access_token(5, inicio_sessao=alem_do_teto)
    try:
        security.renovar_access_token(velho)
        checar(False, "sessao alem do teto nao renova")
    except security.SessaoExpirada:
        checar(True, f"sessao com mais de {security.SESSAO_MAXIMA_HORAS}h nao renova")

    # Token legado, emitido antes do `sli` existir: sem instante de inicio, o
    # teto nao tem como ser contado. Recusar e a decisao conservadora.
    sem_inicio = jwt.encode(
        {"sub": "5", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        security.SECRET_KEY, algorithm=security.ALGORITHM,
    )
    try:
        security.renovar_access_token(sem_inicio)
        checar(False, "token sem instante de inicio nao renova")
    except security.SessaoExpirada:
        checar(True, "token sem `sli` nem `iat` nao renova (nao da para contar o teto)")

    try:
        security.renovar_access_token(
            security.criar_access_token(5, expires_delta=timedelta(minutes=-5))
        )
        checar(False, "token ja expirado nao renova")
    except jwt.InvalidTokenError:
        checar(True, "token ja expirado nao renova: exige senha de novo")


# ---------------------------------------------------------------------------
# 4. POST /auth/login
# ---------------------------------------------------------------------------
def _login(cli, email: str, senha: str):
    return cli.post("/api/v1/auth/login", data={"username": email, "password": senha})


def teste_login(db, cli, ativo, inativo) -> None:
    secao("4. POST /auth/login — o que entra e o que e recusado igual")

    r = _login(cli, EMAIL_ATIVO, SENHA)
    checar(r.status_code == 200, "credencial correta devolve 200", r.text[:150])
    corpo = r.json()
    checar(corpo.get("token_type") == "bearer",
           "resposta segue o contrato OAuth2 (`token_type: bearer`)", r.text[:120])
    try:
        p = security.decodificar_token(corpo["access_token"])
        checar(p["sub"] == str(ativo.id),
               "o token emitido decodifica para o id do usuario que logou")
    except Exception as e:  # noqa: BLE001
        checar(False, "o token emitido decodifica para o id do usuario que logou",
               f"{type(e).__name__}: {e}")

    # A senha nao pode voltar em NENHUM lugar do corpo — nem ela, nem o hash.
    checar(SENHA not in r.text and ativo.senha_hash not in r.text,
           "a resposta do login nao contem a senha nem o hash")

    # --- as tres recusas tem de ser INDISTINGUIVEIS -----------------------
    r_senha = _login(cli, EMAIL_ATIVO, "senha-errada")
    r_email = _login(cli, EMAIL_INEXISTENTE, SENHA)
    r_inativo = _login(cli, EMAIL_INATIVO, SENHA)

    checar(r_senha.status_code == 401, "senha errada devolve 401", r_senha.text[:120])
    checar(r_email.status_code == 401, "usuario inexistente devolve 401", r_email.text[:120])
    checar(r_inativo.status_code == 401, "usuario inativo nao loga (401)", r_inativo.text[:120])

    checar(r_senha.status_code == r_email.status_code and r_senha.text == r_email.text,
           "senha errada e usuario inexistente respondem IGUAL (nao da para enumerar contas)",
           f"{r_senha.status_code}:{r_senha.text[:60]} vs {r_email.status_code}:{r_email.text[:60]}")
    checar(r_inativo.text == r_senha.text,
           "conta desativada responde IGUAL a senha errada (nao confirma que a conta existe)",
           f"{r_inativo.text[:60]} vs {r_senha.text[:60]}")
    checar("inativ" not in r_inativo.text.lower() and "desativ" not in r_inativo.text.lower(),
           "a mensagem de recusa nao revela que a conta esta desativada", r_inativo.text[:120])
    checar(r_senha.headers.get("WWW-Authenticate") == "Bearer",
           "o 401 traz WWW-Authenticate: Bearer (RFC 6750)",
           str(r_senha.headers.get("WWW-Authenticate")))

    # --- normalizacao do e-mail -------------------------------------------
    r = _login(cli, "  ATIVO@Revvo.COM.BR  ", SENHA)
    checar(r.status_code == 200,
           "e-mail com maiusculas e espacos sobrando ainda loga (normalizacao)",
           r.text[:120])

    # --- auditoria ---------------------------------------------------------
    logs = db.query(LogAuditoria).filter(LogAuditoria.acao == AcaoAuditoria.LOGIN).all()
    checar(len(logs) >= 1, "o login bem-sucedido vira registro de auditoria (RNF-012)",
           f"{len(logs)} registro(s)")
    if logs:
        texto_auditoria = " | ".join(
            f"{l.usuario_email} {l.recurso} {l.detalhe or ''}" for l in logs
        )
        checar(SENHA not in texto_auditoria and ativo.senha_hash not in texto_auditoria,
               "a trilha de auditoria nao guarda a senha nem o hash")
        checar(all(l.usuario_id == ativo.id for l in logs),
               "a auditoria aponta para o usuario que realmente logou")

    # Login RECUSADO nao pode virar registro de LOGIN: seria trilha mentirosa.
    checar(len(logs) == 2,
           "so os logins BEM-SUCEDIDOS entram como acao LOGIN (2 sucessos)",
           f"{len(logs)} registro(s) para 2 sucessos")

    # --- EST-2: a recusa TAMBEM deixa rastro, com acao PROPRIA -----------
    #
    # Ate 2026-09-01 o login que falhava nao deixava rastro nenhum: o endpoint
    # levantava 401 e saia, sem auditoria e sem log. Forca bruta e uso de
    # credencial vazada passavam sem registro, e o contador do rate limit vive
    # no Redis com TTL de 5 minutos — nao e evidencia.
    #
    # Isso e a premissa declarada do piloto: o argumento que sustenta o GO e
    # que "a alavanca existe; falta saber que precisa puxa-la — e isso que o
    # grupo pequeno compra: deteccao, nao mecanismo". Sem registro de
    # tentativa, nao ha deteccao.
    falhas = db.query(LogAuditoria).filter(
        LogAuditoria.acao == AcaoAuditoria.LOGIN_FALHA
    ).all()
    checar(len(falhas) == 3,
           "as TRES recusas viram registro proprio (login.falha): senha "
           "errada, e-mail inexistente e conta inativa",
           f"{len(falhas)} registro(s) para 3 recusas")

    if falhas:
        emails = {f.usuario_email for f in falhas}
        checar(EMAIL_INEXISTENTE in emails,
               "inclusive a tentativa contra e-mail que NAO EXISTE — e "
               "justamente ela que denuncia varredura de contas", str(emails))
        checar(all(f.usuario_id is None or f.usuario_id for f in falhas)
               and any(f.usuario_id is None for f in falhas),
               "com `usuario_id` nulo quando nao ha usuario (a FK e SET NULL, "
               "entao nulo e valor legitimo)",
               str([f.usuario_id for f in falhas]))

        texto = " ".join(
            f"{f.usuario_email} {f.recurso} {f.detalhe or ''}" for f in falhas
        )
        checar(SENHA not in texto and "senha-errada" not in texto,
               "e a SENHA TENTADA nunca e gravada — errada hoje costuma ser a "
               "certa de outro sistema", texto[:160])

        motivos = {f.detalhe for f in falhas}
        checar(len(motivos) == 3,
               "os tres motivos sao distinguiveis DENTRO da trilha, para quem "
               "investiga saber o que houve", str(motivos))

    # E a coisa que nao pode mudar: por FORA, as recusas continuam iguais.
    # Se a distincao vazasse para a resposta, a trilha nova teria comprado
    # deteccao ao preco de enumeracao de contas.
    checar(r_senha.status_code == r_email.status_code == r_inativo.status_code,
           "e as tres recusas continuam com o MESMO status para quem chamou",
           f"{r_senha.status_code}/{r_email.status_code}/{r_inativo.status_code}")
    checar(r_senha.text == r_email.text == r_inativo.text,
           "e o MESMO corpo — o motivo fica so do lado de dentro")


def teste_senha_fora_do_log(cli) -> None:
    secao("5. A senha nao aparece no log da aplicacao")

    coletor = ColetorDeLog()
    coletor.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
    raiz = logging.getLogger()
    nivel_anterior = raiz.level
    raiz.addHandler(coletor)
    raiz.setLevel(logging.DEBUG)
    try:
        _login(cli, EMAIL_ATIVO, SENHA)
        _login(cli, EMAIL_ATIVO, "senha-errada")
    finally:
        raiz.removeHandler(coletor)
        raiz.setLevel(nivel_anterior)

    checar(SENHA not in coletor.texto,
           "a senha nao aparece no log, nem no login certo nem no errado",
           coletor.texto[:200])
    checar("AUDITORIA" in coletor.texto,
           "o log ESPELHA a auditoria (prova que o coletor estava mesmo ouvindo)",
           coletor.texto[:200])


# ---------------------------------------------------------------------------
# 6. Rate limit (achado S.3)
# ---------------------------------------------------------------------------
def teste_rate_limit_funcao() -> None:
    secao("6. Rate limit: a funcao, contra um Redis falso")

    anterior = mod_rate_limit._cliente
    falso = RedisFalso()
    mod_rate_limit._cliente = falso
    try:
        resultados = [mod_rate_limit.permitir("login:1.2.3.4", 3, 60) for _ in range(5)]
        checar(resultados[:3] == [True, True, True],
               "as chamadas dentro do limite passam")
        checar(resultados[3:] == [False, False],
               "a chamada que ultrapassa o limite e negada — e continua negada",
               str(resultados))
        checar(falso.ttls == {"ratelimit:login:1.2.3.4": 60},
               "o TTL e armado UMA vez, na primeira chamada da janela",
               str(falso.ttls))
        checar(mod_rate_limit.permitir("login:9.9.9.9", 3, 60) is True,
               "outro IP tem contagem propria (o limite nao e global)")

        # Degradacao: Redis fora do ar nao pode derrubar o login. A escolha e
        # deliberada (fail-open) e esta na docstring do modulo — o teste existe
        # para que trocar essa decisao seja um ato consciente, nao um acidente.
        falso.erro = RuntimeError("Redis fora do ar")
        checar(mod_rate_limit.permitir("login:1.2.3.4", 1, 60) is True,
               "Redis indisponivel degrada para fail-open (nao tranca o login)")
    finally:
        mod_rate_limit._cliente = anterior


def teste_rate_limit_rota(cli) -> None:
    secao("7. Rate limit: a rota de login devolve 429, nao 401")

    chamadas: list[tuple] = []
    bcrypt_chamado = {"n": 0}

    def limitador_nega(chave, limite, janela):
        chamadas.append((chave, limite, janela))
        return False

    def contar_bcrypt(senha, hash_):
        bcrypt_chamado["n"] += 1
        return security.verificar_senha(senha, hash_)

    permitir_original = auth_router.rate_limit_permitir
    verificar_original = auth_router.verificar_senha
    auth_router.rate_limit_permitir = limitador_nega
    auth_router.verificar_senha = contar_bcrypt
    try:
        r = _login(cli, EMAIL_ATIVO, SENHA)
    finally:
        auth_router.rate_limit_permitir = permitir_original
        auth_router.verificar_senha = verificar_original

    checar(r.status_code == 429,
           "limite estourado devolve 429, e nao 401 (o problema nao e a credencial)",
           r.text[:120])
    checar("aguarde" in r.text.lower() or "tentativas" in r.text.lower(),
           "a mensagem diz o que fazer (aguardar), em vez de 'credencial invalida'",
           r.text[:120])
    checar(bcrypt_chamado["n"] == 0,
           "a recusa acontece ANTES do bcrypt: tentativa barrada nao custa CPU",
           f"{bcrypt_chamado['n']} verificacao(oes) de senha")
    checar(bool(chamadas) and chamadas[0][0].startswith("login:"),
           "a chave do limite e por IP (`login:<ip>`), nao global",
           str(chamadas[:1]))
    checar(chamadas[0][1] == auth_router._LOGIN_TENTATIVAS_MAX
           and chamadas[0][2] == auth_router._LOGIN_JANELA_SEGUNDOS,
           "a rota usa o limite e a janela configurados no modulo",
           str(chamadas[:1]))

    # Depois de restaurar, o login volta a funcionar — garante que o dublê nao
    # deixou o modulo alterado para os testes seguintes.
    checar(auth_router.rate_limit_permitir is permitir_original,
           "o limitador original foi restaurado ao fim da secao")


# ---------------------------------------------------------------------------
# 8. Rota protegida: a cadeia de dependencias
# ---------------------------------------------------------------------------
_ROTA_PROTEGIDA = "/api/v1/revisoes"


def teste_rota_protegida(cli, ativo, inativo) -> None:
    secao("8. Rota protegida: 401 (nunca 500) para todo token invalido")

    r = cli.get(_ROTA_PROTEGIDA)
    checar(r.status_code == 401,
           "sem token: 401 — nao 500, que seria defeito nosso", f"veio {r.status_code}")
    checar(r.status_code != 500, "sem token nao estoura no corpo da funcao")
    checar(r.headers.get("WWW-Authenticate") == "Bearer",
           "o 401 sem token traz WWW-Authenticate: Bearer")

    bom = security.criar_access_token(ativo.id)
    r = cli.get(_ROTA_PROTEGIDA, headers={"Authorization": f"Bearer {bom}"})
    checar(r.status_code == 200,
           "token valido de usuario ativo entra na rota protegida", r.text[:150])

    # Cada linha abaixo e uma forma diferente de o header estar errado. Todas
    # tem de dar 401 — e com a MESMA mensagem generica.
    casos = [
        ({"Authorization": bom}, "sem o prefixo 'Bearer'"),
        ({"Authorization": f"Basic {bom}"}, "com esquema errado ('Basic')"),
        ({"Authorization": "Bearer"}, "'Bearer' sem token nenhum"),
        ({"Authorization": "Bearer nao-e-um-jwt"}, "token que nem e JWT"),
        ({"Authorization": f"Bearer {bom}x"}, "token com um byte alterado"),
        ({"Authorization": "Bearer " + jwt.encode(
            {"sub": "1", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
            "chave-do-atacante", algorithm="HS256")}, "assinado com outra chave"),
        ({"Authorization": "Bearer " + security.criar_access_token(
            ativo.id, expires_delta=timedelta(minutes=-5))}, "token expirado"),
        ({"Authorization": "Bearer " + jwt.encode(
            {"sub": "nao-e-numero", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
            security.SECRET_KEY, algorithm=security.ALGORITHM)}, "`sub` nao numerico"),
        ({"Authorization": "Bearer " + security.criar_access_token(999999)},
         "usuario que nao existe no banco"),
    ]
    for cabecalho, rotulo in casos:
        r = cli.get(_ROTA_PROTEGIDA, headers=cabecalho)
        checar(r.status_code == 401, f"401 para header {rotulo}",
               f"veio {r.status_code}: {r.text[:100]}")

    # Mensagem generica: o 401 nao pode dizer QUAL das nove coisas falhou.
    r = cli.get(_ROTA_PROTEGIDA, headers={"Authorization": "Bearer " +
                security.criar_access_token(ativo.id, expires_delta=timedelta(minutes=-5))})
    texto = r.text.lower()
    checar(not any(p in texto for p in ("expir", "assinatura", "nao existe", "inexistente")),
           "a mensagem do 401 e generica: nao diz se o token expirou ou se o usuario sumiu",
           r.text[:120])

    # Usuario desativado com token ainda dentro da validade: o papel e o estado
    # sao relidos do BANCO a cada requisicao, entao desativar tem efeito na hora.
    r = cli.get(_ROTA_PROTEGIDA,
                headers={"Authorization": f"Bearer {security.criar_access_token(inativo.id)}"})
    checar(r.status_code == 403,
           "usuario desativado com token valido perde acesso IMEDIATAMENTE (403)",
           f"veio {r.status_code}: {r.text[:100]}")


def teste_renovar_rota(cli, ativo) -> None:
    secao("9. POST /auth/renovar")

    bom = security.criar_access_token(ativo.id)
    r = cli.post("/api/v1/auth/renovar", headers={"Authorization": f"Bearer {bom}"})
    checar(r.status_code == 200, "renovar com token valido devolve 200", r.text[:120])
    if r.status_code == 200:
        p = security.decodificar_token(r.json()["access_token"])
        checar(p["sub"] == str(ativo.id), "o token renovado continua sendo do mesmo usuario")

    r = cli.post("/api/v1/auth/renovar")
    checar(r.status_code == 401, "renovar sem token devolve 401", f"veio {r.status_code}")

    velho = security.criar_access_token(
        ativo.id,
        inicio_sessao=datetime.now(timezone.utc)
        - timedelta(hours=security.SESSAO_MAXIMA_HORAS + 1),
    )
    r = cli.post("/api/v1/auth/renovar", headers={"Authorization": f"Bearer {velho}"})
    checar(r.status_code == 401,
           "sessao alem do teto nao renova pela rota (401)", f"veio {r.status_code}")
    checar("sess" in r.text.lower(),
           "a resposta explica que foi a SESSAO que acabou, nao a credencial",
           r.text[:120])


# ---------------------------------------------------------------------------
# 10. Cabecalhos de defesa (SEG-4)
# ---------------------------------------------------------------------------
def teste_cabecalhos(cli, ativo) -> None:
    secao("10. Cabecalhos de defesa (SEG-4)")

    respostas = {
        "200 do login": _login(cli, EMAIL_ATIVO, SENHA),
        "401 sem token": cli.get(_ROTA_PROTEGIDA),
        "pagina da tela (/)": cli.get("/"),
    }
    for rotulo, r in respostas.items():
        csp = r.headers.get("Content-Security-Policy", "")
        checar("default-src 'self'" in csp,
               f"CSP presente na resposta: {rotulo}", f"veio {csp[:80]!r}")
        checar(r.headers.get("X-Content-Type-Options") == "nosniff",
               f"nosniff presente: {rotulo}")
        checar(r.headers.get("X-Frame-Options") == "DENY",
               f"X-Frame-Options: DENY presente: {rotulo}")
        checar(r.headers.get("Referrer-Policy") == "no-referrer",
               f"Referrer-Policy presente: {rotulo}")

    csp = respostas["pagina da tela (/)"].headers["Content-Security-Policy"]
    checar("connect-src 'self'" in csp,
           "connect-src 'self': um XSS nao consegue mandar o token do "
           "localStorage para fora", csp)
    checar("frame-ancestors 'none'" in csp, "frame-ancestors 'none' (clickjacking)")
    checar("base-uri 'self'" in csp,
           "base-uri 'self': um `<base>` injetado nao sequestra as URLs relativas")
    checar("form-action 'self'" in csp,
           "form-action 'self': se o JS cair, o form nativo ainda posta para casa")
    checar("object-src 'none'" in csp, "object-src 'none'")

    # A divida foi QUITADA em 2026-08-04 (SEG-7): o JS saiu para
    # `/static/app.js` e `script-src` virou `'self'`. Ate 2026-08-03 esta
    # verificacao exigia o contrario — que o `'unsafe-inline'` estivesse
    # presente —, porque era a escolha deliberada da epoca e o teste existia
    # para ela nao ser desfeita por acidente. Agora ela guarda o outro lado, e e
    # a assercao mais importante deste bloco: `'unsafe-inline'` em `script-src`
    # autoriza `<img src=x onerror=...>`, que e a forma exata do payload do
    # achado A.1. Com ele fora, a CSP passa a impedir a EXECUCAO do XSS, nao
    # apenas o que ele faria depois.
    checar("script-src 'self'" in csp and "script-src 'self' 'unsafe-inline'" not in csp,
           "script-src 'self' SEM 'unsafe-inline' — a CSP impede o payload do A.1",
           csp)
    # `style-src` continua com o inline, e isso e proposital: sobraram um bloco
    # `<style>` e dois atributos `style=`. CSS injetado nao executa codigo, e a
    # divida esta declarada no modulo. O teste fixa o estado para a diferenca
    # entre as duas diretivas nao ser lida como esquecimento.
    checar("style-src 'self' 'unsafe-inline'" in csp,
           "style-src ainda aceita inline (divida menor, declarada)")
    checar("default-src 'self';" in csp or csp.endswith("default-src 'self'"),
           "`default-src` continua so 'self' — o unsafe-inline nao vazou para ele",
           csp)

    # A CSP da documentacao e OUTRA de proposito: Swagger/ReDoc vem de CDN.
    politica_app = mod_cabecalhos.politica_csp("/")
    politica_docs = mod_cabecalhos.politica_csp("/docs")
    checar(politica_docs != politica_app,
           "a documentacao interativa tem politica propria (Swagger vem de CDN)")
    checar("cdn.jsdelivr.net" in politica_docs,
           "a politica de /docs libera o CDN de onde o Swagger UI carrega")
    checar("cdn.jsdelivr.net" not in politica_app,
           "o CDN do Swagger NAO e liberado para o resto do sistema")

    # Divergir aqui seria silencioso nos dois sentidos: mudar `docs_url` no
    # FastAPI deixaria a tela de docs em branco; mudar so aqui liberaria CDN
    # num caminho que nao e mais o da documentacao.
    esperados = {c for c in (app.docs_url, app.redoc_url,
                             app.swagger_ui_oauth2_redirect_url) if c}
    checar(esperados == set(mod_cabecalhos.CAMINHOS_DOCS),
           "CAMINHOS_DOCS bate com o que o FastAPI publica como documentacao",
           f"{sorted(esperados)} vs {sorted(mod_cabecalhos.CAMINHOS_DOCS)}")

    # HSTS so faz sentido sobre TLS. Hoje nao ha TLS (SEG-6), entao ele nunca
    # sai — e emitir por engano trancaria um dominio inteiro em HTTPS.
    checar("Strict-Transport-Security" not in respostas["200 do login"].headers,
           "HSTS nao e emitido por HTTP (seria ignorado e, num dominio real, perigoso)")
    checar("Strict-Transport-Security" in mod_cabecalhos.cabecalhos_de_seguranca("/", "https"),
           "HSTS passa a ser emitido assim que a requisicao chegar por HTTPS")
    checar("X-XSS-Protection" not in respostas["200 do login"].headers,
           "o filtro legado X-XSS-Protection NAO e enviado (removido dos navegadores)")


# ---------------------------------------------------------------------------
def teste_troca_de_senha(db, cli, ativo) -> None:
    """
    POST /auth/senha — a pessoa troca a PROPRIA senha (2026-08-27).

    Ate esta data a senha so podia ser definida por um administrador: ele
    escolhia, conhecia, e ela ficava assim. Num sistema exposto na internet
    isso e o elo mais fraco, e o achado N.5 mostrou onde essas senhas param.

    O que esta secao trava, e cada uma responde a uma forma de errar:

    - **a senha atual e exigida mesmo com token valido.** Sem isso, um token
      roubado viraria tomada de conta PERMANENTE — o atacante troca a senha e
      o dono perde o acesso. E o risco que o M20 discute, e a exigencia e o
      que impede o token sozinho de bastar;
    - **a senha nova de verdade passa a valer, e a antiga PARA de valer.** Sao
      duas afirmacoes, e a segunda e a que pega o defeito silencioso: gravar o
      hash novo sem invalidar o antigo daria um sistema com duas senhas boas;
    - **a regra de tamanho e a MESMA da tela de Cadastro**;
    - **trocar por uma senha igual a atual e recusado** — seria aceito sem
      mudar nada, dando a quem trocou a impressao de ter trocado;
    - **a senha nunca aparece na trilha de auditoria**, nem quando a troca e
      recusada.
    """
    secao("9. POST /auth/senha — trocar a propria senha")

    from app.db.models import LogAuditoria

    nova = "OutraSenhaLonga!77-tambem-nao-vaza"
    token = _login(cli, EMAIL_ATIVO, SENHA).json()["access_token"]
    cab = {"Authorization": f"Bearer {token}"}

    # 9a. Sem estar logado, nao ha o que trocar.
    r = cli.post("/api/v1/auth/senha",
                 json={"senha_atual": SENHA, "senha_nova": nova})
    checar(r.status_code == 401,
           "sem token, a troca e recusada com 401", f"veio {r.status_code}")

    # 9b. Com token valido mas senha atual ERRADA: recusa.
    #     E a trava contra token roubado virar tomada de conta permanente.
    r = cli.post("/api/v1/auth/senha", headers=cab,
                 json={"senha_atual": "nao-e-a-senha", "senha_nova": nova})
    checar(r.status_code == 422,
           "token valido NAO basta: a senha atual e exigida — senao um token "
           "roubado trocaria a senha e o dono perderia a conta",
           f"veio {r.status_code}")
    checar(r.status_code != 401,
           "e a recusa NAO e 401 — o helper api() da tela desloga em "
           "qualquer 401, entao errar a senha atual expulsaria a pessoa "
           "do sistema, o que pareceria defeito e ensinaria a nao usar "
           "a funcao",
           f"veio {r.status_code}")
    checar(_login(cli, EMAIL_ATIVO, SENHA).status_code == 200,
           "e a senha continua sendo a antiga depois da recusa")

    # 9c. Senha curta: mesma regra da tela de Cadastro.
    r = cli.post("/api/v1/auth/senha", headers=cab,
                 json={"senha_atual": SENHA, "senha_nova": "curta"})
    checar(r.status_code == 422,
           "senha nova curta e recusada (mesma regra do Cadastro)",
           f"veio {r.status_code}")

    # 9d. Senha igual a atual: recusada, para nao fingir que trocou.
    r = cli.post("/api/v1/auth/senha", headers=cab,
                 json={"senha_atual": SENHA, "senha_nova": SENHA})
    checar(r.status_code == 422,
           "trocar por uma senha IGUAL a atual e recusado — seria aceito sem "
           "mudar nada, e quem trocou acharia que trocou",
           f"veio {r.status_code}")

    # 9e. A troca de verdade.
    r = cli.post("/api/v1/auth/senha", headers=cab,
                 json={"senha_atual": SENHA, "senha_nova": nova})
    checar(r.status_code == 204,
           "a troca legitima responde 204", f"veio {r.status_code}: {r.text[:120]}")
    checar(_login(cli, EMAIL_ATIVO, nova).status_code == 200,
           "a senha NOVA passa a valer no login")
    checar(_login(cli, EMAIL_ATIVO, SENHA).status_code == 401,
           "e a senha ANTIGA para de valer — gravar o hash novo sem invalidar "
           "o antigo daria duas senhas boas, e nenhum teste de 'a nova "
           "funciona' pegaria isso")

    # 9f. A trilha registra o ato, e nunca o valor.
    logs = db.query(LogAuditoria).all()
    textos = " | ".join((l.detalhe or "") for l in logs)
    checar(any("senha trocada pelo proprio usuario" in (l.detalhe or "")
               for l in logs),
           "a troca entra na trilha de auditoria")
    checar(any("RECUSADA" in (l.detalhe or "") for l in logs),
           "e a TENTATIVA recusada tambem — num usuario ja autenticado, isso e "
           "sinal de sessao alheia, e so serve se estiver registrado")
    checar(nova not in textos and SENHA not in textos,
           "nenhuma das senhas aparece na trilha", textos[:200])

    # 9g. A TELA chama o endpoint.
    #
    # Sem esta verificacao, tudo acima fica verde com a funcao inalcancavel
    # para quem usa o sistema — o defeito predileto deste projeto: o
    # `progresso.tocar()` sem chamador, o `REVISAO_REPROCESSAR` orfao no enum,
    # e o `GET /revisoes` que existia desde o inicio e a tela nunca chamou, o
    # que custou uma revisao dada como "perdida". Asercao de API nenhuma pega
    # isso: cada peca passa, e o que falta e a ligacao.
    import re as _re

    caminho_js = os.path.join(RAIZ, "app", "static", "app.js")
    with open(caminho_js, encoding="utf-8") as f:
        js = f.read()
    checar(bool(_re.search(r"""['"]/auth/senha['"]""", js)),
           "o app.js CHAMA /auth/senha — endpoint sem chamador nao aparece "
           "em verificacao de API nenhuma")
    caminho_html = os.path.join(RAIZ, "app", "static", "index.html")
    with open(caminho_html, encoding="utf-8") as f:
        html = f.read()
    checar('id="form-minha-senha"' in html and 'id="btn-minha-senha"' in html,
           "e a tela tem o botao e o formulario que levam ate ele")

    # Devolve o estado, para as secoes seguintes nao herdarem a senha nova.
    cli.post("/api/v1/auth/senha",
             headers={"Authorization":
                      f"Bearer {_login(cli, EMAIL_ATIVO, nova).json()['access_token']}"},
             json={"senha_atual": nova, "senha_nova": SENHA})


def teste_sessao_revogavel(db, cli, ativo) -> None:
    """
    EST-1 (2026-09-01): derrubar sessao aberta passou a existir.

    Ate esta data a UNICA alavanca contra um token vazado era desativar a
    conta: funciona (o `Usuario` e relido do banco a cada requisicao) e
    derruba a pessoa junto com o atacante. Trocar a senha nao derrubava nada
    — o proprio `POST /auth/senha` declarava isso na docstring desde 27/08.
    Numa conta comprometida, "troque a senha" e o primeiro conselho que
    qualquer um da, e ele nao alcancava quem ja estava dentro.

    **O relogio e CONTROLADO aqui, e nao esperado.** A primeira versao desta
    secao fazia login de verdade e dormia entre um e outro, e era flake por
    construcao: o `sli` do token e epoch INTEIRO e o corte tem
    microssegundos, entao o resultado dependia da fracao de segundo em que a
    execucao caiu. Teste que as vezes passa nao prova nada e ensina a
    reexecutar ate ficar verde. Os tokens sao emitidos com `inicio_sessao`
    explicito, que e o parametro que o proprio `criar_access_token` ja
    aceita.

    A parte de Admin (o endpoint de revogacao, a redefinicao de senha por
    terceiro e a trilha) fica no `testar_admin`, que tem cliente autenticado
    como AdminGlobal — aqui `ativo` e um usuario comum, e as rotas de Admin
    devolveriam 403 medindo permissao em vez de revogacao.
    """
    secao("10. EST-1 — derrubar sessao aberta")

    from datetime import datetime, timedelta, timezone
    from app.db.models import Usuario

    def token_de_sessao(iniciada_em):
        return security.criar_access_token(ativo.id, inicio_sessao=iniciada_em)

    def entra(token):
        return cli.get("/api/v1/revisoes",
                       headers={"Authorization": f"Bearer {token}"}).status_code

    corte = datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc)
    antes = token_de_sessao(corte - timedelta(minutes=5))
    depois = token_de_sessao(corte + timedelta(minutes=5))

    u = db.get(Usuario, ativo.id)
    u.sessoes_revogadas_em = None
    db.commit()
    checar(entra(antes) == 200 and entra(depois) == 200,
           "sem revogacao, as duas sessoes entram — nulo e AUSENCIA de "
           "revogacao, nao 'revogado em 1970'")

    u = db.get(Usuario, ativo.id)
    u.sessoes_revogadas_em = corte
    db.commit()

    checar(entra(antes) == 401,
           "a sessao anterior ao corte e recusada com 401",
           f"veio {entra(antes)}")
    checar(entra(depois) == 200,
           "e a POSTERIOR continua entrando — sem esta metade, um `raise` "
           "incondicional passaria na de cima",
           f"veio {entra(depois)}")

    # A asercao mais importante: renovar mantem o `sli` e emite `iat` novo.
    # Um corte por `iat` deixaria o atacante renovar e seguir dentro.
    r = cli.post("/api/v1/auth/renovar",
                 headers={"Authorization": f"Bearer {antes}"})
    checar(r.status_code == 401,
           "RENOVAR nao ressuscita a sessao revogada — a renovacao mantem o "
           "`sli` e emite `iat` novo, entao um corte por `iat` deixaria o "
           "atacante dentro", f"veio {r.status_code}")

    # Token sem `sli` nem `iat`: RECUSADO quando ha revogacao. Nao poder
    # datar a sessao nao e o mesmo que ela ser posterior ao corte.
    payload_cru = {"sub": str(ativo.id),
                   "exp": datetime.now(timezone.utc) + timedelta(minutes=30)}
    mudo = jwt.encode(payload_cru, security.SECRET_KEY,
                      algorithm=security.ALGORITHM)
    checar(entra(mudo) == 401,
           "token que nao diz quando a sessao comecou e RECUSADO enquanto "
           "houver revogacao — nao poder datar nao e ser posterior",
           f"veio {entra(mudo)}")
    u = db.get(Usuario, ativo.id)
    u.sessoes_revogadas_em = None
    db.commit()
    checar(entra(mudo) == 200,
           "e volta a ser aceito quando nao ha revogacao — senao a regra "
           "estaria barrando token legitimo o tempo todo",
           f"veio {entra(mudo)}")

    # --- A troca da PROPRIA senha derruba as outras e mantem a sua --------
    u = db.get(Usuario, ativo.id)
    u.senha_hash = security.gerar_hash_senha(SENHA)
    u.sessoes_revogadas_em = None
    db.commit()

    agora = datetime.now(timezone.utc)
    outra = token_de_sessao(agora - timedelta(hours=2))
    minha = token_de_sessao(agora)

    outra_senha = "SenhaTrocadaPeloEST1!2026"
    r = cli.post("/api/v1/auth/senha",
                 headers={"Authorization": f"Bearer {minha}"},
                 json={"senha_atual": SENHA, "senha_nova": outra_senha})
    checar(r.status_code == 204, "a troca da propria senha e aceita",
           f"veio {r.status_code}: {r.text[:120]}")

    checar(entra(outra) == 401,
           "e DERRUBA a sessao aberta duas horas antes — ate 2026-09-01 nao "
           "derrubava nenhuma, e a docstring do endpoint dizia isso",
           f"veio {entra(outra)}")
    checar(entra(minha) == 200,
           "e MANTEM a sessao de quem trocou — derruba-la deslogaria quem "
           "trocou, o que parece defeito e ensina a nao usar a funcao",
           f"veio {entra(minha)}")

    u = db.get(Usuario, ativo.id)
    checar(u.sessoes_revogadas_em is not None,
           "e a revogacao ficou GRAVADA — sem coluna preenchida o efeito "
           "morreria no fim da requisicao")

    # Restaura: as secoes seguintes nao herdam senha nem revogacao daqui.
    u.sessoes_revogadas_em = None
    u.senha_hash = security.gerar_hash_senha(SENHA)
    db.commit()


def main() -> int:
    print("=" * 70)
    print("PORTAO DE ENTRADA: LOGIN, TOKEN E CABECALHOS — CUSTO ZERO")
    print("=" * 70)

    db, cli, ativo, inativo = montar()

    # O limitador real fala com o Redis, que existe na maquina de quem programa
    # e nao existe na CI. Substituido por um dublê permissivo para que a secao
    # de login tenha o MESMO resultado nos dois lugares; o limitador de verdade
    # e testado nas secoes 6 e 7.
    permitir_original = auth_router.rate_limit_permitir
    auth_router.rate_limit_permitir = lambda *a, **k: True
    try:
        teste_hash()
        teste_token()
        teste_renovacao()
        teste_login(db, cli, ativo, inativo)
        teste_senha_fora_do_log(cli)
        teste_rate_limit_funcao()
        teste_rate_limit_rota(cli)
        teste_rota_protegida(cli, ativo, inativo)
        teste_renovar_rota(cli, ativo)
        teste_cabecalhos(cli, ativo)
        teste_troca_de_senha(db, cli, ativo)
        teste_sessao_revogavel(db, cli, ativo)
    finally:
        auth_router.rate_limit_permitir = permitir_original
        app.dependency_overrides.clear()
        db.close()

    print()
    print("=" * 70)
    if _falhas:
        print(f"{len(_falhas)} FALHA(S) de {_ok + len(_falhas)} verificacoes:")
        for f in _falhas:
            print(f"  - {f}")
        print("=" * 70)
        return 1
    print(f"TODAS AS {_ok} VERIFICACOES PASSARAM.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
