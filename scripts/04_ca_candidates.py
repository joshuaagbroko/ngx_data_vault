#!/usr/bin/env python3
"""
04_ca_candidates.py

Read-only. Lists candidate corporate-action windows for checking against
NGX notices. Adjusts nothing.

Signal A (certain evidence of adjustment): closes with a fraction of a
kobo, e.g. 10.333. A valid NGX price is a whole number of kobo.

Signal B (candidate only): average volume over the WIN traded days after
a date divided by the WIN before it is >= 3 or <= 1/3. Thin trading and
register closures also trigger this, so every hit needs checking.

Writes qc/ca_candidates.csv.

Run from the project root:
    python scripts/04_ca_candidates.py
"""
import csv
import sys

import duckdb

from common import DB_PATH, QC_DIR

WIN = 40
HI, LO = 3.0, 1.0 / 3.0


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    sub = con.execute("""
        SELECT sym, count(*) AS days, min(trade_date) AS first_day, max(trade_date) AS last_day
        FROM prices_daily
        WHERE has_row AND close_px IS NOT NULL
          AND abs(close_px * 100 - round(close_px * 100)) > 1e-6
        GROUP BY sym
        ORDER BY days DESC
    """).fetchall()

    shifts = con.execute(f"""
        WITH v AS (
            SELECT sym, trade_date,
                   avg(volume_raw) OVER w_pre AS pre_avg,
                   count(volume_raw) OVER w_pre AS n_pre,
                   avg(volume_raw) OVER w_post AS post_avg
            FROM prices_daily
            WHERE has_row
            WINDOW w_pre AS (PARTITION BY sym ORDER BY trade_date
                             ROWS BETWEEN {WIN} PRECEDING AND 1 PRECEDING),
                   w_post AS (PARTITION BY sym ORDER BY trade_date
                              ROWS BETWEEN CURRENT ROW AND {WIN - 1} FOLLOWING)
        )
        SELECT sym, trade_date, pre_avg, post_avg, post_avg / pre_avg AS ratio
        FROM v
        WHERE n_pre >= {WIN} AND pre_avg > 0
          AND (post_avg / pre_avg >= {HI} OR post_avg / pre_avg <= {LO})
        ORDER BY sym, trade_date
    """).fetchall()

    by_sym = {}
    for sym, d, pre, post, r in shifts:
        s = by_sym.setdefault(sym, {"days": 0, "first": d, "last": d, "ratios": []})
        s["days"] += 1
        s["last"] = d
        s["ratios"].append(r)

    shift_rows = sorted(
        ((sym, s["days"], s["first"], s["last"], min(s["ratios"]), max(s["ratios"]))
         for sym, s in by_sym.items()),
        key=lambda x: -x[1],
    )

    with (QC_DIR / "ca_candidates.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["signal", "symbol", "flagged_days", "first_day", "last_day",
                    "min_ratio", "max_ratio"])
        for sym, days, first, last in sub:
            w.writerow(["A_sub_kobo", sym, days, first, last, "", ""])
        for sym, days, first, last, lo_r, hi_r in shift_rows:
            w.writerow(["B_volume_shift", sym, days, first, last,
                        round(lo_r, 4), round(hi_r, 4)])

    print(f"Signal A, symbols with sub-kobo closes: {len(sub)}")
    for sym, days, first, last in sub[:15]:
        print(f"  {sym:<12} days={days:<5} {first} to {last}")

    print(f"\nSignal B, symbols with volume shifts: {len(shift_rows)}")
    for sym, days, first, last, lo_r, hi_r in shift_rows[:15]:
        print(f"  {sym:<12} days={days:<5} {first} to {last}  ratio {lo_r:.3f} to {hi_r:.2f}")

    print("\nWritten: qc/ca_candidates.csv")
    print("Every row is a candidate. Verify against NGX notices before adjusting anything.")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())