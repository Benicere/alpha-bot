@echo off
REM Doble clic aca para abrir la maqueta 3D con el chat andando.
REM Levanta el servidor local y abre Chrome. Es idempotente: si ya esta arriba,
REM solo abre la pagina. Abriendo el HTML suelto la maqueta anda, el chat no.
powershell -ExecutionPolicy Bypass -File "%~dp0abrir_reino.ps1"
if errorlevel 1 pause
