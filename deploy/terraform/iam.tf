# Least privilege: one service account per role.
resource "google_service_account" "collector" { account_id = "attrib-collector" }
resource "google_service_account" "worker" { account_id = "attrib-worker" }
resource "google_service_account" "pipeline" { account_id = "attrib-pipeline" }
resource "google_service_account" "reports" { account_id = "attrib-reports" }
resource "google_service_account" "pubsub_push" { account_id = "attrib-pubsub-push" }
resource "google_service_account" "scheduler" { account_id = "attrib-scheduler" }

resource "google_pubsub_topic_iam_member" "collector_publish" {
  topic  = google_pubsub_topic.events.id
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${google_service_account.collector.email}"
}

resource "google_pubsub_topic_iam_member" "worker_dlq" {
  topic  = google_pubsub_topic.dlq.id
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${google_service_account.worker.email}"
}

resource "google_bigquery_dataset_iam_member" "worker_raw" {
  dataset_id = google_bigquery_dataset.raw.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.worker.email}"
}

resource "google_project_iam_member" "worker_firestore" {
  project = var.project
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.worker.email}"
}

resource "google_project_iam_member" "pipeline_jobs" {
  project = var.project
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.pipeline.email}"
}

resource "google_bigquery_dataset_iam_member" "pipeline_write" {
  for_each = {
    raw          = google_bigquery_dataset.raw.dataset_id
    staging      = google_bigquery_dataset.staging.dataset_id
    intermediate = google_bigquery_dataset.intermediate.dataset_id
    marts        = google_bigquery_dataset.marts.dataset_id
  }
  dataset_id = each.value
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.pipeline.email}"
}

# The GA4 export dataset (analytics_<id>) is created by the GA4 link; grant read there by hand or here once it exists.

resource "google_project_iam_member" "reports_jobs" {
  project = var.project
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.reports.email}"
}

resource "google_bigquery_dataset_iam_member" "reports_read" {
  dataset_id = google_bigquery_dataset.marts.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.reports.email}"
}

resource "google_cloud_run_v2_service_iam_member" "push_invoker" {
  name     = google_cloud_run_v2_service.worker.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.pubsub_push.email}"
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_pipeline" {
  name     = google_cloud_run_v2_job.pipeline.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}
