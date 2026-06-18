# Architecture Overview — End-to-End Data Platform

> **Document**: 01_overview.md
> **Purpose**: Enterprise-wide architectural view covering logical layers, physical deployment, data flows, and CI/CD.

---

## A. Logical Architecture

The platform follows a layered architecture where each layer has a distinct responsibility. Governance, security, and observability span all layers.

```mermaid
flowchart TB
    subgraph Ingestion["📥 Ingestion Layer"]
        direction TB
        P[Pub/Sub] --> D[Dataflow]
        CS[Cloud Storage] --> D
        CF[Cloud Functions] --> D
        CR[Cloud Run] --> D
    end

    subgraph Storage["🗄️ Storage Layer"]
        direction TB
        DL[(Data Lake\nRaw / Clean / Curated)]
        BQ[(BigQuery\nWarehouse)]
    end

    subgraph Processing["⚙️ Processing Layer"]
        direction TB
        DF[Dataflow\nBatch & Stream]
        DP[Dataproc\nSpark]
        CQ[Cloud Composer\nOrchestration]
    end

    subgraph Analytics["📊 Analytics Layer"]
        direction TB
        LK[Looker Studio]
        BQ_A[BigQuery\nAnalytics Hub]
    end

    subgraph ML["🤖 ML / AI Layer"]
        direction TB
        VA[Vertex AI\nTraining & Prediction]
        DO[Document AI]
        VS[Vector Search]
        MR[Model Registry]
    end

    subgraph Governance["🔒 Governance & Security"]
        direction TB
        IAM[Cloud IAM]
        SM[Secret Manager]
        KMS[Cloud KMS]
        MON[Cloud Monitoring]
        AUD[Cloud Audit Logs]
    end

    Ingestion --> Storage
    Storage --> Processing
    Processing --> Analytics
    Processing --> ML
    Analytics --> ML

    Governance -.-> Ingestion
    Governance -.-> Storage
    Governance -.-> Processing
    Governance -.-> Analytics
    Governance -.-> ML

    style Ingestion fill:#1a73e8,color:#fff,stroke:#0d47a1
    style Storage fill:#34a853,color:#fff,stroke:#1b5e20
    style Processing fill:#fbbc04,color:#000,stroke:#e65100
    style Analytics fill:#ea4335,color:#fff,stroke:#b71c1c
    style ML fill:#a142f4,color:#fff,stroke:#4a148c
    style Governance fill:#5f6368,color:#fff,stroke:#333
```

### Logical Architecture — Key Decisions

| Decision | Rationale |
|----------|-----------|
| **Layered separation** | Each layer scales independently; teams can own a layer without affecting others |
| **Governance as cross-cutting layer** | Security and observability are not afterthoughts — they wrap every layer from day one |
| **Data Lake + Warehouse** | Two-tier storage: raw/cost-efficient for exploration, curated/optimized for analytics |
| **Streaming + Batch** | Dataflow unifies both patterns — same pipeline code, different triggers |

---

## B. Physical Architecture

The physical view maps logical layers to actual GCP services within a project, showing CI/CD integration.

```mermaid
flowchart LR
    subgraph Project["GCP Project — data-platform-prod"]
        direction TB

        subgraph IngestionPhys["Ingestion"]
            PS[Pub/Sub]
            GCS[GCS Buckets]
            CF2[Cloud Functions]
        end

        subgraph ComputePhys["Compute"]
            DF2[Dataflow]
            CR2[Cloud Run]
            DP2[Dataproc]
        end

        subgraph StoragePhys["Storage & Analytics"]
            BQ2[BigQuery]
            LS[Looker Studio]
        end

        subgraph AIPhys["AI / ML"]
            VA2[Vertex AI]
            DO2[Document AI]
            VS2[Vector Search]
            MR2[Model Registry]
        end

        subgraph SecurityPhys["Security & Observability"]
            IAM2[IAM]
            SM2[Secret Manager]
            KMS2[KMS]
            MON2[Monitoring]
            LOG[Logging]
        end

        IngestionPhys --> ComputePhys
        ComputePhys --> StoragePhys
        ComputePhys --> AIPhys
    end

    subgraph CICD["CI/CD Pipeline"]
        GH[GitHub]
        GHA[GitHub Actions]
        TF[Terraform]
    end

    subgraph Dev["Dev Environment"]
        GCS_DEV[GCS Dev]
        BQ_DEV[BigQuery Dev]
    end

    subgraph Staging["Staging Environment"]
        GCS_STG[GCS Staging]
        BQ_STG[BigQuery Staging]
    end

    GH --> GHA
    GHA --> TF
    TF --> Project
    TF --> Dev
    TF --> Staging

    style Project fill:#e8f0fe,color:#000,stroke:#1a73e8
    style CICD fill:#fce8e6,color:#000,stroke:#ea4335
    style Dev fill:#e6f4ea,color:#000,stroke:#34a853
    style Staging fill:#fff8e1,color:#000,stroke:#fbbc04
```

### Physical Architecture — Key Decisions

| Decision | Rationale |
|----------|-----------|
| **Single project per environment** | Clear resource isolation, IAM boundaries, and cost tracking per environment |
| **Terraform for all infra** | Declarative, version-controlled, reproducible — no manual `gcloud` commands |
| **GitHub Actions as orchestrator** | Native GitHub integration, OIDC auth to GCP (no long-lived service account keys) |
| **Dev / Staging / Prod** | Three-environment strategy: dev for experimentation, staging for validation, prod for SLAs |

---

## C. Data Flow Diagram

Three primary data flows: batch analytics, streaming events, and ML inference.

```mermaid
flowchart LR
    subgraph Sources["Data Sources"]
        CSV[CSV Files]
        JSON[JSON API]
        WEB[Web Events]
        DB[(Operational DB)]
    end

    subgraph Lake["Data Lake (GCS)"]
        RAW[Raw\nBronze]
        CLN[Clean\nSilver]
        CUR[Curated\nGold]
    end

    subgraph Warehouse["Data Warehouse (BigQuery)"]
        STG[Staging Tables]
        FCT[Fact Tables]
        DIM[Dimension Tables]
        AGG[Aggregated Views]
    end

    subgraph BI["BI & Analytics"]
        LK2[Looker Studio]
        EXP[Exports]
    end

    subgraph Stream["Streaming Pipeline"]
        PS2[Pub/Sub]
        DF3[Dataflow]
    end

    subgraph MLPath["ML Pipeline"]
        FS[Feature Store]
        VT[Vertex AI Training]
        MR3[Model Registry]
        PRED[Predictions]
    end

    CSV --> RAW
    JSON --> RAW
    DB --> RAW

    RAW --> CLN
    CLN --> CUR

    CUR --> STG
    STG --> FCT
    STG --> DIM
    FCT --> AGG
    DIM --> AGG

    AGG --> LK2
    AGG --> EXP

    WEB --> PS2
    PS2 --> DF3
    DF3 --> FCT

    FCT --> FS
    FS --> VT
    VT --> MR3
    MR3 --> PRED
    PRED --> LK2

    style Sources fill:#f5f5f5,color:#000,stroke:#666
    style Lake fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Warehouse fill:#e8f5e9,color:#000,stroke:#34a853
    style BI fill:#fff3e0,color:#000,stroke:#fbbc04
    style Stream fill:#fce4ec,color:#000,stroke:#ea4335
    style MLPath fill:#f3e5f5,color:#000,stroke:#a142f4
```

### Data Flow — Key Decisions

| Decision | Rationale |
|----------|-----------|
| **Medallion lake (Bronze/Silver/Gold)** | Progressive data quality: raw as-is, cleaned for analysis, curated for consumption |
| **Staging tables before fact/dim** | Data quality gate: transformations are validated before loading into star schema |
| **Streaming bypasses lake** | Real-time events go directly to BigQuery via Dataflow — no lake write latency |
| **Feature store from warehouse** | Avoids duplication: features are computed once in BigQuery, served to Vertex AI |

---

## D. Deployment Architecture (C4-Style)

```mermaid
flowchart TB
    subgraph Developer["Developer"]
        DEV[Engineer]
    end

    subgraph GitHub["GitHub"]
        REPO[Source Repository]
        ACTIONS[GitHub Actions]
        REGISTRY[Container Registry]
    end

    subgraph Deploy["Deployment Pipeline"]
        PLAN["Terraform Plan"]
        APPLY["Terraform Apply"]
    end

    subgraph Environments["GCP Environments"]
        subgraph DevEnv["Development"]
            DEV_GCS[GCS Dev]
            DEV_BQ[BigQuery Dev]
            DEV_DF[Dataflow Dev]
        end

        subgraph StgEnv["Staging"]
            STG_GCS[GCS Staging]
            STG_BQ[BigQuery Staging]
            STG_DF[Dataflow Staging]
        end

        subgraph ProdEnv["Production"]
            PROD_GCS[GCS Prod]
            PROD_BQ[BigQuery Prod]
            PROD_DF[Dataflow Prod]
            PROD_VTX[Vertex AI Prod]
        end
    end

    DEV -->|git push| REPO
    REPO -->|trigger| ACTIONS
    ACTIONS -->|terraform plan| PLAN
    ACTIONS -->|terraform apply| APPLY

    APPLY -->|deploy| DevEnv
    APPLY -->|promote| StgEnv
    APPLY -->|promote| ProdEnv

    REGISTRY -->|container images| DevEnv
    REGISTRY -->|container images| StgEnv
    REGISTRY -->|container images| ProdEnv

    style Developer fill:#f5f5f5,color:#000,stroke:#666
    style GitHub fill:#24292e,color:#fff,stroke:#000
    style Deploy fill:#e8f0fe,color:#000,stroke:#1a73e8
    style DevEnv fill:#e6f4ea,color:#000,stroke:#34a853
    style StgEnv fill:#fff8e1,color:#000,stroke:#fbbc04
    style ProdEnv fill:#fce4ec,color:#000,stroke:#ea4335
```

### Deployment — Environment Strategy

| Aspect | Development | Staging | Production |
|--------|-------------|---------|------------|
| **Purpose** | Feature dev & unit testing | Integration & performance testing | Customer-facing SLAs |
| **Data volume** | Synthetic / sampled | Production-like (anonymized) | Full production |
| **Deployment trigger** | PR created | PR merged to `main` | Tagged release |
| **Approval** | None (automated) | Team lead | Change Advisory Board |
| **BigQuery slot commitment** | None (on-demand) | 100 flex slots | 500+ baseline slots |
| **Retention** | 7 days | 30 days | As per data governance policy |
| **Alerting** | Minimal | Standard | PagerDuty + on-call |

---

## Cross-Cutting Concerns

### Observability
- **Cloud Monitoring** dashboards per layer (ingestion throughput, pipeline latency, query performance)
- **Cloud Logging** with log-based metrics for error rates and SLI tracking
- **Cloud Audit Logs** for admin activity, data access, and policy enforcement
- **Service Level Indicators (SLIs)**: pipeline freshness, query success rate, model prediction latency

### Disaster Recovery
| Layer | RPO | RTO | Strategy |
|-------|-----|-----|----------|
| Data Lake (GCS) | 0 min | 60 min | Multi-region bucket + Object Lifecycle |
| Warehouse (BigQuery) | 0 min | 60 min | BigQuery multi-region + table snapshots |
| Streaming pipeline | 5 min | 30 min | Dataflow drain + drain from checkpoint |
| ML models | 1 week | 120 min | Model Registry versioning + rollback |

### Cost Management
- Resource labels on every resource: `environment`, `team`, `cost-center`, `service`
- Budget alerts at 50%, 80%, 90%, 100% of monthly spend
- BigQuery on-demand with max_bytes_billed per query for production workloads
- GCS lifecycle policies to auto-transition objects to colder storage classes

---

> **Next**: [02_data_lake.md](./02_data_lake.md) — Data Lake Architecture
