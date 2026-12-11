#!/usr/bin/env python3
"""
05b_checks.py

Read-only. Two checks.

1. Row counts: compares the raw file, the stock rows and the panel for the
   symbols with exactly 5,000 rows, to see whether a truncation or a
   counting bug is responsible.

2. Coverage: counts how many distinct symbols appear in the raw file in
   each year, to show whether the universe shrinks over time or only grows.

Run from the project root:
    python scripts/05b_checks.py
"""
import duckdb

from common import DB_PATH

con = duckdb.connect(str(DB_PATH), read_only=True)

print("== 1. Row counts for symbols with 5,000 panel rows")
rows = con.execute("""
    SELECT trim("Symbol") AS sym, count(*) AS raw_rows,
           min("Date") AS first_raw, max("Date") AS last_raw
    FROM raw_stocks
    WHERE trim("Symbol") IN ('NB', 'CILEASING')
    GROUP BY 1 ORDER BY 1
""").fetchall()
for sym, n, first, last in rows:
    print(f"  {sym:<10} raw_rows={n:<6} first={first}  last={last}")

panel = con.execute("""
    SELECT sym, count(*) FILTER (WHERE has_row) AS panel_rows,
           min(trade_date), max(trade_date)
    FROM prices_daily
    WHERE sym IN ('NB', 'CILEASING')
    GROUP BY 1 ORDER BY 1
""").fetchall()
for sym, n, first, last in panel:
    print(f"  {sym:<10} panel_rows={n:<6} first={first}  last={last}")

print("\n  Lines in the raw CSV that start with each symbol (text check):")
print("    run:  grep -c '^NB,' 'data/raw/NGX Stocks 2000 - 2025.csv'")
print("    run:  grep -c '^CILEASING,' 'data/raw/NGX Stocks 2000 - 2025.csv'")

print("\n== 2. Distinct symbols with at least one row, by year")
for yr, n in con.execute("""
    SELECT substr("Date", 1, 4) AS yr, count(DISTINCT trim("Symbol")) AS symbols
    FROM raw_stocks
    GROUP BY 1 ORDER BY 1
""").fetchall():
    print(f"  {yr}  {n}")

con.close()