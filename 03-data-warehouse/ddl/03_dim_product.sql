-- ============================================================================
-- dim_product — Product Dimension
-- ============================================================================
-- DESIGN DECISIONS:
--   • No partitioning: Product dimension is typically small (<10K rows).
--     Partitioning overhead exceeds any benefit at this size.
--   • product_sk surrogate key: Decouples from source system product_id.
--     Even if products rarely change, the SK provides a stable FK target.
--   • No SCD Type 2: Product attributes (name, category) change infrequently
--     and the business requirement doesn't track historical product changes.
--     If needed later, add valid_from/valid_to columns and toggle is_current.
--   • supplier_id retained as business key: Enables future supplier dimension.
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.dim_product`
(
    product_sk      INT64       NOT NULL,  -- Surrogate key (PK)
    product_id      INT64       NOT NULL,  -- Natural key from source
    name            STRING      NOT NULL,
    category        STRING      NOT NULL,  -- e.g. Electronics, Apparel, Home
    subcategory     STRING      NOT NULL,  -- e.g. Laptops, T-Shirts, Furniture
    unit_price      DECIMAL     NOT NULL,
    cost_price      DECIMAL     NOT NULL,
    supplier_id     INT64       NOT NULL,  -- Business key → future dim_supplier
    is_active       BOOL        NOT NULL,
    -- Metadata
    ingested_at     TIMESTAMP   DEFAULT CURRENT_TIMESTAMP()
)
CLUSTER BY category, is_active
OPTIONS (
    description = "Product dimension — categories, pricing, supplier reference"
);

-- ============================================================================
-- Clustering Rationale
-- ============================================================================
-- CLUSTER BY category, is_active:
--   Most analytic queries aggregate sales by product category.
--   Active/inactive filtering is common for inventory planning.
--   Cost: Full scan of 10K rows → ~1 MB, ~$0.000005 per query.
-- ============================================================================
