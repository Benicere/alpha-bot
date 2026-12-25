"""
¿Está la clave de DeepSeek, la acepta la API, y cuánto saldo queda?

Lo corre scripts/cargar_clave_deepseek.ps1 en el VPS después de copiar la clave,
para que el dueño sepa en el momento si quedó bien, en vez de enterarse a las
16:30 de Nueva York por un mensaje de error. Sirve también suelto, para mirar el
saldo.

NUNCA imprime la clave: solo sus últimos cuatro caracteres, para saber cuál es.
No llama al chat, así que no gasta nada.

Uso:
  .venv/bin/python -m tools.ops.deepseek
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import asyncio
import sys

from src.config import load_config
from src.llm_trader.cerebro import Cerebro, leer_clave

MENSAJES = {
    "clave_invalida": "RECHAZADA: DeepSeek no acepta esta clave (401). Revisá que esté "
                      "completa y que no la hayas borrado en la plataforma.",
    "sin_saldo": "SIN SALDO: la clave anda, pero la cuenta no tiene plata cargada.",
    "error": "NO SE PUDO CONSULTAR: DeepSeek no respondió. Probá de nuevo en unos minutos.",
}


async def run() -> int:
    clave = leer_clave()
    if not clave:
        print("SIN CLAVE: falta DEEPSEEK_API_KEY en el .env")
        return 2
    print(f"Clave cargada (termina en …{clave[-4:]}, {len(clave)} caracteres)")
    cerebro = Cerebro(load_config().get("deepseek", {}).get("precios", {}))
    await cerebro.init()
    try:
        estado, saldo, moneda = await cerebro.consultar_saldo(clave)
    finally:
        await cerebro.close()
    if estado == "ok":
        print(f"OK: DeepSeek acepta la clave. Saldo: {saldo} {moneda or ''}".rstrip())
        print("El bot la toma solo en su próxima vuelta (cada 15 minutos) y decide "
              "desde las 16:30 de Nueva York.")
        return 0
    print(MENSAJES.get(estado, estado))
    return 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    return asyncio.run(run())


if __name__ == "__main__":
    sys.exit(main())
