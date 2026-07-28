@echo off
title JANELA 1 - API (uvicorn)
cd /d "%~dp0"

echo ======================================================================
echo  JANELA 1 - API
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

echo Iniciando a API... quando aparecer "Application startup complete",
echo abra no navegador:  http://127.0.0.1:8000/docs
echo.
echo (Para parar: Ctrl+C)
echo.

uvicorn app.main:app --reload

echo.
echo ======================================================================
echo  A API foi encerrada. Se houve erro, a mensagem esta acima.
echo ======================================================================
pause
