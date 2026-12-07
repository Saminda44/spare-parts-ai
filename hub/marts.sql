-- KPI marts on the published gold tables and the feature tables (DuckDB SQL).
-- hub/marts.py registers: orders, stock, dealers, unit_sales, forecast, segments,
-- part_types, buffers, order_proposal, uio, quality.

-- Demand lines only: returned lines are not demand.
CREATE OR REPLACE VIEW demand AS
SELECT
    Material,
    CAST(REPLACE(CAST(Order_Quantity_Item AS VARCHAR), ',', '') AS DOUBLE)     AS ordered,
    CAST(REPLACE(CAST(Confirmed_Quantity_Item AS VARCHAR), ',', '') AS DOUBLE) AS confirmed,
    CAST(Net_Price AS DOUBLE)                                                   AS price,
    "Sold-to_Party"                                                             AS dealer,
    Province,
    DATE_TRUNC('month', CAST(Document_Date AS DATE))                            AS month
FROM orders
WHERE Sales_Type IN ('Sale', 'Credit', 'Cash');

-- 1. Fulfilment by month: what dealers ordered, what was confirmed, what was lost.
CREATE OR REPLACE TABLE mart_fulfilment_monthly AS
SELECT
    month,
    SUM(ordered)                                   AS units_ordered,
    SUM(confirmed)                                 AS units_confirmed,
    SUM(ordered - confirmed)                       AS units_lost,
    ROUND(SUM(confirmed) / NULLIF(SUM(ordered), 0), 4) AS fill_rate,
    ROUND(SUM((ordered - confirmed) * price), 2)   AS lost_value
FROM demand
GROUP BY month
ORDER BY month;

-- 2. Dealer performance, last 12 months, with a rank within each province.
CREATE OR REPLACE TABLE mart_dealer_performance AS
WITH recent AS (
    SELECT * FROM demand WHERE month > (SELECT MAX(month) FROM demand) - INTERVAL 12 MONTH
), per_dealer AS (
    SELECT
        r.dealer,
        COALESCE(d.Dealer_Name, 'unknown dealer')   AS dealer_name,
        COALESCE(d.Province, 'unknown')             AS province,
        COUNT(*)                                    AS order_lines,
        ROUND(SUM(r.ordered * r.price), 2)          AS ordered_value,
        ROUND(SUM(r.confirmed) / NULLIF(SUM(r.ordered), 0), 4) AS fill_rate,
        ROUND(SUM((r.ordered - r.confirmed) * r.price), 2)     AS lost_value
    FROM recent r
    LEFT JOIN dealers d ON d.Dealer_Code = r.dealer
    GROUP BY 1, 2, 3
)
SELECT *, RANK() OVER (PARTITION BY province ORDER BY ordered_value DESC) AS rank_in_province
FROM per_dealer
ORDER BY ordered_value DESC;

-- 3. Parts losing the most value to unfilled orders, last 12 months, with their segment and type.
CREATE OR REPLACE TABLE mart_lost_sales_parts AS
SELECT
    dm.Material,
    s.Material_description                          AS description,
    seg.abc, seg.xyz, seg.fsn,
    pt.part_type,
    SUM(dm.ordered - dm.confirmed)                  AS units_lost,
    ROUND(SUM((dm.ordered - dm.confirmed) * dm.price), 2) AS lost_value
FROM demand dm
LEFT JOIN stock s       ON s.Material = dm.Material
LEFT JOIN segments seg  ON seg.part = dm.Material
LEFT JOIN part_types pt ON pt.Material = dm.Material
WHERE dm.month > (SELECT MAX(month) FROM demand) - INTERVAL 12 MONTH
GROUP BY 1, 2, 3, 4, 5, 6
HAVING SUM(dm.ordered - dm.confirmed) > 0
ORDER BY lost_value DESC;

-- 4. ABC x XYZ: parts and annual demand value per cell.
CREATE OR REPLACE TABLE mart_abc_xyz AS
WITH value AS (
    SELECT Material, SUM(ordered * price) AS value_12m
    FROM demand
    WHERE month > (SELECT MAX(month) FROM demand) - INTERVAL 12 MONTH
    GROUP BY Material
)
SELECT seg.abc, seg.xyz, COUNT(*) AS parts, ROUND(SUM(COALESCE(v.value_12m, 0)), 2) AS value_12m
FROM segments seg
LEFT JOIN value v ON v.Material = seg.part
WHERE seg.fsn <> 'N'
GROUP BY ALL
ORDER BY seg.abc, seg.xyz;

-- 5. This month's order proposal by part type and ABC class.
CREATE OR REPLACE TABLE mart_order_plan AS
SELECT
    COALESCE(pt.part_type, 'unclassified') AS part_type,
    b.abc,
    COUNT(*)                               AS parts,
    SUM(CASE WHEN op.order_qty > 0 THEN 1 ELSE 0 END) AS parts_to_order,
    SUM(op.order_qty)                      AS units,
    ROUND(SUM(op.order_value), 2)          AS order_value
FROM order_proposal op
JOIN buffers b           ON b.part = op.part
LEFT JOIN part_types pt  ON pt.Material = op.part
GROUP BY ALL
ORDER BY order_value DESC;

-- 6. Bikes on the road by age (base survival scenario, today).
CREATE OR REPLACE TABLE mart_fleet_by_age AS
SELECT age, family, uio
FROM uio
WHERE scenario = 'base' AND "when" = 'now'
ORDER BY age, family;

-- 7. Data quality: every gold-layer check from the pipeline's last run.
CREATE OR REPLACE TABLE mart_quality AS
SELECT "table", "check", severity, passed, failed_rows, total_rows
FROM quality
ORDER BY passed, severity, "table";
