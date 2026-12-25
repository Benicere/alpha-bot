"""
Configuracion compartida de pytest.

Ajusta sys.path para que los tests puedan importar `src.*` y `tools.*` desde la raiz
del proyecto, sin necesidad de instalar el paquete con pip install -e.
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ── Una base falsa para los tests del trader DeepSeek ───────────────────────
# Anota lo que se escribe y contesta lo mínimo que piden portfolio, ejecucion,
# ciclo.registrar y vigia. Para todo lo demás está tests/e2e/ (base de verdad).

import pytest  # noqa: E402


class DbFalsa:
    def __init__(self):
        self.ejecutadas: list[tuple[str, object]] = []
        self._ids = 0

    async def execute(self, sql, params=None):
        self.ejecutadas.append((sql, params))

    async def execute_many(self, sql, filas):
        for f in filas:
            self.ejecutadas.append((sql, f))

    async def fetch_one(self, sql, params=None):
        return None

    async def fetch_required(self, sql, params=None):
        self.ejecutadas.append((sql, params))
        if "RETURNING id" in sql:
            self._ids += 1
            return {"id": self._ids}
        return {"s": 0, "t": None}            # la suma de intereses de CarteraLLM.init

    def insertadas(self, tabla):
        return [p for s, p in self.ejecutadas if f"INSERT INTO {tabla}" in s]


@pytest.fixture
def db_falsa(monkeypatch):
    from src import db

    falsa = DbFalsa()
    for nombre in ("execute", "execute_many", "fetch_one", "fetch_required"):
        monkeypatch.setattr(db, nombre, getattr(falsa, nombre))
    return falsa
