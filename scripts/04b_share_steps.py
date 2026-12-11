#!/usr/bin/env python3
"""
04b_share_steps.py

Read-only. Two outputs.

1. Share steps: days where shares outstanding changes by more than 1%
   from the previous row for that symbol. A bonus or rights issue must
   show up here. A lag between the ex-date and the share change is
   itself information about the vendor.

2. Candidate ex-dates: for each symbol with sub-kobo closes (04), the
   first trading day after its last sub-kobo close. Verified only on
   UCAP (last sub-kobo 31 Jul 2024, ex-date 1 Aug 2024).

Writes qc/share_steps.csv and qc/ca_exdate_candidates.csv.

Run from the project root:
    python scripts/04b_share_steps.py
"""
import csv
import sys

import duckdb

from common import DB_PATH, QC_DIR

STEP_TOL = 0.01


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    steps = con.execute(f"""
        WITH s AS (
            SELECT sym, trade_date, shares_out,
                   lag(shares_out) OVER w AS prev_shares,
                   lag(trade_date) OVER w AS prev_date
            FROM prices_daily
            WHERE has_row AND shares_out > 0
            WINDOW w AS (PARTITION BY sym ORDER BY trade_date)
        )
        SELECT sym, prev_date, trade_date, prev_shares, shares_out,
               shares_out / prev_shares AS ratio
        FROM s
        WHERE prev_shares IS NOT NULL
          AND abs(shares_out / prev_shares - 1) > {STEP_TOL}
        ORDER BY sym, trade_date
    """).fetchall()

    exdates = con.execute("""
        WITH sub AS (
            SELECT sym, max(trade_date) AS last_sub
            FROM prices_daily
            WHERE has_row AND close_px IS NOT NULL
              AND abs(close_px * 100 - round(close_px * 100)) > 1e-6
            GROUP BY sym
        )
        SELECT sub.sym, sub.last_sub, min(c.trade_date) AS candidate_ex_date
        FROM sub
        JOIN calendar c ON c.trade_date > sub.last_sub
        GROUP BY sub.sym, sub.last_sub
        ORDER BY candidate_ex_date DESC
    """).fetchall()

    with (QC_DIR / "share_steps.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "prev_date", "step_date", "prev_shares",
                    "shares", "ratio"])
        w.writerows([(s, pd, d, round(ps), round(sh), round(r, 4))
                     for s, pd, d, ps, sh, r in steps])

    with (QC_DIR / "ca_exdate_candidates.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "last_sub_kobo_day", "candidate_ex_date"])
        w.writerows(exdates)

    print(f"Share steps (>{STEP_TOL:.0%} change): {len(steps)} across "
          f"{len({r[0] for r in steps})} symbols")
    print("\nUCAP share steps:")
    for s, pd, d, ps, sh, r in steps:
        if s == "UCAP":
            print(f"  {pd} -> {d}  {ps:,.0f} -> {sh:,.0f}  x{r:.4f}")

    print("\nLargest share steps (top 15 by |log ratio|):")
    import math
    for s, pd, d, ps, sh, r in sorted(steps, key=lambda x: -abs(math.log(x[5])))[:15]:
        print(f"  {s:<12} {d}  x{r:.4f}")

    print(f"\nCandidate ex-dates from sub-kobo windows: {len(exdates)}")
    for sym, last, ex in exdates[:15]:
        print(f"  {sym:<12} last sub-kobo {last}  candidate ex {ex}")

    print("\nWritten: qc/share_steps.csv, qc/ca_exdate_candidates.csv")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())