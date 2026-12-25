@echo off
REM Doble clic aca para bajar un backup completo de la base del VPS.
REM Guarda en backups\ y conserva los ultimos 10.
powershell -ExecutionPolicy Bypass -File "%~dp0backup_vps.ps1"
pause
