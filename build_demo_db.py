"""Build demo/database/*.csv from a DuckDB copy of bigquery-public-data.thelook_ecommerce.

  python build_demo_db.py /path/to/thelook.duckdb

These are the tables the demo chat can query with SQL. Google's public sample store (a fictitious shop), added up per week; we changed nothing else.
Same 52 weeks and the same definitions as build_data.py.
"""
import os
import sys

import duckdb

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo", "database")
START, END = "2025-12-01", "2026-11-30"
os.makedirs(OUT, exist_ok=True)
con = duckdb.connect(sys.argv[1], read_only=True)
con.execute("SET TimeZone = 'UTC'")
con.execute(f"""COPY (
  WITH s AS (
    SELECT session_id, ANY_VALUE(traffic_source) AS traffic_source, ANY_VALUE(browser) AS browser,
           DATE '{START}' + 7 * ((MIN(created_at)::DATE - DATE '{START}') // 7)::INT AS week,
           MAX(event_type = 'purchase')::INT AS bought, MAX(event_type = 'department')::INT AS department,
           MAX(event_type = 'product')::INT AS product, MAX(event_type = 'cart')::INT AS cart
    FROM events WHERE created_at >= '{START}' AND created_at < '{END}' GROUP BY 1),
  long AS (UNPIVOT s ON department, product, cart INTO NAME page VALUE reached)
  SELECT week, page, traffic_source, browser, COUNT(*) AS sessions, SUM(bought)::INT AS sessions_with_order
  FROM long WHERE reached = 1 GROUP BY ALL ORDER BY ALL
) TO '{OUT}/weekly_funnel.csv' (HEADER)""")
con.execute(f"""COPY (
  SELECT DATE '{START}' + 7 * ((o.created_at::DATE - DATE '{START}') // 7)::INT AS week, p.category,
         COUNT(*) AS items_sold, ROUND(SUM(o.sale_price), 2) AS revenue_usd,
         COUNT(*) FILTER (o.status = 'Returned') AS items_returned
  FROM order_items o JOIN products p ON p.id = o.product_id
  WHERE o.created_at >= '{START}' AND o.created_at < '{END}' AND o.status <> 'Cancelled'
  GROUP BY ALL ORDER BY ALL
) TO '{OUT}/weekly_sales.csv' (HEADER)""")
for f in sorted(os.listdir(OUT)):
    if f.endswith(".csv"):
        print(f, con.execute(f"SELECT COUNT(*) FROM '{OUT}/{f}'").fetchall()[0][0], "rows")
