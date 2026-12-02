import sys
from pathlib import Path

import pytest

from basemaps import tiles
from basemaps.builds import Build, BuildError, load_build, save_build

BUILD = Build(
    date="20261130",
    url="https://build.protomaps.com/20261130.pmtiles",
    size=100,
    version="4.15.2",
    b3sum=None,
)


@pytest.fixture
def region(tmp_path):
    path = tmp_path / "dc.geojson"
    path.write_text("{}")
    return path


@pytest.fixture
def calls(monkeypatch):
    """Stand in for the pmtiles CLI: record arguments and create the output."""
    recorded = []

    def fake(*args):
        recorded.append(args)
        Path(args[-1]).write_text("x")

    monkeypatch.setattr(tiles, "run_pmtiles", fake)
    return recorded


def test_default_region_exists():
    assert tiles.DEFAULT_REGION.is_file()


def test_extract_then_merge(tmp_path, region, calls):
    files = tiles.extract(tmp_path, BUILD, region)
    tiles.merge(tmp_path, BUILD, region)
    world, high, merge = calls

    assert "--maxzoom=7" in world and BUILD.url in world
    assert "--minzoom=8" in high and f"--region={region}" in high
    assert merge[:3] == ("merge", str(files.world), str(files.region))
    assert files.merged.name == "20261130-dc.pmtiles"
    assert all(p.is_file() for p in (files.world, files.region, files.merged))
    assert not list(tmp_path.rglob("*.partial.pmtiles"))


def test_failed_command_leaves_no_output(tmp_path, region, monkeypatch):
    def fail(*args):
        Path(args[-1]).write_text("half")
        raise tiles.TileError("boom")

    files = tiles.outputs(tmp_path, BUILD, region)
    files.world.parent.mkdir(parents=True)
    files.world.write_text("from an earlier run")
    monkeypatch.setattr(tiles, "run_pmtiles", fail)

    with pytest.raises(tiles.TileError):
        tiles.extract(tmp_path, BUILD, region)
    assert not files.world.exists()


def test_merge_needs_extracts(tmp_path, region, calls):
    with pytest.raises(tiles.TileError, match="run `extract`"):
        tiles.merge(tmp_path, BUILD, region)
    assert calls == []


def test_missing_region_fails(tmp_path, calls):
    with pytest.raises(tiles.TileError, match="Region file not found"):
        tiles.extract(tmp_path, BUILD, tmp_path / "nope.geojson")
    assert calls == []


def test_load_build(tmp_path):
    with pytest.raises(BuildError, match="run `latest-build`"):
        load_build(tmp_path)
    save_build(BUILD, tmp_path)
    assert load_build(tmp_path) == BUILD


def test_run_filtered_thins_progress_bars(capsys):
    script = r"""
import sys
print("2026/12/02 log line")
for i in range(0, 101, 10):
    sys.stdout.write(f"\rfetching chunks {i:3d}% |#####     | ({i} MB/100 MB)")
sys.stdout.write("\r          \n")
print("2026/12/02 done")
sys.exit(3)
"""
    code = tiles.run_filtered([sys.executable, "-c", script])
    lines = capsys.readouterr().out.splitlines()
    assert code == 3
    assert lines == [
        "2026/12/02 log line",
        "fetching chunks   0% | (0 MB/100 MB)",
        "fetching chunks 100% | (100 MB/100 MB)",
        "2026/12/02 done",
    ]
