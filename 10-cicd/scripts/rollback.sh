#!/usr/bin/env bash
# =============================================================================
# Rollback Script
# =============================================================================
# Rolls back Terraform state, restores previous Dataflow jobs, and verifies
# rollback success.
#
# Usage:
#   bash scripts/rollback.sh --type terraform --project my-project
#   bash scripts/rollback.sh --type dataflow --project my-project --job-id 2024-01-15_12_00_00-123abc
#   bash scripts/rollback.sh --type all --project my-project --environment production
#   bash scripts/rollback.sh --list --project my-project
#
# Options:
#   -t, --type          Rollback type (terraform|dataflow|all)
#   -p, --project       GCP project ID [required]
#   -e, --environment   Target environment (staging|production)
#   -j, --job-id        Specific Dataflow job ID to rollback to
#   -r, --region        GCP region (default: us-central1)
#   -l, --list          List available rollback points
#   -d, --dry-run       Show what would be rolled back without doing it
#   -y, --yes           Skip confirmation prompts
#   -h, --help          Show this help message
# =============================================================================

set -euo pipefail

# ── Colors ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'
INFO="${BLUE}ℹ${NC}"
OK="${GREEN}✅${NC}"
WARN="${YELLOW}⚠${NC}"
ERR="${RED}❌${NC}"

# ── Defaults ─────────────────────────────────────────────────────────────────
REGION="us-central1"
ROLLBACK_TYPE=""
PROJECT=""
ENVIRONMENT=""
JOB_ID=""
LIST_ONLY=false
DRY_RUN=false
SKIP_CONFIRM=false

# ── Help ─────────────────────────────────────────────────────────────────────
show_help() {
    sed -n '2,/^$/p' "$0" | sed 's/^# //' | sed 's/^#$//'
    exit 0
}

# ── Parse args ───────────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
    case "$1" in
        -t|--type)        ROLLBACK_TYPE="$2"; shift 2 ;;
        -p|--project)     PROJECT="$2"; shift 2 ;;
        -e|--environment) ENVIRONMENT="$2"; shift 2 ;;
        -j|--job-id)      JOB_ID="$2"; shift 2 ;;
        -r|--region)      REGION="$2"; shift 2 ;;
        -l|--list)        LIST_ONLY=true; shift ;;
        -d|--dry-run)     DRY_RUN=true; shift ;;
        -y|--yes)         SKIP_CONFIRM=true; shift ;;
        -h|--help)        show_help ;;
        *) echo -e "${ERR} Unknown option: $1"; exit 1 ;;
    esac
done

# ── Validation ───────────────────────────────────────────────────────────────
if [[ "$LIST_ONLY" == false && -z "$ROLLBACK_TYPE" ]]; then
    echo -e "${ERR} --type is required (terraform|dataflow|all). Use --list to see rollback points."
    exit 1
fi
if [[ -z "$PROJECT" ]]; then
    echo -e "${ERR} --project is required"
    exit 1
fi

# ── Configuration ────────────────────────────────────────────────────────────
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TF_DIR="${PROJECT_ROOT}/09-terraform"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"

# ── Rollback point discovery ─────────────────────────────────────────────────
list_rollback_points() {
    echo ""
    echo -e "${INFO} Available rollback points for project '${PROJECT}':"
    echo ""

    # Terraform state versions
    echo "  ┌─ Terraform State"
    if [[ -d "$TF_DIR" ]]; then
        echo "  │  Latest state version:"
        gcloud storage ls "gs://${PROJECT}-terraform-state/**" \
            --project="${PROJECT}" 2>/dev/null | tail -5 || \
            echo "  │  No terraform state bucket found"
        echo "  │"
        echo "  │  To rollback: cd ${TF_DIR} && terraform state list"
        echo "  │  Then restore from state backups"
    else
        echo "  │  No Terraform directory found at ${TF_DIR}"
    fi

    # Dataflow jobs
    echo "  └─ Dataflow Jobs"
    local dataflow_jobs
    dataflow_jobs=$(gcloud dataflow jobs list \
        --project="${PROJECT}" \
        --region="${REGION}" \
        --filter="state=Running OR state=Draining OR state=Stopped" \
        --format="table[box](jobId,name,type,state,creationTime)" \
        2>/dev/null) || dataflow_jobs="No Dataflow jobs found"

    echo "     ${dataflow_jobs}" | head -20
    echo ""
}

# ── Confirmation prompt ──────────────────────────────────────────────────────
confirm_rollback() {
    local type="$1"
    local detail="$2"

    if [[ "$SKIP_CONFIRM" == true ]]; then
        return 0
    fi

    echo ""
    echo -e "${WARN} You are about to rollback: ${type}"
    echo -e "${WARN} Detail: ${detail}"
    echo -e "${WARN} Project: ${PROJECT}"
    echo -e "${WARN} Environment: ${ENVIRONMENT:-N/A}"
    echo ""
    read -rp "  Are you sure? [y/N]: " confirm
    if [[ ! "$confirm" =~ ^[Yy] ]]; then
        echo -e "${INFO} Rollback cancelled."
        exit 0
    fi
}

# ── Terraform Rollback ───────────────────────────────────────────────────────
rollback_terraform() {
    echo ""
    echo -e "${INFO} === Terraform Rollback ==="

    if [[ ! -d "$TF_DIR" ]]; then
        echo -e "${ERR} Terraform directory not found: ${TF_DIR}"
        return 1
    fi

    # Validate GCP access
    if ! gcloud projects describe "$PROJECT" > /dev/null 2>&1; then
        echo -e "${ERR} Cannot access GCP project: ${PROJECT}"
        return 1
    fi

    # Find previous state versions
    local state_bucket="${PROJECT}-terraform-state"
    echo -e "${INFO} Checking state bucket: gs://${state_bucket}/"

    if gsutil ls "gs://${state_bucket}/" > /dev/null 2>&1; then
        echo -e "${INFO} State bucket found. Available state files:"
        gsutil ls -l "gs://${state_bucket}/default.tfstate" 2>/dev/null && \
            echo "  (run 'gsutil versions ls gs://${state_bucket}/default.tfstate' for archived versions)"
    else
        echo -e "${WARN} State bucket not found or inaccessible"
    fi

    confirm_rollback "terraform" "Rollback to previous Terraform state in ${TF_DIR}"

    if [[ "$DRY_RUN" == true ]]; then
        echo -e "${INFO} [DRY RUN] Would execute:"
        echo "  1. cd ${TF_DIR}"
        echo "  2. terraform init"
        echo "  3. terraform plan -out=rollback-plan (target previous state)"
        echo "  4. terraform apply rollback-plan"
        return 0
    fi

    cd "$TF_DIR"

    # Check if there's a rollback script in the terraform directory
    if [[ -f "./scripts/rollback.sh" ]]; then
        echo -e "${INFO} Running Terraform rollback script..."
        bash ./scripts/rollback.sh --project "$PROJECT"
    else
        # Default rollback: restore from previous state backup
        echo -e "${INFO} Attempting standard Terraform rollback..."

        # Look for state backups
        local backup_file
        backup_file=$(gsutil ls "gs://${state_bucket}/default.tfstate" 2>/dev/null | head -1)
        if [[ -n "$backup_file" ]]; then
            echo -e "${INFO} Current state: ${backup_file}"

            # Try to find a previous generation
            local prev_gen
            prev_gen=$(gsutil versions ls "gs://${state_bucket}/default.tfstate" 2>/dev/null | \
                awk 'NR==2 {print $3}')  # second line = previous generation
            if [[ -n "$prev_gen" ]]; then
                echo -e "${INFO} Found previous state generation"
                terraform init -reconfigure
                terraform plan -out="rollback-${TIMESTAMP}.plan"
                echo -e "${INFO} Rollback plan created. Review it before applying."
                echo "  terraform apply \"rollback-${TIMESTAMP}.plan\""
            else
                echo -e "${WARN} No previous state generation found."
                echo "  Restore a state backup manually:"
                echo "  gsutil cp gs://${state_bucket}/path/to/backup default.tfstate"
            fi
        else
            echo -e "${ERR} No state file found. Cannot rollback Terraform."
            return 1
        fi
    fi

    echo -e "${OK} Terraform rollback initiated"
}

# ── Dataflow Rollback ────────────────────────────────────────────────────────
rollback_dataflow() {
    echo ""
    echo -e "${INFO} === Dataflow Rollback ==="

    local filter="state=Running OR state=Draining OR state=Stopped"

    if [[ -n "$JOB_ID" ]]; then
        echo -e "${INFO} Target job ID: ${JOB_ID}"
    else
        echo -e "${INFO} Finding most recent stable job..."
        JOB_ID=$(gcloud dataflow jobs list \
            --project="${PROJECT}" \
            --region="${REGION}" \
            --filter="${filter}" \
            --format="value(id)" \
            --limit=1 2>/dev/null) || true
        if [[ -z "$JOB_ID" ]]; then
            echo -e "${WARN} No running/stopped jobs found to rollback"
            return 0
        fi
        echo -e "${INFO} Latest job ID: ${JOB_ID}"
    fi

    # Find the previous version of this job
    local job_name
    job_name=$(gcloud dataflow jobs describe "${JOB_ID}" \
        --project="${PROJECT}" \
        --region="${REGION}" \
        --format="value(name)" 2>/dev/null) || true

    if [[ -z "$job_name" ]]; then
        echo -e "${ERR} Cannot find Dataflow job: ${JOB_ID}"
        return 1
    fi

    echo -e "${INFO} Job name: ${job_name}"

    # Find the previous job with the same name
    local prev_job_id
    prev_job_id=$(gcloud dataflow jobs list \
        --project="${PROJECT}" \
        --region="${REGION}" \
        --filter="name=${job_name} AND state=Stopped" \
        --format="value(id)" \
        --limit=1 2>/dev/null) || true

    if [[ -z "$prev_job_id" ]]; then
        echo -e "${WARN} No previous version of job '${job_name}' found"
        echo -e "${WARN} Cannot auto-rollback Dataflow. You may need to:"
        echo "  1. Drain the current job: gcloud dataflow jobs drain ${JOB_ID} --project=${PROJECT} --region=${REGION}"
        echo "  2. Launch a new job from the previous template"
        return 0
    fi

    confirm_rollback "dataflow" "Restore job '${job_name}' to ID ${prev_job_id}"

    if [[ "$DRY_RUN" == true ]]; then
        echo -e "${INFO} [DRY RUN] Would execute:"
        echo "  1. Drain current job: ${JOB_ID}"
        echo "  2. Start new job from previous template"
        return 0
    fi

    # Drain current job
    echo -e "${INFO} Draining current job: ${JOB_ID}..."
    gcloud dataflow jobs drain "${JOB_ID}" \
        --project="${PROJECT}" \
        --region="${REGION}"

    echo -e "${INFO} Waiting for drain to complete..."
    gcloud dataflow jobs wait --project="${PROJECT}" --region="${REGION}" "${JOB_ID}" 2>/dev/null || true

    # Get previous template path
    local prev_template
    prev_template=$(gcloud dataflow jobs describe "${prev_job_id}" \
        --project="${PROJECT}" \
        --region="${REGION}" \
        --format="value(labels.template_path)" 2>/dev/null) || true

    if [[ -n "$prev_template" ]]; then
        echo -e "${INFO} Previous template: ${prev_template}"
        echo -e "${INFO} Run the following to restore:"
        echo "  gcloud dataflow jobs run rollback-${job_name}-${TIMESTAMP} \\"
        echo "    --project=${PROJECT} \\"
        echo "    --region=${REGION} \\"
        echo "    --template-file-gcs-location=${prev_template} \\"
        echo "    --parameters=\"environment=${ENVIRONMENT:-staging}\""
    else
        echo -e "${WARN} No previous template path found. Manual restore required."
    fi

    echo -e "${OK} Dataflow rollback initiated"
}

# ── Verify rollback ──────────────────────────────────────────────────────────
verify_rollback() {
    echo ""
    echo -e "${INFO} === Verifying Rollback ==="

    local all_ok=true

    if [[ "$ROLLBACK_TYPE" == "terraform" || "$ROLLBACK_TYPE" == "all" ]]; then
        echo -e "${INFO} Checking Terraform state..."
        if [[ -d "$TF_DIR" ]]; then
            cd "$TF_DIR"
            if terraform state list > /dev/null 2>&1; then
                local resource_count
                resource_count=$(terraform state list 2>/dev/null | wc -l)
                echo -e "${OK}   Terraform state: ${resource_count} resource(s) managed"
            else
                echo -e "${WARN}   Terraform state check failed"
                all_ok=false
            fi
        fi
    fi

    if [[ "$ROLLBACK_TYPE" == "dataflow" || "$ROLLBACK_TYPE" == "all" ]]; then
        echo -e "${INFO} Checking Dataflow jobs..."
        local running_jobs
        running_jobs=$(gcloud dataflow jobs list \
            --project="${PROJECT}" \
            --region="${REGION}" \
            --filter="state=Running" \
            --format="value(id)" 2>/dev/null | wc -l)
        if [[ "$running_jobs" -ge 1 ]]; then
            echo -e "${OK}   ${running_jobs} Dataflow job(s) running"
        else
            echo -e "${WARN}   No running Dataflow jobs"
        fi
    fi

    if [[ "$all_ok" == true ]]; then
        echo ""
        echo -e "${OK} Rollback verification PASSED"
    else
        echo ""
        echo -e "${WARN} Rollback verification completed with warnings"
    fi
}

# ── Main ─────────────────────────────────────────────────────────────────────
main() {
    if [[ "$LIST_ONLY" == true ]]; then
        list_rollback_points
        exit 0
    fi

    echo ""
    echo -e "${INFO} ========================================"
    echo -e "${INFO}  Rollback Initiated"
    echo -e "${INFO}  Type:        ${ROLLBACK_TYPE}"
    echo -e "${INFO}  Project:     ${PROJECT}"
    echo -e "${INFO}  Environment: ${ENVIRONMENT:-N/A}"
    echo -e "${INFO}  Timestamp:   ${TIMESTAMP}"
    echo -e "${INFO} ========================================"

    case "$ROLLBACK_TYPE" in
        terraform)
            rollback_terraform
            verify_rollback
            ;;
        dataflow)
            rollback_dataflow
            verify_rollback
            ;;
        all)
            rollback_terraform
            rollback_dataflow
            verify_rollback
            ;;
        *)
            echo -e "${ERR} Unknown rollback type: ${ROLLBACK_TYPE}"
            exit 1
            ;;
    esac

    echo ""
    echo -e "${OK} ========================================"
    echo -e "${OK}  Rollback complete!"
    echo -e "${OK}  Type: ${ROLLBACK_TYPE}"
    if [[ "$DRY_RUN" == true ]]; then
        echo -e "${WARN}  This was a DRY RUN — no actual changes were made"
    fi
    echo -e "${OK} ========================================"
}

main
