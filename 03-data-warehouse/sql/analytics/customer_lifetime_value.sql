-- ============================================================================
-- Customer Lifetime Value (CLTV) by Tier
-- ============================================================================
-- PURPOSE:
--   Compute CLTV metrics segmented by customer tier. Helps marketing and
--   product teams understand revenue contribution per segment and identify
--   high-value customer cohorts for retention programs.
--
-- BUSINESS VALUE:
--   • Identify which customer tiers drive disproportionate revenue
--   • Calculate average revenue per customer for LTV modeling
--   • Compare order frequency across tiers (engagement)
--   • Determine discount sensitivity by tier
--
-- METHODOLOGY:
--   • CLTV = sum of all completed sales total_amount per customer
--   • Uses SCD Type 2 current customer version (is_current = TRUE)
--   • Only completed orders included (excludes returns/cancellations)
--
-- QUERY OPTIMIZATION:
--   • dim_customer clustering on is_current, tier → reads only active rows
--   • fact_sales date_id partition pruning (last 2 years)
--   • Cost estimate: ~50 MB for 2 years with clustering pruning
-- ============================================================================

WITH customer_revenue AS (
    SELECT
        c.customer_id,
        c.tier,
        c.signup_date,
        c.region_id,
        COUNT(DISTINCT fs.order_id)     AS total_orders,
        ROUND(SUM(fs.total_amount), 2)  AS total_revenue,
        ROUND(AVG(fs.total_amount), 2)  AS avg_order_value,
        ROUND(SUM(fs.profit_amount), 2) AS total_profit,
        ROUND(AVG(fs.discount), 4)      AS avg_discount_rate,
        COUNT(DISTINCT fs.product_id)   AS unique_products_purchased,
        -- Days since first purchase (approximated from signup)
        DATE_DIFF(CURRENT_DATE(), c.signup_date, DAY) AS customer_tenure_days
    FROM `your_project.your_dataset.dim_customer` AS c
    INNER JOIN `your_project.your_dataset.fact_sales` AS fs
        ON c.customer_id = fs.customer_id
        AND fs.date_id BETWEEN 20240101 AND 20251231
        AND fs.order_status = 'completed'
    WHERE c.is_current = TRUE
    GROUP BY c.customer_id, c.tier, c.signup_date, c.region_id
)
SELECT
    cr.tier,
    COUNT(cr.customer_id)                                   AS customer_count,
    ROUND(AVG(cr.total_revenue), 2)                         AS avg_cltv,
    ROUND(PERCENTILE_CONT(cr.total_revenue, 0.5) OVER (), 2) AS median_cltv,
    ROUND(AVG(cr.total_orders), 2)                          AS avg_orders_per_customer,
    ROUND(AVG(cr.avg_order_value), 2)                       AS avg_aov,
    ROUND(AVG(cr.total_profit), 2)                          AS avg_profit_per_customer,
    ROUND(AVG(cr.avg_discount_rate), 4)                     AS avg_discount_rate,
    ROUND(AVG(cr.unique_products_purchased), 1)             AS avg_product_breadth,
    ROUND(AVG(cr.customer_tenure_days), 0)                  AS avg_tenure_days,
    -- Revenue concentration (% of total)
    ROUND(
        SAFE_DIVIDE(
            SUM(cr.total_revenue),
            SUM(SUM(cr.total_revenue)) OVER ()
        ) * 100, 2
    ) AS revenue_share_pct
FROM customer_revenue AS cr
GROUP BY cr.tier
ORDER BY
    CASE cr.tier
        WHEN 'platinum' THEN 1
        WHEN 'gold'     THEN 2
        WHEN 'silver'   THEN 3
        WHEN 'bronze'   THEN 4
        ELSE 5
    END;

-- ============================================================================
-- Cost Analysis:
--   dim_customer: ~10 MB for 500K rows (with clustering on is_current → ~8 MB)
--   fact_sales: ~15 MB per year × 2 years = ~30 MB
--   Total estimate: ~40 MB per query execution at $5/TB → ~$0.0002/query
-- ============================================================================
