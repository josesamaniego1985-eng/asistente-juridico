"""Sesiones del lado del servidor: el navegador solo guarda un id opaco en una cookie HttpOnly."""

from __future__ import annotations

import secrets
import time
from typing import Protocol


class Sesiones(Protocol):
    def crear(self, datos: dict, duracion_s: int) -> str: ...
    def leer(self, sid: str) -> dict | None: ...
    def borrar(self, sid: str) -> None: ...


class SesionesEnMemoria:
    """Para desarrollo y pruebas. Con varias instancias de Cloud Run usar SesionesMongo."""

    def __init__(self) -> None:
        self._datos: dict[str, tuple[float, dict]] = {}

    def crear(self, datos: dict, duracion_s: int) -> str:
        sid = secrets.token_urlsafe(32)
        self._datos[sid] = (time.time() + duracion_s, datos)
        return sid

    def leer(self, sid: str) -> dict | None:
        vence, datos = self._datos.get(sid, (0.0, None))
        if datos is None or vence < time.time():
            self._datos.pop(sid, None)
            return None
        return datos

    def borrar(self, sid: str) -> None:
        self._datos.pop(sid, None)


class SesionesMongo:  # pragma: no cover - requiere MongoDB
    def __init__(self, uri: str) -> None:
        from pymongo import MongoClient

        self._col = MongoClient(uri)["asistente"]["sesiones_bff"]
        # MongoDB borra solo las sesiones vencidas.
        self._col.create_index("vence", expireAfterSeconds=0)

    def crear(self, datos: dict, duracion_s: int) -> str:
        from datetime import UTC, datetime, timedelta

        sid = secrets.token_urlsafe(32)
        self._col.insert_one({"_id": sid, "datos": datos, "vence": datetime.now(UTC) + timedelta(seconds=duracion_s)})
        return sid

    def leer(self, sid: str) -> dict | None:
        from datetime import UTC, datetime

        doc = self._col.find_one({"_id": sid, "vence": {"$gt": datetime.now(UTC)}})
        return doc["datos"] if doc else None

    def borrar(self, sid: str) -> None:
        self._col.delete_one({"_id": sid})
