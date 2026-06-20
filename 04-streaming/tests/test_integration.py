#!/usr/bin/env python3
"""
Integration tests for the streaming pipeline.

Tests the full data flow:
  Producer -> Pub/Sub emulator -> Beam Pipeline -> Output files

These tests require:
  1. Docker (for Pub/Sub emulator)
  2. Apache Beam with DirectRunner installed
  3. Go compiler (optional, falls back to Python producer)

Marked with @unittest.skipIf environment checks so they're skipped in CI
without the required dependencies.
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import pytest
import requests

# Add project paths
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "consumer"))
sys.path.insert(0, str(PROJECT_ROOT / "simulator"))

from config import SIMULATION_CONFIG as CFG

pytestmark = [pytest.mark.integration]

EMULATOR_HOST = "localhost:18086"  # Different port to avoid conflict with running instances
EMULATOR_URL = f"http://{EMULATOR_HOST}"
PROJECT_ID = "dev-project"
TOPIC_ID = "test-topic"
SUBSCRIPTION_ID = "test-sub"


def _check_docker() -> bool:
    """Check if Docker is available."""
    try:
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True, text=True, timeout=10,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _check_pubsub_emulator() -> bool:
    """Check if Pub/Sub emulator is running on the test port."""
    try:
        resp = requests.get(f"{EMULATOR_URL}/v1/projects/{PROJECT_ID}/topics", timeout=2)
        return resp.status_code < 500
    except requests.ConnectionError:
        return False


@unittest.skipIf(not _check_docker(), "Docker is not available")
class TestEmulatorIntegration(unittest.TestCase):
    """Test interaction with the Pub/Sub emulator."""

    @classmethod
    def setUpClass(cls):
        """Start the emulator if not already running."""
        if _check_pubsub_emulator():
            cls.emulator_proc = None
            return

        cls.emulator_proc = subprocess.Popen(
            [
                "docker", "run", "--rm",
                "-p", f"18086:18086",
                "google/cloud-sdk:emulators",
                "gcloud", "beta", "emulators", "pubsub", "start",
                f"--host-port=0.0.0.0:18086",
                f"--project={PROJECT_ID}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Wait for emulator
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                resp = requests.get(f"{EMULATOR_URL}/v1/projects/{PROJECT_ID}/topics", timeout=2)
                if resp.status_code < 500:
                    return
            except requests.ConnectionError:
                pass
            time.sleep(1)

        raise RuntimeError("Pub/Sub emulator did not start within 30s")

    @classmethod
    def tearDownClass(cls):
        """Stop the emulator."""
        if cls.emulator_proc:
            cls.emulator_proc.terminate()
            cls.emulator_proc.wait(timeout=10)

    def setUp(self):
        """Create the test topic and subscription."""
        self.base = f"{EMULATOR_URL}/v1/projects/{PROJECT_ID}"

        # Create topic
        requests.put(
            f"{self.base}/topics/{TOPIC_ID}",
            json={"name": f"projects/{PROJECT_ID}/topics/{TOPIC_ID}"},
            headers={"Content-Type": "application/json"},
        )

        # Create subscription
        requests.put(
            f"{self.base}/subscriptions/{SUBSCRIPTION_ID}",
            json={
                "name": f"projects/{PROJECT_ID}/subscriptions/{SUBSCRIPTION_ID}",
                "topic": f"projects/{PROJECT_ID}/topics/{TOPIC_ID}",
            },
            headers={"Content-Type": "application/json"},
        )

    def tearDown(self):
        """Clean up subscription and topic."""
        requests.delete(f"{self.base}/subscriptions/{SUBSCRIPTION_ID}")
        requests.delete(f"{self.base}/topics/{TOPIC_ID}")

    def test_publish_and_pull(self):
        """Publish a message and pull it back from the emulator."""
        import base64

        # Publish
        payload = base64.b64encode(json.dumps({"test": "data"}).encode()).decode()
        pub_resp = requests.post(
            f"{self.base}/topics/{TOPIC_ID}:publish",
            json={"messages": [{"data": payload}]},
            headers={"Content-Type": "application/json"},
        )
        self.assertIn(pub_resp.status_code, (200, 201), f"Publish failed: {pub_resp.text}")

        # Pull
        pull_resp = requests.post(
            f"{self.base}/subscriptions/{SUBSCRIPTION_ID}:pull",
            json={"maxMessages": 10},
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(pull_resp.status_code, 200)
        data = pull_resp.json()
        self.assertIn("receivedMessages", data)
        self.assertGreater(len(data["receivedMessages"]), 0)

        # Verify content
        msg = data["receivedMessages"][0]
        decoded = base64.b64decode(msg["message"]["data"]).decode()
        self.assertEqual(json.loads(decoded), {"test": "data"})

    def test_publish_multiple_messages(self):
        """Publish and retrieve multiple messages."""
        import base64

        messages = []
        for i in range(5):
            payload = base64.b64encode(json.dumps({"index": i}).encode()).decode()
            messages.append({"data": payload})

        pub_resp = requests.post(
            f"{self.base}/topics/{TOPIC_ID}:publish",
            json={"messages": messages},
            headers={"Content-Type": "application/json"},
        )
        self.assertIn(pub_resp.status_code, (200, 201))

        # Pull all
        pull_resp = requests.post(
            f"{self.base}/subscriptions/{SUBSCRIPTION_ID}:pull",
            json={"maxMessages": 10},
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(pull_resp.status_code, 200)
        data = pull_resp.json()
        self.assertEqual(len(data.get("receivedMessages", [])), 5)


@unittest.skipIf(not _check_pubsub_emulator() or not _check_docker(),
                 "Pub/Sub emulator or Docker not available")
class TestPythonProducerIntegration(unittest.TestCase):
    """Test Python event producer publishing to the emulator."""

    @classmethod
    def setUpClass(cls):
        """Ensure emulator and topology exist."""
        base = f"{EMULATOR_URL}/v1/projects/{PROJECT_ID}"
        requests.put(f"{base}/topics/{TOPIC_ID}",
                     json={"name": f"projects/{PROJECT_ID}/topics/{TOPIC_ID}"},
                     headers={"Content-Type": "application/json"})
        requests.put(f"{base}/subscriptions/{SUBSCRIPTION_ID}",
                     json={"name": f"projects/{PROJECT_ID}/subscriptions/{SUBSCRIPTION_ID}",
                           "topic": f"projects/{PROJECT_ID}/topics/{TOPIC_ID}"},
                     headers={"Content-Type": "application/json"})

    def test_python_producer_sends_events(self):
        """Python producer should successfully publish events to emulator."""
        producer_script = PROJECT_ROOT / "producer" / "event_producer.py"

        env = os.environ.copy()
        env["PUBSUB_EMULATOR_HOST"] = EMULATOR_HOST

        proc = subprocess.Popen(
            [
                sys.executable, str(producer_script),
                "--mode", "pubsub",
                "--endpoint", EMULATOR_URL,
                "--project", PROJECT_ID,
                "--topic", TOPIC_ID,
                "--purchases", "2",
                "--clicks", "5",
                "--web-events", "0",
                "--transactions", "0",
                "--duration", "5",
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        try:
            stdout, stderr = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()

        self.assertEqual(proc.returncode, 0, f"Producer failed: {stderr}")

        # Check that messages were published by pulling from subscription
        import base64
        base = f"{EMULATOR_URL}/v1/projects/{PROJECT_ID}"
        pull_resp = requests.post(
            f"{base}/subscriptions/{SUBSCRIPTION_ID}:pull",
            json={"maxMessages": 20},
            headers={"Content-Type": "application/json"},
            timeout=5,
        )
        self.assertEqual(pull_resp.status_code, 200)
        data = pull_resp.json()
        received = data.get("receivedMessages", [])
        self.assertGreater(len(received), 0,
                           "Expected at least 1 message from producer")

        # Validate event format
        for msg in received:
            decoded = base64.b64decode(msg["message"]["data"]).decode()
            event = json.loads(decoded)
            self.assertIn("type", event)
            self.assertIn("data", event)
            self.assertIn(event["type"], ["purchase", "click"])


@unittest.skip("Full end-to-end requires Beam DirectRunner (manual test)")
class TestEndToEndFlow(unittest.TestCase):
    """
    End-to-end test: Producer -> Emulator -> Beam Pipeline -> Output files.

    SKIPPED by default because it requires:
    - Docker
    - Apache Beam with DirectRunner
    - ~30 seconds runtime

    Run manually with:
        PYTHONPATH=consumer:simulator python -m unittest tests.test_integration.TestEndToEndFlow
    """

    def test_full_pipeline(self):
        """Run the full pipeline and verify output files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Ensure emulator topology
            base = f"{EMULATOR_URL}/v1/projects/{PROJECT_ID}"
            requests.put(f"{base}/topics/{TOPIC_ID}",
                         json={"name": f"projects/{PROJECT_ID}/topics/{TOPIC_ID}"},
                         headers={"Content-Type": "application/json"})
            requests.put(f"{base}/subscriptions/{SUBSCRIPTION_ID}",
                         json={"name": f"projects/{PROJECT_ID}/subscriptions/{SUBSCRIPTION_ID}",
                               "topic": f"projects/{PROJECT_ID}/topics/{TOPIC_ID}"},
                         headers={"Content-Type": "application/json"})

            # 2. Start producer in background
            env = os.environ.copy()
            env["PUBSUB_EMULATOR_HOST"] = EMULATOR_HOST

            producer_proc = subprocess.Popen(
                [
                    sys.executable,
                    str(PROJECT_ROOT / "producer" / "event_producer.py"),
                    "--mode", "pubsub",
                    "--endpoint", EMULATOR_URL,
                    "--project", PROJECT_ID,
                    "--topic", TOPIC_ID,
                    "--purchases", "1",
                    "--clicks", "3",
                    "--web-events", "0",
                    "--transactions", "0",
                    "--duration", "10",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            # 3. Start pipeline
            pipeline_proc = subprocess.Popen(
                [
                    sys.executable,
                    str(PROJECT_ROOT / "consumer" / "streaming_pipeline.py"),
                    "--subscription", f"projects/{PROJECT_ID}/subscriptions/{SUBSCRIPTION_ID}",
                    "--output_path", tmpdir,
                    "--window_durations", "1",
                    "--no_dedup",
                ],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

            # 4. Wait for pipeline to finish
            try:
                stdout, stderr = pipeline_proc.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                pipeline_proc.kill()
                stdout, stderr = pipeline_proc.communicate()

            producer_proc.wait(timeout=5)

            # 5. Check output files
            output_files = list(Path(tmpdir).rglob("*"))
            parquet_files = [f for f in output_files if f.suffix == ".parquet"]
            metric_files = [f for f in output_files if f.suffix == ".jsonl"]

            self.assertGreater(len(parquet_files), 0,
                               msg=f"No Parquet files in {tmpdir}: {output_files}")
            self.assertGreater(len(metric_files), 0,
                               msg=f"No metric files in {tmpdir}: {output_files}")

            # Check some metric content
            for mf in metric_files:
                if "event_counts" in str(mf):
                    with open(mf) as f:
                        line = f.readline().strip()
                        if line:
                            record = json.loads(line)
                            self.assertIn("metric", record)
                            self.assertIn("count", record)


if __name__ == "__main__":
    unittest.main()
