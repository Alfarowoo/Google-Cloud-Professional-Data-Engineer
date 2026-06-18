"""
ML Schema Definitions for Model Serving and Monitoring.

Defines structured schemas for:
  - Feature schemas (types, ranges, defaults)
  - Prediction schemas
  - Monitoring schemas

All classes use dataclasses for clean serialization and validation.
"""

from dataclasses import dataclass, field, asdict
from typing import Any
import json
from datetime import datetime


# ──────────────────────────────────────────────
# Feature Schema
# ──────────────────────────────────────────────

@dataclass
class FeatureSchema:
    """Schema definition for a single feature."""
    name: str
    dtype: str  # float, int, bool, str
    description: str
    min_value: float | None = None
    max_value: float | None = None
    default: Any = None
    nullable: bool = False
    expected_null_rate: float = 0.0
    category: str = "unknown"  # numeric, categorical, datetime, text
    source: str = "unknown"    # raw, engineered, external


FEATURE_REGISTRY: dict[str, FeatureSchema] = {
    # ── Date features ──
    "day_of_week": FeatureSchema(
        name="day_of_week", dtype="int", description="Day of week (0=Monday, 6=Sunday)",
        min_value=0.0, max_value=6.0, default=0, category="numeric", source="engineered",
    ),
    "month": FeatureSchema(
        name="month", dtype="int", description="Calendar month (1-12)",
        min_value=1.0, max_value=12.0, default=1, category="numeric", source="engineered",
    ),
    "quarter": FeatureSchema(
        name="quarter", dtype="int", description="Calendar quarter (1-4)",
        min_value=1.0, max_value=4.0, default=1, category="numeric", source="engineered",
    ),
    "is_holiday": FeatureSchema(
        name="is_holiday", dtype="bool", description="Flag indicating a holiday",
        default=False, category="categorical", source="engineered",
    ),
    "season": FeatureSchema(
        name="season", dtype="str", description="Season name (spring/summer/fall/winter)",
        default="spring", category="categorical", source="engineered",
    ),

    # ── Customer features ──
    "tenure_days": FeatureSchema(
        name="tenure_days", dtype="float", description="Customer tenure in days",
        min_value=0.0, default=0.0, category="numeric", source="engineered",
    ),
    "avg_order_value": FeatureSchema(
        name="avg_order_value", dtype="float", description="Average order value",
        min_value=0.0, default=0.0, category="numeric", source="engineered",
    ),
    "purchase_frequency": FeatureSchema(
        name="purchase_frequency", dtype="float", description="Orders per month",
        min_value=0.0, default=0.0, category="numeric", source="engineered",
    ),
    "recency_days": FeatureSchema(
        name="recency_days", dtype="float", description="Days since last purchase",
        min_value=0.0, default=999.0, category="numeric", source="engineered",
    ),
    "total_spend": FeatureSchema(
        name="total_spend", dtype="float", description="Total customer spend",
        min_value=0.0, default=0.0, category="numeric", source="engineered",
    ),
    "support_tickets": FeatureSchema(
        name="support_tickets", dtype="int", description="Number of support tickets",
        min_value=0.0, default=0, category="numeric", source="engineered",
    ),
    "payment_defaults": FeatureSchema(
        name="payment_defaults", dtype="int", description="Number of payment defaults",
        min_value=0.0, default=0, category="numeric", source="engineered",
    ),

    # ── Product features ──
    "product_category": FeatureSchema(
        name="product_category", dtype="str", description="Product category",
        default="unknown", category="categorical", source="raw",
    ),
    "price_tier": FeatureSchema(
        name="price_tier", dtype="str", description="Price tier (budget/mid/premium)",
        default="mid", category="categorical", source="engineered",
    ),
    "sku_seasonality": FeatureSchema(
        name="sku_seasonality", dtype="float", description="Seasonality coefficient for SKU",
        min_value=-2.0, max_value=2.0, default=0.0, category="numeric", source="engineered",
    ),

    # ── Rolling window features ──
    "sales_7d_avg": FeatureSchema(
        name="sales_7d_avg", dtype="float", description="Rolling 7-day average sales",
        min_value=0.0, default=0.0, category="numeric", source="engineered",
    ),
    "sales_30d_avg": FeatureSchema(
        name="sales_30d_avg", dtype="float", description="Rolling 30-day average sales",
        min_value=0.0, default=0.0, category="numeric", source="engineered",
    ),
    "sales_90d_avg": FeatureSchema(
        name="sales_90d_avg", dtype="float", description="Rolling 90-day average sales",
        min_value=0.0, default=0.0, category="numeric", source="engineered",
    ),
}


# ──────────────────────────────────────────────
# Prediction Schema
# ──────────────────────────────────────────────

@dataclass
class PredictionResult:
    """Schema for a single prediction result."""
    model_name: str
    model_version: str
    prediction_id: str
    input_features: dict[str, Any]
    prediction: float
    prediction_label: str | None = None  # classification label
    probability: float | None = None     # classification probability
    confidence_interval_lower: float | None = None
    confidence_interval_upper: float | None = None
    shap_values: dict[str, float] | None = None
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str)


@dataclass
class BatchPredictionResult:
    """Schema for batch prediction results."""
    model_name: str
    model_version: str
    predictions: list[PredictionResult]
    batch_id: str
    total_count: int
    success_count: int
    error_count: int
    execution_time_seconds: float
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return asdict(self)


# ──────────────────────────────────────────────
# Monitoring Schema
# ──────────────────────────────────────────────

@dataclass
class DriftMetric:
    """Schema for a single drift metric."""
    metric_name: str    # psi, ks_statistic, earth_movers_distance
    feature_name: str
    value: float
    threshold: float
    alert_triggered: bool
    timestamp: str


@dataclass
class ModelPerformanceSnapshot:
    """Schema for a model performance snapshot."""
    model_name: str
    model_version: str
    metric_name: str      # mae, rmse, mape, auc_roc, f1, precision, recall
    metric_value: float
    baseline_value: float
    drift_percentage: float
    alert_triggered: bool
    sample_count: int
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return asdict(self)


# ──────────────────────────────────────────────
# Model Card Schema
# ──────────────────────────────────────────────

@dataclass
class ModelCard:
    """Schema for a model card."""
    model_name: str
    version: str
    model_type: str
    description: str
    training_date: str
    framework: str
    performance_metrics: dict[str, float]
    features: list[str]
    target: str
    limitations: list[str]
    intended_use: str
    hyperparameters: dict[str, Any]
    fairness_considerations: str = "Not assessed"

    def to_dict(self) -> dict:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            f"# Model Card: {self.model_name} v{self.version}",
            "",
            f"**Type:** {self.model_type}",
            f"**Framework:** {self.framework}",
            f"**Training Date:** {self.training_date}",
            "",
            "## Description",
            self.description,
            "",
            "## Performance",
        ]
        for k, v in self.performance_metrics.items():
            lines.append(f"- {k}: {v:.4f}")
        lines.append("")
        lines.append("## Features")
        for f in self.features:
            lines.append(f"- {f}")
        lines.append("")
        lines.append("## Hyperparameters")
        for k, v in self.hyperparameters.items():
            lines.append(f"- {k}: {v}")
        lines.append("")
        lines.append("## Limitations")
        for l in self.limitations:
            lines.append(f"- {l}")
        lines.append("")
        lines.append("## Intended Use")
        lines.append(self.intended_use)
        return "\n".join(lines)
