@echo off
REM Doble clic aca para abrir el tablero del bot.
REM Levanta el tunel al VPS, arranca Grafana y abre el navegador.
REM Es idempotente: si ya esta todo arriba, no duplica nada.
powershell -ExecutionPolicy Bypass -File "%~dp0ver_tablero.ps1"
if errorlevel 1 pause
