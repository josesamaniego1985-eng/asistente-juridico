"""Pruebas de los adaptadores reales (LiteLLM, Weaviate, Opik) con dobles, sin red."""

from types import SimpleNamespace

import pytest

from app.llm import LiteLLMGateway
from app.retriever import RetrieverWeaviate


def _respuesta(texto):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=texto))])


async def test_litellm_usa_el_proxy_y_el_alias(monkeypatch):
    import litellm

    llamadas = []

    async def acompletion(**kw):
        llamadas.append(kw)
        if kw.get("stream"):

            async def gen():
                for t in ["Hola", None, " mundo"]:
                    yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=t))])

            return gen()
        return _respuesta("ok")

    async def aembedding(**kw):
        llamadas.append(kw)
        return SimpleNamespace(data=[{"embedding": [0.1, 0.2]}])

    monkeypatch.setattr(litellm, "acompletion", acompletion)
    monkeypatch.setattr(litellm, "aembedding", aembedding)
    gw = LiteLLMGateway("http://litellm:4000", "sk-prueba")
    assert await gw.completar([{"role": "user", "content": "x"}], "juridico-rapido") == "ok"
    assert [t async for t in gw.transmitir([{"role": "user", "content": "x"}], "juridico-principal")] == ["Hola", " mundo"]
    assert await gw.embeber("amparo", "embeddings") == [0.1, 0.2]
    assert llamadas[0]["model"] == "litellm_proxy/juridico-rapido"
    assert all(ll["api_base"] == "http://litellm:4000" for ll in llamadas)


class _Coleccion:
    def __init__(self, por_tenant):
        self.por_tenant = por_tenant
        self.tenants = SimpleNamespace(exists=lambda t: t in por_tenant)
        self.consultas = []

    def with_tenant(self, t):
        coleccion = self

        class _Q:
            def hybrid(self, **kw):
                coleccion.consultas.append((t, kw))
                return SimpleNamespace(objects=coleccion.por_tenant[t])

        return SimpleNamespace(query=_Q())


def _obj(articulo, score):
    props = {
        "norma": "N",
        "norma_corta": "Constitución Nacional",
        "articulo": articulo,
        "titulo": "t",
        "texto": "x",
        "fuente_url": "https://www.bacn.gov.py/x",
    }
    return SimpleNamespace(properties=props, metadata=SimpleNamespace(score=score))


class _GatewayEmb:
    async def embeber(self, texto, modelo):
        return [1.0, 0.0]


@pytest.mark.parametrize("gateway,alpha", [(None, 0.0), (_GatewayEmb(), 0.5)])
async def test_weaviate_busca_en_publico_y_en_el_despacho(gateway, alpha):
    coleccion = _Coleccion({"publico": [_obj("134", 0.4)], "despacho-a": [_obj("135", 0.9)]})
    cliente = SimpleNamespace(collections=SimpleNamespace(get=lambda n: coleccion))
    fichas = await RetrieverWeaviate(cliente, gateway).buscar("amparo", "despacho-a")
    assert [f.articulo for f in fichas] == ["135", "134"]
    assert fichas[0].tenant == "despacho-a"
    assert {t for t, _ in coleccion.consultas} == {"publico", "despacho-a"}
    assert coleccion.consultas[0][1]["alpha"] == alpha
    # Un despacho sin datos propios solo ve lo público.
    coleccion.consultas.clear()
    await RetrieverWeaviate(cliente, gateway).buscar("amparo", "despacho-z")
    assert {t for t, _ in coleccion.consultas} == {"publico"}


def test_opik_se_engancha_cuando_esta_activo(monkeypatch):
    import opik.integrations.langchain as integ
    from fastapi.testclient import TestClient

    from app.config import Config
    from app.main import crear_app

    creados = []

    from langchain_core.callbacks import BaseCallbackHandler

    class TracerFalso(BaseCallbackHandler):
        def __init__(self, **kw):
            super().__init__()
            creados.append(kw)

    monkeypatch.setattr(integ, "OpikTracer", TracerFalso)
    cfg = Config(modo="simulado", opik_activo=True)
    with TestClient(crear_app(cfg)) as c:
        assert c.post("/v1/consultas", json={"consulta": "amparo"}, headers={"X-Tenant-Id": "despacho-demo"}).status_code == 200
    assert creados and creados[0]["tags"] == ["dev"] and creados[0]["metadata"]["version_prompts"].startswith("dev-")
