resource "google_pubsub_topic" "events" {
  name                       = "events"
  message_retention_duration = "86400s"
  depends_on                 = [google_project_service.apis]
}

resource "google_pubsub_topic" "dlq" {
  name                       = "events-dlq"
  message_retention_duration = "604800s"
}

resource "google_pubsub_subscription" "dlq_inspect" {
  name                       = "events-dlq-inspect"
  topic                      = google_pubsub_topic.dlq.id
  message_retention_duration = "604800s"
  expiration_policy { ttl = "" }
}

# One push subscription per destination: own retries, own DLQ, no head-of-line blocking.
resource "google_pubsub_subscription" "push" {
  for_each             = local.destinations
  name                 = "events-${each.key}"
  topic                = google_pubsub_topic.events.id
  ack_deadline_seconds = 60
  expiration_policy { ttl = "" }

  push_config {
    push_endpoint = "${google_cloud_run_v2_service.worker.uri}/push/${each.key}"
    oidc_token { service_account_email = google_service_account.pubsub_push.email }
  }
  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }
  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.dlq.id
    max_delivery_attempts = 5
  }
}

# Pub/Sub's service agent must be able to publish to the DLQ and ack the source subscription.
data "google_project" "this" {}

locals {
  pubsub_agent = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-pubsub.iam.gserviceaccount.com"
}

resource "google_pubsub_topic_iam_member" "dlq_publisher" {
  topic  = google_pubsub_topic.dlq.id
  role   = "roles/pubsub.publisher"
  member = local.pubsub_agent
}

resource "google_pubsub_subscription_iam_member" "dlq_subscriber" {
  for_each     = google_pubsub_subscription.push
  subscription = each.value.id
  role         = "roles/pubsub.subscriber"
  member       = local.pubsub_agent
}
