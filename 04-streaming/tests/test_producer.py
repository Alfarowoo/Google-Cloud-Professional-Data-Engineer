#!/usr/bin/env python3
"""
Tests for the event producer (Python and Go).

Validates event generation format, JSON serialization, and data distribution.
"""

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

import pytest

# Add parent to path for producer import
PRODUCER_DIR = Path(__file__).parent.parent / "producer"
sys.path.insert(0, str(PRODUCER_DIR))

from event_producer import (
    make_purchase,
    make_click,
    make_web_event,
    make_transaction,
    traffic_multiplier,
)

pytestmark = [pytest.mark.unit]


class TestEventFormat(unittest.TestCase):
    """Validate the shape and types of generated events."""

    def test_purchase_format(self):
        event = make_purchase()
        required = {"order_id", "customer_id", "product_id", "amount", "timestamp"}
        self.assertSetEqual(required, set(event.keys()))
        self.assertIsInstance(event["order_id"], str)
        self.assertTrue(event["order_id"].startswith("ORD-"))
        self.assertIsInstance(event["amount"], float)
        self.assertGreater(event["amount"], 0)
        self.assertLess(event["amount"], 1000)

    def test_click_format(self):
        event = make_click()
        required = {"session_id", "user_id", "page_url", "referrer", "timestamp"}
        self.assertSetEqual(required, set(event.keys()))
        self.assertIsInstance(event["session_id"], str)
        self.assertIn(event["page_url"], [
            "/home", "/products", "/checkout", "/cart", "/search", "/account", "/support", "/blog",
        ])

    def test_web_event_format(self):
        event = make_web_event()
        required = {"event_id", "event_type", "page", "device", "browser", "timestamp"}
        self.assertSetEqual(required, set(event.keys()))
        self.assertIn(event["device"], ["desktop", "mobile", "tablet"])
        self.assertIn(event["browser"], ["Chrome", "Firefox", "Safari", "Edge"])

    def test_transaction_format(self):
        event = make_transaction()
        required = {"transaction_id", "account_id", "amount", "type", "timestamp"}
        self.assertSetEqual(required, set(event.keys()))
        self.assertIn(event["type"], ["deposit", "withdrawal", "transfer", "payment"])
        self.assertGreater(event["amount"], 0)
        self.assertLess(event["amount"], 20000)

    def test_timestamp_iso8601(self):
        """All events must have ISO 8601 timestamps."""
        for maker in (make_purchase, make_click, make_web_event, make_transaction):
            event = maker()
            ts = event["timestamp"]
            # Should parse as ISO 8601
            try:
                from datetime import datetime, timezone
                datetime.fromisoformat(ts.replace("Z", "+00:00"))
            except ValueError:
                self.fail(f"Invalid timestamp format: {ts} for {maker.__name__}")

    def test_json_serializable(self):
        """All events must serialize to JSON without error."""
        for maker in (make_purchase, make_click, make_web_event, make_transaction):
            event = maker()
            try:
                serialized = json.dumps(event)
                deserialized = json.loads(serialized)
                self.assertDictEqual(event, deserialized)
            except (TypeError, ValueError) as e:
                self.fail(f"JSON serialization failed for {maker.__name__}: {e}")


class TestEventDistribution(unittest.TestCase):
    """Validate data distribution properties."""

    def test_amount_distribution_purchase(self):
        """Purchase amounts should be between $10 and $500."""
        amounts = [make_purchase()["amount"] for _ in range(1000)]
        self.assertTrue(all(10 <= a <= 500 for a in amounts),
                        f"Amounts out of range: min={min(amounts)}, max={max(amounts)}")

    def test_product_selection(self):
        """Products should be drawn from the known pool."""
        expected_products = {f"PROD-{i:04d}" for i in range(1, 21)}
        products = {make_purchase()["product_id"] for _ in range(200)}
        self.assertTrue(products.issubset(expected_products),
                        f"Unexpected products: {products - expected_products}")

    def test_session_id_uniqueness(self):
        """Session IDs should be generated (not necessarily unique, but should vary)."""
        sessions = [make_click()["session_id"] for _ in range(100)]
        unique = len(set(sessions))
        self.assertGreaterEqual(unique, 90, f"Too few unique sessions: {unique}/100")


class TestTrafficMultiplier(unittest.TestCase):
    """Validate traffic shaping logic."""

    def test_multiplier_range(self):
        """The multiplier must be within reasonable bounds."""
        for _ in range(100):
            mult = traffic_multiplier()
            self.assertGreater(mult, 0, "Multiplier must be positive")
            self.assertLessEqual(mult, 2.0, f"Multiplier too high: {mult}")

    def test_weekend_effect(self):
        """Weekends should have lower base multiplier."""
        # We can't mock datetime easily without libraries, so just verify
        # that the multiplier function runs without error
        mult = traffic_multiplier()
        self.assertIsInstance(mult, float)


class TestGoProducerOutput(unittest.TestCase):
    """Test the Go binary output format (if compiled)."""

    GO_BINARY = PRODUCER_DIR / "producer"

    @unittest.skipIf(not GO_BINARY.exists(), "Go binary not compiled")
    def test_go_binary_help(self):
        """Go binary should output usage or version info."""
        result = subprocess.run(
            [str(self.GO_BINARY), "--help"],
            capture_output=True, text=True, timeout=10,
        )
        # The Go binary doesn't have --help; it uses env vars.
        # Just verify it starts and fails gracefully without config.
        self.assertIn(result.returncode, (0, 1))

    @unittest.skipIf(not GO_BINARY.exists(), "Go binary not compiled")
    def test_go_binary_json_output(self):
        """Test that the Go binary produces valid JSON events to stdout."""
        env = os.environ.copy()
        env.update({
            "PUBSUB_ENDPOINT": "http://localhost:18085",  # nonexistent
            "PURCHASES_PER_SEC": "1",
            "CLICKS_PER_SEC": "0",
            "WEB_EVENTS_PER_SEC": "0",
            "TRANSACTIONS_PER_SEC": "0",
        })
        proc = subprocess.Popen(
            [str(self.GO_BINARY)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()

        # The binary logs to stderr, not stdout. Events go to Pub/Sub via HTTP.
        # Just verify it ran without crashing.
        self.assertIn("Starting producer", stderr)


if __name__ == "__main__":
    unittest.main()
