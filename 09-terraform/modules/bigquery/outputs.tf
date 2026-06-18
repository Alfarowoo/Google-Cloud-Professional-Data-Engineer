# ------------------------------------------------------------------------------
# BigQuery Module — Outputs
# ------------------------------------------------------------------------------

output "dataset_ids" {
  description = "Map of dataset logical keys to full dataset IDs."
  value = {
    for k, ds in google_bigquery_dataset.datasets : k => ds.id
  }
}

output "dataset_self_links" {
  description = "Map of dataset logical keys to self-links."
  value = {
    for k, ds in google_bigquery_dataset.datasets : k => ds.self_link
  }
}

output "table_names" {
  description = "Map of table identifiers to fully qualified table IDs."
  value = {
    for k, t in google_bigquery_table.tables : k => "${t.project}.${t.dataset_id}.${t.table_id}"
  }
}

output "materialized_view_names" {
  description = "Materialized view names (empty if analytics dataset not present)."
  value = length(google_bigquery_table.daily_sales_summary) > 0 ? [
    "${google_bigquery_table.daily_sales_summary[0].project}.${google_bigquery_table.daily_sales_summary[0].dataset_id}.${google_bigquery_table.daily_sales_summary[0].table_id}"
  ] : []
}

output "kms_key_id" {
  description = "KMS key ID if KMS enabled."
  value       = var.enable_kms ? google_kms_crypto_key.bq_key[0].id : null
}
