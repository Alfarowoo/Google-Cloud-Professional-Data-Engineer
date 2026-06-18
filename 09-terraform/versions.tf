# ------------------------------------------------------------------------------
# Terraform and Provider Version Constraints
# ------------------------------------------------------------------------------
# This file enforces minimum versions for Terraform itself and all providers.
# Keeping versions pinned ensures reproducible infrastructure deployments
# across environments (dev/staging/prod).
# ------------------------------------------------------------------------------

terraform {
  # Terraform 1.15+ required for improved type constraints and provider functions
  required_version = ">= 1.15, < 2.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.0, < 7.0"
    }

    google-beta = {
      source  = "hashicorp/google-beta"
      version = ">= 6.0, < 7.0"
    }

    random = {
      source  = "hashicorp/random"
      version = ">= 3.6, < 4.0"
    }
  }
}
