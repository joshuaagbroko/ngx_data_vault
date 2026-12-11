#!/usr/bin/env python3
"""
05d_tests.py

Read-only. Four tests.

1. Are the 5,000 rows for NB and CILEASING traded sessions, or all rows
   including blank volume? If positive_volume = 5,000 the cap counts traded
   sessions. If total = 5,000 and blanks are present, the cap counts rows.

2. Largest row counts per symbol. Tells whether 5,000 is a ceiling that
   several symbols hit, or a count only these two reach.

3. 2012 onboarding. First raw date of each symbol first seen in 2012.
   A single shared first date supports a batch onboarding by the vendor.

4. May 2025. Traded-symbol counts per day, to confirm the 19 May thin day
   drives the 2025 month-end minimum.

Run from the project root:
    python scripts/05d_tests.py
"""
import duckdb

from common import DB_PATH

con = duckdb.connect(str(DB_PATH), read_only=True)
VOL = """try_cast(replace(trim("Volume"), ',', '') AS DOUBLE)"""

print("== 1. Traded sessions or all rows? (NB, CILEASING)")
for sym, total, pos, blank in con.execute(f"""
    SELECT trim("Symbol") AS sym, count(*) AS total,
           count(*) FILTER (WHERE {VOL} > 0) AS positive,
           count(*) FILTER (WHERE trim(coalesce("Volume", '')) = '') AS blank
    FROM raw_stocks
    WHERE trim("Symbol") IN ('NB', 'CILEASING')
    GROUP BY 1 ORDER BY 1
""").fetchall():
    print(f"  {sym:<10} total={total}  positive={pos}  blank={blank}")

print("\n== 2. Largest raw row counts per symbol")
for sym, n in con.execute("""
    SELECT trim("Symbol"), count(*) AS n
    FROM raw_stocks GROUP BY 1 ORDER BY n DESC LIMIT 10
""").fetchall():
    print(f"  {sym:<12} {n}")

print("\n== 3. Symbols first seen in 2012, by first raw date (top 10)")
for d, n in con.execute("""
    WITH f AS (
        SELECT trim("Symbol") AS sym, min("Date") AS first_d
        FROM raw_stocks GROUP BY 1
    )
    SELECT first_d, count(*) AS symbols
    FROM f WHERE substr(first_d, 1, 4) = '2012'
    GROUP BY 1 ORDER BY 2 DESC LIMIT 10
""").fetchall():
    print(f"  {d}  {n}")
spread = con.execute("""
    WITH f AS (
        SELECT trim("Symbol") AS sym, min("Date") AS first_d
        FROM raw_stocks GROUP BY 1
    )
    SELECT count(DISTINCT first_d) FROM f WHERE substr(first_d, 1, 4) = '2012'
""").fetchone()[0]
print(f"  distinct first dates among 2012 entrants: {spread}")

print("\n== 4. Traded symbols per day, late April to May 2025")
for d, n in con.execute("""
    SELECT trade_date, count(*) AS traded
    FROM prices_daily
    WHERE traded AND trade_date >= DATE '2025-04-20'
    GROUP BY 1 ORDER BY 1
""").fetchall():
    print(f"  {d}  {n}")

con.close()