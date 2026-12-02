# Global Integrated Power Tracker, September 2026: power plant units and phases worldwide

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is the world generating electricity, from any fuel? This collection holds every
unit or phase of every power plant in GEM's Global Integrated Power Tracker,
September 2026 release: **183,404 rows** at 145,596 locations in
226 countries and areas. 128,100 rows are operating, totalling
8,718,912 MW of nameplate capacity.

GEM's [Global Integrated Power Tracker](https://globalenergymonitor.org/projects/global-integrated-power-tracker/) merges its single-fuel power
trackers (coal, oil and gas, utility-scale solar, wind, hydropower, nuclear, bioenergy and
geothermal) into one release, with each unit's status, ownership, capacity, start year and
location on the same columns across every fuel. GEM states no single capacity-inclusion
threshold for this combined release; each single-fuel tracker states its own threshold on its
own tracker page, and a row here carries whichever threshold applied to it there. **GEM's
Global Coal Plant Tracker is not mirrored as its own collection in this catalog: every coal
unit it covers is already a row in this table.**

| Fuel type (`type`) | Rows |
|---|---|
| utility-scale solar | 103,940 |
| wind | 35,089 |
| oil/gas | 15,203 |
| coal | 14,674 |
| hydropower | 7,023 |
| bioenergy | 4,815 |
| nuclear | 1,825 |
| geothermal | 835 |

One row is a unit or phase, so a plant with three units is three rows at one point. Read
the [agent guide](AGENTS.md) for the grain, join keys to GEM's other trackers and the Global
Energy Ownership Tracker, quirks, and DuckDB queries tested against the public files.

## Licensing of some rows

GEM releases the tracker under CC BY 4.0 but flags rows built partly from third-party data.
GEM's wording:

> Please note records with a “TZ ID” in the Other IDs (unit/phase) column were partially or fully sourced from the TransitionZero, Solar Asset Mapper, August 2025. 
> Copyright © TransitionZero, Solar Asset Mapper, August 2025. Distributed under a Creative Commons Attribution-Non-Commercial 4.0 International License (CC BY-NC 4.0).

> Records with a WKSL ID in the Other IDs (unit/phase) column were partially or fully sourced from the wiki-solar.org April, 2023 proprietary dataset.

Those rows are **kept**. 18,764 rows are flagged `transitionzero_sourced` and
4,856 `wikisolar_sourced` (22,342 rows in total, 161,062
without either flag). To exclude them:

```sql
SELECT * FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced;
```

## Tiles

`power-plants.pmtiles` holds layer `power-plants` at zoom 0 to 10 (tylertoo). Coarse zooms
are thinned with capacity as the priority; every row is present at zoom 10. Largest tile at zoom 0:
180.5 KB; zoom 3: 206.4 KB.

## Related collections in this catalog

GEM publishes most of these fuels as their own single-fuel tracker too, sharing the same GEM
location and unit/phase IDs. Come here for any question that crosses fuels; go to a single-fuel
collection when you need a column GEM only publishes for that technology.

- [Utility-scale solar](../../renewables-and-other-power/solar/README.md)
- [Wind](../../renewables-and-other-power/wind/README.md)
- [Hydropower](../../renewables-and-other-power/hydropower/README.md)
- [Nuclear](../../renewables-and-other-power/nuclear/README.md)
- [Geothermal](../../renewables-and-other-power/geothermal/README.md)
- [Bioenergy](../../renewables-and-other-power/bioenergy/README.md)
- [Oil and gas plants](../../oil-and-gas/oil-gas-plants/README.md)
- [Coal mines](../../coal/coal-mines/README.md): mine-level capacity and ownership. GEM's
  Global Coal Plant Tracker, which covers the coal units in this table, is not mirrored as
  its own collection here.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): the owner and
  parent entity IDs on rows here resolve through its `All_Entities` sheet.
- [Coal finance](../../finance-and-corporates/coal-finance/README.md): project-level financing
  deals for coal assets.

## More from GEM

- [Global Integrated Power Tracker](https://globalenergymonitor.org/projects/global-integrated-power-tracker/): GEM's tracker page for this release,
  with its methodology, FAQ and mailing list.
- [Energy transition](https://globalenergymonitor.org/energy-transition): GEM's theme page, which groups this tracker with the
  Global Energy Transition Tracker, the Global Methane Emitters Tracker and the Latin America
  Energy Tracker.
- GEM's interactive tracker map and dashboard, linked from the tracker page above.
- Summary-table spreadsheets (Google Sheets), linked from the tracker page: [power capacity by
  technology and status, grouped by region](https://docs.google.com/spreadsheets/d/1tHwx9MRi7WhyzgqR9oZD78f2vMyFpLpZ0zcxcsmT-Io/edit?gid=169523969),
  [by country/area and status, grouped by technology](https://docs.google.com/spreadsheets/d/1XS9kjfssMYFqQ7uELf90YvDidUIYpHoCxuTVvCZZjZA/edit?gid=2082689497),
  [by country/area and technology, grouped by status](https://docs.google.com/spreadsheets/d/1a1s9hHB9bw-WX_RgUDseTwq6ALqu3M_4P7iMkKHxlEA/edit?gid=42360804),
  [by region and status, grouped by technology](https://docs.google.com/spreadsheets/d/1fHZ2h47iqyy3tywtajQXNfMH0lJ4J5znVG3OxLL2JK0/edit?gid=313654637),
  and [by Chinese province and technology, grouped by status](https://docs.google.com/spreadsheets/d/1JX7BymRT079M9Yp9racKxm2etoYp11iy5IPJDvd3X0U/edit?gid=1156264836).
- [GEM.Wiki](https://www.gem.wiki/): background and sourcing for individual plants and units.
- Related GEM trackers: [Global Energy Transition Tracker](https://globalenergymonitor.org/projects/global-energy-transition-tracker),
  [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker),
  [Latin America Energy Tracker](https://globalenergymonitor.org/projects/latin-america-energy-tracker).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`power-plants.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet) | 11.8 MB |
| PMTiles | [`power-plants.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.pmtiles) | 49.9 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Power plants by fuel type (default) | Each unit or phase coloured by its GEM power technology group, from coal and gas to solar, wind, hydro, nuclear, bioenergy and geothermal. |
| Power plants by project status | Operating, under construction, planned, shelved, cancelled and retired units, using GEM's ten status values including the inferred shelved and cancelled ones. |
| Power plants by capacity class | Units shaded by nameplate capacity in megawatts, from under 10 MW to 1,000 MW and above, so the large stations stand out. |
| Power plants by start year | Units shaded by the year they were or will be commissioned, in bands from before 1960 to 2027 and later; units with no start year are grey. |
| Plants with a data center power purchase agreement | Nuclear and geothermal units that GEM flags as connected to a data center through a PPA, drawn large over all other units in pale grey. |
| Power plants by location accuracy | Whether GEM located each unit exactly on a map or only approximately by the nearest city, with GEM's capitalised "Approximate" spelling shown as its own class. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Integrated Power Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-integrated-power-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **September 2026** (source file `Global Integrated Power September 2026 V2.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Integrated Power Tracker, September 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
