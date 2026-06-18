"""Core data quality engine.

Provides the base abstractions for all quality checks, a structured result
model with severity levels, a report collector, and the orchestrator runner.
"""

from __future__ import annotations

import abc
import datetime
from datetime import UTC
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Type

import polars as pl

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Severity
# ---------------------------------------------------------------------------


class Severity(str, Enum):
    """Severity levels for quality check results."""

    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    SUGGESTION = "SUGGESTION"


# ---------------------------------------------------------------------------
# QualityResult
# ---------------------------------------------------------------------------


@dataclass
class QualityResult:
    """The outcome of a single quality check execution.

    Attributes:
        check_name: Human-readable name of the check.
        check_type: Class name or type tag (e.g. "NullCheck").
        severity: Severity level of the rule / check.
        passed: Whether the check passed (no failures).
        metric_value: Numeric value produced by the check (e.g. null rate).
        threshold: The threshold this check was compared against (if applicable).
        detail: Human-readable summary of what happened.
        failures: Optional list of dicts with per-row or per-column failure detail.
        execution_time_ms: Wall-clock time spent running the check.
        timestamp: When the check ran.
        metadata: Arbitrary extra key/value data.
    """

    check_name: str
    check_type: str
    severity: Severity = Severity.WARNING
    passed: bool = True
    metric_value: Optional[float] = None
    threshold: Optional[float] = None
    detail: str = ""
    failures: List[Dict[str, Any]] = field(default_factory=list)
    execution_time_ms: float = 0.0
    timestamp: datetime.datetime = field(default_factory=lambda: datetime.datetime.now(UTC))
    metadata: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# QualityCheck  (base class)
# ---------------------------------------------------------------------------


class QualityCheck(abc.ABC):
    """Abstract base for all quality checks.

    Subclasses must implement :meth:`run` which accepts a Polars DataFrame
    (and optionally extra keyword arguments) and returns a :class:`QualityResult`.
    """

    name: str = ""
    description: str = ""
    severity: Severity = Severity.WARNING

    def __init__(self) -> None:
        self.name = self.name or self.__class__.__name__

    @abc.abstractmethod
    def run(self, df: pl.DataFrame, **kwargs: Any) -> QualityResult:
        """Execute this check against *df* and return a result."""
        ...


# ---------------------------------------------------------------------------
# QualityRule  (business rules loaded from YAML)
# ---------------------------------------------------------------------------


class QualityRule(QualityCheck):
    """A declarative rule, typically loaded from a YAML file.

    Supports several rule modes:

    * **query** — a SQL-like COUNT query that returns the number of failures.
    * **allowed_values** — checks that a column's values belong to a set.
    * **pattern** — validates column values against a regular expression.
    * **expression** — evaluates a Python expression across columns.
    """

    def __init__(
        self,
        name: str,
        description: str = "",
        severity: Severity = Severity.WARNING,
        table: str = "",
        query: Optional[str] = None,
        column: Optional[str] = None,
        allowed_values: Optional[List[Any]] = None,
        pattern: Optional[str] = None,
        expression: Optional[str] = None,
        threshold: float = 0.0,
    ) -> None:
        super().__init__()
        self.name = name
        self.description = description
        self.severity = severity
        self.table = table
        self._query = query
        self.column = column
        self.allowed_values = allowed_values
        self.pattern = pattern
        self.expression = expression
        self.threshold = threshold

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def format_query(self, table_name: str) -> Optional[str]:
        """Render the SQL-like query with *table_name* substituted in."""
        if self._query is None:
            return None
        return self._query.format(table=table_name)

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self, df: pl.DataFrame, **kwargs: Any) -> QualityResult:
        """Evaluate the rule against *df*.

        Delegates to the appropriate handler based on which field is set:
        ``query``, ``allowed_values``, ``pattern``, or ``expression``.
        """
        import re

        num_failures = 0
        total = df.height
        failures: List[Dict[str, Any]] = []

        # 1. Query mode — run Polars SQL
        if self._query is not None:
            rendered = self._query.format(table="self")
            try:
                result_df = df.sql(rendered)
                num_failures = result_df.select(pl.all().first()).to_series()[0]
                if isinstance(num_failures, (int, float)):
                    num_failures = int(num_failures)
                else:
                    num_failures = int(num_failures.item() if hasattr(num_failures, "item") else num_failures)
            except Exception as exc:
                return QualityResult(
                    check_name=self.name,
                    check_type="BusinessRuleCheck",
                    severity=self.severity,
                    passed=False,
                    detail=f"Query execution error: {exc}",
                )

        # 2. Allowed-values mode
        elif self.allowed_values is not None and self.column is not None:
            allowed = set(self.allowed_values)
            mask = ~df[self.column].is_in(list(allowed))
            bad = df.filter(mask)
            num_failures = bad.height
            failures = bad.select([pl.col(self.column)]).to_dicts()

        # 3. Pattern mode
        elif self.pattern is not None and self.column is not None:
            compiled = re.compile(self.pattern)
            if df[self.column].dtype == pl.Utf8:
                mask = ~df[self.column].str.contains(compiled)
            else:
                mask = pl.Series([False] * df.height, dtype=pl.Boolean)
            bad = df.filter(mask)
            num_failures = bad.height
            failures = bad.select([pl.col(self.column)]).to_dicts()

        # 4. Expression mode — safe eval across rows
        elif self.expression is not None:
            from framework.safe_eval import safe_eval, SafeExpressionError

            try:
                # Quick syntax validation via compile (still safe — only checks syntax)
                compile(self.expression, "<rule>", "eval")
            except SyntaxError as exc:
                return QualityResult(
                    check_name=self.name,
                    check_type="BusinessRuleCheck",
                    severity=self.severity,
                    passed=False,
                    detail=f"Expression syntax error: {exc}",
                )
            # Build a boolean mask per row using safe_eval
            passed_mask = pl.Series([True] * df.height, dtype=pl.Boolean)
            for i, row in enumerate(df.iter_rows(named=True)):
                try:
                    result = safe_eval(self.expression, row)
                except (SafeExpressionError, Exception):
                    result = False
                if not result:
                    passed_mask[i] = False

            bad = df.filter(~passed_mask)
            num_failures = bad.height
            failures = bad.to_dicts() if num_failures > 0 else []

        # --- Assemble result ---
        passed = num_failures <= self.threshold
        detail_parts = []
        if passed:
            detail_parts.append(f"Passed ({num_failures} failures, threshold {self.threshold})")
        else:
            detail_parts.append(f"FAILED — {num_failures} failures (threshold {self.threshold})")
        if failures:
            detail_parts.append(f"Sample failures: {failures[:5]}")

        return QualityResult(
            check_name=self.name,
            check_type="BusinessRuleCheck",
            severity=self.severity,
            passed=passed,
            metric_value=float(num_failures),
            threshold=float(self.threshold),
            detail=" | ".join(detail_parts),
            failures=failures,
        )


# ---------------------------------------------------------------------------
# QualityReport
# ---------------------------------------------------------------------------


@dataclass
class QualityReport:
    """Collects zero or more :class:`QualityResult` instances and provides
    summary statistics.

    Typical usage::

        report = QualityReport(dataset="01-data-lake/curated")
        report.add(result_1)
        report.add(result_2)
        ...
        print(report.summary())
    """

    dataset: str = ""
    results: List[QualityResult] = field(default_factory=list)
    start_time: datetime.datetime = field(default_factory=lambda: datetime.datetime.now(UTC))
    end_time: Optional[datetime.datetime] = None

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def add(self, result: QualityResult) -> None:
        """Append a single result."""
        self.results.append(result)

    def extend(self, results: Sequence[QualityResult]) -> None:
        """Append multiple results."""
        self.results.extend(results)

    def close(self) -> None:
        """Mark the report as finished by setting *end_time*."""
        self.end_time = datetime.datetime.now(UTC)

    # ------------------------------------------------------------------
    # Computed properties
    # ------------------------------------------------------------------

    @property
    def total_checks(self) -> int:
        return len(self.results)

    @property
    def passed_checks(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def failed_checks(self) -> int:
        return sum(1 for r in self.results if not r.passed)

    @property
    def pass_rate(self) -> float:
        if not self.results:
            return 1.0
        return self.passed_checks / self.total_checks

    @property
    def severity_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {s.value: 0 for s in Severity}
        for r in self.results:
            counts[r.severity.value] += 1
        return counts

    @property
    def failures_by_severity(self) -> Dict[str, int]:
        counts: Dict[str, int] = {s.value: 0 for s in Severity}
        for r in self.results:
            if not r.passed:
                counts[r.severity.value] += 1
        return counts

    def duration_seconds(self) -> float:
        if self.end_time is None:
            return 0.0
        return (self.end_time - self.start_time).total_seconds()

    def summary(self) -> str:
        """Return a human-readable one-line summary."""
        return (
            f"[{self.dataset}] {self.passed_checks}/{self.total_checks} checks passed "
            f"({self.pass_rate:.1%}) — "
            f"failures by severity: {self.failures_by_severity}"
        )

    def to_dicts(self) -> List[Dict[str, Any]]:
        """Export all results as plain dicts (useful for serialisation)."""
        out: List[Dict[str, Any]] = []
        for r in self.results:
            out.append(
                {
                    "check_name": r.check_name,
                    "check_type": r.check_type,
                    "severity": r.severity.value,
                    "passed": r.passed,
                    "metric_value": r.metric_value,
                    "threshold": r.threshold,
                    "detail": r.detail,
                    "execution_time_ms": r.execution_time_ms,
                    "timestamp": r.timestamp.isoformat(),
                    "failures": r.failures[:10],  # cap sample
                }
            )
        return out


# ---------------------------------------------------------------------------
# QualityRunner
# ---------------------------------------------------------------------------


class QualityRunner:
    """Orchestrates the execution of quality checks against a Polars DataFrame.

    Example::

        df = pl.read_parquet("data/")
        runner = QualityRunner(dataset="my_dataset")
        runner.register_check(NullCheck(threshold=0.05))
        runner.register_check(DuplicateCheck(key_columns=["id"]))
        report = runner.run_all(df)
        print(report.summary())
    """

    def __init__(self, dataset: str = "") -> None:
        self.dataset = dataset
        self._checks: List[QualityCheck] = []

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register_check(self, check: QualityCheck) -> None:
        """Register a single check."""
        self._checks.append(check)

    def register_checks(self, checks: Sequence[QualityCheck]) -> None:
        """Register multiple checks at once."""
        self._checks.extend(checks)

    def register_rules_from_yaml(self, yaml_path: str, table: str = "") -> None:
        """Load :class:`QualityRule` instances from a YAML file and register
        them.

        Expected YAML structure::

            rules:
              - name: "positive_prices"
                description: "All prices must be positive"
                severity: CRITICAL
                query: "SELECT COUNT(*) FROM {table} WHERE unit_price <= 0"
        """
        import yaml

        with open(yaml_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)

        for entry in data.get("rules", []):
            rule = QualityRule(
                name=entry["name"],
                description=entry.get("description", ""),
                severity=Severity(entry.get("severity", "WARNING")),
                table=table or entry.get("table", ""),
                query=entry.get("query"),
                column=entry.get("column"),
                allowed_values=entry.get("allowed_values"),
                pattern=entry.get("pattern"),
                expression=entry.get("expression"),
                threshold=entry.get("threshold", 0),
            )
            self.register_check(rule)

    @property
    def registered_checks(self) -> List[str]:
        """Names of all registered checks (for display)."""
        return [c.name for c in self._checks]

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run_all(self, df: pl.DataFrame, **kwargs: Any) -> QualityReport:
        """Execute every registered check against *df* and return a
        :class:`QualityReport`.

        Each check is timed individually; failures do not halt execution.
        """
        report = QualityReport(dataset=self.dataset)

        for check in self._checks:
            import time

            t0 = time.perf_counter()
            try:
                result = check.run(df, **kwargs)
            except Exception as exc:
                result = QualityResult(
                    check_name=check.name,
                    check_type=type(check).__name__,
                    severity=check.severity,
                    passed=False,
                    detail=f"Unhandled exception: {exc}",
                    metadata={"error": str(exc)},
                )
                logger.exception("Check %s raised an exception", check.name)
            elapsed = time.perf_counter() - t0
            result.execution_time_ms = round(elapsed * 1000, 2)
            report.add(result)

        report.close()
        return report
