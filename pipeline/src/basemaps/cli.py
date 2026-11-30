"""Command-line entry point. Unfinished commands are stubs for now."""

from typing import Annotated, NoReturn

import typer

from basemaps.builds import BuildError, find_build, save_build
from basemaps.config import ConfigError, data_dir

app = typer.Typer(no_args_is_help=True, help="Build and publish PMTiles basemaps.")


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
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error
    typer.echo(f"Build {build.date} (schema {build.version}, {build.size / 1e9:.0f} GB)")
    typer.echo(f"Recorded in {path}")


@app.command()
def extract() -> None:
    """Extract the low-zoom planet and the high-zoom region."""
    _not_implemented("extract")


@app.command()
def merge() -> None:
    """Merge the two extracts into one archive."""
    _not_implemented("merge")


@app.command()
def verify() -> None:
    """Check the merged archive before publishing."""
    _not_implemented("verify")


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
def build() -> None:
    """Run every build and publish step in order."""
    _not_implemented("build")
