#!/usr/bin/env python3
"""
05e_universe.py

Read-only. Three checks on the universe.

1. For symbols first appearing in 2012: is the company listed before 2012
   (history gap in the vendor file) or in 2012 (real listing)?
2. Symbols on the current company list but absent from the stock file.
3. Delisted symbols in the file: those whose company is not on the current
   list. Expected to be zero.

Run from the project root:
    python scripts/05e_universe.py
"""
import duckdb

from common import DB_PATH

con = duckdb.connect(str(DB_PATH), read_only=True)

CTE = """
    WITH f AS (
        SELECT trim("Symbol") AS sym,
               min("Date") AS first_raw,
               max("Date") AS last_raw
        FROM raw_stocks GROUP BY 1
    ),
    c AS (
        SELECT trim("Symbol") AS sym,
               trim("CompanyName") AS name,
               try_cast(substr(trim("DateListed"), 1, 10) AS DATE) AS listed
        FROM raw_company
    )
"""

print("== 1. Symbols first seen in 2012: listing date vs first raw date")
rows = con.execute(CTE + """
    SELECT f.sym, f.first_raw, c.listed, c.name
    FROM f LEFT JOIN c USING (sym)
    WHERE substr(f.first_raw, 1, 4) = '2012'
    ORDER BY c.listed NULLS LAST
""").fetchall()
pre = sum(1 for r in rows if r[2] is not None and r[2].year < 2012)
post = sum(1 for r in rows if r[2] is not None and r[2].year >= 2012)
nulls = sum(1 for r in rows if r[2] is None)
print(f"  entrants: {len(rows)}")
print(f"  listed before 2012 (history gap): {pre}")
print(f"  listed in 2012 or later (real listing): {post}")
print(f"  no listing date in company file: {nulls}")
for sym, first, listed, name in rows[:10]:
    print(f"    {sym:<12} first_raw={first}  listed={listed}  {name or ''}")

print("\n== 2. On current company list, absent from stock file")
for sym, name, listed in con.execute(CTE + """
    SELECT c.sym, c.name, c.listed
    FROM c WHERE c.sym NOT IN (SELECT sym FROM f)
    ORDER BY c.sym
""").fetchall():
    print(f"  {sym:<12} listed={listed}  {name}")

print("\n== 3. Stock-file symbols not on the current company list")
rows = con.execute(CTE + """
    SELECT f.sym, f.first_raw, f.last_raw
    FROM f WHERE f.sym NOT IN (SELECT sym FROM c)
    ORDER BY f.sym
""").fetchall()
print(f"  count: {len(rows)}   (a delisted firm would appear here)")
for sym, first, last in rows:
    print(f"  {sym:<12} {first} to {last}")

con.close()