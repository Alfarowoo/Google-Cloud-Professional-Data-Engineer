"""
Sales Forecasting Model — Prophet Time Series.

Generates synthetic daily sales data (2+ years), trains a Prophet model,
produces a 90-day forecast with confidence intervals, evaluates performance,
and serializes the trained model.

Business context: Retail demand planning and inventory management.
"""

import random
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from dataclasses import dataclass

from prophet import Prophet
from prophet.diagnostics import cross_validation, performance_metrics
from sklearn.metrics import mean_absolute_error, mean_squared_error

import warnings
warnings.filterwarnings("ignore", category=FutureWarning)


RANDOM_SEED = 42
random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)

MODEL_DIR = Path(__file__).parent.parent / "models" / "artifacts"
MODEL_DIR.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────
# 1. Synthetic Data Generation
# ──────────────────────────────────────────────

def generate_sales_data(
    start_date: str = "2022-01-01",
    end_date: str = "2024-06-30",
    trend: float = 0.003,       # daily trend coefficient
    yearly_amplitude: float = 50.0,
    weekly_amplitude: float = 30.0,
    noise_scale: float = 20.0,
    base_sales: float = 200.0,
    holiday_boost: float = 1.4,
    black_friday_boost: float = 2.5,
) -> pd.DataFrame:
    """
    Generate synthetic daily sales data with trend, seasonality, and holiday effects.

    Parameters
    ----------
    start_date : str
        Start date for data generation.
    end_date : str
        End date for data generation.
    trend : float
        Daily linear trend coefficient.
    yearly_amplitude : float
        Amplitude of yearly seasonality.
    weekly_amplitude : float
        Amplitude of weekly seasonality.
    noise_scale : float
        Standard deviation of Gaussian noise.
    base_sales : float
        Baseline daily sales.
    holiday_boost : float
        Multiplier for holiday periods.
    black_friday_boost : float
        Multiplier for Black Friday week.

    Returns
    -------
    pd.DataFrame with columns: ds (date), y (sales), and metadata columns.
    """
    dates = pd.date_range(start=start_date, end=end_date, freq="D")
    n = len(dates)
    sales = np.zeros(n)

    for i, dt in enumerate(dates):
        t = i / 365.0  # years from start

        # Trend
        trend_component = trend * i

        # Yearly seasonality (sine wave)
        yearly = yearly_amplitude * np.sin(2 * np.pi * t)

        # Weekly seasonality (weekend boost)
        dow = dt.dayofweek  # 0=Monday
        weekly_pattern = {
            0: -15, 1: -10, 2: -5, 3: 0,
            4: 10, 5: 40, 6: 35,
        }
        weekly = weekly_amplitude * (weekly_pattern.get(dow, 0) / 40.0)

        # Holiday effects
        holiday = 0.0
        if dt.month == 12 and dt.day >= 20:
            holiday = holiday_boost * base_sales * 0.3   # Christmas season
        elif dt.month == 11 and 20 <= dt.day <= 30:
            holiday = black_friday_boost * base_sales * 0.5  # Black Friday
        elif dt.month == 2 and dt.day == 14:
            holiday = holiday_boost * base_sales * 0.2

        # Noise
        noise = np.random.normal(0, noise_scale)

        # Combine
        sales[i] = base_sales + trend_component + yearly + weekly + holiday + noise

    # Ensure non-negative
    sales = np.maximum(sales, 0)

    df = pd.DataFrame({
        "ds": dates,
        "y": sales,
    })

    return df


# ──────────────────────────────────────────────
# 2. Add Regressors (Holiday / Special Events)
# ──────────────────────────────────────────────

def add_holiday_regressor(df: pd.DataFrame) -> pd.DataFrame:
    """Add holiday indicator column for Prophet regressor."""
    df = df.copy()
    df["holiday_effect"] = 0.0

    for idx, row in df.iterrows():
        dt = row["ds"]
        if dt.month == 12 and dt.day >= 20:
            df.loc[idx, "holiday_effect"] = 1.0
        elif dt.month == 11 and 20 <= dt.day <= 30:
            df.loc[idx, "holiday_effect"] = 2.0
        elif dt.month == 2 and dt.day == 14:
            df.loc[idx, "holiday_effect"] = 0.8

    return df


# ──────────────────────────────────────────────
# 3. Model Training
# ──────────────────────────────────────────────

def train_prophet_model(
    df: pd.DataFrame,
    forecast_days: int = 90,
    seasonality_mode: str = "additive",
    changepoint_prior_scale: float = 0.05,
    seasonality_prior_scale: float = 10.0,
    weekly_seasonality: bool = True,
    yearly_seasonality: bool = True,
    daily_seasonality: bool = False,
) -> tuple[Prophet, pd.DataFrame, dict]:
    """
    Train a Prophet model and generate forecast.

    Parameters
    ----------
    df : pd.DataFrame
        Training data with 'ds' (date) and 'y' (target) columns.
    forecast_days : int
        Number of days to forecast.
    seasonality_mode : str
        'additive' or 'multiplicative'.
    changepoint_prior_scale : float
        Flexibility of trend changes.
    seasonality_prior_scale : float
        Strength of seasonality.
    weekly_seasonality : bool
        Include weekly seasonality.
    yearly_seasonality : bool
        Include yearly seasonality.

    Returns
    -------
    tuple of (trained Prophet model, forecast DataFrame, metrics dict)
    """
    # Add custom regressor
    df = add_holiday_regressor(df)

    model = Prophet(
        seasonality_mode=seasonality_mode,
        changepoint_prior_scale=changepoint_prior_scale,
        seasonality_prior_scale=seasonality_prior_scale,
        weekly_seasonality=weekly_seasonality,
        yearly_seasonality=yearly_seasonality,
        daily_seasonality=daily_seasonality,
        interval_width=0.95,
    )

    # Add custom regressor for holiday effect
    model.add_regressor("holiday_effect")

    # Fit
    model.fit(df)

    # Create future dataframe
    future = model.make_future_dataframe(periods=forecast_days, include_history=True)
    future["holiday_effect"] = 0.0  # Default; Prophet will use 0 for unknown future

    # Forecast
    forecast = model.predict(future)

    # Evaluation: backtest on last 90 days of training data
    train_df = df.iloc[:-90] if len(df) > 90 else df
    test_df = df.iloc[-90:] if len(df) > 90 else df

    future_test = model.make_future_dataframe(
        periods=len(test_df), include_history=False,
    )
    future_test["holiday_effect"] = test_df["holiday_effect"].values
    forecast_test = model.predict(future_test)

    y_true = test_df["y"].values
    y_pred = forecast_test["yhat"].values

    metrics = {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mape": float(np.mean(np.abs((y_true - y_pred) / (y_true + 1e-8)) * 100)),
    }

    return model, forecast, metrics


# ──────────────────────────────────────────────
# 4. Evaluation
# ──────────────────────────────────────────────

def evaluate_forecast(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_pred_lower: np.ndarray | None = None,
    y_pred_upper: np.ndarray | None = None,
) -> dict:
    """
    Compute evaluation metrics for the forecast.

    Parameters
    ----------
    y_true : array-like
        Actual values.
    y_pred : array-like
        Predicted values.
    y_pred_lower, y_pred_upper : array-like, optional
        Confidence interval bounds.

    Returns
    -------
    dict with keys: mae, rmse, mape, coverage (if CI provided).
    """
    metrics = {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mape": float(np.mean(np.abs((y_true - y_pred) / (y_true + 1e-8)) * 100)),
    }

    if y_pred_lower is not None and y_pred_upper is not None:
        inside = np.sum((y_true >= y_pred_lower) & (y_true <= y_pred_upper))
        metrics["coverage"] = float(inside / len(y_true))

    return metrics


# ──────────────────────────────────────────────
# 5. Model Serialization
# ──────────────────────────────────────────────

def save_model(model: Prophet, metrics: dict, name: str = "sales_forecast") -> Path:
    """
    Serialize the trained Prophet model and metrics.

    Parameters
    ----------
    model : Prophet
        Trained Prophet model.
    metrics : dict
        Evaluation metrics.
    name : str
        Model name for the file.

    Returns
    -------
    Path to the saved model file.
    """
    import joblib

    model_path = MODEL_DIR / f"{name}.pkl"
    joblib.dump(model, model_path)

    # Save metrics alongside
    metrics_path = MODEL_DIR / f"{name}_metrics.json"
    import json
    metrics_path.write_text(
        json.dumps({**metrics, "saved_at": datetime.utcnow().isoformat()}, indent=2),
        encoding="utf-8",
    )

    return model_path


# ──────────────────────────────────────────────
# 6. Main Entry Point
# ──────────────────────────────────────────────

def main(
    forecast_days: int = 90,
    save: bool = True,
) -> dict:
    """
    Run the full sales forecasting pipeline.

    Parameters
    ----------
    forecast_days : int
        Forecast horizon in days.
    save : bool
        Whether to save the trained model.

    Returns
    -------
    dict with keys: model, forecast, metrics, model_path.
    """
    print("=" * 60)
    print("SALES FORECASTING — Prophet Model")
    print("=" * 60)

    # Step 1: Generate data
    print("\n[1/4] Generating synthetic sales data...")
    df = generate_sales_data()
    print(f"  → Generated {len(df):,} days of sales data")
    print(f"  → Date range: {df['ds'].min().date()} to {df['ds'].max().date()}")
    print(f"  → Mean daily sales: {df['y'].mean():.1f}")

    # Step 2: Train model
    print("\n[2/4] Training Prophet model...")
    model, forecast, train_metrics = train_prophet_model(df, forecast_days=forecast_days)
    print(f"  → MAE:  {train_metrics['mae']:.2f}")
    print(f"  → RMSE: {train_metrics['rmse']:.2f}")
    print(f"  → MAPE: {train_metrics['mape']:.2f}%")

    # Step 3: Extract forecast
    print(f"\n[3/4] Generating {forecast_days}-day forecast...")
    future_forecast = forecast[forecast["ds"] > df["ds"].max()]

    # Evaluate on the forecast window (no ground truth — synthetic eval)
    print(f"  → Forecast period: {future_forecast['ds'].min().date()} "
          f"to {future_forecast['ds'].max().date()}")
    print(f"  → Predicted mean: {future_forecast['yhat'].mean():.1f}")

    # Step 4: Save model
    model_path = None
    if save:
        model_path = save_model(model, train_metrics)
        print(f"\n[4/4] Model saved to: {model_path}")

    # Cross-validation
    print("\n  Running cross-validation...")
    try:
        cv_results = cross_validation(
            model, initial="365 days", period="90 days", horizon="90 days",
        )
        cv_metrics = performance_metrics(cv_results)
        print(f"  → CV MAPE: {cv_metrics['mape'].mean():.2f}%")
        print(f"  → CV RMSE: {cv_metrics['rmse'].mean():.2f}")
    except Exception as e:
        print(f"  → CV skipped ({e})")

    print("\n" + "=" * 60)
    print("SALES FORECASTING COMPLETE")
    print("=" * 60)

    return {
        "model": model,
        "forecast": forecast,
        "metrics": train_metrics,
        "model_path": str(model_path) if model_path else None,
        "type": "sales_forecast",
    }


if __name__ == "__main__":
    main()
