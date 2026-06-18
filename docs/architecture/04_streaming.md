# Streaming Architecture — Real-Time Data Pipeline

> **Document**: 04_streaming.md
> **Purpose**: Event-driven streaming pipeline using Pub/Sub, Dataflow, and BigQuery — with exactly-once semantics, windowing, and anomaly detection.

---

## A. Streaming Pipeline — End to End

```mermaid
flowchart LR
    subgraph Producers["Event Producers"]
        WEB[Web App Events\nPage views, clicks]
        APP[App Server Logs\nAPI calls, errors]
        IOT[IoT Device\nTelemetry]
        CDC[Database CDC\nRow changes]
    end

    subgraph PubSub["Pub/Sub"]
        TOPIC_IN[Ingestion Topic\nIngest all events]
        SUB[Subscription\npush-or-pull]
    end

    subgraph Dataflow["Dataflow Streaming Pipeline"]
        DF_RUN["Apache Beam Pipeline\n(Streaming Engine)"]
        WND[Windowed Aggregations\nFixed / Sliding / Session]
        ENRICH[Enrichment\nLookup joins]
        ANOMALY[Anomaly Detection\nOutlier scoring]
    end

    subgraph Sinks["Sinks"]
        BQ_STREAM[BigQuery\nStreaming inserts]
        GCS_ARCH[GCS Archive\nDead-letter / failed events]
        MON_ALERT[Cloud Monitoring\nReal-time alerts]
    end

    subgraph Dashboard["Real-Time Dashboard"]
        LK[Looker Studio\nEmbedded charts]
        REFRESH[Auto-refresh\n~15 sec latency]
    end

    WEB -->|"JSON / Avro"| TOPIC_IN
    APP -->|"JSON / Avro"| TOPIC_IN
    IOT -->|"Protobuf"| TOPIC_IN
    CDC -->|"Debezium / Avro"| TOPIC_IN

    TOPIC_IN --> SUB
    SUB -->|"Pull via Dataflow"| DF_RUN

    DF_RUN --> WND
    WND --> ENRICH
    ENRICH --> ANOMALY

    ANOMALY -->|"Write results"| BQ_STREAM
    ANOMALY -->|"Failed events"| GCS_ARCH
    ANOMALY -->|"Threshold breach"| MON_ALERT

    BQ_STREAM -->|"~15 sec"| LK
    LK --> REFRESH

    style Producers fill:#f5f5f5,color:#000,stroke:#666
    style PubSub fill:#e8f0fe,color:#000,stroke:#1a73e8
    style Dataflow fill:#fce4ec,color:#000,stroke:#ea4335
    style Sinks fill:#e8f5e9,color:#000,stroke:#34a853
    style Dashboard fill:#fff3e0,color:#000,stroke:#fbbc04
```

### Streaming Pipeline — Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Pub/Sub as first-mile buffer** | Decouples producers from consumers; absorbs spikes up to 1 GB/s |
| **Dataflow Streaming Engine** | Auto-scaling workers; no manual cluster management |
| **Avro/Protobuf for event format** | Schema enforcement via Schema Registry; evolves without breaking consumers |
| **BigQuery streaming inserts** | ~15 sec latency; 100,000 rows/sec per table (auto-scaling) |
| **Dead-letter bucket** | Failed events are never lost — archived for reprocessing and forensic analysis |

---

## B. Event Flow with Windowing

```mermaid
flowchart TB
    subgraph Events["Raw Event Stream"]
        E1[Event A\nt=0:00]
        E2[Event B\nt=0:05]
        E3[Event C\nt=0:12]
        E4[Event D\nt=0:22]
        E5[Event E\nt=0:35]
        E6[Event F\n(LATE)\nt=1:30]
    end

    subgraph FixedWindow["Fixed Windows — 30 seconds"]
        W1["Window 1\n[0:00 - 0:30)\nEvents: A, B, C, D"]
        W2["Window 2\n[0:30 - 1:00)\nEvents: E"]
        W3["Window 3\n[1:00 - 1:30)\nNo events"]
        WL["Lateness Buffer\nmax 5 min"]
    end

    subgraph Triggers["Trigger Strategy"]
        T1["Early trigger\n(10 sec after watermark)"]
        T2["On-time trigger\n(window end)"]
        T3["Late trigger\n(after watermark advancement)"]
    end

    E1 --> W1
    E2 --> W1
    E3 --> W1
    E4 --> W1
    E5 --> W2
    E6 -->|Late event| WL
    WL -->|Fires late trigger| W1

    W1 -->|Accumulating mode| T1
    W1 -->|Final| T2
    WL -->|Late firing| T3

    style Events fill:#f5f5f5,color:#000,stroke:#666
    style FixedWindow fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Triggers fill:#fff3e0,color:#000,stroke:#fbbc04
```

### Windowing Strategy

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| **Window type** | Fixed 30 seconds | Balanced between freshness and throughput |
| **Allowed lateness** | 5 minutes | Accommodates mobile clients and network delays |
| **Trigger** | After watermark + 10s (early) | Provides approximate results quickly |
| **Accumulation mode** | Accumulating & retracting | Late data corrects previous results — dashboard sees updated values |
| **Watermark** | Approximate (default) | Balances accuracy vs. latency for most use cases |

### Apache Beam Code Pattern (Windowing Example)

```java
PCollection<Event> events = pipeline
    .apply("Read from Pub/Sub",
        PubsubIO.readAvrosWithSchema(...)
            .fromSubscription("projects/project/subscriptions/events"))
    .apply("Parse Timestamps",
        WithTimestamps.of(Event::getEventTimestamp)
            .withAllowedTimestampSkew(Duration.standardMinutes(5)))
    .apply("Assign Windows",
        Window.<Event>into(FixedWindows.of(Duration.standardSeconds(30)))
            .triggering(
                AfterWatermark.pastEndOfWindow()
                    .withEarlyFirings(AfterProcessingTime
                        .pastFirstElementInPane()
                        .plusDelayOf(Duration.standardSeconds(10)))
                    .withLateFirings(AfterPane.elementCountAtLeast(1)))
            .withAllowedLateness(Duration.standardMinutes(5))
            .discardingFiredPanes())
    .apply("Group by Key & Aggregate",
        Count.perElement());
```

---

## C. Exactly-Once Semantics

```mermaid
flowchart LR
    subgraph Source["Pub/Sub Source"]
        PS_ACK[Acknowledge\nOn checkpoint]
        PS_RESEND[Redeliver\nOn failure]
    end

    subgraph Pipeline["Dataflow Pipeline"]
        CP[Checkpoint\nEvery 30 sec]
        STATE[State & Timer\nSnapshots]
    end

    subgraph Sink["BigQuery Sink"]
        BQ_DEDUP["BigQuery\nDeduplication by\ninsertId + row_hash"]
        BQ_STREAM_SINK["Streaming Buffer\nThen storage write"]
    end

    subgraph Guarantee["End-to-End Exactly-Once"]
        S1[✓ Pub/Sub source: at-least-once\nvia ACK protocol]
        S2[✓ Dataflow: exactly-once\nvia checkpoint + dedup]
        S3[✓ BigQuery sink: exactly-once\nvia insertId deduplication]
        S4[✓ Result: Each event processed\nexactly ONE time]
    end

    Source -->|"at-least-once"| Pipeline
    Pipeline -->|"checkpoint-based"| Sink
    Pipeline -..->|"Periodic checkpoint"| CP
    PS_ACK --> S1
    CP --> S2
    BQ_DEDUP --> S3
    S1 --- S4
    S2 --- S4
    S3 --- S4

    style Source fill:#e8f0fe,color:#000,stroke:#1a73e8
    style Pipeline fill:#fce4ec,color:#000,stroke:#ea4335
    style Sink fill:#e8f5e9,color:#000,stroke:#34a853
    style Guarantee fill:#e6f4ea,color:#000,stroke:#1b5e20
```

### Exactly-Once Implementation Details

| Component | Mechanism | Failure Scenario | Recovery |
|-----------|-----------|-----------------|----------|
| **Pub/Sub** | ACK deadline + retry | Worker crashes before ACKing | Pub/Sub redelivers after deadline |
| **Dataflow** | Checkpoint + state snapshots | Pipeline restart | Resumes from last checkpoint |
| **BigQuery sink** | `insertId` + row hash | Duplicate stream insert | BigQuery deduplicates by `insertId` within the streaming buffer |
| **Dead-letter** | Failed events with error context | Schema mismatch / bad data | Events archived to GCS for batch reprocessing |

---

## D. Anomaly Detection

```mermaid
flowchart LR
    subgraph Input["Input Stream"]
        METRICS[Metric Events\nper second, latency, error rate]
    end

    subgraph Detection["Anomaly Detection Pipeline"]
        PRE[Preprocessing\nZ-score normalization]
        STAT[Statistical Methods\nMoving avg +/- 3 sigma]
        ML[ML-Based\nIsolation Forest\n(on sliding window)]
        RULE[Rule Engine\nStatic thresholds\nBandwidth & rate limits]
    end

    subgraph Output["Output"]
        SCORE[Anomaly Score\n0 = normal, 1 = anomaly]
        ALERT[Alert Generation\nSeverity: low / med / high]
        ACTION[Auto-Action\nThrottle / block / notify]
    end

    METRICS --> PRE
    PRE --> STAT
    PRE --> ML
    PRE --> RULE

    STAT --> SCORE
    ML --> SCORE
    RULE --> SCORE

    SCORE -->|"Score > 0.8"| ALERT
    SCORE -->|"Score > 0.95"| ACTION

    style Input fill:#f5f5f5,color:#000,stroke:#666
    style Detection fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Output fill:#fce4ec,color:#000,stroke:#ea4335
```

### Anomaly Detection Strategy

| Method | Use Case | Threshold | Latency |
|--------|----------|-----------|---------|
| **Rolling z-score** | Volume spikes (e.g., DDOS, flash sales) | |z| > 3 | Real-time |
| **Moving average + 3σ** | Latency degradation | > 3 std deviations from trailing 10-min avg | 30 sec |
| **Isolation Forest** | Unknown anomalies — multivariate | 0.7+ anomaly score | 5 min window |
| **Static rule** | Hard limits (e.g., 10K req/sec) | Configurable per metric | Immediate |

---

## E. Dashboard Real-Time Updates

### Dashboard Data Flow

| Step | Latency | Component | Action |
|------|---------|-----------|--------|
| 1 | 0 sec | Web App | Fires event to Pub/Sub |
| 2 | 0.5-2 sec | Pub/Sub | Delivers to subscription |
| 3 | 10-15 sec | Dataflow | Windows, aggregates, writes to BigQuery |
| 4 | 15 sec | Looker Studio | Auto-refresh extracts from BigQuery |
| 5 | 15 sec | User | Sees updated charts |

**Total end-to-end latency: ~15-30 seconds for 90th percentile events.**

### Looker Studio Configuration

- **Data source**: BigQuery query with a 30-second refresh interval
- **Extract vs live**: Live connection (no extract — data is streaming)
- **Aggregated views**: Pre-aggregated table for dashboard queries (5-second windowed aggregates)
- **Partitioning filter**: Dashboard always scoped to `event_timestamp >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 2 HOUR)`

---

## F. Operational Considerations

### Scaling Strategy

| Component | Bottleneck | Scaling Mechanism | Limit |
|-----------|-----------|-------------------|-------|
| **Pub/Sub** | Topic throughput | Increase partitions (subscription auto-scaling) | 1 GB/s per topic |
| **Dataflow** | Worker utilization | Increase `maxNumWorkers` + Streaming Engine | Per project quota |
| **BigQuery streaming** | Ingestion throughput | Increase target table partitions | 100K rows/sec per table |
| **Looker Studio** | Query concurrency | Switch to aggregated table + caching | 50 concurrent users |

### Monitoring & Alerting

```mermaid
flowchart TB
    subgraph Metrics["Key Metrics"]
        PUBSUB_LAG[Pub/Sub Subscription\nBacklog (messages)]
        DF_LAG[Dataflow System Lag\n(seconds)]
        DF_ERR[Dataflow Error Rate\n% of elements]
        BQ_FAIL[BigQuery Streaming\nInsert Failures]
        EVENT_RATE[Event Throughput\n(events/sec)]
    end

    subgraph Alerts["Alert Thresholds"]
        A1[🔴 Critical\nBacklog > 1M messages\nLatency > 5 min]
        A2[🟡 Warning\nError rate > 1%\nThroughput drop > 30%]
        A3[🟢 Info\nLatency > 30 sec\nfor > 2 min]
    end

    subgraph Actions["Automated Responses"]
        ACT1[Scale Dataflow workers\n+50% on Critical alert]
        ACT2[Dead-letter on Error\n> 5 consecutive failures]
        ACT3[PagerDuty notification\nOn Critical + Warning]
    end

    PUBSUB_LAG --> A1
    DF_LAG --> A1
    DF_LAG --> A3
    DF_ERR --> A2
    BQ_FAIL --> A2
    EVENT_RATE --> A1
    EVENT_RATE --> A2

    A1 --> ACT1
    A2 --> ACT2
    A1 --> ACT3
    A2 --> ACT3

    style Metrics fill:#e8f0fe,color:#000,stroke:#1a73e8
    style Alerts fill:#fce4ec,color:#000,stroke:#ea4335
    style Actions fill:#e8f5e9,color:#000,stroke:#34a853
```

---

> **Next**: [05_ml_pipeline.md](./05_ml_pipeline.md) — ML Pipeline Architecture
