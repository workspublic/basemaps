# styles

MapLibre styles for the basemap, one folder per style. Each style is a plain style JSON file, edited directly.

- `dataviz-dark/`: dark style for data visualization, started from Protomaps `black`
- `scripts/`: shared tooling

## Starting a new style from a Protomaps flavor

```sh
pnpm install
pnpm materialize --flavor black --name <style> --host basemaps.workspublic.co --out <style>/upstream.json
cp <style>/upstream.json <style>/style.json
```

Commit both files unchanged first, so the first real edit has a clean diff. `upstream.json` stays as it is; it's the base for comparing and for merging in a later Protomaps release.

`--host` defaults to `$BASEMAPS_HOST`. The style uses full URLs rather than a placeholder so that Maputnik and QGIS can load the file as it is.

## Checking a style

```sh
pnpm check   # validates every style and checks its formatting
pnpm fmt     # rewrites files into the canonical formatting
```

Formatting is the style spec's own `format()`: keys in a fixed order, short arrays on one line. Maputnik and editors save JSON their own way, so run `pnpm fmt` before committing to keep diffs to real changes.
