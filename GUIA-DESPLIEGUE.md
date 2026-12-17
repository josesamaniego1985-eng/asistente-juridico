# Guía de despliegue

## 1. Local con servicios reales (Docker)
1. `cp .env.example .env` y completar `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_CLOUD_PROJECT`, `LITELLM_MASTER_KEY` y `LITELLM_API_KEY` (el mismo valor).
2. `docker compose up -d`
3. `python scripts/cargar_normativa.py` (crea la colección multi-tenant y carga la normativa en `publico`).
4. Probar: `curl -N -X POST localhost:8000/v1/consultas/stream -H 'X-Tenant-Id: despacho-demo' -H 'Content-Type: application/json' -d '{"consulta":"hábeas data"}'`
5. Opik: crear cuenta gratuita en comet.com/opik, poner `OPIK_API_KEY`, `OPIK_WORKSPACE` y `OPIK_ACTIVO=true`. Luego `python -m evaluacion.evaluar --opik`.

## 2. Google Cloud (un proyecto por entorno)
1. Crear los proyectos `...-dev`, `...-pre`, `...-pro` con facturación y un bucket para el estado de Terraform.
2. Completar `infra/entornos/<entorno>.tfvars`.
3. `cd infra && terraform init -backend-config="bucket=MI-BUCKET" -backend-config="prefix=asistente-juridico/dev"`
4. `terraform apply -var-file=entornos/dev.tfvars`
5. Cargar los secretos externos (una vez por entorno):
   `printf '%s' "VALOR" | gcloud secrets versions add anthropic-api-key --data-file=-` (igual para `openai-api-key`, `mongodb-uri`, `weaviate-api-key`, `opik-api-key`).
6. Desplegar la imagen oficial de LiteLLM en `litellm-<entorno>` con `litellm/config.yaml` (montado como secreto o en una imagen propia).
7. MongoDB Atlas (plan gratuito M0) y Weaviate Cloud (sandbox gratuito) sirven para DEV y PRE.

## 3. GitHub
1. Crear los environments `dev`, `pre` y `pro`; en `pro`, revisores obligatorios.
2. En cada uno, variables `GCP_PROJECT`, `GCP_WIF_PROVIDER` y `GCP_DEPLOY_SA` (salen de `terraform output`).
3. Crear la variable de repositorio `DESPLIEGUE_ACTIVO=true` (hasta entonces el despliegue no corre).
4. Activar en Settings > Actions > General: "Allow GitHub Actions to create and approve pull requests" (lo necesita release-please).
5. Commits con Conventional Commits (`feat:`, `fix:`, `chore:`). release-please abre el PR de versión; al fusionarlo se publica la release y se despliega PRE y luego PRO.

## 4. Apigee X (opcional, tiene costo)
1. Evaluación gratuita de 60 días: https://cloud.google.com/apigee/docs/api-platform/get-started/eval-orgs
2. Poner `apigee_env_id` y `apigee_service_account` en el tfvars y volver a aplicar (crea Target Server, KVM y permiso de invocación).
3. Subir el property set `apigee/entornos/oidc.properties` del entorno y definir la variable `APIGEE_ORG` y `APIGEE_BACKEND_SA` en GitHub.
