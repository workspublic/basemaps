"""These run the real rclone against a local folder standing in for the bucket."""

import json
import shutil

import pytest

from basemaps import config, publish, tiles

pytestmark = pytest.mark.skipif(not shutil.which("rclone"), reason="needs rclone")

NAME = "protomaps"


@pytest.fixture
def remote(tmp_path):
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    return publish.Remote(root=str(bucket))


@pytest.fixture
def archive(tmp_path):
    def make(date, content=None):
        path = tmp_path / f"{date}-us-buffered.pmtiles"
        path.write_text(content or f"build {date}")
        return path

    return make


def release(remote, archive, date):
    source = archive(date)
    publish.upload(remote, source, NAME, date)
    return publish.promote(remote, source, NAME, date)


def stored(remote):
    return sorted(publish.list_files(remote, publish.prefix(NAME)))


def test_only_the_real_region_publishes_to_production(tmp_path):
    assert publish.tileset(tiles.DEFAULT_REGION) == "protomaps"
    assert publish.tileset(tiles.DEFAULT_REGION.parent / "dc.geojson") == "protomaps-dc"
    # same file name somewhere else is not the real region
    assert publish.tileset(tmp_path / "us-buffered.geojson") != "protomaps"


def test_release_cycle(remote, archive):
    assert release(remote, archive, "20261001") == {"latest": "20261001"}
    release(remote, archive, "20261101")
    assert release(remote, archive, "20261201") == {
        "latest": "20261201",
        "previous": "20261101",
    }
    assert publish.read_pointers(remote)["protomaps/v4"]["latest"] == "20261201"

    old = f"{publish.prefix(NAME)}/20261001.pmtiles"
    assert publish.prune(remote, NAME, dry_run=True) == [old]
    assert len(stored(remote)) == 3
    assert publish.prune(remote, NAME) == [old]
    assert stored(remote) == ["20261101.pmtiles", "20261201.pmtiles"]


def test_upload_again_is_a_no_op(remote, archive):
    source = archive("20261201")
    assert publish.upload(remote, source, NAME, "20261201") is True
    assert publish.upload(remote, source, NAME, "20261201") is False


def test_live_build_is_not_overwritten(remote, archive):
    release(remote, archive, "20261201")
    with pytest.raises(publish.PublishError, match="is live"):
        publish.upload(remote, archive("20261201", "different"), NAME, "20261201")


def test_unpromoted_build_can_be_replaced(remote, archive):
    publish.upload(remote, archive("20261201", "first"), NAME, "20261201")
    assert publish.upload(remote, archive("20261201", "second"), NAME, "20261201")


def test_promote_needs_a_matching_upload(remote, archive):
    source = archive("20261201")
    with pytest.raises(publish.PublishError, match="run `upload`"):
        publish.promote(remote, source, NAME, "20261201")
    publish.upload(remote, source, NAME, "20261201")
    source.write_text("build 2026120X")  # same size, different content
    with pytest.raises(publish.PublishError, match="differs"):
        publish.promote(remote, source, NAME, "20261201")
    assert publish.read_pointers(remote) == {}


def test_promoting_twice_keeps_previous(remote, archive):
    release(remote, archive, "20261101")
    first = release(remote, archive, "20261201")
    assert release(remote, archive, "20261201") == first


def test_promote_refuses_to_go_backwards(remote, archive):
    release(remote, archive, "20261201")
    publish.upload(remote, archive("20261101"), NAME, "20261101")
    with pytest.raises(publish.PublishError, match="older than the latest"):
        publish.promote(remote, archive("20261101"), NAME, "20261101")


def test_rollback_keeps_both_builds(remote, archive):
    release(remote, archive, "20261101")
    release(remote, archive, "20261201")
    assert publish.rollback(remote, NAME) == {
        "latest": "20261101",
        "previous": "20261201",
    }
    assert publish.prune(remote, NAME) == []


def test_rollback_needs_a_previous_build(remote, archive):
    release(remote, archive, "20261201")
    with pytest.raises(publish.PublishError, match="no previous"):
        publish.rollback(remote, NAME)


def test_prune_leaves_unpromoted_newer_uploads(remote, archive):
    release(remote, archive, "20261101")
    publish.upload(remote, archive("20261201"), NAME, "20261201")
    assert publish.prune(remote, NAME) == []


def test_prune_leaves_other_tilesets_alone(remote, archive):
    publish.upload(remote, archive("20260101"), "protomaps-dc", "20260101")
    release(remote, archive, "20261201")
    publish.prune(remote, NAME)
    assert publish.list_files(remote, publish.prefix("protomaps-dc"))


def test_prune_refuses_without_pointers(remote, archive):
    publish.upload(remote, archive("20261201"), NAME, "20261201")
    with pytest.raises(publish.PublishError, match="not pruning"):
        publish.prune(remote, NAME)
    assert stored(remote) == ["20261201.pmtiles"]


def test_prune_refuses_if_latest_is_missing(remote, archive, tmp_path):
    release(remote, archive, "20261101")
    release(remote, archive, "20261201")
    (tmp_path / "bucket" / publish.prefix(NAME) / "20261201.pmtiles").unlink()
    with pytest.raises(publish.PublishError, match="not pruning"):
        publish.prune(remote, NAME)
    assert stored(remote) == ["20261101.pmtiles"]


@pytest.mark.parametrize(
    "content", ["", "not json", "[]", '{"protomaps/v4": {"latest": "soon"}}']
)
def test_malformed_pointers_are_never_overwritten(remote, archive, tmp_path, content):
    pointers = tmp_path / "bucket" / "pointers.json"
    source = archive("20261201")
    publish.upload(remote, source, NAME, "20261201")
    pointers.write_text(content)
    with pytest.raises(publish.PublishError, match="malformed"):
        publish.promote(remote, source, NAME, "20261201")
    assert pointers.read_text() == content


def test_pointers_for_other_tilesets_survive(remote, archive, tmp_path):
    other = {"protomaps-dc/v4": {"latest": "20260101"}}
    (tmp_path / "bucket" / "pointers.json").write_text(json.dumps(other))
    release(remote, archive, "20261201")
    assert publish.read_pointers(remote) == other | {
        "protomaps/v4": {"latest": "20261201"}
    }


def test_rclone_errors_are_not_treated_as_empty(tmp_path):
    broken = publish.Remote(root="nosuchremote:bucket")
    with pytest.raises(publish.PublishError, match="rclone lsjson failed"):
        publish.read_pointers(broken)


def test_r2_settings(monkeypatch):
    names = ["R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"]
    for name in names:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(config.ConfigError, match="R2_ACCOUNT_ID, R2_ACCESS_KEY_ID"):
        config.r2_settings()

    for name in names:
        monkeypatch.setenv(name, "sekrit-value")
    monkeypatch.setenv("R2_BUCKET", "my-bucket")
    with pytest.raises(config.ConfigError) as error:
        config.r2_settings()
    assert "sekrit" not in str(error.value)

    monkeypatch.setenv("R2_ACCOUNT_ID", "0" * 32)
    settings = config.r2_settings()
    assert "sekrit" not in repr(settings)
    remote = publish.r2_remote(settings)
    assert "sekrit" not in repr(remote)
    assert remote.root == "r2:my-bucket"
