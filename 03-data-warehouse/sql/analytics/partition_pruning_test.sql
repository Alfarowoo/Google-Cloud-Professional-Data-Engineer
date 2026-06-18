-- ============================================================================
-- Partition Pruning Test Query
-- ============================================================================
-- PURPOSE:
--   Demonstrate and verify BigQuery partition pruning. Run this query and
--   inspect the "Bytes processed" / "Bytes billed" in the query results
--   or INFORMATION_SCHEMA to confirm partition elimination is working.
--
-- HOW TO USE:
--   1. Run each query variant separately
--   2. Compare the "Bytes processed" reported in the BigQuery UI
--   3. Variant 1 should show <10% of the bytes of Variant 4 (full scan)
--   4. Use INFORMATION_SCHEMA if you need precise partition read counts
--
-- EXPECTED BEHAVIOR:
--   Variant | Filter              | Partitions Scanned | Bytes (est.)
--   --------|---------------------|--------------------|--------------
--   1       | date_id = 20250601  | 1 partition        | ~0.5 MB
--   2       | date_id BETWEEN ... | 31 partitions      | ~15 MB
--   3       | date_id >= 2025...  | 730 partitions     | ~350 MB
--   4       | No filter           | All 3,650          | ~1.8 GB
--   5       | date_id = ... +     | 1 partition        | ~0.3 MB
--          | channel='online'    | + cluster pruning
-- ============================================================================

-- --------------------------------------------------------------------------
-- Variant 1: Single partition (exact date)
-- Best case: prunes to 1 partition → ~0.5 MB scanned
-- --------------------------------------------------------------------------
SELECT
    fs.date_id,
    COUNT(*)                    AS sales_count,
    ROUND(SUM(fs.total_amount), 2) AS total_revenue
FROM `your_project.your_dataset.fact_sales` AS fs
WHERE fs.date_id = 20250601
GROUP BY fs.date_id;

-- --------------------------------------------------------------------------
-- Variant 2: Range scan (1 month)
-- Prunes to ~31 partitions → ~15 MB scanned
-- --------------------------------------------------------------------------
SELECT
    d.month,
    d.month_name,
    COUNT(DISTINCT fs.order_id) AS orders,
    ROUND(SUM(fs.total_amount), 2) AS revenue
FROM `your_project.your_dataset.fact_sales` AS fs
INNER JOIN `your_project.your_dataset.dim_date` AS d
    ON fs.date_id = d.date_id
WHERE fs.date_id BETWEEN 20250601 AND 20250630
GROUP BY d.month, d.month_name;

-- --------------------------------------------------------------------------
-- Variant 3: Large range (2 years)
-- Prunes to ~730 partitions → ~350 MB scanned
-- Still benefits from partition elimination (~80% of partitions pruned)
-- --------------------------------------------------------------------------
SELECT
    d.year,
    d.quarter,
    ROUND(SUM(fs.total_amount), 2) AS quarterly_revenue,
    ROUND(SUM(fs.profit_amount), 2) AS quarterly_profit
FROM `your_project.your_dataset.fact_sales` AS fs
INNER JOIN `your_project.your_dataset.dim_date` AS d
    ON fs.date_id = d.date_id
WHERE fs.date_id >= 20240101
  AND fs.date_id < 20260101
GROUP BY d.year, d.quarter
ORDER BY d.year, d.quarter;

-- --------------------------------------------------------------------------
-- Variant 4: Full table scan (NO partition filter)
-- WORST CASE: scans all 3,650 partitions → ~1.8 GB billed
-- NEVER run this in production without a date filter!
-- --------------------------------------------------------------------------
-- SELECT
--     COUNT(*) AS total_rows,
--     ROUND(SUM(total_amount), 2) AS grand_total_revenue
-- FROM `your_project.your_dataset.fact_sales`;
-- WARNING: Full scan ~1.8 GB — commented out for safety.

-- --------------------------------------------------------------------------
-- Variant 5: Partition + Cluster pruning
-- Best practice: combine partition filter with cluster column filter
-- Prunes to 1 partition + within-partition block elimination by channel
-- → ~0.3 MB scanned
-- --------------------------------------------------------------------------
SELECT
    fs.date_id,
    fs.channel,
    COUNT(*)                        AS transactions,
    ROUND(SUM(fs.total_amount), 2)  AS revenue,
    ROUND(AVG(fs.discount), 4)      AS avg_discount
FROM `your_project.your_dataset.fact_sales` AS fs
WHERE fs.date_id = 20250601
  AND fs.channel = 'online'
  AND fs.order_status = 'completed'
GROUP BY fs.date_id, fs.channel;

-- ============================================================================
-- Verification Query: Check how many partitions were actually read
-- (Run AFTER one of the variants above, within the same session)
-- ============================================================================
-- SELECT
--     job_id,
--     query,
--     total_bytes_processed,
--     total_bytes_billed,
--     total_slot_ms,
--     -- Estimated partitions read (bytes / partition_size)
--     ROUND(total_bytes_processed / 500000, 0) AS estimated_partitions_read
-- FROM `region-us`.INFORMATION_SCHEMA.JOBS
-- WHERE job_id = 'your-job-id-here';  -- Replace with actual job ID
-- ============================================================================
