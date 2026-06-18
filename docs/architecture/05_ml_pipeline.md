# ML Pipeline Architecture — Vertex AI

> **Document**: 05_ml_pipeline.md
> **Purpose**: End-to-end ML lifecycle on Vertex AI — from feature engineering through training, evaluation, deployment, and continuous monitoring.

---

## A. ML Pipeline — End to End

```mermaid
flowchart LR
    subgraph DataPrep["Feature Engineering"]
        direction TB
        BQ_FT[BigQuery\nFeature computation]
        FS_OFF[Vertex AI\nFeature Store\n(Offline)]
        TFDV[TensorFlow Data\nValidation\nSchema & stats]
    end

    subgraph Training["Training"]
        direction TB
        VT_EXP[Vertex AI\nExperiments]
        VT_TR[Vertex AI\nTraining\n(Custom job)]
        HP[Vertex AI\nHyperparameter\nTuning]
        AUTO_ML[AutoML\nTables]
    end

    subgraph Eval["Evaluation"]
        direction TB
        VT_EVAL[Vertex AI\nModel Evaluation]
        THRESH[Threshold Tests\nAccuracy > 0.85\nPrecision > 0.8\nRecall > 0.75]
        EXPLAIN[Vertex AI\nExplainable AI\nFeature attributions]
    end

    subgraph Registry["Model Registry"]
        direction TB
        MR[Vertex AI\nModel Registry]
        VERS[Versioning\nv1, v2, v3]
        STAGING[Staging alias]
        PROD[Production alias]
    end

    subgraph Deploy["Deployment"]
        direction TB
        EP[Vertex AI\nEndpoint\n(Managed)]
        BATCH[Vertex AI\nBatch Prediction]
        ABN[Vertex AI\nOnline Prediction\n(Auto-scaling)]
    end

    subgraph Monitor["Monitoring"]
        direction TB
        SKEW[Feature Skew\nDetection]
        DRIFT[Prediction Drift\nDetection]
        MON_DASH[Monitoring\nDashboard]
        RETRAIN[Auto-retrain\nTrigger]
    end

    BQ_FT --> FS_OFF
    FS_OFF --> VT_TR
    TFDV --> VT_TR
    VT_TR --> HP
    HP --> VT_EXP
    AUTO_ML --> VT_EXP

    VT_EXP --> VT_EVAL
    VT_EVAL --> THRESH
    THRESH --> EXPLAIN
    EXPLAIN --> MR

    MR -->|Staging alias| EP
    MR -->|Production alias| ABN
    MR --> BATCH

    EP --> SKEW
    ABN --> SKEW
    BATCH --> SKEW
    SKEW --> DRIFT
    DRIFT --> MON_DASH
    DRIFT -->|Drift > threshold| RETRAIN
    RETRAIN --> BQ_FT

    style DataPrep fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Training fill:#fce4ec,color:#000,stroke:#ea4335
    style Eval fill:#fff3e0,color:#000,stroke:#fbbc04
    style Registry fill:#e8f5e9,color:#000,stroke:#34a853
    style Deploy fill:#f3e5f5,color:#000,stroke:#a142f4
    style Monitor fill:#fce4ec,color:#000,stroke:#c62828
```

### ML Pipeline — Key Decisions

| Decision | Rationale |
|----------|-----------|
| **Vertex AI unified platform** | Single API for training, deployment, and monitoring — no tool fragmentation |
| **BigQuery for feature computation** | Features are computed where the data lives; avoids data movement |
| **Feature Store for offline + online** | Consistent features between training and serving; low-latency online retrieval |
| **Model Registry with staging/prod aliases** | Controlled rollouts — stage alias for validation, prod alias for serving |
| **Threshold tests before registry promotion** | Prevents low-quality models from reaching production |
| **Auto-retrain on drift detection** | Closed-loop ML: model quality is continuously validated and refreshed |

---

## B. Feature Store Integration

```mermaid
flowchart LR
    subgraph SourcesFS["Feature Sources"]
        BQ_FS[BigQuery\nCustomer 360]
        STRM[Streaming\nReal-time features]
        BATCH_FS[Batch\nHistorical features]
    end

    subgraph FS["Vertex AI Feature Store"]
        subgraph Offline["Offline Store (BigQuery)"]
            OFF_TBL["feature_tables\ncustomer_features*\nproduct_features*\ndate_features*"]
            OFF_TS[Timestamped\nPoint-in-time lookup]
        end
        subgraph Online["Online Store (Cloud Spanner)"]
            ON_KEY[Key-value\n<entity>:<feature>]
            ON_LOW[Sub-millisecond\nLookup]
        end
    end

    subgraph ConsumersFS["Consumers"]
        VT_TRAIN[Vertex AI\nTraining]
        VT_PRED[Vertex AI\nPrediction]
        EXPLORE[Exploratory\nAnalysis]
    end

    BQ_FS -->|"Batch import"| Offline
    STRM -->|"Streaming import"| Online
    BATCH_FS -->|"Historical"| Offline

    Offline -->|"Export dataset"| VT_TRAIN
    Online -->|"Online serving"| VT_PRED
    Offline --> EXPLORE

    style SourcesFS fill:#f5f5f5,color:#000,stroke:#666
    style FS fill:#e8f0fe,color:#000,stroke:#1a73e8
    style Offline fill:#e3f2fd,color:#000,stroke:#0d47a1
    style Online fill:#fff3e0,color:#000,stroke:#e65100
    style ConsumersFS fill:#e8f5e9,color:#000,stroke:#34a853
```

### Feature Store — Entity & Feature Design

| Entity | Features | Source | Update Frequency |
|--------|----------|--------|-----------------|
| **Customer** | lifetime_value, avg_order_size, churn_score, segment, tenure_days | BigQuery (daily) | Daily |
| **Product** | avg_rating, return_rate, inventory_days, price_elasticity | BigQuery (hourly) | Hourly |
| **Session** | pages_viewed, cart_value, time_on_site, device_type | Streaming (Redis) | Real-time |
| **Date** | is_holiday, is_weekend, season, promo_intensity | BigQuery (static) | Yearly |

### Feature Engineering Patterns

```python
# Example: BigQuery feature computation for customer_features
query = """
CREATE OR REPLACE TABLE `project.features.customer_features` AS
SELECT
  customer_id,
  DATE(order_date) AS feature_date,
  AVG(order_amount) OVER (
    PARTITION BY customer_id
    ORDER BY order_date
    ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING
  ) AS avg_order_30d,
  COUNT(order_id) OVER (
    PARTITION BY customer_id
    ORDER BY order_date
    ROWS BETWEEN 90 PRECEDING AND 1 PRECEDING
  ) AS order_count_90d,
  MAX(order_date) OVER (PARTITION BY customer_id) = order_date AS is_most_recent_30d
FROM `project.source.orders`
WHERE order_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 365 DAY)
"""
```

---

## C. Model Registry & Versioning

```mermaid
flowchart LR
    subgraph PipelineMR["Pipeline"]
        stepA[Training Job]
        stepB[Evaluation]
        stepC[Validation]
        stepD[Registry]
    end

    subgraph RegistryMR["Vertex AI Model Registry"]
        MODEL[Fraud Detection Model]
        V1[v1\n✓ Product alias\nCreated: 2024-01-15]
        V2[v2\n✓ Staging alias\nCreated: 2024-03-01]
        V3[v3\n✓ Production alias\nCreated: 2024-04-10]
        V4[v4\nTesting alias\nCreated: 2024-05-01]
    end

    stepA -->|"Version 4.0"| stepB
    stepB -->|"Accuracy: 0.92\nPrecision: 0.88\nRecall: 0.85"| stepC
    stepC -->|"✓ Thresholds passed"| stepD
    stepD -->|"Register v4"| MODEL

    MODEL --> V1
    MODEL --> V2
    MODEL --> V3
    MODEL --> V4

    V3 -.->|"Promote to Prod"| PROD_ALIAS["production alias"]

    style PipelineMR fill:#f5f5f5,color:#000,stroke:#666
    style RegistryMR fill:#e8f0fe,color:#000,stroke:#1a73e8
    style V1 fill:#e0e0e0,color:#000,stroke:#666
    style V2 fill:#fff3e0,color:#000,stroke:#fbbc04
    style V3 fill:#c8e6c9,color:#000,stroke:#2e7d32
    style V4 fill:#e3f2fd,color:#000,stroke:#0d47a1
```

### Model Registry — Versioning Strategy

| Version | Alias | Status | Deployed | Traffic % | Monitoring |
|---------|-------|--------|----------|-----------|------------|
| v4 | `testing` | In testing | Endpoint A | 5% shadow | Full |
| v3 | `production` | Live | Endpoint B | 95% | Full |
| v2 | `staging` | Rolled back | — | — | — |
| v1 | — | Deprecated | — | — | — |

---

## D. Model Monitoring & Drift Detection

```mermaid
flowchart LR
    subgraph Serving["Serving Environment"]
        ONLINE[Online Predictions]
        BATCH_PRED[Batch Predictions]
    end

    subgraph MonitorDrift["Monitoring Pipeline (Scheduled: every 6h)"]
        COLLECT[Collect Predictions\n+ Actuals]
        FEAT_COMP[Feature Distribution\nComparison]
        PRED_COMP[Prediction Distribution\nComparison]
        PERF_COMP[Performance Metrics\nAccuracy, Precision, Recall]
    end

    subgraph AlertsDrift["Alerting"]
        DRIFT_L[🟡 Drift Warning\nJS divergence > 0.1]
        DRIFT_H[🔴 Drift Critical\nJS divergence > 0.3]
        PERF_DROP[🔴 Performance Drop\nAccuracy < 0.80]
    end

    subgraph ActionDrift["Automated Response"]
        LOG["Log drift event\nwith details"]
        ALERT_MON["Alert team\n(Email + PagerDuty)"]
        RETRIGGER["Trigger retraining\npipeline"]
    end

    ONLINE --> COLLECT
    BATCH_PRED --> COLLECT

    COLLECT --> FEAT_COMP
    COLLECT --> PRED_COMP
    COLLECT --> PERF_COMP

    FEAT_COMP --> DRIFT_L
    FEAT_COMP --> DRIFT_H
    PERF_COMP --> PERF_DROP

    DRIFT_L --> LOG
    DRIFT_H --> ALERT_MON
    DRIFT_H --> RETRIGGER
    PERF_DROP --> ALERT_MON
    PERF_DROP --> RETRIGGER

    style Serving fill:#f3e5f5,color:#000,stroke:#a142f4
    style MonitorDrift fill:#e3f2fd,color:#000,stroke:#1a73e8
    style AlertsDrift fill:#fce4ec,color:#000,stroke:#ea4335
    style ActionDrift fill:#e8f5e9,color:#000,stroke:#34a853
```

### Drift Detection Configuration

| Monitor | Metric | Threshold | Window | Action |
|---------|--------|-----------|--------|--------|
| **Feature drift** | Jensen-Shannon divergence | > 0.1 (warn), > 0.3 (critical) | 30 days trailing vs. training | Alert + log |
| **Prediction drift** | JS divergence (prediction distribution) | > 0.15 | 7 days trailing | Alert + log |
| **Performance (known labels)** | Accuracy, Precision, Recall | Custom per model (e.g., Acc < 0.80) | 24h rolling | Auto-retrain |
| **Data skew** | L-infinity distance on feature min/max | > 2σ from training | Per batch | Alert |

---

## E. Pipeline Orchestration

### Cloud Composer (Airflow) DAG Structure

```python
# Vertex AI Pipeline as Airflow DAG
with model.Pipeline(pipeline_root=PIPELINE_ROOT) as pipeline:
    # Stage 1: Data & Features
    feature_op = feature_store_ops.FeatureImportOp(
        project=PROJECT,
        feature_table="customer_features",
        staging_table="customer_features_staging"
    )

    # Stage 2: Training
    train_op = vertex_ai_ops.CustomTrainingJobOp(
        project=PROJECT,
        display_name="fraud-detection-v4",
        script_path="gs://pipeline-artifacts/train.py",
        container_uri="gcr.io/project/train:1.0.0",
        machine_type="n1-standard-8",
        accelerator_type="NVIDIA_TESLA_T4",
        accelerator_count=1,
        args=["--epochs=50", "--batch_size=256"]
    )

    # Stage 3: Evaluation
    eval_op = vertex_ai_ops.ModelEvaluationOp(
        project=PROJECT,
        model=train_op.outputs["model"],
        thresholds={
            "accuracy": 0.85,
            "precision": 0.80,
            "recall": 0.75
        }
    )

    # Stage 4: Registration (conditional on threshold pass)
    register_op = vertex_ai_ops.ModelRegistryOp(
        project=PROJECT,
        model=eval_op.outputs["model"],
        version="v4",
        staging_alias=True,
        labels={"team": "ml-eng", "pipeline": "fraud-detection"}
    )

    # Stage 5: Deploy to staging endpoint
    deploy_op = vertex_ai_ops.DeployToEndpointOp(
        project=PROJECT,
        model=register_op.outputs["model"],
        endpoint="fraud-detection-endpoint",
        traffic_split={"v3": 95, "v4": 5},  # 5% shadow traffic
        machine_type="n1-standard-4",
        min_replica_count=1,
        max_replica_count=5
    )

    feature_op >> train_op >> eval_op >> register_op >> deploy_op
```

---

## F. Vertex AI Pricing Estimate

| Component | Example Workload | Cost |
|-----------|-----------------|------|
| **Training (custom)** | n1-standard-8 + T4, 2h per run, 30 runs/mo | ~$600/mo |
| **Evaluation** | 50 GB data, 30 min per run | ~$50/mo |
| **Online prediction (1 QPS)** | n1-standard-2, 1 replica | ~$150/mo |
| **Online prediction (10 QPS)** | n1-standard-2, 3 auto-scaling replicas | ~$450/mo |
| **Feature Store** | 1M entities, 100 features, online + offline | ~$300/mo |
| **Explainable AI** | Per request | ~$0.05/1K predictions |
| **Total (moderate usage)** | — | ~$1,500/mo |

---

> **Next**: [06_rag_architecture.md](./06_rag_architecture.md) — RAG Architecture
