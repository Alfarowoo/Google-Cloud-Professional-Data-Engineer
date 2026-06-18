-- ============================================================================
-- dim_region — Geographic Region Dimension
-- ============================================================================
-- DESIGN DECISIONS:
--   • No partitioning: Tiny dimension (<100 regions). Partitioning overhead
--     is pure waste at this scale.
--   • region_id as INT PK: Simple, fast joins. No surrogate key needed
--     because regions are defined externally and rarely change.
--   • sales_territory: Roll-up grouping for regional management reporting.
--     Examples: "AMER", "EMEA", "APAC".
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.dim_region`
(
    region_id       INT64       NOT NULL,  -- PK
    region_name     STRING      NOT NULL,  -- e.g. North America, Western Europe
    country         STRING      NOT NULL,  -- e.g. United States, Germany
    sales_territory STRING      NOT NULL,  -- e.g. AMER, EMEA, APAC
    -- Metadata
    ingested_at     TIMESTAMP   DEFAULT CURRENT_TIMESTAMP()
)
OPTIONS (
    description = "Region dimension — geographic hierarchy for sales analysis"
);

-- ============================================================================
-- Cost Analysis
-- ============================================================================
-- Full scan of <100 rows: <10 KB. Effectively free.
-- No partitioning or clustering needed at this cardinality.
-- ============================================================================
