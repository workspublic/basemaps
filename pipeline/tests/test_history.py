import shutil

import pytest

from basemaps import history, publish, tiles
from basemaps.builds import Build, save_build

pytestmark = pytest.mark.skipif(not shutil.which("rclone"), reason="needs rclone")

BUILD = Build(date="20261202", url="u", size=140, version="4.15.2", b3sum=None)


@pytest.fixture
def remote(tmp_path):
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    return publish.Remote(root=str(bucket))


@pytest.fixture
def github(monkeypatch):
    for key, value in {
        "GITHUB_RUN_ID": "123",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "owner/repo",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_TRIGGERING_ACTOR": "someone",
        "GITHUB_SHA": "abc",
    }.items():
        monkeypatch.setenv(key, value)


def test_records_a_successful_publish(remote, tmp_path, github):
    data = tmp_path / "data"
    save_build(BUILD, data)
    merged = tiles.outputs(data, BUILD, tiles.DEFAULT_REGION).merged
    merged.parent.mkdir(parents=True)
    merged.write_bytes(b"x" * 1000)
    source = tmp_path / "a.pmtiles"
    source.write_text("archive")
    publish.upload(remote, source, "protomaps-us", "20261202")
    publish.promote(remote, source, "protomaps-us", "20261202")

    record = history.run_record(remote, data, tiles.DEFAULT_REGION, "success", "2026-12-01T12:00:00Z")
    key = history.write(remote, record)

    assert key.startswith("logs/runs/") and key.endswith("-123.json")
    (logged,) = history.read(remote)
    assert logged == record
    assert logged["tileset"] == "protomaps-us/v4"
    assert logged["build"] == {"date": "20261202", "version": "4.15.2", "source_bytes": 140}
    assert logged["archive_bytes"] == 1000
    assert logged["pointer_after"] == {"latest": "20261202"}
    assert logged["run_url"] == "https://github.com/owner/repo/actions/runs/123"


def test_records_a_run_that_failed_early(remote, tmp_path, github):
    record = history.run_record(remote, tmp_path / "empty", tiles.DEFAULT_REGION, "failure", None)
    assert record["build"] is None and record["archive_bytes"] is None
    assert record["pointer_after"] is None
    history.write(remote, record)
    assert history.read(remote)[0]["result"] == "failure"


def test_reads_runs_oldest_first_and_tabulates(remote):
    for finished, result in [("2027-02-01T12:30:00Z", "failure"), ("2027-01-01T12:30:00Z", "success")]:
        history.write(remote, {
            "finished_at": finished, "result": result, "tileset": "protomaps-us/v4",
            "build": {"date": finished[:10].replace("-", "")}, "archive_bytes": 18_100_000_000,
            "pointer_after": {"latest": "20270101"}, "run_id": finished[5:7],
        })
    records = history.read(remote)
    assert [r["result"] for r in records] == ["success", "failure"]
    lines = history.table(records).splitlines()
    assert lines[1].split() == ["2027-01-01", "12:30", "protomaps-us/v4", "success", "20270101", "18.1", "20270101/-"]


def test_empty_log(remote):
    assert history.read(remote) == []
