# ------------------------------------------------------------------------------
# Pub/Sub Module — Topics, Subscriptions, Dead Letter Queues, Schemas
# ------------------------------------------------------------------------------
# Creates Pub/Sub topics with subscriptions, dead letter topics for failed
# message handling, schema definitions, and IAM bindings.
#
# Topics:
#   transactions       — Financial transaction events
#   web-events         — User interaction events from web platforms
#   clicks             — Clickstream data for analytics
#   data-quality-alerts — System monitoring and DQ alert events
# ------------------------------------------------------------------------------

# ── Topics ─────────────────────────────────────────────────────────────────────

resource "google_pubsub_topic" "topics" {
  for_each = var.topics

  name    = "${var.name_prefix}-${var.environment}-${each.key}"
  project = var.project_id

  labels = merge(var.default_labels, {
    topic = each.key
  })

  # Message retention: how long unacknowledged messages are retained
  message_retention_duration = each.value.message_retention_duration != null ? each.value.message_retention_duration : "604800s"

  depends_on = []
}

# ── Dead Letter Topics ─────────────────────────────────────────────────────────
# Separate topics for messages that exceed delivery attempts.

resource "google_pubsub_topic" "dead_letter" {
  for_each = {
    for k, t in var.topics : k => t
    if length(t.subscriptions) > 0 && anytrue([
      for s in t.subscriptions : s.enable_dlq
    ])
  }

  name    = "${var.name_prefix}-${var.environment}-${each.key}-dlq"
  project = var.project_id

  labels = merge(var.default_labels, {
    topic    = each.key
    type     = "dead-letter"
  })
}

# ── Subscriptions ──────────────────────────────────────────────────────────────
# Each topic can have multiple subscriptions with different configurations.

locals {
  # Flatten subscriptions with their parent topic info
  subscriptions = flatten([
    for topic_key, topic in var.topics : [
      for sub in topic.subscriptions : {
        id                      = "${topic_key}:${sub.name}"
        topic_key               = topic_key
        sub_name                = "${var.name_prefix}-${var.environment}-${topic_key}-${sub.name}"
        ack_deadline_seconds    = sub.ack_deadline_seconds
        push_endpoint           = sub.push_endpoint
        enable_dlq              = sub.enable_dlq
        dlq_max_delivery_attempts = sub.dlq_max_delivery_attempts
      }
    ]
  ])
}

resource "google_pubsub_subscription" "subscriptions" {
  for_each = {
    for s in local.subscriptions : s.id => s
  }

  name    = each.value.sub_name
  project = var.project_id
  topic   = google_pubsub_topic.topics[each.value.topic_key].id

  ack_deadline_seconds = each.value.ack_deadline_seconds
  message_retention_duration = var.topics[each.value.topic_key].retention_duration

  labels = merge(var.default_labels, {
    topic        = each.value.topic_key
    subscription = each.value.sub_name
  })

  # Dead letter queue configuration
  dynamic "dead_letter_policy" {
    for_each = each.value.enable_dlq ? [1] : []
    content {
      dead_letter_topic     = google_pubsub_topic.dead_letter[each.value.topic_key].id
      max_delivery_attempts = each.value.dlq_max_delivery_attempts
    }
  }

  # Retry policy: exponential backoff for pull subscriptions
  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }

  # Push configuration (if push endpoint is provided)
  dynamic "push_config" {
    for_each = each.value.push_endpoint != null ? [1] : []
    content {
      push_endpoint = each.value.push_endpoint

      # OIDC authentication for push endpoints
      oidc_token {
        service_account_email = "cloudscheduler-sa@${var.project_id}.iam.gserviceaccount.com"
      }
    }
  }

  depends_on = [
    google_pubsub_topic.topics,
    google_pubsub_topic.dead_letter,
  ]
}

# ── Schema Definitions ─────────────────────────────────────────────────────────
# Optional Avro schema for topic message validation.

resource "google_pubsub_schema" "schemas" {
  for_each = {
    for k, t in var.topics : k => t
    if t.schema_definition != null
  }

  name       = "${var.name_prefix}-${var.environment}-${each.key}-schema"
  type       = each.value.schema_definition.type
  definition = each.value.schema_definition.content
  project    = var.project_id
}

# ── Topic IAM Bindings ─────────────────────────────────────────────────────────

resource "google_pubsub_topic_iam_binding" "topic_iam" {
  for_each = local.topic_iam_bindings

  project = var.project_id
  topic   = google_pubsub_topic.topics[each.value.topic_key].name
  role    = each.value.role
  members = each.value.members
}

locals {
  topic_iam_bindings = {
    for pair in flatten([
      for topic_key, topic in var.topics : [
        for role, members in topic.iam_members : {
          id         = "${topic_key}:${role}"
          topic_key  = topic_key
          role       = role
          members    = members
        }
      ]
    ]) : pair.id => pair
  }
}
