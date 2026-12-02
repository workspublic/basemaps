"""Settings that come from the environment."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(Exception):
    pass


def data_dir() -> Path:
    value = os.environ.get("DATA_DIR", "").strip()
    if not value:
        raise ConfigError("DATA_DIR is not set (see .env.example)")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ConfigError(f"DATA_DIR must be an absolute path, got {value!r}")
    return path


@dataclass(frozen=True)
class R2Settings:
    account_id: str
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)
    bucket: str


def r2_settings() -> R2Settings:
    """Read the R2 variables. Error messages name them but never show values."""
    names = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
    values = [os.environ.get(name, "").strip() for name in names]
    missing = [name for name, value in zip(names, values) if not value]
    if missing:
        raise ConfigError(f"{', '.join(missing)} not set (see .env.example)")
    settings = R2Settings(*values)
    if not re.fullmatch(r"[0-9a-f]{32}", settings.account_id):
        raise ConfigError(
            "R2_ACCOUNT_ID should be the 32-character account ID, not a URL or name"
        )
    return settings


def host() -> str:
    """The public hostname of the deployed Worker, e.g. basemaps.example.com."""
    value = os.environ.get("BASEMAPS_HOST", "").strip()
    if not value:
        raise ConfigError("BASEMAPS_HOST is not set (see .env.example)")
    if not re.fullmatch(r"[a-z0-9.-]+", value):
        raise ConfigError(f"BASEMAPS_HOST should be a bare hostname, got {value!r}")
    return value
