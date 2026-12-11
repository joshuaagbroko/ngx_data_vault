#!/usr/bin/env python3
"""
05f_delisted.py

Read-only. Quantifies survivorship using the NGX delisted list.

Reports:
  1. Date parsing status, with ambiguous and year-only entries flagged.
  2. Delistings inside the sample window (1 Jan 2000 to 16 May 2025), by
     year, reason category, and date clusters (regulatory sweeps).
  3. Delisted names that match a company-list or stock-file name.
     Each match is a contradiction to resolve.
  4. Duplicate entries and entries after the window.

Writes qc/delisted_parsed.csv.

Run from the project root:
    python scripts/05f_delisted.py
"""
import csv
import re
import sys
from collections import Counter
from datetime import date, datetime

import duckdb

from common import DB_PATH, QC_DIR, RAW_DIR

SRC = RAW_DIR / "ngx_delisted.csv"
WIN_LO, WIN_HI = date(2000, 1, 1), date(2025, 5, 16)


def parse_date(s):
    s = (s or "").strip()
    if not s:
        return None, "blank"
    if re.fullmatch(r"\d{4}", s):
        return date(int(s), 7, 1), "year_only"
    m = re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{2,4})", s)
    if m:
        y = int(m.group(3))
        y = y + 2000 if y < 100 else y
        return datetime.strptime(f"{m.group(1)} {m.group(2)} {y}", "%d %b %Y").date(), "ok"
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12:
            return date(y, b, a), "day_first"
        if b > 12:
            return date(y, a, b), "month_first"
        return date(y, a, b), "ambiguous"
    return None, "unparsed"


def category(reason):
    r = (reason or "").lower()
    if any(w in r for w in ("merg", "acquir", "absorb", "nationalis")):
        return "merger_or_acquisition"
    if "voluntary" in r:
        return "voluntary"
    if any(w in r for w in ("regulat", "licence", "naicom", "ngx", "nse")):
        return "regulatory"
    return "other"


def norm(s):
    s = re.sub(r"\bPLC\.?\b", "", (s or "").upper())
    return re.sub(r"[^A-Z0-9]", "", s)


def match(key, names):
    if len(key) < 8:
        return None
    if key in names:
        return names[key]
    for k, v in names.items():
        if len(k) >= 8 and (k.startswith(key) or key.startswith(k)):
            return v
    return None


def main() -> int:
    QC_DIR.mkdir(exist_ok=True)
    if not SRC.exists():
        print(f"Missing {SRC.name}. Save the delisted list there first.")
        return 1

    lines = SRC.read_text(encoding="utf-8", errors="replace").splitlines()
    delim = "\t" if "\t" in lines[0] else ","
    rows = [{k.strip(): (v or "").strip() for k, v in r.items() if k}
            for r in csv.DictReader(lines, delimiter=delim)]

    recs = []
    for r in rows:
        name = r.get("Company", "")
        raw_d = r.get("Date Delisted", "")
        reason = r.get("Reason for Delisting", "")
        d, status = parse_date(raw_d)
        recs.append({
            "company": name, "date_raw": raw_d, "date": d, "status": status,
            "category": category(reason), "reason": reason,
            "in_window": d is not None and WIN_LO <= d <= WIN_HI,
            "key": norm(name),
        })

    con = duckdb.connect(str(DB_PATH), read_only=True)
    cnames = {norm(n): n for (n,) in con.execute(
        'SELECT DISTINCT trim("CompanyName") FROM raw_company').fetchall() if n}
    snames = {norm(n): n for (n,) in con.execute(
        'SELECT DISTINCT trim("Company Name") FROM raw_stocks').fetchall() if n}
    con.close()

    dup_keys = Counter((r["key"], r["date"]) for r in recs)
    for r in recs:
        r["matched"] = match(r["key"], cnames) or match(r["key"], snames) or ""
        r["duplicate"] = dup_keys[(r["key"], r["date"])] > 1

    with (QC_DIR / "delisted_parsed.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company", "date_raw", "date", "parse_status", "category",
                    "reason", "in_window", "matched_name", "duplicate"])
        for r in recs:
            w.writerow([r["company"], r["date_raw"], r["date"], r["status"],
                        r["category"], r["reason"], r["in_window"],
                        r["matched"], r["duplicate"]])

    print(f"Entries: {len(recs)}")
    print("Parse status:", dict(Counter(r["status"] for r in recs)))

    win = [r for r in recs if r["in_window"]]
    print(f"\nDelistings in window {WIN_LO} to {WIN_HI}: {len(win)}")
    print("  by category:", dict(Counter(r["category"] for r in win)))
    print("  by year:")
    for y, n in sorted(Counter(r["date"].year for r in win).items()):
        print(f"    {y}  {n}")
    print(f"  year-only entries placed at 1 July: {sum(r['status']=='year_only' for r in win)}")
    print(f"  ambiguous dates (month-first assumed): {sum(r['status']=='ambiguous' for r in recs)}")

    clusters = Counter(r["date"] for r in win if r["date"])
    print("\nLargest delisting dates (regulatory sweeps appear as clusters):")
    for d, n in clusters.most_common(8):
        print(f"  {d}  {n}")

    print("\nContradictions: delisted names that match a current company or stock-file name")
    hits = [r for r in recs if r["matched"]]
    if not hits:
        print("  (none)")
    for r in hits:
        print(f"  {r['company']:<40} delisted {r['date_raw']:<12} matched '{r['matched']}'")

    print("\nDuplicates:")
    for r in recs:
        if r["duplicate"]:
            print(f"  {r['company']}  {r['date_raw']}")

    after = [r for r in recs if r["date"] and r["date"] > WIN_HI]
    print(f"\nDelisted after {WIN_HI}: {len(after)}")
    for r in after:
        print(f"  {r['company']:<40} {r['date_raw']}")

    print("\nWritten: qc/delisted_parsed.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())