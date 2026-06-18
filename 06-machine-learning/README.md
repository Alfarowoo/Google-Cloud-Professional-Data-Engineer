# Machine Learning — Predictive Modeling Platform

Project 06 of the Google Cloud Data Engineering portfolio.

A predictive modeling platform implementing MLOps best practices: feature engineering, model training, evaluation, deployment, and monitoring.

## Project Structure

```
06-machine-learning/
├── models/
│   ├── sales_forecast.py      # Prophet time-series model
│   ├── churn_prediction.py    # XGBoost classification model
│   ├── demand_forecast.py     # ARIMA + Prophet ensemble
│   ├── train_all.py           # Training orchestrator
│   └── artifacts/             # Model registry (generated)
├── features/
│   ├── feature_engineering.py # Feature computation pipeline
│   └── feature_store.py       # Local feature store with versioning
├── deploy/
│   ├── model_serving.py       # Batch prediction & serving
│   ├── model_monitor.py       # Drift detection & performance tracking
│   └── schema.py              # ML schema definitions
├── notebooks/
│   ├── 01_sales_forecasting.ipynb  # EDA + forecast walkthrough
│   └── 02_churn_analysis.ipynb     # Segmentation + SHAP analysis
├── tests/
│   ├── test_features.py       # Feature computation tests
│   ├── test_models.py         # Model training & evaluation tests
│   └── test_monitoring.py     # Drift detection & monitoring tests
├── experiments/
│   └── experiments.csv        # Experiment tracking (generated)
├── requirements.txt
└── README.md
```

## Models

### 1. Sales Forecasting (Prophet)

| Attribute | Detail |
|-----------|--------|
| **Type** | Univariate time series forecasting |
| **Algorithm** | Facebook Prophet (additive seasonality) |
| **Target** | Daily sales revenue |
| **Horizon** | 90-day forecast with 95% confidence intervals |
| **Seasonality** | Weekly, monthly, yearly |
| **Regressors** | Holiday effect, special events |

**Performance Benchmarks** (on synthetic data):

| Metric | Expected Range |
|--------|---------------|
| MAE | 15-30 |
| RMSE | 20-40 |
| MAPE | 5-15% |
| Coverage (95% CI) | 90-98% |

**Limitations:**
- Assumes additive seasonality; multiplicative patterns require mode change
- Holiday effects are simplified — real calendars have more nuance
- No exogenous regressors (economy, weather, competition)
- Performance degrades for horizons beyond 90 days
- Model must be retrained weekly to adapt to changing trends

**Intended Use:** Retail demand planning, inventory management, revenue forecasting.

---

### 2. Customer Churn Prediction (XGBoost)

| Attribute | Detail |
|-----------|--------|
| **Type** | Binary classification |
| **Algorithm** | XGBoost with hyperparameter tuning (GridSearchCV) |
| **Target** | Customer churn (binary: 0=active, 1=churned) |
| **Features** | 30+ engineered features |
| **Imbalance Handling** | SMOTE oversampling |
| **Interpretability** | SHAP values, feature importance |

**Performance Benchmarks** (on synthetic data):

| Metric | Expected Range |
|--------|---------------|
| AUC-ROC | 0.85-0.95 |
| Average Precision | 0.60-0.85 |
| F1 Score | 0.65-0.85 |
| Precision | 0.60-0.85 |
| Recall | 0.65-0.90 |

**Hyperparameter Tuning:**

| Parameter | Search Space |
|-----------|-------------|
| `n_estimators` | 100, 200 |
| `max_depth` | 3, 5, 7 |
| `learning_rate` | 0.01, 0.1 |
| `subsample` | 0.8, 1.0 |
| `colsample_bytree` | 0.8, 1.0 |

**Top Churn Drivers (from SHAP):**
1. Short tenure (< 90 days)
2. Low satisfaction score
3. Month-to-month contracts
4. High support tickets
5. Payment defaults
6. Low login frequency
7. Low feature adoption

**Limitations:**
- Trained on synthetic data — real patterns may differ
- Does not account for seasonality in churn behavior
- SMOTE may create unrealistic minority samples
- Requires periodic retraining as customer behavior evolves

**Intended Use:** Retention marketing targeting, customer success prioritization, risk scoring.

---

### 3. Demand Forecasting (Prophet + ARIMA Ensemble)

| Attribute | Detail |
|-----------|--------|
| **Type** | SKU-level time series forecasting |
| **Algorithm** | Weighted ensemble: Prophet (60%) + ARIMA (40%) |
| **Target** | Daily demand per SKU |
| **Coverage** | 100+ products across 5 categories |
| **Safety Stock** | 95% service level (Z=1.645) |
| **Lead Time** | Configurable (default: 14 days) |

**Performance Benchmarks** (on synthetic data):

| Metric | Expected Range |
|--------|---------------|
| MAE per SKU | 10-40 (varies by volume) |
| RMSE per SKU | 15-55 |
| MAPE | 10-25% |

**Safety Stock Calculation:**
- Formula: `SS = Z × σ_d × √L`
- Z = 1.645 (95% service level)
- σ_d = Standard deviation of demand/forecast error
- L = Lead time in days

**Inventory Strategies by Risk Level:**

| CV Range | Risk Level | Recommended Strategy |
|----------|------------|---------------------|
| < 0.3 | Low | Just-in-Time |
| 0.3-0.7 | Medium | Buffer Stock |
| > 0.7 | High | Safety Stock Priority |

**Limitations:**
- ARIMA can fail on very short or highly erratic series
- Ensemble weights are fixed (0.6/0.4) — could be optimized per SKU
- Does not account for supply-side constraints
- Seasonal patterns assumed stable year-over-year

**Intended Use:** Supply chain planning, procurement optimization, inventory management.

---

## Feature Store

The local feature store (`features/feature_store.py`) provides:

- **Feature Definitions**: Name, type, description, constraints, source
- **Feature Groups**: Logical groupings (date_features, customer_features, etc.)
- **Versioning**: Content-addressable version hashes for tracking changes
- **Point-in-time Retrieval**: Timestamp-based feature lookups
- **Validation**: Null rate, range, and type checks against definitions
- **Statistics**: Distribution summaries (mean, std, percentiles)

Feature groups registered by default:

| Group | Features | Source |
|-------|----------|--------|
| `date_features` | day_of_week, month, quarter, is_holiday, is_weekend, day_of_month | Engineered |
| `customer_features` | tenure, recency, total_orders, spend, frequency, support_tickets, etc. | Engineered |
| `product_features` | category, price_tier, seasonality | Raw + Engineered |
| `rolling_features` | 7d/30d/90d averages and stds | Engineered |

## Model Serving

The serving module (`deploy/model_serving.py`) provides:

- **Model Loading**: Load trained models from registry (with caching)
- **Batch Prediction**: Process multiple records with error handling
- **Prediction Explanations**: Optional SHAP explanations per prediction
- **Performance Snapshots**: Compare current vs. baseline metrics

```python
from deploy.model_serving import ModelLoader, Predictor

loader = ModelLoader()
predictor = Predictor(loader)

# Sales forecast
forecast = predictor.predict_sales(periods=30)

# Churn prediction
features = pd.DataFrame({...})
results = predictor.predict_churn(features, return_shap=True)
```

## Model Monitoring

The monitoring module (`deploy/model_monitor.py`) provides:

| Capability | Method | Alert Threshold |
|-----------|--------|----------------|
| Feature Drift | PSI, KS-test | PSI > 0.2, KS > 0.1 |
| Prediction Drift | PSI, KS-test | PSI > 0.2, p < 0.05 |
| Performance Decay | Trend tracking | > 20% degradation |

```python
from deploy.model_monitor import FeatureDriftDetector, PerformanceTracker

# Detect feature drift
detector = FeatureDriftDetector(psi_threshold=0.2)
detector.fit_reference(training_features)
drift_metrics = detector.detect_drift(production_features)

# Track performance
tracker = PerformanceTracker("churn_prediction")
tracker.log_snapshot(snapshot)
```

## Getting Started

### Prerequisites

- Python 3.12+
- pip

### Installation

```bash
cd 06-machine-learning
pip install -r requirements.txt
```

### Train All Models

```bash
python -m models.train_all
```

This will:
1. Train the sales forecasting model (Prophet)
2. Train the churn prediction model (XGBoost + GridSearchCV)
3. Train the demand forecasting model (Prophet + ARIMA ensemble)
4. Log experiments to `experiments/experiments.csv`
5. Save models to `models/artifacts/registry.json`

### Train Individual Models

```bash
python -m models.sales_forecast
python -m models.churn_prediction
python -m models.demand_forecast
```

### Run Tests

```bash
pytest tests/ -v
```

### Run Notebooks

```bash
jupyter notebook notebooks/
```

## Reproducibility

All models use a fixed random seed (`RANDOM_SEED = 42`) set at module level.
Synthetic data generation, train/test splits, and model initialization are all seeded.

Results may vary slightly across platforms due to floating-point arithmetic
differences in underlying libraries.

## Deployment Guide

### Local Serving

```python
from deploy.model_serving import batch_predict
import pandas as pd

# Batch prediction
input_data = pd.read_csv("new_customers.csv")
results = batch_predict("churn_prediction", input_data)
print(f"Processed {results.success_count}/{results.total_count} records")
```

### Model Registry

The local model registry (`models/artifacts/registry.json`) tracks:

```json
[
  {
    "model_name": "churn_prediction",
    "version": "20250101_120000_churn",
    "metrics": {"roc_auc": 0.9234, "f1": 0.7821},
    "path": "models/artifacts/churn_prediction.pkl",
    "status": "active"
  }
]
```

### Monitoring Setup

```python
from deploy.model_monitor import MonitoringDashboard

dashboard = MonitoringDashboard("churn_prediction")
report = dashboard.generate_report()
print(report["health_status"])
```

## Cloud Migration Path

This local implementation maps to Google Cloud services:

| Local Component | GCP Equivalent |
|----------------|---------------|
| Feature Store | Vertex AI Feature Store |
| Model Training | Vertex AI Training |
| Model Registry | Vertex AI Model Registry |
| Batch Prediction | Vertex AI Batch Prediction |
| Model Monitoring | Vertex AI Model Monitoring |
| Experiment Tracking | Vertex AI Experiments |
| Notebooks | Vertex AI Workbench |

## License

Portfolio project — educational use.
