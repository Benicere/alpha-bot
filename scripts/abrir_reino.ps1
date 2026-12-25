# Levanta el servidor del chat de la maqueta y abre Chrome. Ver tools/reino/servidor.py.
#
# Uso:  doble clic en scripts\abrir_reino.bat
#       Con -SinNavegador levanta el servidor pero no abre ninguna ventana.

param([switch]$SinNavegador)

$raiz = Split-Path -Parent $PSScriptRoot
$python = Join-Path $raiz ".venv\Scripts\python.exe"
$url = "http://127.0.0.1:8377/"

function Esta-Arriba {
    try { return (Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "${url}api/vivo").StatusCode -eq 200 }
    catch { return $false }
}

if (-not (Esta-Arriba)) {
    if (-not (Test-Path $python)) {
        Write-Host "No encuentro $python" -ForegroundColor Red
        exit 1
    }
    Start-Process -FilePath $python -ArgumentList "-m", "tools.reino.servidor" `
        -WorkingDirectory $raiz -WindowStyle Minimized
    $intentos = 0
    while (-not (Esta-Arriba) -and $intentos -lt 40) {
        Start-Sleep -Milliseconds 500
        $intentos++
    }
    if (-not (Esta-Arriba)) {
        Write-Host "El servidor del chat no arranco. Abri la ventana minimizada para ver el error." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Chat listo en $url" -ForegroundColor Green
if (-not $SinNavegador) { Start-Process chrome $url }
