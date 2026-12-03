# AGENTS.md: LNG terminals (units), GEM October 2026

Guidance for agents and scripts using the `lng-terminals` collection. Every statement is quoted from Global Energy Monitor's
documentation or measured from the data in this release. Source: [Global Gas Infrastructure Tracker (LNG terminals)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.pmtiles`.

## What a row is

One row per **unit** of an LNG terminal: GEM's `UnitName` covers trains (T1, T2), phases, expansions and project
revivals or recommissions. There are 1,273 rows and 841 terminals; 224 terminals have
more than one unit. `fuel` is always LNG. `facilitytype` is `import` (779 rows) or `export` (494).
Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are
not kept in the file.

## Join keys

- `unitid` (GEM `UnitID`, e.g. `G100002116801`) is unique per row here.
- `projectid` (GEM `ProjectID`, e.g. `T100000131168`) identifies the whole terminal and repeats across its units.
  It is the same ID used in the Global Energy Ownership Tracker's `LNG Terminal Ownership` sheet (columns `ProjectID`, `UnitID`),
  mirrored in this catalog as [energy ownership](../../finance-and-corporates/energy-ownership/README.md).
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's Global Energy
  Ownership Tracker (its `Entity ID`), mirrored here as [energy ownership](../../finance-and-corporates/energy-ownership/README.md).
  A cell can hold several IDs separated by `;`, with the share in brackets, so split
  before joining (1,259 rows have owner IDs).
- `wiki` is the unit's GEM.wiki page; `associatedterminals` and `powerplantssupplied` are free-text names (not IDs).
- `powerplantssupplied` names power plants as text only; it carries no power-plant ID.
- The Ownership Tracker's LNG sheet also carries `UnitID`; check coverage before relying on it, since not every terminal here has ownership rows there.
- The Gas Finance Tracker's `LNG_Terminals` sheet, mirrored here as [gas finance](../../finance-and-corporates/gas-finance/README.md),
  joins its `GEM Combo ID` to this collection's `unitid`, with a fallback to its `GEM Terminal ID` against `projectid`.
- `financing` is free text, not an ID; for a structured, project-by-project financing table use
  [gas finance](../../finance-and-corporates/gas-finance/README.md) instead.

## Quirks that give silently wrong answers

- **Mixed capacity units.** `capacity` is in the unit named by `capacityunits` (mtpa, bcm/y, MMcf/d, bcf/d, gal/day,
  MMSCMD, tpa, t/h and others; 153 rows are not mtpa). Never sum or style `capacity`. Use `capacityinmtpa`
  (or `capacityinbcm_y`), GEM's normalized values. 155 rows have no capacity; 4 round to 0.
  Reference sums this release: operating import capacity 1,198.4 mtpa, operating export capacity 527.4 mtpa, summed from `capacityinmtpa` (units with no capacity contribute nothing).
- **Do not add up the `tot*` columns across rows.** `totimportlngterminalcapacityinmtpa` and its siblings are
  terminal totals that GEM repeats on every unit of a terminal, so summing them double counts.
- **Status vocabulary** (lower case): operating 401, cancelled 340, proposed 262, construction 110, shelved 97, retired 30, idled 18, mothballed 15. GEM infers `shelved` after 2 years and `cancelled`
  after 4 years without development updates; `shelvedcancelledstatustype` says which were `confirmed` or `inferred`
  (inferred 280, confirmed 180). Cancelled and retired units are in the file, so filter before totalling.
- **Approximate coordinates.** `accuracy` is `exact` or `approximate` (572 rows approximate). For units in
  development GEM estimates the site; expansions reuse the original terminal's location, so 668 rows share a
  point with another row. Points for offshore terminals can sit in the sea.
- **Flags are 1 or null.** `offshore`, `floating`, `ccs`, `importexportonly`, and the six alternative-fuel flags
  (`lh2`, `nh3`, `syntheticlng`, `retrofitproposed`, `altfuelprelimagreement`, `altfuelcallmarketinterest`) all hold
  integer 1 where GEM flags the unit and null otherwise; null is "not flagged", not "no". `installation_type` is
  derived from `offshore` and `floating` (see its description).
- **Years are integers; months are text** (`proposalmonth` etc. hold month names, or quarters and halves such as `Q4`, `H2`).
- **Text for lists.** `owner`, `parent` and the entity-ID columns pack several values into one string.
- **Missing place fields.** 1 row(s) lack `country_area` or `region` in GEM's data.
- **Release dates.** `lastupdated` (text, ISO date) runs 2024-02-01 to 2026-11-20; units are researched at different times.

## Columns

All 80 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`installation_type`, `start_year`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries

### 1. Units by status and type

```sql
SELECT facilitytype, status, count(*) AS units,
       round(sum(capacityinmtpa), 1) AS mtpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet')
GROUP BY ALL
ORDER BY facilitytype, units DESC;
```

### 2. Operating export capacity by country

`capacityinmtpa` is per unit, so summing units gives the country total; `count(DISTINCT projectid)` counts terminals.

```sql
SELECT country_area, count(DISTINCT projectid) AS terminals,
       round(sum(capacityinmtpa), 1) AS operating_export_mtpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet')
WHERE facilitytype = 'export' AND status = 'operating'
GROUP BY country_area
ORDER BY operating_export_mtpa DESC
LIMIT 10;
```

### 3. Terminals as units rolled up (largest by summed unit capacity, not a GEM total)

```sql
SELECT projectid, any_value(terminalname) AS terminal, any_value(country_area) AS country,
       count(*) AS units, round(sum(capacityinmtpa), 1) AS mtpa_all_units,
       string_agg(DISTINCT status, ', ') AS statuses
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet')
GROUP BY projectid
ORDER BY mtpa_all_units DESC NULLS LAST
LIMIT 10;
```

### 4. Bounding-box filter with the bbox covering column (Gulf of Mexico coast)

```sql
SELECT terminalname, unitname, facilitytype, status, capacityinmtpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet')
WHERE bbox.xmin > -98 AND bbox.xmax < -88
  AND bbox.ymin > 26 AND bbox.ymax < 31
ORDER BY capacityinmtpa DESC NULLS LAST
LIMIT 10;
```

### 5. Floating terminals (FSRU, FLNG) that are operating, with vessel names

```sql
SELECT terminalname, floatingvesselname, vesselowner, country_area, start_year
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet')
WHERE floating = 1 AND status = 'operating' AND floatingvesselname IS NOT NULL
ORDER BY start_year DESC NULLS LAST
LIMIT 15;
```

### 6. Units within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT terminalname, unitname, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(4.0, 51.9)) / 1000) AS km_from_rotterdam
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet')
WHERE bbox.xmin BETWEEN 2.5 AND 5.5 AND bbox.ymin BETWEEN 51 AND 53
  AND ST_Distance_Sphere(geometry, ST_Point(4.0, 51.9)) < 100000
ORDER BY km_from_rotterdam;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

`owner_gem_entity_id` can hold several IDs with percentages in brackets, so extract the `E...` IDs first. The
Ownership Tracker's `Entity ID` column lives in GEM's separate workbook; this query only splits the IDs.

```sql
SELECT unitid, terminalname,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet')
WHERE owner_gem_entity_id IS NOT NULL AND status = 'operating'
LIMIT 10;
```


## Map styles

See `catalog/lng-terminals/styles/`: one MapLibre style per question (import vs export, status, capacity, installation type,
start era, FID, confirmed vs inferred shelving, and a labelled variant). Each points at `pmtiles://../lng-terminals.pmtiles`.
The tiles keep every point at every zoom (no thinning) and carry only these attributes: terminalname, unitname, projectid, unitid, country_area, facilitytype, status, capacityinmtpa, installation_type, start_year, start_era, fidstatus, shelvedcancelledstatustype, accuracy, wiki.

## Validation against GEM's GeoPackage

The build compared this sheet with the GeoPackage inside GEM's download:
- GeoPackage rows 1273, sheet rows 1273, same UnitID set: True
- max coordinate difference (degrees): lon 0.00e+00, lat 3.55e-15

## How this was built

`tools/collections/build_lng-terminals.py` reads the `LNG_Terminals` sheet of `GEM-GGIT-LNG-Terminals-2026-10 v2.zip` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by Hilbert
curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles lng-terminals.parquet lng-terminals.pmtiles --layer-name lng-terminals --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key capacityinmtpa --sort-direction desc --feature-order capacityinmtpa:desc --name "GEM LNG terminals (units)" --description "Global Gas Infrastructure Tracker (LNG terminals), October 2026 release, one point per terminal unit" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property terminalname --include-property unitname --include-property projectid --include-property unitid --include-property country_area --include-property facilitytype --include-property status --include-property capacityinmtpa --include-property installation_type --include-property start_year --include-property start_era --include-property fidstatus --include-property shelvedcancelledstatustype --include-property accuracy --include-property wiki
```

Tiles span z0 to z7. Rows dropped for missing or invalid coordinates: 0.
Release mirrored: October 2026 (GEM file created 2026-10-19). License CC BY 4.0, attribution "Global Energy Monitor".
