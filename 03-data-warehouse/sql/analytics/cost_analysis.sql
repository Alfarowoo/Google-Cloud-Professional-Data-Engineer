-- ============================================================================
-- Query Cost Estimation & Optimization Guide
-- ============================================================================
-- PURPOSE:
--   Provide a reference for estimating and optimizing BigQuery query costs.
--   Includes a costing methodology, optimization checklist, and sample
--   cost-tracking queries using INFORMATION_SCHEMA.
--
-- BIGQUERY PRICING MODEL (as of 2026):
--   On-demand: $5.00 per TB of bytes processed ($0.005 per GB)
--   Flat-rate: Based on slot commitment (100–10,000+ slots)
--   Free tier: 1 TB per month of query processing
--
-- COST ESTIMATION FORMULA:
--   Cost = (Bytes_Processed / 1TB) × $5.00
--   Or: Cost = Bytes_Processed × 0.000000000005 (direct multiplier)
--
-- TABLE SIZE ESTIMATES (for this warehouse):
--   Table             | Rows      | Row Size | Total Size | Cost/Full Scan
--   ------------------|-----------|----------|------------|--------------
--   dim_date          | ~4,000    | ~50 B    | ~200 KB    | ~$0.000001
--   dim_customer      | ~500,000  | ~200 B   | ~100 MB    | ~$0.00050
--   dim_product       | ~500      | ~150 B   | ~75 KB     | ~$0.0000004
--   dim_region        | ~50       | ~50 B    | ~2.5 KB    | ~$0.00000001
--   dim_campaign      | ~200      | ~150 B   | ~30 KB     | ~$0.0000002
--   fact_sales        | ~5,000,000| ~100 B   | ~500 MB    | ~$0.00250
--   fact_orders       | ~500,000  | ~80 B    | ~40 MB     | ~$0.00020
--   fact_marketing    | ~200,000  | ~80 B    | ~16 MB     | ~$0.00008
-- ============================================================================

-- --------------------------------------------------------------------------
-- Query 1: Cost estimation of a specific query using INFORMATION_SCHEMA
-- --------------------------------------------------------------------------
-- Run this AFTER executing the query you want to measure, using the
-- job_id from the BigQuery UI or the script execution output.
--
-- SELECT
--     job_id,
--     creation_time,
--     query,
--     total_bytes_processed,
--     total_bytes_billed,
--     ROUND(total_bytes_processed / 1e12, 4) AS terabytes_processed,
--     ROUND(total_bytes_processed * 5e-12, 6) AS estimated_cost_usd,
--     total_slot_ms,
--     ROUND(total_slot_ms / 1000, 2) AS total_slot_seconds,
--     cache_hit,
--     statement_type
-- FROM `region-us`.INFORMATION_SCHEMA.JOBS
-- WHERE job_id = 'your-job-id-here'  -- Replace with actual job ID
-- ORDER BY creation_time DESC;

-- --------------------------------------------------------------------------
-- Query 2: Top 10 most expensive queries in the last 7 days
-- --------------------------------------------------------------------------
SELECT
    job_id,
    user_email,
    creation_time,
    query,
    total_bytes_processed,
    ROUND(total_bytes_processed * 5e-12, 6) AS estimated_cost_usd,
    total_slot_ms,
    ROUND(total_bytes_processed / 1e9, 2) AS gb_processed,
    cache_hit
FROM `region-us`.INFORMATION_SCHEMA.JOBS
WHERE creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
  AND job_type = 'QUERY'
  AND total_bytes_processed > 0
  AND state = 'DONE'
ORDER BY total_bytes_processed DESC
LIMIT 10;

-- --------------------------------------------------------------------------
-- Query 3: Cost by user (last 30 days)
-- --------------------------------------------------------------------------
SELECT
    user_email,
    COUNT(*)                            AS query_count,
    ROUND(SUM(total_bytes_processed) * 5e-12, 6) AS total_cost_usd,
    ROUND(AVG(total_bytes_processed) * 5e-12, 8) AS avg_cost_per_query_usd,
    ROUND(SUM(total_slot_ms) / 3600000, 2)       AS total_slot_hours,
    ROUND(AVG(total_slot_ms) / 1000, 2)          AS avg_slot_seconds
FROM `region-us`.INFORMATION_SCHEMA.JOBS
WHERE creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
  AND job_type = 'QUERY'
  AND state = 'DONE'
GROUP BY user_email
ORDER BY total_cost_usd DESC;

-- --------------------------------------------------------------------------
-- Query 4: Table scan analysis — which tables are most expensive?
-- --------------------------------------------------------------------------
SELECT
    referenced_tables.table_id,
    COUNT(*)                                          AS times_referenced,
    ROUND(SUM(total_bytes_processed) * 5e-12, 6)      AS total_scan_cost_usd,
    ROUND(AVG(total_bytes_processed) * 5e-12, 8)      AS avg_cost_per_query_usd
FROM `region-us`.INFORMATION_SCHEMA.JOBS,
UNNEST(referenced_tables) AS referenced_tables
WHERE creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 7 DAY)
  AND job_type = 'QUERY'
  AND state = 'DONE'
GROUP BY referenced_tables.table_id
ORDER BY total_scan_cost_usd DESC;

-- ============================================================================
-- OPTIMIZATION CHECKLIST
-- ============================================================================
-- Use this checklist to review any query before deploying:
--
-- [ ] 1. PARTITION FILTER
--     Always include a date_id / date range WHERE clause.
--     Without it, BigQuery scans ALL partitions.
--     ✓ Good: WHERE date_id BETWEEN 20250101 AND 20251231
--     ✗ Bad: (no filter)
--
-- [ ] 2. SELECT ONLY NEEDED COLUMNS
--     Avoid SELECT * on fact tables. List specific columns.
--     BigQuery is columnar — fewer columns = less data read.
--     ✓ Good: SELECT date_id, total_amount, channel
--     ✗ Bad: SELECT *
--
-- [ ] 3. FILTER EARLY, FILTER OFTEN
--     Push WHERE conditions as close to the source as possible.
--     Use WHERE in CTEs, not just in the final SELECT.
--
-- [ ] 4. AGGREGATE BEFORE JOIN
--     Reduce row count before joining dimension tables.
--     ✓ Good: CTE aggregates fact, then JOINs dim
--     ✗ Bad: JOIN fact to dim, then aggregate
--
-- [ ] 5. USE CLUSTER COLUMNS IN WHERE
--     Fact_sales: channel, order_status
--     Dim_customer: is_current, tier
--     Fact_marketing: source, campaign_id
--     Including cluster columns in WHERE enables block-level pruning.
--
-- [ ] 6. AVOID CROSS JOINS AND UNNEST OF LARGE ARRAYS
--     These can cause data explosion and slot exhaustion.
--
-- [ ] 7. USE APPROXIMATE FUNCTIONS WHEN PRECISION NOT NEEDED
--     APPROX_COUNT_DISTINCT() vs COUNT(DISTINCT ...)
--     APPROX_QUANTILES() vs PERCENTILE_CONT()
--     Can reduce memory and slot usage by 10–100x.
--
-- [ ] 8. CHECK FOR DATA SKEW
--     If a single partition or cluster block dominates,
--     consider re-partitioning or adding a hash distribution column.
--
-- [ ] 9. USE MATERIALIZED VIEWS FOR REPETITIVE AGGREGATIONS
--     CREATE MATERIALIZED VIEW daily_sales_mv AS
--     SELECT date_id, channel, COUNT(*), SUM(total_amount)
--     FROM fact_sales GROUP BY date_id, channel;
--
-- [ ] 10. MONITOR WITH INFORMATION_SCHEMA
--      Run Query 2 weekly to catch cost outliers.
-- ============================================================================
