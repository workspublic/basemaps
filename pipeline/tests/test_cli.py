from typer.testing import CliRunner

from basemaps import cli, tiles
from basemaps.builds import Build

BUILD = Build(date="20261130", url="u", size=1, version="4.15.2", b3sum=None)


def run_build(monkeypatch, tmp_path, fail_at=None):
    """Run `build` with every step replaced, returning the steps that ran."""
    steps = []

    def step(name):
        def fake(*_):
            steps.append(name)
            if name == fail_at:
                raise tiles.TileError("boom")
            return BUILD if name == "find" else tmp_path

        return fake

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "find_build", step("find"))
    monkeypatch.setattr(cli.tiles, "extract", step("extract"))
    monkeypatch.setattr(cli.tiles, "merge", step("merge"))
    monkeypatch.setattr(cli.verification, "verify", step("verify"))
    return CliRunner().invoke(cli.app, ["build"]), steps


def test_build_runs_steps_in_order(monkeypatch, tmp_path):
    result, steps = run_build(monkeypatch, tmp_path)
    assert result.exit_code == 0, result.output
    assert steps == ["find", "extract", "merge", "verify"]


def test_build_stops_at_first_failure(monkeypatch, tmp_path):
    result, steps = run_build(monkeypatch, tmp_path, fail_at="extract")
    assert result.exit_code == 1
    assert steps == ["find", "extract"]
