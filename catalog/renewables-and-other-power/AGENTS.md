# AGENTS.md — Renewables and other power trackers

Guidance for AI agents and automated clients working with GEM's renewables and other power
trackers. This page lists what the theme holds. The column-level detail, the
join keys and the tested queries are in each collection's own `AGENTS.md`, and
the rules that hold across the whole catalog are in the
[catalog agent guide](../AGENTS.md). Read both before you query.

Self: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/catalog.json`

## What this subcatalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
| `renewables-and-other-power/solar` | Utility-scale solar (phases): Global Solar Power Tracker, February 2026 | 103,940 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet` |
| `renewables-and-other-power/wind` | Wind power (phases): Global Wind Power Tracker, February 2026 | 33,248 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet` |
| `renewables-and-other-power/hydropower` | Hydropower projects (units): Global Hydropower Tracker, March 2026 | 6,772 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet` |
| `renewables-and-other-power/nuclear` | Nuclear power units: Global Nuclear Power Tracker, August 2026 | 1,825 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet` |
| `renewables-and-other-power/geothermal` | Geothermal power units: Global Geothermal Power Tracker, March 2026 | 835 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet` |
| `renewables-and-other-power/bioenergy` | Bioenergy power units: Global Bioenergy Power Tracker, September 2026 | 4,815 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet` |

Every collection id here is its path from the catalog root, as the Portolan
spec requires for a nested collection. So the id is `renewables-and-other-power/solar`,
not `solar`.

## Before you query

- Read the collection's `AGENTS.md`. It names the join keys, the status
  vocabulary, the unit of each row and the quirks that give wrong answers.
- Rows are not always facilities. Several trackers hold one row per unit,
  phase or segment. Group by the facility ID before you count facilities.
- Status vocabularies differ between trackers. Never compare status strings
  across collections without mapping them first.
- Query the GeoParquet for analysis. The PMTiles files carry a subset of
  columns for map rendering only.

## Source

GEM's theme page: [Renewables and other power](https://globalenergymonitor.org/renewables-and-other-power). GEM produces every
tracker here and is the authoritative source. All data is CC BY 4.0.
