#!/usr/bin/env python3
"""
06_load_investing.py

Loads the investing.com histories for NB and CILEASING, which the vendor
stock file truncates at 5,000 rows, and tests them against the stock file
over the overlap.

Volume uses K, M or B suffixes, rounded to two decimals of that unit, so the
precision in shares is 0.005 x unit (kept in vol_prec).

Writes raw_investing and inv_vs_stock. Changes nothing in prices_daily.

Run from the project root:
    python scripts/06_load_investing.py
"""
import sys

import duckdb

from common import DB_PATH, RAW_DIR, date_sql

INVESTING = {
    "NB": "Nigerian Breweries Stock Price History.csv",
    "CILEASING": "C & I Leasing Stock Price History.csv",
}
TRUNC = {"NB": "2020-03-05", "CILEASING": "2024-02-12"}
DATE_INV = date_sql('"Date"', "M/D/Y")
DATE_STOCK = date_sql('"Date"', "ISO")
PX_TOL = 0.0051
SUFFIX = "upper(right(trim(\"Vol.\"), 1))"
MULT = (f"CASE WHEN {SUFFIX} = 'K' THEN 1000.0 "
        f"WHEN {SUFFIX} = 'M' THEN 1000000.0 "
        f"WHEN {SUFFIX} = 'B' THEN 1000000000.0 ELSE 1.0 END")
NUM = "try_cast(replace(regexp_replace(trim(\"Vol.\"), '[KMB]$', ''), ',', '') AS DOUBLE)"


def load(con) -> bool:
    con.execute("DROP TABLE IF EXISTS raw_investing")
    for i, (sym, fname) in enumerate(INVESTING.items()):
        path = RAW_DIR / fname
        if not path.exists():
            print(f"Missing {fname}")
            return False
        p = path.as_posix().replace("'", "''")
        src = f"""
            SELECT '{sym}' AS sym, *, row_number() OVER () AS src_row
            FROM read_csv('{p}', all_varchar = true, header = true,
                          null_padding = true, parallel = false)
        """
        if i == 0:
            con.execute(f"CREATE TABLE raw_investing AS {src}")
        else:
            con.execute(f"INSERT INTO raw_investing BY NAME {src}")
    return True


def main() -> int:
    con = duckdb.connect(str(DB_PATH))
    if not load(con):
        return 1

    con.execute(f"""
        CREATE OR REPLACE TABLE inv AS
        SELECT sym, {DATE_INV} AS d,
               try_cast(replace(trim("Price"), ',', '') AS DOUBLE) AS px,
               ({NUM}) * ({MULT}) AS vol,
               ({MULT}) * 0.005 AS vol_prec,
               trim("Vol.") AS vol_text
        FROM raw_investing
    """)
    con.execute("DELETE FROM inv WHERE d IS NULL")

    print("1. Coverage of the investing files")
    for sym, n, lo, hi, blank in con.execute("""
        SELECT sym, count(*), min(d), max(d),
               count(*) FILTER (WHERE vol IS NULL)
        FROM inv GROUP BY sym ORDER BY sym
    """).fetchall():
        print(f"  {sym:<10} rows={n:<6} {lo} to {hi}  volume unparsed={blank}")

    print("\n2. Rows added after each stock-file truncation point")
    for sym, trunc in TRUNC.items():
        n, lo, hi = con.execute(f"""
            SELECT count(*), min(d), max(d) FROM inv
            WHERE sym = '{sym}' AND d > DATE '{trunc}'
        """).fetchone()
        print(f"  {sym:<10} {n} rows after {trunc}  ({lo} to {hi})")

    con.execute(f"""
        CREATE OR REPLACE TABLE inv_vs_stock AS
        SELECT i.sym, i.d, i.px AS inv_px, s.px AS stock_px,
               i.vol AS inv_vol, s.vol AS stock_vol, i.vol_prec
        FROM inv i
        JOIN (SELECT trim("Symbol") AS sym, {DATE_STOCK} AS d,
                     try_cast(replace(trim("Price"), ',', '') AS DOUBLE) AS px,
                     try_cast(replace(trim("Volume"), ',', '') AS DOUBLE) AS vol
              FROM raw_stocks) s
          ON s.sym = i.sym AND s.d = i.d
    """)

    print("\n3. Overlap with the stock file, by year")
    print("  sym         year  overlap  price_match  volume_match")
    for sym, yr, n, pm, vm in con.execute(f"""
        SELECT sym, year(d) AS yr, count(*),
               count(*) FILTER (WHERE abs(inv_px - stock_px) <= {PX_TOL}),
               count(*) FILTER (WHERE inv_vol IS NOT NULL AND stock_vol IS NOT NULL
                  AND abs(inv_vol - stock_vol)
                      <= greatest(2 * vol_prec, 0.005 * stock_vol))
        FROM inv_vs_stock GROUP BY 1, 2 ORDER BY 1, 2
    """).fetchall():
        print(f"  {sym:<10}  {yr}  {n:>7}  {pm:>11}  {vm:>12}")

    print("\n4. First mismatches (price or volume), for checking against corporate actions")
    bad = con.execute(f"""
        SELECT sym, d, inv_px, stock_px, inv_vol, stock_vol
        FROM inv_vs_stock
        WHERE abs(inv_px - stock_px) > {PX_TOL}
           OR (inv_vol IS NOT NULL AND stock_vol IS NOT NULL
               AND abs(inv_vol - stock_vol) > greatest(2 * vol_prec, 0.005 * stock_vol))
        ORDER BY sym, d LIMIT 15
    """).fetchall()
    if not bad:
        print("  (none)")
    for sym, d, ip, sp, iv, sv in bad:
        print(f"  {sym:<10} {d}  inv_px={ip} stock_px={sp}  inv_vol={iv} stock_vol={sv}")

    con.execute("""
        CREATE TABLE IF NOT EXISTS ingest_log
        (run_at TIMESTAMP, script VARCHAR, status VARCHAR, note VARCHAR)
    """)
    con.execute("INSERT INTO ingest_log VALUES (now(), '06_load_investing', 'ok', 'loaded')")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())