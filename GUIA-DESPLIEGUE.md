# Guía de despliegue

## 1. Local con servicios reales (Docker)
1. `cp .env.example .env` y completar `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_CLOUD_PROJECT`, `LITELLM_MASTER_KEY` y `LITELLM_API_KEY` (el mismo valor).
2. `docker compose up -d`
3. `python scripts/cargar_normativa.py` (crea la colección multi-tenant y carga la normativa en `publico`).
4. Probar: `curl -N -X POST localhost:8000/v1/consultas/stream -H 'X-Tenant-Id: despacho-demo' -H 'Content-Type: application/json' -d '{"consulta":"hábeas data"}'`
5. Opik: crear cuenta gratuita en comet.com/opik, poner `OPIK_API_KEY`, `OPIK_WORKSPACE` y `OPIK_ACTIVO=true`. Luego `python -m evaluacion.evaluar --opik`.

## 2. Google Cloud, entorno DEV desde Cloud Shell (sin instalar nada)
1. Cuentas gratuitas: Google Cloud (crédito de prueba), MongoDB Atlas (M0; en Network Access permitir 0.0.0.0/0 para la demo), Weaviate Cloud (Sandbox) y, opcional, Opik.
2. En la consola de Google Cloud crear el proyecto y abrir Cloud Shell (ícono `>_`).
3. `git clone https://github.com/josesamaniego1985-eng/asistente-juridico && cd asistente-juridico`
4. Bucket para el estado: `gcloud storage buckets create gs://PROYECTO-tfstate --location=us-central1`
5. Editar `infra/entornos/dev.tfvars` (proyecto, weaviate_url y, si hay, opik_workspace).
6. Primero los secretos:
   ```
   cd infra
   terraform init -backend-config="bucket=PROYECTO-tfstate" -backend-config="prefix=asistente-juridico/dev"
   terraform apply -var-file=entornos/dev.tfvars -target=google_secret_manager_secret.externos -target=google_secret_manager_secret.bff -target=google_secret_manager_secret_version.litellm_master_key -target=google_artifact_registry_repository.imagenes
   ```
7. Cargar los valores (pega el valor y Enter, después Ctrl+D):
   `for s in anthropic-api-key openai-api-key mongodb-uri weaviate-api-key opik-api-key oidc-client-secret; do echo "== $s"; gcloud secrets versions add $s --data-file=-; done`
   Si no tenés clave de OpenAI u Opik, escribí `sin-clave`. En `oidc-client-secret` escribí `pendiente` (se completa en el paso 13).
8. Todo lo demás: `terraform apply -var-file=entornos/dev.tfvars` y `cd ..`
9. Imágenes y despliegue: `bash scripts/desplegar_dev.sh PROYECTO` (al final muestra `/salud` en verde).
10. Cargar la normativa en Weaviate:
   ```
   pip install -r requirements.txt
   export WEAVIATE_URL=... WEAVIATE_API_KEY=... LITELLM_URL=$(gcloud run services describe litellm-dev --region us-central1 --format 'value(status.url)')
   export LITELLM_API_KEY=$(gcloud secrets versions access latest --secret litellm-master-key)
   python scripts/cargar_normativa.py
   ```
11. Probar con streaming:
   ```
   URL=$(gcloud run services describe asistente-api-dev --region us-central1 --format 'value(status.url)')
   curl -N -X POST "$URL/v1/consultas/stream" -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
     -H 'X-Tenant-Id: despacho-demo' -H 'Content-Type: application/json' -d '{"consulta":"¿Qué garantía protege mis datos en un registro?"}'
   ```
12. Golden set contra lo desplegado: `python -m evaluacion.evaluar --url "$URL" --token "$(gcloud auth print-identity-token)" --minimo 0.9`
13. Inicio de sesión con Google (SSO del BFF):
   1. En la consola: **APIs y servicios → Pantalla de consentimiento de OAuth**: tipo Externo, en modo de prueba, y agregar tu correo como usuario de prueba.
   2. **Credenciales → Crear credenciales → ID de cliente de OAuth → Aplicación web**. URI de redirección autorizado: la URL del BFF (la muestra `desplegar_dev.sh` al final) + `/auth/callback`.
   3. Guardar el secreto: `gcloud secrets versions add oidc-client-secret --data-file=-` (pegar el secreto del cliente, Enter, Ctrl+D).
   4. En `infra/entornos/dev.tfvars` completar `oidc_client_id` y `despachos_por_dominio = "tu-correo@gmail.com=despacho-demo"` (solo esas cuentas entran).
   5. `cd infra && terraform apply -var-file=entornos/dev.tfvars && cd ..` y abrir la URL del BFF: pide iniciar sesión con Google y después muestra el asistente.

PRE y PRO se repiten con su propio proyecto y tfvars. Los nombres de modelos de `litellm/config.yaml` se ajustan a los vigentes de cada proveedor.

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
