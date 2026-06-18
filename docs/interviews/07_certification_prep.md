# Google Cloud Professional Data Engineer — Certification Prep

> Exam guide, domains, practice questions, study resources.

---

## Exam Overview

| Detail | Info |
|--------|------|
| **Exam code** | Professional Data Engineer |
| **Format** | Multiple choice + multiple select |
| **Duration** | 2 hours (plus 30 min for non-disclosure agreement) |
| **Language** | English, Japanese |
| **Passing score** | ~70% (not officially disclosed, estimated) |
| **Cost** | $200 (plus tax) |
| **Validity** | 2 years |
| **Prerequisites** | None (recommended: 3+ years GCP data engineering experience) |
| **Case studies** | 2 case studies with 5-10 questions each |

---

## Exam Domains and Weight

| Domain | Weight | What It Covers |
|--------|--------|----------------|
| 1. Designing data processing systems | ~30% | Architecture, data modeling, pipeline design, migration |
| 2. Building and operationalizing data processing systems | ~25% | Implementing pipelines, orchestrating, testing, monitoring |
| 3. Operationalizing machine learning models | ~20% | ML pipeline, feature engineering, model deployment, monitoring |
| 4. Ensuring solution quality | ~15% | Reliability, performance, cost optimization, security |
| 5. Analyzing and modeling business processes (Case study) | ~10% | 2 case studies |

---

## Detailed Domain Breakdown

### Domain 1: Designing Data Processing Systems (~30%)

**Key topics**:
- Data ingestion design (batch vs streaming, Pub/Sub, Dataflow, Cloud Storage)
- Data processing architecture (Dataflow, Dataproc, BigQuery, Cloud Composer)
- Data modeling (star schema, data vault, time-series, hierarchy)
- Schema design (partitioning, clustering, nested repeated fields)
- Data migration planning (Cassandra to Bigtable, Hive/Snowflake to BigQuery)
- Data governance (Dataplex, Data Catalog, lineage)

**Sample questions**:
1. Design data pipeline for IoT sensor data
2. Choose between Pub/Sub and Pub/Sub Lite for high-volume telemetry
3. Design disaster recovery for BigQuery datasets
4. Select data model for financial analytics (star vs data vault)

### Domain 2: Building and Operationalizing Data Processing Systems (~25%)

**Key topics**:
- Pipeline implementation (Dataflow transforms, Beam model, Dataproc Spark)
- Orchestration (Cloud Composer DAGs, Dataform, dbt)
- Monitoring and logging (Cloud Monitoring, Logging, dashboards)
- Error handling and retry strategies
- Data quality validation
- Testing pipelines (unit, integration, end-to-end)

**Sample questions**:
1. Implement SCD Type 2 in BigQuery
2. Configure Dataflow windows + triggers for late-arriving data
3. Set up Cloud Composer DAG with retry + alerting
4. Debug a slow Dataflow pipeline

### Domain 3: Operationalizing Machine Learning Models (~20%)

**Key topics**:
- Feature engineering and feature stores (Vertex AI Feature Store, Feast)
- Training (Vertex AI Training, BigQuery ML, hyperparameter tuning)
- Model evaluation and experimentation
- Model deployment (Vertex AI Endpoints, batch prediction)
- Model monitoring (drift detection, explainability)
- MLOps (Vertex AI Pipelines, CI/CD for ML)

**Sample questions**:
1. Choose between BigQuery ML and Vertex AI for a use case
2. Design a feature store architecture
3. Set up model monitoring for data drift
4. Design A/B testing for ML models

### Domain 4: Ensuring Solution Quality (~15%)

**Key topics**:
- Performance optimization (BigQuery slots, cluster/partition, caching)
- Cost optimization (reservations, lifecycle policies, data tiering)
- Security (IAM, CMEK, VPC-SC, private networking)
- Reliability and disaster recovery
- Compliance (GDPR, HIPAA, data residency)

**Sample questions**:
1. Optimize BigQuery costs for a dashboard workload
2. Design VPC-SC perimeter for sensitive data
3. Implement CMEK for BigQuery and Cloud Storage
4. Design multi-region recovery strategy

---

## 50 Practice Questions

### Domain 1: Designing Data Processing Systems (Q1–Q15)

**Q1**: Your company ingests 5 TB of log data daily. The data arrives continuously throughout the day. Users need to query data within 5 minutes of receipt. What architecture do you recommend?
- A) Cloud Storage → Dataproc → BigQuery (batch hourly)
- B) Pub/Sub → Dataflow → BigQuery (streaming)
- C) Cloud Storage → Cloud Functions → Cloud SQL
- D) Kafka on GKE → Spark Streaming → Cloud Bigtable

**Answer**: **B**. Pub/Sub ingests continuously, Dataflow streams to BigQuery with low latency. Option A has hourly delay. Option C can't handle 5 TB. Option D adds ops overhead without benefit.

---

**Q2**: You are designing a data lake on GCP. Which storage classes would you use for data that is accessed frequently for the first 30 days and rarely afterwards, with a compliance requirement to retain for 7 years?
- A) Standard for 30 days → Archive for 7 years
- B) Nearline for 30 days → Coldline for 7 years
- C) Standard for 90 days → Archive for 7 years
- D) Autoclass (manages transitions automatically)

**Answer**: **D**. Autoclass automatically tiers data based on access patterns. Option A has a 30-day minimum for Archive. Option B: Nearline has 30-day min, Coldline 90-day min — neither matches the exact timeline.

---

**Q3**: You need to migrate 50 TB from an on-premise Hadoop cluster to Cloud Storage. Network bandwidth is 100 Mbps. What is the fastest approach?
- A) Transfer Appliance
- B) gsutil cp -m
- C) Cloud Storage Transfer Service
- D) Dataproc cluster copy

**Answer**: **A**. 50 TB at 100 Mbps = ~46 days. Transfer Appliance (physical shipping) would take ~1 week. Options B-D are all network-dependent.

---

**Q4**: You need to design a data model for a retail company that sells both B2B and B2C. Analytics queries join across sales, inventory, and customer data. Which modeling approach is most appropriate?
- A) Single fact table with all dimensions
- B) Star schema with conformed dimensions
- C) Fully normalized (3NF) schema
- D) Data Vault with multiple satellites

**Answer**: **B**. Star schema with conformed dimensions balances query performance and maintainability. Customers and products should be conformed across sales and inventory fact tables.

---

**Q5**: You are designing a streaming pipeline for IoT sensor data from 10M devices. Each device sends a reading every minute. You need < 2 seconds end-to-end latency for anomaly detection. Which services should you use?
- A) Cloud IoT Core → Pub/Sub → Dataflow → BigQuery
- B) Cloud IoT Core → Pub/Sub Lite → Dataflow → Cloud Bigtable
- C) Compute Engine (MQTT broker) → Kafka → Dataflow → BigQuery
- D) Cloud IoT Core → Cloud Functions → Firestore

**Answer**: **B**. Pub/Sub Lite is 1/10th cost of Pub/Sub for high-volume telemetry. Cloud Bigtable provides low-latency storage for real-time lookups. Option A is more expensive. Option C requires Kafka management. Option D can't scale to 10M devices.

---

**Q6**: Your financial services company needs to process transactions with exactly-once semantics. The processing involves stateful operations across 1-hour windows. What Dataflow feature do you need to enable?
- A) Streaming Engine
- B) Runner v2
- C) Dataflow Prime
- D) FlexRS

**Answer**: **A**. Streaming Engine moves state off workers, enabling exactly-once stateful processing with faster checkpoints. Runner v2 is the default engine. Dataflow Prime is for automation. FlexRS is for batch cost savings.

---

**Q7**: A healthcare company needs to join streaming patient vitals with a reference table of medication dosages that updates daily. How should you implement this in Dataflow?
- A) `CoGroupByKey` on both streams
- B) Side input with periodic refresh
- C) `GroupByKey` on patient_id
- D) External lookup via Cloud Run

**Answer**: **B**. Side input with periodic refresh (daily) is simplest and most efficient. The reference table is small and changes slowly. Option A would require making the reference a stream unnecessarily.

---

**Q8**: You need to share a BigQuery dataset with an external partner. The partner should only see data from their region. What approach do you take?
- A) Create a separate dataset per region and share each.
- B) Use authorized views with a WHERE clause filtering the region.
- C) Use row-level security on the dataset.
- D) Export data to Cloud Storage and share the bucket.

**Answer**: **B**. Authorized views allow you to share a filtered subset of data. Row-level security (option C) works for users within the project but not external sharing.

---

**Q9**: You are designing a customer 360 platform that combines data from Salesforce, Shopify, and Zendesk. The schemas change frequently. Which data model is most appropriate?
- A) Star schema (stable, predictable)
- B) Data Vault (flexible, append-only)
- C) Flat table (simple, no joins)
- D) Slowly changing dimension type 6

**Answer**: **B**. Data Vault is designed for frequently changing source schemas. Its append-only model handles schema drift naturally. Star schema would require frequent redesign when schemas change.

---

**Q10**: Your team uses dbt for transformations. You need to implement incremental loads that only process new/changed data. Which dbt configuration should you use?
- A) `materialized='table'`
- B) `materialized='incremental'`
- C) `materialized='view'`
- D) `materialized='ephemeral'`

**Answer**: **B**. Incremental materializations only process new/changed records since the last run. Use `is_incremental()` block for the filter condition.

---

**Q11**: A media company needs to process 100 TB of JSON logs daily. The logs contain nested fields. What is the most efficient way to load into BigQuery?
- A) Load as CSV with schema auto-detection
- B) Load as JSON with explicit schema (nested RECORD types)
- C) Load as CSV and then parse with SQL
- D) Load as Avro with nested schema

**Answer**: **B**. BigQuery natively supports nested/repeated fields in JSON. Loading with explicit schema avoids auto-detection errors. Avro (option D) also works but requires a schema conversion step.

---

**Q12**: You are migrating from an on-premise data warehouse to BigQuery. Which tool should you use for the schema and data migration?
- A) gsutil
- B) BigQuery Data Transfer Service
- C) Datastream
- D) Migrate for Anthos

**Answer**: **B**. BigQuery Data Transfer Service supports scheduled migrations from Teradata, AWS Redshift, and other sources. Datastream is for CDC, not bulk migration.

---

**Q13**: You need to design a disaster recovery strategy for BigQuery with RPO of 1 hour and RTO of 4 hours. What do you recommend?
- A) BigQuery cross-region dataset copy (scheduled hourly)
- B) BigQuery snapshots (taken daily)
- C) Export to Cloud Storage (nightly)
- D) Multi-region BigQuery dataset

**Answer**: **A**. Cross-region dataset copy can be scheduled hourly (meets RPO). Restoring from the copy meets RTO if the secondary region is pre-warmed. Multi-region (option D) is for data residency flexibility, not DR.

---

**Q14**: You need to process streaming data that occasionally has spikes of 10x normal volume. Cost is a concern. Which Pub/Sub option should you choose?
- A) Standard Pub/Sub (auto-scales)
- B) Pub/Sub Lite (fixed capacity, provision for peak)
- C) Pub/Sub with flow control
- D) Kafka on GKE

**Answer**: **A**. Standard Pub/Sub auto-scales to handle spikes without pre-provisioning. Pub/Sub Lite requires provisioning for peak, which would waste cost during normal volume.

---

**Q15**: Your team needs to process CSV files that arrive in Cloud Storage with inconsistent schemas. Some files have extra columns. How should you handle this in Dataflow?
- A) Configure a flexible schema that ignores extra columns
- B) Use a schema-on-read approach with error routing
- C) Reject all files that don't match the schema exactly
- D) Pre-process with Cloud Functions to normalize

**Answer**: **B**. Schema-on-read with error routing allows you to process files that match the schema and route non-matching files to a dead letter bucket for review. Option A could silently drop important data. Option C is too restrictive.

---

### Domain 2: Building and Operationalizing (Q16–Q30)

**Q16**: You encounter a Dataflow job that is falling behind (increasing system lag). The job has autoscaling enabled. What is the most likely cause?
- A) Max workers is set too low
- B) Max workers is set too high
- C) Disk size is too small
- D) The pipeline uses side inputs

**Answer**: **A**. When system lag increases, autoscaling may be hitting its max worker limit. Increase `maxNumWorkers`. Disk size (C) is less likely. Side inputs (D) shouldn't cause increasing lag.

---

**Q17**: Your Cloud Composer DAG is failing intermittently. Tasks fail with "pod eviction" errors. What is the cause?
- A) GKE cluster is out of memory
- B) DAG file has syntax errors
- C) BigQuery quota exceeded
- D) Airflow scheduler is overloaded

**Answer**: **A**. "Pod eviction" means the GKE cluster ran out of memory and evicted pods. Increase the cluster's node pool size or reduce the number of concurrent tasks.

---

**Q18**: You need to set up a Dataflow pipeline that sends alerts when a metric exceeds a threshold. Which pattern should you use?
- A) Dataflow → Pub/Sub (alerts topic) → Cloud Functions → Slack
- B) Dataflow → BigQuery → Cloud Monitoring alerting policy
- C) Dataflow → Cloud Monitoring custom metric → Alert
- D) All of the above

**Answer**: **D**. All approaches work. Use (A) for fine-grained alerts (specific values). Use (B) for SQL-based alerts. Use (C) for integration with existing Cloud Monitoring policies.

---

**Q19**: You need to implement SCD Type 2 for a customer dimension with 10M records. Daily changes affect ~50K records. What approach is most efficient?
- A) Full table reload (TRUNCATE + INSERT)
- B) MERGE statement with row versioning
- C) INSERT-only with query-time dedup
- D) Streaming Dataflow with upserts

**Answer**: **B**. MERGE is efficient for 50K changes in a 10M table. Full reload (A) is wasteful. INSERT-only (C) makes queries complex. Streaming (D) is overkill for daily batch.

---

**Q20**: Your Dataflow streaming job has high data freshness. The pipeline processes user clickstream events. What should you check first?
- A) The number of workers
- B) Whether Streaming Engine is enabled
- C) The Pub/Sub subscription backlog
- D) The allowed lateness configuration

**Answer**: **C**. High data freshness usually means a Pub/Sub subscription backlog. Check the backlog size first, then investigate why subscribers aren't keeping up.

---

**Q21**: You need to orchestrate a pipeline that involves: (1) Cloud Functions trigger, (2) Dataflow job, (3) BigQuery transform, (4) Email notification on failure. What tool should you use?
- A) Cloud Composer
- B) Cloud Workflows
- C) Eventarc
- D) Cloud Tasks

**Answer**: **B**. Cloud Workflows can orchestrate this sequence with built-in error handling, retries, and conditional logic. Cloud Composer (A) is more powerful but heavier for simple sequential workflows.

---

**Q22**: You need to validate data quality in a streaming pipeline before writing to BigQuery. Records failing validation should be quarantined. How do you implement this in Dataflow?
- A) Use side outputs to split valid and invalid records
- B) Write all records to BQ and use DQ rules
- C) Drop invalid records silently
- D) Stop the pipeline until the issue is resolved

**Answer**: **A**. Side outputs allow the pipeline to continue processing valid records while routing invalid ones to a dead letter queue. Option B still writes bad data. Option C loses information. Option D causes downtime.

---

**Q23**: Your BigQuery query scanning a partitioned table is still scanning all partitions. What's the most likely cause?
- A) The WHERE clause uses a non-partition column
- B) The WHERE clause uses a function on the partition column (e.g., `DATE(partition_col)`)
- C) The table is not clustered
- D) The table has too many partitions

**Answer**: **B**. Using a function on the partition column prevents partition pruning. Use the raw partition column directly: `WHERE partition_col = '2024-01-01'` not `WHERE DATE(partition_col) = '2024-01-01'`.

---

**Q24**: You need to implement a unit test for a Dataflow pipeline that reads from a file and writes to BigQuery. What's the best approach?
- A) Run the pipeline against production
- B) Use DirectRunner with in-memory PCollections
- C) Use DataflowRunner with a test project
- D) Mock the DoFn and test the transform logic

**Answer**: **B**. DirectRunner with in-memory PCollections allows testing the full pipeline logic without external dependencies. This is the standard Beam testing pattern.

---

**Q25**: Your Cloud Composer environment is running out of disk space. What should you do?
- A) Delete old DAG files
- B) Configure log rotation and retention in Airflow config
- C) Increase the disk size of the environment
- D) Delete old Airflow metadata

**Answer**: **C**. Increase the disk size via the environment configuration. Logs accumulate over time. Option B helps prevent future issues but doesn't resolve the current shortage.

---

**Q26**: A Dataflow job fails with `OutOfMemoryError`. The job processes 10 GB of data per worker. What should you adjust?
- A) Increase `workerMachineType` to a higher memory machine
- B) Increase `maxNumWorkers`
- C) Enable Streaming Engine
- D) All of the above

**Answer**: **D**. Increase memory per worker (A) or add more workers (B). Streaming Engine (C) moves state off workers, reducing memory pressure. Apply all, but start with (A).

---

**Q27**: You need to backfill 6 months of data through an existing streaming pipeline. What approach minimizes risk?
- A) Run the streaming pipeline with a large batch of historical data
- B) Run a separate batch Dataflow job with the same transforms
- C) Manually insert data into BigQuery
- D) Increase the streaming pipeline's capacity

**Answer**: **B**. Use Dataflow batch with the same transform code. The Beam unified model means the same code runs in batch or streaming. This avoids interfering with the streaming pipeline.

---

**Q28**: You need to implement a retry strategy for a Cloud Composer task that calls an external API with rate limiting. What strategy do you use?
- A) Linear retry every 60 seconds
- B) Exponential backoff starting at 10 seconds, max 300 seconds
- C) No retry — fail immediately
- D) Retry with fixed 5-second interval

**Answer**: **B**. Exponential backoff respects rate limits while maximizing chance of success. Start short (10s) so fast recovery when rate limit expires, with max cap to avoid infinite waiting.

---

**Q29**: You find that a BigQuery query that was fast last week is now slow. Nothing has changed in the query or the data volume. What is the most likely cause?
- A) The table has too many partitions
- B) Concurrent queries are competing for slots
- C) Data has become skewed
- D) The query cache has expired

**Answer**: **B**. Slot contention from concurrent queries is the most likely cause of a degradation with no underlying data change. Check BigQuery reservation utilization or slot usage.

---

**Q30**: Your streaming Dataflow pipeline needs to emit results immediately when a window closes, and then emit updates as late data arrives. What trigger configuration do you use?
- A) `AfterWatermark.pastEndOfWindow()`
- B) `AfterWatermark.pastEndOfWindow().withLateFirings(AfterPane.elementCountAtLeast(1))`
- C) `Repeatedly.forever(AfterProcessingTime(60))`
- D) `AfterPane.elementCountAtLeast(1000)`

**Answer**: **B**. This fires once when the watermark passes the window end (on-time), and then fires again each time late data arrives. Option A doesn't handle late data. Option C is processing-time based.

---

### Domain 3: ML Models (Q31–Q40)

**Q31**: You need to serve a TensorFlow model for online predictions with < 50ms latency. The model is 500 MB. What service do you use?
- A) Vertex AI Prediction
- B) BigQuery ML
- C) Cloud Functions
- D) Cloud Run

**Answer**: **A**. Vertex AI Prediction serves ML models with autoscaling and low latency. BigQuery ML doesn't do online prediction. Cloud Functions/Cloud Run (C,D) have cold start issues with 500 MB models.

---

**Q32**: You're using BigQuery ML for customer churn prediction. The dataset is imbalanced (2% churn). What technique improves model performance?
- A) Oversample the minority class using SQL
- B) Use CLASS_WEIGHTS parameter
- C) Use a different model type
- D) All of the above

**Answer**: **D**. BQML supports CLASS_WEIGHTS to handle imbalance. You can also oversample in SQL and try different model types. CLASS_WEIGHTS is the most direct approach.

---

**Q33**: Your production model's predictions are becoming less accurate over time. Feature statistics look similar to training data. What type of drift is occurring?
- A) Data drift (features changed)
- B) Concept drift (relationship changed)
- C) Model drift (model weights changed)
- D) Label drift

**Answer**: **B**. If feature distributions haven't changed (no data drift) but accuracy drops, the relationship between features and target has changed (concept drift). Retrain with recent data.

---

**Q34**: You need to create a training dataset from event data while avoiding data leakage (future information leaking into training features). What pattern do you use?
- A) Use all available data up to the training date
- B) For each training row, only use features from BEFORE the event timestamp
- C) Shuffle all data randomly
- D) Use data from the last 30 days

**Answer**: **B**. Point-in-time correctness: for each training example, feature values must be from before the target event. A feature store with point-in-time joins handles this automatically.

---

**Q35**: You deployed a model to Vertex AI Prediction. You want to test a new version with 10% of traffic. What feature should you use?
- A) Canary deployment with traffic split
- B) A/B testing endpoint
- C) Multi-armed bandit
- D) Separate endpoint and route manually

**Answer**: **A**. Vertex AI Endpoints support traffic splitting between model versions. Deploy both versions and set traffic percentage.

---

**Q36**: You need to run hyperparameter tuning for an XGBoost model with 20 parameters. You have a budget of 50 trials. What search algorithm should you use?
- A) Grid search
- B) Random search
- C) Bayesian optimization
- D) Exhaustive search

**Answer**: **C**. Bayesian optimization learns from each trial and focuses on promising regions. Grid search (A) would miss too many combinations with 50 trials across 20 parameters.

---

**Q37**: Your ML pipeline needs feature transformations that are identical between training and serving. What tool ensures this consistency?
- A) Vertex AI Feature Store
- B) TFX Transform
- C) BigQuery ML TRANSFORM clause
- D) All of the above

**Answer**: **D**. All three ensure training-serving consistency. TFX Transform exports the transform graph. BigQuery ML TRANSFORM embeds preprocessing in the model. Feature store provides the same features.

---

**Q38**: You need to evaluate a binary classification model on an imbalanced dataset (95% negative, 5% positive). Which metric is most informative?
- A) Accuracy
- B) Precision-Recall AUC
- C) ROC AUC
- D) Log Loss

**Answer**: **B**. For imbalanced datasets, Precision-Recall AUC is more sensitive to the minority class than ROC AUC. Accuracy (A) would be 95% even if the model predicts all negatives.

---

**Q39**: You are deploying a model that needs to be retrained weekly with new data. The training pipeline needs to be automated. What do you use?
- A) Cloud Composer to schedule Dataflow + Vertex AI Training
- B) Cloud Scheduler to trigger Cloud Functions
- C) Kubernetes CronJob
- D) Manual retraining

**Answer**: **A**. Cloud Composer orchestrates the full pipeline: data extraction from Pub/Stream/Dataflow, training in Vertex AI, evaluation, deployment. This is the MLOps approach.

---

**Q40**: Your team needs to manage feature definitions centrally and serve features for both training and real-time inference. What tool should you implement?
- A) Vertex AI Feature Store
- B) Cloud Storage for feature files
- C) BigQuery for all feature storage
- D) Redis with manual sync

**Answer**: **A**. Feature Store provides centralized feature registry, point-in-time correctness for training, and low-latency serving for inference. Options B-D lack point-in-time joins and versioning.

---

### Domain 4: Ensuring Solution Quality (Q41–Q50)

**Q41**: Your BigQuery costs are significantly higher than expected. Analysis shows 60% of queries use `SELECT *`. What should you do?
- A) Set query cost controls (max_bytes_billed)
- B) Educate team on selecting only needed columns
- C) Create views that select specific columns
- D) All of the above

**Answer**: **D**. All three approaches reduce cost from `SELECT *`. Set controls as a safety net (A), educate for sustainable change (B), and provide views as convenience (C).

---

**Q42**: You need to ensure that all data in Cloud Storage (archive bucket) is encrypted with customer-managed keys. What do you configure?
- A) Default encryption on the bucket (CMEK)
- B) Object-level CSEK on each object
- C) Organization policy requiring CMEK
- D) Cloud KMS key with automatic rotation

**Answer**: **A**. Set default CMEK encryption on the bucket. All objects will be encrypted with the KMS key. Organization policy (C) can enforce this, but the bucket-level setting is what actually applies it.

---

**Q43**: A team needs access to BigQuery data but should not be able to download the data to their local machines. What security configuration do you recommend?
- A) VPC-SC perimeter
- B) IAM conditions restricting IP range
- C) Column-level security
- D) BigQuery authorized views

**Answer**: **A**. VPC-SC prevents data exfiltration — data can be used within GCP but can't be copied outside the perimeter. IAM conditions (B) restrict access but don't prevent download from authorized sessions.

---

**Q44**: You need to optimize a BigQuery table that powers a Looker dashboard. The dashboard queries filter by `date` and `region`. The table has 2 years of data. What should you do?
- A) Partition by date, cluster by region
- B) Cluster by date and region
- C) Partition by region
- D) Create a materialized view

**Answer**: **A**. Partition by date (time-series data, typical dashboard range) and cluster by region (filter column within partitions). This minimizes scanned bytes for dashboard queries.

---

**Q45**: Your Dataflow streaming pipeline processes sensitive financial data. You need to ensure data is encrypted at rest and in transit. What minimum configuration is needed?
- A) Use CMEK for all storage services; enable internal IPs only
- B) Use Google-managed encryption; VPC with private networking
- C) CSEK; VPC-SC; Private Service Connect
- D) Dataflow already encrypts data by default

**Answer**: **A**. Data at rest: CMEK encrypts intermediate data. In transit: Dataflow uses TLS by default; private networking ensures data doesn't leave Google's network. Default encryption exists but CMEK gives customer control.

---

**Q46**: Your company uses BigQuery on-demand pricing and is seeing variable query performance during peak hours. What should you do?
- A) Switch to flat-rate reservations
- B) Increase slot quota
- C) Use BI Engine for dashboards
- D) All of the above

**Answer**: **D**. Flat-rate reservations guarantee capacity (A). BI Engine accelerates dashboard queries (C). Slot quota can be increased with commitments (B). The combination provides consistent performance.

---

**Q47**: You need to implement data retention policies. Transaction data must be retained for 7 years, but only the last 90 days need to be queryable in BigQuery with low latency. What strategy do you use?
- A) Partition by date with partition expiration (90 days); export to Cloud Storage Archive for long-term
- B) Keep all data in BigQuery
- C) Use BigQuery time travel (7 day window) — doesn't meet requirements
- D) Delete data after 90 days

**Answer**: **A**. Partition expiration automatically drops partitions older than 90 days. Export to Cloud Storage Archive for compliance. This balances cost vs query performance.

---

**Q48**: A third-party vendor needs to access your BigQuery dataset. They should only be able to query specific tables, not see other datasets. What access mechanism do you use?
- A) Authorized views in a shared dataset
- B) IAM role at project level
- C) Direct BigQuery dataset sharing with IAM
- D) Analytics Hub

**Answer**: **A**. Authorized views allow sharing a controlled view of specific data without giving access to the underlying tables. Analytics Hub (D) is more for data exchange between organizations.

---

**Q49**: Your monthly GCP bill has a significant cost from Cloud Storage operations (not storage). What should you investigate?
- A) Lifecycle policy running every hour
- B) Many small files causing high operation costs
- C) Object versioning without lifecycle rules
- D) All of the above

**Answer**: **B**. Cloud Storage charges per operation. Many small files (common in data lakes) cause high operation costs for reads/list. Combine small files into larger ones. Lifecycle (A) and versioning (C) also contribute but small files are the most common cause.

---

**Q50**: You need to implement a cost allocation system for BigQuery across 5 teams. Each team has its own project. What do you do?
- A) Use labels on datasets and queries
- B) Use separate projects per team (already done)
- C) Create separate reservations per team
- D) All of the above

**Answer**: **D**. Separate projects (B) provide team-level billing. Labels (A) provide granular cost tracking. Separate reservations (C) provide isolated slot capacity per team. Use all three for complete cost allocation.

---

## Recommended Study Resources

### Official Google Resources
1. **Professional Data Engineer Exam Guide**: Start here — know every bullet point
2. **Google Cloud Skills Boost**: Hands-on labs (Qwiklabs) — 30+ labs for data engineering
3. **Google Cloud Docs**: BigQuery, Dataflow, Pub/Sub, Vertex AI documentation
4. **GCP Blog + Case Studies**: Real-world architectures and best practices

### Books
1. **Google Cloud Certified Professional Data Engineer Study Guide** (Dan Sullivan) — Most comprehensive exam prep book
2. **The Data Warehouse Toolkit** (Ralph Kimball) — Dimensional modeling foundations
3. **Designing Data-Intensive Applications** (Martin Kleppmann) — Distributed systems fundamentals

### Courses
1. **Coursera: Data Engineering on Google Cloud** — Official GCP course series
2. **A Cloud Guru: GCP Professional Data Engineer** — Good for exam prep
3. **Pluralsight: Google Cloud Data Engineering Path** — Hands-on video training

### Practice Exams
1. **Google Cloud Official Practice Exam**: $99 for full-length exam
2. **Tutorials Dojo**: Realistic practice questions
3. **Whizlabs**: Practice tests with explanations
4. **ExamTopics**: Community-sourced questions (check date relevance)

### Additional
1. **Data Engineering Podcast**: Practical architecture patterns
2. **Google Cloud Tech YouTube**: Product deep dives
3. **Medium / Towards Data Science**: Community articles on GCP data engineering

---

## Exam Tips and Common Pitfalls

### Time Management
- **150 minutes total** → ~1.5 minutes per question
- Flag hard questions and return to them
- Don't spend > 3 minutes on any single question
- Case study questions: read the case study first, then answer

### Common Pitfalls

| Pitfall | Why It's Wrong |
|---------|----------------|
| Choosing "Manual" or "Custom" solutions | Google wants managed services — "less ops" is the correct answer |
| Choosing Kafka when Pub/Sub fits | Unless the question specifically mentions offset-based replay or Kafka Connect, Pub/Sub is preferred |
| Ignoring cost | Many answers differ only in cost consideration — pick the cheaper one |
| Over-engineering | Simple pipelines win over complex ones |
| Wrong tool for streaming | Dataflow for streaming, not Dataproc (unless Spark-specific features needed) |
| Wrong tool for analytics | BigQuery, not Cloud SQL or Firestore |

### Multiple Choice Strategies
- Eliminate obviously wrong answers first
- If two answers seem similar, look for subtle differences
- "All of the above" is often correct when multiple approaches work
- Google answers prioritize: managed > custom, simple > complex, cost-effective > expensive

### Topics to Review Before Exam
- BigQuery: partitioning, clustering, reservations, slots, materialized views, BI Engine
- Dataflow: Beam model, windows, triggers, watermarks, Streaming Engine
- Pub/Sub: push vs pull, exactly-once, ordering keys, dead letter topics
- Cloud Storage: classes, lifecycle, Autoclass, encryption options
- IAM: roles, conditions, service accounts, deny policies
- Data modeling: star schema, data vault, SCD types
- ML: Vertex AI (training, prediction, feature store, model monitoring), BigQuery ML
- Security: VPC-SC, CMEK, CSEK, KMS, Secret Manager
- Networking: VPC peering, Private Service Connect, Cloud NAT

---

## Case Study Walkthroughs

### Case Study 1: Healthcare Data Platform

**Context**: A healthcare company processes patient records from multiple hospitals. They need to:
1. Ingest HL7 messages from 50 hospitals
2. Transform into FHIR format
3. Enable real-time clinical alerts
4. Support analytics for population health
5. Comply with HIPAA

**Key considerations**:
- HL7 messages → Pub/Sub (standard format)
- FHIR transformation → Dataflow
- Real-time alerts → Dataflow + Cloud Functions
- Analytics → BigQuery with row-level security (per hospital)
- HIPAA → CMEK, VPC-SC, audit logging, Access Transparency

**Common exam questions**:
1. "What storage option for FHIR resources?" → Cloud Healthcare API (native FHIR store)
2. "How to ensure PHI is encrypted?" → CMEK with VPC-SC
3. "How to support population health analytics?" → BigQuery with de-identified datasets

### Case Study 2: E-Commerce Platform

**Context**: An e-commerce company needs:
1. Real-time product recommendations
2. Customer 360 view
3. Marketing attribution
4. Inventory forecasting

**Key considerations**:
- Recommendations → Vertex AI Matching Engine + feature store
- Customer 360 → BigLake (Cloud Storage + BigQuery)
- Marketing attribution → BigQuery + data lineage
- Inventory forecasting → Vertex AI training + BigQuery ML

**Common exam questions**:
1. "Best approach for real-time recommendations?" → Pre-compute embeddings + Matching Engine
2. "How to build customer 360?" → BigLake with Dataplex governance
3. "How to handle cold-start users?" → Content-based recommendations (fallback)
