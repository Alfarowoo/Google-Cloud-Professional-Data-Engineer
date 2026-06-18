# ------------------------------------------------------------------------------
# Root Module Variables
# ------------------------------------------------------------------------------
# All root-level variables with descriptions, types, and defaults.
# No hardcoded values — everything is parameterized for environment reuse.
# ------------------------------------------------------------------------------

# ── Project & Environment ──────────────────────────────────────────────────────

variable "project_id" {
  description = "The GCP project ID where all resources will be created."
  type        = string
}

variable "project_number" {
  description = "The GCP project number (numeric). Required for VPC Service Controls and IAM policies."
  type        = string
  default     = null
}

variable "environment" {
  description = "Deployment environment label (dev/staging/prod). Used in naming conventions and resource sizing."
  type        = string
  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "Environment must be one of: dev, staging, prod."
  }
}

variable "region" {
  description = "Default GCP region for resource deployment."
  type        = string
  default     = "us-central1"
}

variable "zones" {
  description = "List of GCP zones for multi-zonal resources."
  type        = list(string)
  default     = ["us-central1-a", "us-central1-b", "us-central1-c"]
}

# ── Naming ────────────────────────────────────────────────────────────────────

variable "name_prefix" {
  description = "Prefix applied to all resource names for consistent naming."
  type        = string
  default     = "gcp-de"
}

# ── Storage (GCS) ──────────────────────────────────────────────────────────────

variable "storage_buckets" {
  description = <<-EOT
    Configuration for GCS buckets in the data lake.
    Key: logical name (e.g., "raw", "clean", "curated").
    Each bucket supports:
      - name_suffix: appended to bucket name
      - location: GCS location (defaults to region)
      - storage_class: STANDARD, NEARLINE, COLDLINE, ARCHIVE
      - versioning: enable object versioning
      - retention_days: minimum retention period
      - lifecycle_rules: list of lifecycle actions
      - iam_members: map of role => list of members
      - force_destroy: allow bucket deletion with contents
  EOT
  type = map(object({
    name_suffix    = string
    location       = optional(string)
    storage_class  = optional(string, "STANDARD")
    versioning     = optional(bool, true)
    retention_days = optional(number, 0)
    lifecycle_rules = optional(list(object({
      action_type = string          # "Delete", "SetStorageClass"
      condition = object({
        age                        = optional(number)
        days_since_custom_time     = optional(number)
        days_since_noncurrent_time = optional(number)
        custom_time_before         = optional(string)
        created_before             = optional(string)
        matches_storage_class      = optional(list(string))
        noncurrent_time_before     = optional(string)
        num_newer_versions         = optional(number)
        send_age_if_zero           = optional(bool)
        with_state                 = optional(string)
      })
      storage_class = optional(string)  # Required when action_type = "SetStorageClass"
    })), [])
    iam_members = optional(map(list(string)), {})
    force_destroy = optional(bool, false)
  }))
  default = {
    raw = {
      name_suffix    = "raw"
      storage_class  = "STANDARD"
      versioning     = true
      retention_days = 0
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition = {
            age = 30
          }
          storage_class = "NEARLINE"
        },
        {
          action_type = "SetStorageClass"
          condition = {
            age = 90
          }
          storage_class = "COLDLINE"
        },
        {
          action_type = "Delete"
          condition = {
            age = 365
          }
        }
      ]
      force_destroy = false
    }
    clean = {
      name_suffix    = "clean"
      storage_class  = "STANDARD"
      versioning     = true
      retention_days = 0
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition = {
            age = 90
          }
          storage_class = "NEARLINE"
        },
        {
          action_type = "SetStorageClass"
          condition = {
            age = 180
          }
          storage_class = "COLDLINE"
        },
        {
          action_type = "Delete"
          condition = {
            age = 730
          }
        }
      ]
      force_destroy = false
    }
    curated = {
      name_suffix    = "curated"
      storage_class  = "STANDARD"
      versioning     = true
      retention_days = 0
      lifecycle_rules = [
        {
          action_type = "SetStorageClass"
          condition = {
            age = 180
          }
          storage_class = "COLDLINE"
        },
        {
          action_type = "Delete"
          condition = {
            age = 1095
          }
        }
      ]
      force_destroy = false
    }
  }
}

# ── BigQuery ───────────────────────────────────────────────────────────────────

variable "bigquery_datasets" {
  description = <<-EOT
    Configuration for BigQuery datasets.
    Key: dataset ID suffix (e.g., "analytics", "staging").
    Each dataset supports:
      - description: human-readable description
      - location: dataset location
      - default_table_expiration_ms: default table TTL (ms)
      - tables: map of table configurations
      - authorized_viewers: list of emails with dataset-level view access
      - iam_members: extra IAM bindings beyond module defaults
  EOT
  type = map(object({
    description               = string
    location                  = optional(string)
    default_table_expiration_ms = optional(number)
    labels                    = optional(map(string), {})
    tables = optional(map(object({
      schema_json = string
      clustering  = optional(list(string))
      partitioning = optional(object({
        type  = string  # DAY, HOUR, MONTH, YEAR
        field = string
      }))
      time_partitioning = optional(object({
        type           = string  # DAY, HOUR, MONTH, YEAR
        field          = optional(string)
        expiration_ms  = optional(number)
      }))
      range_partitioning = optional(object({
        field = string
        start = number
        end   = number
        interval = number
      }))
      labels              = optional(map(string), {})
      expiration_ms       = optional(number)
      deletion_protection = optional(bool, false)
    })), {})
    authorized_viewer_emails = optional(list(string), [])
    iam_members             = optional(map(list(string)), {})
  }))
  default = {
    analytics = {
      description = "Production analytics dataset for fact and dimension tables."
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
            { name = "is_active", type = "BOOL", mode = "NULLABLE", description = "Active customer flag" },
            { name = "effective_date", type = "DATE", mode = "REQUIRED", description = "SCD Type 2 start date" },
            { name = "end_date", type = "DATE", mode = "NULLABLE", description = "SCD Type 2 end date (NULL = current)" },
            { name = "is_current", type = "BOOL", mode = "REQUIRED", description = "Current record flag" },
            { name = "created_at", type = "TIMESTAMP", mode = "NULLABLE" },
          ])
        }
        dim_product = {
          schema_json = jsonencode([
            { name = "product_id", type = "INT64", mode = "REQUIRED", description = "Product identifier" },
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
            { name = "date_id", type = "DATE", mode = "REQUIRED", description = "Date primary key" },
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
            { name = "region_id", type = "INT64", mode = "REQUIRED", description = "Region identifier" },
            { name = "region_name", type = "STRING", mode = "NULLABLE" },
            { name = "country", type = "STRING", mode = "NULLABLE" },
            { name = "state_province", type = "STRING", mode = "NULLABLE" },
            { name = "city", type = "STRING", mode = "NULLABLE" },
            { name = "sales_territory", type = "STRING", mode = "NULLABLE", description = "Sales territory grouping" },
            { name = "timezone", type = "STRING", mode = "NULLABLE" },
          ])
        }
        dim_campaign = {
          schema_json = jsonencode([
            { name = "campaign_id", type = "INT64", mode = "REQUIRED", description = "Campaign identifier" },
            { name = "campaign_name", type = "STRING", mode = "NULLABLE" },
            { name = "campaign_type", type = "STRING", mode = "NULLABLE", description = "Email/Social/Search/Display" },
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
      description = "Staging dataset for ELT and intermediate transformations."
      location    = "US"
      default_table_expiration_ms = 2592000000  # 30 days
    }
  }
}

# ── Pub/Sub ────────────────────────────────────────────────────────────────────

variable "pubsub_topics" {
  description = <<-EOT
    Configuration for Pub/Sub topics and subscriptions.
    Key: topic name suffix.
    Each topic supports:
      - subscriptions: list of subscription configs (ack_deadline, push/pull, DLQ)
      - schema_definition: optional Avro or Protobuf schema
      - retention_duration: message retention
      - iam_members: extra IAM bindings
  EOT
  type = map(object({
    subscriptions = optional(list(object({
      name                 = string
      ack_deadline_seconds = optional(number, 20)
      push_endpoint        = optional(string)
      enable_dlq           = optional(bool, false)
      dlq_max_delivery_attempts = optional(number, 5)
    })), [])
    schema_definition = optional(object({
      type    = string  # AVRO or PROTOCOL_BUFFER
      content = string
    }))
    retention_duration = optional(string, "604800s")  # 7 days default
    message_retention_duration = optional(string, "604800s")
    iam_members       = optional(map(list(string)), {})
  }))
  default = {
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
          push_endpoint        = null
          enable_dlq           = true
        },
      ]
      retention_duration = "1209600s"  # 14 days for alerts
    }
  }
}

# ── IAM / Security ─────────────────────────────────────────────────────────────

variable "iam_custom_roles" {
  description = "Custom IAM role definitions with permissions."
  type = map(object({
    title       = string
    description = string
    permissions = list(string)
  }))
  default = {
    data_engineer = {
      title       = "Data Engineer"
      description = "Read/write datasets, manage pipelines, create tables and views."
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
        "pubsub.topics.publish",
        "pubsub.topics.consume",
        "pubsub.subscriptions.consume",
      ]
    }
    data_analyst = {
      title       = "Data Analyst"
      description = "Read datasets, create views, run queries."
      permissions = [
        "bigquery.datasets.get",
        "bigquery.tables.get",
        "bigquery.tables.list",
        "bigquery.tables.getData",
        "bigquery.tables.create",
        "bigquery.jobs.create",
        "bigquery.jobs.get",
      ]
    }
    data_scientist = {
      title       = "Data Scientist"
      description = "Read datasets, create ML models and notebooks."
      permissions = [
        "bigquery.datasets.get",
        "bigquery.tables.get",
        "bigquery.tables.list",
        "bigquery.tables.getData",
        "bigquery.jobs.create",
        "bigquery.jobs.get",
        "aiplatform.models.create",
        "aiplatform.models.get",
        "aiplatform.models.deploy",
        "notebooks.instances.create",
        "notebooks.instances.get",
        "notebooks.instances.use",
      ]
    }
    read_only = {
      title       = "ReadOnly"
      description = "Read-only access to datasets and storage."
      permissions = [
        "bigquery.datasets.get",
        "bigquery.tables.get",
        "bigquery.tables.list",
        "bigquery.tables.getData",
        "bigquery.jobs.create",
        "bigquery.jobs.get",
        "storage.objects.get",
        "storage.objects.list",
      ]
    }
  }
}

variable "service_accounts" {
  description = <<-EOT
    Service accounts for the data platform.
    Key: account name suffix.
    Each account supports:
      - display_name: human-readable name
      - description: purpose of the account
      - roles: list of roles to grant at project level
  EOT
  type = map(object({
    display_name = string
    description  = string
    roles        = list(string)
  }))
  default = {
    pipeline-sa = {
      display_name = "Data Pipeline Service Account"
      description  = "Used by Dataflow and Cloud Functions for data processing pipelines."
      roles = [
        "roles/bigquery.dataEditor",
        "roles/bigquery.jobUser",
        "roles/dataflow.worker",
        "roles/storage.objectAdmin",
        "roles/pubsub.publisher",
        "roles/pubsub.subscriber",
        "roles/logging.logWriter",
        "roles/monitoring.metricWriter",
      ]
    }
    streaming-sa = {
      display_name = "Streaming Service Account"
      description  = "Used by Pub/Sub consumers and streaming Dataflow jobs."
      roles = [
        "roles/pubsub.subscriber",
        "roles/bigquery.dataEditor",
        "roles/storage.objectViewer",
        "roles/logging.logWriter",
        "roles/monitoring.metricWriter",
      ]
    }
    scheduler-sa = {
      display_name = "Scheduler Service Account"
      description  = "Used by Cloud Scheduler for batch job orchestration."
      roles = [
        "roles/cloudscheduler.serviceAgent",
        "roles/bigquery.jobUser",
        "roles/dataflow.jobUser",
        "roles/logging.logWriter",
      ]
    }
  }
}

# ── Networking ─────────────────────────────────────────────────────────────────

variable "vpc_config" {
  description = "VPC networking configuration."
  type = object({
    vpc_name                    = optional(string, "data-vpc")
    subnet_name                 = optional(string, "data-subnet")
    subnet_cidr                 = optional(string, "10.0.0.0/20")
    secondary_pod_cidr          = optional(string, "10.1.0.0/16")
    secondary_services_cidr     = optional(string, "10.2.0.0/20")
    private_google_access       = optional(bool, true)
    enable_flow_logs            = optional(bool, false)
    nat_region                  = optional(string)
    nat_min_ports_per_vm        = optional(number, 64)
  })
  default = {}
}

variable "firewall_rules" {
  description = "Additional firewall rules beyond the module defaults."
  type = map(object({
    description    = string
    direction      = string  # INGRESS or EGRESS
    priority       = optional(number, 1000)
    source_ranges  = optional(list(string))
    dest_ranges    = optional(list(string))
    allow_protocol = optional(string, "tcp")
    allow_ports    = optional(list(string))
    deny_protocol  = optional(string)
    deny_ports     = optional(list(string))
    source_tags    = optional(list(string))
    target_tags    = optional(list(string))
  }))
  default = {}
}

variable "enable_vpc_service_controls" {
  description = "Enable VPC Service Controls perimeter for the data project."
  type        = bool
  default     = false
}

variable "vpc_sc_perimeter_title" {
  description = "Title for VPC Service Controls perimeter."
  type        = string
  default     = "data-platform-perimeter"
}

# ── KMS ────────────────────────────────────────────────────────────────────────

variable "enable_kms" {
  description = "Enable KMS for encryption of storage and BigQuery."
  type        = bool
  default     = true
}

variable "kms_keyring_name" {
  description = "Name of the KMS keyring for data encryption."
  type        = string
  default     = "data-keyring"
}

variable "kms_key_name" {
  description = "Name of the KMS key for data encryption."
  type        = string
  default     = "data-encryption-key"
}

# ── Tags / Labels ──────────────────────────────────────────────────────────────

variable "default_labels" {
  description = "Default resource labels applied to all billable resources."
  type        = map(string)
  default = {
    managed_by = "terraform"
    project    = "data-platform"
  }
}
