"""Publish styles, sprites and fonts to R2, where the Worker serves them.

Unlike tile builds these aren't dated: publishing overwrites `v1/` in place,
and the Worker serves it with a short cache.
"""

import subprocess
import tarfile
from pathlib import Path

import httpx

from basemaps.publish import PublishError, Remote, _rclone

STYLES_ROOT = Path(__file__).resolve().parents[3] / "styles"
STYLE_MAJOR = 1

# Fonts come from a pinned commit of protomaps/basemaps-assets (OFL, see fonts/OFL.txt)
FONTS_REPO = "protomaps/basemaps-assets"
FONTS_COMMIT = "028c18f713baecad011301ff7a69acc39bcc2ae7"  # 2025-10-31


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


def fetch_fonts(data_dir: Path) -> Path:
    """Download and unpack the pinned fonts once. Returns the fonts folder."""
    stage = data_dir / "80_fonts"
    name = f"basemaps-assets-{FONTS_COMMIT[:12]}"
    fonts = stage / name / "fonts"
    if fonts.is_dir():
        return fonts

    archive = stage / f"{name}.tar.gz"
    if not archive.is_file():
        stage.mkdir(parents=True, exist_ok=True)
        url = f"https://codeload.github.com/{FONTS_REPO}/tar.gz/{FONTS_COMMIT}"
        partial = archive.with_suffix(".part")
        with httpx.stream("GET", url, timeout=60, follow_redirects=True) as response:
            response.raise_for_status()
            with partial.open("wb") as file:
                for chunk in response.iter_bytes():
                    file.write(chunk)
        partial.rename(archive)

    unpacked = stage / f"{name}.part"
    with tarfile.open(archive) as tar:
        # GitHub archives have one top folder, <repo>-<commit>/
        members = [m for m in tar.getmembers() if m.name.split("/")[1:2] == ["fonts"]]
        if not members:
            raise PublishError(f"No fonts/ folder in {archive}")
        tar.extractall(unpacked, members=members, filter="data")
    top = members[0].name.split("/")[0]
    (unpacked / top).rename(stage / name)
    unpacked.rmdir()
    return fonts


def publish_fonts(remote: Remote, fonts: Path) -> None:
    """Upload every fontstack, plus the font license. Unchanged files are skipped."""
    _rclone(remote, "copy", "--checksum", str(fonts), remote.path("fonts"), show_output=True)
