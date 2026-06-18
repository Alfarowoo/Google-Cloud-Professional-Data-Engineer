# Data Lake Architecture — Medallion Layers

> **Document**: 02_data_lake.md
> **Purpose**: Design of the cloud data lake using the medallion (multi-hop) architecture on Google Cloud Storage.

---

## A. Medallion Layer Design

The data lake organizes data into three quality layers inspired by the Delta Lake medallion architecture.

```mermaid
flowchart TB
    subgraph SourcesLS["Data Sources"]
        S1[Transactional DBs\nCDC Streams]
        S2[Application Logs\nJSON / Avro]
        S3[Third-party APIs\nCSV / Parquet]
        S4[IoT / Device Telemetry]
    end

    subgraph Bronze["🥉 Bronze — Raw Layer"]
        B_DIR[/raw/\n{source}/{date}/{file}.avro]
        B_RULES["Rules:\n- Immutable, append-only\n- Original format preserved\n- Partitioned by ingestion date\n- No schema enforcement"]
    end

    subgraph Silver["🥈 Silver — Clean Layer"]
        S_DIR[/clean/\n{domain}/{table}]
        S_RULES["Rules:\n- Data type casting\n- Deduplication\n- Null handling\n- Schema enforced (Avro/Parquet)\n- Partitioned by event_date"]
    end

    subgraph Gold["🥇 Gold — Curated Layer"]
        G_DIR[/curated/\n{dm}/{table}]
        G_RULES["Rules:\n- Business-level aggregations\n- Denormalized for consumption\n- Partitioned + clustered\n- Stored as Parquet\n- Ready for BigQuery load"]
    end

    S1 -->|"Append-only writes"| Bronze
    S2 -->|"Append-only writes"| Bronze
    S3 -->|"Scheduled imports"| Bronze
    S4 -->|"Streaming inserts"| Bronze

    Bronze -->|"Dataflow / Dataproc\nCleaning & validation"| Silver
    Silver -->|"Dataflow / Dataproc\nAggregation & enrichment"| Gold

    Gold -->|"External table / Load"| BQ_LK[BigQuery]

    subgraph Consumers["Consumers"]
        BQ_LK
        DS[Data Scientists\nDirect read via Spark]
    end

    style Bronze fill:#fce4ec,color:#000,stroke:#b71c1c
    style Silver fill:#e3f2fd,color:#000,stroke:#0d47a1
    style Gold fill:#fff3e0,color:#000,stroke:#e65100
    style SourcesLS fill:#f5f5f5,color:#000,stroke:#666
    style Consumers fill:#e8f5e9,color:#000,stroke:#1b5e20
```

### Medallion Layer — Details

| Property | Bronze (Raw) | Silver (Clean) | Gold (Curated) |
|----------|-------------|----------------|----------------|
| **Format** | Original (CSV, JSON, Avro) | Parquet (optimized) | Parquet (optimized) |
| **Schema** | Schema-on-read | Schema-enforced | Schema-enforced |
| **Idempotent?** | Yes (append) | Yes (upsert by key) | Yes (upsert by business key) |
| **Compression** | None / source-native | Snappy / Zstd | Snappy / Zstd |
| **Retention** | 90 days → Nearline | 365 days → Coldline | 7 years → Archive |
| **Access** | Engineers only | Analysts + Engineers | BI + ML + external consumers |
| **PII** | Raw PII present | Pseudonymized | Aggregated / de-identified |

---

## B. Data Ingestion Flow

```mermaid
flowchart LR
    subgraph Batch["Batch Ingestion"]
        direction TB
        B1[GCS Transfer Service\n3rd-party data]
        B2[Cloud Functions\nSFTP / FTP pickups]
        B3[Dataflow Batch\nScheduled imports]
        B4[Storage API\nDirect uploads]
    end

    subgraph Streaming["Streaming Ingestion"]
        direction TB
        S1[Pub/Sub\nEvent streams]
        S2[Dataflow Streaming\nReal-time processing]
    end

    subgraph Storage["Storage & Staging"]
        direction TB
        STG[Staging Bucket\n/landing/]
        RAW2[Raw Bucket\n/raw/]
    end

    subgraph Processing["Processing"]
        direction TB
        DP2[Dataproc / Spark\nComplex transformations]
        DF2[Dataflow\nCleaning & enrichment]
    end

    subgraph DL["Data Lake"]
        BRONZE2[/bronze/]
        SILVER2[/silver/]
        GOLD2[/gold/]
    end

    Batch --> STG
    Streaming --> S2

    STG -->|"Trigger: Cloud Function\nor Composer DAG"| RAW2
    RAW2 -->|"Schema validation\nData quality checks"| BRONZE2

    S2 --> BRONZE2

    BRONZE2 --> DP2
    BRONZE2 --> DF2
    DP2 --> SILVER2
    DF2 --> SILVER2
    SILVER2 -->|"Business logic\nAggregations"| GOLD2

    style Batch fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Streaming fill:#fce4ec,color:#000,stroke:#ea4335
    style Storage fill:#f5f5f5,color:#000,stroke:#666
    style Processing fill:#fff3e0,color:#000,stroke:#fbbc04
    style DL fill:#e8f5e9,color:#000,stroke:#34a853
```

### Ingestion Decision Matrix

| Data Source | Method | Frequency | Volume | SLA |
|------------|--------|-----------|--------|-----|
| Transactional DB (CDC) | Pub/Sub + Dataflow | Continuous | 1-5 MB/s | < 30 sec |
| Application logs | Fluentd → Pub/Sub | Continuous | 10-50 MB/s | < 60 sec |
| 3rd-party APIs | Cloud Scheduler + Cloud Functions | Hourly / Daily | 100 MB - 2 GB | < 4 hrs |
| File uploads (SFTP) | Cloud Function trigger | On-demand | 10 MB - 500 GB | < 2 hrs |
| IoT telemetry | Pub/Sub + Dataflow | Continuous (IoT Core) | 1-100 KB/s per device | < 10 sec |

---

## C. Data Governance

### Data Catalog Integration

```mermaid
flowchart LR
    subgraph SourcesG["Sources"]
        GCS_B[GCS Buckets]
        BQ_B[BigQuery Datasets]
    end

    subgraph Catalog["Data Catalog (Dataplex)"]
        DC[Dataplex Lake]
        DZ[Data Zones\nRaw / Curated]
        ENT[Entity Registry]
        TAG[Tag Templates\n& Policy Tags]
        LINE[Data Lineage]
    end

    subgraph ConsumersG["Consumers"]
        SRCH[Search & Discovery]
        DPIA[DPIA Audit]
        QLTY[Data Quality Reports]
    end

    GCS_B -->|Auto-scan| DC
    BQ_B -->|Auto-scan| DC
    DC --> ENT
    ENT --> TAG
    DC --> LINE
    TAG --> SRCH
    LINE --> DPIA
    LINE --> QLTY

    style SourcesG fill:#f5f5f5,color:#000,stroke:#666
    style Catalog fill:#e8f0fe,color:#000,stroke:#1a73e8
    style ConsumersG fill:#e6f4ea,color:#000,stroke:#34a853
```

### Governance Components

| Component | Tool | Purpose |
|-----------|------|---------|
| **Data Catalog** | Dataplex (auto-discovery) | Automated metadata ingestion from GCS and BigQuery |
| **Tag Templates** | Dataplex Tag Templates | Classify data by sensitivity (PII, Confidential, Public) |
| **Policy Tags** | BigQuery Policy Tags | Column-level access control on sensitive fields |
| **Data Lineage** | Data Lineage API + Dataplex | Track provenance from source to consumption |
| **Data Quality** | Dataplex Data Quality | Row-level validation, completeness, uniqueness checks |
| **Business Glossary** | Dataplex Glossary | Standardize business terms across domains |

---

## D. Cost Optimization

### Storage Class Lifecycle Policy

```mermaid
flowchart LR
    subgraph Lifecycle["Object Lifecycle — 90-Day Sliding Window"]
        direction TB
        FREQ[Frequently Accessed\nStandard Class\n$0.020/GB/mo]
        MONTH[>30 Days No Read\nNearline Class\n$0.010/GB/mo]
        QUARTER[>90 Days No Read\nColdline Class\n$0.004/GB/mo]
        YEAR[>1 Year No Read\nArchive Class\n$0.0012/GB/mo]
        DEL[>7 Years\nAuto-Delete]
    end

    subgraph BronzeLC["Bronze Tier"]
        B_DEF["Default: Standard → Nearline → Coldline → Archive"]
    end

    subgraph SilverLC["Silver Tier"]
        S_DEF["Default: Standard → Coldline → Archive"]
    end

    subgraph GoldLC["Gold Tier"]
        G_DEF["Default: Standard → Archive (365 days)"]
    end

    FREQ -->|30 days| MONTH
    MONTH -->|60 days| QUARTER
    QUARTER -->|275 days| YEAR
    YEAR -->|6 years| DEL

    BronzeLC -.->|applies| FREQ
    SilverLC -.->|applies| FREQ
    GoldLC -.->|applies| FREQ

    style Lifecycle fill:#fff3e0,color:#000,stroke:#fbbc04
    style BronzeLC fill:#fce4ec,color:#000,stroke:#b71c1c
    style SilverLC fill:#e3f2fd,color:#000,stroke:#0d47a1
    style GoldLC fill:#fff3e0,color:#000,stroke:#e65100
```

### Cost Breakdown (Monthly Estimate for 50 TB Lake)

| Tier | Storage Volume | Class | Cost/GB | Monthly Cost |
|------|---------------|-------|---------|-------------|
| **Bronze** | 30 TB | Standard → Nearline (30d) → Coldline (90d) | $0.020 → $0.010 → $0.004 | ~$300 |
| **Silver** | 15 TB | Standard → Coldline (30d) | $0.020 → $0.004 | ~$150 |
| **Gold** | 5 TB | Standard | $0.020 | ~$100 |
| **Lifecycle savings** | — | Without lifecycle | — | ~$1,000 |
| **With lifecycle** | — | — | — | ~$550 |

---

## E. Security

### Bucket-Level Access Control

```mermaid
flowchart TB
    subgraph KMSLC["Cloud KMS"]
        KEK[Customer-Managed\nEncryption Key]
        AYK[Automatic Key\nRotation]
    end

    subgraph Buckets["GCS Buckets"]
        LANDING[Landing\n/data-landing]
        RAW_B[Raw\n/data-raw]
        CLEAN_B[Clean\n/data-clean]
        CURATED_B[Curated\n/data-curated]
    end

    subgraph SA["Service Accounts"]
        SA_INGEST[ingest-sa@project.iam]
        SA_PROC[process-sa@project.iam]
        SA_ANALYST[analyst-sa@project.iam]
    end

    subgraph IAMLC["IAM Bindings"]
        IAM_RW[Storage Object Admin]
        IAM_RO[Storage Object Viewer]
        IAM_ROLE[roles/storage.objectCreator]
    end

    KEK -->|Encrypts at rest| Buckets
    LANDING --> IAM_RW --- SA_INGEST
    RAW_B --> IAM_RW --- SA_PROC
    RAW_B --> IAM_RO --- SA_INGEST
    CLEAN_B --> IAM_RW --- SA_PROC
    CLEAN_B --> IAM_RO --- SA_ANALYST
    CURATED_B --> IAM_RO --- SA_ANALYST

    style KMSLC fill:#e8f0fe,color:#000,stroke:#1a73e8
    style Buckets fill:#e3f2fd,color:#000,stroke:#0d47a1
    style SA fill:#fce4ec,color:#000,stroke:#b71c1c
    style IAMLC fill:#f5f5f5,color:#000,stroke:#666
```

### Security Controls

| Control | Implementation | Details |
|---------|---------------|---------|
| **Encryption at rest** | CMEK via Cloud KMS | Customer-managed keys with automatic rotation (90 days) |
| **Encryption in transit** | TLS 1.3 | Enforced for all GCS access (HTTPS, gRPC) |
| **Bucket-level IAM** | Principle of least privilege | Separate SAs for ingest, process, and read |
| **Uniform bucket-level access** | Enabled | Disables ACLs; all access via IAM |
| **Object retention** | Retention Policy | 7-year minimum for curated data |
| **VPC-SC** | VPC Service Controls | Prevents data exfiltration outside the perimeter |
| **Audit logging** | Data Access audit logs | All reads and writes logged to Cloud Logging |

---

## F. GCS Bucket Structure

```
gcs://data-platform-{env}/
├── landing/                           # Incoming data — temporary (TTL: 24h)
│   ├── sales/
│   ├── marketing/
│   └── iot/
├── raw/                               # Bronze — immutable, append-only
│   ├── sales/
│   │   └── {source}/
│   │       └── year={YYYY}/
│   │           └── month={MM}/
│   │               └── day={DD}/
│   │                   └── {file_id}.avro
│   ├── marketing/
│   └── iot/
├── clean/                             # Silver — validated, deduplicated
│   ├── sales/
│   │   └── orders/
│   │       └── event_date={YYYY-MM-DD}/
│   │           └── part-{nnnnn}.parquet
│   └── customers/
├── curated/                           # Gold — ready for consumption
│   ├── order_summary/
│   │   └── order_date={YYYY-MM-DD}/
│   │       └── part-{nnnnn}.parquet
│   ├── customer_360/
│   └── marketing_attribution/
└── temp/                              # Transient work — TTL: 7 days
    ├── staging/
    └── exports/
```

---

> **Next**: [03_data_warehouse.md](./03_data_warehouse.md) — Data Warehouse Architecture
