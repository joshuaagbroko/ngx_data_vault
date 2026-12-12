#!/usr/bin/env python3
"""
10b_turnover_check.py

Read-only. Compares the panel's monthly traded value (sum of vol_used x
close_px) with NGX-reported equity turnover for months where a published
figure is in hand.

The panel uses closing prices, NGX reports trade values, so expect agreement
within roughly 10-20%. A large gap means the volume basis is incomplete across
the market.

Add published figures to REPORTED as more are collected.

Run from the project root:
    python scripts/10b_turnover_check.py
"""
import duckdb

from common import DB_PATH

REPORTED_BN = {"2015-01": 189.72}        # NGX-reported equity turnover, naira billions
MOM_CHANGE = {"2015-01": -0.2649}        # reported month-on-month change into that month

prior = {}
for ym, change in MOM_CHANGE.items():
    y, m = map(int, ym.split("-"))
    pm_y, pm_m = (y, m - 1) if m > 1 else (y - 1, 12)
    prior[f"{pm_y}-{pm_m:02d}"] = REPORTED_BN[ym] / (1 + change)
REPORTED_BN.update(prior)

con = duckdb.connect(str(DB_PATH), read_only=True)
months = sorted(REPORTED_BN)
rows = con.execute(f"""
    SELECT strftime(trade_date, '%Y-%m') AS ym,
           sum(coalesce(vol_used, 0) * coalesce(close_px, 0)) / 1e9 AS panel_bn,
           count(*) FILTER (WHERE traded) AS traded_rows
    FROM prices_daily
    WHERE strftime(trade_date, '%Y-%m') IN ({",".join(repr(m) for m in months)})
    GROUP BY 1 ORDER BY 1
""").fetchall()
con.close()

print(f"{'month':<9}{'reported_bn':>13}{'panel_bn':>11}{'panel/reported':>16}{'traded_rows':>13}")
for ym, panel_bn, n in rows:
    rep = REPORTED_BN[ym]
    print(f"{ym:<9}{rep:>13.2f}{panel_bn:>11.2f}{panel_bn / rep:>16.3f}{n:>13}")