@echo off
REM Doble clic aca para levantar todo lo que corre en esta PC: tunel, Grafana y chat.
REM Abre el tablero y la maqueta, y al final muestra que quedo andando.
REM Es idempotente: si algo ya esta arriba, no lo duplica.
powershell -ExecutionPolicy Bypass -File "%~dp0levantar_todo.ps1"
pause
