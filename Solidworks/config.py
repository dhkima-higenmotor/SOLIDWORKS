"""Machine-local settings.

The tool normally works inside the cloned repository, but the project can be
installed (or the asset folders kept) somewhere else. The base folder used by
the Standard page is therefore configurable and stored per user, outside the
repository, so a local path never ends up in git::

    %APPDATA%\\SWConfig\\config.json

Contents::

    {"base_path": "D:\\\\github\\\\SOLIDWORKS"}
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from Solidworks.paths import RepoLayout, RepoNotFoundError

APP_DIR_NAME = "SWConfig"
CONFIG_FILE_NAME = "config.json"


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_DIR_NAME


def config_path() -> Path:
    return config_dir() / CONFIG_FILE_NAME


@dataclass(slots=True)
class UserConfig:
    """Local preferences of this PC."""

    base_path: Path | None = None

    def to_dict(self) -> dict:
        return {"base_path": str(self.base_path) if self.base_path else None}

    @classmethod
    def from_dict(cls, data: dict) -> UserConfig:
        value = data.get("base_path")
        return cls(base_path=Path(str(value)) if value else None)


def load(path: Path | None = None) -> UserConfig:
    """Read the config file; missing or broken files yield defaults."""
    target = Path(path) if path else config_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return UserConfig()
    return UserConfig.from_dict(data)


def save(config: UserConfig, path: Path | None = None) -> Path:
    target = Path(path) if path else config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(config.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def resolve_base(config: UserConfig | None = None) -> Path:
    """Base folder for assets/standard: the configured one, else the repository root."""
    config = config if config is not None else load()
    if config.base_path is not None:
        try:
            if config.base_path.is_dir():
                return config.base_path
        except OSError:
            pass
    return RepoLayout.discover().root


def current_layout(config: UserConfig | None = None) -> RepoLayout:
    """Repository layout honouring the configured base folder."""
    return RepoLayout(root=resolve_base(config))


def set_base_path(path: Path | str | None, path_file: Path | None = None) -> UserConfig:
    """Persist the base folder (``None`` restores the default)."""
    config = load(path_file)
    if path is None:
        config.base_path = None
    else:
        candidate = Path(path)
        if not candidate.is_dir():
            raise NotADirectoryError(f"Not a folder: {candidate}")
        config.base_path = candidate.resolve()
    save(config, path_file)
    return config


def default_base() -> Path:
    """The repository root found from this installation (ignores the config)."""
    return RepoLayout.discover().root


def is_custom_base(config: UserConfig | None = None) -> bool:
    try:
        return resolve_base(config) != default_base()
    except RepoNotFoundError:
        return True
