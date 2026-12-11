#!/usr/bin/env python3
"""
05g_absence.py

Read-only. Compares how absent days behave before and after the vendor cap,
for NB and CILEASING.

Before the cap, the vendor records untraded days as blank rows (no-trade).
After the cap, investing rows may omit untraded days entirely.

If the post-cap missing share is close to the pre-cap no-trade share, absence
probably means no trade. If it is far higher, absence probably means missing data.

Also lists the volume text values in the investing file that the parser does
not recognise, for CILEASING.

Run from the project root:
    python scripts/05g_absence.py
"""
import duckdb

from common import DB_PATH

TRUNC = {"NB": "2020-03-05", "CILEASING": "2024-02-12"}

con = duckdb.connect(str(DB_PATH), read_only=True)

for sym, trunc in TRUNC.items():
    rows = con.execute(f"""
        SELECT CASE WHEN trade_date <= DATE '{trunc}' THEN 'pre' ELSE 'post' END AS side,
               count(*) AS days,
               count(*) FILTER (WHERE has_row) AS has_row,
               count(*) FILTER (WHERE blank_volume OR zero_volume) AS no_trade,
               count(*) FILTER (WHERE missing_row) AS missing
        FROM prices_daily
        WHERE sym = '{sym}'
        GROUP BY 1 ORDER BY 1
    """).fetchall()
    print(f"== {sym}  (cap after {trunc})")
    for side, days, has, nt, miss in rows:
        nt_share = nt / has if has else 0.0
        miss_share = miss / days if days else 0.0
        print(f"  {side:<5} days={days:<6} has_row={has:<6} "
              f"no_trade={nt:<5} ({nt_share:.1%} of rows)  "
              f"missing={miss:<5} ({miss_share:.1%} of days)")
    print()

print("== CILEASING: investing volume text the parser does not recognise")
odd = con.execute("""
    SELECT coalesce("Vol.", '<NULL>') AS vol_text, count(*) AS n
    FROM raw_investing
    WHERE sym = 'CILEASING'
      AND NOT regexp_matches(trim(coalesce("Vol.", '')), '^[0-9][0-9.,]*[KMB]?$')
    GROUP BY 1 ORDER BY 2 DESC
""").fetchall()
if not odd:
    print("  (none)")
for txt, n in odd:
    print(f"  {txt!r:<12} {n}")

con.close()