# worker

Cloudflare Worker that serves tiles, styles and fonts from the private R2 bucket. It is the stock Protomaps Worker behind a small router.

- `vendor/protomaps/`: the stock sources, copied unmodified from a pinned commit ([UPSTREAM.md](vendor/protomaps/UPSTREAM.md))
- `src/router.ts`: routing, the `latest.json` redirect, styles and fonts, CORS
- `src/pointers.ts`: reads `pointers.json`, which the pipeline writes

## How it behaves

| Request | Response |
| --- | --- |
| `/tiles/<set>/v4/latest.json` | 302 to the latest build's TileJSON, cached 5 minutes |
| `/tiles/<set>/v4/latest/{z}/{x}/{y}.mvt` | The latest build's tile, served directly (no redirect), cached 1 day. For QGIS and other clients that need a fixed `{z}/{x}/{y}` template |
| `/tiles/<set>/v4/YYYYMMDD.json` and `.../YYYYMMDD/{z}/{x}/{y}.mvt` | Stock Worker, cached 1 year. Only for the latest and previous builds |
| `/styles/...`, `/fonts/...` | The file with that key in the bucket. `{{BASE_URL}}` in style JSON becomes the request's origin |
| Anything else, including unlisted builds | 404, cached 1 minute |

A tile's path is its R2 key without `.pmtiles`, so there is no path setting to configure.

`pointers.json` is cached in memory for up to a minute. With the 5-minute redirect cache, a promote or rollback reaches MapLibre clients within about 6 minutes. `latest/` tiles can take up to a day, so a QGIS map may briefly mix tiles from two builds.

## Settings

All settings are in [wrangler.toml](wrangler.toml). Deploying replaces anything set in the dashboard.

| Name | Value |
| --- | --- |
| `routes` | The custom domain. Cloudflare creates its DNS record and certificate on deploy |
| `BUCKET` | R2 bucket binding |
| `CACHE_CONTROL` | Cache header for dated tiles and TileJSON (used by the stock Worker) |
| `ALLOWED_ORIGINS` | Websites allowed to use the map in a browser. `*` allows any. To restrict, list origins comma-separated, **no spaces and no trailing slashes**, e.g. `https://example.com,http://localhost:5173`, and redeploy |

`ALLOWED_ORIGINS` only affects browsers. Anything that sends no `Origin` header (QGIS, curl, scripts) is served regardless.

The account is on the Workers Free plan: 100,000 requests a day, after which requests fail until midnight UTC. Every tile request counts, cached or not. Daily requests are under **Workers & Pages → basemaps → Metrics**; move to Workers Paid if they approach the limit.

## Develop

```sh
pnpm install
pnpm test          # runs inside the Workers runtime with a simulated bucket
pnpm run check     # type check, tests, and a dry-run bundle
```

The test archive in `test/fixtures/` is made up; `make_fixture.py` rebuilds it.

## Deploy

From `worker/`:

```sh
pnpm install
pnpm exec wrangler login   # first time only
pnpm run deploy            # not `pnpm deploy`, which is a different pnpm command
```

The domain's DNS must be managed by Cloudflare. Check the deploy with the DC test build, if it is published:

```sh
curl -i https://basemaps.workspublic.co/tiles/protomaps-dc/v4/latest.json   # 302
curl -s -o /dev/null -w '%{http_code}\n' https://basemaps.workspublic.co/tiles/protomaps-dc/v4/latest/12/1171/1566.mvt   # 200
```
