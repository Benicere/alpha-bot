@echo off
REM Deploy al VPS con red de seguridad: tests -> backup -> subir -> verificar -> restart
cd /d "%~dp0.."
powershell -ExecutionPolicy Bypass -File "scripts\deploy_vps.ps1" %*
pause
