# ---------- Apigee X: Target Server y KVM del entorno (si ya hay organización de Apigee) ----------
resource "google_apigee_target_server" "backend" {
  count  = var.apigee_env_id == "" ? 0 : 1
  name   = "asistente-juridico-backend"
  env_id = var.apigee_env_id
  host   = trimprefix(google_cloud_run_v2_service.api.uri, "https://")
  port   = 443
  s_sl_info {
    enabled = true
  }
}

resource "google_apigee_environment_keyvaluemaps" "config" {
  count  = var.apigee_env_id == "" ? 0 : 1
  env_id = var.apigee_env_id
  name   = "asistente-juridico-config"
}

resource "google_apigee_environment_keyvaluemaps_entries" "cuotas" {
  for_each           = var.apigee_env_id == "" ? {} : { basico = "2000", profesional = "20000" }
  env_keyvaluemap_id = google_apigee_environment_keyvaluemaps.config[0].id
  name               = "cuota_plan_${each.key}"
  value              = each.value
}
