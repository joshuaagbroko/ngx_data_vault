#!/usr/bin/env python3
"""
08_build_features.py

Monthly feature table for the seven pre-registered price and volume
characteristics, the forward target, and the four pre-registered filters.
Everything at month-end t uses data up to and including t. The target uses
the next month-end close only.

Features
  mom_12_1   ln(close[t-21] / close[t-252])          12-1 momentum
  rev_1m     ln(close[t] / close[t-21])              1-month reversal (expect negative)
  hi52       close[t] / max close, last 252 days     52-week high proximity
  vol_252    stdev of daily log returns, 252 days    volatility
  px_level   ln(close[t])                            price level
  adtv_63    ln(mean traded value, 63 days + 1)      liquidity
  amihud_63  ln(mean |ret| / value, traded days)     illiquidity

Conventions (confirmed 10-11 Dec 2026)
  - Absent and no-trade days count as non-trading.
  - Traded value = volume_used x close; absent days contribute zero.
  - Returns across an absent day are NULL, so the feature is unavailable.
  - Month-end = last calendar trading day, excluding 19 May 2025.

Pre-registered filters
  F1  zero-volume share over 63 days <= 20%
  F2  mean traded value over 63 days >= N5,000,000
  F3  close >= N1.00
  F4  history: 252-day lag and high available, >= 200 daily returns in 252 days

Writes: daily_feat, features_monthly, qc/feature_universe_by_year.csv

Run from the project root:
    python scripts/08_build_features.py
"""
import csv
import sys

import duckdb

from common import DB_PATH, QC_DIR

EXCLUDE = "(DATE '2025-05-19')"
MIN_ADTV = 5_000_000
MIN_PX = 1.0
MAX_ZERO = 0.20


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    con.execute("""
        CREATE OR REPLACE TABLE daily_feat AS
        WITH base AS (
            SELECT sym, trade_date, close_px AS c, traded,
                   coalesce(vol_used, 0) * coalesce(close_px, 0) AS val
            FROM prices_daily
        ),
        r AS (
            SELECT *, ln(c / lag(c) OVER o) AS ret
            FROM base
            WINDOW o AS (PARTITION BY sym ORDER BY trade_date)
        )
        SELECT sym, trade_date, c, traded, val, ret,
               lag(c, 21)  OVER o AS c_l21,
               lag(c, 252) OVER o AS c_l252,
               max(c) OVER w252 AS hi252,
               stddev_samp(ret) OVER w252 AS vol252,
               count(ret) OVER w252 AS n_ret252,
               count(*) OVER w63 AS n63,
               avg(CASE WHEN traded THEN 0.0 ELSE 1.0 END) OVER w63 AS zero_share,
               avg(val) OVER w63 AS adtv63,
               avg(CASE WHEN traded AND val > 0 THEN abs(ret) / val END) OVER w63 AS amihud63
        FROM r
        WINDOW o AS (PARTITION BY sym ORDER BY trade_date),
               w63 AS (PARTITION BY sym ORDER BY trade_date
                       ROWS BETWEEN 62 PRECEDING AND CURRENT ROW),
               w252 AS (PARTITION BY sym ORDER BY trade_date
                        ROWS BETWEEN 251 PRECEDING AND CURRENT ROW)
    """)

    con.execute(f"""
        CREATE OR REPLACE TABLE features_monthly AS
        WITH me AS (
            SELECT max(trade_date) AS me
            FROM calendar
            WHERE trade_date NOT IN {EXCLUDE}
            GROUP BY date_trunc('month', trade_date)
        ),
        snap AS (
            SELECT f.* FROM daily_feat f JOIN me ON f.trade_date = me.me
        ),
        x AS (
            SELECT s.*,
                   lead(c) OVER (PARTITION BY sym ORDER BY trade_date) AS c_next
            FROM snap s
        )
        SELECT sym,
               trade_date AS me,
               c AS close,
               ln(c_l21 / c_l252) AS mom_12_1,
               ln(c / c_l21) AS rev_1m,
               c / hi252 AS hi52,
               vol252 AS vol_252,
               ln(c) AS px_level,
               ln(adtv63 + 1) AS adtv_63,
               CASE WHEN amihud63 > 0 THEN ln(amihud63) END AS amihud_63,
               c_next / c - 1 AS fwd_ret,
               zero_share, adtv63, n63, n_ret252,
               (zero_share <= {MAX_ZERO} AND n63 >= 63) AS pass_zero,
               (adtv63 >= {MIN_ADTV}) AS pass_adtv,
               (c >= {MIN_PX}) AS pass_price,
               (c_l252 IS NOT NULL AND hi252 IS NOT NULL AND n_ret252 >= 200) AS pass_hist,
               (c IS NOT NULL
                AND c_l21 IS NOT NULL AND c_l252 IS NOT NULL
                AND hi252 IS NOT NULL AND vol252 IS NOT NULL
                AND adtv63 IS NOT NULL AND amihud63 > 0) AS features_ok
        FROM x
        WHERE c IS NOT NULL
    """)

    con.execute("""
        ALTER TABLE features_monthly ADD COLUMN in_universe BOOLEAN;
        UPDATE features_monthly
        SET in_universe = (features_ok AND pass_zero AND pass_adtv
                           AND pass_price AND pass_hist);
    """)

    rows = con.execute("""
        SELECT year(me) AS yr,
               count(*) AS listed_month_ends,
               count(*) FILTER (WHERE features_ok) AS features_ok,
               count(*) FILTER (WHERE in_universe) AS in_universe,
               count(*) FILTER (WHERE in_universe AND fwd_ret IS NOT NULL) AS with_target,
               round(avg(CASE WHEN in_universe THEN 1.0 ELSE 0.0 END), 3) AS share_passing
        FROM features_monthly
        GROUP BY 1 ORDER BY 1
    """).fetchall()

    with (QC_DIR / "feature_universe_by_year.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["year", "listed_month_ends", "features_ok", "in_universe",
                    "with_target", "share_passing"])
        w.writerows(rows)

    print("Year  listed  features_ok  in_universe  with_target  share")
    for yr, listed, fok, uni, tgt, share in rows:
        print(f"{yr}  {listed:>6}  {fok:>11}  {uni:>11}  {tgt:>11}  {share:>5}")

    n_feat = con.execute("SELECT count(*) FROM features_monthly").fetchone()[0]
    print(f"\nfeatures_monthly rows: {n_feat}")
    print("Written: daily_feat, features_monthly, qc/feature_universe_by_year.csv")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())