"""
05_survivor_counts.py

Counts how many symbols pass each pre-registered filter, by year, at each
month's last trading day. Writes only temporary tables to the vault.

Pre-registered filters (decided 10 Dec 2026):
  F1  zero-volume share over trailing 63 trading days <= 20%.
      Non-trading days include blank, zero and missing rows, so the
      definition is the same before and after the 31 Jul 2024 break.
  F2  average daily traded value over trailing 63 days >= N5,000,000.
      Value = volume_used x close; missing days contribute zero.
  F3  close >= N1.00 on the snapshot day.
  F4  history: a close exists 252 and 21 trading days back (12-1 momentum).
  Also required: the symbol has a row on the snapshot day.

Also reports:
  - the earliest date needed for a 252-day lookback before Jan 2012
  - a survivorship check: symbols whose last row is before LAST_OK

Writes qc/survivors_by_year.csv and qc/symbol_span.csv.

Run from the project root:
    python scripts/05_survivor_counts.py
"""
import csv
import datetime as dt
import sys

import duckdb

from common import DB_PATH, QC_DIR

WIN = 63
MAX_ZERO = 0.20
MIN_ADTV = 5_000_000
MIN_PX = 1.0
LAG_LONG = 252
LAG_SKIP = 21
LAST_OK = dt.date(2025, 4, 1)
EXCLUDED_DAYS = ["2025-05-19"]  # thin session: 3 traded symbols vs ~125 normal


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE survivor AS
        WITH base AS (
            SELECT sym, trade_date, close_px, has_row, traded, vol_used,
                   CASE WHEN traded THEN 0.0 ELSE 1.0 END AS nontrade,
                   CASE WHEN has_row AND NOT traded THEN 1.0
                        WHEN has_row THEN 0.0 END AS nontrade_rec,
                   coalesce(vol_used, 0) * coalesce(close_px, 0) AS value_traded
            FROM prices_daily
        ),
        w AS (
            SELECT *,
                   count(*) OVER win AS n_win,
                   avg(nontrade) OVER win AS zero_share,
                   avg(nontrade_rec) OVER win AS zero_share_rec,
                   avg(value_traded) OVER win AS adtv,
                   lag(close_px, {LAG_LONG}) OVER ord AS px_long,
                   lag(close_px, {LAG_SKIP}) OVER ord AS px_skip
            FROM base
            WINDOW ord AS (PARTITION BY sym ORDER BY trade_date),
                   win AS (PARTITION BY sym ORDER BY trade_date
                           ROWS BETWEEN {WIN - 1} PRECEDING AND CURRENT ROW)
        )
        SELECT sym, trade_date, has_row,
               n_win >= {WIN} AS has_window,
               zero_share <= {MAX_ZERO} AS pass_zero,
               zero_share_rec <= {MAX_ZERO} AS pass_zero_rec,
               adtv >= {MIN_ADTV} AS pass_adtv,
               close_px >= {MIN_PX} AS pass_price,
               (px_long IS NOT NULL AND px_skip IS NOT NULL) AS pass_hist
        FROM w
    """)

    excluded_sql = ", ".join(f"('{d}')" for d in EXCLUDED_DAYS)
    exclude_clause = (
        f"WHERE trade_date NOT IN (SELECT CAST(x AS DATE) FROM (VALUES {excluded_sql}) t(x))"
        if EXCLUDED_DAYS
        else ""
    )

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE survivor_month AS
        SELECT s.*
        FROM survivor s
        JOIN (SELECT date_trunc('month', trade_date) AS m,
                     max(trade_date) AS last_day
              FROM calendar
              {exclude_clause}
              GROUP BY 1) l
          ON s.trade_date = l.last_day
    """)

    rows = con.execute("""
        WITH m AS (
            SELECT trade_date,
                   count(*) FILTER (WHERE has_row) AS listed,
                   count(*) FILTER (WHERE has_row AND has_window AND pass_zero) AS z,
                   count(*) FILTER (WHERE has_row AND has_window AND pass_zero_rec) AS z_rec,
                   count(*) FILTER (WHERE has_row AND has_window AND pass_adtv) AS a,
                   count(*) FILTER (WHERE has_row AND pass_price) AS p,
                   count(*) FILTER (WHERE has_row AND pass_hist) AS h,
                   count(*) FILTER (WHERE has_row AND has_window AND pass_zero
                                    AND pass_zero_rec
                                    AND pass_adtv AND pass_price AND pass_hist) AS all_pass
            FROM survivor_month
            GROUP BY trade_date
        )
        SELECT year(trade_date) AS yr,
               count(*) AS month_ends,
               round(avg(listed), 1) AS listed,
               round(avg(z), 1) AS pass_zero,
               round(avg(z_rec), 1) AS pass_zero_rec,
               round(avg(a), 1) AS pass_adtv,
               round(avg(p), 1) AS pass_price,
               round(avg(h), 1) AS pass_hist,
               round(avg(all_pass), 1) AS pass_all,
               min(all_pass) AS min_all,
               max(all_pass) AS max_all
        FROM m GROUP BY 1 ORDER BY 1
    """).fetchall()

    with (QC_DIR / "survivors_by_year.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["year", "month_ends", "listed", "pass_zero", "pass_zero_rec",
                    "pass_adtv", "pass_price", "pass_hist", "pass_all", "min_all", "max_all"])
        w.writerows(rows)

    print("Survivors at each month-end (averages by year)\n")
    print(" year  listed  zero  zero_rec  adtv  price  hist  ALL   min  max")
    for yr, me, li, z, z_rec, a, p, h, al, mn, mx in rows:
        print(f" {yr}  {li:>6}  {z:>4}  {z_rec:>8}  {a:>4}  {p:>5}  {h:>4}  {al:>4}  {mn:>4}  {mx:>3}")

    # Earliest trading day needed for a 252-day lookback before 2 Jan 2012
    first_2012 = con.execute("""
        SELECT min(trade_date) FROM calendar WHERE trade_date >= DATE '2012-01-01'
    """).fetchone()[0]
    earliest = con.execute(f"""
        SELECT trade_date FROM calendar
        WHERE trade_date < DATE '{first_2012}'
        ORDER BY trade_date DESC OFFSET {LAG_LONG - 1} LIMIT 1
    """).fetchone()[0]
    days_2011 = con.execute("""
        SELECT count(*) FROM calendar
        WHERE trade_date BETWEEN DATE '2011-01-01' AND DATE '2011-12-31'
    """).fetchone()[0]
    print(f"\nTrading days in 2011: {days_2011}")
    print(f"Lookback of {LAG_LONG} trading days before {first_2012} starts on {earliest}")

    spans = con.execute("""
        SELECT sym, min(trade_date) AS first_day, max(trade_date) AS last_day,
               count(*) FILTER (WHERE has_row) AS rows
        FROM prices_daily WHERE has_row
        GROUP BY sym ORDER BY last_day, sym
    """).fetchall()
    with (QC_DIR / "symbol_span.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "first_day", "last_day", "rows"])
        w.writerows(spans)

    ended = [r for r in spans if r[2] < LAST_OK]
    print(f"\nSurvivorship check: {len(ended)} of {len(spans)} symbols have "
          f"their last row before {LAST_OK}")
    for sym, first, last, n in ended[:20]:
        print(f"  {sym:<12} {first} to {last}  rows={n}")
    print("\nWritten: qc/survivors_by_year.csv, qc/symbol_span.csv")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())