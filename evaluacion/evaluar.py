"""Evalúa el asistente contra el golden set jurídico.

  python -m evaluacion.evaluar --local            # sin Opik: imprime el puntaje por métrica
  python -m evaluacion.evaluar --opik             # sube dataset y experimento a Opik
  python -m evaluacion.evaluar --local --minimo 0.9   # falla (código 1) si algún promedio baja de 0.9
  python -m evaluacion.evaluar --url https://asistente-api-pre... --token ID_TOKEN --minimo 0.9
                                                  # contra la API desplegada (modelos reales)

En CI se corre en modo simulado en cada PR (prueba el flujo) y en PRE con modelos reales antes de
promover una versión de prompts a PRO.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

from app.agentes.grafo import construir_grafo
from app.config import Config
from app.dependencias import crear_dependencias
from evaluacion.metricas import METRICAS

GOLDEN = Path(__file__).with_name("golden_set.jsonl")


def cargar_golden() -> list[dict]:
    return [json.loads(linea) for linea in GOLDEN.read_text(encoding="utf-8").splitlines() if linea.strip()]


def tarea_remota(url: str, token: str | None, tenant: str = "despacho-demo"):
    """Evalúa la API desplegada por HTTP (lo que de verdad recibe el abogado)."""
    import httpx

    cabeceras = {"X-Tenant-Id": tenant} | ({"Authorization": f"Bearer {token}"} if token else {})

    async def _correr(item: dict) -> dict:
        async with httpx.AsyncClient(timeout=180) as c:
            r = await c.post(f"{url.rstrip('/')}/v1/consultas", json={"consulta": item["consulta"]}, headers=cabeceras)
            r.raise_for_status()
            d = r.json()
        return {
            "output": d["respuesta"],
            "borrador": d.get("borrador"),
            "fuentes": [f["cita"] for f in d["fuentes"]],
            "version_prompts": d["version_prompts"],
        }

    return _correr


def preparar_tarea(cfg: Config, url: str | None = None, token: str | None = None):
    if url:
        return tarea_remota(url, token), "remota"
    dep, checkpointer, _ = crear_dependencias(cfg)
    grafo = construir_grafo(dep, checkpointer)

    async def _correr(item: dict) -> dict:
        estado = await grafo.ainvoke(
            {"consulta": item["consulta"], "tenant": "evaluacion"},
            {"configurable": {"thread_id": f"eval::{uuid.uuid4().hex}"}},
        )
        return {
            "output": estado["respuesta"],
            "borrador": estado.get("borrador") or None,
            "fuentes": [f["cita"] for f in estado.get("fichas", [])],
        }

    return _correr, dep.prompts.version


def evaluar_local(cfg: Config, url: str | None = None, token: str | None = None) -> dict[str, float]:
    tarea, version = preparar_tarea(cfg, url, token)

    async def todo():
        return [(item, await tarea(item)) for item in cargar_golden()]

    resultados = asyncio.run(todo())
    promedios = {}
    for m in METRICAS:
        valores = [m.score(**item, **salida).value for item, salida in resultados]
        promedios[m.name] = sum(valores) / len(valores)
    print(json.dumps({"version_prompts": version, "casos": len(resultados), "promedios": promedios}, indent=2))
    return promedios


def evaluar_opik(cfg: Config, url: str | None = None, token: str | None = None) -> None:  # pragma: no cover
    import opik
    from opik.evaluation import evaluate

    tarea, version = preparar_tarea(cfg, url, token)
    cliente = opik.Opik(project_name=cfg.opik_proyecto)
    dataset = cliente.get_or_create_dataset(name="golden-set-juridico")
    dataset.insert(cargar_golden())  # Opik deduplica ítems idénticos
    evaluate(
        dataset=dataset,
        task=lambda item: asyncio.run(tarea(item)),
        scoring_metrics=METRICAS,
        experiment_name=f"{cfg.entorno}-{version}",
        experiment_config={"version_prompts": version, "entorno": cfg.entorno, "modelo": cfg.modelo_principal},
        task_threads=4,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--opik", action="store_true")
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--minimo", type=float, default=0.0)
    ap.add_argument("--url", help="API desplegada a evaluar (si falta, corre el grafo en el proceso)")
    ap.add_argument("--token", help="ID token para Cloud Run privado")
    args = ap.parse_args()
    cfg = Config.desde_entorno()
    promedios = evaluar_local(cfg, args.url, args.token)
    if args.opik:
        evaluar_opik(cfg, args.url, args.token)  # deja el experimento registrado en Opik
    if any(v < args.minimo for v in promedios.values()):
        print(f"Por debajo del mínimo {args.minimo}", file=sys.stderr)
        sys.exit(1)
