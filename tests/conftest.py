import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import crear_app

CABECERA = {"X-Tenant-Id": "despacho-demo"}


@pytest.fixture
def cliente():
    cfg = Config(entorno="dev", modo="simulado", tenants_permitidos=("despacho-demo", "despacho-b"))
    with TestClient(crear_app(cfg)) as c:
        yield c
