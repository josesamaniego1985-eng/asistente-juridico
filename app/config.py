"""Configuración leída de variables de entorno (Cloud Run las inyecta desde Terraform y Secret Manager)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

ENTORNOS = ("dev", "pre", "pro")


def _lista(valor: str) -> tuple[str, ...]:
    return tuple(v.strip() for v in valor.split(",") if v.strip())


@dataclass(frozen=True)
class Config:
    entorno: str = "dev"
    # "simulado": sin claves ni servicios externos (LLM falso, RAG en memoria, estado en memoria).
    # "real": LiteLLM + Weaviate + MongoDB.
    modo: str = "simulado"
    litellm_url: str = "http://localhost:4000"
    litellm_api_key: str = ""
    modelo_principal: str = "juridico-principal"
    modelo_rapido: str = "juridico-rapido"
    modelo_embeddings: str = "embeddings"
    weaviate_url: str = "http://localhost:8080"
    weaviate_api_key: str = ""
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "asistente_juridico"
    tenants_permitidos: tuple[str, ...] = field(default_factory=lambda: ("despacho-demo",))
    opik_activo: bool = False
    opik_proyecto: str = "asistente-juridico"
    max_pasos: int = 6

    @classmethod
    def desde_entorno(cls) -> Config:
        entorno = os.getenv("ENTORNO", "dev").lower()
        if entorno not in ENTORNOS:
            raise ValueError(f"ENTORNO debe ser uno de {ENTORNOS}, no {entorno!r}")
        modo = os.getenv("MODO", "simulado").lower()
        if entorno == "pro" and modo != "real":
            raise ValueError("En PRO solo se admite MODO=real")
        return cls(
            entorno=entorno,
            modo=modo,
            litellm_url=os.getenv("LITELLM_URL", cls.litellm_url),
            litellm_api_key=os.getenv("LITELLM_API_KEY", ""),
            modelo_principal=os.getenv("MODELO_PRINCIPAL", cls.modelo_principal),
            modelo_rapido=os.getenv("MODELO_RAPIDO", cls.modelo_rapido),
            modelo_embeddings=os.getenv("MODELO_EMBEDDINGS", cls.modelo_embeddings),
            weaviate_url=os.getenv("WEAVIATE_URL", cls.weaviate_url),
            weaviate_api_key=os.getenv("WEAVIATE_API_KEY", ""),
            mongodb_uri=os.getenv("MONGODB_URI", cls.mongodb_uri),
            mongodb_db=os.getenv("MONGODB_DB", cls.mongodb_db),
            tenants_permitidos=_lista(os.getenv("TENANTS_PERMITIDOS", "despacho-demo")),
            opik_activo=os.getenv("OPIK_ACTIVO", "false").lower() == "true",
            opik_proyecto=os.getenv("OPIK_PROJECT_NAME", cls.opik_proyecto),
            max_pasos=int(os.getenv("MAX_PASOS", "6")),
        )
