"""Build data/reach.csv from a DuckDB copy of bigquery-public-data.thelook_ecommerce.

  python build_data.py /path/to/thelook.duckdb

The DuckDB copy is made by golden-mayor's load_data.py (github.com/bassamcz/golden-mayor).
reach.csv is committed, so nobody needs BigQuery or DuckDB to run the eval; this only regenerates it.

Grain: surface (the page type a session reached) x segment (traffic source, plus "all").
  weekly_sessions  sessions that reached the surface, per week, over 52 weeks
  conversion       share of those sessions with a purchase event
The home page is left out: in thelook only sessions that buy reach it (conversion 1.0).
Only reach and conversion come from thelook, Google's fictitious sample store. It holds no experiments; effects are simulated in worlds.py.
"""
import os
import sys

import duckdb

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "reach.csv")
START, END, WEEKS = "2025-12-01", "2026-11-30", 52  # 364 full days

con = duckdb.connect(sys.argv[1], read_only=True)
con.execute("SET TimeZone = 'UTC'")
con.execute(f"""
COPY (
  WITH s AS (
    SELECT session_id, ANY_VALUE(traffic_source) AS segment, MAX(event_type = 'purchase')::INT AS bought,
           MAX(event_type = 'department')::INT AS department,
           MAX(event_type = 'product')::INT AS product, MAX(event_type = 'cart')::INT AS cart
    FROM events WHERE created_at >= '{START}' AND created_at < '{END}' GROUP BY 1),
  long AS (
    UNPIVOT s ON department, product, cart INTO NAME surface VALUE reached),
  hit AS (SELECT * FROM long WHERE reached = 1)
  SELECT surface, segment, ROUND(COUNT(*) / {WEEKS}, 1) AS weekly_sessions, ROUND(AVG(bought), 4) AS conversion
  FROM hit GROUP BY ALL
  UNION ALL
  SELECT surface, 'all', ROUND(COUNT(*) / {WEEKS}, 1), ROUND(AVG(bought), 4) FROM hit GROUP BY ALL
  ORDER BY 1, 2
) TO '{OUT}' (HEADER)""")
print(open(OUT).read())
