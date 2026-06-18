"""Alerting module.

Dispatches quality check alerts to configured channels: console (rich
formatted) and file-based JSON logs. Supports threshold-based escalation.
"""

from __future__ import annotations

import datetime
from datetime import UTC
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from framework.core import QualityReport, QualityResult, Severity

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# AlertLevel
# ---------------------------------------------------------------------------


class AlertLevel:
    """Alert severity levels mapped from check severity + escalation."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# ---------------------------------------------------------------------------
# AlertRecord
# ---------------------------------------------------------------------------


@dataclass
class AlertRecord:
    """A single alert event."""

    check_name: str
    check_type: str
    severity: str
    level: str = AlertLevel.LOW
    message: str = ""
    failures_count: int = 0
    timestamp: str = field(default_factory=lambda: datetime.datetime.now(UTC).isoformat())
    dataset: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_name": self.check_name,
            "check_type": self.check_type,
            "severity": self.severity,
            "level": self.level,
            "message": self.message,
            "failures_count": self.failures_count,
            "timestamp": self.timestamp,
            "dataset": self.dataset,
            "metadata": self.metadata,
        }


# ---------------------------------------------------------------------------
# AlertManager
# ---------------------------------------------------------------------------


class AlertManager:
    """Manages alert dispatch across multiple channels.

    Channels can be enabled via the constructor:

    * **console** — prints rich-formatted alerts to stderr/stdout.
    * **file** — appends JSON alert records to a log file.

    Escalation rules (simple threshold-based):

    * CRITICAL severity + 10+ failures → *level* = ``CRITICAL``
    * CRITICAL severity only → *level* = ``HIGH``
    * WARNING + 10+ failures → *level* = ``HIGH``
    * WARNING only → *level* = ``MEDIUM``
    * SUGGESTION → *level* = ``LOW``
    """

    def __init__(
        self,
        console: bool = True,
        file_path: Optional[str] = None,
        min_severity: Severity = Severity.WARNING,
        escalation_threshold: int = 10,
    ) -> None:
        self.console = console
        self.file_path = file_path
        self.min_severity = min_severity
        self.escalation_threshold = escalation_threshold
        self.alerts: List[AlertRecord] = []

    # ------------------------------------------------------------------
    # Process report
    # ------------------------------------------------------------------

    def process_report(self, report: QualityReport) -> List[AlertRecord]:
        """Evaluate every result in *report* and dispatch alerts for failures
        at or above *min_severity*."""
        new_alerts: List[AlertRecord] = []
        for result in report.results:
            if result.passed:
                continue
            if self._severity_rank(result.severity) < self._severity_rank(self.min_severity):
                continue

            record = self._build_alert(result, report.dataset)
            new_alerts.append(record)
            self.alerts.append(record)

        # Dispatch
        if self.console:
            self._dispatch_console(new_alerts)
        if self.file_path:
            self._dispatch_file(new_alerts)

        return new_alerts

    # ------------------------------------------------------------------
    # Alert building
    # ------------------------------------------------------------------

    def _build_alert(self, result: QualityResult, dataset: str) -> AlertRecord:
        num_failures = len(result.failures) if result.failures else 0
        level = self._escalate(result.severity, num_failures)

        return AlertRecord(
            check_name=result.check_name,
            check_type=result.check_type,
            severity=result.severity.value,
            level=level,
            message=result.detail,
            failures_count=num_failures,
            dataset=dataset,
            metadata={"execution_time_ms": result.execution_time_ms},
        )

    # ------------------------------------------------------------------
    # Escalation
    # ------------------------------------------------------------------

    def _escalate(self, severity: Severity, num_failures: int) -> str:
        if severity == Severity.CRITICAL and num_failures >= self.escalation_threshold:
            return AlertLevel.CRITICAL
        elif severity == Severity.CRITICAL:
            return AlertLevel.HIGH
        elif severity == Severity.WARNING and num_failures >= self.escalation_threshold:
            return AlertLevel.HIGH
        elif severity == Severity.WARNING:
            return AlertLevel.MEDIUM
        return AlertLevel.LOW

    # ------------------------------------------------------------------
    # Dispatch: console
    # ------------------------------------------------------------------

    def _dispatch_console(self, records: List[AlertRecord]) -> None:
        if not records:
            return

        max_name_len = max(len(r.check_name) for r in records) if records else 10
        separator = "-" * 70

        print(f"\n{separator}")
        print("  DATA QUALITY ALERTS")
        print(separator)
        for record in records:
            level_tag = self._level_tag(record.level)
            print(
                f"  {level_tag} [{record.severity:>8}] {record.check_name:<{max_name_len}}  "
                f"|  {record.message[:80]}"
            )
            if record.failures_count > 0:
                print(f"  {'':>4}Failures: {record.failures_count}")
        print(f"{separator}\n")

    @staticmethod
    def _level_tag(level: str) -> str:
        tags = {
            AlertLevel.CRITICAL: "[CRITICAL]",
            AlertLevel.HIGH: "[HIGH]",
            AlertLevel.MEDIUM: "[MEDIUM]",
            AlertLevel.LOW: "[LOW]",
        }
        return tags.get(level, "[UNKNOWN]")

    # ------------------------------------------------------------------
    # Dispatch: file
    # ------------------------------------------------------------------

    def _dispatch_file(self, records: List[AlertRecord]) -> None:
        if not records or not self.file_path:
            return
        os.makedirs(os.path.dirname(self.file_path) or ".", exist_ok=True)
        with open(self.file_path, "a", encoding="utf-8") as fh:
            for record in records:
                fh.write(json.dumps(record.to_dict()) + "\n")

    # ------------------------------------------------------------------
    # Severity rank helper
    # ------------------------------------------------------------------

    @staticmethod
    def _severity_rank(severity: Severity) -> int:
        ranks = {
            Severity.CRITICAL: 3,
            Severity.WARNING: 2,
            Severity.SUGGESTION: 1,
        }
        return ranks.get(severity, 0)
