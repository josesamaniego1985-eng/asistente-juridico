# Asistente jurídico con IA (demo de portafolio)

[![CI](https://github.com/josesamaniego1985-eng/asistente-juridico/actions/workflows/ci.yml/badge.svg)](https://github.com/josesamaniego1985-eng/asistente-juridico/actions/workflows/ci.yml)

Asistente para despachos de abogados de Paraguay: responde consultas citando norma y artículo,
redacta borradores de escritos y agenda vencimientos procesales. Construido de punta a punta
como lo pide un puesto de **Backend de IA y Plataforma Cloud**.

> Demo de portafolio. La base normativa son **fichas de resumen** de la Constitución Nacional
> (garantías) y del Título Preliminar del Código Civil, tomadas de la BACN el 17/12/2026.
> No son el texto oficial. No contiene datos de clientes reales.

![Interfaz: la respuesta llega en vivo con las etapas de los agentes y las fuentes citadas](docs/interfaz.png)

![Revisión editorial: citas verificadas contra la base, observaciones y sugerencias de estilo](docs/revision.png)

## Arquitectura

```
Navegador ──cookie──> BFF (SSO/OIDC, sesión en servidor, Vue 3)
                         │ ID token del usuario
                         v
                      Apigee X ──ID token──> Cloud Run: API FastAPI ──> LiteLLM ──> Claude / OpenAI / Gemini (Vertex)
                      (JWT, cuota por despacho,        │  LangGraph: supervisor + sub-agentes
                       picos, KVM, SSE)                 ├─> Weaviate (RAG híbrido, multi-tenant)
                                                        ├─> MongoDB (estado de cada conversación)
                                                        └─> Opik (trazas y evaluación)
Claude Desktop / Code ──MCP──> Cloud Run: servidor FastMCP ──> Gmail, Calendar, adjuntos
```

| Pieza | Dónde | Qué demuestra |
|---|---|---|
| Interfaz y SSO | `web/`, `bff/` | Vue 3 + TypeScript con la respuesta en vivo, etapas y fuentes. BFF con Authlib: inicio de sesión OIDC (código + PKCE), sesión guardada en el servidor (cookie HttpOnly con un id opaco), despacho tomado de la identidad y nunca del navegador, cabecera anti-CSRF, reenvío del streaming SSE a Apigee con el ID token. |
| Revisión editorial | `app/revision.py`, `POST /v1/revisiones` | Segundo asistente: revisa un escrito antes de la firma. Verifica cada cita (norma y artículo) contra la base normativa y marca las que no encuentra para verificar a mano, señala datos pendientes, oraciones largas y mayúsculas, y suma sugerencias de estilo del LLM que solo se aceptan si el fragmento existe en el texto. |
| Agentes | `app/agentes/grafo.py` | LangGraph con supervisor (modelo rápido) e investigador y redactor (modelo principal). La decisión del LLM se valida con reglas: nunca responde sin investigar, sin bucles, tope de pasos. |
| API y streaming | `app/main.py` | FastAPI con SSE (`etapa`, `fuentes`, `token`, `fin`), validación de entrada, control de acceso multi-tenant. |
| RAG | `app/retriever.py`, `scripts/cargar_normativa.py` | Weaviate con multi-tenancy nativo (normativa pública + documentos de cada despacho) y búsqueda híbrida BM25 + vectores. |
| Memoria | `app/dependencias.py` | Checkpointer de LangGraph en MongoDB; el hilo incluye el despacho, así dos despachos nunca comparten estado. |
| Multi-proveedor | `litellm/config.yaml`, `app/llm.py` | La app pide alias (`juridico-principal`, `juridico-rapido`); LiteLLM enruta a Claude, Gemini u OpenAI con fallback y traza en Opik. |
| Prompts por entorno | `prompts/{dev,pre,pro}/` | Versión en cada respuesta y traza; un cambio se prueba en DEV, se valida en PRE y recién pasa a PRO. |
| LLMOps | `evaluacion/` | Golden set jurídico (12 casos) con métricas propias: citas correctas, sin artículos inventados, aviso profesional, borrador cuando corresponde. Corre local, contra la API desplegada y como experimento en Opik. Prueba de carga con Locust (tiempo al primer token). |
| MCP | `mcp_server/` | FastMCP con Gmail (buscar, leer, **solo borradores**), adjuntos (tipos y tamaño controlados), Calendar (vencimientos con recordatorios) y cálculo de días hábiles. Tests en memoria y prueba de humo de la imagen. |
| API Management | `apigee/` | Proxy Apigee X + shared flow: VerifyJWT (OIDC), SpikeArrest, Quota por despacho con límite desde KVM, Target Server por entorno, autenticación a Cloud Run con ID token, EventFlow para SSE. apigeelint sin errores ni avisos y script de cobertura de políticas. |
| Cloud | `infra/` | Terraform: Cloud Run (BFF público; API, LiteLLM y MCP privados), Secret Manager, cuentas de servicio por servicio, Workload Identity Federation por environment de GitHub, Target Server y KVM de Apigee. Un proyecto y un estado por entorno. |
| CI/CD | `.github/workflows/` | Lint, pruebas con cobertura mínima del 90 %, golden set, gitleaks, apigeelint, Terraform, imágenes con prueba de humo. main → DEV; release → PRE (golden set con modelos reales, umbral 0.9) → PRO con aprobación manual. release-please con Conventional Commits. |

## Probar en 2 minutos (sin claves)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest --cov                     # 61 pruebas, cobertura 98 %
python -m evaluacion.evaluar --minimo 0.9  # golden set jurídico
uvicorn app.main:app --reload              # MODO=simulado por defecto
curl -N -X POST localhost:8000/v1/consultas/stream -H 'X-Tenant-Id: despacho-demo' \
     -H 'Content-Type: application/json' -d '{"consulta":"Redactá un escrito de amparo"}'
```

Interfaz web (Vue 3 + TypeScript): `cd web && npm ci && npm run build`, y uvicorn la sirve en
`http://localhost:8000/`. Con inicio de sesión (BFF, usuario de prueba):
`uvicorn app.main:app --port 8080` y en otra terminal
`LOGIN_SIMULADO=true API_URL=http://localhost:8080 uvicorn bff.main:app --port 8000`. Para desarrollarla con recarga: `npm run dev` (Vite reenvía la API).
La respuesta llega por SSE con `fetch` y un lector propio (`web/src/sse.ts`), porque
`EventSource` no admite POST.

El modo simulado usa un LLM determinista y RAG en memoria. Su supervisor decide por palabras
clave y confunde "mi nota" con un pedido de redacción: la métrica `borrador_cuando_corresponde`
lo detecta (0,92). Es justamente para eso que existe el golden set.

Con servicios reales: `cp .env.example .env`, completar claves, `docker compose up -d`,
`python scripts/cargar_normativa.py` y `MODO=real`.

## Conectar el servidor MCP a Claude

```json
{ "mcpServers": { "correo-juridico": { "command": "python", "args": ["-m", "mcp_server.servidor"], "cwd": "RUTA/asistente-juridico" } } }
```

## Decisiones

- **El abogado decide.** El MCP solo crea borradores; las respuestas cierran con un aviso; PRO exige aprobación manual.
- **No inventar normas.** Prompt, guardas del grafo y métrica `sin_citas_inventadas` apuntan a lo mismo.
- **Aislamiento por despacho** en cuatro capas: identidad en el BFF, claim del JWT en Apigee, lista de despachos en la API y tenant en Weaviate y MongoDB.
- **El navegador nunca ve un token.** El BFF guarda los tokens en el servidor; el inicio de sesión simulado solo existe en DEV y la configuración lo rechaza en PRE y PRO. Con Apigee, el proveedor de identidad debe emitir el claim `tenant` (Entra ID, Auth0 o Keycloak lo permiten); en DEV alcanza con la lista correo=despacho.

## Pendiente

Probado: pruebas unitarias e integración en memoria, servidor API y MCP levantados por HTTP,
apigeelint, `terraform validate`. **No probado todavía contra servicios reales** (Weaviate,
MongoDB, LiteLLM, Opik, Apigee, Google Cloud, proveedor OIDC real): ver `GUIA-DESPLIEGUE.md`.
El inicio de sesión se probó con el usuario simulado y con pruebas del flujo; el intercambio con
Google se prueba al desplegar (paso 13 de la guía).
