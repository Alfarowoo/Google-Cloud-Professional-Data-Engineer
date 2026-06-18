"""Aggregation transformer for the ETL pipeline.

Provides aggregate transformations:
  - Daily/Monthly sales summaries.
  - Product category performance.
  - Customer segment analysis.
  - Arbitrary group-by aggregations.

These aggregations can be used to produce summary tables for analytics.
"""

from __future__ import annotations

from typing import Any, Optional

import polars as pl

from pipelines.transformers.base import Transformer
from pipelines.utils import get_logger


class DailySalesAggregator(Transformer):
    """Aggregate order data into daily sales summaries.

    Requires at minimum: an order date column and a total_amount column.
    """

    def __init__(self, date_column: str = "order_date") -> None:
        self._date_column = date_column
        self.logger = get_logger("aggregator")

    @property
    def name(self) -> str:
        return "daily_sales_aggregator"

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        """Aggregate to daily sales totals."""
        if self._date_column not in df.columns:
            self.logger.warning("[aggregator] Date column '%s' not found — skipping", self._date_column)
            return df

        # Ensure we have a date to group by
        temp_df = df.with_columns(
            pl.col(self._date_column).str.to_date(format="%Y-%m-%d", strict=False)
            .fill_null(pl.col(self._date_column).str.to_date(format="%Y-%m-%dT%H:%M:%S", strict=False))
            .fill_null(pl.col(self._date_column).str.slice(0, 10).str.to_date(format="%Y-%m-%d", strict=False))
            .alias("_sale_date")
        )
        if temp_df["_sale_date"].is_null().all():
            self.logger.warning("[aggregator] Cannot parse dates in '%s' — skipping", self._date_column)
            return df

        agg_cols = []
        if "total_amount" in df.columns:
            agg_cols.extend([
                pl.col("total_amount").sum().alias("total_revenue"),
                pl.col("total_amount").mean().alias("avg_order_value"),
                pl.col("total_amount").count().alias("order_count"),
            ])
        if "quantity" in df.columns:
            agg_cols.append(pl.col("quantity").sum().alias("total_units"))
        if "order_id" in df.columns:
            agg_cols.append(pl.col("order_id").n_unique().alias("unique_orders"))

        if not agg_cols:
            return df

        result = temp_df.group_by("_sale_date").agg(agg_cols).sort("_sale_date")
        return result.rename({"_sale_date": "date"})


class CategoryPerformanceAggregator(Transformer):
    """Aggregate sales by product category."""

    @property
    def name(self) -> str:
        return "category_performance"

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        """Aggregate by category."""
        if "category" not in df.columns:
            return df

        agg_cols = []
        if "total_amount" in df.columns:
            agg_cols.extend([
                pl.col("total_amount").sum().alias("total_revenue"),
                pl.col("total_amount").mean().alias("avg_sale"),
            ])
        if "quantity" in df.columns:
            agg_cols.append(pl.col("quantity").sum().alias("units_sold"))
        if "order_id" in df.columns:
            agg_cols.append(pl.col("order_id").n_unique().alias("order_count"))
        if "unit_price" in df.columns:
            agg_cols.append(pl.col("unit_price").mean().alias("avg_unit_price"))

        if not agg_cols:
            return df

        return df.group_by("category").agg(agg_cols).sort("total_revenue", descending=True)


class CustomerSegmentAggregator(Transformer):
    """Aggregate customer data by tier/segment."""

    @property
    def name(self) -> str:
        return "customer_segment"

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        """Aggregate by customer tier."""
        if "tier" not in df.columns:
            return df

        agg_cols = [pl.col("customer_id").count().alias("customer_count")]
        if "total_amount" in df.columns:
            agg_cols.append(pl.col("total_amount").sum().alias("total_revenue"))
        if "region_id" in df.columns:
            agg_cols.append(pl.col("region_id").n_unique().alias("regions_covered"))

        return df.group_by("tier").agg(agg_cols).sort("customer_count", descending=True)
