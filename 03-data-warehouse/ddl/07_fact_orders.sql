-- ============================================================================
-- fact_orders — Order Fact Table (Order Grain)
-- ============================================================================
-- DESIGN DECISIONS:
--   • Grain: One row per order (header level).
--     Complementary to fact_sales which has line-item grain.
--     fact_orders provides order-level metrics (shipping, tax, fulfillment).
--   • PARTITION BY date_id: Same strategy as fact_sales.
--     Enables cross-fact queries joining on date_id without cross-partition scans.
--   • CLUSTER BY is_completed, region_id:
--     — is_completed: Funnel analysis often filters for completed vs abandoned.
--     — region_id: Geo-based order analysis is a common reporting dimension.
--   • fulfillment_days: Pre-calculated date difference for delivery SLA tracking.
--     Negative values indicate pre-orders or backorders.
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.fact_orders`
(
    order_id        INT64       NOT NULL,  -- PK (order grain)
    customer_id     INT64       NOT NULL,  -- FK → dim_customer
    date_id         INT64       NOT NULL,  -- FK → dim_date (order date)
    region_id       INT64       NOT NULL,  -- FK → dim_region
    order_total     DECIMAL     NOT NULL,  -- Total order value
    shipping_cost   DECIMAL     NOT NULL,
    tax_amount      DECIMAL     NOT NULL,
    item_count      INT64       NOT NULL,  -- Number of distinct items in order
    fulfillment_days INT64     NOT NULL,  -- Days from order to delivery
    is_completed    BOOL        NOT NULL,
    -- Metadata
    ingested_at     TIMESTAMP   DEFAULT CURRENT_TIMESTAMP()
)
PARTITION BY date_id
CLUSTER BY is_completed, region_id
OPTIONS (
    description = "Order fact table — header-level order metrics and fulfillment tracking"
    , partition_expiration_days = 3650
);

-- ============================================================================
-- Partition & Cluster Rationale
-- ============================================================================
-- Partitioning: Same date_id strategy as fact_sales for JOIN compatibility.
-- Clustering: is_completed first (boolean filter), region_id second (geo slice).
-- Cost: ~10% of fact_sales size (~50 MB full scan for 500K orders).
-- ============================================================================
