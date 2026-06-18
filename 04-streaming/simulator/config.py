#!/usr/bin/env python3
"""
Central configuration for the streaming simulation.

Controls event rates, Pub/Sub topology, windowing, and simulation duration.
Edit this file to adjust the simulation parameters without touching pipeline code.
"""

SIMULATION_CONFIG = {
    # --- Event rates (events per second) ---
    "purchases_per_second": 5,
    "clicks_per_second": 50,
    "web_events_per_second": 100,
    "transactions_per_second": 10,

    # --- Simulation duration ---
    # Set to 0 to run indefinitely (stop with Ctrl+C)
    "simulation_duration_seconds": 300,

    # --- Pub/Sub topology ---
    "pubsub_project": "dev-project",
    "pubsub_topic": "projects/dev-project/topics/transactions",
    "pubsub_subscription": "projects/dev-project/subscriptions/transactions-sub",
    "pubsub_emulator_host": "localhost:8085",

    # --- Windowing ---
    # Window durations in minutes for the Beam pipeline aggregations
    "window_durations_minutes": [1, 5, 60],

    # --- Output ---
    "output_path": "./output",

    # --- Docker images ---
    "pubsub_emulator_image": "google/cloud-sdk:emulators",
    "producer_image": "streaming-producer:latest",

    # --- Resource limits ---
    "pubsub_emulator_port": 8085,
    "pipeline_worker_memory_mb": 1024,
}

# Derived values
SIMULATION_CONFIG["pubsub_subscription_short"] = (
    SIMULATION_CONFIG["pubsub_subscription"].split("/")[-1]
)
SIMULATION_CONFIG["pubsub_topic_short"] = (
    SIMULATION_CONFIG["pubsub_topic"].split("/")[-1]
)
