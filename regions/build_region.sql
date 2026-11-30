-- Build the extraction regions from Census cartographic state boundaries.
-- Run with `mise run region` from the repo root.
--
-- Outputs:
--   regions/us.geojson  states, DC and territories, buffered by buffer_m (50 km).
--                       A coverage area, not the U.S. boundary.
--   regions/dc.geojson  DC only, unbuffered, for local test runs

INSTALL spatial;
LOAD spatial;

SET VARIABLE data_dir = CASE
    WHEN coalesce(getenv('DATA_DIR'), '') = '' THEN error('DATA_DIR is not set')
    ELSE getenv('DATA_DIR')
END;
SET VARIABLE states = '/vsizip/' || getvariable('data_dir')
    || '/00_raw/census_2025/cb_2025_us_state_500k.zip/cb_2025_us_state_500k.shp';

SET VARIABLE buffer_m = 50000;
SET VARIABLE pre_simplify_m = 500;      -- before buffering
SET VARIABLE post_simplify_deg = 0.02;  -- after dissolving, about 2 km

-- One row per island or landmass, each with its own azimuthal equidistant
-- projection, so distances are in meters and no UTM zones need choosing.
CREATE TEMP TABLE parts AS
WITH exploded AS (
    SELECT STUSPS AS state, unnest(ST_Dump(geom)).geom AS g
    FROM ST_Read(getvariable('states'))
)
SELECT
    state,
    g,
    ST_X(ST_Centroid(g)) AS lon0,
    '+proj=aeqd +datum=WGS84 +units=m'
        || ' +lat_0=' || ST_Y(ST_Centroid(g))
        || ' +lon_0=' || ST_X(ST_Centroid(g)) AS local_crs
FROM exploded;

-- Buffer, then return to lon/lat. lon_wrap keeps each shape continuous around
-- its own center, even where the buffer crosses 180 degrees (Aleutians).
CREATE TEMP TABLE buffered AS
SELECT ST_Transform(
    ST_Buffer(
        ST_SimplifyPreserveTopology(
            ST_Transform(g, 'EPSG:4269', local_crs, always_xy := true),
            getvariable('pre_simplify_m')),
        getvariable('buffer_m')),
    local_crs,
    '+proj=longlat +datum=WGS84 +lon_wrap=' || lon0,
    always_xy := true
)::GEOMETRY AS g
FROM parts;

-- Split anything that runs past +/-180 and move the overflow to the other side.
CREATE TEMP TABLE split AS
SELECT ST_Intersection(g, ST_MakeEnvelope(-180, -90, 180, 90)) AS g FROM buffered
UNION ALL
SELECT ST_Affine(ST_Intersection(g, ST_MakeEnvelope(180, -90, 540, 90)), 1, 0, 0, 1, -360, 0)
FROM buffered WHERE ST_XMax(g) > 180
UNION ALL
SELECT ST_Affine(ST_Intersection(g, ST_MakeEnvelope(-540, -90, -180, 90)), 1, 0, 0, 1, 360, 0)
FROM buffered WHERE ST_XMin(g) < -180;

-- Dissolve, then fill interior holes. Open water more than the buffer distance
-- from shore (mid Lake Michigan, for example) would otherwise render blank.
CREATE TEMP TABLE filled AS
SELECT ST_Union_Agg(ST_MakePolygon(ST_ExteriorRing(part.geom))) AS g
FROM (
    SELECT unnest(ST_Dump(ST_Union_Agg(g))) AS part
    FROM split
    WHERE NOT ST_IsEmpty(g)
);

CREATE TEMP TABLE us AS
SELECT ST_CollectionExtract(
    ST_MakeValid(
        ST_ReducePrecision(
            ST_SimplifyPreserveTopology(g, getvariable('post_simplify_deg')),
            0.001)),
    3) AS g
FROM filled;

CREATE TEMP TABLE dc AS
SELECT ST_ReducePrecision(ST_SimplifyPreserveTopology(g, 0.001), 0.0001) AS g
FROM parts
WHERE state = 'DC';

-- pmtiles expects a bare GeoJSON geometry
COPY (SELECT ST_AsGeoJSON(g)::VARCHAR FROM us)
TO 'regions/us.geojson' (FORMAT csv, HEADER false, QUOTE '', DELIMITER E'\t');
COPY (SELECT ST_AsGeoJSON(g)::VARCHAR FROM dc)
TO 'regions/dc.geojson' (FORMAT csv, HEADER false, QUOTE '', DELIMITER E'\t');

SELECT
    ST_GeometryType(g) AS type,
    len(ST_Dump(g)) AS polygons,
    list_sum([ST_NInteriorRings(d.geom) FOR d IN ST_Dump(g)]) AS holes,
    ST_NPoints(g) AS vertices,
    ST_IsValid(g) AS valid,
    ST_XMin(g) AS xmin, ST_XMax(g) AS xmax,
    ST_YMin(g) AS ymin, ST_YMax(g) AS ymax
FROM us;
