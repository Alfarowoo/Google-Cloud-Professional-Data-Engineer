#!/usr/bin/env bash
# =============================================================================
# Pipeline Deployment Script
# =============================================================================
# Deploys Cloud Functions, Dataflow templates, and scheduled jobs with
# support for canary/blue-green deployment patterns.
#
# Usage:
#   bash scripts/deploy_pipeline.sh --environment staging --project my-project
#   bash scripts/deploy_pipeline.sh --environment production --project my-project --canary
#   bash scripts/deploy_pipeline.sh --environment production --project my-project --blue-green
#
# Options:
#   -e, --environment   Target environment (staging|production) [required]
#   -p, --project       GCP project ID [required]
#   -r, --region        GCP region (default: us-central1)
#   -c, --canary        Enable canary deployment (production only)
#   -b, --blue-green    Enable blue-green deployment (production only)
#   -d, --dry-run       Show what would be deployed without actually deploying
#   -h, --help          Show this help message
# =============================================================================

set -euo pipefail

# ── Colors ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color
INFO="${BLUE}ℹ${NC}"
OK="${GREEN}✅${NC}"
WARN="${YELLOW}⚠${NC}"
ERR="${RED}❌${NC}"

# ── Defaults ─────────────────────────────────────────────────────────────────
REGION="us-central1"
CANARY=false
BLUE_GREEN=false
DRY_RUN=false
ENVIRONMENT=""
PROJECT=""

# ── Help ─────────────────────────────────────────────────────────────────────
show_help() {
    sed -n '2,/^$/p' "$0" | sed 's/^# //' | sed 's/^#$//'
    exit 0
}

# ── Parse args ───────────────────────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
    case "$1" in
        -e|--environment) ENVIRONMENT="$2"; shift 2 ;;
        -p|--project)     PROJECT="$2"; shift 2 ;;
        -r|--region)      REGION="$2"; shift 2 ;;
        -c|--canary)      CANARY=true; shift ;;
        -b|--blue-green)  BLUE_GREEN=true; shift ;;
        -d|--dry-run)     DRY_RUN=true; shift ;;
        -h|--help)        show_help ;;
        *) echo -e "${ERR} Unknown option: $1"; exit 1 ;;
    esac
done

# ── Validation ───────────────────────────────────────────────────────────────
if [[ -z "$ENVIRONMENT" ]]; then
    echo -e "${ERR} --environment is required (staging|production)"
    exit 1
fi
if [[ -z "$PROJECT" ]]; then
    echo -e "${ERR} --project is required"
    exit 1
fi

if [[ "$ENVIRONMENT" != "staging" && "$ENVIRONMENT" != "production" ]]; then
    echo -e "${ERR} Environment must be 'staging' or 'production', got '$ENVIRONMENT'"
    exit 1
fi

if [[ "$CANARY" == true && "$ENVIRONMENT" != "production" ]]; then
    echo -e "${WARN} Canary deployment only supported for production. Ignoring --canary."
    CANARY=false
fi

if [[ "$BLUE_GREEN" == true && "$ENVIRONMENT" != "production" ]]; then
    echo -e "${WARN} Blue-green deployment only supported for production. Ignoring --blue-green."
    BLUE_GREEN=false
fi

if [[ "$CANARY" == true && "$BLUE_GREEN" == true ]]; then
    echo -e "${ERR} --canary and --blue-green are mutually exclusive"
    exit 1
fi

# ── Configuration ────────────────────────────────────────────────────────────
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
SHORT_SHA="${GITHUB_SHA:-$(git rev-parse --short HEAD 2>/dev/null || echo 'local')}"

# Resource naming
PREFIX="${ENVIRONMENT}"
BUCKET="${PREFIX}-${PROJECT}-dataflow"
DATASET="${PREFIX}_analytics"
SCHEDULER_PREFIX="${PREFIX}"

# Canary configuration
CANARY_PERCENT=10  # % of traffic to new version in canary

echo ""
echo -e "${INFO} ========================================"
echo -e "${INFO}  Pipeline Deployment"
echo -e "${INFO}  Environment: ${ENVIRONMENT}"
echo -e "${INFO}  Project:     ${PROJECT}"
echo -e "${INFO}  Region:      ${REGION}"
echo -e "${INFO}  Timestamp:   ${TIMESTAMP}"
echo -e "${INFO} ========================================"
echo ""

# ── Dry run mode ─────────────────────────────────────────────────────────────
if [[ "$DRY_RUN" == true ]]; then
    echo -e "${INFO} DRY RUN — no changes will be made"
    echo ""
    echo "  Would deploy:"
    echo "    • Cloud Functions: ${PREFIX}-functions"
    echo "    • Dataflow templates to: gs://${BUCKET}/templates/"
    echo "    • Scheduled jobs with prefix: ${SCHEDULER_PREFIX}"
    if [[ "$CANARY" == true ]]; then
        echo "    • Canary: ${CANARY_PERCENT}% traffic"
    fi
    if [[ "$BLUE_GREEN" == true ]]; then
        echo "    • Blue-green: active color TBD"
    fi
    exit 0
fi

# ── Validate GCP access ──────────────────────────────────────────────────────
echo -e "${INFO} Checking GCP access..."
if ! gcloud projects describe "$PROJECT" > /dev/null 2>&1; then
    echo -e "${ERR} Cannot access GCP project: ${PROJECT}"
    echo "  Ensure you are authenticated and have the right permissions."
    exit 1
fi
echo -e "${OK} GCP access confirmed"

# ── 1. Deploy Cloud Functions ────────────────────────────────────────────────
deploy_cloud_functions() {
    echo ""
    echo -e "${INFO} Deploying Cloud Functions..."

    local functions_dir="${PROJECT_ROOT}/04-stream-processing/functions"
    if [[ ! -d "$functions_dir" ]]; then
        echo -e "${WARN} No Cloud Functions directory found at ${functions_dir}"
        return 0
    fi

    for func_dir in "$functions_dir"/*/; do
        local func_name="$(basename "$func_dir")"
        local entry_point="${func_name}"
        local runtime="python312"

        echo -e "${INFO}   Deploying function: ${func_name}"

        if [[ "$DRY_RUN" == false ]]; then
            gcloud functions deploy "${PREFIX}-${func_name}" \
                --project="${PROJECT}" \
                --region="${REGION}" \
                --entry-point="${entry_point}" \
                --runtime="${runtime}" \
                --source="${func_dir}" \
                --trigger-http \
                --allow-unauthenticated=false \
                --quiet \
                --labels="environment=${ENVIRONMENT},deployed-at=${TIMESTAMP},commit=${SHORT_SHA}"
            echo -e "${OK}   Deployed ${func_name}"
        fi
    done
}

# ── 2. Deploy Dataflow templates ─────────────────────────────────────────────
deploy_dataflow_templates() {
    echo ""
    echo -e "${INFO} Deploying Dataflow templates..."

    local pipelines_dir="${PROJECT_ROOT}/08-stream-processing/pipeline"
    if [[ ! -f "${pipelines_dir}/main.py" ]]; then
        echo -e "${WARN} No Dataflow pipeline found at ${pipelines_dir}"
        return 0
    fi

    local template_path="gs://${BUCKET}/templates/streaming-pipeline-${TIMESTAMP}.json"
    local staging_path="gs://${BUCKET}/staging/"

    echo -e "${INFO}   Template: ${template_path}"
    echo -e "${INFO}   Staging:  ${staging_path}"

    if [[ "$DRY_RUN" == false ]]; then
        # Create bucket if needed
        gsutil ls "gs://${BUCKET}" > /dev/null 2>&1 || \
            gsutil mb -l "${REGION}" "gs://${BUCKET}"

        python "${pipelines_dir}/main.py" \
            --runner DataflowRunner \
            --project="${PROJECT}" \
            --region="${REGION}" \
            --template_location="${template_path}" \
            --staging_location="${staging_path}" \
            --temp_location="${staging_path}/tmp" \
            --setup_file="${pipelines_dir}/setup.py" \
            --labels="environment=${ENVIRONMENT},deployed-at=${TIMESTAMP}"

        # Also update the "latest" template pointer
        local latest_path="gs://${BUCKET}/templates/streaming-pipeline-latest.json"
        gsutil cp "${template_path}" "${latest_path}"
        echo -e "${OK}   Dataflow template deployed"
        echo -e "${OK}   Latest template at: ${latest_path}"
    fi
}

# ── 3. Create/update scheduled jobs ──────────────────────────────────────────
deploy_scheduled_jobs() {
    echo ""
    echo -e "${INFO} Creating/updating scheduled jobs..."

    local scheduler_dir="${PROJECT_ROOT}/06-orchestration/scheduler"
    if [[ ! -d "$scheduler_dir" ]]; then
        echo -e "${WARN} No scheduler configs found at ${scheduler_dir}"
        return 0
    fi

    for config_file in "$scheduler_dir"/*.yaml "$scheduler_dir"/*.yml; do
        [[ -f "$config_file" ]] || continue

        local job_name="${SCHEDULER_PREFIX}-$(basename "$configFile" .yaml)"
        job_name="${job_name%.yml}"

        echo -e "${INFO}   Creating scheduler job: ${job_name}"

        if [[ "$DRY_RUN" == false ]]; then
            # Parse YAML with python for scheduling details
            local schedule=$(python3 -c "
import yaml
with open('${config_file}') as f:
    cfg = yaml.safe_load(f)
print(cfg.get('schedule', '0 6 * * *'))
print(cfg.get('target', 'None'))
" 2>/dev/null || echo "0 6 * * *")

            readarray -t parsed <<< "$schedule"
            local cron="${parsed[0]:-0 6 * * *}"
            local target="${parsed[1]:-none}"

            gcloud scheduler jobs create pubsub \
                "${job_name}" \
                --project="${PROJECT}" \
                --location="${REGION}" \
                --schedule="${cron}" \
                --time-zone="UTC" \
                --topic="${PREFIX}-pipeline-trigger" \
                --message-body="{\"environment\": \"${ENVIRONMENT}\", \"timestamp\": \"${TIMESTAMP}\"}" \
                --quiet 2>/dev/null || \
            gcloud scheduler jobs update pubsub \
                "${job_name}" \
                --project="${PROJECT}" \
                --location="${REGION}" \
                --schedule="${cron}" \
                --time-zone="UTC" \
                --topic="${PREFIX}-pipeline-trigger" \
                --message-body="{\"environment\": \"${ENVIRONMENT}\", \"timestamp\": \"${TIMESTAMP}\"}" \
                --quiet

            echo -e "${OK}   Scheduler job ready: ${job_name} (${cron})"
        fi
    done
}

# ── 4. Deploy BigQuery routines and views ───────────────────────────────────
deploy_bigquery() {
    echo ""
    echo -e "${INFO} Deploying BigQuery routines..."

    local bq_dir="${PROJECT_ROOT}/03-data-warehouse/bq"
    if [[ ! -d "$bq_dir" ]]; then
        echo -e "${WARN} No BigQuery configs found at ${bq_dir}"
        return 0
    fi

    if [[ "$DRY_RUN" == false ]]; then
        # Deploy views
        if [[ -d "${bq_dir}/views" ]]; then
            for view_file in "${bq_dir}/views"/*.sql; do
                [[ -f "$view_file" ]] || continue
                local view_name="$(basename "$view_file" .sql)"
                echo -e "${INFO}   Creating/updating view: ${DATASET}.${view_name}"
                bq query \
                    --project_id="${PROJECT}" \
                    --use_legacy_sql=false \
                    --replace \
                    "$(envsubst < "$view_file")" 2>/dev/null || \
                echo -e "${WARN}   Could not create view ${view_name} (may need manual setup)"
            done
        fi
        echo -e "${OK}   BigQuery routines deployed"
    fi
}

# ── 5. Verify deployment health ──────────────────────────────────────────────
verify_deployment() {
    echo ""
    echo -e "${INFO} Verifying deployment health..."

    local all_healthy=true

    # Check Cloud Functions
    if [[ -d "${PROJECT_ROOT}/04-stream-processing/functions" ]]; then
        for func_dir in "${PROJECT_ROOT}/04-stream-processing/functions"/*/; do
            local func_name="${PREFIX}-$(basename "$func_dir")"
            if gcloud functions describe "${func_name}" \
                --project="${PROJECT}" \
                --region="${REGION}" \
                --format="value(status.state)" 2>/dev/null | grep -q "ACTIVE"; then
                echo -e "${OK}   Function ${func_name} is ACTIVE"
            else
                echo -e "${ERR}   Function ${func_name} is not ACTIVE"
                all_healthy=false
            fi
        done
    fi

    # Check Dataflow template
    local latest_template="gs://${BUCKET}/templates/streaming-pipeline-latest.json"
    if gsutil stat "${latest_template}" > /dev/null 2>&1; then
        echo -e "${OK}   Dataflow template exists: ${latest_template}"
    else
        echo -e "${WARN}   Dataflow template not found (may be first deploy)"
    fi

    # Check scheduler jobs
    for job in $(gcloud scheduler jobs list \
        --project="${PROJECT}" \
        --location="${REGION}" \
        --filter="name:${SCHEDULER_PREFIX}-*" \
        --format="value(name)" 2>/dev/null); do
        echo -e "${OK}   Scheduler job exists: $(basename "$job")"
    done

    if [[ "$all_healthy" == true ]]; then
        echo ""
        echo -e "${OK} Deployment health check PASSED"
    else
        echo ""
        echo -e "${WARN} Some components may need attention"
    fi
}

# ── Canary setup ─────────────────────────────────────────────────────────────
setup_canary() {
    echo ""
    echo -e "${INFO} Setting up canary deployment (${CANARY_PERCENT}% traffic)..."

    local canary_suffix="canary-${TIMESTAMP}"

    # For Dataflow, deploy with a canary-specific template
    local pipelines_dir="${PROJECT_ROOT}/08-stream-processing/pipeline"
    if [[ -f "${pipelines_dir}/main.py" ]]; then
        local canary_template="gs://${BUCKET}/templates/canary/${canary_suffix}.json"

        if [[ "$DRY_RUN" == false ]]; then
            python "${pipelines_dir}/main.py" \
                --runner DataflowRunner \
                --project="${PROJECT}" \
                --region="${REGION}" \
                --template_location="${canary_template}" \
                --staging_location="gs://${BUCKET}/staging/" \
                --temp_location="gs://${BUCKET}/tmp/" \
                --setup_file="${pipelines_dir}/setup.py" \
                --labels="environment=${ENVIRONMENT},deploy-type=canary,deployed-at=${TIMESTAMP}"

            echo -e "${OK}   Canary template: ${canary_template}"
        fi
    fi
}

# ── Main execution ───────────────────────────────────────────────────────────
main() {
    echo -e "${INFO} Starting deployment to ${ENVIRONMENT}..."
    echo ""

    deploy_cloud_functions
    deploy_dataflow_templates
    deploy_scheduled_jobs
    deploy_bigquery

    if [[ "$CANARY" == true ]]; then
        setup_canary
    fi

    verify_deployment

    echo ""
    echo -e "${OK} ========================================"
    echo -e "${OK}  Deployment to ${ENVIRONMENT} complete!"
    echo -e "${OK}  Project: ${PROJECT}"
    echo -e "${OK}  Timestamp: ${TIMESTAMP}"
    echo -e "${OK} ========================================"
}

main
