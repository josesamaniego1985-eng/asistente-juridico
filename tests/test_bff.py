import time

import httpx
import pytest
from fastapi.testclient import TestClient

from bff.config import BffConfig
from bff.main import crear_bff, despacho_de
from bff.sesiones import SesionesEnMemoria

CSRF = {"X-BFF": "1"}


def _upstream(registro: list):
    def manejar(pedido: httpx.Request) -> httpx.Response:
        registro.append(pedido)
        cuerpo = 'event: inicio\ndata: {"conversacion_id": "c1"}\n\nevent: fin\ndata: {"borrador": null}\n\n'
        return httpx.Response(200, stream=httpx.ByteStream(cuerpo.encode()), headers={"content-type": "text/event-stream"})

    return httpx.MockTransport(manejar)


@pytest.fixture
def registro():
    return []


def _cliente(registro, **cfg):
    base = {"login_simulado": True}
    base.update(cfg)
    return TestClient(crear_bff(BffConfig(**base), SesionesEnMemoria(), _upstream(registro)))


def test_sin_sesion_no_hay_acceso(registro):
    with _cliente(registro) as c:
        assert c.get("/auth/me").status_code == 401
        assert c.post("/api/v1/consultas/stream", json={"consulta": "amparo"}, headers=CSRF).status_code == 401
    assert registro == []


def test_login_y_reenvio_con_despacho_de_la_sesion(registro):
    with _cliente(registro) as c:
        r = c.get("/auth/login", follow_redirects=False)
        assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
        assert c.get("/auth/me").json()["despacho"] == "despacho-demo"
        # El navegador intenta elegir otro despacho: se descarta.
        r = c.post(
            "/api/v1/consultas/stream",
            json={"consulta": "amparo"},
            headers={**CSRF, "X-Tenant-Id": "despacho-ajeno"},
        )
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        assert "event: fin" in r.text
    assert registro[0].headers["X-Tenant-Id"] == "despacho-demo"
    assert "authorization" not in registro[0].headers


def test_exige_cabecera_csrf_y_solo_rutas_de_la_api(registro):
    with _cliente(registro) as c:
        c.get("/auth/login")
        assert c.post("/api/v1/consultas", json={"consulta": "amparo"}).status_code == 403
        assert c.get("/api/admin", headers=CSRF).status_code == 404
    assert registro == []


def test_logout_borra_la_sesion(registro):
    with _cliente(registro) as c:
        c.get("/auth/login")
        assert c.post("/auth/logout").status_code == 200
        assert c.get("/auth/me").status_code == 401


def test_modo_apigee_manda_el_id_token_y_controla_vencimiento(registro):
    sesiones = SesionesEnMemoria()
    app = crear_bff(BffConfig(upstream="apigee"), sesiones, _upstream(registro))
    with TestClient(app) as c:
        sid = sesiones.crear({**_usuario(), "id_token": "tok", "vence_token": int(time.time()) + 600}, 60)
        c.cookies.set("sid", sid)
        assert c.post("/api/v1/consultas", json={"consulta": "amparo"}, headers=CSRF).status_code == 200
        assert registro[0].headers["Authorization"] == "Bearer tok"
        assert "x-tenant-id" not in registro[0].headers
        c.cookies.set("sid", sesiones.crear({**_usuario(), "id_token": "viejo", "vence_token": 1}, 60))
        assert c.post("/api/v1/consultas", json={"consulta": "amparo"}, headers=CSRF).status_code == 401


def test_sin_proveedor_oidc_el_login_avisa():
    with TestClient(crear_bff(BffConfig(), SesionesEnMemoria())) as c:
        assert c.get("/auth/login").status_code == 503
        assert c.get("/salud").json()["upstream"] == "directo"


def test_despacho_sale_de_la_identidad():
    cfg = BffConfig(despachos_por_dominio={"estudio-a.com.py": "despacho-a", "jose@gmail.com": "despacho-demo"})
    assert despacho_de({"email": "Jose@gmail.com", "email_verified": True}, cfg) == "despacho-demo"
    assert despacho_de({"tenant": "despacho-x"}, cfg) == "despacho-x"
    assert despacho_de({"email": "ana@Estudio-A.com.py", "email_verified": True}, cfg) == "despacho-a"
    assert despacho_de({"email": "ana@estudio-a.com.py", "email_verified": False}, cfg) is None
    assert despacho_de({"email": "ana@gmail.com", "email_verified": True}, cfg) is None


def test_configuracion_segura_fuera_de_dev(monkeypatch):
    with pytest.raises(ValueError, match="simulado"):
        BffConfig(entorno="pro", login_simulado=True).validar()
    with pytest.raises(ValueError, match="BFF_SECRETO"):
        BffConfig(entorno="pre").validar()
    with pytest.raises(ValueError, match="OIDC"):
        BffConfig(entorno="pro", secreto="x" * 32).validar()
    with pytest.raises(ValueError, match="Apigee"):
        BffConfig(entorno="pro", secreto="x" * 32, oidc_discovery="https://idp", oidc_client_id="c").validar()
    with pytest.raises(ValueError, match="UPSTREAM"):
        BffConfig(upstream="otro").validar()
    monkeypatch.setenv("DESPACHOS_POR_DOMINIO", "a.com=d-a, b.com = d-b")
    monkeypatch.setenv("LOGIN_SIMULADO", "true")
    cfg = BffConfig.desde_entorno()
    assert cfg.despachos_por_dominio == {"a.com": "d-a", "b.com": "d-b"} and cfg.login_simulado


def test_sesiones_vencen():
    s = SesionesEnMemoria()
    sid = s.crear({"a": 1}, -1)
    assert s.leer(sid) is None and s.leer("inexistente") is None


def _usuario():
    return {"usuario": "ana@estudio-a.com.py", "nombre": "Ana", "despacho": "despacho-a"}
