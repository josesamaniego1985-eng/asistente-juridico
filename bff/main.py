"""BFF (Backend for Frontend) del asistente jurídico.

- Inicio de sesión SSO con OIDC (código de autorización con PKCE) usando Authlib.
- Los tokens quedan en el servidor; el navegador solo tiene una cookie HttpOnly con un id opaco.
- El despacho sale de la identidad (claim `tenant` o dominio del correo), nunca de lo que mande el navegador.
- /api/* reenvía a la API (directo en DEV) o a Apigee con el ID token (PRE y PRO), respetando el streaming SSE.
"""

import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from bff.config import BffConfig
from bff.sesiones import Sesiones, SesionesEnMemoria, SesionesMongo

COOKIE = "sid"
CABECERA_CSRF = "X-BFF"  # una cabecera propia obliga al navegador a hacer preflight CORS en pedidos de otro sitio
USUARIO_DEMO = {"usuario": "demo@estudio-demo.com.py", "nombre": "Usuario de prueba", "despacho": "despacho-demo"}


def despacho_de(claims: dict, cfg: BffConfig) -> str | None:
    """El despacho viene del proveedor de identidad: claim `tenant` o, si no, el correo verificado o su dominio."""
    if claims.get("tenant"):
        return str(claims["tenant"])
    correo = str(claims.get("email", "")).lower()
    if "@" in correo and claims.get("email_verified") is True:
        # Primero el correo exacto (útil con cuentas personales), después el dominio del estudio.
        mapa = cfg.despachos_por_dominio
        return mapa.get(correo) or mapa.get(correo.rsplit("@", 1)[1])
    return None


METADATA = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"


class TokenDeServicio:  # pragma: no cover - solo existe dentro de Google Cloud
    """ID token de la cuenta de servicio del BFF, para invocar la API privada de Cloud Run (modo directo)."""

    def __init__(self, audiencia: str) -> None:
        self.audiencia, self._token, self._vence = audiencia, "", 0.0

    async def obtener(self) -> str:
        if time.time() > self._vence:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(METADATA, params={"audience": self.audiencia}, headers={"Metadata-Flavor": "Google"})
                r.raise_for_status()
            self._token, self._vence = r.text, time.time() + 45 * 60  # Google lo emite por 1 hora
        return self._token


def crear_bff(cfg: BffConfig | None = None, sesiones: Sesiones | None = None, transporte=None) -> FastAPI:
    cfg = cfg or BffConfig.desde_entorno()
    sesiones = sesiones or (SesionesMongo(cfg.mongodb_uri) if cfg.mongodb_uri else SesionesEnMemoria())
    seguro = cfg.entorno != "dev"
    token_servicio = TokenDeServicio(cfg.api_audiencia) if cfg.api_audiencia else None

    @asynccontextmanager
    async def ciclo(app: FastAPI):
        app.state.http = httpx.AsyncClient(base_url=cfg.api_url, timeout=httpx.Timeout(10, read=120), transport=transporte)
        yield
        await app.state.http.aclose()

    app = FastAPI(title="BFF asistente jurídico", lifespan=ciclo)
    # Cookie firmada y de vida corta, solo para el state/nonce/PKCE del flujo OIDC.
    app.add_middleware(SessionMiddleware, secret_key=cfg.secreto, session_cookie="bff_flujo", max_age=600, https_only=seguro)

    oauth = None
    if cfg.oidc_discovery and cfg.oidc_client_id:
        from authlib.integrations.starlette_client import OAuth

        oauth = OAuth()
        oauth.register(
            "oidc",
            server_metadata_url=cfg.oidc_discovery,
            client_id=cfg.oidc_client_id,
            client_secret=cfg.oidc_client_secret,
            client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
        )

    def abrir_sesion(datos: dict) -> RedirectResponse:
        sid = sesiones.crear(datos, cfg.duracion_sesion_s)
        r = RedirectResponse("/", status_code=303)
        r.set_cookie(COOKIE, sid, max_age=cfg.duracion_sesion_s, httponly=True, secure=seguro, samesite="lax", path="/")
        return r

    def sesion_actual(request: Request) -> dict:
        datos = sesiones.leer(request.cookies.get(COOKIE, ""))
        if not datos:
            raise HTTPException(status_code=401, detail="Sesión no iniciada")
        return datos

    @app.get("/auth/login")
    async def login(request: Request):
        if cfg.login_simulado:
            return abrir_sesion(dict(USUARIO_DEMO))
        if oauth is None:
            raise HTTPException(status_code=503, detail="Proveedor OIDC no configurado")
        return await oauth.oidc.authorize_redirect(request, str(request.url_for("callback")))

    @app.get("/auth/callback", name="callback")
    async def callback(request: Request):  # pragma: no cover - requiere un proveedor OIDC real
        if oauth is None:
            raise HTTPException(status_code=503, detail="Proveedor OIDC no configurado")
        token = await oauth.oidc.authorize_access_token(request)
        claims = token.get("userinfo") or {}
        despacho = despacho_de(claims, cfg)
        if not despacho:
            return JSONResponse({"error": "Tu cuenta no pertenece a un despacho habilitado"}, status_code=403)
        return abrir_sesion(
            {
                "usuario": claims.get("email", claims.get("sub")),
                "nombre": claims.get("name", ""),
                "despacho": despacho,
                "id_token": token.get("id_token"),
                "vence_token": int(claims.get("exp", 0)),
            }
        )

    @app.get("/auth/me")
    async def yo(sesion: Annotated[dict, Depends(sesion_actual)]):
        return {k: sesion[k] for k in ("usuario", "nombre", "despacho")}

    @app.post("/auth/logout")
    async def logout(request: Request):
        sesiones.borrar(request.cookies.get(COOKIE, ""))
        r = JSONResponse({"estado": "sesión cerrada"})
        r.delete_cookie(COOKIE, path="/")
        return r

    @app.api_route("/api/{ruta:path}", methods=["GET", "POST"])
    async def reenviar(ruta: str, request: Request, sesion: Annotated[dict, Depends(sesion_actual)]):
        if request.headers.get(CABECERA_CSRF) != "1":
            raise HTTPException(status_code=403, detail="Falta la cabecera X-BFF")
        if not ruta.startswith("v1/"):
            raise HTTPException(status_code=404)
        cabeceras = {"Content-Type": request.headers.get("content-type", "application/json")}
        if cfg.upstream == "apigee":
            if sesion.get("vence_token", 0) < time.time() + 30:
                raise HTTPException(status_code=401, detail="Sesión vencida")
            cabeceras["Authorization"] = f"Bearer {sesion['id_token']}"
        else:
            cabeceras["X-Tenant-Id"] = sesion["despacho"]
            if token_servicio:  # pragma: no cover - solo en Cloud Run
                cabeceras["Authorization"] = f"Bearer {await token_servicio.obtener()}"
        pedido = request.app.state.http.build_request(
            request.method, "/" + ruta, params=request.query_params, headers=cabeceras, content=await request.body()
        )
        respuesta = await request.app.state.http.send(pedido, stream=True)
        tipo = respuesta.headers.get("content-type", "application/json")
        return StreamingResponse(
            respuesta.aiter_raw(),
            status_code=respuesta.status_code,
            media_type=tipo,
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
            background=_cerrar(respuesta),
        )

    @app.get("/salud")
    async def salud():
        return {"estado": "ok", "entorno": cfg.entorno, "upstream": cfg.upstream}

    web = Path(os.getenv("WEB_DIR", str(Path(__file__).resolve().parent.parent / "web" / "dist")))
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app


def _cerrar(respuesta: httpx.Response):
    from starlette.background import BackgroundTask

    return BackgroundTask(respuesta.aclose)


app = crear_bff()
