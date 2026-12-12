#!/usr/bin/env python3
"""
09b_inspect_rates.py

Read-only. Four checks on the market leg.

1. What the raw bill file contains for each gap month, as stored.
2. Every month from 2006 to 2025 with no Treasury Bill row.
3. The two zero-rate rows, by month.
4. The five lowest and highest forward market returns in the window, with
   index levels, and the December 2014 and January 2015 levels.

Run from the project root:
    python scripts/09b_inspect_rates.py
"""
import duckdb

from common import DB_PATH, date_sql

DATE_MM = date_sql('"Period"', "M/D/Y")
DATE_ASI = date_sql('"Date"', "D/M/Y")
GAP_MONTHS = ["2017-11-01", "2017-12-01", "2018-11-01", "2018-12-01",
              "2025-03-01", "2025-04-01"]

con = duckdb.connect(str(DB_PATH), read_only=True)

print("== 1. Raw Treasury Bill rows for the gap months, as stored")
for m in GAP_MONTHS:
    rows = con.execute(f"""
        SELECT "Period", trim("Value") FROM raw_money_market
        WHERE trim("Indicator") = 'Treasury Bill Rate'
          AND CAST(date_trunc('month', {DATE_MM}) AS DATE) = DATE '{m}'
    """).fetchall()
    print(f"  {m[:7]}: {rows if rows else 'NO ROWS'}")

print("\n== 2. Months with no Treasury Bill row, 2006 to 2025")
missing = con.execute(f"""
    WITH g AS (
        SELECT CAST(x AS DATE) AS m
        FROM generate_series(DATE '2006-01-01', DATE '2025-05-01',
                             INTERVAL 1 MONTH) t(x)
    ),
    have AS (
        SELECT DISTINCT CAST(date_trunc('month', {DATE_MM}) AS DATE) AS m
        FROM raw_money_market
        WHERE trim("Indicator") = 'Treasury Bill Rate'
    )
    SELECT m FROM g WHERE m NOT IN (SELECT m FROM have) ORDER BY m
""").fetchall()
print(f"  {len(missing)} months: " + ", ".join(str(m)[:7] for (m,) in missing))

print("\n== 3. Zero Treasury Bill rows")
for m, v in con.execute(f"""
    SELECT CAST(date_trunc('month', {DATE_MM}) AS DATE), trim("Value")
    FROM raw_money_market
    WHERE trim("Indicator") = 'Treasury Bill Rate'
      AND try_cast(trim("Value") AS DOUBLE) = 0
    ORDER BY 1
""").fetchall():
    print(f"  {m}  value={v!r}")

print("\n== 4. Forward market return extremes in the window")
for label, order in (("lowest", "ASC"), ("highest", "DESC")):
    print(f"  {label}:")
    for me, fwd in con.execute(f"""
        SELECT me, round(mkt_fwd, 4)
        FROM mkt_monthly
        WHERE me BETWEEN DATE '2015-01-01' AND DATE '2025-03-31'
          AND mkt_fwd IS NOT NULL
        ORDER BY mkt_fwd {order} LIMIT 5
    """).fetchall():
        print(f"    {me}  fwd={fwd}")

print("\n== Index levels around January 2015 (raw text, parsed)")
for d, px in con.execute(f"""
    SELECT {DATE_ASI} AS d, trim("Price")
    FROM raw_indices
    WHERE "Index Name" = 'NSE ALL SHARE'
      AND {DATE_ASI} BETWEEN DATE '2014-12-20' AND DATE '2015-02-05'
    ORDER BY d
""").fetchall():
    print(f"  {d}  {px}")

con.close()