#!/usr/bin/env python3
"""Convert every sheet of every GEM tracker workbook in sources/ to raw Parquet.

The raw files are a build intermediate, not a published product. They exist so
that each collection builder reads a fast columnar file instead of re-parsing a
30 MB workbook. Nothing is renamed, recoded, or dropped here. A column whose
cells mix types (numbers and text, as GEM uses "--" or "unknown" in numeric
columns) is written as text, so no value is lost to coercion.

Output: staging/raw/<workbook stem>/<sheet name>.parquet

Run:  python3 tools/extract_raw.py [--only SUBSTRING] [--force]
"""
from __future__ import annotations

import argparse
import re
import sys
import warnings
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
RAW = ROOT / "staging" / "raw"

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


def normalise(df: pd.DataFrame) -> pd.DataFrame:
    for col in df.columns:
        s = df[col]
        if s.dtype == object:
            kinds = {type(v) for v in s.dropna().head(200000)}
            if len(kinds) > 1 or (kinds and not kinds <= {str}):
                df[col] = s.map(lambda v: None if pd.isna(v) else str(v))
    df.columns = [str(c) for c in df.columns]
    return df


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    for wb in sorted(SOURCES.glob("*.xlsx")):
        if args.only and args.only.lower() not in wb.name.lower():
            continue
        out_dir = RAW / safe(wb.stem)
        out_dir.mkdir(parents=True, exist_ok=True)
        sheets = pd.ExcelFile(wb).sheet_names
        for sheet in sheets:
            out = out_dir / f"{safe(sheet)}.parquet"
            if out.exists() and not args.force:
                continue
            df = pd.read_excel(wb, sheet_name=sheet)
            normalise(df).to_parquet(out, index=False)
            print(f"{wb.name} :: {sheet} -> {out.relative_to(ROOT)} {df.shape}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
