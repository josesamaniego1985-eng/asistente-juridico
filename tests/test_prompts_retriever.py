import pytest

from app.config import Config
from app.prompts import cargar_prompts
from app.retriever import Ficha, RetrieverMemoria, cargar_fichas


@pytest.mark.parametrize("entorno", ["dev", "pre", "pro"])
def test_prompts_de_cada_entorno(entorno):
    p = cargar_prompts(entorno)
    assert p.version.startswith(entorno)
    assert "no inventes" in p.investigador


def test_pro_no_tiene_cambios_sin_promover():
    assert "jerarquía" in cargar_prompts("dev").investigador
    assert "jerarquía" not in cargar_prompts("pro").investigador


def test_prompt_incompleto_falla(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "prompts.yaml").write_text("version: x\nsupervisor: s\n")
    with pytest.raises(ValueError, match="faltan"):
        cargar_prompts("x", tmp_path)


def test_config_pro_exige_modo_real(monkeypatch):
    monkeypatch.setenv("ENTORNO", "pro")
    monkeypatch.setenv("MODO", "simulado")
    with pytest.raises(ValueError):
        Config.desde_entorno()
    monkeypatch.setenv("ENTORNO", "qa")
    with pytest.raises(ValueError):
        Config.desde_entorno()


def test_config_lee_tenants(monkeypatch):
    monkeypatch.setenv("TENANTS_PERMITIDOS", "a, b ,")
    assert Config.desde_entorno().tenants_permitidos == ("a", "b")


def test_fichas_cargadas_con_fuente():
    fichas = cargar_fichas()
    assert len(fichas) >= 20
    assert all(f.fuente_url.startswith("https://www.bacn.gov.py/") for f in fichas)


async def test_retriever_respeta_tenant():
    privada = Ficha("Contrato", "Contrato Cliente X", "1", "Cláusula de amparo", "amparo amparo", "interno", tenant="despacho-a")
    r = RetrieverMemoria(cargar_fichas() + [privada])
    assert privada in await r.buscar("amparo", "despacho-a")
    assert privada not in await r.buscar("amparo", "despacho-b")


async def test_retriever_ignora_acentos():
    r = RetrieverMemoria()
    citas = [f.cita for f in await r.buscar("HABEAS DATA registros", "t")]
    assert citas[0] == "Constitución Nacional, art. 135"
