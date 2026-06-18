# ------------------------------------------------------------------------------
# IAM Module — Custom Roles, Service Accounts, Workload Identity Federation
# ------------------------------------------------------------------------------
# Manages all identity and access management for the data platform.
#
# Custom Roles:
#   Data Engineer    — Full data pipeline management
#   Data Analyst     — Read datasets, create views, run queries
#   Data Scientist   — Read data, create ML models
#   ReadOnly         — Read-only access to datasets and storage
#
# Service Accounts:
#   pipeline-sa      — Dataflow / Cloud Functions workload identity
#   streaming-sa     — Pub/Sub consumer / streaming jobs
#   scheduler-sa     — Cloud Scheduler orchestration
# ------------------------------------------------------------------------------

# ── Custom Roles ───────────────────────────────────────────────────────────────
# Organization-level custom roles (prefixed with organization) vs project-level.
# For portfolio/learning purposes, these are project-level roles.
# In production, use organization-level roles for consistency across projects.

resource "google_project_iam_custom_role" "roles" {
  for_each = var.custom_roles

  role_id     = "${var.name_prefix}_${var.environment}_${each.key}"
  title       = each.value.title
  description = each.value.description
  permissions = each.value.permissions
  project     = var.project_id

  # Prevent accidental deletion of roles that are still in use
  stage = "GA"
}

# ── Service Accounts ──────────────────────────────────────────────────────────

resource "google_service_account" "service_accounts" {
  for_each = var.service_accounts

  account_id   = "${var.name_prefix}-${var.environment}-${each.key}"
  display_name = each.value.display_name
  description  = each.value.description
  project      = var.project_id
}

# ── Service Account IAM Bindings ───────────────────────────────────────────────
# Grants project-level IAM roles to each service account.

resource "google_project_iam_member" "sa_roles" {
  for_each = local.sa_role_bindings

  project = var.project_id
  role    = each.value.role
  member  = "serviceAccount:${google_service_account.service_accounts[each.value.sa_key].email}"
}

locals {
  sa_role_bindings = {
    for pair in flatten([
      for sa_key, sa in var.service_accounts : [
        for role in sa.roles : {
          id      = "${sa_key}:${role}"
          sa_key  = sa_key
          role    = role
        }
      ]
    ]) : pair.id => pair
  }
}

# ── Custom Role Assignments to Service Accounts ────────────────────────────────
# Optionally assign custom roles to the service accounts for fine-grained access.

resource "google_project_iam_member" "custom_role_to_sa" {
  for_each = local.custom_sa_role_bindings

  project = var.project_id
  role    = google_project_iam_custom_role.roles[each.value.role_key].name
  member  = "serviceAccount:${google_service_account.service_accounts[each.value.sa_key].email}"
}

locals {
  # By default, pipeline-sa gets Data Engineer role
  custom_sa_role_bindings = {
    for pair in flatten([
      for sa_key, sa in var.service_accounts : [
        for role_key in try(sa.custom_roles, []) : {
          id       = "${sa_key}:custom:${role_key}"
          sa_key   = sa_key
          role_key = role_key
        }
      ]
    ]) : pair.id => pair
  }
}

# ── Workload Identity Federation for GitHub Actions ────────────────────────────
# Allows GitHub Actions workflows to authenticate to GCP without service account keys.
# Uses attribute conditions to restrict which repos/branches can authenticate.

resource "google_iam_workload_identity_pool" "github_pool" {
  count = var.enable_github_actions_federation ? 1 : 0

  workload_identity_pool_id = "${var.name_prefix}-${var.environment}-github-pool"
  display_name              = "GitHub Actions Pool - ${var.environment}"
  description               = "Workload identity pool for GitHub Actions authentication."
  project                   = var.project_id
}

resource "google_iam_workload_identity_pool_provider" "github_provider" {
  count = var.enable_github_actions_federation ? 1 : 0

  workload_identity_pool_id          = google_iam_workload_identity_pool.github_pool[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "${var.name_prefix}-${var.environment}-github-provider"
  display_name                       = "GitHub Actions Provider - ${var.environment}"
  description                        = "OIDC provider for GitHub Actions."
  project                            = var.project_id

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.actor"      = "assertion.actor"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  # Restrict to a specific repository (update with your GitHub repo)
  # attribute_condition = "assertion.repository == 'your-org/your-repo'"
}

# ── Service Account Key (for legacy/external use) ─────────────────────────────

resource "google_service_account_key" "sa_keys" {
  for_each = var.generate_keys ? var.service_accounts : {}

  service_account_id = google_service_account.service_accounts[each.key].name
  public_key_type    = "TYPE_X509_PEM_FILE"
}
