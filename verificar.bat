@echo off
title VERIFICAR AMBIENTE
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
    echo ERRO: ambiente virtual nao encontrado.
    echo Rode primeiro:  python -m venv .venv
    echo.
    pause
    exit /b 1
)

call ".venv\Scripts\activate.bat"
python -m scripts.verificar

pause
