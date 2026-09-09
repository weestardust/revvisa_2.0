@echo off
REM ---------------------------------------------------------------------------
REM Gera os PDFs de docs\produto a partir dos respectivos .html
REM   RESUMO-E-CUSTOS.html            -> RESUMO-E-CUSTOS.pdf
REM   COMPARATIVO-PROVEDORES-IA.html  -> COMPARATIVO-PROVEDORES-IA.pdf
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
REM Documento novo? Acrescente o nome (sem extensao) na lista do `for` abaixo.
REM ---------------------------------------------------------------------------
setlocal enabledelayedexpansion

set "EDGE=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" (
  echo ERRO: Microsoft Edge nao encontrado.
  echo Alternativa: abra o .html em docs\produto no navegador e use Ctrl+P.
  exit /b 1
)

set FALHOU=0
for %%N in (RESUMO-E-CUSTOS COMPARATIVO-PROVEDORES-IA PEDIDO-INFRA-KINDER TUTORIAL-DO-REVISOR) do (
  set "ORIGEM=%~dp0docs\produto\%%N.html"
  set "DESTINO=%~dp0docs\produto\%%N.pdf"

  REM O Edge nao sobrescreve arquivo aberto em outro programa. Apagar antes
  REM transforma "PDF aberto no leitor" num erro claro, em vez de um PDF
  REM velho que parece novo.
  if exist "!DESTINO!" (
    del /q "!DESTINO!" 2>nul
    if exist "!DESTINO!" (
      echo ERRO: %%N.pdf esta aberto em outro programa. Feche o leitor.
      set FALHOU=1
    )
  )
  if not exist "!DESTINO!" (
    echo Gerando %%N.pdf...
    "%EDGE%" --headless --disable-gpu --no-pdf-header-footer --print-to-pdf="!DESTINO!" "file:///!ORIGEM:\=/!" >nul 2>&1

    REM `timeout` precisa de console interativo: chamado por script ele falha
    REM com "nao ha suporte para o redirecionamento de entrada". `ping` e o
    REM equivalente portatil que nao depende de entrada.
    ping -n 4 127.0.0.1 >nul
    if exist "!DESTINO!" (
      echo OK: %%N.pdf gerado.
    ) else (
      echo FALHOU: %%N.pdf nao foi criado.
      set FALHOU=1
    )
  )
)
endlocal & exit /b %FALHOU%
