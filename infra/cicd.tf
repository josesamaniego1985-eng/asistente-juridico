# ---------- Despliegue desde GitHub Actions sin claves (Workload Identity Federation) ----------
resource "google_service_account" "despliegue" {
  account_id   = "despliegue-${local.sufijo}"
  display_name = "GitHub Actions despliega en ${var.entorno}"
}

resource "google_project_iam_member" "despliegue_run" {
  project = var.proyecto
  role    = "roles/run.developer"
  member  = "serviceAccount:${google_service_account.despliegue.email}"
}

resource "google_artifact_registry_repository_iam_member" "despliegue_push" {
  location   = google_artifact_registry_repository.imagenes.location
  repository = google_artifact_registry_repository.imagenes.name
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.despliegue.email}"
}

resource "google_service_account_iam_member" "despliegue_actua_como" {
  for_each           = { api = google_service_account.api.name, litellm = google_service_account.litellm.name, mcp = google_service_account.mcp.name }
  service_account_id = each.value
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.despliegue.email}"
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  depends_on                = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-oidc"
  attribute_mapping = {
    "google.subject"        = "assertion.sub"
    "attribute.repository"  = "assertion.repository"
    "attribute.environment" = "assertion.environment"
  }
  # Cada proyecto solo confía en el "environment" de GitHub con su mismo nombre (dev, pre, pro):
  # PRO exige la aprobación manual configurada en ese environment de GitHub.
  attribute_condition = "assertion.repository == '${var.repo_github}' && assertion.environment == '${var.entorno}'"
  oidc { issuer_uri = "https://token.actions.githubusercontent.com" }
}

resource "google_service_account_iam_member" "github_usa_despliegue" {
  service_account_id = google_service_account.despliegue.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.environment/${var.entorno}"
}
