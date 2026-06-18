# ------------------------------------------------------------------------------
# Root Module — GCP Data Platform Terraform
# ------------------------------------------------------------------------------
# This root module orchestrates all infrastructure modules for a GCP
# Data Engineering platform: storage, BigQuery, Pub/Sub, IAM, and networking.
#
# Environment strategy:
#   dev/     — local state, smaller resources, relaxed constraints
#   staging/ — GCS state, production-like sizes, cost-optimized
#   prod/    — GCS state, full redundancy, PII encryption, strict controls
# ------------------------------------------------------------------------------

# ── Provider Configuration ─────────────────────────────────────────────────────

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

# ── Backend Configuration ─────────────────────────────────────────────────────
# Backend is configured per-environment in environments/{env}/main.tf.
# For local development (dev), no backend block = local state.
# For staging/prod, uncomment the backend block with GCS configuration.
# ------------------------------------------------------------------------------
# terraform {
#   backend "gcs" {
#     bucket = "gcp-de-terraform-state"
#     prefix = "environments/prod"
#   }
# }

# ── Data Sources ───────────────────────────────────────────────────────────────

data "google_project" "project" {
  project_id = var.project_id
}

# Note: When using VPC Service Controls, project_number is required.
# Pass it via terraform.tfvars or compute dynamically with:
# data "google_project" "project" { ... }  → .number

# ── Networking Module ──────────────────────────────────────────────────────────
# VPC with custom subnet, Private Google Access, Cloud NAT, and firewall rules.
# VPC Service Controls perimeter is conditionally enabled for prod.

module "networking" {
  source = "./modules/networking"

  project_id      = var.project_id
  environment     = var.environment
  name_prefix     = var.name_prefix
  region          = var.region
  vpc_config      = var.vpc_config
  firewall_rules  = var.firewall_rules
  default_labels  = var.default_labels

  enable_vpc_service_controls = var.enable_vpc_service_controls
  vpc_sc_perimeter_title      = var.vpc_sc_perimeter_title
  project_number              = var.project_number != null ? var.project_number : data.google_project.project.number
}

# ── IAM Module ─────────────────────────────────────────────────────────────────
# Custom roles, service accounts, and workload identity federation.

module "iam" {
  source = "./modules/iam"

  project_id        = var.project_id
  environment       = var.environment
  name_prefix       = var.name_prefix
  custom_roles      = var.iam_custom_roles
  service_accounts  = var.service_accounts
  default_labels    = var.default_labels
}

# ── Storage Module ─────────────────────────────────────────────────────────────
# GCS buckets for the data lake with lifecycle policies, versioning, and KMS.

module "storage" {
  source = "./modules/storage"

  project_id     = var.project_id
  environment    = var.environment
  name_prefix    = var.name_prefix
  region         = var.region
  buckets        = var.storage_buckets
  enable_kms     = var.enable_kms
  kms_keyring_name = var.kms_keyring_name
  kms_key_name   = var.kms_key_name
  default_labels = var.default_labels

  depends_on = [module.iam, module.networking]
}

# ── BigQuery Module ────────────────────────────────────────────────────────────
# Datasets, tables (fact + dimension), views, and materialized views.

module "bigquery" {
  source = "./modules/bigquery"

  project_id      = var.project_id
  environment     = var.environment
  name_prefix     = var.name_prefix
  region          = var.region
  datasets        = var.bigquery_datasets
  enable_kms      = var.enable_kms
  kms_keyring_name = var.kms_keyring_name
  kms_key_name    = var.kms_key_name
  default_labels  = var.default_labels

  depends_on = [module.iam, module.networking]
}

# ── Pub/Sub Module ─────────────────────────────────────────────────────────────
# Topics, subscriptions, dead letter queues, and schemas.

module "pubsub" {
  source = "./modules/pubsub"

  project_id     = var.project_id
  environment    = var.environment
  name_prefix    = var.name_prefix
  region         = var.region
  topics         = var.pubsub_topics
  default_labels = var.default_labels

  depends_on = [module.iam, module.networking]
}
