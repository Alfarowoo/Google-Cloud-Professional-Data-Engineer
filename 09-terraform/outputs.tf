# ------------------------------------------------------------------------------
# Root Module Outputs
# ------------------------------------------------------------------------------
# Aggregates outputs from all child modules for easy consumption by CI/CD
# pipelines, environment configurations, and documentation.
# ------------------------------------------------------------------------------

# ── Project Info ───────────────────────────────────────────────────────────────

output "project_id" {
  description = "The GCP project ID where infrastructure is deployed."
  value       = var.project_id
}

output "project_number" {
  description = "The GCP project number (useful for VPC SC and IAM conditions)."
  value       = data.google_project.project.number
}

output "environment" {
  description = "Current deployment environment."
  value       = var.environment
}

# ── Storage ────────────────────────────────────────────────────────────────────

output "bucket_names" {
  description = "Map of logical bucket names to their GCS bucket names."
  value       = module.storage.bucket_names
}

output "bucket_urls" {
  description = "Map of logical bucket names to gs:// URLs."
  value       = module.storage.bucket_urls
}

output "bucket_locations" {
  description = "Map of logical bucket names to their storage locations."
  value       = module.storage.bucket_locations
}

# ── BigQuery ───────────────────────────────────────────────────────────────────

output "dataset_ids" {
  description = "Map of dataset logical names to full dataset IDs."
  value       = module.bigquery.dataset_ids
}

output "dataset_table_names" {
  description = "Map of table identifiers (dataset.table) created in BigQuery."
  value       = module.bigquery.table_names
}

output "materialized_view_names" {
  description = "Materialized views created in BigQuery."
  value       = module.bigquery.materialized_view_names
}

# ── Pub/Sub ────────────────────────────────────────────────────────────────────

output "topic_ids" {
  description = "Map of topic logical names to full topic IDs."
  value       = module.pubsub.topic_ids
}

output "subscription_ids" {
  description = "Map of subscription names to fully qualified subscription IDs."
  value       = module.pubsub.subscription_ids
}

output "dead_letter_topic_ids" {
  description = "Dead letter topic IDs for subscriptions with DLQ enabled."
  value       = module.pubsub.dead_letter_topic_ids
}

# ── IAM ────────────────────────────────────────────────────────────────────────

output "service_accounts" {
  description = "Map of service account names to their email addresses."
  value       = module.iam.service_account_emails
}

output "custom_role_ids" {
  description = "Map of custom role names to fully qualified role IDs."
  value       = module.iam.custom_role_ids
}

output "service_account_keys" {
  description = "Service account key names for external usage."
  value       = module.iam.service_account_keys
  sensitive   = true
}

# ── Networking ─────────────────────────────────────────────────────────────────

output "vpc_name" {
  description = "Name of the VPC network."
  value       = module.networking.vpc_name
}

output "subnet_name" {
  description = "Name of the primary subnet."
  value       = module.networking.subnet_name
}

output "subnet_cidr" {
  description = "CIDR range of the primary subnet."
  value       = module.networking.subnet_cidr
}

output "nat_ip_addresses" {
  description = "Cloud NAT IP addresses (if NAT is enabled)."
  value       = module.networking.nat_ip_addresses
}

output "vpc_sc_perimeter_name" {
  description = "VPC Service Controls perimeter name (if enabled)."
  value       = module.networking.vpc_sc_perimeter_name
}

# ── Combined Metadata ──────────────────────────────────────────────────────────

output "module_versions" {
  description = "Versions of Terraform and providers used."
  value = {
    terraform = terraform.required_version
    google    = ">= 6.0, < 7.0"
  }
}
