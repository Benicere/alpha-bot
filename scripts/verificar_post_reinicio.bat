@echo off
REM Doble clic aca despues de reiniciar el VPS: dice OK o FALLA en cada chequeo.
REM No toca nada: solo mira por SSH.
powershell -ExecutionPolicy Bypass -File "%~dp0verificar_post_reinicio.ps1"
pause
