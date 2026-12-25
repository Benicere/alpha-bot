' Levanta el tunel al VPS sin ventana. Una copia va en la carpeta de inicio de
' Windows (Win+R, shell:startup) para que arranque solo al prender la PC.
' Usa la ruta completa a proposito: copiado ahi, su carpeta ya no es la del
' proyecto, y con una ruta relativa busca un archivo que no existe.
Set WshShell = CreateObject("WScript.Shell")
WshShell.Run "powershell -ExecutionPolicy Bypass -WindowStyle Hidden -File ""D:\Proyectos_Codigo\TradingBots\alpha_bot\scripts\vps_tunnel.ps1""", 0, False
