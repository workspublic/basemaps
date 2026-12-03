"""Style and font publishing, against a local folder standing in for the bucket."""

import hashlib
import shutil
import zipfile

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


def fake_release(path):
    """A zip laid out like IBM's release, with fonts in several formats."""
    with zipfile.ZipFile(path, "w") as zip:
        zip.writestr("ibm-plex-sans/LICENSE.txt", "OFL")
        for file in [*assets.FONTS.values(), "IBMPlexSans-Bold.ttf"]:
            zip.writestr(f"ibm-plex-sans/fonts/complete/ttf/{file}", file)
            zip.writestr(f"ibm-plex-sans/fonts/complete/otf/{file[:-4]}.otf", file)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fake_build_glyphs(fonts_dir, out_dir):
    """Stands in for build_pbf_glyphs: one folder of ranges per font file, named after the file."""
    for font in fonts_dir.iterdir():
        folder = out_dir / font.stem
        folder.mkdir(parents=True)
        for start in range(0, 65536, 256):
            (folder / f"{start}-{start + 255}.pbf").write_bytes(b"glyphs")


@pytest.fixture
def release(tmp_path, monkeypatch):
    stage = tmp_path / "80_fonts"
    stage.mkdir()
    digest = fake_release(stage / "plex-sans-1.3.6.zip")  # already downloaded
    monkeypatch.setattr(assets, "FONT_SHA256", digest)
    monkeypatch.setattr(assets, "build_glyphs", fake_build_glyphs)
    return stage


def test_fetch_fonts_converts_only_the_fonts_we_use(tmp_path, release, remote):
    glyphs = assets.fetch_fonts(tmp_path)
    assert glyphs == release / "plex-sans-1.3.6" / "glyphs"
    assert sorted(p.name for p in glyphs.iterdir()) == sorted([*assets.FONTS, assets.FONT_LICENSE])
    assert assets.fetch_fonts(tmp_path) == glyphs  # rebuilds from the kept download

    assets.publish_fonts(remote, glyphs)
    assert len(publish.list_files(remote, "fonts/IBM Plex Sans Medium")) == assets.GLYPH_RANGES
    assert assets.FONT_LICENSE in publish.list_files(remote, "fonts")


def test_fetch_fonts_rejects_a_changed_download(tmp_path, release, monkeypatch):
    monkeypatch.setattr(assets, "FONT_SHA256", "0" * 64)
    with pytest.raises(publish.PublishError, match="expected 0000"):
        assets.fetch_fonts(tmp_path)


def test_fetch_fonts_notices_missing_glyphs(tmp_path, release, monkeypatch):
    def empty_folders(fonts_dir, out_dir):
        for font in fonts_dir.iterdir():
            (out_dir / font.stem).mkdir(parents=True)

    monkeypatch.setattr(assets, "build_glyphs", empty_folders)
    with pytest.raises(publish.PublishError, match="expected 256 glyph files, found 0"):
        assets.fetch_fonts(tmp_path)
