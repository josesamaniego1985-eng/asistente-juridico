"""Carga las fichas normativas en Weaviate (colección multi-tenant "Normativa").

python scripts/cargar_normativa.py                       # normativa pública -> tenant "publico"
python scripts/cargar_normativa.py --tenant despacho-a --carpeta docs_despacho_a/
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from weaviate.classes.config import Configure, DataType, Property  # noqa: E402
from weaviate.classes.tenants import Tenant  # noqa: E402

from app.dependencias import conectar_weaviate  # noqa: E402
from app.llm import LiteLLMGateway  # noqa: E402
from app.retriever import CARPETA_NORMATIVA, COLECCION, TENANT_PUBLICO, cargar_fichas  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tenant", default=TENANT_PUBLICO)
    ap.add_argument("--carpeta", type=Path, default=CARPETA_NORMATIVA)
    args = ap.parse_args()

    gw = LiteLLMGateway(os.getenv("LITELLM_URL", "http://localhost:4000"), os.getenv("LITELLM_API_KEY", ""))
    url = os.getenv("WEAVIATE_URL", "http://localhost:8080")
    with conectar_weaviate(url, os.getenv("WEAVIATE_API_KEY", "")) as cliente:
        if not cliente.collections.exists(COLECCION):
            cliente.collections.create(
                COLECCION,
                multi_tenancy_config=Configure.multi_tenancy(enabled=True, auto_tenant_creation=False),
                vector_config=Configure.Vectors.self_provided(),  # los vectores los da LiteLLM
                properties=[
                    Property(name=n, data_type=DataType.TEXT)
                    for n in ("norma", "norma_corta", "articulo", "titulo", "texto", "fuente_url")
                ],
            )
        coleccion = cliente.collections.get(COLECCION)
        if not coleccion.tenants.exists(args.tenant):
            coleccion.tenants.create([Tenant(name=args.tenant)])
        destino = coleccion.with_tenant(args.tenant)
        fichas = cargar_fichas(args.carpeta)
        with destino.batch.dynamic() as lote:
            for f in fichas:
                vector = asyncio.run(gw.embeber(f"{f.titulo}. {f.texto}", os.getenv("MODELO_EMBEDDINGS", "embeddings")))
                props = {k: getattr(f, k) for k in ("norma", "norma_corta", "articulo", "titulo", "texto", "fuente_url")}
                lote.add_object(properties=props, vector=vector)
        print(f"{len(fichas)} fichas cargadas en {COLECCION}/{args.tenant}")


if __name__ == "__main__":
    main()
