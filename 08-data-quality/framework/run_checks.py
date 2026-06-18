"""Main runner — orchestrates data quality checks on datasets.

Loads rules from YAML, scans configured datasets (Parquet / CSV), executes all
registered checks, computes metrics, generates reports, and dispatches alerts.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

import polars as pl

from framework.alerts import AlertManager
from framework.checks.business_rule import BusinessRuleCheck
from framework.checks.duplicate_check import DuplicateCheck
from framework.checks.null_check import NullCheck
from framework.checks.range_check import RangeCheck
from framework.checks.referential_integrity import ReferentialIntegrityCheck
from framework.checks.schema_check import SchemaCheck
from framework.core import QualityCheck, QualityReport, QualityRunner, Severity
from framework.generate_report import ReportGenerator
from framework.metrics import QualityMetrics

logger = logging.getLogger(__name__)


def run_quality_checks(
    dataset_path: str,
    rules_yaml: Optional[str] = None,
    output_dir: str = "reports",
    alerts_file: Optional[str] = None,
    severity: str = "WARNING",
    formats: Optional[List[str]] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Execute the full data quality pipeline.

    Parameters:
        dataset_path: Path to a directory or single file (Parquet or CSV).
        rules_yaml: Optional path to a YAML file with business rules.
        output_dir: Directory to write reports into.
        alerts_file: Optional path for JSON alert log.
        severity: Minimum severity for alerts (CRITICAL, WARNING, SUGGESTION).
        formats: List of output formats (``"json"``, ``"html"``, ``"md"``).
            Defaults to all three.
        **kwargs: Additional arguments forwarded to checks.

    Returns:
        Dict with keys: ``report``, ``metrics``, ``report_paths``, ``alerts``.
    """
    if formats is None:
        formats = ["json", "html", "md"]

    # 1. Load data
    dataset_name = os.path.basename(dataset_path.rstrip("/\\"))
    df = _load_data(dataset_path)

    if df is None:
        return {
            "error": f"Could not load data from {dataset_path}",
            "report": None,
            "metrics": None,
            "report_paths": {},
            "alerts": [],
        }

    # 2. Build runner with standard checks
    runner = QualityRunner(dataset=dataset_name)

    # -- Standard checks --
    runner.register_check(NullCheck(severity=Severity.WARNING, threshold=0.0))
    runner.register_check(
        DuplicateCheck(mode="exact", severity=Severity.WARNING, threshold=0.0)
    )
    runner.register_check(
        DuplicateCheck(
            mode="key",
            key_columns=kwargs.get("key_columns", None),
            severity=Severity.WARNING,
            threshold=0.0,
        )
    )
    runner.register_check(SchemaCheck(severity=Severity.WARNING))
    runner.register_check(
        RangeCheck(
            column=kwargs.get("date_column", ""),
            severity=Severity.WARNING,
            name="DateRangeCheck",
        )
    )

    # 3. Load business rules from YAML
    if rules_yaml and os.path.exists(rules_yaml):
        runner.register_rules_from_yaml(rules_yaml, table=dataset_name)

    # 4. Execute
    report: QualityReport = runner.run_all(df)

    # 5. Compute metrics
    metrics = QualityMetrics.from_report(report)

    # 6. Generate reports
    gen = ReportGenerator(report, metrics, output_dir=output_dir)
    report_paths: Dict[str, str] = {}
    for fmt in formats:
        if fmt == "json":
            report_paths["json"] = gen.generate_json()
        elif fmt == "html":
            report_paths["html"] = gen.generate_html()
        elif fmt == "md":
            report_paths["md"] = gen.generate_markdown()

    # 7. Alerts
    sev_map: Dict[str, Severity] = {
        "CRITICAL": Severity.CRITICAL,
        "WARNING": Severity.WARNING,
        "SUGGESTION": Severity.SUGGESTION,
    }
    alert_mgr = AlertManager(
        console=True,
        file_path=alerts_file,
        min_severity=sev_map.get(severity.upper(), Severity.WARNING),
    )
    alerts = alert_mgr.process_report(report)

    return {
        "report": report,
        "metrics": metrics,
        "report_paths": report_paths,
        "alerts": alerts,
    }


# ---------------------------------------------------------------------------
# Data loading helpers
# ---------------------------------------------------------------------------


def _load_data(path: str) -> Optional[pl.DataFrame]:
    """Load a DataFrame from *path*, which may be a single file or directory
    of Parquet / CSV files."""
    if not os.path.exists(path):
        logger.error("Path does not exist: %s", path)
        return None

    if os.path.isfile(path):
        return _load_file(path)

    if os.path.isdir(path):
        return _load_directory(path)

    return None


def _load_file(path: str) -> Optional[pl.DataFrame]:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in (".parquet",):
            return pl.read_parquet(path)
        elif ext in (".csv",):
            return pl.read_csv(path, try_parse_dates=True)
        else:
            logger.warning("Unsupported file extension: %s", ext)
            return None
    except Exception as exc:
        logger.error("Failed to load %s: %s", path, exc)
        return None


def _load_directory(path: str) -> Optional[pl.DataFrame]:
    """Scan *path* for Parquet and CSV files and concatenate them."""
    dfs: List[pl.DataFrame] = []
    for entry in sorted(os.listdir(path)):
        full = os.path.join(path, entry)
        if not os.path.isfile(full):
            continue
        df = _load_file(full)
        if df is not None:
            dfs.append(df)

    if not dfs:
        return None
    if len(dfs) == 1:
        return dfs[0]
    return pl.concat(dfs, how="diagonal_relaxed")
