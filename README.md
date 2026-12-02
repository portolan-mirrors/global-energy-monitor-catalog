# global-energy-monitor-catalog

The git-backed [Portolan](https://www.portolan-sdi.org/) catalog that mirrors
[Global Energy Monitor](https://globalenergymonitor.org/) (GEM) tracker
releases as cloud-native GeoParquet and PMTiles, with map styles and
documentation.

Published catalog: **[source.coop/portolan-mirrors/global-energy-monitor-catalog](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)**
(open in the [data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/catalog.json)).

GEM groups its own trackers into six themes. This catalog uses the same six, in
GEM's order, and every collection sits under its theme:

| Subcatalog | What it holds |
|---|---|
| `coal/` | coal mines with mapped boundaries, coal terminals, methane emitters |
| `oil-and-gas/` | extraction fields, gas pipelines, oil and NGL pipelines, LNG terminals, LNG carriers, oil and gas power plants |
| `renewables-and-other-power/` | solar, wind, hydropower, nuclear, geothermal, bioenergy |
| `heavy-industry/` | iron and steel plants, cement plants, iron ore mines, chemical plants |
| `energy-transition/` | power plants of every fuel, from GEM's Integrated Power Tracker |
| `finance-and-corporates/` | energy ownership, coal project finance, gas finance |

A collection's STAC id is its path from the catalog root, for example
`coal/coal-mines`, which is what the Portolan spec requires for a nested
collection. The published [catalog README](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)
has the full table with row counts and the release each collection mirrors.

`tools/sources.json` is the registry: the six themes, every GEM tracker, the
release each collection mirrors, and the trackers not yet mirrored.

## Layout

| Path | What it is | Published? | In git? |
|---|---|---|---|
| `catalog/` | STAC JSON, READMEs, agent guides, styles, thumbnails, icons | yes, 1:1 | yes |
| `staging/publish/` | built GeoParquet and PMTiles | yes, by `upload_data.py` | no |
| `sources/` | GEM's original downloads (xlsx, zip) | **never** | no |
| `staging/raw/` | per-sheet Parquet extracted from the workbooks | never | no |
| `tools/` | build pipeline, publisher, release watcher | never | yes |
| `tests/` | gates run by CI and before every publish | never | yes |

GEM's original files are never redistributed. Each collection links to its
GEM tracker page, which is where people download the workbooks.

## Build

```bash
python -m venv .venv && . .venv/bin/activate
pip install duckdb pandas pyarrow openpyxl geopandas pyogrio matplotlib \
            geoparquet-io tylertoo 'rashid>=0.4.0,<0.5.0' stac-check
# put the GEM downloads in sources/ (file names: tools/sources.json)
python tools/extract_raw.py
for b in tools/collections/build_*.py; do python "$b"; done
python tools/icons.py
python tools/make_catalog.py
python tests/run_all.py
```

Tiles are built with [tylertoo](https://github.com/geoparquet-io/tylertoo);
each collection's AGENTS.md records the exact command. `tools/icons.py` draws
every catalog, subcatalog and collection icon with Pillow; run it with
`--sheet` to review them all on a light and a dark ground.

## Keeping it in sync with GEM

GEM's downloads sit behind a short registration form, so no job can fetch a
new workbook. The loop is:

1. **Detect.** `.github/workflows/release-watch.yml` runs weekly. It runs
   `tools/check_releases.py` against each tracker page's "most recent release"
   sentence and keeps one issue open listing the collections that are behind.
2. **Download.** A maintainer downloads the new file from the linked page into
   `sources/`.
3. **Rebuild.** `python tools/refresh.py <id>` updates `tools/sources.json`,
   re-extracts, reruns the builder and runs every gate. The legend-vs-data check
   catches a new status value or an empty class.
4. **Upload data.** `python tools/upload_data.py --confirm` (never deletes).
5. **Merge.** Merging a change to `catalog/` runs `publish.yml`. It checks that
   every data asset is already in the bucket, publishes the metadata through
   Source Cooperative OIDC, then reruns every documented query against the live
   files.

The same weekly workflow fails and opens an issue if the bucket drifts from
`main` or a documented query stops working.

## Contributing

Pull requests are welcome. CI runs [rashid](https://pypi.org/project/rashid/)
(Portolan conformance), stac-check, the link check and the style check. Report
a problem with the mirror in the
[issue tracker](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues).
Report a problem with a record to GEM through the error form on its tracker
page.

## License

The data is © Global Energy Monitor, licensed
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) per each workbook's
About sheet. GEM notes that solar records carrying TransitionZero IDs derive
partly from a CC BY-NC 4.0 source; see `catalog/energy-transition/power-plants/AGENTS.md`. The
catalog metadata, styles and tooling are Apache-2.0 (`LICENSE`). GEM does not
endorse this mirror.
