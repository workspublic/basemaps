import json

import pytest

from basemaps import tiles, verify
from basemaps.builds import Build

BUILD = Build(date="20261130", url="u", size=1, version="4.15.2", b3sum=None)
REGIONS = tiles.DEFAULT_REGION.parent
HEADER = {
    "tile_type": "mvt",
    "tile_compression": "gzip",
    "minzoom": 0,
    "maxzoom": 15,
    "bounds": [-180, -85.05, 180, 85.05],
}
METADATA = {"version": "4.15.2", "attribution": "© OpenStreetMap"}


def covers(geometry: dict, lon: float, lat: float) -> bool:
    polygons = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        polygons = [polygons]
    for rings in polygons:
        crossings = sum(
            (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1
            for ring in rings
            for (x1, y1), (x2, y2) in zip(ring, ring[1:])
        )
        if crossings % 2:
            return True
    return False


@pytest.mark.parametrize("name", ["us-buffered", "dc"])
def test_checks_agree_with_region(name):
    """Above the world zooms, a tile is expected exactly where the region is."""
    region = REGIONS / f"{name}.geojson"
    geometry = json.loads(region.read_text())
    checks = json.loads(verify.checks_path(region).read_text())
    for check in checks["tiles"]:
        expected = check["zoom"] <= tiles.WORLD_MAX_ZOOM or covers(
            geometry, check["lon"], check["lat"]
        )
        assert check["present"] == expected, check


def test_tile_xy():
    assert verify.tile_xy(0, 0, 1) == (1, 1)
    assert verify.tile_xy(-77.036, 38.9, 12) == (1171, 1566)


def test_good_header():
    assert verify.header_problems(HEADER, METADATA, BUILD) == []


def test_bad_header_reports_everything():
    header = HEADER | {"maxzoom": 7, "bounds": [-78, 38, -76, 39]}
    problems = verify.header_problems(header, {"version": "5.0.0"}, BUILD)
    text = " ".join(problems)
    for expected in ("maxzoom", "planet", "not major 4", "differs", "OpenStreetMap"):
        assert expected in text


@pytest.fixture
def merged(tmp_path):
    files = tiles.outputs(tmp_path, BUILD, REGIONS / "dc.geojson")
    files.merged.parent.mkdir(parents=True)
    files.merged.write_text("x")
    return files


def test_pass_links_into_verified(tmp_path, merged, monkeypatch):
    monkeypatch.setattr(verify, "find_problems", lambda *_: [])
    path = verify.verify(tmp_path, BUILD, REGIONS / "dc.geojson")
    assert path == merged.verified
    assert path.samefile(merged.merged)
    assert verify.verify(tmp_path, BUILD, REGIONS / "dc.geojson") == path  # rerun


def test_failure_removes_earlier_pass(tmp_path, merged, monkeypatch):
    merged.verified.parent.mkdir(parents=True)
    merged.verified.write_text("earlier pass")
    monkeypatch.setattr(verify, "find_problems", lambda *_: ["bad"])
    with pytest.raises(tiles.TileError, match="failed verification"):
        verify.verify(tmp_path, BUILD, REGIONS / "dc.geojson")
    assert not merged.verified.exists()


def test_region_without_checks_fails(tmp_path):
    region = tmp_path / "new.geojson"
    files = tiles.outputs(tmp_path, BUILD, region)
    files.merged.parent.mkdir(parents=True)
    files.merged.write_text("x")
    with pytest.raises(tiles.TileError, match="No checks file"):
        verify.verify(tmp_path, BUILD, region)
