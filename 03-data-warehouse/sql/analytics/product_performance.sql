-- ============================================================================
-- Product Performance by Category
-- ============================================================================
-- PURPOSE:
--   Analyze product sales performance at category and subcategory level.
--   Provides revenue, margin, and volume metrics for inventory and
--   merchandising decisions.
--
-- BUSINESS VALUE:
--   • Identify top-performing categories by revenue and margin
--   • Detect underperforming subcategories for discontinuation
--   • Monitor discount depth by category (margin pressure)
--   • Track product breadth (unique SKUs sold vs. offered)
--
-- QUERY OPTIMIZATION:
--   • dim_product clustered by category → efficient GROUP BY
--   • fact_sales partition range (last 12 months) + order_status filter
--   • Aggregation done at fact level before dimension join
-- ============================================================================

WITH product_sales AS (
    SELECT
        fs.product_id,
        SUM(fs.quantity)                AS units_sold,
        COUNT(DISTINCT fs.order_id)     AS order_count,
        COUNT(DISTINCT fs.customer_id)  AS customer_count,
        ROUND(SUM(fs.total_amount), 2)  AS total_revenue,
        ROUND(SUM(fs.cost_amount), 2)   AS total_cost,
        ROUND(SUM(fs.profit_amount), 2) AS total_profit,
        ROUND(AVG(fs.discount), 4)      AS avg_discount
    FROM `your_project.your_dataset.fact_sales` AS fs
    WHERE fs.date_id BETWEEN 20250101 AND 20251231
      AND fs.order_status = 'completed'
    GROUP BY fs.product_id
)
SELECT
    p.category,
    p.subcategory,
    COUNT(DISTINCT p.product_sk)                    AS total_products,
    COUNT(DISTINCT ps.product_id)                   AS products_with_sales,
    ROUND(
        SAFE_DIVIDE(
            COUNT(DISTINCT ps.product_id),
            COUNT(DISTINCT p.product_sk)
        ) * 100, 1
    ) AS sell_through_rate_pct,
    COALESCE(SUM(ps.units_sold), 0)                 AS total_units_sold,
    COALESCE(SUM(ps.order_count), 0)                AS total_orders,
    COALESCE(SUM(ps.customer_count), 0)             AS total_customers,
    COALESCE(SUM(ps.total_revenue), 0)              AS total_revenue,
    COALESCE(SUM(ps.total_profit), 0)               AS total_profit,
    -- Margin analysis
    ROUND(
        SAFE_DIVIDE(
            COALESCE(SUM(ps.total_profit), 0),
            COALESCE(SUM(ps.total_revenue), 1)
        ) * 100, 2
    ) AS margin_pct,
    COALESCE(ROUND(AVG(ps.avg_discount), 4), 0)     AS avg_discount_rate,
    -- Revenue per product
    ROUND(
        SAFE_DIVIDE(
            COALESCE(SUM(ps.total_revenue), 0),
            COUNT(DISTINCT ps.product_id)
        ), 2
    ) AS avg_revenue_per_product,
    -- Units per order
    ROUND(
        SAFE_DIVIDE(
            COALESCE(SUM(ps.units_sold), 0),
            COALESCE(SUM(ps.order_count), 1)
        ), 2
    ) AS units_per_order
FROM `your_project.your_dataset.dim_product` AS p
LEFT JOIN product_sales AS ps
    ON p.product_id = ps.product_id
WHERE p.is_active = TRUE
GROUP BY p.category, p.subcategory
ORDER BY total_revenue DESC, p.category;

-- ============================================================================
-- Cost Analysis:
--   dim_product: <1 MB for 500 products (negligible)
--   fact_sales: ~15 MB for 12 months with partition pruning
--   Total: ~15–20 MB, ~$0.0001/query
-- ============================================================================
