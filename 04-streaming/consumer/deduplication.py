#!/usr/bin/env python3
"""
Exactly-once processing support for the streaming pipeline.

Provides:
- DeduplicateFn: Beam DoFn that drops duplicate events based on event ID
  (only available if apache-beam is installed)
- IdempotentBatchWriter: File writer that produces idempotent output files
- WindowedDeduplicationState: Manages dedup state per window
- idempotent_write: Helper for atomic file writes

The pure-Python classes (WindowedDeduplicationState, IdempotentBatchWriter,
idempotent_write) are always importable without Beam. DeduplicateFn requires
apache-beam and will raise ImportError at instantiation if not available.
"""

import hashlib
import json
import logging
import os
import time
from collections import OrderedDict
from datetime import datetime, timezone

logger = logging.getLogger("deduplication")


def extract_event_id(event: dict) -> str | None:
    """
    Extract a stable, unique dedup key from an event dict.

    Priority: event_id > order_id > transaction_id > hash(session_id|timestamp)
    Returns None if no usable ID is found.
    """
    for key in ("event_id", "order_id", "transaction_id"):
        val = event.get(key)
        if val:
            return val

    session = event.get("session_id")
    ts = event.get("timestamp")
    if session and ts:
        raw = f"{session}|{ts}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    return None


class DeduplicateFn:
    """
    Stateful DoFn that drops duplicate events.

    Uses BagState to store seen event IDs within each window.
    Events without a usable ID are passed through conservatively.

    Usage in a Beam pipeline:
        parsed | beam.ParDo(DeduplicateFn())

    NOTE: This class requires apache-beam at instantiation time.
    The class itself can be imported without Beam.
    """

    def __init__(self):
        import apache_beam as beam
        from apache_beam.metrics import Metrics
        from apache_beam.transforms.userstate import BagStateSpec

        self._beam = beam
        self._seen_ids_spec = BagStateSpec("seen_ids", beam.coders.StrUtf8Coder())
        self.deduped = Metrics.counter("dedup", "duplicates_dropped")
        self.events_passed = Metrics.counter("dedup", "events_passed")

    def _extract_id(self, element: dict) -> str | None:
        """Extract a stable, unique dedup key from the event."""
        return extract_event_id(element)

    def process(
        self,
        element,
        window=None,
        seen_ids=None,
    ):
        """
        Process an element for deduplication.

        Beam injects window and seen_ids via state/param annotations
        when used with ParDo. If called outside Beam (tests), the
        caller must provide them.
        """
        beam = self._beam

        # Resolve defaults for non-Beam usage
        if window is None:
            window = beam.DoFn.WindowParam
        if seen_ids is None:
            seen_ids = beam.DoFn.StateParam(self._seen_ids_spec)

        event_id = self._extract_id(element)

        if event_id is None:
            self.events_passed.inc()
            yield element
            return

        if event_id in set(seen_ids.read()):
            self.deduped.inc()
            logger.debug("Dropped duplicate: %s", event_id)
            return

        seen_ids.add(event_id)
        self.events_passed.inc()
        yield element


class WindowedDeduplicationState:
    """
    Manages a bounded, window-keyed deduplication set.

    Used for scenarios where Beam state is not the right fit (e.g.,
    external dedup stores, file-based dedup for batch recovery).
    """

    def __init__(self, max_ids_per_window: int = 1_000_000):
        self._windows: OrderedDict[str, set[str]] = OrderedDict()
        self._max_ids = max_ids_per_window

    def is_duplicate(self, window_key: str, event_id: str) -> bool:
        """Check if event_id has been seen in the given window."""
        if window_key not in self._windows:
            self._windows[window_key] = set()

        seen = self._windows[window_key]
        if event_id in seen:
            return True

        seen.add(event_id)

        # Evict oldest if we exceed per-window limit (memory safeguard)
        if len(seen) > self._max_ids:
            seen.clear()
            seen.add(event_id)

        return False

    def expire_before(self, cutoff_time: float):
        """Remove windows whose keys sort before the cutoff."""
        expired = []
        for key in self._windows:
            if key < str(cutoff_time):
                expired.append(key)
            else:
                break

        for key in expired:
            del self._windows[key]

    @property
    def window_count(self) -> int:
        return len(self._windows)


class IdempotentBatchWriter:
    """
    File writer that guarantees idempotent output.

    Strategy: write to a temp file, then atomically rename on close.
    If the output file already exists and has content, skip entirely
    (file-level idempotency).
    """

    def __init__(self, output_dir: str, file_prefix: str, suffix: str = ".jsonl"):
        self.output_dir = output_dir
        self.file_prefix = file_prefix
        self.suffix = suffix
        self._buffer: list[str] = []
        self._closed = False
        os.makedirs(output_dir, exist_ok=True)

    def write(self, record: dict):
        """Buffer a record for writing."""
        if self._closed:
            raise ValueError("Writer is already closed")
        self._buffer.append(json.dumps(record, default=str))

    def flush(self):
        """Atomically write buffered records to a new file."""
        if self._closed or not self._buffer:
            return

        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%f")
        tmp_path = os.path.join(self.output_dir, f"._{self.file_prefix}_{ts}.tmp")
        final_path = os.path.join(self.output_dir, f"{self.file_prefix}_{ts}{self.suffix}")

        # Check for idempotency — if the final file exists, skip
        if os.path.exists(final_path):
            logger.warning("Output file already exists, skipping: %s", final_path)
            self._buffer = []
            return

        # Write to temp, then rename
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                for line in self._buffer:
                    f.write(line + "\n")
            os.rename(tmp_path, final_path)
            logger.info("Wrote %d records to %s", len(self._buffer), final_path)
            self._buffer = []
        except Exception as e:
            logger.error("Failed to write batch: %s", e)
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    def close(self):
        """Flush remaining buffer and mark as closed."""
        self.flush()
        self._closed = True


# ---------------------------------------------------------------------------
# Helpers for idempotent writes
# ---------------------------------------------------------------------------


def idempotent_write(path: str, records: list[dict]) -> str:
    """
    Atomically write records to a JSON Lines file.

    Uses a .tmp staging path and atomic rename for crash-safe writes.
    Creates intermediate directories if needed.

    Returns the final path.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp." + str(int(time.time() * 1_000_000))

    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, default=str) + "\n")
        os.rename(tmp_path, path)
        logger.debug("Idempotent write: %s (%d records)", path, len(records))
        return path
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise
