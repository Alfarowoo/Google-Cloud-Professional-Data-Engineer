"""Tests for BusinessRuleCheck (YAML-driven rule engine)."""

from __future__ import annotations

import os
import tempfile

import polars as pl
import pytest
import yaml

pytestmark = pytest.mark.unit

from framework.checks.business_rule import BusinessRuleCheck
from framework.core import Severity

from .sample_data import orders_df


class TestBusinessRuleCheck:
    """Verify query, allowed_values, pattern, and expression rule modes."""

    # ------------------------------------------------------------------
    # Fixtures
    # ------------------------------------------------------------------

    @pytest.fixture
    def rule_yaml(self):
        rules = {
            "rules": [
                {
                    "name": "positive_prices",
                    "description": "All prices must be positive",
                    "severity": "CRITICAL",
                    "query": "SELECT COUNT(*) FROM self WHERE unit_price <= 0",
                },
                {
                    "name": "valid_status",
                    "description": "Status in allowed list",
                    "severity": "WARNING",
                    "column": "status",
                    "allowed_values": ["pending", "confirmed", "shipped", "delivered", "cancelled"],
                },
                {
                    "name": "email_format",
                    "description": "Email must contain @",
                    "severity": "WARNING",
                    "column": "email",
                    "pattern": "^.*@.*\\..*$",
                },
                {
                    "name": "profit_margin_range",
                    "description": "Margin between -10% and 90%",
                    "severity": "CRITICAL",
                    "expression": "margin >= -0.10 and margin <= 0.90",
                },
            ]
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(rules, f)
            fpath = f.name
        yield fpath
        os.unlink(fpath)

    # ------------------------------------------------------------------
    # Tests
    # ------------------------------------------------------------------

    def test_load_from_yaml(self, rule_yaml):
        check = BusinessRuleCheck.from_yaml(rule_yaml)
        assert len(check.rules) == 4

    def test_query_rule_detects_negative_prices(self):
        check = BusinessRuleCheck.from_dicts(
            [
                {
                    "name": "positive_prices",
                    "query": "SELECT COUNT(*) FROM self WHERE unit_price <= 0",
                    "severity": "CRITICAL",
                }
            ]
        )
        df = orders_df()
        result = check.run(df)
        assert result.passed is False
        assert result.metric_value is not None and result.metric_value >= 1

    def test_allowed_values_detects_invalid(self):
        check = BusinessRuleCheck.from_dicts(
            [
                {
                    "name": "valid_status",
                    "column": "status",
                    "allowed_values": ["pending", "confirmed", "shipped", "delivered", "cancelled"],
                    "severity": "WARNING",
                }
            ]
        )
        df = orders_df()
        result = check.run(df)
        assert result.passed is False

    def test_pattern_validates_email(self):
        check = BusinessRuleCheck.from_dicts(
            [
                {
                    "name": "email_format",
                    "column": "email",
                    "pattern": "^.*@.*\\..*$",
                    "severity": "WARNING",
                }
            ]
        )
        df = orders_df()
        result = check.run(df)
        assert result.passed is False

    def test_expression_validates_margin(self):
        check = BusinessRuleCheck.from_dicts(
            [
                {
                    "name": "profit_margin_range",
                    "expression": "margin >= -0.10 and margin <= 0.90",
                    "severity": "CRITICAL",
                }
            ]
        )
        df = orders_df()
        result = check.run(df)
        # margin 0.95 fails
        assert result.passed is False

    def test_all_rules_pass_on_clean_data(self):
        df = pl.DataFrame(
            {
                "unit_price": [10.0, 25.0],
                "status": ["shipped", "pending"],
                "email": ["a@b.com", "c@d.com"],
                "margin": [0.1, 0.5],
            }
        )
        check = BusinessRuleCheck.from_dicts(
            [
                {"name": "r1", "query": "SELECT COUNT(*) FROM self WHERE unit_price <= 0", "severity": "CRITICAL"},
                {"name": "r2", "column": "status", "allowed_values": ["shipped", "pending"], "severity": "WARNING"},
                {"name": "r3", "column": "email", "pattern": "^.*@.*\\..*$", "severity": "WARNING"},
                {"name": "r4", "expression": "margin >= -0.10 and margin <= 0.90", "severity": "CRITICAL"},
            ]
        )
        result = check.run(df)
        assert result.passed is True

    def test_empty_rules_list(self):
        check = BusinessRuleCheck(rules=[])
        df = pl.DataFrame({"a": [1]})
        result = check.run(df)
        assert result.passed is True

    def test_missing_column_returns_failure(self):
        check = BusinessRuleCheck.from_dicts(
            [
                {
                    "name": "missing_col",
                    "column": "nonexistent",
                    "allowed_values": ["x"],
                    "severity": "WARNING",
                }
            ]
        )
        df = pl.DataFrame({"a": [1]})
        result = check.run(df)
        assert "missing_col" in str(result.failures) or not result.passed

    def test_invalid_expression_syntax(self):
        check = BusinessRuleCheck.from_dicts(
            [
                {
                    "name": "bad_expr",
                    "expression": "invalid python @@ syntax",
                    "severity": "WARNING",
                }
            ]
        )
        df = pl.DataFrame({"a": [1]})
        result = check.run(df)
        assert result.passed is False

    def test_run_integration_with_sample_data(self, rule_yaml):
        """End-to-end: load YAML, run on orders, verify aggregate result."""
        check = BusinessRuleCheck.from_yaml(rule_yaml)
        df = orders_df()
        result = check.run(df)
        assert result.metadata is not None
        assert len(result.metadata["rule_results"]) == 4
