"""
Pacote raiz da aplicacao de Revisao Linguistica de SCORM.

Carrega o arquivo `.env` ANTES de qualquer outro modulo do projeto.

Por que aqui: varios modulos leem `os.getenv(...)` no momento do import
(SECRET_KEY, MAX_UPLOAD_BYTES, ANTHROPIC_MODEL...). Como todo import do
projeto passa por `app.`, este arquivo e o unico ponto garantidamente
executado primeiro — em qualquer entrada (API, worker Celery ou script).
"""

from dotenv import load_dotenv

# override=False: variaveis ja definidas no ambiente tem prioridade sobre o
# .env, que e o comportamento esperado em producao (onde o .env nao existe).
load_dotenv(override=False)
