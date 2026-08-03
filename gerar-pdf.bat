@echo off
REM ---------------------------------------------------------------------------
REM Gera RESUMO-E-CUSTOS.pdf a partir de RESUMO-E-CUSTOS.html
REM
REM Por que Edge headless e nao uma biblioteca de PDF:
REM   o projeto e 100%% Python e sem dependencia nova (mesma disciplina do
REM   PPTX/DOCX e do gerador de CSS). reportlab/weasyprint dariam um PDF com
REM   layout DIFERENTE do da pagina; o Edge imprime exatamente o que a folha
REM   `@media print` do proprio HTML manda, entao pagina e PDF nao divergem.
REM
REM ATENCAO: este arquivo precisa de quebra de linha CRLF e texto sem acento.
REM O cmd.exe nao le .bat com quebra Unix (LF) e erra em caractere acentuado
REM conforme a pagina de codigo do console - foi assim que a primeira versao
REM quebrou, imprimindo "M nao e reconhecido".
REM
REM Editou o texto? Edite o .html (fonte do PDF) e rode isto de novo.
REM ---------------------------------------------------------------------------
setlocal

set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  echo ERRO: Microsoft Edge nao encontrado.
  echo Alternativa: abra docs\produto\RESUMO-E-CUSTOS.html no navegador e use Ctrl+P.
  exit /b 1
)

REM Documentacao toda em docs/ desde 2026-08-02 (antes era a raiz).
set "ORIGEM=%~dp0docs\produto\RESUMO-E-CUSTOS.html"
set "DESTINO=%~dp0docs\produto\RESUMO-E-CUSTOS.pdf"

REM O Edge nao sobrescreve arquivo aberto em outro programa. Apagar antes
REM transforma "PDF aberto no leitor" num erro claro, em vez de um PDF velho
REM que parece novo.
if exist "%DESTINO%" (
  del /q "%DESTINO%" 2>nul
  if exist "%DESTINO%" (
    echo ERRO: RESUMO-E-CUSTOS.pdf esta aberto em outro programa.
    echo Feche o leitor de PDF e rode de novo.
    exit /b 1
  )
)

echo Gerando PDF...
"%EDGE%" --headless --disable-gpu --no-pdf-header-footer --print-to-pdf="%DESTINO%" "file:///%ORIGEM:\=/%" >nul 2>&1

REM `timeout` precisa de console interativo: chamado por script ele falha
REM com "nao ha suporte para o redirecionamento de entrada". `ping` e o
REM equivalente portatil que nao depende de entrada.
ping -n 4 127.0.0.1 >nul
if exist "%DESTINO%" (
  echo OK: RESUMO-E-CUSTOS.pdf gerado.
) else (
  echo FALHOU: o PDF nao foi criado.
  exit /b 1
)
endlocal
