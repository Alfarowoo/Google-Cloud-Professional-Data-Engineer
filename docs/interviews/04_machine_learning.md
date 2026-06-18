# Machine Learning — 25+ Interview Questions

> ML pipelines, feature engineering, model evaluation, Vertex AI, MLOps.

---

## ML Pipeline Architecture

### Q1: Describe a production ML pipeline architecture on GCP.

**Answer**:

```
Data Sources → Data Processing → Feature Engineering → Training → Evaluation → Deployment → Monitoring
    ↓               ↓                   ↓                   ↓           ↓              ↓            ↓
Cloud Storage   Dataflow            Feature Store         Vertex AI  Vertex AI    Vertex AI    Model Monitoring
BigQuery        Dataproc            (Feast / Vertex       Training   Predictions   Endpoints
                Cloud Composer       Feature Store)       Pipelines
```

**Pipeline stages**:

| Stage | Tools | Description |
|-------|-------|-------------|
| Data ingestion | Pub/Sub, Dataflow, BigQuery | Collect raw data from sources |
| Data validation | TensorFlow Data Validation (TFDV) | Check schema, statistics, anomalies |
| Feature engineering | Dataflow, Spark, SQL | Transform raw data → features |
| Feature storage | Vertex Feature Store, Feast | Centralized feature registry |
| Training | Vertex AI Training | Distributed training, hyperparameter tuning |
| Evaluation | Vertex AI Experiments | Metrics, model comparison |
| Model registry | Vertex AI Model Registry | Versioning, staging, deployment |
| Serving | Vertex AI Prediction | Online + batch predictions |
| Monitoring | Model Monitoring (Vertex AI) | Drift detection, performance decay |

---

### Q2: What is TensorFlow Extended (TFX)? How does it fit on GCP?

**Answer**: TFX is an end-to-end ML platform for orchestrating ML pipelines. It provides standard components:

| Component | Purpose |
|-----------|---------|
| ExampleGen | Import data |
| StatisticsGen | Compute data statistics |
| SchemaGen | Infer schema from data |
| ExampleValidator | Detect anomalies |
| Transform | Feature engineering |
| Trainer | Train model |
| Tuner | Hyperparameter tuning |
| Evaluator | Evaluate model performance |
| Pusher | Deploy to serving |

**On GCP**: TFX pipelines run on Vertex AI Pipelines (Kubeflow-based). Each component maps to a container running on Vertex AI.

---

### Q3: Compare batch prediction vs online prediction.

| Aspect | Batch | Online |
|--------|-------|--------|
| Latency | Hours/days | Milliseconds |
| Payload | Many records at once | Single record |
| Compute | Pre-provisioned or serverless | Always-on (autoscaling) |
| Cost | Lower (preemptible VMs, no idle cost) | Higher (always warm) |
| Use cases | Daily recommendations, nightly scoring | Real-time fraud, personalization |
| GCP service | Vertex AI Batch Prediction | Vertex AI Endpoint |

**When to use batch**: Non-time-sensitive, large volumes, pre-compute and cache.

**When to use online**: Real-time response, dynamic features, low latency.

---

## Feature Engineering

### Q4: What is feature engineering? Give examples of common transformations.

**Answer**: Feature engineering transforms raw data into features that improve model performance.

**Common transformations**:

| Category | Techniques | Example |
|----------|------------|---------|
| Numerical | Scaling, log transform, binning, polynomial features | `log(amount + 1)`, `StandardScaler` |
| Categorical | One-hot encoding, label encoding, target encoding, embeddings | `pandas.get_dummies()`, `Embedding layer` |
| Temporal | Day of week, hour, month, days since event, rolling windows | `event_time.hour`, `7d_rolling_avg` |
| Text | TF-IDF, count vectorizer, word embeddings (Word2Vec, BERT) | `TfidfVectorizer(max_features=1000)` |
| Aggregated | Count, sum, mean, std per group | `groupby('user').transaction.mean()` |
| Interaction | Product, sum, ratio of features | `amount / avg_daily_amount` |

**GCP-native**: BigQuery ML supports feature preprocessing:
```sql
CREATE OR REPLACE MODEL my_model
TRANSFORM(
    amount,
    ML.LOG(1 + amount) AS log_amount,
    ML.FEATURE_CROSS(STRUCT(day_of_week, hour)) AS time_features
)
OPTIONS(model_type='linear_reg')
AS SELECT * FROM training_data;
```

---

### Q5: What is a feature store? Why do you need one?

**Answer**: A feature store centralizes feature definition, computation, and serving.

**Problems it solves**:
- Inconsistent features between training and serving (training-serving skew)
- Duplicate feature engineering across teams
- No feature sharing or reuse
- Hard to maintain feature provenance

**GCP implementations**:
1. **Vertex AI Feature Store**: Managed, GCP-native
2. **Feast (open source)**: Works with BigQuery as offline store, Redis as online store

**Key components**:

| Component | Description |
|-----------|-------------|
| **Offline store** | Historical feature values (BigQuery) — for training |
| **Online store** | Latest feature values (Cloud Bigtable, Redis) — for serving |
| **Feature registry** | Metadata + schema for all features |
| **Serving API** | Low-latency access to online features |
| **Point-in-time joins** | Correct feature values at training event time |

**Architecture**:
```
Batch job → Compute features → Offline Store (BQ)  → Training
Streaming → Compute features → Online Store (Redis) → Serving
                                         ↓
                                  Feast / Vertex Feature Store API
```

---

### Q6: What is the training-serving skew? How do you prevent it?

**Answer**: Training-serving skew occurs when the data used during training differs from the data used during inference.

**Causes**:
- Different feature engineering code between training and serving
- Different data sources
- Timeline mismatch (future data leaked into training)
- Feedback loops

**Prevention**:
1. **Same feature engineering code**: Use the same transform function for training and serving
2. **Feature store**: Single source of truth for features
3. **TFX Transform**: Export transform graph with the model
4. **BigQuery ML**: Single SQL definition for training and prediction
5. **Monitoring**: Detect distribution shifts between training data and serving data

---

## Model Evaluation

### Q7: Explain common evaluation metrics for regression models.

| Metric | Formula | Range | Interpretation |
|--------|---------|-------|----------------|
| MAE | `Σ|y - ŷ| / n` | [0, ∞) | Average absolute error |
| MSE | `Σ(y - ŷ)² / n` | [0, ∞) | Penalizes large errors |
| RMSE | `√MSE` | [0, ∞) | In same units as target |
| R² | `1 - SS_res / SS_tot` | (-∞, 1] | Variance explained by model |
| MAPE | `Σ|(y - ŷ) / y| * 100 / n` | [0%, ∞) | Percentage error |
| MedAE | `median(|y - ŷ|)` | [0, ∞) | Robust to outliers |

**When to use what**:
- **MAE**: When all errors matter equally (interpretable)
- **RMSE**: When large errors are disproportionately bad
- **MAPE**: When you need percentage-based interpretation
- **R²**: To compare model vs baseline (mean prediction)

---

### Q8: Explain classification metrics.

| Metric | Formula | Best For |
|--------|---------|----------|
| Accuracy | `(TP + TN) / total` | Balanced datasets |
| Precision | `TP / (TP + FP)` | When false positives are costly |
| Recall | `TP / (TP + FN)` | When false negatives are costly |
| F1-Score | `2 * P * R / (P + R)` | When you need balance |
| AUC-ROC | Area under TPR vs FPR curve | Ranking quality |
| AUC-PR | Area under precision-recall curve | Imbalanced datasets |
| Log Loss | `-Σ(y * log(ŷ) + (1-y) * log(1-ŷ))` | Probabilistic predictions |

**Scenario-based choices**:
- **Fraud detection**: High recall (catch fraudsters), F1 for balance
- **Medical diagnosis**: High recall (don't miss disease)
- **Spam filter**: High precision (don't mark good emails as spam)
- **Imbalanced dataset**: AUC-PR > AUC-ROC (PR is more sensitive to rare class)

---

### Q9: What is confusion matrix? Walk through its components.

**Answer**: A confusion matrix shows actual vs predicted classifications.

```
              Predicted: 0    Predicted: 1
Actual: 0        TN             FP
Actual: 1        FN             TP
```

**Derived metrics**:
- **Sensitivity (Recall)**: `TP / (TP + FN)` — how many positives were caught
- **Specificity**: `TN / (TN + FP)` — how many negatives were correctly identified
- **Accuracy**: `(TP + TN) / total`
- **Precision**: `TP / (TP + FP)`
- **FPR (Fall-out)**: `FP / (FP + TN)`

**Threshold tuning**: Adjusting the decision threshold changes the confusion matrix. Use Precision-Recall curve to find optimal threshold.

---

## Overfitting / Underfitting

### Q10: Explain overfitting and underfitting. How do you detect and fix them?

| Problem | Training Performance | Validation Performance | Cause |
|---------|---------------------|----------------------|-------|
| Underfitting | Poor | Poor | Model too simple, features insufficient |
| Overfitting | Excellent | Poor | Model too complex, memorizing noise |

**Detection**:
- Underfitting: High bias (both training and validation error high)
- Overfitting: High variance (training error low, validation error high)
- Learning curves: Plot training vs validation error over epochs

**Fixes**:

| Fix | Underfitting | Overfitting |
|-----|-------------|-------------|
| More complex model | ✅ | ❌ |
| More features | ✅ | Use carefully |
| Regularization (L1/L2) | ❌ | ✅ |
| More training data | Sometimes | ✅ |
| Dropout | ❌ | ✅ |
| Feature selection | ❌ | ✅ |
| Cross-validation | Check severity | Check severity |
| Reduce model capacity | ❌ | ✅ |
| Early stopping | ❌ | ✅ |
| Data augmentation | ❌ | ✅ |

---

## Bias-Variance Tradeoff

### Q11: Explain the bias-variance tradeoff.

**Answer**: The bias-variance tradeoff describes the relationship between model complexity and prediction error.

- **Bias**: Error from simplifying assumptions (underfitting)
- **Variance**: Error from sensitivity to training data fluctuations (overfitting)
- **Irreducible error**: Noise inherent in the data

```
Total Error = Bias² + Variance + Irreducible Error
```

**Visual representation**:
```
Error
  ↑
  |    Total Error
  |      /\
  |     /  \     Bias² (decreasing with complexity)
  |    /    \
  |   /      \   Variance (increasing with complexity)
  |  /────────\ 
  | /          \
  |/            \
  └──────────────────→ Model Complexity
         ↑
    Sweet spot
```

**Goal**: Find the model complexity that minimizes total error (balancing bias and variance).

---

## Feature Store Patterns

### Q12: Design a feature store architecture on GCP.

**Answer**:

```
                         ┌─────────────────────┐
                         │  Feature Registry    │
                         │  (Data Catalog)      │
                         └──────┬──────────────┘
                                │
┌──────────┐   ┌──────────┐   ┌┴──────────┐   ┌──────────────┐
│ Offline  │   │ Online   │   │ Point-in-  │   │ Serving API  │
│ Store    │   │ Store    │   │ Time Join  │   │ (gRPC/REST)  │
│ (BQ)     │   │ (Redis/  │   │ Engine     │   │              │
│          │   │  Bigtable)│   │ (Dataflow) │   │              │
└────┬─────┘   └────┬─────┘   └────────────┘   └──────┬───────┘
     │               │                                 │
     │               │                                 │
     v               v                                 v
  Training        Real-time                         ML Models
  Datasets        Predictions
```

**Implementation steps**:

1. **Batch computation** (daily Cloud Composer DAG):
   ```python
   # Compute features in BQ → write to feature table
   bq.query("""
       CREATE OR REPLACE TABLE feature_store.daily_features AS
       SELECT
           customer_id,
           DATE(transaction_time) AS feature_date,
           AVG(amount) AS avg_transaction_7d,
           COUNT(*) AS transaction_count_7d,
           SUM(amount) AS total_revenue_7d
       FROM transactions
       WHERE transaction_time >= DATE_SUB(CURRENT_DATE(), INTERVAL 7 DAY)
       GROUP BY customer_id, feature_date
   """)
   ```

2. **Online serving** (Cloud Run + Redis):
   ```python
   @app.get('/features/{customer_id}')
   def get_features(customer_id):
       # Fetch from Redis (populated by streaming job)
       return redis_client.hgetall(f'features:{customer_id}')
   ```

3. **Point-in-time correct training data**:
   ```sql
   SELECT
       t.*,
       f.avg_transaction_7d,
       f.transaction_count_7d
   FROM transactions t
   LEFT JOIN feature_store.daily_features f
     ON t.customer_id = f.customer_id
     AND f.feature_date = DATE(t.transaction_time)  -- No future data!
   ```

---

## Model Monitoring

### Q13: What is model drift? Explain data drift, concept drift, and model drift.

| Drift Type | Definition | Detection Method |
|------------|------------|-----------------|
| **Data drift** (covariate shift) | Input feature distribution changes | KS-test, Chi-squared, JS-divergence |
| **Concept drift** | Relationship between features and target changes | Monitor prediction error |
| **Model drift** | Model performance degrades over time | Monitor evaluation metrics |

**GCP implementation** (Vertex AI Model Monitoring):

```python
from google.cloud import aiplatform

model_deployment = aiplatform.Endpoint('12345')

# Enable monitoring
model_deployment.deploy_model(
    model=model,
    deployed_model_display_name='fraud_detection_v2',
    enable_access_logging=True,
    enable_container_logging=True,
    monitoring_config=aiplatform.LoadModelMonitoringConfig(
        objective_config=aiplatform.ObjectiveConfig(
            # Skew detection
            skew_thresholds={
                'amount': 0.3,  # Absolute threshold
                'location': 0.3,
            }
        ),
        alert_config=aiplatform.AlertConfig(
            enable_logging=True,
            notification_channels=['projects/my-project/notificationChannels/123'],
        ),
        sampling_rate=0.8,
        monitoring_interval_days=1,
    ),
)
```

---

### Q14: How do you retrain a model? What triggers retraining?

**Retraining triggers**:

| Trigger | Description | Example |
|---------|-------------|---------|
| **Time-based** | Retrain on schedule | Weekly retrain every Monday |
| **Performance-based** | Retrain when metrics drop below threshold | AUC < 0.85 → retrain |
| **Drift-based** | Retrain when significant drift detected | Data drift > threshold |
| **Data-based** | Retrain when enough new data accumulated | 1M new records → retrain |
| **Event-based** | Retrain after known distribution changes | Black Friday, new product launch |

**Retraining strategies**:

| Strategy | Description | Cost |
|----------|-------------|------|
| Full retrain | Train from scratch on all data | High |
| Incremental | Continue training from checkpoint | Medium |
| Fine-tuning | Update last layers only | Low |
| Ensemble | Add new model alongside existing | Medium (serving cost) |

**GCP implementation** (Vertex AI Pipelines):
```yaml
# Cloud Build trigger: new training data available → retrain
- name: 'gcr.io/cloud-builders/gcloud'
  args:
  - 'ai'
  - 'pipelines'
  - 'run'
  - '--pipeline-file=training_pipeline.yaml'
  - '--parameter=project_id=${PROJECT_ID}'
  - '--parameter=model_version=${SHORT_SHA}'
```

---

## BigQuery ML vs Vertex AI

### Q15: Compare BigQuery ML with Vertex AI.

| Aspect | BigQuery ML | Vertex AI |
|--------|-------------|-----------|
| Interface | SQL | Python, SDK, UI |
| Model types | Linear models, boosted trees, deep learning (limited) | Any framework (TF, PyTorch, sklearn, XGBoost) |
| Data handling | Data stays in BQ | Export data from BQ/GCS |
| Training scale | Auto (scales with BQ) | Distributed training (custom) |
| Hyperparameter tuning | Limited (AutoML) | Full (Vizier) |
| MLOps features | Basic (model evaluation, export) | Full (Experiments, Pipelines, Registry) |
| Custom code | No | Yes (any framework) |
| Batch prediction | SQL (via BQ) | Vertex AI Batch Prediction |
| Online prediction | Not supported | Vertex AI Endpoints |

**When to use BigQuery ML**:
- You want SQL-only ML
- Simple models (linear, logistic, boosted trees)
- Quick experimentation
- Small-to-medium data

**When to use Vertex AI**:
- Deep learning models
- Custom architectures (Transformers, CNNs)
- Full MLOps pipeline
- Large-scale distributed training
- Online serving requirements

---

### Q16: Create a model with BigQuery ML.

**Example — churn prediction**:
```sql
-- Create training data
CREATE OR REPLACE VIEW training_data AS
SELECT
    customer_id,
    tenure_days,
    num_support_tickets,
    avg_monthly_spend,
    payment_method,
    has_auto_pay,
    churned
FROM customer_data
WHERE churned IS NOT NULL;

-- Train model
CREATE OR REPLACE MODEL my_project.churn_model
OPTIONS(
    model_type='BOOSTED_TREE_CLASSIFIER',
    BOOSTER_TYPE='GBTREE',
    NUM_PARALLEL_TREE=100,
    MAX_TREE_DEPTH=6,
    SUBSAMPLE=0.8,
    EARLY_STOP=TRUE,
    LEARN_RATE=0.1,
    L1_REG=0.0,
    L2_REG=0.0,
    DATA_SPLIT_METHOD='AUTO_SPLIT',
    INPUT_LABEL_COLS=['churned']
) AS
SELECT * EXCEPT(customer_id) FROM training_data;

-- Evaluate
SELECT * FROM ML.EVALUATE(MODEL my_project.churn_model);

-- Predict
SELECT
    customer_id,
    predicted_churned,
    probability
FROM ML.PREDICT(MODEL my_project.churn_model, (
    SELECT * FROM new_customers
));

-- Explain predictions
SELECT *
FROM ML.EXPLAIN_PREDICT(MODEL my_project.churn_model, (
    SELECT * FROM single_customer
));
```

---

## Model Deployment

### Q17: Explain model deployment strategies.

| Strategy | Description | Use Case |
|----------|-------------|----------|
| **Single model** | One model serves all traffic | Simple, low-risk |
| **Canary deployment** | Send small % to new model, increase gradually | Gradual rollout |
| **A/B testing** | Split traffic between models, compare metrics | Empirical comparison |
| **Blue-Green** | Swap from old to new model instantly | Quick rollback |
| **Multi-armed bandit** | Dynamic traffic allocation based on performance | Automated optimization |

**GCP implementation**:
```python
# A/B testing with Vertex AI
endpoint = aiplatform.Endpoint('12345')

# Deploy model A (baseline)
model_a = endpoint.deploy(model=churn_v1, traffic_percentage=50)

# Deploy model B (candidate)
model_b = endpoint.deploy(model=churn_v2, traffic_percentage=50)

# Monitor metrics, shift traffic to winner
endpoint.update(traffic_split={model_a.id: 20, model_b.id: 80})
```

---

### Q18: What is Vertex AI Prediction and how does it handle autoscaling?

**Answer**: Vertex AI Prediction serves trained models as REST/gRPC endpoints.

**Autoscaling**:
- Configurable `min_replica_count` and `max_replica_count`
- Scales based on CPU utilization and latency
- Scales to zero (if `min_replica_count = 0`) when no traffic
- Cold start: ~1 minute from zero

**Prediction types**:
1. **Online prediction**: Single requests, low latency
2. **Batch prediction**: Large datasets, lower cost
3. **Explanation prediction**: With feature attributions

**Container options**:
- Pre-built containers (TF, PyTorch, sklearn, XGBoost)
- Custom containers (any framework)
- Custom prediction routines (Python preprocessing + model)

---

## A/B Testing

### Q19: How do you design an A/B test for an ML model?

**Answer**:

**Framework**:

1. **Define hypothesis**: "Model B increases conversion by 5% vs Model A"
2. **Choose metrics**: Primary (conversion rate), Secondary (latency, revenue)
3. **Calculate sample size**: Use power analysis
   ```python
   from statsmodels.stats.power import TTestIndPower
   power = TTestIndPower()
   n = power.solve_power(effect_size=0.2, power=0.8, alpha=0.05)
   ```
4. **Random assignment**: User-level or session-level randomization
5. **Duration**: Allow for full business cycles (at least 1 week)
6. **Analysis**: T-test or Bayesian analysis
7. **Decision**: Statistically significant + practically meaningful?

**Common pitfalls**:
- Multiple comparison bias (testing too many metrics)
- Peeking (looking at results before test is complete)
- Novelty effect (users behave differently with new system)
- Network effects (users in control group affected by treatment group)

---

### Q20: What is Vertex AI Experiments? How do you track experiments?

**Answer**: Vertex AI Experiments systematically tracks ML experiments including parameters, metrics, and artifacts.

**Implementation**:
```python
from google.cloud import aiplatform

# Initialize experiment
aiplatform.init(
    project='my-project',
    experiment='churn_prediction_v2',
    location='us-central1',
)

# Run experiment
with aiplatform.start_run(run='run_xgboost_v1'):
    # Log parameters
    aiplatform.log_params({
        'learning_rate': 0.1,
        'max_depth': 6,
        'n_estimators': 100,
        'subsample': 0.8,
    })
    
    # Train model
    model = xgb.train(params, dtrain)
    y_pred = model.predict(dtest)
    
    # Log metrics
    aiplatform.log_metrics({
        'auc': roc_auc_score(y_test, y_pred),
        'f1': f1_score(y_test, y_pred > 0.5),
        'precision': precision_score(y_test, y_pred > 0.5),
        'recall': recall_score(y_test, y_pred > 0.5),
    })
    
    # Log model artifact
    aiplatform.log_model(model, 'models/churn_xgboost_v1.pkl')
```

**Benefits**:
- Compare runs in UI
- Link runs to pipelines
- Reproduce any run
- Select best model for deployment

---

### Q21: What is hyperparameter tuning? How does Vertex AI Vizier work?

**Answer**: Hyperparameter tuning finds optimal model configuration by searching the parameter space.

**Vertex AI Vizier** (now integrated into Vertex AI Training):

```python
from google.cloud import aiplatform

# Define hyperparameter tuning job
hpt_job = aiplatform.HyperparameterTuningJob(
    display_name='xgboost_tuning',
    custom_job=custom_job,
    metric_spec={'auc': 'maximize'},
    parameter_spec={
        'learning_rate': aiplatform.DoubleParameterSpec(min=0.01, max=0.3, scale='log'),
        'max_depth': aiplatform.IntegerParameterSpec(min=3, max=10, scale='linear'),
        'subsample': aiplatform.DoubleParameterSpec(min=0.5, max=1.0, scale='linear'),
        'colsample_bytree': aiplatform.DoubleParameterSpec(min=0.5, max=1.0, scale='linear'),
    },
    max_trial_count=50,
    parallel_trial_count=4,
    search_algorithm='grid',  # grid, random, or bayesian (default)
)

hpt_job.run()
```

**Search algorithms**:
- **Bayesian optimization**: Uses past trials to suggest next parameters
- **Grid search**: Exhaustive over parameter grid
- **Random search**: Random sampling (often surprisingly good)

---

### Q22: What is Vertex AI Pipelines (Kubeflow-based)?

**Answer**: Vertex AI Pipelines orchestrate ML steps using Kubeflow Pipelines (TFX-style) or custom containers.

**Example pipeline**:
```yaml
# Pipeline: Data → Validate → Train → Evaluate → Deploy
pipelineSpec:
  pipelineInfo:
    name: churn-training-pipeline
  root:
    dag:
      tasks:
        import-data:
          taskInfo:
            name: import-data
          componentRef:
            name: bq-import
          arguments:
            query: "SELECT * FROM training_data"
        validate-data:
          taskInfo:
            name: validate-data
          componentRef:
            name: tfdv-validate
          dependentTasks:
            - import-data
        train-model:
          taskInfo:
            name: train-model
          componentRef:
            name: xgboost-train
          dependentTasks:
            - validate-data
        evaluate-model:
          taskInfo:
            name: evaluate-model
          componentRef:
            name: model-evaluate
          dependentTasks:
            - train-model
        conditional:
          condition: "outputs['evaluate-model']['auc'] > 0.85"
          trueSubdag:
            tasks:
              deploy-model:
                taskInfo:
                  name: deploy-model
                componentRef:
                  name: vertex-deploy
```

---

### Q23: How do you handle class imbalance in ML?

**Answer**: Class imbalance occurs when one class significantly outnumbers others.

**Techniques**:

| Method | Description | When to Use |
|--------|-------------|-------------|
| **Resampling** | Oversample minority / undersample majority | Simple datasets |
| **SMOTE** | Synthetic minority oversampling | Tabular data (not for text/images) |
| **Class weights** | Heavier penalty for misclassifying minority | Most classifiers support this |
| **Anomaly detection** | Treat as anomaly detection problem | Extreme imbalance (1:1000+) |
| **Ensemble methods** | Balanced Random Forest, EasyEnsemble | Works well in practice |
| **Different threshold** | Tune decision threshold (not 0.5) | Always worth trying |

**Evaluation for imbalanced data**:
- Use **Precision-Recall curve** (not ROC)
- Use **F1-Score** or **F-beta** (weighted for recall)
- Use **Matthews Correlation Coefficient (MCC)**
- Use **Log Loss** (probabilistic)

**GCP implementation**:
```sql
-- BigQuery ML with class weights
CREATE OR REPLACE MODEL churn_model
OPTIONS(
    model_type='BOOSTED_TREE_CLASSIFIER',
    CLASS_WEIGHTS=[(0, 0.2), (1, 0.8)]  -- Heavier weight for minority class
) AS
SELECT * FROM training_data;
```

---

### Q24: What is Vertex AI Matching Engine? When do you use it?

**Answer**: Vertex AI Matching Engine is a managed vector similarity search service for large-scale embedding-based retrieval.

**Use cases**:
- Semantic search (nearest neighbor by text embedding)
- Product recommendation (similar items by image embedding)
- Anomaly detection (find outliers by distance in embedding space)
- RAG (Retrieval Augmented Generation) for LLMs

**Architecture**:
```
Documents → Embedding Model → Vector Index (Matching Engine) → Similarity Search
User Query → Embedding Model → Query Vector ────────────────→ Top-K results
```

**Implementation**:
```python
# Create index
index = aiplatform.MatchingEngineIndex.create(
    display_name='product_embeddings',
    contents_delta_uri='gs://embeddings-bucket/',
    dimensions=768,  # Matches embedding model output
    distance_measure_type='DOT_PRODUCT_DISTANCE',
    approximate_neighbors_count=100,
)

# Deploy index endpoint
index_endpoint = aiplatform.MatchingEngineIndexEndpoint.create(
    display_name='product_search',
    public_endpoint_enabled=True,
)

index_endpoint.deploy_index(
    index=index,
    deployed_index_id='product_v1',
    min_replica_count=2,
    max_replica_count=10,
)

# Query
response = index_endpoint.find_neighbors(
    deployed_index_id='product_v1',
    queries=[query_embedding],
    num_neighbors=10,
)
```

**Tradeoffs**: Matching Engine is expensive for small datasets (< 1M vectors). Use simple cosine similarity for small datasets.

---

### Q25: What is Vertex AI Agent Builder? How does it relate to data engineering?

**Answer**: Vertex AI Agent Builder (formerly Generative AI Studio / Gen App Builder) allows building conversational AI agents grounded in enterprise data.

**Data engineer's role**:
1. **Prepare data**: Extract, chunk, and embed enterprise documents
2. **Build data stores**: Create unstructured (documents, PDFs) or structured (BigQuery) data stores
3. **Ensure freshness**: Pipeline to update data stores with new content
4. **Ground responses**: Connect to BigQuery for structured Q&A
5. **Monitor quality**: Track retrieval quality, hallucination rates

**Architecture**:
```
Enterprise Data → Pipeline → Chunking + Embedding → Vector Store
    ↓                                                    ↓
User Query → Vertex AI Agent Builder → Retrieval → LLM → Response
                                           ↓
                                    BigQuery (structured data)
```

**Data engineering considerations**:
- Chunking strategy affects retrieval quality
- Metadata tagging improves filter accuracy
- Incremental indexing for freshness
- Versioning for testing different data source versions
- Monitoring retrieval metrics (MRR, NDCG)
