#!/usr/bin/env python3
"""
09_market_factor.py

Market leg for the benchmark, aligned with features_monthly.

features_monthly at month-end t carries fwd_ret, the return over (t, t+1].
The market leg attached to t must cover the same window:
    mkt_fwd[t] = asi_ret[t+1] - rf_month[t+1]
The bill rate for the month after t is known at the start of that window.

Rules:
  - Zero T-bill values are missing, not a 0% rate.
  - Gaps are listed, never filled.
  - LAST_FULL_TARGET is the last month-end whose forward window is a full
    month. The 16 May 2025 month-end is partial, so the 30 Apr 2025 target
    is excluded.

Writes mkt_monthly. Run after 08.

Run from the project root:
    python scripts/09_market_factor.py
"""
import sys

import duckdb

from common import DB_PATH, date_sql

DATE_ASI = date_sql('"Date"', "D/M/Y")
DATE_MM = date_sql('"Period"', "M/D/Y")
LAST_FULL_TARGET = "2025-03-31"
WIN_LO = "2015-01-01"


def main() -> int:
    con = duckdb.connect(str(DB_PATH))
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    for t in ("raw_indices", "raw_money_market", "calendar", "features_monthly"):
        if t not in tables:
            print(f"Missing {t}. Run the earlier scripts first.")
            return 1

    zero_n = con.execute(f"""
        SELECT count(*) FROM raw_money_market
        WHERE trim("Indicator") = 'Treasury Bill Rate'
          AND try_cast(trim("Value") AS DOUBLE) = 0
    """).fetchone()[0]
    print(f"Zero T-bill rows treated as missing: {zero_n}")

    dup = con.execute(f"""
        SELECT CAST(date_trunc('month', {DATE_MM}) AS DATE) AS m, count(*)
        FROM raw_money_market
        WHERE trim("Indicator") = 'Treasury Bill Rate'
        GROUP BY 1 HAVING count(*) > 1 ORDER BY 1
    """).fetchall()
    if dup:
        print(f"Duplicate T-bill months: {dup[:5]}. Resolve before use.")
        return 1

    con.execute(f"""
        CREATE OR REPLACE TABLE mkt_monthly AS
        WITH me AS (
            SELECT max(trade_date) AS me
            FROM calendar
            WHERE trade_date <> DATE '2025-05-19'
            GROUP BY date_trunc('month', trade_date)
        ),
        asi AS (
            SELECT {DATE_ASI} AS d,
                   try_cast(replace(trim("Price"), ',', '') AS DOUBLE) AS lvl
            FROM raw_indices
            WHERE "Index Name" = 'NSE ALL SHARE'
        ),
        a AS (
            SELECT me.me, asi.lvl FROM me LEFT JOIN asi ON asi.d = me.me
        ),
        ab AS (
            SELECT me, lvl, lag(lvl) OVER (ORDER BY me) AS prev_lvl FROM a
        ),
        tb AS (
            SELECT CAST(date_trunc('month', {DATE_MM}) AS DATE) AS m,
                   try_cast(trim("Value") AS DOUBLE) AS raw_rf
            FROM raw_money_market
            WHERE trim("Indicator") = 'Treasury Bill Rate'
        ),
        t AS (
            SELECT m, CASE WHEN raw_rf > 0 THEN raw_rf END AS rf_annual FROM tb
        ),
        h AS (
            SELECT ab.me,
                   ab.lvl / ab.prev_lvl - 1 AS asi_ret,
                   t.rf_annual,
                   power(1 + t.rf_annual, 1.0 / 12) - 1 AS rf_month
            FROM ab
            LEFT JOIN t ON t.m = CAST(date_trunc('month', ab.me) AS DATE)
        ),
        e AS (
            SELECT me, asi_ret, rf_annual, rf_month,
                   asi_ret - rf_month AS mkt_excess
            FROM h
        )
        SELECT me, asi_ret, rf_annual, rf_month, mkt_excess,
               lead(asi_ret) OVER (ORDER BY me) AS asi_fwd,
               lead(rf_month) OVER (ORDER BY me) AS rf_fwd,
               lead(asi_ret) OVER (ORDER BY me)
                 - lead(rf_month) OVER (ORDER BY me) AS mkt_fwd
        FROM e ORDER BY me
    """)

    gaps = con.execute(f"""
        SELECT me, asi_fwd IS NULL AS asi_missing, rf_fwd IS NULL AS rf_missing
        FROM mkt_monthly
        WHERE me BETWEEN DATE '{WIN_LO}' AND DATE '{LAST_FULL_TARGET}'
          AND mkt_fwd IS NULL
        ORDER BY me
    """).fetchall()
    print(f"\nTarget months {WIN_LO} to {LAST_FULL_TARGET} without a market leg: {len(gaps)}")
    for me, a_miss, r_miss in gaps:
        print(f"  {me}  asi_missing={a_miss}  rf_missing={r_miss}")

    miss_rows = con.execute(f"""
        SELECT count(*), count(*) FILTER (WHERE f.fwd_ret IS NOT NULL)
        FROM features_monthly f
        JOIN mkt_monthly m ON m.me = f.me
        WHERE f.in_universe
          AND f.me BETWEEN DATE '{WIN_LO}' AND DATE '{LAST_FULL_TARGET}'
          AND m.mkt_fwd IS NULL
    """).fetchone()
    print(f"In-universe symbol-months in window without market leg: {miss_rows[0]}"
          f"  (of which with a target: {miss_rows[1]})")

    stats = con.execute(f"""
        SELECT count(*), round(avg(mkt_fwd), 4), round(stddev_samp(mkt_fwd), 4),
               min(mkt_fwd), max(mkt_fwd)
        FROM mkt_monthly
        WHERE me BETWEEN DATE '{WIN_LO}' AND DATE '{LAST_FULL_TARGET}'
          AND mkt_fwd IS NOT NULL
    """).fetchone()
    print(f"\nMarket leg over the window: n={stats[0]} mean={stats[1]} "
          f"sd={stats[2]} min={stats[3]} max={stats[4]}")

    print("\nJan 2015 check (first window month, both levels):")
    for row in con.execute("""
        SELECT me, round(asi_ret, 4) FROM mkt_monthly
        WHERE me BETWEEN DATE '2014-12-01' AND DATE '2015-01-31' ORDER BY me
    """).fetchall():
        print(" ", row)

    con.execute("""
        CREATE TABLE IF NOT EXISTS ingest_log
        (run_at TIMESTAMP, script VARCHAR, status VARCHAR, note VARCHAR)
    """)
    con.execute("INSERT INTO ingest_log VALUES (now(), '09_market_factor', 'ok', ?)",
                [f"zero T-bill rows nulled: {zero_n}; gaps in window: {len(gaps)}"])
    con.close()
    print("\nWritten: mkt_monthly")
    return 0


if __name__ == "__main__":
    sys.exit(main())