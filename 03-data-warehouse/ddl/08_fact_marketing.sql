-- ============================================================================
-- fact_marketing — Marketing Fact Table (Daily Campaign-Performance Grain)
-- ============================================================================
-- DESIGN DECISIONS:
--   • Grain: One row per campaign per day per region per source.
--     Example: Google Ads campaign "Summer Sale" in AMER on 2025-07-01.
--   • PARTITION BY date_id: Marketing queries always filter by date range
--     for campaign performance reporting.
--   • CLUSTER BY source, campaign_id:
--     — source: Cross-channel performance comparison (Google Ads vs Meta vs …)
--       is the most common analytical pattern.
--     — campaign_id: Drill-down to specific campaign performance.
--   • revenue_attributed: Multi-touch attribution revenue, pre-calculated
--     from the attribution model (e.g., last-click, linear, time-decay).
--     NULL if attribution not available.
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.fact_marketing`
(
    marketing_id        INT64       NOT NULL,  -- PK
    campaign_id         INT64       NOT NULL,  -- FK → dim_campaign
    date_id             INT64       NOT NULL,  -- FK → dim_date
    region_id           INT64       NOT NULL,  -- FK → dim_region
    impressions         INT64       NOT NULL,
    clicks              INT64       NOT NULL,
    spend               DECIMAL     NOT NULL,  -- Ad spend in USD
    conversions         INT64       NOT NULL,
    revenue_attributed  DECIMAL,                -- Attributed revenue (nullable)
    source              STRING      NOT NULL,   -- Google Ads, Meta, LinkedIn, TikTok
    -- Metadata
    ingested_at         TIMESTAMP   DEFAULT CURRENT_TIMESTAMP()
)
PARTITION BY date_id
CLUSTER BY source, campaign_id
OPTIONS (
    description = "Marketing fact table — daily campaign performance by channel"
    , partition_expiration_days = 3650
);

-- ============================================================================
-- Partition & Cluster Rationale
-- ============================================================================
-- Partitioning (date_id):
--   Marketing data grows predictably (~365 rows per campaign per year).
--   Daily partitioning allows month-over-month and YoY comparison queries
--   to scan only the relevant partitions.
-- Clustering (source, campaign_id):
--   "Compare Google Ads vs Meta CPA for last quarter" → prunes to
--   2 source clusters within 90 date partitions.
--   Cost: ~10 MB per year of marketing data (~$0.00005/query full scan).
-- ============================================================================
