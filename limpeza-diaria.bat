@echo off
rem M12 — alvo do Agendador de Tarefas (criado por: python -m scripts.agendar --aplicar).
rem SEM argumento roda em MODO RELATORIO: registra o que apagaria e nao apaga nada.
rem O modo que APAGA (--aplicar) so entra pela recriacao da tarefa com
rem `python -m scripts.agendar --aplicar --limpeza-aplicar`, por decisao do
rem responsavel depois da semana de relatorios. Este arquivo NUNCA fixa --aplicar.
cd /d "%~dp0"
if not exist "C:\revvo-dados\logs" mkdir "C:\revvo-dados\logs"
echo. >> "C:\revvo-dados\logs\limpeza.log"
echo ===== %date% %time% ===== >> "C:\revvo-dados\logs\limpeza.log"
".venv\Scripts\python.exe" -m scripts.limpeza %* >> "C:\revvo-dados\logs\limpeza.log" 2>&1
