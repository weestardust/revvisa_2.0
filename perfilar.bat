@echo off
title RAIO-X DO PACOTE SCORM
cd /d "%~dp0"

echo ======================================================================
echo  RAIO-X DO PACOTE SCORM
echo  Analisa o pacote sem chamar a IA (nao gasta nada da sua conta).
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

REM Se o usuario arrastou arquivos para cima do .bat, eles chegam como
REM argumentos e sao repassados todos de uma vez com %*.
if "%~1"=="" goto PEDIR_CAMINHO

python -m scripts.perfilar %*
goto FIM

:PEDIR_CAMINHO
echo Nenhum arquivo foi arrastado para este atalho.
echo.
echo Voce pode:
echo   a) fechar esta janela e ARRASTAR o arquivo .zip para cima de perfilar.bat
echo   b) ou colar o caminho do arquivo abaixo
echo.
echo Dica para copiar o caminho: no Explorador de Arquivos, segure SHIFT,
echo clique com o botao direito no arquivo e escolha "Copiar como caminho".
echo.
set /p ALVO="Cole o caminho aqui e pressione Enter: "
if "%ALVO%"=="" goto FIM
python -m scripts.perfilar %ALVO%

:FIM
echo.
echo ======================================================================
pause
