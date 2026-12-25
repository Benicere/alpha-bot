"""El tablero "Precios" del 3010 (grafana/llm/dashboards/precios.json), sin levantar Grafana.

Muestra el precio y las velas de cualquier símbolo de Yahoo Finance, con el plugin
Infinity. Lo que se ata acá es lo que lo separa del experimento y lo que lo hace seguro:

- no usa la base (no toca nada del bot: le pide los datos a Yahoo desde la PC);
- su fuente de datos solo puede hablar con Yahoo, y lo que escribe quien mira (el
  símbolo, la vela) va codificado en la dirección: no puede agregarle parámetros;
- la versión del plugin está fija, por lo mismo que la de Grafana, y se instala en
  segundo plano: con la instalación sincrónica, sin internet, no arrancaba el 3010.

Que las consultas devuelvan datos se verificó contra Grafana y Yahoo de verdad el
21/11/2026; eso no se repite acá porque dependería de internet.
"""

import json
import re

import yaml

from src.config import PROJECT_ROOT
from src.llm_trader.mercado import USER_AGENT

CARPETA = PROJECT_ROOT / "grafana" / "llm"
PRECIOS = json.loads((CARPETA / "dashboards" / "precios.json").read_text(encoding="utf-8"))
LLM = json.loads((CARPETA / "dashboards" / "llm.json").read_text(encoding="utf-8"))
FUENTE = yaml.safe_load((CARPETA / "datasources" / "yahoo.yml").read_text(encoding="utf-8"))["datasources"][0]
CAJA = yaml.safe_load((PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["grafana-llm"]
TABLERO = "-- Dashboard --"     # la fuente que reusa los datos de otro panel


VARIABLES = {v["name"] for v in PRECIOS["templating"]["list"]}
MENUS = {v["name"]: v["query"]["infinityQuery"] for v in PRECIOS["templating"]["list"] if v["type"] == "query"}


def _consultas():
    return [(p["id"], t) for p in PRECIOS["panels"] for t in p.get("targets", [])]


def _expresiones():
    """Cada expresión JSONata del tablero: las de los paneles y las de los menús."""
    return [(f"panel {p}", t["root_selector"]) for p, t in _consultas() if t.get("root_selector")] + \
           [(f"menú {n}", q["root_selector"]) for n, q in MENUS.items()]


def test_el_plugin_tiene_la_version_fija_y_se_instala_en_segundo_plano():
    entorno = dict(v.split("=", 1) for v in CAJA["environment"])
    assert "GF_PLUGINS_PREINSTALL_SYNC" not in entorno, \
        "sincrónico: con el volumen vacío y sin internet, Grafana no arranca y se pierde el 3010"
    plugin, _, version = entorno["GF_PLUGINS_PREINSTALL"].partition("@")
    assert plugin == "yesoreyeram-infinity-datasource"
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"versión no fija: {version!r}"


def test_la_fuente_solo_puede_hablar_con_yahoo_y_con_el_user_agent_del_bot():
    assert FUENTE["type"] == "yesoreyeram-infinity-datasource"
    assert FUENTE["jsonData"]["allowedHosts"] == ["https://query1.finance.yahoo.com/"]
    # Sin User-Agent de navegador Yahoo contesta 429; si el del bot cambia, este también.
    assert FUENTE["secureJsonData"]["httpHeaderValue1"] == USER_AGENT


def test_no_usa_la_base():
    usadas = {p.get("datasource", {}).get("uid") for p in PRECIOS["panels"] if "targets" in p}
    usadas |= {t.get("datasource", {}).get("uid") for _, t in _consultas()}
    assert usadas <= {FUENTE["uid"], TABLERO}, f"usa otras fuentes: {usadas}"


def test_lo_que_escribe_quien_mira_va_codificado_en_la_direccion():
    for panel, t in _consultas():
        if t["datasource"]["uid"] != FUENTE["uid"]:
            continue
        assert t["url"].startswith(FUENTE["jsonData"]["allowedHosts"][0]), panel
        for variable in VARIABLES:
            usos = re.findall(rf"\$\{{{variable}(?::\w+)?\}}|\${variable}\b|\[\[{variable}\]\]", t["url"])
            assert all(u == f"${{{variable}:percentencode}}" for u in usos), \
                f"panel {panel}: {variable} va sin codificar: {usos}"
    url_velas = next(t["url"] for _, t in _consultas() if "period1" in t.get("url", ""))
    assert "${simbolo:percentencode}" in url_velas and "${vela_usada:percentencode}" in url_velas


def test_las_variables_entran_a_las_expresiones_sin_poder_cambiarlas():
    """
    Dentro de una expresión JSONata, una variable del tablero entra solo como
    "${x:percentencode}" (entre comillas, y se decodifica adentro): así lo que se escribe
    en "Otro símbolo" queda como texto. En Grafana 12.4.2 :json no pone comillas y
    :doublequote no protege las de adentro (probado el 21/11/2026).

    Y ninguna variable interna puede llamarse como una del tablero: Grafana reemplaza
    `$tipo` por el valor de la variable "tipo" aunque esté dentro de la expresión, y el
    menú Activo quedaba vacío (pasó el 21/11/2026, antes del primer uso).
    """
    for donde, expresion in _expresiones():
        for variable in VARIABLES:
            usos = re.findall(rf"\$\{{{variable}(?::\w+)?\}}", expresion)
            assert all(u == f"${{{variable}:percentencode}}" for u in usos), f"{donde}: {variable} → {usos}"
            assert f'"${{{variable}:percentencode}}"' in expresion or not usos, f"{donde}: {variable} sin comillas"
            sueltos = re.findall(rf"\${variable}\b|\[\[{variable}\]\]", expresion)
            assert not sueltos, f"{donde}: {sueltos} choca con la variable '{variable}' del tablero"


def test_el_grafico_nunca_pide_una_vela_que_yahoo_no_da():
    """El gráfico usa la vela calculada (vela_usada), que cae a la automática si la elegida no alcanza."""
    assert "vela_usada" in MENUS
    assert any(v["name"] == "vela_usada" and v["hide"] == 2 and v["refresh"] == 2
               for v in PRECIOS["templating"]["list"]), "vela_usada: oculta y recalculada al cambiar el rango"
    assert '"${vela:percentencode}"' in MENUS["vela_usada"]["root_selector"]


def test_los_paneles_que_reusan_datos_apuntan_a_uno_que_consulta_yahoo():
    """Los cuadros de arriba reusan el pedido de otro panel (uno por refresco, no cinco)."""
    consultan = {p for p, t in _consultas() if t["datasource"]["uid"] == FUENTE["uid"]}
    for panel, t in _consultas():
        if t["datasource"]["uid"] == TABLERO:
            assert t["panelId"] in consultan, f"panel {panel} reusa el {t['panelId']}, que no consulta"


def test_el_tablero_de_las_carteras_tiene_el_link_y_el_link_no_esta_roto():
    assert PRECIOS["uid"] == "precios"
    assert any(link["url"] == "/d/precios" for link in LLM["spec"]["links"])
    assert any(link["url"] == "/d/llm-main" for link in PRECIOS["links"]), "falta la vuelta"
