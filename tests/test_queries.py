#!/usr/bin/env python3
"""Every ```sql recipe in a published AGENTS.md or README.md must run and return rows.

The recipes read the public URLs under public_base. Before the data is
uploaded, or when GEM_QUERY_LOCAL=1, the public prefix is rewritten to the
local staging tree (data_dir), so the same text is tested before and after
publishing. In CI (CI_LIGHT=1, no staged data, no network wanted) it skips
unless GEM_QUERY_REMOTE=1, which the scheduled check sets to test the live
bucket.

Mark a fence that should not be run with an HTML comment on the line before
it: <!-- no-test -->. A fence that should return zero rows: <!-- empty-ok -->.

Run: python3 tests/test_queries.py
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from publish import load_config  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]
PUBLIC = config["public_base"].rstrip("/")
DATA = (ROOT / config.get("data_dir", "staging/publish")).resolve()

FENCE = re.compile(r"(<!--\s*(no-test|empty-ok)\s*-->\s*\n)?```sql\n(.*?)```", re.S)

remote = os.environ.get("GEM_QUERY_REMOTE") == "1"
if os.environ.get("CI_LIGHT") == "1" and not remote:
    print("skip: CI_LIGHT is set and GEM_QUERY_REMOTE is not; no data to query")
    raise SystemExit(0)

try:
    import duckdb
except ImportError:
    print("error  duckdb is not installed: pip install duckdb")
    raise SystemExit(1)

errors: list[str] = []
ran = 0
for doc in sorted(BASE.rglob("*.md")):
    text = doc.read_text()
    for m in FENCE.finditer(text):
        marker, sql = m.group(2), m.group(3)
        if marker == "no-test":
            continue
        if not remote:
            sql = sql.replace(PUBLIC, DATA.as_posix())
        con = duckdb.connect()
        try:
            # duckdb.extract_statements parses quoted ';' correctly.
            rows = None
            for stmt in duckdb.extract_statements(sql):
                res = con.execute(stmt)
                try:
                    rows = res.fetchall()
                except duckdb.Error:
                    rows = None
            ran += 1
            if not rows and marker != "empty-ok":
                errors.append(f"{doc.relative_to(ROOT)}: query returned no rows:\n{sql.strip()[:300]}")
        except duckdb.Error as exc:
            errors.append(f"{doc.relative_to(ROOT)}: query failed: {exc}\n{sql.strip()[:300]}")
        finally:
            con.close()

if errors:
    print("\n\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {ran} documented quer{'y' if ran == 1 else 'ies'} ran and returned rows "
      f"({'live bucket' if remote else 'local staging'})")
