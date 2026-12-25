"""Base interface for all signal generators."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Direction(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


@dataclass
class Signal:
    symbol: str
    timestamp: datetime
    signal_type: str
    direction: Direction
    strength: float          # puntos de percentil dentro de la zona de senal (0..P_long para LONG); la version 0..1 es metadata["strength_pct"]
    metadata: dict[str, Any] = field(default_factory=dict)

    async def store(self, db_module):
        """Persist signal to database."""
        import json
        await db_module.execute(
            """
            INSERT INTO signals (symbol, timestamp, signal_type, direction, strength, metadata)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                self.symbol,
                self.timestamp,
                self.signal_type,
                self.direction.value,
                self.strength,
                json.dumps(self.metadata),
            ),
        )
