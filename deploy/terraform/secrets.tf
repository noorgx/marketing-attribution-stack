# Containers only. Values are added by hand (gcloud secrets versions add), never in Terraform state.
locals {
  secrets = {
    stream_keys           = [google_service_account.collector.email]
    report_api_keys       = [google_service_account.reports.email]
    ga4_api_secret        = [google_service_account.worker.email]
    meta_capi_token       = [google_service_account.worker.email]
    google_ads_dev_token  = [google_service_account.pipeline.email]
    google_ads_oauth      = [google_service_account.pipeline.email]
    google_ads_refresh    = [google_service_account.pipeline.email]
    meta_ads_token        = [google_service_account.pipeline.email]
    sgtm_container_config = [google_service_account.collector.email]
  }
  secret_access = flatten([for name, members in local.secrets : [for m in members : { name = name, member = m }]])
}

resource "google_secret_manager_secret" "s" {
  for_each  = local.secrets
  secret_id = "attrib-${replace(each.key, "_", "-")}"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "access" {
  for_each  = { for a in local.secret_access : "${a.name}-${a.member}" => a }
  secret_id = google_secret_manager_secret.s[each.value.name].id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value.member}"
}
