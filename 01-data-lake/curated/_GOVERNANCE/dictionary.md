# Enterprise Data Lake -- Business Glossary

> Layer: Curated (Gold)
> Last updated: 2026-06-18 11:31:59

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
| master_record_id | Utf8 | Surrogate key for the SCD record (format: CUST-{id}-v{version}) |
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
