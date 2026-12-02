# Global Methane Emitters Tracker: mines, terminals, extraction areas, reserves and pipelines (December 2025)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Global Energy Monitor's [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker/), December 2025 release,
as cloud-native files. 16,453 point rows across coal mines, LNG terminals, oil and gas
extraction areas and oil and gas reserves (`Oil and Gas Extraction Area` (7,396), `Coal Mine` (5,424), `Oil and Gas Reserve` (2,338), `LNG Terminal` (1,295)), plus 3,908
pipeline lines. These match GEM's own row counts exactly: a row with no usable coordinate or route
(813 points, 840 pipelines) is kept with
a NULL geometry rather than dropped, so it still answers attribute questions and still joins to
other collections, even though it cannot appear on the map. See AGENTS.md for the exact split.

GEM's [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker/) estimates methane emissions at fossil-fuel facilities
worldwide and separately links specific facilities to satellite-detected methane plumes. For gas
pipelines and LNG terminals, GEM states this is the only free and public database providing such
emissions estimates worldwide; for oil and gas extraction areas, the emissions figure comes from
Climate TRACE's modelled field emissions rather than from GEM's own direct emissions factors.

This collection's coal-mine rows are a subset of the separately mirrored
[coal mines](../coal-mines/README.md) collection (a different GEM tracker, joined by `gem_mine_id`, see
AGENTS.md). For the coal supply chain's import, export and domestic terminals, see
[coal terminals](../coal-terminals/README.md). Coal-fired power generation is not covered here: it is
the coal rows of [power plants](../../energy-transition/power-plants/README.md), since GEM's Global Coal
Plant Tracker is not mirrored as its own collection in this catalog.

**Licensing note:** the tracker's workbook has a sixth tab, "Plumes" (satellite methane plume
observations), licensed CC BY-NC-SA 4.0 plus Carbon Mapper's terms. That tab is **not** mirrored
here or anywhere else in this catalog. Every file below is built only from the other five tabs,
which GEM licenses CC BY 4.0. See [AGENTS.md](AGENTS.md) for exactly how the exclusion is enforced.

- `methane-emitters.parquet`: coal mines, LNG terminals, extraction areas and reserves, one shared schema with
  a `source_sheet`/`asset_type` column saying which sheet a row came from.
- `methane-emitters-pipelines.parquet`: pipelines, with line geometry built from GEM's WKT column.
- `methane-emitters.pmtiles`: vector tiles with layers `methane-emitters` and `methane-emitters-pipelines`.

A derived `methane_emissions_tonnes_yr` column on both files puts coal mines, LNG terminals,
extraction areas and pipelines on one shared unit (tonnes CH4 a year), so the largest methane
sources in the tracker can be ranked with one query across every asset type; see AGENTS.md recipe 2.

Licensed CC BY 4.0. Attribution: © Global Energy Monitor, CC BY 4.0. Cite as: Global Energy Monitor, Global Methane Emitters Tracker, December 2025 release.
For join keys, quirks and tested SQL, read [AGENTS.md](AGENTS.md).

## More from GEM

- [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker/) — the tracker this collection mirrors (except its "Plumes"
  tab, see the licensing note above).
- [Coal theme](https://globalenergymonitor.org/coal) — GEM's overview of coal mining, power, terminals and methane.
- GEM's interactive tracker map, referenced on the tracker page above (no separate stable URL).
- Summary tables: [Coal Mine Methane Emissions by Country](https://docs.google.com/spreadsheets/d/1UMPIaRzX9YhHvh4aEkG16Gg_-a2eYovWwCgYLyMo-Ic/edit?gid=898276556#gid=898276556), [Gas Pipeline Methane Emissions by Country/Area](https://docs.google.com/spreadsheets/d/1_Qt5nO0qd5ClCHItcdWf6ZVbgh1hK0BFOUhnHB6g9TY/edit?gid=0#gid=0).
- [GEM.Wiki](https://www.gem.wiki)
- Related GEM trackers: [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker), mirrored here as [coal mines](../coal-mines/README.md); [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker), mirrored in this catalog as the coal rows of [power plants](../../energy-transition/power-plants/README.md).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`methane-emitters.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet) | 1.2 MB |
| PMTiles | [`methane-emitters.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.pmtiles) | 23.7 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Status, normalised across all five sheets (default) | Every mine, terminal, extraction area, reserve and pipeline coloured by one shared status vocabulary (GEM's own per-sheet status text is in `status_norm`'s source column). |
| Kind of asset: mine, terminal, extraction area or reserve | The four point sheets this collection combines, by colour. Pipelines are not points and are shown unselected here; use the status or emissions style to see them. |
| Methane emissions, tonnes a year (points and pipelines) | The single most useful style here: every asset with an annual methane-emissions estimate, coloured on one shared scale (coal mines and LNG terminals converted from Mt/yr, extraction areas and pipelines already in tonnes/yr). Reserves have no annual rate and are not coloured; see the reserves style for their one-off potential. |
| Oil and gas reserves: potential methane if fully extracted | Mines, terminals, extraction areas and pipelines are hidden here. Each coloured point is an oil or gas reserve, by GEM's estimate of the methane that would reach atmosphere across the life of the reserve if it is extracted with current emissions factors; this is not an annual rate and is not comparable to the emissions style. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Methane Emitters Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-methane-emitters-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **December 2025** (source file `GMET_V3_12-12-2025.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Methane Emitters Tracker, December 2025 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
