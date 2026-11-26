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

from Solidworks import solidworks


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

    def to_dict(self) -> dict:
        return {
            "hostname": self.hostname,
            "user": self.user,
            "user_home": str(self.user_home),
            "repo_root": str(self.repo_root),
            "programdata": str(self.programdata),
            "sw_version": self.sw_version,
            "sw_install": str(self.sw_install) if self.sw_install else None,
            "platform": self.platform,
            "python": self.python,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Environment:
        install = data.get("sw_install")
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
        )


def default_programdata() -> Path:
    base = os.environ.get("PROGRAMDATA") or r"C:\ProgramData"
    return Path(base) / "SolidWorks"


def detect(repo_root: Path | str | None = None, version: int | None = None) -> Environment:
    """Detect the environment of the current PC."""
    root = Path(repo_root or Path.cwd()).resolve()
    versions = solidworks.installed_versions()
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
    )
