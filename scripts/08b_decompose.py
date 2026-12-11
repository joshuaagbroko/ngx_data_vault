#!/usr/bin/env python3
"""
08b_decompose.py

Read-only. Explains the gap between listed symbol-months and the in-universe
count, one filter at a time, in the order the filters are applied. Also
reports the monthly minimum of the in-universe count, which the 2015 start
depends on.

Run from the project root:
    python scripts/08b_decompose.py
"""
import duckdb

from common import DB_PATH

con = duckdb.connect(str(DB_PATH), read_only=True)

print("== Where symbol-months drop out, by year (first failing filter)")
print(" year  listed  no_feat  fail_zero  fail_adtv  fail_price  fail_hist  pass")
for row in con.execute("""
    SELECT year(me) AS yr,
           count(*) AS listed,
           count(*) FILTER (WHERE NOT features_ok) AS no_feat,
           count(*) FILTER (WHERE features_ok AND NOT pass_zero) AS fail_zero,
           count(*) FILTER (WHERE features_ok AND pass_zero AND NOT pass_adtv) AS fail_adtv,
           count(*) FILTER (WHERE features_ok AND pass_zero AND pass_adtv
                            AND NOT pass_price) AS fail_price,
           count(*) FILTER (WHERE features_ok AND pass_zero AND pass_adtv AND pass_price
                            AND NOT pass_hist) AS fail_hist,
           count(*) FILTER (WHERE in_universe) AS pass
    FROM features_monthly
    GROUP BY 1 ORDER BY 1
""").fetchall():
    print(" " + "  ".join(f"{v:>9}" if i else f"{v}" for i, v in enumerate(row)))

print("\n== Monthly minimum of the in-universe count, by year")
print(" year  min  median_like_avg  max")
for yr, mn, avg, mx in con.execute("""
    WITH m AS (
        SELECT me, count(*) FILTER (WHERE in_universe) AS n
        FROM features_monthly GROUP BY me
    )
    SELECT year(me), min(n), round(avg(n), 1), max(n)
    FROM m GROUP BY 1 ORDER BY 1
""").fetchall():
    flag = "  <20" if mn < 20 else ""
    print(f" {yr}  {mn:>3}  {avg:>15}  {mx:>3}{flag}")

print("\n== Months with fewer than 20 in-universe names, 2013 onward")
for me, n in con.execute("""
    WITH m AS (
        SELECT me, count(*) FILTER (WHERE in_universe) AS n
        FROM features_monthly GROUP BY me
    )
    SELECT me, n FROM m WHERE n < 20 AND me >= DATE '2013-01-01' ORDER BY me
""").fetchall():
    print(f"  {me}  {n}")

con.close()