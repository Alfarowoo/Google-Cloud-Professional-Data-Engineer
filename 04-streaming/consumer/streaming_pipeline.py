#!/usr/bin/env python3
"""
Apache Beam streaming pipeline for real-time event processing.

Reads events from Pub/Sub emulator, parses JSON, applies windowing,
detects anomalies, aggregates metrics, and writes outputs to Parquet
and JSON metrics files.

Usage:
    DirectRunner (local):
        python streaming_pipeline.py \\
            --subscription projects/dev-project/subscriptions/transactions-sub \\
            --output_path ./output \\
            --window_duration 5

    Dataflow (remote):
        python streaming_pipeline.py \\
            --runner DataflowRunner \\
            --project my-project \\
            --region us-central1 \\
            --subscription projects/my-project/subscriptions/events-sub \\
            --output_path gs://my-bucket/output \\
            --window_duration 5 \\
            --streaming
"""

import argparse
import json
import logging
import os
import time
from collections import defaultdict
from datetime import datetime, timezone

import apache_beam as beam
from apache_beam.io import ReadFromPubSub, WriteToText
from apache_beam.io.parquetio import WriteToParquet
from apache_beam.metrics import Metrics
from apache_beam.options.pipeline_options import (
    PipelineOptions,
    StandardOptions,
)
from apache_beam.transforms.window import (
    FixedWindows,
    TimestampedValue,
)

import pyarrow as pa

from deduplication import DeduplicateFn, IdempotentBatchWriter

# ---------------------------------------------------------------------------
# Schema for Parquet output
# ---------------------------------------------------------------------------

EVENT_PARQUET_SCHEMA = pa.schema([
    pa.field("type", pa.string()),
    pa.field("event_id", pa.string()),
    pa.field("order_id", pa.string()),
    pa.field("customer_id", pa.string()),
    pa.field("product_id", pa.string()),
    pa.field("account_id", pa.string()),
    pa.field("transaction_id", pa.string()),
    pa.field("session_id", pa.string()),
    pa.field("user_id", pa.string()),
    pa.field("page_url", pa.string()),
    pa.field("page", pa.string()),
    pa.field("referrer", pa.string()),
    pa.field("device", pa.string()),
    pa.field("browser", pa.string()),
    pa.field("event_type", pa.string()),
    pa.field("tx_type", pa.string()),
    pa.field("amount", pa.float64()),
    pa.field("timestamp", pa.timestamp("us", tz="UTC")),
    pa.field("processing_time", pa.timestamp("us", tz="UTC")),
    pa.field("window_start", pa.timestamp("us", tz="UTC")),
    pa.field("window_end", pa.timestamp("us", tz="UTC")),
])

# ---------------------------------------------------------------------------
# DoFns
# ---------------------------------------------------------------------------


class ParseEventFn(beam.DoFn):
    """Parse JSON bytes into a flat dictionary with a common schema."""

    def __init__(self):
        self.parse_errors = Metrics.counter("streaming", "parse_errors")
        self.events_processed = Metrics.counter("streaming", "events_processed")

    def process(self, element, window=beam.DoFn.WindowParam):
        try:
            raw = json.loads(element.decode("utf-8")) if isinstance(element, bytes) else element
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logging.error("Failed to decode event: %s | data: %s", e, element[:200])
            self.parse_errors.inc()
            return

        event_type = raw.get("type", "unknown")
        data = raw.get("data", {})
        timestamp_str = raw.get("timestamp") or data.get("timestamp", datetime.now(timezone.utc).isoformat())

        # Parse timestamp
        try:
            ts = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            ts = datetime.now(timezone.utc)

        # Flatten into a common record
        record = {
            "type": event_type,
            "event_id": data.get("event_id") or raw.get("event_id", ""),
            "order_id": data.get("order_id", ""),
            "customer_id": data.get("customer_id", ""),
            "product_id": data.get("product_id", ""),
            "account_id": data.get("account_id", ""),
            "transaction_id": data.get("transaction_id", ""),
            "session_id": data.get("session_id", ""),
            "user_id": data.get("user_id", ""),
            "page_url": data.get("page_url", ""),
            "page": data.get("page", ""),
            "referrer": data.get("referrer", ""),
            "device": data.get("device", ""),
            "browser": data.get("browser", ""),
            "event_type": data.get("event_type", ""),
            "tx_type": data.get("type", ""),
            "amount": float(data.get("amount", 0.0)),
            "timestamp": ts,
            "processing_time": datetime.now(timezone.utc),
        }

        self.events_processed.inc()
        yield record


class ExtractRevenueFn(beam.DoFn):
    """Extract revenue amount from purchase events."""

    def process(self, element):
        if element["type"] == "purchase" and element["amount"] > 0:
            yield element["amount"]


class ExtractClicksFn(beam.DoFn):
    """Extract page_url from click events for CTR calculation."""

    def process(self, element):
        if element["type"] == "click":
            yield (element.get("page_url", "unknown"), 1)


class ExtractActiveUsersFn(beam.DoFn):
    """Extract unique sessions for active-user counting."""

    def process(self, element):
        session = element.get("session_id")
        if session:
            yield session


class AnomalyDetectorFn(beam.DoFn):
    """
    Stateful DoFn that flags anomaly windows where event count exceeds
    mean + 3*stddev of the last N windows.

    Uses a bag state to store historical window counts.
    """

    HISTORY_WINDOWS = 20  # number of historical windows to retain

    def __init__(self):
        from apache_beam.transforms.userstate import (
            BagStateSpec,
            ReadModifyWriteStateSpec,
        )
        self.hist_state = BagStateSpec("history", beam.coders.FloatCoder())
        self.anomalies = Metrics.counter("streaming", "anomalies_detected")

    def process(
        self,
        element,
        window=beam.DoFn.WindowParam,
        history=beam.DoFn.StateParam(BagStateSpec("history", beam.coders.FloatCoder())),
    ):
        event_type, count = element
        # Cast count to float
        count = float(count)

        # Read historical counts
        historical = list(history.read())

        if len(historical) >= 3:
            mean = sum(historical) / len(historical)
            variance = sum((x - mean) ** 2 for x in historical) / len(historical)
            stddev = variance ** 0.5

            threshold = mean + 3 * stddev if stddev > 0 else float("inf")
            is_anomaly = count > threshold

            if is_anomaly:
                self.anomalies.inc()
                yield {
                    "type": "anomaly",
                    "event_type": event_type,
                    "current_count": count,
                    "mean": round(mean, 2),
                    "stddev": round(stddev, 2),
                    "threshold": round(threshold, 2),
                    "window_start": window.start.to_utc_datetime().isoformat(),
                    "window_end": window.end.to_utc_datetime().isoformat(),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                logging.warning(
                    "ANOMALY [%s] count=%.0f mean=%.2f stddev=%.2f threshold=%.2f",
                    event_type, count, mean, stddev, threshold,
                )

        # Update history: add current, trim oldest
        history.add(count)
        all_vals = list(history.read())
        if len(all_vals) > self.HISTORY_WINDOWS:
            # Trim by clearing and re-adding only the last N values
            history.clear()
            for v in all_vals[-self.HISTORY_WINDOWS:]:
                history.add(v)


class WindowMetadataFn(beam.DoFn):
    """Attach window start/end timestamps to elements."""

    def process(self, element, window=beam.DoFn.WindowParam):
        if isinstance(element, dict):
            element["window_start"] = window.start.to_utc_datetime()
            element["window_end"] = window.end.to_utc_datetime()
        yield element


class JsonEncodeFn(beam.DoFn):
    """Serialize a dict to a JSON string."""

    def process(self, element):
        yield json.dumps(element, default=str)


# ---------------------------------------------------------------------------
# Windowed aggregations
# ---------------------------------------------------------------------------


def apply_windowed_aggregations(events, window_duration_minutes, output_path):
    """
    Apply all windowed aggregations to the event stream.
    
    Args:
        events: PCollection of parsed event dicts
        window_duration_minutes: Fixed window duration
        output_path: Base path for output files
    """
    window_duration = window_duration_minutes * 60

    # Assign event time from the parsed timestamp
    events_with_ts = (
        events
        | f"Timestamp_{window_duration_minutes}m" >> beam.Map(
            lambda e: beam.window.TimestampedValue(e, e["timestamp"].timestamp())
        )
    )

    # Apply fixed window
    windowed = events_with_ts | f"Window_{window_duration_minutes}m" >> beam.WindowInto(
        FixedWindows(window_duration)
    )

    # Attach window metadata
    windowed_meta = windowed | f"Meta_{window_duration_minutes}m" >> beam.ParDo(WindowMetadataFn())

    # -----------------------------------------------------------------------
    # 1. Event count per type
    # -----------------------------------------------------------------------
    event_counts = (
        windowed_meta
        | f"ExtractType_{window_duration_minutes}m" >> beam.Map(lambda e: (e["type"], 1))
        | f"CountType_{window_duration_minutes}m" >> beam.CombinePerKey(sum)
    )

    _ = (
        event_counts
        | f"FormatCount_{window_duration_minutes}m" >> beam.ParDo(
            _format_count_metric, window_duration_minutes
        )
        | f"WriteCount_{window_duration_minutes}m" >> JsonEncodeFn()
        | f"WriteCountFile_{window_duration_minutes}m" >> WriteToText(
            os.path.join(output_path, f"metrics/event_counts_{window_duration_minutes}m"),
            file_name_suffix=".jsonl",
            shard_name_template="-SSSSS-of-NNNNN",
        )
    )

    # -----------------------------------------------------------------------
    # 2. Revenue per window (purchases only)
    # -----------------------------------------------------------------------
    revenue = (
        windowed_meta
        | f"ExtractRevenue_{window_duration_minutes}m" >> beam.ParDo(ExtractRevenueFn())
        | f"SumRevenue_{window_duration_minutes}m" >> beam.CombineGlobally(sum).without_defaults()
    )

    _ = (
        revenue
        | f"FormatRevenue_{window_duration_minutes}m" >> beam.ParDo(
            _format_revenue_metric, window_duration_minutes
        )
        | f"WriteRevenue_{window_duration_minutes}m" >> JsonEncodeFn()
        | f"WriteRevenueFile_{window_duration_minutes}m" >> WriteToText(
            os.path.join(output_path, f"metrics/revenue_{window_duration_minutes}m"),
            file_name_suffix=".jsonl",
            shard_name_template="-SSSSS-of-NNNNN",
        )
    )

    # -----------------------------------------------------------------------
    # 3. Click-through rate per page
    # -----------------------------------------------------------------------
    click_counts = (
        windowed_meta
        | f"ExtractClicks_{window_duration_minutes}m" >> beam.ParDo(ExtractClicksFn())
        | f"SumClicks_{window_duration_minutes}m" >> beam.CombinePerKey(sum)
    )

    _ = (
        click_counts
        | f"FormatCTR_{window_duration_minutes}m" >> beam.ParDo(
            _format_ctr_metric, window_duration_minutes
        )
        | f"WriteCTR_{window_duration_minutes}m" >> JsonEncodeFn()
        | f"WriteCTRFile_{window_duration_minutes}m" >> WriteToText(
            os.path.join(output_path, f"metrics/ctr_{window_duration_minutes}m"),
            file_name_suffix=".jsonl",
            shard_name_template="-SSSSS-of-NNNNN",
        )
    )

    # -----------------------------------------------------------------------
    # 4. Active users (unique session count)
    # -----------------------------------------------------------------------
    active_users = (
        windowed_meta
        | f"ExtractSessions_{window_duration_minutes}m" >> beam.ParDo(ExtractActiveUsersFn())
        | f"DistinctSessions_{window_duration_minutes}m" >> beam.Distinct()
        | f"CountSessions_{window_duration_minutes}m" >> beam.combiners.Count.Globally()
    )

    _ = (
        active_users
        | f"FormatActive_{window_duration_minutes}m" >> beam.ParDo(
            _format_active_users_metric, window_duration_minutes
        )
        | f"WriteActive_{window_duration_minutes}m" >> JsonEncodeFn()
        | f"WriteActiveFile_{window_duration_minutes}m" >> WriteToText(
            os.path.join(output_path, f"metrics/active_users_{window_duration_minutes}m"),
            file_name_suffix=".jsonl",
            shard_name_template="-SSSSS-of-NNNNN",
        )
    )

    # -----------------------------------------------------------------------
    # 5. Anomaly detection
    # -----------------------------------------------------------------------
    anomalies = (
        event_counts
        | f"DetectAnomalies_{window_duration_minutes}m" >> beam.ParDo(AnomalyDetectorFn())
    )

    _ = (
        anomalies
        | f"WriteAnomalies_{window_duration_minutes}m" >> JsonEncodeFn()
        | f"WriteAnomaliesFile_{window_duration_minutes}m" >> WriteToText(
            os.path.join(output_path, f"metrics/anomalies_{window_duration_minutes}m"),
            file_name_suffix=".jsonl",
            shard_name_template="-SSSSS-of-NNNNN",
        )
    )

    # -----------------------------------------------------------------------
    # 6. Write raw events to Parquet
    # -----------------------------------------------------------------------
    _ = (
        windowed_meta
        | f"WriteParquet_{window_duration_minutes}m" >> WriteToParquet(
            os.path.join(output_path, f"events/events_{window_duration_minutes}m"),
            schema=EVENT_PARQUET_SCHEMA,
            file_name_suffix=".parquet",
            shard_name_template="-SSSSS-of-NNNNN",
        )
    )

    return {
        "event_counts": event_counts,
        "revenue": revenue,
        "click_counts": click_counts,
        "active_users": active_users,
        "anomalies": anomalies,
    }


# ---------------------------------------------------------------------------
# Metric formatters
# ---------------------------------------------------------------------------


def _format_count_metric(element, window_minutes):
    """Format (event_type, count) into a metric dict."""
    event_type, count = element
    yield {
        "metric": "event_count",
        "event_type": event_type,
        "count": count,
        "window_minutes": window_minutes,
    }


def _format_revenue_metric(element, window_minutes):
    """Format total revenue into a metric dict."""
    yield {
        "metric": "revenue",
        "total": element,
        "window_minutes": window_minutes,
    }


def _format_ctr_metric(element, window_minutes):
    """Format (page, clicks) into a metric dict."""
    page, clicks = element
    yield {
        "metric": "click_through",
        "page": page,
        "clicks": clicks,
        "window_minutes": window_minutes,
    }


def _format_active_users_metric(element, window_minutes):
    """Format active user count into a metric dict."""
    yield {
        "metric": "active_users",
        "count": element,
        "window_minutes": window_minutes,
    }


# ---------------------------------------------------------------------------
# Pipeline builder
# ---------------------------------------------------------------------------


def build_pipeline(
    subscription=None,
    topic=None,
    window_durations=(1, 5, 60),
    output_path="output",
    enable_dedup=True,
    beam_args=None,
):
    """
    Build and run the streaming pipeline.
    
    Args:
        subscription: Pub/Sub subscription path
        topic: Pub/Sub topic path (used if subscription not given)
        window_durations: Tuple of window durations in minutes
        output_path: Base output path
        enable_dedup: Whether to apply deduplication
        beam_args: Additional Beam pipeline args
    """
    options = PipelineOptions(beam_args or [])
    standard_options = options.view_as(StandardOptions)
    standard_options.streaming = True

    # Respect PUBSUB_EMULATOR_HOST for local development
    emulator_host = os.environ.get("PUBSUB_EMULATOR_HOST")
    if emulator_host:
        logging.info("Using Pub/Sub emulator at %s", emulator_host)

    pipeline = beam.Pipeline(options=options)

    # -------------------------------------------------------------------
    # Source: Read from Pub/Sub
    # -------------------------------------------------------------------
    if subscription:
        raw_events = pipeline | "ReadFromSubscription" >> ReadFromPubSub(
            subscription=subscription, with_attributes=False
        )
    elif topic:
        raw_events = pipeline | "ReadFromTopic" >> ReadFromPubSub(
            topic=topic, with_attributes=False
        )
    else:
        raise ValueError("Either --subscription or --topic is required")

    # -------------------------------------------------------------------
    # Parse
    # -------------------------------------------------------------------
    parsed = raw_events | "ParseJson" >> beam.ParDo(ParseEventFn())

    # -------------------------------------------------------------------
    # Deduplicate (optional)
    # -------------------------------------------------------------------
    if enable_dedup:
        parsed = parsed | "Deduplicate" >> beam.ParDo(DeduplicateFn())

    # -------------------------------------------------------------------
    # Write raw (unwindowed) events as a snapshot, too
    # -------------------------------------------------------------------
    _ = (
        parsed
        | "SnapshotJson" >> JsonEncodeFn()
        | "WriteSnapshot" >> WriteToText(
            os.path.join(output_path, "events/snapshot"),
            file_name_suffix=".jsonl",
            shard_name_template="-SSSSS-of-NNNNN",
        )
    )

    # -------------------------------------------------------------------
    # Apply aggregations for each window duration
    # -------------------------------------------------------------------
    for w in window_durations:
        apply_windowed_aggregations(parsed, w, output_path)

    return pipeline


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    parser = argparse.ArgumentParser(description="Streaming Pipeline")
    parser.add_argument("--subscription", help="Pub/Sub subscription (e.g. projects/PROJECT/subscriptions/NAME)")
    parser.add_argument("--topic", help="Pub/Sub topic (e.g. projects/PROJECT/topics/NAME)")
    parser.add_argument(
        "--window_durations",
        type=int,
        nargs="+",
        default=[1, 5, 60],
        help="Window durations in minutes (default: 1 5 60)",
    )
    parser.add_argument("--output_path", default="./output", help="Base output path")
    parser.add_argument("--no_dedup", action="store_true", help="Disable deduplication")

    args, beam_args = parser.parse_known_args()

    pipeline = build_pipeline(
        subscription=args.subscription,
        topic=args.topic,
        window_durations=tuple(args.window_durations),
        output_path=args.output_path,
        enable_dedup=not args.no_dedup,
        beam_args=beam_args,
    )

    result = pipeline.run()
    result.wait_until_finish()
    logging.info("Pipeline finished. State: %s", result.state)


if __name__ == "__main__":
    main()
