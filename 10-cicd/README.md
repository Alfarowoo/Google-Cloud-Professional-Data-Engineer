# CI/CD Pipeline — Google Cloud Data Engineering

Enterprise-grade CI/CD pipeline that automates testing, Terraform deployment,
quality gates, security scanning, and multi-environment deployment for a data
engineering platform on Google Cloud.

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        GitHub Actions                               │
│                                                                     │
│  ┌──────────┐  ┌──────────┐  ┌────────────┐  ┌────────────────┐   │
│  │   Test   │  │ Security │  │  Quality   │  │   Deploy       │   │
│  │ & Lint   │  │  Scan    │  │   Gate     │  │   Pipeline     │   │
│  └────┬─────┘  └────┬─────┘  └─────┬──────┘  └───────┬────────┘   │
│       │             │              │                  │            │
│       ▼             ▼              ▼                  ▼            │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                    Terraform CI/CD                          │   │
│  │  fmt → validate → plan → apply (main only)                 │   │
│  └─────────────────────────────────────────────────────────────┘   │
│       │             │              │                  │            │
│       ▼             ▼              ▼                  ▼            │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                    Data Pipeline Deployment                  │   │
│  │  test → validate schemas → staging → integration → prod     │   │
│  └─────────────────────────────────────────────────────────────┘   │
│       │             │              │                  │            │
│       ▼             ▼              ▼                  ▼            │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │              ML Pipeline CI/CD                              │   │
│  │  features → train → evaluate (AUC>0.8) → registry → deploy │   │
│  └─────────────────────────────────────────────────────────────┘   │
│       │             │              │                  │            │
│       ▼             ▼              ▼                  ▼            │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │              Streaming Pipeline Deployment                   │   │
│  │  build Go → Docker → Artifact Registry → Dataflow template  │   │
│  └─────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘
```

## Workflows

| Workflow | File | Trigger | Purpose |
|---|---|---|---|
| **Test & Quality Gate** | `test.yml` | push, PR | Unit tests, coverage ≥80%, lint, types |
| **Terraform** | `terraform.yml` | push/PR on `09-terraform/` | fmt → validate → plan → apply |
| **Data Pipeline** | `data-pipeline.yml` | push/PR on data projects | Test → schema → staging → integration → prod |
| **Security Scan** | `security-scan.yml` | push, PR, weekly | pip-audit, bandit, trufflehog, gitleaks, safety |
| **Deploy Streaming** | `deploy-streaming.yml` | push/PR on `08-stream-processing/` | Build Go, Docker, push AR, Dataflow |
| **ML Pipeline** | `ml-pipeline.yml` | push/PR on `07-ml-pipeline/` | Features → train → evaluate gate → registry → deploy |
| **Quality Gate** | `quality-gate.yml` | workflow_run | Aggregate results, block on failure |

## Branch Strategy

This pipeline supports **Trunk-Based Development** with short-lived feature branches:

```
main ─────────────────────────────────────────────────────────
         \              \              \
          feature/a     feature/b     hotfix/c
               \             \             \
                └─────────────┴─────────────┘
                        (merge via PR)
```

- **`main`**: Production-ready. All merges require passing quality gates.
- **Feature branches**: Branch from `main`, merge back via PR.
- **Releases**: Auto-tagged on production deploy (`release-YYYYMMDD-HHMM`).

### Merge Requirements

1. All CI checks pass (green)
2. Quality gate passes (coverage ≥80%, tests ≥95% pass rate, zero lint errors)
3. Security scan clean (no CRITICAL/HIGH findings)
4. At least one code review approval
5. Branch is up to date with `main`

## Quality Gates

| Gate | Threshold | Enforced By |
|---|---|---|
| **Test pass rate** | > 95% | `quality_gate.py` |
| **Code coverage** | > 80% | `quality_gate.py` + `--cov-fail-under=80` |
| **Linting** | Zero errors | Ruff + mypy |
| **Security** | Zero CRITICAL/HIGH | `security-scan.yml` + `detect_secrets.py` |
| **ML model AUC** | > 0.8 | `ml-pipeline.yml` evaluation gate |
| **ML model MAPE** | < 15% | `ml-pipeline.yml` evaluation gate |

## Pipeline Scripts

| Script | Purpose |
|---|---|
| `scripts/run_all_tests.py` | Discovers and runs pytest for each project, aggregates coverage and duration |
| `scripts/validate_schemas.py` | Validates JSON schemas, checks Parquet schema consistency, reports drift |
| `scripts/quality_gate.py` | Enforces test pass rate, coverage, lint, and security thresholds |
| `scripts/detect_secrets.py` | Regex-based secret scanning (API keys, JWTs, AWS/GCP keys, .env files) |
| `scripts/deploy_pipeline.sh` | Multi-environment deployment (Cloud Functions, Dataflow, scheduled jobs) |
| `scripts/rollback.sh` | Rollback Terraform state and Dataflow jobs with verification |

## Deployment Strategy

### Environments

| Environment | Purpose | Deploy Trigger | Verification |
|---|---|---|---|
| **Staging** | Integration testing | Push to `develop` or `main` | Integration tests |
| **Production** | Live traffic | Push to `main` only | Health check + monitoring |

### Deployment Patterns

#### Canary Deployment
Gradually shift traffic (10% → 50% → 100%) to the new version:

```bash
bash scripts/deploy_pipeline.sh \
    --environment production \
    --project my-project \
    --canary
```

#### Blue-Green Deployment
Maintain two full environments and switch traffic atomically:

```bash
bash scripts/deploy_pipeline.sh \
    --environment production \
    --project my-project \
    --blue-green
```

### Rollback

```bash
# List available rollback points
bash scripts/rollback.sh --list --project my-project

# Rollback Terraform state
bash scripts/rollback.sh --type terraform --project my-project

# Rollback Dataflow to a specific job
bash scripts/rollback.sh --type dataflow --project my-project \
    --job-id 2024-01-15_12_00_00-123abc

# Dry run to preview changes
bash scripts/rollback.sh --type terraform --project my-project --dry-run
```

## Security Scanning

The pipeline runs six security scanners on every push:

| Scanner | Scope | Severity |
|---|---|---|
| **pip-audit** | Python dependency vulnerabilities | Varies |
| **bandit** | Python code security linting | Varies |
| **trufflehog** | Secret scanning (with verification) | CRITICAL |
| **gitleaks** | Git history secret scanning | CRITICAL |
| **safety** | Python advisory database check | Varies |
| **detect_secrets.py** | Custom regex patterns (API keys, tokens, JWTs, .env) | CRITICAL/HIGH |

The custom `detect_secrets.py` script covers:
- AWS Access Keys (AKIA...)
- GCP service account keys and API keys
- JWT tokens
- Private keys (RSA, EC, PGP, OpenSSH)
- Connection strings (MySQL, PostgreSQL, MongoDB, Redis)
- Slack/GitHub/GitLab tokens
- Webhook URLs with embedded credentials
- `.env` file variable assignments

## How to Add a New Pipeline

1. **Add tests**: Create a `tests/` directory in your project with `test_*.py` files.

2. **Add a GitHub Actions workflow**: Create `.github/workflows/<name>.yml`:
   ```yaml
   name: My Pipeline
   on:
     push:
       branches: [main]
       paths: ['my-project/**']

   jobs:
     test:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@v4
         - uses: actions/setup-python@v5
           with: { python-version: "3.12" }
         - run: pip install -r requirements.txt
         - run: pytest tests/ -v
   ```

3. **Register in quality gate** (optional): Add your workflow name to the
   `workflows` list in `quality-gate.yml` so it participates in aggregation.

4. **Add a deployment script** (if needed): Add a new function to
   `scripts/deploy_pipeline.sh` or create your own.

## Secrets and Credentials

Required GitHub repository secrets:

| Secret | Description |
|---|---|
| `GCP_WIF_PROVIDER` | Workload Identity Federation provider resource name |
| `GCP_SERVICE_ACCOUNT` | Service account email for deployment |
| `GCP_PROJECT_ID` | Staging project ID |
| `GCP_PROJECT_ID_PROD` | Production project ID |

Required GitHub repository variables:

| Variable | Description | Default |
|---|---|---|
| `GCP_REGION` | GCP region | `us-central1` |
| `ARTIFACT_REPOSITORY` | Artifact Registry repo name | `data-pipeline-repo` |
| `STAGING_PROJECT` | Staging GCP project | — |
| `PRODUCTION_PROJECT` | Production GCP project | — |
| `ML_EXPERIMENT_NAME` | Vertex AI experiment name | `default-experiment` |

## Local Development

```bash
# Install development dependencies
pip install -r requirements-dev.txt

# Run all tests locally
python scripts/run_all_tests.py

# Validate schemas
python scripts/validate_schemas.py --verbose

# Run quality gate with local test results
pytest tests/ --cov=./ --cov-report=xml --junitxml=test-results.xml
python scripts/quality_gate.py --test-results test-results.xml --coverage coverage.xml

# Scan for secrets
python scripts/detect_secrets.py

# Dry-run deployment
bash scripts/deploy_pipeline.sh \
    --environment staging \
    --project my-project \
    --dry-run
```
