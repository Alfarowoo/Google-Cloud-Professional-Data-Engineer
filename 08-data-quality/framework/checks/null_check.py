"""Column-level null rate check with configurable thresholds and
cross-column null correlation analysis."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import polars as pl

from framework.core import QualityCheck, QualityResult, Severity


class NullCheck(QualityCheck):
    """Evaluate null rates for specified columns.

    Parameters:
        columns: Columns to inspect. If empty, every column is checked.
        threshold: Maximum allowed null rate (0..1). Default 0.0 (no nulls).
        severity: Severity when threshold is breached.
        name: Optional override for the check name.
        compute_correlation: If True, also compute cross-column null
            correlation matrix (expensive on wide tables).
    """

    def __init__(
        self,
        columns: Optional[List[str]] = None,
        threshold: float = 0.0,
        severity: Severity = Severity.WARNING,
        name: str = "",
        compute_correlation: bool = False,
    ) -> None:
        super().__init__()
        self.name = name or "NullCheck"
        self._columns = columns
        self.threshold = threshold
        self.severity = severity
        self.compute_correlation = compute_correlation

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self, df: pl.DataFrame, **kwargs: Any) -> QualityResult:
        columns = self._resolve_columns(df)
        total = df.height
        failures: List[Dict[str, Any]] = []
        null_rates: Dict[str, float] = {}
        max_rate = 0.0
        worst_column = ""

        for col in columns:
            null_count = df[col].null_count()
            rate = null_count / total if total > 0 else 0.0
            null_rates[col] = rate
            if rate > max_rate:
                max_rate = rate
                worst_column = col
            if rate > self.threshold:
                failures.append(
                    {
                        "column": col,
                        "null_count": null_count,
                        "null_rate": round(rate, 4),
                        "threshold": self.threshold,
                    }
                )

        passed = max_rate <= self.threshold

        detail_parts = [
            f"Checked {len(columns)} columns, {total} rows",
        ]
        if failures:
            detail_parts.append(
                f"{len(failures)} column(s) exceeded threshold "
                f"(worst: '{worst_column}' @ {max_rate:.2%})"
            )
        else:
            detail_parts.append(
                f"All columns within threshold (max null rate {max_rate:.2%})"
            )

        metadata: Dict[str, Any] = {
            "columns_checked": columns,
            "null_rates": null_rates,
            "worst_column": worst_column,
        }

        # Optional cross-column null correlation
        if self.compute_correlation and len(columns) > 1:
            corr = self._null_correlation(df, columns)
            metadata["null_correlation"] = corr

        return QualityResult(
            check_name=self.name,
            check_type="NullCheck",
            severity=self.severity,
            passed=passed,
            metric_value=max_rate,
            threshold=self.threshold,
            detail=" | ".join(detail_parts),
            failures=failures,
            metadata=metadata,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resolve_columns(self, df: pl.DataFrame) -> List[str]:
        if self._columns:
            return [c for c in self._columns if c in df.columns]
        return df.columns

    @staticmethod
    def _null_correlation(df: pl.DataFrame, columns: List[str]) -> Dict[str, float]:
        """Compute pairwise Pearson correlation of null indicator vectors."""
        import numpy as np

        indicators = np.column_stack(
            [df[col].is_null().to_numpy() for col in columns]
        )
        corr_matrix = np.corrcoef(indicators.T)
        result: Dict[str, float] = {}
        for i in range(len(columns)):
            for j in range(i + 1, len(columns)):
                val = corr_matrix[i, j]
                if not np.isnan(val):
                    result[f"{columns[i]} <-> {columns[j]}"] = round(val, 4)
        return result
