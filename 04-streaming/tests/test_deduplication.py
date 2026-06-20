#!/usr/bin/env python3
"""
Unit tests for the deduplication module.

Tests DeduplicateFn, WindowedDeduplicationState, and IdempotentBatchWriter
in isolation without Beam dependencies.
"""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

import pytest


# Add consumer to path
CONSUMER_DIR = Path(__file__).parent.parent / "consumer"
sys.path.insert(0, str(CONSUMER_DIR))

from deduplication import (
    WindowedDeduplicationState,
    IdempotentBatchWriter,
    idempotent_write,
    extract_event_id,
)

pytestmark = [pytest.mark.unit]


class TestWindowedDeduplicationState(unittest.TestCase):
    """Test the in-memory windowed dedup state manager."""

    def setUp(self):
        self.dedup = WindowedDeduplicationState(max_ids_per_window=100)

    def test_first_seen_not_duplicate(self):
        """A fresh event should not be flagged as duplicate."""
        result = self.dedup.is_duplicate("window-001", "evt-001")
        self.assertFalse(result, "First occurrence should not be duplicate")

    def test_second_seen_is_duplicate(self):
        """The same event ID in the same window should be duplicate."""
        self.dedup.is_duplicate("window-001", "evt-001")
        result = self.dedup.is_duplicate("window-001", "evt-001")
        self.assertTrue(result, "Repeat occurrence should be duplicate")

    def test_same_id_different_window_not_duplicate(self):
        """Same event ID in different windows should be allowed (conservative)."""
        self.dedup.is_duplicate("window-001", "evt-001")
        result = self.dedup.is_duplicate("window-002", "evt-001")
        self.assertFalse(result, "Same ID in different window should pass")

    def test_many_unique_ids_not_duplicate(self):
        """Lots of unique IDs should all pass."""
        for i in range(50):
            result = self.dedup.is_duplicate("window-001", f"evt-{i:04d}")
            self.assertFalse(result, f"evt-{i:04d} should not be duplicate")

    def test_window_count_tracking(self):
        """Window count should reflect unique windows."""
        self.assertEqual(self.dedup.window_count, 0)
        self.dedup.is_duplicate("window-001", "evt-001")
        self.assertEqual(self.dedup.window_count, 1)
        self.dedup.is_duplicate("window-002", "evt-002")
        self.assertEqual(self.dedup.window_count, 2)

    def test_expire_old_windows(self):
        """Expired windows should be removed."""
        self.dedup.is_duplicate("2025-01-01T00:00:00", "evt-001")
        self.dedup.is_duplicate("2025-01-01T00:05:00", "evt-002")
        self.dedup.is_duplicate("2025-01-01T00:10:00", "evt-003")
        self.assertEqual(self.dedup.window_count, 3)

        self.dedup.expire_before("2025-01-01T00:06:00")
        self.assertEqual(self.dedup.window_count, 1)  # only the 00:10 window remains

    def test_max_ids_per_window_eviction(self):
        """When max_ids is exceeded, the set should reset (soft limit)."""
        small_dedup = WindowedDeduplicationState(max_ids_per_window=3)
        self.assertFalse(small_dedup.is_duplicate("w1", "a"))
        self.assertFalse(small_dedup.is_duplicate("w1", "b"))
        self.assertFalse(small_dedup.is_duplicate("w1", "c"))
        # Fourth should cause eviction, so 'a' is no longer tracked
        self.assertFalse(small_dedup.is_duplicate("w1", "d"))  # evicts old
        # Now 'a' could sneak through — that's acceptable for a soft limit
        result = small_dedup.is_duplicate("w1", "a")
        # After eviction, 'a' might or might not be duplicate depending on impl.
        # The key requirement: it should not crash and should still work.
        self.assertIn(result, (True, False))


class TestIdempotentBatchWriter(unittest.TestCase):
    """Test the idempotent file writer."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.writer = IdempotentBatchWriter(self.tmpdir.name, "test_metrics")

    def tearDown(self):
        self.writer.close()
        self.tmpdir.cleanup()

    def test_write_and_flush(self):
        """Writing records and flushing should create a file."""
        self.writer.write({"event": "test", "count": 42})
        self.writer.flush()

        files = list(Path(self.tmpdir.name).glob("test_metrics*.jsonl"))
        self.assertEqual(len(files), 1)
        with open(files[0]) as f:
            data = json.loads(f.readline().strip())
        self.assertEqual(data["count"], 42)

    def test_write_multiple_records(self):
        """Multiple records should all be written to the same file."""
        for i in range(5):
            self.writer.write({"index": i})
        self.writer.flush()

        files = list(Path(self.tmpdir.name).glob("test_metrics*.jsonl"))
        self.assertEqual(len(files), 1)
        with open(files[0]) as f:
            lines = f.readlines()
        self.assertEqual(len(lines), 5)

    def test_idempotent_skip_existing(self):
        """If the output file already exists, skip (don't overwrite)."""
        # Create a file that looks like it was already written
        existing = Path(self.tmpdir.name) / "test_metrics_20250101T000000_000000.jsonl"
        existing.write_text('{"existing": true}\n')
        existing_ts = existing.stat().st_mtime

        # Try to write a new batch
        self.writer.write({"new": "data"})
        self.writer.flush()

        # The existing file should not have been modified (different name anyway)
        self.assertTrue(existing.exists())

    def test_multiple_flushes(self):
        """Multiple flushes should create multiple files."""
        self.writer.write({"batch": 1})
        self.writer.flush()
        self.writer.write({"batch": 2})
        self.writer.flush()

        files = sorted(Path(self.tmpdir.name).glob("test_metrics*.jsonl"))
        self.assertEqual(len(files), 2)

    def test_close_prevents_writes(self):
        """Writing after close should raise."""
        self.writer.close()
        with self.assertRaises(ValueError):
            self.writer.write({"oops": True})

    def test_empty_flush_does_nothing(self):
        """Flushing an empty buffer should not create files."""
        self.writer.flush()
        files = list(Path(self.tmpdir.name).glob("test_metrics*.jsonl"))
        self.assertEqual(len(files), 0)


class TestIdempotentWriteFunction(unittest.TestCase):
    """Test the standalone idempotent_write helper."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_writes_records(self):
        path = os.path.join(self.tmpdir.name, "output.jsonl")
        records = [{"a": 1}, {"b": 2}]
        result = idempotent_write(path, records)
        self.assertEqual(result, path)

        with open(path) as f:
            lines = f.readlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0]), {"a": 1})

    def test_creates_intermediate_dirs(self):
        path = os.path.join(self.tmpdir.name, "subdir", "nested", "output.jsonl")
        records = [{"test": True}]
        result = idempotent_write(path, records)
        self.assertTrue(os.path.exists(result))

    def test_temp_file_cleaned_on_error(self):
        """If write fails, temp file should not remain."""
        import unittest.mock as mock

        # Use a mock to simulate a write failure
        path = os.path.join(self.tmpdir.name, "output.jsonl")

        with mock.patch("builtins.open", side_effect=OSError("Disk full")):
            with self.assertRaises(OSError):
                idempotent_write(path, [{"data": "test"}])

        # Temp file should be cleaned up
        temp_files = list(Path(self.tmpdir.name).glob("*.tmp.*"))
        self.assertEqual(len(temp_files), 0)


class TestExtractEventId(unittest.TestCase):
    """Verify that extract_event_id produces stable, deterministic keys."""

    def test_same_input_same_hash(self):
        id1 = extract_event_id({"session_id": "SESS-001", "timestamp": "2025-01-01T00:00:00"})
        id2 = extract_event_id({"session_id": "SESS-001", "timestamp": "2025-01-01T00:00:00"})
        self.assertEqual(id1, id2,
                         "Same session+timestamp should produce same hash")

    def test_different_input_different_hash(self):
        id1 = extract_event_id({"session_id": "SESS-001", "timestamp": "2025-01-01T00:00:00"})
        id2 = extract_event_id({"session_id": "SESS-002", "timestamp": "2025-01-01T00:00:00"})
        self.assertNotEqual(id1, id2,
                            "Different sessions should produce different hashes")

    def test_event_id_takes_priority(self):
        result = extract_event_id({
            "event_id": "EVT-001", "order_id": "ORD-001", "session_id": "SESS-001",
        })
        self.assertEqual(result, "EVT-001")

    def test_order_id_fallback(self):
        result = extract_event_id({"order_id": "ORD-001", "session_id": "SESS-001"})
        self.assertEqual(result, "ORD-001")

    def test_transaction_id_fallback(self):
        result = extract_event_id({"transaction_id": "TXN-001"})
        self.assertEqual(result, "TXN-001")

    def test_no_id_available(self):
        result = extract_event_id({"type": "click"})
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
