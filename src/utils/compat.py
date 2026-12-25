"""Windows compatibility: psycopg async requires SelectorEventLoop."""

import sys


def patch_event_loop():
    if sys.platform == "win32":
        import asyncio
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
