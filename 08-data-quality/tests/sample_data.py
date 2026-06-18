"""Sample DataFrames used across all tests."""

import polars as pl


def orders_df() -> pl.DataFrame:
    """Orders table with intentional quality issues."""
    return pl.DataFrame(
        {
            "order_id": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
            "customer_id": [101, 102, 103, 104, 105, 106, 107, 108, 109, 110],
            "status": [
                "shipped",
                "pending",
                "confirmed",
                "delivered",
                "cancelled",
                "invalid_status",
                "shipped",
                "pending",
                "confirmed",
                None,
            ],
            "unit_price": [10.0, 25.0, -5.0, 100.0, 0.0, 50.0, 30.0, -1.0, 200.0, 15.0],
            "quantity": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
            "email": [
                "alice@example.com",
                "bob@example.com",
                "charlie@example.com",
                "david@example.com",
                "eve@example.com",
                "not-an-email",
                "frank@example.com",
                "grace@example.com",
                "missing-at.com",
                "henry@example.com",
            ],
            "margin": [
                0.5,
                0.3,
                -0.2,
                0.1,
                0.0,
                0.95,
                0.5,
                0.3,
                0.2,
                0.1,
            ],
            "order_date": [
                "2023-01-15",
                "2023-02-20",
                "2023-03-10",
                "2019-12-01",
                "2023-05-05",
                "2023-06-15",
                "2023-07-20",
                "2023-08-25",
                "2023-09-30",
                "2023-10-10",
            ],
            "customer_name": [
                "Alice",
                "Bob",
                "Charlie",
                "David",
                "Eve",
                "Frank",
                "Grace",
                "",
                "Ivan",
                "Henry",
            ],
            "phone": [
                "+1-555-0100",
                "+44-20-7946-0958",
                "+1-555-0102",
                "+1-555-0103",
                "+1-555-0104",
                "+1-555-0105",
                "123",
                "+1-555-0107",
                "+1-555-0108",
                "+1-555-0109",
            ],
            "discount": [
                0.0,
                0.1,
                0.5,
                0.0,
                1.0,
                0.0,
                1.5,
                0.2,
                0.0,
                0.1,
            ],
            "sku": [
                "ABC-1234",
                "DEF-5678",
                "XYZ-9012",
                "GHI-3456",
                "JKL-7890",
                "MN-0123",
                "PQR-4567",
                "STU-8901",
                "VWX-2345",
                "YZ-6789",
            ],
        }
    )


def customers_df() -> pl.DataFrame:
    """Customers table (reference data)."""
    return pl.DataFrame(
        {
            "customer_id": [101, 102, 103, 104, 105, 999, 888],
            "name": [
                "Alice Corp",
                "Bob Inc",
                "Charlie LLC",
                "David Co",
                "Eve Enterprises",
                "Orphan Inc",
                "Ghost Corp",
            ],
        }
    )


def clean_df() -> pl.DataFrame:
    """A fully clean DataFrame with no quality issues."""
    return pl.DataFrame(
        {
            "id": [1, 2, 3],
            "name": ["Alpha", "Beta", "Gamma"],
            "value": [100.0, 200.0, 300.0],
            "active": [True, True, True],
        }
    )


def schema_drift_previous() -> pl.DataFrame:
    """Schema snapshot representing the previous schema state."""
    return pl.DataFrame(
        {
            "order_id": [1],
            "customer_id": [101],
            "status": ["shipped"],
            "unit_price": [10.0],
        }
    )
