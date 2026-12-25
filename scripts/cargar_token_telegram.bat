@echo off
REM Doble clic aca despues de pegar el token nuevo de @BotFather en el .env de esta PC
REM (linea TELEGRAM_BOT_TOKEN=...). Lo verifica con Telegram, lo copia al VPS, reinicia
REM el bot si hace falta y te manda un mensaje de prueba. Para probar sin cambiar nada:
REM     scripts\cargar_token_telegram.bat -Probar
powershell -ExecutionPolicy Bypass -File "%~dp0cargar_token_telegram.ps1" %*
set RC=%ERRORLEVEL%
pause
exit /b %RC%
