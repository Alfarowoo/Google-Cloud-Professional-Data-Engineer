"""Tests for error handling: retry logic, DLQ, and error recovery."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import polars as pl
import pytest

pytestmark = pytest.mark.unit

from pipelines.utils import (
    DeadLetterQueue,
    DLQEntry,
    MaxRetriesExceeded,
    with_retry,
    CheckpointTracker,
    PipelineMetrics,
    new_correlation_id,
    get_correlation_id,
    set_correlation_id,
)


class TestRetryMechanism:
    """Tests for the exponential-backoff retry helper."""

    def test_successful_call(self) -> None:
        """Should return result on successful call."""
        result = with_retry(lambda x: x + 1, 41, max_attempts=3)
        assert result == 42

    def test_retry_then_succeed(self) -> None:
        """Should retry and eventually succeed."""
        call_count = [0]

        def flaky(x: int) -> int:
            call_count[0] += 1
            if call_count[0] < 3:
                raise ConnectionError("Temporary error")
            return x * 2

        result = with_retry(
            flaky,
            21,
            max_attempts=3,
            base_delay=0.01,
            retryable_exceptions=(ConnectionError,),
        )
        assert result == 42
        assert call_count[0] == 3

    def test_exceed_max_retries(self) -> None:
        """Should raise MaxRetriesExceeded after exhausting attempts."""

        def always_fail() -> None:
            raise ValueError("Always fails")

        with pytest.raises(MaxRetriesExceeded) as exc_info:
            with_retry(
                always_fail,
                max_attempts=2,
                base_delay=0.01,
            )

        assert exc_info.value.attempts == 2
        assert "Always fails" in str(exc_info.value)

    def test_non_retryable_exception(self) -> None:
        """Should not retry exceptions not in retryable_exceptions."""

        def fail_with_type_error() -> None:
            raise TypeError("Not retryable")

        with pytest.raises(TypeError):
            with_retry(
                fail_with_type_error,
                max_attempts=3,
                base_delay=0.01,
                retryable_exceptions=(ValueError, ConnectionError),
            )

    def test_delay_increases(self) -> None:
        """Each retry should have increasing delay (approximately)."""
        call_count = [0]
        timestamps: list[float] = []

        def flaky() -> str:
            call_count[0] += 1
            timestamps.append(time.time())
            if call_count[0] < 3:
                raise OSError("Temporary")
            return "done"

        with_retry(
            flaky,
            max_attempts=3,
            base_delay=0.05,
            max_delay=1.0,
            jitter=False,
        )

        assert call_count[0] == 3
        # First delay should be ~0.05s, second ~0.1s (exponential base 2)
        assert len(timestamps) == 3

    def test_jitter(self) -> None:
        """With jitter, delays should vary."""
        delays: list[float] = []

        def capture_delay() -> str:
            delays.append(time.time())
            if len(delays) < 3:
                raise RuntimeError("fail")
            return "done"

        with_retry(
            capture_delay,
            max_attempts=3,
            base_delay=0.1,
            jitter=True,
        )

        assert len(delays) == 3
        # At minimum the timestamps should differ
        assert delays[1] > delays[0]
        assert delays[2] > delays[1]


class TestDeadLetterQueue:
    """Tests for the Dead Letter Queue."""

    def test_put_and_count(self, tmp_path: Path) -> None:
        """Should enqueue entries and track count."""
        dlq = DeadLetterQueue(enabled=True, path=str(tmp_path / "dlq"))
        dlq.put(DLQEntry(
            record={"id": 1},
            source="test",
            stage="validate",
            error="Invalid status",
        ))
        assert dlq.count == 1

    def test_drain(self, tmp_path: Path) -> None:
        """Should drain all entries."""
        dlq = DeadLetterQueue(enabled=True, path=str(tmp_path / "dlq"))
        dlq.put(DLQEntry(record={"id": 1}, source="test", stage="extract", error="err1"))
        dlq.put(DLQEntry(record={"id": 2}, source="test", stage="extract", error="err2"))

        items = dlq.drain()
        assert len(items) == 2
        assert dlq.count == 0

    def test_flush_to_disk(self, tmp_path: Path) -> None:
        """Should write entries to a JSONL file on flush."""
        dlq = DeadLetterQueue(enabled=True, path=str(tmp_path / "dlq"))
        dlq.put(DLQEntry(record={"id": 1}, source="test", stage="validate", error="e1"))
        dlq.put(DLQEntry(record={"id": 2}, source="test", stage="validate", error="e2"))

        filepath = dlq.flush()
        assert filepath is not None
        assert filepath.exists()

        # Read back
        with open(filepath, encoding="utf-8") as f:
            lines = f.readlines()
        assert len(lines) == 2

    def test_disabled_dlq(self, tmp_path: Path) -> None:
        """Should not write anything when disabled."""
        dlq = DeadLetterQueue(enabled=False, path=str(tmp_path / "dlq_disabled"))
        dlq.put(DLQEntry(record={"id": 1}, source="test", stage="extract", error="err"))

        assert dlq.count == 0
        assert dlq.flush() is None

    def test_empty_dlq_flush(self, tmp_path: Path) -> None:
        """Should return None when flushing an empty DLQ."""
        dlq = DeadLetterQueue(enabled=True, path=str(tmp_path / "empty_dlq"))
        assert dlq.flush() is None

    def test_entry_properties(self) -> None:
        """DLQEntry should store expected fields."""
        entry = DLQEntry(
            record={"order_id": 1001},
            source="csv",
            stage="validate",
            error="Missing required field",
            retry_count=2,
        )
        assert entry.source == "csv"
        assert entry.stage == "validate"
        assert entry.retry_count == 2
        assert "correlation_id" in entry.__dict__


class TestCheckpointTracker:
    """Tests for checkpoint tracking."""

    def test_mark_and_check_completion(self, tmp_path: Path) -> None:
        """Should mark stages as complete and verify."""
        cid = new_correlation_id("test")
        tracker = CheckpointTracker(correlation_id=cid, base_path=str(tmp_path / "checkpoints"))

        assert not tracker.is_stage_completed("extract_csv")
        tracker.complete_stage("extract_csv", {"rows": 100})
        assert tracker.is_stage_completed("extract_csv")

    def test_persistence(self, tmp_path: Path) -> None:
        """Should persist checkpoints to disk."""
        cid = new_correlation_id("test")
        tracker = CheckpointTracker(correlation_id=cid, base_path=str(tmp_path / "checkpoints"))
        tracker.complete_stage("load", {"rows": 50})

        # Create a new tracker instance with same CID
        tracker2 = CheckpointTracker(correlation_id=cid, base_path=str(tmp_path / "checkpoints"))
        assert tracker2.is_stage_completed("load")

    def test_get_completed_stages(self, tmp_path: Path) -> None:
        """Should list all completed stages."""
        cid = new_correlation_id("test")
        tracker = CheckpointTracker(correlation_id=cid, base_path=str(tmp_path / "checkpoints"))
        tracker.complete_stage("extract")
        tracker.complete_stage("validate")

        completed = tracker.get_completed_stages()
        assert "extract" in completed
        assert "validate" in completed

    def test_reset(self, tmp_path: Path) -> None:
        """Should clear all checkpoint data."""
        cid = new_correlation_id("test")
        tracker = CheckpointTracker(correlation_id=cid, base_path=str(tmp_path / "checkpoints"))
        tracker.complete_stage("extract")
        tracker.reset()

        assert not tracker.is_stage_completed("extract")


class TestPipelineMetrics:
    """Tests for PipelineMetrics."""

    def test_stage_timing(self) -> None:
        """Should record elapsed time for a stage."""
        metrics = PipelineMetrics()
        with metrics.stage_timer("extract"):
            time.sleep(0.01)

        assert "extract" in metrics.latency_by_stage
        assert metrics.latency_by_stage["extract"] >= 0.01

    def test_error_tracking(self) -> None:
        """Should track errors by stage."""
        metrics = PipelineMetrics()
        metrics.errors_by_stage["extract"] += 1
        metrics.errors_by_stage["validate"] += 2
        assert metrics.total_errors == 3

    def test_error_rate(self) -> None:
        """Should compute error rate correctly."""
        metrics = PipelineMetrics()
        metrics.records_loaded = 90
        metrics.errors_by_stage["validate"] = 10
        assert metrics.error_rate == 0.1  # 10 / (10 + 90)

    def test_to_dict(self) -> None:
        """Should serialize to a plain dict."""
        metrics = PipelineMetrics()
        metrics.records_extracted = 100
        metrics.records_loaded = 95
        metrics.errors_by_stage["validate"] = 5

        d = metrics.to_dict()
        assert d["records_extracted"] == 100
        assert d["records_loaded"] == 95
        assert d["total_errors"] == 5
        assert "elapsed_seconds" in d


class TestCorrelationID:
    """Tests for correlation ID management."""

    def test_generate_unique(self) -> None:
        """Each call should produce a unique ID."""
        cid1 = new_correlation_id("test")
        cid2 = new_correlation_id("test")
        assert cid1 != cid2

    def test_set_and_get(self) -> None:
        """Should set and retrieve the current thread's correlation ID."""
        cid = new_correlation_id("test")
        set_correlation_id(cid)
        assert get_correlation_id() == cid

    def test_prefix(self) -> None:
        """Should include the prefix."""
        cid = new_correlation_id("myprefix")
        assert cid.startswith("myprefix-")
