"""
Cada consulta del tablero del trader DeepSeek (grafana/llm) corre contra la base
de verdad, migrada desde cero.

Un SQL roto en Grafana no avisa: el panel queda vacío o dice "No data", y se lee
como "todavía no hay datos". Se escribió al sumar la cartera 5 (11/11/2026), que
tocó once consultas y agregó siete paneles. Con tablas vacías alcanza: lo que se
verifica es que las columnas y la sintaxis existan, no los números.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

TABLERO = Path(__file__).resolve().parents[2] / "grafana" / "llm" / "dashboards" / "llm.json"


def _consultas() -> list[tuple[str, str]]:
    """Las consultas de cada panel, en el formato de pestañas (v2beta1, desde 14/11/2026)."""
    d = json.loads(TABLERO.read_text(encoding="utf-8"))
    out = []
    for nombre, el in d["spec"]["elements"].items():
        for q in el["spec"]["data"]["spec"]["queries"]:
            sql = q["spec"]["query"]["spec"].get("rawSql")
            if sql:
                out.append((f"{nombre} · {el['spec'].get('title', '')}", sql))
    assert len(out) > 30, f"se leyeron {len(out)} consultas: ¿cambió el formato del tablero?"
    return out


def _a_postgres(sql: str) -> str:
    """Las macros de Grafana, traducidas; y los % escapados para psycopg."""
    sql = re.sub(r"\$__timeFilter\(([^)]+)\)", r"\1 > now() - interval '30 days'", sql)
    return sql.replace("%", "%%")


def test_el_tablero_tiene_la_cartera_5_en_todas_las_etiquetas():
    textos = " ".join(sql for _, sql in _consultas())
    assert "ELSE '4 · Al azar'" not in textos, \
        "un ELSE con el azar etiqueta como 'azar' a cualquier cartera nueva"


@pytest.mark.asyncio
async def test_todas_las_consultas_del_tablero_corren(db_e2e):
    fallas = []
    for nombre, sql in _consultas():
        try:
            await db_e2e.fetch_all(_a_postgres(sql))
        except Exception as e:      # se juntan todas para ver el cuadro completo
            fallas.append(f"{nombre}: {e}")
    assert not fallas, "\n".join(fallas)
