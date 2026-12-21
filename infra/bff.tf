# ---------- BFF: inicio de sesión SSO e interfaz web (único servicio público) ----------
resource "google_service_account" "bff" {
  account_id   = "asistente-bff-${local.sufijo}"
  display_name = "BFF del asistente jurídico (${var.entorno})"
}

resource "google_service_account_iam_member" "despliegue_actua_como_bff" {
  service_account_id = google_service_account.bff.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.despliegue.email}"
}

# Firma la cookie del flujo OIDC. Se genera acá y no sale del proyecto.
resource "random_password" "bff_secreto" {
  length  = 48
  special = false
}

resource "google_secret_manager_secret" "bff" {
  for_each  = toset(["bff-secreto", "oidc-client-secret"])
  secret_id = each.value
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "bff_secreto" {
  secret      = google_secret_manager_secret.bff["bff-secreto"].id
  secret_data = random_password.bff_secreto.result
}

resource "google_secret_manager_secret_iam_member" "bff" {
  for_each  = toset(["bff-secreto", "oidc-client-secret", "mongodb-uri"])
  secret_id = each.value
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.bff.email}"
  depends_on = [
    google_secret_manager_secret.bff, google_secret_manager_secret.externos,
  ]
}

locals {
  # Con Apigee configurado, el BFF le manda el ID token del usuario; si no, llama directo a la API (solo DEV).
  bff_upstream = var.bff_upstream_url == "" ? "directo" : "apigee"
}

resource "google_cloud_run_v2_service" "bff" {
  name                = "asistente-bff-${local.sufijo}"
  location            = var.region
  deletion_protection = var.entorno == "pro"
  ingress             = "INGRESS_TRAFFIC_ALL"
  template {
    service_account                  = google_service_account.bff.email
    max_instance_request_concurrency = 80
    timeout                          = "300s"
    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }
    containers {
      image = var.imagen_inicial
      dynamic "env" {
        for_each = {
          ENTORNO               = var.entorno
          UPSTREAM              = local.bff_upstream
          API_URL               = local.bff_upstream == "apigee" ? var.bff_upstream_url : google_cloud_run_v2_service.api.uri
          API_AUDIENCIA         = local.bff_upstream == "apigee" ? "" : google_cloud_run_v2_service.api.uri
          OIDC_DISCOVERY        = var.oidc_discovery
          OIDC_CLIENT_ID        = var.oidc_client_id
          DESPACHOS_POR_DOMINIO = var.despachos_por_dominio
        }
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = { BFF_SECRETO = "bff-secreto", OIDC_CLIENT_SECRET = "oidc-client-secret", MONGODB_URI = "mongodb-uri" }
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
  depends_on = [google_secret_manager_secret_iam_member.bff]
}

# El BFF es la puerta pública: cualquiera llega a la pantalla de inicio de sesión.
resource "google_cloud_run_v2_service_iam_member" "bff_publico" {
  name     = google_cloud_run_v2_service.bff.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# En modo directo (DEV sin Apigee) el BFF invoca la API privada con su propia identidad.
resource "google_cloud_run_v2_service_iam_member" "api_desde_bff" {
  count    = local.bff_upstream == "directo" ? 1 : 0
  name     = google_cloud_run_v2_service.api.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.bff.email}"
}
