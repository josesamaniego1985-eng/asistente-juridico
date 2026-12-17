import pytest

from app.agentes.grafo import Dependencias, construir_grafo, decidir_paso
from app.llm import GatewaySimulado
from app.prompts import cargar_prompts
from app.retriever import RetrieverMemoria


@pytest.mark.parametrize(
    "propuesta,estado,esperado",
    [
        ('{"siguiente": "responder"}', {"investigado": False}, "investigar"),  # nunca responde sin investigar
        ('{"siguiente": "investigar"}', {"investigado": True}, "responder"),  # evita bucles
        ('{"siguiente": "redactar"}', {"investigado": True}, "redactar"),
        ('{"siguiente": "redactar"}', {"investigado": True, "borrador": "x"}, "responder"),
        ("no es json", {"investigado": True}, "responder"),
        ('```json\n{"siguiente": "redactar"}\n```', {"investigado": True}, "redactar"),
        ('{"siguiente": "investigar"}', {"investigado": False, "pasos": 9}, "responder"),  # tope de pasos
    ],
)
def test_decidir_paso(propuesta, estado, esperado):
    assert decidir_paso(propuesta, estado, max_pasos=6) == esperado


async def test_sin_normativa_no_inventa():
    dep = Dependencias(GatewaySimulado(), RetrieverMemoria([]), cargar_prompts("pro"))
    estado = await construir_grafo(dep).ainvoke({"consulta": "impuesto a la renta personal", "tenant": "t"})
    assert estado["fichas"] == []
    assert "no hay normativa suficiente" in estado["respuesta"]


async def test_usa_modelo_rapido_para_supervisar_y_principal_para_redactar():
    gw = GatewaySimulado()
    dep = Dependencias(gw, RetrieverMemoria(), cargar_prompts("pro"), modelo_principal="P", modelo_rapido="R")
    await construir_grafo(dep).ainvoke({"consulta": "amparo", "tenant": "t"})
    modelos = {" ".join(m[0]["content"].split()[:3]): modelo for modelo, m in gw.llamadas}
    assert modelos["Sos el supervisor"] == "R"
    assert modelos["Sos un investigador"] == "P"
    assert modelos["Sos el asistente"] == "P"
