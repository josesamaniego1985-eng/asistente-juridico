import json

from tests.conftest import CABECERA


def _eventos_sse(texto: str) -> list[tuple[str, dict]]:
    eventos, nombre = [], None
    for linea in texto.splitlines():
        if linea.startswith("event:"):
            nombre = linea.split(":", 1)[1].strip()
        elif linea.startswith("data:"):
            eventos.append((nombre, json.loads(linea.split(":", 1)[1].strip())))
    return eventos


def test_salud(cliente):
    r = cliente.get("/salud")
    assert r.status_code == 200
    assert r.json()["version_prompts"].startswith("dev-")


def test_consulta_cita_la_norma_correcta(cliente):
    r = cliente.post(
        "/v1/consultas",
        json={"consulta": "¿Cómo pido que corrijan mis datos erróneos en un registro? hábeas data"},
        headers=CABECERA,
    )
    assert r.status_code == 200
    cuerpo = r.json()
    assert "Constitución Nacional, art. 135" in [f["cita"] for f in cuerpo["fuentes"]]
    assert "art. 135" in cuerpo["respuesta"]
    assert "no reemplaza el criterio de un abogado" in cuerpo["respuesta"]
    assert cuerpo["borrador"] is None


def test_pedido_de_escrito_pasa_por_el_redactor(cliente):
    r = cliente.post("/v1/consultas", json={"consulta": "Redactá un escrito de amparo por un acto ilegítimo"}, headers=CABECERA)
    cuerpo = r.json()
    assert cuerpo["borrador"] and "[COMPLETAR]" in cuerpo["borrador"]
    assert "Constitución Nacional, art. 134" in [f["cita"] for f in cuerpo["fuentes"]]


def test_streaming_sse(cliente):
    with cliente.stream("POST", "/v1/consultas/stream", json={"consulta": "ignorancia de la ley"}, headers=CABECERA) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        eventos = _eventos_sse("".join(r.iter_text()))
    nombres = [n for n, _ in eventos]
    assert nombres[0] == "inicio" and nombres[-1] == "fin"
    assert "fuentes" in nombres and nombres.count("token") > 3
    etapas = [d["etapa"] for n, d in eventos if n == "etapa"]
    assert etapas[:2] == ["supervisor", "investigador"] and etapas[-1] == "respuesta"
    texto = "".join(d["texto"] for n, d in eventos if n == "token")
    assert "Código Civil, art. 8" in texto


def test_sin_tenant_o_tenant_no_habilitado(cliente):
    assert cliente.post("/v1/consultas", json={"consulta": "amparo"}).status_code == 422
    r = cliente.post("/v1/consultas", json={"consulta": "amparo"}, headers={"X-Tenant-Id": "otro"})
    assert r.status_code == 403


def test_memoria_por_conversacion_y_aislada_por_despacho(cliente):
    conv = {"consulta": "amparo", "conversacion_id": "caso-1"}
    cliente.post("/v1/consultas", json=conv, headers=CABECERA)
    cliente.post("/v1/consultas", json=conv | {"consulta": "y el hábeas corpus?"}, headers=CABECERA)
    h = cliente.get("/v1/conversaciones/caso-1", headers=CABECERA).json()["historial"]
    assert [m["rol"] for m in h] == ["usuario", "asistente", "usuario", "asistente"]
    # El mismo id de conversación en otro despacho no existe.
    assert cliente.get("/v1/conversaciones/caso-1", headers={"X-Tenant-Id": "despacho-b"}).status_code == 404


def test_validacion_de_entrada(cliente):
    assert cliente.post("/v1/consultas", json={"consulta": "x"}, headers=CABECERA).status_code == 422
    r = cliente.post("/v1/consultas", json={"consulta": "amparo", "conversacion_id": "../../etc"}, headers=CABECERA)
    assert r.status_code == 422


def test_interfaz_web_servida_sin_tapar_la_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import Config
    from app.main import crear_app

    (tmp_path / "index.html").write_text("<h1>Asistente jurídico</h1>", encoding="utf-8")
    monkeypatch.setenv("WEB_DIR", str(tmp_path))
    with TestClient(crear_app(Config(entorno="dev", modo="simulado"))) as c:
        assert "Asistente jurídico" in c.get("/").text
        assert c.get("/salud").json()["estado"] == "ok"
