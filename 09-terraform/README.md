# GCP Data Platform — Terraform Infrastructure

Enterprise-grade Terraform infrastructure for a Google Cloud Data Engineering platform. Modular architecture with environment isolation (dev/staging/prod), remote state management, and security best practices.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        Root Module                               │
│  main.tf · variables.tf · outputs.tf · versions.tf              │
└──────────────────────┬──────────────────────────────────────────┘
                       │
        ┌──────────────┼──────────────┬──────────────┬───────────┐
        ▼              ▼              ▼              ▼           ▼
┌──────────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────┐
│   Storage    │ │ BigQuery  │ │  Pub/Sub  │ │   IAM    │ │Networking │
│  (GCS Data   │ │ (Tables,  │ │ (Topics,  │ │ (Roles,  │ │  (VPC,    │
│   Lake)      │ │  Views)   │ │  Subs)    │ │  SAs)    │ │  NAT)     │
└──────────────┘ └──────────┘ └──────────┘ └──────────┘ └───────────┘
```

### Data Lake Medallion Architecture (Storage)

```
┌──────────┐     ┌──────────┐     ┌──────────┐
│   Raw    │ ──► │  Clean   │ ──► │ Curated  │
│ (Source) │     │ (Valid.) │     │ (Biz)    │
└──────────┘     └──────────┘     └──────────┘
   STANDARD        STANDARD         STANDARD
      │                │                │
      ▼                ▼                ▼
   NEARLINE          NEARLINE         COLDLINE
   (30 days)        (90 days)        (180 days)
      │                │                │
      ▼                ▼                ▼
   COLDLINE          COLDLINE         ARCHIVE
   (90 days)        (180 days)       (365 days)
      │                │                │
      ▼                ▼                ▼
   DELETE            DELETE            DELETE
   (365 days)       (730 days)       (1825 days)
```

### Lifecycle Transitions

Objects automatically transition through storage classes based on age, reducing costs as data ages. The retention schedule varies by environment:

| Layer  | Dev Delete | Staging Delete | Prod Delete |
|--------|-----------|----------------|-------------|
| Raw    | 90 days   | 180 days       | 730 days    |
| Clean  | 180 days  | 365 days       | 1095 days   |
| Curated| 365 days  | 730 days       | 1825 days   |

## Module Catalog

| Module | Description | Key Resources |
|--------|-------------|---------------|
| **[storage](./modules/storage)** | GCS data lake buckets | Buckets, lifecycle rules, KMS keys, IAM |
| **[bigquery](./modules/bigquery)** | BigQuery datasets & tables | Datasets, tables (7 fact/dim), materialized views, authorized views |
| **[pubsub](./modules/pubsub)** | Pub/Sub messaging | Topics, subscriptions, DLQs, schemas |
| **[iam](./modules/iam)** | Identity & access management | Custom roles, service accounts, Workload Identity Federation |
| **[networking](./modules/networking)** | VPC & network security | VPC, subnets, Cloud NAT, firewall rules, VPC SC |

## Environment Strategy

| Aspect | Dev | Staging | Prod |
|--------|-----|---------|------|
| **State** | Local (`terraform.tfstate`) | GCS (`gcp-de-terraform-state`) | GCS (`gcp-de-terraform-state`) |
| **KMS** | Disabled | Enabled | Enabled |
| **Flow Logs** | Disabled | Disabled | Enabled |
| **VPC SC** | Disabled | Disabled | Optional (org perms req.) |
| **Bucket Retention** | Short (90d max) | Medium (365d max) | Long (1825d max) |
| **Force Destroy** | True | False | False |
| **SAs** | 1 (pipeline) | 2 (pipeline, scheduler) | 3 (full set) |

### When to Use Each Environment

- **`dev`**: Local development, rapid iteration, experimentation. Cost-optimized with minimal retention and no KMS. Easy cleanup with `force_destroy = true`.
- **`staging`**: Pre-production validation. Mirrors prod architecture with moderate retention. Tests deployment pipelines and data contracts.
- **`prod`**: Production workloads. Maximum retention, full encryption, compliance-friendly configuration. Requires deliberate destroy.

## Prerequisites

- **Terraform** >= 1.15 ([install guide](https://developer.hashicorp.com/terraform/install))
- **gcloud CLI** ([install guide](https://cloud.google.com/sdk/docs/install))
- **GCP project** with billing enabled
- Required IAM roles for the deploying identity:
  - `roles/terraform.admin` or equivalent
  - `roles/storage.admin` (for state bucket)
  - `roles/iam.securityAdmin` (for custom roles & SAs)

## Quick Start

### 1. Clone & Configure

```bash
cd 09-terraform

# Copy and edit variable values
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your project ID
```

### 2. Set Up Remote State Backend (Staging/Prod)

```bash
# Create GCS bucket for Terraform state
./scripts/setup_backend.sh -p YOUR_PROJECT_ID

# For custom bucket:
./scripts/setup_backend.sh -p YOUR_PROJECT_ID -b my-state-bucket -r us-central1
```

### 3. Deploy

```bash
# Plan dev environment
./scripts/terraform_plan.sh -e dev

# Apply dev environment
./scripts/terraform_plan.sh -e dev -a apply

# Plan staging
./scripts/terraform_plan.sh -e staging

# Apply staging (requires TF_VAR_project_id)
export TF_VAR_project_id="your-project-id"
./scripts/terraform_plan.sh -e staging -a apply -y

# Plan prod
./scripts/terraform_plan.sh -e prod

# Apply prod
export TF_VAR_project_id="your-project-id"
./scripts/terraform_plan.sh -e prod -a apply
```

### Manual Deployment (Alternative)

```bash
# Dev (local state)
cd environments/dev
terraform init
terraform plan -var-file=../../terraform.tfvars
terraform apply -var-file=../../terraform.tfvars

# Staging/Prod (GCS backend)
cd environments/staging
terraform init
terraform plan -var-file=../../terraform.tfvars
terraform apply -var-file=../../terraform.tfvars
```

## Security Considerations

### Encryption at Rest

- **GCS**: KMS customer-managed encryption keys (CMEK) for all buckets
- **BigQuery**: KMS CMEK for datasets (same keyring as storage in prod)
- **Key Rotation**: KMS key rotation is configured via `version_template` — rotate manually or set `rotation_period`

### Network Security

- **Private Google Access**: VMs without external IPs can reach GCP APIs
- **Cloud NAT**: Outbound internet for private resources (no public IPs needed)
- **Firewall Rules**:
  - Default deny all public ingress (priority 65535)
  - Allow all internal traffic within VPC CIDR
  - Allow IAP SSH/RDP (conditional, via `enable_iap_access`)
  - Allow health check probes for load balancers
- **VPC Service Controls**: Optional perimeter for data exfiltration prevention (requires org-level permissions)

### IAM Best Practices

- **Principle of Least Privilege**: Custom roles with minimal required permissions
- **No Service Account Keys**: Use Workload Identity Federation for GitHub Actions where possible
- **Role Separation**: Data Engineer, Data Analyst, Data Scientist, ReadOnly — distinct responsibilities
- **Service Account per Workload**: Pipeline, Streaming, Scheduler — separate identities for audit trails

### Secret Management

This repository does NOT store secrets. Use one of:

1. **Terraform variables** with environment variables (`TF_VAR_*`)
2. **Secret Manager** for sensitive values
3. **`.tfvars` files** excluded from version control (`.gitignore`)

## Cost Estimation Guide

| Resource | Dev (Monthly) | Staging (Monthly) | Prod (Monthly) |
|----------|--------------|-------------------|----------------|
| GCS (1 TB) | ~$20 | ~$20 | ~$20 |
| BigQuery (1 TB query) | ~$5 | ~$5 | ~$5 |
| Pub/Sub | ~$10 | ~$10 | ~$10 |
| Cloud NAT | ~$10 | ~$10 | ~$10 |
| VPC + Firewall | Free | Free | Free |
| KMS | ~$1 | ~$1 | ~$1 |
| **Estimated Total** | **~$46** | **~$46** | **~$46** |

> **Note**: Costs scale with usage. The above estimates assume minimal dev usage.
> BigQuery storage is ~$0.02/GB/month for active, $0.01/GB/month for long-term.
> Enable budget alerts in GCP to avoid surprise bills.

## Common Operations

### Adding a New Bucket

```hcl
# In your environment's main.tf, add to storage_buckets:
new_layer = {
  name_suffix   = "new-layer"
  storage_class = "STANDARD"
  versioning    = true
  lifecycle_rules = [
    {
      action_type = "Delete"
      condition   = { age = 365 }
    }
  ]
  force_destroy = false
}
```

### Adding a New BigQuery Table

```hcl
# In your dataset's tables map:
new_table = {
  schema_json = jsonencode([
    { name = "id",   type = "INT64",  mode = "REQUIRED" },
    { name = "name", type = "STRING", mode = "NULLABLE" },
  ])
  partitioning = { type = "DAY", field = "date_column" }
  clustering   = ["category"]
}
```

### Adding a New Pub/Sub Topic

```hcl
# In pubsub_topics:
new-events = {
  subscriptions = [
    {
      name                 = "new-events-processor"
      ack_deadline_seconds = 30
      enable_dlq           = true
    },
  ]
}
```

### Troubleshooting

| Problem | Likely Cause | Solution |
|---------|-------------|----------|
| `google_access_context_manager_access_policy` requires org | VPC SC needs org-level perms | Set `enable_vpc_service_controls = false` or create policy in org admin console |
| Bucket already exists (non-empty) | State drift or manual creation | Import: `terraform import module.storage.google_storage_bucket.buckets["key"] bucket-name` |
| Service account already exists | Previous partial deployment | Import: `terraform import module.iam.google_service_account.service_accounts["name"] project-id@id` |
| Role permission not found | Permission doesn't exist or typo | Check [GCP IAM docs](https://cloud.google.com/iam/docs/permissions-reference) |
| `terraform init` fails on backend | GCS bucket not created yet | Run `scripts/setup_backend.sh` first |

## Project Structure

```
09-terraform/
├── main.tf                          # Root module: provider, modules, data sources
├── variables.tf                     # All root variables with full schema
├── outputs.tf                       # Aggregated outputs from all modules
├── versions.tf                      # Terraform & provider version constraints
├── terraform.tfvars.example         # Example variable values (no secrets)
├── README.md                        # This file
│
├── modules/
│   ├── storage/                     # GCS buckets with lifecycle & KMS
│   │   ├── main.tf
│   │   ├── variables.tf
│   │   └── outputs.tf
│   ├── bigquery/                    # BigQuery datasets, tables, views
│   │   ├── main.tf
│   │   ├── variables.tf
│   │   └── outputs.tf
│   ├── pubsub/                      # Pub/Sub topics, subscriptions, DLQs
│   │   ├── main.tf
│   │   ├── variables.tf
│   │   └── outputs.tf
│   ├── iam/                         # Custom roles, service accounts, WIF
│   │   ├── main.tf
│   │   ├── variables.tf
│   │   └── outputs.tf
│   └── networking/                  # VPC, subnets, NAT, firewall, VPC SC
│       ├── main.tf
│       ├── variables.tf
│       └── outputs.tf
│
├── environments/
│   ├── dev/main.tf                  # Dev: local state, shorter retention
│   ├── staging/main.tf              # Staging: GCS state, prod-like
│   └── prod/main.tf                 # Prod: GCS state, full redundancy
│
└── scripts/
    ├── setup_backend.sh             # Create GCS bucket for remote state
    └── terraform_plan.sh            # CI-friendly plan/apply script
```

## Outputs Reference

After deployment, key outputs are available:

```bash
terraform output project_id
terraform output bucket_names
terraform output dataset_ids
terraform output topic_ids
terraform output service_accounts
terraform output vpc_name
```

These are useful for CI/CD pipelines and cross-module references.

## CI/CD Integration

### GitHub Actions with Workload Identity Federation

```yaml
jobs:
  terraform:
    permissions:
      id-token: write
      contents: read
    steps:
      - uses: actions/checkout@v4
      - uses: google-github-actions/auth@v2
        with:
          workload_identity_provider: 'projects/.../locations/...'
          service_account: 'pipeline-sa@project.iam.gserviceaccount.com'
      - uses: hashicorp/setup-terraform@v3
      - run: ./scripts/terraform_plan.sh -e staging -a apply -y
```

Enable the Workload Identity Federation module with `enable_github_actions_federation = true` in the IAM module configuration.

## Contributing

1. Create a feature branch from `main`
2. Make changes to the relevant module
3. Test with `terraform plan -e dev`
4. Submit a PR with plan output in the description

## License

This is a portfolio project. Free to use and modify for learning purposes.
