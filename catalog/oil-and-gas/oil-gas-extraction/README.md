# Global Oil and Gas Extraction Tracker: fields and field outlines (March 2026)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Global Energy Monitor's [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/), March 2026 release,
as cloud-native files. 7,673 oil and gas fields in 95 countries and areas
(`operating` (6,481), `discovered` (455), `mothballed` (240)), plus 972 mapped field outlines.

GEM describes the [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/) (GOGET) as covering oil and gas fields "from
discovery to decommissioning", with asset-level data on the location, ownership, production and reserves of
extraction projects. GEM states no capacity or size cutoff for inclusion; the tracker page has GEM's full
inclusion criteria and status definitions.

- `oil-gas-extraction.parquet`: GeoParquet 1.1, one row per field, under GEM's columns renamed to snake_case.
  7,055 rows have point geometry; 618 are kept with a NULL geometry
  and NULL bbox because GEM states no usable coordinate for them. See AGENTS.md.
- `oil-gas-extraction-outlines.parquet`: GeoParquet 1.1, one polygon per field GEM has mapped an outline for. **This is a
  subset of about one field in seven; it does not cover every field.** See AGENTS.md before computing
  any area statistic over it.
- `oil-gas-extraction.pmtiles`: vector tiles with layers `oil-gas-extraction` (points only) and `oil-gas-extraction-outlines` (polygons).

Countries with the most fields: United States (2,009), Canada (1,216), Russia (332).

Licensed CC BY 4.0. Attribution: © Global Energy Monitor, CC BY 4.0. Cite as: Global Energy Monitor, Global Oil and Gas Extraction Tracker, March 2026 release.
For join keys, quirks and tested SQL, read [AGENTS.md](AGENTS.md).

Related collections in this catalog: fields produce the gas that moves through
[gas pipelines](../gas-pipelines/README.md) and the oil and NGLs that move through
[oil and NGL pipelines](../oil-ngl-pipelines/README.md) to [LNG terminals](../lng-terminals/README.md) and
[oil-and-gas power plants](../oil-gas-plants/README.md); `owner_s` and `parent_s` join to the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection.

## More from GEM

- [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/) — GEM's tracker page, with the interactive map, dashboard,
  methodology and release notes.
- [Oil and gas](https://globalenergymonitor.org/oil-and-gas) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual fields and companies.
- Related GEM trackers: [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/),
  [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/),
  [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`oil-gas-extraction.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet) | 0.6 MB |
| PMTiles | [`oil-gas-extraction.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.pmtiles) | 5.5 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Field status (default) | GEM's status for each field, from operating back through discovered and forward to abandoned, decommissioning and cancelled; fields with no stated status fall back to a neutral khaki. |
| Fuel type: oil, gas or both | Whether a field produces oil, gas, a mix of oil and gas, or gas with condensate. |
| Onshore or offshore | Whether a field sits predominantly on land or offshore; a small number are not stated. |
| Conventional or unconventional production | Fields using conventional methods against unconventional methods (e.g. shale, tight formations); GEM does not state this for every field, shown faded. |
| Location accuracy | Exact coordinates against approximate ones (nearest known reference point); a small number of fields carry neither, shown faded. |
| Mapped field outlines | The subset of fields with a mapped outline, filled by fuel type, over every field as a faint point for context. Most fields have no mapped outline; see AGENTS.md. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Oil and Gas Extraction Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **March 2026** (source file `Global-Oil-and-Gas-Extraction-Tracker-March-2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Oil and Gas Extraction Tracker, March 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
