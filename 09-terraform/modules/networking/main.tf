# ------------------------------------------------------------------------------
# Networking Module — VPC, Subnets, NAT, Firewall, VPC Service Controls
# ------------------------------------------------------------------------------
# Creates a custom VPC with private networking for the data platform.
# Features Private Google Access, Cloud NAT for outbound connectivity,
# firewall rules (default deny public ingress, allow internal), and
# optional VPC Service Controls perimeter.
# ------------------------------------------------------------------------------

# ── VPC Network ────────────────────────────────────────────────────────────────

resource "google_compute_network" "vpc" {
  name                    = "${var.name_prefix}-${var.environment}-${var.vpc_config.vpc_name}"
  project                 = var.project_id
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"

  description = "Custom VPC for the ${var.environment} data platform environment."

  # Enable VPC Flow Logs at network level (can be overridden at subnet level)
  # Note: VPC Flow Logs incur additional costs — enabled only for prod by default

  labels = merge(var.default_labels, {
    component = "networking"
  })
}

# ── Subnet ─────────────────────────────────────────────────────────────────────

resource "google_compute_subnetwork" "subnet" {
  name          = "${var.name_prefix}-${var.environment}-${var.vpc_config.subnet_name}"
  project       = var.project_id
  network       = google_compute_network.vpc.id
  region        = var.region
  ip_cidr_range = var.vpc_config.subnet_cidr

  description = "Primary subnet for data platform resources in ${var.environment}."

  # Private Google Access: enables VMs without external IPs to reach GCP APIs
  private_ip_google_access = var.vpc_config.private_google_access

  # Flow logs for network monitoring (cost factor — disable in dev)
  log_config {
    aggregation_interval = "INTERVAL_5_SEC"
    flow_sampling        = 0.5
    metadata             = "INCLUDE_ALL_METADATA"
  }

  # Secondary ranges for GKE (if needed)
  dynamic "secondary_ip_range" {
    for_each = var.vpc_config.secondary_pod_cidr != null ? [1] : []
    content {
      range_name    = "gke-pods"
      ip_cidr_range = var.vpc_config.secondary_pod_cidr
    }
  }

  dynamic "secondary_ip_range" {
    for_each = var.vpc_config.secondary_services_cidr != null ? [1] : []
    content {
      range_name    = "gke-services"
      ip_cidr_range = var.vpc_config.secondary_services_cidr
    }
  }

  labels = merge(var.default_labels, {
    component = "networking"
  })
}

# ── Cloud Router & NAT ─────────────────────────────────────────────────────────
# Required for private resources (e.g., Dataflow workers) to reach the internet
# for updates, dependencies, and external APIs.

resource "google_compute_router" "router" {
  name    = "${var.name_prefix}-${var.environment}-router"
  project = var.project_id
  region  = var.vpc_config.nat_region != null ? var.vpc_config.nat_region : var.region
  network = google_compute_network.vpc.id

  description = "Cloud Router for NAT in ${var.environment}."

  labels = merge(var.default_labels, {
    component = "networking"
  })
}

resource "google_compute_router_nat" "nat" {
  name    = "${var.name_prefix}-${var.environment}-nat"
  project = var.project_id
  region  = var.vpc_config.nat_region != null ? var.vpc_config.nat_region : var.region
  router  = google_compute_router.router.name

  description = "Cloud NAT for private resources in ${var.environment}."

  nat_ip_allocate_option = "AUTO_ONLY"

  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"

  min_ports_per_vm = var.vpc_config.nat_min_ports_per_vm

  # Logging for NAT (enable in prod for auditing)
  log_config {
    enable = var.environment == "prod"
    filter = "ERRORS_ONLY"
  }
}

# ── Firewall Rules ─────────────────────────────────────────────────────────────

# Default: allow internal traffic within the VPC
resource "google_compute_firewall" "allow_internal" {
  name    = "${var.name_prefix}-${var.environment}-allow-internal"
  project = var.project_id
  network = google_compute_network.vpc.name

  description = "Allow all internal traffic within the VPC."

  direction = "INGRESS"
  priority  = 1000

  source_ranges = [
    var.vpc_config.subnet_cidr,
    var.vpc_config.secondary_pod_cidr != null ? var.vpc_config.secondary_pod_cidr : "10.1.0.0/16",
    var.vpc_config.secondary_services_cidr != null ? var.vpc_config.secondary_services_cidr : "10.2.0.0/20",
  ]

  allow {
    protocol = "tcp"
    ports    = ["0-65535"]
  }

  allow {
    protocol = "udp"
    ports    = ["0-65535"]
  }

  allow {
    protocol = "icmp"
  }
}

# Default: deny all public ingress (explicit deny for security)
resource "google_compute_firewall" "deny_public_ingress" {
  name    = "${var.name_prefix}-${var.environment}-deny-public-ingress"
  project = var.project_id
  network = google_compute_network.vpc.name

  description = "Deny all public ingress traffic by default."

  direction = "INGRESS"
  priority  = 65535  # Lowest priority — acts as a catch-all deny

  source_ranges = ["0.0.0.0/0"]

  deny {
    protocol = "all"
  }
}

# Allow IAP SSH/RDP for secure access (only if needed)
resource "google_compute_firewall" "allow_iap" {
  count   = var.enable_iap_access ? 1 : 0
  name    = "${var.name_prefix}-${var.environment}-allow-iap"
  project = var.project_id
  network = google_compute_network.vpc.name

  description = "Allow IAP TCP forwarding for SSH and RDP access."

  direction = "INGRESS"
  priority  = 1000

  source_ranges = ["35.235.240.0/20"]  # IAP proxy range

  allow {
    protocol = "tcp"
    ports    = ["22", "3389"]
  }

  target_tags = ["iap-ssh", "iap-rdp"]
}

# Allow health check probes
resource "google_compute_firewall" "allow_health_checks" {
  name    = "${var.name_prefix}-${var.environment}-allow-health-checks"
  project = var.project_id
  network = google_compute_network.vpc.name

  description = "Allow GCP health check probes."

  direction = "INGRESS"
  priority  = 1000

  source_ranges = [
    "35.191.0.0/16",   # GCP health checkers
    "130.211.0.0/22",  # GCP health checkers
    "209.85.152.0/22", # GCP health checkers
    "209.85.204.0/22", # GCP health checkers
  ]

  allow {
    protocol = "tcp"
    ports    = ["80", "443", "8080"]
  }
}

# Additional custom firewall rules from variables
resource "google_compute_firewall" "custom_rules" {
  for_each = var.firewall_rules

  name    = "${var.name_prefix}-${var.environment}-${each.key}"
  project = var.project_id
  network = google_compute_network.vpc.name

  description = each.value.description
  direction   = each.value.direction
  priority    = each.value.priority

  source_ranges = each.value.source_ranges
  destination_ranges = each.value.dest_ranges
  source_tags   = each.value.source_tags
  target_tags   = each.value.target_tags

  dynamic "allow" {
    for_each = each.value.allow_protocol != null ? [1] : []
    content {
      protocol = each.value.allow_protocol
      ports    = each.value.allow_ports
    }
  }

  dynamic "deny" {
    for_each = each.value.deny_protocol != null ? [1] : []
    content {
      protocol = each.value.deny_protocol
      ports    = each.value.deny_ports
    }
  }
}

# ── VPC Service Controls ───────────────────────────────────────────────────────
# Restricts data exfiltration by controlling which GCP services can interact.
# Requires Access Context Manager and organization-level permissions.

resource "google_access_context_manager_access_level" "access_level" {
  count = var.enable_vpc_service_controls ? 1 : 0

  parent = "accessPolicies/${google_access_context_manager_access_policy.policy[0].name}"
  title  = "${var.name_prefix}_${var.environment}_access_level"
  name   = "${var.name_prefix}_${var.environment}_trusted"

  basic {
    conditions {
      ip_subnetworks = [
        var.vpc_config.subnet_cidr,
        "35.235.240.0/20",  # IAP range
      ]
      negate = false
    }
  }
}

resource "google_access_context_manager_service_perimeter" "perimeter" {
  count = var.enable_vpc_service_controls ? 1 : 0

  parent = "accessPolicies/${google_access_context_manager_access_policy.policy[0].name}"
  title  = "${var.name_prefix}-${var.environment}-perimeter"

  status {
    restricted_services = [
      "storage.googleapis.com",
      "bigquery.googleapis.com",
      "pubsub.googleapis.com",
      "dataflow.googleapis.com",
    ]

    access_levels = [
      google_access_context_manager_access_level.access_level[0].name,
    ]

    resources = [
      "projects/${var.project_number}",
    ]

    vpc_accessible_services {
      enable_restriction = true
      allowed_services   = [
        "storage.googleapis.com",
        "bigquery.googleapis.com",
      ]
    }
  }

  perimeter_type = "PERIMETER_TYPE_REGULAR"
}

# Note: VPC Service Controls also requires an Access Policy at the organization
# level. The access_policy resource is NOT created here because it requires
# organization-level admin privileges. The policy must exist before the
# access_level and perimeter can be created. Create it via the GCP Console or
# organization admin Terraform configuration.

# ── Data source for org (needed for VPC SC) ────────────────────────────────────
# Note: VPC Service Controls requires organization-level privileges.
# Users must pass org_domain from the root module when enabling VPC SC.
# The module supports it declaratively, but actual deployment depends on
# having the necessary organization admin permissions.

data "google_organization" "org" {
  count  = var.enable_vpc_service_controls && var.org_domain != null ? 1 : 0
  domain = var.org_domain
}
