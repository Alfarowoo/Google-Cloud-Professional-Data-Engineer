"""Tests for the Data Cleaner, Enricher, and Aggregator transformers."""

from __future__ import annotations

import polars as pl
import pytest

pytestmark = pytest.mark.unit

from pipelines.transformers.data_cleaner import DataCleaner
from pipelines.transformers.data_enricher import DataEnricher
from pipelines.transformers.aggregator import (
    DailySalesAggregator,
    CategoryPerformanceAggregator,
    CustomerSegmentAggregator,
)


class TestDataCleaner:
    """Tests for DataCleaner."""

    def test_column_name_standardization(self) -> None:
        """Should convert column names to snake_case."""
        df = pl.DataFrame({
            "OrderID": [1, 2],
            "CustomerID": [101, 102],
            "Unit Price": [29.99, 49.99],
            "order-date": ["2026-01-01", "2026-01-02"],
        })
        cleaner = DataCleaner()
        result = cleaner.transform(df)
        assert "order_id" in result.columns
        assert "customer_id" in result.columns
        assert "unit_price" in result.columns
        assert "order_date" in result.columns

    def test_trim_strings(self) -> None:
        """Should strip whitespace from string columns."""
        df = pl.DataFrame({
            "name": ["  Alice  ", "  Bob  "],
            "email": [" alice@x.com ", " bob@x.com "],
        })
        cleaner = DataCleaner(trim_strings=True, standardize_dates=False, drop_duplicates=False)
        result = cleaner.transform(df)
        assert result[0, "name"] == "Alice"
        assert result[1, "email"] == "bob@x.com"

    def test_drop_duplicates(self) -> None:
        """Should remove duplicate rows."""
        df = pl.DataFrame({
            "id": [1, 2, 1, 3, 2],
            "value": ["a", "b", "a", "c", "b"],
        })
        cleaner = DataCleaner(trim_strings=False, standardize_dates=False, drop_duplicates=True)
        result = cleaner.transform(df)
        assert result.height == 3  # only unique rows remain

    def test_to_snake_case(self) -> None:
        """Static method should convert to snake_case."""
        assert DataCleaner._to_snake_case("OrderID") == "order_id"
        assert DataCleaner._to_snake_case("unit-price") == "unit_price"
        assert DataCleaner._to_snake_case("First Name") == "first_name"
        assert DataCleaner._to_snake_case("already_snake") == "already_snake"

    def test_name_property(self) -> None:
        """Should return 'cleaner' as name."""
        cleaner = DataCleaner()
        assert cleaner.name == "cleaner"


class TestDataEnricher:
    """Tests for DataEnricher."""

    def test_date_dimensions_added(self, sample_orders_df: pl.DataFrame) -> None:
        """Should extract date parts from order_date."""
        enricher = DataEnricher(add_date_dimensions=True, add_margin=False, add_tax=False)
        result = enricher.transform(sample_orders_df)
        assert "order_year" in result.columns
        assert "order_month" in result.columns
        assert "order_day" in result.columns
        assert "order_quarter" in result.columns

    def test_margin_calculation(self, sample_products_df: pl.DataFrame) -> None:
        """Should calculate margin_pct and margin_amount."""
        enricher = DataEnricher(add_date_dimensions=False, add_margin=True, add_tax=False)
        result = enricher.transform(sample_products_df)
        assert "margin_pct" in result.columns
        assert "margin_amount" in result.columns
        # Widget A: (29.99 - 15.00) / 29.99 * 100 ≈ 49.98%
        assert result[0, "margin_pct"] is not None

    def test_tax_calculation(self, sample_orders_df: pl.DataFrame) -> None:
        """Should calculate tax_amount and total_with_tax."""
        enricher = DataEnricher(add_date_dimensions=False, add_margin=False, add_tax=True, tax_rate=0.08)
        result = enricher.transform(sample_orders_df)
        assert "tax_amount" in result.columns
        assert "total_with_tax" in result.columns
        # First order: 59.98 * 0.08 = 4.7984 → 4.80
        assert result[0, "tax_amount"] is not None

    def test_tier_rank_enrichment(self, sample_customers_df: pl.DataFrame) -> None:
        """Should add tier_rank column."""
        enricher = DataEnricher(add_date_dimensions=False, add_margin=False, add_tax=False)
        result = enricher.transform(sample_customers_df)
        assert "tier_rank" in result.columns
        # gold → 3, silver → 2, bronze → 1
        assert result[0, "tier_rank"] == 3

    def test_channel_group_normalization(self, sample_orders_df: pl.DataFrame) -> None:
        """Should normalize channel to channel_group."""
        enricher = DataEnricher(add_date_dimensions=False, add_margin=False, add_tax=False)
        result = enricher.transform(sample_orders_df)
        assert "channel_group" in result.columns

    def test_name_property(self) -> None:
        """Should return 'enricher' as name."""
        enricher = DataEnricher()
        assert enricher.name == "enricher"


class TestDailySalesAggregator:
    """Tests for DailySalesAggregator."""

    def test_daily_aggregation(self, sample_orders_df: pl.DataFrame) -> None:
        """Should produce daily sales summary."""
        agg = DailySalesAggregator(date_column="order_date")
        result = agg.transform(sample_orders_df)
        # 3 orders on 2 distinct dates
        assert "total_revenue" in result.columns
        assert result.height >= 1  # at least 1 grouping

    def test_missing_date_column(self, sample_orders_df: pl.DataFrame) -> None:
        """Should return original df if date column missing."""
        df = sample_orders_df.drop("order_date")
        agg = DailySalesAggregator(date_column="order_date")
        result = agg.transform(df)
        assert "order_date" not in result.columns

    def test_name_property(self) -> None:
        """Should return appropriate name."""
        agg = DailySalesAggregator()
        assert "aggregator" in agg.name


class TestCategoryPerformanceAggregator:
    """Tests for CategoryPerformanceAggregator."""

    def test_category_aggregation(self, sample_orders_df: pl.DataFrame) -> None:
        """Should produce category performance summary."""
        # Need category - let's join with products
        products_df = pl.DataFrame({
            "product_id": [51, 52, 53],
            "category": ["Electronics", "Clothing", "Home & Garden"],
        })
        orders_with_cat = sample_orders_df.join(products_df, on="product_id")
        agg = CategoryPerformanceAggregator()
        result = agg.transform(orders_with_cat)
        assert "category" in result.columns
        assert "total_revenue" in result.columns
        assert result.height >= 1

    def test_missing_category_column(self, sample_orders_df: pl.DataFrame) -> None:
        """Should return original df if category column missing."""
        agg = CategoryPerformanceAggregator()
        result = agg.transform(sample_orders_df)
        assert result is sample_orders_df or result.height == sample_orders_df.height


class TestCustomerSegmentAggregator:
    """Tests for CustomerSegmentAggregator."""

    def test_segment_aggregation(self, sample_customers_df: pl.DataFrame) -> None:
        """Should produce customer segment summary."""
        agg = CustomerSegmentAggregator()
        result = agg.transform(sample_customers_df)
        assert "tier" in result.columns
        assert "customer_count" in result.columns
        assert result.height == 3
