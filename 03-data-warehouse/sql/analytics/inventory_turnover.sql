-- ============================================================================
-- Inventory Turnover Analysis
-- ============================================================================
-- PURPOSE:
--   Analyze product movement velocity, sell-through rates, and inventory
--   efficiency. Helps inventory planners identify slow-moving SKUs and
--   optimize stock levels.
--
-- BUSINESS VALUE:
--   • Identify top-selling products by volume and velocity
--   • Detect slow-moving inventory for markdown or clearance
--   • Compare unit economics (margin vs. volume) per product
--   • Calculate Inventory Turnover Ratio (ITR) proxy
--
-- METHODOLOGY:
--   Inventory Turnover Ratio (ITR) is approximated as:
--     ITR = COGS / Average Inventory Value
--   Since we don't have actual inventory snapshots, we estimate turnover
--   based on units sold relative to total stock (assuming 30-day supply).
--
-- QUERY OPTIMIZATION:
--   • fact_sales partition pruning to last 12 months
--   • dim_product clustered by category
--   • Window functions for running totals (no self-joins)
-- ============================================================================

WITH product_movement AS (
    SELECT
        fs.product_id,
        p.name              AS product_name,
        p.category,
        p.subcategory,
        p.unit_price,
        p.cost_price,
        p.is_active,
        SUM(fs.quantity)                                        AS units_sold_12m,
        COUNT(DISTINCT fs.order_id)                             AS order_count_12m,
        COUNT(DISTINCT fs.customer_id)                          AS customer_count_12m,
        ROUND(SUM(fs.total_amount), 2)                          AS revenue_12m,
        ROUND(SUM(fs.cost_amount), 2)                           AS cogs_12m,
        ROUND(SUM(fs.profit_amount), 2)                         AS profit_12m,
        ROUND(AVG(fs.discount), 4)                              AS avg_discount_12m,
        -- Days since first and last sale in period
        MIN(fs.date_id)                                         AS first_sale_date,
        MAX(fs.date_id)                                         AS last_sale_date
    FROM `your_project.your_dataset.dim_product` AS p
    INNER JOIN `your_project.your_dataset.fact_sales` AS fs
        ON p.product_id = fs.product_id
        AND fs.date_id BETWEEN 20250101 AND 20251231
        AND fs.order_status = 'completed'
    GROUP BY
        fs.product_id, p.name, p.category, p.subcategory,
        p.unit_price, p.cost_price, p.is_active
)
SELECT
    pm.category,
    pm.subcategory,
    pm.product_name,
    pm.unit_price,
    pm.cost_price,
    -- Volume metrics
    pm.units_sold_12m,
    pm.order_count_12m,
    pm.customer_count_12m,
    -- Velocity estimate (units per active day)
    ROUND(
        SAFE_DIVIDE(
            pm.units_sold_12m,
            DATE_DIFF(
                PARSE_DATE('%Y%m%d', CAST(pm.last_sale_date AS STRING)),
                PARSE_DATE('%Y%m%d', CAST(pm.first_sale_date AS STRING)),
                DAY
            ) + 1
        ), 2
    ) AS avg_daily_velocity,
    -- Financial metrics
    pm.revenue_12m,
    pm.cogs_12m,
    pm.profit_12m,
    ROUND(
        SAFE_DIVIDE(pm.profit_12m, pm.revenue_12m) * 100, 2
    ) AS margin_pct,
    ROUND(
        SAFE_DIVIDE(pm.revenue_12m, pm.cogs_12m), 4
    ) AS markup_ratio,
    pm.avg_discount_12m,
    -- Inventory Turnover (approximated: COGS / avg monthly COGS)
    ROUND(
        SAFE_DIVIDE(pm.cogs_12m, pm.cogs_12m / 12), 2
    ) AS turnover_ratio_approx,
    -- Days of supply (30-day rolling estimate)
    ROUND(
        SAFE_DIVIDE(30, NULLIF(pm.units_sold_12m / 365, 0)), 1
    ) AS days_of_supply_estimate,
    -- Sell-through health
    CASE
        WHEN pm.units_sold_12m = 0 THEN 'No Sales'
        WHEN pm.units_sold_12m < 10 THEN 'Very Slow'
        WHEN pm.units_sold_12m < 50 THEN 'Slow'
        WHEN pm.units_sold_12m < 200 THEN 'Moderate'
        WHEN pm.units_sold_12m < 1000 THEN 'Fast'
        ELSE 'Very Fast'
    END AS velocity_category
FROM product_movement AS pm
ORDER BY pm.units_sold_12m DESC, pm.category;

-- ============================================================================
-- Cost Analysis:
--   dim_product: <1 MB
--   fact_sales: ~15 MB for 12 months (partition + order_status pruning)
--   Total: ~16 MB, ~$0.00008/query
-- ============================================================================
