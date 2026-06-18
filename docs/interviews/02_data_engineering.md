# Data Engineering — 50+ Interview Questions

> Data architecture, modeling, optimization, governance, and quality.

---

## Data Lake vs Warehouse vs Lakehouse

### Q1: Compare data lake, data warehouse, and lakehouse.

| Aspect | Data Lake | Data Warehouse | Lakehouse |
|--------|-----------|----------------|-----------|
| Data format | Raw (Parquet, Avro, JSON, CSV) | Processed, structured | Open formats (Parquet, Delta, Iceberg) |
| Schema | Schema-on-read | Schema-on-write | Schema-on-write + evolution |
| Processing | Batch + streaming | Batch | Batch + streaming |
| Users | Data scientists, engineers | Analysts, BI tools | All personas |
| Governance | Limited | Strong | Strong |
| Cost | Low ($/TB) | High ($/TB) | Medium ($/TB) |
| Performance | Lower (needs schema) | High (optimized storage) | High (caching + optimization) |
| ACID | Limited | Full | Full (with Delta/Iceberg) |

**GCP equivalents**:
- **Data Lake**: Cloud Storage + Dataproc (Spark)
- **Warehouse**: BigQuery
- **Lakehouse**: BigLake (BigQuery + Cloud Storage + Delta/Iceberg)

---

### Q2: What is BigLake and how does it enable a lakehouse architecture?

**Answer**: BigLake bridges the data lake and warehouse by allowing BigQuery and Spark to query shared data with consistent security.

**Key capabilities**:
- **Multi-engine access**: BigQuery + Spark read the same data with the same permissions
- **Open formats**: Apache Iceberg, Delta Lake, Parquet
- **Fine-grained security**: Row-level + column-level security on lake data
- **Metadata caching**: Columns, partition info cached for performance
- **No data movement**: Query data directly in Cloud Storage

**Architecture**:
```
Cloud Storage (Parquet/Iceberg)
    ├── BigLake tables → Read via BigQuery
    └── External tables  → Read via Spark/Dataproc
```

---

## Medallion Architecture

### Q3: Explain the Medallion Architecture (Bronze/Silver/Gold).

**Answer**: A layered data architecture popularized by Databricks for organizing data processing.

| Layer | Name | Purpose | Data Quality | Schema |
|-------|------|---------|-------------|--------|
| Bronze | Raw | Land source data as-is | Low (raw) | Schema-on-read |
| Silver | Cleaned | Validated, deduped, enriched | Medium | Structured |
| Gold | Aggregated | Business-level aggregates | High | Business schemas |

**Processing flow**:
```
Source → Bronze (raw ingestion) → Silver (cleaning + dedup) → Gold (aggregations) → Consumption
```

**GCP implementation**:
- **Bronze**: Cloud Storage (raw bucket) or Pub/Sub topic → Dataflow (minimal transforms) → BQ raw dataset
- **Silver**: Dataflow or Dataproc → BQ cleaned dataset
- **Gold**: Dataflow or dbt → BQ aggregated dataset

**Benefits**:
- Traceability: Recreate any dataset from bronze
- Debugging: See exactly what arrived vs what was processed
- Incremental processing: Each layer can be processed independently
- Separation of concerns: Different teams own different layers

---

### Q4: How do you handle data quality at each medallion layer?

| Layer | Quality Checks | Actions |
|-------|---------------|---------|
| Bronze | Schema validation, null check on required fields | Reject to dead letter queue |
| Silver | Uniqueness, referential integrity, data type checks, range checks | Quarantine bad records, notify SRE |
| Gold | Business rule validation, completeness checks | Alerts for missing data, SLA monitoring |

**Implementation example**:
```python
# Bronze: Schema validation
def validate_schema(element, schema):
    try:
        return schema.validate(element)
    except Exception as e:
        dlq.publish(json.dumps({"error": str(e), "record": element}))
        return None

# Silver: Dedup + quality
def clean_records(elements):
    seen = set()
    for elem in elements:
        if elem.id not in seen and elem.revenue > 0:
            seen.add(elem.id)
            yield elem
```

---

## ETL vs ELT

### Q5: Compare ETL and ELT. When do you use each?

**Answer**:

| Aspect | ETL | ELT |
|--------|-----|-----|
| Transform location | Dedicated middleware (Dataflow, Spark) | Target database (BigQuery, Snowflake) |
| Compute | Transformation server | Target database compute |
| Data volume | Moderate (transform before loading) | Large (transform in place) |
| Schema changes | Transform handles them in pipeline | Schema evolution handled in DB |
| Latency | Higher (transform step is blocking) | Lower (load immediately, transform on read) |
| Tools | Dataflow, Spark, Informatica | dbt, SQL, BigQuery |
| Data lake support | Adds to lake | Reads from lake |

**When to use ETL**:
- Writing to a data warehouse with limited compute
- Complex transformations that aren't SQL-friendly
- Need to mask/redact data before storage
- Compliance requirement to not store raw data

**When to use ELT**:
- Using a scalable warehouse (BigQuery, Snowflake)
- Agile schema evolution
- Data scientists need access to raw data
- You're building a data lake

---

### Q6: Design an ELT pipeline on GCP.

**Answer**:
```
Source → Pub/Sub → Dataflow (load to raw zone)
                                  ↓
Cloud Storage (Bronze) → BigQuery raw dataset
                                  ↓
                    dbt / SQL transforms (Gold layer)
                                  ↓
                    BigQuery mart dataset → Looker / Tableau
```

**Key decisions**:
- **Loading**: Dataflow for streaming, scheduled BigQuery load jobs for batch
- **Transform**: dbt running on Cloud Run or Composer
- **Orchestration**: Cloud Composer (Airflow)
- **Testing**: dbt tests for data quality
- **Documentation**: dbt docs for lineage
- **CI/CD**: Cloud Build for dbt deployments

---

## Dimensional Modeling

### Q7: Explain Star Schema vs Snowflake Schema vs Data Vault.

| Aspect | Star Schema | Snowflake | Data Vault |
|--------|-------------|-----------|------------|
| Normalization | Denormalized dimensions | Normalized dimensions | Highly normalized |
| Complexity | Low | Medium | High |
| Query performance | Fast | Medium (more joins) | Can be slower (many joins) |
| ETL complexity | Low | Medium | High |
| Loading pattern | Truncate/reload or SCD | Truncate/reload or SCD | Append-only (inserts) |
| Best for | Reporting, OLAP | BI tools | Enterprise data warehousing |
| Audit trail | Manual | Manual | Built-in (hash diff tracking) |

**When to use each**:
- **Star Schema**: Most common. Fast for BI, simple to understand.
- **Snowflake**: When dimension tables are shared across multiple fact tables and storage is a concern (rare today).
- **Data Vault**: When you need full auditability, flexibility, and can invest in the model complexity.

---

### Q8: What are the components of a Data Vault model?

**Answer**:

| Component | Prefix | Description | Grain |
|-----------|--------|-------------|-------|
| Hub | `H_` | Business keys (natural keys) | Per business key |
| Link | `L_` | Relationships between hubs | Per relationship |
| Satellite | `S_` | Descriptive attributes (history) | Per hub/link + time |

**Example**:
```
H_CUSTOMER (customer_id) ← S_CUSTOMER_DETAIL (name, address, load_date)
    ↓
L_ORDER (customer_id + order_id)
    ↓
H_ORDER (order_id) ← S_ORDER_DETAIL (amount, status, load_date)
```

**Key properties**:
- **Append-only**: No updates, all inserts
- **Hash keys**: Use MD5/SHA of business key as primary key
- **Load date timestamp**: Always track when data was loaded
- **Record source**: Track where data came from

---

### Q9: When would you choose Data Vault over Star Schema?

**Answer**:

**Choose Data Vault when**:
- Source systems change frequently (schema evolution)
- Full audit trail is required (regulatory compliance)
- Need to track historical relationships
- Multiple source systems feeding the same model
- Long data warehouse lifecycle (5+ years)

**Choose Star Schema when**:
- Simple, well-understood domain
- Performance is critical for BI/reporting
- Team is small and needs fast delivery
- Source schemas are stable
- You don't need historical tracking of changes

---

## SCD Types

### Q10: What are Slowly Changing Dimensions (SCD)? Explain types 0–6.

| Type | Name | Behavior | Example |
|------|------|----------|---------|
| 0 | Fixed | Dimension never changes | Date dimension |
| 1 | Overwrite | Overwrite old value with new | Customer email (keep latest) |
| 2 | Add new row | Insert new row with version/date range | Customer address (keep history) |
| 3 | Add new column | Add column for previous/current value | Customer status (limited history) |
| 4 | Mini-dimension | Rapidly changing attributes in separate table | Customer demographics (frequently changing) |
| 5 | Mini-dimension + Type 1 | Type 4 + Type 1 bridge to current value | Customer demographics with current flag |
| 6 | Hybrid (1+2+3) | Type 2 row + Type 1 current value column + Type 3 previous value | Customer region (track history + current + previous) |

---

### Q11: Implement SCD Type 2 in BigQuery.

**Answer**:

**Source data** (stream of customer changes):
```json
{"customer_id": 123, "name": "Alice", "city": "SF", "effective_date": "2024-01-01"}
{"customer_id": 123, "name": "Alice", "city": "NYC", "effective_date": "2024-06-01"}
```

**Target table** (SCD Type 2):
```sql
CREATE TABLE dim_customer_scd2 (
    customer_sk INT64 GENERATED BY DEFAULT AS IDENTITY,
    customer_id INT64 NOT NULL,
    name STRING,
    city STRING,
    effective_date DATE,
    end_date DATE,
    is_current BOOL DEFAULT TRUE,
    version INT64 DEFAULT 1,
);
```

**Merge logic**:
```sql
MERGE dim_customer_scd2 t
USING staging_customer s
ON t.customer_id = s.customer_id AND t.is_current
WHEN MATCHED AND (
    t.name != s.name OR
    t.city != s.city
) THEN
    UPDATE SET
        end_date = s.effective_date,
        is_current = FALSE

-- Then insert new row (handled in same transaction or batch)
INSERT INTO dim_customer_scd2
SELECT
    s.customer_id,
    s.name,
    s.city,
    s.effective_date,
    NULL AS end_date,
    TRUE AS is_current,
    COALESCE(MAX(t.version), 0) + 1
FROM staging_customer s
LEFT JOIN dim_customer_scd2 t ON s.customer_id = t.customer_id
GROUP BY 1,2,3,4;
```

---

### Q12: Implement SCD Type 1 and Type 3 in BigQuery.

**Type 1 — Overwrite**:
```sql
MERGE dim_customer_t1 t
USING staging_customer s
ON t.customer_id = s.customer_id
WHEN MATCHED THEN
    UPDATE SET
        name = s.name,
        city = s.city
WHEN NOT MATCHED THEN
    INSERT (customer_id, name, city)
    VALUES (s.customer_id, s.name, s.city);
```

**Type 3 — Previous/Current columns**:
```sql
CREATE TABLE dim_customer_t3 (
    customer_id INT64,
    current_city STRING,
    previous_city STRING,
);

MERGE dim_customer_t3 t
USING staging_customer s
ON t.customer_id = s.customer_id
WHEN MATCHED AND t.current_city != s.city THEN
    UPDATE SET
        previous_city = t.current_city,
        current_city = s.city
WHEN NOT MATCHED THEN
    INSERT (customer_id, current_city, previous_city)
    VALUES (s.customer_id, s.city, NULL);
```

---

## Partitioning and Clustering

### Q13: Explain BigQuery partitioning strategies with examples.

**Partition types**:

```sql
-- Ingestion/partition time (pseudo column _PARTITIONTIME)
CREATE TABLE my_table (
    id INT64,
    data STRING
) PARTITION BY _PARTITIONDATE;

-- Date/timestamp column
CREATE TABLE sales (
    sale_id INT64,
    sale_date DATE,
    amount FLOAT64
) PARTITION BY sale_date;

-- Integer range partitioning
CREATE TABLE user_scores (
    user_id INT64,
    score INT64
) PARTITION BY RANGE_BUCKET(user_id, GENERATE_ARRAY(1, 100000, 10000));

-- Date partitioning with pruning (minimizes scanned data)
SELECT * FROM sales
WHERE sale_date BETWEEN '2024-01-01' AND '2024-01-31';
```

**Best practices**:
- Partition by date for time-series data
- Use integer range for high-volume ID-based tables
- Avoid more than 10,000 partitions (limits)
- Partition large tables (>10 GB) for cost savings and performance

---

### Q14: When would you cluster vs partition? Can you use both?

**Answer**:

**Use clustering when**:
- High-cardinality columns like `customer_id`, `product_id`
- Columns used in filter/where clauses
- Sorting matters for performance
- Table is already partitioned

**Use partitioning when**:
- Date/time-based queries are common
- Want to purge old data efficiently
- Data is large (> 10 GB)

**Using both**:
```sql
CREATE TABLE sales (
    sale_id INT64,
    sale_date DATE,
    customer_id INT64,
    product_id INT64,
    amount FLOAT64
)
PARTITION BY sale_date       -- Partition by date
CLUSTER BY customer_id;      -- Cluster within each partition
```

**Benefits**: Queries filtering by date AND customer_id scan minimal bytes.

---

## Query Optimization

### Q15: List and explain 10 BigQuery query optimization techniques.

1. **Select only needed columns**: `SELECT *` is expensive. Always specify columns.
2. **Filter early**: Use WHERE clauses on partitioned/clustered columns.
3. **Use approximate functions**: `APPROX_COUNT_DISTINCT`, `APPROX_QUANTILES` when precision isn't critical.
4. **Avoid self-joins**: Use window functions (LAG, LEAD, ROW_NUMBER) instead.
5. **Use materialized views**: For repeated aggregations.
6. **Denormalize with nested repeated fields**: Use `STRUCT` and `ARRAY<STRUCT>` to avoid joins.
7. **Break up complex queries**: Use CTEs (WITH clauses) for readability and caching.
8. **Use ORDER BY sparingly**: Only on partitioned/clustered columns if possible.
9. **Avoid DISTINCT on large datasets**: Use GROUP BY if possible (more efficient aggregation).
10. **Use BI Engine for sub-second dashboard queries**: Accelerates repeated BI queries.

---

### Q16: What are BigQuery slot estimators and how do you size reservations?

**Answer**: Slot estimators help determine how many slots a query needs.

**Manual estimation**:
```
Estimated slots = peak_concurrent_stages × parallel_units
```

**Using INFORMATION_SCHEMA**:
```sql
-- View job timeline to understand slot usage
SELECT 
    job_id,
    start_time,
    end_time,
    TIMESTAMP_DIFF(end_time, start_time, SECOND) AS duration_seconds,
    total_slot_ms,
    total_slot_ms / NULLIF(TIMESTAMP_DIFF(end_time, start_time, MILLISECOND), 0) AS avg_slots
FROM `region-us.INFORMATION_SCHEMA.JOBS_TIMELINE`
WHERE job_id = 'your-job-id';
```

**Reservation sizing approach**:
1. Identify critical workloads (dashboard queries, nightly transforms)
2. Run representative queries and collect slot usage
3. Add headroom (20–30%) for variance
4. Monitor using `INFORMATION_SCHEMA.JOBS` and adjust

---

## Data Modeling

### Q17: Explain normalization forms relevant to data warehousing.

| Form | Rule | Warehouse Relevance |
|------|------|-------------------|
| 1NF | Each cell has a single value | Always applied |
| 2NF | All non-key cols depend on whole PK | Usually relaxed (denormalization) |
| 3NF | No transitive dependencies | Relaxed in star schema |
| BCNF | Every determinant is a candidate key | Rarely enforced |

**In data warehousing**: We intentionally denormalize for performance (star schema) — this violates 3NF but is correct for analytical workloads.

---

### Q18: What is a conformed dimension? Why is it important?

**Answer**: A conformed dimension is a dimension table that has the same meaning across multiple fact tables. Example: `dim_date`, `dim_customer`, `dim_product`.

**Importance**:
- **Consistent reporting**: Same customer definition across sales, support, marketing
- **Drill-across**: Query across fact tables using the same dimension keys
- **Single source of truth**: One master definition per business entity

**Implementation**:
- Use a master data management (MDM) process to maintain conformed dimensions
- Assign surrogate keys that match across source systems
- Use the same grain (e.g., `customer_id` means the same thing in all fact tables)

---

### Q19: What is a bridge table and when do you need one?

**Answer**: A bridge table resolves many-to-many relationships between a fact table and a dimension table.

**Example**: A transaction that involves multiple products:
```
Fact: transaction (transaction_id, amount)
Bridge: transaction_product (transaction_id, product_id, quantity)
Dim: product (product_id, name, category)
```

**When to use**:
- Multiple products per transaction
- Multiple diagnoses per patient
- Multiple categories per content item
- Multiple owners per account

---

## Data Quality

### Q20: Design a data quality framework for a data pipeline.

**Answer**:

**Framework components**:

1. **Expectations Layer**: Define what "good" looks like
   ```yaml
   datasets:
     sales_gold:
       expectations:
         - column: amount
           not_null: true
           min: 0
           max: 1000000
         - column: sale_date
           not_null: true
           type: date
         - column: customer_id
           uniqueness: 0.99  # 99% unique expected
   ```

2. **Validation Layer**: Run checks at each pipeline stage
   - **Row-level**: Null checks, type checks, regex patterns
   - **Aggregate**: Row count, sum, mean within expected range
   - **Cross-source**: Same count between source and target

3. **Alerting Layer**: Severity-based notifications
   - **Critical**: Row count drops > 50% → PagerDuty
   - **Warning**: Null rate > 5% → Slack
   - **Info**: Schema drift detected → Log

4. **Remediation Layer**: Automatic or manual
   - **Auto-fix**: Retry, fallback to default value
   - **Quarantine**: Send bad records to DLT
   - **Block**: Prevent downstream consumption

**GCP tools**:
- **Cloud DQ** (BigQuery data quality): SQL-based dq rules
- **dbt tests**: Built-in `not_null`, `unique`, `accepted_values`
- **Great Expectations**: Python-based expectations framework
- **Dataflow DQ**: Validate within streaming pipeline

---

### Q21: How do you detect and handle data drift?

**Answer**: Data drift = statistical changes in data distribution over time.

**Detection methods**:
- **Distribution comparison**: Compare new data vs baseline using KS-test, chi-squared
- **Schema drift**: New columns, removed columns, type changes
- **Null rate drift**: Null percentage changes significantly
- **Range drift**: Min/max values change beyond expected bounds
- **Cardinality drift**: Unique value count changes

**Example — null rate monitoring**:
```sql
-- Run daily, alert if null rate changes by > 10%
SELECT
    COUNTIF(email IS NULL) / COUNT(*) AS null_rate,
    CURRENT_DATE() AS check_date
FROM customer_raw;
```

**Handling drift**:
- **Schema evolution**: Auto-detect new columns (with review)
- **Statistical drift**: Re-train models or adjust thresholds
- **Data quality**: Flag records in quarantine, notify data owners

---

## Data Governance

### Q22: What is a data catalog? How does Dataplex work?

**Answer**: A data catalog is a metadata management tool that indexes datasets, tables, columns, and their lineage.

**Dataplex** is GCP's data fabric for governance. It provides:
- **Technical metadata**: Schema, type, partition info
- **Business metadata**: Descriptions, tags, classifications
- **Data lineage**: Column-level provenance
- **Data discovery**: Search across all datasets
- **Policy management**: IAM + fine-grained access at scale

**Key components**:
- **Data Catalog**: Central metadata store
- **Dataplex Lake**: Logical grouping of data across Cloud Storage + BigQuery
- **Dataplex Zones**: Raw, curated, and managed zones
- **Data Quality**: Built-in quality checks
- **Data Lineage**: Automatic via Data Catalog

---

### Q23: Explain column-level lineage and how to implement it.

**Answer**: Column-level lineage tracks how data flows from source → transform → target at the column level.

**Example**:
```
source.customer.first_name + source.customer.last_name
    → transform.full_name()
    → target.customer.name
```

**Implementation on GCP**:
- **Automatic**: Dataplex captures lineage for BigQuery queries automatically
- **Manual**: Use OpenLineage or Marquez for custom pipelines
- **Dataflow**: Tag PCollection transforms with provenance metadata

**Benefits**:
- Impact analysis: "Which reports use column X?"
- Root cause: "Where did this bad data come from?"
- Compliance: GDPR right-to-explanation

---

### Q24: What is a business glossary? How does it differ from a data catalog?

| Aspect | Business Glossary | Data Catalog |
|--------|-------------------|--------------|
| Audience | Business users | Technical users |
| Content | Business terms, definitions, KPIs | Technical metadata, schemas, lineage |
| Language | Business language | Technical language |
| Example | "Customer Lifetime Value = sum of all purchases" | `sales.amount` type `FLOAT64` |

**Relationship**: The business glossary maps business terms to technical assets in the catalog. A good glossary bridges business and technical teams.

---

## File Formats

### Q25: Compare Parquet, Avro, ORC, and Arrow.

| Format | Use Case | Compression | Schema | Splittable | Read Pattern |
|--------|----------|-------------|--------|------------|--------------|
| **Parquet** | Analytics (columnar) | Excellent (columnar) | Embedded | Yes | Column projection |
| **Avro** | Serialization / streaming | Good (row-based) | Embedded + external | Yes | Full record |
| **ORC** | Hive/Spark workloads | Excellent (hybrid) | Embedded | Yes | Column projection |
| **Arrow** | In-memory analytics | N/A (no storage) | Embedded (IPC) | N/A | Zero-copy reads |

**When to use what**:
- **Parquet**: Default for analytics (BigQuery, Spark, Hive)
- **Avro**: When you need row-level access, ETL pipelines, Kafka messages
- **ORC**: When working with Hive/Tez or existing HDP infrastructure
- **Arrow**: In-memory computation, Python/Pandas interoperability

---

### Q26: What compression codecs work best with Parquet?

| Codec | Ratio | Speed | Splittable | Best For |
|-------|-------|-------|------------|----------|
| Snappy | ~2:1 | Fastest | Yes | General purpose |
| Gzip | ~4:1 | Medium | Yes | Archival, less frequent access |
| LZ4 | ~1.5:1 | Fastest (decode) | Yes | Real-time, low latency |
| Zstd | ~3:1 | Fast | Yes | High compression + decent speed |
| BZIP2 | ~5:1 | Slow | Yes | Maximum compression |

**Recommendation**: Use Snappy for most analytics (good balance), Zstd for storage savings with good performance.

---

## Schema Evolution

### Q27: How do you handle schema evolution in a production data pipeline?

**Answer**: Schema evolution is inevitable. Design for it from day one.

**Strategies**:

1. **Schema registry** (Confluent or Apicurio):
   - Store schema definitions (Avro, Protobuf)
   - Track schema versions
   - Enforce compatibility rules (BACKWARD, FORWARD, FULL, NONE)

2. **Compatibility rules**:

| Rule | Description | Example |
|------|-------------|---------|
| BACKWARD | New schema can read old data (only adds optional fields) | Adding nullable column |
| FORWARD | Old schema can read new data (only removes fields) | Deleting a column |
| FULL | Both directions | Adding + removing optional fields |
| NONE | No guarantees | Use with caution |

3. **Implementation on GCP**:
   - **BigQuery**: Supports nullable column addition, relaxing modes
   - **Pub/Sub + Schema Registry**: Enforce schema on publish/subscribe
   - **Dataflow**: Use `SchemaRegistryDoFn` to validate + handle schema drift

4. **Handling schema drift in Dataflow**:
```python
class SchemaAwareDoFn(beam.DoFn):
    def process(self, element, schema_registry=beam.DoFn.Params):
        current_schema = schema_registry.get_latest()
        if current_schema.compatible(element):
            yield element
        else:
            # Log, send to DLQ, or transform
            logging.warning(f"Schema drift detected: {element}")
            yield beam.pvalue.TaggedOutput('schema_drift', element)
```

---

## Batch vs Streaming

### Q28: Compare batch and streaming processing. When do you use each?

| Aspect | Batch | Streaming |
|--------|-------|-----------|
| Latency | Minutes to hours | Milliseconds to minutes |
| Processing model | Fixed intervals | Event-driven |
| Data completeness | Full dataset available | Streams never end |
| Complexity | Lower | Higher |
| Error handling | Easier (reprocess failed batch) | Harder (state management) |
| Cost | Lower per GB | Higher (always-on resources) |
| Tools | Dataflow batch, Dataproc, BQ | Dataflow streaming, Pub/Sub |

**When to use batch**:
- Periodic reporting (weekly summaries)
- Data backfills
- Machine learning training
- Non-time-sensitive analytics

**When to use streaming**:
- Real-time dashboards
- Fraud detection
- IoT telemetry
- Alerting / monitoring

**Hybrid approach**:
```python
# Lambda architecture: batch + streaming merged at query time
class MergeBatchStream(beam.PTransform):
    def expand(self, pcoll):
        batch = pcoll['batch'] | 'BatchTransform' >> beam.ParDo(...)
        stream = pcoll['stream'] | 'StreamTransform' >> beam.ParDo(...)
        return (batch, stream) | 'Merge' >> beam.Flatten()
```

---

### Q29: What is micro-batching? When would you use it over pure streaming?

**Answer**: Micro-batching collects "small batches" of streaming data and processes them at short intervals (seconds).

**Examples**:
- **Spark Streaming**: Default model — processes in 1–10 second batches
- **Flink**: Pure streaming, but can be tuned for micro-batch behavior

**When to use micro-batching**:
- Processing model is simpler (like batch)
- Exactly-once semantics are hard with pure streaming
- You need stateful processing but latency tolerance exists

**When to use pure streaming**:
- Sub-second latency required
- Event-time processing matters (watermarks, late data)
- Stateful operations across time

---

### Q30: Explain the Lambda and Kappa architectures.

**Architecture**:

| Aspect | Lambda | Kappa |
|--------|--------|-------|
| Components | Batch layer + Speed layer + Serving layer | Single streaming pipeline |
| Complexity | Higher (two code paths) | Lower (one code path) |
| Code maintenance | Maintain batch + streaming code | Single streaming codebase |
| Reprocessing | Full batch recomputation | Replay from stream offset |
| Example | Hadoop batch + Storm streaming | Kafka + Kafka Streams / KSQL |

**Lambda (GCP)**:
```
Batch: Pub/Sub → Dataflow batch → BigQuery
Stream: Pub/Sub → Dataflow streaming → BigQuery
                ↓
          Merge via same BigQuery table
```

**Kappa (GCP)**:
```
Pub/Sub → Dataflow streaming (handles both real-time + catch-up) → BigQuery
```

**Recommendation**: Start with Lambda (simpler for most teams). Move to Kappa when streaming maturity is high.

---

## Advanced Topics

### Q31: What is idempotency in data pipelines? How do you achieve it?

**Answer**: Idempotency means running a pipeline multiple times produces the same result.

**Techniques**:
- **Use MERGE instead of INSERT**: Update existing rows, insert new
- **Deduplication**: Use `ROW_NUMBER() OVER (PARTITION BY natural_key ORDER BY updated_at DESC)`
- **Job ID tracking**: Store processed job IDs, skip duplicates
- **Write-idempotent files**: Same data → same output path (hash-based)
- **BigQuery script**: Use `MERGE` or `CREATE OR REPLACE TABLE`

**Example**:
```sql
-- Idempotent daily load
MERGE sales_curated t
USING (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY transaction_id ORDER BY updated_at DESC) AS rn
    FROM sales_raw WHERE DATE(load_time) = CURRENT_DATE()
) s
ON t.transaction_id = s.transaction_id AND s.rn = 1
WHEN MATCHED THEN UPDATE SET ...  -- If values changed
WHEN NOT MATCHED THEN INSERT ...  -- New records only
```

---

### Q32: How do you implement CDC (Change Data Capture) on GCP?

**Answer**: CDC captures inserts, updates, and deletes from source systems.

**Methods**:

1. **Datastream** (GCP managed CDC):
   - Source: MySQL, PostgreSQL, Oracle, AlloyDB
   - Dest: BigQuery, Cloud Storage, Cloud SQL
   - Uses: Log-based CDC (binlog, WAL)
   - Handles: Backfill + continuous streaming

2. **Debezium + Kafka**:
   - Source: MySQL, PostgreSQL, MongoDB
   - Dest: Pub/Sub (via Kafka connector)
   - Custom: Higher effort but more control

3. **Application-level CDC**:
   - Source writes change events to Pub/Sub
   - Dataflow transforms and writes to BQ
   - Simpler but requires app changes

**Datastream architecture**:
```
Source DB → Datastream → Cloud Storage (Avro)
                            ↓
                     Dataflow → BigQuery
```

---

### Q33: What is a data contract? Why is it important?

**Answer**: A data contract is a formal agreement between data producers and consumers defining:
- Schema and data types
- Freshness/SLA
- Quality metrics (null rate, uniqueness)
- Semantic meaning

**Example contract (YAML)**:
```yaml
dataset: sales
version: 1.1
owner: team-payments
sla:
  freshness: 15_minutes  # Data arrives at most 15 min behind real-time
fields:
  - name: transaction_id
    type: string
    required: true
    uniqueness: 1.0
  - name: amount
    type: float64
    required: true
    range: [0, 1000000]
  - name: currency
    type: string
    required: true
    values: ["USD", "EUR", "GBP"]
```

**Benefits**:
- Clear expectations between teams
- Automated validation at pipeline boundaries
- Early detection of breaking changes
- Documentation for discoverability

---

### Q34: Explain DBT and how it fits in a GCP data stack.

**Answer**: dbt (data build tool) enables SQL-first data transformations following software engineering practices.

**GCP + dbt integration**:

```
Cloud Storage (raw) → BigQuery (raw dataset)
                        ↓
                    dbt models (Silver/Gold)
                        ↓
                    BigQuery (curated/mart)
                        ↓
                    Looker / Tableau
```

**Key dbt features**:
- **Modeling**: SQL templates with Jinja, ref, source
- **Testing**: `not_null`, `unique`, `relationships`, custom tests
- **Documentation**: Auto-generate docs from schema YAML
- **Incremental models**: `is_incremental()` for efficient loads
- **Snapshots**: SCD Type 2 implementation
- **Seeds**: Reference CSV files as tables

**Example model** (`models/gold/daily_sales.sql`):
```sql
{{ config(materialized='table', partition_by='sale_date') }}

SELECT
    DATE(transaction_time) AS sale_date,
    product_id,
    SUM(amount) AS total_sales,
    COUNT(*) AS transaction_count
FROM {{ ref('silver_transactions') }}
WHERE transaction_time >= '2024-01-01'
GROUP BY 1, 2
```

---

### Q35: How do you handle time zones in a data pipeline?

**Answer**: Time zone handling is a common source of bugs.

**Best practices**:
1. **Store in UTC**: Always store timestamps in UTC
2. **Convert at presentation**: Time zone conversion is a presentation concern
3. **Use TIMESTAMP type**: BigQuery TIMESTAMP is always UTC; DATETIME is timezone-naive
4. **Document the time zone**: If you must store local time, store time zone offset too
5. **Be explicit in SQL**:
```sql
-- Convert to user's timezone
SELECT
    DATETIME(transaction_time, 'America/New_York') AS ny_time,
    DATETIME(transaction_time, 'Asia/Tokyo') AS tokyo_time
FROM transactions;

-- Daylight saving safe conversion
SELECT TIMESTAMP(DATETIME(2024, 3, 10, 2, 30, 0), 'America/New_York');
-- Returns 2024-03-10 07:30:00 UTC (DST skipped 2am to 3am)
```

---

### Q36: Explain row-level security in BigQuery.

**Answer**: BigQuery row-level security restricts which rows a user can access within a table.

**Implementation**:
```sql
-- Create filter using a table function
CREATE ROW ACCESS POLICY nyc_only
ON sales_data
GRANT TO ('user:analyst@example.com')
FILTER USING (region = 'NYC');

-- Multiple policies: user gets UNION of accessible rows
CREATE ROW ACCESS POLICY all_regions
ON sales_data
GRANT TO ('group:admins@example.com')
FILTER USING (TRUE);
```

**Use cases**:
- Multi-tenant data with per-tenant access
- Regional restrictions (EU-only data access)
- Department-level data separation

---

### Q37: What is column-level security in BigQuery?

**Answer**: Column-level security restricts access to sensitive columns using BigQuery taxonomies and policy tags.

**Implementation**:
```sql
-- Create taxonomy and policy tag
-- Via UI: BigQuery → Data Catalog → Policy Tag

-- Apply to column
CREATE TABLE customer (
    customer_id INT64,
    name STRING,
    email STRING OPTIONS (policy_tags = ['sensitive_data']),
    ssn STRING OPTIONS (policy_tags = ['pii_ssn']),
);

-- Users without access to 'sensitive_data' see NULL for email
-- Users without access to 'pii_ssn' see NULL for ssn
```

---

### Q38: How does BigQuery handle schema auto-detection?

**Answer**: BigQuery can auto-detect schema from data sources (Cloud Storage, Cloud SQL).

**Auto-detection behavior**:
- Reads first 100 rows to infer schema
- Supports: Avro, Parquet, ORC, JSON, CSV, Datastore
- For CSV: ALL fields are STRING by default unless explicit schema provided
- For JSON: Nested fields are inferred as RECORD/REPEATED
- For Parquet/Avro: Schema embedded in file

**Limitations**:
- May incorrectly infer types (INTEGER vs FLOAT)
- Requires consistent types across first 100 rows
- Doesn't infer partitioning/clustering
- **Best practice**: Always provide explicit schema for production tables.

---

### Q39: Compare Dataform and dbt.

| Aspect | Dataform | dbt |
|--------|----------|-----|
| Platform | GCP native (acquired) | Multi-platform (BQ, Snowflake, Redshift) |
| Language | SQLX (SQL + JS) | SQL + Jinja |
| Hosting | GCP managed | Cloud/dbt Cloud/self-hosted |
| Git integration | Built-in | Built-in |
| Testing | SQL-based assertions | `not_null`, `unique`, custom |
| Cost | Included with BigQuery | Open source (cloud version paid) |

**When to use Dataform**: All-GCP stack, want managed service, prefer SQLX syntax.

**When to use dbt**: Multi-cloud, want larger community, prefer Jinja, need more testing features.

---

### Q40: How do you implement cost allocation for data pipelines?

**Answer**:

**Approach**:

1. **Label/BigQuery resources**:
   ```sql
   CREATE TABLE sales.daily_agg
   OPTIONS (labels = [('team', 'analytics'), ('cost_center', 'marketing')]);
   ```

2. **Use reservation assignments**:
   - Assign slot reservations per team/department
   - Track slot usage via `INFORMATION_SCHEMA.JOBS`

3. **Cost tracking queries**:
   ```sql
   -- Per-team BigQuery cost
   SELECT
       job_id,
       user_email,
       total_bytes_billed,
       total_bytes_billed * 5 / 1073741824000 AS estimated_cost_usd
   FROM `region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT`
   WHERE DATE(creation_time) = CURRENT_DATE();
   ```

4. **Budget alerts**:
   - Set budgets per project/team
   - Configure Pub/Sub notifications for threshold alerts

---

### Q41: Explain data skew and how to handle it in Dataflow/Spark.

**Answer**: Data skew occurs when some keys have significantly more data than others, causing uneven processing.

**Hot keys in Dataflow**:
```java
// Detect skewed keys via metrics
PCollection<KV<String, Integer>> skewed = input.apply(
    ParDo.of(new DoFn<...>() {
        @ProcessElement
        public void process(ProcessContext c) {
            if (c.element().getKey().equals("hotkey")) {
                c.output(c.element());
            }
        }
    }));
```

**Handling strategies**:
1. **Salting**: Add random suffix to hot keys, process separately
   ```python
   # Add salt to hot keys
   def add_salt(element):
       if element.key == 'hot_key':
           salt = random.randint(0, 99)
           return f"{element.key}_{salt}", element.value
       return element.key, element.value
   ```

2. **Side input hot keys**: Route hot keys through a separate transform
3. **Reshuffle**: Force a redistribution step

4. **Spark — salting**:
   ```python
   df.withColumn("salted_key", 
       when(col("key") == "hot", concat(col("key"), lit("_"), 
           (rand() * 100).cast("int")))
       .otherwise(col("key")))
   ```

---

### Q42: What is a fan-out pattern in data pipelines? How do you handle it?

**Answer**: Fan-out occurs when one source stream is consumed by multiple downstream pipelines.

**Challenges**:
- One slow consumer blocks others (push)
- Subscriber crash affects all consumers
- Backpressure from one pipeline

**Solutions**:
1. **Multiple subscriptions (Pub/Sub)**: Each consumer has its own subscription — independent ack/deadline management
2. **Topic per consumer**: Create separate topics for each consumer (more expensive but isolated)
3. **Dataflow side outputs**: One pipeline with multiple outputs
4. **Message routing**: Use filter attributes for routing

**Best practice**: Each consumer gets its own subscription. One consumer failure doesn't affect others.

---

### Q43: How do you handle late-arriving data in a batch pipeline?

**Answer**:

1. **Grace period**: Accept data up to N days late
   ```sql
   INSERT INTO sales_gold
   SELECT * FROM sales_raw
   WHERE DATE(transaction_time) >= DATE_SUB(CURRENT_DATE(), INTERVAL 3 DAY);
   ```

2. **Reprocess affected periods**: When late data arrives, recalculate affected partitions
   ```sql
   MERGE sales_gold t
   USING (
       SELECT sale_date, SUM(amount) AS total
       FROM sales_raw
       WHERE sale_date >= LATE_DATA_DATE
       GROUP BY sale_date
   ) s
   ON t.sale_date = s.sale_date
   WHEN MATCHED THEN UPDATE SET total = s.total;
   ```

3. **Streaming layer**: Handle late data as streaming (Dataflow handles this naturally via allowed lateness)

---

### Q44: What is a data pipeline SLA? How do you measure it?

**Answer**: SLA (Service Level Agreement) defines expected freshness, accuracy, and availability of data.

**Common metrics**:
- **Freshness**: Max age of data (e.g., data ≤ 1 hour old by 95th percentile)
- **Completeness**: % of expected rows delivered (e.g., row_count ± 1% of expected)
- **Availability**: % of time the pipeline is operational
- **Latency**: P50/P95/P99 time from event → table

**Measurement**:
```sql
-- Freshness monitoring
SELECT
    MAX(AGE(event_time)) AS max_seconds_behind
FROM pipeline_monitor;
```

**Alerting**:
- Freshness > threshold → PagerDuty (immediate)
- Row count deviation > 10% → Slack (within 5 min)
- Schema change detected → Email ticket

---

### Q45: What is data lineage and why does it matter?

**Answer**: Data lineage tracks the origin, transformation, and movement of data from source to consumption.

**Why it matters**:
- **Debugging**: "Where did this bad value come from?"
- **Impact analysis**: "Which reports break if I change this table?"
- **Compliance**: GDPR right to explanation, audit trails
- **Cost optimization**: "This expensive query feeds a dashboard no one uses"

**GCP implementation**: Dataplex automatically captures lineage for BigQuery jobs. For custom pipelines, use OpenLineage.

---

### Q46: How do you design a data masking strategy in a data pipeline?

**Answer**:

**Approaches**:

1. **At ingestion (Cloud DLP)**:
   ```python
   # Mask PII at pipeline ingest
   item = {"value": "user@example.com"}
   response = dlp.deidentify_content(
       parent=f"projects/{project}/locations/global",
       item=item,
       deidentify_config={
           "info_type_transformations": {
               "transformations": [{
                   "primitive_transformation": {
                       "replace_with_info_type_config": {}
                   }
               }]
           }
       })
   ```

2. **At query time (BigQuery policy tags)**:
   ```sql
   CREATE TABLE customer (
       email STRING OPTIONS (policy_tags = ['pii']),
       ...  -- Users without pii tag access see NULL
   );
   ```

3. **At application level**: Transform in pipeline code before writing

**Tiers of masking**:
- Tier 1 (internal): Full data visible
- Tier 2 (analyst): Masked last 4 digits
- Tier 3 (external): Completely redacted

---

### Q47: What is a push-down predicate and why does it matter?

**Answer**: Push-down predicate means pushing filter conditions closer to the data source, reducing the amount of data transferred and processed.

**Example**:
```sql
-- Without pushdown: BQ reads all rows, then filters
-- With pushdown: BQ uses partition/cluster info to skip irrelevant data
SELECT * FROM sales WHERE sale_date = '2024-01-01';
```

**BigQuery pushdown**:
- Partition pruning: Reads only matching partitions
- Cluster pruning: Reads only matching blocks within partitions
- File-level pruning: For external tables, skips irrelevant Parquet/ORC files

**In Dataflow**: Filters applied early in the pipeline reduce data volume downstream.

---

### Q48: Compare BigQuery slots with equivalent competing services (Snowflake, Redshift).

| Feature | BigQuery | Snowflake | Redshift |
|---------|----------|-----------|----------|
| Compute model | Slots (abstract) | Warehouses (sizing) | Nodes (fixed) |
| Auto-scaling | Automatic (best effort) | Multi-cluster | Concurrency scaling |
| Storage | Colossus (separate) | Cloud storage (separate) | Local + S3 (RA3) |
| Concurrency | Shared slot pool | Multi-warehouse | WLM queues |
| Pricing | Per TB scanned / per slot | Per warehouse hour | Per node hour |

---

### Q49: What is the role of a data catalog in a data mesh?

**Answer**: In a data mesh architecture, each domain owns and publishes its data products. A data catalog provides:

1. **Discovery**: Find available data products across domains
2. **Governance**: Consistent policies across domains
3. **Lineage**: Understand data origin and transformations
4. **Quality metrics**: Trust via published quality scores
5. **Access control**: Self-service data product access

**GCP implementation**: Dataplex as the central catalog with per-domain Dataplex zones.

---

### Q50: Explain the difference between a data product and a data asset.

| Aspect | Data Asset | Data Product |
|--------|-----------|--------------|
| Purpose | Raw storage | Ready-to-use business value |
| Consumer | Data engineers, scientists | Business users, analysts |
| Quality | Raw (schema validated) | Curated, tested, documented |
| Ownership | Central team | Domain team |
| SLA | Best effort | Guaranteed (freshness, accuracy) |
| Discoverability | Internal docs | Published in catalog with docs |

**Example**: `raw_customer_transactions` (asset) → `customer_360_summary` (product).
