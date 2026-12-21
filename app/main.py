"""API del asistente jurídico (FastAPI).

Detrás de Apigee X: Apigee valida el JWT del usuario (OIDC), aplica cuotas y reenvía
X-Tenant-Id con el despacho tomado del token. Cloud Run solo acepta llamadas de la cuenta
de servicio de Apigee (IAM), así que la cabecera no se puede falsificar desde afuera.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.agentes.grafo import construir_grafo
from app.config import Config
from app.dependencias import crear_dependencias
from app.retriever import cargar_fichas
from app.revision import revisar

log = logging.getLogger("asistente")


class Revision(BaseModel):
    texto: str = Field(min_length=20, max_length=20000)


class Consulta(BaseModel):
    consulta: str = Field(min_length=3, max_length=4000)
    conversacion_id: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


def _config_tracing(app: FastAPI, tenant: str, hilo: str) -> dict:
    config: dict = {"configurable": {"thread_id": hilo}, "metadata": {"tenant": tenant}}
    cfg: Config = app.state.cfg
    if cfg.opik_activo:
        from opik.integrations.langchain import OpikTracer

        config["callbacks"] = [
            OpikTracer(
                graph=app.state.grafo.get_graph(xray=True),
                project_name=cfg.opik_proyecto,
                tags=[cfg.entorno],
                metadata={"version_prompts": app.state.dep.prompts.version, "tenant": tenant},
                thread_id=hilo,
            )
        ]
    return config


def crear_app(cfg: Config | None = None) -> FastAPI:
    cfg = cfg or Config.desde_entorno()

    @asynccontextmanager
    async def ciclo(app: FastAPI):
        dep, checkpointer, recursos = crear_dependencias(cfg)
        app.state.cfg, app.state.dep = cfg, dep
        app.state.grafo = construir_grafo(dep, checkpointer)
        app.state.fichas = cargar_fichas()  # catálogo para verificar citas en la revisión editorial
        yield
        for r in recursos:
            r.close()

    app = FastAPI(title="Asistente jurídico", version="0.1.0", lifespan=ciclo)

    def tenant_actual(x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> str:
        # Control de acceso multi-tenant: solo despachos dados de alta.
        if x_tenant_id not in cfg.tenants_permitidos:
            raise HTTPException(status_code=403, detail="Despacho no habilitado")
        return x_tenant_id

    def hilo(tenant: str, conversacion_id: str) -> str:
        # El id del hilo incluye el despacho: dos despachos nunca comparten estado.
        return f"{tenant}::{conversacion_id}"

    @app.get("/salud")
    async def salud():
        return {"estado": "ok", "entorno": cfg.entorno, "modo": cfg.modo, "version_prompts": app.state.dep.prompts.version}

    @app.post("/v1/consultas")
    async def consultar(cuerpo: Consulta, request: Request, tenant: str = Depends(tenant_actual)):
        conv = cuerpo.conversacion_id or uuid.uuid4().hex
        estado = await request.app.state.grafo.ainvoke(
            {"consulta": cuerpo.consulta, "tenant": tenant}, _config_tracing(request.app, tenant, hilo(tenant, conv))
        )
        return {
            "conversacion_id": conv,
            "respuesta": estado["respuesta"],
            "borrador": estado.get("borrador") or None,
            "fuentes": [{"cita": f["cita"], "url": f["fuente_url"]} for f in estado.get("fichas", [])],
            "version_prompts": estado["version_prompts"],
        }

    @app.post("/v1/consultas/stream")
    async def consultar_stream(cuerpo: Consulta, request: Request, tenant: str = Depends(tenant_actual)):
        conv = cuerpo.conversacion_id or uuid.uuid4().hex
        grafo = request.app.state.grafo
        config = _config_tracing(request.app, tenant, hilo(tenant, conv))

        async def eventos():
            yield {"event": "inicio", "data": json.dumps({"conversacion_id": conv})}
            try:
                async for evento in grafo.astream({"consulta": cuerpo.consulta, "tenant": tenant}, config, stream_mode="custom"):
                    yield {"event": evento.pop("tipo"), "data": json.dumps(evento, ensure_ascii=False)}
                estado = (await grafo.aget_state(config)).values
                yield {
                    "event": "fin",
                    "data": json.dumps(
                        {"version_prompts": estado["version_prompts"], "borrador": estado.get("borrador") or None},
                        ensure_ascii=False,
                    ),
                }
            except Exception:
                log.exception("Error en la consulta")
                yield {"event": "error", "data": json.dumps({"detalle": "Error interno"})}

        return EventSourceResponse(eventos())

    @app.post("/v1/revisiones")
    async def revisar_escrito(cuerpo: Revision, request: Request, tenant: str = Depends(tenant_actual)):
        dep = request.app.state.dep
        return await revisar(cuerpo.texto, dep.gateway, dep.prompts, request.app.state.fichas, dep.modelo_rapido)

    @app.get("/v1/conversaciones/{conversacion_id}")
    async def historial(conversacion_id: str, request: Request, tenant: str = Depends(tenant_actual)):
        estado = await request.app.state.grafo.aget_state({"configurable": {"thread_id": hilo(tenant, conversacion_id)}})
        if not estado.values:
            raise HTTPException(status_code=404, detail="Conversación inexistente")
        return {"conversacion_id": conversacion_id, "historial": estado.values.get("historial", [])}

    # Interfaz web (Vue 3 + TypeScript), compilada en web/dist. Se monta al final para que
    # las rutas de la API tengan prioridad. Sin compilar, la API funciona igual.
    web = Path(os.getenv("WEB_DIR", str(Path(__file__).resolve().parent.parent / "web" / "dist")))
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")

    return app


app = crear_app()
