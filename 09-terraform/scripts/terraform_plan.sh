#!/usr/bin/env bash
# ==============================================================================
# Terraform Plan Script — CI-Friendly Plan & Apply
# ==============================================================================
# This script provides a consistent way to run Terraform commands across
# environments. Designed for both local development and CI/CD pipelines.
#
# Usage:
#   ./scripts/terraform_plan.sh                  # Plan dev (default)
#   ./scripts/terraform_plan.sh -e staging       # Plan staging
#   ./scripts/terraform_plan.sh -e prod -a apply  # Apply prod
#   ./scripts/terraform_plan.sh -h               # Show help
#
# Environment Variables (override defaults):
#   TF_VAR_project_id       - GCP project ID (required)
#   TF_VAR_project_number   - GCP project number (optional, required for VPC SC)
#   TF_IN_AUTOMATION        - Set to "true" to disable interactive prompts
# ==============================================================================

set -euo pipefail

# ── Default Values ─────────────────────────────────────────────────────────────

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEFAULT_ENV="dev"
DEFAULT_ACTION="plan"

# ── Color Output ───────────────────────────────────────────────────────────────

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info()  { echo -e "${CYAN}[INFO]${NC}  $1"; }
pass()  { echo -e "${GREEN}[PASS]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
fail()  { echo -e "${RED}[FAIL]${NC} $1"; exit 1; }

# ── Help ───────────────────────────────────────────────────────────────────────

show_help() {
  cat << 'EOF'
Usage: ./scripts/terraform_plan.sh [OPTIONS]

Options:
  -e, --environment ENV   Target environment: dev, staging, prod (default: dev)
  -a, --action ACTION     Terraform action: plan, apply, destroy (default: plan)
  -d, --destroy           Shortcut for --action destroy
  -y, --auto-approve      Skip approval prompts (auto for CI)
  -h, --help              Show this help message

Examples:
  ./scripts/terraform_plan.sh                          # Plan dev
  ./scripts/terraform_plan.sh -e staging                # Plan staging
  ./scripts/terraform_plan.sh -e prod -a apply -y      # Apply prod (auto-approve)
EOF
}

# ── Parse Arguments ───────────────────────────────────────────────────────────

ENVIRONMENT="${DEFAULT_ENV}"
ACTION="${DEFAULT_ACTION}"
AUTO_APPROVE=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    -e|--environment)
      ENVIRONMENT="$2"
      shift 2
      ;;
    -a|--action)
      ACTION="$2"
      shift 2
      ;;
    -d|--destroy)
      ACTION="destroy"
      shift
      ;;
    -y|--auto-approve)
      AUTO_APPROVE=true
      shift
      ;;
    -h|--help)
      show_help
      exit 0
      ;;
    *)
      fail "Unknown option: $1. Use -h for help."
      ;;
  esac
done

# ── Validate Input ─────────────────────────────────────────────────────────────

case "${ENVIRONMENT}" in
  dev|staging|prod) ;;
  *) fail "Invalid environment: ${ENVIRONMENT}. Must be: dev, staging, prod." ;;
esac

case "${ACTION}" in
  plan|apply|destroy) ;;
  *) fail "Invalid action: ${ACTION}. Must be: plan, apply, destroy." ;;
esac

# ── Detect CI Mode ─────────────────────────────────────────────────────────────

if [[ "${TF_IN_AUTOMATION:-false}" == "true" ]]; then
  AUTO_APPROVE=true
  info "Detected CI/CD environment — auto-approve enabled."
fi

if [[ "${ACTION}" == "apply" && "${AUTO_APPROVE}" == "false" ]]; then
  warn "Running apply without auto-approve. Use -y for unattended execution."
fi

# ── Validate Prerequisites ────────────────────────────────────────────────────

info "Environment: ${ENVIRONMENT}"
info "Action:      ${ACTION}"

if ! command -v terraform &> /dev/null; then
  fail "Terraform is not installed. Install from: https://developer.hashicorp.com/terraform/install"
fi

# Check for required Terraform variables
if [[ -z "${TF_VAR_project_id:-}" ]]; then
  warn "TF_VAR_project_id is not set."
  warn "Set it with: export TF_VAR_project_id=\"your-project-id\""
  warn "Or create a terraform.tfvars file in the environment directory."
fi

# ── Navigate to Environment Directory ──────────────────────────────────────────

ENV_DIR="${ROOT_DIR}/environments/${ENVIRONMENT}"

if [[ ! -d "${ENV_DIR}" ]]; then
  fail "Environment directory not found: ${ENV_DIR}"
fi

cd "${ENV_DIR}"

info "Working directory: ${ENV_DIR}"

# ── Terraform Init ─────────────────────────────────────────────────────────────

info "Initializing Terraform..."

terraform init \
  -input=false \
  -upgrade=false \
  -reconfigure

pass "Terraform initialized."

# ── Terraform Workspace (Optional) ─────────────────────────────────────────────
# Uncomment if using workspaces within an environment:
#
# WORKSPACE="${ENVIRONMENT}"
# if [[ "$(terraform workspace show)" != "${WORKSPACE}" ]]; then
#   terraform workspace select "${WORKSPACE}" 2>/dev/null || terraform workspace new "${WORKSPACE}"
# fi

# ── Terraform Plan ─────────────────────────────────────────────────────────────

if [[ "${ACTION}" == "plan" ]]; then
  info "Running terraform plan for ${ENVIRONMENT}..."

  PLAN_FILE="${ROOT_DIR}/plans/${ENVIRONMENT}-$(date +%Y%m%d-%H%M%S).tfplan"
  mkdir -p "${ROOT_DIR}/plans"

  terraform plan \
    -input=false \
    -detailed-exitcode \
    -out="${PLAN_FILE}" \
    -var-file="${ROOT_DIR}/terraform.tfvars" \
    2>&1 | tee /dev/null

  EXIT_CODE=$?

  case ${EXIT_CODE} in
    0)
      pass "No changes detected for ${ENVIRONMENT}."
      ;;
    2)
      pass "Plan saved to: ${PLAN_FILE}"
      info "Review the plan, then apply with:"
      info "  ./scripts/terraform_plan.sh -e ${ENVIRONMENT} -a apply"
      ;;
    *)
      fail "Plan failed with exit code ${EXIT_CODE}."
      ;;
  esac

# ── Terraform Apply ────────────────────────────────────────────────────────────
elif [[ "${ACTION}" == "apply" ]]; then
  LATEST_PLAN=$(ls -t "${ROOT_DIR}"/plans/${ENVIRONMENT}-*.tfplan 2>/dev/null | head -1)

  if [[ -n "${LATEST_PLAN}" ]]; then
    info "Applying saved plan: ${LATEST_PLAN}"

    APPLY_ARGS=("-input=false")
    ${AUTO_APPROVE} && APPLY_ARGS+=("-auto-approve")

    terraform apply "${APPLY_ARGS[@]}" "${LATEST_PLAN}"

    pass "Apply completed for ${ENVIRONMENT}."
  else
    info "No saved plan found. Running plan + apply in one step."

    APPLY_ARGS=("-input=false")
    ${AUTO_APPROVE} && APPLY_ARGS+=("-auto-approve")

    terraform apply "${APPLY_ARGS[@]}"

    pass "Direct apply completed for ${ENVIRONMENT}."
  fi

# ── Terraform Destroy ──────────────────────────────────────────────────────────
elif [[ "${ACTION}" == "destroy" ]]; then
  warn "You are about to DESTROY all resources in ${ENVIRONMENT}."
  warn "This action is IRREVERSIBLE."

  DESTROY_ARGS=("-input=false")
  ${AUTO_APPROVE} && DESTROY_ARGS+=("-auto-approve")

  if ${AUTO_APPROVE}; then
    info "Auto-approve enabled. Proceeding with destroy..."
  fi

  terraform destroy "${DESTROY_ARGS[@]}"

  pass "Destroy completed for ${ENVIRONMENT}."

fi

# ── Output Summary ─────────────────────────────────────────────────────────────

echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║         Terraform Operation Complete                         ║"
echo "╠══════════════════════════════════════════════════════════════╣"
echo "║  Environment:  ${ENVIRONMENT}"
echo "║  Action:       ${ACTION}"
echo "║  Directory:    ${ENV_DIR}"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

# ── Unset variables to avoid leakage ──────────────────────────────────────────

unset ROOT_DIR DEFAULT_ENV DEFAULT_ACTION
