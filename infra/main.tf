locals {
  sufijo = var.entorno
  apis = [
    "run.googleapis.com", "artifactregistry.googleapis.com", "aiplatform.googleapis.com",
    "secretmanager.googleapis.com", "iam.googleapis.com", "iamcredentials.googleapis.com", "sts.googleapis.com",
  ]
  # Secretos cuyo valor se carga a mano (nunca en el repo ni en el estado de Terraform).
  secretos_externos = ["anthropic-api-key", "openai-api-key", "mongodb-uri", "weaviate-api-key", "opik-api-key"]
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "imagenes" {
  location      = var.region
  repository_id = "imagenes"
  format        = "DOCKER"
  depends_on    = [google_project_service.apis]
}

# ---------- Identidades (mínimo privilegio, una por servicio) ----------
resource "google_service_account" "api" {
  account_id   = "asistente-api-${local.sufijo}"
  display_name = "Asistente jurídico: API"
}

resource "google_service_account" "litellm" {
  account_id   = "litellm-${local.sufijo}"
  display_name = "Gateway LiteLLM"
}

resource "google_service_account" "mcp" {
  account_id   = "mcp-correo-${local.sufijo}"
  display_name = "Servidor MCP de correo y calendario"
}

resource "google_project_iam_member" "litellm_vertex" {
  project = var.proyecto
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.litellm.email}"
}

# ---------- Secretos ----------
resource "random_password" "litellm_master_key" {
  length  = 48
  special = false
}

resource "google_secret_manager_secret" "litellm_master_key" {
  secret_id = "litellm-master-key"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "litellm_master_key" {
  secret      = google_secret_manager_secret.litellm_master_key.id
  secret_data = "sk-${random_password.litellm_master_key.result}"
}

resource "google_secret_manager_secret" "externos" {
  for_each  = toset(local.secretos_externos)
  secret_id = each.value
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

locals {
  accesos_secretos = {
    "api-master"     = { secreto = google_secret_manager_secret.litellm_master_key.secret_id, sa = google_service_account.api.email }
    "litellm-master" = { secreto = google_secret_manager_secret.litellm_master_key.secret_id, sa = google_service_account.litellm.email }
    "api-mongo"      = { secreto = "mongodb-uri", sa = google_service_account.api.email }
    "api-weaviate"   = { secreto = "weaviate-api-key", sa = google_service_account.api.email }
    "litellm-claude" = { secreto = "anthropic-api-key", sa = google_service_account.litellm.email }
    "litellm-openai" = { secreto = "openai-api-key", sa = google_service_account.litellm.email }
    "litellm-opik"   = { secreto = "opik-api-key", sa = google_service_account.litellm.email }
    "api-opik"       = { secreto = "opik-api-key", sa = google_service_account.api.email }
  }
}

resource "google_secret_manager_secret_iam_member" "accesos" {
  for_each   = local.accesos_secretos
  secret_id  = each.value.secreto
  role       = "roles/secretmanager.secretAccessor"
  member     = "serviceAccount:${each.value.sa}"
  depends_on = [google_secret_manager_secret.externos]
}
