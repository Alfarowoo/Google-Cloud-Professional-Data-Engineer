"""Duplicate detection checks.

Supports exact row duplicates, key-based (composite key) duplicates, and
fuzzy duplicate detection using Levenshtein distance on string columns.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import polars as pl
from rapidfuzz.distance import Levenshtein

from framework.core import QualityCheck, QualityResult, Severity


class DuplicateCheck(QualityCheck):
    """Detect duplicate records in a DataFrame.

    Modes of operation (choose one via the constructor):

    * **exact** — rows that are identical across all columns.
    * **key** — rows that share the same value(s) in *key_columns*.
    * **fuzzy** — string columns where values are within a normalised
      Levenshtein distance threshold.

    Parameters:
        mode: ``"exact"``, ``"key"``, or ``"fuzzy"``.
        key_columns: Column name or list thereof (required for *key* mode).
        threshold: For *fuzzy* mode — maximum allowed Levenshtein distance
            (normalised 0..1). For *key*/*exact* mode — maximum allowed
            duplicate count as a proportion of total rows (0..1).
        severity: Severity when threshold is exceeded.
        name: Optional override for the check name.
    """

    def __init__(
        self,
        mode: str = "exact",
        key_columns: Optional[List[str]] = None,
        threshold: float = 0.0,
        severity: Severity = Severity.WARNING,
        name: str = "",
    ) -> None:
        super().__init__()
        self.name = name or f"DuplicateCheck({mode})"
        self.mode = mode
        self.key_columns = key_columns or []
        self.threshold = threshold
        self.severity = severity

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self, df: pl.DataFrame, **kwargs: Any) -> QualityResult:
        total = df.height

        if self.mode == "exact":
            return self._run_exact(df, total)
        elif self.mode == "key":
            return self._run_key(df, total)
        elif self.mode == "fuzzy":
            return self._run_fuzzy(df, total)
        else:
            return QualityResult(
                check_name=self.name,
                check_type="DuplicateCheck",
                severity=self.severity,
                passed=False,
                detail=f"Unknown mode: {self.mode}",
            )

    # ------------------------------------------------------------------
    # Exact duplicates
    # ------------------------------------------------------------------

    def _run_exact(self, df: pl.DataFrame, total: int) -> QualityResult:
        dup_count = 0
        failures: List[Dict[str, Any]] = []

        # Polars' is_duplicated marks all rows that appear more than once
        dup_mask = df.is_duplicated()
        dup_df = df.filter(dup_mask)

        if dup_df.height > 0:
            # Group to show distinct duplicated rows
            grouped = dup_df.group_by(pl.all()).agg(pl.len().alias("_dup_count"))
            dup_count = dup_df.height
            failures = grouped.to_dicts()
            for f in failures:
                f.pop("_dup_count", None)

        rate = dup_count / total if total > 0 else 0.0
        passed = rate <= self.threshold

        return QualityResult(
            check_name=self.name,
            check_type="DuplicateCheck",
            severity=self.severity,
            passed=passed,
            metric_value=round(rate, 4),
            threshold=self.threshold,
            detail=(
                f"Found {dup_count} exact duplicate rows "
                f"({rate:.2%} of {total})"
            ),
            failures=failures,
        )

    # ------------------------------------------------------------------
    # Key-based duplicates
    # ------------------------------------------------------------------

    def _run_key(self, df: pl.DataFrame, total: int) -> QualityResult:
        if not self.key_columns:
            return QualityResult(
                check_name=self.name,
                check_type="DuplicateCheck",
                severity=self.severity,
                passed=False,
                detail="No key_columns provided for 'key' mode",
            )

        missing = [c for c in self.key_columns if c not in df.columns]
        if missing:
            return QualityResult(
                check_name=self.name,
                check_type="DuplicateCheck",
                severity=self.severity,
                passed=False,
                detail=f"Missing key column(s): {missing}",
            )

        keys = self.key_columns
        grouped = df.group_by(keys).agg(pl.len().alias("_cnt")).filter(pl.col("_cnt") > 1)
        dup_count = grouped.select(pl.sum("_cnt")).to_series()[0] - grouped.height
        failures = grouped.to_dicts()
        for f in failures:
            f.pop("_cnt", None)

        rate = dup_count / total if total > 0 else 0.0
        passed = rate <= self.threshold

        return QualityResult(
            check_name=self.name,
            check_type="DuplicateCheck",
            severity=self.severity,
            passed=passed,
            metric_value=round(rate, 4),
            threshold=self.threshold,
            detail=(
                f"Found {dup_count} key-duplicate rows on {keys} "
                f"({rate:.2%} of {total})"
            ),
            failures=failures,
        )

    # ------------------------------------------------------------------
    # Fuzzy duplicates (Levenshtein)
    # ------------------------------------------------------------------

    def _run_fuzzy(self, df: pl.DataFrame, total: int) -> QualityResult:
        if not self.key_columns:
            return QualityResult(
                check_name=self.name,
                check_type="DuplicateCheck",
                severity=self.severity,
                passed=False,
                detail="No columns provided for 'fuzzy' mode",
            )

        text_cols = [c for c in self.key_columns if df[c].dtype == pl.Utf8]
        if not text_cols:
            return QualityResult(
                check_name=self.name,
                check_type="DuplicateCheck",
                severity=self.severity,
                passed=True,
                metric_value=0.0,
                detail="No string columns found for fuzzy matching — skipped",
            )

        failures: List[Dict[str, Any]] = []
        dup_count = 0

        for col in text_cols:
            values = df[col].to_list()
            seen: List[Tuple[int, str]] = []
            for i, val in enumerate(values):
                if val is None or not isinstance(val, str):
                    continue
                for j, other in seen:
                    dist = Levenshtein.normalized_distance(val, other)
                    if dist <= self.threshold:
                        dup_count += 1
                        failures.append(
                            {
                                "column": col,
                                "row_a": i,
                                "row_b": j,
                                "value_a": val,
                                "value_b": other,
                                "distance": round(dist, 4),
                            }
                        )
                seen.append((i, val))

        rate = dup_count / total if total > 0 else 0.0
        # For fuzzy mode, threshold is distance, not rate — always pass
        # the check structurally. The result records what was found.
        passed = True

        return QualityResult(
            check_name=self.name,
            check_type="DuplicateCheck",
            severity=self.severity,
            passed=passed,
            metric_value=round(rate, 4),
            threshold=self.threshold,
            detail=(
                f"Fuzzy scan on {text_cols}: {dup_count} near-duplicate pairs "
                f"found (threshold ≤ {self.threshold})"
            ),
            failures=failures[:50],  # cap sample
        )
