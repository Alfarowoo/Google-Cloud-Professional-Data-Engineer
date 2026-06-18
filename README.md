# 🏗️ Google Cloud Data Engineering Platform

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://python.org)
[![Terraform](https://img.shields.io/badge/Terraform-1.15-844FBA?logo=terraform&logoColor=white)](https://terraform.io)
[![GCP](https://img.shields.io/badge/Google_Cloud-573.0.0-4285F4?logo=google-cloud&logoColor=white)](https://cloud.google.com)
[![Docker](https://img.shields.io/badge/Docker-29.0-2496ED?logo=docker&logoColor=white)](https://docker.com)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Enterprise-grade data platform on Google Cloud** — a production-ready portfolio showcasing end-to-end data engineering architecture, pipelines, ML, and infrastructure as code.

---

## 📋 Executive Summary

This portfolio demonstrates a **complete data platform** built on Google Cloud Platform, designed with enterprise standards used at Fortune 500 companies. It covers the full data lifecycle: ingestion, storage, processing, analytics, ML, and governance.

### Key Differentiators

| Area | Approach |
|------|----------|
| **Architecture** | Medallion architecture (Bronze/Silver/Gold) with Star Schema DW |
| **Automation** | 100% Infrastructure as Code with Terraform + CI/CD |
| **Quality** | Data Quality framework with automated validation rules |
| **Governance** | Column-level lineage, SCD Type 2, catalog |
| **MLOps** | Feature engineering → training → deployment → monitoring |
| **GenAI** | RAG pipeline with Vector Search and Document AI |
| **Security** | Least-privilege IAM, Secret Manager, encryption at rest/transit |
| **Cost** | Optimized partitioning, clustering, lifecycle policies |

---

## 🏛️ Architecture

### Logical Architecture

```mermaid
flowchart TB
    subgraph Ingestion["📥 Ingestion Layer"]
        API[API Sources]
        CSV[CSV Files]
        JSON[JSON Events]
        STREAM[Web Events]
    end

    subgraph Storage["💾 Storage Layer"]
        GCS[Cloud Storage<br/>Data Lake]
        PUB[Pub/Sub<br/>Event Bus]
    end

    subgraph Processing["⚙️ Processing Layer"]
        DF[Dataflow<br/>Stream/Batch]
        CF[Cloud Functions]
        CR[Cloud Run]
    end

    subgraph Analytics["📊 Analytics Layer"]
        BQ[BigQuery<br/>Data Warehouse]
        LM[Looker Studio<br/>Dashboards]
    end

    subgraph ML_AI["🧠 ML & AI Layer"]
        VERTEX[Vertex AI]
        VA[Vector Search<br/>RAG]
        DOC[Document AI]
    end

    subgraph Governance["🔐 Governance"]
        IAM[IAM & Security]
        SM[Secret Manager]
        DQ[Data Quality]
        MON[Monitoring]
    end

    Ingestion --> Storage
    Storage --> Processing
    Processing --> Analytics
    Analytics --> ML_AI
    Governance -.->|Secure| Ingestion
    Governance -.->|Monitor| Processing
    Governance -.->|Govern| Analytics
```

### Physical Architecture

```mermaid
flowchart LR
    subgraph GCP["Google Cloud Platform"]
        GCS[GCS Buckets<br/>gs://-raw<br/>gs://-clean<br/>gs://-curated]
        PUB2[Pub/Sub<br/>Topics & Subscriptions]
        DF2[Dataflow<br/>Apache Beam]
        BQ2[BigQuery<br/>Enterprise DW]
        VERTEX2[Vertex AI<br/>Workbench & Pipelines]
        DOC2[Document AI<br/>Processor]
        VS[Vector Search<br/>Embeddings]
        CF2[Cloud Functions<br/>Serverless]
        CR2[Cloud Run<br/>Containers]
        SEC[Secret Manager]
        MON2[Cloud Monitoring<br/>Logging & Alerting]
    end

    subgraph CI_CD["CI/CD Pipeline"]
        GH[GitHub Actions]
        TF[Terraform<br/>IaC]
        PY[Python Tests<br/>pytest]
    end

    CI_CD --> GCP
    GCP --> MON2
    GCP --> SEC
```

---

## 🗂️ Repository Structure

```
portfolio-google-cloud-data-engineer/
├── 01-data-lake/              # Medallion architecture implementation
│   ├── raw/                    # Raw/bronze layer ingestion
│   ├── clean/                  # Clean/silver layer transformations
│   ├── curated/                # Curated/gold layer business-ready
│   ├── scripts/                # Python ETL scripts
│   └── tests/                  # Data validation tests
├── 02-etl/                    # Batch ETL pipelines
│   ├── sources/                # CSV, JSON, API connectors
│   ├── pipelines/              # Pipeline orchestration
│   ├── config/                 # Pipeline configuration
│   └── tests/                  # Unit & integration tests
├── 03-data-warehouse/         # Enterprise Data Warehouse
│   ├── ddl/                    # DDL with partitioning & clustering
│   ├── sql/                    # Analytical SQL queries
│   ├── scripts/                # Data loading procedures
│   ├── data/                   # Sample data
│   └── tests/                  # Schema & data quality tests
├── 04-streaming/              # Real-time event processing
│   ├── producer/               # Event producers (Go/Python)
│   ├── consumer/               # Dataflow/Apache Beam consumers
│   ├── simulator/              # Event simulation engine
│   └── dashboards/             # Real-time dashboard templates
├── 05-marketing-analytics/    # Marketing measurement platform
│   ├── pipelines/              # Multi-source attribution
│   ├── dashboards/             # Executive dashboards
│   ├── attribution/            # Attribution models
│   └── tests/                  # Attribution validation
├── 06-machine-learning/       # ML models & pipelines
│   ├── models/                 # Sales forecasting, churn
│   ├── features/               # Feature engineering
│   ├── notebooks/              # Exploration notebooks
│   └── deploy/                 # Model serving
├── 07-generative-ai/          # RAG & GenAI platform
│   ├── rag/                    # RAG pipeline
│   ├── embeddings/             # Vector embedding generation
│   ├── prompts/                # Prompt templates
│   └── tests/                  # RAG evaluation
├── 08-data-quality/           # Data Quality Framework
│   ├── framework/              # Core validation engine
│   ├── reports/                # Quality reports
│   ├── rules/                  # Business rules
│   └── tests/                  # Framework tests
├── 09-terraform/              # Infrastructure as Code
│   ├── modules/                # Reusable Terraform modules
│   ├── environments/           # Dev/Staging/Prod
│   └── scripts/                # Helper scripts
├── 10-cicd/                   # CI/CD with GitHub Actions
│   ├── .github/workflows/      # Workflow definitions
│   └── scripts/                # Automation scripts
├── docs/                      # Documentation
│   ├── architecture/           # Detailed architecture docs
│   ├── interviews/             # Interview preparation
│   └── guides/                 # Operational guides
├── scripts/                   # Utility scripts
├── config/                    # Shared configuration
├── tests/                     # Integration tests
├── Makefile                   # Build automation
├── docker-compose.yml         # Local development
└── README.md                  # This file
```

---

## 🛠️ Technology Stack

| Category | Technology | Purpose |
|----------|-----------|---------|
| **Cloud** | Google Cloud Platform | Primary cloud provider |
| **Storage** | Cloud Storage | Data Lake (Raw/Clean/Curated) |
| **Warehouse** | BigQuery | Enterprise Data Warehouse |
| **Messaging** | Pub/Sub | Event-driven architecture |
| **Processing** | Dataflow (Apache Beam) | Stream & Batch processing |
| **Compute** | Cloud Functions, Cloud Run | Serverless workloads |
| **ML/AI** | Vertex AI, Document AI | ML & Document processing |
| **Vector** | Vertex AI Vector Search | RAG and semantic search |
| **BI** | Looker Studio | Dashboards & reporting |
| **IaC** | Terraform | Infrastructure as Code |
| **CI/CD** | GitHub Actions | Automated pipelines |
| **Language** | Python 3.12, Go 1.26 | Data processing |
| **Container** | Docker, Docker Compose | Local development |
| **Testing** | pytest | Test automation |

---

## 🚀 Getting Started

### Prerequisites

```bash
# Required tools
python --version     # 3.12+
terraform --version  # 1.15+
gcloud --version     # 573.0.0+
docker --version     # 29.0+
git --version        # 2.46+
```

### Quick Start (Local)

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/portfolio-google-cloud-data-engineer.git
cd portfolio-google-cloud-data-engineer

# 2. Set up Python virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# or: .venv\Scripts\activate  # Windows

# 3. Install dependencies
make install

# 4. Start local GCP emulators
make up

# 5. Run the data pipeline
make run-all

# 6. View quality reports
make quality-report
```

> **🔐 Credentials**
> - **Local dev**: Copy `.env.example` to `.env` and fill in your local credentials. Defaults work out of the box for local emulators.
> - **GCP**: All secrets (DB passwords, API keys, service accounts) are managed via **Secret Manager**. Never commit secrets to the repository.
> - The `docker-compose.yml` and `config/config.yaml` reference environment variables with safe defaults for local development.

### GCP Deployment

```bash
# 1. Authenticate with GCP
gcloud auth login
gcloud config set project YOUR_PROJECT_ID

# 2. Deploy infrastructure
cd 09-terraform
terraform init
terraform plan -var-file=environments/dev.tfvars
terraform apply -var-file=environments/dev.tfvars

# 3. Deploy pipelines
make deploy-gcp
```

---

## 📊 Projects Overview

### [Project 01: Data Lake](01-data-lake/)
Enterprise medallion architecture (Bronze/Silver/Gold):
- **Raw Layer**: Immutable landing zone for all ingested data
- **Clean Layer**: Deduplicated, validated, schema-enforced
- **Curated Layer**: Business-ready, aggregated, governed

### [Project 02: ETL Pipeline](02-etl/)
Automated batch processing pipeline:
- Sources: CSV, JSON, REST API
- Transformation: Python + Pandas/Polars
- Validations: Schema, null checks, business rules
- Error handling: Retry with exponential backoff, DLQ

### [Project 03: Data Warehouse](03-data-warehouse/)
Enterprise Star Schema with:
- **Fact Tables**: Sales, Orders, Marketing
- **Dimension Tables**: Customer (SCD Type 2), Product, Date, Region, Campaign
- **Optimizations**: Partitioning, clustering, materialized views

### [Project 04: Streaming](04-streaming/)
Real-time event processing:
- **Producer**: Go-based event simulator
- **Consumer**: Apache Beam/Dataflow processing
- **Metrics**: Real-time dashboards, anomaly detection

### [Project 05: Marketing Analytics](05-marketing-analytics/)
Multi-channel marketing measurement:
- **Sources**: Google Ads, Meta Ads, LinkedIn, TikTok
- **Attribution**: Multi-touch, last-click, linear models
- **KPIs**: ROAS, ROI, CTR, CPA, CAC, CLTV, ROMI
- **Dashboard**: Executive-level Looker Studio templates

### [Project 06: Machine Learning](06-machine-learning/)
Predictive modeling at scale:
- **Sales Forecasting**: Prophet + ARIMA ensemble
- **Churn Prediction**: XGBoost classification
- **MLOps**: Feature store, model registry, deployment pipeline

### [Project 07: Generative AI](07-generative-ai/)
Enterprise RAG platform:
- **Document Processing**: Document AI for PDF parsing
- **Embeddings**: Vertex AI text-embedding
- **Vector Search**: Semantic retrieval
- **LLM Integration**: Prompt engineering, grounding

### [Project 08: Data Quality](08-data-quality/)
Automated quality framework:
- **Validations**: Nulls, duplicates, referential integrity
- **Rules**: Custom business rule engine
- **Reporting**: Automated HTML/PDF quality reports

### [Project 09: Terraform](09-terraform/)
Modular infrastructure code:
- **Modules**: GCS, BigQuery, Pub/Sub, IAM, Networking
- **Environments**: Dev/Staging/Prod with isolated state
- **Security**: Least-privilege, encryption, audit logging

### [Project 10: CI/CD](10-cicd/)
Enterprise DevOps pipeline:
- **Quality Gate**: Tests, linting, security scan
- **Terraform**: Plan → Apply → Validate
- **Deployment**: Blue/green, canary releases
- **Observability**: Monitoring dashboards, SLO alerts

---

## 🔐 Security

| Principle | Implementation |
|-----------|---------------|
| **Least Privilege** | Fine-grained IAM roles, custom roles |
| **Encryption at Rest** | CMEK with Cloud KMS |
| **Encryption in Transit** | TLS 1.3, VPC-SC |
| **Secret Management** | Secret Manager for all credentials |
| **Audit Logging** | Cloud Audit Logs, Data Access logs |
| **Network Security** | VPC, firewall rules, Private Google Access |

---

## 📈 Cost Optimization

| Strategy | Implementation |
|----------|---------------|
| **Storage Tiering** | Object Lifecycle: Standard → Nearline → Coldline |
| **BigQuery** | Partitioning, clustering, materialized views |
| **Slot Management** | Flex slots, reservation management |
| **Data Lifecycle** | TTL policies, archival automation |
| **Query Optimization** | Cost-based query analyzer, caching |

---

## 📝 Interview Preparation

Prepare for Google Cloud Data Engineer interviews:

- **100 Technical Questions**: [docs/interviews/](docs/interviews/)
- **System Design Scenarios**: Real-world architecture problems
- **Certification Prep**: Google Cloud Professional Data Engineer
- **Behavioral Questions**: STAR method responses

---

## 📄 License

This project is licensed under the MIT License — see [LICENSE](LICENSE) for details.

---

## 👨‍💻 Author

**Google Cloud Data Engineer** — 3-5 years equivalent experience

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Connect-0A66C2?logo=linkedin)](https://linkedin.com)

---

> *This portfolio demonstrates production-grade data engineering on Google Cloud Platform. Built with enterprise standards, security-first mindset, and cost-aware architecture.*
