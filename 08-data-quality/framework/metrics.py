"""Quality metrics computation.

Calculates overall and dimension-level data quality scores and supports
trend tracking across report runs.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from framework.core import QualityReport, Severity


# ---------------------------------------------------------------------------
# QualityMetrics
# ---------------------------------------------------------------------------


@dataclass
class QualityMetrics:
    """Compute data-quality dimension scores from a :class:`QualityReport`.

    Scores are always in the range [0.0, 1.0] where 1.0 is perfect.

    Dimensions:

    * **Overall DQ Score** — weighted average of all dimension scores.
    * **Completeness** — proportion of non-null values in checked columns.
    * **Accuracy** — proportion of records that pass range / pattern /
      referential-integrity checks.
    * **Consistency** — proportion of records that pass schema, type, and
      duplicate checks.
    * **Timeliness** — (placeholder) proportion of records within expected
      date ranges.

    Attributes:
        report: The source quality report.
        overall: Overall DQ Score (0..1).
        completeness: Completeness dimension score.
        accuracy: Accuracy dimension score.
        consistency: Consistency dimension score.
        timeliness: Timeliness dimension score.
        trend_previous: Optional previous overall score for trend comparison.
    """

    report: QualityReport
    overall: float = 0.0
    completeness: float = 0.0
    accuracy: float = 0.0
    consistency: float = 0.0
    timeliness: float = 0.0
    trend_previous: Optional[float] = None

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_report(cls, report: QualityReport) -> "QualityMetrics":
        """Compute all quality dimensions from the given report."""
        metrics = cls(report=report)
        metrics._compute_all()
        return metrics

    # ------------------------------------------------------------------
    # Computation
    # ------------------------------------------------------------------

    def _compute_all(self) -> None:
        results = self.report.results

        # --- Completeness ---
        completeness_results = [
            r for r in results
            if r.check_type == "NullCheck" and r.metric_value is not None
        ]
        if completeness_results:
            avg_null_rate = sum(r.metric_value for r in completeness_results) / len(completeness_results)
            self.completeness = round(1.0 - avg_null_rate, 4)
        else:
            self.completeness = 1.0

        # --- Accuracy ---
        accuracy_types = {"RangeCheck", "ReferentialIntegrityCheck", "BusinessRuleCheck"}
        acc_results = [r for r in results if r.check_type in accuracy_types]
        if acc_results:
            self.accuracy = sum(1 for r in acc_results if r.passed) / len(acc_results)
        else:
            self.accuracy = 1.0

        # --- Consistency ---
        consistency_types = {"SchemaCheck", "DuplicateCheck", "RequiredColumnCheck"}
        con_results = [r for r in results if r.check_type in consistency_types]
        if con_results:
            self.consistency = sum(1 for r in con_results if r.passed) / len(con_results)
        else:
            self.consistency = 1.0

        # --- Timeliness ---
        timeliness_results = [
            r for r in results
            if r.check_type == "RangeCheck"
            and "date" in r.check_name.lower() or "date" in r.detail.lower()
        ]
        if timeliness_results:
            self.timeliness = sum(1 for r in timeliness_results if r.passed) / len(timeliness_results)
        else:
            self.timeliness = 1.0

        # --- Overall ---
        self.overall = round(
            0.35 * self.completeness
            + 0.30 * self.accuracy
            + 0.20 * self.consistency
            + 0.15 * self.timeliness,
            4,
        )

    # ------------------------------------------------------------------
    # Trend tracking
    # ------------------------------------------------------------------

    def load_trend(self, history_path: str) -> Optional[float]:
        """Load the previous overall score from a JSON history file and
        store it in *trend_previous*."""
        if not os.path.exists(history_path):
            return None
        try:
            with open(history_path, "r") as fh:
                records = json.load(fh)
            if isinstance(records, list) and len(records) > 0:
                prev = records[-1].get("overall", self.overall)
                self.trend_previous = prev
                return prev
        except (json.JSONDecodeError, KeyError):
            pass
        return None

    def trend_direction(self) -> str:
        """Return ``"up"``, ``"down"``, or ``"stable"`` relative to the
        previous run."""
        if self.trend_previous is None:
            return "stable"
        diff = self.overall - self.trend_previous
        if diff > 0.01:
            return "up"
        elif diff < -0.01:
            return "down"
        return "stable"

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "overall": self.overall,
            "completeness": self.completeness,
            "accuracy": self.accuracy,
            "consistency": self.consistency,
            "timeliness": self.timeliness,
            "trend_previous": self.trend_previous,
            "trend_direction": self.trend_direction(),
        }
