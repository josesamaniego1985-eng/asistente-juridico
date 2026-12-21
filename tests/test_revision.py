import pytest

from app.llm import GatewaySimulado
from app.prompts import cargar_prompts
from app.retriever import cargar_fichas
from app.revision import _parsear_sugerencias, extraer_citas, observaciones_editoriales, revisar
from tests.conftest import CABECERA

ESCRITO = (
    "Señor Juez: [COMPLETAR], por medio del presente promuevo amparo conforme al art. 134 de la Constitución "
    "y a la Constitución Nacional, artículo 40. También invoco el C.C. art. 8 y el Código Civil, art. 999. "
    "SOLICITO QUE SE HAGA LUGAR AL PEDIDO de de inmediato."
)


def test_extrae_y_normaliza_citas_en_ambos_ordenes():
    assert extraer_citas(ESCRITO) == [
        "Constitución Nacional, art. 134",
        "Constitución Nacional, art. 40",
        "Código Civil, art. 8",
        "Código Civil, art. 999",
    ]
    assert extraer_citas("según la CN, art. 16 y el art. 16 de la Constitución Nacional") == ["Constitución Nacional, art. 16"]


def test_observaciones_editoriales():
    tipos = [o["tipo"] for o in observaciones_editoriales(ESCRITO)]
    assert {"datos pendientes", "mayúsculas", "palabra repetida"} <= set(tipos)
    larga = "palabra " * 70 + "."
    assert "oración larga" in [o["tipo"] for o in observaciones_editoriales(larga)]
    assert observaciones_editoriales("Un escrito breve y claro.") == []


def test_solo_acepta_sugerencias_sobre_texto_real():
    salida = (
        'Claro: [{"fragmento": "por medio del presente", "sugerencia": "por este escrito", "motivo": "relleno"},'
        ' {"fragmento": "frase inventada", "sugerencia": "x", "motivo": "y"}, {"fragmento": 3}]'
    )
    assert [s["fragmento"] for s in _parsear_sugerencias(salida, ESCRITO)] == ["por medio del presente"]
    assert _parsear_sugerencias("no es JSON", ESCRITO) == []
    assert _parsear_sugerencias('{"fragmento": "x"}', ESCRITO) == []


@pytest.mark.asyncio
async def test_revision_completa_marca_la_cita_que_no_esta_en_la_base():
    r = await revisar(ESCRITO, GatewaySimulado(), cargar_prompts("dev"), cargar_fichas(), "juridico-rapido")
    estados = {c["cita"]: c["estado"] for c in r["citas"]}
    assert estados["Constitución Nacional, art. 134"] == "verificada"
    assert estados["Código Civil, art. 999"] == "verificar a mano"
    assert r["sugerencias"][0]["sugerencia"] == "por este escrito"
    assert r["version_prompts"].startswith("dev-")


def test_endpoint_de_revision(cliente):
    r = cliente.post("/v1/revisiones", json={"texto": ESCRITO}, headers=CABECERA)
    assert r.status_code == 200
    assert any(c["estado"] == "verificar a mano" for c in r.json()["citas"])
    assert cliente.post("/v1/revisiones", json={"texto": ESCRITO}, headers={"X-Tenant-Id": "otro"}).status_code == 403
    assert cliente.post("/v1/revisiones", json={"texto": "corto"}, headers=CABECERA).status_code == 422
