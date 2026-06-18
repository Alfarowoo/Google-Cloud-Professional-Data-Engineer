# Data Warehouse Architecture — BigQuery

> **Document**: 03_data_warehouse.md
> **Purpose**: Star schema design, SCD Type 2 patterns, partitioning & clustering strategy, and query optimization for BigQuery.

---

## A. Star Schema Design

```mermaid
erDiagram
    FACT_SALES {
        sales_id STRING PK
        order_date DATE FK
        customer_id STRING FK
        product_id STRING FK
        store_id STRING FK
        promotion_id STRING FK
        quantity INT64
        unit_price NUMERIC
        discount_amount NUMERIC
        total_amount NUMERIC
        cost_amount NUMERIC
        created_at TIMESTAMP
    }

    FACT_ORDERS {
        order_id STRING PK
        customer_id STRING FK
        order_date DATE FK
        store_id STRING FK
        status STRING
        total_amount NUMERIC
        shipping_cost NUMERIC
        payment_method STRING
        created_at TIMESTAMP
    }

    FACT_MARKETING {
        campaign_id STRING PK
        customer_id STRING FK
        channel STRING
        impressions INT64
        clicks INT64
        conversions INT64
        spend NUMERIC
        revenue_attributed NUMERIC
        date DATE FK
    }

    DIM_CUSTOMER {
        customer_sk STRING PK
        customer_id STRING BK
        first_name STRING
        last_name STRING
        email STRING
        phone STRING
        address STRING
        city STRING
        state STRING
        zip STRING
        segment STRING
        acquisition_channel STRING
        valid_from DATE
        valid_to DATE
        is_current BOOL
    }

    DIM_PRODUCT {
        product_sk STRING PK
        product_id STRING BK
        product_name STRING
        category STRING
        subcategory STRING
        brand STRING
        supplier_id STRING
        unit_cost NUMERIC
        unit_price NUMERIC
        is_active BOOL
        valid_from DATE
        valid_to DATE
        is_current BOOL
    }

    DIM_DATE {
        date_sk DATE PK
        full_date DATE
        day_of_week STRING
        day_of_month INT64
        week_of_year INT64
        month INT64
        month_name STRING
        quarter INT64
        year INT64
        is_weekend BOOL
        is_holiday BOOL
    }

    DIM_STORE {
        store_sk STRING PK
        store_id STRING BK
        store_name STRING
        region STRING
        country STRING
        store_type STRING
        open_date DATE
        valid_from DATE
        valid_to DATE
        is_current BOOL
    }

    DIM_PROMOTION {
        promotion_sk STRING PK
        promotion_id STRING BK
        promotion_name STRING
        discount_pct NUMERIC
        promotion_type STRING
        start_date DATE
        end_date DATE
        valid_from DATE
        valid_to DATE
        is_current BOOL
    }

    FACT_SALES ||--|| DIM_CUSTOMER : "customer_id"
    FACT_SALES ||--|| DIM_PRODUCT : "product_id"
    FACT_SALES ||--|| DIM_DATE : "order_date"
    FACT_SALES ||--|| DIM_STORE : "store_id"
    FACT_SALES ||--|| DIM_PROMOTION : "promotion_id"

    FACT_ORDERS ||--|| DIM_CUSTOMER : "customer_id"
    FACT_ORDERS ||--|| DIM_DATE : "order_date"
    FACT_ORDERS ||--|| DIM_STORE : "store_id"

    FACT_MARKETING ||--|| DIM_CUSTOMER : "customer_id"
    FACT_MARKETING ||--|| DIM_DATE : "date"
```

### Fact Tables Overview

| Fact Table | Grain | Row Estimate (monthly) | Primary Dimensions | Measures |
|-----------|-------|----------------------|-------------------|----------|
| **fact_sales** | One row per line item | 50 million | Customer, Product, Date, Store, Promotion | qty, price, discount, cost |
| **fact_orders** | One row per order | 10 million | Customer, Date, Store | total, shipping, payment |
| **fact_marketing** | One row per campaign per day per channel | 500,000 | Customer, Date, Channel | impressions, clicks, conversions, spend |

### Dimension Table Key Design

| Dimension | Surrogate Key | Business Key | SCD Type | Approx Rows |
|-----------|--------------|-------------|----------|-------------|
| **dim_customer** | `customer_sk` (UUID) | `customer_id` (source system) | Type 2 | 5 million |
| **dim_product** | `product_sk` (UUID) | `product_id` (source system) | Type 2 | 100,000 |
| **dim_date** | `date_sk` (DATE) | `full_date` (DATE) | Type 0 (static) | 10 years (~3,650) |
| **dim_store** | `store_sk` (UUID) | `store_id` (source system) | Type 2 | 500 |
| **dim_promotion** | `promotion_sk` (UUID) | `promotion_id` (source system) | Type 2 | 2,000 |

---

## B. Slowly Changing Dimension Type 2

SCD Type 2 tracks full history by creating a new row whenever an attribute changes, with `valid_from`, `valid_to`, and `is_current` markers.

```mermaid
flowchart LR
    subgraph Source["Source System"]
        CUST_SRC[Customer Record\nID: 123\nName: Alice\nCity: NYC]
    end

    subgraph DWH["Dimension Table"]
        subgraph Row1["Version 1"]
            R1_SK[SK: CUST-123-V1\nBK: 123\nName: Alice\nCity: NYC\nValid: 2023-01-01 to 2024-06-15\nCurrent: false]
        end
        subgraph Row2["Version 2 (Current)"]
            R2_SK[SK: CUST-123-V2\nBK: 123\nName: Alice\nCity: BOS\nValid: 2024-06-15 to 9999-12-31\nCurrent: true]
        end
    end

    subgraph Fact["Fact Table"]
        FACT_2023[Sales 2023\nFK: CUST-123-V1]
        FACT_2024[Sales 2024\nFK: CUST-123-V2]
    end

    CUST_SRC -->|"UPDATE city = 'BOS'"| Row2
    Row1-->|Closed 2024-06-15| Row2
    FACT_2023 -->|Points to V1| Row1
    FACT_2024 -->|Points to V2| Row2

    style Source fill:#f5f5f5,color:#000,stroke:#666
    style DWH fill:#e3f2fd,color:#000,stroke:#1a73e8
    style Row1 fill:#ffcdd2,color:#000,stroke:#b71c1c
    style Row2 fill:#c8e6c9,color:#000,stroke:#1b5e20
    style Fact fill:#fff3e0,color:#000,stroke:#e65100
```

### SCD Type 2 — Implementation in BigQuery

```sql
-- Step 1: Expire current records that changed
UPDATE `dw.dim_customer`
SET valid_to = DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY),
    is_current = FALSE
WHERE is_current = TRUE
  AND customer_id IN (
    SELECT customer_id
    FROM `staging.customers_updates`
  );

-- Step 2: Insert new versions
INSERT INTO `dw.dim_customer`
(customer_sk, customer_id, first_name, last_name, email,
 city, segment, valid_from, valid_to, is_current)
SELECT
  GENERATE_UUID(),
  customer_id,
  first_name, last_name, email, city, segment,
  CURRENT_DATE(),
  DATE('9999-12-31'),
  TRUE
FROM `staging.customers_updates`;
```

---

## C. Partitioning & Clustering Strategy

```mermaid
flowchart TB
    subgraph Physical["BigQuery Physical Storage"]
        subgraph Table_Sales["fact_sales (4 TB)"]
            PART_2024[Partition: order_date\n2024-01-01]
            PART_2024_02[Partition: order_date\n2024-02-01]
            PART_2024_03[Partition: order_date\n2024-03-01]
            PART_OTHER[...]
        end

        subgraph WithinPartition["Within Each Partition"]
            CLUST_KEYS["Clustered by:\nstore_id, customer_id\n~64 clusters per partition"]
            BLOCKS["Storage Blocks\n(Colocation via clustering)"]
        end
    end

    subgraph QueryExample["Query: Sales by store in 2024-Q1"]
        Q[SELECT store_id, SUM(total_amount)\nFROM fact_sales\nWHERE order_date BETWEEN '2024-01-01' AND '2024-03-31'\n  AND store_id = 'STORE-42']
        Q -->|"1️⃣ Prunes to 3 partitions\n(out of 36)"| PART_2024
        Q -->|"2️⃣ Scans 1 cluster\n(out of 64)"| CLUST_KEYS
        Q -->|"3️⃣ Reads ~12 GB\ninstead of 4 TB"| RESULT[Result: 99.7% reduction]
    end

    style Physical fill:#e8f0fe,color:#000,stroke:#1a73e8
    style WithinPartition fill:#e3f2fd,color:#000,stroke:#0d47a1
    style QueryExample fill:#e8f5e9,color:#000,stroke:#34a853
    style RESULT fill:#fce4ec,color:#000,stroke:#b71c1c
```

### Partitioning & Clustering Configuration

| Table | Partition Column | Partition Type | Partition Expiration | Cluster Columns | Estimated Rows |
|-------|-----------------|----------------|---------------------|-----------------|----------------|
| `fact_sales` | `order_date` | Daily | 365 days (sliding) | `store_id`, `customer_id` | 600M / year |
| `fact_orders` | `order_date` | Monthly | 730 days | `store_id`, `status` | 120M / year |
| `fact_marketing` | `date` | Monthly | 730 days | `channel`, `campaign_id` | 6M / year |
| `dim_customer` | `valid_from` | Yearly | None (history) | `segment`, `is_current` | 5M |
| `dim_product` | `valid_from` | Yearly | None (history) | `category`, `is_active` | 100K |

### Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Daily partitioning for fact_sales** | High-volume table; daily partitions enable time-bounded queries to scan minimal data |
| **Monthly for fact_orders and fact_marketing** | Lower volume; monthly granularity avoids too many small partitions |
| **Yearly for dimensions** | Dimensions change infrequently; yearly partitions prevent partition explosion |
| **Clustering by store + customer in sales** | Queries commonly filter by store and join by customer; clustering colocates related rows |
| **Clustering within partition, not across** | BigQuery clustering is per-partition; adding more cluster columns reduces colocation benefits |

---

## D. Query Optimization Patterns

### 1. Prune Before Join

```sql
-- ❌ BAD: Joins full tables, then filters
SELECT c.segment, SUM(s.total_amount)
FROM dw.fact_sales s
JOIN dw.dim_customer c ON s.customer_id = c.customer_id
WHERE s.order_date >= '2024-01-01'
  AND c.is_current = TRUE
GROUP BY c.segment;

-- ✅ GOOD: Prune dimensions first, then join
WITH active_customers AS (
  SELECT customer_sk, segment
  FROM dw.dim_customer
  WHERE is_current = TRUE
)
SELECT ac.segment, SUM(s.total_amount)
FROM dw.fact_sales s
JOIN active_customers ac ON s.customer_sk = ac.customer_sk
WHERE s.order_date >= '2024-01-01'
GROUP BY ac.segment;
```

### 2. Use Materialized Views for Aggregations

```sql
-- Create materialized view for common aggregation
CREATE MATERIALIZED VIEW dw.sales_daily_mv AS
SELECT
  order_date,
  store_id,
  product_id,
  COUNT(*) AS transaction_count,
  SUM(quantity) AS total_units,
  SUM(total_amount) AS revenue
FROM dw.fact_sales
GROUP BY 1, 2, 3;

-- BigQuery automatically routes matching queries to the MV
-- No manual refresh needed
```

### 3. Slot-Efficient Patterns

| Pattern | Impact | Technique |
|---------|--------|-----------|
| Avoid `SELECT *` | Reduces shuffle | Select only needed columns |
| Use `APPROX_COUNT_DISTINCT` | 10x faster for unique counts | HyperLogLog++ algorithm |
| Avoid self-joins in same table | Double slot consumption | Use window functions (`LAG`, `SUM OVER`) |
| Set `max_bytes_billed` | Prevents runaway costs | `SET @@max_bytes_billed = 1099511627776;` (1 TB) |
| Use `WHERE` before `HAVING` | Reduces data scanned | Filter early, aggregate late |

---

## E. Cost Analysis

### BigQuery Pricing Model (On-Demand)

| Component | Cost | Monthly Estimate (50 TB processed) |
|-----------|------|-----------------------------------|
| **Query** | $5.00 / TB processed | $250 |
| **Storage** | $0.02 / GB / month (active) | $100 (5 TB) |
| **Storage** | $0.01 / GB / month (long-term) | $25 (5 TB > 90 days) |
| **Streaming inserts** | $0.05 / 200 MB | ~$50 |
| **Total** | — | ~$425 |

### Cost Comparison: On-Demand vs. Slots

| Scenario | Monthly Spend | Notes |
|----------|--------------|-------|
| **On-demand only** | ~$425 | Simple, no commitment, but unpredictable |
| **100 flex slots (flat-rate)** | ~$2,000 | Predictable, no query-byte cost |
| **Hybrid: 100 baseline + on-demand spillover** | ~$1,200 + spillover | Best of both — baseline for ETL, on-demand for ad-hoc |
| **300 annual commitment** | ~$15,000/yr ($1,250/mo) | Best for sustained usage > 200 TB of slot time |

### Recommendation

> **Start with on-demand** for the first 3 months. Establish a usage baseline, then evaluate a **flex slot commitment** or **annual commitment** once monthly query costs consistently exceed $800.

---

> **Next**: [04_streaming.md](./04_streaming.md) — Streaming Architecture
