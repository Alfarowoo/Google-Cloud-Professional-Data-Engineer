-- ============================================================================
-- dim_campaign — Marketing Campaign Dimension
-- ============================================================================
-- DESIGN DECISIONS:
--   • No partitioning: Campaign dimension is small (<1K campaigns/year).
--     Partitioning by campaign_id or date adds complexity without benefit.
--   • campaign_type classification: Enables pre-filtered campaign analysis
--     by business goal (acquisition, retention, brand awareness, seasonal).
--   • Channel as campaign attribute: Each campaign targets one primary
--     channel. Cross-channel attribution is handled in fact_marketing.
--   • SCD Type 1 (overwrite): Campaign attributes like budget and dates
--     are updated in place. Historical campaign attribute tracking is
--     managed through the marketing fact if needed.
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.dim_campaign`
(
    campaign_id     INT64       NOT NULL,  -- PK
    campaign_name   STRING      NOT NULL,
    campaign_type   STRING      NOT NULL,  -- acquisition, retention, brand, seasonal
    channel         STRING      NOT NULL,  -- Primary channel
    start_date      DATE        NOT NULL,
    end_date        DATE        NOT NULL,
    budget          DECIMAL     NOT NULL,
    is_active       BOOL        NOT NULL,
    -- Metadata
    ingested_at     TIMESTAMP   DEFAULT CURRENT_TIMESTAMP()
)
CLUSTER BY campaign_type, channel
OPTIONS (
    description = "Campaign dimension — marketing campaigns with type/channel taxonomy"
);

-- ============================================================================
-- Clustering Rationale
-- ============================================================================
-- CLUSTER BY campaign_type, channel:
--   Marketing analysts frequently slice by campaign type and channel.
--   Budget allocation and ROI queries also group by these attributes.
--   Cost: Full scan of 2K campaigns → ~200 KB, ~$0.000001 per query.
-- ============================================================================
