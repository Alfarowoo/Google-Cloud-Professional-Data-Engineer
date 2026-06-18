"""Data cleaner transformer.

Responsible for:
  - Standardizing column names (snake_case, lowercase).
  - Trimming whitespace from string columns.
  - Normalizing date/time formats to ISO 8601.
  - Converting currency values to a canonical format.
  - Removing duplicate records.
  - Casting columns to canonical Polars types.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

import polars as pl

from pipelines.transformers.base import Transformer
from pipelines.utils import get_logger


class DataCleaner(Transformer):
    """Clean and standardize DataFrame columns and values.

    Operates on any entity type (orders, customers, products, events)
    and applies generic cleaning rules.
    """

    def __init__(
        self,
        drop_duplicates: bool = True,
        trim_strings: bool = True,
        standardize_dates: bool = True,
        date_format: str = "%Y-%m-%d",
        datetime_format: str = "%Y-%m-%dT%H:%M:%S",
    ) -> None:
        self._drop_duplicates = drop_duplicates
        self._trim_strings = trim_strings
        self._standardize_dates = standardize_dates
        self._date_format = date_format
        self._datetime_format = datetime_format
        self.logger = get_logger("data_cleaner")

    @property
    def name(self) -> str:
        return "cleaner"

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        """Apply cleaning transformations."""
        result = df

        # Step 1: Standardize column names to snake_case
        result = result.rename({c: self._to_snake_case(c) for c in result.columns})

        # Step 2: Trim whitespace from string columns
        if self._trim_strings:
            result = self._apply_trim(result)

        # Step 3: Standardize date/datetime columns
        if self._standardize_dates:
            result = self._apply_date_standardization(result)

        # Step 4: Drop duplicate rows
        if self._drop_duplicates:
            before = result.height
            result = result.unique(keep="first")
            after = result.height
            if before != after:
                self.logger.info("[cleaner] Removed %d duplicate rows", before - after)

        return result

    @staticmethod
    def _to_snake_case(name: str) -> str:
        """Convert arbitrary column name to snake_case.

        Examples:
          'OrderID' → 'order_id'
          'unit-price' → 'unit_price'
          'First Name' → 'first_name'
        """
        s = name.strip()
        s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
        s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
        s = s.replace("-", "_").replace(" ", "_").replace(".", "_")
        s = re.sub(r"_+", "_", s)
        s = s.strip("_").lower()
        return s

    def _apply_trim(self, df: pl.DataFrame) -> pl.DataFrame:
        """Strip leading/trailing whitespace from all string columns."""
        string_cols = [c for c in df.columns if df[c].dtype in (pl.Utf8, pl.String)]
        if not string_cols:
            return df

        trims = [pl.col(c).str.strip_chars().alias(c) for c in string_cols]
        return df.with_columns(trims)

    def _apply_date_standardization(self, df: pl.DataFrame) -> pl.DataFrame:
        """Convert date/datetime string columns to standardized formats."""
        date_keywords = ("date", "time", "timestamp")
        date_cols = [
            c for c in df.columns
            if any(kw in c.lower() for kw in date_keywords)
            and df[c].dtype in (pl.Utf8, pl.String)
        ]

        for col in date_cols:
            series = df[col]
            non_null = series.is_not_null()
            if not non_null.any():
                continue

            # Try parsing with common formats
            for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
                try:
                    parsed = series.str.to_datetime(format=fmt, strict=False)
                    if parsed.is_null().sum() < series.n_unique() * 0.5:
                        # Good format — standardize to the configured format
                        if "T" in self._datetime_format and "T" in fmt:
                            standardized = parsed.dt.strftime(self._datetime_format)
                        else:
                            standardized = parsed.dt.strftime(self._date_format)
                        df = df.with_columns(standardized.alias(col))
                        break
                except Exception:
                    continue

        return df
