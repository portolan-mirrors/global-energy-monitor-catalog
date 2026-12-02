#!/usr/bin/env python3
"""Every relative link, asset href and Markdown link resolves to a file.

This catches the most common hand-edit mistake: adding a child link before the
directory it points at exists. Dependency-free and offline, so it runs in
milliseconds on a clean checkout.

CI clones the metadata and not the bytes, because .gitignore keeps data out of
git. Set CI_LIGHT=1 there. It exempts asset hrefs with a data suffix, and
nothing else. Every structural link still resolves. Leave CI_LIGHT unset
locally, where the bytes are on disk, and the gate checks every href.

The Markdown walk matters as much as the STAC walk. The READMEs and agent
guides carry hundreds of hand-written cross-links between collections, and a
collection that moves to a different theme breaks every `../../` path that
points at it. Nothing else catches that.

Run: python3 tests/test_links.py
"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]
# Data bytes are staged outside the published tree (data_dir) and uploaded by
# tools/upload_data.py to the same relative key. A data href therefore resolves
# against data_dir, not against catalog/.
DATA_DIR = (ROOT / config["data_dir"]).resolve() if config.get("data_dir") else None

errors: list[str] = []
skipped = 0

CI_LIGHT = os.environ.get("CI_LIGHT") == "1"
# The exemption reads the suffix and nothing else. A directory rule or a path
# prefix rule widens on its own as the catalog grows. This tuple does not.
DATA_SUFFIXES = (
    ".parquet", ".pmtiles", ".tif", ".tiff", ".copc.laz", ".laz", ".gpkg",
    ".zarr", ".geojsonl", ".shp", ".zip",
)


def is_remote(href: str) -> bool:
    return "://" in href or href.startswith(("#", "mailto:"))


def is_unpublished_data(href: str) -> bool:
    """True when href points at a file kept out of git on purpose."""
    return CI_LIGHT and href.lower().endswith(DATA_SUFFIXES)


def resolves(doc_path: Path, href: str) -> bool:
    """A relative href exists in catalog/, or, for data, in data_dir."""
    if (doc_path.parent / href).resolve().exists():
        return True
    if DATA_DIR and href.lower().endswith(DATA_SUFFIXES):
        rel = (doc_path.parent / href).resolve().relative_to(BASE.resolve())
        return (DATA_DIR / rel).exists()
    return False


def stac_documents() -> list[Path]:
    """Every STAC object under the published directory."""
    out = []
    for path in sorted(BASE.rglob("*.json")):
        if any(part.startswith(".") for part in path.relative_to(BASE).parts):
            continue
        if path.name.endswith(".style.json") or "styles" in path.parts:
            continue
        try:
            doc = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            errors.append(f"{path.relative_to(ROOT)}: invalid JSON ({exc})")
            continue
        if isinstance(doc, dict) and doc.get("type") in {
            "Catalog", "Collection", "Feature"
        }:
            out.append(path)
    return out


documents = stac_documents()
# [text](target) and [text](target "title"), skipping ![images] and [ref]: forms.
MD_LINK = re.compile(r"(?<!\!)\[[^\]\n]*\]\(\s*(<[^>\n]*>|[^()\s]+)(?:\s+[\"'(][^\n]*)?\s*\)")


def markdown_documents() -> list[Path]:
    """Every published Markdown file."""
    return [p for p in sorted(BASE.rglob("*.md"))
            if not any(part.startswith(".") for part in p.relative_to(BASE).parts)]


def md_targets(text: str):
    """Every link target in a Markdown document, with its fragment removed."""
    for match in MD_LINK.finditer(text):
        href = match.group(1).strip()
        if href.startswith("<") and href.endswith(">"):
            href = href[1:-1].strip()
        yield href


md_docs = markdown_documents()
md_checked = 0

for path in md_docs:
    rel_path = path.relative_to(ROOT)
    for href in md_targets(path.read_text()):
        if not href or is_remote(href):
            continue
        target = href.split("#", 1)[0]
        if not target:
            continue  # a link to an anchor in this same document
        if is_unpublished_data(target):
            skipped += 1
            continue
        md_checked += 1
        if not resolves(path, target):
            errors.append(f"{rel_path}: markdown link -> {href} does not exist")

checked = 0

for path in documents:
    doc = json.loads(path.read_text())
    rel_path = path.relative_to(ROOT)

    for link in doc.get("links", []):
        href = link.get("href", "")
        if not href or is_remote(href):
            continue
        if is_unpublished_data(href):
            skipped += 1
            continue
        checked += 1
        if not resolves(path, href):
            errors.append(
                f"{rel_path}: rel:{link.get('rel')} -> {href} does not exist"
            )

    for key, asset in (doc.get("assets") or {}).items():
        href = asset.get("href", "")
        if not href or is_remote(href):
            continue
        if is_unpublished_data(href):
            skipped += 1
            continue
        checked += 1
        if not resolves(path, href):
            errors.append(f"{rel_path}: asset {key} -> {href} does not exist")

if skipped:
    print(
        f"note   {skipped} data href(s) not checked: CI_LIGHT is set and the "
        "bytes live in\n       object storage, not git. Run without CI_LIGHT "
        "locally to check them."
    )

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)

print(f"OK: {checked} relative href(s) across {len(documents)} object(s), "
      f"{md_checked} markdown link(s) across {len(md_docs)} document(s)")
