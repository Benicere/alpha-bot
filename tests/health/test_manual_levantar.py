"""Tests del manual para levantar todo (docs/MANUAL.md, que absorbió a docs/LEVANTAR_TODO.md el 03/12/2026) y de sus lanzadores.

Un protocolo viejo es peor que ninguno: uno lo sigue y falla justo cuando no hay nadie
para preguntarle. Cuando se escribió este manual se encontró que Grafana figuraba en un
puerto que hoy usa otro programa, que el túnel nunca arrancó solo al prender la PC y que
el script del tablero decía "lista" aunque hubiera fallado.
"""

import re
from pathlib import Path

import pytest

from src.config import PROJECT_ROOT

MANUAL = (PROJECT_ROOT / "docs" / "MANUAL.md").read_text(encoding="utf-8")
COMPOSE = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
LANZADORES = ["levantar_todo.ps1", "levantar_todo.bat", "estado_todo.bat", "ver_tablero.ps1",
              "ver_tablero.bat", "abrir_reino.ps1", "abrir_reino.bat", "vps_tunnel.ps1",
              "vps_tunnel_hidden.vbs"]


@pytest.mark.parametrize("archivo", sorted(set(re.findall(r"scripts\\([\w.]+)", MANUAL))))
def test_los_scripts_del_manual_existen(archivo):
    assert (PROJECT_ROOT / "scripts" / archivo).exists()


@pytest.mark.parametrize("modulo", sorted(set(re.findall(r"tools\.[\w.]*\w", MANUAL))))
def test_los_modulos_del_manual_existen(modulo):
    assert (PROJECT_ROOT / (modulo.replace(".", "/") + ".py")).exists()


@pytest.mark.parametrize("servicio", sorted(set(re.findall(r"docker compose up -d ([\w-]+)", MANUAL))))
def test_los_servicios_de_docker_del_manual_existen(servicio):
    assert re.search(rf"^  {servicio}:$", COMPOSE, re.M)


@pytest.mark.parametrize("puerto, servicio", [(3010, "grafana-llm"), (3013, "grafana-trend"),
                                              (3012, "grafana-carry"), (3011, "grafana-legacy"),
                                              (5050, "pgadmin")])
def test_los_puertos_del_manual_son_los_de_docker(puerto, servicio):
    assert re.search(rf"\| {puerto} \|.*up -d {servicio}`", MANUAL)
    bloque = COMPOSE.split(f"  {servicio}:\n", 1)[1].split("\n  ", 8)
    assert any(f'"127.0.0.1:{puerto}:' in parte for parte in bloque)


def test_docker_publica_los_puertos_solo_en_esta_pc():
    """Sin el 127.0.0.1, Docker escucha en 0.0.0.0 y el tablero se ve desde la red de la casa."""
    publicados = re.findall(r'^      - "([\d.:]+)"$', COMPOSE, re.M)
    assert publicados, "no encontré ningún puerto publicado en docker-compose.yml"
    for puerto in publicados:
        assert puerto.startswith("127.0.0.1:"), f"puerto abierto a la red: {puerto}"
    assert "solo desde esta PC" in MANUAL


def test_el_servidor_del_chat_usa_el_puerto_del_manual():
    from tools.reino.servidor import HOST, PUERTO
    assert f"http://{HOST}:{PUERTO}/" in MANUAL


def test_el_inicio_de_windows_no_depende_de_una_ruta_relativa():
    """Copiado a la carpeta de Inicio, su carpeta ya no es la del proyecto: nunca arrancó."""
    vbs = (PROJECT_ROOT / "scripts" / "vps_tunnel_hidden.vbs").read_text(encoding="utf-8")
    assert "GetParentFolderName" not in vbs
    # Ruta absoluta de Windows (unidad:\...), sin atarse a la carpeta de esta PC: el repo también
    # se clona en otras máquinas (CI, 24/12/2026) y ahí la ruta del proyecto es otra.
    assert re.search(r'[A-Za-z]:\\[^"]+\\scripts\\vps_tunnel\.ps1', vbs)


def test_el_tunel_no_necesita_una_variable_definida_a_mano():
    ps1 = (PROJECT_ROOT / "scripts" / "vps_tunnel.ps1").read_text(encoding="utf-8")
    assert '".env"' in ps1 and "VPS_SSH_HOST=" in ps1


def test_el_tablero_no_anuncia_lista_sin_comprobarlo():
    ps1 = (PROJECT_ROOT / "scripts" / "ver_tablero.ps1").read_text(encoding="utf-8")
    lineas = ps1.splitlines()
    cartel = next(i for i, f in enumerate(lineas) if "Write-Host" in f and "Grafana lista" in f)
    assert any("Fallar" in f and "not $lista" in f for f in lineas[:cartel])


@pytest.mark.parametrize("archivo", LANZADORES)
def test_los_lanzadores_son_ascii(archivo):
    """PowerShell 5 lee sin BOM como ANSI: una tilde rompe el texto o el script entero."""
    assert (PROJECT_ROOT / "scripts" / archivo).read_bytes().isascii()


def test_grafana_no_figura_en_el_puerto_viejo():
    for nombre in ("CLAUDE.md", "README.md", "docs/MANUAL.md"):
        texto = Path(PROJECT_ROOT / nombre).read_text(encoding="utf-8")
        assert "Grafana local: `http://localhost:3000`" not in texto
        assert "Grafana (localhost:3000)" not in texto
