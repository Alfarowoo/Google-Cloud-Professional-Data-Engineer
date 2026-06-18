# ------------------------------------------------------------------------------
# IAM Module — Variables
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

variable "custom_roles" {
  description = "Map of custom IAM role definitions."
  type = map(object({
    title       = string
    description = string
    permissions = list(string)
  }))
  default = {}
}

variable "service_accounts" {
  description = "Map of service account configurations."
  type = map(object({
    display_name = string
    description  = string
    roles        = list(string)
    custom_roles = optional(list(string), [])
  }))
  default = {}
}

variable "enable_github_actions_federation" {
  description = "Enable Workload Identity Federation for GitHub Actions."
  type        = bool
  default     = false
}

variable "generate_keys" {
  description = "Generate service account keys for external usage (not recommended for production)."
  type        = bool
  default     = false
}

variable "default_labels" {
  description = "Default resource labels."
  type        = map(string)
  default     = {}
}
