# ------------------------------------------------------------------------------
# Pub/Sub Module — Outputs
# ------------------------------------------------------------------------------

output "topic_ids" {
  description = "Map of topic logical keys to fully qualified topic IDs."
  value = {
    for k, t in google_pubsub_topic.topics : k => t.id
  }
}

output "topic_names" {
  description = "Map of topic logical keys to topic names."
  value = {
    for k, t in google_pubsub_topic.topics : k => t.name
  }
}

output "subscription_ids" {
  description = "Map of subscription identifiers to fully qualified subscription IDs."
  value = {
    for k, s in google_pubsub_subscription.subscriptions : k => s.id
  }
}

output "dead_letter_topic_ids" {
  description = "Map of topic keys to dead letter topic IDs (where DLQ is enabled)."
  value = {
    for k, t in google_pubsub_topic.dead_letter : k => t.id
  }
}

output "schema_ids" {
  description = "Map of topic keys to schema IDs (where schemas are defined)."
  value = {
    for k, s in google_pubsub_schema.schemas : k => s.id
  }
}
