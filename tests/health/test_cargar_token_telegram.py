"""Tests del lanzador que carga el token de Telegram en el VPS (scripts/cargar_token_telegram.ps1).

El token estuvo escrito en archivos commiteados hasta el 11/11/2026 y sigue en el historial
de git. El arreglo es revocarlo y cargar uno nuevo: este script es por donde pasa ese token.
Lo que se protege acá es que no lo filtre en el camino y que no deje al bot a medias.
"""

import re

import pytest

from src.config import PROJECT_ROOT

PS1 = (PROJECT_ROOT / "scripts" / "cargar_token_telegram.ps1").read_text(encoding="ascii")
BAT = (PROJECT_ROOT / "scripts" / "cargar_token_telegram.bat").read_text(encoding="ascii")


@pytest.mark.parametrize("archivo", ["cargar_token_telegram.ps1", "cargar_token_telegram.bat"])
def test_es_ascii(archivo):
    """PowerShell 5 lee sin BOM como ANSI: una tilde rompe el texto o el script entero."""
    assert (PROJECT_ROOT / "scripts" / archivo).read_bytes().isascii()


def test_el_token_nunca_va_como_argumento():
    """Un argumento queda visible en la lista de procesos del VPS; la entrada estándar no."""
    usos = [linea.strip() for linea in PS1.splitlines()
            if "$token" in linea and ("ssh" in linea or "python" in linea)]
    assert usos == ["$resp = $token | ssh -o BatchMode=yes -o ConnectTimeout=15 $vpsHost $cmd"]


def test_el_filtro_deja_pasar_un_token_y_saca_el_bom():
    """Un token tiene dos puntos: el filtro de la clave de DeepSeek se los habría comido."""
    permitidos = re.search(r"tr -cd '([^']+)'", PS1).group(1)
    assert permitidos == "A-Za-z0-9:_-"
    llega = "﻿123456789:AAF-x_y9\r"
    limpio = "".join(ch for ch in llega if re.fullmatch(f"[{permitidos}]", ch))
    assert limpio == "123456789:AAF-x_y9"


def test_telegram_lo_acepta_antes_de_tocar_el_vps():
    assert PS1.index("/getMe") < PS1.index("ssh -o")


def test_no_reinicia_cerca_de_la_decision_y_lo_decide_antes_de_escribir():
    """Escribir sin reiniciar dejaría al bot con el token viejo (lo lee solo al arrancar)."""
    ventana = PS1.index("FromHours(17.5)")
    assert "FromHours(16)" in PS1
    assert ventana < PS1.index("read -r k") < PS1.index("systemctl restart alpha-bot")


def test_el_env_del_vps_queda_en_600_y_con_una_sola_linea():
    escritura = PS1[PS1.index("read -r k"):].split("'@", 1)[0]
    assert "umask 077; read -r k" in PS1   # el temporal nace 600: nunca es legible por otros
    assert "grep -v '^TELEGRAM_BOT_TOKEN='" in escritura and "chmod 600" in escritura
    assert '$permisos -ne "600"' in PS1 and '$n -ne "1"' in PS1 and "$antes -ne $despues" in PS1


def test_confirma_que_el_bot_quedo_andando():
    assert "Telegram notifications enabled" in PS1 and '$estado -ne "active"' in PS1
    # las líneas que espera el script son las que escribe el bot al arrancar
    telegram = (PROJECT_ROOT / "src" / "utils" / "telegram.py").read_text(encoding="utf-8")
    assert "Telegram notifications enabled" in telegram
    assert "Telegram test message failed" in telegram and "Telegram test message failed" in PS1


def test_el_bat_devuelve_el_error_del_script():
    """Regla del proyecto: un lanzador que no pudo hacer algo lo dice y sale con error."""
    assert "%*" in BAT and "exit /b %RC%" in BAT
    assert PS1.count("exit 1") == 1 and "function Fallar" in PS1
