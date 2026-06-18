# ------------------------------------------------------------------------------
# Storage Module — Variables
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
  description = "GCP region for KMS keyring."
  type        = string
}

variable "buckets" {
  description = "Map of bucket configurations. See root variables.tf for full schema."
  type = map(object({
    name_suffix    = string
    location       = optional(string)
    storage_class  = optional(string)
    versioning     = optional(bool, true)
    retention_days = optional(number, 0)
    lifecycle_rules = optional(list(object({
      action_type = string
      condition = object({
        age                        = optional(number)
        days_since_custom_time     = optional(number)
        days_since_noncurrent_time = optional(number)
        custom_time_before         = optional(string)
        created_before             = optional(string)
        matches_storage_class      = optional(list(string))
        noncurrent_time_before     = optional(string)
        num_newer_versions         = optional(number)
        send_age_if_zero           = optional(bool)
        with_state                 = optional(string)
      })
      storage_class = optional(string)
    })), [])
    iam_members   = optional(map(list(string)), {})
    force_destroy = optional(bool, false)
  }))
}

variable "enable_kms" {
  description = "Enable KMS encryption for buckets."
  type        = bool
  default     = true
}

variable "kms_keyring_name" {
  description = "KMS keyring name."
  type        = string
  default     = "data-keyring"
}

variable "kms_key_name" {
  description = "KMS key name."
  type        = string
  default     = "data-encryption-key"
}

variable "default_labels" {
  description = "Default resource labels."
  type        = map(string)
  default     = {}
}
