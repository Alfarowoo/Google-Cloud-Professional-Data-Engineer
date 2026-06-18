"""
Demand Forecasting Model — ARIMA + Prophet Ensemble.

Generates SKU-level sales data (100 products, 2+ years), trains an ensemble
of Prophet and ARIMA models, calculates safety stock at 95% service level,
and provides inventory optimization recommendations.

Business context: Supply chain planning, inventory management, procurement.
"""

import random
import json
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta

from prophet import Prophet
from statsmodels.tsa.arima.model import ARIMA
from sklearn.metrics import mean_absolute_error, mean_squared_error

import warnings
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)


RANDOM_SEED = 42
random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)

MODEL_DIR = Path(__file__).parent.parent / "models" / "artifacts"
MODEL_DIR.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────
# 1. SKU-Level Data Generation
# ──────────────────────────────────────────────

SKU_CATEGORIES = {
    "Electronics": {"base_demand": (50, 300), "seasonal_amp": (10, 50), "trend": (-0.02, 0.05)},
    "Clothing": {"base_demand": (100, 500), "seasonal_amp": (30, 80), "trend": (0.01, 0.03)},
    "Food & Beverage": {"base_demand": (200, 800), "seasonal_amp": (40, 100), "trend": (0.01, 0.04)},
    "Home & Garden": {"base_demand": (30, 200), "seasonal_amp": (15, 60), "trend": (-0.01, 0.02)},
    "Sports": {"base_demand": (50, 250), "seasonal_amp": (20, 70), "trend": (0.0, 0.03)},
}


def generate_sku_data(
    n_products: int = 100,
    start_date: str = "2022-01-01",
    end_date: str = "2024-06-30",
    lead_time_days: int = 14,
    service_level: float = 0.95,
) -> pd.DataFrame:
    """
    Generate synthetic daily SKU-level demand data.

    Parameters
    ----------
    n_products : int
        Number of SKUs to generate.
    start_date, end_date : str
        Date range.
    lead_time_days : int
        Supplier lead time (used later for safety stock).
    service_level : float
        Target service level for safety stock calculation.

    Returns
    -------
    pd.DataFrame with daily demand per SKU.
    """
    categories = list(SKU_CATEGORIES.keys())
    dates = pd.date_range(start=start_date, end=end_date, freq="D")
    all_data = []

    for sku_id in range(1, n_products + 1):
        cat = np.random.choice(categories)
        cat_config = SKU_CATEGORIES[cat]

        base = np.random.uniform(*cat_config["base_demand"])
        seasonal_amp = np.random.uniform(*cat_config["seasonal_amp"])
        trend_coeff = np.random.uniform(*cat_config["trend"])
        noise_scale = base * 0.15

        # Random phase shift for seasonality
        phase_shift = np.random.uniform(0, 2 * np.pi)

        sku_name = f"SKU_{sku_id:04d}"

        for i, dt in enumerate(dates):
            t = i / 365.0
            # Trend
            trend = trend_coeff * i
            # Yearly seasonality
            seasonal = seasonal_amp * np.sin(2 * np.pi * t + phase_shift)
            # Weekly pattern
            dow = dt.dayofweek
            weekly_pattern = {0: -0.1, 1: -0.05, 2: 0, 3: 0, 4: 0.05, 5: 0.15, 6: 0.1}
            weekly = base * weekly_pattern.get(dow, 0)
            # Holiday boost
            holiday_boost = 0.0
            if dt.month == 12 and 15 <= dt.day <= 31:
                holiday_boost = base * 0.4
            elif dt.month == 11 and dt.day >= 20:
                holiday_boost = base * 0.3
            # Noise
            noise = np.random.normal(0, noise_scale)
            # Demand
            demand = max(0, base + trend + seasonal + weekly + holiday_boost + noise)

            all_data.append({
                "sku": sku_name,
                "category": cat,
                "ds": dt,
                "y": demand,
            })

    df = pd.DataFrame(all_data)
    print(f"  Generated {n_products} SKUs across {len(dates)} days")
    print(f"  Categories: {df['category'].value_counts().to_dict()}")

    return df


# ──────────────────────────────────────────────
# 2. ARIMA Model
# ──────────────────────────────────────────────

def train_arima(
    series: pd.Series,
    order: tuple = (1, 1, 1),
    seasonal_order: tuple | None = (1, 1, 1, 7),  # weekly seasonality
    forecast_steps: int = 30,
) -> tuple[ARIMA | None, np.ndarray | None]:
    """
    Train an ARIMA model on a time series.

    Parameters
    ----------
    series : pd.Series
        Time series data.
    order : tuple
        ARIMA order (p, d, q).
    seasonal_order : tuple or None
        Seasonal order (P, D, Q, s) for SARIMA.
    forecast_steps : int
        Number of steps to forecast.

    Returns
    -------
    (fitted model, forecast array) or (None, None) on failure.
    """
    try:
        if seasonal_order:
            from statsmodels.tsa.statespace.sarimax import SARIMAX
            model = SARIMAX(
                series,
                order=order,
                seasonal_order=seasonal_order,
                enforce_stationarity=False,
                enforce_invertibility=False,
            )
        else:
            model = ARIMA(series, order=order)

        fitted = model.fit(method_kwargs={"disp": False}, low_memory=True)
        forecast = fitted.forecast(steps=forecast_steps)
        return fitted, forecast.values

    except Exception as e:
        return None, None


# ──────────────────────────────────────────────
# 3. Prophet Model
# ──────────────────────────────────────────────

def train_prophet_sku(
    df_sku: pd.DataFrame,
    forecast_days: int = 30,
) -> tuple[Prophet | None, pd.DataFrame | None]:
    """
    Train a Prophet model for a single SKU.

    Parameters
    ----------
    df_sku : pd.DataFrame
        SKU data with 'ds' and 'y' columns.
    forecast_days : int
        Forecast horizon.

    Returns
    -------
    (model, forecast) or (None, None) on failure.
    """
    try:
        model = Prophet(
            yearly_seasonality=True,
            weekly_seasonality=True,
            daily_seasonality=False,
            seasonality_mode="additive",
            interval_width=0.95,
        )
        model.fit(df_sku)
        future = model.make_future_dataframe(periods=forecast_days)
        forecast = model.predict(future)
        return model, forecast
    except Exception as e:
        return None, None


# ──────────────────────────────────────────────
# 4. Ensemble Forecast
# ──────────────────────────────────────────────

def ensemble_forecast(
    prophet_forecast: np.ndarray | None,
    arima_forecast: np.ndarray | None,
    weights: tuple[float, float] = (0.6, 0.4),
) -> np.ndarray:
    """
    Combine Prophet and ARIMA forecasts using weighted averaging.

    Parameters
    ----------
    prophet_forecast : array or None
        Prophet forecast values.
    arima_forecast : array or None
        ARIMA forecast values.
    weights : tuple
        (prophet_weight, arima_weight).

    Returns
    -------
    Ensemble forecast array.
    """
    if prophet_forecast is None and arima_forecast is None:
        return np.array([])

    if prophet_forecast is None:
        return arima_forecast

    if arima_forecast is None:
        return prophet_forecast

    min_len = min(len(prophet_forecast), len(arima_forecast))
    w_prophet, w_arima = weights
    w_sum = w_prophet + w_arima

    return (w_prophet / w_sum) * prophet_forecast[:min_len] + (w_arima / w_sum) * arima_forecast[:min_len]


# ──────────────────────────────────────────────
# 5. Safety Stock Calculation
# ──────────────────────────────────────────────

def calculate_safety_stock(
    forecast: np.ndarray,
    historical_errors: np.ndarray | None = None,
    lead_time_days: int = 14,
    service_level: float = 0.95,
    forecast_errors: np.ndarray | None = None,
) -> dict:
    """
    Calculate safety stock based on demand variability and desired service level.

    Uses the formula:
        Safety Stock = Z * σ_d * √L

    Where:
        Z = z-score for service level (1.645 for 95%)
        σ_d = standard deviation of demand / forecast error
        L = lead time in days

    Parameters
    ----------
    forecast : np.ndarray
        Forecasted demand.
    historical_errors : np.ndarray, optional
        Historical forecast errors.
    lead_time_days : int
        Lead time in days.
    service_level : float
        Desired service level (e.g., 0.95).
    forecast_errors : np.ndarray, optional
        Direct forecast error array.

    Returns
    -------
    dict with safety_stock, reorder_point, z_score, and demand_std.
    """
    from scipy import stats

    z_score = stats.norm.ppf(service_level)

    if forecast_errors is not None:
        demand_std = np.std(forecast_errors)
    elif historical_errors is not None:
        demand_std = np.std(historical_errors)
    else:
        # Use forecast variability as proxy
        demand_std = np.std(forecast) if len(forecast) > 1 else forecast[0] * 0.2

    safety_stock = z_score * demand_std * np.sqrt(lead_time_days)
    avg_demand_lt = np.mean(forecast) * (lead_time_days / 30.0)  # avg demand during lead time
    reorder_point = avg_demand_lt + safety_stock

    return {
        "safety_stock": float(max(0, safety_stock)),
        "reorder_point": float(max(0, reorder_point)),
        "z_score": float(z_score),
        "demand_std": float(demand_std),
        "lead_time_days": lead_time_days,
        "service_level": service_level,
        "avg_demand_during_lead_time": float(avg_demand_lt),
    }


# ──────────────────────────────────────────────
# 6. Full SKU Forecasting Pipeline
# ──────────────────────────────────────────────

def forecast_single_sku(
    df_sku: pd.DataFrame,
    forecast_days: int = 30,
    lead_time_days: int = 14,
    service_level: float = 0.95,
    ensemble_weights: tuple[float, float] = (0.6, 0.4),
) -> dict:
    """
    Run the full forecasting pipeline for a single SKU.

    Parameters
    ----------
    df_sku : pd.DataFrame
        SKU data with 'ds' and 'y' columns.
    forecast_days : int
        Forecast horizon.
    lead_time_days : int
        Supplier lead time.
    service_level : float
        Target service level.
    ensemble_weights : tuple
        Prophet and ARIMA weights.

    Returns
    -------
    dict with forecast results and safety stock.
    """
    sku_name = df_sku["sku"].iloc[0] if "sku" in df_sku.columns else "unknown"
    series = df_sku.set_index("ds")["y"]

    # Train Prophet
    prophet_model, prophet_forecast_df = train_prophet_sku(
        df_sku[["ds", "y"]], forecast_days=forecast_days,
    )
    prophet_pred = (
        prophet_forecast_df[prophet_forecast_df["ds"] > df_sku["ds"].max()]["yhat"].values
        if prophet_forecast_df is not None else None
    )

    # Train ARIMA
    arima_model, arima_pred = train_arima(
        series, order=(1, 1, 1), seasonal_order=(1, 1, 1, 7),
        forecast_steps=forecast_days,
    )

    # Ensemble
    ensemble_pred = ensemble_forecast(prophet_pred, arima_pred, weights=ensemble_weights)

    # Safety stock
    # Use forecast errors from training period
    historical_errors = None
    if prophet_forecast_df is not None:
        # In-sample residuals
        merged = df_sku.merge(
            prophet_forecast_df[["ds", "yhat"]], on="ds", how="inner",
        )
        if len(merged) > 1:
            historical_errors = (merged["y"] - merged["yhat"]).values

    safety_stock = calculate_safety_stock(
        forecast=ensemble_pred if len(ensemble_pred) > 0 else prophet_pred or arima_pred or np.array([0]),
        historical_errors=historical_errors,
        lead_time_days=lead_time_days,
        service_level=service_level,
    )

    # Evaluation (on last 30 days if enough data)
    eval_metrics = {}
    if len(df_sku) > 60:
        train_df = df_sku.iloc[:-30]
        test_df = df_sku.iloc[-30:]

        _, test_forecast_df = train_prophet_sku(train_df[["ds", "y"]], forecast_days=30)
        if test_forecast_df is not None:
            test_fc = test_forecast_df[test_forecast_df["ds"] > train_df["ds"].max()]["yhat"].values
            if len(test_fc) == len(test_df):
                y_true = test_df["y"].values
                eval_metrics = {
                    "mae": float(mean_absolute_error(y_true, test_fc)),
                    "rmse": float(np.sqrt(mean_squared_error(y_true, test_fc))),
                    "mape": float(np.mean(np.abs((y_true - test_fc) / (y_true + 1e-8)) * 100)),
                }

    return {
        "sku": sku_name,
        "category": df_sku["category"].iloc[0] if "category" in df_sku.columns else "unknown",
        "prophet_forecast": prophet_pred.tolist() if prophet_pred is not None else None,
        "arima_forecast": arima_pred.tolist() if arima_pred is not None else None,
        "ensemble_forecast": ensemble_pred.tolist() if len(ensemble_pred) > 0 else None,
        "safety_stock": safety_stock,
        "eval_metrics": eval_metrics,
        "forecast_dates": (
            prophet_forecast_df[prophet_forecast_df["ds"] > df_sku["ds"].max()]["ds"]
            .dt.strftime("%Y-%m-%d").tolist()
            if prophet_forecast_df is not None else []
        ),
    }


# ──────────────────────────────────────────────
# 7. Model Serialization
# ──────────────────────────────────────────────

def save_demand_model(
    results: list[dict],
    name: str = "demand_forecast",
) -> Path:
    """Save demand forecast results as JSON."""
    serializable = []
    for r in results:
        sr = {k: v for k, v in r.items() if k != "model"}
        # Convert numpy types
        for key in sr:
            if isinstance(sr[key], (np.floating,)):
                sr[key] = float(sr[key])
            elif isinstance(sr[key], (np.integer,)):
                sr[key] = int(sr[key])
            elif isinstance(sr[key], dict):
                sr[key] = {
                    k2: float(v2) if isinstance(v2, (np.floating, np.integer)) else v2
                    for k2, v2 in sr[key].items()
                }
        serializable.append(sr)

    results_path = MODEL_DIR / f"{name}_results.json"
    results_path.write_text(json.dumps(serializable, indent=2, default=str), encoding="utf-8")

    return results_path


# ──────────────────────────────────────────────
# 8. Inventory Recommendations
# ──────────────────────────────────────────────

def generate_inventory_recommendations(results: list[dict]) -> pd.DataFrame:
    """
    Generate inventory optimization recommendations from forecast results.

    Parameters
    ----------
    results : list of dict
        Forecast results per SKU.

    Returns
    -------
    pd.DataFrame with recommendations per SKU.
    """
    recs = []
    for r in results:
        ss = r.get("safety_stock", {})
        avg_forecast = np.mean(r.get("ensemble_forecast") or r.get("prophet_forecast") or [0])
        total_stock_needed = ss.get("safety_stock", 0) + ss.get("avg_demand_during_lead_time", 0)

        # Risk level
        if ss.get("demand_std", 0) > 0:
            cv = ss["demand_std"] / (avg_forecast + 1e-8)  # coefficient of variation
        else:
            cv = 0

        if cv < 0.3:
            risk = "Low"
            strategy = "Just-in-Time"
        elif cv < 0.7:
            risk = "Medium"
            strategy = "Buffer Stock"
        else:
            risk = "High"
            strategy = "Safety Stock Priority"

        recs.append({
            "sku": r["sku"],
            "category": r["category"],
            "avg_forecast": round(avg_forecast, 1),
            "safety_stock": round(ss.get("safety_stock", 0), 1),
            "reorder_point": round(ss.get("reorder_point", 0), 1),
            "total_stock_needed": round(total_stock_needed, 1),
            "demand_variability": round(ss.get("demand_std", 0), 1),
            "coefficient_of_variation": round(cv, 3),
            "risk_level": risk,
            "inventory_strategy": strategy,
            "service_level": ss.get("service_level", 0.95),
        })

    return pd.DataFrame(recs)


# ──────────────────────────────────────────────
# 9. Main Entry Point
# ──────────────────────────────────────────────

def main(
    n_products: int = 100,
    forecast_days: int = 30,
    lead_time_days: int = 14,
    service_level: float = 0.95,
    n_sample_skus: int = 5,  # Full forecast for a subset, quick for demo
    save: bool = True,
) -> dict:
    """
    Run the full demand forecasting pipeline.

    Parameters
    ----------
    n_products : int
        Number of SKUs.
    forecast_days : int
        Forecast horizon.
    lead_time_days : int
        Lead time.
    service_level : float
        Service level target.
    n_sample_skus : int
        Number of SKUs to do full ensemble forecast on.
    save : bool
        Save results.

    Returns
    -------
    dict with results, recommendations, summary stats.
    """
    print("=" * 60)
    print("DEMAND FORECASTING — Prophet + ARIMA Ensemble")
    print("=" * 60)

    # Step 1: Generate data
    print(f"\n[1/4] Generating {n_products} SKU demand data...")
    df = generate_sku_data(n_products=n_products)
    print(f"  Total records: {len(df):,}")

    # Step 2: Train models on sampled SKUs
    print(f"\n[2/4] Forecasting {n_sample_skus} sample SKUs...")
    skus = df["sku"].unique()
    sample_skus = np.random.choice(skus, size=min(n_sample_skus, len(skus)), replace=False)

    results = []
    for sku_name in sample_skus:
        df_sku = df[df["sku"] == sku_name].sort_values("ds")
        print(f"  → {sku_name} ({df_sku['category'].iloc[0]})...", end=" ")

        result = forecast_single_sku(
            df_sku, forecast_days=forecast_days,
            lead_time_days=lead_time_days, service_level=service_level,
        )
        results.append(result)
        eval_m = result.get("eval_metrics", {})
        if eval_m:
            print(f"MAE={eval_m.get('mae', 0):.1f}, RMSE={eval_m.get('rmse', 0):.1f}")
        else:
            print("Done")

    # Step 3: Generate recommendations
    print(f"\n[3/4] Generating inventory recommendations...")
    recs_df = generate_inventory_recommendations(results)
    risk_counts = recs_df["risk_level"].value_counts().to_dict()
    print(f"  Risk distribution: {risk_counts}")

    # Summary stats
    summary = {
        "n_skus_forecasted": len(results),
        "avg_safety_stock": float(recs_df["safety_stock"].mean()),
        "avg_demand_variability": float(recs_df["demand_variability"].mean()),
        "avg_coefficient_of_variation": float(recs_df["coefficient_of_variation"].mean()),
        "risk_distribution": {str(k): int(v) for k, v in risk_counts.items()},
        "strategy_distribution": dict(recs_df["inventory_strategy"].value_counts()),
    }
    print(f"  Avg safety stock: {summary['avg_safety_stock']:.1f}")
    print(f"  Avg CV: {summary['avg_coefficient_of_variation']:.3f}")

    # Step 4: Save
    if save:
        print(f"\n[4/4] Saving results...")
        model_path = save_demand_model(results)
        print(f"  Results saved to: {model_path}")

    print("\n" + "=" * 60)
    print("DEMAND FORECASTING COMPLETE")
    print("=" * 60)

    return {
        "results": results,
        "recommendations": recs_df.to_dict(orient="records"),
        "summary": summary,
        "model_path": str(model_path) if save else None,
        "type": "demand_forecast",
    }


if __name__ == "__main__":
    main()
