@echo off
REM ---------------------------------------------------------------------------
REM Gera RESUMO-E-CUSTOS.pdf a partir de RESUMO-E-CUSTOS.html
REM
REM Por que Edge em modo headless e nao uma biblioteca de PDF:
REM   o projeto e 100%% Python e sem dependencia nova (mesma disciplina do
REM   PPTX/DOCX e do gerador de CSS). reportlab/weasyprint dariam um PDF com
REM   layout DIFERENTE do da pagina; o Edge imprime exatamente o que a folha de
REM   estilo `@media print` do proprio HTML manda, entao pagina e PDF nao
REM   divergem. E o Edge ja vem no Windows.
REM
REM Editou o texto? Edite o .html (fonte do PDF) e rode isto de novo.
REM O .md continua sendo a versao de leitura no repositorio — mantenha os dois
REM em dia, sao o mesmo conteudo em formatos diferentes.
REM ---------------------------------------------------------------------------
setlocal

set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  echo ERRO: Microsoft Edge nao encontrado.
  echo Alternativa: abra RESUMO-E-CUSTOS.html no navegador e use Ctrl+P ^> Salvar como PDF.
  exit /b 1
)

set "ORIGEM=%~dp0RESUMO-E-CUSTOS.html"
set "DESTINO=%~dp0RESUMO-E-CUSTOS.pdf"

if exist "%DESTINO%" del /q "%DESTINO%"

echo Gerando PDF...
"%EDGE%" --headless --disable-gpu --no-pdf-header-footer --print-to-pdf="%DESTINO%" "file:///%ORIGEM:\=/%"

timeout /t 3 /nobreak >nul
if exist "%DESTINO%" (
  echo OK: RESUMO-E-CUSTOS.pdf gerado.
) else (
  echo FALHOU: o PDF nao foi criado.
  exit /b 1
)
endlocal
