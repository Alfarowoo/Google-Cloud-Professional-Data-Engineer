#!/usr/bin/env python3
"""
Lightweight Python event producer for the streaming pipeline.

Generates realistic simulated events (purchases, clicks, web events,
transactions) and publishes them to a Pub/Sub emulator via HTTP REST API.

For production performance, use the Go producer (main.go) instead.
"""

import argparse
import base64
import json
import logging
import os
import random
import signal
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Callable

import requests

logger = logging.getLogger("event_producer")

# ---------------------------------------------------------------------------
# Data pools
# ---------------------------------------------------------------------------

PRODUCTS = [f"PROD-{i:04d}" for i in range(1, 21)]
CUSTOMERS = [f"CUST-{i:05d}" for i in range(1, 101)]
PAGES = ["/home", "/products", "/checkout", "/cart", "/search", "/account", "/support", "/blog"]
DEVICES = ["desktop", "mobile", "tablet"]
BROWSERS = ["Chrome", "Firefox", "Safari", "Edge"]
REFERRERS = ["google.com", "facebook.com", "twitter.com", "direct", "email", "instagram.com"]
TX_TYPES = ["deposit", "withdrawal", "transfer", "payment"]
WEB_EVENT_TYPES = ["page_view", "button_click", "form_submit", "scroll", "error", "login"]


# ---------------------------------------------------------------------------
# Event generators
# ---------------------------------------------------------------------------

def make_purchase() -> dict:
    return {
        "order_id": f"ORD-{random.randint(100000, 999999)}",
        "customer_id": random.choice(CUSTOMERS),
        "product_id": random.choice(PRODUCTS),
        "amount": round(random.uniform(10.0, 500.0), 2),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def make_click() -> dict:
    return {
        "session_id": str(uuid.uuid4()),
        "user_id": f"USER-{random.randint(1, 5000):04d}",
        "page_url": random.choice(PAGES),
        "referrer": random.choice(REFERRERS),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def make_web_event() -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": random.choice(WEB_EVENT_TYPES),
        "page": random.choice(PAGES),
        "device": random.choice(DEVICES),
        "browser": random.choice(BROWSERS),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def make_transaction() -> dict:
    return {
        "transaction_id": str(uuid.uuid4()),
        "account_id": f"ACCT-{random.randint(1000, 99999):05d}",
        "amount": round(random.uniform(10.0, 10000.0), 2),
        "type": random.choice(TX_TYPES),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------------------------
# Traffic shaping
# ---------------------------------------------------------------------------

def traffic_multiplier() -> float:
    """Return a multiplier [0.2, 2.0] based on current UTC hour/weekday."""
    now = datetime.now(timezone.utc)
    hour = now.hour
    weekday = now.weekday()

    base = 0.4 if weekday >= 5 else 1.0  # weekends quieter

    if 9 <= hour < 12:
        daily = 1.8
    elif 12 <= hour < 14:
        daily = 1.5
    elif 14 <= hour < 17:
        daily = 2.0
    elif 17 <= hour < 20:
        daily = 1.2
    elif hour >= 20 or hour < 6:
        daily = 0.3
    else:
        daily = 0.8

    return base * daily


# ---------------------------------------------------------------------------
# Pub/Sub Publisher
# ---------------------------------------------------------------------------

class PubSubPublisher:
    """Publishes events to a Pub/Sub emulator via the REST API."""

    def __init__(self, endpoint: str, project_id: str, topic_id: str):
        self.endpoint = endpoint.rstrip("/")
        self.project_id = project_id
        self.topic_id = topic_id
        self._ensure_topic()
        self.publish_url = (
            f"{self.endpoint}/v1/projects/{project_id}/topics/{topic_id}:publish"
        )

    def _ensure_topic(self):
        url = f"{self.endpoint}/v1/projects/{self.project_id}/topics/{self.topic_id}"
        body = json.dumps({"name": f"projects/{self.project_id}/topics/{self.topic_id}"})
        resp = requests.put(url, data=body, headers={"Content-Type": "application/json"})
        if resp.status_code not in (200, 409):
            logger.warning("Topic creation returned %d: %s", resp.status_code, resp.text)

    def publish(self, event_type: str, data: dict) -> bool:
        event = {
            "type": event_type,
            "data": data,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        payload = base64.b64encode(json.dumps(event).encode()).decode()
        body = json.dumps({"messages": [{"data": payload}]})
        try:
            resp = requests.post(
                self.publish_url,
                data=body,
                headers={"Content-Type": "application/json"},
                timeout=5,
            )
            return resp.status_code < 300
        except requests.RequestException as e:
            logger.error("Publish failed: %s", e)
            return False


# ---------------------------------------------------------------------------
# Producer loop
# ---------------------------------------------------------------------------

def produce_loop(
    publisher: PubSubPublisher,
    event_type: str,
    generator: Callable[[], dict],
    rate: int,
    stop_event,
):
    """Generate events at the given rate and publish them."""
    if rate <= 0:
        return

    interval = 1.0 / rate
    while not stop_event.is_set():
        mult = traffic_multiplier()
        if random.random() > mult:
            time.sleep(interval)
            continue

        data = generator()
        publisher.publish(event_type, data)
        time.sleep(interval)


# ---------------------------------------------------------------------------
# stdout output mode (for piping into Beam DirectRunner)
# ---------------------------------------------------------------------------

def produce_stdout(
    event_type: str,
    generator: Callable[[], dict],
    rate: int,
    stop_event,
):
    """Generate events and write them as JSON lines to stdout."""
    if rate <= 0:
        return

    interval = 1.0 / rate
    while not stop_event.is_set():
        mult = traffic_multiplier()
        if random.random() > mult:
            time.sleep(interval)
            continue

        event = {
            "type": event_type,
            "data": generator(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        print(json.dumps(event), flush=True)
        time.sleep(interval)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Streaming Event Producer")
    parser.add_argument(
        "--mode",
        choices=["pubsub", "stdout"],
        default="pubsub",
        help="Output mode (default: pubsub)",
    )
    parser.add_argument("--endpoint", default="http://localhost:8085", help="Pub/Sub emulator endpoint")
    parser.add_argument("--project", default="dev-project", help="GCP project ID")
    parser.add_argument("--topic", default="transactions", help="Pub/Sub topic ID")
    parser.add_argument("--purchases", type=int, default=5, help="Purchases per second")
    parser.add_argument("--clicks", type=int, default=50, help="Clicks per second")
    parser.add_argument("--web-events", type=int, default=100, help="Web events per second")
    parser.add_argument("--transactions", type=int, default=10, help="Transactions per second")
    parser.add_argument("--duration", type=int, default=0, help="Run duration in seconds (0 = forever)")
    parser.add_argument("--log-level", default="INFO", help="Logging level")

    args = parser.parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO),
                        format="%(asctime)s [%(name)s] %(levelname)s %(message)s")

    stop_event = threading.Event()

    # Signal handling
    def handle_signal(signum, frame):
        logger.info("Received signal %s, shutting down...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    producers = [
        ("purchase", make_purchase, args.purchases),
        ("click", make_click, args.clicks),
        ("web_event", make_web_event, args.web_events),
        ("transaction", make_transaction, args.transactions),
    ]

    if args.mode == "pubsub":
        publisher = PubSubPublisher(args.endpoint, args.project, args.topic)
        target = lambda et, gen, rate: produce_loop(publisher, et, gen, rate, stop_event)
    else:
        target = produce_stdout

    logger.info(
        "Starting producer (%s mode) — %d purch/s, %d click/s, %d web/s, %d tx/s",
        args.mode, args.purchases, args.clicks, args.web_events, args.transactions,
    )

    threads = []
    for event_type, generator, rate in producers:
        if rate <= 0:
            continue
        t = threading.Thread(
            target=target,
            args=(event_type, generator, rate),
            daemon=True,
        )
        t.start()
        threads.append(t)

    if args.duration > 0:
        time.sleep(args.duration)
        stop_event.set()
    else:
        # Wait until signal
        stop_event.wait()

    for t in threads:
        t.join(timeout=5)

    logger.info("Producer shut down.")


class _SimpleEvent:
    """Minimal threading.Event stand-in if threading not fully available."""
    def __init__(self):
        self._set = False
    def is_set(self):
        return self._set
    def set(self):
        self._set = True
    def wait(self):
        while not self._set:
            time.sleep(0.1)


if __name__ == "__main__":
    main()
