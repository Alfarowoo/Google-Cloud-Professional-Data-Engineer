# Enterprise ETL Pipeline

Production-grade ETL pipeline for Google Cloud Data Engineering portfolio. Ingests data from CSV, JSON, and REST API sources, validates against schemas and business rules, transforms with enrichment, and loads into a data lake as partitioned Parquet files with a BigQuery-compatible SQLite mock.

## Architecture

```
Sources ──▶ Extract ──▶ Validate ──▶ Transform ──▶ Load ──▶ BigQuery
 (CSV)        │            │              │            │        (Parquet/
 (JSON)       │       ┌────┘              │            │       SQLite)
 (API)        │       ▼                   │            │
              │   Error Queue (DLQ)       │            │
              │       │                   │            │
              │       ▼                   │            │
              │   Alerting / Metrics      │            │
              └───────────────────────────┴────────────┘
```

### Pipeline Stages

| Stage | Description |
|-------|-------------|
| **Extract** | Reads data from configured sources (CSV, JSON Lines, REST API) with retry, pagination, and error handling |
| **Validate** | Applies schema validation, business rules, and quality checks; routes failures to the Dead Letter Queue |
| **Transform** | Cleans, standardizes, enriches, and aggregates data |
| **Load** | Writes partitioned Parquet files to the data lake and inserts into BigQuery (SQLite mock locally) |

## Project Structure

```
02-etl/
├── config/
│   └── pipeline_config.yaml      # Pipeline configuration
├── pipelines/
│   ├── etl_batch.py              # Main orchestrator
│   ├── utils.py                  # Shared utilities (logging, config, DLQ, retry, metrics)
│   ├── extractors/
│   │   ├── base.py               # Abstract extractor
│   │   ├── csv_extractor.py      # CSV file reader
│   │   ├── json_extractor.py     # JSON Lines reader
│   │   └── api_extractor.py      # REST API client with pagination
│   ├── validators/
│   │   ├── base.py               # Abstract validator + ValidationResult
│   │   ├── schema_validator.py   # JSON Schema validation
│   │   ├── business_validator.py # Business rules (prices, dates, FK)
│   │   └── quality_validator.py  # Null rate, range, format, uniqueness
│   ├── transformers/
│   │   ├── base.py               # Abstract transformer
│   │   ├── data_cleaner.py       # Column standardization, trimming, dedup
│   │   ├── data_enricher.py      # Date dims, margin, tax, tier ranks
│   │   └── aggregator.py         # Daily sales, category, segment aggregation
│   └── loaders/
│       ├── base.py               # Abstract loader
│       ├── parquet_loader.py     # Partitioned Parquet writer
│       └── bigquery_loader.py    # BigQuery / SQLite mock loader
├── sources/
│   ├── api_mock.py               # FastAPI mock e-commerce API
│   ├── Dockerfile.api            # Dockerfile for API mock
│   ├── requirements.txt           # Source dependencies
│   ├── data/
│   │   ├── orders.csv            # Sample orders (50 records)
│   │   └── customers.json        # Sample customers (50 records)
│   └── schemas/                  # JSON Schema files (copied from 01-data-lake)
├── tests/
│   ├── conftest.py               # Shared fixtures
│   ├── test_extractors.py        # Extractor unit tests
│   ├── test_validators.py        # Validator unit tests
│   ├── test_transformers.py      # Transformer unit tests
│   ├── test_pipeline.py          # Integration tests
│   └── test_error_handling.py    # Retry, DLQ, checkpoint tests
├── run.py                        # CLI entry point
└── README.md
```

## Setup

### Prerequisites

- Python 3.12+
- pip

### Installation

```bash
# From the project root (Google Cloud Professional Data Engineer)
pip install -r requirements.txt

# Or install 02-etl dependencies directly
cd 02-etl
pip install fastapi uvicorn pandas faker  # for the API mock
pip install polars pyyaml click pyarrow   # for the pipeline
```

### Running the API Mock (optional, for API source)

```bash
# Start the mock REST API server
cd 02-etl
python -m uvicorn sources.api_mock:app --host 0.0.0.0 --port 8000 --reload

# Or using Docker
cd sources
docker build -t etl-api-mock -f Dockerfile.api .
docker run -p 8000:8000 etl-api-mock
```

The API serves the following endpoints:

| Endpoint | Description |
|----------|-------------|
| `GET /api/health` | Health check |
| `GET /api/orders?date_from=&date_to=&limit=&offset=` | Order data |
| `GET /api/customers?updated_since=&limit=&offset=` | Customer data |
| `GET /api/products?category=&limit=&offset=` | Product catalog |
| `GET /api/events?event_type=&limit=&offset=` | Web events |

Features: pagination, simulated latency (100–500ms), 5% random errors, rate limiting (100 req/min/IP).

## Usage

### CLI

```bash
# Run all sources
python run.py

# Run specific sources
python run.py --sources csv,json
python run.py --sources api --api-url http://localhost:8000

# Validate only (skip transform and load)
python run.py --sources csv --validate-only

# Dry run (show what would be done)
python run.py --dry-run

# Fail fast on first error
python run.py --fail-fast

# Custom output directory
python run.py --output-dir ../01-data-lake/curated

# Override SQLite database path
python run.py --sqlite-db data/mock.db
```

### Pipeline Options

| Option | Default | Description |
|--------|---------|-------------|
| `--sources` | `csv,json,api` | Comma-separated source list |
| `--config` | `config/pipeline_config.yaml` | Config file path |
| `--api-url` | — | Override API base URL |
| `--validate-only` | `false` | Skip transform and load |
| `--dry-run` | `false` | Print planned actions only |
| `--fail-fast` | `false` | Stop on first error |
| `--output-dir` | — | Override Parquet output directory |
| `--log-level` | `INFO` | Logging level (DEBUG, INFO, WARNING, ERROR) |
| `--sqlite-db` | — | Override SQLite database path |

### Python API

```python
from pipelines.etl_batch import ETLPipeline

# Initialize with config
pipeline = ETLPipeline(
    config_path="config/pipeline_config.yaml",
    overrides={"source_api_enabled": False},
)

# Run the pipeline
metrics = pipeline.run(sources=["csv", "json"])

# Inspect results
print(f"Loaded: {metrics.records_loaded}")
print(f"Errors: {metrics.total_errors}")
print(f"Elapsed: {metrics.elapsed_seconds:.2f}s")
```

## Configuration

See `config/pipeline_config.yaml` for full configuration reference. Key sections:

```yaml
sources:
  csv:
    path: "sources/data/orders.csv"
    schema: "sources/schemas/order_schema.json"
  json:
    path: "sources/data/customers.json"
  api:
    base_url: "http://localhost:8000"
    batch_size: 1000

validation:
  fail_fast: false
  null_threshold: 0.05

retry:
  max_attempts: 3
  base_delay: 1.0

loading:
  format: "parquet"
  output_dir: "../01-data-lake/raw"
  partition_by: "date"
```

## Key Features

### Structured Logging

All pipeline logs include a unique correlation ID for tracing a single run across stages:

```json
{"timestamp": "2026-06-18T11:30:00", "level": "INFO", "message": "Pipeline started",
 "correlation_id": "etl-a1b2c3d4e5f6", ...}
```

### Dead Letter Queue

Failed records are sent to the DLQ with metadata (source, stage, error, correlation_id) and flushed to JSON Lines files in `logs/dlq/`.

### Retry with Exponential Backoff

Configurable retry with full jitter:
- Base delay: 1s (default)
- Exponential: 2^attempt
- Max delay: 60s
- Full jitter: `random(0, min(max_delay, base_delay * 2^attempt))`

### Checkpoint Tracking

Completed stages are persisted to `logs/checkpoints/` so interrupted pipelines can resume without reprocessing completed stages.

### Metrics Collection

Pipeline metrics (records extracted, validated, transformed, loaded, errors, latency) are collected per run and written to `logs/metrics/`.

## Testing

```bash
# Run all tests
cd 02-etl
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=pipelines --cov-report=term-missing

# Run specific test file
python -m pytest tests/test_extractors.py -v

# Run integration tests (requires API mock or mocking)
python -m pytest tests/test_pipeline.py -v -k "not api_mock"
```

### Test Structure

| Test File | Coverage |
|-----------|----------|
| `test_extractors.py` | CSV, JSON, API extractors — valid/invalid input, pagination, auth |
| `test_validators.py` | Schema, business, quality validators — edge cases, violations |
| `test_transformers.py` | Cleaner, enricher, aggregator — date dims, margin, grouping |
| `test_pipeline.py` | E2E runs, config loading, checkpoint tracking, API mock integration |
| `test_error_handling.py` | Retry mechanism, DLQ, metrics, correlation IDs |

## Data Flow

```
CSV ─────────────────────────┐
                              ├──▶ Extract ──▶ Validate ──▶ Transform ──▶ Parquet
JSON ─────────────────────────┘                                  │            │
                                                                  │            ▼
API ──▶ Paginate ──▶ Retry ──▶ Parse ──▶ Validate ──▶ Enrich ──┘       BigQuery
                                                                        (SQLite)
```

## Error Handling Strategy

| Layer | Strategy |
|-------|----------|
| **Extraction** | Retry with backoff for transient failures; skip malformed rows |
| **Validation** | Route invalid records to DLQ with error metadata; configurable fail-fast |
| **Transform** | Fail-fast on unexpected exceptions; log context for debugging |
| **Loading** | Idempotent writes; append mode preserves existing data |
| **Orchestration** | Per-source checkpoint tracking; DLQ flush on completion |
