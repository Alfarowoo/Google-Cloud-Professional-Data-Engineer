# ------------------------------------------------------------------------------
# IAM Module — Outputs
# ------------------------------------------------------------------------------

output "service_account_emails" {
  description = "Map of service account logical names to email addresses."
  value = {
    for k, sa in google_service_account.service_accounts : k => sa.email
  }
}

output "service_account_ids" {
  description = "Map of service account logical names to unique IDs."
  value = {
    for k, sa in google_service_account.service_accounts : k => sa.unique_id
  }
}

output "service_account_keys" {
  description = "Map of service account keys (sensitive)."
  value = var.generate_keys ? {
    for k, key in google_service_account_key.sa_keys : k => key.private_key
  } : {}
  sensitive = true
}

output "custom_role_ids" {
  description = "Map of custom role logical names to fully qualified role IDs."
  value = {
    for k, role in google_project_iam_custom_role.roles : k => role.name
  }
}

output "workload_identity_pool_name" {
  description = "Workload identity pool name (if enabled)."
  value       = var.enable_github_actions_federation ? google_iam_workload_identity_pool.github_pool[0].name : null
}

output "workload_identity_pool_provider_name" {
  description = "Workload identity pool provider name (if enabled)."
  value       = var.enable_github_actions_federation ? google_iam_workload_identity_pool_provider.github_provider[0].name : null
}
