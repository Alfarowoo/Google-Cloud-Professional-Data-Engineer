# ------------------------------------------------------------------------------
# Production Environment Configuration
# ------------------------------------------------------------------------------
# Production uses GCS backend with full redundancy, PII encryption requirements,
# VPC Service Controls (where available), and maximum retention policies.
# ------------------------------------------------------------------------------

terraform {
  backend "gcs" {
    bucket = "gcp-de-terraform-state"
    prefix = "environments/prod"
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

# ── Prod Variable Overrides ───────────────────────────────────────────────────

module "root" {
  source = "../.."

  project_id       = var.project_id
  project_number   = var.project_number
  environment      = "prod"
  name_prefix      = "gcp-de"
  region           = "us-central1"

  # ── Storage ──────────────────────────────────────────────────────────────────
  # Prod: maximum retention, KMS encryption, no force_destroy
  storage_buckets = {
    raw = {
      name_suffix   = "raw"
      storage_class = "STANDARD"
      versioning    = true
      retention_days = 30  # Minimum 30-day retention for compliance
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 30 }
          storage_class = "NEARLINE"
        },
        {
          action_type = "SetStorageClass"
          condition   = { age = 90 }
          storage_class = "COLDLINE"
        },
        {
          action_type = "SetStorageClass"
          condition   = { age = 365 }
          storage_class = "ARCHIVE"
        },
        {
          action_type = "Delete"
          condition   = { age = 730 }
        }
      ]
      force_destroy = false
    }
    clean = {
      name_suffix   = "clean"
      storage_class = "STANDARD"
      versioning    = true
      retention_days = 30
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 90 }
          storage_class = "NEARLINE"
        },
        {
          action_type = "SetStorageClass"
          condition   = { age = 180 }
          storage_class = "COLDLINE"
        },
        {
          action_type = "Delete"
          condition   = { age = 1095 }
        }
      ]
      force_destroy = false
    }
    curated = {
      name_suffix   = "curated"
      storage_class = "STANDARD"
      versioning    = true
      retention_days = 90  # 90-day minimum retention for curated data
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition   = { age = 180 }
          storage_class = "COLDLINE"
        },
        {
          action_type = "SetStorageClass"
          condition   = { age = 365 }
          storage_class = "ARCHIVE"
        },
        {
          action_type = "Delete"
          condition   = { age = 1825 }  # 5-year retention for compliance
        }
      ]
      force_destroy = false
    }
  }

  # ── BigQuery ─────────────────────────────────────────────────────────────────
  # Prod: full schema with all tables, partitioning, clustering
  bigquery_datasets = {
    analytics = {
      description = "Production analytics dataset for reporting and BI."
      location    = "US"
      tables = {
        fact_sales = {
          schema_json = jsonencode([
            { name = "sale_id", type = "INT64", mode = "REQUIRED", description = "Unique sale identifier" },
            { name = "date_id", type = "DATE", mode = "REQUIRED", description = "Sale date foreign key" },
            { name = "product_id", type = "INT64", mode = "REQUIRED", description = "Product foreign key" },
            { name = "customer_id", type = "INT64", mode = "REQUIRED", description = "Customer foreign key" },
            { name = "region_id", type = "INT64", mode = "REQUIRED", description = "Region foreign key" },
            { name = "channel", type = "STRING", mode = "NULLABLE", description = "Sales channel (online/store/partner)" },
            { name = "quantity", type = "INT64", mode = "REQUIRED", description = "Units sold" },
            { name = "unit_price", type = "FLOAT64", mode = "REQUIRED", description = "Price per unit" },
            { name = "total_amount", type = "FLOAT64", mode = "REQUIRED", description = "Total sale amount" },
            { name = "discount", type = "FLOAT64", mode = "NULLABLE", description = "Discount applied" },
            { name = "created_at", type = "TIMESTAMP", mode = "NULLABLE", description = "Record creation timestamp" },
          ])
          partitioning = { type = "DAY", field = "date_id" }
          clustering   = ["channel"]
        }
        fact_orders = {
          schema_json = jsonencode([
            { name = "order_id", type = "INT64", mode = "REQUIRED", description = "Unique order identifier" },
            { name = "date_id", type = "DATE", mode = "REQUIRED", description = "Order date foreign key" },
            { name = "customer_id", type = "INT64", mode = "REQUIRED", description = "Customer foreign key" },
            { name = "product_id", type = "INT64", mode = "REQUIRED", description = "Product foreign key" },
            { name = "region_id", type = "INT64", mode = "REQUIRED", description = "Region foreign key" },
            { name = "order_status", type = "STRING", mode = "NULLABLE", description = "Order status" },
            { name = "order_amount", type = "FLOAT64", mode = "REQUIRED", description = "Total order amount" },
            { name = "shipping_cost", type = "FLOAT64", mode = "NULLABLE", description = "Shipping cost" },
            { name = "tax_amount", type = "FLOAT64", mode = "NULLABLE", description = "Tax applied" },
            { name = "created_at", type = "TIMESTAMP", mode = "NULLABLE", description = "Record creation timestamp" },
          ])
          partitioning = { type = "DAY", field = "date_id" }
        }
        fact_marketing = {
          schema_json = jsonencode([
            { name = "event_id", type = "INT64", mode = "REQUIRED", description = "Unique event identifier" },
            { name = "date_id", type = "DATE", mode = "REQUIRED", description = "Event date foreign key" },
            { name = "campaign_id", type = "INT64", mode = "REQUIRED", description = "Campaign foreign key" },
            { name = "source", type = "STRING", mode = "NULLABLE", description = "Traffic source" },
            { name = "impressions", type = "INT64", mode = "NULLABLE", description = "Number of impressions" },
            { name = "clicks", type = "INT64", mode = "NULLABLE", description = "Number of clicks" },
            { name = "conversions", type = "INT64", mode = "NULLABLE", description = "Number of conversions" },
            { name = "cost", type = "FLOAT64", mode = "NULLABLE", description = "Campaign cost" },
            { name = "revenue", type = "FLOAT64", mode = "NULLABLE", description = "Attributed revenue" },
            { name = "created_at", type = "TIMESTAMP", mode = "NULLABLE", description = "Record creation timestamp" },
          ])
          partitioning = { type = "DAY", field = "date_id" }
          clustering   = ["source"]
        }
        dim_customer = {
          schema_json = jsonencode([
            { name = "customer_key", type = "INT64", mode = "REQUIRED", description = "Surrogate key for SCD Type 2" },
            { name = "customer_id", type = "INT64", mode = "REQUIRED", description = "Natural business key" },
            { name = "first_name", type = "STRING", mode = "NULLABLE" },
            { name = "last_name", type = "STRING", mode = "NULLABLE" },
            { name = "email", type = "STRING", mode = "NULLABLE" },
            { name = "phone", type = "STRING", mode = "NULLABLE" },
            { name = "address", type = "STRING", mode = "NULLABLE" },
            { name = "city", type = "STRING", mode = "NULLABLE" },
            { name = "state", type = "STRING", mode = "NULLABLE" },
            { name = "zip_code", type = "STRING", mode = "NULLABLE" },
            { name = "loyalty_tier", type = "STRING", mode = "NULLABLE", description = "Gold/Silver/Bronze" },
            { name = "is_active", type = "BOOL", mode = "NULLABLE" },
            { name = "effective_date", type = "DATE", mode = "REQUIRED", description = "SCD Type 2 start date" },
            { name = "end_date", type = "DATE", mode = "NULLABLE", description = "SCD Type 2 end date" },
            { name = "is_current", type = "BOOL", mode = "REQUIRED", description = "Current record flag" },
            { name = "created_at", type = "TIMESTAMP", mode = "NULLABLE" },
          ])
        }
        dim_product = {
          schema_json = jsonencode([
            { name = "product_id", type = "INT64", mode = "REQUIRED" },
            { name = "product_name", type = "STRING", mode = "NULLABLE" },
            { name = "category", type = "STRING", mode = "NULLABLE" },
            { name = "subcategory", type = "STRING", mode = "NULLABLE" },
            { name = "brand", type = "STRING", mode = "NULLABLE" },
            { name = "supplier", type = "STRING", mode = "NULLABLE" },
            { name = "unit_cost", type = "FLOAT64", mode = "NULLABLE" },
            { name = "unit_price", type = "FLOAT64", mode = "NULLABLE" },
            { name = "is_active", type = "BOOL", mode = "NULLABLE" },
            { name = "created_at", type = "TIMESTAMP", mode = "NULLABLE" },
          ])
        }
        dim_date = {
          schema_json = jsonencode([
            { name = "date_id", type = "DATE", mode = "REQUIRED" },
            { name = "day", type = "INT64", mode = "NULLABLE" },
            { name = "month", type = "INT64", mode = "NULLABLE" },
            { name = "month_name", type = "STRING", mode = "NULLABLE" },
            { name = "quarter", type = "INT64", mode = "NULLABLE" },
            { name = "year", type = "INT64", mode = "NULLABLE" },
            { name = "day_of_week", type = "INT64", mode = "NULLABLE" },
            { name = "day_name", type = "STRING", mode = "NULLABLE" },
            { name = "is_weekend", type = "BOOL", mode = "NULLABLE" },
            { name = "is_holiday", type = "BOOL", mode = "NULLABLE" },
          ])
        }
        dim_region = {
          schema_json = jsonencode([
            { name = "region_id", type = "INT64", mode = "REQUIRED" },
            { name = "region_name", type = "STRING", mode = "NULLABLE" },
            { name = "country", type = "STRING", mode = "NULLABLE" },
            { name = "state_province", type = "STRING", mode = "NULLABLE" },
            { name = "city", type = "STRING", mode = "NULLABLE" },
            { name = "sales_territory", type = "STRING", mode = "NULLABLE" },
            { name = "timezone", type = "STRING", mode = "NULLABLE" },
          ])
        }
        dim_campaign = {
          schema_json = jsonencode([
            { name = "campaign_id", type = "INT64", mode = "REQUIRED" },
            { name = "campaign_name", type = "STRING", mode = "NULLABLE" },
            { name = "campaign_type", type = "STRING", mode = "NULLABLE" },
            { name = "channel", type = "STRING", mode = "NULLABLE" },
            { name = "budget", type = "FLOAT64", mode = "NULLABLE" },
            { name = "start_date", type = "DATE", mode = "NULLABLE" },
            { name = "end_date", type = "DATE", mode = "NULLABLE" },
            { name = "is_active", type = "BOOL", mode = "NULLABLE" },
            { name = "target_audience", type = "STRING", mode = "NULLABLE" },
          ])
        }
      }
    }
    staging = {
      description               = "Production staging dataset with 30-day TTL."
      location                  = "US"
      default_table_expiration_ms = 2592000000  # 30 days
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
          dlq_max_delivery_attempts = 10
        },
        {
          name                 = "transactions-realtime"
          ack_deadline_seconds = 30
          enable_dlq           = true
          dlq_max_delivery_attempts = 5
        },
      ]
    }
    web-events = {
      subscriptions = [
        {
          name                 = "web-events-processor"
          ack_deadline_seconds = 30
          enable_dlq           = true
          dlq_max_delivery_attempts = 5
        },
      ]
    }
    clicks = {
      subscriptions = [
        {
          name                 = "clicks-streaming"
          ack_deadline_seconds = 20
          enable_dlq           = true
          dlq_max_delivery_attempts = 5
        },
      ]
    }
    data-quality-alerts = {
      subscriptions = [
        {
          name                 = "alerts-monitoring"
          ack_deadline_seconds = 60
          enable_dlq           = true
          dlq_max_delivery_attempts = 15
        },
      ]
      retention_duration = "1209600s"  # 14 days for alerts
    }
  }

  # ── Networking ───────────────────────────────────────────────────────────────
  vpc_config = {
    vpc_name              = "data-vpc"
    subnet_name           = "data-subnet"
    subnet_cidr           = "10.0.0.0/20"
    private_google_access = true
    enable_flow_logs      = true  # Enable flow logs in prod for auditing
  }

  # VPC Service Controls: enable if organization-level permissions are available
  enable_vpc_service_controls = false  # Set to true when org perms are configured
  vpc_sc_perimeter_title      = "data-platform-prod-perimeter"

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
    data_scientist = {
      title       = "Data Scientist"
      description = "Read datasets, create ML models."
      permissions = [
        "bigquery.datasets.get", "bigquery.tables.get",
        "bigquery.tables.list", "bigquery.tables.getData",
        "bigquery.jobs.create", "bigquery.jobs.get",
        "aiplatform.models.create", "aiplatform.models.get",
      ]
    }
    read_only = {
      title       = "ReadOnly"
      description = "Read-only access to datasets and storage."
      permissions = [
        "bigquery.datasets.get", "bigquery.tables.get",
        "bigquery.tables.list", "bigquery.tables.getData",
        "bigquery.jobs.create", "bigquery.jobs.get",
        "storage.objects.get", "storage.objects.list",
      ]
    }
  }

  service_accounts = {
    pipeline-sa = {
      display_name = "Production Pipeline Service Account"
      description  = "Production Dataflow and Cloud Functions workload identity."
      roles = [
        "roles/bigquery.dataEditor", "roles/bigquery.jobUser",
        "roles/dataflow.worker", "roles/storage.objectAdmin",
        "roles/pubsub.publisher", "roles/pubsub.subscriber",
        "roles/logging.logWriter", "roles/monitoring.metricWriter",
      ]
    }
    streaming-sa = {
      display_name = "Production Streaming Service Account"
      description  = "Production Pub/Sub consumer and streaming job identity."
      roles = [
        "roles/pubsub.subscriber", "roles/bigquery.dataEditor",
        "roles/storage.objectViewer", "roles/logging.logWriter",
        "roles/monitoring.metricWriter",
      ]
    }
    scheduler-sa = {
      display_name = "Production Scheduler Service Account"
      description  = "Production Cloud Scheduler orchestration identity."
      roles = [
        "roles/cloudscheduler.serviceAgent", "roles/bigquery.jobUser",
        "roles/dataflow.jobUser", "roles/logging.logWriter",
      ]
    }
  }

  # ── KMS ──────────────────────────────────────────────────────────────────────
  enable_kms       = true
  kms_keyring_name = "prod-data-keyring"
  kms_key_name     = "prod-data-encryption-key"

  # ── Labels ───────────────────────────────────────────────────────────────────
  default_labels = {
    managed_by  = "terraform"
    project     = "data-platform"
    environment = "prod"
    compliance  = "pci-soc2"
  }
}

# ── Prod Variables ────────────────────────────────────────────────────────────

variable "project_id" {
  description = "GCP project ID for production environment."
  type        = string
}

variable "project_number" {
  description = "GCP project number (required for VPC Service Controls and IAM)."
  type        = string
  default     = null
}
