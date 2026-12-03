"""Style and font publishing, against a local folder standing in for the bucket."""

import io
import shutil
import tarfile

import pytest

from basemaps import assets, publish

pytestmark = pytest.mark.skipif(not shutil.which("rclone"), reason="needs rclone")


@pytest.fixture
def remote(tmp_path):
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    return publish.Remote(root=str(bucket))


@pytest.fixture
def styles(tmp_path):
    root = tmp_path / "styles"
    style = root / "night"
    (style / "sprites").mkdir(parents=True)
    (style / "style.json").write_text('{"version": 8}')
    (style / "upstream.json").write_text('{"version": 8}')
    (style / "sprites" / "sprite.json").write_text("{}")
    (style / "sprites" / "sprite@2x.png").write_bytes(b"png")
    (style / "sprites" / "LICENSE.md").write_text("MIT")
    return root


def test_publish_style_uploads_style_and_sprites(remote, styles):
    key = assets.publish_style(remote, assets.style_dir("night", styles))
    assert key == "styles/night/v1"
    published = sorted(publish.list_files(remote, key))
    # upstream.json stays local; everything in sprites/ goes up
    assert published == ["LICENSE.md", "sprite.json", "sprite@2x.png", "style.json"]


def test_unknown_style_lists_the_real_ones(styles):
    with pytest.raises(publish.PublishError, match="styles: night"):
        assets.style_dir("day", styles)


def add(tar, name, data=b"x"):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def test_fetch_fonts_unpacks_only_fonts(tmp_path, remote):
    name = f"basemaps-assets-{assets.FONTS_COMMIT[:12]}"
    stage = tmp_path / "80_fonts"
    stage.mkdir()
    with tarfile.open(stage / f"{name}.tar.gz", "w:gz") as tar:
        top = f"basemaps-assets-{assets.FONTS_COMMIT}"
        add(tar, f"{top}/README.md")
        add(tar, f"{top}/fonts/OFL.txt")
        for font in assets.FONTSTACKS:
            add(tar, f"{top}/fonts/{font}/0-255.pbf")
        add(tar, f"{top}/fonts/Noto Sans Devanagari Regular v1/0-255.pbf")
        add(tar, f"{top}/sprites/v4/black.png")

    fonts = assets.fetch_fonts(tmp_path)  # archive already there, so no download
    assert fonts == stage / name / "fonts"
    # Only the fontstacks we use, plus the license
    assert sorted(p.relative_to(fonts).as_posix() for p in fonts.rglob("*") if p.is_file()) == sorted(
        [f"{font}/0-255.pbf" for font in assets.FONTSTACKS] + ["OFL.txt"]
    )
    assert assets.fetch_fonts(tmp_path) == fonts  # unpacks again from the kept download

    assets.publish_fonts(remote, fonts)
    assert sorted(publish.list_files(remote, "fonts/Noto Sans Regular")) == ["0-255.pbf"]
