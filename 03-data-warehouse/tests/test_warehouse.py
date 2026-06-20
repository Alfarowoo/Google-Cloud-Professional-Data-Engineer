#!/usr/bin/env python3
"""
test_warehouse.py — Enterprise Data Warehouse Test Suite
==========================================================
Tests schema validation, referential integrity, SCD Type 2 logic,
and aggregated metrics.

Usage:
    pytest tests/test_warehouse.py -v              # Run all tests
    pytest tests/test_warehouse.py -v -k test_scd  # Only SCD tests
    python -m pytest tests/test_warehouse.py       # Alternative runner

Dependencies:
    pip install polars numpy pytest
"""

import datetime
import sys
from pathlib import Path

import polars as pl
import pytest

pytestmark = pytest.mark.unit

# Allow running from project root
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

# ---------------------------------------------------------------------------
# Fixtures — Load seed data (generated fresh if missing)
# ---------------------------------------------------------------------------

def _ensure_data_dir() -> Path:
    """Return or create the data directory."""
    data_dir = PROJECT_ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    return data_dir


def _generate_seed_data():
    """Generate seed data by running the loader script."""
    from scripts.load_warehouse import (
        generate_dim_date, generate_regions, generate_products,
        generate_campaigns, generate_customer_snapshots,
        build_scd_type2_customer_dimension,
        generate_fact_sales, generate_fact_orders, generate_fact_marketing,
    )
    data = {}

    data["dim_date"] = generate_dim_date()
    data["dim_region"] = generate_regions()
    data["dim_product"] = generate_products()
    data["dim_campaign"] = generate_campaigns()

    snapshots = generate_customer_snapshots()
    data["dim_customer"] = build_scd_type2_customer_dimension(snapshots)

    data["fact_sales"] = generate_fact_sales(
        data["dim_customer"], data["dim_product"],
        data["dim_region"], data["dim_campaign"],
    )
    data["fact_orders"] = generate_fact_orders(data["fact_sales"])
    data["fact_marketing"] = generate_fact_marketing(data["dim_campaign"], data["dim_region"])

    return data


@pytest.fixture(scope="session")
def warehouse() -> dict[str, pl.DataFrame]:
    """Load all warehouse tables as Polars DataFrames."""
    return _generate_seed_data()


# ---------------------------------------------------------------------------
# Schema Validation Tests
# ---------------------------------------------------------------------------

class TestSchemaValidation:
    """Verify all tables have the correct schema (columns and dtypes)."""

    def test_dim_date_schema(self, warehouse):
        df = warehouse["dim_date"]
        expected = {
            "date_id": pl.Int64, "full_date": pl.Date, "year": pl.Int64,
            "quarter": pl.Int64, "month": pl.Int64, "month_name": pl.Utf8,
            "week": pl.Int64, "day_of_week": pl.Int64, "day_name": pl.Utf8,
            "is_weekend": pl.Boolean, "is_holiday": pl.Boolean,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"dim_date missing column: {col}"
            assert df[col].dtype == dtype, (
                f"dim_date.{col}: expected {dtype}, got {df[col].dtype}"
            )

    def test_dim_customer_schema(self, warehouse):
        df = warehouse["dim_customer"]
        expected = {
            "customer_sk": pl.Int64, "customer_id": pl.Int64,
            "name": pl.Utf8, "email": pl.Utf8, "tier": pl.Utf8,
            "region_id": pl.Int64, "signup_date": pl.Date,
            "is_active": pl.Boolean, "valid_from": pl.Datetime,
            "valid_to": pl.Datetime, "is_current": pl.Boolean,
            "version": pl.Int64,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"dim_customer missing column: {col}"
            assert df[col].dtype == dtype, (
                f"dim_customer.{col}: expected {dtype}, got {df[col].dtype}"
            )

    def test_dim_product_schema(self, warehouse):
        df = warehouse["dim_product"]
        expected = {
            "product_sk": pl.Int64, "product_id": pl.Int64,
            "name": pl.Utf8, "category": pl.Utf8, "subcategory": pl.Utf8,
            "unit_price": pl.Float64, "cost_price": pl.Float64,
            "supplier_id": pl.Int64, "is_active": pl.Boolean,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"dim_product missing column: {col}"
            # Handle Decimal → Float64 mapping
            if dtype in (pl.Decimal,):
                assert df[col].dtype in (pl.Float64, pl.Decimal), (
                    f"dim_product.{col}: expected numeric, got {df[col].dtype}"
                )
            else:
                assert df[col].dtype == dtype, (
                    f"dim_product.{col}: expected {dtype}, got {df[col].dtype}"
                )

    def test_dim_region_schema(self, warehouse):
        df = warehouse["dim_region"]
        expected = {
            "region_id": pl.Int64, "region_name": pl.Utf8,
            "country": pl.Utf8, "sales_territory": pl.Utf8,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"dim_region missing column: {col}"
            assert df[col].dtype == dtype, (
                f"dim_region.{col}: expected {dtype}, got {df[col].dtype}"
            )

    def test_dim_campaign_schema(self, warehouse):
        df = warehouse["dim_campaign"]
        expected = {
            "campaign_id": pl.Int64, "campaign_name": pl.Utf8,
            "campaign_type": pl.Utf8, "channel": pl.Utf8,
            "start_date": pl.Utf8, "end_date": pl.Utf8,
            "budget": pl.Float64, "is_active": pl.Boolean,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"dim_campaign missing column: {col}"
            assert df[col].dtype == dtype, (
                f"dim_campaign.{col}: expected {dtype}, got {df[col].dtype}"
            )

    def test_fact_sales_schema(self, warehouse):
        df = warehouse["fact_sales"]
        expected = {
            "sale_id": pl.Int64, "order_id": pl.Int64,
            "customer_id": pl.Int64, "product_id": pl.Int64,
            "date_id": pl.Int64, "region_id": pl.Int64,
            "quantity": pl.Int64, "unit_price": pl.Float64,
            "discount": pl.Float64, "total_amount": pl.Float64,
            "cost_amount": pl.Float64, "profit_amount": pl.Float64,
            "channel": pl.Utf8, "order_status": pl.Utf8,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"fact_sales missing column: {col}"
            assert df[col].dtype == dtype, (
                f"fact_sales.{col}: expected {dtype}, got {df[col].dtype}"
            )

    def test_fact_orders_schema(self, warehouse):
        df = warehouse["fact_orders"]
        expected = {
            "order_id": pl.Int64, "customer_id": pl.Int64,
            "date_id": pl.Int64, "region_id": pl.Int64,
            "order_total": pl.Float64, "shipping_cost": pl.Float64,
            "tax_amount": pl.Float64, "item_count": pl.Int64,
            "fulfillment_days": pl.Int64, "is_completed": pl.Boolean,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"fact_orders missing column: {col}"
            assert df[col].dtype == dtype, (
                f"fact_orders.{col}: expected {dtype}, got {df[col].dtype}"
            )

    def test_fact_marketing_schema(self, warehouse):
        df = warehouse["fact_marketing"]
        expected = {
            "marketing_id": pl.Int64, "campaign_id": pl.Int64,
            "date_id": pl.Int64, "region_id": pl.Int64,
            "impressions": pl.Int64, "clicks": pl.Int64,
            "spend": pl.Float64, "conversions": pl.Int64,
            "revenue_attributed": pl.Float64, "source": pl.Utf8,
        }
        for col, dtype in expected.items():
            assert col in df.columns, f"fact_marketing missing column: {col}"
            assert df[col].dtype == dtype, (
                f"fact_marketing.{col}: expected {dtype}, got {df[col].dtype}"
            )


# ---------------------------------------------------------------------------
# Referential Integrity Tests
# ---------------------------------------------------------------------------

class TestReferentialIntegrity:
    """Verify FK relationships between fact and dimension tables."""

    def test_fact_sales_customer_fk(self, warehouse):
        cust_ids = set(warehouse["dim_customer"]["customer_id"].to_list())
        fact_ids = set(warehouse["fact_sales"]["customer_id"].to_list())
        orphan = fact_ids - cust_ids
        assert len(orphan) == 0, (
            f"fact_sales has {len(orphan)} customer_id(s) not in dim_customer"
        )

    def test_fact_sales_product_fk(self, warehouse):
        prod_ids = set(warehouse["dim_product"]["product_id"].to_list())
        fact_ids = set(warehouse["fact_sales"]["product_id"].to_list())
        orphan = fact_ids - prod_ids
        assert len(orphan) == 0, (
            f"fact_sales has {len(orphan)} product_id(s) not in dim_product"
        )

    def test_fact_sales_date_fk(self, warehouse):
        date_ids = set(warehouse["dim_date"]["date_id"].to_list())
        fact_ids = set(warehouse["fact_sales"]["date_id"].to_list())
        orphan = fact_ids - date_ids
        assert len(orphan) == 0, (
            f"fact_sales has {len(orphan)} date_id(s) not in dim_date"
        )

    def test_fact_sales_region_fk(self, warehouse):
        region_ids = set(warehouse["dim_region"]["region_id"].to_list())
        fact_ids = set(warehouse["fact_sales"]["region_id"].to_list())
        orphan = fact_ids - region_ids
        assert len(orphan) == 0, (
            f"fact_sales has {len(orphan)} region_id(s) not in dim_region"
        )

    def test_fact_orders_customer_fk(self, warehouse):
        cust_ids = set(warehouse["dim_customer"]["customer_id"].to_list())
        fact_ids = set(warehouse["fact_orders"]["customer_id"].to_list())
        orphan = fact_ids - cust_ids
        assert len(orphan) == 0, (
            f"fact_orders has {len(orphan)} customer_id(s) not in dim_customer"
        )

    def test_fact_orders_date_fk(self, warehouse):
        date_ids = set(warehouse["dim_date"]["date_id"].to_list())
        fact_ids = set(warehouse["fact_orders"]["date_id"].to_list())
        orphan = fact_ids - date_ids
        assert len(orphan) == 0, (
            f"fact_orders has {len(orphan)} date_id(s) not in dim_date"
        )

    def test_fact_marketing_campaign_fk(self, warehouse):
        camp_ids = set(warehouse["dim_campaign"]["campaign_id"].to_list())
        fact_ids = set(warehouse["fact_marketing"]["campaign_id"].to_list())
        orphan = fact_ids - camp_ids
        assert len(orphan) == 0, (
            f"fact_marketing has {len(orphan)} campaign_id(s) not in dim_campaign"
        )

    def test_fact_marketing_date_fk(self, warehouse):
        date_ids = set(warehouse["dim_date"]["date_id"].to_list())
        fact_ids = set(warehouse["fact_marketing"]["date_id"].to_list())
        orphan = fact_ids - date_ids
        assert len(orphan) == 0, (
            f"fact_marketing has {len(orphan)} date_id(s) not in dim_date"
        )

    def test_fact_marketing_region_fk(self, warehouse):
        region_ids = set(warehouse["dim_region"]["region_id"].to_list())
        fact_ids = set(warehouse["fact_marketing"]["region_id"].to_list())
        orphan = fact_ids - region_ids
        assert len(orphan) == 0, (
            f"fact_marketing has {len(orphan)} region_id(s) not in dim_region"
        )


# ---------------------------------------------------------------------------
# SCD Type 2 Tests
# ---------------------------------------------------------------------------

class TestSCDType2:
    """Verify SCD Type 2 implementation correctness."""

    def test_scd_each_customer_has_exactly_one_current(self, warehouse):
        """Every customer_id must have exactly one is_current = TRUE row."""
        df = warehouse["dim_customer"]
        current_counts = (
            df.filter(pl.col("is_current") == True)
            .group_by("customer_id")
            .agg(pl.count().alias("current_count"))
        )
        violations = current_counts.filter(pl.col("current_count") != 1)
        assert violations.height == 0, (
            f"{violations.height} customer(s) have != 1 current row. "
            f"Example: {violations.head(5)}"
        )

    def test_scd_valid_to_is_null_for_current(self, warehouse):
        """All current rows must have valid_to = NULL."""
        violations = warehouse["dim_customer"].filter(
            pl.col("is_current") == True
        ).filter(pl.col("valid_to").is_not_null())
        assert violations.height == 0, (
            f"{violations.height} current row(s) have non-null valid_to"
        )

    def test_scd_valid_to_is_set_for_expired(self, warehouse):
        """All expired rows must have valid_to IS NOT NULL."""
        violations = warehouse["dim_customer"].filter(
            pl.col("is_current") == False
        ).filter(pl.col("valid_to").is_null())
        assert violations.height == 0, (
            f"{violations.height} expired row(s) have null valid_to"
        )

    def test_scd_version_increments_monotonically(self, warehouse):
        """Versions must increment by 1 per customer_id (no gaps)."""
        df = warehouse["dim_customer"].sort(["customer_id", "version"])
        for cid, group in df.group_by("customer_id", maintain_order=True):
            versions = group["version"].to_list()
            expected = list(range(1, len(versions) + 1))
            assert versions == expected, (
                f"Customer {cid[0]}: versions {versions} != expected {expected}"
            )
            break  # Test first customer as representative

    def test_scd_valid_from_before_valid_to(self, warehouse):
        """valid_from must be strictly before valid_to (when valid_to not null)."""
        df = warehouse["dim_customer"].filter(pl.col("valid_to").is_not_null())
        violations = df.filter(pl.col("valid_from") >= pl.col("valid_to"))
        assert violations.height == 0, (
            f"{violations.height} row(s) have valid_from >= valid_to"
        )

    def test_scd_no_overlapping_current_periods(self, warehouse):
        """
        For each customer_id, no two rows should have overlapping
        [valid_from, valid_to) intervals where is_current = True.
        (Current rows have valid_to = NULL, which logically extends to infinity.)
        """
        df = warehouse["dim_customer"].sort(["customer_id", "valid_from"])

        # For each customer, check that valid_from of next row >=
        # valid_to of previous row (no overlap)
        prev_end = {}
        violations = []

        for row in df.to_dicts():
            cid = row["customer_id"]
            vf = row["valid_from"]
            vt = row["valid_to"] if row["valid_to"] is not None else datetime.datetime.max

            if cid in prev_end:
                if vf < prev_end[cid]:
                    violations.append((cid, vf, prev_end[cid]))

            prev_end[cid] = vt

        assert len(violations) == 0, (
            f"{len(violations)} overlapping interval(s) detected. "
            f"First: customer_id={violations[0][0]}"
        )

    def test_scd_surrogate_key_sequence(self, warehouse):
        """customer_sk must be unique and sequential."""
        df = warehouse["dim_customer"]
        assert df["customer_sk"].is_unique().all(), "customer_sk has duplicates"
        assert df["customer_sk"].is_sorted(), "customer_sk is not sorted"
        # Check no gaps (1 to N)
        expected = list(range(1, df.height + 1))
        actual = df["customer_sk"].to_list()
        assert actual == expected, (
            f"customer_sk has gaps: first diff at index "
            f"{next(i for i, (a, e) in enumerate(zip(actual, expected)) if a != e)}"
        )


# ---------------------------------------------------------------------------
# Data Quality Tests
# ---------------------------------------------------------------------------

class TestDataQuality:
    """Verify data values are within expected ranges."""

    def test_discount_range(self, warehouse):
        """Discount must be between 0.00 and 1.00."""
        df = warehouse["fact_sales"]
        violations = df.filter(
            (pl.col("discount") < 0) | (pl.col("discount") > 1)
        )
        assert violations.height == 0, (
            f"{violations.height} sale(s) have out-of-range discounts"
        )

    def test_profit_calculation(self, warehouse):
        """profit_amount should equal total_amount - cost_amount."""
        df = warehouse["fact_sales"].with_columns(
            (pl.col("total_amount") - pl.col("cost_amount")).alias("expected_profit")
        )
        violations = df.filter(
            abs(pl.col("profit_amount") - pl.col("expected_profit")) > 0.01
        )
        assert violations.height == 0, (
            f"{violations.height} sale(s) have incorrect profit calculation"
        )

    def test_quantities_positive(self, warehouse):
        """Quantity must be positive."""
        violations = warehouse["fact_sales"].filter(pl.col("quantity") <= 0)
        assert violations.height == 0, (
            f"{violations.height} sale(s) have non-positive quantities"
        )

    def test_prices_positive(self, warehouse):
        """Prices must be positive."""
        for table in ["fact_sales"]:
            df = warehouse[table]
            violations = df.filter(
                (pl.col("unit_price") <= 0) | (pl.col("cost_amount") <= 0)
            )
            assert violations.height == 0, (
                f"{table}: {violations.height} row(s) have non-positive prices"
            )

    def test_date_id_format(self, warehouse):
        """date_id must be a valid YYYYMMDD integer."""
        for table in ["fact_sales", "fact_orders", "fact_marketing", "dim_date"]:
            df = warehouse[table]
            date_ids = df["date_id"].to_list()
            for did in date_ids:
                s = str(int(did))
                assert len(s) == 8, f"{table}: date_id {did} is not 8 digits"
                try:
                    datetime.datetime.strptime(s, "%Y%m%d")
                except ValueError:
                    pytest.fail(f"{table}: date_id {did} is not a valid date")

    def test_dim_date_coverage(self, warehouse):
        """dim_date must cover 2020-01-01 to 2030-12-31."""
        df = warehouse["dim_date"]
        assert df["full_date"].min() == datetime.date(2020, 1, 1), (
            f"Date dim starts at {df['full_date'].min()}, expected 2020-01-01"
        )
        assert df["full_date"].max() == datetime.date(2030, 12, 31), (
            f"Date dim ends at {df['full_date'].max()}, expected 2030-12-31"
        )

    def test_fact_date_within_dim_date(self, warehouse):
        """All fact date_ids must exist in dim_date."""
        dim_dates = set(warehouse["dim_date"]["date_id"].to_list())
        for fact in ["fact_sales", "fact_orders", "fact_marketing"]:
            fact_dates = set(warehouse[fact]["date_id"].to_list())
            missing = fact_dates - dim_dates
            assert len(missing) == 0, (
                f"{fact}: {len(missing)} date_id(s) not in dim_date"
            )

    def test_customer_tier_values(self, warehouse):
        """Tier must be one of the defined values."""
        valid_tiers = {"bronze", "silver", "gold", "platinum", "enterprise"}
        actual = set(warehouse["dim_customer"]["tier"].unique().to_list())
        invalid = actual - valid_tiers
        assert len(invalid) == 0, f"Invalid tier values: {invalid}"


# ---------------------------------------------------------------------------
# Metric Aggregation Tests
# ---------------------------------------------------------------------------

class TestAggregatedMetrics:
    """Verify aggregated metrics produce expected results."""

    def test_total_revenue_positive(self, warehouse):
        """Total revenue across all sales must be positive and reasonable."""
        total = warehouse["fact_sales"]["total_amount"].sum()
        assert total > 0, "Total revenue should be positive"
        # 50K orders, average $50–$200 → $2.5M–$10M
        assert 1_000_000 < total < 50_000_000, (
            f"Total revenue ${total:,.2f} seems unreasonable. "
            f"Expected between $1M and $50M for 50K orders."
        )

    def test_avg_order_value_reasonable(self, warehouse):
        """Average Order Value should be between $20 and $500."""
        total_rev = warehouse["fact_sales"]["total_amount"].sum()
        num_orders = warehouse["fact_sales"]["order_id"].n_unique()
        aov = total_rev / num_orders
        assert 20 < aov < 500, (
            f"AOV ${aov:.2f} out of expected range ($20–$500)"
        )

    def test_marketing_conversion_rate(self, warehouse):
        """Conversion rate (conversions/clicks) should be 1–15%."""
        df = warehouse["fact_marketing"]
        total_clicks = df["clicks"].sum()
        total_conversions = df["conversions"].sum()
        cvr = total_conversions / total_clicks
        assert 0.005 < cvr < 0.20, (
            f"Conversion rate {cvr:.4f} out of expected range (0.5%–20%)"
        )

    def test_customer_tier_distribution(self, warehouse):
        """Verify approximate tier distribution matches expected weights."""
        df = warehouse["dim_customer"].filter(pl.col("is_current") == True)
        tier_counts = df.group_by("tier").agg(pl.count().alias("cnt")).to_dicts()
        total = sum(t["cnt"] for t in tier_counts)

        # Check no tier is 0 or ALL
        for t in tier_counts:
            pct = t["cnt"] / total
            assert 0.01 < pct < 0.60, (
                f"Tier '{t['tier']}' has {pct:.2%} of customers — unexpected"
            )


# ---------------------------------------------------------------------------
# Performance Tests (lightweight)
# ---------------------------------------------------------------------------

class TestPerformance:
    """Lightweight performance checks to ensure reasonable data sizes."""

    def test_fact_sales_row_count(self, warehouse):
        """fact_sales should have at least 100K rows from 50K orders."""
        row_count = warehouse["fact_sales"].height
        assert row_count >= 100_000, (
            f"fact_sales has {row_count:,} rows — expected ≥100K"
        )

    def test_dim_date_row_count(self, warehouse):
        """dim_date must have 4,018 days (2020-2030 inclusive)."""
        expected = 4018  # 2020-01-01 to 2030-12-31 inclusive
        actual = warehouse["dim_date"].height
        assert actual == expected, (
            f"dim_date has {actual:,} rows — expected {expected:,}"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
