# ------------------------------------------------------------------------------
# Networking Module — Variables
# ------------------------------------------------------------------------------

variable "project_id" {
  description = "GCP project ID."
  type        = string
}

variable "project_number" {
  description = "GCP project number (required for VPC Service Controls)."
  type        = string
  default     = null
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
  description = "GCP region for subnet and NAT."
  type        = string
}

variable "vpc_config" {
  description = "VPC configuration options."
  type = object({
    vpc_name                = optional(string, "data-vpc")
    subnet_name             = optional(string, "data-subnet")
    subnet_cidr             = optional(string, "10.0.0.0/20")
    secondary_pod_cidr      = optional(string)
    secondary_services_cidr = optional(string)
    private_google_access   = optional(bool, true)
    enable_flow_logs        = optional(bool, false)
    nat_region              = optional(string)
    nat_min_ports_per_vm    = optional(number, 64)
  })
  default = {}
}

variable "firewall_rules" {
  description = "Additional firewall rules."
  type = map(object({
    description    = string
    direction      = string
    priority       = optional(number, 1000)
    source_ranges  = optional(list(string))
    dest_ranges    = optional(list(string))
    allow_protocol = optional(string)
    allow_ports    = optional(list(string))
    deny_protocol  = optional(string)
    deny_ports     = optional(list(string))
    source_tags    = optional(list(string))
    target_tags    = optional(list(string))
  }))
  default = {}
}

variable "enable_vpc_service_controls" {
  description = "Enable VPC Service Controls perimeter."
  type        = bool
  default     = false
}

variable "vpc_sc_perimeter_title" {
  description = "Title for VPC Service Controls perimeter."
  type        = string
  default     = "data-platform-perimeter"
}

variable "enable_iap_access" {
  description = "Enable IAP SSH/RDP firewall rules."
  type        = bool
  default     = false
}

variable "org_domain" {
  description = "GCP organization domain (required for VPC Service Controls)."
  type        = string
  default     = null
}

variable "default_labels" {
  description = "Default resource labels."
  type        = map(string)
  default     = {}
}
