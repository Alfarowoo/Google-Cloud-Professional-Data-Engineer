# ------------------------------------------------------------------------------
# Networking Module — Outputs
# ------------------------------------------------------------------------------

output "vpc_name" {
  description = "Name of the VPC network."
  value       = google_compute_network.vpc.name
}

output "vpc_id" {
  description = "ID of the VPC network."
  value       = google_compute_network.vpc.id
}

output "vpc_self_link" {
  description = "Self-link of the VPC network."
  value       = google_compute_network.vpc.self_link
}

output "subnet_name" {
  description = "Name of the primary subnet."
  value       = google_compute_subnetwork.subnet.name
}

output "subnet_cidr" {
  description = "CIDR range of the primary subnet."
  value       = google_compute_subnetwork.subnet.ip_cidr_range
}

output "subnet_region" {
  description = "Region of the primary subnet."
  value       = google_compute_subnetwork.subnet.region
}

output "router_name" {
  description = "Name of the Cloud Router."
  value       = google_compute_router.router.name
}

output "nat_name" {
  description = "Name of the Cloud NAT."
  value       = google_compute_router_nat.nat.name
}

output "nat_ip_addresses" {
  description = "List of Cloud NAT IP addresses (empty if auto-allocated)."
  value       = google_compute_router_nat.nat.nat_ip_allocate_option == "MANUAL_ONLY" ? google_compute_router_nat.nat.nat_ips : []
}

output "vpc_sc_perimeter_name" {
  description = "VPC Service Controls perimeter name (if enabled)."
  value       = var.enable_vpc_service_controls ? google_access_context_manager_service_perimeter.perimeter[0].name : null
}

output "vpc_sc_perimeter_title" {
  description = "VPC Service Controls perimeter title (if enabled)."
  value       = var.enable_vpc_service_controls ? google_access_context_manager_service_perimeter.perimeter[0].title : null
}
