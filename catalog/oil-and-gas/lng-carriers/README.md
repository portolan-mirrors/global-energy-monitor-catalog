# LNG carriers, at their build shipyard: Global Gas Infrastructure Tracker, June 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is the world's LNG carrier fleet actually built? This collection holds every vessel in Global
Energy Monitor's June 2026 release of the Global Gas Infrastructure Tracker's LNG Carrier sheet:
1,202 vessels. **Each point is the shipyard where the vessel was built, not the vessel's
current or operating location.** Vessels move after delivery; GEM does not track live vessel position
in this file, and this sheet carries no coordinate for it. The only coordinate GEM gives is the build
shipyard, so that is what is mapped here.

GEM calls LNG carriers effectively the gas "pipelines of the sea", and publishes the LNG Carrier Tracker
as a component of the [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) (GGIT), built jointly with Solutions
for Our Climate (SFOC). GGIT bundles gas pipelines, LNG terminals and LNG carriers into one GEM tracker;
this catalog splits them into three collections instead, one per geometry and row unit (a vessel here has
no row-level match in [gas pipelines](../gas-pipelines/README.md) or
[LNG terminals](../lng-terminals/README.md)). GEM tracks the active fleet plus vessels on order or
proposed, states no size cutoff for inclusion, and has updated the LNG Carrier Tracker quarterly since its
first release in December 2025.

32 shipyards in 12 countries and areas built these vessels. The busiest are
Hanwha Ocean (280 vessels), Samsung Heavy Industries (278) and HD Hyundai Heavy Industries (264). Status counts:
active 822, on order 362, proposed 18.

**Many vessels share one point.** 1,194 of 1,202 rows sit at a yard point shared
with at least one other vessel, and 24 of 32 named yards built
more than one vessel in this file. A derived column, `yard_vessel_count`, counts vessels per yard, and the
"Vessels built per shipyard" style colours and sizes every point by it, so a busy yard reads as a larger,
darker point rather than as an indistinguishable stack.

**No ID join to any other collection exists.** This sheet has no GEM entity ID, GEM location ID or GEM
asset ID of any kind, only the vessel's own IMO number and shipyard-assigned hull number. No other
collection in this catalog carries an IMO number either, so there is no feasible ID join, to
[lng-terminals](../lng-terminals/README.md) or anything else. See [AGENTS.md](AGENTS.md) for the full
note.

These vessels move the gas that starts at the fields in this catalog's
[oil and gas extraction](../oil-gas-extraction/README.md) collection, after it travels through
[gas pipelines](../gas-pipelines/README.md) to the export and import terminals in
[LNG terminals](../lng-terminals/README.md). No ID joins any of those collections to this one; the
connection is read, not queried.

Caveats worth knowing before you map or sum anything:

- **The point is a construction site, not a vessel position.** Treat `yard_latitude`/`yard_longitude`
  and `geometry` as "built here", never "is here" or "operates here".
- **Capacity has one unit.** `capacity` is in `capacity_units` (always `cbm` when given; null for
  41 vessels). Median 174,000.0 cbm, max 271,000.0 cbm.
- **Delivery year can be a range.** `delivery_year` is null for 25 vessels
  (on order or proposed vessels often lack one); a few rows hold a text range such as "2029-2030" in
  `delivery_year_text` instead of a single `delivery_year`.
- **On order and proposed vessels are included** (362 on order,
  18 proposed); filter on `status` before totalling capacity.
- `yard_location_accuracy` marks 5 shipyard coordinates as approximate rather than exact.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) — GEM's tracker page, with the interactive map, dashboard,
  methodology and release notes for pipelines, LNG terminals and LNG carriers.
- [Oil and gas](https://globalenergymonitor.org/oil-and-gas) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual terminals and companies.
- [Solutions for Our Climate](https://www.forourclimate.org/) — GEM's partner organization for the LNG
  Carrier Tracker.
- Related GEM trackers: [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/),
  [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/),
  [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`lng-carriers.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet) | 0.1 MB |
| PMTiles | [`lng-carriers.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.pmtiles) | 0.2 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Vessel status (default) | Colour is GEM's status for each vessel: blue is active, gold is on order, teal is proposed. Every point is the vessel's shipyard, not its location; vessels of the same yard stack at one point. |
| Vessel type | Colour is GEM's vessel type (conventional, FSRU, FSU, icebreaker, q-flex, q-max and others); pale points have no type recorded. Points are shipyards, not vessel positions. |
| Propulsion type | Colour is GEM's propulsion type (X-DF, DFDE, steam and others); pale points have no propulsion type recorded. Points are shipyards, not vessel positions. |
| Vessels built per shipyard | Darker, larger points are shipyards that have built more vessels in this file, from cream (a handful) to navy (the biggest yards); size and colour both follow the count, since every vessel of a yard stacks at the same point. |
| Carrying capacity (cbm) | Darker, larger teal points are vessels with greater LNG carrying capacity in cubic metres; grey points have no capacity reported. Points are the build shipyard, not the vessel's location. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Gas Infrastructure Tracker (LNG carriers) and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **June 2026** (source file `GEM LNG Carrier Tracker - June 2026 release.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Gas Infrastructure Tracker (LNG carriers), June 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
