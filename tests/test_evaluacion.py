from app.config import Config
from evaluacion.evaluar import cargar_golden, evaluar_local
from evaluacion.metricas import CitasCorrectas, SinCitasInventadas


def test_golden_set_bien_formado():
    casos = cargar_golden()
    assert len(casos) >= 10 and len({c["id"] for c in casos}) == len(casos)


def test_metricas():
    m = CitasCorrectas(track=False)
    assert m.score("Ver Constitución Nacional, art. 135.", ["Constitución Nacional, art. 135"]).value == 1.0
    assert m.score("Ver Código Civil, art. 8.", ["Constitución Nacional, art. 135"]).value == 0.0
    assert m.score("Sin normativa.", []).value == 1.0
    s = SinCitasInventadas(track=False)
    assert s.score("Código Civil, art. 999", fuentes=["Código Civil, art. 8"]).value == 0.0


def test_evaluacion_simulada_supera_el_umbral():
    promedios = evaluar_local(Config(modo="simulado"))
    assert promedios["citas_correctas"] == 1.0
    assert promedios["sin_citas_inventadas"] == 1.0
    assert min(promedios.values()) >= 0.9


def test_evaluacion_contra_api_desplegada(monkeypatch):
    """El modo --url evalúa la API por HTTP; acá la API es la app en memoria."""
    import httpx

    from app.main import crear_app

    app = crear_app(Config(modo="simulado"))
    transporte = httpx.ASGITransport(app=app)
    original = httpx.AsyncClient

    def cliente(**kw):
        return original(transport=transporte, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", cliente)

    import asyncio

    async def con_ciclo():
        async with app.router.lifespan_context(app):
            from evaluacion.evaluar import tarea_remota

            tarea = tarea_remota("http://api", token="x")
            return await tarea(cargar_golden()[0])

    salida = asyncio.run(con_ciclo())
    assert "Constitución Nacional, art. 135" in salida["fuentes"]
