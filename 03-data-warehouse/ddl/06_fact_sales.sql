-- ============================================================================
-- fact_sales — Sales Fact Table (Transaction Grain)
-- ============================================================================
-- DESIGN DECISIONS:
--   • Grain: One row per individual sale line item.
--     If an order has 3 products → 3 rows in fact_sales.
--   • PARTITION BY date_id (YYYYMMDD INT):
--     All sales queries filter by date range.
--     BigQuery's integer-range partitioning prunes whole partitions
--     at the storage layer, dramatically reducing scanned bytes.
--     Daily partitioning supports up to ~3,650 partitions (10 years).
--   • CLUSTER BY channel, order_status:
--     — channel: Sales comparisons across online/store/partner channels
--       are the most common cross-section after date.
--     — order_status: Filtering for completed/returned/pending orders
--       is a frequent WHERE clause. Clustering collocates same-status rows.
--   • Derived metrics (total_amount, profit_amount):
--     Pre-calculated at insert time to avoid repeated computation.
--     total_amount = quantity * unit_price * (1 - discount)
--     profit_amount = total_amount - cost_amount
--   • campaign_id nullable: Not all sales are attributed to campaigns.
--     NULL = organic / non-attributed sale.
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.fact_sales`
(
    sale_id         INT64       NOT NULL,  -- PK (transaction-level)
    order_id        INT64       NOT NULL,  -- Degenerate dimension (order grouping)
    customer_id     INT64       NOT NULL,  -- FK → dim_customer (natural key)
    product_id      INT64       NOT NULL,  -- FK → dim_product (natural key)
    date_id         INT64       NOT NULL,  -- FK → dim_date (YYYYMMDD)
    region_id       INT64       NOT NULL,  -- FK → dim_region
    campaign_id     INT64,                  -- FK → dim_campaign (nullable)
    quantity        INT64       NOT NULL,
    unit_price      DECIMAL     NOT NULL,
    discount        DECIMAL     NOT NULL,  -- 0.00–1.00 (percentage)
    total_amount    DECIMAL     NOT NULL,  -- Pre-calculated line total
    cost_amount     DECIMAL     NOT NULL,  -- COGS for this line
    profit_amount   DECIMAL     NOT NULL,  -- total_amount - cost_amount
    channel         STRING      NOT NULL,  -- online, store, partner, catalog
    order_status    STRING      NOT NULL,  -- completed, returned, cancelled, pending
    -- Metadata
    ingested_at     TIMESTAMP   DEFAULT CURRENT_TIMESTAMP()
)
PARTITION BY date_id
CLUSTER BY channel, order_status
OPTIONS (
    description = "Sales fact table — transaction-level sales with channel attribution"
    , partition_expiration_days = 3650  -- 10-year retention
);

-- ============================================================================
-- Partition & Cluster Rationale
-- ============================================================================
-- Partitioning (date_id):
--   A 10-year sales table with ~5M rows at daily grain creates ~3,650 partitions.
--   Query for "last 30 days" prunes to 30 partitions → ~97% bytes eliminated.
--   Cost: Full scan of 5M rows → ~500 MB, ~$0.0025/query.
--   With partition pruning (30 days) → ~15 MB, ~$0.000075/query.
--
-- Clustering (channel, order_status):
--   Within a date partition, clustering sorts rows by channel and order_status.
--   A query for "online completed sales last quarter" reads only the
--   clustered blocks containing those values, not the full partition.
--   Can reduce scanned bytes by an additional 40–60% on filtered queries.
-- ============================================================================
