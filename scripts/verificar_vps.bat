@echo off
REM Doble clic aca para verificar que el VPS corre el mismo codigo que esta PC.
REM No toca nada: solo compara y avisa.
powershell -ExecutionPolicy Bypass -File "%~dp0verificar_vps.ps1"
pause
