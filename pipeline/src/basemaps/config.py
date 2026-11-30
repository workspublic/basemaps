"""Settings that come from the environment."""

import os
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
