# AGENTS.md: Nuclear power units, GEM August 2026

Guidance for agents and scripts using the `nuclear` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.pmtiles`.

License, quoted verbatim from this release's About sheet:

> Copyright © Global Energy Monitor. Global Nuclear Power Tracker, August 2026 release. Distributed under a Creative Commons Attribution 4.0 International License.

## What a row is

One row per **reactor unit**: 1,825 rows at 592 distinct `gem_location_id` (a
plant). A plant with several units has several rows, often at the same point; 460
plant locations have more than one unit. Count plants with `count(DISTINCT gem_location_id)`, and never sum
`capacity_mw` across rows and call it a plant total without grouping (recipe 3).

## Why reactor_group exists

`reactor_type` has 18 distinct values in this release, GEM's own classification "by
coolant and moderator material". That is too many classes for a readable map legend, so `reactor_group` buckets
them into 6 classes, by physical similarity rather than by frequency:

- `light water reactor`: pressurized water reactor, boiling water reactor, advanced boiling water reactor.
- `heavy water reactor`: pressurized heavy water reactor, heavy water gas-cooled reactor, heavy water light water reactor, steam-generating heavy water reactor.
- `gas-cooled reactor`: gas-cooled reactor, high temperature gas reactor.
- `small modular reactor`: small modular reactor, microreactor.
- `other advanced design`: light water graphite reactor, fast breeder reactor, liquid-metal-cooled fast reactor, fast neutron reactor, molten salt reactor, fusion.
- `unknown`: unknown.

`reactor_group` is derived, not a GEM column. It never changes a `reactor_type` value, only adds a grouping next
to it. Counts this release: light water reactor 1,145, small modular reactor 208, unknown 193, gas-cooled reactor 99, heavy water reactor 96, other advanced design 84.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole plant and repeats across its units. It is the
  same ID GEM uses across its other trackers, including
  [power-plants](../../energy-transition/power-plants/README.md) (GEM's Global Integrated Power Tracker), and
  the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)'s asset sheets.
- `wiki_url` is the unit's GEM.wiki page.

## Quirks that give silently wrong answers

- **Three capacity columns, one canonical.** `capacity_mw` ("Nameplate capacity, or best available data") is the
  column to style, size or sum by. `reference_net_capacity_mw` (733 of 1,825 rows),
  `design_net_capacity_mw` (745 rows) and `thermal_capacity_mwt` (771
  rows, in MWt, a thermal not electrical figure) are separate GEM measurements, not alternate units of
  `capacity_mw`; do not substitute one for another.
- **Status vocabulary**: operating 424, announced 328, cancelled 303, cancelled - inferred 4 y 232, retired 230, pre-construction 137, construction 85, shelved - inferred 2 y 49, mothballed 23, shelved 14. GEM infers `shelved - inferred 2 y` after 2 years and
  `cancelled - inferred 4 y` after 4 years without updates. Cancelled, shelved and retired units are in the file,
  so filter on `status` before totalling capacity. Reference sum this release: operating capacity
  407,801 MW.
- **Retirement Year is past and future.** All 230 `retired` units carry an (actual)
  Retirement Year. 36 `operating` units also carry a Retirement Year marked
  `planned_retirement = 'Y'`, a planned future date, not a retirement that already happened. Check
  `planned_retirement` before treating a Retirement Year as history. 1,559 rows have no
  Retirement Year at all (range where present: 1963-2064).
- **Start Year is often missing.** 914 of 1,825 rows have no `start_year` (range
  1951-2040 where present); announced, cancelled and shelved units mostly have
  none. `start_era` buckets it for styling and mixes realised and planned starts.
- **Many lifecycle dates are free text, not plain years**, unlike `start_year`/`retirement_year`/
  `cancellation_year`: `construction_start_date`, `first_criticality_date`, `first_grid_connection` and
  `commercial_operation_date` are `yyyy-mm-dd` strings when GEM has the date, but at least one release holds a
  bare `yyyy` in `commercial_operation_date`. Parse defensively; do not assume a fixed-width format.
- **Flags are 1 or null.** `data_center_ppa` holds integer 1 where GEM flags the unit and null otherwise; null is
  "not flagged", not "no" (14 rows flag a data center PPA).
- **Owner/operator pack ownership share into text.** `owner` and `operator` can hold several companies with a
  percentage in square brackets (e.g. `CompanyA [60%]; CompanyB [40%]`); 1,616 rows have an
  `owner` value. There is no owner GEM entity ID column on this sheet, so joining to the
  [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md) by name only is
  name-matching, not an ID join.
- **Location accuracy**: `approximate`, `exact` (1,209 exact, 616
  approximate); no casing duplicate in this release, unlike some sibling trackers.

## Columns

All 41 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`reactor_group`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
### 1. Operating capacity by country

Sum nameplate capacity of operating units by country.

```sql
SELECT country_area, count(*) AS units, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;
```

### 2. Units by status and reactor type group

Cross-tabulate GEM's status against the derived reactor_group legend field.

```sql
SELECT status, reactor_group, count(*) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet')
GROUP BY ALL
ORDER BY status, units DESC;
```

### 3. Plants rather than units

One row is a unit (one reactor). Roll up to the plant with gem_location_id.

```sql
SELECT gem_location_id,
       any_value(project_name) AS plant,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;
```

### 4. Small modular reactors by status

Filter the derived reactor_group field for the small modular reactor and microreactor group.

```sql
SELECT status, count(*) AS units, round(sum(capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet')
WHERE reactor_group = 'small modular reactor'
GROUP BY status
ORDER BY units DESC;
```

### 5. Units retiring in the next decade

Operating units with a planned Retirement Year, soonest first.

```sql
SELECT project_name, unit_name, country_area, retirement_year, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet')
WHERE planned_retirement = 'Y' AND retirement_year IS NOT NULL
ORDER BY retirement_year
LIMIT 15;
```

### 6. Bounding-box filter with the bbox covering column (Western Europe)

Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT project_name, unit_name, status, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet')
WHERE bbox.xmin > -5 AND bbox.xmax < 16
  AND bbox.ymin > 42 AND bbox.ymax < 55
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 7. Units within 100 km of a point (needs spatial)

Great-circle distance query using the spatial extension.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-87.65, 41.85)) / 1000) AS km_from_chicago
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet')
WHERE bbox.xmin BETWEEN -90 AND -85 AND bbox.ymin BETWEEN 40 AND 44
  AND ST_Distance_Sphere(geometry, ST_Point(-87.65, 41.85)) < 100000
ORDER BY km_from_chicago
LIMIT 10;
```

## Map styles

See `catalog/nuclear/styles/`: one MapLibre style per question (status, reactor type group, capacity, start year and
retirement year). Each points at `pmtiles://../nuclear.pmtiles`. The tiles keep every point at every zoom (no
thinning) and carry only these attributes: project_name, unit_name, country_area, status, reactor_type, reactor_group, capacity_mw, start_year, start_era, retirement_year, planned_retirement, gem_location_id, gem_unit_id, wiki_url.

## How this was built

`tools/collections/build_nuclear.py` reads the `Data` sheet of `Global-Nuclear-Power-Tracker-August-2026.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives `reactor_group` and
`start_era`, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1,
zstd) and tiles with:

```
tylertoo tiles nuclear.parquet nuclear.pmtiles --layer-name nuclear --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key capacity_mw --sort-direction desc --feature-order capacity_mw:desc --name "GEM nuclear power units" --description "Global Nuclear Power Tracker, August 2026 release, one point per reactor unit" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property project_name --include-property unit_name --include-property country_area --include-property status --include-property reactor_type --include-property reactor_group --include-property capacity_mw --include-property start_year --include-property start_era --include-property retirement_year --include-property planned_retirement --include-property gem_location_id --include-property gem_unit_id --include-property wiki_url
```

Tiles span z0 to z9. Rows dropped for missing or invalid coordinates:
0. Release mirrored: August 2026 (GEM file created 2026-08-01). License CC BY 4.0,
attribution "Global Energy Monitor".
