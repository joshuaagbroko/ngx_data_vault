#!/usr/bin/env python3
"""
10_momentum_benchmark.py

Sparse benchmark: monthly momentum quintile sort on mom_12_1, using the
in-universe names at each target month-end.

Each month, names are split into quintiles by mom_12_1. The long-short return
is the top-quintile average minus the bottom-quintile average of fwd_ret.

Results are GROSS of trading costs. The cost schedule is not yet built.

Evaluation:
  - t-statistic on the mean long-short return
  - CAPM alpha and beta against mkt_fwd (the market leg), with OLS t-stats
  - annualised Sharpe of the long-short series, from monthly returns
  - long-only top-quintile average, for reference

Months are used only if they have at least MIN_NAMES names and a market leg.
Months with a missing bill rate drop out automatically, because mkt_fwd is null.

Writes bench_quint and qc/benchmark_momentum.csv.

Run from the project root:
    python scripts/10_momentum_benchmark.py
"""
import csv
import sys

import duckdb
import numpy as np

from common import DB_PATH, QC_DIR

MIN_NAMES = 20
WIN_LO, WIN_HI = "2015-01-01", "2025-02-28"


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    con.execute(f"""
        CREATE OR REPLACE TABLE bench_quint AS
        WITH s AS (
            SELECT sym, me, mom_12_1, fwd_ret
            FROM features_monthly
            WHERE in_universe AND fwd_ret IS NOT NULL AND mom_12_1 IS NOT NULL
        ),
        q AS (
            SELECT *, ntile(5) OVER (PARTITION BY me ORDER BY mom_12_1) AS qtile
            FROM s
        )
        SELECT q.me,
               count(*) AS n_names,
               avg(fwd_ret) FILTER (WHERE qtile = 5) AS top_ret,
               avg(fwd_ret) FILTER (WHERE qtile = 1) AS bottom_ret,
               avg(fwd_ret) AS all_ret,
               m.mkt_fwd
        FROM q
        JOIN mkt_monthly m ON m.me = q.me
        GROUP BY q.me, m.mkt_fwd
    """)

    rows = con.execute(f"""
        SELECT me, top_ret, bottom_ret, all_ret, mkt_fwd, n_names
        FROM bench_quint
        WHERE n_names >= {MIN_NAMES}
          AND mkt_fwd IS NOT NULL
          AND me BETWEEN DATE '{WIN_LO}' AND DATE '{WIN_HI}'
          AND top_ret IS NOT NULL AND bottom_ret IS NOT NULL
        ORDER BY me
    """).fetchall()
    con.close()

    if len(rows) < 30:
        print(f"Only {len(rows)} usable months. Check the window and MIN_NAMES.")
        return 1

    me = [r[0] for r in rows]
    top = np.array([r[1] for r in rows], dtype=float)
    bot = np.array([r[2] for r in rows], dtype=float)
    allr = np.array([r[3] for r in rows], dtype=float)
    mkt = np.array([r[4] for r in rows], dtype=float)
    ls = top - bot
    T = len(ls)

    mean = ls.mean()
    sd = ls.std(ddof=1)
    t_mean = mean / (sd / np.sqrt(T))
    sharpe = mean / sd * np.sqrt(12)

    X = np.column_stack([np.ones(T), mkt])
    beta = np.linalg.lstsq(X, ls, rcond=None)[0]
    resid = ls - X @ beta
    s2 = resid @ resid / (T - 2)
    se = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
    alpha, b = beta
    t_alpha, t_beta = alpha / se[0], b / se[1]
    r2 = 1 - (resid @ resid) / ((ls - ls.mean()) @ (ls - ls.mean()))

    print(f"Months used: {T}  ({me[0]} to {me[-1]})")
    print(f"Names per month: min {min(r[5] for r in rows)}, "
          f"mean {np.mean([r[5] for r in rows]):.1f}")
    print("\nGROSS of trading costs")
    print(f"  Long-short momentum, monthly mean: {mean:.4f}  (t = {t_mean:.2f})")
    print(f"  Annualised Sharpe of long-short:  {sharpe:.2f}")
    print(f"  CAPM alpha, monthly:              {alpha:.4f}  (t = {t_alpha:.2f})")
    print(f"  Beta to market leg:               {b:.3f}  (t = {t_beta:.2f})")
    print(f"  R-squared:                        {r2:.3f}")
    print(f"\n  Long-only top quintile, mean:     {top.mean():.4f}")
    print(f"  Equal-weight all names, mean:     {allr.mean():.4f}")
    print(f"  Market leg, mean:                 {mkt.mean():.4f}")

    with (QC_DIR / "benchmark_momentum.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["month_end", "top_ret", "bottom_ret", "long_short",
                    "all_ret", "mkt_fwd", "n_names"])
        for r, l in zip(rows, ls):
            w.writerow([r[0], round(r[1], 6), round(r[2], 6), round(l, 6),
                        round(r[3], 6), round(r[4], 6), r[5]])

    print("\nWritten: bench_quint, qc/benchmark_momentum.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())