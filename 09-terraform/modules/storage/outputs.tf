# ------------------------------------------------------------------------------
# Storage Module — Outputs
# ------------------------------------------------------------------------------

output "bucket_names" {
  description = "Map of logical bucket keys to GCS bucket names."
  value = {
    for k, b in google_storage_bucket.buckets : k => b.name
  }
}

output "bucket_urls" {
  description = "Map of logical bucket keys to gs:// URLs."
  value = {
    for k, b in google_storage_bucket.buckets : k => "gs://${b.name}"
  }
}

output "bucket_locations" {
  description = "Map of logical bucket keys to storage locations."
  value = {
    for k, b in google_storage_bucket.buckets : k => b.location
  }
}

output "bucket_self_links" {
  description = "Map of logical bucket keys to self-links."
  value = {
    for k, b in google_storage_bucket.buckets : k => b.self_link
  }
}

output "kms_keyring_id" {
  description = "KMS keyring ID (if KMS enabled)."
  value       = var.enable_kms ? google_kms_key_ring.keyring[0].id : null
}

output "kms_key_id" {
  description = "KMS crypto key ID (if KMS enabled)."
  value       = var.enable_kms ? google_kms_crypto_key.key[0].id : null
}
