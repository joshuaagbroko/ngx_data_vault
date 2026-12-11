#!/usr/bin/env python3
"""
03_build_equity_panel.py

Builds prices_daily: one row per listed symbol per trading day, from the
calendar in 02_build_calendar.py.

Rules (confirmed):
  - Blank volume on a trading day is a no-trade day: vol_used = 0.
  - Zero volume on a trading day is a no-trade day: vol_used = 0.
  - Positive volume is a trade: vol_used = raw Volume (shares).
  - The volume multiplier label is NOT applied. Kept as a label.
  - A symbol with no row inside its listing span is missing_row:
    vol_used is NULL, not zero. Treatment in the filters is still open.
  - Rows on non-trading dates are dropped and counted.
  - Pre-2012 rows are kept and flagged (pre_asi).
  - From 31 Jul 2024 blank-row counts jump. Flagged (post_blank_break),
    not cut.
  - Attributes (sector, market cap, shares) are per row. Missing rows
    have NULL attributes. Script 06 fills these from the company file.

Fails (exit 1) on duplicate (symbol, date) pairs or unparseable volume.
Everything else is logged.

Writes to vault/ngx_master.duckdb:
  stock_rows      typed copy of raw_stocks
  rows_cal        stock rows on trading days only
  prices_daily    the panel
  panel_by_year   counts per year

Writes to qc/:
  panel_by_year.csv

Run from the project root:
    python scripts/03_build_equity_panel.py
"""
import sys

import duckdb

from common import DB_PATH, QC_DIR, date_sql

DATE_STOCK = date_sql('"Date"', "ISO")
BREAK_DATE = "2024-07-31"  # first day of the blank-row jump (00b probe, block D)


def num(col: str) -> str:
    return f"try_cast(replace(replace(trim({col}), ',', ''), '%', '') AS DOUBLE)"


PX = num('"Price"')
OPEN = num('"Open"')
HIGH = num('"High"')
LOW = num('"Low"')
CHG = num('"Change %"')
VOL = num('"Volume"')
MCAP = num('"Market Cap"')
SHARES = num('"Shares Outstanding"')


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    for t in ("raw_stocks_full", "calendar", "asi_dates"):
        if t not in tables:
            print(f"Missing {t}. Run 01 and 02 first.")
            return 1

    asi_lo = con.execute("SELECT min(d) FROM asi_dates").fetchone()[0]

    # 1. Typed stock rows
    con.execute(f"""
        CREATE OR REPLACE TABLE stock_rows AS
        SELECT trim("Symbol") AS sym,
               {DATE_STOCK} AS d,
               {PX} AS px,
               {OPEN} AS open_px,
               {HIGH} AS high_px,
               {LOW} AS low_px,
               {CHG} AS chg_pct,
               (trim(coalesce("Volume", '')) = '') AS vol_blank,
               {VOL} AS vol,
               trim("vol multiplier") AS vol_multiplier_label,
               {MCAP} AS mkt_cap,
               {SHARES} AS shares_out,
               trim("Sector") AS sector,
               trim("Company Name") AS company_name,
               trim("Market Classification") AS market_class,
               src_file,
               src_row
        FROM raw_stocks_full
    """)

    total = con.execute("SELECT count(*) FROM stock_rows").fetchone()[0]
    dups = con.execute("""
        SELECT count(*) FROM (
            SELECT sym, d FROM stock_rows GROUP BY sym, d HAVING count(*) > 1
        )
    """).fetchone()[0]
    vol_unparsed = con.execute("""
        SELECT count(*) FROM stock_rows WHERE NOT vol_blank AND vol IS NULL
    """).fetchone()[0]
    px_missing = con.execute("SELECT count(*) FROM stock_rows WHERE px IS NULL").fetchone()[0]

    # 2. Keep trading days only
    con.execute("""
        CREATE OR REPLACE TABLE rows_cal AS
        SELECT r.* FROM stock_rows r
        JOIN calendar c ON c.trade_date = r.d
    """)
    kept = con.execute("SELECT count(*) FROM rows_cal").fetchone()[0]
    dropped_dates = con.execute("""
        SELECT d, count(*) AS n FROM stock_rows
        WHERE d NOT IN (SELECT trade_date FROM calendar)
        GROUP BY d ORDER BY d
    """).fetchall()

    # 3. Panel: every trading day inside each symbol's listing span
    con.execute(f"""
        CREATE OR REPLACE TABLE prices_daily AS
        WITH span AS (
            SELECT sym, min(d) AS first_d, max(d) AS last_d
            FROM rows_cal GROUP BY sym
        ),
        grid AS (
            SELECT s.sym, c.trade_date
            FROM span s
            JOIN calendar c ON c.trade_date BETWEEN s.first_d AND s.last_d
        )
        SELECT g.sym,
               g.trade_date,
               r.px AS close_px,
               r.open_px,
               r.high_px,
               r.low_px,
               r.chg_pct,
               r.vol AS volume_raw,
               r.vol_multiplier_label,
               r.mkt_cap,
               r.shares_out,
               r.sector,
               r.company_name,
               r.market_class,
               (r.sym IS NOT NULL) AS has_row,
               (r.sym IS NULL) AS missing_row,
               coalesce(r.vol > 0, false) AS traded,
               (r.sym IS NOT NULL AND coalesce(r.vol, 0) = 0) AS no_trade,
               coalesce(r.vol_blank, false) AS blank_volume,
               coalesce(r.vol = 0, false) AS zero_volume,
               CASE WHEN r.sym IS NULL THEN NULL ELSE coalesce(r.vol, 0) END AS vol_used,
               (g.trade_date < DATE '{asi_lo}') AS pre_asi,
               (g.trade_date >= DATE '{BREAK_DATE}') AS post_blank_break,
               (upper(g.sym) LIKE '%BDS'
                OR upper(coalesce(r.company_name, '')) LIKE '%BOND%'
                OR upper(coalesce(r.company_name, '')) LIKE '%ETF%') AS nonequity_candidate
        FROM grid g
        LEFT JOIN rows_cal r ON r.sym = g.sym AND r.d = g.trade_date
    """)

    # 4. Summaries
    panel_rows = con.execute("SELECT count(*) FROM prices_daily").fetchone()[0]
    con.execute("""
        CREATE OR REPLACE TABLE panel_by_year AS
        SELECT year(trade_date) AS yr,
               count(*) AS panel_rows,
               count(DISTINCT sym) AS symbols,
               count(*) FILTER (WHERE has_row) AS has_row,
               count(*) FILTER (WHERE missing_row) AS missing_row,
               count(*) FILTER (WHERE traded) AS traded,
               count(*) FILTER (WHERE blank_volume) AS blank_volume,
               count(*) FILTER (WHERE zero_volume) AS zero_volume,
               count(*) FILTER (WHERE no_trade) AS no_trade
        FROM prices_daily GROUP BY 1 ORDER BY 1
    """)
    by_year = con.execute("SELECT * FROM panel_by_year").fetchall()
    con.execute(f"COPY panel_by_year TO '{(QC_DIR / 'panel_by_year.csv').as_posix()}' (HEADER)")

    monthly = con.execute("""
        SELECT strftime(trade_date, '%Y-%m') AS ym,
               count(DISTINCT trade_date) AS days,
               count(*) FILTER (WHERE blank_volume) AS blank_rows,
               round(count(*) FILTER (WHERE blank_volume) * 1.0
                     / count(DISTINCT trade_date), 1) AS blank_per_day
        FROM prices_daily
        WHERE trade_date BETWEEN DATE '2024-04-01' AND DATE '2024-10-31'
        GROUP BY 1 ORDER BY 1
    """).fetchall()

    # 5. Report
    print(f"Stock rows read:                 {total}")
    print(f"Kept (trading days):             {kept}")
    print(f"Dropped (non-trading dates):     {total - kept}  on {len(dropped_dates)} dates")
    for d, n in dropped_dates[:10]:
        print(f"    {d}  {n} rows")
    print(f"Duplicate (symbol, date) pairs:  {dups}   (fails if > 0)")
    print(f"Unparseable volume:              {vol_unparsed}   (fails if > 0)")
    print(f"Rows with no price:              {px_missing}")
    print(f"Panel rows (prices_daily):       {panel_rows}")

    print("\n year  panel_rows  symbols  has_row  missing  traded  blank  zero  no_trade")
    for yr, pr, sy, hr, mi, tr, bl, ze, nt in by_year:
        print(f" {yr}  {pr:>10}  {sy:>7}  {hr:>7}  {mi:>7}  {tr:>6}  {bl:>5}  {ze:>4}  {nt:>8}")

    print("\nBlank-volume rows per trading day, around the July 2024 break:")
    for ym, days, blank, per in monthly:
        print(f"  {ym}  days={days:<3}  blank_rows={blank:<5}  per_day={per}")

    fail = []
    if dups:
        fail.append(f"{dups} duplicate (symbol, date) pairs")
    if vol_unparsed:
        fail.append(f"{vol_unparsed} unparseable volume values")

    con.execute("""
        CREATE TABLE IF NOT EXISTS ingest_log
        (run_at TIMESTAMP, script VARCHAR, status VARCHAR, note VARCHAR)
    """)
    con.execute(
        "INSERT INTO ingest_log VALUES (now(), '03_build_equity_panel', ?, ?)",
        ["failed" if fail else "ok",
         "; ".join(fail) or f"{panel_rows} panel rows; {total - kept} rows dropped"],
    )
    con.close()

    if fail:
        print("\nFAILED: " + "; ".join(fail))
        return 1
    print("\nOK. prices_daily written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())