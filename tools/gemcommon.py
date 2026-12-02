"""Shared paths, provenance, links and STAC writing for every GEM collection.

Every collection builder under tools/collections/ imports from here, so the
facts that must agree across the catalog (providers, license wording, the
navigation links, the checksum format, the README skeleton) have one home.
Edit them here, never in a generated collection.json or README.md.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import struct
import gzip
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
SOURCES = ROOT / "sources"
RAW = ROOT / "staging" / "raw"
PUBLISH = ROOT / "staging" / "publish"
CATALOG = ROOT / "catalog"
REGISTRY = TOOLS / "sources.json"

# --- Where things live -----------------------------------------------------
REPO = "https://github.com/portolan-mirrors/global-energy-monitor-catalog"
PUBLIC_BASE = "https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog"
HOSTING_PAGE = "https://source.coop/portolan-mirrors/global-energy-monitor-catalog"
BROWSER = "https://browser.portolan-sdi.org/#/external/"
ROOT_TITLE = "Global Energy Monitor trackers"

PORTOLAN_SCHEMA = "https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json"
TABLE_EXT = "https://stac-extensions.github.io/table/v1.2.0/schema.json"
FILE_EXT = "https://stac-extensions.github.io/file/v2.1.0/schema.json"
WEB_MAP_LINKS_EXT = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
STYLE_TYPE = "application/vnd.mapbox.style+json"

# --- Provenance (attested: the About sheet of every GEM workbook) ----------
LICENSE = "CC-BY-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
GEM_LICENSE_PAGE = "https://globalenergymonitor.org/creative-commons-license"
GEM_HOME = "https://globalenergymonitor.org/"
GEM_PROVIDER = {
    "name": "Global Energy Monitor",
    "description": (
        "Non-profit research organization that builds the Global Energy "
        "Monitor trackers, asset-level databases of energy infrastructure "
        "researched from government, company and media sources and checked "
        "by regional researchers. Producer and licensor of all data here."
    ),
    "roles": ["producer", "licensor"],
    "url": GEM_HOME,
}
HOST_PROVIDER = {
    "name": "Portolan Mirrors",
    "description": (
        "Republishes the GEM tracker releases as cloud-native GeoParquet and "
        "PMTiles with documentation and map styles. Converts formats, builds "
        "point geometry from GEM's own coordinates and renames columns to "
        "snake_case; adds no records and changes no values."
    ),
    "roles": ["processor", "host"],
    "url": REPO,
}


def checksum(path: Path) -> str:
    """file:checksum as a sha2-256 multihash, hex encoded."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return "1220" + h.hexdigest()


def snake(name: str) -> str:
    """GEM column header -> snake_case published column name."""
    s = name.strip().lower()
    s = s.replace("%", "pct").replace("&", "and").replace("/", " ")
    s = s.replace("co₂", "co2").replace("m^3", "m3")
    s = re.sub(r"\(([^)]*)\)", r" \1 ", s)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return re.sub(r"_+", "_", s)


def registry() -> dict[str, Any]:
    return json.loads(REGISTRY.read_text())


def tracker(collection_id: str) -> dict[str, Any]:
    for t in registry()["collections"]:
        if t["id"] == collection_id:
            return t
    raise KeyError(collection_id)


def themes() -> list[dict[str, Any]]:
    """GEM's own six themes, in the order GEM's home page lists them."""
    return registry()["themes"]


def theme(slug_or_collection_id: str) -> dict[str, Any]:
    """The theme entry for a theme slug or for a collection id."""
    reg = registry()
    for th in reg["themes"]:
        if th["slug"] == slug_or_collection_id:
            return th
    for t in reg["collections"]:
        if t["id"] == slug_or_collection_id:
            return theme(t["theme"])
    raise KeyError(slug_or_collection_id)


def theme_collections(slug: str) -> list[dict[str, Any]]:
    """Built collections under one theme, in registry order."""
    return [t for t in registry()["collections"]
            if t.get("theme") == slug and (CATALOG / coll_path(t["id"]) / "collection.json").exists()]


def coll_path(collection_id: str) -> str:
    """Published path of a collection, which is also its STAC id.

    The Portolan spec puts a nested collection under its thematic catalog and
    makes its id the POSIX path from the catalog root. So `coal-mines` lives at
    `coal/coal-mines` and carries that as its id.
    """
    return f"{tracker(collection_id)['theme']}/{collection_id}"


def catalog_dir(collection_id: str) -> Path:
    return CATALOG / coll_path(collection_id)


def publish_dir(collection_id: str) -> Path:
    return PUBLISH / coll_path(collection_id)


def coll_url(collection_id: str) -> str:
    """Public URL prefix of one collection's files, with no trailing slash."""
    return f"{PUBLIC_BASE}/{coll_path(collection_id)}"


def icon_link(up: str, name: str, title: str) -> dict[str, Any]:
    """A `rel: icon` link to catalog/_assets/icons/<name>.png.

    The spec's logo relation. stac-js rejects image/svg+xml, so the icons are
    PNG. `up` is the relative climb from the object to the catalog root.
    """
    return {"rel": "icon", "href": f"{up}_assets/icons/{name}.png",
            "type": "image/png", "title": title}


def source_file(collection_id: str, key: str = "file") -> Path:
    t = tracker(collection_id)
    path = SOURCES / t[key]
    if not path.exists():
        raise SystemExit(f"missing source {path}; download it from {t['tracker_page']}")
    return path


def raw_dir(collection_id: str) -> Path:
    """staging/raw/<workbook stem> for a registry entry (extract_raw.py naming)."""
    t = tracker(collection_id)
    stem = Path(t.get("workbook") or t["file"]).stem
    return RAW / re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("_")


def ownership_dir() -> Path:
    """Raw sheets of the Global Energy Ownership Tracker release in sources/."""
    return raw_dir("energy-ownership")


def json_url(rel: str) -> str:
    return f"{PUBLIC_BASE}/{rel}"


def browser_url(rel: str) -> str:
    return BROWSER + json_url(rel).removeprefix("https://")


def navigation_links(rel_json: str, title: str) -> list[dict]:
    """The four navigation links every catalog and collection carries."""
    return [
        {"rel": "alternate", "href": browser_url(rel_json), "type": "text/html",
         "title": f"{title} in the Portolan data browser"},
        {"rel": "vcs", "href": REPO, "type": "text/html", "title": "Source repository"},
        {"rel": "issues", "href": f"{REPO}/issues", "type": "text/html",
         "title": "Issue tracker"},
        {"rel": "about", "href": HOSTING_PAGE, "type": "text/html",
         "title": "Hosting page on Source Cooperative"},
    ]


def nav_markdown(rel_json: str) -> str:
    return (
        f"[Open in data browser]({browser_url(rel_json)}) · "
        f"[Source repository]({REPO}) · "
        f"[Report a problem]({REPO}/issues) · "
        f"[Hosting repository]({HOSTING_PAGE})"
    )


def pmtiles_layers(path: Path) -> dict[str, list[str]]:
    """Vector layer name -> attribute names, read from a PMTiles v3 header."""
    with path.open("rb") as fh:
        header = fh.read(127)
        if header[:7] != b"PMTiles":
            raise ValueError(f"{path} is not PMTiles v3")
        meta_off, meta_len = struct.unpack("<QQ", header[24:40])
        compression = header[97]
        fh.seek(meta_off)
        raw = fh.read(meta_len)
    if compression == 2:
        raw = gzip.decompress(raw)
    meta = json.loads(raw)
    return {
        layer["id"]: sorted(layer.get("fields", {}).keys())
        for layer in meta.get("vector_layers", [])
    }


def _luminance(hex_colour: str) -> float | None:
    if not (isinstance(hex_colour, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", hex_colour)):
        return None
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(colour):
    """A stroke that separates `colour` from both light and dark basemaps."""
    lum = _luminance(colour)
    if lum is None:
        return "rgba(20,20,20,0.55)"
    return "rgba(20,20,20,0.6)" if lum > 0.18 else "rgba(255,255,255,0.85)"


def _mirror(expr):
    """Same match/step structure as a colour expression, with contrast strokes."""
    if isinstance(expr, str):
        return _contrast(expr)
    if not isinstance(expr, list) or not expr:
        return "rgba(20,20,20,0.55)"
    if expr[0] == "match":
        out = ["match", expr[1]]
        pairs = expr[2:-1]
        for i in range(0, len(pairs), 2):
            out += [pairs[i], _mirror(pairs[i + 1])]
        return out + [_mirror(expr[-1])]
    if expr[0] == "step":
        out = ["step", expr[1], _mirror(expr[2])]
        for i in range(3, len(expr) - 1, 2):
            out += [expr[i], _mirror(expr[i + 1])]
        return out
    return "rgba(20,20,20,0.55)"


def polish_styles(coll_dir: Path) -> None:
    """Catalog-wide legibility pass over every style of a collection.

    Every circle layer coloured by match/step gets a per-class stroke that
    contrasts with its own fill (dark ring on pale classes, light ring on dark
    ones), and a stroke at least 0.4 px wide from zoom 0, so the palette ends
    (e.g. #fef0d9, #440154) stay visible on light and dark basemaps alike.
    Idempotent. Runs inside write_collection, before style checksums.
    """
    for path in sorted((coll_dir / "styles").glob("*.json")):
        style = json.loads(path.read_text())
        changed = False
        for layer in style.get("layers", []):
            if layer.get("type") != "circle":
                continue
            paint = layer.setdefault("paint", {})
            colour = paint.get("circle-color")
            if not (isinstance(colour, list) and colour and colour[0] in ("match", "step")):
                continue
            stroke = _mirror(colour)
            if paint.get("circle-stroke-color") != stroke:
                paint["circle-stroke-color"] = stroke
                changed = True
            width = ["interpolate", ["linear"], ["zoom"], 0, 0.4, 6, 0.6, 10, 0.9, 14, 1.2]
            if paint.get("circle-stroke-width") != width:
                paint["circle-stroke-width"] = width
                changed = True
            paint.pop("circle-stroke-opacity", None)
        if changed:
            path.write_text(json.dumps(style, indent=2, ensure_ascii=False) + "\n")


def style_asset(coll_dir: Path, filename: str, title: str, default: bool,
                description: str) -> dict:
    path = coll_dir / "styles" / filename
    return {
        "href": f"./styles/{filename}",
        "type": STYLE_TYPE,
        "title": title,
        "description": description,
        "roles": ["style", "default"] if default else ["style"],
        "file:size": path.stat().st_size,
        "file:checksum": checksum(path),
    }


def write_collection(
    *,
    collection_id: str,
    title: str,
    description: str,
    keywords: list[str],
    bbox: list[float],
    release_date: str,
    row_count: int,
    columns: list[dict],
    data_path: Path,
    data_title: str,
    pmtiles_path: Path,
    pmtiles_title: str,
    styles: list[dict],
    extra_assets: dict | None = None,
    extra_links: list[dict] | None = None,
    primary_geometry: str = "geometry",
    extra_fields: dict | None = None,
) -> dict:
    """Write catalog/<id>/collection.json and return it.

    ``styles`` is a list of {"file", "title", "description", "default"}; the
    style JSON files must already exist under catalog/<id>/styles/.
    ``release_date`` is the GEM release (YYYY-MM-DD) and becomes the temporal
    extent; ``updated`` is the build time.
    """
    t = tracker(collection_id)
    cpath = coll_path(collection_id)
    th = theme(collection_id)
    coll_dir = CATALOG / cpath
    coll_dir.mkdir(parents=True, exist_ok=True)
    rel = f"{cpath}/collection.json"
    up = "../" * (cpath.count("/") + 1)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    layers = pmtiles_layers(pmtiles_path)

    assets: dict[str, Any] = {
        "data": {
            "href": f"./{data_path.name}",
            "type": "application/vnd.apache.parquet",
            "title": data_title,
            "roles": ["data"],
            "file:size": data_path.stat().st_size,
            "file:checksum": checksum(data_path),
            "table:primary_geometry": primary_geometry,
            "table:row_count": row_count,
        },
        "pmtiles": {
            "href": f"./{pmtiles_path.name}",
            "type": "application/vnd.pmtiles",
            "title": pmtiles_title,
            "roles": ["visual"],
            "file:size": pmtiles_path.stat().st_size,
            "file:checksum": checksum(pmtiles_path),
            "pmtiles:layers": list(layers),
        },
    }
    if not any(s["default"] for s in styles) or sum(s["default"] for s in styles) != 1:
        raise ValueError("exactly one style must be the default")
    polish_styles(coll_dir)
    for s in styles:
        key = "style-" + Path(s["file"]).stem
        assets[key] = style_asset(coll_dir, s["file"], s["title"], s["default"],
                                  s["description"])
    thumb = coll_dir / "thumbnail.png"
    if thumb.exists():
        assets["thumbnail"] = {
            "href": "./thumbnail.png", "type": "image/png",
            "title": "Thumbnail rendered from the default style",
            "roles": ["thumbnail"],
            "file:size": thumb.stat().st_size, "file:checksum": checksum(thumb),
        }
    if extra_assets:
        assets.update(extra_assets)

    links = [
        {"rel": "root", "href": f"{up}catalog.json", "type": "application/json",
         "title": ROOT_TITLE},
        {"rel": "parent", "href": "../catalog.json", "type": "application/json",
         "title": f"{th['title']} trackers"},
        {"rel": "self", "href": json_url(rel), "type": "application/json", "title": title},
        icon_link(up, collection_id, f"{title} icon"),
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
         "title": "Collection README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
         "title": "Collection agent guide"},
        {"rel": "via", "href": t["tracker_page"], "type": "text/html",
         "title": f"{t['tracker_name']}, Global Energy Monitor (source page and download form)"},
        {"rel": "license", "href": LICENSE_URL, "type": "text/html",
         "title": "Creative Commons Attribution 4.0 International"},
        {"rel": "pmtiles", "href": f"./{pmtiles_path.name}",
         "type": "application/vnd.pmtiles", "title": pmtiles_title,
         "pmtiles:layers": list(layers)},
        *navigation_links(rel, title),
    ]
    if extra_links:
        links.extend(extra_links)

    coll: dict[str, Any] = {
        "type": "Collection",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN_SCHEMA, TABLE_EXT, FILE_EXT, WEB_MAP_LINKS_EXT],
        "id": cpath,
        "title": title,
        "description": description,
        "license": LICENSE,
        "keywords": keywords,
        "providers": [GEM_PROVIDER, HOST_PROVIDER],
        "extent": {
            "spatial": {"bbox": [[round(v, 6) for v in bbox]]},
            "temporal": {"interval": [[f"{release_date}T00:00:00Z", f"{release_date}T00:00:00Z"]]},
        },
        "updated": now.isoformat().replace("+00:00", "Z"),
        "gem:release": t["release"],
        "gem:source_file": t["file"],
        "table:primary_geometry": primary_geometry,
        "table:row_count": row_count,
        "table:columns": columns,
        "assets": assets,
        "links": links,
    }
    if extra_fields:
        coll.update(extra_fields)
    (coll_dir / "collection.json").write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
    return coll


def citation(collection_id: str) -> str:
    t = tracker(collection_id)
    return t.get("citation") or f"Global Energy Monitor, {t['tracker_name']}, {t['release']} release."


def write_readme(collection_id: str, body_markdown: str) -> None:
    """README.md = generated header + builder-supplied body + provenance footer.

    The builder owns the body. Never edit README.md by hand; edit the builder.
    """
    t = tracker(collection_id)
    cpath = coll_path(collection_id)
    coll = json.loads((CATALOG / cpath / "collection.json").read_text())
    rel = f"{cpath}/collection.json"
    a = coll["assets"]
    size = lambda b: f"{b / 1e6:.1f} MB"  # noqa: E731
    styles = [v for k, v in a.items() if k.startswith("style-")]
    style_rows = "\n".join(
        f"| {s['title']}{' (default)' if 'default' in s['roles'] else ''} | {s['description']} |"
        for s in styles
    )
    text = f"""# {coll['title']}

{nav_markdown(rel)}

{body_markdown.strip()}

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`{Path(a['data']['href']).name}`]({PUBLIC_BASE}/{cpath}/{Path(a['data']['href']).name}) | {size(a['data']['file:size'])} |
| PMTiles | [`{Path(a['pmtiles']['href']).name}`]({PUBLIC_BASE}/{cpath}/{Path(a['pmtiles']['href']).name}) | {size(a['pmtiles']['file:size'])} |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
{style_rows}

## Source and license

This is a **mirror**. [Global Energy Monitor]({GEM_HOME}) produces the
{t['tracker_name']} and is the authoritative source. Get the original
workbook from the [tracker page]({t['tracker_page']}), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **{t['release']}** (source file `{t['file']}`).

License: [Creative Commons Attribution 4.0 International]({LICENSE_URL}),
as stated in the workbook's About sheet and on GEM's
[license page]({GEM_LICENSE_PAGE}).

Cite as: *{citation(collection_id)}*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
"""
    (CATALOG / cpath / "README.md").write_text(text)
