resource "google_monitoring_notification_channel" "email" {
  count        = var.alert_email == "" ? 0 : 1
  display_name = "attrib alerts"
  type         = "email"
  labels       = { email_address = var.alert_email }
}

locals {
  channels = [for c in google_monitoring_notification_channel.email : c.id]
}

# Anything in the DLQ needs a look (SLO: zero dead letters per day).
resource "google_monitoring_alert_policy" "dlq" {
  display_name          = "attrib: messages in DLQ"
  combiner              = "OR"
  notification_channels = local.channels
  conditions {
    display_name = "events-dlq-inspect backlog > 0"
    condition_threshold {
      filter          = "resource.type = \"pubsub_subscription\" AND resource.labels.subscription_id = \"events-dlq-inspect\" AND metric.type = \"pubsub.googleapis.com/subscription/num_undelivered_messages\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "300s"
      aggregations {
        alignment_period   = "300s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
}

# Collector SLO: 99.9% non-5xx. Alert when 5xx rate passes 0.1% over 10 minutes.
resource "google_monitoring_alert_policy" "collector_5xx" {
  display_name          = "attrib: collector 5xx"
  combiner              = "OR"
  notification_channels = local.channels
  conditions {
    display_name = "5xx ratio > 0.1%"
    condition_monitoring_query_language {
      duration = "600s"
      query    = <<-MQL
        fetch cloud_run_revision
        | metric 'run.googleapis.com/request_count'
        | filter resource.service_name == 'attrib-collector'
        | align rate(10m)
        | group_by [], [errors: sum(if(metric.response_code_class == '5xx', val(), 0)), total: sum(val())]
        | value [ratio: errors / total]
        | condition ratio > 0.001
      MQL
    }
  }
}

# Push backlog: a destination falling behind.
resource "google_monitoring_alert_policy" "backlog" {
  display_name          = "attrib: push subscription backlog"
  combiner              = "OR"
  notification_channels = local.channels
  conditions {
    display_name = "oldest unacked message > 15 min"
    condition_threshold {
      filter          = "resource.type = \"pubsub_subscription\" AND starts_with(resource.labels.subscription_id, \"events-\") AND metric.type = \"pubsub.googleapis.com/subscription/oldest_unacked_message_age\""
      comparison      = "COMPARISON_GT"
      threshold_value = 900
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
}

resource "google_monitoring_uptime_check_config" "collector" {
  display_name = "attrib collector healthz"
  timeout      = "10s"
  period       = "60s"
  http_check {
    path    = "/healthz"
    use_ssl = true
    port    = 443
  }
  monitored_resource {
    type   = "uptime_url"
    labels = { project_id = var.project, host = trimprefix(google_cloud_run_v2_service.collector.uri, "https://") }
  }
}
