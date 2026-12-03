# AGENTS.md: Global Oil and Gas Extraction Tracker (March 2026)

Guidance for AI agents and automated clients using the `oil-gas-extraction` collection.
Every claim here is quoted from GEM or measured from the published files when this
page was built. Public root: https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/

## What a row is

One row of `oil-gas-extraction.parquet` is one **field-level unit**: 7,673 rows,
each with a unique `unit_id`. Rows by `status`: `operating` (6,481), `discovered` (455), `mothballed` (240), `in-development` (229), `null` (213), `abandoned` (21), `decommissioning` (17), `cancelled` (10), `underground gas storage` (6), `exploration` (1).

**618 of 7,673 rows have NULL `geometry` and NULL `bbox`.** GEM tracks
these fields without a usable `Latitude`/`Longitude`; they are kept, not dropped, so counts and
attribute totals (status, fuel type, production, reserves) match GEM's own workbook. Filter on
`geometry IS NOT NULL` (7,055 rows) for anything spatial; the `oil-gas-extraction` tile layer
carries only those rows (tylertoo skips the rest, logging a warning for each). GeoParquet 1.1, gpio
and rashid all accept null-geometry rows.

## The outline layer is a subset, not a second count of every field

`oil-gas-extraction-outlines.parquet` holds 972 polygons, one per field whose
`Field outline (WKT)` cell parsed to a usable Polygon or MultiPolygon: roughly one field in seven.
**Do not compute an area, perimeter or density statistic over this file and present it as covering
every field.** It covers only the fields GEM has mapped an outline for. Geometry types:
MultiPolygon (884), Polygon (88).

Of the 1,110 fields whose WKT cell is not null, parsing and validating it with shapely
finds two distinct kinds of unusable cell, both excluded from the outlines file and both counted in
`field_outline_status = 'unusable'`:

- **28 fail to parse as WKT at all.** Every one of these is a string exactly
  32,767 characters long, Excel's maximum cell length: the source workbook truncated
  the cell before it reached the closing parenthesis, so the text is not valid WKT and cannot be
  repaired.
- **110 parse to a geometrically valid polygon whose coordinates are outside
  WGS84 range** (for example x or y in the hundreds of thousands), consistent with a projected
  coordinate system in metres rather than decimal degrees. GEM's About sheet names no CRS other than
  the implicit WGS84 used for `Latitude`/`Longitude`, so there is no stated system to reproject from;
  these rows are reported and excluded rather than guessed at. First few affected `unit_id` values:
  `L100000301435`, `L100000301436`, `L100000301437`, `L100000301438`, `L100000301439`, `L100000301440`, `L100000301441`, `L100000301442` (and more).

Of the polygons that did parse to WGS84-range coordinates, 0 were not
geometrically valid on their own and needed repair; `shapely.validation.make_valid` fixed
0 of those into a usable Polygon or MultiPolygon. 972 fields in
total made it into the outlines file.

The derived `field_outline_status` column on the main file tells you which case each field is in:
`none` (6,563), `mapped` (972), `unusable` (138). 20 mapped outlines belong to a field with no usable
`Latitude`/`Longitude` (see below), so they have a polygon but no point.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `unit_id` | both files | `L` + digits, for example `L100000300002` | yes, in both files |
| `government_unit_id` | main file only | free text, assigned by some governments | no, 7,673 rows, many null |

The outline file repeats `unit_name`, `fuel_type`, `status`, `country_area` and `onshore_offshore`
from the main file at build time, so a map style or a quick query does not have to join back for the
common cases; join on `unit_id` for anything else.

`owner_s` and `parent_s` are free-text company names, not IDs; they do not join directly to the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection's `E...` entity
IDs the way other GEM trackers' owner columns do.

## Quirks that produce silently wrong answers

- Grain: field-level unit. GEM also ships project-level and production/reserves sheets, not published
  here (see below).
- Status has 10 values including `null`: `operating` (6,481), `discovered` (455), `mothballed` (240), `in-development` (229), `null` (213), `abandoned` (21), `decommissioning` (17), `cancelled` (10), `underground gas storage` (6), `exploration` (1).
  GEM defines each in its methodology; `null` means GEM did not state a status for that field.
- `fuel_type` is `oil and gas` (4,945), `oil` (1,376), `gas` (1,296), `gas and condensate` (56).
- `onshore_offshore` is `onshore` (5,181), `offshore` (2,049), `unknown` (443); a small number are `unknown`, GEM's own value, not a
  missing row.
- `production_type` is sparse: `conventional` (3,800), `null` (2,530), `unconventional` (1,343). `null` is the largest class; filter on `has`
  or use the faded "no data" circle in the production-type style before treating it as "conventional".
- `location_accuracy` is `exact` (6,035), `approximate` (1,021), `null` (617). GEM calls a location "exact" when coordinates are
  explicitly stated or the unit is shown on a map, "approximate" when only general information (e.g.
  state or county) is available.
- Rows kept with NULL geometry because the source has no usable Latitude/Longitude
  (618 of 7,673 rows; see "What a row is" above for how to filter them out):
  - `L100000300014` Brava (non-contracted area) Oil and Gas Field (Rio de Janeiro, Brazil): latitude `None`, longitude `None`
  - `L100000300507` Düsten Gas Field (Germany): latitude `None`, longitude `None`
  - `L100000300515` Entenschnabel (Duckbill) Gas Field (Germany): latitude `None`, longitude `None`
  - `L100000300595` Siedenburg/Staffhorst (Zechstein) Gas Field (Germany): latitude `None`, longitude `None`
  - `L100000300602` Thönse (Jura) Oil and Gas Field (Germany): latitude `None`, longitude `None`
  - `L100000300645` Wilde Oil and Gas Field (Ireland): latitude `None`, longitude `None`
  - `L100000300716` Cupello-San Salvo Gas Field (Italy): latitude `None`, longitude `None`
  - `L100000300749` Grottole-Ferrandina Gas Field (Italy): latitude `None`, longitude `None`
  - `L100000300779` Minerbio Gas Field (Italy): latitude `None`, longitude `None`
  - `L100000301554` Lubliniec-Cieszanów Gas Field (Poland): latitude `None`, longitude `None`
  - ...and 608 more. Of all 618 null-geometry rows, 618 have a null `Latitude` or `Longitude` and 0 have a non-null value outside the valid range.
- Status, discovery, FID and production-start years are stored as integers; GEM records only
  whole-number years, confirmed at build time (no fractional value exists in this release).
- `owner_s` and `parent_s` are GEM's "Owner(s)" and "Parent(s)" columns; the snake-cased name keeps
  the parenthesis as a literal `_s`, following this catalog's general column-naming rule.

## Why production and reserves data are not folded into this file

GEM ships two more field-level sheets in the same workbook, not published here:
`Field-level_production_data` and `Field-level_reserves_data`. Both are keyed by `unit_id` but carry
**several rows per field** (one row per data year, source or classification), and both mix
incompatible units in the same column: production's `Units (converted)` is `million bbl/y`,
`million m³/y` or `million boe/y`; reserves' is `million bbl`, `million m³` or `million boe`, under
one of 200-plus free-text `Reserves classification` values (1P, 2P, proved, EUR and others). Summing
`Quantity (converted)` across rows of different units or classifications without first filtering would
silently mix barrels of oil, cubic metres of gas and barrels-of-oil-equivalent as if they were the same
number. Picking one convention, one classification and one aggregation rule for a single style field
is a data-cleaning decision this mirror does not make for you; query the two sheets directly if you
need them (they are not currently published as a Portolan asset).

## Files

- GeoParquet 1.1: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet` (Hilbert-sorted, zstd, with a `bbox` covering column),
  7,673 rows, 618 of them with NULL geometry and NULL bbox.
- GeoParquet 1.1: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction-outlines.parquet`, 972 rows, `bbox` covering column.
- PMTiles: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.pmtiles`, layers `oil-gas-extraction`, `oil-gas-extraction-outlines`, zoom 0 to 10.
  `oil-gas-extraction` tiles carry only: `unit_id`, `unit_name`, `fuel_type`, `country_area`, `subnational_unit`, `production_type`, `status`, `status_year`, `onshore_offshore`, `location_accuracy`, `field_outline_status`, `operator`, `basin`.
  `oil-gas-extraction-outlines` tiles carry only: `unit_id`, `unit_name`, `fuel_type`, `status`, `country_area`, `onshore_offshore`.
  Both layers list the same attribute names in the tile metadata because they were tiled from one
  joined file; a layer's own attributes are the ones it fills. Use the GeoParquet for everything else.
  No feature is dropped at any zoom (density dropping is off). The largest tile at zoom 0 to 3 is
  43,518 bytes.

## How to read it

Every query below was run against the local copy of these files before it was written down, and each
returned rows. DuckDB reads the public URLs directly.

### Recipe 1: Fields by status and fuel type

Cross-tabulate GEM's status and fuel type. Returned 31 rows when tested.

```sql
SELECT status, fuel_type, count(*) AS fields
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet')
GROUP BY ALL
ORDER BY status, fields DESC;
```

### Recipe 2: Operating fields by country

Which countries have the most operating fields. Returned 10 rows when tested.

```sql
SELECT country_area, count(*) AS fields
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY fields DESC
LIMIT 10;
```

### Recipe 3: Fields in a bounding box (uses the `bbox` covering column)

The UK and Norwegian North Sea. Filtering on the `bbox` struct lets a reader skip row groups without decoding geometry; no spatial extension is needed. Returned 10 rows when tested.

```sql
SELECT unit_id, unit_name, status, fuel_type, onshore_offshore
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet')
WHERE bbox.xmin >= -4 AND bbox.xmax <= 8
  AND bbox.ymin >= 54  AND bbox.ymax <= 62
ORDER BY unit_id
LIMIT 10;
```

### Recipe 4: Join a field's point row to its mapped outline

`unit_id` is the join key between the two files. Only fields with `field_outline_status = 'mapped'` have a matching row in the outlines file. Returned 10 rows when tested.

```sql
SELECT m.unit_id, m.unit_name, m.status, o.fuel_type
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet') AS m
JOIN read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction-outlines.parquet') AS o USING (unit_id)
WHERE m.field_outline_status = 'mapped'
ORDER BY m.unit_id
LIMIT 10;
```

### Recipe 5: Mapped outline area by fuel type (needs the spatial extension)

Great-circle-corrected area in square kilometres, summed across the mapped outlines only; this is not an estimate for every field, see AGENTS.md. Returned 3 rows when tested.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT fuel_type,
       count(*) AS outlines,
       round(sum(ST_Area_Spheroid(geometry)) / 1e6) AS total_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction-outlines.parquet')
GROUP BY fuel_type
ORDER BY total_km2 DESC;
```

### Recipe 6: Fields within 100 km of a point (needs the spatial extension)

A `bbox` prefilter first, then exact great-circle distance. The point is Midland, Texas, in the Permian Basin. Returned 10 rows when tested.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT unit_id, unit_name, status, basin,
       round(ST_Distance_Sphere(geometry, ST_Point(-102.08, 31.99)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet')
WHERE bbox.xmin BETWEEN -103.5 AND -100.5 AND bbox.ymin BETWEEN 30.5 AND 33.5
  AND ST_Distance_Sphere(geometry, ST_Point(-102.08, 31.99)) < 100000
ORDER BY km
LIMIT 10;
```

### Recipe 7: Fields with an unusable field outline

Lists the fields whose Field outline (WKT) cell exists but could not be parsed, all of them truncated at Excel's cell character limit. Returned 138 rows when tested.

```sql
SELECT unit_id, unit_name, status
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet')
WHERE field_outline_status = 'unusable'
ORDER BY unit_id;
```

## How this was built

`tools/collections/build_oil-gas-extraction.py` rebuilds everything from GEM's workbook. The two
GeoParquet files are built independently (points from `Latitude`/`Longitude`, polygons from
`Field outline (WKT)` parsed and validated with shapely), then tiled from a single joined
Hilbert-sorted file with a `layer` column, so both layers are in one archive:

```
tylertoo tiles staging/tmp/oil-gas-extraction/tiles_input.parquet staging/publish/oil-and-gas/oil-gas-extraction/oil-gas-extraction.pmtiles --layer-column layer --max-zoom 10 --min-zoom 0 --attribution "© Global Energy Monitor, CC BY 4.0" --name "Global Oil and Gas Extraction Tracker" --description "Global Oil and Gas Extraction Tracker, March 2026 release, fields and field outlines" --memory-limit 700MB --force --spill-dir staging/tmp/oil-gas-extraction --no-density-drop
```

The workbook is Global-Oil-and-Gas-Extraction-Tracker-March-2026.xlsx, release date 2026-03-01.
