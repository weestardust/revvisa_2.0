@echo off
rem M6 — alvo do Agendador de Tarefas (criado por: python -m scripts.agendar --aplicar).
rem SEM argumento roda em MODO RELATORIO: lista as revisoes `Pendente` orfas e
rem NAO re-enfileira nenhuma. Re-enfileirar (--aplicar) so entra pela recriacao
rem da tarefa com `python -m scripts.agendar --aplicar --reconciliar-aplicar`,
rem por decisao do responsavel. Este arquivo NUNCA fixa --aplicar.
rem
rem A ASSIMETRIA CONTRA A LIMPEZA, e ela importa para quem for decidir: o modo
rem relatorio da limpeza e gratuito (nada e apagado, nada se perde). Aqui NAO
rem e: enquanto isto ficar em relatorio, a revisao orfa continua morrendo no
rem watchdog de 45 min com "envie o arquivo de novo", e o reenvio custa uma
rem revisao paga inteira. O modo seguro de um nao e o modo seguro do outro.
cd /d "%~dp0"
if not exist "C:\revvo-dados\logs" mkdir "C:\revvo-dados\logs"
echo. >> "C:\revvo-dados\logs\reconciliar.log"
echo ===== %date% %time% ===== >> "C:\revvo-dados\logs\reconciliar.log"
".venv\Scripts\python.exe" -m scripts.reconciliar %* >> "C:\revvo-dados\logs\reconciliar.log" 2>&1
