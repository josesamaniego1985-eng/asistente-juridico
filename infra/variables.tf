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

variable "oidc_discovery" {
  description = "URL de descubrimiento OIDC del proveedor de identidad (p. ej. https://accounts.google.com/.well-known/openid-configuration)"
  type        = string
  default     = "https://accounts.google.com/.well-known/openid-configuration"
}

variable "oidc_client_id" {
  description = "Client ID de la aplicación OIDC del BFF. El secreto va en Secret Manager (oidc-client-secret)."
  type        = string
  default     = ""
}

variable "despachos_por_dominio" {
  description = "Pares dominio=despacho o correo=despacho, separados por comas, para proveedores que no emiten el claim tenant"
  type        = string
  default     = ""
}

variable "bff_upstream_url" {
  description = "URL de Apigee para el BFF. Vacía = el BFF llama directo a la API (solo DEV)."
  type        = string
  default     = ""
}
