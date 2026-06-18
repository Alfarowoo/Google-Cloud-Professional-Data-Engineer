# ------------------------------------------------------------------------------
# Pub/Sub Module — Variables
# ------------------------------------------------------------------------------

variable "project_id" {
  description = "GCP project ID."
  type        = string
}

variable "environment" {
  description = "Environment label (dev/staging/prod)."
  type        = string
}

variable "name_prefix" {
  description = "Prefix for resource naming."
  type        = string
}

variable "region" {
  description = "GCP region (used for resource location metadata)."
  type        = string
}

variable "topics" {
  description = "Map of Pub/Sub topic configurations."
  type = map(object({
    subscriptions = optional(list(object({
      name                 = string
      ack_deadline_seconds = optional(number, 20)
      push_endpoint        = optional(string)
      enable_dlq           = optional(bool, false)
      dlq_max_delivery_attempts = optional(number, 5)
    })), [])
    schema_definition = optional(object({
      type    = string  # AVRO or PROTOCOL_BUFFER
      content = string
    }))
    retention_duration          = optional(string, "604800s")
    message_retention_duration  = optional(string, "604800s")
    iam_members                 = optional(map(list(string)), {})
  }))
}

variable "default_labels" {
  description = "Default resource labels."
  type        = map(string)
  default     = {}
}
