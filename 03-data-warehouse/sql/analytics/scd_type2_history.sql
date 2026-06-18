-- ============================================================================
-- SCD Type 2 Customer History Query
-- ============================================================================
-- PURPOSE:
--   Display the full version history for a specific customer or across
--   all customers. Demonstrates SCD Type 2 tracking by showing how
--   customer attributes have changed over time.
--
-- BUSINESS VALUE:
--   • Audit customer attribute changes over time
--   • Reconstruct "as-of" customer state for point-in-time analysis
--   • Validate SCD merge procedure correctness
--   • Troubleshoot data quality issues by inspecting version chains
--
-- KEY CONCEPTS DEMONSTRATED:
--   • valid_from / valid_to timestamps for temporal accuracy
--   • is_current flag for quick active-customer filtering
--   • version incrementing per customer_id
--   • Surrogate key (customer_sk) vs natural key (customer_id)
-- ============================================================================

-- ============================================================================
-- Query 1: Full customer history for a specific customer
-- ============================================================================
SELECT
    customer_sk,
    customer_id,
    name,
    email,
    tier,
    region_id,
    is_active,
    valid_from,
    valid_to,
    is_current,
    version,
    -- Calculate how long this version was active
    CASE
        WHEN valid_to IS NULL
            THEN DATE_DIFF(CURRENT_DATE(), DATE(valid_from), DAY)
        ELSE DATE_DIFF(DATE(valid_to), DATE(valid_from), DAY)
    END AS days_active,
    -- Human-readable status
    CASE
        WHEN is_current = TRUE THEN 'Active (Current)'
        ELSE 'Historical'
    END AS row_status
FROM `your_project.your_dataset.dim_customer`
WHERE customer_id = 42  -- Replace with target customer_id
ORDER BY version DESC;

-- ============================================================================
-- Query 2: All customers with >1 version (changed attributes)
-- ============================================================================
SELECT
    customer_id,
    COUNT(*)                        AS version_count,
    MIN(version)                    AS first_version,
    MAX(version)                    AS current_version,
    MIN(DATE(valid_from))           AS first_seen,
    MAX(DATE(valid_to))             AS last_expired,
    COUNTIF(is_current = TRUE)      AS current_row_count,
    -- Comma-separated change history (tier evolution)
    STRING_AGG(
        CASE WHEN is_current = TRUE
            THEN CONCAT('v', CAST(version AS STRING), ':', tier, ' (current)')
            ELSE CONCAT('v', CAST(version AS STRING), ':', tier)
        END
        ORDER BY version, ' → '
    ) AS tier_evolution
FROM `your_project.your_dataset.dim_customer`
GROUP BY customer_id
HAVING version_count > 1
ORDER BY version_count DESC, customer_id
LIMIT 100;

-- ============================================================================
-- Query 3: Point-in-time snapshot (as-of a specific date)
-- ============================================================================
-- This is the standard SCD Type 2 pattern: join the fact to the dimension
-- version that was active AT THE TIME of the fact event.
SELECT
    fs.sale_id,
    fs.date_id,
    d.full_date,
    c.customer_id,
    c.name,
    c.tier    AS tier_at_time_of_sale,  -- Tier as it was when the sale happened
    c.version AS customer_version_at_sale,
    fs.total_amount
FROM `your_project.your_dataset.fact_sales` AS fs
INNER JOIN `your_project.your_dataset.dim_date` AS d
    ON fs.date_id = d.date_id
INNER JOIN `your_project.your_dataset.dim_customer` AS c
    ON fs.customer_id = c.customer_id
    AND TIMESTAMP(d.full_date) BETWEEN c.valid_from AND COALESCE(c.valid_to, TIMESTAMP('9999-12-31'))
WHERE fs.date_id BETWEEN 20250101 AND 20251231
  AND fs.customer_id = 42  -- Replace with target
ORDER BY fs.date_id, c.version;

-- ============================================================================
-- Cost Analysis:
--   Query 1: Single customer lookup → <1 MB (partition pruned to 1 bucket)
--   Query 2: Full dim_customer scan → ~10 MB for 500K rows
--   Query 3: fact_sales + dim_customer + dim_date → ~15 MB with pruning
--   Total: Negligible cost for occasional audit queries.
-- ============================================================================
