# Enterprise Data Lake — Medallion Architecture

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![Polars](https://img.shields.io/badge/data-polars-orange.svg)](https://www.pola.rs/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A local-first Enterprise Data Lake implementing the **Medallion Architecture**
(Bronze → Silver → Gold) for e-commerce analytics. Built with **Python 3.12**
and **Polars** for high-performance data processing, entirely dependency-free
from cloud services (GCP/AWS/Azure).

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                        Medallion Architecture                 │
├────────────┬──────────────────┬───────────────────────────────┤
│   BRONZE   │     SILVER       │          GOLD                │
│   (Raw)    │    (Clean)       │       (Curated)              │
├────────────┼──────────────────┼───────────────────────────────┤
│            │                  │                               │
│  orders/   │    dedup         │  orders/       (enriched)    │
│  customers │ →  null-handling │  customers/    (SCD Type 2)  │
│  products  │    schema-check  │  products/     (catalog)     │
│  events/   │    type-cast     │  daily_agg/    (KPIs)        │
│            │    date-std      │                               │
│  (as-is)   │    str-norm      │  _GOVERNANCE/                │
│            │                  │    ├─ catalog.yaml           │
│            │                  │    ├─ lineage.json           │
│            │                  │    └─ dictionary.md          │
└────────────┴──────────────────┴───────────────────────────────┘
```

### Layers

| Layer | Directory | Description | Partitioning |
|-------|-----------|-------------|--------------|
| **Bronze** | `raw/` | Immutable landing zone. Raw data as-is with injected quality issues (duplicates, nulls, inconsistent casing) for realistic downstream processing. | By date |
| **Silver** | `clean/` | Deduplicated, validated, schema-enforced, with standardized types. Nulls handled via configurable strategy (drop/fill/default). | By date |
| **Gold** | `curated/` | Business-ready datasets with enrichment, SCD Type 2 dimension, pre-aggregated KPIs, and full governance metadata. | By date (orders, daily_agg) |

### Datasets

| Dataset | Source | Description |
|---------|--------|-------------|
| **Orders** | Synthetic | E-commerce orders with line items. Enriched with customer and product details in Gold. |
| **Customers** | Synthetic | Customer profiles with loyalty tiers and region codes. SCD Type 2 tracking in Gold. |
| **Products** | Synthetic | Product catalog with 5 categories, pricing, cost, and margin calculations. |
| **Events** | Synthetic | User behavioral events (page views, searches, cart adds, purchases). |

### Data Flow

```
ingest_raw.py ──→ raw/ (Parquet, partitioned by date)
                       │
                       ▼
                transform_clean.py ──→ clean/ (Parquet, partitioned by date)
                                           │
                                           ▼
                                    build_curated.py ──→ curated/ (Parquet + governance)
```

---

## Quick Start

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

### Setup

```bash
# Clone or navigate to the project
cd 01-data-lake

# Install dependencies (using uv — recommended)
uv pip install polars rich pyyaml pytest

# Or with pip
pip install polars rich pyyaml pytest
```

### Run the Full Pipeline

```bash
# Step 1: Ingest raw data (Bronze)
python scripts/ingest_raw.py

# Step 2: Transform to clean (Silver)
python scripts/transform_clean.py

# Step 3: Build curated datasets (Gold)
python scripts/build_curated.py
```

### Run with Custom Parameters

```bash
# Smaller dataset for testing
python scripts/ingest_raw.py --orders 100 --customers 50 --products 20 --events 200

# Specify output directories
python scripts/ingest_raw.py --output-dir ../raw

# Different null handling strategy
python scripts/transform_clean.py --null-strategy drop

# Dry-run (validate without writing)
python scripts/transform_clean.py --dry-run

# Custom fill values for nulls
python scripts/transform_clean.py --null-strategy fill --fill-values '{"channel": "unknown"}'

# Process specific datasets only
python scripts/transform_clean.py --datasets orders,customers
```

### Run Tests

```bash
pytest tests/ -v
```

---

## Script Reference

### `scripts/ingest_raw.py` — Bronze Ingestion

Generates synthetic e-commerce data and writes partitioned Parquet files.

| Argument | Default | Description |
|----------|---------|-------------|
| `--orders` | 1,000 | Number of orders to generate |
| `--customers` | 200 | Number of customers to generate |
| `--products` | 50 | Number of products to generate |
| `--events` | 5,000 | Number of events to generate |
| `--days` | 30 | Date range for data spread |
| `--output-dir` | `raw` | Output directory for Parquet files |
| `--seed` | 42 | Random seed for reproducibility |

**Features:**
- Synthetic data with realistic distributions (tier weights, channel mix, etc.)
- Intentional quality issues: ~2% duplicates, ~3% nulls in optional fields
- Data quality metrics collection (null counts, duplicates, numeric stats)
- Rich progress bars and DQ report tables
- Structured logging with `logging` module

### `scripts/transform_clean.py` — Silver Transformation

Reads from `raw/`, applies cleaning pipeline, writes to `clean/`.

| Argument | Default | Description |
|----------|---------|-------------|
| `--raw-dir` | `raw` | Path to raw (Bronze) layer |
| `--clean-dir` | `clean` | Path to clean (Silver) layer |
| `--null-strategy` | `default` | Null handling: `drop`, `fill`, or `default` |
| `--fill-values` | — | JSON string of per-column fill values |
| `--datasets` | all | Comma-separated list of datasets to process |
| `--dry-run` | — | Validate without writing output |

**Transformation pipeline per dataset:**
1. Schema validation and type casting
2. Date format standardization
3. String normalization (lowercase + trim)
4. Exact duplicate row removal
5. Null handling (configurable strategy)
6. Final schema enforcement

### `scripts/build_curated.py` — Gold Curation

Reads from `clean/`, builds business-ready datasets and governance metadata.

| Argument | Default | Description |
|----------|---------|-------------|
| `--clean-dir` | `clean` | Path to clean (Silver) layer |
| `--curated-dir` | `curated` | Path to curated (Gold) layer |

**Curated outputs:**
- **`orders/`** — Orders enriched with customer name, email, tier, region, and product details
- **`customers/`** — Customer master with SCD Type 2 metadata (surrogate key, version, validity dates)
- **`products/`** — Product catalog with absolute margin, profit margin %, and markup %
- **`daily_aggregates/`** — Pre-computed daily KPIs: order volume, revenue, AOV, new customers, event counts

**Governance metadata (`_GOVERNANCE/`):**
- `catalog.yaml` — Data catalog with field-level descriptions, types, and partition info
- `lineage.json` — Column-level lineage tracking (source → transformation → target)
- `dictionary.md` — Business glossary with domain concept definitions

---

## Data Quality

The pipeline collects and reports quality metrics at each stage:

| Metric | Description |
|--------|-------------|
| **Row count** | Total records per dataset |
| **Null counts** | Per-column and total null values |
| **Duplicate count** | Exact duplicate rows (and percentage) |
| **Numeric stats** | Min, max, mean, std for numeric columns |
| **Date range** | Min/max dates for temporal columns |

After cleaning, a transformation report shows:
- Rows before → after (with removed count)
- Nulls before → after
- Applied transformations per dataset

---

## Project Structure

```
01-data-lake/
├── README.md                      # This file
├── schemas/                       # JSON Schema definitions
│   ├── order_schema.json
│   ├── customer_schema.json
│   ├── product_schema.json
│   └── event_schema.json
├── scripts/                       # ETL pipeline scripts
│   ├── __init__.py
│   ├── ingest_raw.py              # Bronze layer ingestion
│   ├── transform_clean.py         # Silver layer transformation
│   └── build_curated.py           # Gold layer curation
├── tests/                         # Test suite
│   ├── __init__.py
│   └── test_datalake.py           # 50+ pytest tests
├── raw/                           # Bronze layer (generated)
├── clean/                         # Silver layer (generated)
└── curated/                       # Gold layer (generated)
    └── _GOVERNANCE/               # Governance metadata
        ├── catalog.yaml
        ├── lineage.json
        └── dictionary.md
```

---

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| **Data processing** | Polars | Columnar, lazy evaluation, faster than pandas for large datasets |
| **File format** | Parquet (Zstd) | Columnar storage with compression, predicate pushdown, schema enforcement |
| **Partitioning** | Hive-style (`col=val/`) | Standard for data lakes, works with Spark, Trino, DuckDB |
| **Null strategy** | Configurable (drop/fill/default) | Different use cases need different strategies |
| **SCD Type** | Type 2 (customers) | Preserves full dimension history, required for accurate historical reporting |
| **Governance** | YAML + JSON + Markdown | Machine-readable (catalog, lineage) + human-readable (dictionary) |
| **No cloud deps** | 100% local | Portfolio project runs anywhere without GCP/AWS credentials |
| **Error handling** | Structured logging + try/except | Each script continues on error (fail-fast for arg validation) |

---

## Schema Reference

See `schemas/` for JSON Schema definitions of all raw datasets.

| Dataset | Columns | Key Constraints |
|---------|---------|-----------------|
| Orders | 10 | order_id (PK), customer_id (FK), product_id (FK), status enum |
| Customers | 7 | customer_id (PK), tier enum, region 1–10 |
| Products | 7 | product_id (PK), category/subcategory hierarchy |
| Events | 7 | event_id (PK), customer_id (FK), event_type enum, device enum |

---

## Extending the Project

Ideas for enhancement:
- Add **DuckDB** for SQL-based analytics queries on the curated layer
- Add **dbt** models for transformation documentation
- Add **Great Expectations** for production-grade data quality
- Replace synthetic generation with **real data sources** (CSV, API, database)
- Add **incremental processing** (only process new partitions)
- Deploy to **Cloud Storage** as the data lake backend
