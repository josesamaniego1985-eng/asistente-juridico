# ---------- Gateway LiteLLM ----------
resource "google_cloud_run_v2_service" "litellm" {
  name                = "litellm-${local.sufijo}"
  location            = var.region
  deletion_protection = var.entorno == "pro"
  template {
    service_account = google_service_account.litellm.email
    scaling {
      min_instance_count = var.entorno == "pro" ? 1 : 0
      max_instance_count = 5
    }
    containers {
      image = var.imagen_inicial
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.proyecto
      }
      env {
        name  = "OPIK_WORKSPACE"
        value = var.opik_workspace
      }
      dynamic "env" {
        for_each = {
          LITELLM_MASTER_KEY = "litellm-master-key", ANTHROPIC_API_KEY = "anthropic-api-key",
          OPENAI_API_KEY     = "openai-api-key", OPIK_API_KEY = "opik-api-key"
        }
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }
    }
  }
  lifecycle { ignore_changes = [template[0].containers[0].image, client, client_version] }
  depends_on = [google_secret_manager_secret_iam_member.accesos]
}

# LiteLLM se protege con su master key (Secret Manager); Cloud Run lo deja llamar.
resource "google_cloud_run_v2_service_iam_member" "litellm_invocable" {
  name     = google_cloud_run_v2_service.litellm.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ---------- API del asistente (privada: solo Apigee y el pipeline de pruebas) ----------
resource "google_cloud_run_v2_service" "api" {
  name                = "asistente-api-${local.sufijo}"
  location            = var.region
  deletion_protection = var.entorno == "pro"
  template {
    service_account                  = google_service_account.api.email
    max_instance_request_concurrency = 40 # muchas conexiones SSE abiertas por instancia
    timeout                          = "300s"
    scaling {
      min_instance_count = var.entorno == "pro" ? 1 : 0
      max_instance_count = 10
    }
    containers {
      image = var.imagen_inicial
      resources {
        limits = { cpu = "1", memory = "1Gi" }
      }
      dynamic "env" {
        for_each = {
          ENTORNO      = var.entorno, MODO = "real", LITELLM_URL = google_cloud_run_v2_service.litellm.uri,
          WEAVIATE_URL = var.weaviate_url, TENANTS_PERMITIDOS = var.tenants_permitidos,
          OPIK_ACTIVO  = "true", OPIK_PROJECT_NAME = "asistente-juridico-${var.entorno}"
        }
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = {
          LITELLM_API_KEY  = "litellm-master-key", MONGODB_URI = "mongodb-uri",
          WEAVIATE_API_KEY = "weaviate-api-key", OPIK_API_KEY = "opik-api-key"
        }
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }
      startup_probe {
        http_get { path = "/salud" }
        period_seconds    = 5
        failure_threshold = 12
      }
    }
  }
  lifecycle { ignore_changes = [template[0].containers[0].image, client, client_version] }
  depends_on = [google_secret_manager_secret_iam_member.accesos]
}

resource "google_cloud_run_v2_service_iam_member" "api_apigee" {
  count    = var.apigee_service_account == "" ? 0 : 1
  name     = google_cloud_run_v2_service.api.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.apigee_service_account}"
}

resource "google_cloud_run_v2_service_iam_member" "api_pruebas_humo" {
  name     = google_cloud_run_v2_service.api.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.despliegue.email}"
}

# ---------- Servidor MCP (privado) ----------
resource "google_cloud_run_v2_service" "mcp" {
  name                = "mcp-correo-${local.sufijo}"
  location            = var.region
  deletion_protection = var.entorno == "pro"
  template {
    service_account = google_service_account.mcp.email
    scaling {
      max_instance_count = 3
    }
    containers {
      image = var.imagen_inicial
      env {
        name  = "MCP_BACKEND"
        value = var.entorno == "dev" ? "memoria" : "google"
      }
    }
  }
  lifecycle { ignore_changes = [template[0].containers[0].image, client, client_version] }
}

resource "google_cloud_run_v2_service_iam_member" "mcp_invocadores" {
  for_each = toset(concat(var.mcp_invocadores, ["serviceAccount:${google_service_account.despliegue.email}"]))
  name     = google_cloud_run_v2_service.mcp.name
  location = var.region
  role     = "roles/run.invoker"
  member   = each.value
}
