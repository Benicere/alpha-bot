"""
Única fuente de verdad sobre pares.

Todo el código que necesite saber qué pares operar (signals, executor, sweep, discovery,
collector) consume desde acá. Las listas viven en config/pairs.yaml — no se duplican en
constantes hardcodeadas en otros archivos.

Si encontrás una lista de pares hardcodeada en otro módulo, eso es un bug — borrala y usá
estas funciones.
"""

from functools import lru_cache
from pathlib import Path

import yaml

_PAIRS_YAML = Path(__file__).parent.parent / "config" / "pairs.yaml"


@lru_cache(maxsize=1)
def _load() -> dict:
    with open(_PAIRS_YAML, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def whitelist() -> list[str]:
    """Pares que el bot opera HOY en producción."""
    return list(_load().get("whitelist", []))


def approved() -> list[str]:
    """Universo de candidatos para sweep y discovery (3+ años de historia, $20M+ volumen)."""
    return list(_load().get("approved", []))


def permanent_blacklist() -> set[str]:
    """Bases (no símbolos completos) confirmadas como manipuladas. Nunca vuelven."""
    return set(_load().get("permanent_blacklist", []))


def non_crypto_bases() -> set[str]:
    """Bases que no son cripto: forex, commodities, stocks tokenizados."""
    return set(_load().get("non_crypto_bases", []))


def min_history_years() -> int:
    return int(_load().get("min_history_years", 3))


def is_blacklisted(symbol: str) -> bool:
    """Devuelve True si la base del símbolo está en blacklist o es no-crypto."""
    base = symbol.split("/")[0] if "/" in symbol else symbol
    return base in permanent_blacklist() or base in non_crypto_bases()


def reload() -> None:
    """Recarga el YAML desde disco. Útil en tests o si editás pairs.yaml en runtime."""
    _load.cache_clear()
