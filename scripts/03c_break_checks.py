#!/usr/bin/env python3
"""
03c_break_checks.py

Read-only. Three checks on the July 2024 question.

A. Coverage. For each symbol with at least MIN_DAYS either side of the
   break, the share of its listing-span days that have a stock-file row,
   before and after 31 Jul 2024. A low-to-high jump means the source began
   recording untraded listed stocks.

B. Official agreement. Compares the rows in qc/official_check.csv with the
   stock file. Blank rows should show N and 0. Traded rows should match
   within TOL. Mismatches are printed with their ratio.

C. Symbol history. Stock-file volume, multiplier label and blank flag for
   CHECK_SYMBOL across the break, to test whether the 3x gap follows the
   label.

Writes qc/coverage_by_symbol.csv. Writes nothing to the vault.

Run from the project root:
    python scripts/03c_break_checks.py
"""
import csv
import sys
from datetime import datetime

import duckdb

from common import DB_PATH, QC_DIR

OFFICIAL = QC_DIR / "official_check.csv"
MIN_DAYS = 60
TOL = 0.005
CHECK_SYMBOL = "UCAP"


def read_official(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    delim = "\t" if "\t" in lines[0] else ","
    return list(csv.DictReader(lines, delimiter=delim))


def num(s):
    s = (s or "").replace(",", "").strip()
    return float(s) if s else None


def part_a(con):
    print("== A. Coverage of listing-span days, before vs after 31 Jul 2024")
    rows = con.execute(f"""
        WITH c AS (
            SELECT sym,
                   count(*) FILTER (WHERE NOT post_blank_break) AS pre_days,
                   count(*) FILTER (WHERE NOT post_blank_break AND has_row) AS pre_rows,
                   count(*) FILTER (WHERE post_blank_break) AS post_days,
                   count(*) FILTER (WHERE post_blank_break AND has_row) AS post_rows
            FROM prices_daily GROUP BY sym
        )
        SELECT sym, pre_days, pre_rows, post_days, post_rows,
               round(pre_rows * 1.0 / pre_days, 3) AS pre_cov,
               round(post_rows * 1.0 / post_days, 3) AS post_cov
        FROM c
        WHERE pre_days >= {MIN_DAYS} AND post_days >= {MIN_DAYS}
        ORDER BY sym
    """).fetchall()

    filled = [r for r in rows if r[5] < 0.8 and r[6] >= 0.95]
    complete = [r for r in rows if r[5] >= 0.95 and r[6] >= 0.95]
    sparse = [r for r in rows if r[5] < 0.8 and r[6] < 0.8]
    other = len(rows) - len(filled) - len(complete) - len(sparse)

    print(f"  symbols with >= {MIN_DAYS} days each side: {len(rows)}")
    print(f"  complete both sides (>=95%):                {len(complete)}")
    print(f"  filled after break (<80% -> >=95%):         {len(filled)}")
    print(f"  sparse both sides (<80%):                   {len(sparse)}")
    print(f"  other:                                      {other}")

    if filled:
        print("  filled-after symbols (first 15):")
        for r in filled[:15]:
            print(f"    {r[0]:<12} pre={r[5]}  post={r[6]}  pre_days={r[1]}  post_days={r[3]}")

    with (QC_DIR / "coverage_by_symbol.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "pre_days", "pre_rows", "post_days", "post_rows",
                    "pre_cov", "post_cov"])
        w.writerows(rows)
    print("  written: qc/coverage_by_symbol.csv\n")


def part_b(con):
    print("== B. Official list vs stock file")
    if not OFFICIAL.exists():
        print(f"  {OFFICIAL.name} not found. Save the filled table there first.\n")
        return

    rows = read_official(OFFICIAL)
    blank_ok, blank_bad = 0, []
    traded_ok, mismatches, missing = 0, [], []

    for r in rows:
        d = datetime.strptime(r["date"].strip(), "%m/%d/%Y").date()
        sym = r["symbol"].strip()
        sv = num(r["stock_file_volume"])
        ov = num(r["official_volume"])
        yn = r["official_traded_yn"].strip().upper()

        if r["stock_file_status"].strip() == "blank":
            if yn == "N" and (ov or 0) == 0:
                blank_ok += 1
            else:
                blank_bad.append((d, sym, yn, ov))
        else:
            if sv is None or ov is None:
                missing.append((d, sym))
                continue
            ratio = sv / ov if ov else float("inf")
            if abs(ratio - 1) <= TOL:
                traded_ok += 1
            else:
                mismatches.append((d, sym, sv, ov, round(ratio, 4)))

    print(f"  blank rows confirmed no-trade:  {blank_ok}")
    print(f"  blank rows NOT confirmed:       {len(blank_bad)}")
    for d, sym, yn, ov in blank_bad:
        print(f"    {d} {sym}  official_traded={yn}  official_volume={ov}")
    print(f"  traded rows within {TOL:.1%}:      {traded_ok}")
    print(f"  traded rows outside tolerance:  {len(mismatches)}")
    for d, sym, sv, ov, ratio in mismatches:
        print(f"    {d} {sym}  stock={sv:,.0f}  official={ov:,.0f}  ratio={ratio}")
    if missing:
        print(f"  rows missing a volume value:    {len(missing)}  {missing}")
    print()


def part_c(con):
    print(f"== C. {CHECK_SYMBOL}: volume, multiplier label, blank flag")
    print("  label counts across full history:")
    for lbl, n in con.execute(f"""
        SELECT coalesce(vol_multiplier_label, '(none)'), count(*)
        FROM prices_daily WHERE sym = '{CHECK_SYMBOL}'
        GROUP BY 1 ORDER BY 2 DESC
    """).fetchall():
        print(f"    {lbl:<12} {n}")

    print("\n  June to August 2024:")
    rows = con.execute(f"""
        SELECT trade_date, volume_raw, vol_multiplier_label, blank_volume, close_px
        FROM prices_daily
        WHERE sym = '{CHECK_SYMBOL}'
          AND trade_date BETWEEN DATE '2024-06-01' AND DATE '2024-08-31'
          AND has_row
        ORDER BY trade_date
    """).fetchall()
    print(f"    {'date':<12} {'volume_raw':>14} {'label':>10} {'blank':>6} {'close':>8}")
    for d, v, lbl, bl, px in rows:
        vs = f"{v:,.0f}" if v is not None else "-"
        print(f"    {str(d):<12} {vs:>14} {str(lbl):>10} {str(bl):>6} {str(px):>8}")
    print()


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)
    part_a(con)
    part_b(con)
    part_c(con)
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())