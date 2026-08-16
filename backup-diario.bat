@echo off
rem M8 parcial — alvo do Agendador de Tarefas (criado por: python -m scripts.agendar --aplicar).
rem Copia verificada do banco + copia externa se BACKUP_DIR_EXTERNO estiver no .env.
rem O log e a unica janela para uma tarefa que roda as 3h; por isso o anexo com carimbo.
cd /d "%~dp0"
if not exist "C:\revvo-dados\logs" mkdir "C:\revvo-dados\logs"
echo. >> "C:\revvo-dados\logs\backup.log"
echo ===== %date% %time% ===== >> "C:\revvo-dados\logs\backup.log"
".venv\Scripts\python.exe" -m scripts.backup %* >> "C:\revvo-dados\logs\backup.log" 2>&1
