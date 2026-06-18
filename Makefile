.PHONY: install up down run-all test lint clean format quality-report deploy-gcp help

SHELL := powershell.exe
.SHELLFLAGS := -NoProfile -Command

# ─── Variables ───────────────────────────────────────────────
VENV := .venv
PYTHON := python
PIP := $(VENV)\Scripts\pip.exe
ACTIVATE := $(VENV)\Scripts\Activate.ps1
DOCKER_COMPOSE := docker-compose

# ─── Help ─────────────────────────────────────────────────────
help: ## Show this help
	@Write-Host "Usage: make <target>"
	@Write-Host ""
	@Get-Content $(MAKEFILE_LIST) | Select-String "^[a-zA-Z_-]+:.*## "
	@ForEach-Object { $$_ -replace "([a-zA-Z_-]+):.*## (.*)", "  $$1`t`t$$2" }

# ─── Setup ────────────────────────────────────────────────────
install: ## Install Python dependencies
	$(PYTHON) -m venv $(VENV)
	& $(ACTIVATE); $(PIP) install --upgrade pip setuptools wheel
	& $(ACTIVATE); $(PIP) install -r requirements.txt
	& $(ACTIVATE); $(PIP) install -r 06-machine-learning/requirements.txt
	& $(ACTIVATE); $(PIP) install -r 07-generative-ai/requirements.txt

install-dev: ## Install dev dependencies
	& $(ACTIVATE); $(PIP) install -r requirements-dev.txt

# ─── Docker ───────────────────────────────────────────────────
up: ## Start GCP emulators (Pub/Sub, GCS mock)
	docker-compose up -d

down: ## Stop all containers
	docker-compose down

logs: ## Show container logs
	docker-compose logs -f

# ─── Data Pipeline ────────────────────────────────────────────
run-datalake: ## Run Data Lake ingestion
	& $(ACTIVATE); cd 01-data-lake; python scripts/ingest_raw.py
	& $(ACTIVATE); cd 01-data-lake; python scripts/transform_clean.py
	& $(ACTIVATE); cd 01-data-lake; python scripts/build_curated.py

run-etl: ## Run ETL pipeline
	& $(ACTIVATE); cd 02-etl; python pipelines/etl_batch.py

run-dw: ## Build Data Warehouse
	& $(ACTIVATE); cd 03-data-warehouse; python scripts/load_warehouse.py

run-streaming: ## Run streaming pipeline
	& $(ACTIVATE); cd 04-streaming; python simulator/run_simulator.py

run-ml: ## Train ML models
	& $(ACTIVATE); cd 06-machine-learning; python models/train_all.py

run-rag: ## Run RAG pipeline
	& $(ACTIVATE); cd 07-generative-ai; python rag/run_pipeline.py

run-quality: ## Run data quality checks
	& $(ACTIVATE); cd 08-data-quality; python framework/run_checks.py

run-all: ## Run entire platform (local)
	make run-datalake
	make run-etl
	make run-dw
	make run-quality
	make run-ml

# ─── Testing ──────────────────────────────────────────────────
test: ## Run all tests
	& $(ACTIVATE); pytest tests/ --cov=./ --cov-report=html -v

test-unit: ## Run unit tests only
	& $(ACTIVATE); pytest tests/ -m unit -v

test-integration: ## Run integration tests
	& $(ACTIVATE); pytest tests/ -m integration -v

test-datalake: ## Test Data Lake
	& $(ACTIVATE); cd 01-data-lake; pytest tests/ -v

test-etl: ## Test ETL pipeline
	& $(ACTIVATE); cd 02-etl; pytest tests/ -v

test-dw: ## Test Data Warehouse
	& $(ACTIVATE); cd 03-data-warehouse; pytest tests/ -v

# ─── Quality ──────────────────────────────────────────────────
lint: ## Run linting
	& $(ACTIVATE); ruff check . --fix
	& $(ACTIVATE); ruff format . --check

format: ## Auto-format code
	& $(ACTIVATE); ruff format .
	& $(ACTIVATE); ruff check . --fix

quality-report: ## Generate quality report
	& $(ACTIVATE); cd 08-data-quality; python framework/generate_report.py

# ─── Terraform ────────────────────────────────────────────────
tf-init: ## Initialize Terraform
	cd 09-terraform; terraform init

tf-plan: ## Terraform plan
	cd 09-terraform; terraform plan -out=tfplan

tf-apply: ## Terraform apply
	cd 09-terraform; terraform apply tfplan

tf-destroy: ## Terraform destroy
	cd 09-terraform; terraform destroy

# ─── Deployment ──────────────────────────────────────────────
deploy-gcp: ## Deploy infrastructure to GCP
	make tf-apply
	& $(ACTIVATE); cd 02-etl; python pipelines/deploy.py
	& $(ACTIVATE); cd 04-streaming; python consumer/deploy.py

# ─── Cleanup ─────────────────────────────────────────────────
clean: ## Clean temporary files
	Remove-Item -Recurse -Force $(VENV) -ErrorAction SilentlyContinue
	Remove-Item -Recurse -Force .pytest_cache -ErrorAction SilentlyContinue
	Remove-Item -Recurse -Force __pycache__ -ErrorAction SilentlyContinue
	Remove-Item -Recurse -Force .coverage -ErrorAction SilentlyContinue
	Remove-Item -Recurse -Force htmlcov -ErrorAction SilentlyContinue
	Remove-Item -Recurse -Force **/.terraform -ErrorAction SilentlyContinue
	Remove-Item -Force *.tfstate* -ErrorAction SilentlyContinue
	Remove-Item -Force .terraform.lock.hcl -ErrorAction SilentlyContinue

# ─── Documentation ────────────────────────────────────────────
docs: ## Serve documentation
	mkdir -p docs/_build; python -m http.server 8080 -d docs/
