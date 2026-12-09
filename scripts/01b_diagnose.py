#!/usr/bin/env python3
"""
01b_diagnose.py

Read-only. For each date column in SOURCES: the date patterns present,
the exact bytes of rows that fail to parse, and series whose dates run
both ways.

Run from the project root:
    python scripts/01b_diagnose.py
"""
import duckdb

from common import DB_PATH, SOURCES, date_sql

con = duckdb.connect(str(DB_PATH), read_only=True)
existing = {r[0] for r in con.execute("SHOW TABLES").fetchall()}

for src in SOURCES:
    if not src["date_col"]:
        continue
    table = f"raw_{src['kind']}"
    if table not in existing:
        print(f"\n== {table}: not loaded")
        continue

    key, dcol, fmt = src["key_col"], src["date_col"], src["date_fmt"]
    dexpr = date_sql(f'"{dcol}"', fmt)
    print(f"\n== {table}  (format {fmt})")

    patterns = con.execute(f"""
        SELECT regexp_replace("{dcol}", '[0-9]', '9', 'g') AS pattern,
               count(*) AS n
        FROM {table}
        WHERE trim(coalesce("{dcol}", '')) <> ''
        GROUP BY 1 ORDER BY n DESC LIMIT 10
    """).fetchall()
    print("  patterns (9 = digit), raw text including any hidden characters:")
    for pat, n in patterns:
        print(f"    {pat!r:<40} {n:>10,}")

    first = con.execute(f'SELECT "{dcol}" FROM {table} LIMIT 3').fetchall()
    print("  first rows, raw:")
    for (raw,) in first:
        print(f"    {raw!r}  hex={raw.encode('utf-8').hex(' ') if raw else None}")

    bad = con.execute(f"""
        SELECT "{dcol}", src_file, src_row
        FROM {table}
        WHERE {dexpr} IS NULL AND trim(coalesce("{dcol}", '')) <> ''
        LIMIT 5
    """).fetchall()
    print(f"  unparseable samples (up to 5):")
    for raw, f, row in bad:
        print(f"    line {row:>7}  {raw!r}  hex={raw.encode('utf-8').hex(' ')}")

    parsed = con.execute(f"SELECT {dexpr} FROM {table} LIMIT 3").fetchall()
    print(f"  first rows parsed as: {[str(r[0]) for r in parsed]}")

    mixed = con.execute(f"""
        WITH d AS (
            SELECT "{key}" AS k, src_row, {dexpr} AS dt FROM {table}
        ), w AS (
            SELECT k, dt, lag(dt) OVER (PARTITION BY k ORDER BY src_row) AS prev
            FROM d
        )
        SELECT k,
               count(*) FILTER (WHERE dt > prev) AS up,
               count(*) FILTER (WHERE dt < prev) AS down
        FROM w WHERE prev IS NOT NULL
        GROUP BY k
        HAVING up > 0 AND down > 0
        ORDER BY up + down DESC
        LIMIT 10
    """).fetchall()
    print(f"  series with dates running both ways (up to 10): {len(mixed)}")
    for k, up, down in mixed:
        print(f"    {k!s:<30} up={up:<6} down={down}")

con.close()