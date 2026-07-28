@echo off
title JANELA 2 - WORKER (celery)
cd /d "%~dp0"

echo ======================================================================
echo  JANELA 2 - WORKER
echo  E aqui que o processamento do SCORM acontece e aparece na tela.
echo  Deixe esta janela ABERTA enquanto usar o sistema.
echo ======================================================================
echo.

if not exist ".venv\Scripts\activate.bat" (
    echo ERRO: ambiente virtual nao encontrado.
    echo Rode primeiro:  python -m venv .venv
    echo.
    pause
    exit /b 1
)

call ".venv\Scripts\activate.bat"

echo Iniciando o worker... quando aparecer "celery@... ready.",
echo esta pronto para receber os uploads.
echo.
echo (Para parar: Ctrl+C)
echo.

REM --pool=solo e OBRIGATORIO no Windows: o modo padrao do Celery usa um
REM recurso do Linux que nao existe aqui, e o worker aceitaria a tarefa sem
REM nunca executa-la. Em producao (Linux) este parametro sai.
celery -A app.core.celery_app.celery_app worker --loglevel=info --pool=solo

echo.
echo ======================================================================
echo  O worker foi encerrado. Se houve erro, a mensagem esta acima.
echo ======================================================================
pause
