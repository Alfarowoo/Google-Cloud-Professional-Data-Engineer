"""
Script 3: build_curated.py -- Gold Layer (Curated)

Reads from the Clean (Silver) layer and builds business-ready curated datasets:

  - orders/        -- Enriched order data with customer and product details
  - customers/     -- Customer master with SCD (Slowly Changing Dimension) metadata
  - products/      -- Product catalog with margin calculations
  - daily_aggregates/ -- Pre-aggregated daily KPIs

Also creates ``_GOVERNANCE/`` metadata:
  - catalog.yaml   -- Data catalog with descriptions
  - lineage.json   -- Column-level lineage tracking
  - dictionary.md  -- Business glossary

Usage:
    python scripts/build_curated.py
    python scripts/build_curated.py --clean-dir ../clean --curated-dir ../curated
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import polars as pl
import yaml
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
logger = logging.getLogger("build_curated")

console = Console()

# ---------------------------------------------------------------------------
# Dataset descriptions for governance catalog
# ---------------------------------------------------------------------------

DATASET_DESCRIPTIONS: Dict[str, str] = {
    "orders": "Enriched order data with customer name, email, tier, region and product details. "
              "One row per order line item. Partitioned by order_date.",
    "customers": "Customer master table with SCD Type 2 metadata. Tracks customer attributes "
                 "over time with valid_from, valid_to, and is_current flags.",
    "products": "Product catalog with category hierarchy and margin calculations. "
                "One row per product. Includes profit margin and markup percentage.",
    "daily_aggregates": "Pre-aggregated daily business metrics including order volume, revenue, "
                        "average order value, new customer counts, and event breakdowns by type. "
                        "Partitioned by aggregate_date.",
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def read_clean_dataset(clean_dir: Path, dataset_name: str) -> pl.DataFrame:
    """Read a dataset from the Clean (Silver) layer."""
    path = clean_dir / dataset_name
    if not path.exists():
        raise FileNotFoundError(f"Clean dataset not found: {path.resolve()}")
    df = pl.read_parquet(str(path))
    logger.info("Read '%s': %d rows", dataset_name, df.height)
    return df


def write_curated_dataset(
    df: pl.DataFrame,
    curated_dir: Path,
    dataset_name: str,
    partition_col: str | None = None,
) -> None:
    """Write a curated dataset as partitioned Parquet."""
    output_path = curated_dir / dataset_name
    output_path.mkdir(parents=True, exist_ok=True)

    kwargs: dict[str, Any] = {
        "compression": "zstd",
        "statistics": True,
    }
    if partition_col:
        kwargs["partition_by"] = [partition_col]
        df.write_parquet(str(output_path), **kwargs)
    else:
        # Non-partitioned: write to a single file inside the directory
        file_path = output_path / "data.parquet"
        df.write_parquet(str(file_path), **kwargs)

    logger.info("  -> Wrote '%s': %d rows -> %s", dataset_name, df.height, output_path)


# ---------------------------------------------------------------------------
# 1. Build Enriched Orders
# ---------------------------------------------------------------------------


def build_enriched_orders(clean_dir: Path, curated_dir: Path) -> pl.DataFrame:
    """Build enriched orders by joining with customers and products.

    Enrichment includes:
      - Customer name, email, tier, region_id
      - Product name, category, subcategory
    """
    logger.info("Building enriched orders...")

    orders = read_clean_dataset(clean_dir, "orders")
    customers = read_clean_dataset(clean_dir, "customers")
    products = read_clean_dataset(clean_dir, "products")

    # Select only needed columns for joins
    cust_cols = customers.select(["customer_id", "name", "email", "tier", "region_id"])
    prod_cols = products.select(["product_id", "name", "category", "subcategory"])

    enriched = (
        orders
        .join(cust_cols, on="customer_id", how="left")
        .join(prod_cols, on="product_id", how="left")
        .rename({
            "name": "customer_name",
            "email": "customer_email",
        })
    )

    # Handle the product name column from the join
    if "name_right" in enriched.columns:
        enriched = enriched.rename({"name_right": "product_name"})

    # Rename product columns that came from products join
    rename_map = {}
    if "category" in enriched.columns and "category" not in cust_cols.columns:
        # Already disambiguated by join
        pass
    enriched = enriched.rename({
        "category": "product_category",
        "subcategory": "product_subcategory",
    })

    # Add processed timestamp
    enriched = enriched.with_columns(
        pl.lit(datetime.now().isoformat()).alias("processed_at"),
    )

    # Order columns nicely
    column_order = [
        "order_id", "customer_id", "customer_name", "customer_email", "tier", "region_id",
        "product_id", "product_name", "product_category", "product_subcategory",
        "quantity", "unit_price", "total_amount",
        "order_date", "status", "payment_method", "channel",
        "processed_at",
    ]
    existing_cols = [c for c in column_order if c in enriched.columns]
    enriched = enriched.select(existing_cols)

    write_curated_dataset(enriched, curated_dir, "orders", partition_col="order_date")

    logger.info("  -> Enriched orders: %d rows with %d columns", enriched.height, enriched.width)
    return enriched


# ---------------------------------------------------------------------------
# 2. Build Customer Master (SCD Type 2)
# ---------------------------------------------------------------------------


def build_customer_master(clean_dir: Path, curated_dir: Path) -> pl.DataFrame:
    """Build customer master with SCD Type 2 metadata.

    Since the clean layer has a single snapshot, we simulate SCD by adding:
      - valid_from: signup_date (or a fixed start date)
      - valid_to: Null for current, a past date for historical
      - is_current: True for all (single snapshot)
      - version: 1 for all
      - master_record_id: surrogate key
    """
    logger.info("Building customer master (SCD Type 2)...")

    customers = read_clean_dataset(clean_dir, "customers")

    master = customers.with_columns(
        pl.lit(1).alias("scd_version"),
        pl.col("signup_date").alias("valid_from"),
        pl.lit(None, dtype=pl.Date).alias("valid_to"),
        pl.lit(True).alias("is_current"),
    ).with_columns(
        # Create surrogate row hash for master_record_id
        pl.format(
            "CUST-{}-v{}",
            pl.col("customer_id"),
            pl.col("scd_version"),
        ).alias("master_record_id"),
    )

    # Reorder
    column_order = [
        "master_record_id", "customer_id", "name", "email",
        "signup_date", "tier", "region_id", "is_active",
        "scd_version", "valid_from", "valid_to", "is_current",
    ]
    existing = [c for c in column_order if c in master.columns]
    master = master.select(existing)

    write_curated_dataset(master, curated_dir, "customers")
    logger.info("  -> Customer master: %d records", master.height)

    return master


# ---------------------------------------------------------------------------
# 3. Build Product Catalog
# ---------------------------------------------------------------------------


def build_product_catalog(clean_dir: Path, curated_dir: Path) -> pl.DataFrame:
    """Build product catalog with margin calculations.

    Adds:
      - absolute_margin: unit_price - cost_price
      - profit_margin_pct: (unit_price - cost_price) / unit_price * 100
      - markup_pct: (unit_price - cost_price) / cost_price * 100
    """
    logger.info("Building product catalog...")

    products = read_clean_dataset(clean_dir, "products")

    catalog = products.with_columns(
        (pl.col("unit_price") - pl.col("cost_price")).alias("absolute_margin"),
        ((pl.col("unit_price") - pl.col("cost_price")) / pl.col("unit_price") * 100)
        .round(2)
        .alias("profit_margin_pct"),
        ((pl.col("unit_price") - pl.col("cost_price")) / pl.col("cost_price") * 100)
        .round(2)
        .alias("markup_pct"),
    )

    write_curated_dataset(catalog, curated_dir, "products")
    logger.info("  -> Product catalog: %d products", catalog.height)

    return catalog


# ---------------------------------------------------------------------------
# 4. Build Daily Aggregates
# ---------------------------------------------------------------------------


def build_daily_aggregates(clean_dir: Path, curated_dir: Path) -> pl.DataFrame:
    """Build pre-aggregated daily business metrics.

    KPIs per day:
      - total_orders, total_revenue, avg_order_value
      - new_customers (signups per day)
      - total_events
    """
    logger.info("Building daily aggregates...")

    orders = read_clean_dataset(clean_dir, "orders")
    customers = read_clean_dataset(clean_dir, "customers")
    events = read_clean_dataset(clean_dir, "events")

    # --- Order aggregates ---
    orders_by_date = orders.with_columns(
        pl.col("order_date").cast(pl.Date).alias("aggregate_date")
    )

    daily_orders = (
        orders_by_date
        .group_by("aggregate_date")
        .agg([
            pl.len().alias("total_orders"),
            pl.col("total_amount").sum().alias("total_revenue"),
            pl.col("total_amount").mean().alias("avg_order_value"),
            pl.col("total_amount").std().alias("revenue_std"),
            pl.col("quantity").sum().alias("total_units_sold"),
            pl.col("quantity").mean().alias("avg_units_per_order"),
            pl.col("status").mode().first().alias("most_common_status"),
            # Order status breakdown as list of structs
            pl.col("status").value_counts().alias("order_status_breakdown"),
            # Channel breakdown as list of structs
            pl.col("channel").value_counts().alias("channel_breakdown"),
        ])
        .sort("aggregate_date")
    )

    # --- New customers per day ---
    daily_new_customers = (
        customers
        .with_columns(
            pl.col("signup_date").cast(pl.Date).alias("aggregate_date")
        )
        .group_by("aggregate_date")
        .agg([
            pl.len().alias("new_customers"),
            pl.col("tier").value_counts().alias("tier_breakdown"),
        ])
        .sort("aggregate_date")
    )

    # --- Event counts per day ---
    daily_events = (
        events
        .with_columns(
            pl.col("timestamp").cast(pl.Date).alias("aggregate_date")
        )
        .group_by("aggregate_date")
        .agg([
            pl.len().alias("total_events"),
            pl.col("event_type").value_counts().alias("event_type_breakdown"),
        ])
        .sort("aggregate_date")
    )

    # --- Merge into a single daily aggregates table ---
    # Rename overlapping non-key columns before joining
    cust_renamed = daily_new_customers.rename({
        "aggregate_date": "agg_date_cust",
    })
    events_renamed = daily_events.rename({
        "aggregate_date": "agg_date_events",
    })

    daily = (
        daily_orders
        .join(cust_renamed, left_on="aggregate_date", right_on="agg_date_cust", how="full")
        .join(events_renamed, left_on="aggregate_date", right_on="agg_date_events", how="full")
        .sort("aggregate_date")
        .fill_null(0)
    )

    write_curated_dataset(daily, curated_dir, "daily_aggregates", partition_col="aggregate_date")
    logger.info("  -> Daily aggregates: %d days", daily.height)

    return daily


# ---------------------------------------------------------------------------
# 5. Governance Metadata
# ---------------------------------------------------------------------------


def build_catalog_yaml(curated_dir: Path) -> str:
    """Build data catalog YAML describing all curated datasets."""
    catalog: dict[str, Any] = {
        "data_catalog": {
            "description": "Enterprise Data Lake - Curated (Gold) Layer",
            "version": "1.0.0",
            "updated_at": datetime.now().isoformat(),
            "datasets": {},
        }
    }

    datasets_defs = catalog["data_catalog"]["datasets"]

    # Orders
    orders_fields = [
        {"name": "order_id", "type": "Int64", "description": "Unique order identifier", "nullable": False},
        {"name": "customer_id", "type": "Int64", "description": "Customer reference", "nullable": False},
        {"name": "customer_name", "type": "Utf8", "description": "Customer full name", "nullable": True},
        {"name": "customer_email", "type": "Utf8", "description": "Customer email address", "nullable": True},
        {"name": "tier", "type": "Utf8", "description": "Customer loyalty tier (bronze/silver/gold/platinum)", "nullable": True},
        {"name": "region_id", "type": "Int32", "description": "Customer geographic region", "nullable": True},
        {"name": "product_id", "type": "Int64", "description": "Product reference", "nullable": False},
        {"name": "product_name", "type": "Utf8", "description": "Product name", "nullable": True},
        {"name": "product_category", "type": "Utf8", "description": "Product category", "nullable": True},
        {"name": "product_subcategory", "type": "Utf8", "description": "Product subcategory", "nullable": True},
        {"name": "quantity", "type": "Int32", "description": "Number of units ordered", "nullable": False},
        {"name": "unit_price", "type": "Float64", "description": "Price per unit", "nullable": False},
        {"name": "total_amount", "type": "Float64", "description": "Total line item amount", "nullable": False},
        {"name": "order_date", "type": "Datetime", "description": "Date and time the order was placed", "nullable": False},
        {"name": "status", "type": "Utf8", "description": "Order status", "nullable": True},
        {"name": "payment_method", "type": "Utf8", "description": "Payment method used", "nullable": True},
        {"name": "channel", "type": "Utf8", "description": "Sales channel", "nullable": True},
        {"name": "processed_at", "type": "Utf8", "description": "Timestamp when the record was processed", "nullable": True},
    ]

    customers_fields = [
        {"name": "master_record_id", "type": "Utf8", "description": "SCD surrogate key", "nullable": False},
        {"name": "customer_id", "type": "Int64", "description": "Natural key from source", "nullable": False},
        {"name": "name", "type": "Utf8", "description": "Customer full name", "nullable": True},
        {"name": "email", "type": "Utf8", "description": "Customer email", "nullable": True},
        {"name": "signup_date", "type": "Date", "description": "Customer signup date", "nullable": True},
        {"name": "tier", "type": "Utf8", "description": "Loyalty tier", "nullable": True},
        {"name": "region_id", "type": "Int32", "description": "Geographic region", "nullable": True},
        {"name": "is_active", "type": "Boolean", "description": "Whether the account is active", "nullable": True},
        {"name": "scd_version", "type": "Int32", "description": "SCD version number", "nullable": False},
        {"name": "valid_from", "type": "Date", "description": "Start date of this version", "nullable": False},
        {"name": "valid_to", "type": "Date", "description": "End date of this version (null = current)", "nullable": True},
        {"name": "is_current", "type": "Boolean", "description": "Whether this is the current version", "nullable": False},
    ]

    products_fields = [
        {"name": "product_id", "type": "Int64", "description": "Unique product identifier", "nullable": False},
        {"name": "name", "type": "Utf8", "description": "Product name", "nullable": True},
        {"name": "category", "type": "Utf8", "description": "Product category", "nullable": True},
        {"name": "subcategory", "type": "Utf8", "description": "Product subcategory", "nullable": True},
        {"name": "unit_price", "type": "Float64", "description": "Retail price", "nullable": False},
        {"name": "cost_price", "type": "Float64", "description": "Cost price", "nullable": False},
        {"name": "supplier_id", "type": "Int32", "description": "Supplier reference", "nullable": True},
        {"name": "absolute_margin", "type": "Float64", "description": "Absolute profit margin (unit - cost)", "nullable": False},
        {"name": "profit_margin_pct", "type": "Float64", "description": "Profit margin as percentage of unit price", "nullable": False},
        {"name": "markup_pct", "type": "Float64", "description": "Markup as percentage of cost price", "nullable": False},
    ]

    daily_fields = [
        {"name": "aggregate_date", "type": "Date", "description": "Date of aggregation", "nullable": False},
        {"name": "total_orders", "type": "UInt32", "description": "Total number of orders placed", "nullable": False},
        {"name": "total_revenue", "type": "Float64", "description": "Total revenue from orders", "nullable": False},
        {"name": "avg_order_value", "type": "Float64", "description": "Average value per order", "nullable": True},
        {"name": "revenue_std", "type": "Float64", "description": "Standard deviation of order amounts", "nullable": True},
        {"name": "total_units_sold", "type": "Int64", "description": "Total units sold across all orders", "nullable": False},
        {"name": "avg_units_per_order", "type": "Float64", "description": "Average units per order", "nullable": True},
        {"name": "most_common_status", "type": "Utf8", "description": "Most frequent order status for the day", "nullable": True},
        {"name": "new_customers", "type": "UInt32", "description": "Number of new customer signups", "nullable": False},
        {"name": "total_events", "type": "UInt32", "description": "Total user events recorded", "nullable": False},
    ]

    datasets_defs["curated.orders"] = {
        "description": DATASET_DESCRIPTIONS["orders"],
        "layer": "curated (gold)",
        "partitioned_by": ["order_date"],
        "format": "parquet (zstd)",
        "fields": orders_fields,
    }
    datasets_defs["curated.customers"] = {
        "description": DATASET_DESCRIPTIONS["customers"],
        "layer": "curated (gold)",
        "partitioned_by": [],
        "format": "parquet (zstd)",
        "fields": customers_fields,
        "scd_type": 2,
    }
    datasets_defs["curated.products"] = {
        "description": DATASET_DESCRIPTIONS["products"],
        "layer": "curated (gold)",
        "partitioned_by": [],
        "format": "parquet (zstd)",
        "fields": products_fields,
    }
    datasets_defs["curated.daily_aggregates"] = {
        "description": DATASET_DESCRIPTIONS["daily_aggregates"],
        "layer": "curated (gold)",
        "partitioned_by": ["aggregate_date"],
        "format": "parquet (zstd)",
        "fields": daily_fields,
    }

    yaml_str = yaml.dump(catalog, default_flow_style=False, sort_keys=False, allow_unicode=True)
    return yaml_str


def build_lineage_json() -> str:
    """Build column-level lineage tracking document."""
    lineage: dict[str, Any] = {
        "description": "Column-level lineage tracking for the Curated (Gold) layer",
        "version": "1.0.0",
        "updated_at": datetime.now().isoformat(),
        "datasets": {},
    }

    datasets = lineage["datasets"]

    # --- Orders lineage ---
    # Each column maps to its source in clean + transformations applied
    datasets["curated.orders"] = {
        "source": "clean.orders + clean.customers + clean.products",
        "columns": {
            "order_id": {"source": "clean.orders.order_id", "transformations": ["pass_through"]},
            "customer_id": {"source": "clean.orders.customer_id", "transformations": ["pass_through"]},
            "customer_name": {"source": "clean.customers.name", "transformations": ["join_customers"]},
            "customer_email": {"source": "clean.customers.email", "transformations": ["join_customers"]},
            "tier": {"source": "clean.customers.tier", "transformations": ["join_customers"]},
            "region_id": {"source": "clean.customers.region_id", "transformations": ["join_customers"]},
            "product_id": {"source": "clean.orders.product_id", "transformations": ["pass_through"]},
            "product_name": {"source": "clean.products.name", "transformations": ["join_products"]},
            "product_category": {"source": "clean.products.category", "transformations": ["join_products"]},
            "product_subcategory": {"source": "clean.products.subcategory", "transformations": ["join_products"]},
            "quantity": {"source": "clean.orders.quantity", "transformations": ["pass_through"]},
            "unit_price": {"source": "clean.orders.unit_price", "transformations": ["pass_through"]},
            "total_amount": {"source": "clean.orders.total_amount", "transformations": ["pass_through"]},
            "order_date": {"source": "clean.orders.order_date", "transformations": ["pass_through"]},
            "status": {"source": "clean.orders.status", "transformations": ["pass_through"]},
            "payment_method": {"source": "clean.orders.payment_method", "transformations": ["pass_through"]},
            "channel": {"source": "clean.orders.channel", "transformations": ["pass_through"]},
        },
    }

    # --- Customers lineage ---
    datasets["curated.customers"] = {
        "source": "clean.customers",
        "columns": {
            "master_record_id": {"source": "generated", "transformations": ["scd_surrogate_key"]},
            "customer_id": {"source": "clean.customers.customer_id", "transformations": ["pass_through"]},
            "name": {"source": "clean.customers.name", "transformations": ["pass_through"]},
            "email": {"source": "clean.customers.email", "transformations": ["pass_through"]},
            "signup_date": {"source": "clean.customers.signup_date", "transformations": ["pass_through"]},
            "tier": {"source": "clean.customers.tier", "transformations": ["pass_through"]},
            "region_id": {"source": "clean.customers.region_id", "transformations": ["pass_through"]},
            "is_active": {"source": "clean.customers.is_active", "transformations": ["pass_through"]},
            "scd_version": {"source": "generated", "transformations": ["scd_type_2_versioning"]},
            "valid_from": {"source": "clean.customers.signup_date", "transformations": ["scd_type_2_versioning"]},
            "valid_to": {"source": "generated", "transformations": ["scd_type_2_versioning"]},
            "is_current": {"source": "generated", "transformations": ["scd_type_2_versioning"]},
        },
    }

    # --- Products lineage ---
    datasets["curated.products"] = {
        "source": "clean.products",
        "columns": {
            "product_id": {"source": "clean.products.product_id", "transformations": ["pass_through"]},
            "name": {"source": "clean.products.name", "transformations": ["pass_through"]},
            "category": {"source": "clean.products.category", "transformations": ["pass_through"]},
            "subcategory": {"source": "clean.products.subcategory", "transformations": ["pass_through"]},
            "unit_price": {"source": "clean.products.unit_price", "transformations": ["pass_through"]},
            "cost_price": {"source": "clean.products.cost_price", "transformations": ["pass_through"]},
            "supplier_id": {"source": "clean.products.supplier_id", "transformations": ["pass_through"]},
            "absolute_margin": {"source": "clean.products.unit_price, cost_price", "transformations": ["derived: unit_price - cost_price"]},
            "profit_margin_pct": {"source": "clean.products.unit_price, cost_price", "transformations": ["derived: (unit - cost) / unit * 100"]},
            "markup_pct": {"source": "clean.products.unit_price, cost_price", "transformations": ["derived: (unit - cost) / cost * 100"]},
        },
    }

    # --- Daily Aggregates lineage ---
    datasets["curated.daily_aggregates"] = {
        "source": "clean.orders + clean.customers + clean.events",
        "columns": {
            "aggregate_date": {"source": "clean.orders.order_date", "transformations": ["cast_to_date", "group_by"]},
            "total_orders": {"source": "clean.orders.order_id", "transformations": ["count", "group_by_date"]},
            "total_revenue": {"source": "clean.orders.total_amount", "transformations": ["sum", "group_by_date"]},
            "avg_order_value": {"source": "clean.orders.total_amount", "transformations": ["mean", "group_by_date"]},
            "revenue_std": {"source": "clean.orders.total_amount", "transformations": ["std", "group_by_date"]},
            "total_units_sold": {"source": "clean.orders.quantity", "transformations": ["sum", "group_by_date"]},
            "avg_units_per_order": {"source": "clean.orders.quantity", "transformations": ["mean", "group_by_date"]},
            "most_common_status": {"source": "clean.orders.status", "transformations": ["mode", "group_by_date"]},
            "new_customers": {"source": "clean.customers.signup_date", "transformations": ["count", "group_by_date"]},
            "total_events": {"source": "clean.events.event_id", "transformations": ["count", "group_by_date"]},
        },
    }

    return json.dumps(lineage, indent=2, ensure_ascii=False)


def build_dictionary_md() -> str:
    """Build business glossary in Markdown."""
    return f"""# Enterprise Data Lake -- Business Glossary

> Layer: Curated (Gold)
> Last updated: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

---

## Orders (curated.orders)

Enriched order records combining order, customer, and product data.

| Column | Type | Definition |
|--------|------|------------|
| order_id | Int64 | Unique identifier for each order line item |
| customer_id | Int64 | Internal customer identifier (foreign key) |
| customer_name | Utf8 | Full name of the customer who placed the order |
| customer_email | Utf8 | Email address of the customer |
| tier | Utf8 | Customer loyalty classification: bronze, silver, gold, or platinum |
| region_id | Int32 | Geographic region code (1-10) |
| product_id | Int64 | Internal product identifier (foreign key) |
| product_name | Utf8 | Commercial name of the product |
| product_category | Utf8 | High-level product classification (e.g., Electronics, Clothing) |
| product_subcategory | Utf8 | Granular product grouping within the category |
| quantity | Int32 | Number of units purchased in this line item |
| unit_price | Float64 | Price per unit at time of purchase |
| total_amount | Float64 | Extended price for the line item (quantity x unit_price) |
| order_date | Datetime | Timestamp when the order was placed |
| status | Utf8 | Order fulfillment status: pending, shipped, delivered, cancelled |
| payment_method | Utf8 | Payment instrument used: credit_card, debit_card, paypal, wire_transfer |
| channel | Utf8 | Sales channel: web, mobile, or in_store |

---

## Customers (curated.customers)

Customer master with SCD Type 2 history tracking.

| Column | Type | Definition |
|--------|------|------------|
| master_record_id | Utf8 | Surrogate key for the SCD record (format: CUST-{{id}}-v{{version}}) |
| customer_id | Int64 | Natural business key from the source system |
| name | Utf8 | Customer's full name |
| email | Utf8 | Customer's email address |
| signup_date | Date | Date the customer registered |
| tier | Utf8 | Current loyalty tier |
| region_id | Int32 | Geographic region identifier |
| is_active | Boolean | Whether the customer account is currently active |
| scd_version | Int32 | Version number for SCD Type 2 tracking |
| valid_from | Date | Date from which this version is effective |
| valid_to | Date | Date when this version was superseded (null = current) |
| is_current | Boolean | Flag indicating the active version |

---

## Products (curated.products)

Product catalog with pricing and margin information.

| Column | Type | Definition |
|--------|------|------------|
| product_id | Int64 | Unique product identifier |
| name | Utf8 | Product display name |
| category | Utf8 | Product category (e.g., Electronics, Books) |
| subcategory | Utf8 | Product subcategory (e.g., Laptops, Fiction) |
| unit_price | Float64 | Current retail selling price |
| cost_price | Float64 | Cost price paid to supplier |
| supplier_id | Int32 | Supplier reference code |
| absolute_margin | Float64 | Absolute profit per unit (unit_price - cost_price) |
| profit_margin_pct | Float64 | Profit margin as a percentage of unit_price |
| markup_pct | Float64 | Markup as a percentage of cost_price |

---

## Daily Aggregates (curated.daily_aggregates)

Pre-computed daily business KPIs for dashboards and reporting.

| Column | Type | Definition |
|--------|------|------------|
| aggregate_date | Date | The calendar date for the aggregation |
| total_orders | UInt32 | Total number of orders placed on this date |
| total_revenue | Float64 | Sum of total_amount across all orders on this date |
| avg_order_value | Float64 | Average revenue per order on this date |
| revenue_std | Float64 | Standard deviation of order amounts (volatility indicator) |
| total_units_sold | Int64 | Total quantity of items sold on this date |
| avg_units_per_order | Float64 | Average number of items per order on this date |
| most_common_status | Utf8 | Most frequent order status on this date |
| new_customers | UInt32 | Number of new customer registrations on this date |
| total_events | UInt32 | Total user interaction events recorded on this date |

---

## Domain Concepts

| Concept | Definition |
|---------|------------|
| Order | A transaction where a customer purchases one or more products |
| Line Item | A single product entry within an order (quantity x unit_price) |
| SCD Type 2 | Slowly Changing Dimension technique that preserves full history by creating a new record for each attribute change |
| Medallion Architecture | Data lake design pattern with Bronze (raw), Silver (clean), and Gold (curated) layers |
| Tier | Customer segmentation level determining benefits and pricing |
"""


def write_governance_metadata(curated_dir: Path) -> None:
    """Write all governance metadata files into ``_GOVERNANCE/``."""
    gov_dir = curated_dir / "_GOVERNANCE"
    gov_dir.mkdir(parents=True, exist_ok=True)

    # catalog.yaml
    catalog_yaml = build_catalog_yaml(curated_dir)
    (gov_dir / "catalog.yaml").write_text(catalog_yaml, encoding="utf-8")
    logger.info("  -> Wrote _GOVERNANCE/catalog.yaml")

    # lineage.json
    lineage_json = build_lineage_json()
    (gov_dir / "lineage.json").write_text(lineage_json, encoding="utf-8")
    logger.info("  -> Wrote _GOVERNANCE/lineage.json")

    # dictionary.md
    dict_md = build_dictionary_md()
    (gov_dir / "dictionary.md").write_text(dict_md, encoding="utf-8")
    logger.info("  -> Wrote _GOVERNANCE/dictionary.md")


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------


def main(
    clean_dir: str = "clean",
    curated_dir: str = "curated",
) -> None:
    """Run the full curated (Gold) build pipeline."""
    clean_path = Path(clean_dir)
    curated_path = Path(curated_dir)

    if not clean_path.exists():
        raise FileNotFoundError(f"Clean directory not found: {clean_path.resolve()}")

    curated_path.mkdir(parents=True, exist_ok=True)

    console.rule("[bold green]=== Gold Layer - Curated Build Pipeline ===")
    console.print(f"Clean:   [bold]{clean_path.resolve()}[/bold]")
    console.print(f"Curated: [bold]{curated_path.resolve()}[/bold]")
    console.print()

    reports: dict[str, int] = {}

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:

        # 1. Enriched orders
        task = progress.add_task("[green]Building enriched orders...", total=5)
        try:
            orders_df = build_enriched_orders(clean_path, curated_path)
            reports["orders"] = orders_df.height
        except Exception as exc:
            logger.error("Failed to build enriched orders: %s", exc)
            console.print(f"[bold red][ERROR][/bold red] Orders: {exc}")
        progress.update(task, advance=1)

        # 2. Customer master
        progress.update(task, description="[green]Building customer master (SCD)...")
        try:
            customers_df = build_customer_master(clean_path, curated_path)
            reports["customers"] = customers_df.height
        except Exception as exc:
            logger.error("Failed to build customer master: %s", exc)
            console.print(f"[bold red][ERROR][/bold red] Customers: {exc}")
        progress.update(task, advance=1)

        # 3. Product catalog
        progress.update(task, description="[green]Building product catalog...")
        try:
            products_df = build_product_catalog(clean_path, curated_path)
            reports["products"] = products_df.height
        except Exception as exc:
            logger.error("Failed to build product catalog: %s", exc)
            console.print(f"[bold red][ERROR][/bold red] Products: {exc}")
        progress.update(task, advance=1)

        # 4. Daily aggregates
        progress.update(task, description="[green]Building daily aggregates...")
        try:
            daily_df = build_daily_aggregates(clean_path, curated_path)
            reports["daily_aggregates"] = daily_df.height
        except Exception as exc:
            logger.error("Failed to build daily aggregates: %s", exc)
            console.print(f"[bold red][ERROR][/bold red] Daily Aggregates: {exc}")
        progress.update(task, advance=1)

        # 5. Governance metadata
        progress.update(task, description="[green]Writing governance metadata...")
        try:
            write_governance_metadata(curated_path)
        except Exception as exc:
            logger.error("Failed to write governance metadata: %s", exc)
            console.print(f"[bold red][ERROR][/bold red] Governance: {exc}")
        progress.update(task, advance=1)

    # Summary
    console.print()
    summary = Table(title="[OK] Curated Build Complete")
    summary.add_column("Dataset", style="bold")
    summary.add_column("Rows", justify="right")

    for name, count in reports.items():
        summary.add_row(name, f"{count:,}")

    console.print(summary)
    console.print()

    total = sum(reports.values())
    logger.info(
        "Curated build complete -- %d datasets, %d total rows -> %s",
        len(reports), total, curated_path.resolve(),
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Gold Layer - Build curated business-ready datasets.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--clean-dir", type=str, default="clean", help="Path to clean (Silver) layer")
    parser.add_argument("--curated-dir", type=str, default="curated", help="Path to curated (Gold) layer")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    try:
        main(
            clean_dir=args.clean_dir,
            curated_dir=args.curated_dir,
        )
    except Exception as exc:
        logger.critical("Pipeline failed: %s", exc, exc_info=True)
        sys.exit(1)
