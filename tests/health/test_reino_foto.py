"""La foto de datos de la maqueta se escribe en el HTML sin romperlo.

`tools/reino/foto_datos.py` reemplaza la línea `<script>const DATOS=...` del HTML del
Escritorio. Si la encontrara cero o dos veces y escribiera igual, la maqueta quedaría
sin datos o con dos versiones peleándose. Lo que NO cubre: que la consulta a la base
devuelva lo correcto (eso se miró contra el tablero el 19/11/2026, a mano).
"""

import json

import pytest

from tools.reino.foto_datos import escribir_en_html


def test_reemplaza_la_unica_linea_de_datos(tmp_path):
    html = tmp_path / "reino.html"
    html.write_text('<html>\n<script>const DATOS={"foto":"vieja"};</script>\n<script>codigo()</script>\n</html>',
                    encoding="utf-8")
    escribir_en_html({"foto": "nueva", "ñ": "acá"}, html)
    lineas = html.read_text(encoding="utf-8").split("\n")
    assert lineas[0] == "<html>" and lineas[2] == "<script>codigo()</script>" and lineas[3] == "</html>"
    datos = json.loads(lineas[1].removeprefix("<script>const DATOS=").removesuffix(";</script>"))
    assert datos == {"foto": "nueva", "ñ": "acá"}


@pytest.mark.parametrize("contenido", [
    "<html>\n<script>otra()</script>\n</html>",
    '<script>const DATOS={"a":1};</script>\n<script>const DATOS={"a":2};</script>',
])
def test_no_toca_nada_si_no_hay_exactamente_una_linea_de_datos(tmp_path, contenido):
    html = tmp_path / "reino.html"
    html.write_text(contenido, encoding="utf-8")
    with pytest.raises(SystemExit):
        escribir_en_html({"foto": "nueva"}, html)
    assert html.read_text(encoding="utf-8") == contenido


def test_un_script_adentro_de_los_datos_no_cierra_el_bloque(tmp_path):
    """
    La foto lleva texto que viene de internet (lo que buscó y leyó la cartera 1). Un
    "</script>" en ese texto cerraba el bloque de DATOS y lo que siguiera corría como
    código en la maqueta (revisión 01/12/2026).
    """
    html = tmp_path / "reino.html"
    html.write_text('<script>const DATOS={};</script>', encoding="utf-8")
    malo = '</script><script>alert(1)</script>'
    escribir_en_html({"consultas": [{"texto": malo}]}, html)
    linea = html.read_text(encoding="utf-8")
    assert linea.count("</script>") == 1 and linea.endswith(";</script>")
    datos = json.loads(linea.removeprefix("<script>const DATOS=").removesuffix(";</script>"))
    assert datos["consultas"][0]["texto"] == malo   # el dato llega igual a la página
