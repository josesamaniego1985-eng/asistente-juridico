"""Arma las dependencias según el modo (simulado o real)."""

from __future__ import annotations

from app.agentes.grafo import Dependencias
from app.config import Config
from app.llm import GatewaySimulado, LiteLLMGateway
from app.prompts import cargar_prompts
from app.retriever import RetrieverMemoria, RetrieverWeaviate


def crear_dependencias(cfg: Config) -> tuple[Dependencias, object, list]:
    """Devuelve (dependencias, checkpointer, recursos_a_cerrar)."""
    prompts = cargar_prompts(cfg.entorno)
    if cfg.modo == "simulado":
        from langgraph.checkpoint.memory import InMemorySaver

        dep = Dependencias(GatewaySimulado(), RetrieverMemoria(), prompts, max_pasos=cfg.max_pasos)
        return dep, InMemorySaver(), []

    import weaviate
    from langgraph.checkpoint.mongodb import MongoDBSaver
    from pymongo import MongoClient

    gateway = LiteLLMGateway(cfg.litellm_url, cfg.litellm_api_key)
    auth = weaviate.auth.AuthApiKey(cfg.weaviate_api_key) if cfg.weaviate_api_key else None
    cliente_weaviate = weaviate.connect_to_custom(
        http_host=cfg.weaviate_url.split("://")[-1].split(":")[0],
        http_port=int(cfg.weaviate_url.rsplit(":", 1)[-1]) if cfg.weaviate_url.count(":") == 2 else 443,
        http_secure=cfg.weaviate_url.startswith("https"),
        grpc_host=cfg.weaviate_url.split("://")[-1].split(":")[0],
        grpc_port=50051,
        grpc_secure=cfg.weaviate_url.startswith("https"),
        auth_credentials=auth,
    )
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
