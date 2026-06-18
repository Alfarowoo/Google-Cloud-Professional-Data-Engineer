"""Shared test fixtures and configuration."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Generator, Iterator

import polars as pl
import pytest
import yaml

# ---------------------------------------------------------------------------
# Fixtures: Sample data
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_orders_df() -> pl.DataFrame:
    """Sample orders DataFrame for testing."""
    return pl.DataFrame(
        {
            "order_id": [1001, 1002, 1003],
            "customer_id": [101, 102, 103],
            "product_id": [51, 52, 53],
            "quantity": [2, 1, 3],
            "unit_price": [29.99, 499.99, 15.50],
            "total_amount": [59.98, 499.99, 46.50],
            "order_date": [
                "2026-01-15T10:30:00",
                "2026-01-15T11:00:00",
                "2026-01-16T09:15:00",
            ],
            "status": ["delivered", "shipped", "pending"],
            "payment_method": ["credit_card", "paypal", "debit_card"],
            "channel": ["web", "web", "mobile"],
        }
    )


@pytest.fixture
def sample_customers_df() -> pl.DataFrame:
    """Sample customers DataFrame for testing."""
    return pl.DataFrame(
        {
            "customer_id": [101, 102, 103],
            "name": ["Alice Johnson", "Bob Smith", "Carol Martinez"],
            "email": [
                "alice@example.com",
                "bob@example.com",
                "carol@example.com",
            ],
            "signup_date": ["2025-06-15", "2025-07-20", "2025-08-10"],
            "tier": ["gold", "silver", "bronze"],
            "region_id": [3, 5, 1],
            "is_active": [True, True, True],
        }
    )


@pytest.fixture
def sample_products_df() -> pl.DataFrame:
    """Sample products DataFrame for testing."""
    return pl.DataFrame(
        {
            "product_id": [51, 52, 53],
            "name": ["Widget A", "Widget B", "Widget C"],
            "category": ["Electronics", "Clothing", "Home & Garden"],
            "subcategory": ["Accessories", "Men's", "Kitchen"],
            "unit_price": [29.99, 499.99, 15.50],
            "cost_price": [15.00, 250.00, 8.00],
            "supplier_id": [1, 2, 3],
        }
    )


@pytest.fixture
def sample_events_df() -> pl.DataFrame:
    """Sample events DataFrame for testing."""
    return pl.DataFrame(
        {
            "event_id": [1, 2, 3],
            "customer_id": [101, 102, 101],
            "event_type": ["page_view", "search", "add_to_cart"],
            "page_url": ["/", "/products", "/cart"],
            "timestamp": [
                "2026-01-15T10:00:00",
                "2026-01-15T10:05:00",
                "2026-01-15T10:10:00",
            ],
            "session_id": ["sess-001", "sess-002", "sess-001"],
            "device": ["desktop", "mobile", "desktop"],
        }
    )


@pytest.fixture
def csv_file(tmp_path: Path) -> str:
    """Create a temporary CSV file for testing."""
    csv_content = (
        "order_id,customer_id,product_id,quantity,unit_price,total_amount,order_date,status,payment_method,channel\n"
        "1001,101,51,2,29.99,59.98,2026-01-15T10:30:00,delivered,credit_card,web\n"
        "1002,102,52,1,499.99,499.99,2026-01-15T11:00:00,shipped,paypal,web\n"
        "1003,103,53,3,15.50,46.50,2026-01-16T09:15:00,pending,debit_card,mobile\n"
    )
    path = tmp_path / "test_orders.csv"
    path.write_text(csv_content, encoding="utf-8")
    return str(path)


@pytest.fixture
def jsonl_file(tmp_path: Path) -> str:
    """Create a temporary JSON Lines file for testing."""
    records = [
        {"customer_id": 101, "name": "Alice", "email": "alice@example.com", "signup_date": "2025-06-15", "tier": "gold", "region_id": 3, "is_active": True},
        {"customer_id": 102, "name": "Bob", "email": "bob@example.com", "signup_date": "2025-07-20", "tier": "silver", "region_id": 5, "is_active": True},
        {"customer_id": 103, "name": "Carol", "email": "carol@example.com", "signup_date": "2025-08-10", "tier": "bronze", "region_id": 1, "is_active": False},
    ]
    path = tmp_path / "test_customers.json"
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
    return str(path)


@pytest.fixture
def invalid_csv_file(tmp_path: Path) -> str:
    """CSV file with malformed rows."""
    content = (
        "order_id,customer_id,product_id,quantity,unit_price,total_amount,status\n"
        "1001,101,51,2,29.99,59.98,delivered\n"
        "1002,102,52,1,499.99,499.99,shipped\n"
        "broken,line,with,too,few,fields\n"
        "1003,103,53,3,15.50,46.50,pending\n"
    )
    path = tmp_path / "invalid_orders.csv"
    path.write_text(content, encoding="utf-8")
    return str(path)


@pytest.fixture
def schema_file(tmp_path: Path) -> str:
    """Minimal JSON Schema file for order validation."""
    schema = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "type": "object",
        "properties": {
            "order_id": {"type": "integer"},
            "customer_id": {"type": "integer"},
            "product_id": {"type": "integer"},
            "quantity": {"type": "integer", "minimum": 1},
            "unit_price": {"type": "number", "minimum": 0},
            "total_amount": {"type": "number", "minimum": 0},
            "order_date": {"type": "string"},
            "status": {"type": "string", "enum": ["pending", "shipped", "delivered", "cancelled"]},
            "payment_method": {"type": "string"},
            "channel": {"type": "string"},
        },
        "required": ["order_id", "customer_id", "product_id", "quantity", "unit_price", "total_amount", "order_date", "status"],
    }
    path = tmp_path / "test_schema.json"
    path.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    return str(path)


@pytest.fixture
def config_yaml(tmp_path: Path) -> str:
    """Minimal pipeline configuration for testing."""
    config = {
        "pipeline": {
            "name": "test-pipeline",
            "environment": "local",
            "correlation_id_prefix": "test",
        },
        "sources": {
            "csv": {
                "enabled": True,
                "path": str(tmp_path / "test_orders.csv"),
                "schema": str(tmp_path / "test_schema.json"),
            },
            "json": {
                "enabled": True,
                "path": str(tmp_path / "test_customers.json"),
            },
            "api": {
                "enabled": False,
            },
        },
        "validation": {
            "fail_fast": False,
            "null_threshold": 0.05,
        },
        "retry": {
            "max_attempts": 2,
            "base_delay": 0.1,
            "max_delay": 0.5,
        },
        "loading": {
            "format": "parquet",
            "output_dir": str(tmp_path / "output"),
            "compression": "snappy",
            "sqlite": {
                "db_path": str(tmp_path / "test_bq_mock.db"),
            },
        },
    }
    path = tmp_path / "test_config.yaml"
    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(config, f, default_flow_style=False)
    return str(path)
