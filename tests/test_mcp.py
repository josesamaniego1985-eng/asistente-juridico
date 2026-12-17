from datetime import date, timedelta

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from mcp_server.backends import MemoriaBackend
from mcp_server.servidor import crear_servidor, sumar_dias_habiles


@pytest.fixture
def backend():
    return MemoriaBackend(
        correos=[
            {
                "id": "m1",
                "asunto": "Notificación expediente 123/2026",
                "remitente": "juzgado@ejemplo.com",
                "fecha": "2026-12-15",
                "cuerpo": "Se notifica la providencia.",
                "adjuntos": [{"id": "a1", "nombre": "providencia.pdf"}],
            }
        ],
        adjuntos={("m1", "a1"): b"%PDF-1.7 demo", ("m1", "grande"): b"0" * (10 * 1024 * 1024 + 1)},
    )


async def _llamar(backend, herramienta, args):
    async with Client(crear_servidor(backend)) as c:
        return (await c.call_tool(herramienta, args)).structured_content


async def test_lista_las_herramientas(backend):
    async with Client(crear_servidor(backend)) as c:
        nombres = {t.name for t in await c.list_tools()}
    assert nombres == {
        "gmail_buscar",
        "gmail_leer",
        "gmail_crear_borrador",
        "adjunto_descargar",
        "calendario_listar",
        "calendario_crear_vencimiento",
        "plazo_calcular",
    }


async def test_buscar_y_leer(backend):
    r = await _llamar(backend, "gmail_buscar", {"consulta": "expediente"})
    assert r["result"][0]["id"] == "m1"
    assert (await _llamar(backend, "gmail_leer", {"mensaje_id": "m1"}))["cuerpo"].startswith("Se notifica")


async def test_borrador_nunca_envia(backend):
    r = await _llamar(backend, "gmail_crear_borrador", {"para": "cliente@ejemplo.com", "asunto": "Avance", "cuerpo": "Hola"})
    assert r["estado"] == "borrador, sin enviar"
    assert len(backend.borradores) == 1


@pytest.mark.parametrize(
    "args",
    [
        {"para": "no-es-correo", "asunto": "a", "cuerpo": "b"},
        {"para": "x@y.com", "asunto": " ", "cuerpo": "b"},
    ],
)
async def test_borrador_valida(backend, args):
    with pytest.raises(ToolError):
        await _llamar(backend, "gmail_crear_borrador", args)


async def test_adjuntos(backend):
    r = await _llamar(backend, "adjunto_descargar", {"mensaje_id": "m1", "adjunto_id": "a1", "nombre": "providencia.pdf"})
    assert r["tamano"] == 13
    with pytest.raises(ToolError, match="no permitido"):
        await _llamar(backend, "adjunto_descargar", {"mensaje_id": "m1", "adjunto_id": "a1", "nombre": "virus.exe"})
    with pytest.raises(ToolError, match="10 MB"):
        await _llamar(backend, "adjunto_descargar", {"mensaje_id": "m1", "adjunto_id": "grande", "nombre": "x.pdf"})


async def test_vencimientos(backend):
    fecha = (date.today() + timedelta(days=10)).isoformat()
    r = await _llamar(
        backend, "calendario_crear_vencimiento", {"expediente": "123/2026", "descripcion": "Contestar traslado", "fecha": fecha}
    )
    assert r["titulo"] == "VENCE: 123/2026" and r["recordatorios_dias"] == [3, 1]
    listado = await _llamar(backend, "calendario_listar", {"desde": fecha, "hasta": fecha})
    assert len(listado["result"]) == 1
    with pytest.raises(ToolError, match="pasado"):
        await _llamar(backend, "calendario_crear_vencimiento", {"expediente": "1", "descripcion": "x", "fecha": "2020-01-01"})
    with pytest.raises(ToolError, match="0 a 30"):
        await _llamar(
            backend,
            "calendario_crear_vencimiento",
            {"expediente": "1", "descripcion": "x", "fecha": fecha, "recordatorios_dias": [45]},
        )
    with pytest.raises(ToolError, match="posterior"):
        await _llamar(backend, "calendario_listar", {"desde": "2026-12-31", "hasta": "2026-12-01"})
    with pytest.raises(ToolError, match="AAAA-MM-DD"):
        await _llamar(backend, "calendario_listar", {"desde": "31/12/2026", "hasta": "2026-12-31"})


def test_dias_habiles():
    viernes = date(2026, 12, 18)
    assert sumar_dias_habiles(viernes, 1) == date(2026, 12, 21)  # salta el fin de semana
    assert sumar_dias_habiles(viernes, 5, {date(2026, 12, 25)}) == date(2026, 12, 28)
    with pytest.raises(ValueError):
        sumar_dias_habiles(viernes, 0)


async def test_plazo_calcular(backend):
    r = await _llamar(backend, "plazo_calcular", {"fecha_notificacion": "2026-12-18", "dias_habiles": 3})
    assert r["vence"] == "2026-12-23"
