# Real-time Streaming Dashboard

Looker Studio dashboard for monitoring the streaming pipeline in real time.

## 📊 Dashboard Preview

The dashboard includes:

| Widget | Type | Data Source | Description |
|--------|------|-------------|-------------|
| Real-time Event Rate | Gauge | event_counts | Total events per second |
| Revenue (Last 5min) | Line Chart | revenue | Purchase revenue over time |
| Top Pages by Clicks | Bar Chart | ctr | Most clicked pages |
| Active Users | Scorecard | active_users | Unique sessions per window |
| Events by Type | Pie Chart | event_counts | Event type distribution |
| Anomaly Alerts | Table | anomalies | Flagged 3σ spike events |
| Event Rate Timeseries | Time Series | event_counts | Counts over time by type |

## 🔧 How to Import into Looker Studio

### Prerequisites

- A Google account (personal or Workspace)
- The pipeline must have produced metric files in `output/metrics/`

### Import Steps

1. **Generate the data**
   ```bash
   cd 04-streaming
   python simulator/run_simulator.py --duration 300
   ```

2. **Upload metric files to a Google Cloud Storage bucket** (Looker Studio needs a persistent data source):
   ```bash
   gsutil cp -r output/metrics gs://YOUR_BUCKET/streaming-metrics/
   ```

3. **Create data sources in Looker Studio**
   - Go to [lookerstudio.google.com](https://lookerstudio.google.com)
   - Click **Create → Data Source**
   - Select **Google Cloud Storage**
   - Navigate to each JSONL file and create a data source:
     - `event_counts_5m-00000-of-00001.jsonl`
     - `revenue_5m-00000-of-00001.jsonl`
     - `ctr_5m-00000-of-00001.jsonl`
     - `active_users_5m-00000-of-00001.jsonl`
     - `anomalies_5m-00000-of-00001.jsonl`
   - Name them descriptively (e.g., "Streaming — Event Counts", "Streaming — Revenue")

4. **Import the dashboard**
   - Click **Create → Report**
   - Select **File → Import**
   - Choose `realtime_metrics.json`
   - When prompted, **remap data sources** to the ones you created in step 3

5. **Set auto-refresh**
   - Click **Report → Report settings**
   - Under **Auto refresh**, select **1 minute**

### Alternative: Direct File Upload (Small Datasets)

For small test runs, you can upload JSONL files directly:

1. Download the metric files from `output/metrics/` to your local machine
2. In Looker Studio: **Add data → File Upload**
3. Select each JSONL file (they will be treated as static snapshots)

> **Note:** File uploads are static — they won't refresh. For a live demo, use GCS or BigQuery as the data source.

## 📁 Metric File Format

Each metric file is JSON Lines (one JSON object per line):

```json
// event_counts_5m-00000-of-00001.jsonl
{"metric": "event_count", "event_type": "click", "count": 234, "window_minutes": 5}

// revenue_5m-00000-of-00001.jsonl
{"metric": "revenue", "total": 4589.50, "window_minutes": 5}

// ctr_5m-00000-of-00001.jsonl
{"metric": "click_through", "page": "/home", "clicks": 89, "window_minutes": 5}

// active_users_5m-00000-of-00001.jsonl
{"metric": "active_users", "count": 42, "window_minutes": 5}

// anomalies_5m-00000-of-00001.jsonl
{"type": "anomaly", "event_type": "click", "current_count": 1500, "mean": 245, "stddev": 80, "threshold": 485, ...}
```

## 🔄 Data Freshness

- Pipeline writes metric files per window (default: every 5 minutes)
- Dashboard auto-refreshes every 60 seconds
- For sub-minute latency, use BigQuery streaming inserts instead of file output

## 🏗️ BigQuery Alternative (Production)

For production deployments, modify the Beam pipeline to write to BigQuery:

```python
from apache_beam.io.gcp.bigquery import WriteToBigQuery

_ = (
    metrics
    | "WriteToBigQuery" >> WriteToBigQuery(
        table="project:dataset.streaming_metrics",
        write_disposition=WriteToBigQuery.WriteDisposition.WRITE_APPEND,
        create_disposition=WriteToBigQuery.CreateDisposition.CREATE_IF_NEEDED,
    )
)
```

Then connect Looker Studio directly to BigQuery for live, auto-refreshing dashboards.
