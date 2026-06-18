-- ============================================================================
-- dim_customer — Customer Dimension with SCD Type 2
-- ============================================================================
-- DESIGN DECISIONS:
--   • SCD Type 2: Preserves full history of customer attribute changes.
--     Every change creates a new row with valid_from / valid_to timestamps.
--   • PARTITION BY RANGE_BUCKET(customer_sk, 0, 500000, 1000000, …):
--     Distributes rows across 10 partitions by surrogate key range.
--     This enables partition pruning when scanning by customer_sk range
--     while keeping each partition manageable (~15% of total rows).
--     10 partitions × 100K each → supports up to 1M customer versions.
--   • CLUSTER BY is_current, tier:
--     — is_current: Most queries filter for active customers (is_current = TRUE).
--       Clustering collocates active vs historical rows, massively reducing scan.
--     — tier: Analytics queries frequently GROUP BY or filter by customer tier
--       for segmentation. Clustering by tier after is_current enables
--       tier-level partition elimination within the active subset.
--   • customer_sk (surrogate key) vs customer_id (natural key):
--     Surrogate key decouples the DW from source system IDs, allowing
--     SCD tracking without primary key conflicts.
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.dim_customer`
(
    customer_sk     INT64       NOT NULL,  -- Surrogate key (PK)
    customer_id     INT64       NOT NULL,  -- Natural key from source system
    name            STRING      NOT NULL,
    email           STRING      NOT NULL,
    tier            STRING      NOT NULL,  -- bronze, silver, gold, platinum
    region_id       INT64       NOT NULL,  -- FK → dim_region
    signup_date     DATE        NOT NULL,
    is_active       BOOL        NOT NULL,
    valid_from      TIMESTAMP   NOT NULL,  -- Row became active
    valid_to        TIMESTAMP,             -- Row expired (NULL if current)
    is_current      BOOL        NOT NULL,  -- TRUE = active version
    version         INT64       NOT NULL,  -- Monotonically increasing per customer_id
    -- Metadata columns (Enterprise best practice)
    ingested_at     TIMESTAMP   DEFAULT CURRENT_TIMESTAMP(),
    ingested_by     STRING      DEFAULT SESSION_USER()
)
PARTITION BY RANGE_BUCKET(customer_sk, 0, 100000, 200000, 300000, 400000,
                                          500000, 600000, 700000, 800000,
                                          900000, 1000000)
CLUSTER BY is_current, tier
OPTIONS (
    description = "Customer dimension — SCD Type 2 with history tracking"
);

-- ============================================================================
-- Partition & Cluster Rationale
-- ============================================================================
-- Partitioning:
--   RANGE_BUCKET on customer_sk with 10 buckets (0–100K, 100K–200K, …)
--   ensures even distribution. Each partition handles ~10% of rows.
--   Queries filtering by exact customer_sk prune to 1 partition.
--
-- Clustering:
--   is_current (BOOL): Active vs historical rows have very different
--   access patterns. ~90% of queries filter for current customers only.
--   tier (STRING): Second-level clustering for segmentation queries
--   (e.g., "all gold customers who signed up in 2024").
--
-- Cost Estimate:
--   Full scan of 500K rows: ~50 MB, ~$0.0025 per query.
--   With pruning: active gold customers → ~5 MB, ~$0.00025 per query.
-- ============================================================================
