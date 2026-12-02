# Works Public basemaps: plan

## Context

Works Public needs its own vector basemap for custom mapping projects: MapLibre GL clients, mostly a dark data-viz style, plus z/x/y access from QGIS.

- **Tiles** come from the Protomaps daily planet build. We keep the whole planet at z0–7 and the US (states plus territories, buffered by about 50 km) at z8–15.
- **Storage** is Cloudflare R2. A small Worker on a custom domain serves the tiles.
- **Rebuilds** run monthly in GitHub Actions (public repo), started by a Cloudflare cron trigger.

The work happens in phases:
- **Scaffold**: repo skeleton.
- **Phase 1**: tile pipeline plus serving. This plan covers it in detail.
- **Phase 2**: styles and style tooling. Only outlined here; it gets its own plan.

## Decisions made so far

- **Domain:** `basemaps.workspublic.co`, declared in `wrangler.toml` with the rest of the Worker's settings, so the repo fully describes the deployment. (Originally kept out of the repo; changed 2026-12-02 because that left settings that only existed in the dashboard.)
  - Code doesn't hard-code it: the Worker builds URLs from the incoming request's hostname.
  - Styles are stored with a `{{BASE_URL}}` placeholder that the Worker fills in, so the same file works locally.
  - CI smoke tests read the host from a GitHub repo variable.
- **Serving:** Protomaps' stock Cloudflare Worker, wrapped and not forked.
  - The stock Worker files are copied unchanged, from a pinned upstream commit.
  - A small router of our own handles `latest.json`, styles and fonts.
  - Considered and rejected: overwriting the file plus clearing the cache, editing URLs in every style, and Cloudflare redirect rules. Reason: the wrapper keeps all the logic in the repo, in one Worker, with an R2-only CI token.
- **Access:** any website (`ALLOWED_ORIGINS = "*"`). An allowlist never stopped QGIS, curl or scripts, so it wasn't real protection. Not publicized for now; narrowing it again is a one-line change.
- **Workers plan:** Free (100,000 requests a day; current use elsewhere is about 300,000 a month). Watch daily requests and move to Paid ($5 a month) if they approach the limit.
- **Retention:** the current build plus the previous one, which open sessions need and which is the rollback. Nothing older. Nothing is deleted because of age: if builds stop, the last one keeps serving.
- **Schedule:** a small Cloudflare cron Worker starts the build through GitHub's `workflow_dispatch` API. The workflow has no `schedule` trigger.
  - Why: GitHub disables scheduled workflows in public repos after 60 days without repository activity.
  - Cost: a GitHub token to renew about once a year. If it lapses, the map keeps serving and its data gets older; builds can still be started by hand.
  - Considered and rejected: committing a build log to keep the repo active (logs don't belong in the code base), re-enabling the workflow through the API (no documentation that it resets the clock), and a private repo (smaller runners).
  - A GitHub App would avoid expiry but needs authentication code to maintain. Revisit if renewal gets annoying.
- **Local data dir:** `~/Data/@workspublic/basemaps`.

## Public URLs

```
TILES
/tiles/protomaps-us/v4/latest.json                  302 → dated TileJSON          Cache-Control: max-age=300
/tiles/protomaps-us/v4/latest/{z}/{x}/{y}.mvt       latest build's tiles          max-age=86400 (for QGIS)
/tiles/protomaps-us/v4/20261201.json                TileJSON (stock Worker)       immutable, 1 yr
/tiles/protomaps-us/v4/20261201/{z}/{x}/{y}.mvt     tiles (stock Worker)          immutable, 1 yr

STYLES (phase 2)
/styles/dark/v1/style.json                          current v1 release            short (≈5 min)
/styles/dark/v1/sprite[@2x].{json,png}
/styles/dark/v1/labels.json                         labels-only variant (later)
/styles/dark/1.2.0/style.json                       exact release (optional)      immutable

FONTS (phase 2)
/fonts/{fontstack}/{range}.pbf                                                    long
```

What each part of the tile path means:
- `protomaps-us` is the tileset name: where the data comes from, and where it has detail. (Renamed from `protomaps` on 2026-12-02, so it isn't mistaken for the full planet.)
- `v4` is Protomaps' tile schema major version.
- `20261201` is the build date.

Styles point at `latest.json`. Styles are versioned with semantic versions, independently of tile builds. If Protomaps ever ships schema v5, it gets a deliberate new `tiles/protomaps/v5/` path and new style major versions.

## R2 layout

The bucket is private and only the Worker reads it.

```
tiles/protomaps-us/v4/20261201.pmtiles
tiles/protomaps-us/v4/20261101.pmtiles        ← previous build (rollback)
pointers.json                              {"protomaps-us/v4": {"latest": "20261201", "previous": "20261101"}}
styles/…  fonts/…                          (phase 2)
```

## Worker design (`worker/`)

```
worker/
  vendor/protomaps/          stock serverless/cloudflare/src/index.ts + serverless/shared/index.ts, UNMODIFIED
  vendor/protomaps/UPSTREAM.md   pinned upstream commit + re-copy command
  src/router.ts              our code: a few dozen lines
  wrangler.toml              custom domain route; BUCKET binding; CACHE_CONTROL="public, max-age=31536000, immutable"; ALLOWED_ORIGINS="*"
  package.json               pmtiles (pinned), wrangler, vitest + @cloudflare/vitest-plugin
```

What the router does:
1. **`latest.json`:** `/tiles/<set>/<ver>/latest.json` → read `pointers.json` (cached briefly in memory) → 302 to `/tiles/<set>/<ver>/<latest>.json` with `max-age=300`.
2. **Other `/tiles/**` requests** go to the stock Worker's default export (`.fetch(request, env, ctx)`), but only for builds listed in `pointers.json` (latest or previous). Anything else gets a 404 with a short cache.
   - The stock Worker caches every response for its global `CACHE_CONTROL`, including 404s. Without this check, a mistyped or not-yet-uploaded build name would be stuck as a 404 for a year.
3. **`/styles/**` and `/fonts/**`** are served from R2. Cache headers depend on the path, and `{{BASE_URL}}` in `*.json` styles is replaced with the request's origin.
4. **Website allowlist (CORS):** applied consistently on every route.
5. **`latest/{z}/{x}/{y}.mvt`:** serves the latest build's tile directly (no redirect, sharing the dated URL's edge cache) with a 1-day cache. QGIS can't read TileJSON, and dated URLs are pruned after two builds.

## Repo layout (scaffold)

```
README.md               architecture, URL scheme, phases, one-time Cloudflare/GitHub setup checklist
mise.toml               pins pmtiles (go-pmtiles), rclone, duckdb, node, pnpm, python, uv
.gitignore              ignores data, .env, node_modules, .wrangler
.env.example            DATA_DIR, R2_* variable names (no values)
regions/
  build_region.sql      DuckDB spatial: Census boundaries → buffer → union → simplify → split at 180°
  us.geojson            output, committed (small, reviewed build input, like a config file)
  dc.geojson            tiny region for local test runs
pipeline/               uv project; typer CLI `basemaps` (httpx; wraps the pmtiles and rclone commands)
  src/basemaps/cli.py   latest-build, extract, merge, verify, upload, promote, prune, smoke, build (all steps)
worker/                 as above
trigger/                cron Worker that starts the monthly build
styles/                 phase 2 placeholder (README only)
tools/style-lab/        phase 2 placeholder (README only)
.github/workflows/build-tiles.yml
```

Data dir stages under `$DATA_DIR`: `00_raw/` (Census boundaries), `00_meta/` (build info, BLAKE3 hashes), `10_extract/`, `20_merged/`, `30_verified/`. In CI, `DATA_DIR` is a folder on the runner.

## Phase 1 steps (each is roughly one commit)

1. **Scaffold.** `git init`, the layout above, `mise.toml`, README (URL scheme plus setup checklist), `.gitignore`.
2. **Region polygon.**
   - Write `build_region.sql`. It reads the Census cartographic boundary states file, which includes PR, VI, GU, MP and AS.
   - Buffer by 50 km, giving each polygon part its own azimuthal equidistant projection (no UTM zones to pick).
   - Union, fill interior holes, simplify, and split at ±180° for the Aleutians.
   - Write `us.geojson`, plus the tiny `dc.geojson` for local test runs.
   - Done. A dry run against build 20261130 (schema 4.15.2) estimated 191 MB for the planet z0–7 and 18 GB for the region z8–15. `--minzoom=8` on the remote file ran without trouble.
3. **Find the latest build.**
   - `latest-build` finds the newest daily v4 build from the maps.protomaps.com/builds listing. We'll confirm its machine-readable endpoint while implementing this step.
   - Endpoint found: `https://build-metadata.protomaps.dev/builds.json` lists key, size, b3sum, upload time and version; files are at `https://build.protomaps.com/<key>`.
   - It records the URL, size, version and BLAKE3 hash in `00_meta/build.json`, and fails clearly if the listing format changes. The hash is for provenance only: extracts use range requests, so the whole file is never available to verify. A HEAD request checks that the size matches the listing.
   - Fails if the newest build is more than 7 days old or is not schema v4, rather than falling back to an older one. `--date YYYYMMDD` picks a specific build.
4. **Extract and merge.**
   - `pmtiles extract <remote> --maxzoom=7` for the planet, `pmtiles extract <remote> --region=us.geojson --minzoom=8` for the US, then `pmtiles merge`.
   - Set `--download-threads` and `--overfetch`.
   - If `--minzoom=8` is slow on the remote file (the docs say it "may require many more requests"), extract US z0–15 instead and then re-extract z8–15 from that local file.
   - Done. Files are named by build date and region (e.g. `20_merged/YYYYMMDD-us.pmtiles`) so a test build can't be mistaken for the real one. `upload` should only accept the `us` build.
5. **Verify.**
   - `pmtiles verify`, then check the header: zoom range, global bounds, tile type and compression.
   - Check that the metadata `version` major is 4 and matches the chosen build, and that OpenStreetMap is credited.
   - Spot-check tiles and a minimum file size, listed per region in `regions/<name>.checks.json`.
   - A passing file is hard-linked into `30_verified/`. `upload` reads only from there.
6. **Measurement run (gates the remaining steps).**
   - Done (build 20261130, `ubuntu-24.04`, nothing uploaded). The full US job took 6.4 minutes: extract 4.2, merge 2.0, verify a few seconds.
   - Merged file: 18.1 GB. Peak disk use: about 34 GB, with 85 GB free at the start, so no cleanup was needed and the two-archive fallback is dropped. The workflow only cleans up if less than 60 GB is free.
   - pmtiles progress bars made a 14,000-line log; quiet them in CI when the workflow is finished in step 9.
7. **Upload, promote, prune.**
   - `upload` uses rclone to the R2 S3 endpoint.
   - `promote` rewrites `pointers.json`: latest becomes the new build and previous becomes the old latest. It runs only after the uploaded file's size and hash are confirmed.
   - `prune` deletes any `tiles/**.pmtiles` that `pointers.json` doesn't list.
   - Done, with these differences:
     - `prune` works on one tileset at a time, and keeps anything newer than latest (uploaded, not yet promoted). It refuses to run if latest is missing from the bucket.
     - Each region publishes to its own tileset, `protomaps-<region>`, so uploads can be tried with a DC build.
     - Added `rollback`, which swaps latest and previous. `promote` refuses to move latest to an older date.
     - `upload` never overwrites a live build with different content, because its URLs are cached as immutable.
     - The hash check compares MD5: the one rclone stores with the object against the local file's. Each uploaded part is also checked in transit.
   - Tried against R2 with the DC build: `upload`, `promote` and `prune --dry-run` worked. That file is small enough to upload in one piece, so a multipart upload to R2 gets its first real test with the full US build.
8. **Worker.**
   - Copy the stock files into `vendor/`, then write `router.ts` and unit tests (vitest, with a tiny test PMTiles file in a simulated R2 bucket).
   - Deploy with `wrangler`.
   - One-time manual setup: attach the custom domain and set `ALLOWED_ORIGINS` in the dashboard.
   - Written and tested locally, not yet deployed. Differences from the design above:
     - No `PMTILES_PATH`: the public path, minus `.pmtiles`, already is the R2 key.
     - An unlisted build triggers an early re-read of `pointers.json`, so a just-promoted build isn't refused by an instance holding an older copy.
     - Styles and fonts are cached by browsers only, not at the edge.
     - `workers.dev` and preview URLs are off, so only the custom domain serves the bucket.
   - Deployed 2026-12-02. QGIS can't use `latest.json` (it needs a `{z}/{x}/{y}` URL and doesn't read TileJSON), so the `latest/` tile route was added. The domain and `ALLOWED_ORIGINS` moved into `wrangler.toml`.
9. **GitHub Actions** (`build-tiles.yml`).
   - Trigger: `workflow_dispatch` only (inputs: `region`, `build_date`, `dry_run`). No `schedule`, and it never runs on `pull_request`.
   - Settings: `concurrency`, 360-minute timeout, a free-disk-space step, `jdx/mise-action`, `df -h` logged after each stage, and third-party actions pinned to exact commits.
   - Secrets: an R2 token limited to this bucket (`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`). Repo variables: `R2_BUCKET`, `BASEMAPS_HOST`.
   - Writes a summary to `$GITHUB_STEP_SUMMARY`.
   - Ends with `basemaps smoke` against the live host.
   - Done, except the first real runs. Details:
     - Steps after verify: upload, promote, smoke, prune. Smoke runs before prune, so a failure leaves every build in place.
     - `dry_run` defaults to true, so a manual run publishes nothing unless asked. A publishing run checks its secrets first, so a missing one fails in seconds.
     - R2 credentials are passed only to the steps that use them.
     - `smoke` waits up to 150 s for `latest.json` to point at the new build (the Worker caches pointers for a minute), then checks the TileJSON, every tile in the region's checks file, a `latest/` tile, an edge cache hit, CORS and an unlisted build's 404. It passed against the live DC build.
     - Progress bars: `pmtiles --quiet` also hides error messages, so without a terminal the pipeline shows one progress line a minute instead.
     - First publishing run (DC, 2026-12-02): about 1 minute; promoted 20261202 with 20261130 as previous, smoke passed. The log was 505 lines, down from 14,000. It showed `run` steps lacked `pipefail`, now set with an explicit `shell: bash`.
     - First production publish (US, 2026-12-02, build 20261202): passed in 19 minutes. Extract 10.6 min (4.2 on the earlier run, so upstream speed varies), merge 2.5, upload 4.0 (18.1 GB in parts at about 200 MiB/s), promote 1.2 (mostly hashing the local file), smoke a few seconds. Peak disk use about 35 GB.
10. **Monthly trigger and alert.**
    - `trigger/`: a separate Worker from the one serving tiles, so the public-facing Worker never holds a GitHub token. It has only a `scheduled` handler and no public route.
    - Cron `0 12 1 * *` (noon UTC on the 1st, about 3 hours after Protomaps uploads that day's build, so builds are dated the 1st). It dispatches `build-tiles.yml` on `main`, passing `region=us` (the workflow's default is `dc`) and `dry_run=false`. A failed request throws, so it shows in the Worker's logs.
    - Token: a fine-grained personal access token limited to this repo with Actions read and write, stored as a Worker secret. 366-day expiry.
    - Alert: fires when no US build has been published by the 3rd of the month, whatever the cause (lapsed token, failed build, upstream change, broken trigger), or at once when a publishing run fails. It must not depend on the GitHub token or the trigger Worker.
    - Delivery: a Healthchecks.io check on a cron schedule (`0 12 1 * *`, 2-day grace). The workflow pings it after a successful US publish, and pings `/fail` when one fails; it emails when the ping is late or failed. The ping URL is a GitHub secret. Confirm what the email can say by sending a test alert.
    - `docs/runbook.md`: what to do when the alert fires, including how to find the cause, renew the token and start a build by hand. The alert points to it.
    - Test: force one alert, and start one build from the cron handler.
    - Deployed 2026-12-02. A local run of the cron handler with the real token started a DC dry run on GitHub, which passed with the publishing and alert steps skipped. A forced `/fail` ping produced the alert email. The token expires December 3, 2027.
    - Details: The trigger retries GitHub outages and network errors 3 times, 30 s apart, but fails at once on a client error such as an expired token. A US publish now requires `HEALTHCHECKS_PING_URL` and fails fast without it.
11. **README checklist for one-time setup:**
    - Cloudflare: R2 bucket, bucket-limited API token, Worker deploy, trigger Worker and its token secret.
    - GitHub: the trigger's token, secrets and variables, then the first manual run.
    - Alert: create the check and add its ping URL as a secret.

## After phase 1

- **Build log:** each publishing run writes one single-line JSON file to `logs/runs/` in the bucket (one file per run, so no read-modify-write). `basemaps history` reads it. Dry runs aren't logged: they have no R2 credentials.

## Phase 2 (outline only; planned later)

- `styles/`: a TypeScript generator built on `@protomaps/basemaps`, starting from `namedFlavor("black")` with flavor color overrides and patches to specific layers by id.
  - Output: `dist/dark/v1/{style.json, sprite*}` with the `{{BASE_URL}}` placeholder, published to R2 `styles/`.
  - A stable layer id marks where data layers go (between basemap and labels), and there's a labels-only variant.
  - Confirm the package version is compatible with the v4 tile schema.
- Fonts: self-host the basemaps-assets fonts under R2 `fonts/`.
  - Labels use `name:en`, falling back to `name`, instead of the stock two-script label formula. This is a style-only override, so the encoded Devanagari font (`pgf:devanagari` in the tile metadata) is never requested and need not be hosted. Check how places with a non-Latin `name` and no `name:en` render.
- `tools/style-lab/`: Vue + TS + Tailwind + pnpm + MapLibre.
  - Swipe or side-by-side comparison; load styles by URL or JSON config.
  - Live reload from the generator, and sample data overlays to judge contrast.

## Verification (Phase 1 end-to-end)

- **Local:**
  - `mise install` → `uv run basemaps build --region regions/dc.geojson`, then check the output with `pmtiles show` and `pmtiles serve`.
  - `pnpm test` in `worker/` (router: redirect, missing or malformed pointer, unknown build → short-cached 404, cache headers, CORS allow/deny/no-Origin, `latest/` tiles).
  - `wrangler dev` against a simulated R2 bucket.
- **CI dry run:** manual trigger with `dry_run=true`, then review sizes and peak disk in the step summary.
- **CI full run:** `basemaps smoke` checks the following.
  - `latest.json` → 302 to the dated TileJSON, which is valid TileJSON with dated tile URLs.
  - A DC z12 tile returns 200, and a repeat request shows `Cf-Cache-Status: HIT`.
  - A Mexico City z10 tile comes back empty.
  - A `latest/` tile returns 200 with a 1-day cache.
  - A request with an `Origin` gets `Access-Control-Allow-Origin: *`.
- **Rollback drill:** swap latest and previous in `pointers.json`, and confirm `latest.json` follows within about 5 minutes.
- **QGIS check:** add a generic connection with the `latest/{z}/{x}/{y}.mvt` URL and confirm the map loads.
