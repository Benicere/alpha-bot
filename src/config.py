"""
Carga la configuración del proyecto desde config/*.yaml.

Por qué hay 4 archivos en vez de uno:
- user.yaml         → parámetros que el humano edita (paper_trading, risk, logging)
- sweep_best.yaml   → parámetros derivados del último sweep (los reescribe la herramienta)
- infra.yaml        → exchange, fees, DB, telegram, recolección de datos
- pairs.yaml        → única fuente de verdad sobre pares (whitelist, approved, blacklist)

`load_config()` los compone en un único dict con la misma estructura que el código viejo
esperaba (claves: exchange, risk, signals, data, paper_trading, etc.) para no romper a los
consumidores existentes. Si querés acceder a las listas de pares, usá `src.pairs` —
NO hagas `cfg["data"]["whitelist"]`.
"""

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"


def _read_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_config(_path=None) -> dict:
    """
    Compone los 4 archivos de config/ en un dict con la estructura legacy.
    El parámetro _path se mantiene por compatibilidad pero se ignora.
    """
    load_dotenv(PROJECT_ROOT / ".env")

    user = _read_yaml(CONFIG_DIR / "user.yaml")
    sweep_best = _read_yaml(CONFIG_DIR / "sweep_best.yaml")
    infra = _read_yaml(CONFIG_DIR / "infra.yaml")
    # pairs.yaml NO se carga aca: lo consume src/pairs.py, que es su unico
    # lector (Mandamiento 1). Leerlo aca dejaba una variable muerta.

    cfg: dict = {}

    # Exchange + secrets desde .env
    cfg["exchange"] = dict(infra.get("exchange", {}))
    cfg["exchange"]["api_key"] = os.getenv("BINANCE_API_KEY", "")
    cfg["exchange"]["api_secret"] = os.getenv("BINANCE_API_SECRET", "")

    cfg["fees"] = infra.get("fees", {})
    cfg["risk"] = user.get("risk", {})

    # Señales: la principal (funding_rate) viene del sweep, las opcionales de infra
    cfg["signals"] = {
        "funding_rate": dict(sweep_best.get("funding_rate", {}), enabled=True),
    }
    for key, val in (infra.get("signals_optional") or {}).items():
        cfg["signals"][key] = val

    # Data: solo parámetros operativos (frecuencias y backfill).
    # La whitelist NO se incluye acá — se accede vía src.pairs.
    cfg["data"] = dict(infra.get("data", {}))

    cfg["ml"] = infra.get("ml", {})
    cfg["paper_trading"] = user.get("paper_trading", {})

    cfg["database"] = dict(infra.get("database", {}))
    cfg["database"]["password"] = os.getenv("POSTGRES_PASSWORD", "")

    cfg["telegram"] = dict(infra.get("telegram", {}))
    cfg["telegram"]["bot_token"] = os.getenv("TELEGRAM_BOT_TOKEN", "")
    cfg["telegram"]["chat_id"] = os.getenv("TELEGRAM_CHAT_ID", "")

    cfg["logging"] = user.get("logging", {})

    # Carry delta-neutral (estrategia alternativa). Si carry.enabled=true,
    # src/main.py delega a carry_main. Ausente o false → bot de funding normal.
    cfg["carry"] = user.get("carry", {})

    # Trend following + vol targeting. Si trend.enabled=true, src/main.py delega
    # a trend_main. Los PARÁMETROS de la estrategia no vienen de acá: viven en
    # src/trend/core.py junto al replay que los valida.
    cfg["trend"] = user.get("trend", {})

    # Trader DeepSeek (EXP-04). Si llm_trader.enabled=true, src/main.py delega a
    # llm_main. Lo pre-registrado (activos, horario, modelo) vive en
    # src/llm_trader/core.py; acá solo el tope de gasto (user.yaml) y los precios
    # de la API (infra.yaml). La clave NO se lee acá: la relee cerebro.leer_clave
    # en cada vuelta, para tomarla sin reiniciar cuando aparezca en el .env.
    cfg["llm_trader"] = user.get("llm_trader", {})
    cfg["deepseek"] = infra.get("deepseek", {})

    return cfg
