"""Servidor MCP (FastMCP) que conecta el asistente con correo, calendario y adjuntos.

Reglas de diseño:
- Nunca envía correos: solo crea BORRADORES. Enviar es decisión del abogado.
- Los adjuntos tienen tope de tamaño y lista de tipos permitidos.
- Los vencimientos se cargan como eventos de día completo con recordatorios.

Ejecutar:  python -m mcp_server.servidor            (stdio, para Claude Desktop o Claude Code)
           MCP_TRANSPORTE=http python -m mcp_server.servidor   (HTTP, para Cloud Run)
"""

from __future__ import annotations

import os
import re
from datetime import date, timedelta

from fastmcp import FastMCP

from mcp_server.backends import CorreoCalendario, MemoriaBackend

TIPOS_ADJUNTO = (".pdf", ".docx", ".doc", ".txt", ".jpg", ".png")
TAMANO_MAXIMO = 10 * 1024 * 1024
CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _fecha(texto: str) -> date:
    try:
        return date.fromisoformat(texto)
    except ValueError as e:
        raise ValueError(f"Fecha inválida {texto!r}: usar AAAA-MM-DD") from e


def sumar_dias_habiles(desde: date, dias: int, feriados: set[date] | None = None) -> date:
    """Cuenta días hábiles (lunes a viernes) desde el día siguiente a `desde`, salteando feriados."""
    if dias < 1:
        raise ValueError("dias debe ser al menos 1")
    feriados = feriados or set()
    actual, contados = desde, 0
    while contados < dias:
        actual += timedelta(days=1)
        if actual.weekday() < 5 and actual not in feriados:
            contados += 1
    return actual


def crear_servidor(backend: CorreoCalendario) -> FastMCP:
    mcp = FastMCP("asistente-juridico-correo-calendario")

    @mcp.tool
    def gmail_buscar(consulta: str, max_resultados: int = 10) -> list[dict]:
        """Busca correos (sintaxis de búsqueda de Gmail). Devuelve id, asunto, remitente, fecha y adjuntos."""
        return backend.buscar_correos(consulta, max(1, min(max_resultados, 50)))

    @mcp.tool
    def gmail_leer(mensaje_id: str) -> dict:
        """Lee un correo por su id."""
        return backend.leer_correo(mensaje_id)

    @mcp.tool
    def gmail_crear_borrador(para: str, asunto: str, cuerpo: str) -> dict:
        """Crea un BORRADOR de correo. No envía: el abogado lo revisa y lo envía desde Gmail."""
        if not CORREO.match(para):
            raise ValueError(f"Destinatario inválido: {para!r}")
        if not asunto.strip() or not cuerpo.strip():
            raise ValueError("Asunto y cuerpo son obligatorios")
        return backend.crear_borrador(para, asunto, cuerpo) | {"estado": "borrador, sin enviar"}

    @mcp.tool
    def adjunto_descargar(mensaje_id: str, adjunto_id: str, nombre: str) -> dict:
        """Descarga un adjunto permitido (PDF, Word, texto o imagen, hasta 10 MB) en base64."""
        if not nombre.lower().endswith(TIPOS_ADJUNTO):
            raise ValueError(f"Tipo de adjunto no permitido: {nombre}")
        datos = backend.descargar_adjunto(mensaje_id, adjunto_id)
        if datos["tamano"] > TAMANO_MAXIMO:
            raise ValueError("El adjunto supera 10 MB")
        return datos | {"nombre": nombre}

    @mcp.tool
    def calendario_listar(desde: str, hasta: str) -> list[dict]:
        """Lista eventos entre dos fechas (AAAA-MM-DD)."""
        if _fecha(desde) > _fecha(hasta):
            raise ValueError("'desde' no puede ser posterior a 'hasta'")
        return backend.listar_eventos(desde, hasta)

    @mcp.tool
    def calendario_crear_vencimiento(
        expediente: str, descripcion: str, fecha: str, recordatorios_dias: list[int] | None = None
    ) -> dict:
        """Agenda un vencimiento procesal como evento de día completo con recordatorios (por defecto 3 y 1 días antes)."""
        f = _fecha(fecha)
        if f < date.today():
            raise ValueError("No se puede agendar un vencimiento en el pasado")
        recordatorios = sorted(set(recordatorios_dias or [3, 1]), reverse=True)
        if any(d < 0 or d > 30 for d in recordatorios):
            raise ValueError("Los recordatorios van de 0 a 30 días")
        titulo = f"VENCE: {expediente.strip()}"
        return backend.crear_evento(titulo, f.isoformat(), descripcion, recordatorios)

    @mcp.tool
    def plazo_calcular(fecha_notificacion: str, dias_habiles: int, feriados: list[str] | None = None) -> dict:
        """Calcula la fecha de vencimiento contando días hábiles desde el día siguiente a la notificación.
        Herramienta de apoyo: los feriados y las ferias judiciales los indica el abogado."""
        vence = sumar_dias_habiles(_fecha(fecha_notificacion), dias_habiles, {_fecha(x) for x in feriados or []})
        return {"vence": vence.isoformat(), "criterio": "días hábiles lunes a viernes, sin los feriados indicados"}

    return mcp


def _backend_desde_entorno() -> CorreoCalendario:  # pragma: no cover - depende del entorno
    if os.getenv("MCP_BACKEND", "memoria") == "google":
        import google.auth

        from mcp_server.backends import GoogleBackend

        credenciales, _ = google.auth.default(
            scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
                "https://www.googleapis.com/auth/gmail.compose",
                "https://www.googleapis.com/auth/calendar.events",
            ]
        )
        return GoogleBackend(credenciales)
    return MemoriaBackend()


if __name__ == "__main__":  # pragma: no cover
    servidor = crear_servidor(_backend_desde_entorno())
    if os.getenv("MCP_TRANSPORTE", "stdio") == "http":
        servidor.run(transport="http", host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
    else:
        servidor.run()
