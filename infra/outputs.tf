output "api_url" { value = google_cloud_run_v2_service.api.uri }
output "litellm_url" { value = google_cloud_run_v2_service.litellm.uri }
output "mcp_url" { value = google_cloud_run_v2_service.mcp.uri }
output "wif_provider" { value = google_iam_workload_identity_pool_provider.github.name }
output "cuenta_despliegue" { value = google_service_account.despliegue.email }
output "bff_url" { value = google_cloud_run_v2_service.bff.uri }
