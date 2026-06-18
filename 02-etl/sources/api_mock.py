"""Mock REST API for E-commerce data.

Provides mock endpoints for:
  - /api/orders       - Order data with date range filtering
  - /api/customers    - Customer data with updated_since filtering
  - /api/products     - Product catalog
  - /api/events       - Web events with pagination
  - /api/health       - Health check

Features: pagination, simulated latency (100-500ms), 5% random errors, rate limiting.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Optional

from faker import Faker
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ERROR_RATE = 0.05  # 5% random failure rate
MIN_LATENCY = 0.1  # seconds
MAX_LATENCY = 0.5  # seconds
RATE_LIMIT_WINDOW = 60  # seconds
RATE_LIMIT_MAX_REQUESTS = 100  # max requests per window per IP

fake = Faker()
Faker.seed(42)
random.seed(42)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("api_mock")

# ---------------------------------------------------------------------------
# Data Generation
# ---------------------------------------------------------------------------


def _random_datetime(start: date, end: date) -> str:
    """Generate a random ISO 8601 datetime string between start and end dates."""
    delta = (end - start).days
    if delta <= 0:
        dt = datetime.combine(start, datetime.min.time())
    else:
        days_offset = random.randint(0, delta)
        seconds_offset = random.randint(0, 86400)
        dt = datetime.combine(start, datetime.min.time()) + timedelta(
            days=days_offset, seconds=seconds_offset
        )
    return dt.isoformat()


def _generate_products(count: int = 50) -> list[dict[str, Any]]:
    """Generate a product catalog."""
    categories = {
        "Electronics": ["Smartphones", "Laptops", "Tablets", "Accessories", "Audio"],
        "Clothing": ["Men's", "Women's", "Kids'", "Sportswear", "Accessories"],
        "Home & Garden": ["Furniture", "Kitchen", "Decor", "Garden", "Tools"],
        "Books": ["Fiction", "Non-Fiction", "Educational", "Comics", "Magazines"],
        "Sports": ["Fitness", "Outdoor", "Team Sports", "Swimming", "Cycling"],
    }
    products: list[dict[str, Any]] = []
    for pid in range(1, count + 1):
        category = random.choice(list(categories.keys()))
        subcategory = random.choice(categories[category])
        wholesale = round(random.uniform(1.0, 600.0), 2)
        retail = round(wholesale * random.uniform(1.2, 2.5), 2)
        products.append(
            {
                "product_id": pid,
                "name": fake.unique.word().title() + " " + fake.word().title(),
                "category": category,
                "subcategory": subcategory,
                "unit_price": retail,
                "cost_price": wholesale,
                "supplier_id": random.randint(1, 20),
            }
        )
    return products


def _generate_customers(count: int = 200) -> list[dict[str, Any]]:
    """Generate customer records."""
    tiers = ["bronze", "silver", "gold", "platinum"]
    customers: list[dict[str, Any]] = []
    for cid in range(101, 101 + count):
        signup = fake.date_between(start_date="-2y", end_date="today")
        customers.append(
            {
                "customer_id": cid,
                "name": fake.name(),
                "email": fake.email(),
                "signup_date": signup.isoformat(),
                "tier": random.choices(tiers, weights=[0.4, 0.3, 0.2, 0.1])[0],
                "region_id": random.randint(1, 10),
                "is_active": random.random() > 0.15,
            }
        )
    return customers


def _generate_orders(
    customers: list[dict[str, Any]],
    products: list[dict[str, Any]],
    count: int = 500,
) -> list[dict[str, Any]]:
    """Generate order line-item records referencing existing customers and products."""
    statuses = ["pending", "shipped", "delivered", "cancelled"]
    payments = ["credit_card", "debit_card", "paypal", "wire_transfer"]
    channels = ["web", "mobile", "in_store"]
    start = date(2026, 1, 1)
    end = date.today()
    orders: list[dict[str, Any]] = []
    for oid in range(1001, 1001 + count):
        customer = random.choice(customers)
        product = random.choice(products)
        qty = random.randint(1, 10)
        unit_price = product["unit_price"]
        total = round(qty * unit_price, 2)
        orders.append(
            {
                "order_id": oid,
                "customer_id": customer["customer_id"],
                "product_id": product["product_id"],
                "quantity": qty,
                "unit_price": unit_price,
                "total_amount": total,
                "order_date": _random_datetime(start, end),
                "status": random.choice(statuses),
                "payment_method": random.choice(payments),
                "channel": random.choice(channels),
            }
        )
    return orders


def _generate_events(
    customers: list[dict[str, Any]],
    count: int = 2000,
) -> list[dict[str, Any]]:
    """Generate web event records."""
    event_types = ["page_view", "search", "add_to_cart", "purchase", "login", "logout"]
    devices = ["desktop", "mobile", "tablet"]
    pages = [
        "/", "/products", "/cart", "/checkout", "/account",
        "/products/electronics", "/products/clothing", "/search",
        "/categories", "/promotions", "/help", "/about",
    ]
    start = date(2026, 1, 1)
    end = date.today()
    events: list[dict[str, Any]] = []
    for eid in range(1, count + 1):
        events.append(
            {
                "event_id": eid,
                "customer_id": random.choice(customers)["customer_id"],
                "event_type": random.choice(event_types),
                "page_url": random.choice(pages),
                "timestamp": _random_datetime(start, end),
                "session_id": fake.uuid4(),
                "device": random.choice(devices),
            }
        )
    return events


# ---------------------------------------------------------------------------
# Generate seed data at module load
# ---------------------------------------------------------------------------

PRODUCTS = _generate_products()
CUSTOMERS = _generate_customers()
ORDERS = _generate_orders(CUSTOMERS, PRODUCTS)
EVENTS = _generate_events(CUSTOMERS)

log.info(
    "Seed data loaded: %d products, %d customers, %d orders, %d events",
    len(PRODUCTS),
    len(CUSTOMERS),
    len(ORDERS),
    len(EVENTS),
)

# ---------------------------------------------------------------------------
# Rate Limiter
# ---------------------------------------------------------------------------


class RateLimiter:
    """Sliding-window rate limiter per client IP."""

    def __init__(self, max_requests: int = RATE_LIMIT_MAX_REQUESTS, window: int = RATE_LIMIT_WINDOW) -> None:
        self.max_requests = max_requests
        self.window = window
        self._buckets: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, client_ip: str) -> bool:
        now = time.time()
        cutoff = now - self.window
        self._buckets[client_ip] = [t for t in self._buckets[client_ip] if t > cutoff]
        if len(self._buckets[client_ip]) >= self.max_requests:
            return False
        self._buckets[client_ip].append(now)
        return True


rate_limiter = RateLimiter()

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------


class LatencyAndErrorMiddleware(BaseHTTPMiddleware):
    """Inject simulated latency and random errors."""

    async def dispatch(self, request: Request, call_next: Any) -> JSONResponse:
        # Rate limiting check
        client_ip = request.client.host if request.client else "unknown"
        if not rate_limiter.is_allowed(client_ip):
            return JSONResponse(
                status_code=429,
                content={"error": "rate_limit_exceeded", "message": "Too many requests. Try again later."},
            )

        # Simulate latency (skip for health check)
        if request.url.path != "/api/health":
            latency = random.uniform(MIN_LATENCY, MAX_LATENCY)
            await asyncio.sleep(latency)

        # Simulate random server error (skip for health check)
        if request.url.path != "/api/health" and random.random() < ERROR_RATE:
            log.warning("Simulated 500 error for %s %s", request.method, request.url.path)
            return JSONResponse(
                status_code=500,
                content={"error": "internal_server_error", "message": "An unexpected error occurred. Please retry."},
            )

        response = await call_next(request)
        return response


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="E-Commerce Data API Mock",
    version="1.0.0",
    description="Mock REST API serving e-commerce data for the Enterprise ETL Pipeline.",
)

app.add_middleware(LatencyAndErrorMiddleware)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _paginate(
    items: list[dict[str, Any]],
    limit: int,
    offset: int,
) -> dict[str, Any]:
    """Apply pagination and return a page plus metadata."""
    total = len(items)
    page = items[offset : offset + limit]
    return {
        "data": page,
        "pagination": {
            "total": total,
            "limit": limit,
            "offset": offset,
            "returned": len(page),
            "has_more": (offset + limit) < total,
        },
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    """Health check endpoint."""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "1.0.0",
        "uptime_seconds": 0,
    }


@app.get("/api/orders")
async def get_orders(
    date_from: Optional[str] = Query(None, description="Start date (ISO 8601)"),
    date_to: Optional[str] = Query(None, description="End date (ISO 8601)"),
    limit: int = Query(100, ge=1, le=1000, description="Page size"),
    offset: int = Query(0, ge=0, description="Page offset"),
) -> dict[str, Any]:
    """Return order data with optional date range filter."""
    filtered = ORDERS
    if date_from:
        filtered = [o for o in filtered if o["order_date"] >= date_from]
    if date_to:
        filtered = [o for o in filtered if o["order_date"] <= date_to]
    return _paginate(filtered, limit, offset)


@app.get("/api/customers")
async def get_customers(
    updated_since: Optional[str] = Query(None, description="Only customers updated after this timestamp"),
    limit: int = Query(100, ge=1, le=1000, description="Page size"),
    offset: int = Query(0, ge=0, description="Page offset"),
) -> dict[str, Any]:
    """Return customer data with optional updated_since filter."""
    filtered = CUSTOMERS
    if updated_since:
        filtered = [c for c in filtered if c["signup_date"] >= updated_since]
    return _paginate(filtered, limit, offset)


@app.get("/api/products")
async def get_products(
    category: Optional[str] = Query(None, description="Filter by category"),
    limit: int = Query(50, ge=1, le=200, description="Page size"),
    offset: int = Query(0, ge=0, description="Page offset"),
) -> dict[str, Any]:
    """Return product catalog with optional category filter."""
    filtered = PRODUCTS
    if category:
        filtered = [p for p in filtered if p["category"].lower() == category.lower()]
    return _paginate(filtered, limit, offset)


@app.get("/api/events")
async def get_events(
    event_type: Optional[str] = Query(None, description="Filter by event type"),
    limit: int = Query(100, ge=1, le=1000, description="Page size"),
    offset: int = Query(0, ge=0, description="Page offset"),
) -> dict[str, Any]:
    """Return web events with optional type filter and pagination."""
    filtered = EVENTS
    if event_type:
        filtered = [e for e in filtered if e["event_type"] == event_type]
    return _paginate(filtered, limit, offset)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api_mock:app", host="0.0.0.0", port=8000, reload=True)
