"""Settings backup.

One backup is a directory below the repository::

    backups/20261126-161500/
        manifest.json    metadata + environment snapshot of the source PC
        registry.json    HKCU\\Software\\SolidWorks (types preserved)
        standard.toml    copy of the standard definition at backup time (if any)

``registry.json`` keeps absolute paths inside text values verbatim; when
restoring, :mod:`Solidworks.remap` rewrites them for the target PC.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from Solidworks import __version__, options, registry
from Solidworks.environment import Environment
from Solidworks.options import VOLATILE_KEYS

BACKUP_ROOT = "backups"

#: Directory (inside the backup root) that holds the team standard and is committed to git
STANDARD_DIR = "standard"

MANIFEST_NAME = "manifest.json"
REGISTRY_NAME = "registry.json"
STANDARD_NAME = "standard.toml"

SCHEMA = 1

#: PC-specific sections are excluded by default; see :data:`Solidworks.options.VOLATILE_KEYS`


class BackupError(RuntimeError):
    """Raised when a backup cannot be read or written."""


@dataclass(frozen=True, slots=True)
class Backup:
    """One backup on disk."""

    path: Path
    manifest: dict
    tree: dict

    # -- metadata -------------------------------------------------------
    @property
    def created(self) -> str:
        return str(self.manifest.get("created", ""))

    @property
    def label(self) -> str:
        return str(self.manifest.get("label") or self.path.name)

    @property
    def environment(self) -> Environment:
        return Environment.from_dict(self.manifest.get("environment", {}))

    @property
    def stats(self) -> dict:
        return self.manifest.get("stats", {})

    @property
    def value_count(self) -> int:
        return int(self.stats.get("values", 0))

    @property
    def sw_version(self) -> int | None:
        version = self.manifest.get("environment", {}).get("sw_version")
        return int(version) if version else None

    @property
    def option_stats(self) -> dict:
        """System-option coverage recorded at backup time."""
        return self.manifest.get("options", {})

    # -- loading --------------------------------------------------------
    @classmethod
    def load(cls, path: Path | str) -> Backup:
        directory = Path(path)
        manifest_path = directory / MANIFEST_NAME
        registry_path = directory / REGISTRY_NAME
        if not manifest_path.is_file():
            raise BackupError(f"Not a backup (manifest.json missing): {directory}")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            tree = json.loads(registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise BackupError(f"Cannot read backup: {directory} ({exc})") from exc
        return cls(path=directory, manifest=manifest, tree=tree)


def backup_root(repo_root: Path | str) -> Path:
    return Path(repo_root) / BACKUP_ROOT


def is_team_standard(item: Backup) -> bool:
    """Whether this backup is the team standard (``backups/standard``)."""
    return item.path.name.lower() == STANDARD_DIR


def standard_path(repo_root: Path | str) -> Path:
    return backup_root(repo_root) / STANDARD_DIR


def team_standard(repo_root: Path | str) -> Backup | None:
    """The team standard backup, when ``backups/standard`` exists."""
    path = standard_path(repo_root)
    if not (path / MANIFEST_NAME).is_file():
        return None
    try:
        return Backup.load(path)
    except BackupError:
        return None


def promote_standard(source: Backup, repo_root: Path | str) -> Backup:
    """Replace ``backups/standard`` with a copy of ``source`` (team standard)."""
    destination = standard_path(repo_root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source.path, destination)
    return Backup.load(destination)


def _timestamp(moment: datetime | None = None) -> str:
    return (moment or datetime.now()).strftime("%Y%m%d-%H%M%S")


def create(
    destination_root: Path | str,
    env: Environment,
    label: str = "",
    include_volatile: bool = False,
    moment: datetime | None = None,
) -> Backup:
    """Back up the current registry settings into ``destination_root/<timestamp>/``."""
    root = Path(destination_root)
    root.mkdir(parents=True, exist_ok=True)

    directory = root / _timestamp(moment)
    suffix = 1
    while directory.exists():
        suffix += 1
        directory = root / f"{_timestamp(moment)}-{suffix}"
    directory.mkdir(parents=True)

    tree = registry.dump_tree(registry.SW_ROOT)
    excluded = [] if include_volatile else sorted(VOLATILE_KEYS)
    if not include_volatile:
        tree = prune(tree, VOLATILE_KEYS)

    keys = 0
    values = 0
    for _path, entries in registry.iter_tree(tree):
        keys += 1
        values += len(entries)

    option_groups = options.tree_groups(tree, env.sw_version) if env.sw_version else []
    group_count, value_count = options.summary(option_groups)
    by_version: dict[str, dict[str, int]] = {}
    for year in options.tree_versions(tree):
        sections, values = options.summary(options.tree_groups(tree, year))
        by_version[str(year)] = {"groups": sections, "values": values}

    manifest = {
        "schema": SCHEMA,
        "tool": {"name": "solidworks-config", "version": __version__},
        "created": datetime.now().astimezone().isoformat(timespec="seconds"),
        "label": label.strip() or "Manual backup",
        "environment": env.to_dict(),
        "registry_root": registry.SW_ROOT,
        "excluded_keys": excluded,
        "include_volatile": include_volatile,
        "stats": {"keys": keys, "values": values},
        "options": {
            "version": env.sw_version,
            "groups": group_count,
            "values": value_count,
            "by_version": by_version,
        },
    }

    (directory / REGISTRY_NAME).write_text(
        json.dumps(tree, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (directory / MANIFEST_NAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return Backup.load(directory)


def prune(tree: dict, excluded: frozenset[str]) -> dict:
    """Return a copy of ``tree`` with the excluded keys removed."""
    kept = {
        name: prune(child, excluded)
        for name, child in tree.get("keys", {}).items()
        if name not in excluded
    }
    return {"path": tree.get("path", ""), "values": tree.get("values", {}), "keys": kept}


def list_backups(destination_root: Path | str) -> list[Backup]:
    """Available backups: the team standard first, then newest first."""
    root = Path(destination_root)
    if not root.is_dir():
        return []
    backups: list[Backup] = []
    for child in sorted(root.iterdir(), reverse=True):
        if not child.is_dir() or not (child / MANIFEST_NAME).is_file():
            continue
        try:
            backups.append(Backup.load(child))
        except BackupError:
            continue
    standard = [item for item in backups if is_team_standard(item)]
    others = sorted(
        (item for item in backups if not is_team_standard(item)),
        key=lambda item: item.created,
        reverse=True,
    )
    return standard + others


def delete(backup: Backup) -> None:
    if is_team_standard(backup):
        raise BackupError("The team standard cannot be deleted; replace it instead.")
    shutil.rmtree(backup.path, ignore_errors=True)
