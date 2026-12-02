# AGENTS.md: Global Methane Emitters Tracker (December 2025)

Guidance for AI agents and automated clients using the `methane-emitters` collection.
Every claim here is quoted from GEM or measured from the published files when this
page was built. Public root: https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/

## Licensing: the "Plumes" tab is never mirrored here

GEM's workbook (GMET_V3_12-12-2025.xlsx) has a sixth tab, named exactly **"Plumes"** (3,474 rows of satellite
methane plume observations), that this catalog never reads, counts, aggregates, or publishes in any
form. GEM's own About sheet states that tab is licensed **CC BY-NC-SA 4.0**, plus **Carbon Mapper's
terms of use** for its Carbon Mapper-sourced columns. That is a different, more restrictive license
than the rest of this workbook, which is CC BY 4.0 like every other collection in this catalog. The
builder for this collection (`tools/collections/build_methane-emitters.py`) names the five sheets it
reads explicitly and does not open `Plumes.parquet` anywhere in its code. The only trace of that tab
in the published data is the boolean-ish `has_associated_plume_data` flag on coal mine rows, which is
GEM's own CC BY 4.0 flag saying a link exists; it carries none of the plume tab's content.

## What a row is

This collection publishes **two files**, because the tracker has no single main sheet: four sheets
carry point geometry and one carries line geometry.

- `methane-emitters.parquet`: 16,453 points, one row per mine, terminal, extraction area or reserve, from
  four GEM sheets: `LNG Terminals` (1,295), `Coal Mines - Non-closed` (5,424), `Oil and Gas Reserves` (2,338), `Oil and Gas Extraction Areas` (7,396). The derived `asset_type` and `source_sheet` columns say
  which. By asset type: `Oil and Gas Extraction Area` (7,396), `Coal Mine` (5,424), `Oil and Gas Reserve` (2,338), `LNG Terminal` (1,295).
- `methane-emitters-pipelines.parquet`: 3,908 pipeline lines, one row per pipeline, from the Pipelines sheet.

`status_norm` buckets each sheet's own status text (5 to 9 distinct values per sheet, different
vocabularies) into one shared set used on both files: `Operating`, `Construction`, `Proposed`, `Mothballed`, `Shelved`, `Cancelled`, `Retired`, `Other`, `Unknown`.
By bucket on the points file: `Operating` (10,398), `Unknown` (2,603), `Proposed` (1,677), `Mothballed` (690), `Cancelled` (456), `Construction` (317), `Shelved` (243), `Retired` (63), `Other` (6).

**Rows without usable geometry are kept, not dropped.** `methane-emitters.parquet`:
**813 of 16,453 rows have NULL `geometry` and NULL `bbox`**, because GEM
gives no usable coordinate: `Oil and Gas Extraction Areas` (750), `Oil and Gas Reserves` (59), `LNG Terminals` (4). `methane-emitters-pipelines.parquet`:
**840 of 3,908 rows have NULL `geometry` and NULL
`bbox`**, split between 191 rows with a blank `WKTFormat` cell and
649 rows holding GEM's own `--` "no route" sentinel (kept readable in
`wktformat_text`); this is the same case `gas-pipelines` keeps for its own null-geometry rows. Every
row is kept because its other attributes, including a methane-emissions figure, still answer most
questions and still join to other collections by its GEM ID; only the map cannot place it. List them
with a plain `geometry IS NULL` filter (recipes 6 and 7). The tiles carry only the rows that have
geometry: 15,640 points, 3,068 pipeline lines (tylertoo skips a
null-geometry row with a warning, it does not fail the build). `table:row_count` on both assets
equals GEM's own row count for that sheet.

## Why one collection, not five

The brief for this build weighed a combined points layer against five separate collections. One
collection with a `source_sheet`/`asset_type` discriminator was chosen because:

1. All four point sheets already carry a comparable methane-emissions figure once the units are
   aligned (coal mines and LNG terminals report Mt/yr, extraction areas and pipelines report
   tonnes/yr). A single derived `methane_emissions_tonnes_yr` column, present on both files, lets a
   reader rank every methane-emitting asset type with one query (recipe 2), which five separate
   collections could not do without an extra join step for every pair.
2. The sheets are genuinely heterogeneous (13 to 22 source columns each, different ID schemes, only
   `Status`, `Country/Area`, `Unit name`, `Latitude` and `Longitude` shared by name), so the build
   keeps every sheet's own columns rather than forcing a false common schema; `source_sheet` and
   `asset_type` make the provenance of any one row unambiguous, and `_text` companion columns catch
   the handful of non-numeric sentinel cells on both files (list below).
3. Reserves carry a fundamentally different quantity (a one-off extraction potential, not an annual
   rate) and pipelines carry a different geometry type (lines, not points), so both get their own
   derived column (`reserves_methane_potential_tonnes`) or their own file (`methane-emitters-pipelines.parquet`) rather than
   being folded into the unified flow column, which would silently mix units.

## Files

- GeoParquet 1.1: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet` (Hilbert-sorted, zstd, `bbox` covering column), 16,453 rows.
- GeoParquet 1.1: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters-pipelines.parquet`, 3,908 rows, `bbox` covering column.
- PMTiles: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.pmtiles`, layers `methane-emitters`, `methane-emitters-pipelines`, zoom 0 to 10.
  `methane-emitters` tiles carry only: `gem_asset_group_id`, `asset_name`, `asset_type`, `source_sheet`, `status`, `status_norm`, `country_area`, `methane_emissions_tonnes_yr`, `reserves_methane_potential_tonnes`, `accuracy`.
  `methane-emitters-pipelines` tiles carry only: `gem_asset_group_id`, `asset_name`, `asset_type`, `source_sheet`, `status`, `status_norm`, `countries_areas`, `methane_emissions_tonnes_yr`, `length_merged_km`.
  Both layers list the same attribute names in the tile metadata because they were tiled from one
  joined file; a layer's own attributes are the ones it fills. Use the GeoParquet for everything else.
  No feature with geometry is dropped at any zoom (density dropping is off); a row with NULL
  geometry (see above) is not in the tiles at all, only in the GeoParquet. The largest tile at zoom
  0 to 3 is 123,663 bytes.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `gem_asset_group_id` | both files | the row's native GEM ID, see below | no, see per-sheet notes |
| `source_sheet` / `asset_type` | both files | which sheet, see above | no |

`gem_asset_group_id` is a different native ID per sheet, cast to text so it reads the same way on
both files: `GEM Mine ID` (coal mines), `ComboID` (LNG terminals, GEM's older short-code LNG scheme;
this does **not** join to this catalog's separately published `lng-terminals` collection, which uses
a newer long-form ID), `GEM GOGET ID` (extraction areas), `Unit ID` (reserves), `GEM Project ID`
(pipelines). None of these schemes is shared across sheets.

- This catalog's separately built `coal-mines` collection (a different GEM tracker, the Global Coal Mine Tracker): 5,177 of 5,215 distinct coal mine IDs here are also found there, by `gem_asset_group_id` = `gem_mine_id` (recipe 4). The two trackers are independent GEM products kept in step by GEM, not by this mirror, so a small gap is expected.

- This collection's `ComboID` (LNG terminals) does not join to this catalog's `coal-terminals`
  collection, which is a different GEM tracker (coal, not gas) with its own ID scheme; see
  [coal terminals](../coal-terminals/README.md) for the coal supply chain's terminals. Coal-fired power
  plants are not a separate collection in this catalog: GEM's Global Coal Plant Tracker is mirrored as
  the coal rows of [power plants](../../energy-transition/power-plants/README.md).

## Licensing

All five sheets published here are CC BY 4.0, as GEM's About sheet states for every tab except
Plumes (see the licensing section above for the exact wording and why Plumes is excluded).
Attribute as "© Global Energy Monitor, CC BY 4.0".

## Quirks that produce silently wrong answers

- Grain differs by `asset_type`: a coal mine or LNG terminal row is one physical asset, an
  extraction-area row is a Climate TRACE-matched field, and a reserve row is one reported reserve
  estimate, which can repeat a location under more than one fuel or classification. Group by
  `asset_type` first before comparing counts (recipe 1).
- `methane_emissions_tonnes_yr` is a **flow** (a rate, tonnes a year) built from three different GEM
  columns on three different native units: coal mines and LNG terminals report Mt/yr and are
  multiplied by 1,000,000 here; extraction areas (`Climate TRACE Field Emissions (tonnes/year)`) are
  already tonnes/year. It is null for every reserve row. 6,922 of 16,453 points
  carry a value; the largest is 1,693,251 t/yr. Extraction areas are sparse:
  645 of 7,396 rows have a Climate TRACE match. Coal
  mines: 5,119 of 5,424. Pipelines carry their own copy, direct from
  `Emissions if Operational (tonnes/yr)`: 3,747 of 3,908 rows, largest
  100,450 t/yr.
- `reserves_methane_potential_tonnes` is a **stock** (a one-off total if the reserve is fully
  extracted), not a rate. Never sum it together with `methane_emissions_tonnes_yr`; they are
  different physical quantities on different asset types. 2,338 reserve rows carry a
  value, largest 38,588,527 t, summing to roughly 357.2 million tonnes
  across every reserve here (recipe 3). Reserves by fuel: `gas` (1,041), `oil` (880), `condensate` (417).
- `status_norm` maps a null status (every reserve row, which has no Status column at all) to
  `Unknown`, and any status text matching none of the standard buckets (for example a pipeline's
  `mixed status`, or an extraction area's `UGS`) to `Other`. The two are not the same thing; `status`
  (where it exists) keeps GEM's own text so the distinction is recoverable.
- `has_associated_plume_data` is `Yes` on 247 coal mine rows and
  `has_associated_cmm_mitigation_data` on 163; see the licensing section above for what
  these flags do and do not carry.
- Numbers stored as text: mixed numeric/text GEM columns are cast to a number here, and any cell
  that was not a number is kept in a `_text` companion column instead. Non-numeric text counts:
  - `production_mtpa_text` (3,156 rows), points table
  - `coal_output_annual_mst_text` (18 rows), points table
  - `gem_coal_mine_methane_emissions_estimate_mt_yr_text` (300 rows), points table
  - `capacityinmtpa_text` (135 rows), points table
  - `status_year_text` (7 rows), points table
  - `data_year_text` (10 rows), points table
  - `capacitybcm_y_text` (1,611 rows), pipelines table
  - `length_merged_km_text` (61 rows), pipelines table
- Pipelines: `methane-emitters-pipelines.parquet` keeps every row. 191 of 3,908 source rows
  have a blank `WKTFormat` cell, and 649 hold the literal sentinel `--`, GEM's
  own marker that it could not map a route; both get NULL `geometry` and NULL `bbox`, and the
  sentinel text survives in `wktformat_text` so the two cases stay distinguishable (recipe 7). This
  corresponds closely to GEM's own `RouteAccuracy = "no route"` note on the equivalent Global Gas
  Infrastructure Tracker pipeline sheets, which `gas-pipelines` keeps the same way (712 null-geometry
  rows there). Status of the 840 no-route rows here:
  `operating` (482), `proposed` (220), `construction` (88), `cancelled` (25), `shelved` (22), `mixed status` (1), `idle` (1), `retired` (1). Geometry types actually present on the
  3,068 rows that do have a route:
  LINESTRING (2,730), MULTILINESTRING (338).
- `TerminalID`/`ComboID` on LNG terminal rows are GEM's short-code scheme for this tracker's own
  vintage; they do not match the long-form IDs in this catalog's separately published
  `lng-terminals` collection (a different, newer GEM release). Join by name or location if a link is
  needed, not by ID.

## Largest methane emitters by the unified flow field (recipe 2 result)

  - Zapolyarnoye (Oil and Gas Extraction Area, Russia): 1,693,251 t/yr
  - Pestsovoye (Main) (Oil and Gas Extraction Area, Russia): 1,604,761 t/yr
  - Severo-Urengoyskoye (Oil and Gas Extraction Area, Russia): 1,604,761 t/yr
  - Urengoy (Oil and Gas Extraction Area, Russia): 1,604,761 t/yr
  - South Pars (All Phases) (Oil and Gas Extraction Area, Iran): 1,327,938 t/yr

## How to read it

Every query below was run against the local copy of these files before it was written down, and each
returned rows. DuckDB reads the public URLs directly.

### Recipe 1: Rows by asset type and status

One row per asset-sheet combination; `status_norm` is the shared status vocabulary, so this table works the same way whichever sheet an asset came from. Returned 21 rows when tested.

```sql
SELECT asset_type, status_norm, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet')
GROUP BY asset_type, status_norm
ORDER BY asset_type, rows DESC;
```

### Recipe 2: Which assets emit the most methane, across every sheet, in one query

Unions the point sheets (coal mines, LNG terminals, extraction areas) with the pipelines file. Both tables carry a `methane_emissions_tonnes_yr` column on the same unit, so the ranking crosses asset types without a spatial join. Reserves are excluded here because their emissions figure is a one-off potential, not an annual rate. Returned 10 rows when tested.

```sql
SELECT asset_name, asset_type, country_area AS place, methane_emissions_tonnes_yr
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet')
WHERE methane_emissions_tonnes_yr IS NOT NULL
UNION ALL
SELECT asset_name, asset_type, countries_areas AS place, methane_emissions_tonnes_yr
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters-pipelines.parquet')
WHERE methane_emissions_tonnes_yr IS NOT NULL
ORDER BY methane_emissions_tonnes_yr DESC
LIMIT 10;
```

### Recipe 3: Potential methane from oil and gas reserves, by country

Reserves only (`asset_type = 'Oil and Gas Reserve'`); this sums a one-off potential, not an annual rate, so do not add it to the emissions ranking above. Returned 10 rows when tested.

```sql
SELECT country_area, count(*) AS reserves,
       round(sum(reserves_methane_potential_tonnes) / 1e6, 2) AS potential_million_tonnes
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet')
WHERE asset_type = 'Oil and Gas Reserve'
GROUP BY country_area
ORDER BY potential_million_tonnes DESC
LIMIT 10;
```

### Recipe 4: Coal mines here matched against the published coal-mines collection

`gem_asset_group_id` on a Coal Mine row is GEM's "GEM Mine ID"; this checks how many also appear in this catalog's separately built `coal-mines` collection, which carries far more mine attributes. Returned 1 rows when tested.

```sql
SELECT count(DISTINCT m.gem_asset_group_id) AS methane_tracker_mines,
       count(DISTINCT c.gem_mine_id) AS matched_in_coal_mines
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet') AS m
LEFT JOIN read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet') AS c
  ON m.gem_asset_group_id = c.gem_mine_id
WHERE m.asset_type = 'Coal Mine';
```

### Recipe 5: Pipelines within a bounding box (uses the `bbox` covering column)

The `bbox` struct lets a reader skip row groups without decoding line geometry. This window covers the US Permian Basin. Returned 10 rows when tested.

```sql
SELECT asset_name, status, methane_emissions_tonnes_yr
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters-pipelines.parquet')
WHERE bbox.xmin >= -106 AND bbox.xmax <= -101
  AND bbox.ymin >= 29    AND bbox.ymax <= 34
ORDER BY methane_emissions_tonnes_yr DESC NULLS LAST
LIMIT 10;
```

### Recipe 6: Points GEM tracks without a usable coordinate

Assets GEM lists with no latitude/longitude. They carry NULL geometry and bbox, so spatial queries and the map tiles skip them; list them with a plain filter. Their other attributes, including `methane_emissions_tonnes_yr` where present, are unaffected. Returned 12 rows when tested.

```sql
SELECT asset_type, status_norm, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet')
WHERE geometry IS NULL
GROUP BY asset_type, status_norm
ORDER BY asset_type, rows DESC;
```

### Recipe 7: Pipelines with no route

Pipelines GEM tracks without a drawn route: a blank WKTFormat cell, or GEM's own `--` sentinel (kept readable in `wktformat_text`). Both carry NULL geometry and bbox. Returned 2 rows when tested.

```sql
SELECT wktformat_text, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters-pipelines.parquet')
WHERE geometry IS NULL
GROUP BY wktformat_text
ORDER BY rows DESC;
```

## How this was built

`tools/collections/build_methane-emitters.py` rebuilds everything from GEM's workbook. The tiles come
from a single joined Hilbert-sorted file with a `layer` column, so both layers are in one archive:

```
tylertoo tiles staging/tmp/methane-emitters/tiles_input.parquet staging/publish/coal/methane-emitters/methane-emitters.pmtiles --layer-column layer --max-zoom 10 --min-zoom 0 --attribution "© Global Energy Monitor, CC BY 4.0" --name "Global Methane Emitters Tracker" --description "Global Methane Emitters Tracker, December 2025 release (Plumes tab excluded)" --memory-limit 700MB --sort-key methane_emissions_tonnes_yr --force --spill-dir staging/tmp/methane-emitters --no-density-drop
```

The workbook is GMET_V3_12-12-2025.xlsx, release date 2025-12-01.
