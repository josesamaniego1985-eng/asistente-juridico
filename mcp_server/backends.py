"""Backends de correo y calendario para el servidor MCP.

- MemoriaBackend: datos de prueba en memoria (tests y demo).
- GoogleBackend: Gmail API y Calendar API con credenciales de Google (OAuth del usuario
  o cuenta de servicio con delegación de dominio). Requiere google-api-python-client.
"""

from __future__ import annotations

import base64
import itertools
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol


class CorreoCalendario(Protocol):
    def buscar_correos(self, consulta: str, maximo: int) -> list[dict]: ...
    def leer_correo(self, mensaje_id: str) -> dict: ...
    def crear_borrador(self, para: str, asunto: str, cuerpo: str) -> dict: ...
    def descargar_adjunto(self, mensaje_id: str, adjunto_id: str) -> dict: ...
    def listar_eventos(self, desde: str, hasta: str) -> list[dict]: ...
    def crear_evento(self, titulo: str, fecha: str, descripcion: str, recordatorios_dias: list[int]) -> dict: ...


@dataclass
class MemoriaBackend:
    correos: list[dict] = field(default_factory=list)
    adjuntos: dict[tuple[str, str], bytes] = field(default_factory=dict)
    borradores: list[dict] = field(default_factory=list)
    eventos: list[dict] = field(default_factory=list)
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))

    def buscar_correos(self, consulta: str, maximo: int) -> list[dict]:
        c = consulta.lower()
        hallados = [m for m in self.correos if c in (m["asunto"] + " " + m["cuerpo"] + " " + m["remitente"]).lower()]
        return [{k: m[k] for k in ("id", "asunto", "remitente", "fecha", "adjuntos")} for m in hallados[:maximo]]

    def leer_correo(self, mensaje_id: str) -> dict:
        for m in self.correos:
            if m["id"] == mensaje_id:
                return m
        raise KeyError(mensaje_id)

    def crear_borrador(self, para: str, asunto: str, cuerpo: str) -> dict:
        borrador = {"id": f"b{next(self._ids)}", "para": para, "asunto": asunto, "cuerpo": cuerpo}
        self.borradores.append(borrador)
        return borrador

    def descargar_adjunto(self, mensaje_id: str, adjunto_id: str) -> dict:
        datos = self.adjuntos[(mensaje_id, adjunto_id)]
        return {"tamano": len(datos), "contenido_base64": base64.b64encode(datos).decode()}

    def listar_eventos(self, desde: str, hasta: str) -> list[dict]:
        return [e for e in self.eventos if desde <= e["fecha"] <= hasta]

    def crear_evento(self, titulo: str, fecha: str, descripcion: str, recordatorios_dias: list[int]) -> dict:
        evento = {
            "id": f"e{next(self._ids)}",
            "titulo": titulo,
            "fecha": fecha,
            "descripcion": descripcion,
            "recordatorios_dias": recordatorios_dias,
        }
        self.eventos.append(evento)
        return evento


class GoogleBackend:  # pragma: no cover - requiere credenciales reales de Google
    def __init__(self, credenciales, calendario_id: str = "primary"):
        from googleapiclient.discovery import build

        self.gmail = build("gmail", "v1", credentials=credenciales, cache_discovery=False)
        self.calendar = build("calendar", "v3", credentials=credenciales, cache_discovery=False)
        self.calendario_id = calendario_id

    @staticmethod
    def _cabecera(msg: dict, nombre: str) -> str:
        for h in msg.get("payload", {}).get("headers", []):
            if h["name"].lower() == nombre.lower():
                return h["value"]
        return ""

    @staticmethod
    def _adjuntos(msg: dict) -> list[dict]:
        partes = msg.get("payload", {}).get("parts", []) or []
        return [
            {"id": p["body"]["attachmentId"], "nombre": p.get("filename", "")}
            for p in partes
            if p.get("body", {}).get("attachmentId")
        ]

    def buscar_correos(self, consulta: str, maximo: int) -> list[dict]:
        resp = self.gmail.users().messages().list(userId="me", q=consulta, maxResults=maximo).execute()
        salida = []
        for ref in resp.get("messages", []):
            msg = self.gmail.users().messages().get(userId="me", id=ref["id"], format="full").execute()
            salida.append(
                {
                    "id": msg["id"],
                    "asunto": self._cabecera(msg, "Subject"),
                    "remitente": self._cabecera(msg, "From"),
                    "fecha": self._cabecera(msg, "Date"),
                    "adjuntos": self._adjuntos(msg),
                }
            )
        return salida

    def leer_correo(self, mensaje_id: str) -> dict:
        msg = self.gmail.users().messages().get(userId="me", id=mensaje_id, format="full").execute()
        return {
            "id": msg["id"],
            "asunto": self._cabecera(msg, "Subject"),
            "remitente": self._cabecera(msg, "From"),
            "fecha": self._cabecera(msg, "Date"),
            "cuerpo": msg.get("snippet", ""),
            "adjuntos": self._adjuntos(msg),
        }

    def crear_borrador(self, para: str, asunto: str, cuerpo: str) -> dict:
        m = EmailMessage()
        m["To"], m["Subject"] = para, asunto
        m.set_content(cuerpo)
        raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
        d = self.gmail.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
        return {"id": d["id"], "para": para, "asunto": asunto}

    def descargar_adjunto(self, mensaje_id: str, adjunto_id: str) -> dict:
        a = self.gmail.users().messages().attachments().get(userId="me", messageId=mensaje_id, id=adjunto_id).execute()
        datos = base64.urlsafe_b64decode(a["data"])
        return {"tamano": len(datos), "contenido_base64": base64.b64encode(datos).decode()}

    def listar_eventos(self, desde: str, hasta: str) -> list[dict]:
        resp = (
            self.calendar.events()
            .list(
                calendarId=self.calendario_id,
                timeMin=f"{desde}T00:00:00Z",
                timeMax=f"{hasta}T23:59:59Z",
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        return [
            {
                "id": e["id"],
                "titulo": e.get("summary", ""),
                "fecha": e["start"].get("date") or e["start"].get("dateTime", "")[:10],
            }
            for e in resp.get("items", [])
        ]

    def crear_evento(self, titulo: str, fecha: str, descripcion: str, recordatorios_dias: list[int]) -> dict:
        cuerpo = {
            "summary": titulo,
            "description": descripcion,
            "start": {"date": fecha},
            "end": {"date": fecha},
            "reminders": {
                "useDefault": False,
                "overrides": [{"method": "email", "minutes": d * 24 * 60} for d in recordatorios_dias],
            },
        }
        e = self.calendar.events().insert(calendarId=self.calendario_id, body=cuerpo).execute()
        return {"id": e["id"], "titulo": titulo, "fecha": fecha, "recordatorios_dias": recordatorios_dias}
