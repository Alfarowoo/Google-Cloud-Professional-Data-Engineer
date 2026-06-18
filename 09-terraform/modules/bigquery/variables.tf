# ------------------------------------------------------------------------------
# BigQuery Module — Variables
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
  description = "GCP region for datasets and KMS."
  type        = string
}

variable "datasets" {
  description = "Map of dataset configurations."
  type = map(object({
    description               = string
    location                  = optional(string)
    default_table_expiration_ms = optional(number)
    labels                    = optional(map(string), {})
    tables = optional(map(object({
      schema_json = string
      clustering  = optional(list(string))
      partitioning = optional(object({
        type  = string
        field = string
      }))
      time_partitioning = optional(object({
        type           = string
        field          = optional(string)
        expiration_ms  = optional(number)
      }))
      range_partitioning = optional(object({
        field = string
        start = number
        end   = number
        interval = number
      }))
      labels              = optional(map(string), {})
      expiration_ms       = optional(number)
      deletion_protection = optional(bool, false)
    })), {})
    authorized_viewer_emails = optional(list(string), [])
    iam_members             = optional(map(list(string)), {})
  }))
}

variable "enable_kms" {
  description = "Enable KMS encryption for BigQuery."
  type        = bool
  default     = true
}

variable "kms_keyring_name" {
  description = "KMS keyring name suffix."
  type        = string
  default     = "data-keyring"
}

variable "kms_key_name" {
  description = "KMS key name suffix."
  type        = string
  default     = "data-encryption-key"
}

variable "default_labels" {
  description = "Default resource labels."
  type        = map(string)
  default     = {}
}
