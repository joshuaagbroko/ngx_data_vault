#!/usr/bin/env python3
"""
01_load_raw.py

Loads every file in data/raw/ into DuckDB exactly as delivered: every
column as text, every row tagged with its file and line number.
Nothing is parsed, converted, cleaned, or dropped here, except that
columns named in SOURCES[...]["rename"] are renamed.

Writes to vault/ngx_master.duckdb:
  raw_<kind>   one table per source file
  manifest     one row per file: sha256, size, rows, date-order check
  ingest_log   one row per run

Also writes qc/manifest.csv.

Exits with code 1 if a file can't be read, a required column is missing,
or a date column has unparseable values or series running both ways.

Run from the project root:
    python scripts/01_load_raw.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import sys

import duckdb

from common import DB_PATH, QC_DIR, RAW_DIR, ROOT, SOURCES, VAULT_DIR, date_sql


def sha256(path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_source(con: duckdb.DuckDBPyConnection, src: dict, path) -> None:
    kind = src["kind"]
    safe_path = path.as_posix().replace("'", "''")
    safe_name = path.name.replace("'", "''")
    con.execute(
        f"""
        CREATE TABLE raw_{kind} AS
        SELECT *, row_number() OVER () AS src_row, '{safe_name}' AS src_file
        FROM read_csv('{safe_path}', all_varchar = true, header = true,
                      null_padding = true, parallel = false)
        """
    )
    for old, new in src.get("rename", {}).items():
        con.execute(f'ALTER TABLE raw_{kind} RENAME COLUMN "{old}" TO "{new}"')


def check_columns(con: duckdb.DuckDBPyConnection, kind: str, required: list[str]):
    cols = [r[0] for r in con.execute(f"DESCRIBE raw_{kind}").fetchall()]
    missing = [c for c in required if c not in cols]
    return missing, cols


def date_order_check(con: duckdb.DuckDBPyConnection, src: dict):
    """
    Returns (unparseable_count, series whose dates run both up and down
    in file order). A wrong date format shows up in the second number.
    """
    kind, key, dcol = src["kind"], src["key_col"], src["date_col"]
    dexpr = date_sql(f'"{dcol}"', src["date_fmt"])
    cte = f"""
        WITH d AS (
            SELECT "{key}" AS k, src_row, "{dcol}" AS raw_date,
                   {dexpr} AS dt
            FROM raw_{kind}
        ),
        w AS (
            SELECT k, raw_date, dt,
                   lag(dt) OVER (PARTITION BY k ORDER BY src_row) AS prev
            FROM d
        )
    """
    unparsed = con.execute(cte + """
        SELECT count(*) FROM w
        WHERE dt IS NULL AND trim(coalesce(raw_date, '')) <> ''
    """).fetchone()[0]
    mixed = con.execute(cte + """
        SELECT k FROM w
        WHERE prev IS NOT NULL
        GROUP BY k
        HAVING count(*) FILTER (WHERE dt > prev) > 0
           AND count(*) FILTER (WHERE dt < prev) > 0
        ORDER BY k
    """).fetchall()
    return unparsed, [r[0] for r in mixed]


def main() -> int:
    VAULT_DIR.mkdir(exist_ok=True)
    QC_DIR.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    con.execute("""
        CREATE OR REPLACE TABLE manifest (
            kind VARCHAR, file VARCHAR, sha256 VARCHAR, bytes BIGINT,
            file_modified TIMESTAMP, rows BIGINT, columns BIGINT,
            date_fmt VARCHAR, unparsed_dates BIGINT,
            mixed_order_series BIGINT, status VARCHAR
        )
    """)
    for src in SOURCES:
        con.execute(f"DROP TABLE IF EXISTS raw_{src['kind']}")

    problems: list[str] = []
    for src in SOURCES:
        kind = src["kind"]
        path = RAW_DIR / src["file"]

        if not path.exists():
            if src.get("optional"):
                print(f"[skip] {kind}: {src['file']} not in data/raw/")
            else:
                problems.append(f"{kind}: required file not found: {src['file']}")
            continue

        try:
            load_source(con, src, path)
        except duckdb.Error as e:
            first_line = str(e).splitlines()[0]
            problems.append(f"{kind}: could not read file: {first_line}")
            con.execute(
                "INSERT INTO manifest VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                [kind, src["file"], sha256(path), path.stat().st_size,
                 dt.datetime.fromtimestamp(path.stat().st_mtime),
                 None, None, src["date_fmt"], None, None, "read error"],
            )
            print(f"[fail] {kind:<14} could not read file")
            continue

        missing, cols = check_columns(con, kind, src["required"])
        rows = con.execute(f"SELECT count(*) FROM raw_{kind}").fetchone()[0]

        unparsed = mixed_n = None
        status = "ok"
        if missing:
            status = "missing columns"
            problems.append(f"{kind}: missing columns {missing}. File has: {cols}")
        elif src["date_col"]:
            unparsed, mixed = date_order_check(con, src)
            mixed_n = len(mixed)
            if unparsed or mixed_n:
                status = "date problem"
                problems.append(
                    f"{kind}: {unparsed} unparseable dates, {mixed_n} series "
                    f"with dates running both ways, e.g. {mixed[:5]}. "
                    f"Run scripts/01b_diagnose.py."
                )

        con.execute(
            "INSERT INTO manifest VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [kind, src["file"], sha256(path), path.stat().st_size,
             dt.datetime.fromtimestamp(path.stat().st_mtime), rows, len(cols),
             src["date_fmt"], unparsed, mixed_n, status],
        )
        print(f"[load] {kind:<14} {rows:>10,} rows  {len(cols):>2} cols  {status}")

    n_files = con.execute("SELECT count(*) FROM manifest").fetchone()[0]
    con.execute(f"COPY manifest TO '{(QC_DIR / 'manifest.csv').as_posix()}' (HEADER)")

    con.execute("""
        CREATE TABLE IF NOT EXISTS ingest_log
        (run_at TIMESTAMP, script VARCHAR, status VARCHAR, note VARCHAR)
    """)
    con.execute(
        "INSERT INTO ingest_log VALUES (?,?,?,?)",
        [dt.datetime.now(), "01_load_raw",
         "failed" if problems else "ok",
         "; ".join(problems) or f"{n_files} files"],
    )
    con.close()

    if problems:
        print("\nFAILED:")
        for p in problems:
            print(f"  - {p}")
        return 1

    print(f"\nOK. Raw tables written to {DB_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())