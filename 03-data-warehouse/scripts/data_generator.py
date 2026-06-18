#!/usr/bin/env python3
"""
data_generator.py — Realistic E-Commerce Data Generator
========================================================
Generates synthetic data for all tables in the Enterprise Data Warehouse:
  - 10,000 customers across 5 tiers
  - 500 products across 10 categories
  - 50,000 orders spanning 2 years (2024–2025)
  - 200 campaigns across 5 types
  - Marketing performance data
  - Regional data

Usage:
    python data_generator.py                          # Generate all data, output to console
    python data_generator.py --seed 42                # Reproducible output
    python data_generator.py --output ../data/         # Save CSVs

Dependencies:
    pip install polars numpy faker  # Polars for DataFrame, Faker for names

Output:
    Prints summary statistics. If --output is specified, saves CSV files.
"""

import argparse
import datetime
import math
import os
import random
import sys
from typing import Optional

import polars as pl
import numpy as np

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
START_DATE = datetime.date(2024, 1, 1)
END_DATE = datetime.date(2025, 12, 31)
DATE_RANGE_DAYS = (END_DATE - START_DATE).days  # ~730

NUM_CUSTOMERS = 10_000
NUM_PRODUCTS = 500
NUM_ORDERS = 50_000
NUM_CAMPAIGNS = 200
NUM_REGIONS = 25

# Seed set from CLI or random
_RNG = random.Random()
_NP_RNG = np.random.default_rng()


def reseed(seed: int) -> None:
    """Reseed all random generators for reproducibility."""
    _RNG.seed(seed)
    _NP_RNG = np.random.default_rng(seed)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _random_date(start: datetime.date, end: datetime.date) -> datetime.date:
    """Return a random date between start and end (inclusive)."""
    delta = (end - start).days
    return start + datetime.timedelta(days=_RNG.randint(0, delta))


def _date_id(date_obj: datetime.date) -> int:
    """Convert date to YYYYMMDD integer."""
    return date_obj.year * 10_000 + date_obj.month * 100 + date_obj.day


def _weighted_choice(options: list, weights: Optional[list[float]] = None):
    """Pick from options with optional weights."""
    if weights:
        return _RNG.choices(options, weights=weights, k=1)[0]
    return _RNG.choice(options)


# ---------------------------------------------------------------------------
# Data Generators
# ---------------------------------------------------------------------------

def generate_regions() -> pl.DataFrame:
    """Generate 25 geographic regions across 5 sales territories."""
    territories = {
        "AMER": ["United States", "Canada", "Mexico", "Brazil", "Argentina"],
        "EMEA": ["United Kingdom", "Germany", "France", "Italy", "Spain"],
        "APAC": ["Japan", "South Korea", "Australia", "India", "Singapore"],
        "DACH": ["Switzerland", "Austria", "Netherlands", "Belgium", "Sweden"],
        "LATAM": ["Colombia", "Chile", "Peru", "Ecuador", "Costa Rica"],
    }

    rows = []
    region_id = 1
    for territory, countries in territories.items():
        for country in sorted(countries):
            rows.append({
                "region_id": region_id,
                "region_name": f"{territory} - {country}",
                "country": country,
                "sales_territory": territory,
            })
            region_id += 1

    return pl.DataFrame(rows)


def generate_customers(regions: pl.DataFrame) -> pl.DataFrame:
    """
    Generate 10,000 customers across 5 tiers.
    Distribution mimics real-world: mostly bronze/silver, fewer gold/platinum.
    """
    tier_weights = {
        "bronze": 0.35,
        "silver": 0.30,
        "gold": 0.20,
        "platinum": 0.10,
        "enterprise": 0.05,
    }
    tiers = list(tier_weights.keys())
    tier_probs = list(tier_weights.values())

    region_ids = regions["region_id"].to_list()
    # Roughly 20% of customers are inactive
    active_probs = [0.80, 0.20]

    # We need realistic-ish names. Use a curated list for determinism.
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
        "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson",
    ]

    rows = []
    for cid in range(1, NUM_CUSTOMERS + 1):
        tier = _RNG.choices(tiers, weights=tier_probs, k=1)[0]
        signup_date = _random_date(
            datetime.date(2018, 1, 1), datetime.date(2024, 6, 30)
        )
        first = _RNG.choice(first_names)
        last = _RNG.choice(last_names)
        is_active = _RNG.choices([True, False], weights=active_probs, k=1)[0]

        rows.append({
            "customer_id": cid,
            "name": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}{cid}@example.com",
            "tier": tier,
            "region_id": _RNG.choice(region_ids),
            "signup_date": signup_date,
            "is_active": is_active,
        })

    return pl.DataFrame(rows)


def generate_products() -> pl.DataFrame:
    """
    Generate 500 products across 10 categories.
    Uses realistic product category taxonomy.
    """
    categories = {
        "Electronics": {
            "subcategories": ["Laptops", "Smartphones", "Tablets", "Headphones", "Accessories"],
            "price_range": (29.99, 2499.99),
            "cost_range": (15.00, 1800.00),
        },
        "Apparel": {
            "subcategories": ["T-Shirts", "Jeans", "Dresses", "Jackets", "Shoes"],
            "price_range": (19.99, 299.99),
            "cost_range": (8.00, 120.00),
        },
        "Home & Kitchen": {
            "subcategories": ["Furniture", "Cookware", "Decor", "Bedding", "Appliances"],
            "price_range": (14.99, 899.99),
            "cost_range": (7.00, 500.00),
        },
        "Sports & Outdoors": {
            "subcategories": ["Fitness", "Camping", "Cycling", "Team Sports", "Water Sports"],
            "price_range": (9.99, 599.99),
            "cost_range": (5.00, 350.00),
        },
        "Books": {
            "subcategories": ["Fiction", "Non-Fiction", "Educational", "Children", "Comics"],
            "price_range": (5.99, 79.99),
            "cost_range": (3.00, 40.00),
        },
        "Beauty & Personal Care": {
            "subcategories": ["Skincare", "Makeup", "Haircare", "Fragrance", "Bath & Body"],
            "price_range": (4.99, 129.99),
            "cost_range": (2.00, 60.00),
        },
        "Toys & Games": {
            "subcategories": ["Board Games", "Action Figures", "Puzzles", "Educational", "Outdoor"],
            "price_range": (7.99, 149.99),
            "cost_range": (4.00, 75.00),
        },
        "Automotive": {
            "subcategories": ["Parts", "Accessories", "Tools", "Car Care", "Electronics"],
            "price_range": (3.99, 499.99),
            "cost_range": (2.00, 300.00),
        },
        "Health & Wellness": {
            "subcategories": ["Supplements", "Equipment", "Personal Care", "Medical", "Wellness"],
            "price_range": (6.99, 399.99),
            "cost_range": (3.00, 200.00),
        },
        "Office Supplies": {
            "subcategories": ["Paper", "Writing", "Furniture", "Technology", "Organization"],
            "price_range": (1.99, 299.99),
            "cost_range": (0.80, 150.00),
        },
    }

    rows = []
    pid = 1
    for category, config in categories.items():
        num_per_cat = NUM_PRODUCTS // len(categories)
        for _ in range(num_per_cat):
            subcategory = _RNG.choice(config["subcategories"])
            unit_price = round(
                _RNG.uniform(config["price_range"][0], config["price_range"][1]), 2
            )
            cost_price = round(
                unit_price * _RNG.uniform(0.35, 0.65), 2
            )
            rows.append({
                "product_id": pid,
                "name": f"{category} {subcategory} #{pid}",
                "category": category,
                "subcategory": subcategory,
                "unit_price": unit_price,
                "cost_price": cost_price,
                "supplier_id": _RNG.randint(1, 100),
                "is_active": _RNG.choices([True, False], weights=[0.9, 0.1], k=1)[0],
            })
            pid += 1

    return pl.DataFrame(rows)


def generate_campaigns() -> pl.DataFrame:
    """
    Generate 200 marketing campaigns across 5 types.
    """
    campaign_types = ["acquisition", "retention", "brand", "seasonal", "product_launch"]
    channels = ["Google Ads", "Meta", "LinkedIn", "TikTok", "Email", "Display"]

    rows = []
    for cid in range(1, NUM_CAMPAIGNS + 1):
        ctype = _RNG.choice(campaign_types)
        channel = _RNG.choice(channels)
        start = _random_date(datetime.date(2024, 1, 1), datetime.date(2025, 6, 30))
        duration = _RNG.randint(14, 90)
        end = start + datetime.timedelta(days=duration)
        budget = round(
            _RNG.choice([500, 1000, 2500, 5000, 10000, 25000, 50000]) *
            _RNG.uniform(0.8, 1.5), 2
        )

        rows.append({
            "campaign_id": cid,
            "campaign_name": f"{channel} {ctype.title()} Campaign #{cid}",
            "campaign_type": ctype,
            "channel": channel,
            "start_date": start,
            "end_date": end,
            "budget": budget,
            "is_active": start <= datetime.date(2025, 12, 31) >= end,
        })

    return pl.DataFrame(rows)


def generate_fact_sales(
    customers: pl.DataFrame,
    products: pl.DataFrame,
    regions: pl.DataFrame,
    campaigns: pl.DataFrame,
) -> pl.DataFrame:
    """
    Generate ~50,000 orders, yielding ~120,000 sale lines.
    Each order has 1–5 line items.
    """
    customer_ids = customers["customer_id"].to_list()
    product_rows = products.to_dicts()
    region_ids = regions["region_id"].to_list()
    campaign_ids = campaigns["campaign_id"].to_list()
    channels = ["online", "store", "partner", "catalog"]
    statuses = ["completed", "completed", "completed", "returned", "cancelled", "pending"]

    rows = []
    sale_id = 1

    for order_id in range(1, NUM_ORDERS + 1):
        order_date = _random_date(START_DATE, END_DATE)
        cust_id = _RNG.choice(customer_ids)
        region_id = _RNG.choice(region_ids)
        # ~40% of orders have a campaign attribution
        campaign_id = _RNG.choice(campaign_ids + [None] * int(len(campaign_ids) * 1.5))
        channel = _RNG.choice(channels)
        order_status = _RNG.choices(statuses, weights=[0.60, 0.15, 0.10, 0.05, 0.05, 0.05], k=1)[0]

        num_items = _RNG.randint(1, 6)
        items = _RNG.sample(product_rows, min(num_items, len(product_rows)))

        for prod in items:
            qty = _RNG.randint(1, 5)
            discount = round(
                _RNG.choice([0.0, 0.0, 0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.50]), 2
            )
            unit_price = prod["unit_price"]
            total = round(qty * unit_price * (1 - discount), 2)
            cost = round(qty * prod["cost_price"], 2)
            profit = round(total - cost, 2)

            rows.append({
                "sale_id": sale_id,
                "order_id": order_id,
                "customer_id": cust_id,
                "product_id": prod["product_id"],
                "date_id": _date_id(order_date),
                "region_id": region_id,
                "campaign_id": campaign_id,
                "quantity": qty,
                "unit_price": unit_price,
                "discount": discount,
                "total_amount": total,
                "cost_amount": cost,
                "profit_amount": profit,
                "channel": channel,
                "order_status": order_status,
            })
            sale_id += 1

    return pl.DataFrame(rows)


def generate_fact_orders(
    customers: pl.DataFrame,
    regions: pl.DataFrame,
    fact_sales: pl.DataFrame,
) -> pl.DataFrame:
    """
    Generate order-level fact rows aggregated from fact_sales.
    """
    # Aggregate sales to order level
    sales_agg = fact_sales.group_by("order_id").agg(
        [
            pl.max("customer_id").alias("customer_id"),
            pl.max("date_id").alias("date_id"),
            pl.max("region_id").alias("region_id"),
            pl.sum("total_amount").alias("order_total"),
            pl.sum("quantity").alias("item_count"),
        ]
    ).to_dicts()

    rows = []
    # For simplicity, we generate order facts for a subset using synthetic data
    # that aligns with the sales data grain
    order_ids = set(fact_sales["order_id"].to_list())

    for order_id in sorted(order_ids):
        # Find matching aggregated data
        match = [s for s in sales_agg if s["order_id"] == order_id]
        if not match:
            continue
        m = match[0]

        shipping = round(_RNG.uniform(0, 25.99), 2)
        tax_rate = _RNG.uniform(0.05, 0.12)
        tax = round(m["order_total"] * tax_rate, 2)
        fulfillment = _RNG.randint(1, 14)

        rows.append({
            "order_id": order_id,
            "customer_id": m["customer_id"],
            "date_id": m["date_id"],
            "region_id": m["region_id"],
            "order_total": round(m["order_total"], 2),
            "shipping_cost": shipping,
            "tax_amount": tax,
            "item_count": m["item_count"],
            "fulfillment_days": fulfillment,
            "is_completed": _RNG.choices([True, False], weights=[0.85, 0.15], k=1)[0],
        })

    return pl.DataFrame(rows)


def generate_fact_marketing(
    campaigns: pl.DataFrame,
    regions: pl.DataFrame,
) -> pl.DataFrame:
    """
    Generate daily campaign performance data.
    One row per campaign per region per day of active campaign.
    """
    rows = []
    marketing_id = 1

    for camp in campaigns.to_dicts():
        campaign_days = (camp["end_date"] - camp["start_date"]).days
        if campaign_days <= 0:
            continue

        for day_offset in range(campaign_days):
            day = camp["start_date"] + datetime.timedelta(days=day_offset)
            if day > END_DATE:
                break

            for region_id in _RNG.sample(regions["region_id"].to_list(), _RNG.randint(1, 5)):
                impressions = _RNG.randint(100, 50000)
                ctr = _RNG.uniform(0.005, 0.08)
                clicks = max(1, int(impressions * ctr))
                cpc = _RNG.uniform(0.25, 8.00)
                spend = round(clicks * cpc, 2)
                cvr = _RNG.uniform(0.01, 0.12)
                conversions = max(0, int(clicks * cvr))
                attributed_revenue = round(
                    conversions * _RNG.uniform(25.0, 200.0), 2
                )

                rows.append({
                    "marketing_id": marketing_id,
                    "campaign_id": camp["campaign_id"],
                    "date_id": _date_id(day),
                    "region_id": region_id,
                    "impressions": impressions,
                    "clicks": clicks,
                    "spend": spend,
                    "conversions": conversions,
                    "revenue_attributed": attributed_revenue,
                    "source": camp["channel"],
                })
                marketing_id += 1

    return pl.DataFrame(rows)


# ---------------------------------------------------------------------------
# Summary & Export
# ---------------------------------------------------------------------------

def print_summary(label: str, df: pl.DataFrame):
    """Print summary statistics for a DataFrame."""
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")
    print(f"  Rows:      {df.height:>8,}")
    print(f"  Columns:   {df.width:>8}")
    print(f"  Size:      {df.estimated_size('mb'):>8.2f} MB")
    print(f"  Schema:")
    for col in df.columns:
        dtype = df[col].dtype
        nulls = df[col].null_count()
        print(f"    {col:25s}  {str(dtype):15s}  nulls={nulls}")
    print()


def export_csv(df: pl.DataFrame, path: str, name: str):
    """Export DataFrame to CSV."""
    os.makedirs(path, exist_ok=True)
    filepath = os.path.join(path, f"{name}.csv")
    df.write_csv(filepath)
    print(f"    ✓ {name}.csv  ({df.height:,} rows → {filepath})")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Generate realistic e-commerce data for the Enterprise DW"
    )
    parser.add_argument(
        "--seed", type=int, default=42,
        help="Random seed for reproducibility (default: 42)"
    )
    parser.add_argument(
        "--output", type=str, default=None,
        help="Output directory for CSV files (default: print only)"
    )
    args = parser.parse_args()

    reseed(args.seed)
    print(f"  Seed: {args.seed}")
    print(f"  Date range: {START_DATE} to {END_DATE}")
    print()

    # ---- Generate all datasets ----
    print("Generating regions...")
    regions = generate_regions()

    print("Generating customers...")
    customers = generate_customers(regions)

    print("Generating products...")
    products = generate_products()

    print("Generating campaigns...")
    campaigns = generate_campaigns()

    print("Generating fact_sales (50K orders → ~120K sale lines)...")
    fact_sales = generate_fact_sales(customers, products, regions, campaigns)

    print("Generating fact_orders (order-level aggregation)...")
    fact_orders = generate_fact_orders(customers, regions, fact_sales)

    print("Generating fact_marketing (daily campaign performance)...")
    fact_marketing = generate_fact_marketing(campaigns, regions)

    # ---- Summary ----
    print_summary("dim_region", regions)
    print_summary("dim_customer", customers)
    print_summary("dim_product", products)
    print_summary("dim_campaign", campaigns)
    print_summary("fact_sales", fact_sales)
    print_summary("fact_orders", fact_orders)
    print_summary("fact_marketing", fact_marketing)

    # ---- Export ----
    if args.output:
        print(f"\n  Exporting to: {args.output}")
        export_csv(regions, args.output, "dim_region")
        export_csv(customers, args.output, "dim_customer")
        export_csv(products, args.output, "dim_product")
        export_csv(campaigns, args.output, "dim_campaign")
        export_csv(fact_sales, args.output, "fact_sales")
        export_csv(fact_orders, args.output, "fact_orders")
        export_csv(fact_marketing, args.output, "fact_marketing")
        print(f"\n  ✓ All CSV files exported to {args.output}")

    print("\n  Done.")


if __name__ == "__main__":
    main()
