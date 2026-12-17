"""Arma las dependencias según el modo (simulado o real)."""

from __future__ import annotations

from app.agentes.grafo import Dependencias
from app.config import Config
from app.llm import GatewaySimulado, LiteLLMGateway
from app.prompts import cargar_prompts
from app.retriever import RetrieverMemoria, RetrieverWeaviate


def conectar_weaviate(url: str, api_key: str = ""):
    """Weaviate Cloud (URL *.weaviate.cloud con clave) o una instancia propia (docker compose)."""
    from urllib.parse import urlparse

    import weaviate

    auth = weaviate.auth.AuthApiKey(api_key) if api_key else None
    u = urlparse(url)
    if u.hostname and u.hostname.endswith("weaviate.cloud"):
        return weaviate.connect_to_weaviate_cloud(cluster_url=url, auth_credentials=auth)
    seguro = u.scheme == "https"
    return weaviate.connect_to_custom(
        http_host=u.hostname,
        http_port=u.port or (443 if seguro else 80),
        http_secure=seguro,
        grpc_host=u.hostname,
        grpc_port=50051,
        grpc_secure=seguro,
        auth_credentials=auth,
    )


def crear_dependencias(cfg: Config) -> tuple[Dependencias, object, list]:
    """Devuelve (dependencias, checkpointer, recursos_a_cerrar)."""
    prompts = cargar_prompts(cfg.entorno)
    if cfg.modo == "simulado":
        from langgraph.checkpoint.memory import InMemorySaver

        dep = Dependencias(GatewaySimulado(), RetrieverMemoria(), prompts, max_pasos=cfg.max_pasos)
        return dep, InMemorySaver(), []

    from langgraph.checkpoint.mongodb import MongoDBSaver
    from pymongo import MongoClient

    gateway = LiteLLMGateway(cfg.litellm_url, cfg.litellm_api_key)
    cliente_weaviate = conectar_weaviate(cfg.weaviate_url, cfg.weaviate_api_key)
    mongo = MongoClient(cfg.mongodb_uri)
    checkpointer = MongoDBSaver(mongo, db_name=cfg.mongodb_db)
    dep = Dependencias(
        gateway,
        RetrieverWeaviate(cliente_weaviate, gateway, cfg.modelo_embeddings),
        prompts,
        modelo_principal=cfg.modelo_principal,
        modelo_rapido=cfg.modelo_rapido,
        max_pasos=cfg.max_pasos,
    )
    return dep, checkpointer, [cliente_weaviate, mongo]
