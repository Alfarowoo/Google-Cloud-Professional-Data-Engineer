# Real-World Scenarios — 20 Troubleshooting & Decision Questions

> Each scenario describes a real situation. Think through your diagnosis, first steps, tools, and prevention.

---

## How to Approach Scenario Questions

**Framework**:

1. **Define the problem**: What exactly is happening? What are the symptoms?
2. **Identify scope**: Is it one query, one pipeline, all pipelines? One region?
3. **Gather data**: What logs, metrics, or information do you need first?
4. **Form hypotheses**: List possible causes, ranked by likelihood.
5. **Test**: What's the quickest way to prove or disprove each hypothesis?
6. **Fix**: Implement the solution, validate it works.
7. **Prevent**: What monitoring, testing, or process changes prevent recurrence?

**Key principle**: When asked "What's your first step?" — the answer is usually **NOT** "restart the pipeline" or "re-query." It's "**check the logs / metrics**" or "**check the monitoring dashboard**."

---

## Scenario 1: BigQuery Query Suddenly Slow

**Situation**: Your team's critical dashboard query has been running consistently in 2 seconds for months. Today it's taking 5+ minutes and timing out.

### How would you diagnose?

1. **Check BigQuery job history** — Look at the job's execution details:
   - Was it waiting for slots? (high `waiting_time` in execution timeline)
   - Did bytes processed increase? (more data being scanned)
   - Did the query plan change? (different stages, shuffles)

2. **Check slot utilization** (`INFORMATION_SCHEMA.JOBS`):
   ```sql
   SELECT 
     period_start,
     SUM(slot_usage) / COUNT(*) AS avg_slot_utilization,
     SUM(IF(slot_usage = 0, 1, 0)) AS idle_periods
   FROM `region-us.INFORMATION_SCHEMA.JOBS_TIMELINE`
   WHERE job_id = 'problem-job-id'
   GROUP BY period_start;
   ```

3. **Check for concurrent heavy queries**:
   ```sql
   SELECT job_id, user_email, total_slot_ms, TIMESTAMP_DIFF(end_time, start_time, SECOND) AS duration
   FROM `region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT`
   WHERE start_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)
   ORDER BY total_slot_ms DESC;
   ```

4. **Check if the underlying data changed** — new data added without partitioning? Schema change?

### Common causes (ranked by frequency):
1. **Query contention** — other queries consuming all available slots
2. **Data growth** — table grew without partitioning, scanning all partitions
3. **Materialized view invalidation** — base table changed, MV being rebuilt
4. **Table schema change** — new columns or type changes affecting query plan
5. **BI Engine cache eviction** — if previously accelerated by BI Engine

### First step:
Open BigQuery UI, find the query job, click "Execution details." Look for high `waiting` time in the slot-ratio chart. If waiting > 50% of total time, it's slot contention.

### Tools:
- BigQuery UI (Job History, Execution Details)
- `INFORMATION_SCHEMA.JOBS` and `JOBS_TIMELINE`
- Cloud Monitoring (slot utilization dashboard)

### Prevention:
- Set up Cloud Monitoring alerts on: average slot utilization > 80%, query wait time > 10s
- Use reservations for critical workloads
- Add query timeout at project level
- Implement per-user quota

---

## Scenario 2: Data Pipeline Failing Intermittently

**Situation**: Your Dataflow pipeline runs successfully most days but fails 2–3 times per week with different errors. Restarting always fixes it.

### How would you diagnose?

1. **Examine worker logs**: Look for patterns in the errors — are they always the same error at the same stage?
2. **Check error types**:
   - OOM errors → Memory pressure
   - Connection timeouts → External service dependency
   - Data parsing errors → Schema drift
   - Worker evictions → Resource constraints
3. **Check cluster metrics**: CPU, memory, disk utilization just before failures
4. **Review the error "signature"**: Same error every time vs random errors?

### First step:
Collect the last 10 failure logs and look for a common pattern. If they're all "worker lost contact with service" errors, it's likely networking. If they're "OOM killed" messages, it's memory.

### Common causes:
1. **External API rate limiting** — calling an API that throttles at certain times
2. **Data skew** — hot keys causing memory pressure on specific workers
3. **Intermittent networking** — VPC/peering issues
4. **Zonal resource exhaustion** — zone running out of the specific VM type
5. **Pipeline update issue** — code change that introduced non-determinism

### Fix:
- Add retry logic for external calls
- Enable Streaming Engine (reduces OOM risk)
- Add key salting for hot keys
- Use multi-zone worker configuration
- Add `max_workers` to control scale

### Prevention:
- Set up Dataflow monitoring alerts (failed worker count, system lag)
- Implement pipeline health checks
- Add `--experiments=enable_vertical_autoscaling`
- Use Dataflow Prime for automatic optimization

---

## Scenario 3: Data Quality Issue Found by Business

**Situation**: The finance team reports that the weekly revenue report shows $1.2M, but the source system shows $1.5M. The discrepancy is 20%.

### How would you diagnose?

1. **Reproduce the discrepancy**: Query both systems at a granular level (daily, by product, by region)
2. **Check if the difference is systematic** (always lower) or variable (sometimes higher, sometimes lower)
3. **Trace the data lineage**: Source → Bronze → Silver → Gold → Report
4. **Check each transformation step**: Did we filter something out? Did we deduplicate?

### First step:
Ask the business: "Do you have a specific transaction you expected to see that's missing?" A concrete example is worth 1000 aggregate checks.

### Investigation:
```sql
-- Compare source vs target at daily granularity
SELECT 
    sale_date,
    COUNT(*) AS source_count,
    SUM(amount) AS source_total
FROM source_system.orders
WHERE sale_date BETWEEN '2024-01-01' AND '2024-01-07'
GROUP BY sale_date;

SELECT 
    sale_date,
    COUNT(*) AS target_count,
    SUM(amount) AS target_total
FROM curated.daily_sales
WHERE sale_date BETWEEN '2024-01-01' AND '2024-01-07'
GROUP BY sale_date;
```

### Common causes:
1. **Missing data** — a batch failed silently, some records weren't ingested
2. **Duplicate removal** — legitimate orders deduplicated incorrectly
3. **Incorrect join** — left join dropping unmatched records
4. **Time zone issue** — dates shifting by ±1 day
5. **Currency conversion** — wrong rate applied
6. **Filter too aggressive** — excluding valid transactions

### Prevention:
- Row count reconciliation check at each pipeline stage
- YAML-based data contracts with expected ranges
- Automated regression testing for finance metrics
- dbt tests: `not_null`, `unique`, `accepted_values`, `relationships`
- Alert on row count deviation > 5%

---

## Scenario 4: Streaming Pipeline Falling Behind

**Situation**: Your Dataflow streaming pipeline has been running for 6 months. In the last week, data freshness has increased from 30 seconds to 15 minutes.

### How would you diagnose?

1. **Check system lag and data freshness metrics**:
   - System lag: Time data waits before processing
   - Data freshness: How old is the most recently processed data
2. **Check Pub/Sub subscription backlog**: Is Pub/Sub queueing messages faster than Dataflow can process?
3. **Check worker CPU/memory**: Are workers saturated?
4. **Check autoscaling**: Is the pipeline at `maxNumWorkers`?

### First step:
Check the Dataflow monitoring page — look at the "Data Freshness" and "System Lag" metrics. Also check if the pipeline is at its `maxNumWorkers` limit.

### Common causes:
1. **Traffic increase**: More data being produced than when pipeline was designed
2. **Autoscaling hitting max**: `maxNumWorkers` needs to be increased
3. **External dependency slow**: An API call in the pipeline is timing out
4. **Hot key**: One key has disproportionate data, causing skew
5. **State growth**: Stateful DoFn accumulating too much state
6. **Worker machine type**: Workers don't have enough CPU/memory

### Fix:
```python
# Increase max workers
options = PipelineOptions(
    streaming=True,
    max_num_workers=200,  # Was 50
    autoscaling_algorithm='THROUGHPUT_BASED',
    enable_streaming_engine=True,  # Move state off workers
)
```

### Prevention:
- Set up alerts on: `data_freshness > 5 min`, `system_lag > 5 min`
- Enable Streaming Engine
- Use Dataflow Prime (ML-based autoscaling)
- Regularly review `maxNumWorkers` against traffic projections
- Monitor state size: `ElementCount`, `MeanByteSize`

---

## Scenario 5: Cost Spike

**Situation**: Your monthly GCP bill jumped from $10K to $25K. You need to identify the cause within 24 hours.

### How would you diagnose?

1. **Open Cloud Billing reports**: Filter by service, project, and region
2. **Compare month-over-month**: Look at the spike date
3. **Check per-service cost**: Is it BigQuery, Dataflow, Cloud Storage, Pub/Sub?

### First step:
Go to Billing → Reports. Set custom date range to compare spike month vs previous month. Sort by "Cost Increase" descending.

### Common causes:

| Service | Cause | Detection |
|---------|-------|-----------|
| BigQuery | `SELECT *` on large unpartitioned table | `INFORMATION_SCHEMA.JOBS` — check bytes processed |
| BigQuery | Streaming inserts (higher per-row cost) | Check `streaming_insert_bytes` metric |
| Dataflow | Streaming pipeline always-on | Check `vcpu_count`, worker hours |
| Dataflow | Batch pipeline over-provisioned | Check worker count vs utilization |
| Cloud Storage | Lifecycle not configured | Storage bucket size by class |
| Pub/Sub | High throughput spike | Check topic delivery metrics |
| Cloud Composer | Environment size | Check environment size (small vs medium vs large) |

### BigQuery cost investigation:
```sql
-- Find expensive queries
SELECT
    job_id,
    user_email,
    query,
    ROUND(total_bytes_billed / POW(1024, 4), 4) AS TiB_billed,
    ROUND(total_bytes_billed * 5 / POW(1024, 4), 2) AS estimated_cost,
    TIMESTAMP_DIFF(end_time, start_time, SECOND) AS duration_s,
FROM `region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT`
WHERE DATE(creation_time) >= DATE_SUB(CURRENT_DATE(), INTERVAL 30 DAY)
ORDER BY total_bytes_billed DESC
LIMIT 20;
```

### Fix:
- BigQuery costly query → optimize (add partition/cluster filter, use materialized view)
- Dataflow over-provisioned → reduce `maxNumWorkers`, use FlexRS
- Cloud Storage → add lifecycle policy to move to colder tiers
- Remove unused resources

### Prevention:
- Budget alerts at 50%, 75%, 90%, 100%
- Weekly cost review dashboard
- Cost allocation by labels (team, project, environment)
- Set BigQuery query quota per user/project
- Use data tiering: hot (BQ 30d), warm (BQ partitioned, 90d), cold (GCS)

---

## Scenario 6: Schema Evolution Breaking Downstream

**Situation**: A source system added 3 new columns to a table. The existing pipeline broke, and downstream reports started showing NULLs.

### How would you diagnose?

1. **Check the pipeline error logs**: What specific error? (type mismatch, missing column, extra column)
2. **Compare source schema vs pipeline schema**: What changed?
3. **Check downstream tables**: Are new columns being written? Are old columns still populated?
4. **Check data lineage**: Which reports use the changed columns?

### First step:
Query `INFORMATION_SCHEMA.COLUMNS` for the source table before and after the change. Identify the exact differences.

```sql
-- Before (DWH documentation)
-- After
SELECT column_name, data_type, is_nullable
FROM `project.dataset.INFORMATION_SCHEMA.COLUMNS`
WHERE table_name = 'source_table';
```

### Common causes:
1. **Source system added** columns (most common — easy to handle)
2. **Source system removed** columns (rare — requires data lineage check)
3. **Source system changed column type** (INT to FLOAT is OK; STRING to INT is breaking)
4. **Source system renamed** columns (hardest — no automated detection)

### Fix:

**For strict pipelines** (schema validation):
```python
class SchemaAwareDoFn(beam.DoFn):
    """Handle schema drift by logging and routing unknown fields."""
    def process(self, element, dlq=beam.DoFn.TaggedOutput('dlq')):
        known_fields = {'id', 'name', 'city', 'amount'}
        new_fields = set(element.keys()) - known_fields
        
        if new_fields:
            logging.info(f"New fields detected: {new_fields}")
            # Route to DLQ for review
            yield dlq({'record': element, 'new_fields': list(new_fields)})
        elif set(known_fields) - set(element.keys()):
            # Missing required fields
            yield dlq({'record': element, 'error': 'missing_fields'})
        else:
            yield element
```

**For SQL-based pipelines**:
```sql
-- Use SELECT *EXCEPT to handle new columns gracefully
SELECT * EXCEPT (new_col1, new_col2) FROM source_table;
```

**Best practice**: Implement schema registry with compatibility checks. Schema changes should require reviewer approval before deployment.

### Prevention:
- Schema registry (Avro/Protobuf) with BACKWARD compatibility mode
- Automated schema comparison as part of CI/CD
- Alert on schema drift (new columns, type changes)
- Data contract between source and pipeline teams

---

## Scenario 7: IAM Permission Denied

**Situation**: A new data analyst joined the team. They can see the BigQuery dataset in the UI but get "Access Denied" when querying.

### How would you diagnose?

1. **Check the error message**: Is it a table-level, dataset-level, or column-level denial?
2. **Check the user's IAM roles**: What roles do they have at project, dataset, and table level?
3. **Check for IAM deny policies**: Are there deny rules preventing access?
4. **Check for VPC Service Controls**: Are there perimeter restrictions?
5. **Check row-level security / column-level security**: Are there restrictions on the data itself?

### First step:
In the GCP Console, go to IAM → find the user → check their roles. Also check the BigQuery dataset permissions.

### Common causes:
1. **Dataset-level permissions missing**: User has project-level `bigquery.user` but not dataset-level `bigquery.dataViewer`
2. **Authorized view only**: User only has access to an authorized view, not the underlying table
3. **VPC-SC**: User is outside the VPC-SC perimeter
4. **Column-level security**: User doesn't have access to a specific policy tag
5. **Organization policy**: Constraint blocking access from non-corporate IP

### Fix:
```yaml
# Grant dataset-level access
- members: user:analyst@example.com
  role: roles/bigquery.dataViewer
  resource: //bigquery.googleapis.com/projects/my-project/datasets/analytics

# Or for authorized views
- members: user:analyst@example.com
  role: roles/bigquery.dataViewer
  resource: //bigquery.googleapis.com/projects/my-project/datasets/analytics/tables/authorized_view
```

### Prevention:
- Use groups (not individual users) in IAM policies
- Use Authorized Views for granular access control
- Document the access pattern in a data catalog
- Automated IAM review (Cloud Asset Inventory)

---

## Scenario 8: Data Breach Concern

**Situation**: An external security researcher found that a public Cloud Storage bucket contains customer PII (emails, phone numbers). The bucket was supposed to be private.

### How would you diagnose?

1. **Immediate containment**: Make the bucket private NOW (don't wait for root cause)
2. **Audit the bucket**: Check access logs to determine who accessed it and when
3. **Determine exposure scope**: What data? How many records? How long was it public?
4. **Check root cause**: Was it human error? A script bug? Infrastructure-as-code misconfiguration?

### Immediate actions:
```bash
# Remove all-users and all-authenticated-users access
gsutil iam ch -d allUsers gs://bucket-name
gsutil iam ch -d allAuthenticatedUsers gs://bucket-name

# Check current permissions
gsutil iam get gs://bucket-name

# Check access logs (if enabled)
bq query "SELECT * FROM my_project.bucket_logs WHERE bucket = 'bucket-name'"
```

### Root cause investigation:
- Check when the bucket was created and when permissions changed
- Review git history for IAM configuration changes
- Interview the team member who last modified permissions

### Common causes:
1. **Human error**: Someone accidentally ran `gsutil iam ch allUsers` instead of a specific user
2. **Script bug**: Deployment script used `-d allUsers` instead of `-d` with user email
3. **Default permissions**: Bucket inherited permissive organization policy
4. **Missing guardrails**: No organization policy preventing public access

### Prevention:
```yaml
# Organization policy to prevent public buckets
constraints/storage.publicAccessPrevention
# Set to: TRUE (prevents making buckets public)

# Organization policy to require uniform bucket-level access
constraints/storage.uniformBucketLevelAccess
```

### Permanent fixes:
- Enable **Public Access Prevention** at organization level
- Enable **Uniform Bucket-Level Access** on all buckets
- Use **VPC-SC** to prevent data exfiltration even if permissions are wrong
- Cloud DLP scans to detect PII in storage
- Weekly IAM review with Cloud Asset Inventory
- Pre-commit hooks that detect public bucket IAM configurations

---

## Scenario 9: Pub/Sub Messages Not Being Delivered

**Situation**: A downstream service stopped receiving messages from a Pub/Sub topic. Messages are being published but subscribers aren't receiving them.

### How would you diagnose?

1. **Check the subscription backlog**: Are messages accumulating in the subscription?
2. **Check subscriber health**: Is the subscriber running? Is it acking messages?
3. **Check for unacked messages**: Are messages being delivered but not acked?
4. **Check for dead letter topic**: Are messages being sent to the DLQ?
5. **Check subscription filter**: Does a filter accidentally exclude all messages?

### First step:
Go to Pub/Sub → Subscriptions → Select the subscription → Look at "Unacked message count" and "Oldest unacked message age."

### Common causes:
1. **Subscriber crashed**: The consuming service is down
2. **Ack deadline too short**: Subscriber doesn't finish processing before ack deadline
3. **Nacked messages loop**: Subscriber is nacking all messages (re-delivery loop)
4. **Subscription filter changed**: A filter accidentally excludes all messages
5. **Subscriber backlogged**: Messages are being delivered but not processed fast enough

### Fix:

**Check subscriber configuration**:
```python
# Increase ack deadline for slow subscribers
subscriber = pubsub_v1.SubscriberClient()
subscription_path = subscriber.subscription_path(project, subscription_name)

subscriber.update_subscription(
    subscription={
        'name': subscription_path,
        'ack_deadline_seconds': 600,  # Increase from default 10s
    },
    update_mask={'paths': ['ack_deadline_seconds']}
)
```

**Enable exactly-once delivery**:
```python
subscriber.update_subscription(
    subscription={
        'name': subscription_path,
        'enable_exactly_once_delivery': True,
    },
    update_mask={'paths': ['enable_exactly_once_delivery']}
)
```

### Prevention:
- Monitoring alerts on: subscription backlog > 100K messages, oldest unacked message > 5 min
- Dead letter topic for poison messages
- Subscription with flow control to prevent subscriber overwhelm
- Health checks on subscriber services
- Exactly-once delivery to prevent duplicate processing

---

## Scenario 10: Schema Registry Conflict

**Situation**: You use Avro schema registry for your Kafka/Pub/Sub messages. A producer deployed a new schema version that broke existing consumers.

### How would you diagnose?

1. **Check the schema registry**: What's the current schema version? What changed?
2. **Check the compatibility mode**: BACKWARD, FORWARD, FULL, or NONE?
3. **Check consumer error logs**: What's the exact deserialization error?
4. **Compare old vs new schema**: What fields changed?

### First step:
Look at the schema registry audit log to find the schema version that was registered before the consumer breakage. Check its compatibility mode.

### Common causes:
1. **Wrong compatibility mode**: NONE compatibility allows breaking changes
2. **Required field removed**: BACKWARD compatibility requires keeping all fields
3. **Field type changed**: INT → STRING is breaking
4. **Default value removed**: Required field added without default

### Fix:
```python
# Set BACKWARD compatibility (most common for data pipelines)
schema_registry.update_compatibility(
    subject='transactions-value',
    level='BACKWARD'
)

# BACKWARD allows:
# - Adding optional fields
# - Removing fields
# - Changing default values
# - Adding default values to existing fields
```

### Prevention:
- Enforce BACKWARD or FULL compatibility in CI/CD
- Schema evolution review in code review process
- Producer and consumer contracts
- Schema version documentation
- Test consumer against new schema before deployment

---

## Scenario 11: Cloud Composer DAG Stuck

**Situation**: A critical Airflow DAG has been in "running" state for 6 hours. It normally completes in 30 minutes.

### How would you diagnose?

1. **Check DAG details**: Which task is running? How long has it been running?
2. **Check task logs**: Is the task actually doing work or stuck?
3. **Check Airflow infrastructure**: Are the scheduler, worker pod, and webserver healthy?
4. **Check for task dependencies**: Is a task waiting for an upstream task that failed?
5. **Check Celery queue**: Are tasks queued but not picked up by workers?

### First step:
In the Airflow UI, find the stuck DAG → click on the running task → view "Log" and "Task Instance Details."

### Common causes:
1. **Task stuck on external call**: API call that never returns (missing timeout)
2. **Worker pod not picking up task**: GKE issues or insufficient resources
3. **Database connection pool is full**: Too many connections
4. **Scheduler is overloaded**: Too many DAGs, not enough scheduling capacity
5. **Git-sync issue**: DAG files not syncing properly

### Fix:

**Mark task as failed and retry**:
```python
# Airflow CLI
gcloud composer environments run my-env --location us-central1 tasks clear -- my_dag my_task
gcloud composer environments run my-env --location us-central1 tasks run -- my_dag my_task 2024-06-18
```

**Prevent stuck tasks**:
```python
# Always set timeouts on external calls
from airflow.providers.http.hooks.http import HttpHook

hook = HttpHook(method='POST', http_conn_id='my_api')
response = hook.run(
    endpoint='/api/data',
    data=json.dumps(payload),
    extra_options={'timeout': 300}  # 5 minute timeout
)

# Use Airflow execution_timeout
my_task = PythonOperator(
    task_id='call_external_api',
    python_callable=call_api,
    execution_timeout=timedelta(minutes=10),
    retries=3,
    retry_delay=timedelta(minutes=2),
)
```

### Prevention:
- Monitor: task pending/running duration, worker queue depth
- Set execution_timeout on all tasks
- Use SLAs to alert when DAG runs too long
- Auto-scale worker pool based on queue depth
- Regular Airflow infrastructure health checks

---

## Scenario 12: Data Lake Storage Costs Too High

**Situation**: Your Cloud Storage data lake is 500 TB and costs $15K/month. Most data is never accessed after 30 days.

### How would you diagnose?

1. **Check storage class distribution**: What % is in Standard, Nearline, Coldline, Archive?
2. **Check data access patterns**: What data is accessed daily, weekly, monthly?
3. **Check lifecycle policies**: Are any configured?
4. **Check for redundancy**: Are there multiple copies of the same data?

### First step:
Go to Cloud Storage → Buckets → Check "Storage" metrics to see per-class usage.

### Investigation:
```bash
# Check storage class distribution
gsutil du -s -c gs://my-data-lake/**

# Enable Autoclass
gsutil autoclass set on gs://my-data-lake

# Check Autoclass recommendations
gsutil autoclass get gs://my-data-lake
```

### Fix:

**Implement lifecycle policy**:
```yaml
# Move to appropriate tiers automatically
lifecycle:
- action:
    type: SetStorageClass
    storageClass: NEARLINE
  condition:
    age: 30d
- action:
    type: SetStorageClass
    storageClass: COLDLINE
  condition:
    age: 90d
- action:
    type: SetStorageClass
    storageClass: ARCHIVE
  condition:
    age: 365d
- action:
    type: Delete
  condition:
    age: 2555d  # 7 years
```

**Use Autoclass**: Simpler than manual lifecycle — automatically transitions objects based on access patterns.

### Savings estimate:
- Standard → Nearline (30d): ~40% savings
- Nearline → Coldline (90d): ~20% additional savings
- Coldline → Archive (365d): ~50% additional savings

### Prevention:
- Weekly storage cost reports
- Monitor unused buckets (no access in 30 days)
- Set Autoclass on all data lake buckets
- Regular clean-up of temp/staging data

---

## Scenario 13: Machine Learning Model Not Improving

**Situation**: You deployed a customer churn model. After 3 months, its accuracy dropped from 85% to 72%.

### How would you diagnose?

1. **Check model monitoring**: Has there been data drift or concept drift?
2. **Compare training vs serving distributions**: Are feature distributions different?
3. **Check for data quality issues**: Are there new null patterns? Missing values?
4. **Check for business changes**: New pricing? New competitor? Product launch?

### First step:
Run distribution comparison on the top 5 most important features between training data and recent serving data.

```python
from scipy import stats

def detect_drift(train_data, serving_data, features):
    """KS-test for each feature."""
    drifts = {}
    for feature in features:
        stat, p_value = stats.ks_2samp(train_data[feature], serving_data[feature])
        drifts[feature] = {
            'd_stat': stat,
            'p_value': p_value,
            'drift_detected': p_value < 0.05
        }
    return drifts
```

### Common causes:
1. **Data drift**: Customer behavior changed (e.g., post-COVID buying habits)
2. **Concept drift**: Relationship between features and churn changed
3. **Training-serving skew**: Different feature engineering between training and serving
4. **Data quality degradation**: More missing values, new error patterns in source data

### Fix:
```python
# Retrain with recent data
model.retrain(training_data={
    'features': get_features(last_6_months),
    'label': get_labels(last_6_months),
})

# Update feature store with recent data
feature_store.register_features(get_new_features())
```

### Prevention:
- Vertex AI Model Monitoring (auto-detect drift)
- Scheduled retraining (weekly or monthly)
- Holdout test set for monitoring
- Feature importance tracking over time
- Model performance dashboard (accuracy over time)

---

## Scenario 14: Dataflow Job Takes Too Long to Start

**Situation**: A batch Dataflow job takes 15 minutes just to start. The actual processing takes 20 minutes.

### How would you diagnose?

1. **Check Dataflow job startup stages**:
   - Job submission → Staging resources (5 min)
   - Worker provisioning (5 min)
   - Start processing (5 min)
2. **Check worker provisioning**: Is it starting in a zone with low capacity?
3. **Check total ~15 min overhead**: 15 min startup + 20 min processing = inefficient for small jobs

### First step:
Check the Dataflow job page — look at the timeline chart showing startup vs execution time.

### Common causes:
1. **Zone resource constraints**: Zone is busy, workers provision slowly
2. **Staging costs**: Large JAR/container files slow down staging
3. **Small job, long startup**: Job is too small for the overhead of Dataflow
4. **Default worker type**: Using a worker type that's slow to provision

### Fix:

**Use FlexRS for batch jobs**:
```python
options = PipelineOptions(
    flexible_resource_scheduling=True,  # FlexRS
    temp_location='gs://my-bucket/temp',
    staging_location='gs://my-bucket/staging',
)
```
FlexRS can start 30–40% faster.

**Reduce startup overhead**:
```python
# Minimize startup time for small jobs
options = PipelineOptions(
    experiments=[
        'min_worker_harness_threads=1',  # Fewer threads = faster startup
        'use_fast_serialization',  # Faster worker startup
    ],
    number_of_worker_harness_threads=1,
    worker_region='us-central1',  # Specify region explicitly
)
```

**Alternative**: For very small jobs (< 1 GB, < 10 min processing), consider:
- Cloud Functions (for simple processing)
- Cloud Run Jobs (for containerized processing)
- BigQuery SQL (for SQL-based transformations)

### Prevention:
- Monitor: job startup time as % of total time
- Alert on startup > 30% of total run time
- Choose worker region with good capacity
- Consider alternative processing for small jobs

---

## Scenario 15: dbt Model Failed After Schema Change

**Situation**: A dbt model that ran successfully for months now fails with a schema mismatch error after a source table was modified.

### How would you diagnose?

1. **Check the error message**: What exact column/type mismatch?
2. **Compare dbt source definition vs actual schema**: What changed?
3. **Check dbt state**: Is there a `manifest.json` showing the expected schema?
4. **Check git history for source YAML changes**

### First step:
```bash
# Compare dbt source schema with actual
dbt run --full-refresh --select my_model  # Force refresh

# Or check with
dbt debug --config-dir
```

### Common causes:
1. **Source table columns added/removed**: dbt `source()` macro defines expected columns
2. **Type changes**: Column type changed in source but not in dbt model
3. **dbt schema YAML not updated**: `schema.yml` doesn't reflect the actual schema
4. **Non-breaking change missed**: A nullable column was changed to required

### Fix:

**Update dbt source definition**:
```yaml
# schema.yml
version: 2

sources:
  - name: source_system
    database: my_project
    schema: raw
    tables:
      - name: orders
        loaded_at_field: updated_at
        columns:
          - name: order_id
            data_type: integer
            description: "Primary key"
          - name: amount
            data_type: float
          - name: new_col  # Added
            data_type: string
            description: "New column from source update"
```

**Handle gracefully**:
```sql
-- Use COALESCE for new/broken columns
SELECT
    order_id,
    amount,
    COALESCE(new_col, 'default') AS new_col
FROM {{ source('source_system', 'orders') }}
```

### Prevention:
- Add `schema.yml` with explicit column definitions for all sources
- Run `dbt source freshness` to detect source changes
- dbt test: `relationships`, `accepted_values`, `not_null`
- CI/CD pipeline checks: compare source schema vs schema YAML
- dbt `state:modified` to only run models affected by changes

---

## Scenario 16: BigQuery Table Corruption

**Situation**: A critical dimension table shows incorrect data. Some rows have NULL values in previously populated columns. There's no backup.

### How would you diagnose?

1. **Check recent DML operations**: Who ran UPDATE/DELETE/MERGE on this table?
2. **Check time travel**: Use `FOR SYSTEM_TIME AS OF` to see data from before the issue
3. **Check job history**: What queries modified the table in the last 24 hours?
4. **Check for script/automation**: Did a pipeline overwrite the table incorrectly?

### First step:
```sql
-- Check if data was correct at some point in the past
-- (up to 7 days ago)
SELECT * 
FROM my_project.my_dataset.my_table
  FOR SYSTEM_TIME AS OF TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 6 HOUR)
LIMIT 100;

-- If this shows correct data, you know when the corruption happened
-- Narrow the time window to find the exact job
```

### Common causes:
1. **Incorrect MERGE operation**: Wrong join condition caused NULL updates
2. **Wrong TRUNCATE/INSERT**: Pipeline truncated and inserted incomplete data
3. **Wrong DML script**: Manual query with incorrect WHERE clause
4. **Data source with bugs**: Source system produced bad data

### Fix - recover from time travel:
```sql
-- Option 1: Restore from time travel (if less than 7 days ago)
CREATE OR REPLACE TABLE my_project.my_dataset.my_table
  CLONE my_project.my_dataset.my_table
  FOR SYSTEM_TIME AS OF TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 6 HOUR);

-- Option 2: Create a snapshot and merge
CREATE TABLE my_project.my_dataset.my_table_backup
  CLONE my_project.my_dataset.my_table
  FOR SYSTEM_TIME AS OF TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 6 HOUR);

-- Then fix the corrupted rows
MERGE my_project.my_dataset.my_table t
USING my_project.my_dataset.my_table_backup b
ON t.key = b.key
WHEN MATCHED AND t.correct_data IS NULL THEN
    UPDATE SET correct_data = b.correct_data;
```

### Prevention:
- Implement safe-update patterns (UPDATE with WHERE, then verify)
- BigQuery snapshots for daily backups
- `CREATE TABLE ... CLONE` as a pre-deployment backup
- Git-controlled DDL/DML scripts
- Audit logging with Data Catalog
- DML change management process

---

## Scenario 17: Cloud Functions Cold Start Issue

**Situation**: A Cloud Function that processes Pub/Sub messages sometimes takes 10+ seconds to respond, causing the Pub/Sub message to be redelivered (duplicate processing).

### How would you diagnose?

1. **Check function invocation logs**: Are there long execution times?
2. **Check cold start frequency**: Is the function scaling to zero?
3. **Check function dependencies**: Does the function load large libraries at startup?
4. **Check runtime**: Python, Node.js, or Go? (Go has fastest cold starts)

### First step:
Check Cloud Function logs with filter "severity=WARNING OR severity=ERROR." Look for functions with execution times > 5 seconds.

### Common causes:
1. **Heavy dependencies**: TensorFlow, Pandas, large libraries loaded at startup
2. **Scaling to zero**: No instances running → cold start takes 1–10 seconds
3. **Global initialization**: Database connections, model loading on every invocation
4. **Inefficient initialization**: `import` statements inside function handler (not at module level)

### Fix:

**Minimize cold start**:
```python
# GOOD: Global initialization (runs once per warm instance)
import os
import google.cloud.bigquery as bq

client = bq.Client()  # Reused across invocations
MODEL = load_model()  # Load once

def process_event(event, context):
    """Handler — runs fast after initialization."""
    data = event['data']
    result = MODEL.predict(data)
    return result
```

**Keep instances warm** (if needed):
```python
# Set min_instance_count to keep at least 1 instance warm
# (available in Cloud Functions 2nd gen)
```

**Switch runtime**: Go cold starts in < 100ms; Python in ~500ms; Node.js in ~200ms.

**Consider Cloud Run instead**: If you need consistent sub-second startup, Cloud Run with `min_instances=1` is better.

### Prevention:
- Monitor: cold start frequency and duration
- Use lightweight dependencies
- Pre-warm with `min_instance_count`
- Consider alternative services (Cloud Run, Dataflow) for latency-sensitive workloads

---

## Scenario 18: VPC Peering Connectivity Issues

**Situation**: Two GCP projects that have VPC peering configured can't communicate. The connection was working yesterday.

### How would you diagnose?

1. **Check VPC peering status**: Is the peering connection "ACTIVE"?
2. **Check firewall rules**: Are ingress/egress rules still in place?
3. **Check subnet overlap**: A new subnet may have been created that overlaps
4. **Check custom routes**: Are routes being advertised correctly?
5. **Check IAM permissions**: Has the service account's access changed?

### First step:
In the GCP Console, go to VPC Network → VPC Network Peering → Check the status of the peering connection.

### Common causes:
1. **One side deleted/recreated the peering**: Need to recreate on both sides
2. **Firewall rule change**: Default deny was added or allow was removed
3. **Subnet overlap**: New subnet range conflicts with peered subnet
4. **DNS resolution issue**: Private zone not forwarded correctly
5. **Organization policy change**: New constraint blocking cross-project connectivity

### Fix:
```bash
# Verify peering is ACTIVE
gcloud compute networks peerings list

# Check firewall rules
gcloud compute firewall-rules list --project=PROJECT_A
gcloud compute firewall-rules list --project=PROJECT_B

# Test connectivity
gcloud compute ssh test-vm --project=PROJECT_A --zone=us-central1-a
ping 10.0.0.5  # IP of VM in peered project
```

### Prevention:
- Monitor VPC peering status with Cloud Monitoring
- Use Shared VPC instead of peering for within-org connectivity
- Document all peering connections in central configuration
- Firewall rule CI/CD with approval process

---

## Scenario 19: Dependency Hell in Pipeline Code

**Situation**: Your Dataflow pipeline uses Apache Beam 2.50 with a specific library. A new security requirement forces you to upgrade the library, which conflicts with Beam's dependencies.

### How would you diagnose?

1. **Check the dependency conflict**: What's the exact `ImportError` or `ModuleNotFoundError`?
2. **Check the dependency tree**: What depends on what?
3. **Check if a class/function was renamed, moved, or deprecated in the new version

### First step:
```bash
# Check dependency tree
pip check
pipdeptree  # Shows dependency tree

# Test in isolated environment
docker run -it --rm python:3.11 bash
pip install apache-beam==2.50.0 my-upgraded-lib==x.y.z
```

### Common causes:
1. **Transitive dependency conflict**: Beam depends on library A v1.x, your code depends on A v2.x
2. **Namespace conflict**: Same class name, different package
3. **Breaking API change**: Library removed `deprecated_function()`
4. **Python version incompatibility**: Library dropped Python 3.8 support

### Fix:

**Option 1: Pin compatible versions**:
```dockerfile
# Dockerfile for Dataflow custom container
FROM gcr.io/dataflow-templates-base/python3-template-launcher-base

RUN pip install apache-beam==2.50.0
RUN pip install my-library==1.2.0  # Compatible with Beam 2.50
```

**Option 2: Use subprocess to isolate dependency**:
```python
# Run the conflicting library in a separate process
import subprocess
result = subprocess.run(
    ['python', '-c', 'from new_lib import func; print(func())'],
    capture_output=True
)
```

**Option 3: Vendor/rename**:
- Copy the library source and rename conflicting modules

### Prevention:
- Pin all dependencies in requirements.txt with exact versions
- Use Docker containers for Dataflow custom environments
- CI pipeline runs: `pip check` before deployment
- Pre-deployment integration tests
- Dependency update policy: review compatibility before upgrading

---

## Scenario 20: Data Lake Unused Data Growth

**Situation**: A data lake that started at 10 TB is now 1 PB. Most data (70%) hasn't been accessed in 6 months. Storage costs are growing 20% month-over-month.

### How would you diagnose?

1. **Analyze access patterns**: What data is actively used vs cold?
2. **Identify who produces what data**: Which teams/pipelines generate the most storage?
3. **Check for redundant data**: Are there duplicate tables, datasets, or buckets?
4. **Check data lifecycle policies**: Are any configured? Are they effective?

### First step:
```sql
-- Find BigQuery tables not accessed recently
SELECT
    table_catalog,
    table_schema,
    table_name,
    total_rows,
    total_partitions,
    ROUND(total_logical_bytes / POW(1024, 4), 2) AS size_tb,
    last_altered,
    TIMESTAMP_DIFF(CURRENT_TIMESTAMP(), last_altered, DAY) AS days_since_last_change
FROM `region-us.INFORMATION_SCHEMA.TABLES`
WHERE table_type = 'BASE TABLE'
  AND TIMESTAMP_DIFF(CURRENT_TIMESTAMP(), last_altered, DAY) > 90
ORDER BY total_logical_bytes DESC;
```

```bash
# Find Cloud Storage buckets with low access
# (Use storage insights + analytics)
```

### Common causes:
1. **No data retention policy**: "We might need it someday"
2. **Duplicate pipelines**: Multiple teams ingesting the same data
3. **Stale staging areas**: Temp data never cleaned up
4. **Fear-based retention**: Compliance paranoia (7 years is common max, not 20 years)
5. **No cost allocation**: Nobody knows how much their data costs

### Strategy:

**Tier 1 — Quick wins** (first week):
- Delete staging/temp data older than 30 days
- Add lifecycle policies to move cold data to Archive
- Deduplicate known redundant datasets

**Tier 2 — Governance** (first month):
- Implement data retention policy: Bronze (7 days), Silver (90 days), Gold (7 years)
- Tag data with owner, criticality, retention period
- Data catalog with last-accessed metrics
- Automated deletion of orphaned data

**Tier 3 — Culture** (ongoing):
- Show teams their storage costs (cost allocation)
- Charge-back or show-back for storage
- Regular "data spring cleaning" sprints
- Data sharing and reuse (reduce duplication)

### Sample retention policy:
```
┌────────┬──────────────────────┬──────────────────────┬──────────────────────┐
│ Layer  │ Active (hot)          │ Warm                  │ Cold (Archive)       │
├────────┼──────────────────────┼──────────────────────┼──────────────────────┤
│ Bronze │ 7 days               │ 30 days (Nearline)   │ Delete after 30 days │
│ Silver │ 90 days              │ 1 year (Standard)    │ Delete after 1 year  │
│ Gold   │ 1 year               │ 3 years (Nearline)   │ 7 years (Archive)    │
└────────┴──────────────────────┴──────────────────────┴──────────────────────┘
```

### Prevention:
- Monthly storage review meetings
- Automated data lifecycle management
- Cost allocation by team with visibility
- Data catalog with freshness metrics
- Right-to-deletion (GDPR) as a forcing function for data hygiene
