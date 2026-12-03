# basemaps

A self-hosted vector basemap for MapLibre GL JS and QGIS, built from the [Protomaps](https://protomaps.com) planet.

**Status:** phase 1 (tiles) is done and live; the first unattended monthly build runs on January 1, 2027. Phase 2 (styles) is under way: the first style, `dataviz-dark`, is live ([how to use it](#using-the-style)). For routine upkeep, see [maintenance](docs/maintenance.md); when something goes wrong, the [runbook](docs/runbook.md). See [docs/plan.md](docs/plan.md) for the full design and build order.

## How it works

1. Once a month, a Cloudflare cron trigger starts a GitHub Actions job that extracts the latest Protomaps daily build: the whole planet for z0–7, plus U.S. states and territories (buffered about 50 km) for z8–15.
2. The merged PMTiles archive is uploaded to a private Cloudflare R2 bucket under a dated name, then `pointers.json` is updated to make it live.
3. A Cloudflare Worker (the stock Protomaps Worker behind a small router) serves it.

Above z7 there is no data outside the buffered U.S. region.

## Public URLs

All under `https://basemaps.workspublic.co`:

| Path | What it is | Cached for |
| --- | --- | --- |
| `/tiles/protomaps-us/v4/latest.json` | Redirects to the current build's TileJSON | 5 minutes |
| `/tiles/protomaps-us/v4/latest/{z}/{x}/{y}.mvt` | The current build's tiles at a fixed address | 1 day |
| `/tiles/protomaps-us/v4/YYYYMMDD.json` | TileJSON for one build | 1 year |
| `/tiles/protomaps-us/v4/YYYYMMDD/{z}/{x}/{y}.mvt` | One build's tiles | 1 year |
| `/styles/dataviz-dark/v1/style.json` | The `dataviz-dark` MapLibre style | 5 minutes |
| `/styles/dataviz-dark/v1/sprite[@2x].{json,png}` | Its icons | 5 minutes |
| `/fonts/{fontstack}/{range}.pbf` | Glyphs (IBM Plex Sans) | 30 days |

`v4` is the Protomaps tile schema version. Only the current and previous builds are kept, so dated URLs stop working after about two months.

- **MapLibre:** use a style URL ([see below](#using-the-style)), or add `latest.json` as a vector source in your own style.
- **QGIS:** add a generic vector tile connection with the `latest/{z}/{x}/{y}.mvt` URL, min zoom 0 and **max zoom 15**. QGIS doesn't read TileJSON. Max zoom must be exactly 15, even if you want to zoom in further: QGIS then keeps drawing the zoom 15 tiles (tested to 1:530, about zoom 20). Set higher, it asks for tiles that don't exist and the map goes blank past about 1:4,300.

Tiles stop at zoom 15 because the Protomaps data does. Zoom 15 tiles hold every feature, with positions precise to about 0.3 m, so clients can zoom in to about 20 without losing detail.

The DC test build is at the same paths with `protomaps-dc` in place of `protomaps-us`.

## Using the style

`dataviz-dark` is a dark style for putting data on: dark water, muted land and roads, quiet labels. In MapLibre GL JS:

```ts
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

const map = new maplibregl.Map({
  container: "map",
  style: "https://basemaps.workspublic.co/styles/dataviz-dark/v1/style.json",
  center: [-77.03, 38.9],
  zoom: 11,
});
```

- **Attribution:** the style carries the Protomaps and OpenStreetMap credit, and MapLibre's default attribution control shows it. Keep that control on.
- **Your data under the labels:** every label layer's id starts with `places_`, and `places_subplace` is the first. Add your layers before it, with `map.addLayer(layer, "places_subplace")`, so place names stay readable on top.
- **Updates:** `v1` changes in place when the style is republished, and clients pick it up within 5 minutes. A change that would break maps built on it (such as renaming layers) goes to `v2` instead.
- **Coverage:** the U.S. in detail; elsewhere the map stops at z7.

To change the style, see [styles/README.md](styles/README.md).

## Layout

| Path | Contents |
| --- | --- |
| `pipeline/` | Python CLI that builds and publishes the tiles |
| `regions/` | Extraction region polygons |
| `worker/` | Cloudflare Worker ([how it works and how to deploy](worker/README.md)) |
| `trigger/` | Cron Worker that starts the monthly build ([setup](trigger/README.md)) |
| `styles/` | MapLibre styles and the tools to edit and publish them ([how](styles/README.md)) |
| `tools/style-lab/` | Visual style iteration tool (phase 2) |

## Local setup

```sh
mise trust && mise install
cp .env.example .env   # then set DATA_DIR
uv run --project pipeline basemaps --help
uv run --directory pipeline pytest   # tests
```

## Local test build

A DC-only build downloads about 200 MB (nearly all of it the low-zoom planet) and lands in `DATA_DIR`:

```sh
uv run --project pipeline basemaps latest-build
uv run --project pipeline basemaps extract --region regions/dc.geojson
uv run --project pipeline basemaps merge --region regions/dc.geojson
uv run --project pipeline basemaps verify --region regions/dc.geojson
```

Leave off `--region` to build the full U.S. region (about 18 GB).

## Publishing

These need the `R2_*` values in `.env`. Run them after a build has passed `verify`:

```sh
uv run --project pipeline basemaps upload            # copy to R2; not live yet
uv run --project pipeline basemaps promote           # make it latest; the old latest becomes previous
uv run --project pipeline basemaps prune --dry-run   # list old builds
uv run --project pipeline basemaps prune             # delete them
uv run --project pipeline basemaps rollback          # swap latest and previous
uv run --project pipeline basemaps smoke             # check the live site (needs BASEMAPS_HOST)
uv run --project pipeline basemaps history           # past publishing runs, from the build log
```

Every publishing run on GitHub, including failed ones, adds a record to `logs/runs/` in the bucket: when it ran, its result and link, the Protomaps build, the archive size, and latest/previous afterwards. To query it with DuckDB:

```sh
uv run --project pipeline basemaps history --json > "$DATA_DIR/history.jsonl"
duckdb -c "FROM read_json('$DATA_DIR/history.jsonl')"
```

Each takes `--region` and publishes to that region's tileset: the default `us` region to `protomaps-us`, and `--region regions/dc.geojson` to `protomaps-dc`, which makes a DC build a safe, small trial.

## Build on GitHub

Run the **Build tiles** workflow from the Actions tab, or:

```sh
gh workflow run build-tiles.yml -f region=dc                   # quick test, publishes nothing
gh workflow run build-tiles.yml -f region=dc -f dry_run=false  # publish to protomaps-dc
gh workflow run build-tiles.yml -f region=us -f dry_run=false  # publish the real basemap
```

Manual runs are dry runs unless `dry_run=false`: they build and verify, and need no secrets. A publishing run then uploads, promotes, smoke-tests the live site, and prunes old builds; a `us` run also reports to the missed-build alert. Smoke tests run before pruning, so a failure leaves every build in place for `rollback`.

The run's summary page shows what was published, file sizes and disk usage. A full US build takes 6 to 11 minutes and produces an 18 GB file; publishing it adds about 6 minutes.

## One-time deployment setup

Cloudflare:

- [x] Create the R2 bucket (Standard storage class, automatic location, no public access)
- [x] Create an R2 account API token: Object Read & Write, applied to that bucket only
- [x] Deploy the Worker on the custom domain ([steps](worker/README.md#deploy))
- [x] Deploy the trigger Worker and give it its GitHub token ([steps](trigger/README.md))
- [x] Set a budget alert under **Manage Account → Billing → Billable Usage** (about $5; expected spend is about $0.40 a month). It covers the whole account, emails only, and arrives a day late

GitHub:

- [x] Add secrets `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, and variables `R2_BUCKET`, `BASEMAPS_HOST`. From the repo root, with `.env` loaded (zsh):
  ```sh
  for name in R2_ACCOUNT_ID R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY; do printf %s "${(P)name}" | gh secret set "$name"; done
  gh variable set R2_BUCKET --body basemaps
  gh variable set BASEMAPS_HOST --body basemaps.workspublic.co
  ```
- [x] Run the build workflow manually once (first US publish: 2026-12-02)
- [x] Create a fine-grained token for the trigger ([settings](trigger/README.md#token)) and set a reminder before it expires (current token: December 3, 2027)

Alerting:

- [x] Create a free [Healthchecks.io](https://healthchecks.io) account and add a check:
  - Name: `basemaps monthly publish`
  - Schedule: **Cron** `0 12 1 * *`, time zone UTC, grace time **2 days**
  - Description: a link to [docs/runbook.md](docs/runbook.md), so the alert email points to it
- [x] Add its ping URL as a GitHub secret: `gh secret set HEALTHCHECKS_PING_URL` (paste it)
- [x] Test it: `curl <ping URL>/fail` should email you an alert, then `curl <ping URL>` marks it healthy again. That second ping also matters: a new check never alerts until it has been pinged

## To-do

- [x] Draft a maintenance plan: [docs/maintenance.md](docs/maintenance.md)
- [x] Keep a log of past builds in R2
- [x] Add a license

## Wishlist

Ideas we like but haven't committed to.

- **Our own U.S. places layer.** Protomaps decides which towns go into each zoom's tiles, and its ranking leaves rural areas bare: around Bloomington, Illinois, the z9 tiles hold only county seats and larger towns, and Le Roy (pop. 3,400) arrives at z11, a zoom after villages of a few hundred people (that part is a bug: [protomaps/basemaps#648](https://github.com/protomaps/basemaps/issues/648)). No style can show places that aren't in the tile. Instead, build a small PMTiles of every U.S. town (for example from Census place points joined to population), with only a population floor per zoom, and let label collision thin them, largest first. Rural towns would then appear early and dense suburbs would thin themselves. Our tiles are U.S.-only from z8, so styles would use Protomaps place labels below z8 and this layer from z8 up. Cost: a new pipeline step and a second source in each style.
- **A basemap gallery.** A small public website that shows each published style on a live map, with places to jump to (a dense city, a rural area, the whole country), and a copyable snippet for using it: the style URL, MapLibre GL JS code, and the QGIS connection settings. It would make the styles easy to find and adopt without reading this README, and could grow into the side-by-side compare page planned for style editing.

## Attribution

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors. Basemap schema and builds by [Protomaps](https://protomaps.com).

## License

The code in this repo is [MIT](LICENSE) licensed. That doesn't cover the map data in the tiles it builds, which comes from OpenStreetMap under the [ODbL](https://www.openstreetmap.org/copyright).
