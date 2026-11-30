# regions

Extraction regions passed to `pmtiles extract --region`. Not built yet (phase 1, step 2).

- `build_region.sql`: DuckDB spatial script that derives `us.geojson` from Census boundaries
- `us.geojson`: states and territories, buffered about 50 km
- `dc.geojson`: tiny region for local test runs
