"""Tests for NullCheck."""

from __future__ import annotations

import polars as pl
import pytest

pytestmark = pytest.mark.unit

from framework.checks.null_check import NullCheck
from framework.core import Severity


class TestNullCheck:
    """Verify null-rate detection, threshold enforcement, and correlation."""

    def test_no_nulls_passes(self):
        df = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        check = NullCheck(threshold=0.0)
        result = check.run(df)
        assert result.passed is True
        assert result.metric_value == 0.0

    def test_nulls_fail_when_exceeding_threshold(self):
        df = pl.DataFrame({"a": [1, None, None]})
        check = NullCheck(threshold=0.0)
        result = check.run(df)
        assert result.passed is False
        assert result.metric_value > 0.0

    def test_threshold_allows_partial_nulls(self):
        df = pl.DataFrame({"a": [1, None, 3]})
        check = NullCheck(threshold=0.5)
        result = check.run(df)
        assert result.passed is True  # 1/3 ≈ 33% ≤ 50%

    def test_specific_columns_only(self):
        df = pl.DataFrame({"a": [1, None], "b": [None, None]})
        check = NullCheck(columns=["a"], threshold=0.0)
        result = check.run(df)
        assert result.passed is False  # a has 50% nulls
        assert len(result.failures) == 1
        assert result.failures[0]["column"] == "a"

    def test_empty_dataframe(self):
        df = pl.DataFrame({"a": []})
        check = NullCheck(threshold=0.0)
        result = check.run(df)
        assert result.passed is True

    def test_null_correlation(self):
        df = pl.DataFrame(
            {
                "a": [1, None, None, 4],
                "b": [None, None, None, 4],
            }
        )
        check = NullCheck(compute_correlation=True)
        result = check.run(df)
        assert "null_correlation" in result.metadata
        assert "a <-> b" in result.metadata["null_correlation"]

    def test_all_nulls_fails(self):
        df = pl.DataFrame({"a": [None, None, None]})
        check = NullCheck(threshold=0.0)
        result = check.run(df)
        assert result.passed is False
        assert result.metric_value == 1.0

    def test_mixed_columns_threshold(self):
        df = pl.DataFrame({"a": [1, 2, 3], "b": [None, 2, 3]})
        check = NullCheck(threshold=0.5)
        result = check.run(df)
        assert result.passed is True  # b has 33% nulls < 50%

    def test_severity_propagation(self):
        df = pl.DataFrame({"a": [None]})
        check = NullCheck(threshold=0.0, severity=Severity.CRITICAL)
        result = check.run(df)
        assert result.severity == Severity.CRITICAL

    def test_failures_detail_contains_column_info(self):
        df = pl.DataFrame({"a": [None, 2, None]})
        check = NullCheck(threshold=0.0)
        result = check.run(df)
        assert len(result.failures) == 1
        assert result.failures[0]["column"] == "a"
        assert result.failures[0]["null_count"] == 2
