#!/usr/bin/env python3
"""
02_build_calendar.py

Builds the trading calendar from the stock file and checks it against the
NSE All-Share index.

Rule: a weekday is a trading day if at least one stock row on that date
has positive volume.

Why this rule (from 00b probe output):
  - Weekday dates with rows but no positive volume are holidays
    (21 Apr 2023, 31 Mar 2025) or the file's own holiday artifacts.
  - Weekend rows carry blank volume only.
  - Holiday absences recur on fixed dates before and after 2012.

Writes to vault/ngx_master.duckdb:
  stock_day        one row per stock-file date: rows, positive, blank
  calendar         trading days (rule above)
  calendar_gaps    weekdays not in calendar, with a flag for stock rows present

Writes to qc/:
  calendar_exceptions.csv

Fails (exit 1) if any weekend date has positive volume.
Everything else is reported, not decided.

Run from the project root:
    python scripts/02_build_calendar.py
"""
import csv
import sys
from collections import Counter

import duckdb

from common import DB_PATH, QC_DIR, date_sql

ASI = "NSE ALL SHARE"
DATE_STOCK = date_sql('"Date"', "ISO")
DATE_ASI = date_sql('"Date"', "D/M/Y")
VOL = """try_cast(replace(trim("Volume"), ',', '') AS DOUBLE)"""


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    for t in ("raw_stocks", "raw_indices"):
        if t not in tables:
            print(f"Missing {t}. Run 01_load_raw.py first.")
            return 1

    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW s AS
        SELECT {DATE_STOCK} AS d, trim("Symbol") AS sym, {VOL} AS vol
        FROM raw_stocks
    """)

    con.execute(f"""
        CREATE OR REPLACE TABLE asi_dates AS
        SELECT DISTINCT {DATE_ASI} AS d FROM raw_indices
        WHERE "Index Name" = '{ASI}'
    """)
    con.execute("DELETE FROM asi_dates WHERE d IS NULL")
    asi_lo, asi_hi = con.execute("SELECT min(d), max(d) FROM asi_dates").fetchone()

    con.execute("""
        CREATE OR REPLACE TABLE stock_day AS
        SELECT d,
               count(*) AS n_rows,
               count(DISTINCT sym) FILTER (WHERE vol > 0) AS n_positive,
               count(*) FILTER (WHERE vol IS NULL) AS n_blank
        FROM s WHERE d IS NOT NULL
        GROUP BY d
    """)

    weekend = con.execute("""
        SELECT d, n_rows, n_blank, n_positive FROM stock_day
        WHERE isodow(d) > 5 ORDER BY d
    """).fetchall()
    weekend_pos = [r for r in weekend if r[3] > 0]

    con.execute("""
        CREATE OR REPLACE TABLE calendar AS
        SELECT d AS trade_date, n_positive, n_rows, n_blank
        FROM stock_day
        WHERE isodow(d) <= 5 AND n_positive >= 1
        ORDER BY d
    """)
    n_cal, lo, hi = con.execute(
        "SELECT count(*), min(trade_date), max(trade_date) FROM calendar").fetchone()
    if not n_cal:
        print("Calendar is empty. Check the stock date format.")
        return 1

    artifacts = con.execute("""
        SELECT d, n_rows, n_blank FROM stock_day
        WHERE isodow(d) <= 5 AND n_positive = 0 ORDER BY d
    """).fetchall()

    con.execute(f"""
        CREATE OR REPLACE TABLE calendar_gaps AS
        SELECT CAST(x AS DATE) AS gap_date,
               CAST(x AS DATE) IN (SELECT d FROM stock_day) AS has_stock_rows
        FROM generate_series(TIMESTAMP '{lo}', TIMESTAMP '{hi}', INTERVAL 1 DAY) t(x)
        WHERE isodow(CAST(x AS DATE)) <= 5
          AND CAST(x AS DATE) NOT IN (SELECT trade_date FROM calendar)
    """)
    gaps = con.execute(
        "SELECT gap_date, has_stock_rows FROM calendar_gaps ORDER BY 1").fetchall()

    # Cross-check against the All-Share index
    only_rule = con.execute(f"""
        SELECT trade_date, n_positive FROM calendar
        WHERE trade_date BETWEEN DATE '{asi_lo}' AND DATE '{asi_hi}'
          AND trade_date NOT IN (SELECT d FROM asi_dates)
        ORDER BY 1
    """).fetchall()
    only_asi = con.execute("""
        SELECT d FROM asi_dates
        WHERE d NOT IN (SELECT trade_date FROM calendar)
        ORDER BY 1
    """).fetchall()
    after_asi = con.execute(f"""
        SELECT trade_date, n_positive FROM calendar
        WHERE trade_date > DATE '{asi_hi}'
        ORDER BY 1
    """).fetchall()

    exc = []
    exc += [("weekend_positive_volume", d, f"{p} positive symbols")
            for d, _, _, p in weekend_pos]
    exc += [("weekday_no_positive_volume", d, f"{n} rows, {b} blank")
            for d, n, b in artifacts]
    exc += [("calendar_not_in_asi", d, f"{p} positive symbols")
            for d, p in only_rule]
    exc += [("asi_not_in_calendar", d, "") for (d,) in only_asi]
    exc += [("calendar_after_asi_coverage", d, f"{p} positive symbols")
            for d, p in after_asi]
    exc += [("weekday_gap", d, "stock rows present" if has else "absent from stock file")
            for d, has in gaps]

    with (QC_DIR / "calendar_exceptions.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["type", "date", "detail"])
        w.writerows(exc)

    # Summary
    print(f"Calendar: {n_cal} trading days, {lo} to {hi}")
    print(f"All-Share index: {asi_lo} to {asi_hi}")
    print(f"Weekend dates in stock file: {len(weekend)}, "
          f"all blank: {all(r[2] == r[1] for r in weekend)}")
    print(f"Weekend rows with positive volume: {len(weekend_pos)}   (fails if > 0)")
    print(f"Weekday artifacts (rows, no positive volume): {len(artifacts)}")
    print(f"Calendar days in All-Share range, not in All-Share: {len(only_rule)}")
    print(f"All-Share days not in calendar:                    {len(only_asi)}")
    print(f"Calendar days after All-Share coverage:            {len(after_asi)}")
    print(f"Weekday gaps: {len(gaps)}  "
          f"(with stock rows: {sum(1 for _, h in gaps if h)})")

    cal_y = Counter(d.year for (d,) in con.execute(
        "SELECT trade_date FROM calendar").fetchall())
    asi_y = Counter(d.year for (d,) in asi_dates_rows(con))
    art_y = Counter(d.year for d, _, _ in artifacts)
    gap_y = Counter(d.year for d, _ in gaps)

    print("\n year  calendar  all_share  artifacts  gaps")
    for y in sorted(set(cal_y) | set(gap_y) | set(art_y)):
        print(f" {y}  {cal_y[y]:>8}  {asi_y[y]:>9}  {art_y[y]:>9}  {gap_y[y]:>4}")

    print(f"\nExceptions: qc/calendar_exceptions.csv ({len(exc)} rows)")

    fail = len(weekend_pos) > 0
    con.execute("""
        CREATE TABLE IF NOT EXISTS ingest_log
        (run_at TIMESTAMP, script VARCHAR, status VARCHAR, note VARCHAR)
    """)
    con.execute(
        "INSERT INTO ingest_log VALUES (now(), '02_build_calendar', ?, ?)",
        ["failed" if fail else "ok", f"{n_cal} trading days; {len(exc)} exceptions"],
    )
    con.close()

    if fail:
        print("\nFAILED: weekend dates with positive volume. Read the exceptions file.")
        return 1
    return 0


def asi_dates_rows(con):
    return con.execute("SELECT d FROM asi_dates").fetchall()


if __name__ == "__main__":
    sys.exit(main())