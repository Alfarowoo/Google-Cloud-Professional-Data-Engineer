#!/usr/bin/env python3
"""
Tests for the Apache Beam streaming pipeline.

Uses the DirectRunner in batch mode with synthetic input data.
Tests parsing, windowing, aggregation, and anomaly detection.
"""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import pytest
import apache_beam as beam
from apache_beam.testing.test_pipeline import TestPipeline
from apache_beam.testing.util import assert_that, equal_to, is_not_empty
from apache_beam.transforms.window import FixedWindows, TimestampedValue

# Add consumer to path
CONSUMER_DIR = Path(__file__).parent.parent / "consumer"
sys.path.insert(0, str(CONSUMER_DIR))

from streaming_pipeline import (
    ParseEventFn,
    ExtractRevenueFn,
    ExtractClicksFn,
    ExtractActiveUsersFn,
    WindowMetadataFn,
    JsonEncodeFn,
    EVENT_PARQUET_SCHEMA,
)
from deduplication import DeduplicateFn

pytestmark = [pytest.mark.integration]


def _make_event(event_type: str, data: dict, ts: str | None = None) -> bytes:
    """Create a serialized event payload (what the pipeline receives from Pub/Sub)."""
    if ts is None:
        ts = datetime.now(timezone.utc).isoformat()
    event = {"type": event_type, "data": data, "timestamp": ts}
    return json.dumps(event).encode("utf-8")


class TestParseEventFn(unittest.TestCase):
    """Test JSON parsing and field flattening."""

    def test_parse_purchase_event(self):
        data = {
            "order_id": "ORD-000001",
            "customer_id": "CUST-1001",
            "product_id": "PROD-001",
            "amount": 49.99,
        }
        raw = _make_event("purchase", data)

        with TestPipeline() as p:
            output = (
                p
                | beam.Create([raw])
                | beam.ParDo(ParseEventFn())
            )

            def check(records):
                self.assertEqual(len(records), 1)
                rec = records[0]
                self.assertEqual(rec["type"], "purchase")
                self.assertEqual(rec["order_id"], "ORD-000001")
                self.assertEqual(rec["customer_id"], "CUST-1001")
                self.assertEqual(rec["amount"], 49.99)
                self.assertIsNotNone(rec["processing_time"])

            assert_that(output, check)

    def test_parse_click_event(self):
        data = {
            "session_id": "SESS-001",
            "user_id": "USER-0001",
            "page_url": "/home",
            "referrer": "google.com",
        }
        raw = _make_event("click", data)

        with TestPipeline() as p:
            output = (
                p
                | beam.Create([raw])
                | beam.ParDo(ParseEventFn())
            )

            def check(records):
                self.assertEqual(len(records), 1)
                rec = records[0]
                self.assertEqual(rec["type"], "click")
                self.assertEqual(rec["session_id"], "SESS-001")
                self.assertEqual(rec["page_url"], "/home")

            assert_that(output, check)

    def test_parse_invalid_json(self):
        """Invalid JSON should be silently dropped (parse error counter incremented)."""
        invalid_payload = b"not valid json"

        with TestPipeline() as p:
            output = (
                p
                | beam.Create([invalid_payload])
                | beam.ParDo(ParseEventFn())
            )
            assert_that(output, equal_to([]))

    def test_parse_multiple_events(self):
        events = [
            _make_event("purchase", {"order_id": "ORD-001", "amount": 10.0}),
            _make_event("click", {"session_id": "SESS-001", "page_url": "/home"}),
            _make_event("web_event", {"event_id": "EVT-001", "event_type": "page_view"}),
            _make_event("transaction", {"transaction_id": "TXN-001", "amount": 500.0}),
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.ParDo(ParseEventFn())
            )

            def check(records):
                self.assertEqual(len(records), 4)
                types = [r["type"] for r in records]
                self.assertCountEqual(types, ["purchase", "click", "web_event", "transaction"])

            assert_that(output, check)


class TestExtractRevenueFn(unittest.TestCase):
    """Test revenue extraction from purchase events."""

    def test_extract_purchase_revenue(self):
        events = [
            {"type": "purchase", "amount": 99.99},
            {"type": "click", "amount": 0},
            {"type": "purchase", "amount": 149.50},
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.ParDo(ExtractRevenueFn())
            )
            assert_that(output, equal_to([99.99, 149.50]))

    def test_no_purchases(self):
        events = [
            {"type": "click", "amount": 0},
            {"type": "transaction", "amount": 500},
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.ParDo(ExtractRevenueFn())
            )
            assert_that(output, equal_to([]))


class TestExtractClicksFn(unittest.TestCase):
    """Test click extraction."""

    def test_extract_clicks(self):
        events = [
            {"type": "click", "page_url": "/home"},
            {"type": "click", "page_url": "/products"},
            {"type": "purchase", "page_url": ""},
            {"type": "click", "page_url": "/home"},
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.ParDo(ExtractClicksFn())
            )
            assert_that(output, equal_to([
                ("/home", 1),
                ("/products", 1),
                ("/home", 1),
            ]))


class TestExtractActiveUsersFn(unittest.TestCase):
    """Test session extraction."""

    def test_extract_sessions(self):
        events = [
            {"session_id": "SESS-001"},
            {"session_id": "SESS-001"},
            {"session_id": "SESS-002"},
            {"session_id": None},
            {},
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.ParDo(ExtractActiveUsersFn())
            )
            assert_that(output, equal_to(["SESS-001", "SESS-001", "SESS-002"]))

    def test_empty_sessions(self):
        events = [{"type": "purchase"}, {"type": "web_event"}]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.ParDo(ExtractActiveUsersFn())
            )
            assert_that(output, equal_to([]))


class TestWindowedAggregation(unittest.TestCase):
    """Test windowed event counting."""

    def test_event_count_per_type(self):
        """Count events per type within a fixed window."""
        events = [
            TimestampedValue({"type": "purchase"}, 0),
            TimestampedValue({"type": "purchase"}, 10),
            TimestampedValue({"type": "click"}, 20),
            TimestampedValue({"type": "web_event"}, 30),
            TimestampedValue({"type": "click"}, 40),
            TimestampedValue({"type": "purchase"}, 50),
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.WindowInto(FixedWindows(60))
                | beam.Map(lambda e: (e["type"], 1))
                | beam.CombinePerKey(sum)
            )
            assert_that(output, equal_to([
                ("purchase", 3),
                ("click", 2),
                ("web_event", 1),
            ]))


class TestDeduplicateFn(unittest.TestCase):
    """Test deduplication logic."""

    def test_deduplicate_duplicate_order(self):
        """Same order_id within a window should be deduplicated."""
        events = [
            {"type": "purchase", "order_id": "ORD-001"},
            {"type": "purchase", "order_id": "ORD-001"},
            {"type": "purchase", "order_id": "ORD-002"},
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.WindowInto(FixedWindows(60))
                | beam.ParDo(DeduplicateFn())
            )

            def check(records):
                self.assertEqual(len(records), 2)
                ids = [r["order_id"] for r in records]
                self.assertCountEqual(ids, ["ORD-001", "ORD-002"])

            assert_that(output, check)

    def test_deduplicate_unique_events(self):
        """All unique events should pass through."""
        events = [
            {"type": "click", "session_id": "SESS-001", "timestamp": "2025-01-01T00:00:00"},
            {"type": "click", "session_id": "SESS-002", "timestamp": "2025-01-01T00:01:00"},
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(events)
                | beam.WindowInto(FixedWindows(60))
                | beam.ParDo(DeduplicateFn())
            )
            assert_that(output, is_not_empty())


class TestJsonEncodeFn(unittest.TestCase):
    """Test JSON serialization."""

    def test_json_encode(self):
        records = [
            {"type": "purchase", "amount": 49.99},
            {"type": "click", "page": "/home"},
        ]

        with TestPipeline() as p:
            output = (
                p
                | beam.Create(records)
                | beam.ParDo(JsonEncodeFn())
            )

            def check(strings):
                self.assertEqual(len(strings), 2)
                for s in strings:
                    parsed = json.loads(s)
                    self.assertIn("type", parsed)

            assert_that(output, check)


import pyarrow as pa


class TestSchemaConsistency(unittest.TestCase):
    """Verify Parquet schema matches expected event fields."""

    def test_parquet_schema_fields(self):
        """All expected event fields should be in the schema."""
        expected = {
            "type", "event_id", "order_id", "customer_id", "product_id",
            "account_id", "transaction_id", "session_id", "user_id",
            "page_url", "page", "referrer", "device", "browser",
            "event_type", "tx_type", "amount",
            "timestamp", "processing_time", "window_start", "window_end",
        }
        schema_fields = {f.name for f in EVENT_PARQUET_SCHEMA}
        self.assertSetEqual(expected, schema_fields,
                            msg=f"Missing: {expected - schema_fields}, Extra: {schema_fields - expected}")

    def test_parquet_schema_types(self):
        """Verify critical field types."""
        field_map = {f.name: f.type for f in EVENT_PARQUET_SCHEMA}
        self.assertEqual(field_map["amount"], pa.float64())
        self.assertEqual(field_map["type"], pa.string())


if __name__ == "__main__":
    unittest.main()
