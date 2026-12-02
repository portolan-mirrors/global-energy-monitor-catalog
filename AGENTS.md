<!-- ops-sync:begin — synced from portolan-sdi/portolan-ops. Edit there, not here. -->
# Portolan agent norms

All agents MUST read this document before starting work, with no exceptions, ever. (Claude Code does not read `AGENTS.md` but imports this file via a one-line `CLAUDE.md`.) Most of this content is synced downstream from `portolan-ops`. Put repo-specific instructions in `AGENTS.md`, never in `CLAUDE.md`, which the sync overwrites.

## Ground rules

Agents MUST read the complete contents of [norms](https://github.com/portolan-sdi/portolan-ops/blob/main/norms) and [policies](https://github.com/portolan-sdi/portolan-ops/blob/main/policies/) before starting work, with no exceptions, ever.

The [portolan-spec](https://github.com/portolan-sdi/portolan-spec) repo is the absolute ground truth for the Portolan spec. All other tools are downstream of it.

Before documenting any command, flag, or API, verify that it exists.

Use conventional commits always.

All tickets and PRs MUST follow the [templates](https://github.com/portolan-sdi/portolan-ops/blob/main/templates/).

GitHub applies issue forms only in the web UI. With `gh issue create`, write each form field as a `### <field label>` heading, in the form's order. Include `### Priority` with one of `P0` to `P3` from the [priority rubric](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/repos.md#priority). Pass the form's type label with `--label`, and pass the body with `--body-file`. The writing hook denies a body that skips its form, and issue governance flags one.

## Org-wide facts

The canonical homepage is <https://www.portolan-sdi.org/>. Canonical URLs live in [copy/urls.md](https://github.com/portolan-sdi/portolan-ops/blob/main/copy/urls.md). Do not hardcode variants.

Community discussion happens in the [Portolan Google Group](https://groups.google.com/g/portolan) and the [Portolan channel](https://cloudnativegeo.slack.com/archives/C0A1JBH9529) in Cloud-Native Geo Slack. Planning happens in [org-level GitHub projects](https://github.com/orgs/portolan-sdi/projects/1).

Files between `ops-sync` markers are synced from [portolan-ops](https://github.com/portolan-sdi/portolan-ops). They are overwritten on every sync run. To change one, edit it in portolan-ops.

One canonical home per fact. If a value like a color, URL, or policy line exists in portolan-ops, link to it rather than copying it.
<!-- ops-sync:end -->

## This Repository

The git-backed Portolan mirror of Global Energy Monitor tracker releases,
published to `s3://portolan-mirrors/global-energy-monitor-catalog` and served at
https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog.

### Catalog shape: six thematic subcatalogs

GEM groups its own trackers into six themes on its website. This catalog uses
the same six, in the order GEM's home page lists them: Coal, Oil and gas,
Renewables and other power, Heavy industry, Energy transition, Finance and
corporates. `tools/sources.json` holds the themes and gives every collection a
`theme`.

Each theme is a subcatalog at `catalog/<slug>/`, and every collection lives at
`catalog/<slug>/<id>/`. A collection's STAC id is its path from the catalog
root, which is what the Portolan spec requires for a nested collection. The
coal mines collection has the id `coal/coal-mines`.

Use the helpers in `tools/gemcommon.py` for every path. `coll_path(id)` gives
the published path, `catalog_dir(id)` and `publish_dir(id)` give the two
directories, and `coll_url(id)` gives the public URL prefix. Never join
`CATALOG / id` or `PUBLISH / id` yourself, because that gives the old flat path.

A collection moves theme by changing `theme` in `tools/sources.json` and
rebuilding. The old directory does not move itself: delete it, and delete the
stale objects in the bucket, because neither `publish.py` nor `upload_data.py`
ever deletes.

### Icons

Every catalog, subcatalog and collection carries a `rel: "icon"` link to
`catalog/_assets/icons/<name>.png`. The spec uses `icon` as the logo relation
and notes that stac-js rejects `image/svg+xml`, so the icons are PNG.

`tools/icons.py` draws all of them from plain geometry with Pillow. One hue per
theme, a white glyph per collection. Run `python tools/icons.py --sheet` to also
write `staging/icon-sheet-light.png` and `staging/icon-sheet-dark.png`, and look
at both before you change a glyph. A new collection needs a glyph function and
an entry in `GLYPHS`; without one it has no icon.

The icons are this project's own drawings. GEM's logo is not used.

### The publish boundary

`catalog/` is the published catalog. Everything in it is published, and
nothing outside it ever is. Data is staged in `staging/publish/` and uploaded
by `tools/upload_data.py`, whose suffix allow-list admits only `.parquet` and
`.pmtiles`. Never move a file into `catalog/` to make it publish.

### Removing a published object

`tools/publish.py` and `tools/upload_data.py` never delete. Renaming a file or
moving a collection therefore leaves the old object in the bucket, still served
at its old URL. `tools/prune_bucket.py` is the one tool that deletes. It lists
the bucket, subtracts the keys this checkout produces, and removes the rest.
Run it only after a successful publish, never before one, and read its dry run
first.

### GEM's original files are never published

The user decided that collections link to GEM's tracker pages and never
rehost the xlsx or zip downloads. Do not add a `source`-role asset pointing at
a GEM file, do not upload anything from `sources/`, and do not widen the
upload allow-list. `sources/` is gitignored.

### How metadata reaches the bucket: publish on merge

`.github/workflows/publish.yml` runs `tools/publish.py --confirm` on every
push to `main` that changes `catalog/**`, using Source Cooperative OIDC (repo
variable `SOURCE_SA_ID`, environment `source-coop`). Before uploading it runs
`tools/check_sync.py --data-only`, which refuses to publish metadata whose data
assets are not already in the bucket. Data uploads are manual
(`tools/upload_data.py --confirm`), because GEM downloads are form-gated and CI
cannot fetch them. This repository publishes with `tools/publish.py`, not
`portolan push`.

### Generated files: edit the generator

Every file under `catalog/` is generated. Edit the generator, never the output:

- `catalog/catalog.json`, `catalog/README.md`, `catalog/AGENTS.md` and every
  `catalog/<theme>/catalog.json`, `README.md` and `AGENTS.md`:
  `tools/make_catalog.py`
- `catalog/<theme>/<id>/**`: `tools/collections/build_<id>.py`, using shared code
  in `tools/gemcommon.py` (providers, links, checksums, README skeleton)
- `catalog/_assets/icons/*.png`: `tools/icons.py`
- the tracker registry and the theme list: `tools/sources.json`

### Builders must not hardcode data

A builder computes every number its docs quote at build time and reads
release names from `tools/sources.json`, so `tools/refresh.py` can rebuild a
new GEM release with no edits. `tests/test_styles.py` fails when a legend class
has no rows; `tests/test_queries.py` runs every ```sql fence in the published
docs (locally against `staging/publish/`, or live with `GEM_QUERY_REMOTE=1`).

### Rows without usable geometry are kept, not dropped

GEM tracks some assets without a usable coordinate. A builder keeps every such
row, with NULL `geometry` and NULL `bbox`. It never drops the row. The
published `table:row_count` must equal GEM's own row count for the release.

The reason is that the attributes still answer most questions. A field without
a coordinate still has an operator, a status and a capacity. The row also still
joins to other collections by its GEM ID.

This applies to a blank coordinate cell and to a sentinel value such as `-`,
`--`, `unknown` or `approximate`. Keep GEM's original text in a `*_text`
companion column when the cell holds text. GeoParquet 1.1, `gpio` and `rashid`
all accept a null-geometry row. `tylertoo` skips it with a warning, so the
tiles carry only the rows that have geometry.

State three numbers in the collection's README and AGENTS: the total row count,
the null-geometry count, and the count that reaches the tiles. Compute all
three at build time. Follow the wording in `catalog/gas-pipelines/AGENTS.md`,
which is the precedent.

### Tiling

Use tylertoo for PMTiles, not tippecanoe (maintainer decision). Record the
command in the collection's AGENTS.md.

### Adding a collection

1. Set `"built": true` and fill in `theme`, `release_date`, `file_pattern` and
   `citation` in `tools/sources.json`. The `theme` must be one of the six slugs
   in the same file. Put the collection in the theme GEM puts the tracker in.
2. Copy the closest builder (points: `build_lng-terminals.py`; lines:
   `build_gas-pipelines.py`; two layers: `build_coal_mines.py`) to
   `tools/collections/build_<id>.py`.
3. Give it at least 3 styles (5 or more when the data supports them), a palette
   distinct from its siblings, and a `match` or `step` colour on a circle or fill
   layer for the browser legend.
4. Add a glyph to `tools/icons.py` and name it in `GLYPHS` under the collection
   id, then run `python tools/icons.py --sheet` and look at both sheets.
5. Run the builder, `tools/icons.py`, `tools/make_catalog.py` and
   `tests/run_all.py`.

### Licensing carve-outs

All data here is CC BY 4.0, with two notes GEM itself makes. TransitionZero
(CC BY-NC 4.0) and wiki-solar (proprietary) derived solar rows are flagged in
power-plants. The Global Methane Emitters Tracker "Plumes" tab is CC
BY-NC-SA 4.0 plus Carbon Mapper terms: never mirror that tab.

### The gates

`python tests/run_all.py` runs every gate. Two of them catch the mistakes that
reach the bucket:

- `tests/test_boundary.py` walks the whole catalog. It compares every asset's
  recorded size and checksum with the bytes on disk, refuses a `source`-role
  asset or an href pointing at a workbook format, holds the style floor, and
  checks that every collection is reachable from the root through exactly one
  theme catalog.
- `tests/test_links.py` resolves every relative href in the STAC JSON **and**
  every relative link in the published Markdown. The READMEs carry hundreds of
  hand-written cross-links between collections, and moving a collection to a
  different theme breaks every `../../` path that points at it.

### The conformance allow-list

`ACCEPTED` in `tests/test_conformance.py` ships empty. Never add an entry
without a row in `docs/conformance.md` and a tracking issue.
