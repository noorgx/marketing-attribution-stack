terraform {
  required_version = ">= 1.9"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 7.0" }
  }
  # Remote state: uncomment and create the bucket first.
  # backend "gcs" { bucket = "attrib-tfstate" prefix = "prod" }
}

provider "google" {
  project = var.project
  region  = var.region
}
