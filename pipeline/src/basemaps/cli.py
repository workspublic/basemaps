"""Command-line entry point. Commands are stubs until phase 1 fills them in."""

from typing import NoReturn

import typer

app = typer.Typer(no_args_is_help=True, help="Build and publish PMTiles basemaps.")


def _not_implemented(command: str) -> NoReturn:
    typer.echo(f"{command}: not implemented yet", err=True)
    raise typer.Exit(code=1)


@app.command()
def latest_build() -> None:
    """Find the newest Protomaps daily build."""
    _not_implemented("latest-build")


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
