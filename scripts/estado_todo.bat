@echo off
REM Doble clic aca para ver que esta andando. No levanta ni toca nada.
powershell -ExecutionPolicy Bypass -File "%~dp0levantar_todo.ps1" -SoloMirar
pause
