# Reprodutibilidade do ambiente Python

> Auditoria de **2026-08-15** (Etapa 10). **Nenhuma biblioteca foi atualizada** — o roteiro
> pedia reproduzir o ambiente conhecido primeiro, e é o que foi feito.
> Ambiente de referência: **Python 3.12.10**, 58 pacotes, Windows 11.

## 1. O teste que decide: instalação limpa funciona?

**Sim.** Criei um `venv` novo, instalei `pip install -r requirements.txt`, clonei o
repositório numa pasta separada (sem `.env`, sem banco — como a CI) e rodei a suíte:
**32 de 32 verdes**.

Então o problema desta etapa **não é defeito, é risco** — e ele tem número:

| Pacote | Neste ambiente | Instalação limpa do mesmo dia |
|---|---|---|
| `fastapi` | 0.140.13 | **0.141.1** |
| `starlette` | 1.3.1 | **1.6.0** |
| `uvicorn` | 0.51.0 | **0.52.3** |
| `websockets` | 16.1.1 | **17.0.1** |
| `anthropic` | 0.120.2 | **0.122.0** |
| `sqlalchemy` | 2.0.51 | **2.0.52** |
| `redis` | 8.0.1 | **8.1.0** |
| `alembic` | 1.18.5 | **1.19.1** |
| `httpx` · `pydantic` · `celery` · `openpyxl` · `Pillow` · `spylls` · `bcrypt` | iguais | iguais |

**8 dos 15 principais vieram diferentes**, no mesmo dia, porque todo limite é `>=`. A suíte
passou nos dois — hoje. Amanhã é sorteio.

**Por que isso importa mais aqui do que na média dos projetos:** a comparação v1 × v2 mediu
2,2 pontos de diferença com 6 a 9 pontos de ruído. Trocar a biblioteca do cliente de IA no
meio de uma série de medições tornaria os números incomparáveis, e **ninguém saberia dizer
se a diferença veio do prompt ou da versão do SDK**.

## 2. Quatro dependências diretas que chegavam de carona

Levantadas pela árvore sintática de `app/` e `scripts/` — o que o código **importa**, contra
o que o `requirements.txt` **declara**:

| Pacote | Arquivos que importam | Quem trazia | Risco |
|---|---|---|---|
| `httpx` | **5** — Gemini, OpenAI, renderizador, baixador | `anthropic` | a Anthropic troca de cliente HTTP e três funcionalidades caem |
| `websockets` | 2 — renderizador (CDP) | **extra** de `uvicorn[standard]` | instalar `uvicorn` sem `[standard]` deixa a captura de tela sem transporte |
| `pydantic` | 5 — schemas dos routers | `fastapi` | API pública usada direto |
| `starlette` | 1 — middleware ASGI (SEG-4) | `fastapi` | idem |

**Declarados em `requirements.txt` nesta rodada, sem mudar nenhuma versão** — são os mesmos
mínimos que o ambiente já atendia, agora ditos em voz alta.

O `websockets` é o caso que melhor mostra o problema: **a captura de tela do produto dependia
de um opcional de um pacote de servidor web**. Nada dizia isso, e nada quebraria até o dia
em que alguém instalasse diferente — aí o erro apareceria como falha de renderização, longe
da causa.

## 3. Driver PostgreSQL: ausente, e a ausência agora está escrita

`psycopg`, `psycopg2` e `asyncpg` — os três conferidos, **os três ausentes**. O
`.env.example` documenta Postgres como destino e a §6c do plano trata da migração, mas
migrar hoje pararia na primeira conexão.

Não entra como obrigatório (instalar driver de banco que ninguém usa custa build no Windows
e não compra nada), e passou a estar **registrado no próprio `requirements.txt`** com o
comando de instalação — porque é ali que alguém vai procurar no dia do deploy, não no plano.

## 4. O lock

`requirements.lock` — `pip freeze` do ambiente que produziu as medições desta semana: a
baseline do prompt v1, o experimento de lote (US$ 7,15) e a comparação v1 × v2 (US$ 2,28).

```
pip install -r requirements.lock     # reproduz o ambiente exato
pip install -r requirements.txt      # instala o que o projeto pede
```

Os dois arquivos respondem perguntas diferentes: o `.txt` diz **o que o projeto precisa**, o
`.lock` diz **o que ele recebeu no dia em que os números foram medidos**. Regerar o lock é
ato deliberado, depois de uma atualização de família, com a suíte verde — nunca em massa.

## 5. Separação proposta — e por que `requirements-dev.txt` NÃO foi criado

O roteiro pedia separar produção de desenvolvimento. **Medido: não há o que separar.**
Comparei o `pip freeze` deste ambiente com o da instalação limpa — **58 pacotes nos dois,
zero diferença**. Não há `pytest`, `black`, `ruff` ou qualquer ferramenta de
desenvolvimento instalada.

O motivo é uma decisão antiga do projeto: as verificações são **scripts próprios** que usam
as mesmas bibliotecas da aplicação (`TestClient` do FastAPI, `openpyxl`, dublês escritos à
mão). Criar um `requirements-dev.txt` vazio seria cerimônia — o arquivo existiria para
documentar que não existe nada nele.

Fica registrado o critério para o dia em que mudar: **a primeira ferramenta que só o teste
usar** (um `pytest`, um `ruff`) nasce no `requirements-dev.txt`, e não no de produção.

## 6. Licenças e vulnerabilidades — declarado como não coberto

Nenhuma das duas foi verificada nesta rodada, e não vou fingir que foram:

- **licenças**: nada varreu os 58 pacotes. O que se sabe é do que foi decidido caso a caso —
  o dicionário VERO é LGPLv3 + MPL (versionado em `app/data/hunspell/`, com atribuição
  escrita) e o `spylls` foi escolhido por ser Python puro. Uma varredura completa exige
  ferramenta (`pip-licenses`) e é trabalho de outra rodada;
- **vulnerabilidades conhecidas**: `pip-audit` não está instalado nem foi executado. Como o
  sistema não é exposto à internet hoje (roda em `127.0.0.1`), o risco é menor que num
  serviço público — mas isso é justificativa para a ordem, não para a ausência.

`pip check` não encontrou conflito de dependências.

## 7. Windows hoje, Linux depois

Duas dependências que hoje passam despercebidas e mudam de forma no Linux:

- **`bcrypt<4.1`** é o único pino real, e tem motivo escrito: `passlib` 1.7.4 não lê a versão
  do `bcrypt` ≥ 4.1 e emite erro no startup. É a prova de que pino com justificativa vale —
  e de que sem lock esse tipo de incompatibilidade volta;
- **Edge/Chromium**: o renderizador e a verificação de acessibilidade dependem de um
  navegador instalado no sistema, não de pacote Python. Na CI isso já custou uma lição
  (CI-1): o runner ganhou Edge e a condição de pulo caducou. Num Linux de produção, o
  navegador precisa entrar na imagem — e é onde `--no-sandbox` deixa de ser detalhe.

## 8. Ordem proposta para atualizar — nada executado

Uma família por rodada, com a suíte verde entre elas, e o lock regerado só no fim de cada:

| Ordem | Família | Por que nessa posição | Risco |
|---|---|---|---|
| 1 | `pip` (26.1.2 → 26.2.1) | só ferramenta, não afeta o produto | nenhum |
| 2 | `anthropic` | é o SDK que fala com o provedor pago; atualizar **fora** de uma série de medições | médio — pode mudar formato de resposta |
| 3 | `fastapi` + `starlette` + `uvicorn` | andam juntos; o middleware do SEG-4 depende do contrato ASGI | médio |
| 4 | `sqlalchemy` + `alembic` | mexem com migração; testar `upgrade`/`downgrade` numa cópia | médio |
| 5 | `passlib` + `bcrypt` | **só com o pino resolvido**; é o par que já quebrou o startup uma vez | alto |

**Regra que fica:** não atualizar nada durante uma série de medições de qualidade. O ambiente
é uma das variáveis, e a v3.6 já mostrou o que acontece quando duas variáveis andam juntas.
