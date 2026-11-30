# regions

Extraction regions passed to `pmtiles extract --region`. Rebuild with `mise run region`; the outputs are committed.

- `build_region.sql`: DuckDB spatial script that derives the regions from Census cartographic state boundaries
- `us-buffered.geojson`: states, DC and territories, buffered about 50 km, with interior holes filled. This is a coverage area, not a boundary.
- `dc.geojson`: the DC boundary (simplified, unbuffered), for local test runs
- `*.checks.json`: tiles that a build of that region must or must not contain, and its minimum size. Used by `basemaps verify`; edited by hand.
