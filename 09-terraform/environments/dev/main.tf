# ------------------------------------------------------------------------------
# Dev Environment Configuration
# ------------------------------------------------------------------------------
# Development environment uses local state (no backend block) and smaller
# resource sizes. Optimized for iteration speed and cost savings.
# ------------------------------------------------------------------------------

terraform {
  # Dev uses local state by default.
  # For team collaboration, uncomment and configure GCS backend:
  #
  # backend "gcs" {
  #   bucket = "gcp-de-terraform-state"
  #   prefix = "environments/dev"
  # }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

# ── Dev-Specific Variable Overrides ───────────────────────────────────────────

module "root" {
  source = "../.."

  project_id       = var.project_id
  project_number   = var.project_number
  environment      = "dev"
  name_prefix      = "gcp-de"
  region           = "us-central1"

  # ── Storage ──────────────────────────────────────────────────────────────────
  # Dev: shorter lifecycle for cost savings
  storage_buckets = {
    raw = {
      name_suffix    = "raw"
      storage_class  = "STANDARD"
      versioning     = true
      retention_days = 0
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 7 }
          storage_class = "NEARLINE"
        },
        {
          action_type = "Delete"
          condition   = { age = 90 }
        }
      ]
      force_destroy = true  # Allow cleanup in dev
    }
    clean = {
      name_suffix    = "clean"
      storage_class  = "STANDARD"
      versioning     = true
      retention_days = 0
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 30 }
          storage_class = "NEARLINE"
        },
        {
          action_type = "Delete"
          condition   = { age = 180 }
        }
      ]
      force_destroy = true
    }
    curated = {
      name_suffix    = "curated"
      storage_class  = "STANDARD"
      versioning     = true
      retention_days = 0
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 60 }
          storage_class = "COLDLINE"
        },
        {
          action_type = "Delete"
          condition   = { age = 365 }
        }
      ]
      force_destroy = true
    }
  }

  # ── BigQuery ────────────────────────────────────────────────────────────────
  bigquery_datasets = {
    analytics = {
      description = "Dev analytics dataset."
      location    = "US"
      tables = {
        fact_sales = {
          schema_json = jsonencode([
            { name = "sale_id", type = "INT64", mode = "REQUIRED" },
            { name = "date_id", type = "DATE", mode = "REQUIRED" },
            { name = "product_id", type = "INT64", mode = "REQUIRED" },
            { name = "customer_id", type = "INT64", mode = "REQUIRED" },
            { name = "region_id", type = "INT64", mode = "REQUIRED" },
            { name = "channel", type = "STRING", mode = "NULLABLE" },
            { name = "quantity", type = "INT64", mode = "REQUIRED" },
            { name = "unit_price", type = "FLOAT64", mode = "REQUIRED" },
            { name = "total_amount", type = "FLOAT64", mode = "REQUIRED" },
            { name = "discount", type = "FLOAT64", mode = "NULLABLE" },
          ])
          partitioning = { type = "DAY", field = "date_id" }
          clustering   = ["channel"]
        }
      }
    }
    staging = {
      description               = "Dev staging dataset with 7-day TTL."
      location                  = "US"
      default_table_expiration_ms = 604800000  # 7 days
    }
  }

  # ── Pub/Sub ──────────────────────────────────────────────────────────────────
  pubsub_topics = {
    transactions = {
      subscriptions = [
        {
          name                 = "transactions-processor"
          ack_deadline_seconds = 60
          enable_dlq           = true
        },
      ]
    }
    web-events = {
      subscriptions = [
        {
          name                 = "web-events-processor"
          ack_deadline_seconds = 30
          enable_dlq           = false
        },
      ]
    }
    clicks = {
      subscriptions = [
        {
          name                 = "clicks-streaming"
          ack_deadline_seconds = 20
          enable_dlq           = true
        },
      ]
    }
    data-quality-alerts = {
      subscriptions = [
        {
          name                 = "alerts-monitoring"
          ack_deadline_seconds = 60
          enable_dlq           = true
        },
      ]
    }
  }

  # ── Networking ───────────────────────────────────────────────────────────────
  vpc_config = {
    vpc_name              = "data-vpc"
    subnet_name           = "data-subnet"
    subnet_cidr           = "10.0.0.0/20"
    private_google_access = true
    enable_flow_logs      = false
  }

  enable_vpc_service_controls = false

  # ── IAM ──────────────────────────────────────────────────────────────────────
  iam_custom_roles = {
    data_engineer = {
      title       = "Data Engineer"
      description = "Full data pipeline management."
      permissions = [
        "bigquery.datasets.get",
        "bigquery.datasets.update",
        "bigquery.tables.create",
        "bigquery.tables.delete",
        "bigquery.tables.get",
        "bigquery.tables.update",
        "bigquery.tables.updateData",
        "bigquery.jobs.create",
        "bigquery.jobs.get",
        "dataflow.jobs.create",
        "dataflow.jobs.get",
        "dataflow.jobs.update",
        "storage.objects.create",
        "storage.objects.delete",
        "storage.objects.get",
        "storage.objects.list",
      ]
    }
  }

  service_accounts = {
    pipeline-sa = {
      display_name = "Dev Pipeline SA"
      description  = "Dev data pipeline service account."
      roles        = ["roles/bigquery.dataEditor", "roles/storage.objectAdmin"]
    }
  }

  # ── KMS ──────────────────────────────────────────────────────────────────────
  enable_kms       = false  # Disable KMS in dev for simplicity
  kms_keyring_name = "dev-data-keyring"
  kms_key_name     = "dev-data-key"

  # ── Labels ───────────────────────────────────────────────────────────────────
  default_labels = {
    managed_by  = "terraform"
    project     = "data-platform"
    environment = "dev"
  }
}

# ── Dev-Specific Variables ─────────────────────────────────────────────────────

variable "project_id" {
  description = "GCP project ID for dev environment."
  type        = string
}

variable "project_number" {
  description = "GCP project number."
  type        = string
  default     = null
}
