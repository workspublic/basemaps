"""Command-line entry point. Unfinished commands are stubs for now."""

import json
from pathlib import Path
from typing import Annotated, NoReturn

import httpx
import typer

from basemaps import assets, history, publish, tiles
from basemaps import smoke as smoke_test
from basemaps import verify as verification
from basemaps.builds import BuildError, find_build, load_build, save_build
from basemaps.config import ConfigError, data_dir, host, r2_settings

app = typer.Typer(no_args_is_help=True, help="Build and publish PMTiles basemaps.")


RegionOption = Annotated[
    Path, typer.Option(help="GeoJSON region for the high zooms.")
]


def _fail(error: Exception) -> NoReturn:
    typer.echo(f"Error: {error}", err=True)
    raise typer.Exit(code=1) from error


def _report(path: Path) -> None:
    typer.echo(f"Wrote {path} ({path.stat().st_size / 1e6:,.0f} MB)")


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


def _verified(region: Path) -> tuple[Path, str]:
    """The verified archive for the recorded build, and its date."""
    directory = data_dir()
    chosen = load_build(directory)
    return tiles.outputs(directory, chosen, region).verified, chosen.date


def _describe(name: str, entry: dict[str, str]) -> str:
    previous = entry.get("previous", "none")
    return f"{publish.pointer_name(name)}: latest {entry['latest']}, previous {previous}"


_PUBLISH_ERRORS = (BuildError, ConfigError, publish.PublishError)


@app.command()
def upload(region: RegionOption = tiles.DEFAULT_REGION) -> None:
    """Upload the verified archive to R2. Does not make it live."""
    name = publish.tileset(region)
    try:
        remote = publish.r2_remote(r2_settings())
        source, date = _verified(region)
        uploaded = publish.upload(remote, source, name, date)
    except _PUBLISH_ERRORS as error:
        _fail(error)
    state = "Uploaded" if uploaded else "Already uploaded:"
    typer.echo(f"{state} {publish.prefix(name)}/{date}.pmtiles")


@app.command()
def promote(region: RegionOption = tiles.DEFAULT_REGION) -> None:
    """Point `latest` at the uploaded build."""
    name = publish.tileset(region)
    try:
        remote = publish.r2_remote(r2_settings())
        source, date = _verified(region)
        entry = publish.promote(remote, source, name, date)
    except _PUBLISH_ERRORS as error:
        _fail(error)
    typer.echo(_describe(name, entry))


@app.command()
def rollback(region: RegionOption = tiles.DEFAULT_REGION) -> None:
    """Swap `latest` and `previous`."""
    name = publish.tileset(region)
    try:
        entry = publish.rollback(publish.r2_remote(r2_settings()), name)
    except _PUBLISH_ERRORS as error:
        _fail(error)
    typer.echo(_describe(name, entry))


@app.command()
def prune(
    region: RegionOption = tiles.DEFAULT_REGION,
    dry_run: Annotated[
        bool, typer.Option(help="List what would be deleted, without deleting.")
    ] = False,
) -> None:
    """Delete builds older than latest, except previous."""
    name = publish.tileset(region)
    try:
        keys = publish.prune(publish.r2_remote(r2_settings()), name, dry_run)
    except _PUBLISH_ERRORS as error:
        _fail(error)
    for key in keys:
        typer.echo(f"{'Would delete' if dry_run else 'Deleted'} {key}")
    if not keys:
        typer.echo("Nothing to delete")


@app.command()
def log_run(
    result: Annotated[
        str, typer.Option(help="How the run ended: success, failure or cancelled.")
    ],
    region: RegionOption = tiles.DEFAULT_REGION,
    started_at: Annotated[
        str | None, typer.Option(help="When the run started (ISO 8601, UTC).")
    ] = None,
) -> None:
    """Record this publishing run in the bucket's build log."""
    try:
        remote = publish.r2_remote(r2_settings())
        try:
            directory = data_dir()
        except ConfigError:
            directory = None
        record = history.run_record(remote, directory, region, result, started_at)
        key = history.write(remote, record)
    except _PUBLISH_ERRORS as error:
        _fail(error)
    typer.echo(f"Logged {key}")


@app.command(name="history")
def show_history(
    as_json: Annotated[
        bool, typer.Option("--json", help="Print JSON Lines, e.g. to pipe into DuckDB.")
    ] = False,
) -> None:
    """Show past publishing runs from the bucket's build log."""
    try:
        records = history.read(publish.r2_remote(r2_settings()))
    except _PUBLISH_ERRORS as error:
        _fail(error)
    if as_json:
        for record in records:
            typer.echo(json.dumps(record))
    elif records:
        typer.echo(history.table(records))
    else:
        typer.echo("No runs logged yet")


@app.command()
def publish_style(
    name: Annotated[str, typer.Argument(help="Style folder under styles/, e.g. dataviz-dark.")],
) -> None:
    """Check a style, then upload it and its sprites to R2."""
    try:
        directory = assets.style_dir(name)
        assets.check_styles()
        key = assets.style_key(name)
        assets.publish_style(publish.r2_remote(r2_settings()), directory)
    except (ConfigError, publish.PublishError) as error:
        _fail(error)
    typer.echo(f"Published {key}/style.json")


@app.command()
def publish_fonts() -> None:
    """Upload the glyph fonts styles use (pinned basemaps-assets commit)."""
    try:
        remote = publish.r2_remote(r2_settings())
        fonts = assets.fetch_fonts(data_dir())
        assets.publish_fonts(remote, fonts)
    except (ConfigError, publish.PublishError, httpx.HTTPError, OSError) as error:
        _fail(error)
    typer.echo(f"Published fonts from {assets.FONTS_REPO}@{assets.FONTS_COMMIT[:12]}")


@app.command()
def smoke(region: RegionOption = tiles.DEFAULT_REGION) -> None:
    """Check the live site serves the recorded build correctly."""
    name = publish.tileset(region)
    try:
        hostname = host()
        chosen = load_build(data_dir())
        checks = json.loads(verification.checks_path(region).read_text())
        problems = smoke_test.smoke(hostname, name, chosen.date, checks)
    except (BuildError, ConfigError, OSError, httpx.HTTPError) as error:
        _fail(error)
    if problems:
        listing = "\n".join(f"  - {p}" for p in problems)
        _fail(Exception(f"{hostname} failed smoke tests:\n{listing}"))
    typer.echo(f"Passed: {hostname} serves {publish.pointer_name(name)} {chosen.date}")


@app.command()
def build(
    date: Annotated[
        str | None,
        typer.Option(help="Use this build (YYYYMMDD) instead of the newest."),
    ] = None,
    region: RegionOption = tiles.DEFAULT_REGION,
) -> None:
    """Find, extract, merge and verify. Publishes nothing."""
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
