# GCP Fundamentals — 50+ Interview Questions

> Core services, architecture, security, and networking questions with detailed answers.

---

## Compute

### Q1: Compare Compute Engine, GKE, Cloud Run, and App Engine. When would you use each?

**Answer**:

| Service | Abstraction Level | Best For |
|---------|-------------------|----------|
| Compute Engine | IaaS — full control over VMs | Custom runtimes, Lift-and-shift, GPU workloads |
| GKE | Containers on managed K8s | Microservices, custom orchestration, multi-cloud |
| Cloud Run | Serverless containers | Stateless HTTP services, autoscaling to zero |
| App Engine | PaaS — managed platform | Simple apps with built-in scaling |

**Decision Framework**:
- Need GPUs or bare metal? → Compute Engine
- Need Kubernetes for portability? → GKE
- Have a stateless container you want to scale to zero? → Cloud Run
- Simple CRUD app with built-in auth and scaling? → App Engine
- Need persistent storage attached to compute? → Compute Engine with persistent disks

---

### Q2: What is a preemptible VM? When would you use it?

**Answer**: A preemptible VM is a Compute Engine instance that lasts up to 24 hours and can be terminated at any time with 30 seconds notice. It costs 60–80% less than standard VMs.

**Use cases**:
- Batch processing jobs (Spark, Dataflow)
- Fault-tolerant workloads that can checkpoint progress
- CI/CD build agents
- Rendering jobs

**Not suitable for**:
- Stateful services
- Databases
- Any workload that can't handle interruptions

---

### Q3: Explain committed use discounts and sustained use discounts.

**Answer**:
- **Sustained Use Discount**: Automatic discount for running a VM for >25% of a month. Applies per project per region. Up to 30% for full month usage.
- **Committed Use Discount**: Purchase 1- or 3-year commitment for specific resources (vCPUs, memory, GPUs) in exchange for up to 70% discount. Applies per project.

**Key difference**: Sustained use is automatic and flexible; committed use requires a contract but offers deeper discounts.

---

### Q4: What are sole-tenant nodes?

**Answer**: Sole-tenant nodes are physical Compute Engine servers dedicated to your project only. They ensure no other customer's VMs run on the same physical hardware.

**Use cases**: Licensing restrictions (per-core), compliance requirements (physical isolation), security-sensitive workloads.

---

## Storage

### Q5: Compare Cloud Storage object storage classes.

| Class | Name | Min Storage Duration | Retrieval Cost | Use Case |
|-------|------|---------------------|----------------|----------|
| Standard | Standard | None | None | Active data, frequently accessed |
| Nearline | Nearline | 30 days | Low | Data accessed < once/month |
| Coldline | Coldline | 90 days | Moderate | Data accessed < once/quarter |
| Archive | Archive | 365 days | High | Data accessed < once/year |
| Autoclass | Autoclass | None | None | Automatic tiering based on access patterns |

---

### Q6: How does object versioning work in Cloud Storage?

**Answer**: When enabled on a bucket, object versioning preserves non-current versions of objects when overwritten or deleted.

**Key behaviors**:
- Each object gets a `generation` ID (current) and `metageneration` ID
- Deleting an object adds a delete marker; the object still exists as non-current
- You can list archived versions with `?versions=true` parameter
- You can restore a previous version by copying it to the current generation
- Lifecycle rules can manage non-current versions (e.g., delete after 30 days)

**Cost considerations**: You pay for all versions. Implement lifecycle rules to prune old versions.

---

### Q7: Explain Cloud Storage encryption options.

| Option | Key Management | Description |
|--------|---------------|-------------|
| Google-managed | GCP | Default server-side encryption |
| CMEK (Customer-Managed Encryption Keys) | Cloud KMS | You manage keys via KMS; GCP uses them |
| CSEK (Customer-Supplied Encryption Keys) | You | You provide your own AES-256 keys |
| Client-side encryption | You | Encrypt before uploading |

**CMEK vs CSEK**:
- CMEK: Keys stored in Cloud KMS; rotate, disable, or destroy them via KMS
- CSEK: Keys never stored by GCP; provided with each request; if key lost, data is unrecoverable

---

### Q8: What are Cloud Storage lifecycle policies? Give examples.

**Answer**: Lifecycle policies apply rules to objects based on conditions like age, storage class, or deletion status.

**Example rules**:
```yaml
# Delete temporary files after 1 day
- action: Delete
  condition:
    matchesPrefix: temp/
    age: 1d

# Archive logs after 90 days, delete after 365
- action: SetStorageClass
  storageClass: ARCHIVE
  condition:
    age: 90d
- action: Delete
  condition:
    age: 365d

# Delete non-current versions after 30 days
- action: Delete
  condition:
    isLive: false
    numNewerVersions: 3
```

---

### Q9: What is Cloud Storage Object Retention?

**Answer**: Object retention enforces a policy that prevents object deletion or modification for a specified period. Two modes:
- **Retention Policy** — set at bucket level, applies to all objects
- **Object Hold** — set per object (event-based hold or temporary hold)

Useful for compliance (SEC 17a-4, FINRA) where data must be preserved for a minimum period.

---

### Q10: Explain Cloud Storage Transfer Service and Transfer Appliance.

**Answer**:
- **Storage Transfer Service**: Online data transfer from AWS S3, Azure Blob, HTTP(S), or other GCP buckets. Supports scheduling, filtering, and incremental sync.
- **Transfer Appliance**: Physical device shipped to your datacenter. You load data onto it and ship it back for upload. For datasets > 10 TB or slow network connections.

**Decision**: Network fast enough? Use Transfer Service. Too much data / slow network? Use Transfer Appliance.

---

## BigQuery

### Q11: Explain BigQuery's separation of storage and compute.

**Answer**: BigQuery decouples storage (Colossus — Google's distributed file system) from compute (query execution via Dremel). Benefits:

- **Independent scaling**: You can store petabytes and query with minimal slots, or query terabytes with massive slot allocation
- **No cluster management**: Compute resources are abstracted as slots
- **No downtime for scaling**: Add or remove slots without affecting storage
- **Storage and compute billed separately**: Storage billed per byte/month; compute billed per query (on-demand) or per slot (reservations)
- **Data sharing**: Multiple projects can query the same dataset without copying data

---

### Q12: What are BigQuery slots? How do on-demand and reservation models work?

**Answer**: A slot is a unit of computational capacity (virtual CPU + memory). It represents the resources needed to execute one stage of a query.

**On-demand model**:
- Default for all projects: shared slot pool
- Up to 2,000 slots per project (2,000 for standard, 2,000 for BI Engine)
- Pay per byte scanned ($5/TB)
- Subject to availability — may be slower during peak times

**Reservation model**:
- Purchase committed or flexible slots
- Guaranteed capacity: your queries always get their slots
- Cost: hourly slot charge (cheaper for 1-year or 3-year commitments)
- Can be assigned to specific projects, folders, or orgs
- Unused slots are shared back to the idle pool

**Which to choose**: On-demand for development/light usage; reservations for production SLAs and predictable performance.

---

### Q13: What is BigQuery clustering and partitioning? How do they differ?

| Feature | Partitioning | Clustering |
|---------|-------------|------------|
| Purpose | Divide table into segments | Sort data within partitions |
| Granularity | Column value → partition | Column ordering |
| Max partitions | 10,000 (if using ingestion time) | No limit |
| Cost reduction | Yes — prunes partitions read | Yes — prunes blocks within partitions |
| Performance | High for date-range queries | High for filter/sort by clustered columns |
| Limitations | One partition column per table | Up to 4 clustered columns |
| Free | Metadata operations only | No extra cost |

**Best practice**: Partition by date/unit, cluster by high-cardinality filter columns (e.g., `customer_id`, `region`).

---

### Q14: Explain materialized views in BigQuery.

**Answer**: Materialized views are pre-computed views that BigQuery automatically refreshes when base tables change. They improve query performance for aggregations and joins.

**Key features**:
- **Automatic refresh**: Within 5 minutes of base table changes
- **Query rewriting**: BigQuery automatically uses materialized views when queries match their definition
- **No stale data**: Supported when using `max_staleness` option
- **Limitations**: Only simple aggregations (SUM, COUNT, MIN, MAX); no self-joins or UNION

**Pricing**: Storage for materialized data; no charge for refresh queries.

---

### Q15: What is BI Engine?

**Answer**: BigQuery BI Engine is an in-memory analysis service that accelerates BI queries (Looker, Data Studio, Tableau). It leverages a columnar-in-memory cache to sub-second query response.

**Key features**:
- **Reservation-based**: Purchase BI Engine capacity (in GB)
- **Transparent**: No query changes needed
- **Serves from memory**: Sub-second response for dashboards
- **Maximum acceleration**: 50 GB reserved; BI Engine allocates memory for tables used

---

### Q16: How does BigQuery manage concurrent queries?

**Answer**: BigQuery uses a hierarchical slot scheduler:

1. **Project-level**: Slots assigned to a project are shared across all queries in that project
2. **Reservation assignment**: Slots can be assigned at project, folder, or org level
3. **Fair scheduling**: Within a reservation, active queries get equal slot shares
4. **Idle slot sharing**: Unused slots are temporarily loaned to other workloads, instantly revoked when needed

**Configuration options**:
- **Reservation management**: Create separate reservations for critical vs. non-critical workloads
- **Query queues**: Configure maximum concurrent slots per reservation

---

### Q17: Explain BigQuery Omni and BigLake.

**Answer**:
**BigQuery Omni**: Run BigQuery queries across AWS (us-west-2) and Azure (eastus2) without moving data. Uses BigQuery's UI/API to query data stored in S3 or Azure Blob. You pay for cross-cloud slot consumption.

**BigLake**: Unifies data lakes and warehouses by allowing BigQuery, Spark, and other engines to query the same data with fine-grained security. Key features:
- **Uniform access control**: IAM on Cloud Storage objects
- **Metadata caching**: Improves performance on external tables
- **Engine-agnostic security**: Row-level and column-level security regardless of query engine

---

### Q18: What is the difference between a BigQuery view, logical view, and materialized view?

| Type | Materialized? | Refresh | Cost to Query | When to Use |
|------|--------------|---------|---------------|-------------|
| Logical View | No | Real-time | Scans base table | Simple abstractions, row-level security |
| Materialized View | Yes | Automatic periodic | Reads from materialized storage | Aggregations, dashboards |
| Authorized View | No | Real-time | Scans base table | Sharing subset of data with other users |

---

### Q19: How do you optimize BigQuery queries for cost and performance?

**Best practices**:

**Cost optimization**:
- Select only needed columns (avoid `SELECT *`)
- Use clustering + partitioning to reduce scanned bytes
- Use materialized views for repeated aggregations
- Set query cost controls (max bytes billed per query)
- Partition by date and use `_PARTITIONTIME` filters

**Performance optimization**:
- Filter early in the query
- Use approximate functions (`APPROX_COUNT_DISTINCT`) when exact counts aren't needed
- Denormalize where beneficial (nested repeated fields)
- Use `ORDER BY` on partitioned/clustered columns
- Avoid self-joins; use window functions instead
- Use `WITH` clauses (CTEs) for multi-step queries

---

### Q20: Explain BigQuery time travel and snapshot restore.

**Answer**:
**Time Travel**: Access data as it existed at any point within the last 7 days using `FOR SYSTEM_TIME AS OF`. Example:
```sql
SELECT * FROM my_table
  FOR SYSTEM_TIME AS OF TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)
```

**Snapshot restore**: Create a new table from a point-in-time snapshot of a source table within the last 7 days:
```sql
CREATE TABLE my_project.my_dataset.my_table_copy
  CLONE my_project.my_dataset.my_table
  FOR SYSTEM_TIME AS OF TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 2 HOUR);
```

**Key points**:
- Time travel doesn't require prior setup
- Deleted data is recoverable within 7 days
- After 7 days, data is permanently removed
- Time travel queries scan the same underlying storage

---

## Pub/Sub

### Q21: Explain Pub/Sub push vs pull subscriptions.

| Aspect | Push | Pull |
|--------|------|------|
| Delivery | Server sends to configured HTTPS endpoint | Client initiates pull request |
| Use case | Webhook endpoints, low latency | Batch processing, streaming pipelines |
| Auth | Requires endpoint verification | Uses IAM credentials |
| Scaling | GCP handles distribution | Client controls ack/deadline |
| Backpressure | Via flow control settings | Via ack deadline extension |

**Which to choose**: Use push when you have a web service that can receive POST requests. Use pull for Dataflow or subscriber services that need batching control.

---

### Q22: How does Pub/Sub exactly-once delivery work?

**Answer**: Pub/Sub provides exactly-once delivery per message within a region (as of Q1 2024). This is achieved through:

1. **Unique message IDs**: Each published message gets a globally unique ID
2. **Deduplication**: Pub/Sub uses the message ID to deduplicate within the exactly-once delivery window
3. **Exactly-once subscriptions**: A subscription property that guarantees delivery to subscribers at least once. Combined with client-side deduplication, this achieves end-to-end exactly-once

**Limitations**:
- Only within the same region
- Not available for push subscriptions
- Requires `enable_exactly_once_delivery` on the subscription

**Client-side deduplication**:
```python
from google.cloud import pubsub_v1
from google.pubsub_v1 import types

subscription = pubsub_v1.SubscriberClient()
sub_path = subscription.subscription_path(project, subscription_name)

exactly_once_subscription = {
    "enable_exactly_once_delivery": True,
    "ack_deadline_seconds": 600
}
subscription.update_subscription(
    subscription={"name": sub_path, **exactly_once_subscription},
    update_mask={"paths": ["enable_exactly_once_delivery", "ack_deadline_seconds"]}
)
```

---

### Q23: Explain Pub/Sub ordering keys and message ordering.

**Answer**: Pub/Sub ordering ensures messages with the same ordering key are delivered in the order they were published, within a region.

**How it works**:
- Publisher sets `ordering_key` on each message
- Messages with the same key are delivered in order to subscribers
- Messages with different keys can be delivered in any order
- Requires `enable_message_ordering` on the subscription

**Limitations**:
- Ordering is per key, not global
- Within a region only
- Throughput is limited per ordering key (one message at a time)
- If a message is nacked, subsequent messages for the same key are blocked

**Use case****: Clickstream events for a single user, IoT device telemetry.

---

### Q24: What is Pub/Sub dead letter topic (DLT)? When should you use it?

**Answer**: A dead letter topic stores messages that couldn't be delivered after a maximum number of delivery attempts. The subscriber specifies:
- `max_delivery_attempts` (5–100)
- Dead letter topic (a separate topic)

**Use cases**:
- Messages that fail deserialization
- Poison pill messages that cause processing errors
- Messages requiring manual inspection

**Best practices**:
- Monitor dead letter messages
- Set alerts on dead letter subscription backlog
- Process dead letter messages in a separate pipeline
- Do NOT forward dead letter messages back to the original topic (risk of infinite loop)

---

### Q25: How does Pub/Sub handle message retention and backlog?

**Answer**:
- **Message retention**: Messages in a topic are retained for up to 31 days (default 7). Retained messages can be read by new subscriptions created within the retention window.
- **Subscription backlog**: Acknowledged messages are removed; unacknowledged messages accumulate as backlog.
- **Backlog monitoring**: Use `PubSubSubscription` metric `subscrition/backlog_bytes` in Cloud Monitoring.
- **Backlog processing**: Dataflow can read from backlog and catch up. Use appropriate windowing to handle late data.

**Catch-up behavior**: Pull subscribers get messages in order. Dataflow uses the subscription backlog to track progress.

---

### Q26: What is Pub/Sub Lite? When is it a better choice than Pub/Sub?

**Answer**: Pub/Sub Lite is a zonal, cost-effective messaging service designed for high-volume, replayable data.

| Feature | Pub/Sub | Pub/Sub Lite |
|---------|---------|--------------|
| Scope | Global (regional topic) | Zonal |
| Replay | 7-day retention | Configurable retention + offset-based replay |
| Throughput | Auto-scaling | Pre-provisioned (fixed capacity) |
| Cost per GB | Higher | ~1/10th of Pub/Sub |
| Exactly-once | Per-region | No |
| Ordering | Per ordering key | Per partition (Kafka-like) |

**When to choose Pub/Sub Lite**:
- Very high throughput with predictable volume
- You need offset-based replay (like Kafka)
- Cost is a primary concern
- You're migrating from Kafka

---

### Q27: Explain Pub/Sub flow control.

**Answer**: Flow control prevents subscribers from being overwhelmed by unacknowledged messages.

**Pull subscriber flow control**:
```python
subscriber = pubsub_v1.SubscriberClient(
    flow_control=types.FlowControl(
        max_messages=1000,          # Max outstanding messages
        max_bytes=10 * 1024 * 1024, # Max outstanding bytes (10 MB)
    )
)
```

**Push subscriber flow control**:
- Configure `max_delivery_per_second` on the push endpoint
- Pub/Sub adjusts push rate based on success/failure responses

**StreamingPull flow control** (used by Dataflow):
- Available in Pub/Sub client libraries v1.7+
- Prevents streaming pull buffer overflow

---

## Dataflow

### Q28: Explain the Dataflow Beam model: ParDo, GroupByKey, Combine.

**Answer**: These are core Beam transforms:

**ParDo** (Parallel Do): Element-wise processing. Like `map()` in functional programming.
```java
// Java
PCollection<String> words = lines.apply(
    ParDo.of(new DoFn<String, String>() {
        @ProcessElement
        public void processElement(@Element String line, OutputReceiver<String> out) {
            for (String word : line.split(" ")) {
                out.output(word);
            }
        }
    }));
```

**GroupByKey**: Groups elements by key. Like `GROUP BY` in SQL.
```java
PCollection<KV<String, Integer>> scores = ...
PCollection<KV<String, Iterable<Integer>>> grouped = scores.apply(GroupByKey.create());
```

**Combine**: Aggregates elements per key using an associative/commutative operation.
```java
PCollection<KV<String, Integer>> scores = ...
PCollection<KV<String, Integer>> totalScores = scores.apply(
    Combine.perKey(new SumInt()));
```

**Combine vs GroupByKey + ParDo**: Combine is more efficient — it uses combiners (pre-aggregation) and doesn't materialize all elements.

---

### Q29: What are windowing strategies in Dataflow?

**Answer**: Windowing groups elements into finite windows for processing unbounded data.

| Strategy | Description | Use Case |
|----------|-------------|----------|
| **Fixed** | Fixed-time windows (e.g., 1 minute) | Periodic aggregations |
| **Sliding** | Overlapping windows (e.g., 1 hour window, 5 min slide) | Moving averages |
| **Session** | Windows based on activity gaps (e.g., 5 min gap) | User sessions |
| **Global** | Single window for all elements (bounded data only) | Batch processing |

**Example — fixed window**:
```java
PCollection<KV<String, Integer>> windowedCounts = words
    .apply(Window.<String>into(FixedWindows.of(Duration.standardMinutes(5)))
        .triggering(AfterWatermark.pastEndOfWindow())
        .withAllowedLateness(Duration.standardMinutes(2))
        .discardingFiredPanes());
```

---

### Q30: How do triggers work in Dataflow?

**Answer**: Triggers control when a window emits its results. They can be event-time based, processing-time based, or element-count based.

**Common trigger types**:

| Trigger | Behavior |
|---------|----------|
| `AfterWatermark` | Emit when watermark passes end of window |
| `AfterProcessingTime` | Emit after processing time delay |
| `AfterPane.elementCountAtLeast(N)` | Emit after N elements |
| `Repeatedly.forever` | Repeat a trigger indefinitely |
| `AfterAny` / `AfterAll` | Composite — fire on first/all conditions |

**Example — early + on-time + late firings**:
```java
Window.<KV<String, Integer>>into(FixedWindows.of(Duration.standardMinutes(10)))
    .triggering(
        AfterWatermark.pastEndOfWindow()
            .withEarlyFirings(AfterProcessingTime.pastFirstElementInPane()
                .plusDelayOf(Duration.standardMinutes(1)))
            .withLateFirings(AfterPane.elementCountAtLeast(1)))
    .withAllowedLateness(Duration.standardDays(1))
    .accumulatingFiredPanes();
```

---

### Q31: Explain watermarks in Dataflow.

**Answer**: A watermark is Dataflow's estimate of how complete a data stream is. It represents the point in event time up to which all data is expected to have arrived.

- **Ideal watermark**: The actual event time of the last data point
- **Heuristic watermark**: Estimated based on observed data + historical patterns
- **Late data**: Data arriving after the watermark has passed the window's end

**Behind the scenes**:
- Dataflow tracks watermark per source (e.g., Pub/Sub)
- Pub/Sub's watermark is based on oldest unacknowledged message
- Watermark advances as messages are processed
- Late data triggers depend on `withAllowedLateness()`

---

### Q32: What is Dataflow Runner v2?

**Answer**: Runner v2 is the next-generation execution engine for Dataflow, unified across batch and streaming.

**Key improvements**:
- **Unified execution**: Same code path for batch and streaming (previously had different runners)
- **Better memory management**: Uses `ProcessBundle` model for streaming
- **Improved autoscaling**: More granular resource management
- **Performance**: Lower latency, higher throughput
- **Feature parity**: All Beam features available in both batch and streaming

**Migration**: Runner v2 is now the default for new Dataflow jobs. Existing jobs continue on v1.

---

### Q33: How does Dataflow handle backpressure?

**Answer**: Dataflow uses a **push-based** model with built-in backpressure:

1. **Pipeline stages communicate via bounded buffers**
2. **If a downstream stage is slow**, the upstream stage stops pushing data
3. **Backpressure propagates backward** through the pipeline
4. **At the source**, Pub/Sub stops delivering or input is throttled

**Configuration**:
- `maxNumWorkers` limits autoscaling
- Worker memory / CPU determines per-worker throughput
- Streaming engine moves state off-worker to reduce checkpoint-induced backpressure

**Comparison with Spark Streaming**: Spark uses micro-batches (bounded processing), so backpressure is handled by adjusting batch size. Dataflow has fine-grained element-level backpressure.

---

### Q34: What is Dataflow Prime?

**Answer**: Dataflow Prime is the fully-automated version of Dataflow. It uses ML-based optimization to handle:

- **Automatic worker scaling**: Predicts resource needs based on historical patterns
- **Resource optimization**: Automatically right-sizes workers
- **Vertical autoscaling**: Adjusts worker CPU/memory for peak loads
- **Performance recommendations**: Suggests pipeline optimizations

**When to use**: Any production pipeline. Prime manages the infrastructure so you focus on business logic.

---

### Q35: Explain Dataflow streaming engine.

**Answer**: Streaming Engine moves state and shuffle processing from workers to backend services. Benefits:
- **No persistent disks**: Workers don't need local state
- **Fast autoscaling**: Adding/removing workers doesn't require state migration
- **Smaller worker footprint**: Workers primarily do computation
- **Lower checkpoint latency**: State is managed by backend

**Requirements**:
- Flexible Resource Scheduling (FlexRS) or Dataflow Prime
- Regional endpoints

---

## Cloud Composer / Airflow

### Q36: What is Cloud Composer? How does it relate to Airflow?

**Answer**: Cloud Composer is GCP's managed Apache Airflow service. It provisions and manages Airflow infrastructure on GKE.

**Managed by Composer**:
- Airflow components (webserver, scheduler, workers, Redis, DAG processor)
- GKE cluster for workers
- Cloud SQL for Airflow metadata database
- Cloud Storage for DAGs, logs, and plugins
- Monitoring with Cloud Monitoring + Logging

**Key differences from self-hosted Airflow**:
- Auto-scaling worker pools
- GCP-native logging (Cloud Logging)
- IAM integration for authentication
- Automatic upgrades (optional)

---

### Q37: Explain Airflow DAG structure and common operators.

**Answer**: A DAG (Directed Acyclic Graph) is a collection of tasks with defined dependencies.

**DAG structure**:
```python
from airflow import DAG
from airflow.providers.google.cloud.operators.bigquery import BigQueryInsertJobOperator
from airflow.utils.dates import days_ago

default_args = {
    'owner': 'data_team',
    'depends_on_past': False,
    'email_on_failure': True,
    'retries': 1,
    'retry_delay': timedelta(minutes=5),
}

with DAG(
    'daily_data_pipeline',
    default_args=default_args,
    description='Daily ETL pipeline',
    schedule_interval='0 2 * * *',
    start_date=days_ago(1),
    catchup=False,
    tags=['production'],
) as dag:
    
    # Tasks
    extract = GCSToBigQueryOperator(
        task_id='extract_to_bq',
        bucket='data-lake-raw',
        source_objects=['daily/{{ ds }}/data.csv'],
        destination_project_dataset_table='raw.daily_data',
        write_disposition='WRITE_TRUNCATE',
    )
    
    transform = BigQueryInsertJobOperator(
        task_id='transform_data',
        configuration={
            'query': {
                'query': 'SELECT ... FROM raw.daily_data',
                'destinationTable': {'projectId': '...', 'datasetId': 'curated', 'tableId': 'daily_data'},
                'writeDisposition': 'WRITE_TRUNCATE',
            }
        },
    )
    
    # Dependencies
    extract >> transform
```

**Common operators**:
| Operator | Purpose |
|----------|---------|
| `BigQueryInsertJobOperator` | Run BQ queries |
| `DataflowStartFlexTemplateOperator` | Launch Dataflow jobs |
| `DataflowCreatePythonJobOperator` | Launch Python Dataflow |
| `GCSToBigQueryOperator` | Load GCS files to BQ |
| `GCSToGCSOperator` | Copy/move files in GCS |
| `PubSubPublishMessageOperator` | Publish to Pub/Sub |
| `CloudFunctionInvokeFunctionOperator` | Invoke Cloud Functions |

---

### Q38: How does Airflow scheduling work? What is `catchup`?

**Answer**: Airflow schedules based on `start_date`, `schedule_interval`, and `execution_date` (the start of the interval, not when the DAG runs).

**Execution flow**:
1. At `schedule_interval` boundary, Airflow creates a DAG run for the completed interval
2. The DAG run has `execution_date` = start of the interval
3. Tasks within the run execute based on dependencies

**`catchup`**:
- `catchup=True`: Backfill all missed DAG runs between `start_date` and now
- `catchup=False`: Only create the latest DAG run (skip past intervals)
- `catchup=True` with `max_active_runs=1`: Backfill one run at a time

**Best practice**: Set `catchup=False` unless you need to backfill. Use backfill commands explicitly.

---

### Q39: How do you handle task retries and failure in Airflow?

**Answer**:

**Retry configuration**:
```python
default_args = {
    'retries': 3,
    'retry_delay': timedelta(minutes=5),
    'retry_exponential_backoff': True,
    'max_retry_delay': timedelta(minutes=30),
}
```

**Failure handling**:
- **Email alerts**: `email_on_failure=True`
- **SLAs**: Set `sla` in task definition; missed SLAs appear in UI
- **On failure callbacks**: `on_failure_callback=my_function`
- **Task retries**: Automatic with configurable delay
- **DAG-level timeout**: `dagrun_timeout_sec` for max run duration
- **SLA misses**: Tracked and reported separately

**Best practice**: Use exponential backoff for API calls, immediate retry for transient errors.

---

## IAM

### Q40: Explain the difference between basic, predefined, and custom roles.

| Role Type | Description | Example | When to Use |
|-----------|-------------|---------|-------------|
| Basic | Broad roles: Owner, Editor, Viewer | `roles/owner` | Only for org admins; avoid in prod |
| Predefined | Curated roles for specific services | `roles/bigquery.dataEditor` | Default choice for most users |
| Custom | Fine-grained, user-defined | `my_project.dataAnalyst` | Least privilege, specific needs |

**Best practice**: Use predefined roles first. Only create custom roles when predefined roles are too permissive.

---

### Q41: What are IAM conditions? Give examples.

**Answer**: IAM conditions add context-based constraints to role bindings.

```yaml
# Grant access only to resources with specific prefix
- members:
  - user:analyst@example.com
  role: roles/storage.objectViewer
  condition:
    title: production_only
    expression: resource.name.startsWith("projects/_/buckets/prod-")
```

**Common conditions**:
- **Resource-based**: `resource.name.startsWith(...)`
- **Temporal**: `request.time < timestamp("2025-01-01")`
- **IP-based**: `origin.ip != "1.2.3.4"`
- **Tag-based**: `resource.matchTag("env", "prod")`

---

### Q42: What are service accounts? Best practices?

**Answer**: Service accounts are identities for services (VMs, Cloud Functions, pipelines) rather than humans.

**Best practices**:
- **One service account per service** — not shared across services
- **Use workload identity federation** for on-prem/GitHub Actions
- **Least privilege** — grant only needed roles
- **Disable unused service accounts**
- **Key rotation** — rotate keys regularly; use workload identity instead of keys where possible
- **No human login** — don't share keys with people; no one should log in as a service account

---

### Q43: Explain IAM deny policies.

**Answer**: Deny policies override allow policies. They're managed at org, folder, or project level using the Deny API.

**Example**: Prevent deleting any BigQuery datasets in production:
```yaml
denyRules:
- deniedPrincipal: "principalSet://goog/public:allUsers"
  denialCondition:
    title: "prevent delete"
    expression: api.getAttribute("bigquery.googleapis.com/tableType", "") == "dataset"
  exceptionPrincipals: []
  deniedPermissions:
  - "bigquery.datasets.delete"
```

**Deny vs Condition**: Denies can block permission permanently; conditions are temporary constraints on grants.

---

## Networking

### Q44: What is VPC peering? When to use Shared VPC vs VPC peering?

**Answer**:

| Feature | Shared VPC | VPC Peering |
|---------|------------|-------------|
| Scope | Within org | Cross-org or same org |
| Connectivity | Direct connectivity within shared network | Network-to-network |
| Admin | Centralized network admin | Distributed per team |
| Management | Single network to manage | More complex, multiple peerings |
| Scaling | Up to 100 projects | Up to 25 peerings per VPC |

**When to use**:
- **Shared VPC**: When you want centralized networking control with distributed project ownership. Best for most GCP orgs.
- **VPC Peering**: When networks are in different organizations, or when you want strict network isolation with selective connectivity.

---

### Q45: What is Private Service Connect?

**Answer**: Private Service Connect (PSC) allows private access to managed services without VPC peering.

**Two flavors**:
1. **PSC for Google APIs**: Private access to Google APIs via an internal IP (bypasses the public internet)
2. **PSC for Managed Services**: Private access to services like Cloud SQL, Memorystore, etc.

**Benefits**:
- No public IP required
- Fine-grained access control
- No VPC peering needed
- Cross-region access supported

---

### Q46: What is VPC Service Controls (VPC-SC)?

**Answer**: VPC-SC creates security perimeters around GCP resources to prevent data exfiltration.

**How it works**:
- Define a perimeter that includes projects and services
- Within the perimeter, services can communicate freely
- Outside the perimeter, data access is blocked
- Can configure ingress/egress rules to allow specific cross-perimeter access

**Use cases**:
- Prevent data from being copied from BigQuery to an external account
- Restrict which networks can access Cloud Storage
- Meet data residency and compliance requirements

---

### Q47: Explain Cloud NAT and when you'd use it.

**Answer**: Cloud NAT provides outbound internet access for private VMs (no external IP) using NAT (Network Address Translation).

**Use cases**:
- Private VMs need to access public repositories (apt, pip, Docker Hub)
- Private instances need to call external APIs
- You don't want to assign public IPs for security reasons

**Key features**:
- Managed (GCP handles failover)
- Configurable port allocation
- Logging for connection tracking
- Works with Cloud Router for dynamic routing

---

## Security

### Q48: Explain CMEK vs CSEK vs Google-managed encryption.

**Answer**:

| Type | Who Manages Keys | Key Storage | Worst Case |
|------|------------------|-------------|------------|
| Google-managed | GCP | GCP | GCP can read data |
| CMEK | You (via KMS) | Cloud KMS | GCP encrypts/decrypts with your keys but can't access KMS master keys |
| CSEK | You only | Not stored by GCP | No one decrypts without your key |

**CMEK recommended for**: Compliance (HIPAA, PCI DSS), regulatory requirements
**CSEK recommended for**: Maximum control, defense-in-depth

---

### Q49: What is Cloud KMS? How does key rotation work?

**Answer**: Cloud KMS is a managed key management service for creating, storing, and managing cryptographic keys.

**Key rotation types**:
- **Automatic**: KMS automatically generates a new key version on schedule (e.g., every 90 days)
- **Manual**: You trigger rotation explicitly
- **Rotation schedule**: Configurable per key (min 24 hours)

**Key states**: Enabled → Disabled → Scheduled for destruction → Destroyed

---

### Q50: What is Secret Manager? When to use it vs KMS?

**Answer**: Secret Manager stores API keys, passwords, certificates, and other secrets.

| Feature | Secret Manager | Cloud KMS |
|---------|---------------|-----------|
| Purpose | Store secrets (passwords, API keys) | Manage encryption keys |
| Payload | Any string/binary | Not designed for secret storage |
| Versioning | Built-in (versions + disable) | Key versions |
| Rotation | Automatic rotation with Cloud Scheduler | Automatic or manual |
| Access logging | Cloud Audit Logs | Cloud Audit Logs |

**When to use each**:
- **Secret Manager**: Passwords, API keys, database credentials, certificates
- **KMS**: Encryption keys for encrypting/decypting data at rest or in transit

---

### Q51: What is Cloud Audit Logs? What types of logs are available?

**Answer**: Cloud Audit Logs records administrative and data-access activities in GCP.

**Log types**:

| Log Type | What It Records | Retention |
|----------|----------------|-----------|
| Admin Activity | API calls that modify config | 400 days |
| Data Access | API calls that read data/config | 400 days (default off) |
| System Event | Non-human GCP actions | 400 days |
| Access Transparency | Google staff access to your data | 400 days |

**Best practices**:
- Enable Data Access logs for production
- Export logs to BigQuery for analysis
- Set up log-based metrics + alerts for suspicious activity
- Use log sinks for long-term archival to Cloud Storage

---

### Q52: What is Access Transparency?

**Answer**: Access Transparency logs give you visibility into actions taken by Google Cloud support or engineering staff on your data. These logs record:
- When Google staff accessed your data
- What they accessed
- Why they accessed it
- Whether it was user-authorized

**Available for**: CMEK-enabled organizations. Not available for Google-managed encryption.

---

### Q53: Explain Organization Policy Service and constraints.

**Answer**: Organization Policy Service lets you set constraints on GCP resources at the org, folder, or project level.

**Common constraints**:
```yaml
# Restrict VM external IPs
constraints/compute.vmExternalIpAccess

# Require OS login
constraints/compute.requireOsLogin

# Restrict allowed VM locations
constraints/gcp.resourceLocations

# Disable service account key creation
constraints/iam.disableServiceAccountKeyCreation

# Require CMEK for certain services
constraints/gcp.restrictCmekCryptoKeyProjects
```

**Use case**: Enforce security policies across all projects without requiring per-project configuration.

---

### Q54: What is Workload Identity Federation?

**Answer**: Allows external identities (AWS IAM, Azure AD, GitHub Actions, Active Directory) to impersonate GCP service accounts without keys.

**How it works**:
1. External workload gets a token from its identity provider
2. It exchanges the token for a GCP access token via Workload Identity Federation
3. The access token is used to call GCP APIs

**Benefits**:
- No service account keys to manage
- No secret rotation
- Works with any OIDC or SAML provider

---

### Q55: Explain Shielded VMs and Confidential VMs.

| Feature | Shielded VM | Confidential VM |
|---------|-------------|-----------------|
| Purpose | Protect against rootkits/bootkits | Encrypt data in use |
| Technology | Secure Boot, vTPM, Integrity Monitoring | AMD SEV-ES, Intel TDX |
| Protection | Firmware/boot integrity | Memory encryption |
| Performance | Minimal impact | ~10–15% overhead |
| Compliance | General security | High sensitivity data |

**Shielded VM features**:
- **Secure Boot**: Verifies kernel signature
- **vTPM**: Virtual Trusted Platform Module
- **Integrity Monitoring**: Monitors boot measurements

**When to use**:
- Shielded: All production VMs
- Confidential: Multi-tenant environments for sensitive data

---

### Q56: How does Cloud Data Loss Prevention (DLP) work?

**Answer**: Cloud DLP automatically discovers, classifies, and protects sensitive data.

**Capabilities**:
- **Inspection**: Scans for PII, PCI, HIPAA, custom regex patterns
- **Risk analysis**: Re-identification risk scoring
- **De-identification**: Masking, tokenization, encryption, date shifting
- **Sample methods**: `INFO_TYPE_TRANSFORM`, `REDACT`, `REPLACE`, `TOKENIZATION`

**Example use case**:
```python
dlp = google.cloud.dlp_v2.DlpServiceClient()
item = {"value": "My email is user@example.com"}
info_types = [{"name": "EMAIL_ADDRESS"}]
response = dlp.inspect_content(
    parent=f"projects/{project}/locations/global",
    item=item,
    inspect_config={"info_types": info_types},
)
```
