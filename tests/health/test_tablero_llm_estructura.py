"""La forma del tablero del trader DeepSeek (grafana/llm), sin levantar Grafana.

Desde el 14/11/2026 el tablero está en el formato nuevo de Grafana (v2beta1) y se
navega por pestañas. En ese formato un panel vive en dos lugares: su definición
(`elements`) y su lugar en una pestaña (`layout`). **Un panel definido que no está en
ninguna pestaña no se ve, y Grafana no avisa**: es el "No data" de siempre, pero peor,
porque ni siquiera aparece la caja vacía. Estos tests atan las dos mitades.

Lo que NO cubren: que cada consulta corra contra la base (eso es
tests/e2e/test_tablero_llm.py) ni cómo se ve (eso se verifica con capturas).
"""

import json
import re
from pathlib import Path

import pytest

from src.config import PROJECT_ROOT

TABLERO = PROJECT_ROOT / "grafana" / "llm" / "dashboards" / "llm.json"
COMPOSE = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
DATASOURCE = "P312F9DB94E2C061C"     # la base del VPS por el túnel (grafana/llm/datasources)


def _tablero() -> dict:
    return json.loads(Path(TABLERO).read_text(encoding="utf-8"))


def _pestanas() -> list[dict]:
    return [t["spec"] for t in _tablero()["spec"]["layout"]["spec"]["tabs"]]


def _ubicados() -> list[str]:
    return [i["spec"]["element"]["name"]
            for t in _pestanas() for i in t["layout"]["spec"]["items"]]


def test_esta_en_el_formato_de_pestanas():
    d = _tablero()
    assert d["apiVersion"] == "dashboard.grafana.app/v2beta1"
    assert d["metadata"]["name"] == "llm-main", "los links al tablero usan /d/llm-main"
    assert d["spec"]["layout"]["kind"] == "TabsLayout"


def test_cada_panel_esta_en_exactamente_una_pestana():
    definidos = set(_tablero()["spec"]["elements"])
    ubicados = _ubicados()
    repetidos = sorted({p for p in ubicados if ubicados.count(p) > 1})
    assert not repetidos, f"paneles en más de un lugar: {repetidos}"
    assert not definidos - set(ubicados), \
        f"paneles definidos que no están en ninguna pestaña (no se ven): {sorted(definidos - set(ubicados))}"
    assert not set(ubicados) - definidos, \
        f"pestañas que apuntan a paneles que no existen: {sorted(set(ubicados) - definidos)}"


def test_ninguna_pestana_esta_vacia_y_los_nombres_no_se_repiten():
    titulos = [t["title"] for t in _pestanas()]
    assert all(t["layout"]["spec"]["items"] for t in _pestanas())
    assert len(titulos) == len(set(titulos))


@pytest.mark.parametrize("titulo", [t["title"] for t in _pestanas()])
def test_el_nombre_de_la_pestana_da_una_direccion_completa(titulo):
    """
    Grafana arma la dirección de cada pestaña con su nombre (`?dtab=salud`) y se
    come las letras con tilde: "Órdenes" quedaba `dtab=rdenes`. Esas direcciones
    van al manual, así que el nombre se escribe sin tildes ni eñes.
    """
    letras = re.sub(r"[\s·¿?¡!.,:;()\-]", "", titulo)
    assert re.fullmatch(r"[A-Za-z0-9]+", letras), f"{titulo!r} pierde letras en su dirección"


def test_las_consultas_usan_la_base_del_tunel():
    otras = set()
    for nombre, el in _tablero()["spec"]["elements"].items():
        for q in el["spec"]["data"]["spec"]["queries"]:
            ds = q["spec"]["query"]["datasource"]["name"]
            if ds != DATASOURCE:
                otras.add((nombre, ds))
    assert not otras, f"consultas que apuntan a otra base: {sorted(otras)}"


def test_las_lineas_de_referencia_estan_en_la_escala_del_panel():
    """
    "5 contra 1" (en %) heredó del gráfico de capital (en $) la línea fija de los
    $1.000: el eje llegaba a 1200% y las dos carteras quedaban planas abajo, ilegibles.
    Pasó desde el 11/11 hasta el 14/11/2026 sin que nadie lo viera.
    """
    malas = []
    for nombre, el in _tablero()["spec"]["elements"].items():
        unidad = el["spec"]["vizConfig"]["spec"].get("fieldConfig", {}).get("defaults", {}).get("unit")
        if unidad != "percent":
            continue
        for q in el["spec"]["data"]["spec"]["queries"]:
            sql = q["spec"]["query"]["spec"].get("rawSql", "")
            for valor in re.findall(r"SELECT\s+timestamp\s+AS\s+time,\s*(-?\d+(?:\.\d+)?)\s+AS\s+\"", sql):
                if abs(float(valor)) > 100:
                    malas.append((nombre, valor))
    assert not malas, f"líneas fijas fuera de escala en paneles en %: {malas}"


def test_cada_cartera_tiene_su_color_en_todos_los_graficos():
    """
    La 6 no tenía color fijo y Grafana le daba el violeta de la 1: en "Capital de cada
    cartera" las dos líneas eran iguales. Y "6 contra 5", copiado de "5 contra 1", le
    daba color a la 1, que ese gráfico no muestra. Lo vio el autor el 18/11/2026.

    En cada gráfico de líneas, cada cartera que nombra su consulta tiene un color fijo;
    una cartera tiene el mismo color en todos los gráficos, y dos carteras nunca
    comparten color.
    """
    from src.llm_trader.core import NOMBRES

    color_de: dict[str, str] = {}
    problemas = []
    for nombre, el in _tablero()["spec"]["elements"].items():
        viz = el["spec"]["vizConfig"]
        if viz["group"] != "timeseries":
            continue
        sql = " ".join(q["spec"]["query"]["spec"].get("rawSql", "")
                       for q in el["spec"]["data"]["spec"]["queries"])
        colores = {}
        for o in viz["spec"].get("fieldConfig", {}).get("overrides", []):
            for p in o["properties"]:
                if p["id"] == "color" and p["value"].get("mode") == "fixed":
                    colores[o["matcher"]["options"]] = p["value"]["fixedColor"]
        for cartera in NOMBRES.values():
            if cartera in sql:
                if cartera not in colores:
                    problemas.append(f"{nombre}: '{cartera}' sin color fijo")
                elif color_de.setdefault(cartera, colores[cartera]) != colores[cartera]:
                    problemas.append(f"{nombre}: '{cartera}' en {colores[cartera]}, "
                                     f"en otro gráfico en {color_de[cartera]}")
            elif cartera in colores:
                problemas.append(f"{nombre}: le da color a '{cartera}', que no está en su consulta")
    assert not problemas, problemas
    repetidos = [c for c in set(color_de.values()) if list(color_de.values()).count(c) > 1]
    assert not repetidos, f"carteras que comparten color: {color_de}"


def test_la_caja_del_tablero_tiene_la_version_de_grafana_fija():
    """Con 'latest', una actualización podría cambiar el formato de pestañas sin aviso."""
    bloque = COMPOSE.split("  grafana-llm:\n", 1)[1].split("\n\n", 1)[0]
    imagen = re.search(r"image: grafana/grafana-oss:(\S+)", bloque).group(1)
    assert re.fullmatch(r"\d+\.\d+\.\d+", imagen), f"versión no fija: {imagen}"
    assert "GF_FEATURE_TOGGLES_ENABLE=dashboardNewLayouts" in bloque
