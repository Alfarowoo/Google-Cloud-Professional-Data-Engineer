"""Tests for ReferentialIntegrityCheck."""

from __future__ import annotations

import polars as pl
import pytest

pytestmark = pytest.mark.unit

from framework.checks.referential_integrity import ReferentialIntegrityCheck
from framework.core import Severity

from .sample_data import customers_df, orders_df


class TestReferentialIntegrityCheck:
    """Foreign key, orphan detection, and completeness tests."""

    def test_all_references_valid(self):
        df = pl.DataFrame({"fk": [101, 102, 103]})
        parent = pl.DataFrame({"id": [101, 102, 103, 104]})
        check = ReferentialIntegrityCheck(
            child_column="fk", parent_column="id", parent_df=parent
        )
        result = check.run(df)
        assert result.passed is True

    def test_orphans_detected(self):
        df = pl.DataFrame({"fk": [101, 999, 888]})
        parent = pl.DataFrame({"id": [101, 102, 103]})
        check = ReferentialIntegrityCheck(
            child_column="fk", parent_column="id", parent_df=parent, threshold=0.0
        )
        result = check.run(df)
        assert result.passed is False
        assert result.metric_value is not None and result.metric_value < 1.0

    def test_all_orphans(self):
        df = pl.DataFrame({"fk": [999, 888]})
        parent = pl.DataFrame({"id": [101, 102]})
        check = ReferentialIntegrityCheck(
            child_column="fk", parent_column="id", parent_df=parent, threshold=0.0
        )
        result = check.run(df)
        assert result.passed is False
        assert result.metric_value == 0.0

    def test_null_child_values_ignored(self):
        df = pl.DataFrame({"fk": [101, None, None]})
        parent = pl.DataFrame({"id": [101, 102]})
        check = ReferentialIntegrityCheck(
            child_column="fk", parent_column="id", parent_df=parent
        )
        result = check.run(df)
        assert result.passed is True

    def test_missing_child_column(self):
        df = pl.DataFrame({"a": [1]})
        parent = pl.DataFrame({"id": [1]})
        check = ReferentialIntegrityCheck(
            child_column="nope", parent_column="id", parent_df=parent
        )
        result = check.run(df)
        assert result.passed is False

    def test_missing_parent_column(self):
        df = pl.DataFrame({"fk": [1]})
        parent = pl.DataFrame({"id": [1]})
        check = ReferentialIntegrityCheck(
            child_column="fk", parent_column="nope", parent_df=parent
        )
        result = check.run(df)
        assert result.passed is False

    def test_no_parent_df(self):
        df = pl.DataFrame({"fk": [1]})
        check = ReferentialIntegrityCheck(child_column="fk", parent_column="id")
        result = check.run(df)
        assert result.passed is False

    def test_threshold_allows_some_orphans(self):
        df = pl.DataFrame({"fk": [101, 102, 999]})
        parent = pl.DataFrame({"id": [101, 102, 103]})
        check = ReferentialIntegrityCheck(
            child_column="fk", parent_column="id", parent_df=parent, threshold=0.5
        )
        result = check.run(df)
        assert result.passed is True  # 1/3 = 33% <= 50%

    def test_check_with_orders_and_customers(self):
        df = orders_df()
        parent = customers_df()
        check = ReferentialIntegrityCheck(
            child_column="customer_id",
            parent_column="customer_id",
            parent_df=parent,
        )
        result = check.run(df)
        # customers 106-110 are not in parent
        assert result.passed is False
        assert result.metric_value < 1.0
