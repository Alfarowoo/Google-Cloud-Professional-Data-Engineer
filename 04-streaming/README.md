# 🏗️ Project 04: Real-time Streaming Pipeline

A complete real-time event streaming pipeline for Google Cloud Data Engineering,
built to run 100% locally via Docker + Apache Beam DirectRunner.

## Architecture

```
                    ┌─────────────────────┐
                    │   Go / Python        │
                    │   Event Producer     │
                    └────────┬────────────┘
                             │ JSON over HTTP
                             ▼
                    ┌─────────────────────┐
                    │  Pub/Sub Emulator   │
                    │  (localhost:8085)   │
                    └────────┬────────────┘
                             │ Pull subscription
                             ▼
                    ┌─────────────────────┐
                    │  Apache Beam        │
                    │  (DirectRunner)     │
                    │                     │
                    │  ┌───────────────┐  │
                    │  │ Fixed Windows │  │
                    │  │ 1m · 5m · 1h  │  │
                    │  └──────┬────────┘  │
                    │         │           │
                    │  ┌──────┴────────┐  │
                    │  │ Anomaly       │  │
                    │  │ Detection(3σ) │  │
                    │  └──────┬────────┘  │
                    └─────────┼───────────┘
                              │
            ┌─────────────────┼─────────────────┐
            ▼                 ▼                  ▼
    ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
    │  Parquet     │  │  JSON        │  │  Anomaly     │
    │  Files       │  │  Metrics     │  │  Alerts      │
    │  (analytics) │  │  (dashboard) │  │  (logging)   │
    └──────────────┘  └──────┬───────┘  └──────────────┘
                             ▼
                    ┌─────────────────────┐
                    │  Looker Studio      │
                    │  Dashboard          │
                    └─────────────────────┘
```

## Event Types

| Type | Fields | Rate (default) |
|------|--------|---------------|
| **Purchase** | `order_id`, `customer_id`, `product_id`, `amount`, `timestamp` | 5/s |
| **Click** | `session_id`, `user_id`, `page_url`, `referrer`, `timestamp` | 50/s |
| **Web Event** | `event_id`, `event_type`, `page`, `device`, `browser`, `timestamp` | 100/s |
| **Transaction** | `transaction_id`, `account_id`, `amount`, `type`, `timestamp` | 10/s |

Events include realistic traffic patterns: weekday peaks, weekend lulls, and configurable burst behavior.

## Project Structure

```
04-streaming/
├── producer/                    # Event producer
│   ├── main.go                  # Go producer (high-performance)
│   ├── go.mod                   # Go module
│   ├── event_producer.py        # Python producer (lightweight fallback)
│   └── Dockerfile               # Docker image for Go producer
├── consumer/                    # Beam streaming pipeline
│   ├── streaming_pipeline.py    # Main pipeline (windowing, aggregations, anomaly detection)
│   └── deduplication.py         # Exactly-once dedup + idempotent writes
├── simulator/                   # Orchestration
│   ├── config.py                # Central configuration
│   └── run_simulator.py         # Full simulation orchestrator
├── dashboards/                  # Looker Studio
│   ├── realtime_metrics.json    # Dashboard template
│   └── README.md                # Import guide
├── tests/                       # Test suite
│   ├── test_producer.py         # Event format & distribution tests
│   ├── test_pipeline.py         # Beam pipeline unit tests (DirectRunner)
│   ├── test_deduplication.py    # Dedup logic tests
│   └── test_integration.py      # Emulator integration tests
├── docker-compose.yml           # One-command local setup
└── README.md                    # This file
```

## Prerequisites

- **Docker Desktop** (for Pub/Sub emulator)
- **Python 3.12+** with `pip`
- **Go 1.21+** (optional — to compile the Go producer; falls back to Python)
- **Java 11+** (required by Apache Beam DirectRunner for windowing)

## Quick Start

### 1. Clone & Install Dependencies

```bash
cd 04-streaming

# Python dependencies
pip install apache-beam[gcp] pyarrow requests

# Optional: Compile the Go producer
cd producer
go build -o producer .
cd ..
```

### 2. Run the Full Simulation

```bash
# One command: emulator + producer + pipeline
python simulator/run_simulator.py --duration 300
```

This will:
1. Start the Pub/Sub emulator via Docker
2. Create the topic and subscription
3. Start the Beam consumer pipeline (DirectRunner)
4. Start the event producer
5. Run for 5 minutes, then gracefully shut down
6. Collect metrics into `output/`

### 3. Inspect the Output

```bash
# Event data in Parquet format
ls output/events/

# Aggregated metrics (JSON Lines)
ls output/metrics/

# Anomaly alerts
cat output/metrics/anomalies_5m-*.jsonl

# Simulation summary
cat output/simulation_summary.json
```

### 4. Visualize in Looker Studio

See [dashboards/README.md](dashboards/README.md) for import instructions.

## Running Components Individually

### Pub/Sub Emulator Only

```bash
python simulator/run_simulator.py --emulator-only
```

### Producer Only (assumes emulator running)

```bash
# Go producer (if compiled)
export PUBSUB_EMULATOR_HOST=localhost:8085
export PROJECT_ID=dev-project
export TOPIC_ID=transactions
./producer/producer

# Or Python producer
python producer/event_producer.py --mode pubsub
```

### Pipeline Only (assumes emulator + producer running)

```bash
python consumer/streaming_pipeline.py \
    --subscription projects/dev-project/subscriptions/transactions-sub \
    --output_path ./output
```

### Stdout Mode (no emulator needed)

```bash
# Generate events to stdout, pipe into a file
python producer/event_producer.py --mode stdout > events.jsonl
```

## Configuration

Edit `simulator/config.py` or use environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `PUBSUB_EMULATOR_HOST` | `localhost:8085` | Emulator endpoint |
| `PROJECT_ID` | `dev-project` | GCP project ID |
| `TOPIC_ID` | `transactions` | Pub/Sub topic |
| `PURCHASES_PER_SEC` | `5` | Purchase event rate |
| `CLICKS_PER_SEC` | `50` | Click event rate |
| `WEB_EVENTS_PER_SEC` | `100` | Web event rate |
| `TRANSACTIONS_PER_SEC` | `10` | Transaction event rate |
| `BURST_ENABLED` | `true` | Enable traffic burst simulation |
| `simulation_duration_seconds` | `300` | Run duration in config.py |

## Pipeline Features

| Feature | Description |
|---------|-------------|
| **Windowing** | Fixed windows at 1min, 5min, and 1hr simultaneously |
| **Aggregations** | Event counts, revenue, CTR, active users |
| **Anomaly Detection** | Z-score > 3σ alerts on event rate spikes |
| **Deduplication** | Exactly-once semantics via windowed state |
| **Traffic Shaping** | Realistic daily/weekly volume patterns |
| **Graceful Shutdown** | SIGTERM/SIGINT handled by all components |

## Running Tests

```bash
# Unit tests (no external dependencies)
python -m pytest tests/ -v -k "not integration"

# All tests including integration (requires Docker)
python -m pytest tests/ -v

# Specific test file
python -m unittest tests.test_producer
python -m unittest tests.test_deduplication
python -m unittest tests.test_pipeline
```

## Deploying to Google Cloud

### Dataflow

```bash
python consumer/streaming_pipeline.py \
    --runner DataflowRunner \
    --project YOUR_PROJECT \
    --region us-central1 \
    --subscription projects/YOUR_PROJECT/subscriptions/events-sub \
    --output_path gs://YOUR_BUCKET/streaming/output \
    --window_durations 1 5 60 \
    --streaming \
    --temp_location gs://YOUR_BUCKET/temp
```

### BigQuery Alternative

Modify the pipeline to write aggregated metrics to BigQuery instead of JSON files:

```python
from apache_beam.io.gcp.bigquery import WriteToBigQuery

_ = (
    metrics
    | "WriteToBigQuery" >> WriteToBigQuery(
        table="YOUR_PROJECT:streaming_dataset.metrics",
        write_disposition=WriteToBigQuery.WriteDisposition.WRITE_APPEND,
    )
)
```

## License

This project is part of a Google Cloud Data Engineering portfolio. Free to use and modify.
