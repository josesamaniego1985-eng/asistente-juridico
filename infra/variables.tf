variable "proyecto" {
  description = "Proyecto de Google Cloud de ESTE entorno (uno por entorno: dev, pre, pro)"
  type        = string
}

variable "entorno" {
  type = string
  validation {
    condition     = contains(["dev", "pre", "pro"], var.entorno)
    error_message = "entorno debe ser dev, pre o pro."
  }
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "repo_github" {
  description = "Repositorio que puede desplegar (usuario/repo)"
  type        = string
}

variable "tenants_permitidos" {
  description = "Despachos habilitados, separados por coma"
  type        = string
  default     = "despacho-demo"
}

variable "weaviate_url" {
  description = "URL del clúster de Weaviate Cloud"
  type        = string
}

variable "apigee_service_account" {
  description = "Cuenta de servicio con la que Apigee llama a Cloud Run (vacío = sin Apigee todavía)"
  type        = string
  default     = ""
}

variable "apigee_env_id" {
  description = "organizations/ORG/environments/ENV de Apigee X (vacío = no crea Target Server ni KVM)"
  type        = string
  default     = ""
}

variable "mcp_invocadores" {
  description = "Miembros IAM que pueden usar el servidor MCP (ej. user:abogado@despacho.com)"
  type        = list(string)
  default     = []
}

variable "imagen_inicial" {
  type    = string
  default = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "opik_workspace" {
  description = "Workspace de Opik (Comet) donde quedan trazas y experimentos"
  type        = string
  default     = ""
}
