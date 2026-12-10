#!/usr/bin/env python3
"""
03b_sample_break.py

Read-only. Prepares the July 2024 check:
  - qc/break_check_sample.csv: 30 symbol-date pairs (blank and traded) on
    six days, three before and three after the break, with empty columns
    to fill in from the NGX official daily list.
  - qc/break_check_daily.csv: per sampled day, the counts that compare
    against NGX's published daily totals, including missing_row.

Sampling is deterministic (hash of symbol), so reruns give the same pairs.

Run from the project root:
    python scripts/03b_sample_break.py
"""
import csv
import sys

import duckdb

from common import DB_PATH, QC_DIR

DATES = {
    "pre": ["2024-06-19", "2024-06-28", "2024-07-26"],
    "post": ["2024-08-07", "2024-08-21", "2024-09-18"],
}
N_BLANK, N_TRADED = 3, 2


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    sample_rows, daily_rows = [], []
    for period, dates in DATES.items():
        for d in dates:
            n = con.execute(
                "SELECT count(*) FROM prices_daily WHERE trade_date = CAST(? AS DATE)",
                [d],
            ).fetchone()[0]
            if n == 0:
                print(f"{d} is not a trading day in prices_daily. Pick another.")
                return 1

            picked = con.execute("""
                WITH day AS (
                    SELECT * FROM prices_daily
                    WHERE trade_date = CAST(? AS DATE) AND has_row
                ),
                b AS (
                    SELECT 'blank' AS state, * FROM day
                    WHERE blank_volume ORDER BY hash(sym) LIMIT ?
                ),
                t AS (
                    SELECT 'traded' AS state, * FROM day
                    WHERE traded ORDER BY hash(sym) LIMIT ?
                )
                SELECT state, sym, close_px, chg_pct, volume_raw FROM b
                UNION ALL
                SELECT state, sym, close_px, chg_pct, volume_raw FROM t
                ORDER BY state, sym
            """, [d, N_BLANK, N_TRADED]).fetchall()

            for state, sym, px, chg, vol in picked:
                sample_rows.append([
                    period, d, state, sym, px, chg, vol,
                    "", "", "",  # fill: official_traded, official_volume, note
                ])

            counts = con.execute("""
                SELECT count(*) FILTER (WHERE has_row) AS with_row,
                       count(*) FILTER (WHERE missing_row) AS missing_row,
                       count(*) FILTER (WHERE traded) AS traded,
                       count(*) FILTER (WHERE blank_volume) AS blank,
                       count(*) FILTER (WHERE zero_volume) AS zero,
                       sum(volume_raw) FILTER (WHERE traded) AS total_volume
                FROM prices_daily WHERE trade_date = CAST(? AS DATE)
            """, [d]).fetchone()
            daily_rows.append([period, d, *counts, ""])  # last: ngx_published_volume

    with (QC_DIR / "break_check_sample.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["period", "date", "stock_file_state", "symbol",
                    "close_px", "chg_pct", "stock_file_volume",
                    "official_traded_yn", "official_volume", "note"])
        w.writerows(sample_rows)

    with (QC_DIR / "break_check_daily.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["period", "date", "symbols_with_row", "missing_row",
                    "traded", "blank", "zero", "total_volume_shares",
                    "ngx_published_volume"])
        w.writerows(daily_rows)

    print(f"Sample pairs written: {len(sample_rows)}  -> qc/break_check_sample.csv")
    print(f"Days written:         {len(daily_rows)}  -> qc/break_check_daily.csv\n")
    print("period  date        with_row  missing  traded  blank  zero  total_vol")
    for period, d, wr, mr, tr, bl, ze, tv, _ in daily_rows:
        print(f"{period:<6}  {d}  {wr:>8}  {mr:>7}  {tr:>6}  {bl:>5}  {ze:>4}  {tv or 0:>12,.0f}")

    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())