# Cost Optimization Architecture

> **Document**: 08_cost_optimization.md
> **Purpose**: Strategies and patterns for optimizing GCP spend across storage, compute, BigQuery, and data pipelines.

---

## A. Cloud Storage Tiering Lifecycle

```mermaid
flowchart LR
    subgraph Bucket["GCS Bucket Strategy"]
        LANDING[/landing/]
        RAW[/raw/]
        CLEAN[/clean/]
        CURATED[/curated/]
        TEMP[/temp/]
    end

    subgraph Classes["Storage Classes"]
        STD[Standard\n$0.020/GB]
        NL[Nearline\n$0.010/GB]
        CL[Coldline\n$0.004/GB]
        ARC[Archive\n$0.0012/GB]
    end

    subgraph LifecyclePol["Lifecycle Policies"]
        L1["Landing: Delete after 24h"]
        L2["Raw: Standard 30d --> Nearline 60d --> Coldline\n--> Archive at 365d --> Delete at 2555d (7yr)"]
        L3["Clean: Standard 30d --> Coldline 90d\n--> Archive at 365d --> Delete at 2555d"]
        L4["Curated: Standard 30d\n--> Archive at 365d --> Delete at 2555d"]
        L5["Temp: Delete after 7 days"]
    end

    LANDING --> L1
    RAW --> L2
    CLEAN --> L3
    CURATED --> L4
    TEMP --> L5

    L1 -->|Initial| STD
    L2 -->|30d tier change| NL
    L2 -->|90d tier change| CL
    L2 -->|365d tier change| ARC
    L2 -->|2555d| DELETE[Delete]

    STD -.-> LANDING
    STD -.-> RAW
    STD -.-> CLEAN
    STD -.-> CURATED
    STD -.-> TEMP

    style Bucket fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Classes fill:#fff3e0,color:#000,stroke:#fbbc04
    style LifecyclePol fill:#e8f5e9,color:#000,stroke:#34a853
    style DELETE fill:#fce4ec,color:#000,stroke:#c62828
```

### Storage Cost Comparison (10 TB Data Lake Scenario)

| Layer | Volume | Without Lifecycle | With Lifecycle | Savings |
|-------|--------|-------------------|----------------|---------|
| **Landing** | 100 GB (transient) | $2/mo | $0 (delete after 24h) | 100% |
| **Raw (Bronze)** | 5 TB | $102/mo | ~$40/mo | 61% |
| **Clean (Silver)** | 3 TB | $61/mo | ~$18/mo | 70% |
| **Curated (Gold)** | 2 TB | $41/mo | ~$25/mo | 39% |
| **Temp** | 500 GB | $10/mo | $0 (delete after 7d) | 100% |
| **Total** | 10.5 TB | ~$216/mo | ~$83/mo | **62% savings** |

---

## B. BigQuery Slot Management

```mermaid
flowchart TB
    subgraph Workloads["BigQuery Workload Types"]
        ETL[ETL Pipelines\nScheduled nightly\nPredictable volume]
        BI[BI Dashboards\nDaytime interactive\nModerate concurrency]
        ADHOC[Ad-hoc Analysis\nUnpredictable\nVarying complexity]
        ML[ML Training\nResource-intensive\nBatch jobs]
    end

    subgraph Strategies["Slot Management Strategies"]
        ONDEMAND[On-Demand Pricing\n$5/TB processed\nGood for < 5 TB/mo]
        FLEX[Flex Slots\nShort-term commitment\nHourly billing]
        MONTHLY[Monthly Commitment\n1 year / 3 year\n~40% discount]
    end

    subgraph Recommendation["Recommended Hybrid Approach"]
        HYBRID_DESCRIPTION["Baseline: 100 flex slots ($2/mo commitment)\nFor ETL + BI steady state\n\nOn-Demand: For ad-hoc queries\nCap at 1 TB per query\n\nAutoscaling: Peak ML training\nAuto-add up to 500 slots"]
        HYBRID_COST["Cost:\nBaseline slots: ~$2,000/mo\nSpillover on-demand: ~$300/mo\nTotal: ~$2,300/mo\nvs.\nAll on-demand: $3,500+"]
    end

    ETL -->|Steady, predictable| MONTHLY
    BI -->|Daytime, moderate| MONTHLY
    ADHOC -->|Unpredictable, low volume| ONDEMAND
    ML -->|Resource spikes| FLEX

    MONTHLY --> Recommendation
    ONDEMAND --> Recommendation
    FLEX --> Recommendation

    style Workloads fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Strategies fill:#fff3e0,color:#000,stroke:#fbbc04
    style Recommendation fill:#e8f5e9,color:#000,stroke:#34a853
```

### Slot Sizing Guide

| Slot Commitment | Equivalent | Suitable For | Monthly Cost |
|----------------|------------|--------------|-------------|
| **100 slots** | ~1 TB/hr query throughput | Small team, light ETL | ~$2,000 |
| **250 slots** | ~2.5 TB/hr | Medium enterprise, daily ETL | ~$5,000 |
| **500 slots** | ~5 TB/hr | Large enterprise, streaming + batch | ~$10,000 |
| **1000 slots** | ~10 TB/hr | Heavy ML, real-time analytics | ~$20,000 |

---

## C. Query Cost Optimization

```mermaid
flowchart LR
    subgraph BestPractices["BigQuery Cost Best Practices"]
        BP1[SELECT only needed columns\nNo SELECT *]
        BP2[Use approximate functions\nAPPROX_COUNT_DISTINCT\nAPPROX_QUANTILES]
        BP3[Set max_bytes_billed\nAvoid runaway queries]
        BP4[Partition + Cluster tables\nPrune partitions early]
        BP5[Use materialized views\nFor repeated aggregations]
        BP6[Reuse query results\nCache expiration: 24h]
        BP7[Avoid CROSS JOINs\nUse INNER JOIN instead]
        BP8[Use BI Engine\nFor dashboard queries]
    end

    subgraph Impact["Cost Impact"]
        I1["SELECT * ~ 1 TB --> $5\nSELECT 3 cols ~ 10 GB --> $0.05\nSavings: 99%"]
        I2["COUNT(DISTINCT) ~ $0.50\nAPPROX_COUNT_DISTINCT ~ $0.01\nSavings: 98%"]
        I3["Uncapped query: $500\nmax_bytes_billed=1TB: $5\nSavings: 99%"]
        I4["Full table scan: $50\nPartition-pruned: $0.50\nSavings: 99%"]
    end

    BP1 --> I1
    BP2 --> I2
    BP3 --> I3
    BP4 --> I4

    style BestPractices fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Impact fill:#e8f5e9,color:#000,stroke:#34a853
```

### Query Cost Control — Configuration

```sql
-- Set per-query byte cap (prevents runaway costs)
SET @@max_bytes_billed = 1099511627776;  -- 1 TB = $5 max

-- Use BI Engine for dashboard acceleration
-- (reserves memory for frequent queries)
CREATE BI_CAPACITY `project.us-central1.bi-engine`
OPTIONS (
  size_gb = 100,
  tier = 'ENTERPRISE'
);

-- Create materialized view for dashboard
CREATE MATERIALIZED VIEW dw.dashboard_sales_mv AS
SELECT
  order_date,
  store_id,
  product_category,
  COUNT(*) AS transactions,
  SUM(total_amount) AS revenue
FROM dw.fact_sales
WHERE order_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY)
GROUP BY 1, 2, 3;
```

---

## D. Dataflow & Compute Cost Optimization

| Strategy | Impact | Implementation |
|----------|--------|----------------|
| **Use Streaming Engine** | 30-50% lower cost | Shuffle operations offloaded from worker VMs |
| **Flexible Resource Scheduling** | Up to 40% discount for batch | Dataflow batch jobs on flex-start |
| **Right-size worker type** | 20-60% savings | Use n2d (AMD) for CPU-bound, n2 for memory-bound |
| **Autoscaling limits** | Prevents over-provisioning | Set `maxWorkers` to 2x expected peak |
| **Use Dataflow Prime** | 15-25% cost reduction | Auto-optimizes resource allocation |
| **Preemptible VMs for Dataproc** | 80% discount | For transient, non-SLA Spark jobs |
| **Cloud Run min/max instances** | Cost vs. cold-start balance | Set min=1 for latency-critical, max=10 for spikes |

---

## E. Budget Alerts and Monitoring

```mermaid
flowchart TB
    subgraph Budgets["Budget Definitions"]
        B_MONTHLY[Monthly Budget: $15,000\nAll services\nAll projects]
        B_BQ[BigQuery Budget: $3,000\nPer data-project]
        B_COMPUTE[Compute Budget: $4,000\nDataflow + Dataproc + Cloud Run]
        B_STORAGE[Storage Budget: $1,000\nGCS + BigQuery storage]
    end

    subgraph Alerts["Alert Thresholds"]
        A50[50%: Email to team lead]
        A80[80%: Email to engineering manager]
        A90[90%: Email to VP + Slack #cost-alerts]
        A100[100%: PagerDuty + Slack @here\nAuto-disable non-critical pipelines]
    end

    subgraph Actions["Automated Actions"]
        ACT_BQ[BigQuery: Apply\nmax_bytes_billed quotas]
        ACT_DF[Dataflow: Reduce\nmaxWorkers by 50%]
        ACT_GCS[GCS: Skip lifecycle\nfor non-critical buckets]
        ACT_BI[Looker Studio: Switch\nto cached data source]
    end

    subgraph Dashboards["Cost Monitoring Dashboards"]
        D1[Cost by Service\nBigQuery vs Storage vs Compute]
        D2[Cost by Environment\nDev vs Staging vs Prod]
        D3[Cost by Team\nPer label: team=*]
        D4[Cost by Query\nTop 10 most expensive queries]
    end

    B_MONTHLY --> A50
    B_MONTHLY --> A80
    B_MONTHLY --> A90
    B_MONTHLY --> A100
    B_BQ --> A50
    B_BQ --> A80
    B_COMPUTE --> A80
    B_COMPUTE --> A100
    B_STORAGE --> A50
    B_STORAGE --> A90

    A90 --> ACT_BQ
    A90 --> ACT_DF
    A100 --> ACT_GCS
    A100 --> ACT_BI

    B_MONTHLY --> D1
    B_BQ --> D4
    AllBudgets["All Budgets"] --> D2
    AllBudgets --> D3

    style Budgets fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Alerts fill:#fff3e0,color:#000,stroke:#fbbc04
    style Actions fill:#fce4ec,color:#000,stroke:#c62828
    style Dashboards fill:#e8f5e9,color:#000,stroke:#34a853
```

### Cost Monitoring — Key Queries

```sql
-- Top 10 most expensive queries in the last 7 days
SELECT
  job_id,
  user_email,
  query,
  total_bytes_billed / 1e12 AS tb_billed,
  total_bytes_billed / 1e12 * 5 AS estimated_cost_usd,
  TIMESTAMP_DIFF(end_time, start_time, SECOND) AS duration_seconds
FROM `region-us`.INFORMATION_SCHEMA.JOBS
WHERE DATE(creation_time) >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)
  AND state = 'DONE'
  AND job_type = 'QUERY'
  AND error_result IS NULL
ORDER BY total_bytes_billed DESC
LIMIT 10;

-- Cost by table (last 30 days)
SELECT
  destination_table.project_id,
  destination_table.dataset_id,
  destination_table.table_id,
  COUNT(*) AS query_count,
  SUM(total_bytes_billed / 1e12 * 5) AS total_cost_usd
FROM `region-us`.INFORMATION_SCHEMA.JOBS
WHERE DATE(creation_time) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)
  AND state = 'DONE'
  AND job_type = 'QUERY'
  AND destination_table.table_id IS NOT NULL
GROUP BY 1, 2, 3
ORDER BY total_cost_usd DESC;
```

---

## F. Labeling Strategy for Cost Allocation

| Label Key | Example Value | Purpose |
|-----------|--------------|---------|
| `environment` | `prod`, `staging`, `dev` | Environment-level cost tracking |
| `team` | `data-eng`, `ml-eng`, `analytics` | Team chargeback |
| `cost-center` | `cc-120`, `cc-130` | Finance cost allocation |
| `service` | `bigquery`, `dataflow`, `gcs` | Service-level breakdown |
| `pipeline` | `sales-etl`, `ml-training` | Pipeline-specific cost tracking |
| `created-by` | `terraform`, `manual` | Governance — only Terraform-created resources in prod |

---

## G. Monthly Cost Estimate (Production)

| Category | Service | Monthly Cost | % of Total |
|----------|---------|-------------|------------|
| **Compute** | Dataflow (batch + streaming) | $3,000 | 23% |
| **Compute** | Cloud Run + Cloud Functions | $500 | 4% |
| **Compute** | Dataproc (autoscaling) | $500 | 4% |
| **Analytics** | BigQuery (slots + storage + query) | $3,000 | 23% |
| **Analytics** | Looker Studio | $100 | 1% |
| **Storage** | Cloud Storage (lifecycle optimized) | $500 | 4% |
| **Networking** | Cloud NAT + VPN + Interconnect | $400 | 3% |
| **ML/AI** | Vertex AI (training + prediction) | $1,500 | 12% |
| **ML/AI** | Document AI + Vector Search | $500 | 4% |
| **Security** | Secret Manager + KMS + DLP | $300 | 2% |
| **Monitoring** | Cloud Monitoring + Logging | $600 | 5% |
| **CI/CD** | GitHub Actions + Cloud Build | $200 | 2% |
| **Other** | Pub/Sub + IAM + Misc | $400 | 3% |
| **Total** | — | **$11,500** | 100% |

### Optimization Levers (Highest Impact First)

1. **BigQuery slot commitment** → Save 30-50% vs on-demand for steady workloads
2. **GCS lifecycle policies** → Reduce storage cost by 50-70%
3. **Dataflow Streaming Engine** → 30-50% lower worker costs
4. **Preemptible VMs for Dataproc** → 80% discount for batch Spark
5. **BI Engine reservation** → 10x faster dashboard queries at lower slot cost
6. **Query optimization (SELECT *, CROSS JOIN)** → Eliminate waste immediately

---

> **Next**: [README.md](./README.md) — Architecture Index
