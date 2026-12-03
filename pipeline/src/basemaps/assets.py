"""Publish styles, sprites and fonts to R2, where the Worker serves them.

Unlike tile builds these aren't dated: publishing overwrites `v1/` in place,
and the Worker serves it with a short cache.
"""

import hashlib
import shutil
import subprocess
import zipfile
from pathlib import Path

import httpx

from basemaps.publish import PublishError, Remote, _rclone

STYLES_ROOT = Path(__file__).resolve().parents[3] / "styles"
STYLE_MAJOR = 1

# Fonts: IBM Plex Sans from IBM's release (SIL Open Font License), converted
# to MapLibre glyphs with build_pbf_glyphs (pinned in mise.toml).
FONT_RELEASE = "@ibm/plex-sans@1.3.6"
FONT_URL = "https://github.com/IBM/plex/releases/download/%40ibm/plex-sans%401.3.6/ibm-plex-sans.zip"
FONT_SHA256 = "a52bd405930040a6bfdb5c8aff67f1b7205538999986e2186d8f8895ca6a5de1"
# Font files to convert, by the fontstack name styles use for each
FONTS = {
    "IBM Plex Sans Regular": "IBMPlexSans-Regular.ttf",
    "IBM Plex Sans Medium": "IBMPlexSans-Medium.ttf",
    "IBM Plex Sans Italic": "IBMPlexSans-Italic.ttf",
}
FONT_LICENSE = "LICENSE-IBM-Plex-Sans.txt"  # published as fonts/<this>
GLYPH_RANGES = 256  # files per fontstack: 0-255.pbf ... 65280-65535.pbf


def style_key(name: str) -> str:
    return f"styles/{name}/v{STYLE_MAJOR}"


def style_dir(name: str, root: Path = STYLES_ROOT) -> Path:
    directory = root / name
    if not (directory / "style.json").is_file():
        styles = sorted(p.parent.name for p in root.glob("*/style.json"))
        raise PublishError(f"No style named {name!r}; styles: {', '.join(styles)}")
    return directory


def check_styles(root: Path = STYLES_ROOT) -> None:
    """Run the styles package's own validation, so nothing invalid is published."""
    try:
        result = subprocess.run(["pnpm", "--dir", str(root), "-s", "check"])
    except FileNotFoundError as error:
        raise PublishError("pnpm not found on PATH (run `mise install`)") from error
    if result.returncode != 0:
        raise PublishError("Style check failed; fix the problems above first")


def publish_style(remote: Remote, directory: Path) -> str:
    """Upload style.json and its sprites. Returns the folder they went to."""
    key = style_key(directory.name)
    _rclone(remote, "copyto", "--checksum", str(directory / "style.json"), remote.path(f"{key}/style.json"))
    sprites = directory / "sprites"
    if sprites.is_dir():
        _rclone(remote, "copy", "--checksum", str(sprites), remote.path(key))
    return key


def _download(url: str, path: Path, sha256: str) -> None:
    """Download once, and check the file against its pinned checksum."""
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        with httpx.stream("GET", url, timeout=60, follow_redirects=True) as response:
            response.raise_for_status()
            with partial.open("wb") as file:
                for chunk in response.iter_bytes():
                    file.write(chunk)
        partial.rename(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != sha256:
        raise PublishError(f"{path} has SHA-256 {digest}, expected {sha256}; delete it to download again")


def build_glyphs(fonts_dir: Path, out_dir: Path) -> None:
    """Convert every font file in fonts_dir to a glyph folder in out_dir."""
    try:
        result = subprocess.run(["build_pbf_glyphs", str(fonts_dir), str(out_dir)], capture_output=True)
    except FileNotFoundError as error:
        raise PublishError("build_pbf_glyphs not found on PATH (run `mise install`)") from error
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()[-800:]
        raise PublishError(f"build_pbf_glyphs failed (exit {result.returncode}): {detail}")


def fetch_fonts(data_dir: Path) -> Path:
    """Download the pinned fonts and convert them to glyphs. Returns the glyphs folder.

    The download is kept; the rest is rebuilt every time, so it always matches FONTS.
    """
    stage = data_dir / "80_fonts"
    name = FONT_RELEASE.removeprefix("@ibm/").replace("@", "-")  # plex-sans-1.3.6
    archive = stage / f"{name}.zip"
    _download(FONT_URL, archive, FONT_SHA256)

    work = stage / name
    shutil.rmtree(work, ignore_errors=True)
    ttf, glyphs = work / "ttf", work / "glyphs"
    ttf.mkdir(parents=True)
    with zipfile.ZipFile(archive) as zip:
        # The release has several formats; take the complete TTFs and the license
        members = {Path(n).name: n for n in zip.namelist() if "/complete/ttf/" in n}
        members["LICENSE.txt"] = next((n for n in zip.namelist() if n.endswith("/LICENSE.txt")), "")
        for wanted in [*FONTS.values(), "LICENSE.txt"]:
            if not members.get(wanted):
                raise PublishError(f"{wanted} not found in {archive}")
        for file in FONTS.values():
            (ttf / file).write_bytes(zip.read(members[file]))
        license = zip.read(members["LICENSE.txt"])

    build_glyphs(ttf, glyphs)
    for fontstack, file in FONTS.items():
        # build_pbf_glyphs names each folder after the font's file name
        (glyphs / Path(file).stem).rename(glyphs / fontstack)
        count = len(list((glyphs / fontstack).glob("*.pbf")))
        if count != GLYPH_RANGES:
            raise PublishError(f"{glyphs / fontstack}: expected {GLYPH_RANGES} glyph files, found {count}")
    (glyphs / FONT_LICENSE).write_bytes(license)
    return glyphs


def publish_fonts(remote: Remote, fonts: Path) -> None:
    """Upload every fontstack, plus the font license. Unchanged files are skipped.

    Fontstacks already in the bucket that aren't in FONTS are left alone.
    """
    _rclone(remote, "copy", "--checksum", "--transfers=16", str(fonts), remote.path("fonts"), show_output=True)
