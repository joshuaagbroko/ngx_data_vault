#!/usr/bin/env python3
"""
02b_check.py

Read-only. Lists the exact dates behind each calendar vs All-Share mismatch,
the artifacts, and the 19 May 2025 rows. Writes nothing.

Run from the project root:
    python scripts/02b_check.py
"""
import duckdb

from common import DB_PATH, date_sql

DATE_STOCK = date_sql('"Date"', "ISO")
VOL = """try_cast(replace(trim("Volume"), ',', '') AS DOUBLE)"""
PX = """try_cast(replace(trim("Price"), ',', '') AS DOUBLE)"""

con = duckdb.connect(str(DB_PATH), read_only=True)

asi_lo, asi_hi = con.execute("SELECT min(d), max(d) FROM asi_dates").fetchone()

print(f"All-Share range: {asi_lo} to {asi_hi}")

print("\n1. Calendar dates inside the All-Share range, not in All-Share:")
rows = con.execute(f"""
    SELECT trade_date, n_positive, n_rows
    FROM calendar
    WHERE trade_date BETWEEN DATE '{asi_lo}' AND DATE '{asi_hi}'
      AND trade_date NOT IN (SELECT d FROM asi_dates)
    ORDER BY 1
""").fetchall()
for d, p, n in rows or [("(none)", "", "")]:
    print(f"   {d}  positive={p}  rows={n}")

print("\n2. Weekday artifacts (rows, no positive volume):")
for d, n, b in con.execute("""
    SELECT d, n_rows, n_blank FROM stock_day
    WHERE isodow(d) <= 5 AND n_positive = 0 ORDER BY d
""").fetchall():
    print(f"   {d}  rows={n}  blank={b}")

print("\n3. Positive-volume rows on 2025-05-19 (compare price with 2025-05-16):")
rows = con.execute(f"""
    WITH s AS (
        SELECT {DATE_STOCK} AS d, trim("Symbol") AS sym,
               {PX} AS px, {VOL} AS vol, "Change %" AS chg
        FROM raw_stocks
    )
    SELECT a.sym, a.px AS px_0519, a.vol AS vol_0519, a.chg AS chg_0519,
           b.px AS px_0516, b.vol AS vol_0516
    FROM s a
    LEFT JOIN s b ON b.sym = a.sym AND b.d = DATE '2025-05-16'
    WHERE a.d = DATE '2025-05-19' AND a.vol > 0
    ORDER BY a.sym
""").fetchall()
if not rows:
    print("   (none)")
for r in rows:
    print("   " + "  ".join(f"{str(v):>12}" for v in r))

print("\n4. Exceptions file row counts by type:")
for t, n in con.execute("""
    SELECT 'see qc/calendar_exceptions.csv' AS note, 0
""").fetchall():
    pass
con.close()