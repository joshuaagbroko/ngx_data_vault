#!/usr/bin/env python3
"""
04c_shares_check.py

Read-only. Tests whether 'Shares Outstanding' changes over time, using the
raw text from raw_stocks (no parsing), so a parse failure cannot produce a
false constant.

Reading the output:
  - most symbols show one value: the column is a constant snapshot.
  - most symbols show several values: the earlier zero result was a
    parsing error, and 04b needs fixing.

Run from the project root:
    python scripts/04c_shares_check.py
"""
import duckdb

from common import DB_PATH

con = duckdb.connect(str(DB_PATH), read_only=True)

blank = con.execute("""
    SELECT count(*) FROM raw_stocks
    WHERE trim(coalesce("Shares Outstanding", '')) = ''
""").fetchone()[0]

summary = con.execute("""
    SELECT count(*) AS symbols,
           count(*) FILTER (WHERE n = 1) AS one_value,
           count(*) FILTER (WHERE n > 1) AS several_values
    FROM (
        SELECT trim("Symbol") AS sym,
               count(DISTINCT trim("Shares Outstanding")) AS n
        FROM raw_stocks
        WHERE trim(coalesce("Shares Outstanding", '')) <> ''
        GROUP BY 1
    )
""").fetchone()

print(f"Blank Shares Outstanding rows: {blank:,}")
print(f"Symbols: {summary[0]}   one value: {summary[1]}   several values: {summary[2]}")

for sym in ("UCAP", "AFRINSURE"):
    rows = con.execute(f"""
        SELECT substr("Date", 1, 4) AS yr,
               count(DISTINCT trim("Shares Outstanding")) AS distinct_values,
               min(trim("Shares Outstanding")) AS value
        FROM raw_stocks
        WHERE trim("Symbol") = '{sym}'
        GROUP BY 1 ORDER BY 1
    """).fetchall()
    print(f"\n{sym} by year (Date is ISO in the stock file):")
    for yr, n, v in rows:
        print(f"  {yr}  distinct={n}  value={v}")

con.close()