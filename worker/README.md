# worker

Cloudflare Worker that serves tiles, styles and fonts from the private R2 bucket. It is the stock Protomaps Worker behind a small router.

- `vendor/protomaps/`: the stock sources, copied unmodified from a pinned commit ([UPSTREAM.md](vendor/protomaps/UPSTREAM.md))
- `src/router.ts`: routing, the `latest.json` redirect, styles and fonts, CORS
- `src/pointers.ts`: reads `pointers.json`, which the pipeline writes

## How it behaves

| Request | Response |
| --- | --- |
| `/tiles/<set>/v4/latest.json` | 302 to the latest build's TileJSON, cached 5 minutes |
| `/tiles/<set>/v4/YYYYMMDD.json` and `.../YYYYMMDD/{z}/{x}/{y}.mvt` | Stock Worker, cached 1 year. Only for the latest and previous builds |
| `/styles/...`, `/fonts/...` | The file with that key in the bucket. `{{BASE_URL}}` in style JSON becomes the request's origin |
| Anything else, including unlisted builds | 404, cached 1 minute |

A tile's path is its R2 key without `.pmtiles`, so there is no path setting to configure.

`pointers.json` is cached in memory for up to a minute. With the 5-minute redirect cache, a promote or rollback reaches everyone within about 6 minutes.

## Settings

| Name | Where it is set | Value |
| --- | --- | --- |
| `BUCKET` | `wrangler.toml` | R2 bucket binding |
| `CACHE_CONTROL` | `wrangler.toml` | Cache header for tiles and TileJSON |
| `ALLOWED_ORIGINS` | Cloudflare dashboard | Websites allowed to use the map: comma-separated origins, **no spaces and no trailing slashes**, e.g. `https://example.com,http://localhost:5173` |

The allowlist stops other websites from using the map in a browser. It does not stop direct requests: anything that sends no `Origin` header (QGIS, curl) is served.

## Develop

```sh
pnpm install
pnpm test          # runs inside the Workers runtime with a simulated bucket
pnpm run check     # type check, tests, and a dry-run bundle
```

The test archive in `test/fixtures/` is made up; `make_fixture.py` rebuilds it.

## Deploy

First time only:

1. Check that `bucket_name` in `wrangler.toml` is your bucket's name.
2. `pnpm install`, then `pnpm exec wrangler login`.
3. `pnpm run deploy` (not `pnpm deploy`, which is a different pnpm command). The Worker has no URL yet.
4. In the Cloudflare dashboard, open **Workers & Pages → basemaps → Settings → Domains & Routes** and add a **custom domain**. Cloudflare creates the DNS record and certificate. The hostname is deliberately set here and not in the repo.
5. Under **Settings → Variables and Secrets**, add `ALLOWED_ORIGINS`.
6. Check it: `curl -i https://<host>/tiles/protomaps-dc/v4/latest.json` should return a 302, if you have published the DC test build.

After that, `pnpm run deploy` is all it takes. The dashboard settings are kept (`keep_vars`).
