"""Snapshot of the current PC's SOLIDWORKS environment.

Recorded inside every backup and used as the reference when rewriting paths
during a restore on another PC.
"""

from __future__ import annotations

import os
import platform as platform_module
import socket
import sys
from dataclasses import dataclass
from pathlib import Path

from Solidworks import registry, solidworks

_DATA_BASE = Path(r"C:\SOLIDWORKS Data")
_DATA_PREFIX = "solidworks data"
_DATA_MARKERS = ("lang", "browser", "swbrowser.sldedb")


@dataclass(frozen=True, slots=True)
class Environment:
    """SOLIDWORKS related paths and versions of one PC."""

    hostname: str
    user: str
    user_home: Path
    repo_root: Path
    programdata: Path
    sw_version: int | None
    sw_install: Path | None
    platform: str
    python: str
    sw_data: Path | None = None

    def to_dict(self) -> dict:
        return {
            "hostname": self.hostname,
            "user": self.user,
            "user_home": str(self.user_home),
            "repo_root": str(self.repo_root),
            "programdata": str(self.programdata),
            "sw_version": self.sw_version,
            "sw_install": str(self.sw_install) if self.sw_install else None,
            "sw_data": str(self.sw_data) if self.sw_data else None,
            "platform": self.platform,
            "python": self.python,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Environment:
        install = data.get("sw_install")
        sw_data = data.get("sw_data")
        version = data.get("sw_version")
        return cls(
            hostname=str(data.get("hostname") or ""),
            user=str(data.get("user") or ""),
            user_home=Path(str(data.get("user_home") or Path.home())),
            repo_root=Path(str(data.get("repo_root") or ".")),
            programdata=Path(str(data.get("programdata") or default_programdata())),
            sw_version=int(version) if version else None,
            sw_install=Path(str(install)) if install else None,
            platform=str(data.get("platform") or ""),
            python=str(data.get("python") or ""),
            sw_data=Path(str(sw_data)) if sw_data else None,
        )


def default_programdata() -> Path:
    base = os.environ.get("PROGRAMDATA") or r"C:\ProgramData"
    return Path(base) / "SolidWorks"


def _looks_like_data_dir(path: Path) -> bool:
    try:
        return path.is_dir() and any((path / marker).exists() for marker in _DATA_MARKERS)
    except OSError:
        return False


def detect_sw_data(version: int | None) -> Path | None:
    """Detect the Toolbox / Hole Wizard data folder (e.g. ``C:\\SOLIDWORKS Data``)."""
    if version is not None:
        key = registry.key_path(version, "General")
        try:
            for hive in (registry.HKEY_CURRENT_USER, registry.HKEY_LOCAL_MACHINE):
                value = registry.read_value(key, "Toolbox Data Location", hive=hive)
                if value:
                    candidate = Path(value.rstrip("\\/"))
                    if candidate.is_dir():
                        return candidate
        except registry.RegistryUnavailableError:
            pass
    if _looks_like_data_dir(_DATA_BASE):
        return _DATA_BASE
    try:
        for child in sorted(_DATA_BASE.parent.iterdir()):
            if child.name.lower().startswith(_DATA_PREFIX) and _looks_like_data_dir(child):
                return child
    except OSError:
        pass
    return None


def detect(repo_root: Path | str | None = None, version: int | None = None) -> Environment:
    """Detect the environment of the current PC."""
    root = Path(repo_root or Path.cwd()).resolve()
    versions = solidworks.active_versions()
    if version is None and versions:
        version = max(versions)

    install: Path | None = None
    installation = solidworks.find_installation(version)
    if installation is not None and installation.exists:
        install = installation.folder
    elif solidworks.DEFAULT_FOLDER.is_dir():
        install = solidworks.DEFAULT_FOLDER

    return Environment(
        hostname=socket.gethostname(),
        user=os.environ.get("USERNAME") or os.environ.get("USER") or "",
        user_home=Path.home(),
        repo_root=root,
        programdata=default_programdata(),
        sw_version=version,
        sw_install=install,
        platform=platform_module.platform(),
        python=sys.version.split()[0],
        sw_data=detect_sw_data(version),
    )
