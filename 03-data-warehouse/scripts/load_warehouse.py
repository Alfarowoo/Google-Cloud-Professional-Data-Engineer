#!/usr/bin/env python3
"""
load_warehouse.py — Enterprise Data Warehouse Loader
=====================================================
Generates synthetic data for all tables, exports CSVs, and applies
SCD Type 2 merge logic for the customer dimension.

This script:
  1. Generates dimension tables (date, customer, product, region, campaign)
  2. Applies SCD Type 2 merge logic for customers (simulated in Polars)
  3. Generates fact tables (sales, orders, marketing)
  4. Exports all tables to CSV in ../data/
  5. Prints summary statistics

Usage:
    python load_warehouse.py                          # Generate all data
    python load_warehouse.py --seed 12345             # Custom seed
    python load_warehouse.py --data-dir ../data/      # Custom output dir
    python load_warehouse.py --scd-only               # Only SCD Type 2 logic

Dependencies:
    pip install polars numpy faker

No GCP dependencies required — runs fully offline.
"""

import argparse
import datetime
import os
import sys
from pathlib import Path

import polars as pl
import numpy as np

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
START_DATE = datetime.date(2020, 1, 1)
END_DATE = datetime.date(2030, 12, 31)
FACT_START = datetime.date(2024, 1, 1)
FACT_END = datetime.date(2025, 12, 31)

NUM_CUSTOMERS = 10_000
NUM_PRODUCTS = 500
NUM_ORDERS = 50_000
NUM_CAMPAIGNS = 200
NUM_REGIONS = 25

SCRIPT_DIR = Path(__file__).parent
DEFAULT_DATA_DIR = SCRIPT_DIR.parent / "data"

# ---------------------------------------------------------------------------
# SCD Type 2 Logic
# ---------------------------------------------------------------------------

def build_scd_type2_customer_dimension(
    customer_snapshots: list[dict],
) -> pl.DataFrame:
    """
    Simulate SCD Type 2 in Polars.

    Accepts a list of customer "snapshots" over time (each snapshot
    represents a batch of current customer data at a point in time).
    Returns the fully history-tracked dim_customer table.

    Each snapshot dict must have:
        snapshot_date: datetime.date
        customers: list[dict] with keys:
            customer_id, name, email, tier, region_id,
            signup_date, is_active

    Algorithm:
        1. For each snapshot, mark existing rows that changed as expired.
        2. Insert new version rows for changed/new customers.
        3. Increment version per customer_id.
        4. Maintain is_current / valid_from / valid_to timestamps.
    """
    all_versions: list[dict] = []
    next_sk = 1

    for snapshot in sorted(customer_snapshots, key=lambda s: s["snapshot_date"]):
        snap_ts = datetime.datetime.combine(
            snapshot["snapshot_date"], datetime.time(0, 0, 0)
        )
        incoming = snapshot["customers"]

        # Build lookup of current versions
        current_lookup = {}
        for row in all_versions:
            if row["is_current"]:
                current_lookup[row["customer_id"]] = row

        for cust in incoming:
            cid = cust["customer_id"]
            current = current_lookup.get(cid)

            if current is None:
                # New customer — insert version 1
                row = {
                    "customer_sk": next_sk,
                    "customer_id": cid,
                    "name": cust["name"],
                    "email": cust["email"],
                    "tier": cust["tier"],
                    "region_id": cust["region_id"],
                    "signup_date": cust["signup_date"],
                    "is_active": cust["is_active"],
                    "valid_from": snap_ts,
                    "valid_to": None,
                    "is_current": True,
                    "version": 1,
                }
                all_versions.append(row)
                current_lookup[cid] = row
                next_sk += 1

            else:
                # Check tracked attributes for change
                tracked = ["name", "email", "tier", "region_id", "is_active"]
                changed = any(current[k] != cust[k] for k in tracked)

                if changed:
                    # Expire the old version
                    current["valid_to"] = snap_ts
                    current["is_current"] = False

                    # Insert new version
                    row = {
                        "customer_sk": next_sk,
                        "customer_id": cid,
                        "name": cust["name"],
                        "email": cust["email"],
                        "tier": cust["tier"],
                        "region_id": cust["region_id"],
                        "signup_date": cust["signup_date"],
                        "is_active": cust["is_active"],
                        "valid_from": snap_ts,
                        "valid_to": None,
                        "is_current": True,
                        "version": current["version"] + 1,
                    }
                    all_versions.append(row)
                    current_lookup[cid] = row
                    next_sk += 1

                # else: no change — do nothing

    return pl.DataFrame(all_versions, schema={
        "customer_sk": pl.Int64,
        "customer_id": pl.Int64,
        "name": pl.Utf8,
        "email": pl.Utf8,
        "tier": pl.Utf8,
        "region_id": pl.Int64,
        "signup_date": pl.Date,
        "is_active": pl.Boolean,
        "valid_from": pl.Datetime,
        "valid_to": pl.Datetime,
        "is_current": pl.Boolean,
        "version": pl.Int64,
    })


def generate_customer_snapshots() -> list[dict]:
    """
    Generate 3 snapshots of customer data at different points in time
    to demonstrate SCD Type 2 versioning (~30% of customers change
    between snapshots).

    Returns a list suitable for build_scd_type2_customer_dimension().
    """
    import random
    rng = random.Random(42)

    first_names = [
        "Alice", "Bob", "Charlie", "Diana", "Eve", "Frank", "Grace",
        "Hank", "Ivy", "Jack", "Karen", "Leo", "Maria", "Nathan",
        "Olga", "Paul", "Quinn", "Rita", "Sam", "Tina", "Uma",
        "Victor", "Wendy", "Xander", "Yara", "Zack",
    ]
    last_names = [
        "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia",
        "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez",
        "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore",
        "Jackson", "Martin", "Lee", "Perez", "Thompson", "White",
    ]
    tiers = ["bronze", "silver", "gold", "platinum", "enterprise"]
    tier_weights = [0.35, 0.30, 0.20, 0.10, 0.05]

    def make_customer(cid: int, rng_state: random.Random) -> dict:
        first = rng_state.choice(first_names)
        last = rng_state.choice(last_names)
        signup = datetime.date(
            rng_state.randint(2018, 2023),
            rng_state.randint(1, 12),
            rng_state.randint(1, 28),
        )
        return {
            "customer_id": cid,
            "name": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}{cid}@example.com",
            "tier": rng_state.choices(tiers, weights=tier_weights, k=1)[0],
            "region_id": rng_state.randint(1, NUM_REGIONS),
            "signup_date": signup,
            "is_active": rng_state.random() < 0.90,
        }

    # Snapshot 1: Baseline (2024-01-01)
    snapshot_1 = {
        "snapshot_date": datetime.date(2024, 1, 1),
        "customers": [make_customer(cid, rng) for cid in range(1, NUM_CUSTOMERS + 1)],
    }

    # Snapshot 2: Some changes (2024-07-01) — mutate ~20% of customers
    snapshot_2_customers = [dict(c) for c in snapshot_1["customers"]]
    change_indices = rng.sample(range(NUM_CUSTOMERS), int(NUM_CUSTOMERS * 0.20))
    for idx in change_indices:
        cust = snapshot_2_customers[idx]
        mut = rng.choice(["tier", "region_id", "is_active", "name"])
        if mut == "tier":
            cust["tier"] = rng.choices(tiers, weights=tier_weights, k=1)[0]
        elif mut == "region_id":
            cust["region_id"] = rng.randint(1, NUM_REGIONS)
        elif mut == "is_active":
            cust["is_active"] = not cust["is_active"]
        elif mut == "name":
            cust["name"] = f"{rng.choice(first_names)} {rng.choice(last_names)}"

    snapshot_2 = {
        "snapshot_date": datetime.date(2024, 7, 1),
        "customers": snapshot_2_customers,
    }

    # Snapshot 3: More changes (2025-01-01) — mutate another ~15%
    snapshot_3_customers = [dict(c) for c in snapshot_2_customers]
    change_indices_3 = rng.sample(range(NUM_CUSTOMERS), int(NUM_CUSTOMERS * 0.15))
    for idx in change_indices_3:
        cust = snapshot_3_customers[idx]
        mut = rng.choice(["tier", "region_id", "is_active", "email"])
        if mut == "tier":
            cust["tier"] = rng.choices(tiers, weights=tier_weights, k=1)[0]
        elif mut == "region_id":
            cust["region_id"] = rng.randint(1, NUM_REGIONS)
        elif mut == "is_active":
            cust["is_active"] = not cust["is_active"]
        elif mut == "email":
            parts = cust["email"].split("@")
            cust["email"] = f"{parts[0]}.updated@{parts[1]}"

    snapshot_3 = {
        "snapshot_date": datetime.date(2025, 1, 1),
        "customers": snapshot_3_customers,
    }

    return [snapshot_1, snapshot_2, snapshot_3]


# ---------------------------------------------------------------------------
# Date Dimension
# ---------------------------------------------------------------------------

def generate_dim_date() -> pl.DataFrame:
    """
    Generate 10 years of dates (2020-01-01 to 2030-12-31).
    All computed columns: year, quarter, month, week, day_of_week, etc.
    """
    rows = []
    current = START_DATE
    while current <= END_DATE:
        rows.append({
            "date_id": current.year * 10_000 + current.month * 100 + current.day,
            "full_date": current,
            "year": current.year,
            "quarter": (current.month - 1) // 3 + 1,
            "month": current.month,
            "month_name": current.strftime("%B"),
            "week": int(current.strftime("%V")),
            "day_of_week": current.isoweekday(),  # 1=Monday, 7=Sunday
            "day_name": current.strftime("%A"),
            "is_weekend": current.isoweekday() >= 6,
            "is_holiday": False,  # Stretch: populate from holiday calendar
        })
        current += datetime.timedelta(days=1)

    return pl.DataFrame(rows)


# ---------------------------------------------------------------------------
# Data Generation (simplified — imports from data_generator in production)
# ---------------------------------------------------------------------------

def generate_regions() -> pl.DataFrame:
    """Generate 25 geographic regions."""
    territories = {
        "AMER": ["United States", "Canada", "Mexico", "Brazil", "Argentina"],
        "EMEA": ["United Kingdom", "Germany", "France", "Italy", "Spain"],
        "APAC": ["Japan", "South Korea", "Australia", "India", "Singapore"],
        "DACH": ["Switzerland", "Austria", "Netherlands", "Belgium", "Sweden"],
        "LATAM": ["Colombia", "Chile", "Peru", "Ecuador", "Costa Rica"],
    }
    rows = []
    rid = 1
    for territory, countries in territories.items():
        for country in sorted(countries):
            rows.append({
                "region_id": rid,
                "region_name": f"{territory} - {country}",
                "country": country,
                "sales_territory": territory,
            })
            rid += 1
    return pl.DataFrame(rows)


def generate_products() -> pl.DataFrame:
    """Generate 500 products across categories."""
    import random
    rng = random.Random(42)
    categories = {
        "Electronics": {"subs": ["Laptops", "Smartphones", "Tablets"]},
        "Apparel": {"subs": ["T-Shirts", "Jeans", "Dresses", "Jackets", "Shoes"]},
        "Home & Kitchen": {"subs": ["Furniture", "Cookware", "Decor"]},
        "Sports & Outdoors": {"subs": ["Fitness", "Camping", "Cycling"]},
        "Books": {"subs": ["Fiction", "Non-Fiction", "Educational"]},
        "Beauty": {"subs": ["Skincare", "Makeup", "Haircare"]},
        "Toys & Games": {"subs": ["Board Games", "Action Figures"]},
        "Automotive": {"subs": ["Parts", "Accessories", "Tools"]},
        "Health": {"subs": ["Supplements", "Equipment", "Wellness"]},
        "Office": {"subs": ["Paper", "Writing", "Technology"]},
    }
    rows = []
    pid = 1
    for cat, config in categories.items():
        num_per = NUM_PRODUCTS // len(categories)
        for _ in range(num_per):
            sub = rng.choice(config["subs"])
            price = round(rng.uniform(5.0, 500.0), 2)
            cost = round(price * rng.uniform(0.30, 0.60), 2)
            rows.append({
                "product_id": pid,
                "name": f"{sub} #{pid}",
                "category": cat,
                "subcategory": sub,
                "unit_price": price,
                "cost_price": cost,
                "supplier_id": rng.randint(1, 100),
                "is_active": True,
            })
            pid += 1
    return pl.DataFrame(rows)


def generate_campaigns() -> pl.DataFrame:
    """Generate 200 campaigns."""
    import random
    rng = random.Random(42)
    types = ["acquisition", "retention", "brand", "seasonal", "product_launch"]
    channels = ["Google Ads", "Meta", "LinkedIn", "TikTok", "Email", "Display"]
    rows = []
    for cid in range(1, NUM_CAMPAIGNS + 1):
        ctype = rng.choice(types)
        channel = rng.choice(channels)
        start = FACT_START + datetime.timedelta(days=rng.randint(0, 365))
        end = start + datetime.timedelta(days=rng.randint(14, 90))
        rows.append({
            "campaign_id": cid,
            "campaign_name": f"{channel} {ctype.title()} Campaign #{cid}",
            "campaign_type": ctype,
            "channel": channel,
            "start_date": str(start),
            "end_date": str(end),
            "budget": round(rng.choice([1000, 2500, 5000, 10000, 25000]) * rng.uniform(0.8, 1.2), 2),
            "is_active": start <= FACT_END >= end,
        })
    return pl.DataFrame(rows)


def generate_fact_sales(
    customers: pl.DataFrame,
    products: pl.DataFrame,
    regions: pl.DataFrame,
    campaigns: pl.DataFrame,
) -> pl.DataFrame:
    """Generate ~120K sale lines from 50K orders."""
    import random
    rng = random.Random(42)

    customer_ids = customers["customer_id"].to_list()
    product_dicts = products.to_dicts()
    region_ids = regions["region_id"].to_list()
    campaign_ids = campaigns["campaign_id"].to_list()
    channels = ["online", "store", "partner", "catalog"]
    statuses = ["completed", "completed", "completed", "returned", "cancelled", "pending"]

    rows = []
    sale_id = 1
    for order_id in range(1, NUM_ORDERS + 1):
        order_date = FACT_START + datetime.timedelta(days=rng.randint(0, (FACT_END - FACT_START).days))
        cust_id = rng.choice(customer_ids)
        region_id = rng.choice(region_ids)
        campaign_id = rng.choice(campaign_ids + [None] * int(len(campaign_ids) * 1.5))
        channel = rng.choice(channels)
        status = rng.choices(statuses, weights=[0.60, 0.15, 0.10, 0.05, 0.05, 0.05], k=1)[0]
        num_items = rng.randint(1, 6)
        items = rng.sample(product_dicts, min(num_items, len(product_dicts)))

        for prod in items:
            qty = rng.randint(1, 5)
            disc = round(rng.choice([0.0, 0.0, 0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.50]), 2)
            total = round(qty * prod["unit_price"] * (1 - disc), 2)
            cost = round(qty * prod["cost_price"], 2)
            rows.append({
                "sale_id": sale_id,
                "order_id": order_id,
                "customer_id": cust_id,
                "product_id": prod["product_id"],
                "date_id": order_date.year * 10000 + order_date.month * 100 + order_date.day,
                "region_id": region_id,
                "campaign_id": campaign_id,
                "quantity": qty,
                "unit_price": prod["unit_price"],
                "discount": disc,
                "total_amount": total,
                "cost_amount": cost,
                "profit_amount": round(total - cost, 2),
                "channel": channel,
                "order_status": status,
            })
            sale_id += 1

    return pl.DataFrame(rows)


def generate_fact_orders(fact_sales: pl.DataFrame) -> pl.DataFrame:
    """Derive order-level facts from sales line items."""
    import random
    rng = random.Random(42)

    agg = fact_sales.group_by("order_id").agg([
        pl.max("customer_id").alias("customer_id"),
        pl.max("date_id").alias("date_id"),
        pl.first("region_id").alias("region_id"),
        pl.sum("total_amount").alias("order_total"),
        pl.sum("quantity").alias("item_count"),
    ])

    rows = []
    for row in agg.to_dicts():
        rows.append({
            "order_id": row["order_id"],
            "customer_id": row["customer_id"],
            "date_id": row["date_id"],
            "region_id": row["region_id"],
            "order_total": round(row["order_total"], 2),
            "shipping_cost": round(rng.uniform(0, 25.99), 2),
            "tax_amount": round(row["order_total"] * rng.uniform(0.05, 0.12), 2),
            "item_count": row["item_count"],
            "fulfillment_days": rng.randint(1, 14),
            "is_completed": rng.random() < 0.85,
        })

    return pl.DataFrame(rows)


def generate_fact_marketing(
    campaigns: pl.DataFrame,
    regions: pl.DataFrame,
) -> pl.DataFrame:
    """Generate daily campaign performance data."""
    import random
    rng = random.Random(42)

    rows = []
    mid = 1
    for camp in campaigns.to_dicts():
        try:
            start = datetime.date.fromisoformat(camp["start_date"])
            end = datetime.date.fromisoformat(camp["end_date"])
        except (ValueError, TypeError):
            continue

        campaign_days = (end - start).days
        if campaign_days <= 0:
            continue

        for d_off in range(min(campaign_days, 90)):  # cap at 90 days for performance
            day = start + datetime.timedelta(days=d_off)
            for region_id in rng.sample(regions["region_id"].to_list(), rng.randint(1, 3)):
                impressions = rng.randint(100, 50000)
                clicks = max(1, int(impressions * rng.uniform(0.005, 0.08)))
                conversions = max(0, int(clicks * rng.uniform(0.01, 0.12)))
                rows.append({
                    "marketing_id": mid,
                    "campaign_id": camp["campaign_id"],
                    "date_id": day.year * 10000 + day.month * 100 + day.day,
                    "region_id": region_id,
                    "impressions": impressions,
                    "clicks": clicks,
                    "spend": round(clicks * rng.uniform(0.25, 8.00), 2),
                    "conversions": conversions,
                    "revenue_attributed": round(conversions * rng.uniform(25.0, 200.0), 2),
                    "source": camp["channel"],
                })
                mid += 1

    return pl.DataFrame(rows)


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def print_stats(label: str, df: pl.DataFrame):
    """Print formatted stats for a DataFrame."""
    print(f"  {label:25s}  {df.height:>10,} rows  {df.width:>3} cols  {df.estimated_size('mb'):>7.2f} MB")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Enterprise Data Warehouse — Data Loader and SCD Type 2 Processor"
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    parser.add_argument(
        "--data-dir", type=str, default=str(DEFAULT_DATA_DIR),
        help=f"Output directory for CSVs (default: {DEFAULT_DATA_DIR})"
    )
    parser.add_argument(
        "--scd-only", action="store_true",
        help="Only run the SCD Type 2 logic and exit"
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    print(f"{'='*60}")
    print(f"  Enterprise Data Warehouse — Loader")
    print(f"{'='*60}")
    print(f"  Seed:      {args.seed}")
    print(f"  Data dir:  {data_dir}")
    print(f"  Date dim:  {START_DATE} to {END_DATE}")
    print(f"  Fact date: {FACT_START} to {FACT_END}")
    print()

    # ---- SCD Type 2 Customer Dimension ----
    print("[1/8] Building SCD Type 2 customer dimension...")
    snapshots = generate_customer_snapshots()
    dim_customer_scd = build_scd_type2_customer_dimension(snapshots)
    stats = dim_customer_scd.group_by("is_current").agg([
        pl.count().alias("row_count"),
        pl.col("version").max().alias("max_version"),
    ])
    print(f"       Current rows: {stats.filter(pl.col('is_current') == True)[0, 'row_count']}")
    print(f"       Historical rows: {stats.filter(pl.col('is_current') == False)[0, 'row_count']}")
    print(f"       Total versions: {dim_customer_scd.height:,}")
    csv_path = data_dir / "dim_customer.csv"
    dim_customer_scd.write_csv(csv_path)
    print(f"       ✓ dim_customer.csv saved ({dim_customer_scd.height:,} rows)")

    if args.scd_only:
        print("\n  SCD Type 2 processing complete. Exiting (--scd-only).")
        return

    # ---- Dimension Tables ----
    print("[2/8] Generating dim_date (10 years)...")
    dim_date = generate_dim_date()
    dim_date.write_csv(data_dir / "dim_date.csv")
    print_stats("dim_date", dim_date)

    print("[3/8] Generating dim_region...")
    dim_region = generate_regions()
    dim_region.write_csv(data_dir / "dim_region.csv")
    print_stats("dim_region", dim_region)

    print("[4/8] Generating dim_product...")
    dim_product = generate_products()
    dim_product.write_csv(data_dir / "dim_product.csv")
    print_stats("dim_product", dim_product)

    print("[5/8] Generating dim_campaign...")
    dim_campaign = generate_campaigns()
    dim_campaign.write_csv(data_dir / "dim_campaign.csv")
    print_stats("dim_campaign", dim_campaign)

    # ---- Fact Tables ----
    print("[6/8] Generating fact_sales (50K orders → ~120K lines)...")
    fact_sales = generate_fact_sales(
        dim_customer_scd, dim_product, dim_region, dim_campaign
    )
    fact_sales.write_csv(data_dir / "fact_sales.csv")
    print_stats("fact_sales", fact_sales)

    print("[7/8] Generating fact_orders...")
    fact_orders = generate_fact_orders(fact_sales)
    fact_orders.write_csv(data_dir / "fact_orders.csv")
    print_stats("fact_orders", fact_orders)

    print("[8/8] Generating fact_marketing...")
    fact_marketing = generate_fact_marketing(dim_campaign, dim_region)
    fact_marketing.write_csv(data_dir / "fact_marketing.csv")
    print_stats("fact_marketing", fact_marketing)

    # ---- Final Summary ----
    print(f"\n{'='*60}")
    print(f"  Load Complete — All CSV files in: {data_dir}")
    print(f"{'='*60}")
    print(f"  {'Table':25s} {'Rows':>10s}  {'File':s}")
    print(f"  {'-'*25} {'-'*10}  {'-'*20}")
    for tname in [
        "dim_date", "dim_customer", "dim_region", "dim_product",
        "dim_campaign", "fact_sales", "fact_orders", "fact_marketing"
    ]:
        fpath = data_dir / f"{tname}.csv"
        if fpath.exists():
            size_kb = fpath.stat().st_size / 1024
            # Count rows (minus header)
            with open(fpath) as f:
                row_count = sum(1 for _ in f) - 1
            print(f"  {tname:25s} {row_count:>10,}  {fpath.name} ({size_kb:,.1f} KB)")

    print(f"\n  Next steps:")
    print(f"    1. Upload CSVs to GCS: gsutil cp {data_dir}/*.csv gs://your-bucket/data/")
    print(f"    2. Load into BigQuery: bq load --source_format=CSV ...")
    print(f"    3. Run SCD merge: CALL sp_merge_dim_customer()")
    print(f"    4. Run analytics queries from sql/analytics/")
    print(f"\n  Done.")


if __name__ == "__main__":
    main()
