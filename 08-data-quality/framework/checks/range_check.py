"""Range and pattern validation checks.

Supports numeric range validation (min/max/percentile), date range validation,
string length validation, and regex pattern matching.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import polars as pl

from framework.core import QualityCheck, QualityResult, Severity


# ---------------------------------------------------------------------------
# RangeCheck
# ---------------------------------------------------------------------------


class RangeCheck(QualityCheck):
    """Validate column values against range or pattern constraints.

    Capabilities (configured via constructor parameters):

    * **Numeric range**: set *min_value* / *max_value* or *percentile_range*
      for numeric columns.
    * **Date range**: set *min_date* / *max_date* for date columns.
    * **String length**: set *min_length* / *max_length* for string columns.
    * **Pattern**: set *pattern* (regex) for string columns.

    Parameters:
        column: The column to validate.
        min_value: Minimum allowed numeric value.
        max_value: Maximum allowed numeric value.
        percentile_range: Tuple ``(lower_pct, upper_pct)``, e.g. ``(0.05, 0.95)``
            to flag values outside the 5th–95th percentile window.
        min_date: Minimum allowed date (string or datetime).
        max_date: Maximum allowed date (string or datetime).
        min_length: Minimum string length (inclusive).
        max_length: Maximum string length (inclusive).
        pattern: Regex pattern the value must match (full-match, not search).
        threshold: Max allowed failure proportion (0..1). Default 0.
        severity: Severity when threshold is breached.
        name: Optional override for the check name.
    """

    def __init__(
        self,
        column: str = "",
        min_value: Optional[float] = None,
        max_value: Optional[float] = None,
        percentile_range: Optional[tuple] = None,
        min_date: Any = None,
        max_date: Any = None,
        min_length: Optional[int] = None,
        max_length: Optional[int] = None,
        pattern: Optional[str] = None,
        threshold: float = 0.0,
        severity: Severity = Severity.WARNING,
        name: str = "",
    ) -> None:
        super().__init__()
        self.name = name or "RangeCheck"
        self.column = column
        self.min_value = min_value
        self.max_value = max_value
        self.percentile_range = percentile_range
        self.min_date = min_date
        self.max_date = max_date
        self.min_length = min_length
        self.max_length = max_length
        self.pattern = pattern
        self.threshold = threshold
        self.severity = severity

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self, df: pl.DataFrame, **kwargs: Any) -> QualityResult:
        if not self.column or self.column not in df.columns:
            return QualityResult(
                check_name=self.name,
                check_type="RangeCheck",
                severity=self.severity,
                passed=False,
                detail=f"Column '{self.column}' not found in DataFrame",
            )

        total = df.height
        col = self.column

        failures: List[Dict[str, Any]] = []
        failure_mask = pl.Series([False] * total, dtype=pl.Boolean)

        # --- Numeric range ---
        if df[col].dtype.is_numeric():
            failure_mask = self._check_numeric(df, col, failure_mask)

        # --- Date range ---
        if df[col].dtype in (pl.Date, pl.Datetime):
            failure_mask = self._check_date(df, col, failure_mask)

        # --- String length & pattern ---
        if df[col].dtype == pl.Utf8:
            failure_mask = self._check_string(df, col, failure_mask)

        num_failures = int(failure_mask.sum())
        rate = num_failures / total if total > 0 else 0.0
        passed = rate <= self.threshold

        if num_failures > 0:
            bad = df.filter(failure_mask)
            # Collect sample failures
            for row in bad.head(20).to_dicts():
                row["column"] = col
                failures.append(row)

        # Build detail
        constraints = []
        if self.min_value is not None:
            constraints.append(f"min={self.min_value}")
        if self.max_value is not None:
            constraints.append(f"max={self.max_value}")
        if self.percentile_range:
            constraints.append(f"percentile={self.percentile_range}")
        if self.min_date is not None:
            constraints.append(f"min_date={self.min_date}")
        if self.max_date is not None:
            constraints.append(f"max_date={self.max_date}")
        if self.min_length is not None:
            constraints.append(f"min_length={self.min_length}")
        if self.max_length is not None:
            constraints.append(f"max_length={self.max_length}")
        if self.pattern:
            constraints.append(f"pattern=/{self.pattern}/")

        detail = (
            f"Column '{col}': {num_failures}/{total} failures "
            f"({rate:.2%}) | constraints: {', '.join(constraints)}"
        )

        return QualityResult(
            check_name=self.name,
            check_type="RangeCheck",
            severity=self.severity,
            passed=passed,
            metric_value=round(rate, 4),
            threshold=self.threshold,
            detail=detail,
            failures=failures,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _check_numeric(
        self, df: pl.DataFrame, col: str, mask: pl.Series
    ) -> pl.Series:
        series = df[col]

        if self.min_value is not None:
            mask = mask | (series < self.min_value)
        if self.max_value is not None:
            mask = mask | (series > self.max_value)
        if self.percentile_range is not None:
            lower, upper = self.percentile_range
            q_low = series.quantile(lower)
            q_high = series.quantile(upper)
            mask = mask | (series < q_low) | (series > q_high)

        return mask

    def _check_date(
        self, df: pl.DataFrame, col: str, mask: pl.Series
    ) -> pl.Series:
        series = df[col]
        import datetime as dt

        if self.min_date is not None and self.min_date != "":
            min_dt = (
                dt.datetime.fromisoformat(self.min_date)
                if isinstance(self.min_date, str)
                else self.min_date
            )
            mask = mask | (series < min_dt)
        if self.max_date is not None and self.max_date != "":
            max_dt = (
                dt.datetime.fromisoformat(self.max_date)
                if isinstance(self.max_date, str)
                else self.max_date
            )
            mask = mask | (series > max_dt)

        return mask

    def _check_string(
        self, df: pl.DataFrame, col: str, mask: pl.Series
    ) -> pl.Series:
        series = df[col]

        if self.min_length is not None:
            mask = mask | (series.str.len_chars() < self.min_length)
        if self.max_length is not None:
            mask = mask | (series.str.len_chars() > self.max_length)
        if self.pattern is not None:
            compiled = re.compile(self.pattern)
            # Polars str.contains for full match: anchor the pattern
            full_pattern = f"^{self.pattern}$"
            mask = mask | (~series.str.contains(full_pattern))

        return mask
