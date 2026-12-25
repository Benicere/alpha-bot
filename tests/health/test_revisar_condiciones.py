"""
El revisor de condiciones (tools/ops/condiciones.py): ¿DeepSeek hace lo que escribe?

Lo que protege:
- que el revisor NO vea qué hizo la cartera después (si lo viera, tendería a
  encontrar que la condición se cumplió para que la historia cierre);
- que "¿lo hizo?" lo decida la cuenta y no el modelo, con el umbral de 1 punto;
- que una respuesta mal armada vuelva al revisor en vez de guardarse.
"""

from __future__ import annotations

from datetime import date

import pytest

from tools.ops import condiciones as cond


def _caso(**k) -> cond.Caso:
    base = dict(prediccion_id=1, siguiente_id=2, variante="deepseek_internet", activo="GLD",
                dia=date(2026, 11, 17), peso_antes=0.03, peso_despues=0.02,
                tesis="Oro en mínimo de un año (~3.830 spot).",
                cambiaria_si="Sumaría si pierde 3.800 con claridad.",
                precio_antes=352.48, precio_despues=341.19)
    base.update(k)
    return cond.Caso(**base)


def test_el_revisor_no_ve_el_peso_de_despues():
    caso = _caso(peso_despues=0.4321)
    msg = cond.armar_mensaje([caso])
    assert "43,2" not in msg and "0.4321" not in msg
    assert "3,0%" in msg                     # el de antes sí
    assert "Sumaría si pierde 3.800" in msg
    assert "341,19" in msg and "-3,2%" in msg


def test_sin_precio_de_despues_lo_dice_y_no_inventa_un_cambio():
    caso = _caso(precio_despues=None)
    assert caso.cambio_precio is None
    assert "sin dato" in cond.armar_mensaje([caso])


@pytest.mark.parametrize("direccion, cambio, esperado", [
    ("sube_peso", +0.02, "si"),
    ("sube_peso", +0.005, "no"),          # medio punto: ruido de redondeo, no cuenta
    ("sube_peso", -0.01, "al_reves"),     # el caso del oro del 17/11/2026
    ("baja_peso", -0.03, "si"),
    ("baja_peso", +0.02, "al_reves"),
    ("baja_peso", 0.0, "no"),
    ("sin_cambio", 0.004, "si"),
    ("sin_cambio", 0.05, "no"),
])
def test_actuo_compara_la_promesa_con_el_cambio_de_peso(direccion, cambio, esperado):
    assert cond.actuo("si", direccion, cambio) == esperado


@pytest.mark.parametrize("se_cumplio, direccion", [
    ("no", "sube_peso"), ("no_se_sabe", "baja_peso"), ("si", "no_dice")])
def test_sin_condicion_cumplida_no_hay_promesa_que_controlar(se_cumplio, direccion):
    assert cond.actuo(se_cumplio, direccion, 0.5) == "no_aplica"


def test_los_cortos_suben_peso_cuando_se_achican():
    # De -10% a -5%: menos corto es "sube_peso" (algebraico), como dice la consigna del revisor.
    c = _caso(peso_antes=-0.10, peso_despues=-0.05)
    assert cond.actuo("si", "sube_peso", c.cambio_peso) == "si"


def test_cambio_usa_el_mismo_umbral():
    assert cond.cambio(0.01) and cond.cambio(-0.02)
    assert not cond.cambio(0.0099)


def test_validar_acepta_una_respuesta_completa_y_normaliza_la_direccion():
    args = {"revisiones": [
        {"activo": "GLD", "se_cumplio": "si", "rama": "pierde 3.800", "direccion": "sube_peso",
         "explicacion": "cayó a ~3.707"},
        {"activo": "BTC", "se_cumplio": "no", "rama": "algo", "direccion": "baja_peso",
         "explicacion": "no llegó"},
    ]}
    limpio, errores = cond.validar(args, ["GLD", "BTC"])
    assert not errores
    assert limpio["GLD"]["direccion"] == "sube_peso"
    assert limpio["BTC"]["direccion"] == "no_dice" and limpio["BTC"]["rama"] == ""


@pytest.mark.parametrize("args, fragmento", [
    ({"revisiones": "nada"}, "lista"),
    ({"revisiones": [{"activo": "GLD", "se_cumplio": "quizas", "rama": "",
                      "direccion": "no_dice", "explicacion": ""}]}, "se_cumplio"),
    ({"revisiones": [{"activo": "XYZ", "se_cumplio": "no", "rama": "",
                      "direccion": "no_dice", "explicacion": ""}]}, "no es uno"),
    ({"revisiones": [{"activo": "GLD", "se_cumplio": "no", "rama": "",
                      "direccion": "no_dice", "explicacion": ""}]}, "faltan"),
])
def test_validar_devuelve_el_error_para_que_corrija(args, fragmento):
    _, errores = cond.validar(args, ["GLD", "BTC"])
    assert errores and fragmento in " ".join(errores)


def test_sin_respuesta_queda_como_no_se_sabe_y_no_como_promesa():
    rev = cond.sin_respuesta(["BTC", "ETH"], "se quedó sin espacio")
    assert set(rev) == {"BTC", "ETH"}
    for r in rev.values():
        assert r["se_cumplio"] == "no_se_sabe" and r["direccion"] == "no_dice"
        assert cond.actuo(r["se_cumplio"], r["direccion"], 0.5) == "no_aplica"
        assert "se quedó sin espacio" in r["explicacion"]


def test_la_herramienta_ofrece_exactamente_las_opciones_que_valida():
    props = cond.HERRAMIENTA["function"]["parameters"]["properties"]["revisiones"]["items"]["properties"]
    assert tuple(props["se_cumplio"]["enum"]) == cond.SE_CUMPLIO
    assert tuple(props["direccion"]["enum"]) == cond.DIRECCIONES


# --- revisar_condiciones.preguntar: un error no se come lo ya gastado (01/12/2026) ---

def test_un_error_a_mitad_de_camino_devuelve_lo_gastado():
    """
    Antes, si la ronda 2 fallaba, ErrorDeepSeek salía de preguntar() y el costo de la
    ronda 1 no se anotaba en ningún lado: el tope del mes (que se cuenta en
    llm_condiciones) no lo veía nunca.
    """
    import asyncio

    from src.llm_trader.cerebro import ErrorDeepSeek
    from tools.ops import revisar_condiciones as rc

    class CerebroFalso:
        precios = {"entrada_cache": 0.1, "entrada": 1.0, "salida": 2.0}
        llamadas = 0

        async def chat(self, clave, cuerpo):
            self.llamadas += 1
            if self.llamadas == 1:   # contesta sin llamar a la herramienta: cuesta
                return {"model": "m", "usage": {"prompt_tokens": 1000, "completion_tokens": 1000},
                        "choices": [{"message": {"content": "pensando"}}]}
            raise ErrorDeepSeek("error", "HTTP 400: muy largo")

    rev, costo, modelo, error = asyncio.run(rc.preguntar(CerebroFalso(), "k", [_caso()]))
    assert rev is None
    assert error is not None and error.estado == "error"
    assert costo > 0, "lo que costó la ronda 1 tiene que volver para anotarse"
    assert modelo == "m"
