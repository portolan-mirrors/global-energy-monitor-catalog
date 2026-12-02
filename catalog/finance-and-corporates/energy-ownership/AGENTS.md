# AGENTS.md: Global Energy Ownership Tracker (November 2026)

Guidance for agents and scripts using the `energy-ownership` collection. Every number is measured from this release's
data at build time. Source: [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/).

## What this collection is

The Ownership Tracker has no coordinates. It has two parts here:

- **energy-ownership.parquet**, a GeoParquet of **50,655 mapped assets**, one row per asset, with
  point or line geometry **borrowed** from whichever of this catalog's nine asset collections hosts it
  (`host_collection` says which) and ownership rolled up from GEM's edge-level sheet.
- **asset-ownership.parquet**, **entity-ownership.parquet** and **entities.parquet**: the tracker's
  `Asset_Ownership`, `Entity_Ownership` and `All_Entities` sheets, republished unchanged, column names in
  snake_case, every row kept. These three are plain Parquet, no geometry.

All 11 of the Asset_Ownership sheet's `Asset Type` values now reach a host collection in this catalog.
Measured join rate per type (distinct assets Asset_Ownership references for that type, versus how many
matched their host's own ID column):

| Asset Type | matched / referenced | rate | host collection |
|---|---|---|---|
| Coal Plant | 14,651 / 14,651 | 100.0% | power-plants |
| Oil & Gas Plant | 13,940 / 13,940 | 100.0% | power-plants |
| Natural Gas Transmission Pipeline | 3,716 / 3,745 | 99.2% | gas-pipelines |
| Bioenergy Plant | 3,914 / 3,914 | 100.0% | power-plants |
| Cement or Concrete Plant | 3,867 / 3,867 | 100.0% | cement-plants |
| Coal Mine | 3,715 / 3,715 | 100.0% | coal-mines |
| Oil or NGL Pipeline | 1,811 / 1,874 | 96.6% | oil-ngl-pipelines |
| LNG Terminals | 1,254 / 1,254 | 100.0% | lng-terminals |
| Chemicals | 1,320 / 1,320 | 100.0% | chemical-plants |
| Iron & Steel Plant | 1,293 / 1,293 | 100.0% | iron-steel-plants |
| Iron Ore Mine | 961 / 961 | 100.0% | iron-ore-mines |

**`Oil or NGL Pipeline` is the one type that does not join at 100%.** This tracker's snapshot of the Global
Oil Infrastructure Tracker is the March 2025 release (GEM's own About sheet says so); the oil-ngl-pipelines
collection here is built from the June 2026 release. In the 14 months between those two releases GEM
renumbered or retired some pipeline projects, so 63
of the 1,874 project IDs this tracker references no longer exist
in oil-ngl-pipelines. This is a release-skew gap, not a missing collection; recipe 7 finds the stranded
edges. Of the 1,811 that did match,
338 have null geometry in oil-ngl-pipelines itself
(no drawn route), the same gap gas-pipelines has for
444 of its matched pipelines.

100 ownership edge rows total (Natural Gas Transmission Pipeline (29 assets), Oil or NGL Pipeline (63 assets)) belong to an asset ID this
catalog cannot find in any host collection. They are **not lost**: they stay in `asset-ownership.parquet`
at full detail, simply absent from the map and from the joined file.

## What one row in the main file means

One row is **one mapped asset**: for Coal Plant, Oil & Gas Plant, Bioenergy Plant and LNG Terminals this is
one GEM unit or terminal unit (`asset_unit_id`); for every other asset type (Coal Mine, Natural Gas
Transmission Pipeline, Cement or Concrete Plant, Chemicals, Iron & Steel Plant, Iron Ore Mine, Oil or NGL
Pipeline), GEM's ownership tracker has no unit-level ID, so it is one GEM mine, plant or pipeline project
(`asset_id`). Ownership columns (`owner_count`, every `majority_owner_*` column, `state_owned_share_pct`, `state_ownership_class`,
`total_share_reported_pct`, `any_imputed_share`) are **rolled up across every immediate-owner edge for that
asset**. Never read them as if they described one owner's edge; join `asset-ownership.parquet` for the
edge-level rows.

**Duplicate-row quirk: coal-mines keeps a separate point per mine project phase under one `GEM Mine ID`.**
GEM's ownership tracker has no phase-level ID for coal mines, only a mine-level `Asset ID`. Where
coal-mines carries more than one point for that mine ID (a separate project phase, each with its own
status), this file repeats the **same** ownership rollup at each of those points, because that rollup is
genuinely the mine's ownership, not any one phase's. This affects 213 of 50,655
rows (measured at build time, 50,442 distinct assets). Count assets with
`count(DISTINCT asset_id)` or `count(DISTINCT asset_unit_id)` filtered to the right asset_type, never
`count(*)`.

969 rows have `majority_owner_tied = true`: two or more owners tied at the largest reported
share, so `majority_owner_entity_id` only breaks the tie by the lowest Entity ID. 1,261 rows
have at least one owner whose share GEM imputed rather than sourced (`any_imputed_share`).
315 rows have `total_share_reported_pct` not equal to 100: do not read a sum
under 100 as "the remaining share is unowned".

## Join keys

| Key | Where | Joins to |
|---|---|---|
| `asset_unit_id` | this file, asset-ownership.parquet | `power-plants.gem_unit_phase_id`, `lng-terminals.unitid` |
| `asset_id` | this file, asset-ownership.parquet | `coal-mines.gem_mine_id`, `gas-pipelines.project_id`, `oil-ngl-pipelines.project_id`, `cement-plants.gem_plant_id`, `chemical-plants.gem_plant_id`, `iron-steel-plants.gem_plant_id`, `iron-ore-mines.gem_asset_id` |
| `majority_owner_entity_id`, `immediate_owner_entity_id`, `interested_party_id`, `subject_entity_id`, `entity_id` | this file, the three full tables | `entities.entity_id` |

## Tracing an owner's ultimate parent

GEM computes an ultimate parent per entity. Quoted verbatim from this release's About sheet:

> To aggregate data at a high level, GEM has created a particular definition for the ultimate parent entities, referred to below as simply the "parent(s)." Within each ownership chain (or branch), GEM defines a parent following the rules described below:
> - The lowest-level publicly listed company, if any.
> - If there are no listed companies, then the highest-level state-owned enterprise, if any. That is, the parent is not assigned to a state or state body if there is a lower-level legal entity.
> - If there are no listed companies or state-owned enterprises, then the parent is assigned to the highest-level privately owned company. Natural persons are not assigned as parents, as long as there is available data on lower-level entities. In certain cases, in which the highest-level owners are general investors, such as major banks, then we define the parent as the highest-level energy company in that chain or branch.

That computed answer is already in `entities.parquet` as `gem_parents` / `gem_parents_ids`, populated for
most entities and null for the rest (GEM found no resolvable parent under the rule above). For the raw
chain behind it, or to trace an entity GEM's own computation does not cover, use
`entity-ownership.parquet` (`subject_entity_id` is owned by `interested_party_id`) with a recursive query
(recipe 5).

## Licensing

Global Energy Ownership Tracker is licensed CC BY 4.0 by Global Energy Monitor, quoted verbatim from this release's
About sheet:

> Copyright © Global Energy Monitor. Global Energy Ownership Tracker, November 2026 release. Distributed under a Creative Commons Attribution 4.0 International Public License.

GEM's About sheet also notes: "*Chinese ownership has not been updated since early 2023*."

## Columns

All columns of every file here, with types and descriptions, are in `table:columns` of
[collection.json](collection.json): one block per asset (under `assets.data`), one for each full table
(`assets.asset-ownership`, `assets.entity-ownership`, `assets.entities`). Columns whose description begins
with `Derived.` are not GEM's own: every `majority_owner_*` column, `host_collection`, `owner_count`,
`ownership_origin`, `state_owned_share_pct`, `state_ownership_class`, `total_share_reported_pct`,
`any_imputed_share`, `geometry` and `bbox`.

## Tested DuckDB queries
### 1. Owners with the most coal plant units

Count distinct coal plant units each owner holds any share of, from the joined layer.

```sql
SELECT majority_owner_name, majority_owner_entity_id, count(*) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet')
WHERE asset_type = 'Coal Plant'
GROUP BY 1, 2
ORDER BY units DESC
LIMIT 10;
```

### 2. Fully state-owned assets by country

Assets whose owners are entirely state or state body, by country.

```sql
SELECT country_area, asset_type, count(*) AS assets
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet')
WHERE state_ownership_class = 'full'
GROUP BY 1, 2
ORDER BY assets DESC
LIMIT 10;
```

### 3. Join back to the host collection for status and capacity

The joined layer deliberately carries no status or capacity; join back to power-plants on asset_unit_id = gem_unit_phase_id for those.

```sql
SELECT o.asset_type, o.majority_owner_name, p.status, p.capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet') o
JOIN read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet') p ON o.asset_unit_id = p.gem_unit_phase_id
WHERE o.asset_type = 'Coal Plant' AND o.state_ownership_class = 'full'
ORDER BY p.capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 4. An owner's GEM-computed ultimate parent

entities.parquet carries GEM's own precomputed ultimate parent per entity (see AGENTS.md for the rule); unnest it rather than walking the chain yourself for the common case.

```sql
SELECT entity_id, name, unnest(string_split(gem_parents, '; ')) AS parent,
       unnest(string_split(gem_parents_ids, '; ')) AS parent_id_with_share
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/entities.parquet')
WHERE gem_parents IS NOT NULL
LIMIT 10;
```

### 5. Walk the full entity-to-entity ownership chain

entity-ownership.parquet is the raw chain GEM's own parent computation is built from; a recursive query walks it one link at a time from a sample subject entity.

```sql
WITH RECURSIVE chain(subject_entity_id, interested_party_id, depth) AS (
  SELECT subject_entity_id, interested_party_id, 1
  FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/entity-ownership.parquet')
  WHERE subject_entity_id = (SELECT subject_entity_id FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/entity-ownership.parquet') LIMIT 1)
  UNION ALL
  SELECT c.subject_entity_id, e.interested_party_id, c.depth + 1
  FROM chain c JOIN read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/entity-ownership.parquet') e ON c.interested_party_id = e.subject_entity_id
  WHERE c.depth < 10
)
SELECT * FROM chain ORDER BY depth;
```

### 6. Owners tied for the largest reported share

majority_owner_tied flags assets where picking a single majority owner needed a tie-break; inspect them before trusting majority_owner_name as a true majority.

```sql
SELECT asset_type, asset_name, majority_owner_name, majority_owner_share_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet')
WHERE majority_owner_tied
ORDER BY asset_type
LIMIT 10;
```

### 7. Ownership edges stranded off the map

Edges whose asset_id or asset_unit_id is not in the joined layer at all: GEM's ownership tracker references the asset, but no host collection has that ID in this release (a release-skew gap for Oil or NGL Pipeline; see AGENTS.md). They stay in asset-ownership.parquet at full detail.

```sql
SELECT a.asset_type, count(*) AS ownership_rows, count(DISTINCT coalesce(a.asset_unit_id, a.asset_id)) AS assets
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/asset-ownership.parquet') a
WHERE NOT EXISTS (
  SELECT 1 FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet') m
  WHERE m.asset_type = a.asset_type AND m.asset_id = a.asset_id
    AND (m.asset_unit_id = a.asset_unit_id OR (m.asset_unit_id IS NULL AND a.asset_unit_id IS NULL))
)
GROUP BY 1
ORDER BY ownership_rows DESC;
```

## Map styles

See `catalog/energy-ownership/styles/`: asset type (default), the majority owner's entity type, state ownership and
domestic/foreign majority owner. Each style has a circle layer (`host_collection` not in
`('gas-pipelines', 'oil-ngl-pipelines')`) and a line layer (`host_collection` in that pair), both coloured
by the same expression, since this file mixes point and line geometry. Tiles carry only:
`asset_type`, `asset_id`, `asset_unit_id`, `asset_name`, `host_collection`, `country_area`, `owner_count`, `majority_owner_name`, `majority_owner_entity_type`, `majority_owner_country`, `majority_owner_share_pct`, `ownership_origin`, `state_owned_share_pct`, `state_ownership_class`.

## How this was built

`tools/collections/build_energy-ownership.py` joins the `Asset_Ownership` sheet of `Global-Energy-Ownership-Tracker-November-2026-V1.xlsx` to power-plants,
coal-mines, gas-pipelines, lng-terminals, cement-plants, chemical-plants, iron-steel-plants,
iron-ore-mines and oil-ngl-pipelines by `asset_unit_id` or `asset_id` (measured join rate per type is the
table above), rolls ownership up per asset with DuckDB window functions, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox --geoparquet-version 1.1` (zstd), and tiles the rows with non-null geometry
with:

```
tylertoo tiles energy-ownership.parquet (filtered to non-null geometry) energy-ownership.pmtiles --layer-name energy-ownership --min-zoom 0 --max-zoom 10 --no-density-drop --name Global Energy Ownership Tracker: mapped assets --description Global Energy Ownership Tracker, November 2026 release, rolled up to one row per mapped asset --attribution © Global Energy Monitor, CC BY 4.0 --spill-dir <tmp dir> --memory-limit 700MB -f --include-property asset_type --include-property asset_id --include-property asset_unit_id --include-property asset_name --include-property host_collection --include-property country_area --include-property owner_count --include-property majority_owner_name --include-property majority_owner_entity_type --include-property majority_owner_country --include-property majority_owner_share_pct --include-property ownership_origin --include-property state_owned_share_pct --include-property state_ownership_class
```

Release mirrored: November 2026 (GEM file created 2026-11-01). Build order: power-plants, coal-mines,
gas-pipelines, lng-terminals, cement-plants, chemical-plants, iron-steel-plants, iron-ore-mines and
oil-ngl-pipelines must already be built; this builder reads their published GeoParquet.
