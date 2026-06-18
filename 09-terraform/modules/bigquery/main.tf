# ------------------------------------------------------------------------------
# BigQuery Module — Datasets, Tables, Views
# ------------------------------------------------------------------------------
# Creates BigQuery datasets with tables for the data platform.
# Supports partitioning, clustering, SCD Type 2 dimensions, materialized views,
# authorized views, and KMS encryption.
# ------------------------------------------------------------------------------

# ── KMS Key for BigQuery ───────────────────────────────────────────────────────
# BigQuery uses the same KMS keyring as storage (if we create it here too for
# independence as a standalone module). We use a conditional key reference.
# Note: In practice, share a keyring across modules via the root module.

locals {
  # KMS key reference: use the key created in this module or external key
  kms_key_name = var.enable_kms ? (
    google_kms_crypto_key.bq_key[0].id
  ) : null
}

resource "google_kms_key_ring" "bq_keyring" {
  count    = var.enable_kms ? 1 : 0
  name     = "${var.name_prefix}-${var.environment}-bq-${var.kms_keyring_name}"
  location = var.region
  project  = var.project_id

  labels = var.default_labels
}

resource "google_kms_crypto_key" "bq_key" {
  count    = var.enable_kms ? 1 : 0
  name     = "${var.name_prefix}-${var.environment}-bq-${var.kms_key_name}"
  key_ring = google_kms_key_ring.bq_keyring[0].id
  purpose  = "ENCRYPT_DECRYPT"

  version_template {
    algorithm = "GOOGLE_SYMMETRIC_ENCRYPTION"
  }

  labels = var.default_labels
}

# ── BigQuery Datasets ──────────────────────────────────────────────────────────

resource "google_bigquery_dataset" "datasets" {
  for_each = var.datasets

  dataset_id                  = "${var.name_prefix}_${var.environment}_${each.key}"
  project                     = var.project_id
  friendly_name               = "${var.environment}-${each.key}"
  description                 = each.value.description
  location                    = each.value.location != null ? each.value.location : var.region
  default_table_expiration_ms = each.value.default_table_expiration_ms
  labels                      = merge(var.default_labels, each.value.labels, {
    dataset = each.key
  })

  dynamic "access" {
    for_each = each.value.authorized_viewer_emails
    content {
      user_by_email = access.value
      role          = "roles/bigquery.dataViewer"
    }
  }

  delete_contents_on_destroy = false  # Prevent accidental data loss
}

# ── BigQuery Tables ────────────────────────────────────────────────────────────
# Creates tables within each dataset from the schema_json definitions.

locals {
  # Flatten the dataset + table structure into a single map
  tables = flatten([
    for ds_key, ds in var.datasets : [
      for tbl_key, tbl in ds.tables : {
        id           = "${ds_key}:${tbl_key}"
        ds_key       = ds_key
        tbl_key      = tbl_key
        schema_json  = tbl.schema_json
        clustering   = tbl.clustering
        partitioning = tbl.partitioning
        time_partitioning = tbl.time_partitioning
        range_partitioning = tbl.range_partitioning
        labels       = tbl.labels
        expiration_ms = tbl.expiration_ms
        deletion_protection = tbl.deletion_protection
      }
    ]
  ])
}

resource "google_bigquery_table" "tables" {
  for_each = {
    for t in local.tables : t.id => t
  }

  dataset_id = google_bigquery_dataset.datasets[each.value.ds_key].dataset_id
  table_id   = each.value.tbl_key
  project    = var.project_id

  description = "Table: ${each.value.tbl_key} in dataset ${each.value.ds_key}"

  schema                 = each.value.schema_json
  deletion_protection    = each.value.deletion_protection
  expiration_time        = each.value.expiration_ms != null ? each.value.expiration_ms : null

  labels = merge(var.default_labels, each.value.labels, {
    table = each.value.tbl_key
  })

  # Partitioning (preferred — use this for DAY/HOUR/MONTH/YEAR)
  dynamic "range_partitioning" {
    for_each = each.value.range_partitioning != null ? [each.value.range_partitioning] : []
    content {
      field   = range_partitioning.value.field
      range {
        start    = range_partitioning.value.start
        end      = range_partitioning.value.end
        interval = range_partitioning.value.interval
      }
    }
  }

  # Time-unit partitioning (simpler alternative to partitioning block)
  dynamic "time_partitioning" {
    for_each = each.value.time_partitioning != null ? [each.value.time_partitioning] : []
    content {
      type          = time_partitioning.value.type
      field         = time_partitioning.value.field
      expiration_ms = time_partitioning.value.expiration_ms
    }
  }

  # Partitioning block (for integer range partitioning)
  dynamic "partitioning" {
    for_each = each.value.partitioning != null ? [each.value.partitioning] : []
    content {
      type = partitioning.value.type
      field = partitioning.value.field
    }
  }

  # Clustering
  dynamic "clustering" {
    for_each = each.value.clustering != null ? [1] : []
    content {
      clustering.ordering = each.value.clustering
    }
  }

  depends_on = [google_bigquery_dataset.datasets]
}

# ── Materialized View: daily_sales_summary ─────────────────────────────────────
# Pre-aggregates daily sales for fast dashboard queries.
# Refreshed automatically by BigQuery as data changes.

resource "google_bigquery_table" "daily_sales_summary" {
  count = contains(keys(var.datasets), "analytics") ? 1 : 0

  dataset_id = google_bigquery_dataset.datasets["analytics"].dataset_id
  table_id   = "daily_sales_summary"
  project    = var.project_id

  description = "Materialized view aggregating daily sales by product and channel."

  materialized_view {
    query = <<-SQL
      SELECT
        date_id,
        product_id,
        channel,
        COUNT(DISTINCT sale_id) AS total_transactions,
        SUM(quantity) AS total_units_sold,
        SUM(total_amount) AS total_revenue,
        SUM(total_amount) - SUM(discount) AS net_revenue,
        AVG(unit_price) AS avg_unit_price
      FROM
        `${var.project_id}.${google_bigquery_dataset.datasets["analytics"].dataset_id}.fact_sales`
      GROUP BY
        date_id, product_id, channel
    SQL
    enable_refresh = true
    refresh_interval_minutes = 60
  }

  depends_on = [
    google_bigquery_table.tables,
    google_bigquery_dataset.datasets,
  ]
}

# ── Authorized Views ───────────────────────────────────────────────────────────
# Views that require explicit authorization for cross-dataset access.

resource "google_bigquery_table" "authorized_views" {
  for_each = local.authorized_views

  dataset_id = google_bigquery_dataset.datasets[each.value.target_dataset].dataset_id
  table_id   = each.value.view_name
  project    = var.project_id

  description = each.value.description

  view {
    query          = each.value.query
    use_legacy_sql = false
  }

  labels = merge(var.default_labels, {
    type  = "authorized_view"
  })

  depends_on = [google_bigquery_dataset.datasets, google_bigquery_table.tables]
}

locals {
  # Define authorized views here for clarity
  authorized_views = {
    # Example: view over customer data accessible to analysts
    # "v_customer_summary" = {
    #   target_dataset = "analytics"
    #   view_name      = "v_customer_summary"
    #   description    = "Authorized view of customer data for analysts."
    #   query = <<-SQL
    #     SELECT customer_id, loyalty_tier, city, state
    #     FROM `${var.project_id}.analytics.dim_customer`
    #     WHERE is_current = TRUE
    #   SQL
    # }
  }
}

# ── Staging Tables ─────────────────────────────────────────────────────────────
# Staging dataset tables have TTL expiration for transient data.

resource "google_bigquery_table" "staging_tables" {
  for_each = var.datasets["staging"] != null ? local.staging_tables : {}

  dataset_id = google_bigquery_dataset.datasets["staging"].dataset_id
  table_id   = each.key
  project    = var.project_id

  description = "Staging table: ${each.key} (auto-expires after TTL)."
  schema      = each.value.schema_json
  expiration_time = each.value.expiration_ms != null ? each.value.expiration_ms : (
    var.datasets["staging"].default_table_expiration_ms != null
    ? null  # Handled by dataset default
    : null
  )
  deletion_protection = false

  depends_on = [google_bigquery_dataset.datasets]
}

locals {
  staging_tables = var.datasets["staging"] != null ? (
    var.datasets["staging"].tables != null ? {
      for k, v in var.datasets["staging"].tables : k => v
    } : {}
  ) : {}
}
