"""Data enricher transformer.

Enriches records with calculated fields and lookup-based augmentations:
  - Add derived fields (e.g. margin, tax, total_weight).
  - Add date-based dimensions (year, month, day, quarter, day_of_week).
  - Add customer tier descriptions from a lookup.
  - Add product category labels.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

import polars as pl

from pipelines.transformers.base import Transformer
from pipelines.utils import get_logger


class DataEnricher(Transformer):
    """Enrich DataFrames with calculated fields and lookups.

    Entity-specific enrichment is triggered based on column presence.
    """

    def __init__(
        self,
        add_date_dimensions: bool = True,
        add_margin: bool = True,
        add_tax: bool = True,
        tax_rate: float = 0.08,
        lookup_tables: Optional[dict[str, pl.DataFrame]] = None,
    ) -> None:
        """
        Args:
            add_date_dimensions: Extract year/month/day/etc. from date columns.
            add_margin: Calculate profit margin when cost_price is available.
            add_tax: Calculate tax amount when total_amount is available.
            tax_rate: Tax rate as a decimal (default 8%).
            lookup_tables: Dict of {entity_name: DataFrame} for enrichment lookups.
        """
        self._add_date_dimensions = add_date_dimensions
        self._add_margin = add_margin
        self._add_tax = add_tax
        self._tax_rate = tax_rate
        self._lookup_tables: dict[str, pl.DataFrame] = lookup_tables or {}
        self.logger = get_logger("data_enricher")

    @property
    def name(self) -> str:
        return "enricher"

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        """Apply enrichment transformations."""
        result = df

        # --- Date dimensions ---
        if self._add_date_dimensions:
            result = self._enrich_date_dimensions(result)

        # --- Margin calculation (orders/products) ---
        if self._add_margin and "cost_price" in result.columns and "unit_price" in result.columns:
            result = result.with_columns(
                ((pl.col("unit_price") - pl.col("cost_price")) / pl.col("unit_price") * 100)
                .round(2)
                .alias("margin_pct")
            )
            result = result.with_columns(
                (pl.col("unit_price") - pl.col("cost_price"))
                .round(2)
                .alias("margin_amount")
            )

        # --- Total with tax (orders) ---
        if self._add_tax and "total_amount" in result.columns:
            result = result.with_columns(
                (pl.col("total_amount") * self._tax_rate).round(2).alias("tax_amount"),
                (pl.col("total_amount") * (1 + self._tax_rate)).round(2).alias("total_with_tax"),
            )

        # --- Line total (if quantity and unit_price exist) ---
        if "quantity" in result.columns and "unit_price" in result.columns and "total_amount" not in result.columns:
            result = result.with_columns(
                (pl.col("quantity") * pl.col("unit_price")).round(2).alias("total_amount"),
            )

        # --- Customer tier enrichment ---
        if "tier" in result.columns:
            tier_map = {
                "bronze": 1,
                "silver": 2,
                "gold": 3,
                "platinum": 4,
            }
            result = result.with_columns(
                pl.col("tier")
                .replace_strict(tier_map, default=0)
                .alias("tier_rank")
            )

        # --- Category enrichment ---
        if "category" in result.columns:
            # Determine department/group from category
            electronics = {"Electronics", "Computers", "Phones"}
            clothing = {"Clothing", "Apparel", "Shoes"}
            home = {"Home & Garden", "Furniture", "Kitchen"}

            result = result.with_columns(
                pl.when(pl.col("category").is_in(list(electronics)))
                .then(pl.lit("Electronics & Tech"))
                .when(pl.col("category").is_in(list(clothing)))
                .then(pl.lit("Fashion"))
                .when(pl.col("category").is_in(list(home)))
                .then(pl.lit("Home & Living"))
                .otherwise(pl.lit("Other"))
                .alias("department")
            )

        # --- Channel normalization ---
        if "channel" in result.columns:
            result = result.with_columns(
                pl.when(pl.col("channel").str.to_lowercase().str.contains("web|online"))
                .then(pl.lit("online"))
                .when(pl.col("channel").str.to_lowercase().str.contains("mobile|app"))
                .then(pl.lit("mobile"))
                .when(pl.col("channel").str.to_lowercase().str.contains("store|physical|pos"))
                .then(pl.lit("in_store"))
                .otherwise(pl.col("channel"))
                .alias("channel_group")
            )

        return result

    def _enrich_date_dimensions(self, df: pl.DataFrame) -> pl.DataFrame:
        """Extract date parts from date/datetime columns.

        Adds columns like ``order_year``, ``order_month``, ``order_day``, etc.
        if an ``order_date`` or ``date`` column exists.
        """
        date_col = None
        for candidate in ("order_date", "date", "signup_date", "timestamp", "created_at"):
            if candidate in df.columns:
                date_col = candidate
                break

        if date_col is None:
            return df

        series = df[date_col]
        if series.dtype not in (pl.Utf8, pl.String):
            return df

        # Parse to datetime
        try:
            parsed = series.str.to_datetime(format="%Y-%m-%dT%H:%M:%S", strict=False)
            if parsed.is_null().all():
                parsed = series.str.to_date(strict=False)
        except Exception:
            return df

        if parsed.is_null().all():
            return df

        col_prefix = date_col.replace("_date", "").replace("_timestamp", "").replace("_at", "")
        if col_prefix:
            col_prefix += "_"

        return df.with_columns([
            parsed.dt.year().alias(f"{col_prefix}year"),
            parsed.dt.month().alias(f"{col_prefix}month"),
            parsed.dt.day().alias(f"{col_prefix}day"),
            parsed.dt.quarter().alias(f"{col_prefix}quarter"),
            parsed.dt.weekday().alias(f"{col_prefix}day_of_week"),
            parsed.dt.ordinal_day().alias(f"{col_prefix}day_of_year"),
        ])
