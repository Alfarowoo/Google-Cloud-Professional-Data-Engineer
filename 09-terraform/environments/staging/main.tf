# ------------------------------------------------------------------------------
# Staging Environment Configuration
# ------------------------------------------------------------------------------
# Staging is a production-like environment with cost optimization.
# Uses GCS backend for remote state and production-like resource sizing.
# ------------------------------------------------------------------------------

terraform {
  backend "gcs" {
    # Create this bucket first using scripts/setup_backend.sh
    bucket = "gcp-de-terraform-state"
    prefix = "environments/staging"
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

# ── Staging Variable Overrides ────────────────────────────────────────────────

module "root" {
  source = "../.."

  project_id       = var.project_id
  project_number   = var.project_number
  environment      = "staging"
  name_prefix      = "gcp-de"
  region           = "us-central1"

  # ── Storage ──────────────────────────────────────────────────────────────────
  # Staging: moderate retention, production-like lifecycle
  storage_buckets = {
    raw = {
      name_suffix   = "raw"
      storage_class = "STANDARD"
      versioning    = true
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 14 }
          storage_class = "NEARLINE"
        },
        {
          action_type = "SetStorageClass"
          condition   = { age = 60 }
          storage_class = "COLDLINE"
        },
        {
          action_type = "Delete"
          condition   = { age = 180 }
        }
      ]
      force_destroy = false
    }
    clean = {
      name_suffix   = "clean"
      storage_class = "STANDARD"
      versioning    = true
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 60 }
          storage_class = "NEARLINE"
        },
        {
          action_type = "Delete"
          condition   = { age = 365 }
        }
      ]
      force_destroy = false
    }
    curated = {
      name_suffix   = "curated"
      storage_class = "STANDARD"
      versioning    = true
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 90 }
          storage_class = "COLDLINE"
        },
        {
          action_type = "Delete"
          condition   = { age = 730 }
        }
      ]
      force_destroy = false
    }
  }

  # ── BigQuery ────────────────────────────────────────────────────────────────
  bigquery_datasets = {
    analytics = {
      description = "Staging analytics dataset."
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
        dim_customer = {
          schema_json = jsonencode([
            { name = "customer_key", type = "INT64", mode = "REQUIRED" },
            { name = "customer_id", type = "INT64", mode = "REQUIRED" },
            { name = "first_name", type = "STRING", mode = "NULLABLE" },
            { name = "last_name", type = "STRING", mode = "NULLABLE" },
            { name = "email", type = "STRING", mode = "NULLABLE" },
            { name = "loyalty_tier", type = "STRING", mode = "NULLABLE" },
            { name = "effective_date", type = "DATE", mode = "REQUIRED" },
            { name = "end_date", type = "DATE", mode = "NULLABLE" },
            { name = "is_current", type = "BOOL", mode = "REQUIRED" },
          ])
        }
        dim_product = {
          schema_json = jsonencode([
            { name = "product_id", type = "INT64", mode = "REQUIRED" },
            { name = "product_name", type = "STRING", mode = "NULLABLE" },
            { name = "category", type = "STRING", mode = "NULLABLE" },
            { name = "unit_cost", type = "FLOAT64", mode = "NULLABLE" },
            { name = "unit_price", type = "FLOAT64", mode = "NULLABLE" },
          ])
        }
        dim_date = {
          schema_json = jsonencode([
            { name = "date_id", type = "DATE", mode = "REQUIRED" },
            { name = "day", type = "INT64", mode = "NULLABLE" },
            { name = "month", type = "INT64", mode = "NULLABLE" },
            { name = "quarter", type = "INT64", mode = "NULLABLE" },
            { name = "year", type = "INT64", mode = "NULLABLE" },
            { name = "day_of_week", type = "INT64", mode = "NULLABLE" },
            { name = "is_weekend", type = "BOOL", mode = "NULLABLE" },
          ])
        }
      }
    }
    staging = {
      description               = "Staging dataset with 14-day TTL."
      location                  = "US"
      default_table_expiration_ms = 1209600000  # 14 days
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
        {
          name                 = "transactions-realtime"
          ack_deadline_seconds = 30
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
    enable_flow_logs      = false  # Cost savings in staging
  }

  enable_vpc_service_controls = false

  # ── IAM ──────────────────────────────────────────────────────────────────────
  iam_custom_roles = {
    data_engineer = {
      title       = "Data Engineer"
      description = "Full data pipeline management."
      permissions = [
        "bigquery.datasets.get", "bigquery.datasets.update",
        "bigquery.tables.create", "bigquery.tables.delete",
        "bigquery.tables.get", "bigquery.tables.update",
        "bigquery.tables.updateData", "bigquery.jobs.create", "bigquery.jobs.get",
        "dataflow.jobs.create", "dataflow.jobs.get", "dataflow.jobs.update",
        "storage.objects.create", "storage.objects.delete",
        "storage.objects.get", "storage.objects.list",
        "pubsub.topics.publish", "pubsub.topics.consume",
        "pubsub.subscriptions.consume",
      ]
    }
    data_analyst = {
      title       = "Data Analyst"
      description = "Read datasets, create views, run queries."
      permissions = [
        "bigquery.datasets.get", "bigquery.tables.get",
        "bigquery.tables.list", "bigquery.tables.getData",
        "bigquery.tables.create", "bigquery.jobs.create", "bigquery.jobs.get",
      ]
    }
  }

  service_accounts = {
    pipeline-sa = {
      display_name = "Staging Pipeline SA"
      description  = "Staging data pipeline service account."
      roles = [
        "roles/bigquery.dataEditor", "roles/bigquery.jobUser",
        "roles/dataflow.worker", "roles/storage.objectAdmin",
        "roles/pubsub.publisher", "roles/logging.logWriter",
      ]
    }
    scheduler-sa = {
      display_name = "Staging Scheduler SA"
      description  = "Staging Cloud Scheduler service account."
      roles = [
        "roles/cloudscheduler.serviceAgent", "roles/bigquery.jobUser",
        "roles/logging.logWriter",
      ]
    }
  }

  # ── KMS ──────────────────────────────────────────────────────────────────────
  enable_kms       = true
  kms_keyring_name = "staging-data-keyring"
  kms_key_name     = "staging-data-key"

  # ── Labels ───────────────────────────────────────────────────────────────────
  default_labels = {
    managed_by  = "terraform"
    project     = "data-platform"
    environment = "staging"
  }
}

# ── Staging Variables ─────────────────────────────────────────────────────────

variable "project_id" {
  description = "GCP project ID for staging environment."
  type        = string
}

variable "project_number" {
  description = "GCP project number."
  type        = string
  default     = null
}
