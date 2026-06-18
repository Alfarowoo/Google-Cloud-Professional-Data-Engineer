"""
Feature Engineering Pipeline.

Produces all feature groups needed for model training and inference:
  1. Date features: day of week, month, quarter, holiday flag, season
  2. Customer features: tenure, avg order value, frequency, recency
  3. Product features: category, price tier, seasonality
  4. Rolling window features: 7d, 30d, 90d averages
"""

import numpy as np
import pandas as pd
from datetime import datetime, timedelta


# ── Holiday calendar (simplified US holidays for synthetic data) ──
US_HOLIDAYS: list[tuple[int, int, int]] = [
    (1, 1, 1),      # New Year's Day
    (1, 20, 1),     # MLK Day (approx)
    (2, 14, 1),     # Valentine's Day
    (2, 17, 1),     # Presidents' Day (approx)
    (5, 26, 1),     # Memorial Day (approx)
    (7, 4, 1),      # Independence Day
    (9, 1, 1),      # Labor Day (approx)
    (10, 13, 1),    # Columbus Day (approx)
    (10, 31, 1),    # Halloween
    (11, 11, 1),    # Veterans Day
    (11, 27, 1),    # Thanksgiving (approx)
    (11, 28, 1),    # Black Friday
    (12, 24, 1),    # Christmas Eve
    (12, 25, 1),    # Christmas Day
    (12, 31, 1),    # New Year's Eve
]

SEASONS = {
    1: "winter", 2: "winter", 3: "spring",
    4: "spring", 5: "spring", 6: "summer",
    7: "summer", 8: "summer", 9: "fall",
    10: "fall", 11: "fall", 12: "winter",
}


def _is_holiday(dt: pd.Timestamp) -> bool:
    """Check if a date is a holiday."""
    for month, day, _ in US_HOLIDAYS:
        # Accept within ±2 days for approximate holidays
        holiday = dt.replace(month=month, day=day)
        if abs((dt - holiday).days) <= 2:
            return True
    return False


# ──────────────────────────────────────────────
# 1. Date Features
# ──────────────────────────────────────────────

def create_date_features(dates: pd.Series) -> pd.DataFrame:
    """
    Create date-based features from a datetime series.

    Parameters
    ----------
    dates : pd.Series
        Series of datetime values.

    Returns
    -------
    pd.DataFrame with columns: day_of_week, month, quarter, is_holiday, season
    """
    # Accept both pd.Series and pd.DatetimeIndex
    if isinstance(dates, pd.DatetimeIndex):
        dt_series = dates.to_series().reset_index(drop=True)
        index = pd.RangeIndex(len(dates))
    else:
        dt_series = pd.to_datetime(dates)
        index = dates.index
    df = pd.DataFrame(index=index)

    df["day_of_week"] = dt_series.dt.dayofweek  # 0=Monday
    df["month"] = dt_series.dt.month
    df["quarter"] = dt_series.dt.quarter
    df["is_holiday"] = dt_series.apply(_is_holiday).astype(int)
    df["season"] = dt_series.dt.month.map(SEASONS)

    # Weekend flag
    df["is_weekend"] = (df["day_of_week"] >= 5).astype(int)

    # Day of month
    df["day_of_month"] = dt_series.dt.day

    return df


# ──────────────────────────────────────────────
# 2. Customer Features
# ──────────────────────────────────────────────

def create_customer_features(
    transactions: pd.DataFrame,
    reference_date: str | datetime | None = None,
) -> pd.DataFrame:
    """
    Create customer-level features from transaction history.

    Parameters
    ----------
    transactions : pd.DataFrame
        Must have columns: customer_id, order_date, order_value.
    reference_date : str or datetime, optional
        Date to compute recency / tenure against.

    Returns
    -------
    pd.DataFrame with customer_id index and RFM-like features.
    """
    ref = pd.to_datetime(reference_date) if reference_date else pd.Timestamp.now()
    txns = transactions.copy()
    txns["order_date"] = pd.to_datetime(txns["order_date"])

    grouped = txns.groupby("customer_id")

    features = pd.DataFrame(index=grouped.groups.keys())
    features["first_purchase_date"] = grouped["order_date"].min()
    features["last_purchase_date"] = grouped["order_date"].max()
    features["tenure_days"] = (ref - features["first_purchase_date"]).dt.days
    features["recency_days"] = (ref - features["last_purchase_date"]).dt.days
    features["total_orders"] = grouped["order_value"].count()
    features["total_spend"] = grouped["order_value"].sum()
    features["avg_order_value"] = grouped["order_value"].mean()
    features["std_order_value"] = grouped["order_value"].std().fillna(0.0)

    # Purchase frequency (orders per month of tenure)
    tenure_months = features["tenure_days"].clip(lower=30) / 30.0
    features["purchase_frequency"] = features["total_orders"] / tenure_months

    # Repeat customer flag
    features["is_repeat_customer"] = (features["total_orders"] > 1).astype(int)

    return features


# ──────────────────────────────────────────────
# 3. Product Features
# ──────────────────────────────────────────────

def create_product_features(products: pd.DataFrame) -> pd.DataFrame:
    """
    Create product-level features from product catalog.

    Parameters
    ----------
    products : pd.DataFrame
        Must have columns: sku, category, price, and optionally seasonality_coeff.

    Returns
    -------
    pd.DataFrame with product_id index and derived features.
    """
    df = products.copy()

    # Price tier
    if "price" in df.columns:
        price_bins = [0, 10, 50, float("inf")]
        price_labels = ["budget", "mid", "premium"]
        df["price_tier"] = pd.cut(
            df["price"], bins=price_bins, labels=price_labels, right=False,
        )
    else:
        df["price_tier"] = "mid"

    # Seasonality coefficient (default 0 if missing)
    if "seasonality_coeff" not in df.columns:
        df["seasonality_coeff"] = 0.0

    return df.set_index("sku") if "sku" in df.columns else df


# ──────────────────────────────────────────────
# 4. Rolling Window Features
# ──────────────────────────────────────────────

def create_rolling_features(
    sales: pd.DataFrame,
    windows: list[int] | None = None,
) -> pd.DataFrame:
    """
    Create rolling window features from daily sales data.

    Parameters
    ----------
    sales : pd.DataFrame
        Must have columns: date, sales (and optionally sku for product-level).
    windows : list of int, optional
        Window sizes in days. Defaults to [7, 30, 90].

    Returns
    -------
    pd.DataFrame with rolling statistics added.
    """
    if windows is None:
        windows = [7, 30, 90]

    df = sales.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").set_index("date")

    # If sku column exists, compute per-SKU rolling features
    group_cols = ["sku"] if "sku" in df.columns else None

    for w in windows:
        if group_cols:
            df[f"sales_{w}d_avg"] = df.groupby("sku")["sales"].transform(
                lambda x: x.rolling(w, min_periods=1).mean(),
            )
            df[f"sales_{w}d_std"] = df.groupby("sku")["sales"].transform(
                lambda x: x.rolling(w, min_periods=1).std().fillna(0),
            )
        else:
            df[f"sales_{w}d_avg"] = df["sales"].rolling(w, min_periods=1).mean()
            df[f"sales_{w}d_std"] = df["sales"].rolling(w, min_periods=1).std().fillna(0)

    return df.reset_index()


# ──────────────────────────────────────────────
# Full Pipeline
# ──────────────────────────────────────────────

def build_feature_pipeline(
    transactions: pd.DataFrame | None = None,
    products: pd.DataFrame | None = None,
    sales: pd.DataFrame | None = None,
    reference_date: str | datetime | None = None,
) -> dict[str, pd.DataFrame]:
    """
    Run the full feature engineering pipeline.

    Parameters
    ----------
    transactions : pd.DataFrame, optional
        Customer transaction data.
    products : pd.DataFrame, optional
        Product catalog data.
    sales : pd.DataFrame, optional
        Daily sales data.
    reference_date : str or datetime, optional
        Reference date for recency calculations.

    Returns
    -------
    dict with keys 'date_features', 'customer_features', 'product_features',
    'rolling_features' for each computed group.
    """
    result = {}

    if sales is not None and "date" in sales.columns:
        result["date_features"] = create_date_features(sales["date"])
        result["rolling_features"] = create_rolling_features(sales)

    if transactions is not None:
        result["customer_features"] = create_customer_features(
            transactions, reference_date=reference_date,
        )

    if products is not None:
        result["product_features"] = create_product_features(products)

    return result
