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

## Publishing

From the repo root, with the R2 settings in `.env`:

```sh
uv run --project pipeline basemaps publish-fonts                # once, or when the pinned fonts change
uv run --project pipeline basemaps publish-style dataviz-dark   # after each change
```

`publish-style` runs `pnpm check` first, then uploads `style.json` and everything in `sprites/` to `styles/<style>/v1/`, replacing what's there. The Worker serves it at `/styles/<style>/v1/style.json` with a 5-minute cache. `upstream.json` stays local.

Fonts are Noto Sans glyphs from a pinned commit of [protomaps/basemaps-assets](https://github.com/protomaps/basemaps-assets) (SIL Open Font License, published as `/fonts/OFL.txt`). The commit is `FONTS_COMMIT` in `pipeline/src/basemaps/assets.py`; the download is kept in `$DATA_DIR/80_fonts/`.
