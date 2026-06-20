"""Integration tests for the Data Quality Framework.

Runs the full pipeline against sample data and validates the output.
"""

from __future__ import annotations

import os
import tempfile

import polars as pl
import pytest
import yaml

pytestmark = pytest.mark.integration

from framework.alerts import AlertManager
from framework.checks.business_rule import BusinessRuleCheck
from framework.checks.duplicate_check import DuplicateCheck
from framework.checks.null_check import NullCheck
from framework.checks.range_check import RangeCheck
from framework.checks.referential_integrity import ReferentialIntegrityCheck
from framework.checks.schema_check import SchemaCheck, RequiredColumnCheck
from framework.core import QualityRunner, Severity
from framework.generate_report import ReportGenerator
from framework.metrics import QualityMetrics
from framework.run_checks import run_quality_checks

from .sample_data import clean_df, customers_df, orders_df


class TestIntegration:
    """End-to-end pipeline validation."""

    # ------------------------------------------------------------------
    # Full pipeline
    # ------------------------------------------------------------------

    def test_full_pipeline_with_orders(self, tmp_path):
        """Run every check type against the orders dataset."""
        df = orders_df()
        parent = customers_df()

        runner = QualityRunner(dataset="orders")

        # Register all check types
        runner.register_check(NullCheck(threshold=0.0, severity=Severity.WARNING))
        runner.register_check(DuplicateCheck(mode="exact", threshold=0.0))
        runner.register_check(
            DuplicateCheck(mode="key", key_columns=["order_id"], threshold=0.0)
        )
        runner.register_check(
            SchemaCheck(
                required_columns=["order_id", "status", "unit_price", "email"],
                severity=Severity.WARNING,
            )
        )
        runner.register_check(
            RangeCheck(column="unit_price", min_value=0.0, severity=Severity.CRITICAL)
        )
        runner.register_check(
            RangeCheck(column="quantity", min_value=1, severity=Severity.WARNING)
        )
        runner.register_check(
            ReferentialIntegrityCheck(
                child_column="customer_id",
                parent_column="customer_id",
                parent_df=parent,
                severity=Severity.CRITICAL,
            )
        )

        # Business rules
        runner.register_check(
            BusinessRuleCheck.from_dicts(
                [
                    {
                        "name": "valid_status",
                        "column": "status",
                        "allowed_values": [
                            "pending",
                            "confirmed",
                            "shipped",
                            "delivered",
                            "cancelled",
                        ],
                        "severity": "WARNING",
                    },
                    {
                        "name": "positive_prices",
                        "query": "SELECT COUNT(*) FROM self WHERE unit_price <= 0",
                        "severity": "CRITICAL",
                    },
                ]
            )
        )

        report = runner.run_all(df)

        # Assert
        assert report.total_checks == 8, f"Expected 8 checks, got {report.total_checks}"
        assert report.passed_checks >= 0
        assert report.failed_checks >= 0
        assert report.pass_rate >= 0.0
        assert report.summary() != ""

        # Metrics
        metrics = QualityMetrics.from_report(report)
        assert 0.0 <= metrics.overall <= 1.0
        assert 0.0 <= metrics.completeness <= 1.0
        assert 0.0 <= metrics.accuracy <= 1.0
        assert 0.0 <= metrics.consistency <= 1.0
        assert 0.0 <= metrics.timeliness <= 1.0

        # Report generation
        gen = ReportGenerator(report, metrics, output_dir=str(tmp_path))
        json_path = gen.generate_json()
        html_path = gen.generate_html()
        md_path = gen.generate_markdown()

        assert os.path.exists(json_path)
        assert os.path.exists(html_path)
        assert os.path.exists(md_path)

        # JSON report should be valid
        import json
        with open(json_path) as f:
            payload = json.load(f)
        assert "summary" in payload
        assert payload["summary"]["total_checks"] == 8

        # Alerts
        alert_mgr = AlertManager(console=False, file_path=str(tmp_path / "alerts.json"))
        alerts = alert_mgr.process_report(report)
        assert isinstance(alerts, list)

    # ------------------------------------------------------------------
    # Runner convenience function
    # ------------------------------------------------------------------

    def test_run_quality_checks_with_csv(self, tmp_path):
        """Test the convenience runner with an inline CSV."""
        csv_path = tmp_path / "test_data.csv"
        csv_path.write_text(
            "id,name,value\n1,Alice,100\n2,Bob,-5\n3,Charlie,200\n"
        )

        # Create a rules YAML
        rules = {
            "rules": [
                {
                    "name": "positive_value",
                    "query": "SELECT COUNT(*) FROM self WHERE value <= 0",
                    "severity": "CRITICAL",
                }
            ]
        }
        rules_path = tmp_path / "rules.yaml"
        with open(rules_path, "w") as f:
            yaml.dump(rules, f)

        result = run_quality_checks(
            dataset_path=str(csv_path),
            rules_yaml=str(rules_path),
            output_dir=str(tmp_path / "reports"),
        )

        assert "error" not in result
        assert result["report"] is not None
        assert result["metrics"] is not None
        assert len(result["report_paths"]) == 3

    # ------------------------------------------------------------------
    # Clean data — should pass everything
    # ------------------------------------------------------------------

    def test_clean_data_passes_all(self):
        df = clean_df()
        runner = QualityRunner(dataset="clean")
        runner.register_check(NullCheck(threshold=0.0))
        runner.register_check(DuplicateCheck(mode="exact", threshold=0.0))
        runner.register_check(
            SchemaCheck(
                required_columns=["id", "name", "value", "active"],
                severity=Severity.WARNING,
            )
        )
        report = runner.run_all(df)
        assert report.passed_checks == report.total_checks

    # ------------------------------------------------------------------
    # Trend tracking
    # ------------------------------------------------------------------

    def test_trend_tracking(self, tmp_path):
        """Verify trend tracking loads previous scores correctly."""
        history = tmp_path / "dq_history.json"
        history.write_text(
            '[{"overall": 0.85, "timestamp": "2024-01-01T00:00:00"}]'
        )

        df = clean_df()
        runner = QualityRunner(dataset="trend_test")
        runner.register_check(NullCheck(threshold=0.0))
        report = runner.run_all(df)

        metrics = QualityMetrics.from_report(report)
        prev = metrics.load_trend(str(history))
        assert prev == 0.85
        assert metrics.trend_direction() in ("up", "down", "stable")

    # ------------------------------------------------------------------
    # Alert manager standalone
    # ------------------------------------------------------------------

    def test_alert_manager_builds_records(self):
        df = pl.DataFrame({"a": [None]})
        runner = QualityRunner(dataset="alert_test")
        runner.register_check(NullCheck(threshold=0.0, severity=Severity.CRITICAL))
        report = runner.run_all(df)

        alert_mgr = AlertManager(console=False)
        alerts = alert_mgr.process_report(report)
        assert len(alerts) >= 1
        assert alerts[0].severity == "CRITICAL"
        assert alerts[0].level in ("HIGH", "CRITICAL")

    # ------------------------------------------------------------------
    # Edge: empty dataset
    # ------------------------------------------------------------------

    def test_empty_dataframe_pipeline(self):
        df = pl.DataFrame(schema={"id": pl.Int64, "val": pl.Float64})
        runner = QualityRunner(dataset="empty")
        runner.register_check(NullCheck(threshold=0.0))
        runner.register_check(DuplicateCheck(mode="exact"))
        runner.register_check(
            RangeCheck(column="val", min_value=0.0, max_value=100.0)
        )
        report = runner.run_all(df)
        assert report.total_checks == 3
        # All should technically pass on empty data
        assert report.passed_checks == report.total_checks

    # ------------------------------------------------------------------
    # YAML loading via runner
    # ------------------------------------------------------------------

    def test_runner_loads_yaml_rules(self, tmp_path):
        rules = {
            "rules": [
                {
                    "name": "positive_prices",
                    "query": "SELECT COUNT(*) FROM self WHERE unit_price <= 0",
                    "severity": "CRITICAL",
                }
            ]
        }
        rules_path = tmp_path / "rules.yaml"
        with open(rules_path, "w") as f:
            yaml.dump(rules, f)

        df = orders_df()
        runner = QualityRunner(dataset="yaml_test")
        runner.register_rules_from_yaml(str(rules_path), table="orders")
        assert "positive_prices" in runner.registered_checks
        report = runner.run_all(df)
        assert report.total_checks == 1
