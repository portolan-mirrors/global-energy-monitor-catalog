# AGENTS.md: Iron and steel plants, GEM September 2026

Guidance for agents and scripts using the `iron-steel-plants` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet`, `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants-units.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.pmtiles`.

## GEM ships this tracker as three workbooks

- `Plant-level data - Global Iron and Steel Tracker - September 2026 (V1).xlsx`, sheet `Plant_data`: 1,293 plants, the only sheet with coordinates. This is the plant
  layer below.
- `Iron unit data - Global Iron and Steel Tracker - September 2026 (V1).xlsx`: iron-side unit sheets (blast furnaces, direct reduced iron furnaces).
- `Steel unit data - Global Iron and Steel Tracker - September 2026 (V1).xlsx`: steel-side unit sheets (basic oxygen furnaces, electric arc furnaces,
  induction furnaces, open hearth furnaces).

Neither unit workbook carries coordinates or its own GEM plant ID that isn't shared with `Plant_data`; every
unit row joins back to a plant by `GEM plant ID` (verified: 0 unit rows across all six sheets fail to match a
plant in `Plant_data`).

## Layer decision: one geo layer, plus a non-geo units table

Only `Plant_data` has geometry, so it is the single map layer (`iron-steel-plants`, 1,293 points). Rather than publish
the two unit workbooks as a second thin, ungeometried layer apiece, their six production-unit sheets are:

1. **Aggregated onto the plant row**: `n_<type>_units` and `<type>_capacity_ttpa` for each of blast furnace,
   DRI furnace, BOF, EAF, IF and OHF (unit counts: blast furnace 1,658, direct reduced iron furnace 650, basic oxygen furnace 1,531, electric arc furnace 1,408, induction furnace 605, open hearth furnace 10), so the plant layer alone answers "how
   many of each equipment type, and how much capacity" without a join, and styles (recipe 3) could key off them.
2. **Published in full** as the `iron-steel-plants-units` companion data asset, 5,862 rows, one
   per physical unit, harmonised to the fields common across all six sheets (status, dates, manufacturer,
   model, capacity). This is what makes the plant-to-unit join in recipe 3 below real and testable, not just a
   description of a join nobody can run.

Per-equipment-specific detail that does not harmonise across all six sheets (furnace size, reductant type and
colour, hydrogen conversion plans, scrap composition percentages, CCS notes, relining history) is **not**
republished; it stays in GEM's own unit workbooks, which this mirror does not rehost. Two more sheets from the
plant-level workbook are excluded for the same reason as `solar`'s `Distributed_1_MW`: no geometry argument.
`Plant_production` (annual tonnage 2019-2025, one row per plant per production-technology type) has no
coordinates and duplicates information already summarised by the capacity columns here. `Blast_furnace_relinings`
has no `GEM plant ID` at all, only `GEM unit ID`; joining it to a plant needs two hops (relining -> `Blast_furnaces`
-> `Plant_data`), and it is relining maintenance history, not a plant attribute.

## What a row is

One row per **plant**: 1,293 rows, 91 countries and areas. This database only includes plants with crude iron/steelmaking capacity of five hundred thousand tonnes per annum (0.5 mtpa) and greater.

## Status: not a Plant_data column

`Plant_data` has no status column. GEM tracks operating status at the **unit** level only; the plant-level
workbook's `Plant_capacities_and_status` tab holds the total capacity under each status for each plant
(1,848 lines for 1,293 plants, because a plant with capacity at more than one status has more
than one line; 392 plants do). `plant_status` is this mirror's own rollup: the line with the
most-active status wins, by this priority, highest first:

1. operating
2. operating pre-retirement
3. construction
4. announced
5. mothballed
6. mothballed pre-retirement
7. retired
8. cancelled

Status counts after rollup: operating 935, announced 107, retired 93, construction 57, operating pre-retirement 35, cancelled 34, mothballed 31, mothballed pre-retirement 1. GEM's own definitions, quoted verbatim from the About
sheet's "Capacity status definitions":

- **Announced**: Capacity that has been announced in corporate or governmental planning documents, but has not begun construction.
- **Construction**: Physical furnace structure building has begun.
- **Operating**: Furnace(s) currently operating and producing iron or steel.
- **Operating pre-retirement**: Company has announced plans to retire this iron or steelmaking capacity but it has not yet ceased operations.
- **Mothballed**: Iron or steelmaking has been idled such that it cannot be brought into operation immediately, but is not retired.
- **Mothballed pre-retirement**: Iron or steelmaking has been idled such that it cannot be brought into operation immediately. It has not yet been permanently retired/decommissioned, but the plant has announced plans to do so in the future.
- **Retired**: Furnace(s) ceased operations and is no longer has ability to produce iron or steel. If the capacity has been mothballed for over 5 years it is considered retired.
- **Cancelled**: Capacity previously planned or under development that has been cancelled. If no progress or announcements for announced capacity are made after 5 years it is considered to be cancelled.

`operating_crude_steel_capacity_ttpa` and `operating_iron_capacity_ttpa` are summed the same way, from the
`operating`/`operating pre-retirement` lines only (null for 375 and 799
plants respectively, meaning no operating line of that kind, not zero).

## Coordinates: one column, parsed

`Plant_data` has no separate latitude/longitude. A single `Coordinates` column holds a `"lat, lon"` text string
(for example `"36.7474130, 36.2173300"`). This build parses it into `latitude` and `longitude` and drops
`Coordinates`. Parse failures this release: **0** (checked: not null/blank, both halves cast
to a number, latitude in [-90, 90], longitude in [-180, 180]).

## Join keys

- `gem_plant_id` (GEM `GEM plant ID`, format `P10000012XXXX`) is unique per row of the plant layer and the join
  key to `gem_plant_id` on the `iron-steel-plants-units` companion asset.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E...` in GEM's Global Energy
  Ownership Tracker (its `Entity ID`). A cell can hold several IDs separated by `;`, with the share in brackets,
  so split before joining (1,293 rows have owner IDs). See the
  [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `gem_unit_id` (companion asset only, format `U10000014XXXX`) is unique per row of that table.
- No GEM ID links this collection to [iron ore mines](../iron-ore-mines/README.md) (ore feedstock) or
  [coal mines](../../coal/coal-mines/README.md) (metallurgical coal for blast furnaces); cross-reference by
  country and company name only. For energy use at these plants, see
  [power plants](../../energy-transition/power-plants/README.md).

## Quirks that give silently wrong answers

- **Main production equipment is free text.** `main_production_equipment` keeps GEM's raw combination (87
  distinct values this release, for example `"BF; BOF"`, `"DRI; EAF"`). `primary_route` simplifies it to 7
  classes for styling: EAF 551, BOF (incl. integrated BF-BOF) 494, DRI-EAF 128, DRI (iron only) 60, BF (iron only) 21, other/unspecified 21, IF 18.
- **Several capacity and size columns mix numbers with text.** `ferronickel_capacity_ttpa`,
  `sinter_plant_capacity_ttpa`, `coking_plant_capacity_ttpa`, `pelletizing_plant_capacity_ttpa`,
  `workforce_size` and `plant_age` are cast to a number; a cell GEM entered as `unknown`, or a floor such as
  `>0` or `>2400`, is kept verbatim in a `_text` companion instead of being dropped. Non-numeric rows this
  release: ferronickel_capacity_ttpa_text 600, sinter_plant_capacity_ttpa_text 782, coking_plant_capacity_ttpa_text 606, pelletizing_plant_capacity_ttpa_text 766, workforce_size_text 1,293, plant_age_text 1,229.
- **`soe_status` null means "not classified", not "confirmed private".** GEM flags only full or partial
  state-owned enterprises / government-linked companies; everything else is null.
- **ISO 14001, ISO 50001 and ResponsibleSteel certification mix a date, a bare year, and the words `yes`, `no`
  or `expired`** in the same column; none are cast, all are kept as GEM gives them.
- **Owner/parent are semicolon-separated lists**, sometimes with a `[NN.N%]` share in brackets.

## Columns

All 69 columns of the plant layer, with types and GEM's own definitions, are in
`table:columns` of [collection.json](collection.json); the companion asset's 16 columns
are in that asset's own `table:columns`. Columns whose description begins with `Derived.` are not GEM's:
`primary_route`, `plant_status`, `operating_crude_steel_capacity_ttpa`, `operating_iron_capacity_ttpa`,
every `n_*_units` and `*_capacity_ttpa` pair, `latitude`, `longitude`, `geometry` and `bbox`.

## Tested DuckDB queries

### 1. Plants by status and production route

```sql
SELECT plant_status, primary_route, count(*) AS plants,
       round(sum(operating_crude_steel_capacity_ttpa)) AS operating_steel_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet')
GROUP BY ALL
ORDER BY plant_status, plants DESC;
```

### 2. Operating steel capacity by country

```sql
SELECT country_area, count(*) AS plants,
       round(sum(operating_crude_steel_capacity_ttpa)) AS operating_steel_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet')
WHERE plant_status = 'operating'
GROUP BY country_area
ORDER BY operating_steel_ttpa DESC NULLS LAST
LIMIT 10;
```

### 3. Plant-to-unit join: every blast furnace unit at operating plants

The tested join this collection's layer decision promised: `gem_plant_id` on the plant layer joins to
`gem_plant_id` on the `iron-steel-plants-units` companion asset.

```sql
SELECT p.plant_name_english, p.country_area, u.unit_name, u.unit_status, u.capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet') p
JOIN read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants-units.parquet') u ON u.gem_plant_id = p.gem_plant_id
WHERE p.plant_status = 'operating' AND u.equipment_type = 'blast furnace'
ORDER BY u.capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 4. Unit counts and capacity by equipment type, recomputed from the units table

Cross-checks the aggregated `n_*_units`/`*_capacity_ttpa` columns already on the plant row.

```sql
SELECT equipment_type, count(*) AS units, round(sum(capacity_ttpa)) AS total_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants-units.parquet')
GROUP BY 1
ORDER BY units DESC;
```

### 5. Plants with no operating steelmaking capacity but at least one operating blast furnace (iron-only)

```sql
SELECT plant_name_english, country_area, n_blast_furnace_units, blast_furnace_capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet')
WHERE operating_crude_steel_capacity_ttpa IS NULL AND n_blast_furnace_units > 0
ORDER BY blast_furnace_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 6. Bounding-box filter with the bbox covering column (East Asia)

```sql
SELECT plant_name_english, country_area, plant_status, operating_crude_steel_capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet')
WHERE bbox.xmin > 95 AND bbox.xmax < 145 AND bbox.ymin > 20 AND bbox.ymax < 50
ORDER BY operating_crude_steel_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

```sql
SELECT gem_plant_id, plant_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet')
WHERE owner_gem_entity_id IS NOT NULL AND plant_status = 'operating'
LIMIT 10;
```


## Map styles

See `catalog/iron-steel-plants/styles/`: one MapLibre style per question (status, production route, operating steel
capacity, state ownership, coordinate accuracy). Each points at `pmtiles://../iron-steel-plants.pmtiles`. The tiles keep
every point at every zoom (no thinning) and carry only these attributes: gem_plant_id, plant_name_english, country_area, plant_status, primary_route, main_production_equipment, operating_crude_steel_capacity_ttpa, operating_iron_capacity_ttpa, soe_status, coordinate_accuracy, gem_wiki_page, n_blast_furnace_units, blast_furnace_capacity_ttpa, n_dri_furnace_units, dri_furnace_capacity_ttpa, n_bof_units, bof_capacity_ttpa, n_eaf_units, eaf_capacity_ttpa, n_if_furnace_units, if_furnace_capacity_ttpa, n_ohf_units, ohf_capacity_ttpa.

## How this was built

`tools/collections/build_iron-steel-plants.py` reads `Plant_data` of `Plant-level data - Global Iron and Steel Tracker - September 2026 (V1).xlsx`, joins in the status/capacity rollup from
`Plant_capacities_and_status` and the unit counts/capacity from the two unit workbooks' six production-unit
sheets (all converted to raw Parquet by `tools/extract_raw.py`), keeps GEM's values, renames columns with
`snake()`, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1,
zstd) and tiles with:

```
tylertoo tiles iron-steel-plants.parquet iron-steel-plants.pmtiles --layer-name iron-steel-plants --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key operating_crude_steel_capacity_ttpa --sort-direction desc --feature-order operating_crude_steel_capacity_ttpa:desc --name "GEM iron and steel plants" --description "Global Iron and Steel Tracker, September 2026 release, one point per plant" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property gem_plant_id --include-property plant_name_english --include-property country_area --include-property plant_status --include-property primary_route --include-property main_production_equipment --include-property operating_crude_steel_capacity_ttpa --include-property operating_iron_capacity_ttpa --include-property soe_status --include-property coordinate_accuracy --include-property gem_wiki_page --include-property n_blast_furnace_units --include-property blast_furnace_capacity_ttpa --include-property n_dri_furnace_units --include-property dri_furnace_capacity_ttpa --include-property n_bof_units --include-property bof_capacity_ttpa --include-property n_eaf_units --include-property eaf_capacity_ttpa --include-property n_if_furnace_units --include-property if_furnace_capacity_ttpa --include-property n_ohf_units --include-property ohf_capacity_ttpa
```

Tiles span z0 to z7. Release mirrored: September 2026 (GEM file created 2026-09-01).
License CC BY 4.0, attribution "Global Energy Monitor".
