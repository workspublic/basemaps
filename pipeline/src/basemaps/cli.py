"""Command-line entry point. Unfinished commands are stubs for now."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from basemaps import tiles
from basemaps import verify as verification
from basemaps.builds import BuildError, find_build, load_build, save_build
from basemaps.config import ConfigError, data_dir

app = typer.Typer(no_args_is_help=True, help="Build and publish PMTiles basemaps.")


RegionOption = Annotated[
    Path, typer.Option(help="GeoJSON region for the high zooms.")
]


def _fail(error: Exception) -> NoReturn:
    typer.echo(f"Error: {error}", err=True)
    raise typer.Exit(code=1) from error


def _report(path: Path) -> None:
    typer.echo(f"Wrote {path} ({path.stat().st_size / 1e6:,.0f} MB)")


def _not_implemented(command: str) -> NoReturn:
    typer.echo(f"{command}: not implemented yet", err=True)
    raise typer.Exit(code=1)


@app.command()
def latest_build(
    date: Annotated[
        str | None,
        typer.Option(help="Use this build (YYYYMMDD) instead of the newest."),
    ] = None,
) -> None:
    """Find a Protomaps daily build and record it for the later steps."""
    try:
        directory = data_dir()
        build = find_build(date)
        path = save_build(build, directory)
    except (BuildError, ConfigError) as error:
        _fail(error)
    typer.echo(f"Build {build.date} (schema {build.version}, {build.size / 1e9:.0f} GB)")
    typer.echo(f"Recorded in {path}")


@app.command()
def extract(
    region: RegionOption = tiles.DEFAULT_REGION,
    download_threads: Annotated[
        int, typer.Option(min=1, help="Parallel download requests.")
    ] = tiles.DEFAULT_DOWNLOAD_THREADS,
) -> None:
    """Extract the low-zoom planet and the high-zoom region."""
    try:
        directory = data_dir()
        files = tiles.extract(directory, load_build(directory), region, download_threads)
    except (BuildError, ConfigError, tiles.TileError) as error:
        _fail(error)
    _report(files.world)
    _report(files.region)


@app.command()
def merge(region: RegionOption = tiles.DEFAULT_REGION) -> None:
    """Merge the two extracts into one archive."""
    try:
        directory = data_dir()
        files = tiles.merge(directory, load_build(directory), region)
    except (BuildError, ConfigError, tiles.TileError) as error:
        _fail(error)
    _report(files.merged)


@app.command()
def verify(region: RegionOption = tiles.DEFAULT_REGION) -> None:
    """Check the merged archive before publishing."""
    try:
        directory = data_dir()
        path = verification.verify(directory, load_build(directory), region)
    except (BuildError, ConfigError, tiles.TileError) as error:
        _fail(error)
    typer.echo(f"Passed: {path}")


@app.command()
def upload() -> None:
    """Upload the archive to R2."""
    _not_implemented("upload")


@app.command()
def promote() -> None:
    """Point `latest` at an uploaded build."""
    _not_implemented("promote")


@app.command()
def prune() -> None:
    """Delete builds other than latest and previous."""
    _not_implemented("prune")


@app.command()
def smoke() -> None:
    """Test the deployed endpoints."""
    _not_implemented("smoke")


@app.command()
def build(
    date: Annotated[
        str | None,
        typer.Option(help="Use this build (YYYYMMDD) instead of the newest."),
    ] = None,
    region: RegionOption = tiles.DEFAULT_REGION,
) -> None:
    """Find, extract, merge and verify. Publishing is not implemented yet."""
    try:
        directory = data_dir()
        chosen = find_build(date)
        save_build(chosen, directory)
        typer.echo(f"Build {chosen.date} (schema {chosen.version})")
        tiles.extract(directory, chosen, region)
        tiles.merge(directory, chosen, region)
        path = verification.verify(directory, chosen, region)
    except (BuildError, ConfigError, tiles.TileError) as error:
        _fail(error)
    typer.echo(f"Passed: {path}")
