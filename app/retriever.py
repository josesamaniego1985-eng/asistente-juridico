"""Recuperación de normativa (RAG).

- RetrieverWeaviate: producción. Colección "Normativa" con multi-tenancy nativo de Weaviate:
  la normativa pública vive en el tenant "publico" y los documentos de cada despacho en el suyo,
  así un despacho nunca recupera documentos de otro.
- RetrieverMemoria: pruebas y demo sin servicios externos (búsqueda por palabras).
"""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

CARPETA_NORMATIVA = Path(__file__).resolve().parent.parent / "data" / "normativa"
TENANT_PUBLICO = "publico"
COLECCION = "Normativa"


@dataclass(frozen=True)
class Ficha:
    norma: str
    norma_corta: str
    articulo: str
    titulo: str
    texto: str
    fuente_url: str
    tenant: str = TENANT_PUBLICO

    @property
    def cita(self) -> str:
        return f"{self.norma_corta}, art. {self.articulo}"

    def como_dict(self) -> dict:
        return asdict(self) | {"cita": self.cita}


def cargar_fichas(carpeta: Path = CARPETA_NORMATIVA) -> list[Ficha]:
    fichas = []
    for archivo in sorted(carpeta.glob("*.json")):
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        for art in datos["articulos"]:
            fichas.append(
                Ficha(
                    norma=datos["norma"],
                    norma_corta=datos["norma_corta"],
                    articulo=art["articulo"],
                    titulo=art["titulo"],
                    texto=art["texto"],
                    fuente_url=datos["fuente_url"],
                )
            )
    return fichas


class Retriever(Protocol):
    async def buscar(self, consulta: str, tenant: str, k: int = 4) -> list[Ficha]: ...


_VACIAS = set(
    "a al algo como con cual de del el en es esta este la las le lo los me mi mis no o para por que qué se si sin "
    "su sus un una y ya puedo puede pueden hay tengo tiene quiero sobre ante segun según cuando donde art articulo".split()
)


def _palabras(texto: str) -> set[str]:
    plano = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return {p[:6] for p in re.findall(r"[a-z0-9]+", plano) if p not in _VACIAS and len(p) > 2}


class RetrieverMemoria:
    def __init__(self, fichas: list[Ficha] | None = None):
        self.fichas = fichas if fichas is not None else cargar_fichas()

    async def buscar(self, consulta: str, tenant: str, k: int = 4) -> list[Ficha]:
        buscadas = _palabras(consulta)
        puntajes = []
        for f in self.fichas:
            if f.tenant not in (TENANT_PUBLICO, tenant):
                continue
            titulo = _palabras(f.titulo)
            puntaje = 2 * len(buscadas & titulo) + len(buscadas & _palabras(f.texto))
            if puntaje:
                puntajes.append((puntaje, f))
        puntajes.sort(key=lambda p: -p[0])
        return [f for _, f in puntajes[:k]]


class RetrieverWeaviate:
    def __init__(self, cliente, gateway=None, modelo_embeddings: str = "embeddings"):
        self.cliente = cliente  # weaviate.WeaviateClient (v4)
        self.gateway = gateway
        self.modelo_embeddings = modelo_embeddings

    async def buscar(self, consulta: str, tenant: str, k: int = 4) -> list[Ficha]:
        vector = None
        if self.gateway is not None:
            vector = await self.gateway.embeber(consulta, self.modelo_embeddings)
        return await asyncio.to_thread(self._buscar, consulta, vector, tenant, k)

    def _buscar(self, consulta: str, vector, tenant: str, k: int) -> list[Ficha]:
        from weaviate.classes.query import MetadataQuery

        coleccion = self.cliente.collections.get(COLECCION)
        resultados = []
        for t in dict.fromkeys((TENANT_PUBLICO, tenant)):
            if not coleccion.tenants.exists(t):
                continue
            # Búsqueda híbrida: BM25 (palabras exactas, clave en derecho: "art. 135") + vector semántico.
            resp = coleccion.with_tenant(t).query.hybrid(
                query=consulta,
                vector=vector,
                alpha=0.5 if vector else 0.0,
                limit=k,
                return_metadata=MetadataQuery(score=True),
            )
            for obj in resp.objects:
                p = obj.properties
                resultados.append(
                    (
                        obj.metadata.score or 0.0,
                        Ficha(
                            norma=p["norma"],
                            norma_corta=p["norma_corta"],
                            articulo=p["articulo"],
                            titulo=p["titulo"],
                            texto=p["texto"],
                            fuente_url=p["fuente_url"],
                            tenant=t,
                        ),
                    )
                )
        resultados.sort(key=lambda r: -r[0])
        return [f for _, f in resultados[:k]]
