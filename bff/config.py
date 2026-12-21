"""Configuración del BFF (Backend for Frontend)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _mapa(valor: str) -> dict[str, str]:
    # "estudio-a.com.py=despacho-a,estudio-b.com=despacho-b" -> {dominio: despacho}
    pares = (p.split("=", 1) for p in valor.split(",") if "=" in p)
    return {k.strip().lower(): v.strip() for k, v in pares}


@dataclass(frozen=True)
class BffConfig:
    entorno: str = "dev"
    secreto: str = "solo-para-desarrollo-cambiar"
    api_url: str = "http://localhost:8080"
    # "directo": el BFF pone X-Tenant-Id (desarrollo). "apigee": manda el ID token y Apigee pone el despacho.
    upstream: str = "directo"
    oidc_discovery: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    despachos_por_dominio: dict[str, str] = field(default_factory=dict)
    login_simulado: bool = False
    mongodb_uri: str = ""
    # En Cloud Run, modo directo: audiencia del ID token para invocar la API protegida por IAM.
    api_audiencia: str = ""
    duracion_sesion_s: int = 8 * 3600

    @staticmethod
    def desde_entorno() -> BffConfig:
        entorno = os.getenv("ENTORNO", "dev").lower()
        cfg = BffConfig(
            entorno=entorno,
            secreto=os.getenv("BFF_SECRETO", "solo-para-desarrollo-cambiar"),
            api_url=os.getenv("API_URL", "http://localhost:8080").rstrip("/"),
            upstream=os.getenv("UPSTREAM", "directo").lower(),
            oidc_discovery=os.getenv("OIDC_DISCOVERY", ""),
            oidc_client_id=os.getenv("OIDC_CLIENT_ID", ""),
            oidc_client_secret=os.getenv("OIDC_CLIENT_SECRET", ""),
            despachos_por_dominio=_mapa(os.getenv("DESPACHOS_POR_DOMINIO", "")),
            login_simulado=os.getenv("LOGIN_SIMULADO", "false").lower() == "true",
            mongodb_uri=os.getenv("MONGODB_URI", ""),
            api_audiencia=os.getenv("API_AUDIENCIA", ""),
        )
        cfg.validar()
        return cfg

    def validar(self) -> None:
        if self.entorno != "dev":
            if self.login_simulado:
                raise ValueError("El login simulado solo se permite en DEV")
            if self.secreto == "solo-para-desarrollo-cambiar":
                raise ValueError("BFF_SECRETO es obligatorio fuera de DEV")
            if not (self.oidc_discovery and self.oidc_client_id):
                raise ValueError("Fuera de DEV hace falta un proveedor OIDC")
        if self.upstream not in ("directo", "apigee"):
            raise ValueError("UPSTREAM debe ser 'directo' o 'apigee'")
        if self.entorno == "pro" and self.upstream != "apigee":
            raise ValueError("En PRO el BFF pasa siempre por Apigee")
