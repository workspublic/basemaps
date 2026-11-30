# Vendored from Protomaps

The stock Cloudflare Worker from [protomaps/PMTiles](https://github.com/protomaps/PMTiles), copied **unmodified** (BSD-3-Clause, see [LICENSE](LICENSE)). Don't edit these files; our behavior lives in `../../src/`.

- Commit: `aec8fa1341222fdddb3318e9ffa8e18e19b312f7` (2026-09-16)
- Files: `serverless/cloudflare/src/index.ts`, `serverless/shared/index.ts`, `LICENSE`

The upstream folder layout is kept so their relative import works.

## Updating

From `worker/`, with the new commit hash:

```sh
COMMIT=<hash>
for file in serverless/cloudflare/src/index.ts serverless/shared/index.ts LICENSE; do
  curl -sSfL "https://raw.githubusercontent.com/protomaps/PMTiles/$COMMIT/$file" -o "vendor/protomaps/$file"
done
```

Then read the diff, check the `pmtiles` version in upstream's `serverless/cloudflare/package.json`, update the commit above, and run `pnpm test`.
