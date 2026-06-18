"""
Model Serving Module.

Provides functionality for:
  - Loading trained models from the model registry
  - Batch prediction on new data
  - Prediction explanation (SHAP)
  - Model performance monitoring

Simulates a production serving layer (e.g., Vertex AI Prediction, Sagemaker).
"""

import json
import time
import uuid
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime
from typing import Any

from deploy.schema import (
    PredictionResult,
    BatchPredictionResult,
    ModelPerformanceSnapshot,
)


BASE_DIR = Path(__file__).parent.parent
MODEL_DIR = BASE_DIR / "models" / "artifacts"


# ──────────────────────────────────────────────
# Model Loader
# ──────────────────────────────────────────────

class ModelLoader:
    """
    Load and cache trained models from the local registry.

    Supports sales_forecast (Prophet), churn_prediction (XGBoost),
    and demand_forecast (ensemble results JSON).
    """

    def __init__(self, model_dir: str | Path | None = None):
        self.model_dir = Path(model_dir) if model_dir else MODEL_DIR
        self._cache: dict[str, Any] = {}

    def list_available_models(self) -> list[dict]:
        """List all models in the registry."""
        registry_path = self.model_dir / "registry.json"
        if not registry_path.exists():
            return []
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        return registry

    def load_model(self, model_name: str, version: str | None = None) -> Any:
        """
        Load a model by name, optionally at a specific version.

        Parameters
        ----------
        model_name : str
            One of: 'sales_forecast', 'churn_prediction', 'demand_forecast'.
        version : str, optional
            Specific version/run_id to load. Loads latest if None.

        Returns
        -------
        The loaded model object.
        """
        cache_key = f"{model_name}:{version or 'latest'}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        # Load from registry
        registry = self.list_available_models()
        candidates = [m for m in registry if m["model_name"] == model_name]

        if not candidates:
            raise FileNotFoundError(f"No model '{model_name}' found in registry")

        if version:
            matches = [m for m in candidates if m["version"] == version]
            if not matches:
                raise FileNotFoundError(f"Model '{model_name}' version '{version}' not found")
            entry = matches[-1]
        else:
            # Latest by registration time
            entry = sorted(candidates, key=lambda x: x["registered_at"])[-1]

        # Load the pickled model
        import joblib
        model_path = Path(entry["path"])
        if not model_path.exists():
            # Try relative to model_dir
            model_path = self.model_dir / entry["path"]
        if not model_path.exists():
            raise FileNotFoundError(f"Model file not found: {entry['path']}")

        model = joblib.load(model_path)
        self._cache[cache_key] = model
        return model

    def clear_cache(self) -> None:
        """Clear the model cache."""
        self._cache.clear()


# ──────────────────────────────────────────────
# Predictor
# ──────────────────────────────────────────────

class Predictor:
    """
    Make predictions using loaded models.

    Supports sales forecasting (Prophet), churn prediction (XGBoost),
    and demand forecasting (ensemble).
    """

    def __init__(self, loader: ModelLoader | None = None):
        self.loader = loader or ModelLoader()

    def predict_sales(
        self,
        periods: int = 30,
        include_history: bool = True,
    ) -> pd.DataFrame:
        """
        Generate sales forecast using the trained Prophet model.

        Parameters
        ----------
        periods : int
            Number of future days to forecast.
        include_history : bool
            Include historical fitted values.

        Returns
        -------
        pd.DataFrame with ds, yhat, yhat_lower, yhat_upper.
        """
        model = self.loader.load_model("sales_forecast")
        future = model.make_future_dataframe(periods=periods, include_history=include_history)
        forecast = model.predict(future)
        return forecast[["ds", "yhat", "yhat_lower", "yhat_upper"]]

    def predict_churn(
        self,
        features: pd.DataFrame,
        return_probability: bool = True,
        return_shap: bool = False,
    ) -> pd.DataFrame:
        """
        Predict churn for customer feature data.

        Parameters
        ----------
        features : pd.DataFrame
            Customer features (must match training features).
        return_probability : bool
            Include churn probability.
        return_shap : bool
            Include SHAP explanations (slow for large batches).

        Returns
        -------
        pd.DataFrame with predictions.
        """
        model = self.loader.load_model("churn_prediction")

        # Scale features
        scaler = getattr(model, "_scaler", None)
        if scaler is not None:
            X_scaled = scaler.transform(features)
        else:
            X_scaled = features.values

        # Predict
        preds = model.predict(X_scaled)
        results = pd.DataFrame({"prediction": preds, "churned": preds == 1})

        if return_probability:
            proba = model.predict_proba(X_scaled)[:, 1]
            results["churn_probability"] = proba

        # SHAP
        if return_shap:
            try:
                import shap
                explainer = shap.TreeExplainer(model)
                shap_values = explainer.shap_values(X_scaled)
                feature_names = getattr(model, "_feature_names", list(features.columns))

                if isinstance(shap_values, list):
                    # For multi-class, take the positive class
                    shap_vals = shap_values[1] if len(shap_values) > 1 else shap_values[0]
                else:
                    shap_vals = shap_values

                shap_summary = []
                for i in range(min(len(features), 10)):  # Limit to 10 samples
                    shaps = dict(zip(feature_names, shap_vals[i]))
                    shap_summary.append(shaps)
                results["shap_values"] = shap_summary
            except ImportError:
                print("SHAP not available. Skipping explanations.")

        return results

    def predict_demand(
        self,
        sku: str | None = None,
    ) -> dict:
        """
        Get demand forecast results for SKU(s).

        Parameters
        ----------
        sku : str, optional
            Specific SKU to query. Returns all if None.

        Returns
        -------
        dict of SKU forecast results.
        """
        results_path = MODEL_DIR / "demand_forecast_results.json"
        if not results_path.exists():
            raise FileNotFoundError("No demand forecast results found. Run demand_forecast first.")

        results = json.loads(results_path.read_text(encoding="utf-8"))

        if sku:
            matches = [r for r in results if r["sku"] == sku]
            if not matches:
                raise ValueError(f"SKU '{sku}' not found in forecast results")
            return matches[0]

        return results


# ──────────────────────────────────────────────
# Batch Prediction
# ──────────────────────────────────────────────

def batch_predict(
    model_name: str,
    input_data: pd.DataFrame,
    model_version: str | None = None,
    include_shap: bool = False,
) -> BatchPredictionResult:
    """
    Run batch prediction for a given model.

    Parameters
    ----------
    model_name : str
        Model to use for predictions.
    input_data : pd.DataFrame
        Input features.
    model_version : str, optional
        Specific model version.
    include_shap : bool
        Include SHAP explanations.

    Returns
    -------
    BatchPredictionResult with all predictions.
    """
    loader = ModelLoader()
    predictor = Predictor(loader)
    batch_id = str(uuid.uuid4())
    start_time = time.time()
    predictions: list[PredictionResult] = []
    errors = 0

    for idx, (_, row) in enumerate(input_data.iterrows()):
        try:
            if model_name == "sales_forecast":
                result = predictor.predict_sales(periods=1, include_history=False)
                pred_value = float(result["yhat"].iloc[-1])
                pred_label = None
                prob = None
            elif model_name == "churn_prediction":
                features_df = pd.DataFrame([row.to_dict()])
                result = predictor.predict_churn(
                    features_df, return_probability=True, return_shap=include_shap,
                )
                pred_value = float(result["churn_probability"].iloc[0])
                pred_label = "churned" if result["churned"].iloc[0] else "active"
                prob = pred_value
            else:
                pred_value = 0.0
                pred_label = None
                prob = None

            predictions.append(PredictionResult(
                model_name=model_name,
                model_version=model_version or "latest",
                prediction_id=str(uuid.uuid4()),
                input_features=row.to_dict(),
                prediction=pred_value,
                prediction_label=pred_label,
                probability=prob,
            ))
        except Exception:
            errors += 1

    elapsed = time.time() - start_time
    return BatchPredictionResult(
        model_name=model_name,
        model_version=model_version or "latest",
        predictions=predictions,
        batch_id=batch_id,
        total_count=len(input_data),
        success_count=len(predictions) - errors,
        error_count=errors,
        execution_time_seconds=round(elapsed, 3),
    )


# ──────────────────────────────────────────────
# Performance Monitoring
# ──────────────────────────────────────────────

def compute_performance_snapshot(
    model_name: str,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    baseline_metrics: dict[str, float] | None = None,
) -> ModelPerformanceSnapshot:
    """
    Compute a performance snapshot and compare against baseline.

    Parameters
    ----------
    model_name : str
        Model name.
    y_true : np.ndarray
        Ground truth values.
    y_pred : np.ndarray
        Predicted values.
    baseline_metrics : dict, optional
        Baseline performance metrics for comparison.

    Returns
    -------
    ModelPerformanceSnapshot with drift/decay assessment.
    """
    from sklearn.metrics import mean_absolute_error, mean_squared_error

    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))

    if baseline_metrics:
        baseline_mae = baseline_metrics.get("mae", mae)
        drift_pct = ((mae - baseline_mae) / (baseline_mae + 1e-8)) * 100
    else:
        baseline_mae = mae
        drift_pct = 0.0

    alert = abs(drift_pct) > 20.0  # Alert if >20% degradation

    return ModelPerformanceSnapshot(
        model_name=model_name,
        model_version="latest",
        metric_name="mae",
        metric_value=mae,
        baseline_value=baseline_mae,
        drift_percentage=round(drift_pct, 2),
        alert_triggered=alert,
        sample_count=len(y_true),
    )
