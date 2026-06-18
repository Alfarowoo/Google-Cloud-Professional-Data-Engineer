"""
Script 1: ingest_raw.py -- Bronze Layer Ingestion

Simulates ingestion of e-commerce data into the Raw (Bronze) layer of the data lake.
Generates synthetic datasets (orders, customers, products, events) and writes them
as partitioned Parquet files with data quality metrics collection.

Usage:
    python scripts/ingest_raw.py                          # defaults
    python scripts/ingest_raw.py --orders 5000 --events 20000
    python scripts/ingest_raw.py --output-dir ../raw --days 60

Requirements:
    pip install polars rich numpy
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
import uuid
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import polars as pl
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("ingest_raw")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SEED = 42

DEFAULT_NUM_ORDERS = 1000
DEFAULT_NUM_CUSTOMERS = 200
DEFAULT_NUM_PRODUCTS = 50
DEFAULT_NUM_EVENTS = 5000
DEFAULT_NUM_DAYS = 30

# Percentage of rows to inject as duplicates
DUPLICATE_INJECTION_PCT = 0.02
# Percentage of nullable fields to leave null
NULL_INJECTION_PCT = 0.03

# Console for rich output
console = Console()

# ---------------------------------------------------------------------------
# Data definitions
# ---------------------------------------------------------------------------

PRODUCT_CATALOG: List[Dict[str, Any]] = [
    # Electronics
    {"name": "UltraBook Pro 15", "category": "Electronics", "subcategory": "Laptops", "unit_price": 1299.99, "cost_price": 870.00, "supplier_id": 1},
    {"name": "SmartPhone X", "category": "Electronics", "subcategory": "Smartphones", "unit_price": 899.99, "cost_price": 620.00, "supplier_id": 1},
    {"name": "TabView 12", "category": "Electronics", "subcategory": "Tablets", "unit_price": 499.99, "cost_price": 340.00, "supplier_id": 2},
    {"name": "AirPods Pro", "category": "Electronics", "subcategory": "Audio", "unit_price": 249.99, "cost_price": 160.00, "supplier_id": 1},
    {"name": "SmartWatch 8", "category": "Electronics", "subcategory": "Wearables", "unit_price": 349.99, "cost_price": 230.00, "supplier_id": 2},
    {"name": "MechKey 87", "category": "Electronics", "subcategory": "Keyboards", "unit_price": 129.99, "cost_price": 82.00, "supplier_id": 3},
    {"name": "ErgoMouse Wireless", "category": "Electronics", "subcategory": "Mice", "unit_price": 59.99, "cost_price": 38.00, "supplier_id": 3},
    {"name": "CrystalView 27\"", "category": "Electronics", "subcategory": "Monitors", "unit_price": 449.99, "cost_price": 310.00, "supplier_id": 2},
    {"name": "HD Webcam 4K", "category": "Electronics", "subcategory": "Cameras", "unit_price": 89.99, "cost_price": 58.00, "supplier_id": 3},
    {"name": "SoundBlast Speaker", "category": "Electronics", "subcategory": "Audio", "unit_price": 179.99, "cost_price": 115.00, "supplier_id": 1},
    # Clothing
    {"name": "Classic Cotton Tee", "category": "Clothing", "subcategory": "T-Shirts", "unit_price": 24.99, "cost_price": 12.00, "supplier_id": 4},
    {"name": "Slim Fit Jeans", "category": "Clothing", "subcategory": "Jeans", "unit_price": 59.99, "cost_price": 32.00, "supplier_id": 4},
    {"name": "Wool Blend Jacket", "category": "Clothing", "subcategory": "Jackets", "unit_price": 129.99, "cost_price": 75.00, "supplier_id": 5},
    {"name": "Summer Floral Dress", "category": "Clothing", "subcategory": "Dresses", "unit_price": 49.99, "cost_price": 28.00, "supplier_id": 4},
    {"name": "Running Sneakers", "category": "Clothing", "subcategory": "Shoes", "unit_price": 89.99, "cost_price": 52.00, "supplier_id": 5},
    {"name": "Casual Sandals", "category": "Clothing", "subcategory": "Shoes", "unit_price": 34.99, "cost_price": 19.00, "supplier_id": 5},
    {"name": "Wool Beanie Hat", "category": "Clothing", "subcategory": "Accessories", "unit_price": 14.99, "cost_price": 7.00, "supplier_id": 6},
    {"name": "Silk Scarf", "category": "Clothing", "subcategory": "Accessories", "unit_price": 29.99, "cost_price": 16.00, "supplier_id": 6},
    {"name": "Leather Gloves", "category": "Clothing", "subcategory": "Accessories", "unit_price": 39.99, "cost_price": 22.00, "supplier_id": 6},
    {"name": "Sport Socks (5 Pack)", "category": "Clothing", "subcategory": "Socks", "unit_price": 12.99, "cost_price": 6.00, "supplier_id": 4},
    # Home & Garden
    {"name": "LED Desk Lamp", "category": "Home & Garden", "subcategory": "Lighting", "unit_price": 44.99, "cost_price": 28.00, "supplier_id": 7},
    {"name": "Decorative Cushion", "category": "Home & Garden", "subcategory": "Decor", "unit_price": 19.99, "cost_price": 11.00, "supplier_id": 7},
    {"name": "Wool Area Rug", "category": "Home & Garden", "subcategory": "Flooring", "unit_price": 149.99, "cost_price": 92.00, "supplier_id": 8},
    {"name": "Linen Curtains (Pair)", "category": "Home & Garden", "subcategory": "Window", "unit_price": 39.99, "cost_price": 24.00, "supplier_id": 7},
    {"name": "Ceramic Flower Vase", "category": "Home & Garden", "subcategory": "Decor", "unit_price": 24.99, "cost_price": 14.00, "supplier_id": 8},
    {"name": "Indoor Plant Pot Set", "category": "Home & Garden", "subcategory": "Gardening", "unit_price": 34.99, "cost_price": 20.00, "supplier_id": 8},
    {"name": "Scented Candle Trio", "category": "Home & Garden", "subcategory": "Decor", "unit_price": 18.99, "cost_price": 10.00, "supplier_id": 7},
    {"name": "Photo Frame Collage", "category": "Home & Garden", "subcategory": "Decor", "unit_price": 14.99, "cost_price": 8.00, "supplier_id": 8},
    {"name": "Wall Clock Modern", "category": "Home & Garden", "subcategory": "Decor", "unit_price": 29.99, "cost_price": 18.00, "supplier_id": 7},
    {"name": "Bathroom Mirror LED", "category": "Home & Garden", "subcategory": "Bathroom", "unit_price": 79.99, "cost_price": 50.00, "supplier_id": 8},
    # Books
    {"name": "The Silent Algorithm", "category": "Books", "subcategory": "Fiction", "unit_price": 16.99, "cost_price": 9.50, "supplier_id": 9},
    {"name": "Data Patterns in Nature", "category": "Books", "subcategory": "Non-Fiction", "unit_price": 24.99, "cost_price": 14.50, "supplier_id": 9},
    {"name": "Quantum Computing 101", "category": "Books", "subcategory": "Science", "unit_price": 34.99, "cost_price": 21.00, "supplier_id": 10},
    {"name": "The World: A Timeline", "category": "Books", "subcategory": "History", "unit_price": 22.99, "cost_price": 13.50, "supplier_id": 9},
    {"name": "Unbreakable: A Life", "category": "Books", "subcategory": "Biography", "unit_price": 18.99, "cost_price": 10.50, "supplier_id": 10},
    {"name": "Dragon's Reach", "category": "Books", "subcategory": "Fantasy", "unit_price": 15.99, "cost_price": 8.50, "supplier_id": 9},
    {"name": "The Riverside Murder", "category": "Books", "subcategory": "Mystery", "unit_price": 13.99, "cost_price": 7.50, "supplier_id": 10},
    {"name": "Hearts in Paris", "category": "Books", "subcategory": "Romance", "unit_price": 12.99, "cost_price": 7.00, "supplier_id": 9},
    {"name": "Edge of Tomorrow", "category": "Books", "subcategory": "Thriller", "unit_price": 14.99, "cost_price": 8.00, "supplier_id": 10},
    {"name": "The Last Verse", "category": "Books", "subcategory": "Poetry", "unit_price": 11.99, "cost_price": 6.50, "supplier_id": 9},
    # Sports
    {"name": "Premium Yoga Mat", "category": "Sports", "subcategory": "Yoga", "unit_price": 39.99, "cost_price": 24.00, "supplier_id": 11},
    {"name": "Adjustable Dumbbell Set", "category": "Sports", "subcategory": "Strength", "unit_price": 149.99, "cost_price": 95.00, "supplier_id": 11},
    {"name": "Speed Jump Rope", "category": "Sports", "subcategory": "Cardio", "unit_price": 9.99, "cost_price": 5.50, "supplier_id": 12},
    {"name": "Insulated Water Bottle", "category": "Sports", "subcategory": "Accessories", "unit_price": 19.99, "cost_price": 11.00, "supplier_id": 12},
    {"name": "Resistance Band Set", "category": "Sports", "subcategory": "Strength", "unit_price": 24.99, "cost_price": 14.00, "supplier_id": 11},
    {"name": "Training Gloves", "category": "Sports", "subcategory": "Accessories", "unit_price": 14.99, "cost_price": 8.00, "supplier_id": 12},
    {"name": "Running Shorts", "category": "Sports", "subcategory": "Apparel", "unit_price": 22.99, "cost_price": 13.00, "supplier_id": 11},
    {"name": "Baseball Cap", "category": "Sports", "subcategory": "Accessories", "unit_price": 12.99, "cost_price": 7.00, "supplier_id": 12},
    {"name": "Gym Towel (Large)", "category": "Sports", "subcategory": "Accessories", "unit_price": 8.99, "cost_price": 5.00, "supplier_id": 11},
    {"name": "Fitness Tracker Band", "category": "Sports", "subcategory": "Tech", "unit_price": 79.99, "cost_price": 50.00, "supplier_id": 12},
]

FIRST_NAMES = [
    "Emma", "Liam", "Olivia", "Noah", "Ava", "Ethan", "Sophia", "Mason",
    "Isabella", "James", "Mia", "Benjamin", "Charlotte", "Lucas", "Amelia",
    "Henry", "Harper", "Alexander", "Evelyn", "Daniel", "Abigail", "Matthew",
    "Emily", "Jackson", "Elizabeth", "Logan", "Sofia", "David", "Avery",
    "Joseph", "Ella", "Samuel", "Scarlett", "Sebastian", "Grace", "Andrew",
    "Chloe", "Jack", "Victoria", "Owen", "Riley", "Dylan", "Aria", "Luke",
    "Lily", "Ryan", "Zoey", "Nathan", "Nora", "Carter",
]

LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez",
    "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin",
    "Lee", "Perez", "Thompson", "White", "Harris", "Sanchez", "Clark",
    "Ramirez", "Lewis", "Robinson", "Walker", "Young", "Allen", "King",
    "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores", "Green",
    "Adams", "Nelson", "Baker", "Hall", "Rivera", "Campbell", "Mitchell",
    "Carter", "Roberts",
]

TIERS = ["bronze", "silver", "gold", "platinum"]
TIER_WEIGHTS = [0.50, 0.30, 0.15, 0.05]

STATUSES = ["delivered", "shipped", "pending", "cancelled"]
STATUS_WEIGHTS = [0.60, 0.20, 0.15, 0.05]

PAYMENT_METHODS = ["credit_card", "debit_card", "paypal", "wire_transfer"]
PAYMENT_WEIGHTS = [0.40, 0.30, 0.20, 0.10]

CHANNELS = ["web", "mobile", "in_store"]
CHANNEL_WEIGHTS = [0.50, 0.35, 0.15]

EVENT_TYPES = ["page_view", "search", "add_to_cart", "purchase", "login", "logout"]
EVENT_WEIGHTS = [0.45, 0.15, 0.18, 0.07, 0.08, 0.07]

DEVICES = ["desktop", "mobile", "tablet"]
DEVICE_WEIGHTS = [0.45, 0.40, 0.15]

PAGE_URLS = [
    "/home", "/products", "/categories/electronics", "/categories/clothing",
    "/categories/home-garden", "/categories/books", "/categories/sports",
    "/search?q=laptop", "/search?q=shoes", "/cart", "/checkout",
    "/account/orders", "/account/profile", "/product/1", "/product/5",
    "/product/10", "/product/15", "/product/20", "/product/25", "/product/30",
    "/promotions/summer-sale", "/promotions/clearance", "/about", "/contact",
]


# ---------------------------------------------------------------------------
# Data Generation Functions
# ---------------------------------------------------------------------------


def set_seeds(seed: int = SEED) -> None:
    """Set random seeds for reproducibility."""
    random.seed(seed)
    np.random.seed(seed)


def generate_customers(num: int, start_date: date) -> pl.DataFrame:
    """Generate synthetic customer data.

    Parameters
    ----------
    num : int
        Number of customers to generate.
    start_date : date
        Earliest possible signup date.

    Returns
    -------
    pl.DataFrame
        Customer data with columns: customer_id, name, email, signup_date,
        tier, region_id, is_active.
    """
    logger.info("Generating %d customers...", num)

    customer_ids = list(range(1, num + 1))
    names: list[str] = []
    emails: list[str] = []

    for _ in range(num):
        first = random.choice(FIRST_NAMES)
        last = random.choice(LAST_NAMES)
        name = f"{first} {last}"
        email = f"{first.lower()}.{last.lower()}{random.randint(1, 99)}@email.com"
        names.append(name)
        emails.append(email)

    signup_dates = [
        start_date + timedelta(days=random.randint(0, 365))
        for _ in range(num)
    ]
    tiers = random.choices(TIERS, weights=TIER_WEIGHTS, k=num)
    region_ids = [random.randint(1, 10) for _ in range(num)]
    is_active = [random.random() > 0.10 for _ in range(num)]

    df = pl.DataFrame({
        "customer_id": pl.Series(customer_ids, dtype=pl.Int64),
        "name": pl.Series(names, dtype=pl.Utf8),
        "email": pl.Series(emails, dtype=pl.Utf8),
        "signup_date": pl.Series(signup_dates, dtype=pl.Date),
        "tier": pl.Series(tiers, dtype=pl.Utf8),
        "region_id": pl.Series(region_ids, dtype=pl.Int32),
        "is_active": pl.Series(is_active, dtype=pl.Boolean),
    })

    # Inject nulls in optional-fields context -- email is required so skip it
    df = _inject_nulls(df, "tier", 0.02)
    logger.info("  -> Generated %d customers.", df.height)
    return df


def generate_products(num: int) -> pl.DataFrame:
    """Generate synthetic product catalog data.

    Parameters
    ----------
    num : int
        Number of products to generate (will use first *num* entries from catalog).

    Returns
    -------
    pl.DataFrame
        Product data with columns: product_id, name, category, subcategory,
        unit_price, cost_price, supplier_id.
    """
    logger.info("Generating %d products...", num)

    catalog = PRODUCT_CATALOG[:num]
    product_ids = list(range(1, len(catalog) + 1))

    df = pl.DataFrame({
        "product_id": pl.Series(product_ids, dtype=pl.Int64),
        "name": pl.Series([p["name"] for p in catalog], dtype=pl.Utf8),
        "category": pl.Series([p["category"] for p in catalog], dtype=pl.Utf8),
        "subcategory": pl.Series([p["subcategory"] for p in catalog], dtype=pl.Utf8),
        "unit_price": pl.Series([p["unit_price"] for p in catalog], dtype=pl.Float64),
        "cost_price": pl.Series([p["cost_price"] for p in catalog], dtype=pl.Float64),
        "supplier_id": pl.Series([p["supplier_id"] for p in catalog], dtype=pl.Int32),
    })
    logger.info("  -> Generated %d products.", df.height)
    return df


def generate_orders(
    num: int,
    customers: pl.DataFrame,
    products: pl.DataFrame,
    start_date: date,
) -> pl.DataFrame:
    """Generate synthetic order data referencing existing customers and products.

    Parameters
    ----------
    num : int
        Number of orders to generate.
    customers : pl.DataFrame
        Customer DataFrame (must have customer_id column).
    products : pl.DataFrame
        Product DataFrame (must have product_id and unit_price columns).
    start_date : date
        Earliest possible order date.

    Returns
    -------
    pl.DataFrame
        Order data with columns: order_id, customer_id, product_id, quantity,
        unit_price, total_amount, order_date, status, payment_method, channel.
    """
    logger.info("Generating %d orders...", num)

    customer_ids = customers["customer_id"].to_list()
    product_ids = products["product_id"].to_list()
    product_prices = dict(zip(
        products["product_id"].to_list(),
        products["unit_price"].to_list(),
    ))

    orders: list[dict[str, Any]] = []
    for i in range(1, num + 1):
        product_id = random.choice(product_ids)
        qty = random.randint(1, 5)
        unit_price = product_prices[product_id]
        total = round(qty * unit_price, 2)

        order_date = start_date + timedelta(
            days=random.randint(0, DEFAULT_NUM_DAYS - 1),
            hours=random.randint(0, 23),
            minutes=random.randint(0, 59),
        )

        orders.append({
            "order_id": i,
            "customer_id": random.choice(customer_ids),
            "product_id": product_id,
            "quantity": qty,
            "unit_price": unit_price,
            "total_amount": total,
            "order_date": order_date,
            "status": random.choices(STATUSES, weights=STATUS_WEIGHTS, k=1)[0],
            "payment_method": random.choices(PAYMENT_METHODS, weights=PAYMENT_WEIGHTS, k=1)[0],
            "channel": random.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0],
        })

    df = pl.DataFrame(orders)

    # Inject some duplicate rows
    num_dupes = max(1, int(num * DUPLICATE_INJECTION_PCT))
    dupe_rows = df.sample(n=num_dupes, with_replacement=True, seed=SEED)
    df = pl.concat([df, dupe_rows])

    # Inject nulls in optional fields
    df = _inject_nulls(df, "payment_method", 0.03)
    df = _inject_nulls(df, "channel", 0.02)

    logger.info("  -> Generated %d orders (incl. %d duplicates).", df.height, num_dupes)
    return df


def generate_events(
    num: int,
    customers: pl.DataFrame,
    start_date: date,
) -> pl.DataFrame:
    """Generate synthetic behavioral event data.

    Parameters
    ----------
    num : int
        Number of events to generate.
    customers : pl.DataFrame
        Customer DataFrame (must have customer_id column).
    start_date : date
        Earliest possible event timestamp.

    Returns
    -------
    pl.DataFrame
        Event data with columns: event_id, customer_id, event_type, page_url,
        timestamp, session_id, device.
    """
    logger.info("Generating %d events...", num)

    customer_ids = customers["customer_id"].to_list()
    sessions: dict[int, str] = {}

    events: list[dict[str, Any]] = []
    for i in range(1, num + 1):
        cust_id = random.choice(customer_ids)

        # Reuse session_id occasionally for the same customer (session affinity)
        if cust_id not in sessions or random.random() < 0.3:
            sessions[cust_id] = uuid.uuid4().hex[:12]
        session_id = sessions[cust_id]

        timestamp = start_date + timedelta(
            days=random.randint(0, DEFAULT_NUM_DAYS - 1),
            hours=random.randint(0, 23),
            minutes=random.randint(0, 59),
            seconds=random.randint(0, 59),
        )

        events.append({
            "event_id": i,
            "customer_id": cust_id,
            "event_type": random.choices(EVENT_TYPES, weights=EVENT_WEIGHTS, k=1)[0],
            "page_url": random.choice(PAGE_URLS),
            "timestamp": timestamp,
            "session_id": session_id,
            "device": random.choices(DEVICES, weights=DEVICE_WEIGHTS, k=1)[0],
        })

    df = pl.DataFrame(events)

    # Inject nulls
    df = _inject_nulls(df, "page_url", 0.01)

    logger.info("  -> Generated %d events.", df.height)
    return df


# ---------------------------------------------------------------------------
# Data Quality Helpers
# ---------------------------------------------------------------------------


def _inject_nulls(df: pl.DataFrame, column: str, pct: float) -> pl.DataFrame:
    """Randomly set a percentage of values in *column* to null."""
    num_rows = df.height
    if num_rows == 0:
        return df
    num_nulls = max(1, int(num_rows * pct))
    if num_nulls > num_rows:
        num_nulls = num_rows
    null_indices = set(random.sample(range(num_rows), num_nulls))
    return df.with_columns(
        pl.when(pl.int_range(0, pl.len()).is_in(list(null_indices)))
        .then(None)
        .otherwise(pl.col(column))
        .alias(column)
    )


@dataclass
class DQMetrics:
    """Data quality metrics for a dataset."""
    dataset: str
    row_count: int
    column_count: int
    null_counts: Dict[str, int]
    null_pct: Dict[str, float]
    duplicate_count: int
    duplicate_pct: float
    unique_counts: Dict[str, int]
    numeric_stats: Dict[str, Dict[str, float]]
    date_range: Optional[Dict[str, str]]


def collect_dq_metrics(df: pl.DataFrame, name: str) -> DQMetrics:
    """Collect comprehensive data quality metrics for a DataFrame.

    Parameters
    ----------
    df : pl.DataFrame
        The dataset to analyze.
    name : str
        Human-readable name for the dataset.

    Returns
    -------
    DQMetrics
        Structured quality metrics.
    """
    null_counts = {col: df[col].null_count() for col in df.columns}
    null_pct = {
        col: round((count / df.height) * 100, 2) if df.height > 0 else 0.0
        for col, count in null_counts.items()
    }

    # Exact duplicate detection
    dup_count = df.height - df.unique().height
    dup_pct = round((dup_count / df.height) * 100, 2) if df.height > 0 else 0.0

    unique_counts = {
        col: df[col].n_unique() for col in df.columns
    }

    # Numeric statistics for numeric columns
    numeric_cols = [c for c, d in df.schema.items() if d in (pl.Float32, pl.Float64, pl.Int8, pl.Int16, pl.Int32, pl.Int64)]
    numeric_stats: Dict[str, Dict[str, float]] = {}
    for col in numeric_cols:
        series = df[col].drop_nulls()
        if len(series) > 0:
            numeric_stats[col] = {
                "min": float(series.min()),
                "max": float(series.max()),
                "mean": round(float(series.mean()), 4),
                "std": round(float(series.std()), 4),
            }

    # Date range for date/datetime columns
    date_range: Optional[Dict[str, str]] = None
    date_cols = [c for c, d in df.schema.items() if d in (pl.Date, pl.Datetime)]
    if date_cols:
        col = date_cols[0]
        series = df[col].drop_nulls()
        if len(series) > 0:
            date_range = {
                "column": col,
                "min": str(series.min()),
                "max": str(series.max()),
            }

    return DQMetrics(
        dataset=name,
        row_count=df.height,
        column_count=df.width,
        null_counts=null_counts,
        null_pct=null_pct,
        duplicate_count=dup_count,
        duplicate_pct=dup_pct,
        unique_counts=unique_counts,
        numeric_stats=numeric_stats,
        date_range=date_range,
    )


def print_dq_report(metrics: List[DQMetrics]) -> None:
    """Print a rich table with data quality metrics."""
    for m in metrics:
        table = Table(title=f"[DQ Report] {m.dataset}", style="cyan")
        table.add_column("Metric", style="bold")
        table.add_column("Value")

        table.add_row("Row Count", f"{m.row_count:,}")
        table.add_row("Column Count", str(m.column_count))
        table.add_row("Duplicate Count", f"{m.duplicate_count:,} ({m.duplicate_pct}%)")

        if m.date_range:
            table.add_row("Date Range", f"{m.date_range['min']} -> {m.date_range['max']}")

        # Show top nulls
        nulls_with_val = {k: v for k, v in m.null_pct.items() if v > 0}
        if nulls_with_val:
            null_str = ", ".join(f"{k}={v}%" for k, v in nulls_with_val.items())
            table.add_row("Null Columns (%)", null_str)
        else:
            table.add_row("Null Columns (%)", "None")

        # Show key numeric stats
        for col, stats in m.numeric_stats.items():
            if col in ("unit_price", "total_amount", "quantity"):
                table.add_row(
                    f"{col} (mean+/-std)",
                    f"{stats['mean']:.2f} +/- {stats['std']:.2f}",
                )

        console.print(table)
        console.print()


# ---------------------------------------------------------------------------
# I/O
# ---------------------------------------------------------------------------


def write_partitioned_parquet(
    df: pl.DataFrame,
    output_dir: Path,
    partition_col: str,
    name: str,
) -> None:
    """Write a DataFrame as Hive-partitioned Parquet files.

    Parameters
    ----------
    df : pl.DataFrame
        Data to write.
    output_dir : Path
        Root output directory (e.g., ``raw/``).
    partition_col : str
        Column name to partition by (e.g., ``order_date``).
    name : str
        Dataset name used for subdirectory (e.g., ``orders``).
    """
    dataset_dir = output_dir / name
    dataset_dir.mkdir(parents=True, exist_ok=True)

    # Ensure partition column is a date for clean directory names
    df = df.with_columns(
        pl.col(partition_col).cast(pl.Date).alias(partition_col)
    )

    # Polars supports partition_by in write_parquet
    df.write_parquet(
        str(dataset_dir),
        partition_by=[partition_col],
        compression="zstd",
        statistics=True,
    )

    # Count partitions
    num_partitions = len(list(dataset_dir.iterdir()))
    total_size = sum(
        f.stat().st_size
        for f in dataset_dir.rglob("*.parquet")
        if f.is_file()
    )
    logger.info(
        "  -> Wrote %s: %d partitions, %.1f MB",
        name,
        num_partitions,
        total_size / (1024 * 1024),
    )


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------


def main(
    num_orders: int = DEFAULT_NUM_ORDERS,
    num_customers: int = DEFAULT_NUM_CUSTOMERS,
    num_products: int = DEFAULT_NUM_PRODUCTS,
    num_events: int = DEFAULT_NUM_EVENTS,
    num_days: int = DEFAULT_NUM_DAYS,
    output_dir: str = "raw",
    seed: int = SEED,
) -> None:
    """Run the full raw ingestion pipeline.

    Generates all four datasets, collects quality metrics, and writes
    partitioned Parquet files.
    """
    set_seeds(seed)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    start_date = date.today() - timedelta(days=num_days)
    console.rule("[bold cyan]=== Bronze Layer Ingestion Pipeline ===")
    console.print(f"Output dir: [bold]{output_path.resolve()}[/bold]")
    console.print(f"Date range: {start_date} -> {date.today()}")
    console.print()

    dq_metrics: list[DQMetrics] = []

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:

        # 1. Customers
        task = progress.add_task("[cyan]Generating customers...", total=4)
        customers = generate_customers(num_customers, start_date)
        dq_metrics.append(collect_dq_metrics(customers, "raw.customers"))
        write_partitioned_parquet(customers, output_path, "signup_date", "customers")
        progress.update(task, advance=1)

        # 2. Products
        progress.update(task, description="[cyan]Generating products...")
        products = generate_products(num_products)
        dq_metrics.append(collect_dq_metrics(products, "raw.products"))
        write_partitioned_parquet(products, output_path, "product_id", "products")
        progress.update(task, advance=1)

        # 3. Orders
        progress.update(task, description="[cyan]Generating orders...")
        orders = generate_orders(num_orders, customers, products, start_date)
        dq_metrics.append(collect_dq_metrics(orders, "raw.orders"))
        write_partitioned_parquet(orders, output_path, "order_date", "orders")
        progress.update(task, advance=1)

        # 4. Events
        progress.update(task, description="[cyan]Generating events...")
        events = generate_events(num_events, customers, start_date)
        dq_metrics.append(collect_dq_metrics(events, "raw.events"))
        write_partitioned_parquet(events, output_path, "timestamp", "events")
        progress.update(task, advance=1)

    console.print()
    console.rule("[bold green]Data Quality Report")
    print_dq_report(dq_metrics)

    # Summary table
    summary = Table(title="[OK] Ingestion Complete")
    summary.add_column("Dataset", style="bold")
    summary.add_column("Rows", justify="right")
    summary.add_column("Partitions", justify="right")
    summary.add_column("Duplicates", justify="right")
    summary.add_column("Nulls Count", justify="right")

    for m in dq_metrics:
        total_nulls = sum(m.null_counts.values())
        summary.add_row(
            m.dataset,
            f"{m.row_count:,}",
            str(len(list((output_path / m.dataset.split(".")[1]).iterdir()))),
            f"{m.duplicate_count} ({m.duplicate_pct}%)",
            str(total_nulls),
        )

    console.print(summary)
    console.print()
    logger.info("Bronze ingestion complete -- data written to %s", output_path.resolve())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Bronze Layer Ingestion - Generate synthetic e-commerce data.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--orders", type=int, default=DEFAULT_NUM_ORDERS, help="Number of orders to generate")
    parser.add_argument("--customers", type=int, default=DEFAULT_NUM_CUSTOMERS, help="Number of customers to generate")
    parser.add_argument("--products", type=int, default=DEFAULT_NUM_PRODUCTS, help="Number of products to generate")
    parser.add_argument("--events", type=int, default=DEFAULT_NUM_EVENTS, help="Number of events to generate")
    parser.add_argument("--days", type=int, default=DEFAULT_NUM_DAYS, help="Number of days to spread data across")
    parser.add_argument("--output-dir", type=str, default="raw", help="Output directory for Parquet files")
    parser.add_argument("--seed", type=int, default=SEED, help="Random seed for reproducibility")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    main(
        num_orders=args.orders,
        num_customers=args.customers,
        num_products=args.products,
        num_events=args.events,
        num_days=args.days,
        output_dir=args.output_dir,
        seed=args.seed,
    )
