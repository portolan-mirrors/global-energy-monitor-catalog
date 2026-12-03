# AGENTS.md: LNG carriers (vessels, at their build shipyard), GEM June 2026

**Every point in this collection is the shipyard where the vessel was built, not the vessel's current
or operating location.** Vessels move after delivery and GEM does not track live vessel position in
this file; the only coordinate GEM gives for a vessel is where it was built. Read this whole section
before mapping, filtering or joining anything.

Guidance for agents and scripts using the `lng-carriers` collection. Every statement is quoted from Global
Energy Monitor's documentation or measured from the data in this release. Source:
[Global Gas Infrastructure Tracker (LNG carriers)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.pmtiles`.

## What a row is

One row per **vessel**: 1,202 rows, 32 named shipyards in 12
countries and areas (0 row(s) have no `shipbuilder` at all). `status` is `active`,
`on order` or `proposed` (active 822, on order 362, proposed 18). There is no fuel, cargo or facility type column
to confuse with other trackers: this is a vessel table, not a terminal or plant table.

## Why this is a shipyard map, not a fleet-location map

This sheet has exactly one coordinate pair, `Yard location latitude`/`Yard location longitude`, GEM's
own build-site location for the vessel. There is no "current location", no port call data and no AIS
position anywhere in this release. The point is published as `yard_latitude`/`yard_longitude` and as
`geometry`, both named and described to say so. Treat every map of this collection as "where the fleet
was built", never "where the fleet is".

## No feasible join to any other collection

This sheet carries **no GEM entity ID, GEM location ID or GEM asset ID of any kind** (confirmed against
the full 40-column list). The closest things to an identifier are `imo_number`
(1,145 of 1,202 vessels, globally unique) and `hull_number` (shipyard-assigned,
not unique across shipyards). **A join was attempted and failed**: every other built collection in this
catalog was checked for an IMO-number-shaped column and none has one, so there is no ID join from this
collection to `lng-terminals` or to any other collection here. A name match between `shipowner` and an
entity name elsewhere would be fuzzy text matching, not an ID join, and is not done here.

## Join keys (within this collection only)

- `imo_number` is globally unique per vessel where present; GEM's own international ship identifier.
- `shipbuilder` identifies the shipyard that built the vessel. `yard_vessel_count` (derived) repeats the
  count of vessels sharing that `shipbuilder` across every row of the same yard; group by `shipbuilder`
  to get the same number from first principles (recipe 2).
- `hull_number` is unique only within one shipyard; do not treat it as a global identifier.

## Quirks that give silently wrong answers

- **The point is a build site, not a position.** Never read `yard_latitude`, `yard_longitude` or
  `geometry` as the vessel's location. 1,194 of 1,202 rows share their point with
  at least one other vessel, and 24 of 32 named yards built more
  than one vessel here; a single dot on a map of this collection is very often many vessels, not one.
- **`yard_vessel_count` counts vessels, not capacity or activity.** It is a row count per `shipbuilder`,
  computed here and not a GEM column; it is null wherever `shipbuilder` is null.
- **Capacity has one unit but can be missing.** `capacity` is `capacity_units` (41 rows
  have no capacity at all); `capacity_units` is `cbm` whenever `capacity` is given, in this release.
- **Delivery year can be text.** `delivery_year` holds a single integer year, null for
  25 vessels (most are `on order` or `proposed`) (4 row(s) hold a text range such as "2029-2030" in `delivery_year_text` instead.)
- **Yard coordinates are mostly but not fully exact.** `yard_location_accuracy` values this release:
  `approximate`, `exact` (5 rows approximate).
- **`[ref]` columns are citations, not data.** Every `<field> [ref]` column is a footnote string paired
  with its data column; there are 18 such pairs in the source sheet.

## Columns

All 40 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`yard_vessel_count`, `geometry` and `bbox`. `yard_latitude`/`yard_longitude` are GEM's own values, kept
under names that read as the shipyard rather than the GEM headers' generic "latitude"/"longitude".

## Tested DuckDB queries

### 1. Vessels by status and type

```sql
SELECT status, vessel_type, count(*) AS vessels
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet')
GROUP BY ALL
ORDER BY status, vessels DESC;
```

### 2. Busiest shipyards (fleet size per yard)

`yard_vessel_count` is the same value for every vessel of a yard, so grouping confirms it against a
plain count.

```sql
SELECT shipbuilder, any_value(shipbuilder_yard_country_area) AS country,
       any_value(yard_vessel_count) AS vessels_built, count(*) AS rows_checked
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet')
WHERE shipbuilder IS NOT NULL
GROUP BY shipbuilder
ORDER BY vessels_built DESC
LIMIT 10;
```

### 3. Active fleet capacity by shipyard country

```sql
SELECT shipbuilder_yard_country_area, count(*) AS vessels, round(sum(capacity)) AS total_cbm
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet')
WHERE status = 'active'
GROUP BY shipbuilder_yard_country_area
ORDER BY total_cbm DESC NULLS LAST
LIMIT 10;
```

### 4. Vessels on order or proposed, by propulsion type

```sql
SELECT propulsion_type, status, count(*) AS vessels
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet')
WHERE status IN ('on order', 'proposed')
GROUP BY ALL
ORDER BY vessels DESC;
```

### 5. Bounding-box filter with the bbox covering column (South Korea's shipyards)

```sql
SELECT name, shipbuilder, status, capacity
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet')
WHERE bbox.xmin > 126 AND bbox.xmax < 130
  AND bbox.ymin > 34 AND bbox.ymax < 36
ORDER BY capacity DESC NULLS LAST
LIMIT 10;
```

### 6. Shipyards within 200 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT DISTINCT shipbuilder, shipbuilder_yard_country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(129.0, 35.1)) / 1000) AS km_from_busan
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet')
WHERE bbox.xmin BETWEEN 120 AND 140 AND bbox.ymin BETWEEN 30 AND 40
  AND ST_Distance_Sphere(geometry, ST_Point(129.0, 35.1)) < 200000
ORDER BY km_from_busan;
```

### 7. Stacked points: vessels sharing one shipyard point

```sql
SELECT yard_latitude, yard_longitude, any_value(shipbuilder) AS shipbuilder, count(*) AS vessels
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet')
WHERE shipbuilder IS NOT NULL
GROUP BY yard_latitude, yard_longitude
HAVING count(*) > 1
ORDER BY vessels DESC
LIMIT 10;
```


## Map styles

See `catalog/lng-carriers/styles/`: one MapLibre style per question (status, vessel type, propulsion type,
vessels built per shipyard, and carrying capacity). Each points at `pmtiles://../lng-carriers.pmtiles`. The
"Vessels built per shipyard" style exists specifically to make the stacking honest: it sizes and
colours every point by `yard_vessel_count` instead of leaving same-yard vessels as an indistinguishable
stack. The tiles keep every point at every zoom (no thinning) and carry only these attributes:
name, imo_number, status, shipowner, shipbuilder, shipbuilder_yard_country_area, vessel_type, cargo_type, propulsion_type, capacity, capacity_units, delivery_year, yard_vessel_count, delivery_year_text.

## How this was built

`tools/collections/build_lng-carriers.py` reads the `data` sheet of `GEM LNG Carrier Tracker - June 2026 release.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry from
the shipyard coordinates, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1,
zstd) and tiles with:

```
tylertoo tiles lng-carriers.parquet lng-carriers.pmtiles --layer-name lng-carriers --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key yard_vessel_count --sort-direction desc --feature-order yard_vessel_count:desc --name "GEM LNG carriers (vessels, at build shipyard)" --description "Global Gas Infrastructure Tracker (LNG carriers), June 2026 release, one point per vessel at its shipyard" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property name --include-property imo_number --include-property status --include-property shipowner --include-property shipbuilder --include-property shipbuilder_yard_country_area --include-property vessel_type --include-property cargo_type --include-property propulsion_type --include-property capacity --include-property capacity_units --include-property delivery_year --include-property yard_vessel_count --include-property delivery_year_text
```

Tiles span z0 to z4. Rows dropped for missing or invalid yard coordinates:
18 of 1220.
Release mirrored: June 2026 (GEM file created 2026-06-01). License CC BY 4.0, attribution "Global
Energy Monitor".
