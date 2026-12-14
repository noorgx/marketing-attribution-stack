locals {
  apis = ["run", "pubsub", "bigquery", "firestore", "secretmanager", "cloudscheduler", "artifactregistry", "monitoring", "iam"]
  destinations = {
    warehouse = google_service_account.worker.email
    ga4       = google_service_account.worker.email
    meta      = google_service_account.worker.email
  }
}

resource "google_project_service" "apis" {
  for_each           = toset(local.apis)
  service            = "${each.value}.googleapis.com"
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "attrib" {
  location      = var.region
  repository_id = "attrib"
  format        = "DOCKER"
  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions { keep_count = 10 }
  }
  depends_on = [google_project_service.apis]
}

# Delivery log for GA4 sends. TTL policy deletes docs after expire_at.
resource "google_firestore_database" "default" {
  name        = "(default)"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"
  depends_on  = [google_project_service.apis]
}

resource "google_firestore_field" "deliveries_ttl" {
  database   = google_firestore_database.default.name
  collection = "deliveries"
  field      = "expire_at"
  ttl_config {}
}
