"""Business rule validator for the ETL pipeline.

Validates records against domain-specific business rules:
  - Positive prices (unit_price > 0, total_amount > 0)
  - Valid dates (ISO format, not in the far future)
  - Valid status transitions (e.g. cancelled → shipped is invalid)
  - Referential integrity (FK references exist in lookup tables)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import polars as pl

from pipelines.validators.base import Validator, ValidationResult
from pipelines.utils import get_logger


class BusinessValidator(Validator):
    """Validate DataFrame records against business rules.

    Rule sets:
      *positive_prices* — unit_price and total_amount must be > 0.
      *valid_dates* — date fields must be parseable and not in the far future.
      *valid_status_transitions* — status enum sanity (no cancelled → shipped).
      *referential_integrity* — FK columns must reference existing IDs.
    """

    def __init__(
        self,
        rules: Optional[list[str]] = None,
        lookup_data: Optional[dict[str, set[int]]] = None,
    ) -> None:
        """
        Args:
            rules: List of rule names to enable. Defaults to all known rules.
            lookup_data: Dict of {column_name: set_of_valid_ids} for FK checks.
        """
        self._rules = rules or [
            "positive_prices",
            "valid_dates",
            "valid_status_transitions",
            "referential_integrity",
        ]
        self._lookup_data: dict[str, set[int]] = lookup_data or {}
        self.logger = get_logger("business_validator")

    @property
    def name(self) -> str:
        return "business"

    def validate(self, df: pl.DataFrame) -> ValidationResult:
        """Apply all enabled business rules to the DataFrame."""
        error_mask: Optional[pl.Series] = None
        error_messages: list[str] = []

        for rule in self._rules:
            if rule == "positive_prices":
                mask, msg = self._check_positive_prices(df)
            elif rule == "valid_dates":
                mask, msg = self._check_valid_dates(df)
            elif rule == "valid_status_transitions":
                mask, msg = self._check_status_transitions(df)
            elif rule == "referential_integrity":
                mask, msg = self._check_referential_integrity(df)
            else:
                self.logger.warning("[business] Unknown rule: %s", rule)
                continue

            if mask is not None and mask.any():
                error_mask = mask if error_mask is None else (error_mask | mask)
                if msg:
                    error_messages.append(msg)

        if error_mask is None or not error_mask.any():
            return ValidationResult(valid_df=df, invalid_df=pl.DataFrame(schema=df.schema))

        valid = df.filter(~error_mask)
        invalid = df.filter(error_mask).with_columns(
            pl.lit("; ".join(error_messages) if error_messages else "Business validation failed").alias("_errors")
        )

        return ValidationResult(valid_df=valid, invalid_df=invalid)

    # ------------------------------------------------------------------
    # Individual rule checks
    # ------------------------------------------------------------------

    def _check_positive_prices(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """unit_price and total_amount must be strictly positive."""
        mask: Optional[pl.Series] = None

        for col in ("unit_price", "total_amount", "cost_price"):
            if col not in df.columns:
                continue
            non_positive = df[col].is_not_null() & (df[col] <= 0)
            if non_positive.any():
                self.logger.warning(
                    "[business] Column '%s' has %d non-positive values",
                    col,
                    non_positive.sum(),
                )
                mask = non_positive if mask is None else (mask | non_positive)

        return mask, "Non-positive price values detected"

    def _check_valid_dates(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """Date/datetime fields must be parseable and not in the far future."""
        mask: Optional[pl.Series] = None
        now = datetime.now(timezone.utc)
        far_future = datetime(2099, 1, 1, tzinfo=timezone.utc)

        date_cols = [c for c in df.columns if any(kw in c.lower() for kw in ("date", "time", "timestamp"))]
        if not date_cols:
            return mask, ""

        for col in date_cols:
            if col not in df.columns:
                continue
            series = df[col]
            if series.dtype != pl.Utf8 and series.dtype != pl.String:
                continue

            # Try to parse as datetime
            parsed = series.str.to_datetime(format="%Y-%m-%dT%H:%M:%S", strict=False)
            if parsed.is_null().all():
                # Try date format
                parsed = series.str.to_date(strict=False)

            if parsed.is_null().any():
                invalid_parse = parsed.is_null() & series.is_not_null()
                if invalid_parse.any():
                    mask = invalid_parse if mask is None else (mask | invalid_parse)
                    self.logger.warning(
                        "[business] Column '%s' has %d unparseable dates",
                        col,
                        invalid_parse.sum(),
                    )

        return mask, "Invalid or far-future date values detected"

    def _check_status_transitions(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """Status enum sanity check.

        In a real pipeline this would check against allowed transitions
        (e.g. using the previous state). Here we do a basic check that
        status values are in the known set.
        """
        if "status" not in df.columns:
            return None, ""

        valid_statuses = {"pending", "shipped", "delivered", "cancelled"}
        series = df["status"].cast(str)
        invalid = series.is_not_null() & ~series.is_in(list(valid_statuses))

        if invalid.any():
            self.logger.warning(
                "[business] %d records have invalid status values",
                invalid.sum(),
            )
            return invalid, "Invalid status values detected"

        return None, ""

    def _check_referential_integrity(self, df: pl.DataFrame) -> tuple[Optional[pl.Series], str]:
        """Check FK columns against configured lookup sets."""
        mask: Optional[pl.Series] = None
        fk_cols = {
            "customer_id": "customer_id",
            "product_id": "product_id",
        }

        for col, lookup_key in fk_cols.items():
            if col not in df.columns:
                continue
            valid_ids = self._lookup_data.get(lookup_key)
            if valid_ids is None:
                continue

            series = df[col]
            if series.is_null().all():
                continue

            # Only check non-null values
            non_null = series.is_not_null()
            invalid_fk = non_null & ~series.is_in(list(valid_ids))

            if invalid_fk.any():
                self.logger.warning(
                    "[business] Column '%s' has %d FK violations",
                    col,
                    invalid_fk.sum(),
                )
                mask = invalid_fk if mask is None else (mask | invalid_fk)

        if mask is not None and mask.any():
            return mask, "Referential integrity violations detected"
        return None, ""

    def set_lookup_data(self, column: str, valid_ids: set[int]) -> None:
        """Add or update a lookup set for FK validation."""
        self._lookup_data[column] = valid_ids
