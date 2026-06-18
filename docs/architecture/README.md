# Architecture Documentation — Google Cloud Data Engineering

> **Portfolio Reference Architecture**
> Enterprise-grade data platform on Google Cloud, designed for analytics, ML, and real-time streaming at scale.

---

## Document Index

| # | Document | Description |
|---|----------|-------------|
| 01 | [01_overview.md](./01_overview.md) | End-to-end architecture overview — logical, physical, data flow, and deployment diagrams |
| 02 | [02_data_lake.md](./02_data_lake.md) | Data lake architecture — medallion layers, ingestion patterns, governance, cost optimization |
| 03 | [03_data_warehouse.md](./03_data_warehouse.md) | Data warehouse design — star schema, SCD Type 2, partitioning/clustering, query optimization |
| 04 | [04_streaming.md](./04_streaming.md) | Streaming pipeline — Pub/Sub, Dataflow, windowing, exactly-once, anomaly detection |
| 05 | [05_ml_pipeline.md](./05_ml_pipeline.md) | ML pipeline — feature engineering, training, evaluation, deployment, model monitoring |
| 06 | [06_rag_architecture.md](./06_rag_architecture.md) | RAG architecture — document processing, embeddings, vector search, LLM integration, security |
| 07 | [07_security.md](./07_security.md) | Security architecture — IAM hierarchy, network design, encryption, Secret Manager, audit logging |
| 08 | [08_cost_optimization.md](./08_cost_optimization.md) | Cost optimization — storage tiering, BigQuery slot management, budget alerts |

---

## Architecture Principles

| Principle | Description |
|-----------|-------------|
| **Separation of Concerns** | Each layer (ingestion, storage, processing, analytics, ML) has a dedicated service and clear boundaries |
| **Immutable Data Lake** | Raw data is never modified — only new versions are written; medallion layers apply progressive transformations |
| **Least Privilege** | Every identity (user, service account, workload) gets the minimum permissions required |
| **Cost Transparency** | Every component has budget alerts, resource labels, and cost breakdown documentation |
| **Security by Design** | Encryption at rest and in transit, VPC-SC perimeter, Private Service Connect, and Secret Manager integration |
| **Exactly-Once Semantics** | Streaming pipelines guarantee no data loss and no duplicates via Pub/Sub ACKs and Dataflow checkpoints |
| **Reproducible ML** | Models are versioned, experiments are tracked, and inference is auditable end-to-end |

---

## Technology Stack

| Layer | Services |
|-------|----------|
| **Ingestion** | Pub/Sub, Cloud Storage Transfer Service, Cloud Functions, Dataflow |
| **Storage** | Cloud Storage (lake), BigQuery (warehouse), AlloyDB (operational) |
| **Processing** | Dataflow (batch/streaming), Cloud Run, Dataproc |
| **Analytics** | BigQuery, Looker Studio |
| **ML/AI** | Vertex AI, Document AI, Vector Search, Model Registry |
| **Orchestration** | Cloud Composer (Airflow), Workflows |
| **CI/CD** | GitHub, GitHub Actions, Terraform, Cloud Build |
| **Security** | IAM, Secret Manager, Cloud KMS, VPC-SC, VPC Service Controls |
| **Observability** | Cloud Monitoring, Cloud Logging, Cloud Audit Logs |
