terraform {
  required_version = ">= 1.9"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }
  # Un estado por entorno:  terraform init -backend-config="prefix=asistente-juridico/dev"
  backend "gcs" {}
}

provider "google" {
  project = var.proyecto
  region  = var.region
}
