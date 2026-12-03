# AGENTS.md: Wind power (phases), GEM February 2026

Guidance for agents and scripts using the `wind` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.pmtiles`.

## What a row is

One row per **phase** of a wind power project at or above GEM's 10 MW global cut-off: 33,248 rows at
27,010 distinct `gem_location_id`. A project with several phases has several rows, often at
the same point (3,647 locations have more than one phase). Count projects with
`count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across rows and call it a project total
without grouping (recipe 4).

## The other sheet: why Below_Threshold is not published

The source workbook has a second sheet, `Below_Threshold`: 1,841 rows, below GEM's 10 MW global
cut-off for the main `Data` sheet (projects smaller than 1 MW excluded even there). GEM's release notes say
this data is "provided for some countries when the data were readily available", so it is not a global
census of sub-threshold projects the way `Data` is a census above the cut-off. It shares `Data`'s schema and
has its own coordinates, but mixing a partial, country-dependent sample into a collection that otherwise
represents every known project at or above the cut-off would silently change what counts and sums over this
collection mean. It is left out; the original workbook holds it if you need it.

## License

Global Wind Power Tracker is licensed CC BY 4.0 by Global Energy Monitor, quoted verbatim from this release's About
sheet:

> Copyright © Global Energy Monitor. Distributed under a Creative Commons Attribution 4.0 International License.

No restricted tab or third-party carve-out applies to this tracker (unlike `solar`, which flags some rows
sourced from TransitionZero or wiki-solar). Cite as: *Global Energy Monitor, Global Wind Power Tracker, February 2026 release.*

## Join keys

- `gem_phase_id` (GEM `GEM phase ID`, e.g. `G100002116801`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its phases.
  It is the same ID GEM uses across its other trackers and the Global Energy Ownership Tracker's asset sheets.
  It joins this collection to [power plants](../../energy-transition/power-plants/README.md), which carries
  this same wind capacity merged with every other fuel GEM tracks, and to
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) for owner and parent-company
  detail beyond the free-text `owner` column here.
- `other_ids_location` and `other_ids_unit_phase` hold identifiers from external datasets; GEM does not define
  a fixed format for them in this tracker.

## Quirks that give silently wrong answers

- **Status vocabulary** (lower case): operating 18,127, pre-construction 6,449, announced 2,257, cancelled 1,780, construction 1,585, cancelled - inferred 4 y 1,128, shelved - inferred 2 y 1,070, shelved 469, retired 349, mothballed 34. GEM infers `shelved - inferred 2 y` after
  2 years and `cancelled - inferred 4 y` after 4 years without updates. Cancelled, shelved and retired phases
  are in the file, so filter on `status` before totalling capacity.
- **Installation type mixes onshore and three offshore varieties.** `installation_type` values this release:
  Onshore 30,868, Offshore hard mount 917, Offshore mount unknown 724, Offshore floating 436, Unknown 303. Whether an offshore turbine is "hard mount" or "floating" depends on water
  depth, per GEM's own note on this column; "mount unknown" means GEM has not determined which.
- **Location accuracy.** `location_accuracy` values: `approximate`, `exact`
  (16,810 exact, 16,438 approximate).
- **Flags are 1 or null.** `hydrogen` and `associated_storage` hold integer 1 where GEM flags the phase and
  null otherwise; null is "not flagged", not "no". 255 rows flag hydrogen,
  822 flag associated storage. `flag_group` combines both for styling:
  none 32,206, storage 787, hydrogen 220, both 35.
- **Start year is often missing.** 13,825 of 33,248 rows have no `start_year`
  (range 1970-2040 among plausible values); GEM does not give a start year
  for cancelled or shelved phases. 1 row(s) hold an apparent typo far beyond any
  plausible year; kept verbatim since this mirror changes no values. `start_era` buckets `start_year` for
  styling (the typo row falls into "2027 or later") and mixes realised and planned starts.
- **Owner/operator are free text**, not GEM entity IDs; 24,094 rows have an `owner` value.
  There is no `owner GEM entity ID` column on this sheet (unlike several other trackers), so joining to the
  Global Energy Ownership Tracker by owner name only is name-matching, not an ID join.

## Columns

All 33 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`start_era`, `flag_group`, `geometry` and `bbox`.

## Tested DuckDB queries
### 1. Operating capacity by country

Sum nameplate capacity of operating phases by country.

```sql
SELECT country_area, count(*) AS phases, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;
```

### 2. Onshore vs offshore operating capacity

Compare installed onshore capacity with every offshore installation type combined.

```sql
SELECT CASE WHEN installation_type = 'Onshore' THEN 'onshore' ELSE 'offshore' END AS kind,
       count(*) AS phases, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet')
WHERE status = 'operating'
GROUP BY 1
ORDER BY operating_mw DESC;
```

### 3. Phases by status and installation type

Cross-tabulate GEM's status and installation type.

```sql
SELECT status, installation_type, count(*) AS phases
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet')
GROUP BY ALL
ORDER BY status, phases DESC;
```

### 4. Projects rather than phases

One row is a phase. Roll up to the project location with gem_location_id.

```sql
SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area) AS country,
       count(*) AS phases,
       sum(capacity_mw) AS total_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;
```

### 5. Bounding-box filter with the bbox covering column (southern North Sea offshore wind)

Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT project_name, phase_name, status, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet')
WHERE bbox.xmin > -2 AND bbox.xmax < 5
  AND bbox.ymin > 51 AND bbox.ymax < 56
  AND installation_type LIKE 'Offshore%'
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 6. Phases flagged for hydrogen or storage, by start year

GEM's Hydrogen and Associated Storage flags mark phases built for green hydrogen or co-located storage.

```sql
SELECT project_name, country_area, start_year, capacity_mw, flag_group
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet')
WHERE flag_group != 'none'
ORDER BY start_year DESC NULLS LAST
LIMIT 15;
```

### 7. Phases within 100 km of a point (needs spatial)

Great-circle distance query using the spatial extension, over the Texas Panhandle wind corridor.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, phase_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-101.8, 35.2)) / 1000) AS km_from_point
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet')
WHERE bbox.xmin BETWEEN -103 AND -100 AND bbox.ymin BETWEEN 33 AND 37
  AND ST_Distance_Sphere(geometry, ST_Point(-101.8, 35.2)) < 100000
ORDER BY km_from_point
LIMIT 10;
```

## Map styles

See `catalog/wind/styles/`: one MapLibre style per question (status, installation type, capacity,
commissioning era, location accuracy and hydrogen/storage flags). Each points at
`pmtiles://../wind.pmtiles`. Tiles carry only these attributes: project_name, phase_name, country_area, status, capacity_mw, installation_type, start_year, start_era, location_accuracy, flag_group, gem_location_id, gem_phase_id. Capacity band
edges this release (25, 50, 100, 250, 2000 MW) are this release's 25th, 50th, 75th,
90th and 99th percentiles, rounded to human-friendly numbers.

## How this was built

`tools/collections/build_wind.py` reads the `Data` sheet of `Global-Wind-Power-Tracker-February-2026.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives commissioning era and
the flag-group styling helper, builds point geometry, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles wind.parquet wind.pmtiles --layer-name wind --max-zoom 10 --drop-rate 1.3 --sort-key capacity_mw --sort-direction desc --feature-order capacity_mw:desc --name "GEM wind power (phases)" --description "Global Wind Power Tracker, February 2026 release, one point per wind project phase" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property project_name --include-property phase_name --include-property country_area --include-property status --include-property capacity_mw --include-property installation_type --include-property start_year --include-property start_era --include-property location_accuracy --include-property flag_group --include-property gem_location_id --include-property gem_phase_id
```

Tiles span z0 to z10, with `--drop-rate 1.3` and
`--sort-key capacity_mw --sort-direction desc` so the largest phases survive thinning at low zooms, following
`solar`'s settings, the other 10,000-plus-row point collection in this catalog.
Rows dropped for missing or invalid coordinates: 0.
Release mirrored: February 2026 (GEM file created 2026-02-01). License CC BY 4.0, attribution
"Global Energy Monitor".
