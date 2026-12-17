"""Prueba de humo del servidor MCP: se conecta por HTTP y verifica que estén las herramientas.

python scripts/humo_mcp.py http://localhost:8090/mcp [--token ID_TOKEN]
"""

import argparse
import asyncio
import sys

from fastmcp import Client

ESPERADAS = {
    "gmail_buscar",
    "gmail_leer",
    "gmail_crear_borrador",
    "adjunto_descargar",
    "calendario_listar",
    "calendario_crear_vencimiento",
    "plazo_calcular",
}


async def main(url: str, token: str | None) -> int:
    async with Client(url, auth=token) as c:
        nombres = {t.name for t in await c.list_tools()}
        r = await c.call_tool("plazo_calcular", {"fecha_notificacion": "2026-12-18", "dias_habiles": 1})
    faltan = ESPERADAS - nombres
    ok = not faltan and r.structured_content["vence"] == "2026-12-21"
    print("OK" if ok else f"FALLA: faltan {faltan}, plazo {r.structured_content}")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--token")
    a = ap.parse_args()
    sys.exit(asyncio.run(main(a.url, a.token)))
