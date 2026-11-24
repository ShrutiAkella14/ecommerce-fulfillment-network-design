"""Project paths and configuration files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


class ConfigError(RuntimeError):
    """Raised when a configuration file or the project folder cannot be used."""


def project_root(start: Path | None = None) -> Path:
    """Return the nearest folder, from ``start`` (default: current folder) upward, holding pyproject.toml."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / "pyproject.toml").is_file():
            return folder
    raise ConfigError(f"No pyproject.toml in {here} or its parents; run hubnet from inside the project folder.")


@dataclass(frozen=True)
class RawFile:
    """One entry of config/raw_files.yaml."""

    table: str
    file: str
    size_bytes: int
    sha256: str
    rows: int | None


def load_raw_manifest(root: Path) -> list[RawFile]:
    """Read config/raw_files.yaml into RawFile records."""
    path = root / "config" / "raw_files.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    files = [RawFile(**entry) for entry in data["files"]]
    if len({f.table for f in files}) != len(files):
        raise ConfigError(f"Duplicate table names in {path}")
    return files
