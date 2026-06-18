"""Referential integrity checks.

Validates foreign key relationships, detects orphan records, and measures
referential completeness.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import polars as pl

from framework.core import QualityCheck, QualityResult, Severity


class ReferentialIntegrityCheck(QualityCheck):
    """Validate that values in a child (source) column exist in a parent
    (reference) column.

    Capabilities:

    * **Foreign key validation**: every value in *child_column* must appear
      in *parent_column*.
    * **Orphan detection**: values in *child_column* that are NOT present
      in *parent_column*.
    * **Referential completeness**: proportion of child records with a valid
      parent reference.

    Parameters:
        child_column: Column in the primary DataFrame that references a
            parent key.
        parent_column: Column in the parent DataFrame (passed via
            ``parent_df`` kwarg to :meth:`run`, or via *parent_df* if set
            here).
        parent_df: Optional parent DataFrame (can also be passed at
            run-time via ``parent_df=...``).
        threshold: Maximum allowed orphan proportion (0..1). Default 0.
        severity: Severity when threshold is breached.
        name: Optional override for the check name.
    """

    def __init__(
        self,
        child_column: str = "",
        parent_column: str = "",
        parent_df: Optional[pl.DataFrame] = None,
        threshold: float = 0.0,
        severity: Severity = Severity.CRITICAL,
        name: str = "",
    ) -> None:
        super().__init__()
        self.name = name or "ReferentialIntegrityCheck"
        self.child_column = child_column
        self.parent_column = parent_column
        self.parent_df = parent_df
        self.threshold = threshold
        self.severity = severity

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self, df: pl.DataFrame, **kwargs: Any) -> QualityResult:
        child_col = self.child_column
        parent_col = kwargs.get("parent_column", self.parent_column)
        parent_df: Optional[pl.DataFrame] = kwargs.get("parent_df", self.parent_df)

        # --- Guard: column presence ---
        if not child_col or child_col not in df.columns:
            return QualityResult(
                check_name=self.name,
                check_type="ReferentialIntegrityCheck",
                severity=self.severity,
                passed=False,
                detail=f"Child column '{child_col}' not found in DataFrame",
            )

        if parent_df is None:
            return QualityResult(
                check_name=self.name,
                check_type="ReferentialIntegrityCheck",
                severity=self.severity,
                passed=False,
                detail="No parent_df provided — cannot validate references",
            )

        if not parent_col or parent_col not in parent_df.columns:
            return QualityResult(
                check_name=self.name,
                check_type="ReferentialIntegrityCheck",
                severity=self.severity,
                passed=False,
                detail=f"Parent column '{parent_col}' not found in parent DataFrame",
            )

        # --- Compute ---
        total = df.height
        child_values = df[child_col]
        parent_values = parent_df[parent_col]

        # Exclude nulls from orphan check
        non_null_mask = child_values.is_not_null()
        non_null_df = df.filter(non_null_mask)
        non_null_total = non_null_df.height

        if non_null_total == 0:
            return QualityResult(
                check_name=self.name,
                check_type="ReferentialIntegrityCheck",
                severity=self.severity,
                passed=True,
                metric_value=1.0,
                detail="No non-null child values to validate",
            )

        parent_set = set(parent_values.drop_nulls().unique().to_list())

        # Orphan rows
        orphan_mask = ~non_null_df[child_col].is_in(list(parent_set))
        orphans = non_null_df.filter(orphan_mask)
        orphan_count = orphans.height
        orphan_rate = orphan_count / non_null_total if non_null_total > 0 else 0.0

        passed = orphan_rate <= self.threshold
        completeness = 1.0 - orphan_rate

        # Build failure detail
        failures: List[Dict[str, Any]] = []
        if orphan_count > 0:
            for row in orphans.head(20).to_dicts():
                failures.append(
                    {
                        "child_column": child_col,
                        "parent_column": parent_col,
                        "orphan_value": row.get(child_col),
                    }
                )

        detail = (
            f"Child: '{child_col}' → Parent: '{parent_col}' | "
            f"{orphan_count} orphans / {non_null_total} non-null "
            f"({orphan_rate:.2%}) | "
            f"Completeness: {completeness:.2%}"
        )

        return QualityResult(
            check_name=self.name,
            check_type="ReferentialIntegrityCheck",
            severity=self.severity,
            passed=passed,
            metric_value=round(completeness, 4),
            threshold=self.threshold,
            detail=detail,
            failures=failures,
            metadata={
                "orphan_count": orphan_count,
                "non_null_total": non_null_total,
                "completeness": round(completeness, 4),
                "orphan_rate": round(orphan_rate, 4),
            },
        )
