resource "google_bigquery_dataset" "raw" {
  dataset_id = "attrib_raw"
  location   = var.bq_location
  depends_on = [google_project_service.apis]
}

resource "google_bigquery_dataset" "staging" {
  dataset_id = "attrib_staging"
  location   = var.bq_location
}

resource "google_bigquery_dataset" "intermediate" {
  dataset_id = "attrib_intermediate"
  location   = var.bq_location
}

resource "google_bigquery_dataset" "marts" {
  dataset_id = "attrib_marts"
  location   = var.bq_location
}

# Same shape as the GA4 export; schemas are generated from code (scripts/export_contracts.py).
resource "google_bigquery_table" "events" {
  dataset_id          = google_bigquery_dataset.raw.dataset_id
  table_id            = "events"
  schema              = file("${path.module}/schemas/events.json")
  deletion_protection = true
  time_partitioning {
    type          = "DAY"
    expiration_ms = 1000 * 60 * 60 * 24 * 760
  }
  clustering = ["event_name", "user_pseudo_id"]
}

resource "google_bigquery_table" "ad_spend" {
  dataset_id          = google_bigquery_dataset.raw.dataset_id
  table_id            = "ad_spend"
  schema              = file("${path.module}/schemas/ad_spend.json")
  deletion_protection = true
  time_partitioning {
    type  = "MONTH"
    field = "date"
  }
  clustering = ["platform", "account_id"]
}

resource "google_bigquery_table" "attribution_markov" {
  dataset_id          = google_bigquery_dataset.raw.dataset_id
  table_id            = "attribution_markov"
  schema              = file("${path.module}/schemas/attribution_markov.json")
  deletion_protection = false
}
