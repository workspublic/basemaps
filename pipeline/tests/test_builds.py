import json
from datetime import date

import httpx
import pytest

from basemaps.builds import (
    BuildError,
    check_available,
    parse_listing,
    record_path,
    save_build,
    select_build,
)

TODAY = date(2026, 11, 30)


def entry(key: str, version: str = "4.15.2", **extra) -> dict:
    return {"key": key, "size": 100, "version": version, **extra}


def test_picks_newest_regardless_of_listing_order():
    builds = parse_listing([entry("20261130.pmtiles"), entry("20261129.pmtiles")])
    build = select_build(builds, TODAY)
    assert build.date == "20261130"
    assert build.url == "https://build.protomaps.com/20261130.pmtiles"
    assert build.b3sum is None


def test_picks_requested_build_even_if_old():
    builds = parse_listing([entry("20260101.pmtiles"), entry("20261130.pmtiles")])
    assert select_build(builds, TODAY, "20260101").date == "20260101"


def test_unknown_requested_build_fails():
    with pytest.raises(BuildError, match="No build dated"):
        select_build(parse_listing([entry("20261130.pmtiles")]), TODAY, "20200101")


def test_stale_listing_fails():
    with pytest.raises(BuildError, match="days old"):
        select_build(parse_listing([entry("20261101.pmtiles")]), TODAY)


def test_new_schema_fails_instead_of_falling_back():
    builds = parse_listing(
        [entry("20261129.pmtiles"), entry("20261130.pmtiles", version="5.0.0")]
    )
    with pytest.raises(BuildError, match="schema 5.0.0"):
        select_build(builds, TODAY)


@pytest.mark.parametrize(
    "listing",
    [{"builds": []}, ["20261130.pmtiles"], [], [{"key": "20261130.pmtiles"}]],
)
def test_changed_listing_format_fails(listing):
    with pytest.raises(BuildError, match="format changed"):
        parse_listing(listing)


@pytest.mark.parametrize(
    ("headers", "message"),
    [
        ({"content-length": "99", "accept-ranges": "bytes"}, "listing says"),
        ({"content-length": "100"}, "range requests"),
    ],
)
def test_unusable_file_fails(headers, message):
    build = parse_listing([entry("20261130.pmtiles")])[0]
    transport = httpx.MockTransport(lambda _: httpx.Response(200, headers=headers))
    with httpx.Client(transport=transport) as client:
        with pytest.raises(BuildError, match=message):
            check_available(client, build)


def test_save_build(tmp_path):
    build = parse_listing([entry("20261130.pmtiles", b3sum="abc")])[0]
    path = save_build(build, tmp_path)
    assert path == record_path(tmp_path)
    assert json.loads(path.read_text())["b3sum"] == "abc"
