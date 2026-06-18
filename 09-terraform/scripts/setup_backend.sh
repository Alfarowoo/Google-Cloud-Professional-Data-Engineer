#!/usr/bin/env bash
# ==============================================================================
# Setup Backend — Create GCS Bucket for Remote Terraform State
# ==============================================================================
# This script creates a GCS bucket for storing Terraform state remotely and
# optionally enables versioning and object lifecycle management.
#
# Usage:
#   ./scripts/setup_backend.sh                         # Uses defaults
#   ./scripts/setup_backend.sh -p my-project -b my-state-bucket
#
# Prerequisites:
#   - gcloud CLI installed and authenticated
#   - GCP project exists and billing is enabled
#   - Required roles: roles/storage.admin
# ==============================================================================

set -euo pipefail

# ── Default Values ─────────────────────────────────────────────────────────────

DEFAULT_PROJECT="your-gcp-project-id"
DEFAULT_BUCKET="gcp-de-terraform-state"
DEFAULT_REGION="us-central1"
DEFAULT_PREFIX="environments"

# ── Color Output ───────────────────────────────────────────────────────────────

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

info()  { echo -e "${CYAN}[INFO]${NC}  $1"; }
pass()  { echo -e "${GREEN}[PASS]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
fail()  { echo -e "${RED}[FAIL]${NC} $1"; exit 1; }

# ── Parse Arguments ────────────────────────────────────────────────────────────

PROJECT="${DEFAULT_PROJECT}"
BUCKET="${DEFAULT_BUCKET}"
REGION="${DEFAULT_REGION}"

while getopts "p:b:r:h" opt; do
  case $opt in
    p) PROJECT="$OPTARG" ;;
    b) BUCKET="$OPTARG" ;;
    r) REGION="$OPTARG" ;;
    h)
      echo "Usage: $0 [-p project_id] [-b bucket_name] [-r region]"
      echo ""
      echo "Options:"
      echo "  -p  GCP project ID (default: ${DEFAULT_PROJECT})"
      echo "  -b  GCS bucket name (default: ${DEFAULT_BUCKET})"
      echo "  -r  GCS bucket region (default: ${DEFAULT_REGION})"
      echo "  -h  Show this help message"
      exit 0
      ;;
    *) fail "Invalid option. Use -h for help." ;;
  esac
done

# ── Prerequisites Check ────────────────────────────────────────────────────────

info "Checking prerequisites..."

# Check gcloud
if ! command -v gcloud &> /dev/null; then
  fail "gcloud CLI is not installed. Install from: https://cloud.google.com/sdk/docs/install"
fi

# Check authentication
if ! gcloud auth print-access-token &> /dev/null; then
  fail "Not authenticated. Run: gcloud auth login"
fi

# Check project
if ! gcloud projects describe "${PROJECT}" &> /dev/null 2>&1; then
  fail "Project '${PROJECT}' not found or not accessible."
fi

pass "All prerequisites satisfied."

# ── Create State Bucket ────────────────────────────────────────────────────────

info "Creating GCS bucket '${BUCKET}' for Terraform state..."

# Check if bucket already exists
if gsutil ls "gs://${BUCKET}" &> /dev/null 2>&1; then
  warn "Bucket '${BUCKET}' already exists. Skipping creation."
else
  gcloud storage buckets create "gs://${BUCKET}" \
    --project="${PROJECT}" \
    --location="${REGION}" \
    --uniform-bucket-level-access \
    --public-access-prevention

  pass "Bucket '${BUCKET}' created successfully."
fi

# ── Enable Versioning ──────────────────────────────────────────────────────────

info "Enabling object versioning for state history..."

gcloud storage buckets update "gs://${BUCKET}" --versioning

pass "Versioning enabled."

# ── Set Lifecycle Policy ───────────────────────────────────────────────────────

info "Setting lifecycle policy (delete noncurrent state after 90 days)..."

cat > /tmp/state-lifecycle.json << 'EOF'
{
  "lifecycle": {
    "rule": [
      {
        "action": {"type": "Delete"},
        "condition": {
          "daysSinceNoncurrentTime": 90,
          "numNewerVersions": 3
        }
      }
    ]
  }
}
EOF

gcloud storage buckets update "gs://${BUCKET}" --lifecycle-file=/tmp/state-lifecycle.json
rm -f /tmp/state-lifecycle.json

pass "Lifecycle policy applied."

# ── Create Environment State Prefixes ──────────────────────────────────────────

info "Creating environment state prefixes..."
info "  - gs://${BUCKET}/${DEFAULT_PREFIX}/dev/"
info "  - gs://${BUCKET}/${DEFAULT_PREFIX}/staging/"
info "  - gs://${BUCKET}/${DEFAULT_PREFIX}/prod/"

# GCS doesn't require directory creation, but we create a .gitkeep for clarity
for env in dev staging prod; do
  echo "" | gcloud storage cp - "gs://${BUCKET}/${DEFAULT_PREFIX}/${env}/.init-complete" &> /dev/null
done

pass "State prefixes initialized."

# ── Grant Access to Terraform SA (if applicable) ──────────────────────────────

if [[ -n "${TF_SERVICE_ACCOUNT:-}" ]]; then
  info "Granting storage access to Terraform service account..."
  gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
    --member="serviceAccount:${TF_SERVICE_ACCOUNT}" \
    --role="roles/storage.objectAdmin"
  pass "Service account access granted."
fi

# ── Summary ────────────────────────────────────────────────────────────────────

echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║         Terraform Backend Setup Complete                     ║"
echo "╠══════════════════════════════════════════════════════════════╣"
echo "║  Bucket:    gs://${BUCKET}"
echo "║  Project:   ${PROJECT}"
echo "║  Region:    ${REGION}"
echo "║  Prefixes:  ${DEFAULT_PREFIX}/{dev,staging,prod}"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
echo "Next steps:"
echo "  1. Update backend configuration in environments/{env}/main.tf"
echo "  2. Run: terraform init"
echo "  3. Run: terraform plan"
echo ""

# ── Unset defaults ─────────────────────────────────────────────────────────────

unset DEFAULT_PROJECT DEFAULT_BUCKET DEFAULT_REGION DEFAULT_PREFIX
