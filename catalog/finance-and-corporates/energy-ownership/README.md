# Global Energy Ownership Tracker: mapped assets and full ownership tables (November 2026)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

The Global Energy Ownership Tracker has no coordinates. It names assets by the same ID scheme GEM's other
trackers use, and owners by a GEM entity ID.

GEM's [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/) maps the ownership chain of an energy asset
from its direct owner up to its ultimate parent: a corporation, an investment firm, or a government. GEM
reports an ownership stake for every controlling interest, and for a non-controlling, minority interest
only once it clears a 5% ownership threshold; a smaller stake goes unrecorded. GEM's tracker page does not
state a geographic scope for this tracker, and it does not say whether its entity IDs are shared with
GEM.Wiki page IDs or with any other ID scheme used elsewhere on GEM's site; treat that as unconfirmed
rather than assume it.

This collection does two things with that:

1. Borrows point or line geometry from the nine collections already in this catalog that cover its 11
   asset types (power-plants, coal-mines, gas-pipelines, lng-terminals, cement-plants, chemical-plants,
   iron-steel-plants, iron-ore-mines, oil-ngl-pipelines), rolls GEM's edge-level ownership rows up to one
   row per asset, and publishes that as a map layer: 50,655 rows (50,442
   distinct assets; see the duplicate-row note below), 49,873 with geometry.
2. Republishes the tracker's own tables at full edge-level detail and unchanged, so no ownership row is
   lost, including 100 edge rows whose asset is not in any host collection
   (Natural Gas Transmission Pipeline (29 assets), Oil or NGL Pipeline (63 assets)).

**Collections you can join to.** This tracker's own coverage statement names eleven GEM asset trackers;
every one of them is already published in this catalog, as nine collections (power-plants covers three of
the eleven asset types). This is the join hub of the catalog: join on `asset_unit_id` or `asset_id` (see
Join keys in [AGENTS.md](AGENTS.md)), and `host_collection` on each row names which collection to join to.

| Asset type(s) | Collection |
|---|---|
| Coal Plant, Oil & Gas Plant, Bioenergy Plant | [power-plants](../../energy-transition/power-plants/README.md) |
| Coal Mine | [coal-mines](../../coal/coal-mines/README.md) |
| Natural Gas Transmission Pipeline | [gas-pipelines](../../oil-and-gas/gas-pipelines/README.md) |
| LNG Terminals | [lng-terminals](../../oil-and-gas/lng-terminals/README.md) |
| Cement or Concrete Plant | [cement-plants](../../heavy-industry/cement-plants/README.md) |
| Chemicals | [chemical-plants](../../heavy-industry/chemical-plants/README.md) |
| Iron & Steel Plant | [iron-steel-plants](../../heavy-industry/iron-steel-plants/README.md) |
| Iron Ore Mine | [iron-ore-mines](../../heavy-industry/iron-ore-mines/README.md) |
| Oil or NGL Pipeline | [oil-ngl-pipelines](../../oil-and-gas/oil-ngl-pipelines/README.md) |

The [coal-finance](../coal-finance/README.md) and [gas-finance](../gas-finance/README.md) collections carry
the same GEM entity ID scheme in their owner and parent columns, so they join to this tracker's `entity_id`
too, even though neither one joins to it on an asset ID.

**Ten of the 11 asset types join at 100%.** `Oil or NGL Pipeline` does not: see the join-rate table and the
release-skew note in [AGENTS.md](AGENTS.md).

**A row in the main file is one mapped asset, not one ownership edge.** An asset with several owners has
several rows in `asset-ownership.parquet` but one row here, with `owner_count` and a majority owner rolled
up. Never read `owner_count` or the majority owner fields as if they were per-edge; see
[AGENTS.md](AGENTS.md) for what each rollup column means and its limits.

**coal-mines keeps a separate point per mine project phase under one mine ID.** 213 rows
here repeat one mine's ownership rollup across two phase points, because GEM's ownership tracker has no
phase-level ID for coal mines, only a mine-level one. See AGENTS.md before counting rows as counting assets.

**Two host collections carry line, not point, geometry**: gas-pipelines and oil-ngl-pipelines. Filter on
`host_collection` to tell them apart from the point-geometry hosts.

Style fields: `asset_type` (all 11 tracker types), the majority owner's `majority_owner_entity_type`
(legal entity 48,308, state body 1,586, unknown entity 297, state 254, arrangement 159, person 51),
`state_ownership_class` (none 48,706, partial
172, full 1,777), and
`ownership_origin`, a coarse domestic/foreign signal comparing the majority owner's country to the asset's
own country as plain text (domestic 47,193, foreign
2,771, unknown 691).

The full tables (`asset-ownership.parquet`, `entity-ownership.parquet`, `entities.parquet`) let you trace
an owner's ultimate parent, including for an asset this map does not show. See the "tested queries" in
[AGENTS.md](AGENTS.md).

Tiles carry only the attributes the map styles and popups need; the GeoParquet files have every column.

## More from GEM

- [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/), GEM's project page for this tracker
- [Finance and Corporates](https://globalenergymonitor.org/finance-and-corporates), GEM's theme page for
  this and the other finance and ownership trackers
- [GEM.Wiki](https://www.gem.wiki/), GEM's per-asset and per-entity wiki pages
- Related GEM trackers: [Private Equity Tracker](https://globalenergymonitor.org/projects/private-equity-tracker),
  [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker),
  [Global Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker)

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`energy-ownership.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet) | 34.5 MB |
| PMTiles | [`energy-ownership.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.pmtiles) | 47.1 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Asset type (default) | Which kind of energy or industrial asset: coal and gas/oil power units, bioenergy units, coal mines, gas and oil/NGL transmission pipelines (drawn as lines), LNG terminal units, cement, chemical and iron and steel plants, and iron ore mines. |
| Majority owner's entity type | The kind of entity (legal entity, state, state body, arrangement, unknown entity or person) that holds the largest reported ownership share of each asset. |
| State ownership | Whether any owner of the asset is a state or state body: none, a partial state share, or fully state-owned (state_owned_share_pct 100 or more). |
| Domestic or foreign majority owner | Whether the asset's majority owner's country matches the asset's own country (domestic), differs (foreign), or either is unknown. A coarse text match; see AGENTS.md. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Energy Ownership Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **November 2026** (source file `Global-Energy-Ownership-Tracker-November-2026-V1.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Energy Ownership Tracker, November 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
