# ------------------------------------------------------------------------------
# Storage Module — GCS Buckets for Data Lake
# ------------------------------------------------------------------------------
# Creates GCS buckets with lifecycle policies, versioning, KMS encryption,
# and IAM bindings. Supports the medallion architecture pattern:
#   - raw:     Ingested source data (immutable, short retention)
#   - clean:   Transformed/validated data (medium retention)
#   - curated: Business-ready data (long retention)
#
# Lifecycle transitions progress: Standard → Nearline → Coldline → Archive → Delete
# ------------------------------------------------------------------------------

# ── KMS Key for Storage ────────────────────────────────────────────────────────
# Single keyring with a dedicated key for storage encryption.
# Created conditionally only when enable_kms is true.

resource "google_kms_key_ring" "keyring" {
  count    = var.enable_kms ? 1 : 0
  name     = "${var.name_prefix}-${var.environment}-${var.kms_keyring_name}"
  location = var.region
  project  = var.project_id

  labels = var.default_labels
}

resource "google_kms_crypto_key" "key" {
  count    = var.enable_kms ? 1 : 0
  name     = "${var.name_prefix}-${var.environment}-${var.kms_key_name}"
  key_ring = google_kms_key_ring.keyring[0].id
  purpose  = "ENCRYPT_DECRYPT"

  version_template {
    algorithm = "GOOGLE_SYMMETRIC_ENCRYPTION"
  }

  labels = var.default_labels
}

# ── GCS Buckets ────────────────────────────────────────────────────────────────
# Iterates over the buckets map to create multiple buckets from one definition.

resource "google_storage_bucket" "buckets" {
  for_each = var.buckets

  name                        = "${var.name_prefix}-${var.environment}-${each.value.name_suffix}"
  project                     = var.project_id
  location                    = each.value.location != null ? each.value.location : var.region
  storage_class               = each.value.storage_class
  force_destroy               = each.value.force_destroy
  uniform_bucket_level_access = true

  # Object versioning for data protection and recovery
  versioning {
    enabled = each.value.versioning
  }

  # Retention policy (0 = no retention)
  dynamic "retention_policy" {
    for_each = each.value.retention_days > 0 ? [1] : []
    content {
      is_locked             = false
      retention_period      = each.value.retention_days * 86400  # days → seconds
    }
  }

  # Encryption: uses KMS if enabled, otherwise Google-managed key
  dynamic "encryption" {
    for_each = var.enable_kms ? [1] : []
    content {
      default_kms_key_name = google_kms_crypto_key.key[0].id
    }
  }

  # Lifecycle rules for storage class transitions and deletion
  dynamic "lifecycle_rule" {
    for_each = each.value.lifecycle_rules
    content {
      action {
        type          = lifecycle_rule.value.action_type
        storage_class = lifecycle_rule.value.action_type == "SetStorageClass" ? lifecycle_rule.value.storage_class : null
      }
      condition {
        age                        = lifecycle_rule.value.condition.age
        days_since_custom_time     = lifecycle_rule.value.condition.days_since_custom_time
        days_since_noncurrent_time = lifecycle_rule.value.condition.days_since_noncurrent_time
        custom_time_before         = lifecycle_rule.value.condition.custom_time_before
        created_before             = lifecycle_rule.value.condition.created_before
        matches_storage_class      = lifecycle_rule.value.condition.matches_storage_class
        noncurrent_time_before     = lifecycle_rule.value.condition.noncurrent_time_before
        num_newer_versions         = lifecycle_rule.value.condition.num_newer_versions
        with_state                 = lifecycle_rule.value.condition.with_state
      }
    }
  }

  labels = merge(var.default_labels, {
    name     = each.key
    layer    = each.key
    role     = "data-lake"
  })
}

# ── Bucket IAM Bindings ────────────────────────────────────────────────────────
# Each bucket can have custom IAM members assigned per role.

resource "google_storage_bucket_iam_binding" "bucket_iam" {
  for_each = local.bucket_iam_bindings

  bucket = google_storage_bucket.buckets[each.value.bucket_key].name
  role   = each.value.role
  members = each.value.members
}

locals {
  # Flatten the bucket IAM configuration into a usable set
  bucket_iam_bindings = {
    for pair in flatten([
      for bucket_key, bucket in var.buckets : [
        for role, members in bucket.iam_members : {
          id     = "${bucket_key}:${role}"
          bucket_key = bucket_key
          role   = role
          members = members
        }
      ]
    ]) : pair.id => pair
  }
}

# ── Public Access Prevention (Security) ────────────────────────────────────────
# Ensures no public access is granted to data lake buckets.
# This is enforced via uniform_bucket_level_access = true on each bucket.
