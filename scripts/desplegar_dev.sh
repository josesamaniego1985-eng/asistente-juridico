#!/usr/bin/env bash
# Construye las tres imágenes con Cloud Build y las despliega en el entorno DEV.
# Uso (en Cloud Shell, dentro del repo):  bash scripts/desplegar_dev.sh MI-PROYECTO
set -euo pipefail
PROYECTO="$1"; REGION="${REGION:-us-central1}"; E="${ENTORNO:-dev}"
R="${REGION}-docker.pkg.dev/${PROYECTO}/imagenes"
gcloud config set project "$PROYECTO" >/dev/null
gcloud services enable cloudbuild.googleapis.com >/dev/null

construir() {  # $1 nombre de imagen, $2 Dockerfile
  cat > /tmp/cloudbuild.yaml <<YAML
steps:
- name: gcr.io/cloud-builders/docker
  args: ["build", "-t", "$R/$1:manual", "-f", "$2", "."]
images: ["$R/$1:manual"]
YAML
  gcloud builds submit --config /tmp/cloudbuild.yaml --quiet .
}

construir litellm Dockerfile.litellm
construir asistente-api Dockerfile
construir mcp-correo Dockerfile.mcp
construir asistente-bff Dockerfile.bff

gcloud run deploy "litellm-$E" --image "$R/litellm:manual" --region "$REGION" --quiet
gcloud run deploy "asistente-api-$E" --image "$R/asistente-api:manual" --region "$REGION" --quiet
gcloud run deploy "mcp-correo-$E" --image "$R/mcp-correo:manual" --region "$REGION" --quiet
gcloud run deploy "asistente-bff-$E" --image "$R/asistente-bff:manual" --region "$REGION" --quiet

URL=$(gcloud run services describe "asistente-api-$E" --region "$REGION" --format 'value(status.url)')
echo "API: $URL"
curl -fsS -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$URL/salud" && echo
echo "Interfaz (BFF): $(gcloud run services describe "asistente-bff-$E" --region "$REGION" --format 'value(status.url)')"
