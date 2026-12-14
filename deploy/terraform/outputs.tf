output "collector_url" { value = google_cloud_run_v2_service.collector.uri }
output "reports_url" { value = google_cloud_run_v2_service.reports.uri }
output "worker_url" { value = google_cloud_run_v2_service.worker.uri }
output "sgtm_url" { value = var.enable_sgtm ? google_cloud_run_v2_service.sgtm[0].uri : null }
output "registry" { value = "${var.region}-docker.pkg.dev/${var.project}/${google_artifact_registry_repository.attrib.repository_id}" }
