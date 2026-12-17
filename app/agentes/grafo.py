"""Sistema multiagente con LangGraph: un supervisor y dos sub-agentes.

    inicio -> supervisor -> investigador -> supervisor -> (redactor -> supervisor) -> respuesta -> fin

- supervisor (modelo rápido): decide el siguiente paso y devuelve JSON. Su salida se valida:
  si el modelo propone algo incoherente, se corrige con reglas, y hay un tope de pasos.
- investigador: recupera fichas normativas del despacho (RAG) y arma el análisis con citas.
- redactor (modelo principal): redacta el borrador pedido sobre el análisis.
- respuesta (modelo principal): responde al usuario y transmite los tokens por SSE.

El estado se guarda con un checkpointer (MongoDB en producción), por conversación y por despacho.
"""

from __future__ import annotations

import json
import operator
from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app.llm import Gateway
from app.prompts import Prompts
from app.retriever import Retriever

Paso = Literal["investigar", "redactar", "responder"]


class Estado(TypedDict, total=False):
    consulta: str
    tenant: str
    historial: Annotated[list[dict], operator.add]
    fichas: list[dict]
    investigado: bool
    analisis: str
    borrador: str
    respuesta: str
    siguiente: Paso
    pasos: int
    version_prompts: str


@dataclass
class Dependencias:
    gateway: Gateway
    retriever: Retriever
    prompts: Prompts
    modelo_principal: str = "juridico-principal"
    modelo_rapido: str = "juridico-rapido"
    max_pasos: int = 6


def _fichas_como_texto(fichas: list[dict]) -> str:
    if not fichas:
        return "(sin fichas)"
    return "\n".join(f"[{f['cita']}] {f['titulo']}: {f['texto']}" for f in fichas)


def _avisar(evento: dict) -> None:
    try:
        get_stream_writer()(evento)
    except Exception:  # fuera de un stream (invoke) no hay escritor
        pass


def decidir_paso(propuesta: str, estado: Estado, max_pasos: int) -> Paso:
    """Valida la decisión del supervisor. El LLM propone; las reglas tienen la última palabra."""
    try:
        paso = json.loads(propuesta.strip().removeprefix("```json").removesuffix("```")).get("siguiente")
    except (json.JSONDecodeError, AttributeError):
        paso = None
    if estado.get("pasos", 0) >= max_pasos:
        return "responder"
    if not estado.get("investigado"):
        return "investigar"  # nunca se redacta ni se responde sin investigar primero
    if paso == "investigar":
        return "responder"  # evita bucles: ya se investigó en este turno
    if paso == "redactar" and estado.get("borrador"):
        return "responder"
    return paso if paso in ("redactar", "responder") else "responder"


def construir_grafo(dep: Dependencias, checkpointer=None):
    p = dep.prompts

    async def inicio(estado: Estado) -> dict:
        # Cada turno empieza limpio, pero el historial de la conversación se conserva.
        return {
            "historial": [{"rol": "usuario", "texto": estado["consulta"]}],
            "fichas": [],
            "investigado": False,
            "analisis": "",
            "borrador": "",
            "respuesta": "",
            "pasos": 0,
            "version_prompts": p.version,
        }

    async def supervisor(estado: Estado) -> dict:
        contexto = (
            f"{estado['consulta']}\n"
            f"Fichas recuperadas: {len(estado.get('fichas', []))}\n"
            f"Investigación hecha: {'sí' if estado.get('investigado') else 'no'}\n"
            f"Borrador listo: {'sí' if estado.get('borrador') else 'no'}"
        )
        propuesta = await dep.gateway.completar(
            [{"role": "system", "content": p.supervisor}, {"role": "user", "content": contexto}], dep.modelo_rapido
        )
        paso = decidir_paso(propuesta, estado, dep.max_pasos)
        _avisar({"tipo": "etapa", "etapa": "supervisor", "decision": paso})
        return {"siguiente": paso, "pasos": estado.get("pasos", 0) + 1}

    async def investigador(estado: Estado) -> dict:
        _avisar({"tipo": "etapa", "etapa": "investigador"})
        fichas = [f.como_dict() for f in await dep.retriever.buscar(estado["consulta"], estado["tenant"])]
        _avisar({"tipo": "fuentes", "fuentes": [{"cita": f["cita"], "url": f["fuente_url"]} for f in fichas]})
        analisis = await dep.gateway.completar(
            [
                {"role": "system", "content": p.investigador},
                {"role": "user", "content": f"Consulta: {estado['consulta']}\n\nFichas:\n{_fichas_como_texto(fichas)}"},
            ],
            dep.modelo_principal,
        )
        return {"fichas": fichas, "investigado": True, "analisis": analisis}

    async def redactor(estado: Estado) -> dict:
        _avisar({"tipo": "etapa", "etapa": "redactor"})
        borrador = await dep.gateway.completar(
            [
                {"role": "system", "content": p.redactor},
                {
                    "role": "user",
                    "content": f"Pedido: {estado['consulta']}\n\nAnálisis:\n{estado['analisis']}\n\n"
                    f"Fichas:\n{_fichas_como_texto(estado.get('fichas', []))}",
                },
            ],
            dep.modelo_principal,
        )
        return {"borrador": borrador}

    async def respuesta(estado: Estado) -> dict:
        _avisar({"tipo": "etapa", "etapa": "respuesta"})
        previos = "\n".join(f"{m['rol']}: {m['texto']}" for m in estado.get("historial", [])[-6:-1])
        contenido = (
            f"Consulta: {estado['consulta']}\n\nAnálisis:\n{estado.get('analisis', '')}\n\n"
            f"Fichas:\n{_fichas_como_texto(estado.get('fichas', []))}"
        )
        if estado.get("borrador"):
            contenido += f"\n\nBorrador:\n{estado['borrador']}"
        if previos:
            contenido = f"Conversación previa:\n{previos}\n\n" + contenido
        partes = []
        async for trozo in dep.gateway.transmitir(
            [{"role": "system", "content": p.respuesta}, {"role": "user", "content": contenido}], dep.modelo_principal
        ):
            partes.append(trozo)
            _avisar({"tipo": "token", "texto": trozo})
        texto = "".join(partes).strip()
        return {"respuesta": texto, "historial": [{"rol": "asistente", "texto": texto}]}

    g = StateGraph(Estado)
    g.add_node("inicio", inicio)
    g.add_node("supervisor", supervisor)
    g.add_node("investigador", investigador)
    g.add_node("redactor", redactor)
    g.add_node("respuesta", respuesta)
    g.add_edge(START, "inicio")
    g.add_edge("inicio", "supervisor")
    g.add_conditional_edges(
        "supervisor",
        lambda e: e["siguiente"],
        {"investigar": "investigador", "redactar": "redactor", "responder": "respuesta"},
    )
    g.add_edge("investigador", "supervisor")
    g.add_edge("redactor", "supervisor")
    g.add_edge("respuesta", END)
    return g.compile(checkpointer=checkpointer)
