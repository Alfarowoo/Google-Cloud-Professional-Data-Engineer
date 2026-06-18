"""
Model Training Orchestrator.

Runs all three model training pipelines sequentially:
  1. Sales Forecasting (Prophet)
  2. Customer Churn Prediction (XGBoost)
  3. Demand Forecasting (Prophet + ARIMA ensemble)

Provides experiment tracking via local CSV and maintains a model registry
with performance comparisons across runs.
"""

import json
import time
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime


# Import model modules
from models.sales_forecast import main as train_sales
from models.churn_prediction import main as train_churn
from models.demand_forecast import main as train_demand


RANDOM_SEED = 42
np.random.seed(RANDOM_SEED)

BASE_DIR = Path(__file__).parent.parent
EXPERIMENTS_DIR = BASE_DIR / "experiments"
MODEL_REGISTRY_DIR = BASE_DIR / "models" / "artifacts"
EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
MODEL_REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────
# Experiment Tracking
# ──────────────────────────────────────────────

EXPERIMENTS_CSV = EXPERIMENTS_DIR / "experiments.csv"


def log_experiment(
    model_name: str,
    run_id: str,
    metrics: dict,
    run_time_seconds: float,
    status: str = "success",
    notes: str = "",
) -> None:
    """
    Log an experiment run to the local CSV tracking file.

    Parameters
    ----------
    model_name : str
        Name of the model.
    run_id : str
        Unique run identifier.
    metrics : dict
        Evaluation metrics.
    run_time_seconds : float
        Execution time.
    status : str
        'success' or 'failed'.
    notes : str
        Additional notes.
    """
    record = {
        "run_id": run_id,
        "timestamp": datetime.utcnow().isoformat(),
        "model_name": model_name,
        "status": status,
        "run_time_seconds": round(run_time_seconds, 2),
        "notes": notes,
    }

    # Flatten metrics dict into columns
    for k, v in metrics.items():
        if isinstance(v, (int, float, np.floating, np.integer)):
            record[f"metric_{k}"] = round(float(v), 4)
        elif isinstance(v, dict):
            for k2, v2 in v.items():
                if isinstance(v2, (int, float, np.floating, np.integer)):
                    record[f"metric_{k}_{k2}"] = round(float(v2), 4)

    new_row = pd.DataFrame([record])

    if EXPERIMENTS_CSV.exists():
        existing = pd.read_csv(EXPERIMENTS_CSV)
        updated = pd.concat([existing, new_row], ignore_index=True)
    else:
        updated = new_row

    updated.to_csv(EXPERIMENTS_CSV, index=False)
    print(f"  ✓ Experiment logged: {model_name} ({run_id})")


# ──────────────────────────────────────────────
# Model Registry
# ──────────────────────────────────────────────

def update_model_registry(model_name: str, version: str, metrics: dict, path: str) -> None:
    """
    Update the local model registry JSON file.

    Parameters
    ----------
    model_name : str
        Name of the model.
    version : str
        Model version identifier.
    metrics : dict
        Performance metrics.
    path : str
        Filesystem path to the saved model.
    """
    registry_file = MODEL_REGISTRY_DIR / "registry.json"

    entry = {
        "model_name": model_name,
        "version": version,
        "registered_at": datetime.utcnow().isoformat(),
        "metrics": {k: float(v) if isinstance(v, (np.floating,)) else v for k, v in metrics.items()},
        "path": path,
        "status": "active",
    }

    if registry_file.exists():
        registry = json.loads(registry_file.read_text(encoding="utf-8"))
        registry.append(entry)
    else:
        registry = [entry]

    registry_file.write_text(json.dumps(registry, indent=2, default=str), encoding="utf-8")
    print(f"  ✓ Registry updated: {model_name} v{version}")


# ──────────────────────────────────────────────
# Performance Comparison
# ──────────────────────────────────────────────

def generate_comparison_report() -> pd.DataFrame:
    """
    Generate a performance comparison across completed experiments.

    Returns
    -------
    pd.DataFrame with the latest metrics per model.
    """
    if not EXPERIMENTS_CSV.exists():
        return pd.DataFrame()

    df = pd.read_csv(EXPERIMENTS_CSV)
    if df.empty:
        return df

    # Latest run per model
    latest = df.sort_values("timestamp").groupby("model_name").last().reset_index()
    return latest


def print_comparison() -> None:
    """Print a formatted comparison of model performances."""
    report = generate_comparison_report()
    if report.empty:
        print("  No experiments recorded yet.")
        return

    print("\n" + "=" * 60)
    print("MODEL PERFORMANCE COMPARISON")
    print("=" * 60)

    metric_cols = [c for c in report.columns if c.startswith("metric_")]
    for _, row in report.iterrows():
        print(f"\n  {row['model_name']}")
        print(f"    Run ID:   {row['run_id']}")
        print(f"    Time:     {row['run_time_seconds']:.1f}s")
        print(f"    Status:   {row['status']}")
        for col in metric_cols:
            if pd.notna(row[col]):
                metric_name = col.replace("metric_", "")
                print(f"    {metric_name}: {row[col]:.4f}")


# ──────────────────────────────────────────────
# Main Orchestrator
# ──────────────────────────────────────────────

def main(
    train_sales_model: bool = True,
    train_churn_model: bool = True,
    train_demand_model: bool = True,
    save_models: bool = True,
) -> dict:
    """
    Run all model training pipelines.

    Parameters
    ----------
    train_sales_model : bool
        Run sales forecasting training.
    train_churn_model : bool
        Run churn prediction training.
    train_demand_model : bool
        Run demand forecasting training.
    save_models : bool
        Save trained models to disk.

    Returns
    -------
    dict with results from each pipeline.
    """
    print("=" * 70)
    print("  MACHINE LEARNING MODEL TRAINING ORCHESTRATOR")
    print("  Portfolio Project 06: ML Pipeline with MLOps Best Practices")
    print("=" * 70)

    run_id = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    results = {}

    # ── 1. Sales Forecasting ──
    if train_sales_model:
        print("\n" + "-" * 60)
        print("MODEL 1: Sales Forecasting (Prophet)")
        print("-" * 60)
        start = time.time()
        try:
            sales_result = train_sales(save=save_models)
            elapsed = time.time() - start
            log_experiment(
                "sales_forecast", f"{run_id}_sales", sales_result["metrics"], elapsed,
            )
            if save_models and sales_result.get("model_path"):
                update_model_registry(
                    "sales_forecast", run_id, sales_result["metrics"],
                    sales_result["model_path"],
                )
            results["sales_forecast"] = sales_result
        except Exception as e:
            elapsed = time.time() - start
            log_experiment("sales_forecast", f"{run_id}_sales", {}, elapsed, "failed", str(e))
            print(f"  ✗ Sales forecasting failed: {e}")
            results["sales_forecast"] = {"error": str(e)}
    else:
        print("\n  Skipping sales forecasting model.")

    # ── 2. Churn Prediction ──
    if train_churn_model:
        print("\n" + "-" * 60)
        print("MODEL 2: Customer Churn Prediction (XGBoost)")
        print("-" * 60)
        start = time.time()
        try:
            churn_result = train_churn(save=save_models, compute_shap=True)
            elapsed = time.time() - start
            log_experiment(
                "churn_prediction", f"{run_id}_churn", churn_result["metrics"], elapsed,
            )
            if save_models and churn_result.get("model_path"):
                update_model_registry(
                    "churn_prediction", run_id, churn_result["metrics"],
                    churn_result["model_path"],
                )
            results["churn_prediction"] = churn_result
        except Exception as e:
            elapsed = time.time() - start
            log_experiment(
                "churn_prediction", f"{run_id}_churn", {}, elapsed, "failed", str(e),
            )
            print(f"  ✗ Churn prediction failed: {e}")
            results["churn_prediction"] = {"error": str(e)}
    else:
        print("\n  Skipping churn prediction model.")

    # ── 3. Demand Forecasting ──
    if train_demand_model:
        print("\n" + "-" * 60)
        print("MODEL 3: Demand Forecasting (Prophet + ARIMA Ensemble)")
        print("-" * 60)
        start = time.time()
        try:
            demand_result = train_demand(save=save_models)
            elapsed = time.time() - start
            log_experiment(
                "demand_forecast", f"{run_id}_demand",
                demand_result.get("summary", {}), elapsed,
            )
            if save_models and demand_result.get("model_path"):
                update_model_registry(
                    "demand_forecast", run_id, demand_result.get("summary", {}),
                    demand_result["model_path"],
                )
            results["demand_forecast"] = demand_result
        except Exception as e:
            elapsed = time.time() - start
            log_experiment(
                "demand_forecast", f"{run_id}_demand", {}, elapsed, "failed", str(e),
            )
            print(f"  ✗ Demand forecasting failed: {e}")
            results["demand_forecast"] = {"error": str(e)}
    else:
        print("\n  Skipping demand forecasting model.")

    # ── Summary ──
    print("\n" + "=" * 70)
    print("  TRAINING COMPLETE")
    print("=" * 70)

    print_comparison()

    print(f"\n  Experiment log: {EXPERIMENTS_CSV}")
    print(f"  Model registry: {MODEL_REGISTRY_DIR / 'registry.json'}")

    return results


if __name__ == "__main__":
    main()
