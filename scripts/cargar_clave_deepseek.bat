@echo off
REM Doble clic aca despues de poner DEEPSEEK_API_KEY=sk-... en el .env de esta PC.
REM Copia la clave al VPS y verifica con DeepSeek que la acepte y que haya saldo.
powershell -ExecutionPolicy Bypass -File "%~dp0cargar_clave_deepseek.ps1"
pause
