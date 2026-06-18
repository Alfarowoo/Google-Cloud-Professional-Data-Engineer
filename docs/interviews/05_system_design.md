# System Design — 15 Scenarios

> Real-world data platform design scenarios with architecture, tradeoffs, and scaling considerations.

---

## How to Approach System Design Questions

**Framework**:

1. **Clarify requirements** (2–3 min)
   - Functional: What does the system need to do?
   - Non-functional: Scale, latency, durability, cost, consistency

2. **Estimate scale** (2 min)
   - Data volume, throughput, storage, number of users
   - Write vs read ratio

3. **High-level design** (5 min)
   - First sketch — draw the main components
   - Data flow from ingestion to consumption

4. **Deep dive** (10–15 min)
   - Detail specific components
   - Technology choices with rationale
   - Data model / schema

5. **Tradeoffs** (5 min)
   - What alternatives did you consider?
   - Why did you choose X over Y?

6. **Scaling + Security** (5 min)
   - How does this scale to 10x?
   - Security: IAM, encryption, VPC-SC, audit

---

## Scenario 1: Real-Time Fraud Detection System

### Business Context
A fintech company needs to detect fraudulent transactions in real-time (< 100ms latency) while maintaining 99.99% uptime.

### Requirements

**Functional**:
- Process 100K transactions/second at peak
- Score each transaction for fraud risk (0–100)
- Block high-risk (> 90) transactions in real-time
- Flag medium-risk (70–90) for manual review
- Allow low-risk (< 10) transactions to proceed instantly
- Update ML model daily with new labeled data

**Non-functional**:
- P99 latency < 100ms for scoring
- 99.99% availability
- Exactly-once processing for fraud decisions
- Audit trail for all decisions
- Data retention: 7 years (regulatory)

### Architecture

```
                         ┌─────────────┐
                         │  Merchant    │
                         │  App / POS   │
                         └──────┬──────┘
                                │ Transaction event
                                v
┌───────────────────────────────────────────────────────┐
│                  Global HTTP LB                         │
└──────────────────────┬────────────────────────────────┘
                       │
                       v
┌───────────────────────────────────────────────────────┐
│        Cloud Run (Transaction Ingest API)              │
│        - Validate, enrich, dedup                       │
└──────────────────────┬────────────────────────────────┘
                       │
          ┌────────────┼────────────┐
          │            │            │
          v            v            v
┌────────────────┐ ┌────────┐ ┌──────────────┐
│  Pub/Sub Topic │ │        │ │  Cloud       │
│  (transactions) │ │ Redis  │ │  Monitoring  │
└───────┬────────┘ │ (Cache)│ │  & Logging   │
        │          │        │ └──────────────┘
        v          └────────┘
┌─────────────────────────────────────┐
│  Dataflow Streaming Pipeline        │
│  ├── Feature extraction             │
│  ├── Lookup: user history (30d)     │
│  ├── Lookup: merchant risk profile  │
│  ├── ML inference (model)           │
│  └── Risk scoring                   │
└──────────────────┬──────────────────┘
                   │
          ┌────────┼────────┐
          │        │        │
          v        v        v
┌───────────┐ ┌────────┐ ┌──────────┐
│ Decision  │ │ BigQuery│ │ Pub/Sub │
│ Topic     │ │ Audit  │ │ Alerts  │
└─────┬─────┘ └────────┘ └──────────┘
      │
      v
┌──────────────┐
│  Cloud Run   │
│  Decision    │
│  Handler     │
└──────┬───────┘
       │
       v
  Merchant Response
  (< 100ms)
```

### Technology Choices

| Component | Choice | Rationale |
|-----------|--------|-----------|
| API gateway | Cloud Run | Autoscaling to zero, pay per request, sub-second cold start |
| Ingestion | Pub/Sub | Auto-scaling, durable, 31-day retention for reprocessing |
| Processing | Dataflow | Exactly-once, stateful, auto-scaling, streaming ML inference |
| Feature store | Redis (online) + BQ (offline) | < 1ms lookup latency for online features |
| ML inference | Dataflow with model | No network call (in-process inference), low latency |
| Audit storage | BigQuery | Columnar for query performance, 7-year retention via partition expiration |
| Decision pub/sub | Pub/Sub (separate topic) | Decouples scoring from handling |

### Data Model

```sql
-- Raw transactions
CREATE TABLE raw.transactions (
    transaction_id STRING NOT NULL,
    merchant_id STRING NOT NULL,
    customer_id STRING NOT NULL,
    amount FLOAT64,
    currency STRING,
    timestamp TIMESTAMP,
    device_fingerprint STRING,
    ip_address STRING,
    -- ... other fields
) PARTITION BY DATE(timestamp)
  CLUSTER BY customer_id;

-- Scored transactions
CREATE TABLE audit.scored_transactions (
    transaction_id STRING,
    risk_score FLOAT64,
    decision STRING, -- APPROVED, BLOCKED, REVIEW
    model_version STRING,
    feature_vector STRING, -- JSON
    inference_latency_ms INT64,
    timestamp TIMESTAMP,
);

-- Aggregated features (updated in Dataflow)
CREATE TABLE features.customer_features (
    customer_id STRING,
    feature_date DATE,
    tx_count_1h INT64,
    tx_count_24h INT64,
    avg_amount_7d FLOAT64,
    max_amount_7d FLOAT64,
    velocity_by_country STRING, -- JSON
    -- ... other features
) PARTITION BY feature_date;
```

### Tradeoffs

| Decision | Alternative | Tradeoff |
|----------|-------------|----------|
| In-process inference | External prediction service | + Lower latency, - Model update requires pipeline restart |
| Dataflow streaming | Cloud Functions scoring | + Stateful, exactly-once, - Higher base latency vs simple function |
| Redis feature store | Cloud Bigtable | + Lower latency, - Less durable, simpler data model |
| Pub/Sub for ingestion | Kafka on GKE | + Zero ops, auto-scale, - Less control over partitioning |

### Scaling Considerations

- **Dataflow**: `maxNumWorkers=200` with Streaming Engine
- **Pub/Sub**: Auto-scales to 10M+ msg/s, one topic with multiple subscriptions
- **Redis Cluster**: Shard by customer_id, 50+ nodes for 100K TPS
- **BigQuery**: Partitioned by date, clustered by customer, 7-year retention via lifecycle

### Security

- VPC-SC perimeter: Dataflow workers can't exfiltrate data
- CMEK for all storage at rest
- PII fields encrypted at column level in BQ
- Audit logging for all predictions
- Service accounts with least privilege per component

---

## Scenario 2: Customer 360 Data Platform

### Business Context
A retail company with 50M customers wants a unified view across sales, support, marketing, and web analytics.

### Requirements
- 360-degree view of each customer (profile, purchases, support tickets, web behavior)
- Queryable in < 5 seconds for any customer
- Daily batch updates from 12 source systems
- Same-day freshness for web behavior
- Data sharing with marketing team (subset of data)

### Architecture

```
Source Systems (12) → Datastream / Cloud Storage → Pub/Sub → Dataflow
                                                              ↓
                                                     BigQuery Bronze Layer
                                                              ↓
                                                     dbt / Dataflow (Silver)
                                                              ↓
                                                     BigQuery Silver Layer
                                                    (Customer 360 views)
                                                    ┌──────┬──────┬──────┐
                                                    │ BQ   │ BQ   │ BQ   │
                                                    │ View │ Mart │ API  │
                                                    └──────┴──────┴──────┘
                                                         ↓        ↓
                                                    Looker    Cloud Run API
                                                    Dashboard (for CRM)
```

### Technology Choices
- **Ingestion**: Datastream for CDC from transactional DBs, Cloud Storage + Transfer for files
- **Processing**: Dataflow (streaming for web), dbt on Cloud Run (batch transformations)
- **Storage**: BigQuery with partitioned + clustered tables
- **Serving**: BigQuery views + Cloud Run API for low-latency lookups
- **Orchestration**: Cloud Composer (Airflow)
- **Governance**: Dataplex for data catalog + lineage

### Tradeoffs
- **Single BQ dataset vs per-source datasets**: Single dataset simplifies queries but needs careful IAM
- **Real-time vs batch merging**: Use BQ merge for nightly batch + Dataflow for near-real-time
- **Pre-joined views vs query-time joins**: Pre-join for performance in Looker, raw tables for flexibility

---

## Scenario 3: Marketing Attribution System

### Business Context
A SaaS company needs to attribute revenue to marketing channels (last-click, multi-touch, time-decay).

### Requirements
- Track customer journey across email, ads, social, web, sales
- Support multiple attribution models
- Queryable by campaign, channel, date
- Daily refresh with 3-day lookback for late conversions
- Handle 500M events/day

### Architecture

```
Events (clicks, impressions, conversions)
        ↓
   Pub/Sub Topic
        ↓
   Dataflow Streaming Pipeline
   ├── Dedup + validate
   ├── Sessionize by user
   └── Write raw events to BigQuery
        ↓
   Cloud Composer (nightly DAG)
   ├── dbt: attribution models (last-click, multi-touch)
   ├── dbt: windowed path analysis
   └── dbt: incremental merge to curated tables
        ↓
   BigQuery Curated → Looker
   (attribution_mart)
```

### Data Model

```sql
-- Raw touchpoints
CREATE TABLE raw.touchpoints (
    touchpoint_id STRING,
    user_id STRING,
    channel STRING,
    campaign STRING,
    event_type STRING, -- impression, click, conversion
    timestamp TIMESTAMP,
    revenue FLOAT64,   -- NULL for non-conversion events
    session_id STRING,
) PARTITION BY DATE(timestamp)
  CLUSTER BY user_id;

-- Attribution output
CREATE TABLE curated.attribution (
    attribution_date DATE,
    channel STRING,
    campaign STRING,
    model_type STRING, -- last_click, linear, time_decay, positional
    attributed_revenue FLOAT64,
    conversions INT64,
    -- ...
);

-- Simple last-click attribution (dbt model)
SELECT
    channel,
    campaign,
    SUM(revenue) AS attributed_revenue
FROM (
    SELECT
        user_id,
        revenue,
        LAST_VALUE(channel IGNORE NULLS) OVER (
            PARTITION BY user_id
            ORDER BY timestamp
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS channel,
        LAST_VALUE(campaign IGNORE NULLS) OVER (
            PARTITION BY user_id
            ORDER BY timestamp
        ) AS campaign,
    FROM raw.touchpoints
    WHERE event_type = 'conversion'
)
GROUP BY channel, campaign;
```

### Tradeoffs
- **Session vs path-based**: Sessions are simpler but lose cross-session journeys
- **Daily vs hourly refresh**: Daily is sufficient for marketing reports, lower cost
- **Pre-computed vs query-time**: Pre-compute for Looker dashboards; raw tables for ad-hoc analysis
- **3-day lookback vs full window**: Balances accuracy vs cost; conversion windows are typically short

---

## Scenario 4: Recommendation Engine

### Business Context
An e-commerce platform wants personalized product recommendations for 10M active users.

### Requirements
- Real-time recommendations on product page
- Batch daily recommendations for email
- Multiple recommendation types: "similar products", "frequently bought together", "customers also viewed"
- Cold-start handling for new users & products
- < 50ms P99 response time for API

### Architecture

```
Offline (daily):
User Events → Dataflow → Feature Store (offline) → Training Pipeline → Models
Product Catalog → Dataflow → Product Embeddings → Vector Index (Matching Engine)

Online (real-time):
User Request → Cloud Run API → Feature Store (online) → Model Inference
                                     ↓
                        Matching Engine (semantic search)
                                     ↓
                        Ranking + Diversity → Response
```

### Technology Choices
- **Embeddings**: Vertex AI Embeddings API or custom Two-Tower model
- **Similarity search**: Vertex AI Matching Engine for billion-scale vector search
- **Online features**: Redis (user history, recent clicks, cart contents)
- **Offline features**: BigQuery (user purchase history, product catalog)
- **Training**: Vertex AI Training (TensorFlow Recommenders)
- **AB testing**: Cloud Run with traffic splitting

### Tradeoffs
- **Collaborative vs content-based**: Collaborative (user-item) is more accurate but needs history; content-based handles cold-start better
- **Pre-computed vs real-time**: Pre-compute top-N for all users (costly but fast); real-time compute for active sessions
- **Matching Engine vs simple cosine**: Matching Engine for 10M+ vectors; simple cosine for smaller catalogs (< 1M)
- **Diversity vs relevance**: Pure relevance → filter bubble; add diversity layer for exploration

---

## Scenario 5: Data Quality Monitoring Platform

### Business Context
A data team needs to monitor quality across 500+ tables and alert before bad data reaches business reports.

### Requirements
- Monitor freshness, completeness, uniqueness, referential integrity
- Alert via Slack/PagerDuty on quality failures
- Automated data quality dashboards
- Historical tracking of quality scores
- Support custom quality rules per table

### Architecture

```
Quality Rules (YAML Config) → Cloud Storage
        ↓
Cloud Composer (Airflow DAG)
   ├── Schedule quality checks per table
   ├── Execute SQL checks in BigQuery
   └── Write results to BigQuery
        ↓
BigQuery (quality_metrics)
   ├── daily_scores
   └── check_results
        ↓
Looker Studio (Dashboard) + Pub/Sub (Alerts)
```

### Data Quality Rules Example

```yaml
tables:
  - name: sales.orders
    schedule: hourly
    checks:
      - name: freshness
        query: "SELECT MAX(ordered_at) FROM sales.orders"
        warn_if: "> 3600"  # 1 hour behind
        critical_if: "> 14400"  # 4 hours behind
      - name: row_count
        query: "SELECT COUNT(*) FROM sales.orders WHERE DATE(ordered_at) = CURRENT_DATE()"
        warn_if: "< 10000"
        critical_if: "< 1000"
      - name: completeness_amount
        query: "SELECT COUNTIF(amount IS NULL) / COUNT(*) FROM sales.orders"
        warn_if: "> 0.01"  # 1% null
        critical_if: "> 0.05"
      - name: uniqueness_order_id
        query: "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM sales.orders"
        warn_if: "> 100"
        critical_if: "> 1000"
```

### Tradeoffs
- **Pre-compute vs on-query**: Pre-compute quality scores is simpler but can miss issues; on-query checking is more expensive
- **Table-level vs row-level**: Row-level quality is more thorough but 100x more expensive
- **Automated vs manual rules**: Automated (schema inference) catches unknown problems; manual rules are more precise

---

## Scenario 6: Streaming Analytics for IoT

### Business Context
A manufacturing company monitors 1M IoT sensors across factories. Need real-time anomaly detection and hourly aggregate reporting.

### Requirements
- 1M devices, each reporting every 5 seconds (200K events/sec peak)
- Real-time anomaly detection (temperature, vibration, pressure)
- Aggregate by factory, line, machine (hourly)
- 30-day hot storage, 1-year cold storage
- Alert on anomalies within 10 seconds

### Architecture

```
IoT Devices → IoT Core / MQTT → Pub/Sub Topic (telemetry)
        ↓
Dataflow Streaming Pipeline
   ├── Parse + validate telemetry
   ├── Windowing: FixedWindows(5s) for rolling averages
   ├── Anomaly detection (streaming z-score + IQR)
   ├── Enrich with machine metadata (side input)
   └── Fan-out:
       ├── BigQuery (hot: partitioned by date, 30d)
       └── Pub/Sub (alerts) → Cloud Functions → Notification
        ↓
Cloud Composer (nightly)
   └── Move 30d+ data to Cloud Storage (Parquet, coldline)
```

### Data Model

```sql
-- Hot table (last 30 days, streaming writes)
CREATE TABLE iot.hot_telemetry (
    device_id STRING,
    timestamp TIMESTAMP,
    temperature FLOAT64,
    vibration FLOAT64,
    pressure FLOAT64,
    is_anomaly BOOL,
    anomaly_score FLOAT64,
) PARTITION BY DATE(timestamp)
  CLUSTER BY device_id
  OPTIONS (partition_expiration_days = 30);

-- Cold table (historical, batch loaded from Parquet)
-- External table on Cloud Storage
CREATE EXTERNAL TABLE iot.cold_telemetry
OPTIONS (
    uris = ['gs://iot-cold-data/*.parquet'],
    format = 'PARQUET'
);
```

### Tradeoffs
- **Pub/Sub vs Pub/Sub Lite**: Pub/Sub Lite for predictable, high-volume telemetry (1/10th cost)
- **Hot partition + cold GCS vs BQ all the way**: Hot/cold saves 70% storage cost
- **Streaming anomaly detection vs batch**: Streaming catches issues in seconds; batch allows more sophisticated models
- **Session vs fixed windows**: Session windows for anomaly correlation; fixed windows for aggregates

---

## Scenario 7: Data Mesh Architecture

### Business Context
An enterprise with 20+ domains (Sales, Marketing, Finance, Supply Chain) wants each domain to own its data while enabling cross-domain analytics.

### Requirements
- Domain ownership: Each domain publishes data products
- Central governance: Common standards for quality, schema, access
- Self-service: Any domain can discover and consume any data product
- Federated compute: Don't centralize all data in one warehouse
- 100+ data products, growing

### Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                    Central Governance Layer                       │
│  Dataplex Catalog + Data Quality + IAM + Policy Management       │
└──────────────────────────────────────────────────────────────────┘
         │                    │                     │
┌────────▼──────┐  ┌─────────▼──────┐  ┌──────────▼────────┐
│   Sales Domain │  │  Marketing     │  │  Finance Domain   │
│   Dataplex Zone│  │  Domain        │  │  Dataplex Zone    │
│                │  │  Dataplex Zone │  │                   │
│  ┌──────────┐  │  │  ┌──────────┐ │  │  ┌─────────────┐  │
│  │ Sales    │  │  │  │ Campaign  │ │  │  │ Financial   │  │
│  │ Pipeline │  │  │  │ Pipeline  │ │  │  │ Pipeline    │  │
│  └───┬──────┘  │  │  └────┬─────┘ │  │  └──────┬──────┘  │
│      │         │  │       │       │  │         │         │
│  ┌───▼──────┐  │  │  ┌────▼─────┐ │  │  ┌──────▼──────┐  │
│  │ Data     │  │  │  │ Data     │ │  │  │ Data       │  │
│  │ Products │  │  │  │ Products │ │  │  │ Products   │  │
│  └──────────┘  │  │  └──────────┘ │  │  └─────────────┘  │
└────────────────┘  └───────────────┘  └────────────────────┘
                           │
                           v
              ┌───────────────────────┐
              │ Cross-Domain Analytics │
              │ (BQ Analytics Hub)     │
              └───────────────────────┘
```

### Technology Choices
- **Governance**: Dataplex (central policy management, catalog, lineage)
- **Storage**: Each domain uses their own BigQuery dataset / Cloud Storage bucket
- **Sharing**: Analytics Hub for cross-domain data exchange
- **Compute**: Each domain has its own Dataflow / Dataproc
- **Catalog**: Dataplex Data Catalog with custom metadata

### Tradeoffs
- **Central vs federated governance**: Central ensures consistency but can be a bottleneck; federated gives domains freedom but risks fragmentation
- **Analytics Hub vs direct BQ access**: Analytics Hub provides clean data contracts; direct access is simpler but harder to govern
- **Data product granularity**: Fine-grained (table-level) products = more flexibility, more management overhead

---

## Scenario 8: Multi-Region Data Platform

### Business Context
A global company needs data available in US, EU, and Asia with low-latency access and regulatory compliance (GDPR, CCPA).

### Requirements
- Data stored in region where it was generated (data residency)
- Global analytics queries (aggregate across regions)
- < 100ms read latency for regional dashboards
- Disaster recovery: RPO 1 hour, RTO 4 hours
- Cross-region consistency (eventual consistency acceptable)

### Architecture

```
┌──────────────┐   ┌──────────────┐   ┌──────────────┐
│  Region: US   │   │  Region: EU   │   │  Region: APAC│
│               │   │               │   │               │
│ Pub/Sub →     │   │ Pub/Sub →     │   │ Pub/Sub →     │
│ Dataflow →    │   │ Dataflow →    │   │ Dataflow →    │
│ BQ (us-*)     │   │ BQ (eu-*)     │   │ BQ (asia-*)  │
│               │   │               │   │               │
│ Cloud Storage │   │ Cloud Storage │   │ Cloud Storage │
└───────┬───────┘   └───────┬───────┘   └───────┬───────┘
        │                   │                   │
        │    ┌──────────────┴──────────────┐    │
        └────►    Global Analytics Layer    ◄────┘
             │                              │
             │  BQ Analytics Hub (cross-    │
             │  region queries)             │
             │  Cloud Storage (Parquet,     │
             │  cross-region bucket)        │
             └──────────────────────────────┘
```

### Technology Choices
- **Regional ingestion**: Per-region Pub/Sub topics + Dataflow pipelines
- **Regional storage**: BigQuery in each region (data residency)
- **Cross-region analytics**: BigQuery Omni (cross-cloud) or Analytics Hub
- **Cross-region data transfer**: Cloud Storage Transfer Service
- **DR**: BigQuery cross-region dataset copy (scheduled), Cloud Storage dual-region bucket

### Tradeoffs
- **Single BQ vs regional BQ with federated queries**: Single BQ violates data residency; regional BQ with analytics hub enables cross-region queries with compliance
- **Synchronous vs async replication**: Async (eventual consistency) for performance; sync for stronger consistency but higher latency
- **Active-active vs active-passive DR**: Active-active for zero downtime but higher cost; active-passive for lower cost but RTO > 0

---

## Scenario 9: Cost Optimization Framework

### Business Context
A company's GCP bill grew 3x in 6 months. Need a framework to understand, control, and optimize data costs.

### Requirements
- Cost allocation by team, project, dataset
- Automated cost anomaly detection
- Budget alerts with approval workflow
- Cost optimization recommendations
- Zero-impact on existing pipelines

### Architecture

```
Cost Sources:
  ├── BigQuery (slot usage, storage, streaming inserts)
  ├── Dataflow (worker hours, shuffle, streaming engine)
  ├── Pub/Sub (throughput, storage)
  ├── Cloud Storage (storage class, retrieval)
  └── Cloud Composer (worker hours)

Ingestion:
  Cloud Billing Export → BigQuery (billing datasets)

Analysis:
  dbt models for cost allocation:
   ├── cost_by_team (labels-based)
   ├── cost_by_dataset (INFO_SCHEMA-based)
   ├── cost_anomalies (day-over-day changes)
   └── cost_optimization (idle resources, wasted slots)

Visualization + Alerting:
  Looker Studio (dashboard)
  Cloud Monitoring (alerts)
  Pub/Sub + Cloud Functions (automated actions)
```

### Key Metrics to Track

```sql
-- BigQuery slot utilization
SELECT
    project_id,
    user_email,
    job_type,
    ROUND(SUM(total_slot_ms) / 3600000, 2) AS slot_hours,
    ROUND(SUM(total_bytes_billed) / POW(1024, 4), 2) AS TiB_billed,
FROM `region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT`
WHERE DATE(creation_time) = CURRENT_DATE()
GROUP BY 1, 2, 3
ORDER BY slot_hours DESC;

-- Dataflow cost
SELECT
    job_id,
    job_type,
    MAX(vcpu_count) AS max_vcpus,
    ROUND(AVG(vcpu_count), 1) AS avg_vcpus,
    SUM(IF(job_type = 'streaming', 
        vcpu_count * TIMESTAMP_DIFF(end_time, start_time, SECOND), 0)) / 3600
        AS streaming_core_hours,
FROM `region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT` -- Dataflow cost metrics
```

### Optimization Strategies

| Area | Action | Savings |
|------|--------|---------|
| BigQuery | Partition + cluster unused tables | 40–60% |
| BigQuery | Convert to reservations (flat 1-yr) | 30–50% |
| BigQuery | Materialized views for repeated queries | 50–80% |
| BigQuery | Delete unused tables (last access > 90d) | Storage cost |
| Dataflow | Use FlexRS for batch | 30–40% |
| Dataflow | Rightsize workers (avoid over-provisioning) | 20–40% |
| Cloud Storage | Autoclass or lifecycle to colder tiers | 50–70% |
| Pub/Sub | Use Pub/Sub Lite for high volume | 80–90% |

---

## Scenario 10: Event-Driven Microservices Data Platform

### Business Context
A company migrating from monolith to microservices needs a data platform that supports event-driven communication between services.

### Requirements
- Services communicate via events (no direct coupling)
- Each service owns its data (database-per-service)
- Cross-service queries via materialized views
- Event sourcing for critical business entities
- 50+ microservices

### Architecture

```
┌────────┐    ┌────────┐    ┌────────┐    ┌────────┐
│ Order  │    │Payment │    │Inventory│    │Shipping│
│ Service│    │Service │    │Service  │    │Service │
└───┬────┘    └───┬────┘    └────┬────┘    └────┬───┘
    │             │              │              │
    └─────────────┴──────────────┴──────────────┘
                         │
                    Pub/Sub (Event Bus)
                         │
              ┌──────────┴──────────┐
              │                     │
              v                     v
        ┌──────────┐         ┌────────────┐
        │ Service  │         │ Data       │
        │ Databases│         │ Platform   │
        │ (Cloud   │         │            │
        │  SQL,    │         │ Dataflow → │
        │  Spanner)│         │ BigQuery   │
        └──────────┘         └────────────┘
                                   │
                          Looker (cross-service BI)
```

### Event Schema

```json
{
  "event_id": "evt_12345",
  "event_type": "order.placed",
  "event_version": 1,
  "producer": "order-service",
  "timestamp": "2024-06-18T10:30:00Z",
  "trace_id": "trace_abc",
  "data": {
    "order_id": "ORD-789",
    "customer_id": "CUST-456",
    "items": [
      {"product_id": "PROD-123", "quantity": 2, "price": 29.99}
    ],
    "total": 59.98
  }
}
```

### Tradeoffs
- **Event sourcing vs state storage**: Event sourcing provides full audit trail but more storage and complexity
- **Database-per-service vs shared DB**: Per-service gives autonomy; shared DB simplifies cross-service queries
- **Async vs sync events**: Async for resilience; sync when consistency is critical (rare in this architecture)

---

## Scenario 11: Data Catalog and Lineage System

### Business Context
A data team of 50 engineers needs a system to discover datasets, understand data lineage, and manage metadata across 1000+ tables.

### Requirements
- Search datasets by name, column, tag
- Column-level lineage for transformations
- Business glossary with custom tags
- Impact analysis: "Which reports use this column?"
- Integration with BigQuery, Dataflow, dbt

### Architecture

```
Metadata Sources:
  ├── BigQuery (tables, views, routines)
  ├── dbt (models, tests, docs)
  ├── Dataflow (pipeline metadata)
  ├── Cloud Storage (file metadata)
  └── Custom (business glossary)

Collection Layer:
  Dataplex Catalog (auto-discovery + crawlers)
  dbt docs (auto-published to GCS)

Storage:
  Dataplex → BigQuery (metadata tables)
  dbt docs → Cloud Storage (static site)

Search + Discovery:
  Data Catalog UI + API
  Looker (business dashboards)
  Custom portal (Cloud Run)
```

### Key Metadata Queries

```sql
-- Find all tables containing customer_email
SELECT * FROM region-us.INFORMATION_SCHEMA.COLUMNS
WHERE column_name LIKE '%email%'
  AND table_catalog = 'my_project';

-- Lineage: which views depend on this table?
SELECT * FROM region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT
WHERE statement_type = 'CREATE_VIEW'
  AND query LIKE '%raw.customers%';

-- Impact analysis: find downstream consumers
-- (Using Data Catalog API for full lineage)
```

### Tradeoffs
- **Auto-discovery vs manual curation**: Auto-discovery is fast but may miss business context; manual adds quality but is slow to maintain
- **Dataplex vs custom catalog**: Dataplex is managed, integrates natively; custom gives full control but significant build effort
- **Dbt docs as catalog vs separate tool**: dbt docs are great for dbt models; supplement with Dataplex for other sources

---

## Scenario 12: Real-Time Dashboard for Executive KPIs

### Business Context
Executives need a real-time dashboard showing revenue, active users, orders, and system health.

### Requirements
- < 5 second latency for dashboard updates
- 99.9% availability
- Historical comparison (today vs yesterday vs last week)
- Drill-down capability (global → region → store)
- Handle traffic spikes (holiday sales)

### Architecture

```
User Events → Pub/Sub → Dataflow → BigQuery (raw)
                                      ↓
                              Pre-aggregation Pipeline
                              (streaming: 1-min windows)
                                      ↓
                              BigQuery (aggregated KPIs)
                                      ↓
                              Looker Studio / BI Engine
```

### Pre-Aggregation Strategy

```sql
-- Pre-aggregated KPI table (updated every minute by Dataflow)
CREATE TABLE dashboards.realtime_kpis (
    window_start TIMESTAMP,
    metric_name STRING,      -- revenue, active_users, orders, etc.
    dimension STRING,        -- overall, region:US, store:123
    value FLOAT64,
    previous_value FLOAT64,  -- yesterday same window
);

-- BI Engine accelerates this query
SELECT * FROM dashboards.realtime_kpis
WHERE window_start >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR)
ORDER BY window_start DESC;
```

### Technology Choices
- **BI Engine**: 50 GB reservation for sub-second dashboard queries
- **Dataflow**: 1-minute fixed windows with early firings every 10 seconds
- **BigQuery**: Pre-aggregated tables with BI Engine for acceleration

### Scaling
- BI Engine: up to 50 GB per reservation (scale by adding more)
- Dataflow: autoscaling from 5–100 workers based on load
- Pub/Sub: auto-scales to traffic volume

---

## Scenario 13: Data Lakehouse on GCP

### Business Context
A company wants to combine data lake flexibility with warehouse performance using open formats.

### Requirements
- Open formats (Parquet, Iceberg) for lake data
- ACID transactions on lake data
- Both BigQuery and Spark can query the same data
- Fine-grained security (row-level, column-level)
- Incremental processing

### Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                      Cloud Storage (Data Lake)                    │
│                                                                   │
│  gs://data-lake/                                                 │
│  ├── bronze/     (raw data, Parquet, append-only)                │
│  ├── silver/     (cleaned, validated)                            │
│  └── gold/       (aggregated, Iceberg format)                    │
└──────────────────────┬───────────────────────────────────────────┘
                       │
          ┌────────────┴────────────┐
          │                         │
          v                         v
┌──────────────────┐    ┌──────────────────┐
│   BigLake Tables  │    │   Dataproc/Spark  │
│   (BigQuery)      │    │   (Spark SQL)     │
│                   │    │                   │
│   - Row-level     │    │   - Same data     │
│     security      │    │   - Iceberg       │
│   - Column-level  │    │     support       │
│     security      │    │   - Hive          │
│   - Metadata      │    │     metastore     │
│     caching       │    └──────────────────┘
└──────────────────┘
```

### Key Components

```sql
-- BigLake table on Iceberg data
CREATE OR REPLACE EXTERNAL TABLE lakehouse.gold_sales
WITH CONNECTION `my-project.us.biglake-connection`
OPTIONS (
    format = 'ICEBERG',
    uris = ['gs://data-lake/gold/sales/']
);

-- Row-level security
CREATE ROW ACCESS POLICY us_sales
ON lakehouse.gold_sales
GRANT TO ('group:us-analysts@example.com')
FILTER USING (region = 'US');
```

### Tradeoffs
- **Lakehouse vs pure warehouse**: Lakehouse enables open format portability; pure warehouse (BigQuery) is higher performance
- **Iceberg vs Delta vs Hudi**: Iceberg is most open (Apache), best GCP support; Delta has better Spark integration; Hudi is optimized for upserts
- **Metadata caching**: Improves performance but introduces staleness; tune refresh frequency

---

## Scenario 14: GDPR Compliance Data Platform

### Business Context
A company needs a data platform that supports GDPR right-to-deletion, data portability, and audit tracking.

### Requirements
- Delete all data for a user within 30 days of request
- Export all data for a user within 30 days
- Track all data processing (personal data lineage)
- Classification of PII at ingestion
- Data retention limits (max 7 years)

### Architecture

```
Data Ingestion → Cloud DLP (PII classification) → Tagged data
                         ↓
              ┌──────────┴──────────┐
              │    BigQuery          │
              │    (tagged columns)  │
              │                     │
              │ Policy Tags:        │
              │  - pii_identifier   │
              │  - pii_sensitive    │
              │  - pii_contact      │
              └──────────┬──────────┘
                         │
              ┌──────────┴──────────┐
              │  Deletion Pipeline   │
              │  (Cloud Composer)    │
              │                     │
              │  user deletion flow: │
              │  1. Find all tables  │
              │     with user_id     │
              │  2. Delete or        │
              │     anonymize rows   │
              │  3. Log deletion     │
              │  4. Confirm          │
              └──────────────────────┘
```

### Deletion Implementation

```python
# Cloud Composer DAG for GDPR deletion
def delete_user_data(user_id, **kwargs):
    # Find all tables with user_id column
    tables = bq.query("""
        SELECT table_catalog, table_schema, table_name
        FROM `region-us.INFORMATION_SCHEMA.COLUMNS`
        WHERE column_name = 'user_id'
          AND table_catalog = 'my_project'
    """)
    
    for table in tables:
        full_table = f"{table.table_catalog}.{table.table_schema}.{table.table_name}"
        
        # Option 1: Delete rows
        bq.query(f"DELETE FROM {full_table} WHERE user_id = '{user_id}'")
        
        # Option 2: Anonymize (retain analytics, remove PII)
        bq.query(f"""
            UPDATE {full_table}
            SET 
                email = SHA256(email),
                name = 'REDACTED',
                phone = NULL
            WHERE user_id = '{user_id}'
        """)
    
    # Log deletion request
    bq.query(f"""
        INSERT INTO audit.gdpr_deletions (user_id, deleted_at, tables_affected)
        VALUES ('{user_id}', CURRENT_TIMESTAMP(), {len(tables)})
    """)
```

### Tradeoffs
- **Delete vs anonymize**: Delete removes all trace but loses analytics; anonymize retains trends while removing PII
- **Soft delete vs hard delete**: Soft delete (flag) for quick rollback; hard delete for compliance
- **Real-time vs batch deletion**: Batch (daily) is simpler and cheaper; real-time is better for SLA compliance

---

## Scenario 15: Real-Time Personalization Engine

### Business Context
A media streaming service wants to personalize content recommendations in real-time based on user behavior.

### Requirements
- < 100ms response time for homepage
- Real-time updates as user interacts (click, watch, pause)
- 100M users, 10B events/month
- Support exploration vs exploitation (balance new content vs proven)
- Cold-start for new users (< 5 interactions)

### Architecture

```
User Interaction → Pub/Sub (events) → Dataflow (feature computation)
                                                        ↓
                                              ┌──────────────────┐
                                              │ Feature Store     │
                                              │ (Cloud Bigtable)  │
                                              │                   │
                                              │ - Real-time       │
                                              │   features        │
                                              │ - 7-day window    │
                                              │ - User embeddings │
                                              └────────┬─────────┘
                                                       │
User Request → Cloud Run API → Feature Lookup → Model Inference
                                                    ↓
                                         ┌──────────────────┐
                                         │ Candidate         │
                                         │ Generation        │
                                         │                   │
                                         │ - Collaborative   │
                                         │ - Content-based   │
                                         │ - Trending        │
                                         └────────┬─────────┘
                                                  │
                                         ┌────────┴─────────┐
                                         │ Ranking +        │
                                         │ Diversity        │
                                         └────────┬─────────┘
                                                  │
                                            Response (20 items)
```

### Feature Store Schema

```sql
-- Bigtable schema for real-time features
-- Row key: user_id#feature_type
-- Column families:
--   recent: watched_ids, clicked_ids, search_queries
--   stats: watch_time_1h, watch_time_24h, completion_rate
--   embeddings: user_embedding
--   exploration: cohort, novelty_score

-- BigQuery for offline training
CREATE TABLE features.user_features_training (
    user_id STRING,
    feature_date DATE,
    watch_time_7d FLOAT64,
    completion_rate_7d FLOAT64,
    genre_diversity FLOAT64,
    top_genres ARRAY<STRING>,
    device_type STRING,
    subscription_tier STRING,
    -- ...
) PARTITION BY feature_date;
```

### Tradeoffs
- **Pre-computed candidate sets vs real-time**: Pre-compute reduces latency but may be stale; real-time is fresher but expensive
- **Exploration vs exploitation**: Epsilon-greedy (simple), Upper Confidence Bound (adaptive), Thompson Sampling (Bayesian, most principled)
- **User-based vs session-based**: User-based for long-term personalization; session-based for immediate context
- **Embedding vs rule-based**: Embeddings capture subtle patterns; rules are interpretable and handle cold-start better
