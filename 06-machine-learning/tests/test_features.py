"""
Tests for Feature Engineering and Feature Store modules.

Verifies that feature computation produces correct shapes, types,
and values for all feature groups.
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np
import pandas as pd
import pytest

pytestmark = pytest.mark.unit

from features.feature_engineering import (
    create_date_features,
    create_customer_features,
    create_product_features,
    create_rolling_features,
    build_feature_pipeline,
)
from features.feature_store import (
    FeatureStore,
    FeatureGroup,
    FeatureDefinition,
    get_default_store,
)


RANDOM_SEED = 42
np.random.seed(RANDOM_SEED)


# ──────────────────────────────────────────────
# Date Features Tests
# ──────────────────────────────────────────────

class TestDateFeatures:
    def test_basic_structure(self):
        dates = pd.date_range("2023-01-01", periods=100, freq="D")
        df = create_date_features(dates)
        assert isinstance(df, pd.DataFrame)
        expected_cols = {"day_of_week", "month", "quarter", "is_holiday", "season", "is_weekend", "day_of_month"}
        assert expected_cols.issubset(set(df.columns))
        assert len(df) == 100

    def test_day_of_week_range(self):
        dates = pd.date_range("2023-01-01", periods=365, freq="D")
        df = create_date_features(dates)
        assert df["day_of_week"].min() >= 0
        assert df["day_of_week"].max() <= 6

    def test_month_range(self):
        dates = pd.date_range("2023-01-01", periods=365, freq="D")
        df = create_date_features(dates)
        assert df["month"].min() >= 1
        assert df["month"].max() <= 12

    def test_quarter_range(self):
        dates = pd.date_range("2023-01-01", periods=365, freq="D")
        df = create_date_features(dates)
        assert df["quarter"].min() >= 1
        assert df["quarter"].max() <= 4

    def test_holiday_flag(self):
        dates = pd.date_range("2023-12-24", periods=5, freq="D")
        df = create_date_features(dates)
        assert df["is_holiday"].sum() > 0  # Christmas period

    def test_is_weekend(self):
        # 2023-01-01 is Sunday
        dates = pd.date_range("2023-01-01", periods=7, freq="D")
        df = create_date_features(dates)
        # Verify weekend flag logic: Saturday(5) and Sunday(6) should be 1
        assert (df["is_weekend"] == (df["day_of_week"] >= 5).astype(int)).all()
        assert df["is_weekend"].isin([0, 1]).all()

    def test_season_values(self):
        dates = pd.Series(pd.date_range("2023-01-01", periods=365, freq="D"))
        df = create_date_features(dates)
        valid_seasons = {"spring", "summer", "fall", "winter"}
        assert set(df["season"].unique()).issubset(valid_seasons)


# ──────────────────────────────────────────────
# Customer Features Tests
# ──────────────────────────────────────────────

class TestCustomerFeatures:
    @pytest.fixture
    def transactions(self):
        np.random.seed(RANDOM_SEED)
        n = 500
        data = {
            "customer_id": np.random.choice([f"CUST_{i:04d}" for i in range(50)], n),
            "order_date": pd.date_range("2023-01-01", periods=n, freq="D"),
            "order_value": np.random.lognormal(mean=4.0, sigma=0.5, size=n),
        }
        return pd.DataFrame(data)

    def test_basic_structure(self, transactions):
        df = create_customer_features(transactions)
        assert isinstance(df, pd.DataFrame)
        expected_cols = {
            "first_purchase_date", "last_purchase_date",
            "tenure_days", "recency_days", "total_orders",
            "total_spend", "avg_order_value", "std_order_value",
            "purchase_frequency", "is_repeat_customer",
        }
        assert expected_cols.issubset(set(df.columns))

    def test_unique_customers(self, transactions):
        df = create_customer_features(transactions)
        unique_customers = transactions["customer_id"].nunique()
        assert len(df) == unique_customers

    def test_tenure_positive(self, transactions):
        df = create_customer_features(transactions)
        assert (df["tenure_days"] >= 0).all()

    def test_total_orders_positive(self, transactions):
        df = create_customer_features(transactions)
        assert (df["total_orders"] >= 1).all()

    def test_avg_order_value_positive(self, transactions):
        df = create_customer_features(transactions)
        assert (df["avg_order_value"] > 0).all()

    def test_repeat_customers(self, transactions):
        df = create_customer_features(transactions)
        assert df["is_repeat_customer"].isin([0, 1]).all()


# ──────────────────────────────────────────────
# Product Features Tests
# ──────────────────────────────────────────────

class TestProductFeatures:
    @pytest.fixture
    def products(self):
        return pd.DataFrame({
            "sku": [f"SKU_{i:04d}" for i in range(20)],
            "category": np.random.choice(["A", "B", "C"], 20),
            "price": np.random.uniform(5, 200, 20),
            "seasonality_coeff": np.random.uniform(-1, 1, 20),
        })

    def test_basic_structure(self, products):
        df = create_product_features(products)
        assert isinstance(df, pd.DataFrame)
        assert "price_tier" in df.columns

    def test_price_tier_values(self, products):
        df = create_product_features(products)
        valid_tiers = {"budget", "mid", "premium"}
        assert set(df["price_tier"].unique()).issubset(valid_tiers)

    def test_index_is_sku(self, products):
        df = create_product_features(products)
        assert df.index.name == "sku"


# ──────────────────────────────────────────────
# Rolling Features Tests
# ──────────────────────────────────────────────

class TestRollingFeatures:
    @pytest.fixture
    def sales_data(self):
        np.random.seed(RANDOM_SEED)
        dates = pd.date_range("2023-01-01", periods=100, freq="D")
        return pd.DataFrame({
            "date": dates,
            "sales": np.random.lognormal(mean=5.0, sigma=0.3, size=100),
        })

    def test_basic_structure(self, sales_data):
        df = create_rolling_features(sales_data, windows=[7, 30])
        expected_cols = {"sales_7d_avg", "sales_7d_std", "sales_30d_avg", "sales_30d_std"}
        assert expected_cols.issubset(set(df.columns))
        assert len(df) == 100

    def test_rolling_no_nan_after_warmup(self, sales_data):
        df = create_rolling_features(sales_data, windows=[7])
        # First 6 rows may have NaN for 7d window, but row 7+ should not
        assert df["sales_7d_avg"].iloc[6:].notna().all()

    def test_rolling_with_sku(self):
        np.random.seed(RANDOM_SEED)
        dates = pd.date_range("2023-01-01", periods=50, freq="D")
        skus = ["SKU_A", "SKU_B"]
        rows = []
        for sku in skus:
            for d in dates:
                rows.append({"sku": sku, "date": d, "sales": np.random.uniform(10, 100)})
        df = pd.DataFrame(rows)
        result = create_rolling_features(df, windows=[7])
        assert "sku" in result.columns or "sales_7d_avg" in result.columns


# ──────────────────────────────────────────────
# Full Pipeline Tests
# ──────────────────────────────────────────────

class TestFeaturePipeline:
    def test_full_pipeline(self):
        sales = pd.DataFrame({
            "date": pd.date_range("2023-01-01", periods=50, freq="D"),
            "sales": np.random.uniform(100, 500, 50),
        })
        result = build_feature_pipeline(sales=sales)
        assert "date_features" in result
        assert "rolling_features" in result
        assert "customer_features" not in result
        assert "product_features" not in result

    def test_all_groups(self):
        sales = pd.DataFrame({
            "date": pd.date_range("2023-01-01", periods=50, freq="D"),
            "sales": np.random.uniform(100, 500, 50),
        })
        txns = pd.DataFrame({
            "customer_id": ["A"] * 10 + ["B"] * 5,
            "order_date": pd.date_range("2023-01-01", periods=15, freq="D"),
            "order_value": np.random.uniform(10, 100, 15),
        })
        products = pd.DataFrame({
            "sku": ["P1", "P2"],
            "category": ["Electronics", "Clothing"],
            "price": [99.99, 49.99],
        })
        result = build_feature_pipeline(
            sales=sales, transactions=txns, products=products,
        )
        assert "date_features" in result
        assert "rolling_features" in result
        assert "customer_features" in result
        assert "product_features" in result


# ──────────────────────────────────────────────
# Feature Store Tests
# ──────────────────────────────────────────────

class TestFeatureStore:
    @pytest.fixture
    def store(self, tmp_path):
        return FeatureStore(base_path=str(tmp_path / "feature_store"))

    def test_register_group(self, store):
        group = store.register_group("test_group", "Test group description")
        assert group.name == "test_group"
        assert group.description == "Test group description"
        assert "test_group" in store.groups

    def test_register_feature(self, store):
        store.register_feature(
            "test_group", "my_feature", "float",
            description="A test feature", min_value=0.0, max_value=100.0,
        )
        assert "test_group" in store.groups
        feat = store.groups["test_group"].get_feature("my_feature")
        assert feat is not None
        assert feat.dtype == "float"
        assert feat.min_value == 0.0

    def test_save_and_load_group(self, store):
        store.register_feature("g1", "f1", "float")
        store.save_group("g1")
        loaded = store.load_group("g1")
        assert loaded.name == "g1"
        assert loaded.get_feature("f1") is not None

    def test_versioning(self, store):
        store.register_feature("g1", "f1", "float")
        store.save_group("g1")
        versions_before = store.list_versions("g1")
        assert len(versions_before) == 1

        store.register_feature("g1", "f2", "int")
        store.save_group("g1")
        versions_after = store.list_versions("g1")
        assert len(versions_after) == 2

    def test_validate_features(self, store):
        store.register_feature(
            "g1", "age", "float",
            min_value=0.0, max_value=120.0,
            nullable=False, expected_null_rate=0.0,
        )
        data = pd.DataFrame({"age": [25, 30, -5, None, 150]})
        errors = store.validate_features(data)
        assert "age" in errors
        assert any("below min" in e for e in errors["age"])
        assert any("above max" in e for e in errors["age"])
        assert any("null" in e for e in errors["age"])

    def test_validate_passes_good_data(self, store):
        store.register_feature(
            "g1", "age", "int",
            min_value=0.0, max_value=120.0,
            nullable=False,
        )
        data = pd.DataFrame({"age": [25, 30, 45, 60, 80]})
        errors = store.validate_features(data)
        assert "age" not in errors or len(errors["age"]) == 0

    def test_get_default_store(self, tmp_path):
        store = get_default_store(base_path=str(tmp_path / "feature_store"))
        assert "date_features" in store.groups
        assert "customer_features" in store.groups
        assert "product_features" in store.groups
        assert "rolling_features" in store.groups

    def test_compute_statistics(self, store):
        data = pd.DataFrame({
            "a": [1.0, 2.0, 3.0, 4.0, 5.0],
            "b": [10, 20, 30, 40, 50],
        })
        stats = store.compute_statistics(data)
        assert "a" in stats
        assert stats["a"]["mean"] == 3.0
        assert stats["a"]["min"] == 1.0
        assert stats["a"]["max"] == 5.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
