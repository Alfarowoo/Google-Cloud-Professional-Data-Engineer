# Enterprise Data Warehouse — Star Schema on BigQuery

A production-grade data warehouse designed for Google Cloud's BigQuery, demonstrating enterprise star-schema modeling, SCD Type 2 dimensional history, columnar optimization, and query cost governance.

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Star Schema Design](#star-schema-design)
3. [SCD Type 2 — Slowly Changing Dimensions](#scd-type-2--slowly-changing-dimensions)
4. [Partitioning & Clustering Strategy](#partitioning--clustering-strategy)
5. [Query Optimization Tips](#query-optimization-tips)
6. [Cost Analysis & Governance](#cost-analysis--governance)
7. [Project Structure](#project-structure)
8. [Getting Started](#getting-started)
9. [Running the Tests](#running-the-tests)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                     Presentation Layer                       │
│         (Looker, Data Studio, Connected Sheets, API)         │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                     Analytics Layer                           │
│     sql/analytics/ — KPI dashboards, CLTV, ROI, trends      │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                       Star Schema                             │
│  ┌────────────┐  ┌────────────────────────┐  ┌────────────┐ │
│  │  dim_date   │  │    Fact Tables          │  │ dim_region │ │
│  │  dim_product│──│  fact_sales             │──│ dim_campaign││
│  │  dim_cust.  │  │  fact_orders            │  └────────────┘ │
│  └────────────┘  │  fact_marketing          │                 │
│                  └────────────────────────┘                  │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                     Data Loading Layer                        │
│   data/ — CSV seed data (generated offline, no GCP deps)     │
│   scripts/load_warehouse.py — Polars-based ETL + SCD merge   │
│   scripts/data_generator.py — Realistic synthetic data gen   │
└─────────────────────────────────────────────────────────────┘
```

## Star Schema Design

### Fact Tables

| Table | Grain | Rows (est.) | Description |
|-------|-------|-------------|-------------|
| `fact_sales` | Line item (per sale) | ~5M | Individual product sales with channel, status, pricing |
| `fact_orders` | Order header | ~500K | Order-level metrics: shipping, tax, fulfillment |
| `fact_marketing` | Campaign × Day × Region | ~200K | Daily ad performance by source |

### Dimension Tables

| Table | Type | Rows | Description |
|-------|------|------|-------------|
| `dim_date` | Conformed | 4,018 | 10-year date dimension (2020–2030) |
| `dim_customer` | SCD Type 2 | ~500K | Customer with full change history |
| `dim_product` | Static | 500 | Product catalog with category hierarchy |
| `dim_region` | Static | 25 | Geographic hierarchy (region → country → territory) |
| `dim_campaign` | Static | 200 | Marketing campaign metadata |

### Key Design Decisions

- **Surrogate keys** (customer_sk, product_sk): Decouple the warehouse from source system IDs, enabling SCD tracking without PK conflicts.
- **Degenerate dimension** (order_id in fact_sales): Retained for order-level grouping without creating a separate order dimension.
- **Pre-calculated metrics** (total_amount, profit_amount): Computed at insert time to avoid repeated calculation in analytic queries.
- **Nullable campaign_id**: Organic/unattributed sales use NULL rather than a synthetic "no campaign" row (avoids fan-out issues in joins).

---

## SCD Type 2 — Slowly Changing Dimensions

### What is SCD Type 2?

SCD Type 2 preserves **full history** of dimension attribute changes. When a customer's tracked attributes change, the existing row is *expired* and a *new* row is inserted with updated values. This allows point-in-time analysis: "What tier was this customer when they placed this order?"

### Implementation

**Table structure** (`dim_customer`):

```sql
customer_sk  INT       -- Surrogate PK (unique per version)
customer_id  INT       -- Natural key (same across versions)
name         STRING    -- Tracked attribute
tier         STRING    -- Tracked attribute
valid_from   TIMESTAMP -- When this version became active
valid_to     TIMESTAMP -- When this version was superseded (NULL = current)
is_current   BOOL      -- TRUE for the active version
version      INT       -- Monotonically increasing per customer_id
```

**Merge procedure** (`09_scd_type2_procedure.sql`):

1. **Stage** incoming customer data in `stg_customer`.
2. **Expire** current rows where tracked attributes differ.
3. **Insert** new version rows with incremented version numbers.
4. **Audit** the merge in `audit_scd_merge` for observability.

### Querying with SCD Type 2

```sql
-- Point-in-time join: customer tier AS IT WAS when the sale happened
SELECT fs.sale_id, fs.total_amount, c.tier AS tier_at_sale
FROM fact_sales fs
JOIN dim_customer c
  ON fs.customer_id = c.customer_id
 AND TIMESTAMP(d.full_date) BETWEEN c.valid_from AND COALESCE(c.valid_to, TIMESTAMP('9999-12-31'))
```

### SCD Type 2 vs. Type 1

| Dimension | Strategy | Rationale |
|-----------|----------|-----------|
| Customer | Type 2 | Tier changes, region moves, name changes are business-significant |
| Product | Type 1 | Price/category changes overwritten; historical not needed |
| Campaign | Type 1 | Budget/date updates overwrite; fact table carries attribution |
| Region | Static | Rarely changes; no tracking needed |

---

## Partitioning & Clustering Strategy

### Partitioning Decisions

| Table | Partition Key | Type | Partitions | Rationale |
|-------|--------------|------|------------|-----------|
| `dim_date` | `date_id` (INT) | Range | 4,018 | Tiny table; partitioning is for join compatibility |
| `dim_customer` | `RANGE_BUCKET(customer_sk, ...)` | Range | 10 | Even distribution across buckets; supports SK range scans |
| `fact_sales` | `date_id` (INT) | Range | ~3,650 | **All** queries filter by date; 1 partition = 1 day |
| `fact_orders` | `date_id` (INT) | Range | ~3,650 | Same strategy as fact_sales for cross-fact JOINs |
| `fact_marketing` | `date_id` (INT) | Range | ~3,650 | Marketing reports always slice by date range |

### Clustering Decisions

| Table | Cluster Columns | Rationale |
|-------|----------------|-----------|
| `dim_customer` | `is_current, tier` | Active-customer queries + tier segmentation |
| `dim_product` | `category, is_active` | Category-level aggregation |
| `dim_campaign` | `campaign_type, channel` | Campaign performance slicing |
| `fact_sales` | `channel, order_status` | Channel comparison + status filtering |
| `fact_orders` | `is_completed, region_id` | Funnel analysis + geographic slice |
| `fact_marketing` | `source, campaign_id` | Cross-platform performance + campaign drill-down |

### Partition Pruning Example

```sql
-- Without date filter: scans ALL 3,650 partitions → ~1.8 GB
SELECT COUNT(*) FROM fact_sales;

-- With date filter: prunes to 1 partition → ~0.5 MB
SELECT COUNT(*) FROM fact_sales WHERE date_id = 20250601;

-- With range: prunes to ~31 partitions → ~15 MB
SELECT COUNT(*) FROM fact_sales WHERE date_id BETWEEN 20250601 AND 20250630;
```

**Rule of thumb**: A date-filtered query scans ~1/365 of the table per day of data requested.

---

## Query Optimization Tips

### 1. Always Filter by Partition Column

```sql
-- ✗ Bad — full scan
SELECT SUM(total_amount) FROM fact_sales;

-- ✓ Good — partition pruned
SELECT SUM(total_amount) FROM fact_sales
WHERE date_id BETWEEN 20250101 AND 20251231;
```

### 2. Filter by Cluster Columns

```sql
-- With partition + cluster pruning
SELECT channel, SUM(total_amount)
FROM fact_sales
WHERE date_id = 20250601          -- Partition prune
  AND channel = 'online'          -- Cluster prune (block-level)
  AND order_status = 'completed'  -- Cluster prune
GROUP BY channel;
```

### 3. Aggregate Before Joining

```sql
-- ✓ Efficient: reduce rows before dimension join
WITH daily AS (
  SELECT date_id, channel, SUM(total_amount) AS rev
  FROM fact_sales
  WHERE date_id BETWEEN 20250101 AND 20251231
  GROUP BY date_id, channel
)
SELECT d.full_date, daily.channel, daily.rev
FROM daily
JOIN dim_date d ON daily.date_id = d.date_id;
```

### 4. Use Specific Columns, Not `SELECT *`

BigQuery is columnar — reading fewer columns reads less data.

### 5. Materialize Repeated Patterns

```sql
CREATE MATERIALIZED VIEW daily_sales_mv AS
SELECT date_id, channel, order_status,
       COUNT(*) AS orders, SUM(total_amount) AS revenue
FROM fact_sales
GROUP BY date_id, channel, order_status;
```

---

## Cost Analysis & Governance

### Pricing Model

- **On-demand**: $5.00 per TB processed ($0.005/GB)
- **Flat-rate**: Slot-based (reserved capacity)
- **Free tier**: 1 TB/month query processing

### Estimated Costs

| Query Pattern | Data Scanned | Estimated Cost |
|--------------|-------------|----------------|
| Single-day sales (pruned) | ~0.5 MB | ~$0.0000025 |
| Monthly dashboard | ~15 MB | ~$0.000075 |
| Yearly trend | ~350 MB | ~$0.00175 |
| Full table scan (AVOID) | ~1.8 GB | ~$0.009 |

### Cost Monitoring

Use `INFORMATION_SCHEMA.JOBS` to track costs:

```sql
SELECT user_email, ROUND(SUM(total_bytes_processed) * 5e-12, 6) AS cost
FROM `region-us`.INFORMATION_SCHEMA.JOBS
WHERE creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
GROUP BY user_email ORDER BY cost DESC;
```

See `sql/analytics/cost_analysis.sql` for the full monitoring suite.

---

## Project Structure

```
03-data-warehouse/
├── README.md                      # This file
├── ddl/                           # BigQuery DDL scripts
│   ├── 01_dim_date.sql            # Date dimension + population
│   ├── 02_dim_customer.sql        # Customer dimension (SCD Type 2)
│   ├── 03_dim_product.sql         # Product dimension
│   ├── 04_dim_region.sql          # Region dimension
│   ├── 05_dim_campaign.sql        # Campaign dimension
│   ├── 06_fact_sales.sql          # Sales fact (partitioned)
│   ├── 07_fact_orders.sql         # Orders fact
│   ├── 08_fact_marketing.sql      # Marketing fact
│   └── 09_scd_type2_procedure.sql # SCD Type 2 merge procedure
├── sql/analytics/                 # Analytical queries
│   ├── daily_sales_kpi.sql        # Daily revenue, orders, AOV
│   ├── customer_lifetime_value.sql # CLTV by customer tier
│   ├── product_performance.sql    # Category-level performance
│   ├── channel_attribution.sql    # Channel comparison
│   ├── scd_type2_history.sql      # Customer version history
│   ├── inventory_turnover.sql     # Product velocity analysis
│   ├── marketing_roi.sql          # Campaign ROI calculation
│   ├── monthly_comparison.sql     # MoM and YoY growth
│   ├── partition_pruning_test.sql # Test partition elimination
│   └── cost_analysis.sql          # Cost estimation + optimization
├── scripts/                       # Python ETL & data generation
│   ├── data_generator.py          # Standalone synthetic data gen
│   └── load_warehouse.py          # Full loader + SCD Type 2 proc
├── tests/                         # Test suite
│   └── test_warehouse.py          # Schema, integrity, SCD, metrics
└── data/                          # CSV seed data (generated)
```

---

## Getting Started

### Prerequisites

- Python 3.10+
- [Polars](https://pola.rs/) (`pip install polars`)
- NumPy (`pip install numpy`)
- [pytest](https://docs.pytest.org/) (`pip install pytest`)
- (Optional) Google Cloud SDK for BigQuery deployment

### 1. Generate Data (Offline, No GCP Required)

```bash
cd 03-data-warehouse

# Generate all seed data to console
python scripts/data_generator.py

# Generate and save CSVs to data/
python scripts/data_generator.py --output data/

# Or use the full loader with SCD Type 2
python scripts/load_warehouse.py --data-dir data/
```

### 2. Deploy to BigQuery

```bash
# Upload CSVs to GCS
gsutil cp data/*.csv gs://your-bucket/data/

# Load each table (example for dim_date)
bq load --source_format=CSV \
  --autodetect \
  your_project.your_dataset.dim_date \
  gs://your-bucket/data/dim_date.csv

# Create dimension tables from DDL
bq query --nouse_legacy_sql < ddl/01_dim_date.sql
bq query --nouse_legacy_sql < ddl/02_dim_customer.sql
# ... repeat for all DDL files

# Load fact tables
bq load --source_format=CSV \
  your_project.your_dataset.fact_sales \
  gs://your-bucket/data/fact_sales.csv

# Run SCD Type 2 merge
bq query --nouse_legacy_sql < ddl/09_scd_type2_procedure.sql
```

### 3. Run Analytics

```bash
# Run KPI queries
bq query --nouse_legacy_sql < sql/analytics/daily_sales_kpi.sql
bq query --nouse_legacy_sql < sql/analytics/customer_lifetime_value.sql
```

---

## Running the Tests

The test suite validates schema correctness, referential integrity, SCD Type 2 logic, and data quality.

```bash
cd 03-data-warehouse

# Run all tests
python -m pytest tests/test_warehouse.py -v

# Run specific test groups
python -m pytest tests/test_warehouse.py -v -k "test_scd"
python -m pytest tests/test_warehouse.py -v -k "test_schema"
python -m pytest tests/test_warehouse.py -v -k "test_referential"
python -m pytest tests/test_warehouse.py -v -k "test_metric"
```

**What the tests cover:**

| Test Class | Tests | Description |
|-----------|-------|-------------|
| `TestSchemaValidation` | 9 | All 8 tables have correct columns and data types |
| `TestReferentialIntegrity` | 9 | All FK relationships are valid (no orphans) |
| `TestSCDType2` | 7 | Current flag, timestamps, versioning, no overlaps |
| `TestDataQuality` | 8 | Ranges, calculations, formats, date coverage |
| `TestAggregatedMetrics` | 4 | Revenue, AOV, conversion rates within expectations |
| `TestPerformance` | 2 | Row count sanity checks |

---

## License

This project is for portfolio demonstration purposes. Free to use and adapt.

---

*Built for Google Cloud Professional Data Engineer certification portfolio.*
