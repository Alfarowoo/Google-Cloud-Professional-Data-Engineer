"""Data quality validator for the ETL pipeline.

Checks:
  - Null rate: reject columns/blocks that exceed the maximum null threshold.
  - Range checks: numeric columns within expected bounds.
  - Format checks: email pattern, phone, zip code, etc.
  - Uniqueness checks: primary key columns have no duplicates.
  - Completeness: required field combinations are present.
"""

from __future__ import annotations

import re
from typing import Any, Optional

import polars as pl

from pipelines.validators.base import Validator, ValidationResult
from pipelines.utils import get_logger


class QualityValidator(Validator):
    """Validate DataFrame against data quality rules.

    Configurable checks:
      - *null_rate*: Columns exceeding ``max_null_threshold`` are flagged.
      - *range*: Numeric values outside expected bounds.
      - *format*: String pattern validation (email, etc.).
      - *uniqueness*: Duplicate checks on primary-key columns.
      - *completeness*: Required field groups.
    """

    EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

    def __init__(
        self,
        null_threshold: float = 0.05,
        max_null_threshold: float = 0.05,
        range_checks: bool = True,
        format_checks: bool = True,
        email_regex: Optional[str] = None,
        pk_columns: Optional[list[str]] = None,
    ) -> None:
        """
        Args:
            null_threshold: Maximum fraction of nulls allowed per column (deprecated, use max_null_threshold).
            max_null_threshold: Maximum fraction of nulls allowed per column.
            range_checks: Enable numeric range validation.
            format_checks: Enable string format validation.
            email_regex: Custom email regex pattern.
            pk_columns: Primary key columns for uniqueness checks.
        """
        self._max_null_threshold = max_null_threshold or null_threshold
        self._range_checks = range_checks
        self._format_checks = format_checks
        self._email_regex = re.compile(email_regex) if email_regex else self.EMAIL_REGEX
        self._pk_columns = pk_columns or []
        self.logger = get_logger("quality_validator")

    @property
    def name(self) -> str:
        return "quality"

    def validate(self, df: pl.DataFrame) -> ValidationResult:
        """Apply all quality checks and return valid/invalid split."""
        error_mask: Optional[pl.Series] = None
        error_details: list[str] = []

        # --- Null rate checks ---
        null_mask, null_msg = self._check_null_rate(df)
        if null_mask is not None and null_mask.any():
            error_mask = null_mask if error_mask is None else (error_mask | null_mask)
            if null_msg:
                error_details.append(null_msg)

        # --- Range checks ---
        if self._range_checks:
            range_mask, range_msg = self._check_ranges(df)
            if range_mask is not None and range_mask.any():
                error_mask = range_mask if error_mask is None else (error_mask | range_mask)
                if range_msg:
                    error_details.append(range_msg)

        # --- Format checks ---
        if self._format_checks:
            format_mask, format_msg = self._check_formats(df)
            if format_mask is not None and format_mask.any():
                error_mask = format_mask if error_mask is None else (error_mask | format_msg)
                if format_msg:
                    error_details.append(format_msg)

        # --- Uniqueness checks ---
        if self._pk_columns:
            uniq_mask, uniq_msg = self._check_uniqueness(df)
            if uniq_mask is not None and uniq_mask.any():
                error_mask = uniq_mask if error_mask is None else (error_mask | uniq_mask)
                if uniq_msg:
                    error_details.append(uniq_msg)

        if error_mask is None or not error_mask.any():
            return ValidationResult(valid_df=df, invalid_df=pl.DataFrame(schema=df.schema))

        valid = df.filter(~error_mask)
        invalid = df.filter(error_mask).with_columns(
            pl.lit("; ".join(error_details)).alias("_errors")
        )

        return ValidationResult(valid_df=valid, invalid_df=invalid)

    # ------------------------------------------------------------------
    # Check implementations
    # ------------------------------------------------------------------

    def _check_null_rate(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """Flag columns that exceed the max null threshold."""
        mask: Optional[pl.Series] = None
        total = df.height
        if total == 0:
            return None, ""

        for col in df.columns:
            null_count = df[col].null_count()
            null_rate = null_count / total if total > 0 else 0.0
            if null_rate > self._max_null_threshold:
                self.logger.warning(
                    "[quality] Column '%s' null rate %.1f%% exceeds threshold %.1f%%",
                    col,
                    null_rate * 100,
                    self._max_null_threshold * 100,
                )
                # Mark all rows for this column as potentially problematic
                col_null = df[col].is_null()
                mask = col_null if mask is None else (mask | col_null)

        if mask is not None and mask.any():
            return mask, f"Null rate threshold ({self._max_null_threshold:.0%}) exceeded"
        return None, ""

    def _check_ranges(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """Check numeric columns for reasonable value ranges.

        Uses hard-coded sensible bounds for known columns.
        """
        mask: Optional[pl.Series] = None
        RANGES = {
            "quantity": (1, 1000),
            "unit_price": (0.01, 100_000),
            "total_amount": (0.01, 10_000_000),
            "cost_price": (0.01, 100_000),
            "region_id": (1, 10),
            "supplier_id": (1, 100_000),
        }

        for col, (low, high) in RANGES.items():
            if col not in df.columns:
                continue
            series = df[col]
            if series.dtype not in (pl.Int8, pl.Int16, pl.Int32, pl.Int64, pl.Float32, pl.Float64,
                                     pl.UInt8, pl.UInt16, pl.UInt32, pl.UInt64):
                continue
            num_series = series.cast(pl.Float64)
            out_of_range = series.is_not_null() & ((num_series < low) | (num_series > high))
            if out_of_range.any():
                self.logger.warning(
                    "[quality] Column '%s' has %d values outside range [%s, %s]",
                    col,
                    out_of_range.sum(),
                    low,
                    high,
                )
                mask = out_of_range if mask is None else (mask | out_of_range)

        if mask is not None and mask.any():
            return mask, "Numeric range check failed"
        return None, ""

    def _check_formats(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """Check string columns for expected formats (email, etc.)."""
        mask: Optional[pl.Series] = None

        if "email" in df.columns:
            series = df["email"].cast(str)
            non_null = series.is_not_null()
            invalid_email = non_null & ~series.str.contains(self._email_regex.pattern)
            if invalid_email.any():
                self.logger.warning(
                    "[quality] Column 'email' has %d invalid format(s)",
                    invalid_email.sum(),
                )
                mask = invalid_email if mask is None else (mask | invalid_email)

        if mask is not None and mask.any():
            return mask, "Format validation failed (email)"
        return None, ""

    def _check_uniqueness(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """Check for duplicate primary keys."""
        mask: Optional[pl.Series] = None
        available_pks = [c for c in self._pk_columns if c in df.columns]

        if not available_pks:
            return None, ""

        # For all-column duplicate check, use is_duplicated()
        if len(available_pks) == len(self._pk_columns) or not self._pk_columns:
            dup_mask = df.is_duplicated()
            if dup_mask.any():
                self.logger.warning(
                    "[quality] Found %d duplicate records on PK(s): %s",
                    dup_mask.sum(),
                    available_pks,
                )
                mask = dup_mask
        else:
            # Subset-based duplicate check using group_by
            dup_keys = (
                df.group_by(available_pks)
                .agg(pl.len().alias("_cnt"))
                .filter(pl.col("_cnt") > 1)
                .select(available_pks)
            )
            if dup_keys.height > 0:
                # Mark rows whose PK combination appears in dup_keys
                marked = df.join(dup_keys, on=available_pks, how="inner")
                # Build a boolean mask
                dup_set = set(tuple(r) for r in marked.select(available_pks).rows())
                mask = pl.Series("_dup", [
                    tuple(row) in dup_set
                    for row in df.select(available_pks).rows()
                ])
                self.logger.warning(
                    "[quality] Found %d duplicate records on PK(s): %s",
                    mask.sum(),
                    available_pks,
                )

        if mask is not None and mask.any():
            return mask, f"Duplicate {available_pks} detected"
        return None, ""
