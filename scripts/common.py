#!/usr/bin/env python3
"""Shared paths, source registry and date parsing for the NGX vault scripts."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
VAULT_DIR = ROOT / "vault"
QC_DIR = ROOT / "qc"
DB_PATH = VAULT_DIR / "ngx_master.duckdb"

# date_fmt: order of the parts in that file's dates, "M/D/Y" or "D/M/Y".
# rename:   header the file actually has -> name the scripts use.
SOURCES = [
    dict(kind="stocks", file="NGX Stocks 2000 - 2025.csv",
         date_col="Date", date_fmt="ISO", key_col="Symbol",
         required=["Symbol", "Sector", "Date", "Price", "Open", "High", "Low",
                   "Change %", "vol multiplier", "Volume", "Company Name",
                   "Market Classification", "Shares Outstanding", "Market Cap"]),
    dict(kind="indices", file="NGX Indices 2000-2025.csv",
         date_col="Date", date_fmt="D/M/Y", key_col="Index Name",
         required=["Index Name", "Date", "Price", "Open", "High", "Low", "Change %"]),
    dict(kind="inflation", file="CBN Inflation Measures (2003-2025).csv",
         date_col="Period", date_fmt="ISO", key_col="Inflation Measure",
         required=["Period", "Inflation Measure", "Value"]),
    dict(kind="bonds", file="FGN Bond 2Y and 10Y Bond Yields 2000-2025.csv", optional=True,
         date_col="Date", date_fmt="D/M/Y", key_col="Index Name",
         required=["Index Name", "Date", "Price"]),
    dict(kind="money_market", file="CBN Money Market Indicators 2006-2025.csv", optional=True,
         date_col="Period", date_fmt="M/D/Y", key_col="Indicator",
         rename={"column0": "Period"},
         required=["Period", "Indicator", "Value"]),
    dict(kind="company", file="ngx_company_list.csv", optional=True,
         date_col=None, date_fmt=None, key_col="Symbol",
         required=["Symbol", "CompanyName", "Sector", "SubSector",
                   "MarketClassification", "DateListed", "SharesOutstanding"]),
]


def date_sql(col: str, fmt: str) -> str:
    """
    SQL expression that extracts a DATE from text, or NULL if it can't.
    fmt is one of:
      'ISO'   YYYY-MM-DD  (stocks and inflation files, as delivered)
      'M/D/Y' slash dates, month first
      'D/M/Y' slash dates, day first
    Anything that matches none of these becomes NULL, never a guessed date.
    """
    if fmt == "ISO":
        return f"try_cast(trim({col}) AS DATE)"

    order = fmt.split("/")
    pattern = r"^[^0-9]*([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})"
    grp = {name: f"regexp_extract(trim({col}), '{pattern}', {i + 1})"
           for i, name in enumerate(order)}
    return (
        f"try_cast(lpad({grp['Y']}, 4, '0') || '-' || "
        f"lpad({grp['M']}, 2, '0') || '-' || "
        f"lpad({grp['D']}, 2, '0') AS DATE)"
    )