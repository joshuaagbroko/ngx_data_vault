#!/usr/bin/env python3
"""
07_extend_histories.py

Appends investing.com rows for NB and CILEASING after the vendor stock file's
5,000-row cap, into raw_stocks_full. raw_stocks is not changed.

Basis (user, 11 Dec 2026): both histories come from the same source; the
match was checked manually. No automated overlap test is run here.

Rules:
  - Only dates after each truncation date are appended.
  - Volume with K, M or B is converted to shares, rounded to the share.
  - Volume '-' or other unparseable text drops the row. The day then appears
    as missing_row (NULL volume), not as a no-trade day.
  - Prices are appended as reported. No dividend or corporate-action
    adjustment is applied. Check NB dividend dates after the build.
  - Sector and market class are copied from the symbol's stock-file rows.
    Share count and market cap are not carried (they are not used).

Writes raw_stocks_full. Prints the seam price change and the appended counts.

Run from the project root (after 01 and 06):
    python scripts/07_extend_histories.py
"""
import sys

import duckdb

from common import DB_PATH, date_sql

TRUNC = {"NB": "2020-03-05", "CILEASING": "2024-02-12"}
DATE_INV = date_sql('"Date"', "M/D/Y")
VOL_TXT = 'trim("Vol.")'
SUF = f"upper(right({VOL_TXT}, 1))"
MULT = (f"CASE {SUF} WHEN 'K' THEN 1000.0 WHEN 'M' THEN 1000000.0 "
        f"WHEN 'B' THEN 1000000000.0 ELSE 1.0 END")
NUM = f"try_cast(replace(regexp_replace({VOL_TXT}, '[KMB]$', ''), ',', '') AS DOUBLE)"


def main() -> int:
    con = duckdb.connect(str(DB_PATH))
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    for t in ("raw_stocks", "raw_investing"):
        if t not in tables:
            print(f"Missing {t}. Run 01 and 06 first.")
            return 1

    cond = " OR ".join(f"(sym = '{s}' AND d > DATE '{t}')" for s, t in TRUNC.items())

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE appended AS
        WITH a AS (
            SELECT trim(sym) AS sym, {DATE_INV} AS d,
                   trim("Price") AS px, trim("Open") AS op,
                   trim("High") AS hi, trim("Low") AS lo,
                   trim("Change %") AS chg,
                   CAST(round(({NUM}) * ({MULT})) AS BIGINT) AS vol_shares,
                   {VOL_TXT} AS vol_txt,
                   src_row
            FROM raw_investing
        )
        SELECT * FROM a WHERE ({cond})
    """)

    dropped = con.execute("""
        SELECT sym, count(*) FILTER (WHERE vol_shares IS NULL) AS dropped,
               count(*) AS total
        FROM appended GROUP BY sym ORDER BY sym
    """).fetchall()
    print("Appended after truncation, by symbol:")
    for sym, drop, total in dropped:
        print(f"  {sym:<10} total={total:<6} dropped (volume unparsed)={drop}")

    dropped_txt = con.execute("""
        SELECT sym, d, vol_txt FROM appended WHERE vol_shares IS NULL ORDER BY sym, d
    """).fetchall()
    for sym, d, txt in dropped_txt:
        print(f"    dropped {sym} {d}  volume text {txt!r}")

    con.execute("""
        CREATE OR REPLACE TABLE raw_stocks_full AS
        SELECT * FROM raw_stocks
        UNION ALL BY NAME
        SELECT sym AS "Symbol",
               (SELECT max("Sector") FROM raw_stocks r
                WHERE trim(r."Symbol") = a.sym) AS "Sector",
               CAST(d AS VARCHAR) AS "Date",
               px AS "Price", op AS "Open", hi AS "High", lo AS "Low",
               chg AS "Change %",
               '' AS "vol multiplier",
               CASE WHEN vol_shares IS NULL THEN '' ELSE CAST(vol_shares AS VARCHAR) END AS "Volume",
               (SELECT max("Company Name") FROM raw_stocks r
                WHERE trim(r."Symbol") = a.sym) AS "Company Name",
               (SELECT max("Market Classification") FROM raw_stocks r
                WHERE trim(r."Symbol") = a.sym) AS "Market Classification",
               src_row,
               'investing:' || sym AS src_file
        FROM appended a
    """)


    total = con.execute("SELECT count(*) FROM raw_stocks_full").fetchone()[0]
    base = con.execute("SELECT count(*) FROM raw_stocks").fetchone()[0]
    print(f"\nraw_stocks: {base} rows; raw_stocks_full: {total} rows "
          f"(+{total - base})")

    print("\nSeam: last stock-file close vs first appended close")
    for sym, last_px, first_px, last_d, first_d in con.execute("""
        WITH f AS (
            SELECT trim("Symbol") AS sym, try_cast("Date" AS DATE) AS d,
                   try_cast(replace(trim("Price"), ',', '') AS DOUBLE) AS px,
                   src_file
            FROM raw_stocks_full
            WHERE trim("Symbol") IN ('NB', 'CILEASING')
        )
        SELECT sym,
               arg_max(px, d) FILTER (WHERE src_file NOT LIKE 'investing%'),
               arg_min(px, d) FILTER (WHERE src_file LIKE 'investing%'),
               max(d) FILTER (WHERE src_file NOT LIKE 'investing%'),
               min(d) FILTER (WHERE src_file LIKE 'investing%')
        FROM f GROUP BY sym ORDER BY sym
    """).fetchall():
        if last_px and first_px:
            move = (first_px / last_px - 1) * 100
            print(f"  {sym:<10} {last_d} close {last_px}  ->  {first_d} close "
                  f"{first_px}  ({move:+.2f}%)")
        else:
            print(f"  {sym:<10} seam incomplete: last={last_px} first={first_px}")

    con.execute("""
        CREATE TABLE IF NOT EXISTS ingest_log
        (run_at TIMESTAMP, script VARCHAR, status VARCHAR, note VARCHAR)
    """)
    con.execute("INSERT INTO ingest_log VALUES (now(), '07_extend_histories', 'ok', ?)",
                [f"+{total - base} rows appended"])
    con.close()
    print("\nWritten: raw_stocks_full")
    return 0


if __name__ == "__main__":
    sys.exit(main())