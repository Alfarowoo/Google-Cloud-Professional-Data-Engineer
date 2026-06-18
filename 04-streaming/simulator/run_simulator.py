#!/usr/bin/env python3
"""
Orchestration script for the streaming pipeline simulation.

Launches and manages:
  1. Pub/Sub emulator (Docker container)
  2. Go event producer
  3. Apache Beam consumer pipeline (DirectRunner)

Handles graceful shutdown, collects metrics, and cleans up resources.

Usage:
    # Full simulation with default settings
    python run_simulator.py

    # Custom duration and output
    python run_simulator.py --duration 600 --output ../dashboards/data

    # Pub/Sub emulator only (for manual testing)
    python run_simulator.py --emulator-only

    # Producer and consumer only (assumes emulator already running)
    python run_simulator.py --no-emulator
"""

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

# Add parent to path for config import
sys.path.insert(0, str(Path(__file__).parent))

from config import SIMULATION_CONFIG as CFG

logger = logging.getLogger("simulator")

# ---------------------------------------------------------------------------
# Pub/Sub Emulator Manager
# ---------------------------------------------------------------------------


class PubSubEmulator:
    """Manages a Pub/Sub emulator Docker container."""

    CONTAINER_NAME = "pubsub-emulator"

    def __init__(self, host: str = "localhost", port: int = 8085, project_id: str = "dev-project"):
        self.host = host
        self.port = port
        self.project_id = project_id
        self.process: subprocess.Popen | None = None

    def start(self) -> bool:
        """Start the Pub/Sub emulator via Docker."""
        if self._is_running():
            logger.info("Pub/Sub emulator is already running")
            return True

        logger.info("Starting Pub/Sub emulator (port %d, project %s)...", self.port, self.project_id)

        try:
            self.process = subprocess.Popen(
                [
                    "docker", "run", "--rm",
                    "--name", self.CONTAINER_NAME,
                    "-p", f"{self.port}:{self.port}",
                    CFG["pubsub_emulator_image"],
                    "gcloud", "beta", "emulators", "pubsub", "start",
                    f"--host-port=0.0.0.0:{self.port}",
                    f"--project={self.project_id}",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )

            # Wait for emulator to be ready
            return self._wait_ready(timeout=30)
        except FileNotFoundError:
            logger.error("Docker not found. Please install Docker Desktop.")
            return False
        except Exception as e:
            logger.error("Failed to start emulator: %s", e)
            return False

    def stop(self):
        """Stop the emulator container."""
        logger.info("Stopping Pub/Sub emulator...")
        subprocess.run(
            ["docker", "stop", self.CONTAINER_NAME],
            capture_output=True,
            timeout=10,
        )

    def setup_topology(self):
        """
        Create the topic and subscription using the emulator's REST API.
        Idempotent — safe to call if they already exist.
        """
        base = f"http://{self.host}:{self.port}/v1/projects/{self.project_id}"

        # Create topic
        topic_resp = requests.put(
            f"{base}/topics/{CFG['pubsub_topic_short']}",
            json={"name": f"projects/{self.project_id}/topics/{CFG['pubsub_topic_short']}"},
            headers={"Content-Type": "application/json"},
        )
        if topic_resp.status_code in (200, 409):
            logger.info("Topic '%s' ready (status %d)", CFG["pubsub_topic_short"], topic_resp.status_code)
        else:
            logger.warning("Topic creation returned %d: %s", topic_resp.status_code, topic_resp.text)

        # Create subscription (pull-based for Beam)
        sub_resp = requests.put(
            f"{base}/subscriptions/{CFG['pubsub_subscription_short']}",
            json={
                "name": f"projects/{self.project_id}/subscriptions/{CFG['pubsub_subscription_short']}",
                "topic": f"projects/{self.project_id}/topics/{CFG['pubsub_topic_short']}",
            },
            headers={"Content-Type": "application/json"},
        )
        if sub_resp.status_code in (200, 409):
            logger.info("Subscription '%s' ready (status %d)", CFG["pubsub_subscription_short"], sub_resp.status_code)
        else:
            logger.warning("Subscription creation returned %d: %s", sub_resp.status_code, sub_resp.text)

    def _is_running(self) -> bool:
        """Check if the emulator container is already running."""
        result = subprocess.run(
            ["docker", "ps", "--filter", f"name={self.CONTAINER_NAME}", "--format", "{{.Names}}"],
            capture_output=True, text=True, timeout=5,
        )
        return self.CONTAINER_NAME in result.stdout.strip()

    def _wait_ready(self, timeout: int = 30) -> bool:
        """Wait for the emulator's health endpoint to respond."""
        url = f"http://{self.host}:{self.port}/v1/projects/{self.project_id}/topics"
        deadline = time.time() + timeout

        while time.time() < deadline:
            try:
                resp = requests.get(url, timeout=2)
                if resp.status_code < 500:
                    logger.info("Pub/Sub emulator is ready")
                    return True
            except requests.ConnectionError:
                pass
            time.sleep(1)

        logger.error("Pub/Sub emulator did not become ready within %ds", timeout)
        return False


# ---------------------------------------------------------------------------
# Producer Process Manager
# ---------------------------------------------------------------------------


class ProducerProcess:
    """Manages the Go event producer process."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.process: subprocess.Popen | None = None
        self.ready = False

    def start(self) -> bool:
        """Start the Go producer binary."""
        env = os.environ.copy()
        env.update({
            "PUBSUB_ENDPOINT": f"http://{CFG['pubsub_emulator_host']}",
            "PROJECT_ID": CFG["pubsub_project"],
            "TOPIC_ID": CFG["pubsub_topic_short"],
            "PURCHASES_PER_SEC": str(self.cfg.get("purchases_per_second", CFG["purchases_per_second"])),
            "CLICKS_PER_SEC": str(self.cfg.get("clicks_per_second", CFG["clicks_per_second"])),
            "WEB_EVENTS_PER_SEC": str(self.cfg.get("web_events_per_second", CFG["web_events_per_second"])),
            "TRANSACTIONS_PER_SEC": str(self.cfg.get("transactions_per_second", CFG["transactions_per_second"])),
        })

        # Determine producer binary location
        # Look in order: go build output, pre-built binary, python fallback
        producer_dir = Path(__file__).parent.parent / "producer"
        binary = producer_dir / "producer"

        if binary.exists():
            cmd = [str(binary)]
            logger.info("Starting Go producer binary: %s", binary)
        else:
            # Fall back to Python producer
            cmd = [
                sys.executable,
                str(producer_dir / "event_producer.py"),
                "--mode", "pubsub",
                "--purchases", str(self.cfg.get("purchases_per_second", CFG["purchases_per_second"])),
                "--clicks", str(self.cfg.get("clicks_per_second", CFG["clicks_per_second"])),
                "--web-events", str(self.cfg.get("web_events_per_second", CFG["web_events_per_second"])),
                "--transactions", str(self.cfg.get("transactions_per_second", CFG["transactions_per_second"])),
            ]
            env["PUBSUB_EMULATOR_HOST"] = CFG["pubsub_emulator_host"]
            logger.info("Go binary not found; using Python producer fallback")

        logger.info("Starting producer: %s", " ".join(cmd))
        self.process = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.ready = True
        return True

    def stop(self):
        """Gracefully stop the producer."""
        if self.process and self.process.poll() is None:
            logger.info("Stopping producer (PID %d)...", self.process.pid)
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
                logger.info("Producer stopped")
            except subprocess.TimeoutExpired:
                logger.warning("Producer did not stop in time, killing...")
                self.process.kill()
                self.process.wait()

    def get_stdout_lines(self) -> list[str]:
        """Read buffered stdout lines."""
        if self.process and self.process.stdout:
            return self.process.stdout.readlines()
        return []


# ---------------------------------------------------------------------------
# Beam Pipeline Process Manager
# ---------------------------------------------------------------------------


class PipelineProcess:
    """Manages the Beam consumer pipeline."""

    def __init__(self, config: dict):
        self.config = config
        self.process: subprocess.Popen | None = None

    def start(self) -> bool:
        """Start the Beam pipeline with DirectRunner."""
        pipeline_script = Path(__file__).parent.parent / "consumer" / "streaming_pipeline.py"

        if not pipeline_script.exists():
            logger.error("Pipeline script not found: %s", pipeline_script)
            return False

        env = os.environ.copy()
        env["PUBSUB_EMULATOR_HOST"] = CFG["pubsub_emulator_host"]

        cmd = [
            sys.executable,
            str(pipeline_script),
            "--subscription", CFG["pubsub_subscription"],
            "--output_path", self.config.get("output_path", CFG["output_path"]),
            "--window_durations",
        ] + [str(w) for w in self.config.get("window_durations_minutes", CFG["window_durations_minutes"])]

        logger.info("Starting pipeline: %s", " ".join(cmd))
        self.process = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        return True

    def stop(self):
        """Gracefully stop the pipeline."""
        if self.process and self.process.poll() is None:
            logger.info("Stopping pipeline (PID %d)...", self.process.pid)
            self.process.terminate()
            try:
                self.process.wait(timeout=30)
                logger.info("Pipeline stopped")
            except subprocess.TimeoutExpired:
                logger.warning("Pipeline did not stop in time, killing...")
                self.process.kill()
                self.process.wait()


# ---------------------------------------------------------------------------
# Metrics Collector
# ---------------------------------------------------------------------------


def collect_metrics(output_dir: str) -> dict:
    """Collect metrics from the output directory."""
    metrics = {
        "simulation_id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S"),
        "config": dict(CFG),
        "files": [],
        "event_counts": {},
        "revenue": {},
        "anomalies": [],
    }

    output_path = Path(output_dir)
    if not output_path.exists():
        logger.warning("Output directory does not exist: %s", output_dir)
        return metrics

    # Walk output directory for metric files
    for f in sorted(output_path.rglob("*")):
        if f.is_file() and f.suffix in (".jsonl", ".json", ".parquet"):
            rel_path = str(f.relative_to(output_path))
            metrics["files"].append({
                "path": rel_path,
                "size_bytes": f.stat().st_size,
            })

            # Parse jsonl metric files for event counts
            if "event_counts" in rel_path and f.suffix == ".jsonl":
                try:
                    with open(f) as fh:
                        for line in fh:
                            record = json.loads(line.strip())
                            et = record.get("event_type", "?")
                            cnt = record.get("count", 0)
                            metrics["event_counts"][et] = metrics["event_counts"].get(et, 0) + cnt
                except Exception as e:
                    logger.warning("Could not parse %s: %s", rel_path, e)

            # Parse anomaly files
            if "anomalies" in rel_path and f.suffix == ".jsonl":
                try:
                    with open(f) as fh:
                        for line in fh:
                            metrics["anomalies"].append(json.loads(line.strip()))
                except Exception as e:
                    logger.warning("Could not parse %s: %s", rel_path, e)

    return metrics


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------


class SimulationOrchestrator:
    """Orchestrates the full streaming simulation."""

    def __init__(self, config: dict):
        self.config = config
        self.emulator = PubSubEmulator(
            host="localhost",
            port=config.get("pubsub_emulator_port", 8085),
            project_id=config.get("pubsub_project", "dev-project"),
        )
        self.producer = ProducerProcess(config)
        self.pipeline = PipelineProcess(config)
        self.start_time: float | None = None
        self._stop_requested = False

    def run(self, duration: int = 0, emulator_only: bool = False, no_emulator: bool = False):
        """Run the full simulation."""
        # Signal handling
        def handle_signal(signum, frame):
            logger.info("Received signal %s, initiating graceful shutdown...", signum)
            self._stop_requested = True

        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

        logger.info("=" * 60)
        logger.info("STREAMING PIPELINE SIMULATION")
        logger.info("=" * 60)

        # 1. Start emulator
        if no_emulator:
            logger.info("Skipping emulator startup (--no-emulator)")
        else:
            if not self.emulator.start():
                logger.error("Failed to start Pub/Sub emulator. Aborting.")
                return False
            self.emulator.setup_topology()

        if emulator_only:
            logger.info("Emulator-only mode. Waiting for Ctrl+C...")
            try:
                while not self._stop_requested:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
            self.emulator.stop()
            return True

        # 2. Start pipeline
        if not self.pipeline.start():
            logger.error("Failed to start pipeline. Aborting.")
            if not no_emulator:
                self.emulator.stop()
            return False

        # Small delay to let pipeline subscribe
        time.sleep(3)

        # 3. Start producer
        if not self.producer.start():
            logger.error("Failed to start producer. Aborting.")
            self.pipeline.stop()
            if not no_emulator:
                self.emulator.stop()
            return False

        self.start_time = time.time()
        logger.info("Simulation running — will stop after %d seconds (or Ctrl+C)", duration or "forever")

        # 4. Run until duration expires or interrupt
        try:
            if duration > 0:
                time.sleep(duration)
            else:
                while not self._stop_requested:
                    time.sleep(1)
        except KeyboardInterrupt:
            pass

        # 5. Graceful shutdown
        logger.info("Shutting down...")

        self.producer.stop()
        self.pipeline.stop()
        if not no_emulator:
            self.emulator.stop()

        # 6. Collect metrics
        elapsed = time.time() - self.start_time if self.start_time else 0
        output_dir = self.config.get("output_path", CFG["output_path"])
        metrics = collect_metrics(output_dir)

        self._report(elapsed, metrics)
        return True

    def _report(self, elapsed: float, metrics: dict):
        """Print a summary report."""
        logger.info("=" * 60)
        logger.info("SIMULATION COMPLETE")
        logger.info("=" * 60)
        logger.info("Duration: %.1f seconds", elapsed)
        logger.info("Output directory: %s", self.config.get("output_path", CFG["output_path"]))
        logger.info("Files generated: %d", len(metrics.get("files", [])))

        if metrics.get("event_counts"):
            logger.info("\nEvent counts by type:")
            for et, cnt in sorted(metrics["event_counts"].items()):
                logger.info("  %-15s %8d", et, cnt)

        if metrics.get("anomalies"):
            logger.info("\nAnomalies detected: %d", len(metrics["anomalies"]))
            for a in metrics["anomalies"][-5:]:  # Last 5
                logger.info("  %s: %s count=%.0f (threshold=%.2f)",
                            a.get("event_type", "?"), a.get("window_start", "?"),
                            a.get("current_count", 0), a.get("threshold", 0))

        # Save summary
        summary_path = Path(self.config.get("output_path", CFG["output_path"])) / "simulation_summary.json"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        with open(summary_path, "w") as f:
            json.dump({
                "duration_seconds": round(elapsed, 1),
                "finish_time": datetime.now(timezone.utc).isoformat(),
                "config": {k: v for k, v in CFG.items() if not k.startswith("_")},
                "metrics": metrics,
            }, f, indent=2, default=str)
        logger.info("Summary saved to %s", summary_path)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description="Streaming Pipeline Simulator")
    parser.add_argument(
        "--duration", type=int, default=CFG["simulation_duration_seconds"],
        help=f"Simulation duration in seconds (default: {CFG['simulation_duration_seconds']})",
    )
    parser.add_argument("--output", default=CFG["output_path"], help="Output directory")
    parser.add_argument("--emulator-only", action="store_true", help="Start only the Pub/Sub emulator")
    parser.add_argument("--no-emulator", action="store_true", help="Skip emulator startup")
    parser.add_argument("--log-level", default="INFO", help="Logging level")

    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    )

    config = dict(CFG)
    if args.output:
        config["output_path"] = args.output

    orchestrator = SimulationOrchestrator(config)
    success = orchestrator.run(
        duration=args.duration,
        emulator_only=args.emulator_only,
        no_emulator=args.no_emulator,
    )

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
