locals {
  common_env = {
    ATTRIB_MODE        = "gcp"
    ATTRIB_GCP_PROJECT = var.project
    ATTRIB_BQ_LOCATION = var.bq_location
    ATTRIB_LOG_LEVEL   = "INFO"
  }
}

resource "google_cloud_run_v2_service" "collector" {
  name                = "attrib-collector"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  template {
    service_account                  = google_service_account.collector.email
    max_instance_request_concurrency = 200
    scaling {
      min_instance_count = 1
      max_instance_count = 20
    }
    containers {
      image   = var.image
      command = ["attrib", "serve", "collector", "--port", "8080"]
      resources {
        limits   = { cpu = "1", memory = "512Mi" }
        cpu_idle = true
      }
      dynamic "env" {
        for_each = merge(local.common_env, {
          ATTRIB_ALLOWED_ORIGINS = join(",", var.allowed_origins)
          ATTRIB_SERVER_STREAMS  = "sgtm"
        })
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name = "ATTRIB_STREAM_KEYS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.s["stream_keys"].secret_id
            version = "latest"
          }
        }
      }
      startup_probe {
        http_get { path = "/healthz" }
      }
      liveness_probe {
        http_get { path = "/healthz" }
      }
    }
  }
}

resource "google_cloud_run_v2_service_iam_member" "collector_public" {
  name     = google_cloud_run_v2_service.collector.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers" # browsers post events; stream keys, CORS and rate limits guard the endpoint
}

# Pub/Sub push target. Not public: only the push service account can invoke it.
resource "google_cloud_run_v2_service" "worker" {
  name                = "attrib-worker"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  template {
    service_account                  = google_service_account.worker.email
    max_instance_request_concurrency = 80
    scaling {
      min_instance_count = 0
      max_instance_count = 20
    }
    containers {
      image   = var.image
      command = ["attrib", "serve", "worker", "--port", "8080"]
      resources {
        limits   = { cpu = "1", memory = "512Mi" }
        cpu_idle = true
      }
      dynamic "env" {
        for_each = merge(local.common_env, {
          ATTRIB_GA4_MEASUREMENT_ID = var.ga4_measurement_id
          ATTRIB_META_PIXEL_ID      = var.meta_pixel_id
        })
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = { ATTRIB_GA4_API_SECRET = "ga4_api_secret", ATTRIB_META_CAPI_TOKEN = "meta_capi_token" }
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.s[env.value].secret_id
              version = "latest"
            }
          }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_service" "reports" {
  name                = "attrib-reports"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  template {
    service_account = google_service_account.reports.email
    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }
    containers {
      image   = var.image
      command = ["attrib", "serve", "reports", "--port", "8080"]
      resources {
        limits   = { cpu = "1", memory = "512Mi" }
        cpu_idle = true
      }
      dynamic "env" {
        for_each = local.common_env
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name = "ATTRIB_REPORT_API_KEYS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.s["report_api_keys"].secret_id
            version = "latest"
          }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_service_iam_member" "reports_public" {
  name     = google_cloud_run_v2_service.reports.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "allUsers" # guarded by API keys in the app
}

# Daily job: ad spend, dbt, Markov, dbt marts.
resource "google_cloud_run_v2_job" "pipeline" {
  name                = "attrib-pipeline"
  location            = var.region
  deletion_protection = false
  template {
    task_count = 1
    template {
      service_account = google_service_account.pipeline.email
      timeout         = "3600s"
      max_retries     = 1
      containers {
        image   = var.image
        command = ["attrib", "pipeline"]
        resources {
          limits = { cpu = "2", memory = "2Gi" }
        }
        dynamic "env" {
          for_each = merge(local.common_env, { ATTRIB_DBT_TARGET = "bigquery", ATTRIB_ADS_ACCOUNTS = var.ads_accounts })
          content {
            name  = env.key
            value = env.value
          }
        }
        dynamic "env" {
          for_each = {
            ATTRIB_GOOGLE_ADS_DEVELOPER_TOKEN = "google_ads_dev_token"
            ATTRIB_GOOGLE_ADS_CLIENT_SECRET   = "google_ads_oauth"
            ATTRIB_GOOGLE_ADS_REFRESH_TOKEN   = "google_ads_refresh"
            ATTRIB_META_ADS_TOKEN             = "meta_ads_token"
          }
          content {
            name = env.key
            value_source {
              secret_key_ref {
                secret  = google_secret_manager_secret.s[env.value].secret_id
                version = "latest"
              }
            }
          }
        }
      }
    }
  }
}

resource "google_cloud_scheduler_job" "pipeline_daily" {
  name      = "attrib-pipeline-daily"
  region    = var.region
  schedule  = "30 6 * * *" # after the GA4 daily export lands
  time_zone = "Europe/Berlin"
  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project}/locations/${var.region}/jobs/${google_cloud_run_v2_job.pipeline.name}:run"
    oauth_token { service_account_email = google_service_account.scheduler.email }
  }
  retry_config { retry_count = 2 }
}

# Server-side GTM: official image, config string from the Tag Manager server container.
resource "google_cloud_run_v2_service" "sgtm" {
  count               = var.enable_sgtm ? 1 : 0
  name                = "sgtm"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  template {
    service_account = google_service_account.collector.email
    timeout         = "60s"
    scaling {
      min_instance_count = 2
      max_instance_count = 10
    }
    containers {
      image = "gcr.io/cloud-tagging-10302018/gtm-cloud-image:stable"
      resources {
        limits   = { cpu = "1", memory = "512Mi" }
        cpu_idle = false
      }
      env {
        name  = "PREVIEW_SERVER_URL"
        value = var.enable_sgtm ? google_cloud_run_v2_service.sgtm_preview[0].uri : ""
      }
      env {
        name = "CONTAINER_CONFIG"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.s["sgtm_container_config"].secret_id
            version = "latest"
          }
        }
      }
      startup_probe {
        http_get { path = "/healthy" }
      }
    }
  }
}

resource "google_cloud_run_v2_service" "sgtm_preview" {
  count               = var.enable_sgtm ? 1 : 0
  name                = "sgtm-preview"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  template {
    service_account = google_service_account.collector.email
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }
    containers {
      image = "gcr.io/cloud-tagging-10302018/gtm-cloud-image:stable"
      env {
        name  = "RUN_AS_PREVIEW_SERVER"
        value = "true"
      }
      env {
        name = "CONTAINER_CONFIG"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.s["sgtm_container_config"].secret_id
            version = "latest"
          }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_service_iam_member" "sgtm_public" {
  for_each   = var.enable_sgtm ? toset(["sgtm", "sgtm-preview"]) : toset([])
  name       = each.value
  location   = var.region
  role       = "roles/run.invoker"
  member     = "allUsers"
  depends_on = [google_cloud_run_v2_service.sgtm, google_cloud_run_v2_service.sgtm_preview]
}
